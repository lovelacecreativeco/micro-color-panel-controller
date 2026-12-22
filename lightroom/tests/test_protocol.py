"""Decodes the real USB capture shipped in data/."""

import struct
from collections import Counter
from pathlib import Path

from micropanel import protocol as P

CAPTURE = Path(__file__).resolve().parents[2] / "data" / "davinci_interaction_capture.pcapng"


def panel_packets():
    """(direction, endpoint, payload) for the panel, from a usbmon pcapng."""
    raw, off = CAPTURE.read_bytes(), 0
    while off + 12 <= len(raw):
        kind, length = struct.unpack_from("<II", raw, off)
        if kind == 6:
            n = struct.unpack_from("<I", raw, off + 20)[0]
            p = raw[off + 28:off + 28 + n]
            if p[11] == 65:
                yield chr(p[8]), p[10], p[64:]
        off += length


def events():
    d = P.Decoder()
    return [e for way, ep, data in panel_packets() if way == "C" and ep == 0x81 and data
            for e in d.feed(data)]


def test_every_control_is_decoded_from_the_capture():
    ev = events()
    assert {e.control for e in ev if isinstance(e, P.Turn)} == set(P.KNOBS + P.RINGS)
    assert {e.control for e in ev if isinstance(e, P.Roll)} == set(P.BALLS)
    assert {e.control for e in ev if isinstance(e, P.Key)} == set(P.BUTTONS)
    assert len(P.BUTTONS) == len(set(P.BUTTONS)) == 52


def test_every_press_has_a_release():
    presses = Counter((e.control, e.pressed) for e in events() if isinstance(e, P.Key))
    for b in P.BUTTONS:
        assert presses[b, True] == presses[b, False] > 0


def test_chords_are_kept_apart():
    d = P.Decoder()
    up, undo = P.BUTTONS.index("SHIFT_UP"), P.BUTTONS.index("UNDO")
    r = lambda *bits: bytes([2]) + sum(1 << b for b in bits).to_bytes(8, "little")
    assert d.feed(r(up)) == [P.Key("SHIFT_UP", True)]
    assert d.feed(r(up, undo)) == [P.Key("UNDO", True)]
    assert d.feed(r(undo)) == [P.Key("SHIFT_UP", False)]
    assert d.release_all() == [P.Key("UNDO", False)]


def test_led_reports_match_what_resolve_sent():
    sent = {data for way, ep, data in panel_packets() if way == "S" and ep == 0x01}
    assert P.led_report([P.KNOWN_LEDS["SHIFT_UP"]]) in sent
    assert P.led_report([P.KNOWN_LEDS["SHIFT_DOWN"]]) in sent
    assert P.led_report([]) in sent and P.CLEAR_OUT_02 in sent


def test_malformed_reports_are_ignored():
    d = P.Decoder()
    for r in (b"", b"\x02", b"\x05\x01", b"\x06" + bytes(5), b"\x7f" + bytes(40)):
        assert d.feed(r) == []


def test_ball_right_and_up_are_positive():
    report = b"\x05" + struct.pack("<9i", -4096, -8192, 0, 0, 0, 4096, 0, 0, 0)
    assert P.Decoder().feed(report) == [P.Roll("LEFT_BALL", 4096, 8192), P.Turn("CENTER_RING", 4096)]
