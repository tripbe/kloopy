"""The first tour, in a window of its own: what the trackball does as it is, step by step."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import safe_env  # noqa: E402,F401  before kloopy
from tests_support import qt_app  # noqa: E402

from PyQt6.QtCore import QPoint, Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QLabel, QPushButton  # noqa: E402

from kloopy.devices import MODELS_BY_ID  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402
from kloopy.main_window import MainWindow  # noqa: E402
from kloopy.pages import BASIC, EXPERT, PAGES  # noqa: E402
from kloopy.profiles import ProfileStore  # noqa: E402


class TourTests(unittest.TestCase):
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

    def keys(self, win):
        return [s.key for s in win.tour_panel.steps]

    def lit(self, win):
        return [c for c, on in enumerate(win.tour_window.picture._pressed_cols) if on]

    def main_lit(self, win):
        return [c for c, on in enumerate(win.canvas._pressed_cols) if on]

    def test_it_is_offered_once_for_a_kind_of_trackball(self):
        win = self.window()
        page = win.start_page
        self.assertTrue(page.offer.isVisible())
        self.assertFalse(page.btn_tour.isVisible())
        page.offer.btn_later.click()
        self.assertFalse(page.offer.isVisible())
        self.assertTrue(page.btn_tour.isVisible())  # on request it stays
        self.assertEqual(self.store.load_ui_state()["tour_seen"], ["aplus"])
        again = self.window(store=self.store)
        self.assertFalse(again.start_page.offer.isVisible())
        other = self.window("adept", store=self.store)
        self.assertTrue(other.start_page.offer.isVisible())
        other.start_page.offer.btn_take.click()
        self.assertTrue(other.tour_window.isVisible())
        self.assertFalse(other.start_page.offer.isVisible())
        self.assertEqual(self.store.load_ui_state()["tour_seen"], ["aplus", "adept"])

    def test_the_steps_of_an_a_plus_as_ploopy_ships_it(self):
        win = self.window(own=False)
        before = [list(r) for r in win.keymap]
        win.start_page.offer.btn_later.click()
        win.start_page.btn_tour.click()
        tour = win.tour_window
        self.assertEqual(self.keys(win), ["buttons", "scroll", "wheels", "gestures", "control", "stuck", "next"])
        self.assertTrue(tour.isVisible())
        self.assertEqual(tour.windowTitle(), "Tour of Your Trackball · 1 of 6")
        self.assertEqual(self.lit(win), [0, 1, 2, 4, 5])
        self.assertEqual(tour.lead.text(), "These are the mouse buttons, lit in the picture:")
        self.assertIn("• Button 1: Left click", tour.text.text())
        self.assertFalse(tour.btn_back.isEnabled())
        tour.btn_next.click()
        self.assertEqual(self.lit(win), [3])
        self.assertIn("Hold button 4 and roll the ball", tour.lead.text())
        self.assertFalse(tour.text.isVisible())
        self.assertIsNotNone(tour.movie)
        tour.btn_next.click()
        self.assertEqual(self.lit(win), [6, 7])
        self.assertIn("• Right wheel: Turn: scrolls sideways; Press: Control layer on / off", tour.text.text())
        self.assertIsNone(tour.movie)
        tour.btn_next.click()
        self.assertEqual(self.lit(win), [6])
        self.assertIn("Hold the left wheel, flick the ball", tour.lead.text())
        self.assertIn("• Up: play or pause music", tour.text.text())  # from Ploopy's sheet
        self.assertIn("• Up-left: undo", tour.text2.text())  # eight lines: two columns
        self.assertIn("music should stop", tour.lbl_try.text())
        tour.btn_next.click()
        self.assertEqual((tour.picture._layer, self.lit(win)), (2, [1, 2, 3, 4, 5]))  # the window's picture goes there
        self.assertEqual(tour.lead.text(), "Press the right wheel: the buttons now change the trackball itself.")
        self.assertIn("• Button 2: Change the pointer speed (600, 900", tour.text.text())
        self.assertIn("Back: press a wheel.", tour.text.text())
        tour.btn_back.click()
        self.assertEqual((tour.picture._layer, self.lit(win)), (0, [6]))
        tour.show_step(6)
        self.assertEqual((tour.windowTitle(), tour.dots.text(), tour.btn_next.text()), ("Tour of Your Trackball", "", "Done"))
        self.assertFalse(tour.btn_cancel.isVisible())
        self.assertEqual([b.accessibleName().split(":")[0] for b in tour.links], ["Buttons", "Firmware"])
        self.assertIn("gestures, speeds and colours need Kloopy's firmware", tour.lead.text())
        tour.btn_next.click()
        self.assertFalse(tour.isVisible())
        self.assertFalse(win._tour_on)
        # the main window was left alone, and so was the trackball
        self.assertEqual((win.page, win.current_layer, self.main_lit(win)), ("overview", 0, []))
        self.assertEqual(win.keymap, before)
        self.assertEqual(win.pending_items(), [])

    def test_with_kloopys_firmware_the_gestures_are_the_trackballs_own(self):
        win = self.window()
        win.start_tour()
        tour = win.tour_window
        tour.show_step(3)
        self.assertEqual("music" in tour.lbl_try.text(), win.custom_fw_panel.cfg.gestures.keycodes[6] == 0x00AE)
        tour.show_step(4)
        self.assertIn("the ring changes its colour", tour.lead.text())
        tour.close()
        win.custom_fw_panel.cfg.gestures.keycodes[6] = 0x0004  # up: the letter A
        win.start_tour()
        self.assertEqual(self.keys(win), ["buttons", "scroll", "wheels", "gestures", "control", "hand", "stuck", "next"])
        tour.show_step(3)
        self.assertIn("• Up: A", tour.text.text())
        self.assertNotIn("music", tour.lbl_try.text())
        self.assertFalse(tour.lbl_note.isVisible())
        tour.show_step(5)
        pointer = next(title for key, title, _e in PAGES if key == "pointer").replace("&&", "&")
        self.assertIn(f"“{pointer}” has a switch", tour.lead.text())
        tour.links[0].click()  # a link ends the tour and goes there
        self.assertEqual((win.page, win._tour_on, tour.isVisible()), ("pointer", False, False))

    def test_skip_at_any_step_and_the_main_window_stays_as_it_was(self):
        win = self.window()
        win.show_page("leds")
        win.layer_combo.setCurrentIndex(2)
        win.start_tour()
        tour = win.tour_window
        tour.show_step(1)
        self.assertEqual((win.page, win.current_layer, self.main_lit(win)), ("leds", 2, []))
        tour.btn_cancel.click()
        self.assertFalse(tour.isVisible())
        self.assertEqual((win._tour_on, win.page, win.current_layer), (False, "leds", 2))
        win.start_tour()  # and again
        self.assertEqual((tour.isVisible(), tour.index), (True, 0))
        tour.reject()  # Esc
        self.assertFalse(win._tour_on)

    def test_pages_and_modes_dont_end_it(self):
        win = self.window()
        win.start_tour()
        win.show_page("buttons")
        win.set_ui_mode(EXPERT)
        win.layer_combo.setCurrentIndex(1)
        self.assertTrue(win._tour_on)
        self.assertTrue(win.tour_window.isVisible())
        self.assertEqual(self.lit(win), [0, 1, 2, 4, 5])
        self.assertFalse(win._page_available("overview"))  # expert mode has no such page, and needs none for it

    def test_another_trackball_ends_it(self):
        win = self.window()
        win.start_tour()
        win.tour_window.show_step(4)
        combo = win.device_combo
        combo.setCurrentIndex(next(i for i in range(combo.count()) if "Nano" in combo.itemText(i)))
        combo.activated.emit(combo.currentIndex())
        self.assertEqual(win.model.model_id, "nano2")
        self.assertFalse(win._tour_on)
        self.assertFalse(win.tour_window.isVisible())
        win.start_tour()
        self.assertEqual(self.keys(win), ["scroll", "stuck", "next"])

    def test_a_preview_and_its_end_both_end_it(self):
        win = self.window()
        profile = win._full_profile("x")
        win.start_tour()
        win.tour_window.show_step(4)
        self.assertTrue(win.open_preview(profile, Path("x.json")))
        self.assertFalse(win._tour_on)
        self.assertFalse(win.tour_window.isVisible())
        win.start_tour()  # in the preview: its own steps
        self.assertTrue(win._tour_on)
        win._leave_preview()
        self.assertFalse(win._tour_on)
        self.assertFalse(win.tour_window.isVisible())

    def test_unplugged_ends_it(self):
        win = self.window()
        win.start_tour()
        win.tour_window.show_step(4)
        win._no_trackball = True  # as reconnect_device() sets it for a real one
        win._refresh_model_specific_ui()
        win._refresh_canvas_and_summary()
        self.assertFalse(win._tour_on)
        self.assertFalse(win.tour_window.isVisible())
        win.start_tour()  # nothing to show
        self.assertFalse(win._tour_on)

    def test_the_buttons_step_says_which_click_arrived(self):
        """Clicks come from the system, so this works with any firmware: also Ploopy's, which answers the
        request for pressed buttons with nothing."""
        for own in (False, True):
            win = self.window(own=own)
            win.device.get_matrix_state = lambda: self.fail("the tour doesn't ask the trackball")
            win.start_tour()
            tour = win.tour_window
            spot = QPoint(20, 20)  # an empty place in the window
            QTest.mouseClick(tour, Qt.MouseButton.BackButton, pos=spot)
            self.assertEqual(tour.lbl_heard.text(), "Back arrived. 4 more to find.")
            self.assertEqual(self.lit(win), [0, 2, 4, 5])  # found: dark
            QTest.mouseClick(tour, Qt.MouseButton.BackButton, pos=spot)
            self.assertEqual(tour.lbl_heard.text(), "Back arrived. 4 more to find.")
            for button in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton, Qt.MouseButton.MiddleButton,
                           Qt.MouseButton.ForwardButton):
                QTest.mouseClick(tour, button, pos=spot)
            self.assertEqual(tour.lbl_heard.text(), "Forward arrived. You found them all.")
            self.assertEqual(self.lit(win), [])
            tour.btn_next.click()
            self.assertFalse(tour.lbl_heard.isVisible())
            QTest.mouseClick(tour, Qt.MouseButton.RightButton, pos=spot)  # another step doesn't listen
            self.assertFalse(tour.lbl_heard.isVisible())
            tour.close()

    def test_a_click_no_button_of_this_trackball_sends(self):
        win = self.window()
        win._write_single_keycode(0, 1, 0x0004)  # button 2 was Back
        win.start_tour()
        QTest.mouseClick(win.tour_window, Qt.MouseButton.BackButton, pos=QPoint(20, 20))
        self.assertEqual(win.tour_window.lbl_heard.text(),
                         "Back arrived. None of this trackball's buttons sends it now. 4 more to find.")

    def test_other_trackballs_get_the_steps_they_have(self):
        adept = self.window("adept", own=False)
        adept.start_tour()
        self.assertEqual(self.keys(adept), ["buttons", "scroll", "stuck", "next"])
        nano = self.window("nano2")
        nano.start_tour()
        self.assertEqual(self.keys(nano), ["scroll", "stuck", "next"])
        self.assertIn("Hold the button and roll the ball", nano.tour_window.lead.text())
        self.assertIn("Tap it twice", nano.tour_window.lead.text())

    def test_a_changed_trackball_is_described_as_it_is(self):
        win = self.window()
        win._write_single_keycode(0, 1, 0x0004)  # button 2 is a key now
        win._write_single_keycode(0, 6, 0x00D3)  # and no button starts gestures
        win.start_tour()
        self.assertNotIn("gestures", self.keys(win))
        self.assertNotIn("Button 2", win.tour_window.text.text())
        self.assertEqual(self.lit(win), [0, 2, 4, 5, 6])

    def test_closing_the_main_window_closes_it(self):
        win = self.window()
        win.start_tour()
        win.close()
        self.assertFalse(win.tour_window.isVisible())
        self.assertFalse(win._tour_on)

    def test_a_moving_picture_keeps_its_height_and_the_last_page_its_words(self):
        win = self.window(own=False)
        win.start_tour()
        tour = win.tour_window
        tour.show_step(1)
        self.app.processEvents()
        picture = tour.movie.picture
        self.assertGreaterEqual(picture.height(), picture.minimumHeight())  # not under its caption and button
        self.assertLessEqual(picture.geometry().bottom(), tour.movie.btn_play.geometry().top())
        tour.show_step(len(tour.steps) - 1)
        self.app.processEvents()
        for link in tour.links:
            self.assertLessEqual(link.fontMetrics().horizontalAdvance(link.text()) + 34, link.width(), link.text())

    def test_nothing_in_a_step_lies_on_something_else(self):
        for model, own in (("aplus", False), ("aplus", True), ("adept", False), ("adept", True), ("nano2", True)):
            for larger in (False, True):
                win = self.window(model, own)
                tour = win.tour_window
                if larger:  # as the fonts of other systems are
                    font = tour.font()
                    font.setPointSizeF(font.pointSizeF() * 1.25)
                    tour.setFont(font)
                win.start_tour()
                for index, step in enumerate(tour.steps):
                    tour.show_step(index)
                    for _ in range(3):
                        self.app.processEvents()
                    parts = [w for w in (tour.title, tour.lead, tour.text, tour.text2, tour.lbl_try, tour.lbl_heard,
                                         tour.lbl_note, tour.dots, tour.btn_next, tour.btn_back, tour.btn_cancel,
                                         tour.picture, *tour.links,
                                         *((tour.movie.picture, tour.movie.caption, tour.movie.btn_play)
                                           if tour.movie is not None else ()))
                             if w.isVisible()]
                    rects = [(w, w.rect().translated(w.mapTo(tour, w.rect().topLeft()))) for w in parts]
                    name = lambda w: w.text()[:30] if isinstance(w, (QLabel, QPushButton)) else type(w).__name__  # noqa: E731
                    for n, (a, ra) in enumerate(rects):
                        self.assertTrue(tour.rect().contains(ra), (model, own, larger, step.key, a.objectName()))
                        self.assertGreaterEqual(a.height(), a.minimumHeight())
                        for b, rb in rects[n + 1:]:
                            self.assertFalse(ra.intersects(rb), (model, own, larger, step.key, name(a), ra, name(b), rb))
                tour.close()

    def test_in_expert_mode_it_comes_from_the_help_menu(self):
        win = self.window(mode=EXPERT)
        win.show_page("leds")
        act = next(a for a in win._help_menu.actions() if "Tour" in a.text())
        act.trigger()
        self.assertTrue(win.tour_window.isVisible())
        self.assertEqual(win.page, "leds")


if __name__ == "__main__":
    unittest.main()
