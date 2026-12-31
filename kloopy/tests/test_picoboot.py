"""Reading a trackball's flash, against a simulated bootloader."""

import importlib.util
import re
import struct
import unittest
from pathlib import Path
from unittest import mock

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import picoboot as pb


class FakeUsb:
    """Checks each packet as the bootloader would; answers reads from `flash`, 64..n bytes at a time."""

    def __init__(self, flash, part=1500, stop_after=None):
        self.flash, self.part, self.stop_after = flash, part, stop_after
        self.log, self.queue, self.ack, self.closed = [], b"", None, False

    def reset(self):
        self.log.append("reset")

    def write(self, data):
        if self.ack == "out":
            assert len(data) == 1 and not self.queue
            self.ack = None
            return
        assert self.ack is None and len(data) == 32, (self.ack, len(data))
        magic, _token, cmd, size, unused, length = struct.unpack("<IIBBHI", data[:16])
        assert magic == 0x431FD10B and unused == 0
        self.log.append(cmd)
        self.ack = "out" if cmd & 0x80 else "in"
        if cmd == pb.READ:
            addr, n = struct.unpack("<II", data[16:24])
            assert size == 8 and n == length
            self.queue = self.flash[addr - pb.FLASH:addr - pb.FLASH + n]
            if self.stop_after is not None and self.log.count(cmd) > self.stop_after:
                self.queue = self.queue[:100]

    def read(self, n):
        if self.ack == "in":
            self.ack = None
            return b""
        out, self.queue = self.queue[:min(n, self.part)], self.queue[min(n, self.part):]
        return out

    def close(self):
        self.closed = True


class PicobootTests(unittest.TestCase):
    def setUp(self):
        self.flash = bytes(i * 7 & 0xFF for i in range(3 * pb.CHUNK + 256))

    def test_reads_everything(self):
        usb = FakeUsb(self.flash)
        p, seen = pb.Picoboot(usb), []
        p.start()
        self.assertEqual(p.read_flash(len(self.flash), lambda a, b: seen.append((a, b))), self.flash)
        self.assertEqual(seen[-1], (len(self.flash), len(self.flash)))
        p.reboot()
        self.assertEqual(usb.log, ["reset", pb.EXCLUSIVE_ACCESS, pb.EXIT_XIP] + [pb.READ] * 4 + [pb.REBOOT])

    def test_stops_when_the_trackball_or_the_user_does(self):
        p = pb.Picoboot(FakeUsb(self.flash, stop_after=1))
        with self.assertRaisesRegex(pb.PicobootError, "100 of 4096"):
            p.read_flash(len(self.flash))
        with self.assertRaisesRegex(pb.PicobootError, "stopped"):
            pb.Picoboot(FakeUsb(self.flash)).read_flash(len(self.flash), lambda a, b: False)

    def test_only_one_board(self):
        for found, text in (([], "no trackball"), ([1, 2], "more than one")):
            with mock.patch.object(pb, "find", return_value=found), self.assertRaisesRegex(pb.PicobootError, text):
                pb.open_only_one()

    def test_no_command_that_changes_the_flash(self):
        """0x03 erase, 0x05 write, 0x08 exec, 0x09 vectorize must never be in this module."""
        self.assertEqual({pb.EXCLUSIVE_ACCESS, pb.REBOOT, pb.EXIT_XIP, pb.READ}, {0x01, 0x02, 0x06, 0x84})
        used = set(re.findall(r"_command\((\w+)", Path(pb.__file__).read_text(encoding="utf-8")))
        self.assertEqual(used - {"self"}, {"EXCLUSIVE_ACCESS", "EXIT_XIP", "READ", "REBOOT"})

    @unittest.skipUnless(importlib.util.find_spec("usb"), "pyusb is not installed")
    def test_what_goes_over_usb(self):
        """The interface it takes and the reset request, byte for byte (pico-sdk: picoboot_reset)."""
        def end(address):
            e = mock.Mock(bEndpointAddress=address)
            e.read.return_value = b"xy"
            return e

        class Interface(list):
            def __init__(self, number, cls, ends):
                super().__init__(ends)
                self.bInterfaceNumber, self.bInterfaceClass, self.bNumEndpoints = number, cls, len(ends)

        out, in_ = end(0x03), end(0x84)
        dev = mock.Mock()
        dev.get_active_configuration.return_value = [Interface(0, 0x08, [end(0x81), end(0x02)]),
                                                     Interface(1, 0xFF, [out, in_])]
        with mock.patch("usb.util.claim_interface") as claim, mock.patch("usb.util.dispose_resources"), \
                mock.patch("usb.control.get_status", side_effect=[1, 0]):
            usb = pb._PyUsb(dev)
            usb.reset()
            claim.assert_called_once_with(dev, 1)
            usb.write(b"abc")
            self.assertEqual(usb.read(2), b"xy")
            usb.close()
        self.assertEqual(dev.ctrl_transfer.call_args[0][:4], (0x41, 0x41, 0, 1))
        in_.clear_halt.assert_called_once()
        out.clear_halt.assert_not_called()
        self.assertEqual(out.write.call_args[0][0], b"abc")


if __name__ == "__main__":
    unittest.main()
