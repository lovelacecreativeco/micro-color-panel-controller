"""Layouts (what each control does, per layer) and user settings, stored as JSON."""

import copy
import json
import os
import re
import threading
from pathlib import Path

from . import catalog, protocol

TURNERS = set(protocol.KNOBS + protocol.RINGS)
BALLS = set(protocol.BALLS)
KEYS = set(protocol.BUTTONS)
CONTROLS = TURNERS | BALLS | KEYS

DEFAULT_SETTINGS = {
    "active_layout": "default",
    "brightness": 100,
    "knob_speed": 1.0, "ring_speed": 1.0, "ball_speed": 1.0,
    "ball_invert_x": False, "ball_invert_y": False, "ball_swap_xy": False,
    "reveal_panels": False,       # scroll Lightroom's panels to what is being adjusted
    "bezel_on_layer": True,       # show the layer name on screen when it changes
    "pause_for_resolve": True,    # ignore input while Resolve is the front window
    "release_when_idle": True,    # let go of the panel when Lightroom and the editor are closed
    "leds": dict(protocol.KNOWN_LEDS),
}


class LayoutError(ValueError):
    pass


def _need(ok, message):
    if not ok:
        raise LayoutError(message)


def _speed(b, where):
    v = b.get("speed", 1.0)
    _need(isinstance(v, (int, float)) and not isinstance(v, bool) and 0.01 <= v <= 20,
          "%s: speed must be between 0.01 and 20" % where)


def _param(p, where):
    _need(isinstance(p, str) and p in catalog.PARAMS, "%s: unknown parameter %r" % (where, p))


def check_binding(control, b, layer_ids, where):
    _need(isinstance(b, dict), where + ": not an object")
    t = b.get("type")
    if t == "none":
        return
    if control in TURNERS:
        _need(t == "param", "%s: a knob or ring can only adjust a parameter" % where)
        _param(b.get("param"), where)
        _speed(b, where)
    elif control in BALLS:
        _need(t in ("wheel", "xy"), "%s: a trackball drives a wheel or two parameters" % where)
        if t == "wheel":
            _need(b.get("wheel") in catalog.WHEELS, where + ": unknown wheel")
        else:
            _param(b.get("x"), where)
            _param(b.get("y"), where)
        _speed(b, where)
    else:
        if t == "action":
            _need(b.get("action") in catalog.ACTIONS, "%s: unknown action %r" % (where, b.get("action")))
        elif t == "reset":
            ps = b.get("params")
            _need(isinstance(ps, list) and 0 < len(ps) <= 16, where + ": choose 1 to 16 parameters to reset")
            for p in ps:
                _param(p, where)
        elif t == "reset_knob":
            _need(control.endswith("_PUSH"), where + ": only a knob push can reset its knob")
        elif t == "step":
            _param(b.get("param"), where)
            a = b.get("amount")
            _need(isinstance(a, (int, float)) and not isinstance(a, bool) and -1 <= a <= 1,
                  where + ": step must be between -100% and 100% of the range")
        elif t == "preset":
            n = b.get("preset")
            _need(isinstance(n, str) and 0 < len(n.strip()) <= 200 and n.isprintable(),
                  where + ": enter a preset name")
        elif t == "layer":
            _need(b.get("layer") in layer_ids, where + ": that layer does not exist")
            _need(b.get("mode") in ("hold", "toggle"), where + ": mode must be hold or toggle")
        else:
            _need(False, "%s: a key cannot be %r" % (where, t))


def check_layout(data):
    """Raise LayoutError unless data is a complete, usable layout."""
    _need(isinstance(data, dict), "A layout must be a JSON object")
    name = data.get("name")
    _need(isinstance(name, str) and 0 < len(name.strip()) <= 60, "Give the layout a name of 1 to 60 characters")
    layers = data.get("layers")
    _need(isinstance(layers, list) and 0 < len(layers) <= 24, "A layout needs 1 to 24 layers")
    ids = []
    for layer in layers:
        _need(isinstance(layer, dict), "Each layer must be an object")
        lid = layer.get("id")
        _need(isinstance(lid, str) and re.fullmatch(r"[a-z0-9_]{1,40}", lid), "Bad layer id %r" % (lid,))
        _need(lid not in ids, "Duplicate layer id " + lid)
        ln = layer.get("name")
        _need(isinstance(ln, str) and 0 < len(ln) <= 40 and ln.isprintable(), "Give every layer a name")
        _speed(layer, "Layer " + ln)
        ids.append(lid)
    _need(ids[0] == "base", "The first layer must be 'base'")
    for layer in layers:
        controls = layer.get("controls")
        _need(isinstance(controls, dict), "Layer %s has no controls" % layer["name"])
        for control, binding in controls.items():
            _need(control in CONTROLS, "Unknown control %r" % control)
            check_binding(control, binding, ids, "%s / %s" % (layer["name"], control))
    return data


def check_settings(data):
    _need(isinstance(data, dict), "Settings must be a JSON object")
    for key, value in data.items():
        _need(key in DEFAULT_SETTINGS, "Unknown setting %r" % key)
        default = DEFAULT_SETTINGS[key]
        number = isinstance(value, (int, float)) and not isinstance(value, bool)
        if isinstance(default, bool):
            _need(isinstance(value, bool), key + " must be true or false")
        elif key == "brightness":
            _need(number and 0 <= value <= 255, "brightness must be 0 to 255")
        elif isinstance(default, float):
            _need(number and 0.05 <= value <= 20, key + " must be between 0.05 and 20")
        elif key == "leds":
            _need(isinstance(value, dict) and all(
                k in KEYS and type(v) is int and 0 <= v < protocol.LED_COUNT
                for k, v in value.items()), "Bad LED map")
        else:
            _need(isinstance(value, str), key + " must be text")
    return data


def factory_layout():
    return json.loads((Path(__file__).parent / "default_layout.json").read_text("utf-8"))


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".new")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), "utf-8")
    os.replace(tmp, path)


class Store:
    def __init__(self, root=None):
        self.root = Path(root or os.environ.get("MICROPANEL_HOME")
                         or Path.home() / ".micro-panel-lightroom")
        self.lock = threading.RLock()
        self.warnings = []
        self.settings = copy.deepcopy(DEFAULT_SETTINGS)
        self.layouts = {}
        self._load()

    def _load(self):
        settings = self._read(self.root / "settings.json", check_settings)
        if settings:
            self.settings.update(settings)
        for path in sorted((self.root / "layouts").glob("*.json")):
            data = self._read(path, check_layout)
            if data:
                self.layouts[path.stem] = data
        if not self.layouts:
            # A broken default.json stays on disk for the user to fix.
            lid = "default"
            while (self.root / "layouts" / (lid + ".json")).exists():
                lid += "-new"
            self.save_layout(lid, factory_layout())
        if self.settings["active_layout"] not in self.layouts:
            self.settings["active_layout"] = next(iter(self.layouts))

    def _read(self, path, check):
        try:
            return check(json.loads(path.read_text("utf-8")))
        except FileNotFoundError:
            return None
        except (ValueError, OSError) as e:
            self.warnings.append("%s was ignored: %s" % (path.name, e))
            return None

    @property
    def active(self):
        return self.layouts[self.settings["active_layout"]]

    def save_layout(self, lid, data):
        check_layout(data)
        _need(re.fullmatch(r"[a-z0-9-]{1,60}", lid), "Bad layout id")
        with self.lock:
            _write(self.root / "layouts" / (lid + ".json"), data)
            self.layouts[lid] = data

    def add_layout(self, data):
        check_layout(data)
        slug = re.sub(r"[^a-z0-9]+", "-", data["name"].lower()).strip("-")[:40] or "layout"
        with self.lock:
            lid, n = slug, 2
            while lid in self.layouts or (self.root / "layouts" / (lid + ".json")).exists():
                lid, n = "%s-%d" % (slug, n), n + 1
            self.save_layout(lid, data)
        return lid

    def delete_layout(self, lid):
        with self.lock:
            _need(lid in self.layouts, "No such layout")
            _need(len(self.layouts) > 1, "The last layout cannot be deleted")
            (self.root / "layouts" / (lid + ".json")).unlink(missing_ok=True)
            del self.layouts[lid]
            if self.settings["active_layout"] == lid:
                self.update_settings({"active_layout": next(iter(self.layouts))})

    def update_settings(self, changes):
        check_settings(changes)
        with self.lock:
            if "active_layout" in changes:
                _need(changes["active_layout"] in self.layouts, "No such layout")
            self.settings.update(changes)
            _write(self.root / "settings.json", self.settings)
