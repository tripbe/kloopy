"""The button test window, with simulated trackballs beside the one in the main window."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from tests_support import patch_window, qt_app  # noqa: E402

from kloopy import backup_dialog, button_test as bt  # noqa: E402
from kloopy import copy_dialog as cd  # noqa: E402
from kloopy import firmware_log, pages, trackball_names  # noqa: E402
from kloopy import main_window as mw  # noqa: E402
from kloopy.custom_channel import AUTO_LEARN, AUTO_OFF, AUTO_ON, AUTO_PRACTICE, GESTURE_NONE, VAL_EVENTS  # noqa: E402
from kloopy.devices import MODEL_ADEPT, MODEL_APLUS  # noqa: E402
from kloopy.hid_device import DeviceRejected, DiscoveredDevice, HidDeviceError, MockPloopyDevice  # noqa: E402
from kloopy.log_pane import get_logger  # noqa: E402
from kloopy.profiles import ProfileStore  # noqa: E402


class Ball(MockPloopyDevice):
    """Counts its connections: more than one at a time is never right."""

    def __init__(self, path, model=MODEL_APLUS, **kw):
        super().__init__(model=model, **kw)
        self.device_path, self.held, self.opened, self.gone = path, set(), 0, False
        self.writes = []

    def connect(self):
        if self.gone:
            raise HidDeviceError("not there")
        assert not self.connected or self.device_path == "a", "opened twice"  # the main window may reconnect its own
        self.opened += 1
        return super().connect()

    def get_matrix_state(self):
        if self.gone or not self.connected:
            raise HidDeviceError("gone")
        return [c in self.held for c in range(self.model.cols)]

    def set_keycode(self, *a, **kw):
        self.writes.append(a)
        return super().set_keycode(*a, **kw)


class ButtonTestCase(unittest.TestCase):
    MAIN = {}

    def setUp(self):
        self.app = qt_app()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.main, self.other = Ball("a", **self.MAIN), Ball("b", MODEL_ADEPT)
        self.other.connected = False
        self.balls = {"a": self.main, "b": self.other}
        self.list = [self.found("a")]
        for module in (firmware_log, trackball_names):
            self.patch(mock.patch.object(module, "default_config_dir", lambda: self.tmp))
        self.win = mw.MainWindow(device=self.main, store=ProfileStore(base_dir=self.tmp / "s"))
        self.patch(mock.patch.object(self.win, "_find_trackballs", lambda: list(self.list)))
        self.patch(mock.patch.object(self.win, "_device_for", lambda f: self.balls[f.path]))
        self.win._serial = "E660SERIALa"
        self.win.set_ui_mode(pages.EXPERT)
        self.win.show()
        self.now = 1000.0
        self.patch(mock.patch.object(bt.time, "monotonic", lambda: self.now))
        self.addCleanup(self.close)

    def patch(self, p):
        p.start()
        self.addCleanup(p.stop)

    def close(self):
        dlg = self.win._open_flash_dialog()
        if dlg is not None:
            dlg.close()
        self.win.close()

    def found(self, path):
        model = self.balls[path].model
        return DiscoveredDevice(path, model, model.name, 0x5043, 1, "E660SERIAL" + path, "3-1")

    def real(self):
        """The windows that write only open for a real trackball."""
        test = self

        class Fake(Ball):
            def __new__(cls, device_path=None, **_kw):
                return test.balls[device_path]

            def __init__(self, **_kw):
                pass

        self.patch(patch_window("PloopyDevice", Fake))
        for ball in self.balls.values():
            ball.__class__ = Fake

    def open(self):
        self.win.btn_live_test.click()
        self.win._poll_timer.stop()
        return self.win._button_test

    def tick(self, seconds=0.05):
        self.now += seconds
        self.win._poll_matrix()

    def press(self, ball, col):
        ball.held = {col}
        self.tick()

    def card(self, path):
        return next(t for (p, _s), t in self.win._button_test.tested.items() if p == path)

    def lit(self, path):
        return [i for i, on in enumerate(self.card(path).card.picture._pressed_cols) if on]


class ButtonTests(ButtonTestCase):
    def test_on_another_page(self):
        self.win.show_page("pointer")
        dlg = self.open()
        self.assertFalse(dlg.isModal())
        self.assertTrue(self.win.centralWidget().isEnabled())
        self.press(self.main, 2)
        self.assertEqual(self.lit("a"), [2])
        self.assertEqual(self.card("a").lbl_last.text(), f"#3 {MODEL_APLUS.buttons[2].name}: Forward (Btn 5) (layer 0)")
        self.assertEqual(self.win.canvas._pressed_cols[2], True)
        self.main.held = set()
        self.tick()
        self.assertEqual(self.lit("a"), [])
        self.assertIn("#3", self.card("a").lbl_last.text())  # the last one stays
        self.assertTrue(self.card("a").card.lbl_title.isHidden())  # only one
        self.assertEqual(self.main.writes, [])

    def test_the_active_layer(self):
        self.win.keymap[2][1] = self.win._saved_keymap[2][1] = 0x0004
        self.win._saved_keymap[2][2] = 0x0001
        self.open()
        self.main.active_layer = 2
        for _ in range(bt.STATE_EVERY + 1):
            self.tick()
        self.press(self.main, 1)
        self.assertIn(": A (layer 2)", self.card("a").lbl_last.text())
        self.press(self.main, 2)
        self.assertIn("Forward (Btn 5) (layer 0)", self.card("a").lbl_last.text())
        self.win._saved_keymap[0][2] = 0x0005  # a change stored meanwhile
        self.press(self.main, 3)
        self.press(self.main, 2)
        self.assertIn(": B (layer 0)", self.card("a").lbl_last.text())

    def test_a_button_held_when_it_opens_is_no_press(self):
        self.main.held = {0}
        self.open()
        self.tick()
        self.assertEqual((self.lit("a"), self.card("a").lbl_last.text()), ([0], bt.PRESS_OR_GESTURE))

    def test_two_trackballs_that_come_and_go(self):
        dlg = self.open()
        self.list.append(self.found("b"))
        self.tick()
        self.assertEqual(len(dlg.tested), 1)
        self.tick(bt.SCAN_S)
        self.assertEqual((len(dlg.tested), self.other.opened), (2, 1))
        self.assertEqual([self.card(p).card.lbl_title.text() for p in "ab"], ["In Kloopy's window", "Also connected"])
        self.press(self.other, 0)
        self.assertEqual((self.lit("a"), self.lit("b")), ([], [0]))
        self.assertFalse(any(self.win.canvas._pressed_cols))
        self.other.gone = True  # unplugged during the test
        self.tick()
        self.assertEqual((len(dlg.tested), self.other.connected), (1, False))
        self.press(self.main, 1)
        self.assertEqual(self.lit("a"), [1])
        self.list.pop()
        self.tick(bt.SCAN_S)
        self.other.gone, self.other.held = False, set()
        self.list.append(self.found("b"))
        self.tick(bt.SCAN_S)
        self.assertEqual((len(dlg.tested), self.other.opened), (2, 2))

    def test_the_main_ones_absence_does_not_make_it_ours(self):
        """Opened here, the main window couldn't pick it up again."""
        dlg = self.open()
        self.main.gone = True
        self.tick()
        self.assertEqual(dlg.lbl_empty.text(), bt.NOBODY)
        self.main.gone, self.main.connected, opened = False, False, self.main.opened
        self.tick(bt.SCAN_S)
        self.assertEqual((len(dlg.tested), self.main.opened), (0, opened))
        self.main.connected = True
        self.tick(bt.SCAN_S)
        self.assertEqual(len(dlg.tested), 1)

    def test_lets_go_before_the_other_windows(self):
        self.list.append(self.found("b"))
        self.real()
        dlg = self.open()
        self.assertTrue(self.other.connected)
        windows = [self.win._open_build_flash_dialog]
        if backup_dialog.available():  # not on Windows
            windows.append(self.win._open_backup_dialog)
        for opened in windows:
            opened()
            self.assertFalse(self.other.connected)  # at once, not at the next tick
            with mock.patch.object(self.main, "get_matrix_state", side_effect=AssertionError("read")):
                self.tick(bt.SCAN_S)
            self.assertEqual((dlg.lbl_empty.text(), self.other.connected), (bt.PAUSED, False))
            self.win._open_flash_dialog().close()
            self.tick()
            self.assertEqual((len(dlg.tested), self.other.connected), (2, True))

    def test_starting_a_copy(self):
        self.balls["b"] = self.other = Ball("b")
        self.other.connected = False
        self.list.append(self.found("b"))
        self.open()
        self.assertTrue(self.other.connected)
        self.real()
        self.win._open_copy_dialog()  # Ball.connect() fails if it were still open
        dlg = self.win._open_flash_dialog()
        dlg._timer.stop()
        self.assertEqual((dlg.stage, dlg.status.text()), ("press", cd.PRESS_FROM))
        self.assertEqual(self.other.opened, 2)

    def test_during_a_preview(self):
        """It goes on with the real trackball and what is on it, not with the file."""
        dlg = self.open()
        preview = MockPloopyDevice(model=MODEL_APLUS)
        self.win._preview = mock.Mock()
        self.win._preview.live.device, self.win.device = self.main, preview
        self.win._saved_keymap = [[0x0004] * MODEL_APLUS.cols] * 8
        self.press(self.main, 2)
        self.assertEqual(len(dlg.tested), 1)
        self.assertIn("Forward", self.card("a").lbl_last.text())
        self.assertFalse(self.win.canvas._pressed_cols[2])
        self.win._preview, self.win.device = None, self.main

    def test_firmware_that_reports_nothing(self):
        with mock.patch.object(bt.CustomChannelClient, "probe_telemetry", return_value=None):
            dlg = self.open()
            self.assertEqual(self.card("a").lbl_note.text(), bt.NOT_KLOOPY)
            self.press(self.main, 2)
            self.assertTrue(self.card("a").lbl_note.isHidden())  # this one does
            dlg.release()
            with mock.patch.object(self.main, "get_matrix_state", side_effect=DeviceRejected("no")) as asked:
                self.tick()
                self.tick()
            self.assertEqual((asked.call_count, self.card("a").lbl_note.text()), (1, bt.NOT_KLOOPY))
            dlg.release()
        tel = self.win.custom_fw_panel.telemetry
        with mock.patch.object(bt.CustomChannelClient, "probe_telemetry",
                               return_value=mock.Mock(wraps=tel, build_flags=0x01, active_layer=0)):
            self.tick()
            self.assertEqual(self.card("a").lbl_note.text(), bt.NOT_BUILT_IN)

    def test_one_window_that_remembers_its_size(self):
        dlg = self.open()
        self.win._open_button_test()
        self.assertIs(self.win._button_test, dlg)
        dlg.resize(500, 610)
        self.win._poll_timer.start()
        dlg.close()
        self.assertFalse(self.win._poll_timer.isActive())
        self.assertIsNone(self.win._button_test)
        self.assertTrue(self.main.connected)
        dlg = self.open()
        self.assertEqual((dlg.width(), dlg.height()), (500, 610))

    def test_basic_mode_has_it_in_the_view_menu(self):
        self.win.set_ui_mode(pages.BASIC)
        next(a for a in self.win.view_menu.actions() if a.text() == "Button test").trigger()
        self.assertTrue(self.win._button_test.isVisible())
        self.win.set_ui_mode(pages.EXPERT)
        self.assertTrue(self.win._button_test.isVisible())

    def test_closing_kloopy_lets_go(self):
        self.list.append(self.found("b"))
        self.open()
        self.win.close()
        self.assertFalse(self.other.connected)

    def test_no_serial_number_in_the_log(self):
        self.list.append(self.found("b"))
        with self.assertLogs(get_logger(), "DEBUG") as log:
            self.open()
            self.other.gone = True
            self.tick()
            self.tick(bt.SCAN_S)
            self.tick(bt.SCAN_S)
        said = [r.getMessage() for r in log.records if "Button test" in r.getMessage()]
        self.assertEqual(len(said), 2)  # stopped, can't read it: once each
        self.assertNotIn("SERIAL", "".join(f"{r.device}{r.getMessage()}" for r in log.records))


class GestureTests(ButtonTestCase):
    def last(self, path="a"):
        return self.card(path).lbl_last.text()

    def test_one_that_fires(self):
        self.open()
        name = self.card("a").link.labels_for(0)[0][0]
        self.assertTrue(name)
        self.main.simulate_gesture([(5, 0, GESTURE_NONE), (50, -50, 7)], fired=GESTURE_NONE)
        self.main._events.pop()  # still moving
        self.tick()
        self.assertEqual(self.last(), "Gesture ↗")
        self.main.simulate_gesture([(60, 0, 0)], fired=0)
        self.tick()
        self.assertEqual(self.last(), f"Gesture →: {name} (every layer)")
        self.assertEqual(self.main.writes, [])

    def test_one_that_does_not(self):
        self.open()
        self.main.simulate_gesture([(3, 1, GESTURE_NONE)])
        self.tick()
        self.assertEqual(self.last(), bt.TOO_LITTLE)

    def test_the_modes(self):
        self.open()
        mode = self.card("a").lbl_mode
        for auto in (AUTO_ON, AUTO_LEARN, AUTO_PRACTICE):
            self.main.simulate_auto_gestures(auto)
            self.tick()
            self.assertEqual((mode.text(), mode.isHidden()), (bt.MODES[auto], False))
        self.main.simulate_gesture([(60, 0, 0)], fired=0, sent=False)
        self.tick()
        self.assertIn("only practice", self.last())
        self.main.simulate_auto_gestures(AUTO_OFF)
        self.tick()
        self.assertTrue(mode.isHidden())

    def test_two_trackballs(self):
        self.list.append(self.found("b"))
        self.open()
        self.other.simulate_gesture([(60, 0, 0)], fired=0)
        self.tick()
        self.assertEqual(self.last("a"), bt.PRESS_OR_GESTURE)
        self.assertTrue(self.last("b").startswith("Gesture →: "))

    def test_the_guides_lease_survives(self):
        asked, xfer = [], self.main.xfer

        def spy(cmd, *args):
            if len(args) > 2 and args[1] == VAL_EVENTS:
                asked.append(args[2])
            return xfer(cmd, *args)

        self.patch(mock.patch.object(self.main, "xfer", spy))
        dlg = self.open()
        for _ in range(10):
            self.tick(1)
        self.assertGreater(len(asked), 1)  # renewed
        dlg.close()
        self.assertTrue(all(asked))  # 0 would end it for the guide, too
        self.assertTrue(self.main.events_active())
        self.assertIsNone(self.main.on_event)
        self.now += bt.LEASE_S
        self.assertFalse(self.main.events_active())  # and without a guide it runs out

    def test_firmware_without_events(self):
        self.main.events_supported = False
        self.open()
        self.assertEqual((self.card("a").lbl_note.text(), self.last()), (bt.NO_EVENTS, bt.PRESS))
        self.press(self.main, 2)
        self.assertEqual((self.lit("a"), self.card("a").lbl_note.text()), ([2], bt.NO_EVENTS))

    def test_names_in_a_preview_are_left_alone(self):
        with mock.patch("kloopy.hud_link.set_action_names") as names:
            self.open()
            self.main.simulate_gesture([(60, 0, 0)], fired=0)
            self.tick()
        names.assert_not_called()


class GesturesPerLayerTests(ButtonTestCase):
    MAIN = {"layer_gestures": True}

    def test_the_layer_it_comes_from(self):
        col = self.main.model.gesture_cells_col
        self.main._keymap[2][col], self.main._keymap[2][col + 1] = 0x0004, 0x0001
        self.open()
        self.main.active_layer = 2
        self.main.simulate_gesture([(60, 0, 0)], fired=0)
        self.tick()
        self.assertEqual(self.card("a").lbl_last.text(), "Gesture →: A (layer 2)")
        self.main.simulate_gesture([(60, 60, 1)], fired=1)
        self.tick()
        self.assertTrue(self.card("a").lbl_last.text().endswith("(layer 0)"))


if __name__ == "__main__":
    unittest.main()
