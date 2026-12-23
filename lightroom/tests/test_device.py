"""Panel driver against a simulated HID device that replays the capture."""

import sys
import time
import types

import pytest
from conftest import until
from test_protocol import events, panel_packets

from micropanel import device, protocol


class FakeHid:
    """Like Windows, exposes two collections; only the second accepts reports."""

    def __init__(self):
        self.present, self.sent, self.opened = True, [], 0
        self.battery_size = 3
        self.lag = 0          # seconds each message to the panel takes
        self.inbox = [d for way, ep, d in panel_packets() if way == "C" and ep == 0x81 and d]
        fake = self

        class Device:
            def open_path(self, path):
                self.path = path
                fake.opened += 1

            def set_nonblocking(self, _):
                pass

            def read(self, _):
                if not fake.present:
                    raise OSError("read error")
                return list(fake.inbox.pop(0)) if self.path == b"two" and fake.inbox else []

            def _out(self, kind, data):
                if self.path == b"one":
                    return -1
                time.sleep(fake.lag)
                fake.sent.append((kind, bytes(data)))
                return len(data)

            def write(self, d):
                return self._out("out", d)

            def send_feature_report(self, d):
                return self._out("feature", d)

            def get_feature_report(self, _, size):
                if self.path == b"one" or size != fake.battery_size:
                    raise OSError
                return [8, 1, 0x63]

            def close(self):
                fake.opened -= 1

        self.module = types.SimpleNamespace(device=Device, enumerate=lambda v, p: [
            {"product_id": protocol.PRODUCT_ID, "product_string": "", "path": x} for x in (b"one", b"two")
        ] if self.present else [])


@pytest.fixture
def panel(monkeypatch):
    fake = FakeHid()
    monkeypatch.setitem(sys.modules, "hid", fake.module)
    monkeypatch.setattr(device, "KEEPALIVE", 0.2)
    monkeypatch.setattr(device, "RETRY", 0.05)
    got, status = [], []
    p = device.Panel(got.append, status.append, brightness=80)
    p.start()
    yield p, fake, got, status
    p.stop()


def test_stays_off_the_panel_until_wanted_then_replays_everything(panel):
    p, fake, got, status = panel
    assert not fake.sent
    p.wanted.set()
    assert until(lambda: len(got) == len(events()))
    assert got == events()
    assert status[-1] == {"connected": True, "message": "Connected", "battery": 99,
                          "charging": True}
    assert ("feature", protocol.HOST_PRESENT) in fake.sent
    assert until(lambda: ("feature", b"\x03\x50\x50") in fake.sent)
    p.set_leds({4})
    assert until(lambda: ("out", b"\x04\x10\0\0\0\0\0") in fake.sent)
    n = fake.sent.count(("feature", protocol.HOST_PRESENT))
    assert until(lambda: fake.sent.count(("feature", protocol.HOST_PRESENT)) > n + 1)   # keep-alive
    p.wanted.clear()
    assert until(lambda: fake.opened == 0)
    assert fake.sent[-1] == ("feature", b"\x03\0\0")                                      # lights off


def test_unplugging_releases_held_keys_and_reconnects(panel):
    p, fake, got, status = panel
    fake.inbox = [bytes([2]) + (1 << protocol.BUTTONS.index("SHIFT_UP")).to_bytes(8, "little")]
    p.wanted.set()
    assert until(lambda: got)
    fake.present = False
    assert until(lambda: got[-1] == protocol.Key("SHIFT_UP", False))
    assert until(lambda: "not found" in status[-1]["message"])
    fake.present = True
    assert until(lambda: status[-1]["connected"])


def test_slow_messages_to_the_panel_do_not_hold_up_movement(panel):
    """Over Bluetooth each one takes 30-200 ms, sometimes far longer."""
    p, fake, got, status = panel
    fake.inbox = []
    p.wanted.set()
    assert until(lambda: status and status[-1]["connected"] and status[-1]["battery"])
    fake.lag = 0.3
    move = bytes([6]) + (360).to_bytes(4, "little") + bytes(60)
    worst = 0
    for i in range(60):
        if i % 20 == 0:
            p.set_leds({4} if i % 40 else set())
        n, t = len(got), time.monotonic()
        fake.inbox.append(move)
        assert until(lambda: len(got) > n)
        worst = max(worst, time.monotonic() - t)
        time.sleep(0.01)
    fake.lag = 0
    assert worst < 0.15


@pytest.mark.parametrize("size", [3, 64])            # USB accepts only 3, Bluetooth is known to take 64
def test_battery_is_read_at_either_request_size(panel, size):
    p, fake, got, status = panel
    fake.inbox, fake.battery_size = [], size
    p.wanted.set()
    assert until(lambda: status and status[-1]["battery"] == 99)
