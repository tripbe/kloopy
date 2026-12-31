"""Dragging: macros and tap/hold slots onto buttons and gestures, buttons and gestures onto each other."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import dragged
from kloopy.devices import MODEL_APLUS
from kloopy.hid_device import MockPloopyDevice
from kloopy.main_window import MainWindow
from kloopy.profiles import ProfileStore


class Drop:
    """What a widget sees of a drag."""

    def __init__(self, source, mime, at):
        self._source, self._mime, self._at, self.taken = source, mime, at, False

    def source(self):
        return self._source

    def mimeData(self):  # noqa: N802
        return self._mime

    def position(self):
        return QPointF(self._at)

    def acceptProposedAction(self):  # noqa: N802
        self.taken = True

    def ignore(self):
        self.taken = False


class DragCase(unittest.TestCase):
    LAYERS = True

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dev = MockPloopyDevice(model=MODEL_APLUS, layer_gestures=self.LAYERS, more_settings=self.LAYERS)
        self.win = self.open()

    def open(self):
        win = MainWindow(device=self.dev, store=ProfileStore(base_dir=Path(self.tmp.name)))
        self.addCleanup(win.close)
        self.addCleanup(lambda: win.custom_fw_panel.mark_saved())
        win.set_ui_mode("expert")
        win.resize(1300, 900)
        win.show()
        win.chk_side_wheel.setChecked(True)
        self.draw(win)
        return win

    def draw(self, win=None):
        self.app.processEvents()
        (win or self.win).grab()  # the shapes are known after painting

    def spot(self, widget, i):
        path = widget._hit_shapes[i] if widget is self.win.canvas else widget._sector_paths[i]
        box = path.boundingRect()
        for fx in (0.5, 0.35, 0.65, 0.2, 0.8):
            for fy in (0.5, 0.35, 0.65, 0.2, 0.8):
                at = QPointF(int(box.left() + box.width() * fx), int(box.top() + box.height() * fy))
                hit = widget._hit_test(at) if widget is self.win.canvas else widget._sector_at(at)
                if hit == i:
                    return at.toPoint()
        self.fail(f"nothing to grab: {i}")

    def drag(self, source, start, target, end):
        """Press, move, and drop where `end` is. Returns whether it was taken."""
        got = []
        with mock.patch.object(dragged, "QDrag") as drag, mock.patch.object(dragged, "run_drag"):
            drag.return_value.setMimeData.side_effect = got.append
            QTest.mousePress(source, Qt.MouseButton.LeftButton, pos=start)
            for step in (3, 60):
                at = QPointF(start) + QPointF(step, 0)
                self.app.sendEvent(source, QMouseEvent(QMouseEvent.Type.MouseMove, at, source.mapToGlobal(at),
                                                       Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton,
                                                       Qt.KeyboardModifier.NoModifier))
                self.assertEqual(len(got), int(step > 3), "a small movement is still a click")
            QTest.mouseRelease(source, Qt.MouseButton.LeftButton, pos=start)
        return self.drop(source, got[0], target, end)

    def drop(self, source, mime, target, end):
        ev = Drop(source, mime, end)
        target.dragEnterEvent(ev)
        ev.taken = False
        target.dragMoveEvent(ev)
        if ev.taken:
            target.dropEvent(ev)
        else:
            target.dragLeaveEvent(ev)
        self.draw()
        return ev.taken

    def drag_row(self, rows, i, target, end):
        rows.setCurrentRow(i)
        got = []
        with mock.patch.object(dragged, "QDrag") as drag, mock.patch.object(dragged, "run_drag"):
            drag.return_value.setMimeData.side_effect = got.append
            rows.startDrag(Qt.DropAction.CopyAction)
        return self.drop(rows, got[0], target, end)

    def row(self, layer=0):
        return self.dev.get_keymap()[layer]

    def gestures(self, layer=0):
        first = self.win.model.gesture_cells_col
        return self.row(layer)[first:first + 8] if first >= 0 else list(self.win.custom_fw_panel.cfg.gestures.keycodes)


class DragTests(DragCase):
    # ---- buttons ----
    def test_one_button_onto_another_swaps(self):
        c, before = self.win.canvas, self.row()
        self.assertTrue(self.drag(c, self.spot(c, 0), c, self.spot(c, 3)))
        now = self.row()
        self.assertEqual((now[0], now[3]), (before[3], before[0]))
        self.assertEqual(self.win.selected_col, 3)
        self.assertFalse(self.drag(c, self.spot(c, 0), c, self.spot(c, 0)))  # onto itself
        self.win.btn_undo.click()
        self.assertEqual(self.row(), before)

    def test_the_two_wheels_swap_turning_too(self):
        c = self.win.canvas
        with mock.patch.object(self.win, "_swap_wheels") as swap:
            self.drag(c, self.spot(c, 6), c, self.spot(c, 7))
        swap.assert_called_once_with()

    def test_what_shines_through_moves(self):
        self.win.layer_combo.setCurrentIndex(2)
        rows = [list(r) for r in self.win.keymap]
        rows[0][0], rows[0][3], rows[2][0], rows[2][3] = 0x04, 0x05, 0x0001, 0x06
        self.win._write_full_keymap(rows)
        self.draw()
        c = self.win.canvas
        self.drag(c, self.spot(c, 0), c, self.spot(c, 3))
        self.assertEqual((self.row(2)[0], self.row(2)[3]), (0x06, 0x04))
        self.drag(c, self.spot(c, 0), c, self.spot(c, 3))  # and back: transparent again
        self.assertEqual((self.row(2)[0], self.row(2)[3]), (0x0001, 0x06))

    # ---- lists ----
    def test_macros_and_slots_onto_buttons(self):
        c = self.win.canvas
        self.win.show_page("macros")
        self.draw()
        self.assertTrue(self.drag_row(self.win.macro_editor.slot_list, 2, c, self.spot(c, 1)))
        self.assertEqual((self.row()[1], self.win.page), (0x7702, "macros"))
        self.win.show_page("taphold")
        self.draw()
        self.assertTrue(self.drag_row(self.win.custom_fw_panel.th_list, 4, c, self.spot(c, 2)))
        self.assertEqual((self.row()[2], self.win.page), (0x7E53, "taphold"))
        self.assertEqual(self.win.custom_fw_panel.th_list.currentRow(), 4)

    def test_onto_a_wheel_it_is_the_press(self):
        c, win = self.win.canvas, self.win
        win._on_button_selected(6)
        win.wheel_target_buttons["cw"].setChecked(True)
        win.show_page("macros")
        self.draw()
        self.drag_row(win.macro_editor.slot_list, 1, c, self.spot(c, 6))
        self.assertEqual(self.row()[6], 0x7701)

    def test_a_macro_onto_the_gesture_wheel(self):
        win, wheel = self.win, self.win.custom_fw_panel.side_compass
        win.show_page("macros")
        self.draw()
        self.assertTrue(wheel.isVisible())
        self.assertTrue(self.drag_row(win.macro_editor.slot_list, 3, wheel, self.spot(wheel, 5)))
        self.assertEqual((self.gestures()[5], win.page), (0x7703, "macros"))

    def test_a_slot_cannot_be_a_gesture_and_one_is_told(self):
        win, wheel = self.win, self.win.custom_fw_panel.side_compass
        win.show_page("taphold")
        self.draw()
        before = self.gestures()
        self.assertFalse(self.drag_row(win.custom_fw_panel.th_list, 0, wheel, self.spot(wheel, 5)))
        self.assertEqual(self.gestures(), before)
        self.assertIn("only taps", win.statusBar().currentMessage())

    # ---- gestures ----
    def test_one_gesture_onto_another_swaps(self):
        win, panel = self.win, self.win.custom_fw_panel
        for page, wheel in (("buttons", panel.side_compass), ("gestures", panel.compass)):
            win.show_page(page)
            self.draw()
            before = self.gestures()
            self.assertNotEqual(before[0], before[2])
            self.assertTrue(self.drag(wheel, self.spot(wheel, 0), wheel, self.spot(wheel, 2)))
            now = self.gestures()
            self.assertEqual((now[0], now[2]), (before[2], before[0]), page)
            self.assertEqual(win.page, page)

    def test_between_picture_and_wheel_it_copies(self):
        win, c, wheel = self.win, self.win.canvas, self.win.custom_fw_panel.side_compass
        win._write_single_keycode(0, 1, 0x0106)
        self.draw()
        before = self.gestures()
        self.assertTrue(self.drag(c, self.spot(c, 1), wheel, self.spot(wheel, 4)))
        self.assertEqual((self.gestures()[4], self.row()[1]), (0x0106, 0x0106))
        self.assertTrue(self.drag(wheel, self.spot(wheel, 2), c, self.spot(c, 5)))
        self.assertEqual((self.gestures()[2], self.row()[5]), (before[2], before[2]))
        self.assertEqual(win.selected_col, 5)

    def test_choosing_an_action_for_the_wheel_on_the_buttons_page(self):
        win, c, wheel = self.win, self.win.canvas, self.win.custom_fw_panel.side_compass
        win._on_button_selected(2)
        before = self.row()[:8]
        for mode in ("expert", "basic"):
            win.set_ui_mode(mode)
            self.draw()
            QTest.mouseClick(wheel, Qt.MouseButton.LeftButton, pos=self.spot(wheel, 6))
            self.assertTrue(win.gesture_chosen)
            self.assertEqual((win.page, c._selected_col, wheel._marked), ("buttons", -1, True))
            code = 0x0107 if mode == "expert" else 0x0108
            win.picker.keycodeChosen.emit(code)
            self.assertEqual((self.gestures()[6], self.row()[:8]), (code, before))
            QTest.mouseClick(c, Qt.MouseButton.LeftButton, pos=self.spot(c, 2))
            self.assertFalse(win.gesture_chosen or wheel._marked)
            self.assertEqual((win.selected_col, c._selected_col), (2, 2))

    def test_leaving_the_page_goes_back_to_the_button(self):
        win, wheel = self.win, self.win.custom_fw_panel.side_compass
        win._on_button_selected(2)
        for leave in (lambda: win.show_page("macros"), lambda: win.chk_side_wheel.setChecked(False)):
            win.show_page("buttons")
            wheel.directionSelected.emit(3)
            leave()
            self.assertEqual((win.gesture_chosen, win.selected_col), (False, 2))

    def test_it_fits_where_the_picture_alone_does(self):
        win = self.win
        for page in ("buttons", "macros", "taphold"):
            win.show_page(page)
            high = []
            for on in (False, True):
                win.chk_side_wheel.setChecked(on)
                self.app.processEvents()
                high.append(win.minimumSizeHint().height())
            self.assertLessEqual(high[1], high[0], page)

    def test_the_switch(self):
        win, wheel = self.win, self.win.custom_fw_panel.side_compass
        for page in ("buttons", "macros", "taphold"):
            win.show_page(page)
            self.assertTrue(wheel.isVisible() and win.side_row.isVisible(), page)
        win.show_page("leds")
        self.assertFalse(wheel.isVisible() or win.side_row.isVisible())
        win.show_page("buttons")
        win.chk_side_wheel.setChecked(False)
        self.assertFalse(wheel.isVisible())
        self.assertFalse(win.profile_store.load_ui_state()["side_wheel"])


class OlderFirmwareTests(DragTests):
    """One set of gestures for all layers."""
    LAYERS = False


class LongFlickTests(DragCase):
    def test_long_flicks_swap_and_show(self):
        win, panel = self.win, self.win.custom_fw_panel
        if not panel._has_long:
            self.skipTest("no long flicks in this simulation")
        panel.chk_long.setChecked(True)
        self.draw()
        self.assertTrue(win.chk_side_long.isVisible())
        win.chk_side_long.click()
        panel.set_gesture(0, 0x04)
        panel.set_gesture(2, 0x05)
        self.draw()
        wheel = panel.side_compass
        cells = self.gestures()
        self.drag(wheel, self.spot(wheel, 0), wheel, self.spot(wheel, 2))
        keys = panel.cfg.long.keys[0]
        self.assertEqual((keys[0], keys[2], self.gestures()), (0x05, 0x04, cells))


if __name__ == "__main__":
    unittest.main()
