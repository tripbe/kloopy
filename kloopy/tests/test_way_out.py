"""Layers without a way back: finding them, and adding one."""

import os
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from tests_support import qt_app  # noqa: E402
from PyQt6.QtWidgets import QMenu

from kloopy.custom_channel import CustomFwConfig, TapHoldSlot
from kloopy.devices import MODELS_BY_ID, with_gesture_cells
from kloopy.hid_device import MockPloopyDevice
from kloopy.keycodes import parse_keycode as K
from kloopy.main_window import MainWindow
from kloopy.profiles import ProfileStore
from kloopy.way_out import stuck_layers

T = 0x0001
GESTURE = 0x7E44
SLOT_1 = 0x7E4F
PLAIN = MODELS_BY_ID["aplus"]
CELLS = with_gesture_cells(PLAIN)
UP = CELLS.gesture_cells_col + 6
UP_RIGHT = CELLS.gesture_cells_col + 7


def keymap(cells, model=CELLS):
    """Layer 0 full of letters, the rest transparent, plus {(layer, col): keycode name or number}."""
    km = [[K("KC_A")] * model.cols] + [[T] * model.cols for _ in range(7)]
    for (layer, col), code in cells.items():
        km[layer][col] = K(code) if isinstance(code, str) else code
    return km


def full(layer, model=CELLS):
    return {(layer, c): "KC_B" for c in range(model.cols)}


class WayOutTests(unittest.TestCase):
    def stuck(self, cells, cfg=None, model=CELLS):
        return stuck_layers(keymap(cells, model), model, cfg or CustomFwConfig())

    def test_ways_in(self):
        self.assertEqual(self.stuck(full(3)), {})  # nothing leads there
        self.assertEqual(self.stuck({(0, 0): "MO(3)", **full(3)}), {})  # only while held
        self.assertEqual(list(self.stuck({(0, 0): "TO(3)"})), [3])  # the key falls through: TO(3) again
        self.assertEqual(self.stuck({(0, 0): "TG(3)"}), {})  # falls through and toggles it off
        self.assertEqual(list(self.stuck({(0, 0): "TG(3)", (3, 0): "KC_B"})), [3])

    def test_ways_out(self):
        way_in = {(0, 0): "TO(3)", **full(3)}
        self.assertEqual(list(self.stuck(way_in)), [3])
        self.assertEqual(self.stuck({**way_in, (3, 2): "TO(0)"}), {})
        self.assertEqual(self.stuck({**way_in, (3, 2): "TG(3)"}), {})
        self.assertEqual(self.stuck({**way_in, (3, 2): "MO(3)"}), {})  # its release switches 3 off
        self.assertEqual(self.stuck({**way_in, (3, 2): "MO(5)", (5, 4): "TO(0)"}), {})  # held, then out
        self.assertEqual(self.stuck({**way_in, (3, 2): "TO(4)", (4, 1): "TO(0)"}), {})  # a detour
        self.assertEqual(list(self.stuck({**way_in, (3, 2): "TO(4)", **full(4)})), [3, 4])

    def test_gestures_need_a_gesture_button_there(self):
        way_in = {(0, 0): "TO(3)", (0, 1): GESTURE, (0, UP): "TO(0)"}
        self.assertEqual(self.stuck(way_in), {})  # button and gesture both fall through
        covered = {**way_in, (3, 1): "KC_B"}
        self.assertIn("no button there starts gestures", self.stuck(covered)[3])
        self.assertEqual(self.stuck({**covered, (3, 4): GESTURE}), {})
        off = CustomFwConfig()
        off.gestures.enabled = False
        self.assertEqual(list(self.stuck(way_in, off)), [3])

    def test_four_way_gestures_have_no_diagonals(self):
        way_in = {(0, 0): "TO(3)", (0, 1): GESTURE, (0, UP_RIGHT): "TO(0)"}
        four = CustomFwConfig()
        four.gestures.four_way_only = True
        self.assertEqual(self.stuck(way_in), {})
        self.assertEqual(list(self.stuck(way_in, four)), [3])

    def test_a_gesture_can_lead_in(self):
        self.assertEqual(list(self.stuck({(0, 1): GESTURE, (0, UP): "TO(3)", **full(3)})), [3])

    def test_the_older_gesture_table_cant_switch_layers(self):
        cfg = CustomFwConfig()
        cfg.gestures.keycodes[6] = K("TO(0)")
        self.assertEqual(list(self.stuck({(0, 0): "TO(3)", (0, 1): GESTURE}, cfg, PLAIN)), [3])

    def test_tap_hold_slots(self):
        cfg = CustomFwConfig()
        cfg.taphold[0] = TapHoldSlot(tap=K("KC_C"), double_tap=K("TO(0)"))
        self.assertEqual(self.stuck({(0, 0): "TO(3)", (0, 1): SLOT_1}, cfg), {})
        cfg.taphold[0] = TapHoldSlot(tap=K("KC_C"), hold=GESTURE)
        self.assertEqual(self.stuck({(0, 0): "TO(3)", (0, 1): SLOT_1, (0, UP): "TO(0)"}, cfg), {})

    def test_left_handed_base_layer(self):
        cells = {(0, 0): "TO(3)", (3, 1): "TO(1)", (1, 0): "TO(3)"}
        self.assertEqual(list(self.stuck({**full(1), **cells})), [1, 3])  # right-handed: 1 is just another layer
        cfg = CustomFwConfig()
        cfg.hardware.left_handed = True
        self.assertEqual(self.stuck({**full(1), **cells}, cfg), {})

    def test_quick_even_when_everything_toggles(self):
        cells = {(0, c): f"TG({c + 1})" for c in range(7)}
        cells.update({(7, c): f"MO({c + 1})" for c in range(6)})
        t = time.perf_counter()
        self.stuck(cells)
        self.assertLess(time.perf_counter() - t, 0.5)


class WayBackWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = qt_app()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dev = MockPloopyDevice(model=PLAIN, layer_gestures=True)
        self.dev.set_keymap(keymap({(0, 0): "TO(3)", (0, 1): GESTURE}))
        self.win = MainWindow(device=self.dev, store=ProfileStore(base_dir=Path(tmp.name)))
        self.addCleanup(self.win.close)

    def entries(self, title):
        menu = self.win.build_way_back_menu(3)
        sub = next(m for m in menu.findChildren(QMenu) if m.title() == title)
        return sub.actions()

    def test_notice_leads_to_the_layer_and_goes_away(self):
        self.assertFalse(self.win.stuck_row.isHidden())
        self.assertTrue(self.win.layer_bar.tabText(3).startswith("⚠ 3 · "))
        self.assertIn("stuck", self.win.layer_bar.tabToolTip(3))
        self.assertEqual(self.win.btn_way_back.text(), "Show layer 3")
        self.win.btn_way_back.click()
        self.assertEqual(self.win.current_layer, 3)
        self.assertEqual(self.win.btn_way_back.text(), "Add a way back…")
        next(a for a in self.entries("A gesture, on this layer") if "↑" in a.text()).trigger()
        self.assertEqual((self.dev.get_keymap()[3][UP], self.dev.get_keymap()[0][UP]), (K("TO(0)"), K("KC_A")))
        self.assertTrue(self.win.stuck_row.isHidden())
        self.assertFalse(self.win.layer_bar.tabText(3).startswith("⚠"))
        self.win._undo()
        self.assertFalse(self.win.stuck_row.isHidden())

    def test_one_gesture_for_every_layer(self):
        self.dev.set_keymap(keymap({(0, 0): "TO(3)", (0, 1): GESTURE, (0, 2): "TO(5)", (3, UP): "KC_B"}))
        self.win.reconnect_device()
        self.assertEqual(sorted(self.win.layer_bar.stuck), [3, 5])
        acts = self.entries("A gesture, on every layer that doesn't use it otherwise")
        next(a for a in acts if "↑" in a.text()).trigger()
        self.assertEqual([r[UP] for r in self.dev.get_keymap()][:4], [K("TO(0)"), T, T, T])
        self.assertEqual(self.win.layer_bar.stuck, {})

    def test_a_button_and_no_gestures_without_a_gesture_button(self):
        self.win._write_single_keycode(3, 1, K("KC_B"))
        titles = [a.text() for a in self.win.build_way_back_menu(3).actions()]
        self.assertIn("A gesture (no button on this layer starts gestures)", titles)
        self.assertNotIn("A gesture, on this layer", titles)
        self.entries("A button, on this layer")[4].trigger()
        self.assertEqual(self.dev.get_keymap()[3][4], K("TO(0)"))
        self.assertEqual(self.win.layer_bar.stuck, {})


if __name__ == "__main__":
    unittest.main()
