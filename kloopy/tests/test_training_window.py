"""The training window, with a simulated trackball."""

import os
import random
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PyQt6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PyQt6.QtGui import QWheelEvent  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

import test_button_test as tb  # noqa: E402
from kloopy import training_window as tw  # noqa: E402
from kloopy.custom_channel import (  # noqa: E402
    AUTO_OFF, AUTO_PRACTICE, GESTURE_NONE, RT_TARGET_GESTURES, VAL_EVENTS, VAL_RUNTIME, CustomChannelClient)
from kloopy.hid_device import HidDeviceError, MockPloopyDevice  # noqa: E402
from kloopy.training import DIRECTIONS, GESTURES_OFF, OWN_GESTURES, SCROLL  # noqa: E402


class TaskTests(unittest.TestCase):
    def test_directions_twice_the_second_time_mixed(self):
        for four, n in ((False, 8), (True, 4)):
            tasks = tw.direction_tasks(four, random.Random(1))
            ways = [min(t[1]) for t in tasks]
            self.assertEqual(len(ways), 2 * n)
            self.assertEqual(ways[0], 6)  # up first
            self.assertEqual(sorted(ways[:n]), sorted(ways[n:]))
            self.assertNotEqual(ways[:n], ways[n:])

    def test_an_action_on_two_directions_is_asked_once(self):
        tasks = tw.gesture_tasks({0: "Copy", 2: "Paste", 4: "Copy"}, random.Random(1))
        self.assertEqual({t[0]: t[1] for t in tasks}, {"Copy": {0, 4}, "Paste": {2}})

    def test_a_wrong_answer_shows_the_way_and_counts_once(self):
        f = tw.Flicks([("Copy", frozenset({0}), False), ("Paste", frozenset({2}), False)])
        self.assertFalse(f.shown)
        self.assertFalse(f.answer(3))
        self.assertFalse(f.answer(4))
        self.assertTrue(f.shown)
        self.assertTrue(f.answer(0))
        f.next()
        self.assertFalse(f.shown)
        self.assertTrue(f.answer(2))
        f.next()
        self.assertTrue(f.done)
        self.assertEqual((f.first_try, f.missed), (1, ["Copy"]))


class WindowTests(tb.ButtonTestCase):
    def setUp(self):
        super().setUp()
        self.pauses = []
        self.patch(mock.patch.object(tw, "pause_guide", lambda: self.pauses.append(self.now) or True))

    def open(self):
        self.win._open_training()
        dlg = self.win._training
        self.assertIsNotNone(dlg)
        dlg._timer.stop()  # the tests tick
        self.addCleanup(lambda: self.win._close_training())
        return dlg

    def step(self, dlg, seconds=0.1):
        self.now += seconds
        dlg.tick()

    def flick(self, dlg, direction):
        self.main.simulate_gesture([(30, 0, direction)], fired=direction, sent=False)
        self.step(dlg)

    def right(self, dlg):
        self.flick(dlg, min(dlg.flicks.right))
        self.step(dlg, tw.SHOW_S)

    def wheel(self, dlg, pixels):
        dlg.wheelEvent(QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(0, int(pixels)), QPoint(0, 0),
                                   Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                                   Qt.ScrollPhase.NoScrollPhase, False))

    def to_scrolling(self, dlg):
        dlg.again(SCROLL)
        with mock.patch.object(dlg, "underMouse", lambda: True):
            dlg.btn_go.click()

    def test_all_three_and_nothing_stored(self):
        keymap, stored = self.main.get_keymap(), dict(self.main._ext_stored)
        before = CustomChannelClient(self.main.xfer).read_all()
        dlg = self.open()
        self.assertEqual(len(list((self.tmp / "s").rglob("*pre_training*.json"))), 1)
        self.assertTrue(dlg.btn_go.isEnabled())
        dlg.btn_go.click()
        self.assertEqual(dlg.now, DIRECTIONS)
        self.assertEqual(dlg.ring.target, 6)
        while dlg.now == DIRECTIONS:
            self.right(dlg)
        self.assertEqual(dlg.results[DIRECTIONS][0], "16 of 16 at the first try")
        self.assertEqual(dlg.now, OWN_GESTURES)
        self.assertEqual(dlg.ring.target, GESTURE_NONE)
        self.assertNotIn(dlg.flicks.asked, [a for a, _k in dlg.ring.labels])  # not given away
        self.flick(dlg, next(d for d in range(8) if d not in dlg.flicks.right))
        self.assertIn("✗", dlg.lbl_last.text())
        self.assertEqual(dlg.ring.target, min(dlg.flicks.right))
        missed = dlg.flicks.asked
        while dlg.now == OWN_GESTURES:
            self.right(dlg)
        self.assertIn(missed, dlg.results[OWN_GESTURES][1])
        self.assertEqual(dlg.now, SCROLL)
        self.assertFalse(self.main._rt_drag_scroll)
        with mock.patch.object(dlg, "underMouse", lambda: False):
            dlg.btn_go.click()  # the pointer would be stuck outside
        self.assertFalse(self.main._rt_drag_scroll)
        with mock.patch.object(dlg, "underMouse", lambda: True):
            dlg.btn_go.click()
        self.assertTrue(self.main._rt_drag_scroll)
        for _ in range(tw.MARKS):
            self.wheel(dlg, -dlg.strip.away)
            self.step(dlg, 1)
        self.assertEqual(dlg.results[SCROLL][0], "5 of 5 marks, 5 at the first stop")
        self.assertIs(dlg.stack.currentWidget(), dlg.end_page)
        self.assertIn("Everything is as it was", dlg.lbl_title.text())
        self.assertFalse(self.main._rt_drag_scroll)
        self.assertEqual(self.main.writes, [])
        self.assertEqual(self.main.get_keymap(), keymap)
        self.assertEqual(self.main._ext_stored, stored)
        self.assertEqual(CustomChannelClient(self.main.xfer).read_all(), before)
        self.assertGreater(len(self.pauses), 1)
        dlg.btn_go.click()
        self.assertIsNone(self.win._training)
        self.assertIsNone(self.main.on_event)

    def test_stopping_beside_the_mark(self):
        dlg = self.open()
        self.to_scrolling(dlg)
        self.step(dlg, 5)
        self.assertEqual(dlg._marks, 0)  # not moved yet: no stop
        self.wheel(dlg, -dlg.strip.away - 100)
        self.step(dlg, 1)
        self.assertIn("further up", dlg.lbl_last.text())
        self.wheel(dlg, -dlg.strip.away)
        self.step(dlg, 1)
        self.assertEqual((dlg._marks, dlg._stops), (1, 0))

    def press(self, dlg):
        self.main.simulate_auto_gestures(AUTO_OFF)
        self.step(dlg)
        self.step(dlg)

    def test_it_doesnt_pause_by_itself(self):
        """The firmware answers each request for events with the mode, first with "off"."""
        dlg = self.open()
        dlg.btn_go.click()
        for _ in range(60):
            self.step(dlg)
            self.assertEqual(dlg.btn_go.text(), "Skip (Space)")

    def test_holding_a_button_out_of_habit_works_too(self):
        dlg = self.open()
        dlg.btn_go.click()
        self.step(dlg)
        for _ in range(4):
            at = dlg.flicks.at
            self.press(dlg)
            self.assertEqual(dlg.btn_go.text(), "Skip (Space)")
            self.assertIn("don't need a button", dlg.lbl_last.text())
            self.assertEqual(self.main._auto_state[0], AUTO_PRACTICE)
            self.right(dlg)
            self.assertEqual(dlg.flicks.at, at + 1)
        self.assertEqual(dlg.flicks.first_try, 4)

    def test_a_long_rest_pauses(self):
        dlg = self.open()
        dlg.btn_go.click()
        self.step(dlg)
        self.now += 180
        self.main._events_until = self.now + 10
        self.main.simulate_auto_gestures(AUTO_OFF)
        self.step(dlg)
        self.assertEqual(dlg.btn_go.text(), "Go On (Space)")

    def test_two_quick_presses_pause(self):
        dlg = self.open()
        dlg.btn_go.click()
        self.step(dlg)
        self.press(dlg)
        self.press(dlg)
        self.assertEqual((dlg.lbl_title.text(), dlg.btn_go.text()), ("Paused", "Go On (Space)"))
        dlg.btn_go.click()
        self.step(dlg)
        self.assertEqual(dlg.btn_go.text(), "Skip (Space)")
        self.to_scrolling(dlg)
        self.main._rt_drag_scroll = False
        self.step(dlg, 1)
        self.assertEqual(dlg.btn_go.text(), "Go On (Space)")

    def test_keys(self):
        dlg = self.open()
        dlg.btn_go.click()
        QTest.keyClick(dlg.btn_go, Qt.Key.Key_Space)
        self.assertEqual(dlg.flicks.at, 1)
        self.assertEqual(len(dlg.flicks.missed), 1)
        QTest.keyClick(dlg, Qt.Key.Key_Escape)
        self.assertIsNone(self.win._training)

    def test_p_gives_the_pointer_back(self):
        dlg = self.open()
        self.assertTrue(dlg.btn_pause.isHidden())
        dlg.btn_go.click()
        self.step(dlg)
        self.assertFalse(dlg.btn_pause.isHidden())
        QTest.keyClick(dlg, Qt.Key.Key_P)
        self.assertEqual((self.main._auto_state[0], dlg.btn_go.text()), (AUTO_OFF, "Go On (Space)"))
        self.assertTrue(dlg.btn_pause.isHidden())
        for _ in range(5):
            self.step(dlg)
        self.assertTrue(dlg._paused)
        dlg.setFocus()  # not on a button
        QTest.keyClick(dlg, Qt.Key.Key_Space)
        self.step(dlg)
        self.assertEqual((self.main._auto_state[0], dlg.btn_go.text()), (AUTO_PRACTICE, "Skip (Space)"))
        self.assertEqual(dlg.flicks.missed, [])  # going on isn't skipping
        self.to_scrolling(dlg)
        QTest.keyClick(dlg, Qt.Key.Key_P)
        self.assertFalse(self.main._rt_drag_scroll)
        with mock.patch.object(dlg, "underMouse", lambda: True):
            QTest.keyClick(dlg, Qt.Key.Key_P)
        self.assertTrue(self.main._rt_drag_scroll)

    def test_keys_on_the_last_page(self):
        dlg = self.open()
        self.to_scrolling(dlg)
        dlg._skip()
        self.assertIs(dlg.stack.currentWidget(), dlg.end_page)
        QTest.keyClick(dlg, Qt.Key.Key_P)  # nothing to pause
        self.assertIs(dlg.stack.currentWidget(), dlg.end_page)
        QTest.keyClick(dlg, Qt.Key.Key_1)
        self.assertEqual(dlg.now, SCROLL)
        dlg._finish()
        with mock.patch.object(dlg, "_open_page") as page:
            QTest.keyClick(dlg, Qt.Key.Key_G)
            page.assert_called_once_with("gestures")

    def test_every_way_out_switches_it_off(self):
        for way in ("reject", "close"):
            dlg = self.open()
            self.to_scrolling(dlg)
            self.assertTrue(self.main._rt_drag_scroll)
            getattr(dlg, way)()
            self.assertFalse(self.main._rt_drag_scroll)
            self.assertIsNone(self.win._training)

    def test_the_lease_stays_and_practice_ends(self):
        dlg = self.open()
        sent = []
        real = self.main.xfer
        with mock.patch.object(self.main, "xfer", lambda cmd, *a: sent.append((cmd, *a)) or real(cmd, *a)):
            dlg.client._xfer = self.main.xfer
            dlg.btn_go.click()
            self.assertEqual(len(self.pauses), 1)  # the guide is quiet before practice mode starts
            dlg.close()
        learning = [s[4] for s in sent if s[:2] == (0x07, 0x50) and s[2:4] == (VAL_RUNTIME, RT_TARGET_GESTURES)]
        self.assertEqual(learning, [AUTO_PRACTICE, AUTO_OFF])
        leases = [s[3] for s in sent if s[2] == VAL_EVENTS]
        self.assertTrue(leases and all(leases), leases)
        self.assertTrue(self.main.events_active())

    def test_unplugged(self):
        dlg = self.open()
        self.to_scrolling(dlg)
        with mock.patch.object(self.main, "xfer", side_effect=HidDeviceError("gone")), \
                mock.patch.object(dlg.client, "_xfer", side_effect=HidDeviceError("gone")):
            self.step(dlg, 1)
            self.assertIn("gone", dlg.lbl_title.text())
            dlg.btn_go.click()
        self.assertIsNone(self.win._training)

    def test_a_setting_changed_by_a_button_is_said_and_left(self):
        dlg = self.open()
        client = CustomChannelClient(self.main.xfer)
        cfg = client.read_all()
        cfg.hardware.active_dpi_index = (cfg.hardware.active_dpi_index + 1) % 5
        client.write_hardware(cfg.hardware)
        dlg._finish()
        self.assertIn("different", dlg.lbl_text.text())
        with mock.patch.object(self.win, "_read_after_training") as again:
            dlg.btn_go.click()
            tb.qt_app().processEvents()
            again.assert_called_once()
        self.assertEqual(client.read_all().hardware.active_dpi_index, cfg.hardware.active_dpi_index)

    def test_the_main_window_waits(self):
        self.win._open_button_test()
        dlg = self.open()
        self.assertIsNone(self.win._button_test)
        self.assertTrue(self.win._trackball_taken())
        self.assertIs(tw.QDialog.isModal(dlg), True)
        self.assertIs(QApplication.activeModalWidget(), dlg)
        self.assertFalse(self.win.switch_profile("any.json"))  # from the guide's menu
        with mock.patch.object(self.win, "_settle_settings") as settle:
            for _ in range(5):
                self.win._settings_tick()
            settle.assert_not_called()

    def test_gestures_switched_off(self):
        cfg = CustomChannelClient(self.main.xfer).read_all()
        cfg.gestures.enabled = False
        CustomChannelClient(self.main.xfer).write_gestures(cfg.gestures)
        dlg = self.open()
        self.assertEqual(dlg.locked[DIRECTIONS], GESTURES_OFF)
        self.assertEqual(dlg._planned(), [SCROLL])
        dlg.btn_go.click()
        self.assertEqual(dlg.now, SCROLL)

    def test_no_backup_no_start(self):
        with mock.patch.object(self.win.store, "save_full_backup", side_effect=OSError("disk full")):
            dlg = self.open()
        self.assertFalse(dlg.btn_go.isEnabled())

    def test_unsaved_changes_first(self):
        with mock.patch.object(self.win, "_confirm_unsaved", return_value=False):
            self.win._open_training()
        self.assertIsNone(self.win._training)

    def test_the_line_comes_once(self):
        self.win._update_training_hint()
        self.assertFalse(self.win.training_hint.isHidden())
        self.win.training_hint.btn_close.click()
        self.assertTrue(self.win.training_hint.isHidden())
        self.win._update_training_hint()
        self.assertTrue(self.win.training_hint.isHidden())

    def test_opening_ends_the_line_too(self):
        self.win._update_training_hint()
        self.win.training_hint.btn_open.click()
        self.win._training._timer.stop()
        self.win._close_training()
        self.win._update_training_hint()
        self.assertTrue(self.win.training_hint.isHidden())

    def test_no_line_when_nothing_works_or_offline(self):
        self.win._has_custom_fw = False
        self.win._update_training_hint()
        self.assertTrue(self.win.training_hint.isHidden())
        self.win._has_custom_fw = True
        with mock.patch.object(self.win, "device", MockPloopyDevice()):
            self.win._update_training_hint()
            self.assertTrue(self.win.training_hint.isHidden())
            self.win._open_training()
            self.assertIsNone(self.win._training)


if __name__ == "__main__":
    unittest.main()
