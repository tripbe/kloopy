"""Transparent buttons show the action underneath, greyed out; only the display changes."""

import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PyQt6.QtGui import QColor  # noqa: E402

import safe_env  # noqa: E402,F401  before kloopy
import test_trackball_info  # noqa: E402
from kloopy import pages  # noqa: E402
from kloopy.canvas import INHERITED, contrast, faded  # noqa: E402
from kloopy.devices import MODEL_APLUS, key_in_effect, names_in_effect  # noqa: E402

T, LEFT, RIGHT, BACK = 0x0001, 0x00D1, 0x00D2, 0x00D4


class KeyInEffectTests(unittest.TestCase):
    ROWS = [[RIGHT, T, LEFT], [BACK, BACK, T], [T, T, 0]]

    def test_layer_0_lies_underneath_not_the_layer_number_below(self):
        self.assertEqual(key_in_effect(self.ROWS, 2, 0), (RIGHT, 0))
        self.assertEqual(key_in_effect(self.ROWS, 1, 0), (BACK, 1))
        self.assertEqual(key_in_effect(self.ROWS, 1, 2), (LEFT, 0))
        self.assertEqual(key_in_effect(self.ROWS, 2, 2), (0, 2))  # "nothing" is an action of its own

    def test_nothing_below_layer_0(self):
        self.assertEqual(key_in_effect(self.ROWS, 0, 1), (0, 0))
        self.assertEqual(key_in_effect(self.ROWS, 2, 1), (0, 0))

    def test_older_left_hand_setting_keeps_layer_1_on(self):
        self.assertEqual(key_in_effect(self.ROWS, 2, 0, base=1), (BACK, 1))
        self.assertEqual(key_in_effect([[RIGHT], [T], [T]], 2, 0, base=1), (RIGHT, 0))
        self.assertEqual(key_in_effect(self.ROWS, 0, 0, base=1), (RIGHT, 0))

    def test_names_come_from_the_same_layer(self):
        names = {0: {RIGHT: "Menu"}, 1: {BACK: "One back"}}
        self.assertEqual(names_in_effect(self.ROWS, 2, names), {0: "Menu"})
        self.assertEqual(names_in_effect(self.ROWS, 2, names, base=1), {0: "One back", 1: "One back"})


class FadedTests(unittest.TestCase):
    def test_grey_stays_readable(self):
        for text, fill in (("#e2e8f0", "#303540"), ("#1e293b", "#f8fafc"), ("#052e16", "#22c55e"),
                           ("#38bdf8", "#2b303a"), ("#0369a1", "#d6dde8"), ("#f8fafc", "#3a5c7c")):
            c = faded(QColor(text), QColor(fill))
            self.assertGreaterEqual(contrast(c, QColor(fill)), 4.5, (text, fill))


class WindowTests(test_trackball_info.WindowTests):
    """Only the helpers of that class are used."""

    MAIN = {"layer_gestures": True}

    def setUp(self):
        super().setUp()
        self.plug(MODEL_APLUS)
        self.win.keymap[0][0], self.win.keymap[1][0], self.win.keymap[2][0] = RIGHT, BACK, T
        self.win.set_ui_mode(pages.EXPERT)
        self.show_layer(2)

    def show_layer(self, layer):
        self.win.layer_combo.setCurrentIndex(layer)
        self.win.selected_col = 0
        self.win._refresh_canvas_and_summary()
        self.win.canvas.grab()

    def test_the_picture_and_the_words(self):
        before = [list(r) for r in self.win.keymap]
        c = self.win.canvas
        self.assertTrue(c.is_inherited(0))
        self.assertEqual((c._keycodes[0], c._below[0]), (T, RIGHT))
        said = "Transparent: does what layer 0 has here, "
        self.assertIn(said, self.win._button_tooltip(0))
        self.assertIn(said, self.win.selection_summary.text())
        self.win.set_ui_mode(pages.BASIC)
        self.assertIn(said, self.win.selection_summary.text())
        self.assertEqual(self.win.keymap, before)
        self.assertEqual(self.win._effective_keycode(2, 0), (RIGHT, 0))  # the log's words too

    def test_own_names(self):
        self.win.layer_action_names = {0: {RIGHT: "Menu"}, 1: {BACK: "One back"}}
        self.show_layer(2)
        self.assertEqual(self.win.canvas._button_names.get(0), "Menu")
        self.assertIn("Menu", self.win._button_tooltip(0))

    def test_layer_0(self):
        self.win.keymap[0][0] = T
        self.show_layer(0)
        self.assertFalse(self.win.canvas.is_inherited(0))
        self.assertIn("does nothing", self.win._button_tooltip(0))

    def test_overview(self):
        self.win._refresh_overview()
        self.assertEqual(self.win.overview.item(0, 2).text(), f"{INHERITED} Right Click")
        self.assertEqual(self.win.overview.item(0, 1).text().split(" (")[0], "Back")

    def test_wheel_turning(self):
        self.win._wheel_as_on_base(2, "left")  # both turn the volume there from the start
        self.show_layer(2)
        self.assertEqual(self.win.canvas._turn_below, {6})
        rows = self.win._overview_wheel_rows()
        self.assertTrue(rows[0][1][2].startswith(INHERITED))
        self.assertFalse(rows[1][1][2].startswith(INHERITED))

    def test_gestures(self):
        first = self.win.model.gesture_cells_col
        self.win.keymap[2][first], self.win.keymap[2][first + 1] = T, BACK
        self.show_layer(2)
        inherited = self.win.custom_fw_panel.compass._inherited
        self.assertIn(0, inherited)
        self.assertNotIn(1, inherited)
        self.assertIn("transparent: from layer 0", self.win.custom_fw_panel.lbl_gest_pick.text())


for _name in [n for n in dir(test_trackball_info.WindowTests) if n.startswith("test_")]:
    if _name not in WindowTests.__dict__:
        setattr(WindowTests, _name, None)  # they run in their own file

if __name__ == "__main__":
    unittest.main()
