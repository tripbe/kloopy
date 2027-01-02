"""The first tour on the Overview page: what the trackball does as it is, step by step."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import safe_env  # noqa: E402,F401  before kloopy
from tests_support import qt_app  # noqa: E402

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
        self.assertTrue(other.tour_panel.isVisible())
        self.assertEqual(self.store.load_ui_state()["tour_seen"], ["aplus", "adept"])

    def test_the_steps_of_an_a_plus_as_ploopy_ships_it(self):
        win = self.window(own=False)
        before = [list(r) for r in win.keymap]
        win.start_page.btn_tour.click()
        panel = win.tour_panel
        self.assertEqual(self.keys(win), ["buttons", "scroll", "wheels", "gestures", "control", "stuck", "next"])
        self.assertTrue(panel.isVisible())
        self.assertFalse(win.start_page.body.isVisible())
        self.assertEqual(panel.lbl_count.text(), "Tour · step 1 of 6")
        self.assertEqual(self.lit(win), [0, 1, 2, 4, 5])
        self.assertIn("• Button 1: Left click", panel.text.text())
        self.assertTrue(panel.btn_test.isVisible())
        self.assertFalse(panel.btn_back.isEnabled())
        panel.btn_next.click()
        self.assertEqual(self.lit(win), [3])
        self.assertIn("Hold button 4 and roll the ball", panel.text.text())
        self.assertIsNotNone(panel.movie)
        panel.btn_next.click()
        self.assertEqual(self.lit(win), [6, 7])
        self.assertIn("• Right wheel: Turn: scrolls sideways; Press: Control layer on / off", panel.text.text())
        self.assertIsNone(panel.movie)
        panel.btn_next.click()
        self.assertEqual(self.lit(win), [6])
        self.assertIn("Hold the left wheel, flick the ball", panel.text.text())
        self.assertIn("• Up: play or pause music", panel.text.text())  # from Ploopy's sheet
        self.assertIn("music should stop", panel.lbl_try.text())
        panel.btn_next.click()
        self.assertEqual((win.current_layer, self.lit(win)), (2, [1, 2, 3, 4, 5]))  # the picture goes there too
        self.assertIn("Press the right wheel: the buttons now change", panel.text.text())  # the sheet says no more
        self.assertIn("• Button 2: Change the pointer speed (600, 900", panel.text.text())
        self.assertIn("Back: press a wheel.", panel.text.text())
        panel.btn_back.click()
        self.assertEqual((win.current_layer, self.lit(win)), (0, [6]))
        panel.show_step(6)
        self.assertEqual((panel.lbl_count.text(), panel.dots.text(), panel.btn_next.text()), ("Tour", "", "Done"))
        self.assertFalse(panel.btn_cancel.isVisible())
        self.assertEqual([b.accessibleName().split(":")[0] for b in panel.links], ["Buttons", "Firmware"])
        self.assertIn("gestures, speeds and colours need Kloopy's firmware", panel.text.text())
        panel.btn_next.click()
        self.assertFalse(panel.isVisible())
        self.assertTrue(win.start_page.body.isVisible())
        self.assertEqual((win.page, win.current_layer, self.lit(win)), ("overview", 0, []))
        self.assertEqual(win.keymap, before)  # it changes nothing
        self.assertEqual(win.pending_items(), [])

    def test_with_kloopys_firmware_the_gestures_are_the_trackballs_own(self):
        win = self.window()
        win.start_tour()
        win.tour_panel.show_step(3)
        self.assertEqual("music" in win.tour_panel.lbl_try.text(),
                         win.custom_fw_panel.cfg.gestures.keycodes[6] == 0x00AE)
        win.tour_panel.show_step(4)
        self.assertIn("the ring changes its colour", win.tour_panel.text.text())
        win._end_tour()
        win.custom_fw_panel.cfg.gestures.keycodes[6] = 0x0004  # up: the letter A
        win.start_tour()
        self.assertEqual(self.keys(win), ["buttons", "scroll", "wheels", "gestures", "control", "hand", "stuck", "next"])
        win.tour_panel.show_step(3)
        self.assertIn("• Up: A", win.tour_panel.text.text())
        self.assertNotIn("music", win.tour_panel.lbl_try.text())
        self.assertEqual(win.tour_panel.lbl_note.text(), "")
        win.tour_panel.show_step(5)
        pointer = next(title for key, title, _e in PAGES if key == "pointer").replace("&&", "&")
        self.assertIn(f"“{pointer}” has a switch", win.tour_panel.text.text())
        win.tour_panel.links[0].click()  # a link ends the tour and goes there
        self.assertEqual((win.page, win._tour_on), ("pointer", False))

    def test_cancel_at_any_step(self):
        win = self.window()
        win.layer_combo.setCurrentIndex(2)
        win.start_tour()
        win.tour_panel.show_step(1)
        self.assertEqual(win.current_layer, 0)
        win.tour_panel.btn_cancel.click()
        self.assertFalse(win.tour_panel.isVisible())
        self.assertEqual((win.page, win.current_layer, self.lit(win)), ("overview", 2, []))
        win.show_page("buttons")
        win.start_tour()  # and again, from another page
        self.assertEqual((win.page, win.tour_panel.index), ("overview", 0))

    def test_another_page_ends_it(self):
        win = self.window(mode=EXPERT)
        win.show_page("leds")
        win.start_tour()
        win.tour_panel.show_step(4)  # the Control layer
        self.assertEqual(win.current_layer, 2)
        win.show_page("buttons")
        self.assertEqual((win._tour_on, win.page, win.current_layer, self.lit(win)), (False, "buttons", 0, []))
        self.assertTrue(win._nav_items["overview"].isHidden())

    def test_another_mode_ends_it_on_a_page_that_mode_has(self):
        win = self.window(mode=EXPERT)
        win.show_page("midi")
        win.start_tour()
        win.set_ui_mode(BASIC)
        self.assertFalse(win._tour_on)
        self.assertFalse(win.tour_panel.isVisible())
        self.assertTrue(win._page_available(win.page))

    def test_another_trackball_ends_it(self):
        win = self.window()
        win.start_tour()
        win.tour_panel.show_step(4)
        combo = win.device_combo
        combo.setCurrentIndex(next(i for i in range(combo.count()) if "Nano" in combo.itemText(i)))
        combo.activated.emit(combo.currentIndex())
        self.assertEqual(win.model.model_id, "nano2")
        self.assertFalse(win._tour_on)
        self.assertFalse(win.tour_panel.isVisible())
        self.assertEqual(self.lit(win), [])
        win.start_tour()
        self.assertEqual(self.keys(win), ["scroll", "stuck", "next"])

    def test_a_preview_and_its_end_both_end_it(self):
        win = self.window()
        profile = win._full_profile("x")
        win.start_tour()
        win.tour_panel.show_step(4)
        self.assertTrue(win.open_preview(profile, Path("x.json")))
        self.assertFalse(win._tour_on)
        self.assertEqual((self.lit(win), win.page), ([], "changes"))
        win.start_tour()  # in the preview: its own steps
        self.assertTrue(win._tour_on)
        win._leave_preview()
        self.assertFalse(win._tour_on)
        self.assertFalse(win.tour_panel.isVisible())
        self.assertEqual(self.lit(win), [])

    def test_unplugged_ends_it(self):
        win = self.window()
        win.start_tour()
        win.tour_panel.show_step(4)
        win._no_trackball = True  # as reconnect_device() sets it for a real one
        win._refresh_model_specific_ui()
        win._refresh_canvas_and_summary()
        self.assertFalse(win._tour_on)
        self.assertFalse(win.tour_panel.isVisible())
        self.assertEqual(self.lit(win), [])
        win.start_tour()  # nothing to show
        self.assertFalse(win._tour_on)

    def test_another_layers_tab_takes_the_lights_off(self):
        win = self.window()
        win.start_tour()
        win.tour_panel.show_step(4)
        self.assertEqual(self.lit(win), [1, 2, 3, 4, 5])
        win.layer_combo.setCurrentIndex(0)
        self.assertEqual(self.lit(win), [])
        win.layer_combo.setCurrentIndex(2)
        self.assertEqual(self.lit(win), [1, 2, 3, 4, 5])
        self.assertTrue(win._tour_on)

    def test_the_buttons_step_says_which_one_was_pressed(self):
        win = self.window()
        win.start_tour()
        panel, state = win.tour_panel, [False] * win.model.cols
        win.device.get_matrix_state = lambda: list(state)
        self.assertTrue(win._tour_timer.isActive())
        state[0] = True  # held since before: the click on "Take the tour"
        win._tour_listen()
        self.assertFalse(panel.lbl_heard.isVisible())
        state[0] = False
        win._tour_listen()
        state[1] = True
        win._tour_listen()
        self.assertEqual(panel.lbl_heard.text(), "That was button 2: Back. 4 more to find.")
        self.assertEqual(self.lit(win), [0, 1, 2, 4, 5])  # lit while it is held
        state[1] = False
        win._tour_listen()
        self.assertEqual(self.lit(win), [0, 2, 4, 5])
        state[3] = True
        win._tour_listen()
        self.assertIn("button 4: Scroll with the ball. It isn't one of the mouse buttons.", panel.lbl_heard.text())
        state[3] = False
        for col in (0, 2, 4, 5):
            state[col] = True
            win._tour_listen()
            state[col] = False
            win._tour_listen()
        self.assertIn("You found them all.", panel.lbl_heard.text())
        self.assertEqual(self.lit(win), [])
        panel.btn_next.click()
        self.assertFalse(win._tour_timer.isActive())
        self.assertEqual(panel.lbl_heard.text(), "")

    def test_firmware_that_doesnt_tell_leaves_the_step_as_it_is(self):
        from kloopy.hid_device import DeviceRejected
        win = self.window(own=False)
        win.start_tour()

        def refuse():
            raise DeviceRejected("no")

        win.device.get_matrix_state = refuse
        win._tour_listen()
        self.assertFalse(win._tour_timer.isActive())
        self.assertEqual(self.lit(win), [0, 1, 2, 4, 5])
        self.assertTrue(win.tour_panel.btn_test.isVisible())

    def test_other_trackballs_get_the_steps_they_have(self):
        adept = self.window("adept", own=False)
        adept.start_tour()
        self.assertEqual(self.keys(adept), ["buttons", "scroll", "stuck", "next"])
        nano = self.window("nano2")
        nano.start_tour()
        self.assertEqual(self.keys(nano), ["scroll", "stuck", "next"])
        self.assertIn("Hold the button and roll the ball", nano.tour_panel.text.text())
        self.assertIn("Tap it twice", nano.tour_panel.text.text())

    def test_a_changed_trackball_is_described_as_it_is(self):
        win = self.window()
        win._write_single_keycode(0, 1, 0x0004)  # button 2 is a key now
        win._write_single_keycode(0, 6, 0x00D3)  # and no button starts gestures
        win.start_tour()
        self.assertNotIn("gestures", self.keys(win))
        self.assertNotIn("Button 2", win.tour_panel.text.text())
        self.assertEqual(self.lit(win), [0, 2, 4, 5, 6])

    def test_in_expert_mode_it_comes_from_the_help_menu_and_leaves_no_page_behind(self):
        win = self.window(mode=EXPERT)
        self.assertFalse(win._page_available("overview"))
        win.show_page("leds")
        act = next(a for a in win._help_menu.actions() if "Tour" in a.text())
        act.trigger()
        self.assertEqual(win.page, "overview")
        self.assertFalse(win._nav_items["overview"].isHidden())
        win.tour_panel.btn_cancel.click()
        self.assertEqual(win.page, "leds")
        self.assertTrue(win._nav_items["overview"].isHidden())


if __name__ == "__main__":
    unittest.main()
