"""The question before the gesture guide's first start, and when the background process is started or leaves the
login programs."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from tests_support import qt_app, real_remove_login_entry  # noqa: E402

from kloopy import guide_start, hud_apps, hud_settings
from kloopy.devices import MODELS_BY_ID
from kloopy.guide_on_quit import KEEP
from kloopy.hid_device import MockPloopyDevice
from kloopy.main_window import MainWindow
from kloopy.plain_text import QMessageBox
from kloopy.profiles import ProfileStore
from kloopy.settings_page import SettingsPage


class WhereItWorksTests(unittest.TestCase):
    def test_kde_on_wayland_macos_and_windows(self):
        for wayland, desktop, works in ((True, "kde", True), (False, "kde", False), (True, "gnome", False),
                                        (False, "windows", True), (False, "macos", True)):
            with mock.patch("kloopy.platform_support.wayland_session", return_value=wayland), \
                    mock.patch("kloopy.platform_support.desktop", return_value=desktop):
                self.assertEqual(guide_start.can_switch_here(), works)


class GuideStartTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = qt_app()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.patch("kloopy.hud_settings.settings_path", lambda: self.dir / "hud.json")
        self.patch("kloopy.hud_apps.rules_path", lambda: self.dir / "app_layers.json")
        self.patch("kloopy.platform_support.has_screen", return_value=True)
        self.here = self.patch("kloopy.guide_start.can_switch_here", return_value=True)
        self.running = self.patch("kloopy.hud_settings_dialog.guide_running", return_value=False)
        self.start = self.patch("kloopy.platform_support.start_detached")
        self.login = self.patch("kloopy.platform_support.autostart_enabled", return_value=True)
        self.set_login = self.patch("kloopy.platform_support.set_autostart")
        self.patch("kloopy.guide_start.remove_login_entry", real_remove_login_entry)
        self.store = ProfileStore(base_dir=self.dir / "cfg")

    def patch(self, name, *a, **kw):
        p = mock.patch(name, *a, **kw)
        self.addCleanup(p.stop)
        return p.start()

    def window(self):
        win = MainWindow(device=MockPloopyDevice(model=MODELS_BY_ID["aplus"]), store=self.store)
        win.set_guide_on_quit(KEEP)
        self.addCleanup(win.close)
        win._maybe_start_guide()  # an offline preview doesn't
        return win

    def rules(self, **kw):
        hud_apps.save_rules(hud_apps.AppRules({"tool": 1}, 0, **kw))

    def enabled(self):
        return hud_settings.load_settings().enabled

    def test_yes(self):
        win = self.window()
        self.assertFalse(win.guide_offer.isHidden())
        self.start.assert_not_called()
        win.guide_offer.btn_yes.click()
        self.start.assert_called_once()
        self.assertTrue(win.guide_offer.isHidden() and self.enabled())
        self.assertTrue(self.window().guide_offer.isHidden())
        self.assertEqual(self.start.call_count, 2)  # the next time by itself

    def test_no(self):
        self.window().guide_offer.btn_no.click()
        self.assertFalse(self.enabled())
        self.assertTrue(self.window().guide_offer.isHidden())
        self.start.assert_not_called()

    def test_closed_without_an_answer(self):
        win = self.window()
        win.guide_offer.btn_close.click()
        self.assertTrue(win.guide_offer.isHidden())
        self.assertFalse((self.dir / "hud.json").exists())
        self.start.assert_not_called()
        self.assertFalse(self.window().guide_offer.isHidden())

    def test_who_has_the_file_is_not_asked(self):
        for on in (True, False):
            guide_start.choose_guide(on)
            self.start.reset_mock()
            self.assertTrue(self.window().guide_offer.isHidden())
            self.assertEqual((self.start.called, self.enabled()), (on, on))

    def test_started_by_hand(self):
        self.running.return_value = True
        self.assertTrue(self.window().guide_offer.isHidden())

    def test_programs_before_the_answer(self):
        self.rules()
        win = self.window()
        self.start.assert_called_once()
        self.assertFalse(self.enabled())  # no ring yet
        self.assertFalse(win.guide_offer.isHidden())
        win.guide_offer.btn_close.click()
        self.running.return_value = True
        win = self.window()
        self.assertFalse(win.guide_offer.isHidden())
        win.guide_offer.btn_no.click()
        self.assertTrue(self.window().guide_offer.isHidden())

    def test_answered_elsewhere(self):
        win = self.window()
        win._set_guide(True)
        self.assertTrue(win.guide_offer.isHidden())
        self.assertTrue(win.custom_fw_panel.chk_guide.isChecked())

    def test_the_check_box_is_off_until_somebody_said_yes(self):
        win = self.window()
        win.show_page("gestures")
        self.assertFalse(win.custom_fw_panel.chk_guide.isChecked())

    def test_the_login_entry(self):
        win = self.window()
        win._set_guide(True)
        self.set_login.assert_not_called()
        self.rules()
        win._set_guide(False)
        self.set_login.assert_not_called()  # still needed for the programs
        self.rules(on=False)
        win._set_guide(False)
        self.set_login.assert_called_once_with(False)

    def test_rules_from_another_computer(self):
        """A copied settings folder on GNOME, X11, Windows or macOS: nothing runs for rules that can't work."""
        self.here.return_value = False
        self.rules()
        guide_start.choose_guide(False)
        self.assertFalse(guide_start.hud_wanted())
        self.window()
        self.start.assert_not_called()
        guide_start.settle()
        self.set_login.assert_called_with(False)
        guide_start.choose_guide(True)
        texts = []
        with mock.patch.object(QMessageBox, "exec", lambda box: texts.append(box.informativeText())):
            self.window()._ask_about_guide()
        self.assertNotIn("programs", texts[0])

    def test_login_box_in_the_settings(self):
        self.login.return_value = False
        win = self.window()

        def box():
            dlg = SettingsPage(win)
            self.addCleanup(dlg.deleteLater)
            return dlg.chk_login

        self.assertFalse(box().isEnabled())  # nobody has said yes to the guide
        self.rules()
        chk = box()
        self.assertTrue(chk.isEnabled())
        self.set_login.side_effect = lambda on: setattr(self.login, "return_value", on)
        chk.click()
        self.assertTrue(chk.isChecked() and box().isChecked())
        self.assertFalse(self.enabled())  # no ring at the next login
        self.set_login.side_effect = OSError("no")
        with mock.patch.object(win, "_warn") as warn:
            chk.click()
        warn.assert_called_once()
        self.assertTrue(chk.isChecked())

    def test_question_on_quitting_fits(self):
        win = self.window()
        texts = []

        def shown(box):
            texts.append(f"{box.text()} {box.informativeText()}")

        with mock.patch.object(QMessageBox, "exec", shown):
            guide_start.choose_guide(True)
            win._ask_about_guide()
            self.rules()
            win._ask_about_guide()
            guide_start.choose_guide(False)
            win._ask_about_guide()
        self.assertNotIn("programs", texts[0])
        self.assertIn("gestures on the screen and switches the layers", texts[1])
        self.assertNotIn("gesture", texts[2])


if __name__ == "__main__":
    unittest.main()
