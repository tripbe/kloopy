"""Basic mode asks before the only left click or a layer's last way back is replaced."""

import unittest

import safe_env  # noqa: F401  before kloopy
from test_saving import Base

from kloopy.pages import BASIC, EXPERT
from kloopy.plain_text import QMessageBox

YES, NO = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No


class GuardRailTests(Base):
    def setUp(self):
        super().setUp()
        self.win.set_ui_mode(BASIC)
        self.win.show_page("buttons")

    def put(self, layer, col, code):
        self.win.layer_combo.setCurrentIndex(layer)
        self.win._on_button_selected(col)
        self.win._apply_keycode_to_selected(code)

    def test_the_only_left_click(self):
        self.answers = [NO]
        self.put(0, 0, 0x00D4)
        self.assertEqual(self.win.keymap[0][0], 0x00D1)
        self.assertIn("This is your only left click", self.asked[0][1])
        self.answers = [YES]
        self.put(0, 0, 0x00D4)
        self.assertEqual(self.win.keymap[0][0], 0x00D4)

    def test_a_second_left_click_makes_it_fine(self):
        self.put(0, 1, 0x00D1)
        self.put(0, 0, 0x00D4)
        self.assertEqual((self.win.keymap[0][0], self.asked), (0x00D4, []))

    def test_the_last_way_back_from_a_layer(self):
        self.put(2, 6, 0x0004)  # one of the two wheel presses that leave the Control layer: the other is left
        self.assertEqual(self.asked, [])
        self.answers = [NO]
        self.put(2, 7, 0x0004)
        self.assertEqual(self.win.keymap[2][7], 0x5262)
        self.assertIn("only way back from the Control layer", self.asked[0][1])

    def test_a_way_in_without_a_way_back_has_its_own_words(self):
        self.answers = [NO]
        self.put(0, 5, 0x5204)  # go to layer 4, where nothing is
        self.assertEqual(self.win.keymap[0][5], 0x00D3)
        self.assertIn("It leads to the", self.asked[0][1])
        self.assertIn("nothing there leads back", self.asked[0][1])
        self.assertNotIn("only way back", self.asked[0][1])

    def test_the_menu_and_a_drop_on_another_page_ask_too(self):
        self.answers = [NO, NO]
        self.win._write_guarded(0, 0, 0)  # the menu's "Nothing"
        self.win.show_page("leds")
        self.win._on_keycode_dropped(0, 0x00D4)
        self.assertEqual((self.win.keymap[0][0], len(self.asked)), (0x00D1, 2))
        from kloopy import button_menu
        import inspect
        self.assertNotIn("_write_single_keycode", inspect.getsource(button_menu))

    def test_a_left_click_in_a_tap_hold_slot_counts(self):
        slots = self.win._taphold_slots()
        if not slots:
            self.skipTest("this firmware has no tap/hold slots")
        slots[0].tap = 0x00D1
        self.put(0, 1, 0x7E4F)  # button 2: tap for a left click
        self.put(0, 0, 0x00D4)  # the plain one may go
        self.assertEqual((self.win.keymap[0][0], self.asked), (0x00D4, []))
        self.answers = [NO]
        self.put(0, 1, 0x0004)
        self.assertIn("only left click", self.asked[0][1])

    def test_expert_mode_doesnt_ask(self):
        self.win.set_ui_mode(EXPERT)
        self.put(0, 0, 0x00D4)
        self.assertEqual((self.win.keymap[0][0], self.asked), (0x00D4, []))

    def test_other_changes_go_through(self):
        self.put(0, 1, 0x0004)
        self.put(1, 0, 0x00D4)  # another layer's button: the left click of the first layer is still there
        self.assertEqual((self.win.keymap[0][1], self.win.keymap[1][0], self.asked), (0x0004, 0x00D4, []))


if __name__ == "__main__":
    unittest.main()
