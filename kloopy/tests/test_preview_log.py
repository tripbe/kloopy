"""The log must not say that a preview writes to the trackball."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kloopy import main_window as mw
from kloopy.devices import MODEL_APLUS
from kloopy.hid_device import MockPloopyDevice
from kloopy.profiles import ProfileStore
from tests_support import qt_app


class PreviewLogTests(unittest.TestCase):
    def test_button_map_is_shown_not_written(self):
        qt_app()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        win = mw.MainWindow(device=MockPloopyDevice(model=MODEL_APLUS), store=ProfileStore(base_dir=Path(tmp.name)))
        self.addCleanup(win.close)
        for preview, word in ((object(), "Showing"), (None, "Writing")):
            keys = [list(r) for r in win.keymap]
            keys[0][0] ^= 1
            with mock.patch.object(win, "_preview", preview), mock.patch.object(win, "_log") as log, \
                    mock.patch.object(win, "_refresh_canvas_and_summary"), mock.patch.object(win, "_report"):
                win._write_full_keymap(keys, record_undo=False, hold=False, status_msg="x")
            self.assertTrue(log.call_args_list[0][0][0].startswith(word), log.call_args_list)


if __name__ == "__main__":
    unittest.main()
