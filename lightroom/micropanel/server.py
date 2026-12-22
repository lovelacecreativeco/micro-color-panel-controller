"""Local web server for the layout editor. Listens on 127.0.0.1 only."""

import json
import logging
import queue
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import catalog, layout, protocol

log = logging.getLogger("micropanel.server")
PORT = 37463
WEB = Path(__file__).parent / "web"
TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml"}
MAX_BODY = 1_000_000


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    app = None

    def log_message(self, fmt, *args):
        log.debug(fmt, *args)

    # Other web pages must not be able to drive this server. The Host check stops
    # DNS rebinding; the custom header forces a CORS preflight, which we never allow.
    def _trusted(self, write):
        port = self.server.server_address[1]
        if self.headers.get("Host") not in ("127.0.0.1:%d" % port, "localhost:%d" % port):
            return False
        return not write or self.headers.get("X-Micro-Panel") == "1"

    def _send(self, code, body=b"", kind="application/json"):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self._trusted(False):
            return self._send(403, {"error": "Forbidden"})
        path = self.path.split("?")[0]
        if path == "/api/state":
            return self._send(200, self.app.state())
        if path == "/api/catalog":
            return self._send(200, catalog.as_json())
        if path == "/api/factory":
            return self._send(200, layout.factory_layout())
        if path == "/api/events":
            return self._events()
        file = WEB / (path.lstrip("/") or "index.html")
        if file.parent == WEB and file.suffix in TYPES and file.is_file():
            return self._send(200, file.read_bytes(), TYPES[file.suffix])
        self._send(404, {"error": "Not found"})

    def do_POST(self):
        length = self.headers.get("Content-Length", "")
        if not self._trusted(True) or not length.isdigit() or int(length) > MAX_BODY:
            self.close_connection = True
            return self._send(403, {"error": "Forbidden"})
        try:
            data = json.loads(self.rfile.read(int(length)) or b"{}")
            route = self.ROUTES.get(self.path)
            if not route:
                return self._send(404, {"error": "Not found"})
            if not isinstance(data, dict):
                raise layout.LayoutError("Expected a JSON object")
            self._send(200, route(self, data) or {"ok": True})
        except layout.LayoutError as e:
            self._send(400, {"error": str(e)})
        except json.JSONDecodeError:
            self._send(400, {"error": "Not valid JSON"})
        except OSError as e:
            log.exception("save failed")
            self._send(500, {"error": "Could not save: %s" % e})

    def _save(self, data):
        lid = data.get("id")
        if lid not in self.app.store.layouts:
            raise layout.LayoutError("No such layout")
        self.app.store.save_layout(lid, data.get("layout"))
        self.app.engine.layout_changed()

    def _add(self, data):
        lid = self.app.store.add_layout(data.get("layout"))
        self.app.store.update_settings({"active_layout": lid})
        self.app.engine.layout_changed()
        return self.app.state()

    def _delete(self, data):
        self.app.store.delete_layout(data.get("id"))
        self.app.engine.layout_changed()
        return self.app.state()

    def _settings(self, data):
        self.app.store.update_settings(data)
        self.app.settings_changed()
        return self.app.state()

    def _led(self, data):
        bit = data.get("bit")
        if bit is not None and not (type(bit) is int and 0 <= bit < protocol.LED_COUNT):
            raise layout.LayoutError("Bad LED number")
        self.app.show_led(bit)

    def _input(self, data):
        """On-screen panel: behaves exactly like the hardware control."""
        c = data.get("control")
        num = lambda k: max(-10**7, min(10**7, int(data.get(k) or 0)))
        try:
            if c in layout.KEYS:
                self.app.panel_event(protocol.Key(c, data.get("pressed") is True))
            elif c in layout.BALLS:
                self.app.panel_event(protocol.Roll(c, num("dx"), num("dy")))
            elif c in layout.TURNERS:
                self.app.panel_event(protocol.Turn(c, num("delta")))
            else:
                raise layout.LayoutError("Unknown control")
        except (TypeError, ValueError, OverflowError) as e:
            raise layout.LayoutError(str(e))

    def _quit(self, data):
        # shutdown() waits for the serving loop, so it must not run in this request.
        threading.Thread(target=self.server.shutdown).start()

    ROUTES = {"/api/layout": _save, "/api/layout/add": _add, "/api/layout/delete": _delete,
              "/api/settings": _settings, "/api/led": _led, "/api/input": _input,
              "/api/quit": _quit}

    def _events(self):
        self.close_connection = True
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        q = self.app.hub.join()
        try:
            self.wfile.write(b": open\n\n")
            while True:
                try:
                    kind, data = q.get(timeout=5)
                    text = "event: %s\ndata: %s\n\n" % (kind, json.dumps(data))
                except queue.Empty:
                    text = ": idle\n\n"
                self.wfile.write(text.encode("utf-8"))
        except OSError:
            pass
        finally:
            self.app.hub.leave(q)
            if not self.app.hub.clients and self.app.preview_led is not None:
                self.app.show_led(None)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows SO_REUSEADDR would let a second copy share the port.
    allow_reuse_address = False


def serve(app, port=PORT):
    handler = type("BoundHandler", (Handler,), {"app": app})
    return Server(("127.0.0.1", port), handler)
