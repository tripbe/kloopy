"""A trackball whose HID path changed (macOS after a flash, GitHub issue #20)."""

import unittest
from unittest import mock

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import hid_device as h
from kloopy.devices import MODEL_ADEPT, MODEL_APLUS


def _dev(path, model, serial=""):
    return h.DiscoveredDevice(path=path, model=model, hid_name=model.name, vid=0x5043, pid=0, serial=serial)


class _Opened(Exception):
    pass


class MovedDeviceTests(unittest.TestCase):
    def _connect_path(self, saved, discovered, model=MODEL_APLUS, serial=""):
        """The path connect() opens, given the saved path and what is plugged in."""
        opened = []

        def fake_open(path):
            opened.append(path)
            raise _Opened()

        dev = h.PloopyDevice(device_path=saved, model=model)
        dev._serial = serial
        with mock.patch.object(h, "list_connected_ploopy_devices", return_value=discovered), \
                mock.patch.object(h, "_open_transport", side_effect=fake_open):
            with self.assertRaises(_Opened):
                dev.connect()
        return opened[0]

    def test_follows_the_one_trackball_of_that_model(self):
        got = self._connect_path("DevSrvsID:1245", [
            _dev("DevSrvsID:1394", MODEL_APLUS), _dev("DevSrvsID:900", MODEL_ADEPT)])
        self.assertEqual(got, "DevSrvsID:1394")

    def test_keeps_a_path_that_is_still_there(self):
        got = self._connect_path("/dev/hidraw3", [
            _dev("/dev/hidraw3", MODEL_APLUS), _dev("/dev/hidraw5", MODEL_APLUS)])
        self.assertEqual(got, "/dev/hidraw3")

    def test_does_not_guess_between_two_of_the_same_model(self):
        got = self._connect_path("DevSrvsID:1", [
            _dev("DevSrvsID:2", MODEL_APLUS), _dev("DevSrvsID:3", MODEL_APLUS)])
        self.assertEqual(got, "DevSrvsID:1")

    def test_does_not_switch_to_another_model(self):
        got = self._connect_path("DevSrvsID:1", [_dev("DevSrvsID:2", MODEL_ADEPT)])
        self.assertEqual(got, "DevSrvsID:1")

    def test_finds_the_same_one_among_two(self):
        two = [_dev("DevSrvsID:2", MODEL_APLUS, "B"), _dev("DevSrvsID:3", MODEL_APLUS, "A")]
        self.assertEqual(self._connect_path("DevSrvsID:1", two, serial="A"), "DevSrvsID:3")
        self.assertEqual(self._connect_path("DevSrvsID:2", two, serial="A"), "DevSrvsID:3")  # its path is taken

    def test_never_another_one_instead(self):
        other = [_dev("/dev/hidraw4", MODEL_APLUS, "B")]
        for path in ("/dev/hidraw3", "/dev/hidraw4"):
            dev = h.PloopyDevice(device_path=path, model=MODEL_APLUS)
            dev._serial = "A"
            with mock.patch.object(h, "list_connected_ploopy_devices", return_value=other), \
                    mock.patch.object(h, "_open_transport") as opened:
                with self.assertRaisesRegex(h.HidDeviceError, "another one is"):
                    dev.connect()
            opened.assert_not_called()

    def test_firmware_without_a_serial_number(self):
        self.assertEqual(self._connect_path("DevSrvsID:1", [_dev("DevSrvsID:2", MODEL_APLUS)], serial="A"), "DevSrvsID:2")

    def test_remembers_it(self):
        dev = h.PloopyDevice(device_path="/dev/hidraw3", model=MODEL_APLUS)
        with mock.patch.object(h, "list_connected_ploopy_devices", return_value=[_dev("/dev/hidraw3", MODEL_APLUS, "A")]), \
                mock.patch.object(h, "_open_transport"), mock.patch.object(dev, "_xfer", return_value=bytes(32)):
            dev.connect()
        self.assertEqual(dev._serial, "A")

    def test_where_it_is_plugged_in(self):
        base = "/sys/devices/pci0000:00/0000:00:14.0/usb3/3-1/"
        self.assertEqual(h._usb_port(base + "3-1.1/3-1.1:1.1/0003:5043:81DB.0012"), "3-1.1")
        self.assertEqual(h._usb_port(base + "3-1:1.1/0003:5043:81DB.0012"), "3-1")
        self.assertEqual(h._usb_port("/sys/devices/virtual/misc/uhid/0003:5043:81DB.0012"), "")

    def test_enumeration_error_keeps_the_saved_path(self):
        with mock.patch.object(h, "list_connected_ploopy_devices", side_effect=OSError("boom")):
            self.assertIsNone(h._moved_device("DevSrvsID:1", MODEL_APLUS))


if __name__ == "__main__":
    unittest.main()
