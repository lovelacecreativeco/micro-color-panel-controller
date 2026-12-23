"""Wires panel, engine, Lightroom link and editor together."""

import logging
import queue
import threading
import time

from . import foreground, protocol
from .device import Panel
from .engine import Engine
from .layout import Store
from .lrlink import PORT_IN, PORT_OUT, LrLink

log = logging.getLogger("micropanel")


class Hub:
    """Fans events out to open editor pages."""

    def __init__(self, on_count):
        self.clients, self.lock, self.on_count = set(), threading.Lock(), on_count

    def join(self):
        q = queue.Queue(maxsize=500)
        with self.lock:
            self.clients.add(q)
        self.on_count()
        return q

    def leave(self, q):
        with self.lock:
            self.clients.discard(q)
        self.on_count()

    def send(self, kind, data):
        with self.lock:
            for q in self.clients:
                try:
                    q.put_nowait((kind, data))
                except queue.Full:
                    pass  # a stalled page; it reloads full state when it reconnects


LOW_BATTERY = (5, 10, 20)       # warn in Lightroom on reaching each of these


class App:
    def __init__(self, root=None, ports=(PORT_IN, PORT_OUT), use_panel=True):
        self.store = Store(root)
        self.panel_status = {"connected": False, "message": "Starting", "battery": None,
                             "charging": False}
        self._last_battery = None    # last level seen while running on battery
        self._charging = False       # was seen charging below 100%
        self._warned = 101           # lowest warning already shown in Lightroom
        self.lightroom = {"connected": False, "version": "", "module": "", "error": ""}
        self.values = {}
        self.paused = False
        self.preview_led = None
        self._input = {}
        self._input_lock = threading.Lock()
        self._stop = threading.Event()
        self.hub = Hub(self._wanted)
        self.link = LrLink(self._lr_message, self._lr_status, ports)
        self.panel = Panel(self.panel_event, self._panel_status,
                           self.store.settings["brightness"]) if use_panel else None
        self.engine = Engine(self.store, self.link, self._engine_changed)
        for w in self.store.warnings:
            log.warning(w)

    def start(self):
        self._wanted()
        self.link.start()
        if self.panel:
            self.panel.start()
        threading.Thread(target=self._ticker, name="ticker", daemon=True).start()

    def stop(self):
        self._stop.set()
        if self.panel:
            self.panel.stop()
        self.link.stop()

    # -- state for the editor -----------------------------------------------------
    def state(self):
        s = self.store
        return {
            "settings": s.settings,
            "layouts": [{"id": k, "name": v["name"]} for k, v in sorted(s.layouts.items())],
            "layout": s.active,
            "panel": self.panel_status, "lightroom": self.lightroom,
            "active_layers": self.engine.active_layers(),
            "values": self.values, "paused": self.paused, "warnings": s.warnings,
        }

    def settings_changed(self):
        if self.panel:
            self.panel.set_brightness(self.store.settings["brightness"])
        self.link.command("reveal %d" % self.store.settings["reveal_panels"])
        self._wanted()
        self.engine.layout_changed()

    def show_led(self, bit):
        """LED finder: light only this bit, or None to go back to normal."""
        self.preview_led = bit
        self._engine_changed()

    # -- callbacks ------------------------------------------------------------------
    def _wanted(self):
        if not self.panel:
            return
        if (self.lightroom["connected"] or self.hub.clients
                or not self.store.settings["release_when_idle"]):
            self.panel.wanted.set()
        else:
            self.panel.wanted.clear()

    def panel_event(self, event):
        # While the LED finder is open, key presses only tell it which key was lit.
        self.engine.handle(event, enabled=not self.paused and self.preview_led is None)
        with self._input_lock:
            if isinstance(event, protocol.Key):
                # Never merged: a quick tap must still reach the page.
                self.hub.send("key", {"control": event.control, "pressed": event.pressed})
            elif isinstance(event, protocol.Turn):
                self._input[event.control] = self._input.get(event.control, 0) + event.delta
            else:
                x, y = self._input.get(event.control, (0, 0))
                self._input[event.control] = (x + event.dx, y + event.dy)

    def _panel_status(self, status):
        level = status["battery"]
        if status["connected"]:
            if level is not None:
                self._last_battery = None if status["charging"] else level
        elif status["message"].startswith("Released"):
            self._last_battery = None
        elif self._last_battery is not None and self._last_battery <= LOW_BATTERY[-1]:
            # An empty battery looks just like a broken panel, so say which it probably is.
            status = {**status, "message": "Panel not found. Its battery was at %d%% when last "
                                           "seen, so try charging it." % self._last_battery}
        if status == self.panel_status:
            return
        dropped = self.panel_status["connected"] and not status["connected"]
        self.panel_status = status
        log.info("panel: %s%s", status["message"], "" if level is None else ", battery %d%%%s" % (
            level, " charging" if status["charging"] else ""))
        self.hub.send("panel", status)
        self._tell_lightroom()
        if dropped and "charging it" in status["message"]:
            self.link.command("bezel Micro Panel disconnected: battery was at %d%%" % self._last_battery)

    def _tell_lightroom(self):
        """Panel state for the Plug-in Manager, and one warning per low-battery step."""
        s, level = self.panel_status, self.panel_status["battery"]
        text = s["message"]
        if s["connected"] and level is not None:
            text = "Connected, " + ("fully charged" if level >= 100 else "battery %d%%%s" % (
                level, ", charging" if s["charging"] else ""))
        self.link.command("panel " + text)
        if level is None or not self.lightroom["connected"]:
            return
        if level >= 100 and self._charging:
            self.link.command("bezel Micro Panel fully charged: you can unplug it")
        self._charging = s["charging"] and level < 100
        step = next((n for n in LOW_BATTERY if level <= n), 101)
        if s["charging"] or step == 101:
            self._warned = 101
        elif step < self._warned:
            self._warned = step
            self.link.command("bezel Micro Panel battery low: %d%%" % level)

    def _lr_status(self, connected, info):
        self.lightroom = {"connected": connected, "version": info, "module": "", "error": ""}
        self.values = {}
        self._wanted()
        if connected:
            self.link.command("reveal %d" % self.store.settings["reveal_panels"])
            self._tell_lightroom()
        self.hub.send("lightroom", self.lightroom)

    def _lr_message(self, verb, rest):
        if verb == "values":
            new = dict(p.split("=", 1) for p in rest.split() if "=" in p)
            if new:
                self.values = {**self.values, **new}
                self.hub.send("values", new)
        elif verb in ("module", "err"):
            key = "module" if verb == "module" else "error"
            self.lightroom = {**self.lightroom, key: rest}
            if verb == "err":
                log.warning("Lightroom: %s", rest)
            self.hub.send("lightroom", self.lightroom)

    def _engine_changed(self):
        if self.panel:
            self.panel.set_leds({self.preview_led} if self.preview_led is not None
                                else self.engine.leds())
        self.hub.send("layers", self.engine.active_layers())

    def _ticker(self):
        checked = 0.0
        while not self._stop.wait(0.04):
            with self._input_lock:
                moved, self._input = self._input, {}
            if moved:
                self.hub.send("motion", moved)
            now = time.monotonic()
            if now - checked > 0.3:
                checked = now
                paused = self.store.settings["pause_for_resolve"] and foreground.resolve_in_front()
                if paused != self.paused:
                    self.paused = paused
                    self.hub.send("paused", paused)
