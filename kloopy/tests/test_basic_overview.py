"""Basic mode's Overview page, its layer tabs and its plain words (overview_page.py, basic_words.py)."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from tests_support import qt_app  # noqa: E402

from kloopy import basic_words  # noqa: E402
from kloopy.basic_ui import basic_button_label, basic_name  # noqa: E402
from kloopy.devices import MODELS_BY_ID  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402
from kloopy.main_window import MainWindow  # noqa: E402
from kloopy.pages import BASIC, EXPERT  # noqa: E402
from kloopy.profiles import ProfileStore  # noqa: E402


class OverviewTests(unittest.TestCase):
    def setUp(self):
        self.app = qt_app()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

    def window(self, mode=BASIC, model="aplus", custom=True, **kw):
        store = ProfileStore(base_dir=self.base)
        store.update_ui_state(mode=mode)
        dev = MockPloopyDevice(model=MODELS_BY_ID[model], simulate_custom_firmware=custom, **kw)
        win = MainWindow(device=dev, store=store)
        self.addCleanup(lambda: (win.custom_fw_panel.mark_saved(), win.close()))
        return win

    def rows(self, win):
        return [b.text() for b in win.start_page.rows]

    def test_basic_mode_opens_with_the_overview_and_expert_mode_has_none(self):
        win = self.window()
        self.assertEqual(win.page, "overview")
        self.assertEqual(win.nav.item(win.nav.row(win._nav_items["overview"])).text(), "Overview")
        self.assertLess(win.nav.row(win._nav_items["overview"]), win.nav.row(win._nav_items["buttons"]))
        win.set_ui_mode(EXPERT)
        self.assertEqual(win.page, "buttons")
        self.assertTrue(win._nav_items["overview"].isHidden())
        self.assertEqual(self.window(EXPERT).page, "buttons")

    def test_it_says_what_every_button_and_wheel_does(self):
        win = self.window()
        self.assertEqual(win.start_page.title.text(), "Your Ploopy A+")
        self.assertEqual(self.rows(win), [
            "Left click", "Back", "Forward", "Scroll with the ball", "Right click", "Middle click",
            "Turn: scrolls up and down\nHold: flick the ball for a gesture",
            "Turn: scrolls sideways\nPress: Control layer on / off"])
        self.assertTrue(win.start_page.lbl_layer.isHidden())
        self.assertEqual(win.start_page.lbl_gestures.text(), "Hold the left wheel and flick the ball.")
        self.assertFalse(win.start_page.wheel.isHidden())
        self.assertEqual(win.canvas._selected_col, -1)  # nothing is selected on arrival

    def test_another_layer_says_how_to_get_there_and_back(self):
        win = self.window()
        win.layer_combo.setCurrentIndex(2)
        self.assertEqual(win.start_page.lbl_layer.text(),
                         "Control layer. Get here: press the right wheel. Back: press a wheel.")
        self.assertEqual(self.rows(win)[1:3], ["Change the pointer speed", "LED brightness"])
        self.assertEqual(self.rows(win)[6], "Turn: changes the volume\nPress: Control layer on / off")
        self.assertTrue(win.start_page.wheel.isHidden())  # no button starts gestures there
        self.assertEqual(win.start_page.lbl_gestures.text(), "No button starts gestures on this layer yet.")

    def test_a_click_leads_to_where_it_is_changed(self):
        win = self.window()
        win.start_page.rows[3].click()
        self.assertEqual((win.page, win.selected_col), ("buttons", 3))
        win.show_page("overview")
        self.assertEqual(win.canvas._selected_col, -1)  # back on the page, nothing is marked in the picture
        win.show_page("buttons")
        self.assertEqual(win.canvas._selected_col, 3)
        win.show_page("overview")
        win.start_page.wheel.directionSelected.emit(6)
        self.assertEqual((win.page, win.custom_fw_panel.selected_gesture), ("gestures", 6))
        win.show_page("overview")
        win._on_button_selected(1)  # a click in the picture
        self.assertEqual((win.page, win.selected_col), ("buttons", 1))
        win.show_page("overview")
        win.start_page.fact_rows[-1][1].click()
        self.assertEqual(win.page, "profiles")

    def test_an_ampersand_in_a_name_is_shown(self):
        win = self.window()
        win._set_layer_name(2, "Cut & Paste")
        win.show_page("overview")
        self.assertEqual(win.start_page.rows[7].text(), "Turn: scrolls sideways\nPress: Cut && Paste layer on / off")
        self.assertIn("Cut & Paste layer on / off", win.start_page.rows[7].accessibleName())
        self.assertEqual(win.canvas._layer_word, "Base")
        win.set_ui_mode(EXPERT)
        self.assertEqual(win.canvas._layer_word, "")

    def test_it_follows_a_change(self):
        win = self.window()
        win.keymap[0][1] = 0x00D3
        win._refresh_canvas_and_summary()
        self.assertEqual(self.rows(win)[1], "Middle click")

    def test_other_trackballs_and_ploopys_firmware(self):
        nano = self.window(model="nano2")
        self.assertEqual(self.rows(nano), ["Scroll with the ball, double tap locks"])
        adept = self.window(model="adept")
        self.assertEqual(len(self.rows(adept)), 6)
        stock = self.window(custom=False)
        self.assertEqual(stock.page, "overview")
        self.assertTrue(stock.start_page.wheel.isHidden())
        self.assertIn("it needs Kloopy's firmware", stock.start_page.lbl_gestures.text())
        self.assertIn("Ploopy's firmware is on it", " ".join(label.text() for label, _b in stock.start_page.fact_rows))

    def test_layers_in_use_add_a_layer_and_the_line_under_the_tabs(self):
        win = self.window()
        win.show()
        win.show_page("buttons")
        bar = win.layer_bar
        shown = lambda: [i for i in range(bar.count()) if bar.isTabVisible(i)]  # noqa: E731
        self.assertEqual(shown(), [0, 2])
        self.assertFalse(win.btn_add_layer.isHidden())
        self.assertEqual(win.lbl_layer_words.text(), "The layer your trackball starts on.")
        win.btn_add_layer.click()
        self.assertEqual((shown(), win.current_layer), ([0, 1, 2], 1))
        self.assertIn("Nothing leads to this layer yet", win.lbl_layer_words.text())
        win.layer_combo.setCurrentIndex(2)
        self.assertEqual(win.lbl_layer_words.text(), "Get here: press the right wheel. Back: press a wheel.")
        self.assertEqual(shown(), [0, 1, 2])  # the added one stays while the window is open
        win.set_ui_mode(EXPERT)
        self.assertEqual(len(shown()), 8)
        self.assertTrue(win.btn_add_layer.isHidden())
        self.assertTrue(win.lbl_layer_words.isHidden())

    def test_no_layer_is_left_to_add(self):
        win = self.window()
        for _ in range(8):
            win.btn_add_layer.click()
        self.assertTrue(win.btn_add_layer.isHidden())
        self.assertEqual(len([i for i in range(8) if win.layer_bar.isTabVisible(i)]), 8)


class WordsTests(unittest.TestCase):
    def setUp(self):
        basic_words.set_layer_names(["Base", "Custom 1", "Control"])
        self.addCleanup(basic_words.set_layer_names, [])

    def test_layer_keys_by_the_layers_name(self):
        self.assertEqual(basic_name(0x5262), "Control layer on / off")
        self.assertEqual(basic_name(0x5222), "Control layer while held")
        self.assertEqual(basic_name(0x5200), "Go to the Base layer")
        self.assertEqual(basic_name(0x5267), "layer 7 on / off")
        self.assertEqual(basic_button_label(0x5262), "Control\non / off")
        self.assertEqual(basic_button_label(0x5225), "Layer 5\nwhile held")

    def test_the_a_plus_setting_keys(self):
        self.assertEqual(basic_name(0x7E41), "Up and down wheel: scroll or arrow keys")
        self.assertEqual(basic_name(0x7E43), "Scroll with the ball: hold, or press once")
        for code in basic_words.SETTING_LABELS:
            self.assertLessEqual(max(len(line) for line in basic_button_label(code).split("\n")), 8, hex(code))

    def test_ways_onto_a_layer(self):
        model = MODELS_BY_ID["adept"]
        keymap = [[0xD1, 0xD4, 0xD5, 0x5221, 0xD2, 0x5262], [1] * 6, [1, 1, 1, 1, 1, 1], [1] * 6]
        self.assertEqual(basic_words.layer_ways(keymap, model, None, 1), ("hold button 4", "let go"))
        self.assertEqual(basic_words.layer_ways(keymap, model, None, 2), ("press button 6", "press button 6"))
        self.assertEqual(basic_words.layer_ways(keymap, model, None, 3), ("", ""))
        for code, into, back in ((0x4104, "hold button 2", "let go"),  # layer-tap: A, and layer 1 while held
                                 (0x5021, "hold button 2", "let go"),  # layer 1 with Ctrl
                                 (0x5281, "press button 2", "it ends with the next press")):  # one-shot
            keymap[0][3], keymap[0][1] = 0xD4, code
            self.assertEqual(basic_words.layer_ways(keymap, model, None, 1), (into, back), hex(code))
            self.assertNotIn("Nothing leads", basic_words.layer_sentence(keymap, model, None, 1))
            self.assertIn("Custom 1 layer", basic_name(code))
        keymap[0][1] = 0xD4
        keymap[2][4] = 0x5203  # from the Control layer on to layer 3: a detour, not put into words
        self.assertEqual(basic_words.layer_sentence(keymap, model, None, 3), "")
        keymap[2][5] = 0xD3  # the way back is gone
        self.assertEqual(basic_words.layer_sentence(keymap, model, None, 2),
                         "Get here: press button 6. Nothing leads back yet.")
        self.assertEqual(basic_words.layer_sentence(keymap, model, None, 0), "The layer your trackball starts on.")


if __name__ == "__main__":
    unittest.main()
