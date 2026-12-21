"""A trackball whose HID path changed (macOS after a flash, GitHub issue #20)."""

import unittest
from unittest import mock

from kloopy import hid_device as h
from kloopy.devices import MODEL_ADEPT, MODEL_APLUS


def _dev(path, model):
    return h.DiscoveredDevice(path=path, model=model, hid_name=model.name, vid=0x5043, pid=0)


class _Opened(Exception):
    pass


class MovedDeviceTests(unittest.TestCase):
    def _connect_path(self, saved, discovered, model=MODEL_APLUS):
        """The path connect() opens, given the saved path and what is plugged in."""
        opened = []

        def fake_open(path):
            opened.append(path)
            raise _Opened()

        dev = h.PloopyDevice(device_path=saved, model=model)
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

    def test_enumeration_error_keeps_the_saved_path(self):
        with mock.patch.object(h, "list_connected_ploopy_devices", side_effect=OSError("boom")):
            self.assertIsNone(h._moved_device("DevSrvsID:1", MODEL_APLUS))


if __name__ == "__main__":
    unittest.main()
