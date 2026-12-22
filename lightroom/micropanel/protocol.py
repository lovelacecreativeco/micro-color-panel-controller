"""Wire format of the Micro Color Panel, decoded from data/davinci_interaction_capture.pcapng.

Input reports (interrupt IN):
  0x02  8 bytes   button bitmap, little endian; bit n = BUTTONS[n]
  0x05  9 x int32 relative motion: (x, y, ring) for the left, centre, right trackball
  0x06 16 x int32 relative motion of the 12 knobs, left to right (last 4 unused)
Output / feature reports:
  0x04  OUT      6-byte bitmap of indicator LEDs
  0x03  FEATURE  backlight: [brightness, brightness]
  0x0a  FEATURE  [1] host-present; Resolve repeats it about every 30 s
  0x08  FEATURE  (read) [charging, battery percent]

Everything here is pure data in / data out so it can be tested against the capture.
"""

import struct
from dataclasses import dataclass

VENDOR_ID = 0x1EDB
PRODUCT_ID = 0xDA0F

KNOBS = [
    "Y_LIFT", "Y_GAMMA", "Y_GAIN", "CONTRAST",
    "PIVOT", "MID_DETAIL", "COLOR_BOOST", "SHADOWS",
    "HIGHLIGHTS", "SATURATION", "HUE", "LUM_MIX",
]
SIDES = ["LEFT", "CENTER", "RIGHT"]

# Bit order of report 0x02: knob pushes first, then the 40 keys.
BUTTONS = [k + "_PUSH" for k in KNOBS] + [
    "AUTO_COLOR", "OFFSET", "COPY", "PASTE", "UNDO", "REDO", "DELETE", "RESET",
    "BYPASS", "DISABLE", "USER", "LOOP", "SHIFT_UP", "SHIFT_DOWN",
    "PLAY_STILL", "WIPE_STILL", "GRAB_STILL",
    "H_LITE", "VIEWER", "CURSOR", "SELECT",
    "RESET_LIFT", "RESET_GAMMA", "RESET_GAIN",
    "ADD_NODE", "ADD_WINDOW", "ADD_KEYFRM",
    "PREV_STILL", "NEXT_STILL", "PREV_KEYFRM", "NEXT_KEYFRM",
    "PREV_NODE", "NEXT_NODE", "PREV_FRAME", "NEXT_FRAME",
    "PREV_CLIP", "NEXT_CLIP", "PLAY_REVERSE", "PLAY_FORWARD", "STOP",
]
RINGS = [s + "_RING" for s in SIDES]
BALLS = [s + "_BALL" for s in SIDES]

LED_COUNT = 48
# Only these two are visible in the capture. The rest are found with the LED
# finder in the editor and stored in the user's settings.
KNOWN_LEDS = {"SHIFT_UP": 4, "SHIFT_DOWN": 5}


@dataclass(frozen=True)
class Turn:
    control: str
    delta: int


@dataclass(frozen=True)
class Roll:
    """dx > 0 is right, dy > 0 is up (away from you)."""
    control: str
    dx: int
    dy: int


@dataclass(frozen=True)
class Key:
    control: str
    pressed: bool


class Decoder:
    """Turns raw reports into events. Holds only the previous button bitmap."""

    def __init__(self):
        self._buttons = 0

    def feed(self, report):
        report = bytes(report)
        if not report:
            return []
        rid, body = report[0], report[1:]
        if rid == 0x02 and len(body) >= 8:
            return self._keys(int.from_bytes(body[:8], "little"))
        if rid == 0x05 and len(body) >= 36:
            events = []
            v = struct.unpack_from("<9i", body)
            for i in range(3):
                x, y, ring = v[i * 3:i * 3 + 3]
                if x or y:
                    # The panel counts left and down as positive.
                    events.append(Roll(BALLS[i], -x, -y))
                if ring:
                    events.append(Turn(RINGS[i], ring))
            return events
        if rid == 0x06 and len(body) >= 48:
            v = struct.unpack_from("<12i", body)
            return [Turn(KNOBS[i], d) for i, d in enumerate(v) if d]
        return []

    def release_all(self):
        """Synthesize key-ups, for when the panel goes away mid-press."""
        return self._keys(0)

    def _keys(self, state):
        changed, self._buttons = state ^ self._buttons, state
        return [Key(name, bool(state >> bit & 1))
                for bit, name in enumerate(BUTTONS) if changed >> bit & 1]


def led_report(bits):
    mask = 0
    for b in bits:
        if 0 <= b < LED_COUNT:
            mask |= 1 << b
    return bytes([0x04]) + mask.to_bytes(6, "little")


def backlight_report(level):
    level = max(0, min(255, int(level)))
    return bytes([0x03, level, level])


HOST_PRESENT = bytes([0x0A, 0x01])
CLEAR_OUT_02 = bytes([0x02]) + bytes(8)
