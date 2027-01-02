"""Basic mode's hints: one line above a page, one at a time, with "Got it"."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import safe_env  # noqa: E402,F401  before kloopy
from tests_support import qt_app  # noqa: E402

from kloopy.devices import MODELS_BY_ID  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402
from kloopy.main_window import MainWindow  # noqa: E402
from kloopy.pages import BASIC, EXPERT  # noqa: E402
from kloopy.profiles import ProfileStore  # noqa: E402


class HintTests(unittest.TestCase):
    def window(self, model="aplus", own=True, mode=BASIC, store=None):
        self.app = qt_app()
        if store is None:
            tmp = tempfile.TemporaryDirectory()
            self.addCleanup(tmp.cleanup)
            store = ProfileStore(base_dir=Path(tmp.name))
        store.update_ui_state(mode=mode)
        win = MainWindow(device=MockPloopyDevice(model=MODELS_BY_ID[model], simulate_custom_firmware=own), store=store)
        self.addCleanup(win.deleteLater)
        win.show()
        self.store = store
        return win

    def test_one_at_a_time_and_never_again(self):
        win = self.window(own=False)
        bar = win.hint_bar
        self.assertFalse(bar.isVisible())  # the Overview has none
        win.show_page("buttons")
        self.assertTrue(bar.isVisible())
        self.assertIn("Keep a left click somewhere. Back and Forward fit well", bar.label.text())
        win.show_page("gestures")  # locked there: nothing about changing one
        if bar.isVisible():
            self.assertNotIn("To change one", bar.label.text())
        win.show_page("buttons")
        self.assertFalse(bar.btn_go.isVisible())
        bar.btn_done.click()
        self.assertIn("need Kloopy's firmware", bar.label.text())  # the page's next one
        self.assertEqual(bar.btn_go.text(), "Show me: Firmware")
        bar.btn_go.click()
        self.assertEqual(win.page, "firmware")
        self.assertFalse(bar.isVisible())
        win.show_page("buttons")
        self.assertFalse(bar.isVisible())
        self.assertEqual(self.store.load_ui_state()["hints_done"], ["left-click", "firmware"])
        again = self.window(own=False, store=self.store)
        again.show_page("buttons")
        self.assertFalse(again.hint_bar.isVisible())

    def test_each_page_has_its_own(self):
        win = self.window()
        win.show_page("buttons")
        win.hint_bar.btn_done.click()
        self.assertFalse(win.hint_bar.isVisible())  # Kloopy's firmware is on it: nothing to install
        win.show_page("gestures")
        self.assertIn("Hold the left wheel and flick the ball. Let go", win.hint_bar.label.text())
        win.show_page("pointer")
        on = win.basic_pointer.chk_accel.isChecked()
        self.assertEqual(win.hint_bar.isVisible(), not on)
        if not on:
            self.assertIn("Pointer acceleration", win.hint_bar.label.text())
            win.basic_pointer.chk_accel.click()  # done what it says: it goes
            win._refresh_canvas_and_summary()
            self.assertFalse(win.hint_bar.isVisible())
        win.show_page("leds")
        self.assertFalse(win.hint_bar.isVisible())

    def test_not_in_expert_mode(self):
        win = self.window()
        win.show_page("buttons")
        self.assertTrue(win.hint_bar.isVisible())
        win.set_ui_mode(EXPERT)
        self.assertFalse(win.hint_bar.isVisible())
        win.set_ui_mode(BASIC)
        win.show_page("buttons")
        self.assertTrue(win.hint_bar.isVisible())

    def test_a_trackball_with_one_button_gets_no_left_click_hint(self):
        win = self.window("nano2")
        win.show_page("buttons")
        self.assertFalse(win.hint_bar.isVisible())


if __name__ == "__main__":
    unittest.main()
