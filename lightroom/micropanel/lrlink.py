"""TCP link to the Lightroom plug-in.

LrSocket sockets are one-way, so there are two: we send commands to PORT_IN and
read replies from PORT_OUT. Messages are single text lines.

Knob movement is merged while Lightroom is busy: a new batch goes out only after
the previous one is acknowledged, so a slow redraw makes steps larger instead of
building a backlog that keeps moving after you let go.
"""

import logging
import socket
import threading
import time

log = logging.getLogger("micropanel.lrlink")

PORT_IN = 37461
PORT_OUT = 37462
ACK_TIMEOUT = 1.0
HELLO_TIMEOUT = 6.0
MIN_INTERVAL = 1 / 60
MAX_BATCH = 8


class LrLink(threading.Thread):
    def __init__(self, on_message, on_status, ports=(PORT_IN, PORT_OUT)):
        super().__init__(name="lrlink", daemon=True)
        self.on_message, self.on_status, self.ports = on_message, on_status, ports
        self.cond = threading.Condition()
        self.params, self.wheels, self.commands = {}, {}, []
        self.connected = False
        self._stopping = False
        self._seq = 0
        self._waiting = None      # (sequence number, time sent)
        self._lost = False

    # -- producer side ----------------------------------------------------------
    def adjust(self, param, fraction):
        with self.cond:
            if self.connected:
                self.params[param] = self.params.get(param, 0.0) + fraction
                self.cond.notify()

    def roll(self, wheel, dx, dy):
        with self.cond:
            if self.connected:
                x, y = self.wheels.get(wheel, (0.0, 0.0))
                self.wheels[wheel] = (x + dx, y + dy)
                self.cond.notify()

    def command(self, line):
        with self.cond:
            if self.connected:
                # Movement made before a key press must land before it.
                self.commands += self._take_batches()
                self.commands.append(line)
                self.cond.notify()

    def stop(self):
        with self.cond:
            self._stopping = True
            self.cond.notify()
        self.join(3)

    # -- link thread --------------------------------------------------------------
    def run(self):
        while not self._stopping:
            try:
                with socket.create_connection(("127.0.0.1", self.ports[0]), 1) as tx, \
                        socket.create_connection(("127.0.0.1", self.ports[1]), 1) as rx:
                    tx.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                    tx.settimeout(3)
                    rx.settimeout(None)
                    self._session(tx, rx)
            except OSError as e:
                log.debug("no link: %s", e)
            self._set_connected(False)
            with self.cond:
                if not self._stopping:
                    self.cond.wait(1.0)

    def _session(self, tx, rx):
        self._lost = False
        reader = threading.Thread(target=self._read, args=(rx,), daemon=True)
        reader.start()
        try:
            tx.sendall(b"hello\n")
            deadline = time.monotonic() + HELLO_TIMEOUT
            while not self._stopping:
                with self.cond:
                    if self._lost:
                        return
                    if not self.connected:
                        if time.monotonic() > deadline:
                            return
                        self.cond.wait(0.1)
                        continue
                    lines = self._next_lines()
                    if not lines:
                        self.cond.wait(0.1)
                        continue
                tx.sendall("".join(l + "\n" for l in lines).encode("utf-8"))
                time.sleep(MIN_INTERVAL)
        finally:
            try:
                rx.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            reader.join(1)

    def _next_lines(self):
        if self.commands:
            lines, self.commands = self.commands, []
            return lines
        if self._waiting and time.monotonic() - self._waiting[1] < ACK_TIMEOUT:
            return []
        if self.params or self.wheels:
            return self._take_batches()
        return []

    def _take_batches(self):
        items = ["%s=%.6f" % (p, v) for p, v in self.params.items() if v]
        items += ["@%s=%.6f,%.6f" % (w, x, y) for w, (x, y) in self.wheels.items() if x or y]
        self.params, self.wheels = {}, {}
        lines = []
        for i in range(0, len(items), MAX_BATCH):
            self._seq += 1
            self._waiting = (self._seq, time.monotonic())
            lines.append("adj %d %s" % (self._seq, " ".join(items[i:i + MAX_BATCH])))
        return lines

    def _read(self, rx):
        buffer = b""
        try:
            while True:
                chunk = rx.recv(4096)
                if not chunk:
                    break
                buffer += chunk
                *lines, buffer = buffer.split(b"\n")
                for line in lines:
                    line = line.decode("utf-8", "replace").strip()
                    if line:
                        self._message(line)
        except OSError:
            pass
        with self.cond:
            self._lost = True
            self.cond.notify()

    def _message(self, line):
        verb, _, rest = line.partition(" ")
        if verb == "hello":
            self._set_connected(True, rest)
        elif verb == "ack":
            seq, _, rest = rest.partition(" ")
            with self.cond:
                if self._waiting and seq == str(self._waiting[0]):
                    self._waiting = None
                    self.cond.notify()
            verb = "values"
        self.on_message(verb, rest)

    def _set_connected(self, value, info=""):
        with self.cond:
            changed, self.connected = self.connected != value, value
            if changed:
                self.params, self.wheels, self.commands, self._waiting = {}, {}, [], None
                self.cond.notify()
        if changed:
            log.info("Lightroom %s %s", "connected" if value else "disconnected", info)
            self.on_status(value, info)
