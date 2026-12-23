"""Owns the physical panel: connect, read, LEDs, keep-alive, reconnect.

Uses hidapi, so on Windows the stock HID driver stays in place and Resolve keeps
working. (PyUSB, used elsewhere in this repo, would need a WinUSB driver swap.)
"""

import logging
import sys
import threading
import time

from . import protocol

log = logging.getLogger("micropanel.device")

KEEPALIVE = 10.0
BATTERY = 60.0
RETRY = 2.0


def find_paths():
    import hid
    found = []
    for d in hid.enumerate(protocol.VENDOR_ID, 0):
        # Over Bluetooth the product id may differ, so accept the name too.
        if (d["product_id"] == protocol.PRODUCT_ID
                or "micro color panel" in (d.get("product_string") or "").lower()):
            if d["path"] not in found:
                found.append(d["path"])
    return found


class Panel(threading.Thread):
    """Calls on_event(event) and on_status(dict) from its own thread."""

    def __init__(self, on_event, on_status, brightness=100):
        super().__init__(name="panel", daemon=True)
        self.on_event, self.on_status = on_event, on_status
        self.brightness = brightness
        self.wanted = threading.Event()   # set = hold the panel, clear = release it
        self._leds = frozenset()
        self._poke = threading.Event()    # something to send
        self._stopping = threading.Event()
        self._last_error = None

    # Called from other threads; they only leave a note for _control().
    def set_leds(self, bits):
        bits = frozenset(bits)
        if bits != self._leds:
            self._leds = bits
            self._poke.set()

    def set_brightness(self, level):
        self.brightness = level
        self._poke.set()

    def stop(self):
        self._stopping.set()
        self.join(3)

    def run(self):
        while not self._stopping.is_set():
            if not self.wanted.is_set():
                self._status(False, "Released, waiting for Lightroom or the editor")
                self.wanted.wait(0.5)
                continue
            handles = []
            try:
                handles = self._open()
                if handles:
                    self._session(handles)
                else:
                    self._status(False, "Panel not found. Connect it by USB-C or Bluetooth.")
            except ImportError:
                self._status(False, "Python package 'hidapi' is missing. Run start-bridge.cmd.")
            except OSError as e:
                self._status(False, "Panel connection lost: %s" % (e or "read error"))
            finally:
                for h in handles:
                    h.close()
            self._stopping.wait(RETRY)

    def _open(self):
        import hid
        handles, error = [], None
        for path in find_paths():
            h = hid.device()
            try:
                h.open_path(path)
                h.set_nonblocking(True)
                handles.append(h)
            except OSError as e:
                error = e
        if not handles and error:
            raise OSError("found but could not be opened (%s)" % error)
        return handles

    def _session(self, handles):
        """Reads the panel, and nothing else: over Bluetooth every message to it takes
        30-200 ms or more, so _control sends those from a thread with its own handles."""
        decoder = protocol.Decoder()
        # macOS opens a HID device once per process, so there the handles are shared.
        own = [] if sys.platform == "darwin" else self._open()
        ending, failed = threading.Event(), []
        control = threading.Thread(target=self._control, name="panel-control", daemon=True,
                                   args=(own or handles, ending, failed))
        control.start()
        try:
            while self.wanted.is_set() and not self._stopping.is_set():
                if failed:
                    raise failed[0]
                got = False
                for h in handles:
                    data = h.read(128)
                    while data:
                        got = True
                        for event in decoder.feed(data):
                            self.on_event(event)
                        data = h.read(128)
                if not got:
                    time.sleep(0.004)
        finally:
            for event in decoder.release_all():
                self.on_event(event)
            ending.set()
            self._poke.set()
            control.join()
            for h in own:
                h.close()

    def _control(self, handles, ending, failed):
        try:
            self._feature(handles, protocol.HOST_PRESENT)
        except OSError as e:
            failed.append(e)
            return
        log.info("panel connected")
        self._write(handles, protocol.CLEAR_OUT_02, required=False)
        leds = level = None
        beat = time.monotonic()
        checked = None
        while not ending.is_set():
            self._poke.clear()
            try:
                if self._leds != leds:
                    leds = self._leds
                    self._write(handles, protocol.led_report(leds), required=False)
                now = time.monotonic()
                if now - beat > KEEPALIVE:
                    beat = now
                    self._feature(handles, protocol.HOST_PRESENT)
                if checked is None or now - checked > BATTERY:
                    checked = now
                    battery, charging = self._battery(handles)
                    if not ending.is_set():
                        self._status(True, "Connected", battery, charging)
                wanted = self.brightness
                if wanted != level:
                    self._feature(handles, protocol.backlight_report(wanted))
                    level = wanted            # only once it got through
            except OSError as e:
                # A lost panel shows up as a read error; one failed message does not matter.
                log.warning("%s", e)
            self._poke.wait(min(1.0, KEEPALIVE / 2))
        try:
            self._write(handles, protocol.led_report(()), required=False)
            self._feature(handles, protocol.backlight_report(0))
        except OSError:
            pass

    # Windows splits a HID device into one path per top-level collection and only
    # one of them accepts a given report, so try each.
    def _feature(self, handles, data):
        self._try(handles, "send_feature_report", data, True)

    def _write(self, handles, data, required=True):
        self._try(handles, "write", data, required)

    @staticmethod
    def _try(handles, method, data, required):
        for h in handles:
            try:
                if getattr(h, method)(data) >= 0:
                    return
            except OSError:
                pass
        if required:
            raise OSError("report 0x%02x was rejected" % data[0])
        log.warning("report 0x%02x was rejected", data[0])

    @staticmethod
    def _battery(handles):
        # Over USB on Windows only the exact size works; over Bluetooth 64 is known to.
        for size in (3, 64):
            for h in handles:
                try:
                    r = h.get_feature_report(0x08, size)
                    if len(r) >= 3 and r[0] == 0x08 and r[2] <= 100:
                        return r[2], r[1] != 0
                except OSError:
                    pass
        return None, False

    def _status(self, connected, message, battery=None, charging=False):
        key = (connected, message, battery, charging)
        if key != self._last_error:
            self._last_error = key
            self.on_status({"connected": connected, "message": message,
                            "battery": battery, "charging": charging})
