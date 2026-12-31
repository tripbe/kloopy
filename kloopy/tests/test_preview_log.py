"""The log must not say that a preview writes to the trackball."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import main_window as mw
from kloopy.custom_channel import CustomFwConfig, MoreSettings
from kloopy.devices import MODEL_APLUS
from kloopy.flash_settings import changed_parts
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

    def test_settings_are_shown_not_saved(self):
        qt_app()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        win = mw.MainWindow(device=MockPloopyDevice(model=MODEL_APLUS), store=ProfileStore(base_dir=Path(tmp.name)))
        self.addCleanup(win.close)
        for preview, text in ((object(), "Showing the settings."), (None, "Saved the settings on the trackball.")):
            said = []
            win.custom_fw_panel.statusMessage.connect(said.append)
            with mock.patch.object(win, "_preview", preview), mock.patch.object(win, "_report"), \
                    mock.patch.object(win.custom_fw_panel, "configEdited"):
                self.assertTrue(win.custom_fw_panel.push_to_device_and_save())
            win.custom_fw_panel.statusMessage.disconnect(said.append)
            self.assertEqual(said, [text])


class ChangedPartsTests(unittest.TestCase):
    def test_names_what_differs(self):
        old, new = CustomFwConfig(more=MoreSettings()), CustomFwConfig(more=MoreSettings())
        self.assertEqual(changed_parts(old, new), "")
        new.wheels.layers[2].left_mode += 1  # listed with its layer
        self.assertEqual(changed_parts(old, new), "")
        new.more.dragact2_step += 1
        self.assertEqual(changed_parts(old, new), "second drag action, pauses and gesture layers")
        new.leds.brightness = 1
        self.assertEqual(changed_parts(old, new), "LED ring, second drag action, pauses and gesture layers")
        self.assertEqual(changed_parts(None, new), "")


if __name__ == "__main__":
    unittest.main()
