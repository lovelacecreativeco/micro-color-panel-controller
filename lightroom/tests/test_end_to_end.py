"""Panel events -> engine -> TCP -> the real plug-in Lua -> fake Lightroom."""

import http.client
import json
import threading
import time

import pytest
from conftest import ROOT, until

from micropanel import catalog, engine
from micropanel.protocol import Key, Roll, Turn
from micropanel.server import serve
from test_protocol import events

FULL = engine.KNOB_RANGE


def tap(app, key):
    app.panel_event(Key(key, True))
    app.panel_event(Key(key, False))


def test_knob_moves_slider_by_fraction_of_range(rig):
    app, lr = rig
    app.panel_event(Turn("CONTRAST", FULL // 4))
    assert until(lambda: lr.value("Contrast") == 50)
    assert until(lambda: app.values.get("Contrast") == "50")
    app.panel_event(Turn("CONTRAST", FULL * 3))
    assert until(lambda: lr.value("Contrast") == 100)
    assert lr.errors() == []


def test_tiny_steps_are_not_lost_to_rounding(rig):
    app, lr = rig
    for _ in range(100):                       # 0.08 units each, rounds to nothing alone
        app.panel_event(Turn("CONTRAST", 360))
        time.sleep(0.002)
    assert until(lambda: lr.value("Contrast") == 8), lr.value("Contrast")


def test_temperature_moves_by_ratio(rig):
    app, lr = rig
    app.panel_event(Turn("HUE", FULL // 10))
    assert until(lambda: lr.value("Temperature") == round(5000 * 25 ** 0.1))


def test_ball_draws_a_path_on_the_wheel(rig):
    app, lr = rig
    hue, sat = "SplitToningShadowHue", "SplitToningShadowSaturation"
    app.panel_event(Roll("LEFT_BALL", 0, engine.BALL_RANGE // 2))
    assert until(lambda: (lr.value(hue), lr.value(sat)) == (90, 50))
    app.panel_event(Roll("LEFT_BALL", -engine.BALL_RANGE // 2, 0))
    assert until(lambda: (lr.value(hue), lr.value(sat)) == (135, 71))
    app.panel_event(Roll("LEFT_BALL", engine.BALL_RANGE // 2, -engine.BALL_RANGE // 2))
    assert until(lambda: lr.value(sat) == 0)


def test_layers_hold_toggle_and_fine(rig):
    app, lr = rig
    app.panel_event(Key("SHIFT_UP", True))
    assert app.engine.leds() == {4}
    app.panel_event(Turn("MID_DETAIL", FULL // 4))
    app.panel_event(Key("SHIFT_UP", False))
    assert app.engine.leds() == set()
    app.panel_event(Turn("MID_DETAIL", FULL // 4))
    assert until(lambda: lr.value("Clarity") == 50 and lr.value("Sharpness") == 50)

    app.panel_event(Key("SHIFT_DOWN", True))
    app.panel_event(Turn("CONTRAST", FULL // 2))
    app.panel_event(Key("SHIFT_DOWN", False))
    assert until(lambda: lr.value("Contrast") == 20)

    tap(app, "USER")
    assert app.engine.mode == "mixer_sat"
    app.panel_event(Turn("Y_LIFT", FULL // 4))
    assert until(lambda: lr.value("SaturationAdjustmentRed") == 50)
    tap(app, "GRAB_STILL")
    assert app.engine.mode == "mixer_lum"
    tap(app, "USER")
    assert app.engine.mode is None


def test_push_resets_what_the_knob_controls_now(rig):
    app, lr = rig
    app.panel_event(Turn("CONTRAST", FULL // 4))
    app.panel_event(Key("CONTRAST_PUSH", True))
    app.panel_event(Turn("CONTRAST", 5000))    # nudged while pushing
    app.panel_event(Key("CONTRAST_PUSH", False))
    assert until(lambda: "resetToDefault Contrast" in lr.calls())
    time.sleep(0.1)
    assert lr.value("Contrast") == 0


def test_every_action_runs_without_error(rig):
    app, lr = rig
    with lr.lock:
        lr.fake.masks = lr.lua.eval("{ { ID = 'a' }, { ID = 'b' } }")
        lr.fake.mask = "a"
    for a in catalog.ACTIONS:
        app.link.command("act " + a)
    app.link.command("preset My Film Look")
    assert until(lambda: "preset My Film Look" in lr.calls())
    time.sleep(1.5)
    assert lr.errors() == []
    calls = lr.calls()
    for c in ("selectMask b", "createNewMask aiSelection subject", "sel.setRating 0", "undo.undo", "deleteMask"):
        assert any(x.startswith(c) for x in calls), c


def test_paste_leaves_crop_and_masks_alone(rig):
    app, lr = rig
    app.link.command("act copy_settings")
    app.link.command("act paste_settings")
    assert until(lambda: lr.fake.applied is not None)
    with lr.lock:
        assert set(lr.fake.applied.keys()) == {"Exposure", "EnableSplitToning"}


def test_library_module_is_safe(rig):
    app, lr = rig
    lr.fake.module = "library"
    assert until(lambda: app.lightroom["module"] == "library")
    app.panel_event(Turn("CONTRAST", FULL // 4))
    time.sleep(0.2)
    assert lr.value("Contrast") == 0 and lr.errors() == []
    app.link.command("act auto_tone")          # Develop-only: switches there first
    assert until(lambda: "setAutoTone" in lr.calls())


def test_slow_lightroom_gets_merged_batches_not_a_backlog(rig):
    app, lr = rig
    lr.delay = 0.05
    for _ in range(200):
        app.panel_event(Turn("CONTRAST", FULL // 800))
        time.sleep(0.003)
    stopped = time.monotonic()
    assert until(lambda: lr.value("Contrast") == 50)
    assert time.monotonic() - stopped < 0.4
    assert lr.fake.sets < 40


def test_reconnects_after_the_plugin_restarts_its_sockets(rig):
    app, lr = rig
    for b in list(lr.binds):
        if b.conn:
            b.conn.close()
    assert until(lambda: not app.lightroom["connected"])
    assert until(lambda: app.lightroom["connected"], 8)
    app.panel_event(Turn("CONTRAST", FULL // 4))
    assert until(lambda: lr.value("Contrast") == 50)


def test_plugin_reconnects_when_the_bridge_is_restarted(rig, tmp_path):
    from micropanel.app import App
    app, lr = rig
    app.stop()
    time.sleep(1)
    again = App(root=tmp_path, ports=lr.ports, use_panel=False)
    again.store.settings["pause_for_resolve"] = False
    again.start()
    try:
        assert until(lambda: again.lightroom["module"], 8), "never reconnected"
        binds = len(lr.binds)
        time.sleep(1.5)
        assert again.lightroom["connected"] and len(lr.binds) == binds
        again.panel_event(Turn("CONTRAST", FULL // 4))
        assert until(lambda: lr.value("Contrast") == 50)
    finally:
        again.stop()


def test_whole_capture_replays_cleanly(rig):
    app, lr = rig
    app.store.settings["bezel_on_layer"] = False
    for e in events():
        app.panel_event(e)
    time.sleep(2)
    assert lr.errors() == []
    assert app.engine.held == [] and app.engine.down == set()


def test_paused_input_reaches_nothing_but_keyups_do(rig):
    app, lr = rig
    app.panel_event(Key("SHIFT_UP", True))
    app.paused = True
    app.panel_event(Turn("CONTRAST", FULL // 4))
    app.panel_event(Key("SHIFT_UP", False))
    assert app.engine.held == []
    time.sleep(0.1)
    assert lr.value("Contrast") == 0


@pytest.fixture
def web(rig):
    app, lr = rig
    server = serve(app, 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]

    def call(method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        h = {"X-Micro-Panel": "1"} if headers is None else headers
        c.request(method, path, json.dumps(body) if body is not None else None, h)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, (json.loads(data) if "json" in r.getheader("Content-Type") else data)
    yield call, app, lr
    server.shutdown()
    server.server_close()


def test_editing_through_the_api_takes_effect_at_once(web):
    call, app, lr = web
    state = call("GET", "/api/state")[1]
    lay = state["layout"]
    lay["layers"][0]["controls"]["CONTRAST"] = {"type": "param", "param": "Dehaze", "invert": True}
    assert call("POST", "/api/layout", {"id": "default", "layout": lay})[0] == 200
    call("POST", "/api/input", {"control": "CONTRAST", "delta": FULL // 4})
    assert until(lambda: lr.value("Dehaze") == -50)
    lay["layers"][0]["controls"]["CONTRAST"] = {"type": "param", "param": "bogus"}
    code, err = call("POST", "/api/layout", {"id": "default", "layout": lay})
    assert code == 400 and "bogus" in err["error"]


def test_other_sites_cannot_drive_the_server(web):
    call = web[0]
    assert call("POST", "/api/input", {"control": "RESET", "pressed": True}, {})[0] == 403
    assert call("GET", "/api/state", None, {"Host": "evil.example:37463"})[0] == 403
    assert call("GET", "/../layout.py")[0] == 404
    assert call("GET", "/")[0] == 200


def test_low_battery_is_shown_in_lightroom_once_per_step(rig):
    app, lr = rig

    def bezels():
        with lr.lock:
            return [b for b in lr.fake.bezels.values() if b.startswith("Micro Panel")]

    def panel(level, charging=False):
        app._panel_status({"connected": True, "message": "Connected", "battery": level,
                           "charging": charging})

    for level in (70, 20, 19, 18, 10, 9):
        panel(level)
    low = "Micro Panel battery low: %d%%"
    assert until(lambda: bezels() == [low % 20, low % 10])
    panel(9, charging=True)                                   # charging starts the steps again
    panel(9)
    assert until(lambda: bezels()[2:] == [low % 9])
    assert until(lambda: lr.lua.eval("MicroPanel.panel") == "Connected, battery 9%")

    gone = {"connected": False, "battery": None, "charging": False}
    app._panel_status({**gone, "message": "Panel connection lost: read error"})
    app._panel_status({**gone, "message": "Panel not found. Connect it by USB-C or Bluetooth."})
    assert "battery was at 9%" in app.panel_status["message"]
    assert until(lambda: bezels()[3:] == ["Micro Panel disconnected: battery was at 9%"])

    panel(80)
    app._panel_status({**gone, "message": "Panel not found. Connect it by USB-C or Bluetooth."})
    assert "battery" not in app.panel_status["message"]       # not a battery problem


@pytest.mark.parametrize("flag_when_full", [True, False])
def test_lightroom_says_once_when_the_battery_is_full(rig, flag_when_full):
    app, lr = rig
    for level, charging in ((98, True), (99, True), (100, flag_when_full), (100, not flag_when_full)):
        app._panel_status({"connected": True, "message": "Connected", "battery": level,
                           "charging": charging})
    assert until(lambda: lr.lua.eval("MicroPanel.panel") == "Connected, fully charged")
    with lr.lock:
        full = [b for b in lr.fake.bezels.values() if "fully charged" in b]
    assert full == ["Micro Panel fully charged: you can unplug it"]


def test_stop_command_in_lightroom_stops_the_bridge(rig):
    app, lr = rig
    server = serve(app, 0)
    port = server.server_address[1]
    running = threading.Thread(target=server.serve_forever)
    running.start()

    def post(url, body, headers, method, timeout):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
        try:
            c.request(method, url[len("http://127.0.0.1:37463"):], body,
                      {h.field: h.value for h in headers.values()})
            r = c.getresponse()
            return r.read().decode(), lr.lua.table(status=r.status)
        except OSError:
            return None, None

    def stop():
        with lr.lock:
            lr.lua.globals().PY_POST = post
            lr.lua.execute((lr_plugin / "StopBridge.lua").read_text("utf-8"))

    lr_plugin = ROOT / "MicroPanel.lrplugin"
    stop()
    running.join(5)
    server.server_close()
    assert not running.is_alive()
    assert until(lambda: "Panel bridge stopped" in list(lr.fake.bezels.values()))
    app.stop()
    assert until(lambda: not lr.lua.eval("MicroPanel.connected"))
    stop()
    assert until(lambda: list(lr.fake.messages.values()) == ["The panel bridge is not running."])
