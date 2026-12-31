"""Which keyboard layout Windows says is active."""

import sys
import unittest
from unittest import mock

import safe_env  # noqa: E402,F401  before kloopy
from tests_support import qt_app  # noqa: F401  (sets the offscreen platform)

from kloopy import preset_preview  # noqa: E402


class DetectTests(unittest.TestCase):
    def test_the_layout_counts_not_the_language(self):
        import ctypes
        for hkl, us in ((0x04090409, True), (0x04070407, False), (0x04070409, False), (0x04090407, True),
                        (-0x0FFDFBF7, False)):  # 0xF0020409: US-International, with dead keys
            windll = mock.Mock()
            windll.user32.GetKeyboardLayout.return_value = hkl
            with mock.patch.object(sys, "platform", "win32"), mock.patch.object(ctypes, "windll", windll, create=True):
                self.assertIs(preset_preview.detect_us_layout(), us, hex(hkl))


if __name__ == "__main__":
    unittest.main()
