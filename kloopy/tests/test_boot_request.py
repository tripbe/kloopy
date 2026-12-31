"""Asking the trackball for its bootloader: no answer is not the old firmware that jumps at once."""

import unittest
from types import SimpleNamespace
from unittest import mock

import safe_env  # noqa: F401  before kloopy
from kloopy import hid_device as hd
from kloopy.devices import MODEL_APLUS
from kloopy.trackball_tools import TrackballToolsMixin


class BootRequestTests(unittest.TestCase):
    def ask(self, xfer):
        dev = hd.PloopyDevice("/dev/none", MODEL_APLUS)
        win = SimpleNamespace(device=dev, _has_custom_fw=True, _release_button_test=lambda: None)
        with mock.patch.object(hd.PloopyDevice, "connected", True, create=True), mock.patch.object(dev, "xfer", xfer), \
                mock.patch.object(dev, "jump_to_bootloader") as jump:
            return TrackballToolsMixin._request_bootloader(win), jump.called

    def test_silence_asks_for_nothing(self):
        self.assertEqual(self.ask(mock.Mock(side_effect=hd.HidDeviceError("no answer"))), ("", False))


if __name__ == "__main__":
    unittest.main()
