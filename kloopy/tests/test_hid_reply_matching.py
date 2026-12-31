"""Two programs on one trackball: _xfer takes only the reply to its own request.

Every open handle on a trackball receives every report (Windows, macOS, hidraw), so with
Kloopy and kloopy --check (or the HUD) open at once, each one also reads the other's
replies, and the firmware may push event reports (0xEC). Before the fix the first report
after a request was taken as the answer: a foreign 0xFF made a custom A+ look like stock.
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import hid_device as hd  # noqa: E402
from kloopy.custom_channel import (  # noqa: E402
    CMD_CUSTOM_GET_VALUE,
    CUSTOM_MAGIC,
    PLOOPY_CUSTOM_CHANNEL,
    VAL_INFO,
)

EVENT_REPORT = bytes([0xEC, 0x50, 0x01, 0x02]) + bytes(28)  # 0xEC, channel, event, data


def report(*b: int) -> bytes:
    return bytes(b) + bytes(32 - len(b))


class FakeTransport:
    """Hands out queued reports in order; records what was written."""

    def __init__(self, reports):
        self.reports = list(reports)
        self.written = []
        self.reads = 0

    def write(self, payload: bytes) -> int:
        self.written.append(bytes(payload))
        return len(payload)

    def read(self, timeout_s: float):
        if not self.written:
            return None  # they arrive after the request
        self.reads += 1
        return self.reports.pop(0) if self.reports else None

    def drain(self) -> None:  # the interleaved reports arrive after the request
        pass

    def close(self) -> None:
        pass


def device_with(reports, timeout_s=0.2) -> hd.PloopyDevice:
    dev = hd.PloopyDevice(timeout_s=timeout_s)
    dev._t = FakeTransport(reports)
    return dev


INFO_REPLY = report(CMD_CUSTOM_GET_VALUE, PLOOPY_CUSTOM_CHANNEL, VAL_INFO, *CUSTOM_MAGIC, 2)
MATRIX_REPLY_OTHER = report(hd.CMD_GET_KEYBOARD_VALUE, hd.VAL_SWITCH_MATRIX_STATE, 0x01)


class ReplyMatchingTests(unittest.TestCase):
    def test_skips_foreign_replies_and_event_reports(self):
        foreign_unhandled = report(0xFF, 0x51, 0x01)  # another program's probe of channel 0x51
        dev = device_with([MATRIX_REPLY_OTHER, foreign_unhandled, EVENT_REPORT, INFO_REPLY])
        resp = dev.xfer(CMD_CUSTOM_GET_VALUE, PLOOPY_CUSTOM_CHANNEL, VAL_INFO)
        self.assertEqual(resp, INFO_REPLY)
        self.assertEqual(dev._t.reads, 4)

    def test_events_waiting_before_a_command_are_kept(self):
        """The old replies waiting there are dropped, the gesture events go to who listens."""
        class Waiting(FakeTransport):
            def read(self, timeout_s):
                if not self.written and self.reports[0] == INFO_REPLY:
                    return None  # not asked for yet
                return self.reports.pop(0)

        dev = device_with([])
        dev._t, seen = Waiting([MATRIX_REPLY_OTHER, EVENT_REPORT, INFO_REPLY]), []
        dev.on_event = seen.append
        self.assertEqual(dev.xfer(CMD_CUSTOM_GET_VALUE, PLOOPY_CUSTOM_CHANNEL, VAL_INFO), INFO_REPLY)
        self.assertEqual(seen, [EVENT_REPORT])

    def test_foreign_ff_is_not_a_refusal(self):
        """The original bug: a refusal meant for another program made custom firmware look stock."""
        dev = device_with([report(0xFF), report(0xFF, hd.VAL_SWITCH_MATRIX_STATE), INFO_REPLY])
        self.assertEqual(dev.xfer(CMD_CUSTOM_GET_VALUE, PLOOPY_CUSTOM_CHANNEL, VAL_INFO), INFO_REPLY)

    def test_own_refusal_still_raises(self):
        """Stock firmware refuses the custom channel: 0xFF with our channel and value id echoed."""
        dev = device_with([EVENT_REPORT, report(0xFF, PLOOPY_CUSTOM_CHANNEL, VAL_INFO)])
        with self.assertRaisesRegex(hd.HidDeviceError, "rejected"):
            dev.xfer(CMD_CUSTOM_GET_VALUE, PLOOPY_CUSTOM_CHANNEL, VAL_INFO)

    def test_same_command_other_arguments_is_skipped(self):
        theirs = report(hd.CMD_DYNAMIC_KEYMAP_GET_KEYCODE, 1, 0, 3, 0x00, 0xD2)
        ours = report(hd.CMD_DYNAMIC_KEYMAP_GET_KEYCODE, 0, 0, 3, 0x00, 0xD1)
        dev = device_with([theirs, ours])
        self.assertEqual(dev.get_keycode(0, 3), 0x00D1)

    def test_commands_without_echo(self):
        dev = device_with([report(0xFF), MATRIX_REPLY_OTHER, report(hd.CMD_GET_PROTOCOL_VERSION, 0, 13)])
        resp = dev.xfer(hd.CMD_GET_PROTOCOL_VERSION)
        self.assertEqual((resp[1] << 8) | resp[2], 13)

    def test_timeout_when_only_foreign_reports_arrive(self):
        dev = device_with([MATRIX_REPLY_OTHER, EVENT_REPORT], timeout_s=0.05)
        with self.assertRaisesRegex(hd.HidDeviceError, "Timed out"):
            dev.xfer(CMD_CUSTOM_GET_VALUE, PLOOPY_CUSTOM_CHANNEL, VAL_INFO)

    def test_event_reports_go_to_on_event(self):
        """The HUD sets on_event; events arriving during a command must reach it, not be lost."""
        dev = device_with([EVENT_REPORT, MATRIX_REPLY_OTHER, EVENT_REPORT, INFO_REPLY])
        got = []
        dev.on_event = got.append
        self.assertEqual(dev.xfer(CMD_CUSTOM_GET_VALUE, PLOOPY_CUSTOM_CHANNEL, VAL_INFO), INFO_REPLY)
        self.assertEqual(got, [EVENT_REPORT, EVENT_REPORT])
        self.assertTrue(hd.is_event_report(EVENT_REPORT))
        self.assertFalse(hd.is_event_report(report(0xEC, 0x51)))

    def test_verdicts(self):
        v = hd.reply_verdict
        self.assertEqual(v(0x08, (0x50, 0x01), report(0x08, 0x50, 0x01)), hd.REPLY_OK)
        self.assertEqual(v(0x08, (0x50, 0x01), report(0x08, 0x50, 0x02)), hd.REPLY_FOREIGN)
        self.assertEqual(v(0x08, (0x50, 0x01), report(0xFF, 0x50, 0x01)), hd.REPLY_REJECTED)
        self.assertEqual(v(0x08, (0x50, 0x01), report(0xEC, 0x50, 0x01)), hd.REPLY_FOREIGN)
        self.assertEqual(v(0x01, (), report(0xFF)), hd.REPLY_FOREIGN)
        self.assertEqual(v(0x01, (), b""), hd.REPLY_FOREIGN)
        # macro buffer: offset and size echoed
        self.assertEqual(v(0x0E, (0, 28, 28), report(0x0E, 0, 28, 28, 1, 2)), hd.REPLY_OK)
        self.assertEqual(v(0x0E, (0, 28, 28), report(0x0E, 0, 0, 28, 1, 2)), hd.REPLY_FOREIGN)
        # button map buffer: the same (id_dynamic_keymap_get_buffer in QMK's via.c)
        self.assertEqual(v(0x12, (0, 28, 28), report(0x12, 0, 28, 28, 1, 2)), hd.REPLY_OK)
        self.assertEqual(v(0x12, (0, 28, 28), report(0x12, 0, 0, 28, 1, 2)), hd.REPLY_FOREIGN)


if __name__ == "__main__":
    unittest.main()
