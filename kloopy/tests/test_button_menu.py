"""The right-click menu of a button or gesture."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from tests_support import qt_app  # noqa: E402
from PyQt6.QtCore import QPoint
from PyQt6.QtGui import QContextMenuEvent

from kloopy import main_window
from kloopy.devices import MODELS_BY_ID
from kloopy.hid_device import MockPloopyDevice
from kloopy.keycodes import layer_of_key, parse_keycode as K
from kloopy.layer_views import LayerPickDialog
from kloopy.main_window import MainWindow
from kloopy.profiles import ProfileStore

T = 0x0001
Accepted = main_window.QDialog.DialogCode.Accepted
Rejected = main_window.QDialog.DialogCode.Rejected


class ButtonMenuTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = qt_app()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dev = MockPloopyDevice(model=MODELS_BY_ID["aplus"], layer_gestures=True)
        keymap = [[K("KC_A") + c for c in range(self.dev.model.cols)]] + \
                 [[T] * self.dev.model.cols for _ in range(7)]
        keymap[1][2], keymap[3][2], keymap[4][2], keymap[6][2] = K("KC_X"), K("KC_F"), K("TO(0)"), K("KC_G")
        keymap[0][5] = K("TG(4)")
        self.dev.set_keymap(keymap)
        self.win = MainWindow(device=self.dev, store=ProfileStore(base_dir=Path(tmp.name)))
        self.addCleanup(self.win.close)

    def actions(self, col, layer=0):
        self.win.layer_combo.setCurrentIndex(layer)
        return {a.text(): a for a in self.win.build_button_menu(col).actions()}

    def column(self, col):
        return [row[col] for row in self.dev.get_keymap()]

    def test_same_on_the_layers_above(self):
        before = self.dev.get_keymap()
        seen = []

        def accept(dlg):
            seen.append(({i: it.text(1) for i, it in dlg._items.items()}, dlg.chosen()))
            return Accepted

        with mock.patch.object(LayerPickDialog, "exec", accept):
            self.actions(2)["Same on the layers above (transparent)…"].trigger()
        texts, ticked = seen[0]
        self.assertEqual(sorted(texts), [1, 3, 4, 6])  # the transparent ones aren't listed
        self.assertEqual(ticked, [1, 3, 6])  # not the way back
        self.assertIn("way back", texts[4])
        self.assertEqual(self.column(2), [before[0][2], T, T, T, K("TO(0)"), T, T, T])
        self.win._undo()
        self.assertEqual(self.dev.get_keymap(), before)

    def test_cancel_changes_nothing(self):
        before = self.dev.get_keymap()
        with mock.patch.object(LayerPickDialog, "exec", return_value=Rejected):
            self.win._clear_above(2)
            self.win._copy_to_layers(2)
        self.assertEqual(self.dev.get_keymap(), before)

    def test_only_layers_above_the_shown_one(self):
        with mock.patch.object(LayerPickDialog, "exec", return_value=Accepted):
            self.actions(2, 3)["Same on the layers above (transparent)…"].trigger()
        self.assertEqual(self.column(2)[3:], [K("KC_F"), K("TO(0)"), T, T, T])

    def test_copy_to_other_layers(self):
        def all_but_1(dlg):
            dlg.check([0, 5])
            return Accepted

        with mock.patch.object(LayerPickDialog, "exec", all_but_1):
            self.actions(2, 3)["Copy to other layers…"].trigger()
        self.assertEqual([self.column(2)[i] for i in (0, 3, 5, 6)], [K("KC_F"), K("KC_F"), K("KC_F"), K("KC_G")])

    def test_copy_paste_swap_and_clear(self):
        self.assertFalse(self.actions(3)["Paste action"].isEnabled())
        self.actions(3)["Copy action"].trigger()
        paste = next(a for t, a in self.actions(4, 5).items() if t.startswith("Paste action: "))
        paste.trigger()
        self.assertEqual(self.dev.get_keymap()[5][4], K("KC_A") + 3)
        swap = next(a for a in self.actions(0)["Swap with"].menu().actions() if a.text().startswith("#2 "))
        swap.trigger()
        self.assertEqual(self.dev.get_keymap()[0][:2], [K("KC_A") + 1, K("KC_A")])
        self.actions(2, 6)["Transparent (does what layer 0 does)"].trigger()
        self.actions(3)["Nothing"].trigger()
        self.assertEqual((self.dev.get_keymap()[6][2], self.dev.get_keymap()[0][3]), (T, 0))
        self.assertFalse(self.actions(0)["Transparent (does what layer 0 does)"].isEnabled())

    def test_gestures(self):
        """A transparent gesture takes layer 0's action, so it can't stand for another layer's."""
        self.win._write_single_keycode(2, 8, K("KC_B"))
        self.assertTrue(self.actions(8, 0)["Same on the layers above (transparent)…"].isEnabled())
        acts = self.actions(8, 2)
        self.assertFalse(acts["Same on the layers above (transparent)…"].isEnabled())
        self.assertTrue(acts["Copy to other layers…"].isEnabled())
        self.assertEqual(len(acts["Swap with"].menu().actions()), 7)  # only gestures

    def test_show_the_layer_a_key_leads_to(self):
        self.assertEqual([layer_of_key(K(k)) for k in ("TG(4)", "MO(0)", "KC_A", "TO(7)")], [4, 0, None, 7])
        next(a for t, a in self.actions(5).items() if t.startswith("Show layer 4")).trigger()
        self.assertEqual(self.win.current_layer, 4)

    def test_right_click_opens_it_for_the_button_under_the_pointer(self):
        self.win.canvas.grab()  # paints, so the button shapes exist
        shape = self.win.canvas._hit_shapes[3]
        pos = shape.pointAtPercent(0) * 0.05 + shape.boundingRect().center() * 0.95
        with mock.patch.object(main_window.QMenu, "popup") as popup:
            self.app.sendEvent(self.win.canvas, QContextMenuEvent(
                QContextMenuEvent.Reason.Mouse, pos.toPoint(), QPoint(5, 5)))
            self.assertTrue(popup.called)
            self.assertEqual(self.win.selected_col, 3)
            self.win.overview.menuRequested.emit(6, 2, QPoint(5, 5))
        self.assertEqual((self.win.current_layer, self.win.selected_col), (6, 2))


if __name__ == "__main__":
    unittest.main()
