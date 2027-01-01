"""The icons at the gesture wheel on the Gestures page, and the click that changes one."""

import unittest
from unittest import mock

import safe_env  # noqa: F401  before kloopy
from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QColor, QImage, QPainterPath
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QDialog
from test_saving import Base

from kloopy import gesture_icons, icon_chooser, keycodes, ring_icons
from kloopy.gesture_compass import GestureCompassWidget
from kloopy.keycodes import QK_TO
from kloopy.saving import ON_SAVE

KC_A, NOTHING = 0x04, 0x0001


def setUpModule():
    """The simulated trackball's shortcuts are KDE's: on a Mac Ctrl+C isn't Copy and has no icon."""
    for name in ("_IS_WINDOWS", "_IS_MACOS"):
        patch = mock.patch.object(keycodes, name, False)
        patch.start()
        unittest.addModuleCleanup(patch.stop)


class CandidateTests(unittest.TestCase):
    def test_as_the_guide_finds_them(self):
        copy = 0x0106  # Ctrl+C has a shipped icon
        shipped = ring_icons.builtin_icon(copy)
        self.assertTrue(shipped)
        choices = {"all": {copy: "kloopy:star"}, "aplus:2": {copy: "own:abc"}, "SER:1": {copy: "app:x"}}
        find = gesture_icons.candidates
        self.assertEqual(find(copy, 0, {}, "aplus", ""), [shipped])
        self.assertEqual(find(copy, 0, choices, "aplus", ""), ["kloopy:star", shipped])
        self.assertEqual(find(copy, 2, choices, "aplus", ""), ["own:abc", "kloopy:star", shipped])
        self.assertEqual(find(copy, 1, choices, "aplus", "SER")[0], "app:x")  # the trackball's own, not its model's
        self.assertEqual(find(copy, 2, choices, "aplus", "SER")[0], "kloopy:star")
        self.assertEqual(find(0x7700, 0, {}, "aplus", "", typed="konsole"), ["typed:konsole"])
        self.assertEqual(find(QK_TO | 2, 0, {}, "aplus", ""), [])  # a layer switch shows its name
        self.assertEqual(find(NOTHING, 0, choices, "aplus", ""), [])
        self.assertTrue(gesture_icons.can_have_icon(copy) and gesture_icons.can_have_icon(0x7700))
        self.assertFalse(gesture_icons.can_have_icon(NOTHING) or gesture_icons.can_have_icon(0))


class WheelTests(Base):
    def setUp(self):
        super().setUp()
        self.win.resize(1100, 760)
        self.win.show()
        self.win.show_page("gestures")
        self.wheel = self.panel.compass
        self.base = self.store.base_dir

    def settle(self):
        for _ in range(40):  # the pictures are read in a thread
            QTest.qWait(10)
            self.win._show_gesture_icons()
            if all(image is not None for image, _one in self.wheel._icons.values()):
                break
        self.wheel.grab()

    def choose(self, icon_id, accepted=True):
        """What the icon chooser gives back, without showing it."""
        dialog = mock.MagicMock()
        dialog.exec.return_value = QDialog.DialogCode.Accepted if accepted else QDialog.DialogCode.Rejected
        dialog.chosen_id = icon_id
        patcher = mock.patch.object(icon_chooser, "IconChooser", return_value=dialog)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def set_gestures(self, codes):
        self.panel.cfg.gestures.keycodes[:] = codes
        self.panel.load_config_into_ui(self.panel.cfg)
        self.win._refresh_canvas_and_summary()

    def test_every_action_shows_its_icon(self):
        self.settle()
        self.assertEqual(sorted(self.wheel._icons), list(range(8)))
        self.assertTrue(all(one_colour for _image, one_colour in self.wheel._icons.values()))
        self.assertEqual(sorted(self.wheel._icon_spots), list(range(8)))
        for idx, spot in self.wheel._icon_spots.items():  # outside the ring, inside the widget
            round_spot = QPainterPath()
            round_spot.addEllipse(spot)
            self.assertFalse(self.wheel._sector_paths[idx].intersects(round_spot), idx)
            self.assertTrue(self.wheel.rect().toRectF().contains(spot), idx)

    def test_nothing_for_an_empty_direction_and_a_place_for_one_without_icon(self):
        self.set_gestures([KC_A, NOTHING] + self.panel.cfg.gestures.keycodes[2:])
        self.settle()
        self.assertNotIn(1, self.wheel._icons)
        self.assertEqual(self.wheel._icons[0], (None, False))  # the letter A has no icon of its own
        pal = self.wheel.palette()
        pal.setColor(pal.ColorRole.Text, QColor("#ff00ff"))
        self.wheel.setPalette(pal)

        def plus():
            image, spot = self.wheel.grab().toImage(), self.wheel._icon_spots[0]
            c = spot.center().toPoint()
            near = [QColor(image.pixel(c.x() + x, c.y() + y)) for x in (-1, 0, 1) for y in (-1, 0, 1)]
            return any(q.red() > 200 and q.green() < 120 and q.blue() > 200 for q in near)

        self.wheel._selected = 4
        self.assertFalse(plus())  # quiet until the user is there
        self.wheel._hovered = 0
        self.assertTrue(plus())
        self.wheel._hovered, self.wheel._selected = None, 0
        self.assertTrue(plus())

    def test_four_directions(self):
        self.panel.chk_gest_4way.setChecked(True)
        self.win._refresh_canvas_and_summary()
        self.assertEqual(sorted(self.wheel._icons), [0, 2, 4, 6])

    def test_a_click_on_the_icon_changes_it_at_once(self):
        self.store.update_ui_state(saving=ON_SAVE)
        self.settle()
        code = self.panel.cfg.gestures.keycodes[2]
        chooser = self.choose("kloopy:star")
        chosen, picked = [], []
        self.wheel.iconRequested.connect(chosen.append)
        self.wheel.directionSelected.connect(picked.append)
        QTest.mouseClick(self.wheel, Qt.MouseButton.LeftButton, pos=self.wheel._icon_spots[2].center().toPoint())
        self.assertEqual((chosen, picked), ([2], []))
        chooser.assert_called_once()
        self.assertEqual(ring_icons.load_choices(self.base)["all"], {code: "kloopy:star"})
        self.assertEqual(self.panel.selected_gesture, 2)  # the direction is the selected one, as with its segment
        self.assertEqual(self.win.pending_items(), [])  # an icon isn't a setting of the trackball
        self.assertNotIn("star", self.win.statusBar().currentMessage())
        self.settle()
        self.assertEqual(gesture_icons.candidates(code, 0, ring_icons.load_choices(self.base), "aplus", "")[0],
                         "kloopy:star")
        # the Icon button shows the same one
        self.assertEqual(self.win.picker._current_icon(), "kloopy:star")

    def test_cancel_changes_nothing(self):
        self.settle()
        self.choose("kloopy:star", accepted=False)
        self.wheel.iconRequested.emit(3)
        self.assertEqual(ring_icons.load_choices(self.base), {})

    def test_the_segment_still_selects(self):
        self.settle()
        picked, chosen = [], []
        self.wheel.directionSelected.connect(picked.append)
        self.wheel.iconRequested.connect(chosen.append)
        QTest.mouseClick(self.wheel, Qt.MouseButton.LeftButton,
                         pos=self.wheel._sector_paths[5].boundingRect().center().toPoint())
        self.assertEqual((picked, chosen), ([5], []))

    def test_an_icon_of_one_layer_stays_one_of_that_layer(self):
        _base, model_id, serial = self.win.picker.icon_owner()
        code = self.panel.cfg.gestures.keycodes[1]
        scope = ring_icons.scope_for(model_id, self.win.current_layer, serial, self.base)
        ring_icons.save_choice(code, "kloopy:star", scope, self.base)
        self.choose("kloopy:heart")
        self.win._choose_gesture_icon(1)
        choices = ring_icons.load_choices(self.base)
        self.assertEqual((choices[scope], choices.get("all", {})), ({code: "kloopy:heart"}, {}))

    def test_an_own_picture_keeps_its_colours(self):
        picture = self.base / "mine.png"
        image = QImage(64, 64, QImage.Format.Format_ARGB32)
        image.fill(QColor("#ff0000"))
        image.save(str(picture))
        own = ring_icons.add_own(picture, self.base)
        code = self.panel.cfg.gestures.keycodes[6]
        ring_icons.save_choice(code, own, "all", self.base)
        self.win._refresh_canvas_and_summary()
        image, one_colour = self.wheel._icons[6]
        self.assertFalse(one_colour)
        shown = self.wheel.grab().toImage()
        self.assertEqual(QColor(shown.pixel(self.wheel._icon_spots[6].center().toPoint())).name(), "#ff0000")
        self.assertNotIn(own, self.win.statusBar().currentMessage())

    def test_with_the_keyboard(self):
        self.settle()
        self.choose("", accepted=False)
        chosen = []
        self.wheel.iconRequested.connect(chosen.append)
        with mock.patch.object(GestureCompassWidget, "hasFocus", lambda _self: True):
            self.wheel._ring_to(4)
            self.assertTrue(self.wheel.accessibleDescription().endswith("Press I to change its icon"))
            QTest.keyClick(self.wheel, Qt.Key.Key_I)
            self.set_gestures([KC_A, NOTHING] + self.panel.cfg.gestures.keycodes[2:])
            self.wheel._ring_to(0)
            self.assertTrue(self.wheel.accessibleDescription().endswith("No icon: press I to choose one"))
            self.wheel._ring_to(1)
            QTest.keyClick(self.wheel, Qt.Key.Key_I)  # nothing there
        self.assertEqual(chosen, [4])

    def test_a_tooltip_place_and_the_pointer(self):
        self.settle()
        spot = self.wheel._icon_spots[7].center()
        self.assertEqual(self.wheel._icon_at(spot), 7)
        self.assertIsNone(self.wheel._icon_at(QPointF(2, 2)))
        QTest.mouseMove(self.wheel, spot.toPoint())
        self.assertEqual((self.wheel._icon_hover, self.wheel.cursor().shape()), (7, Qt.CursorShape.PointingHandCursor))

    def test_the_small_wheel_beside_the_picture_has_none(self):
        side = self.panel.side_compass
        self.assertIsNone(side._icons)
        side.grab()
        self.assertEqual(side._icon_spots, {})

    def test_a_small_window(self):
        self.wheel.setFixedSize(self.wheel.minimumSize())
        self.settle()
        for idx, spot in self.wheel._icon_spots.items():
            self.assertTrue(self.wheel.rect().toRectF().contains(spot), idx)
            self.assertGreaterEqual(spot.width(), 22)


if __name__ == "__main__":
    unittest.main()
