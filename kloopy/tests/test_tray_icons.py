"""Kloopy's own tray icon only shows while the gesture guide's doesn't."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import safe_env  # noqa: E402,F401  before kloopy
from tests_support import qt_app  # noqa: E402
from kloopy import hud, platform_support, tray_icons  # noqa: E402
from kloopy.devices import MODEL_APLUS  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402
from kloopy.main_window import MainWindow  # noqa: E402
from kloopy.profiles import ProfileStore  # noqa: E402


class Icon:
    shown = False

    def isVisible(self):  # noqa: N802
        return self.shown

    def setVisible(self, on):  # noqa: N802
        self.shown = on

    def hide(self):
        self.shown = False


class TrayIconTests(unittest.TestCase):
    def setUp(self):
        self.app = qt_app()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.win = MainWindow(device=MockPloopyDevice(model=MODEL_APLUS), store=ProfileStore(base_dir=Path(tmp.name)))
        self.addCleanup(self.win.deleteLater)
        self.win.tray_icon = Icon()

    def test_when_it_shows(self):
        win = self.win
        with mock.patch.object(tray_icons, "guide_shows_icon", return_value=True) as guide:
            win._watch_guide_icon()
            self.assertFalse(win.tray_icon.shown)
            win.set_close_to_tray(True)  # at once: a hidden window has no other way back
            self.assertTrue(win.tray_icon.shown)
            win.set_close_to_tray(False)
            self.assertFalse(win.tray_icon.shown)
            guide.return_value = False
            win._icon_timer.timeout.emit()
            self.assertTrue(win.tray_icon.shown)
        win._stop_watching_icon()
        self.assertFalse(win._icon_timer.isActive())

    def test_what_counts_as_the_guides_icon(self):
        for running, show, want in ((True, True, True), (True, False, False), (False, True, False)):
            with mock.patch("kloopy.hud_settings_dialog.guide_running", return_value=running), \
                    mock.patch.object(hud, "load_settings", return_value=hud.HudSettings(show_icon=show)):
                self.assertEqual(tray_icons.guide_shows_icon(), want)
        with mock.patch.object(hud, "load_settings", side_effect=OSError):
            self.assertFalse(tray_icons.guide_shows_icon())

    def test_the_command(self):
        """One word, so that a name can't be taken for an option."""
        self.assertEqual(platform_support.switch_profile_command("--hud.json")[-1], "--switch-profile=--hud.json")

    def test_starting_kloopy_with_it(self):
        """app.py hands it to a running Kloopy, or does it once the new window is there."""
        from kloopy import app

        win = mock.Mock(tray_icon=None)
        with mock.patch("PyQt6.QtWidgets.QApplication", return_value=mock.Mock(exec=lambda: self.app.processEvents() or 0)), \
                mock.patch("kloopy.main_window.MainWindow", return_value=win), mock.patch("kloopy.wheel_guard.install"), \
                mock.patch("kloopy.log_pane.setup_file_logging"), mock.patch("kloopy.platform_support.windows_mark_running"), \
                mock.patch.object(ProfileStore, "load_ui_state", return_value={"mode": "basic"}), \
                mock.patch.object(app, "ProfileStore", ProfileStore), mock.patch.object(sys, "excepthook"), \
                mock.patch("kloopy.single_window.claim", return_value=None) as claim:
            self.assertEqual(app.main(["--switch-profile=Desk.json"]), 0)
            self.assertEqual(claim.call_args[0][1], "Desk.json")
            win.switch_profile.assert_not_called()
            claim.return_value = mock.Mock()
            self.assertEqual(app.main(["--tray", "--switch-profile=Desk.json"]), 0)
            win.switch_profile.assert_called_once_with("Desk.json")
            win.show.assert_called_once()
            app.main([])
            win.switch_profile.assert_called_once()


if __name__ == "__main__":
    unittest.main()
