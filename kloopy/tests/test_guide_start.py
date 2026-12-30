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
from tests_support import qt_app, real_remove_login_entry  # noqa: E402

from kloopy import guide_start, hud_apps, hud_settings
from kloopy.devices import MODELS_BY_ID
from kloopy.guide_on_quit import KEEP
from kloopy.hid_device import MockPloopyDevice
from kloopy.main_window import MainWindow
from kloopy.plain_text import QMessageBox
from kloopy.profiles import ProfileStore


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
