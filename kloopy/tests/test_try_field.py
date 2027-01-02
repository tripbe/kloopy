"""Basic mode's Pointer page: a field to move, click and scroll in."""

import unittest

import safe_env  # noqa: F401  before kloopy
from test_saving import Base

from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtTest import QTest

from kloopy.pages import BASIC
from kloopy.saving import ON_SAVE
from kloopy.try_field import RADII, SPOTS


class TryFieldTests(Base):
    def setUp(self):
        super().setUp()
        self.win.set_ui_mode(BASIC)
        self.win.resize(1180, 760)
        self.win.show()
        self.win.show_page("pointer")
        self.field = self.win.basic_pointer.try_field
        self.app.processEvents()

    def click_dot(self, off=0):
        spot = self.field.dots.spot()
        QTest.mouseClick(self.field.dots, Qt.MouseButton.LeftButton, pos=QPoint(round(spot.x()) + off, round(spot.y())))

    def test_the_dot_moves_on_and_gets_smaller(self):
        dots = self.field.dots
        self.assertTrue(self.field.isVisible())
        self.assertFalse(self.field.btn_again.isEnabled())
        first = dots.spot()
        self.click_dot(off=60)  # beside it: no hit
        self.assertEqual(dots.hits, 0)
        self.click_dot()
        self.assertEqual(dots.hits, 1)
        self.assertNotEqual(dots.spot(), first)
        self.assertIn("1 hit.", self.field.lbl_how.text())
        for _ in range(2 * len(SPOTS)):
            self.click_dot()
        self.assertEqual(dots.radius(), RADII[-1])
        self.assertIn("try pointer acceleration", self.field.lbl_how.text())
        self.field.btn_again.click()
        self.assertEqual((dots.hits, dots.radius()), (0, RADII[0]))

    def test_the_words_fit_the_trackball(self):
        field = self.field
        self.assertIn("with the ball and the wheels.", field.lbl_how.text())  # an A+ with Kloopy's firmware
        self.assertNotIn("wheel", field.page.toPlainText())
        field.set_trackball(wheels=False, acceleration=False)  # an Adept or Nano 2, Ploopy's firmware
        self.assertIn("with the ball.", field.lbl_how.text())
        for _ in range(2 * len(SPOTS)):
            self.click_dot()
        self.assertIn("Lower the pointer speed.", field.lbl_how.text())
        self.assertNotIn("acceleration", field.lbl_how.text())

    def test_the_page_can_be_scrolled_both_ways(self):
        page = self.field.page
        self.assertGreater(page.verticalScrollBar().maximum(), 0)
        self.assertGreater(page.horizontalScrollBar().maximum(), 0)

    def test_nothing_is_written_by_it(self):
        before = len(self.stored)
        self.click_dot()
        self.ticks()
        self.assertEqual(len(self.stored), before)
        self.assertEqual(self.win.pending_items(), [])
        self.assertNotIn("after “Save”", self.field.lbl_how.text())


class WaitingTests(TryFieldTests):
    MODE = ON_SAVE

    def test_nothing_is_written_by_it(self):
        self.assertIn("A change above is felt after “Save”.", self.field.lbl_how.text())


if __name__ == "__main__":
    unittest.main()
