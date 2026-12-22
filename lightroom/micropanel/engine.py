"""Maps panel events to Lightroom commands through the active layout.

Lookup order for a control: held layers (latest first), then the toggled layer,
then base. The first layer that mentions the control wins.
"""

import threading

from . import protocol
from .protocol import Key, Roll, Turn

# Raw counts that move a slider across its whole range at speed 1. The capture
# shows the step sizes (360 per knob tick, 4096 per ring/ball tick) but not the
# counts per revolution, so these are starting points, tuned by the speed settings.
KNOB_RANGE = 900_000
RING_RANGE = 600_000
BALL_RANGE = 3_000_000   # wheel centre to rim


class Engine:
    """`link` needs adjust(param, fraction), roll(wheel, dx, dy) and command(line)."""

    def __init__(self, store, link, on_change=lambda: None):
        self.store, self.link, self.on_change = store, link, on_change
        self.lock = threading.RLock()
        self.held = []            # [(control, layer id)]
        self.mode = None          # toggled layer id
        self.down = set()

    # -- layers ---------------------------------------------------------------
    def _layers(self):
        by_id = {l["id"]: l for l in self.store.active["layers"]}
        order = [lid for _, lid in reversed(self.held)]
        if self.mode:
            order.append(self.mode)
        if "base" not in order:
            order.append("base")
        return [by_id[lid] for lid in order if lid in by_id]

    def lookup(self, control):
        for layer in self._layers():
            if control in layer["controls"]:
                return layer["controls"][control]
        return {"type": "none"}

    def speed(self):
        s = 1.0
        for layer in self._layers():
            s *= layer.get("speed", 1.0)
        return s

    def active_layers(self):
        with self.lock:
            return [l["id"] for l in self._layers()]

    def layout_changed(self):
        """Forget layers that belong to a layout that is no longer active."""
        with self.lock:
            ids = {l["id"] for l in self.store.active["layers"]}
            self.held = [(c, l) for c, l in self.held if l in ids]
            if self.mode not in ids:
                self.mode = None
        self.on_change()

    def leds(self):
        """LED bits to light: every mapped key whose layer is currently on."""
        with self.lock:
            on = {l["id"] for l in self._layers()} - {"base"}
            lit = set()
            for control, bit in self.store.settings["leds"].items():
                b = self.lookup(control)
                if b["type"] == "layer" and b["layer"] in on:
                    lit.add(bit)
            held = {c for c, _ in self.held}
            lit |= {bit for c, bit in self.store.settings["leds"].items() if c in held}
            return lit

    # -- events ---------------------------------------------------------------
    def handle(self, event, enabled=True):
        """enabled=False tracks key-ups but sends nothing (Resolve is in front)."""
        with self.lock:
            if isinstance(event, Key):
                self._key(event, enabled)
            elif enabled and isinstance(event, Turn):
                self._turn(event)
            elif enabled and isinstance(event, Roll):
                self._roll(event)

    def _turn(self, e):
        # Pushing a knob nudges it; don't undo the reset it just performed.
        if e.control + "_PUSH" in self.down:
            return
        b = self.lookup(e.control)
        if b["type"] != "param":
            return
        ring = e.control in protocol.RINGS
        s = self.store.settings
        frac = e.delta / (RING_RANGE if ring else KNOB_RANGE)
        frac *= s["ring_speed" if ring else "knob_speed"] * b.get("speed", 1.0) * self.speed()
        self.link.adjust(b["param"], -frac if b.get("invert") else frac)

    def _roll(self, e):
        b = self.lookup(e.control)
        if b["type"] == "none":
            return
        s = self.store.settings
        x, y = (e.dy, e.dx) if s["ball_swap_xy"] else (e.dx, e.dy)
        k = s["ball_speed"] * b.get("speed", 1.0) * self.speed() / BALL_RANGE
        x *= -k if s["ball_invert_x"] else k
        y *= -k if s["ball_invert_y"] else k
        if b["type"] == "wheel":
            self.link.roll(b["wheel"], x, y)
        else:
            if x:
                self.link.adjust(b["x"], x)
            if y:
                self.link.adjust(b["y"], y)

    def _key(self, e, enabled):
        if not e.pressed:
            self.down.discard(e.control)
            before = len(self.held)
            self.held = [(c, l) for c, l in self.held if c != e.control]
            if len(self.held) != before:
                self.on_change()
            return
        if e.control in self.down or not enabled:
            return
        self.down.add(e.control)
        b = self.lookup(e.control)
        t = b["type"]
        if t == "layer":
            if b["mode"] == "hold":
                self.held.append((e.control, b["layer"]))
            else:
                self.mode = None if b["layer"] in (self.mode, "base") else b["layer"]
                if self.store.settings["bezel_on_layer"]:
                    name = next(l["name"] for l in self.store.active["layers"]
                                if l["id"] == (self.mode or "base"))
                    self.link.command("bezel " + name)
            self.on_change()
        elif t == "action":
            self.link.command("act " + b["action"])
        elif t == "reset":
            self.link.command("reset " + " ".join(b["params"]))
        elif t == "reset_knob":
            knob = self.lookup(e.control[:-len("_PUSH")])
            if knob["type"] == "param":
                self.link.command("reset " + knob["param"])
        elif t == "step":
            self.link.adjust(b["param"], b["amount"])
        elif t == "preset":
            self.link.command("preset " + b["preset"].strip())
