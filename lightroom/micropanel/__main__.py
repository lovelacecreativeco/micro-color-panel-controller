import argparse
import logging
import logging.handlers
import sys
import webbrowser

from .app import App
from .server import PORT, serve


def main():
    ap = argparse.ArgumentParser(prog="micropanel", description=__import__(__package__).__doc__)
    ap.add_argument("--edit", action="store_true", help="open the layout editor")
    ap.add_argument("--no-panel", action="store_true", help="do not touch the USB panel")
    ap.add_argument("--port", type=int, default=PORT, help="editor port")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()
    url = "http://127.0.0.1:%d/" % args.port

    app = App(use_panel=not args.no_panel)
    app.store.root.mkdir(parents=True, exist_ok=True)
    try:
        server = serve(app, args.port)
    except OSError:
        # Another copy owns the port: it is already running.
        print("The panel bridge is already running: " + url)
        if args.edit:
            webbrowser.open(url)
        return 0

    handlers = [logging.handlers.RotatingFileHandler(
        app.store.root / "bridge.log", maxBytes=500_000, backupCount=1, encoding="utf-8")]
    if sys.stderr:  # None under pythonw
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO, handlers=handlers,
                        format="%(asctime)s %(levelname)s %(message)s")
    logging.info("editor at %s", url)
    app.start()
    if args.edit:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        app.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
