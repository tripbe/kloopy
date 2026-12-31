"""The trackball picture, the gesture wheel and the on-screen keyboard with the keyboard alone."""

import unittest
from unittest import mock

import safe_env  # noqa: F401  before kloopy
from PyQt6.QtCore import QEvent, QRectF, Qt
from PyQt6.QtGui import QColor, QContextMenuEvent, QFocusEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QVBoxLayout, QWidget

from kloopy import part_focus
from kloopy.canvas import BALL, TrackballCanvas
from kloopy.devices import MODELS_BY_ID
from kloopy.gesture_compass import GestureCompassWidget
from kloopy.keyboard_view import KeyboardPage, KeyboardView

K = Qt.Key
KC_A, KC_Q, KC_S, KC_F2, KC_LALT = 0x04, 0x14, 0x16, 0x3B, 0xE2


_app = []


def qt_app():
    if QApplication.instance() is None:
        _app.append(QApplication([]))  # kept: it would end with its last reference
    return QApplication.instance()


class Shown(unittest.TestCase):
    """A widget in a shown window, with the keyboard focus on it as after Tab."""

    def setUp(self):
        qt_app()

    def show(self, widget, size=(640, 520)):
        self.box = QWidget()
        QVBoxLayout(self.box).addWidget(widget)
        self.box.resize(*size)
        self.box.show()
        self.addCleanup(self.box.deleteLater)
        widget.grab()  # painted once: the parts are where they are drawn
        return widget

    def focus(self, widget, has=True):
        patcher = mock.patch.object(type(widget), "hasFocus", lambda _self: has)
        patcher.start()
        self.addCleanup(patcher.stop)
        if has:
            widget.focusInEvent(QFocusEvent(QEvent.Type.FocusIn, Qt.FocusReason.TabFocusReason))

    def ring_pixels(self, widget, colour="#ff00ff"):
        pal = widget.palette()
        pal.setColor(pal.ColorRole.Highlight, QColor(colour))
        widget.setPalette(pal)
        image, want = widget.grab().toImage(), QColor(colour).rgb()
        return sum(image.pixel(x, y) == want for x in range(0, image.width(), 2) for y in range(0, image.height(), 2))


class TowardTests(unittest.TestCase):
    def test_the_nearest_in_that_direction(self):
        rects = {"a": QRectF(0, 0, 10, 10), "b": QRectF(20, 0, 10, 10), "c": QRectF(40, 0, 10, 10),
                 "below": QRectF(4, 20, 10, 10), "far": QRectF(22, 60, 10, 10)}
        self.assertEqual(part_focus.toward(rects, "a", K.Key_Right), "b")
        self.assertEqual(part_focus.toward(rects, "b", K.Key_Right), "c")
        self.assertEqual(part_focus.toward(rects, "a", K.Key_Down), "below")
        self.assertEqual(part_focus.toward(rects, "c", K.Key_Left), "b")
        self.assertIsNone(part_focus.toward(rects, "a", K.Key_Up))
        self.assertIsNone(part_focus.toward(rects, "gone", K.Key_Up))


class PictureTests(Shown):
    def picture(self, model="aplus"):
        canvas = self.show(TrackballCanvas(model=MODELS_BY_ID[model]))
        self.selected, self.menus = [], []
        canvas.buttonSelected.connect(self.selected.append)
        canvas.menuRequested.connect(lambda col, pos: self.menus.append(col))
        return canvas

    def test_tab_reaches_it_and_a_click_does_not(self):
        canvas = self.picture()
        self.assertEqual(canvas.focusPolicy(), Qt.FocusPolicy.TabFocus)
        self.assertEqual(canvas.accessibleName(), "Buttons of the trackball")

    def test_every_button_can_be_reached_and_chosen(self):
        for model in ("aplus", "adept", "nano2"):
            with self.subTest(model=model):
                canvas = self.picture(model)
                self.focus(canvas)
                self.assertEqual(canvas.focus_part(), canvas._selected_col)
                seen, todo = {canvas.focus_part()}, [canvas.focus_part()]
                while todo:  # from every part, every arrow
                    here = todo.pop()
                    for key in (K.Key_Left, K.Key_Right, K.Key_Up, K.Key_Down):
                        canvas._part = here
                        QTest.keyClick(canvas, key)
                        if canvas.focus_part() not in seen:
                            seen.add(canvas.focus_part())
                            todo.append(canvas.focus_part())
                self.assertEqual(seen, set(canvas._hit_shapes))
                self.assertEqual(self.selected, [])  # the arrows only move the ring
                QTest.keyClick(canvas, K.Key_End)
                last = max(canvas._hit_shapes)
                self.assertEqual(canvas.focus_part(), last)
                QTest.keyClick(canvas, K.Key_Space)
                self.assertEqual((self.selected, canvas._selected_col), ([last], last))
                QTest.keyClick(canvas, K.Key_Home)
                QTest.keyClick(canvas, K.Key_Return)
                self.assertEqual(self.selected, [last, 0])

    def test_the_menu_comes_once(self):
        canvas = self.picture()
        self.focus(canvas)
        QTest.keyClick(canvas, K.Key_Right)
        part = canvas.focus_part()
        QTest.keyClick(canvas, K.Key_F10, Qt.KeyboardModifier.ShiftModifier)
        # a desktop that also sends its own event for the key
        canvas.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Reason.Keyboard, canvas.rect().center()))
        self.assertEqual((self.menus, self.selected), ([part], [part]))
        canvas._menu_closed = None
        canvas.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Reason.Keyboard, canvas.rect().center()))
        self.assertEqual(self.menus, [part, part])

    def test_the_ball_when_it_does_something(self):
        canvas = self.picture()
        self.assertNotIn(BALL, canvas.parts())
        canvas.set_ball_action(True, "Click to choose the LED colour for layer 0")
        self.focus(canvas)
        clicked = []
        canvas.ballClicked.connect(lambda: clicked.append(1))
        canvas._ring_to(BALL)
        self.assertEqual(canvas.accessibleDescription(), "Trackball. Click to choose the LED colour for layer 0")
        QTest.keyClick(canvas, K.Key_Return)
        QTest.keyClick(canvas, K.Key_F10, Qt.KeyboardModifier.ShiftModifier)  # it has no menu
        self.assertEqual((clicked, self.menus, self.selected), ([1], [], []))

    def test_what_a_screen_reader_hears(self):
        canvas = self.picture()
        canvas.set_layer_state(0, [KC_A, 0x0001] + [0x0001] * 6)
        canvas.set_selected_col(1)
        self.assertEqual(canvas.part_text(0), "Button 1: A")
        self.assertEqual(canvas.part_text(1), "Button 2: nothing, selected")
        canvas.set_button_names({0: "My own"})
        self.focus(canvas)
        canvas._ring_to(0)
        self.assertEqual(canvas.accessibleDescription(), "Button 1: My own")

    def test_the_ring_only_with_the_keyboard_focus(self):
        canvas = self.picture()
        canvas._part = 3  # not the selected button, which has the highlight colour anyway
        self.focus(canvas, has=False)
        without = self.ring_pixels(canvas)
        self.focus(canvas)
        canvas._ring_to(3)
        self.assertGreater(self.ring_pixels(canvas), without + 20)

    def test_other_keys_are_left_alone(self):
        canvas = self.picture()
        self.focus(canvas)
        before = canvas.focus_part()
        for key, mods in ((K.Key_A, Qt.KeyboardModifier.NoModifier), (K.Key_Right, Qt.KeyboardModifier.ControlModifier)):
            QTest.keyClick(canvas, key, mods)
        self.assertEqual((canvas.focus_part(), self.selected), (before, []))


class WheelTests(Shown):
    def wheel(self, four=False):
        wheel = self.show(GestureCompassWidget(), (420, 420))
        wheel.set_state([KC_A, 0, KC_S, 0, 0, 0, 0, 0], four, selected=0, names={2: "Save"})
        wheel.grab()
        self.selected, self.menus = [], []
        wheel.directionSelected.connect(self.selected.append)
        wheel.menuRequested.connect(lambda idx, pos: self.menus.append(idx))
        return wheel

    def test_around_the_wheel(self):
        wheel = self.wheel()
        self.assertEqual((wheel.focusPolicy(), wheel.accessibleName()), (Qt.FocusPolicy.TabFocus, "Gestures"))
        self.focus(wheel)
        seen = [wheel.focus_part()]
        for _ in range(8):
            QTest.keyClick(wheel, K.Key_Right)
            seen.append(wheel.focus_part())
        self.assertEqual(seen, [0, 1, 2, 3, 4, 5, 6, 7, 0])
        QTest.keyClick(wheel, K.Key_Up)
        self.assertEqual((wheel.focus_part(), self.selected), (7, []))
        QTest.keyClick(wheel, K.Key_Down)
        QTest.keyClick(wheel, K.Key_Down)
        QTest.keyClick(wheel, K.Key_Down)
        self.assertEqual(wheel.accessibleDescription(), "Gesture down: Save")
        QTest.keyClick(wheel, K.Key_Enter)
        self.assertEqual((self.selected, wheel._selected), ([2], 2))
        self.assertEqual(wheel.accessibleDescription(), "Gesture down: Save, selected")
        self.assertEqual(wheel.part_text(1), "Gesture South-East: nothing")
        QTest.keyClick(wheel, K.Key_F10, Qt.KeyboardModifier.ShiftModifier)
        self.assertEqual(self.menus, [2])

    def test_four_directions(self):
        wheel = self.wheel(four=True)
        self.focus(wheel)
        seen = []
        for _ in range(4):
            QTest.keyClick(wheel, K.Key_Right)
            seen.append(wheel.focus_part())
        self.assertEqual(seen, [2, 4, 6, 0])

    def test_the_ring(self):
        wheel = self.wheel()
        wheel._part = 5
        self.focus(wheel, has=False)
        without = self.ring_pixels(wheel)
        self.focus(wheel)
        wheel._ring_to(5)
        self.assertGreater(self.ring_pixels(wheel), without + 20)


class KeyboardTests(Shown):
    def test_from_key_to_key(self):
        view = self.show(KeyboardView(), (900, 420))
        got = []
        view.keyClicked.connect(got.append)
        view.set_current(KC_A)
        self.focus(view)
        self.assertEqual((view.focusPolicy(), view.accessibleName()), (Qt.FocusPolicy.TabFocus, "Keyboard"))
        self.assertEqual(view.keys()[view.focus_part()].code, KC_A)
        QTest.keyClick(view, K.Key_Right)
        self.assertEqual(view.keys()[view.focus_part()].code, KC_S)
        QTest.keyClick(view, K.Key_Left)
        QTest.keyClick(view, K.Key_Up)
        self.assertEqual(view.keys()[view.focus_part()].code, KC_Q)
        self.assertEqual(view.accessibleDescription(), "Q")
        QTest.keyClick(view, K.Key_Space)
        self.assertEqual(got, [KC_Q])
        with_ring = self.ring_pixels(view)
        self.focus(view, has=False)
        self.assertGreater(with_ring, self.ring_pixels(view) + 20)

    def test_every_key_can_be_reached(self):
        view = self.show(KeyboardView(), (900, 420))
        self.focus(view)
        seen, todo = {view.focus_part()}, [view.focus_part()]
        while todo:
            here = todo.pop()
            for key in (K.Key_Left, K.Key_Right, K.Key_Up, K.Key_Down):
                nearest = view.step_part(here, key)
                if nearest is not None and nearest not in seen:
                    seen.add(nearest)
                    todo.append(nearest)
        self.assertEqual(len(seen), len(view.keys()))

    def test_alt_then_f2_without_the_mouse(self):
        page = KeyboardPage()
        self.show(page, (900, 480))
        view, got = page.view, []
        page.keycodeChosen.connect(got.append)
        self.focus(view)
        codes = [k.code for k in view.keys()]
        view._ring_to(codes.index(KC_LALT))
        QTest.keyClick(view, K.Key_Return)
        self.assertEqual(got, [])
        self.assertTrue(view.accessibleDescription().endswith(", held"))
        view._ring_to(codes.index(KC_F2))
        QTest.keyClick(view, K.Key_Return)
        self.assertEqual(got, [0x0400 | KC_F2])


if __name__ == "__main__":
    unittest.main()
