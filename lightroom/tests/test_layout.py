import copy
import json
import re
from pathlib import Path

import pytest

from micropanel import catalog, layout
from micropanel.layout import LayoutError, Store

LR = Path(r"C:\Program Files\Adobe\Adobe Lightroom Classic")


def test_factory_layout_assigns_every_control():
    lay = layout.check_layout(layout.factory_layout())
    assert set(lay["layers"][0]["controls"]) == layout.CONTROLS


@pytest.mark.parametrize("control,binding", [
    ("CONTRAST", {"type": "action", "action": "undo"}),
    ("CONTRAST", {"type": "param", "param": "Nope"}),
    ("CONTRAST", {"type": "param", "param": "Contrast", "speed": 0}),
    ("CONTRAST", {"type": "param", "param": "Contrast", "speed": True}),
    ("LEFT_BALL", {"type": "param", "param": "Contrast"}),
    ("UNDO", {"type": "layer", "layer": "missing", "mode": "hold"}),
    ("UNDO", {"type": "reset_knob"}),
    ("UNDO", {"type": "preset", "preset": "a\nact reset_all"}),
    ("UNDO", {"type": "reset", "params": []}),
    ("NOT_A_KEY", {"type": "none"}),
    ("UNDO", None),
])
def test_bad_bindings_are_rejected(control, binding):
    lay = layout.factory_layout()
    lay["layers"][0]["controls"][control] = binding
    with pytest.raises(LayoutError):
        layout.check_layout(lay)


def test_store_round_trip_and_ids(tmp_path):
    s = Store(tmp_path)
    lay = copy.deepcopy(s.active)
    lay["name"] = "Mariage / été"
    a, b = s.add_layout(lay), s.add_layout(lay)
    assert a != b
    s.update_settings({"active_layout": b, "leds": {"BYPASS": 7}})
    again = Store(tmp_path)
    assert again.settings["active_layout"] == b and again.active["name"] == "Mariage / été"
    assert again.settings["leds"] == {"BYPASS": 7}
    again.delete_layout(b)
    assert again.settings["active_layout"] in again.layouts


def test_broken_files_are_reported_and_kept(tmp_path):
    (tmp_path / "layouts").mkdir()
    bad = tmp_path / "layouts" / "default.json"
    bad.write_text("{oops", "utf-8")
    (tmp_path / "settings.json").write_text('{"brightness": "max"}', "utf-8")
    s = Store(tmp_path)
    assert len(s.warnings) == 2 and bad.read_text("utf-8") == "{oops"
    assert s.active["layers"] and s.settings["brightness"] == 100


def test_bad_settings_are_rejected(tmp_path):
    s = Store(tmp_path)
    for bad in ({"x": 1}, {"brightness": 300}, {"knob_speed": 0}, {"leds": {"UNDO": 99}}, {"active_layout": "no"}):
        with pytest.raises(LayoutError):
            s.update_settings(bad)


def test_plugin_implements_every_action():
    from lupa.lua51 import LuaRuntime
    from conftest import ROOT
    lua = LuaRuntime()
    lua.globals().PLUGIN_PATH = (ROOT / "MicroPanel.lrplugin").as_posix()
    lua.execute((ROOT / "tests" / "fake_lightroom.lua").read_text("utf-8"))
    assert set(lua.eval("require('Actions').table").keys()) == set(catalog.ACTIONS)


@pytest.mark.skipif(not LR.exists(), reason="Lightroom Classic is not installed")
def test_parameters_exist_in_installed_lightroom():
    blob = b"".join((LR / f).read_bytes() for f in ("Develop.lrmodule", "CameraRaw.dll", "Lightroom.exe"))
    words = {w.decode() for w in re.findall(rb"[A-Za-z_][A-Za-z0-9_]{3,60}", blob)}
    # Mask and per-color names are assembled at run time, so check their stems.
    plain = [p for p in catalog.PARAMS if not p.startswith("local_") and "Adjustment" not in p and "GrayMixer" not in p]
    assert [p for p in plain if p not in words] == []


def test_shipped_layout_is_valid_json():
    json.dumps(layout.factory_layout())


def test_plugin_manager_status_follows_the_connection():
    from lupa.lua51 import LuaRuntime
    from conftest import ROOT
    lua = LuaRuntime()
    lua.globals().PLUGIN_PATH = (ROOT / "MicroPanel.lrplugin").as_posix()
    lua.execute((ROOT / "tests" / "fake_lightroom.lua").read_text("utf-8"))
    lua.execute("""
      import 'LrView'.bind = function( x ) return x end
      props, view = {}, setmetatable( {}, { __index = function() return function( _, t ) return t end end } )
      info = require 'PluginInfo'
      info.startDialog( props )
      assert( #info.sectionsForTopOfDialog( view, props ) == 1 )
      FAKE.step( 1 ) assert( props.status:find 'not running' )
      MicroPanel = { connected = true }
      FAKE.step( 2 ) assert( props.status:find 'waiting' )
      MicroPanel.panel = 'Connected, battery 18%'
      FAKE.step( 3 ) assert( props.status:find( 'battery 18%', 1, true ) )
      info.endDialog() FAKE.step( 4 )
      assert( #FAKE.errors == 0 )
    """)
