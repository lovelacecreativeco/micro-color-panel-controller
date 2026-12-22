import socket
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def free_ports(n):
    socks = [socket.socket() for _ in range(n)]
    for s in socks:
        s.bind(("127.0.0.1", 0))
    ports = [s.getsockname()[1] for s in socks]
    for s in socks:
        s.close()
    return ports


def until(check, timeout=5):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.01)
    return False


class FakeLightroom:
    """Runs the real plug-in in Lua 5.1 on one thread, with LrSocket over real TCP."""

    def __init__(self, ports):
        from lupa.lua51 import LuaRuntime
        from micropanel import catalog
        self.ports, self.binds, self.todo = ports, [], []
        self.lock = threading.RLock()
        self.delay = 0
        self.lua = lua = LuaRuntime(unpack_returned_tuples=True)
        lua.globals().PY_BIND = self._bind
        lua.globals().PLUGIN_PATH = (ROOT / "MicroPanel.lrplugin").as_posix()
        lua.execute((ROOT / "tests" / "fake_lightroom.lua").read_text("utf-8"))
        self.fake = lua.globals().FAKE
        for p in catalog.PARAMS:
            lo, hi, v = -100, 100, 0
            if p == "Exposure":
                lo, hi = -5, 5
            elif p == "Temperature":
                lo, hi, v = 2000, 50000, 5000
            elif p.endswith("Hue") and ("Grade" in p or "Toning" in p):
                lo, hi = 0, 360
            elif p.endswith(("Sat", "Saturation")) and ("Grade" in p or "Toning" in p):
                lo, hi = 0, 100
            self.fake.ranges[p] = lua.table(lo, hi)
            self.fake["values"][p] = v
        self.running = True
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def _bind(self, params):
        port = self.ports[0] if params.mode == "receive" else self.ports[1]
        s = FakeSocket(self, params, port)
        self.binds.append(s)
        return s.table()

    def _loop(self):
        with self.lock:
            self.lua.execute((ROOT / "MicroPanel.lrplugin" / "Init.lua").read_text("utf-8"))
        while self.running:
            with self.lock:
                todo, self.todo = self.todo, []
                for f in todo:
                    f()
                    if self.delay:
                        time.sleep(self.delay)
                self.fake.step(time.monotonic())
            time.sleep(0.005)

    def later(self, f):
        with self.lock:
            self.todo.append(f)

    def calls(self):
        with self.lock:
            return list(self.fake.calls.values())

    def errors(self):
        with self.lock:
            return list(self.fake.errors.values())

    def value(self, p):
        with self.lock:
            return self.fake["values"][p]

    def close(self):
        self.running = False
        self.thread.join(2)
        for b in self.binds:
            b.close()


class FakeSocket:
    def __init__(self, lr, params, port):
        self.lr, self.params, self.conn, self.open = lr, params, None, True
        self.listener = socket.socket()
        self.listener.bind(("127.0.0.1", port))
        self.listener.listen(1)
        threading.Thread(target=self._run, daemon=True).start()

    def _call(self, name, *args):
        cb = self.params[name]
        # Lightroom also reports a close that the plug-in asked for, some time later.
        if cb and (self.open or name == "onClosed"):
            self.lr.later(lambda: cb(None, *args))

    def _run(self):
        try:
            self.conn, _ = self.listener.accept()
            self._call("onConnected", 0)
            buffer = b""
            while True:
                data = self.conn.recv(4096)
                if not data:
                    break
                *lines, buffer = (buffer + data).split(b"\n")
                for l in lines:
                    self._call("onMessage", l.decode())
        except OSError:
            pass
        self._call("onClosed")

    def table(self):
        t = self.lr.lua.table()
        t.send = lambda _, m: self.conn.sendall(m.encode())
        t.close = lambda _: self.close()
        t.reconnect = lambda _: None
        return t

    def close(self):
        self.open = False
        self.listener.close()
        if self.conn:
            try:
                self.conn.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            self.conn.close()


@pytest.fixture
def rig(tmp_path):
    from micropanel.app import App
    ports = free_ports(2)
    lr = FakeLightroom(ports)
    app = App(root=tmp_path, ports=ports, use_panel=False)
    app.store.settings["pause_for_resolve"] = False
    app.start()
    assert until(lambda: app.lightroom["module"]), lr.errors()
    yield app, lr
    app.stop()
    lr.close()
