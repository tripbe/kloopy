"""The training window, with a simulated trackball."""

import math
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

import safe_env  # noqa: E402,F401  before kloopy
import test_button_test as tb  # noqa: E402
from kloopy import training, training_stats, training_window as tw  # noqa: E402
from kloopy.custom_channel import (  # noqa: E402
    AUTO_OFF, AUTO_PRACTICE, GESTURE_NONE, RT_TARGET_GESTURES, VAL_EVENTS, VAL_RUNTIME, CustomChannelClient)
from kloopy.hid_device import HidDeviceError, MockPloopyDevice  # noqa: E402
from kloopy.training import ACCELERATION, DIRECTIONS, GESTURES_OFF, LONG, OWN_GESTURES, SCROLL, SNIPER  # noqa: E402


class TaskTests(unittest.TestCase):
    def test_five_mixed_directions(self):
        for four, different in ((False, 5), (True, 4)):
            for seed in range(20):
                ways = [min(t[1]) for t in tw.direction_tasks(four, random.Random(seed))]
                self.assertEqual((len(ways), len(set(ways))), (tw.STEPS, different))
                self.assertTrue(all(a != b for a, b in zip(ways, ways[1:])))
                if four:
                    self.assertTrue(all(d % 2 == 0 for d in ways))

    def test_at_most_five_gestures(self):
        self.assertEqual(len(tw.gesture_tasks({d: f"A{d}" for d in range(8)}, random.Random(1))), tw.STEPS)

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
        self.patch(mock.patch.object(training, "default_config_dir", lambda: self.tmp))

    def open(self):
        self.win._open_training()
        dlg = self.win._training
        self.assertIsNotNone(dlg)
        self.assertEqual(dlg._serial, "E660SERIALa")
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

    def far(self, dlg, counts, way=None):
        way = min(dlg.flicks.right) % 8 if way is None else way
        x, y = (round(counts * f(math.radians(45 * way))) for f in (math.cos, math.sin))
        self.main.simulate_gesture([(x // 2, y // 2, GESTURE_NONE), (x, y, GESTURE_NONE)])
        self.step(dlg)

    def click(self, dlg, off=0):
        at = dlg.field.place()
        QTest.mouseClick(dlg.field, Qt.MouseButton.LeftButton, pos=QPoint(round(at.x()) + off, round(at.y())))

    def targets(self, dlg, count):
        """The dot in the middle, then the targets of one round."""
        for _ in range(count + 1):
            self.assertIs(dlg.stack.currentWidget(), dlg.field)
            self.click(dlg)
            self.now += 0.5

    def wheel(self, dlg, pixels):
        dlg.wheelEvent(QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(0, int(pixels)), QPoint(0, 0),
                                   Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                                   Qt.ScrollPhase.NoScrollPhase, False))

    def begin(self, dlg, exercise):
        """From the page before it."""
        dlg.again(exercise)
        self.assertIs(dlg.stack.currentWidget(), dlg.intro)
        dlg._mine_first = True
        with mock.patch.object(dlg, "underMouse", lambda: True):
            dlg.btn_go.click()

    def leave(self, dlg):
        """The page after a round."""
        self.assertIs(dlg.stack.currentWidget(), dlg.tune_page)
        dlg.btn_go.click()

    def play_flicks(self, dlg):
        while dlg.stack.currentWidget() is dlg.ring:
            self.right(dlg)
        self.leave(dlg)

    def start(self, dlg):
        dlg.btn_go.click()
        self.assertEqual((dlg.now, dlg.flicks), (DIRECTIONS, None))
        dlg.btn_go.click()

    def to_scrolling(self, dlg):
        self.begin(dlg, SCROLL)

    def test_all_and_nothing_stored(self):
        keymap, stored = self.main.get_keymap(), dict(self.main._ext_stored)
        before = CustomChannelClient(self.main.xfer).read_all()
        dlg = self.open()
        self.assertEqual(len(list((self.tmp / "s").rglob("*pre_training*.json"))), 1)
        self.assertTrue(dlg.btn_go.isEnabled())
        self.start(dlg)
        self.assertEqual(dlg.now, DIRECTIONS)
        self.assertEqual(dlg.ring.target, min(dlg.flicks.right))
        self.play_flicks(dlg)
        self.assertEqual(dlg.results[DIRECTIONS][0].split(",")[0], "5 of 5 at the first try")
        self.assertEqual(dlg.now, OWN_GESTURES)
        self.assertIsNone(dlg.flicks)
        self.assertEqual(self.main._auto_state[0], AUTO_OFF)  # the pointer works on the pages between
        dlg.btn_go.click()
        self.assertEqual(dlg.ring.target, GESTURE_NONE)
        self.assertNotIn(dlg.flicks.asked, [a for a, _k in dlg.ring.labels])  # not given away
        self.flick(dlg, next(d for d in range(8) if d not in dlg.flicks.right))
        self.assertIn("✗", dlg.lbl_last.text())
        self.assertEqual(dlg.ring.target, min(dlg.flicks.right))
        missed = dlg.flicks.asked
        self.play_flicks(dlg)
        self.assertIn(missed, dlg.results[OWN_GESTURES][1])
        self.assertEqual(dlg.now, SCROLL)
        self.assertFalse(self.main._rt_drag_scroll)
        with mock.patch.object(dlg, "underMouse", lambda: False):
            dlg.btn_go.click()  # the pointer would be stuck outside
        self.assertFalse(self.main._rt_drag_scroll)
        with mock.patch.object(dlg, "underMouse", lambda: True):
            dlg.btn_go.click()
        self.assertTrue(self.main._rt_drag_scroll)
        for _ in range(tw.STEPS):
            self.wheel(dlg, -dlg.strip.away)
            self.step(dlg, 1)
        self.assertTrue(dlg.results[SCROLL][0].startswith("5 of 5 marks, 5 at the first stop"))
        self.assertFalse(self.main._rt_drag_scroll)  # the page after it is for the pointer
        self.leave(dlg)
        self.assertEqual(dlg.now, SNIPER)
        dlg.btn_go.click()
        self.targets(dlg, 2)
        self.assertTrue(self.main._rt_sniper)
        self.targets(dlg, 3)
        self.assertIn("With Sniper: 0.5 s for a target, none missed", dlg.results[SNIPER][1])
        self.leave(dlg)
        self.assertEqual(dlg.now, ACCELERATION)
        self.assertFalse(self.main._rt_sniper)
        dlg._mine_first = True
        dlg.btn_go.click()
        self.targets(dlg, 2)
        self.assertNotEqual(CustomChannelClient(self.main.xfer).read_all(), before)
        self.targets(dlg, 2)
        self.leave(dlg)
        self.assertEqual(dlg.now, LONG)
        self.assertEqual(CustomChannelClient(self.main.xfer).read_all(), before)
        dlg.btn_go.click()
        self.assertEqual(CustomChannelClient(self.main.xfer).read_all().gestures.threshold, 240)
        while dlg.stack.currentWidget() is dlg.rings:
            self.far(dlg, 300 if min(dlg.flicks.right) >= 8 else 80)
            self.step(dlg, tw.SHOW_S)
        dlg.btn_go.click()
        self.assertTrue(dlg.results[LONG][0].startswith("5 of 5"))
        self.assertIs(dlg.stack.currentWidget(), dlg.end_page)
        self.assertFalse((self.tmp / training.FILE_NAME).exists())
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
        self.start(dlg)
        for _ in range(60):
            self.step(dlg)
            self.assertEqual(dlg.btn_go.text(), "Skip Exercise (Space)")

    def test_holding_a_button_out_of_habit_works_too(self):
        dlg = self.open()
        self.start(dlg)
        self.step(dlg)
        for _ in range(4):
            at = dlg.flicks.at
            self.press(dlg)
            self.assertEqual(dlg.btn_go.text(), "Skip Exercise (Space)")
            self.assertIn("don't need a button", dlg.lbl_last.text())
            self.assertEqual(self.main._auto_state[0], AUTO_PRACTICE)
            self.right(dlg)
            self.assertEqual(dlg.flicks.at, at + 1)
        self.assertEqual(dlg.flicks.first_try, 4)

    def test_a_long_rest_pauses(self):
        dlg = self.open()
        self.start(dlg)
        self.step(dlg)
        self.now += 180
        self.main._events_until = self.now + 10
        self.main.simulate_auto_gestures(AUTO_OFF)
        self.step(dlg)
        self.assertEqual(dlg.btn_go.text(), "Go On (Space)")

    def test_two_quick_presses_pause(self):
        dlg = self.open()
        self.start(dlg)
        self.step(dlg)
        self.press(dlg)
        self.press(dlg)
        self.assertEqual((dlg.lbl_title.text(), dlg.btn_go.text()), ("Paused", "Go On (Space)"))
        dlg.btn_go.click()
        self.step(dlg)
        self.assertEqual(dlg.btn_go.text(), "Skip Exercise (Space)")
        self.to_scrolling(dlg)
        self.main._rt_drag_scroll = False
        self.step(dlg, 1)
        self.assertEqual(dlg.btn_go.text(), "Go On (Space)")

    def test_keys(self):
        dlg = self.open()
        self.start(dlg)
        QTest.keyClick(dlg.btn_go, Qt.Key.Key_Space)
        self.assertEqual((dlg.now, dlg.results[DIRECTIONS][0]), (OWN_GESTURES, "Skipped"))  # all of it
        QTest.keyClick(dlg, Qt.Key.Key_Escape)
        self.assertIsNone(self.win._training)

    def test_p_gives_the_pointer_back(self):
        dlg = self.open()
        self.assertTrue(dlg.btn_pause.isHidden())
        self.start(dlg)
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
        self.assertEqual((self.main._auto_state[0], dlg.btn_go.text()), (AUTO_PRACTICE, "Skip Exercise (Space)"))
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
        QTest.keyClick(dlg, Qt.Key.Key_3)  # the number it has at the top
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
            self.start(dlg)
            self.assertEqual(len(self.pauses), 1)  # the guide is quiet before practice mode starts
            dlg.close()
        learning = [s[4] for s in sent if s[:2] == (0x07, 0x50) and s[2:4] == (VAL_RUNTIME, RT_TARGET_GESTURES)]
        self.assertEqual(learning, [AUTO_OFF, AUTO_PRACTICE, AUTO_OFF])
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
        self.assertEqual(dlg._planned(), [SCROLL, SNIPER, ACCELERATION])  # LONG needs gestures too
        dlg.btn_go.click()
        self.assertEqual(dlg.now, SCROLL)

    def test_short_and_long_flicks(self):
        before = CustomChannelClient(self.main.xfer).read_all()
        dlg = self.open()
        self.begin(dlg, LONG)
        is_long = min(dlg.flicks.right) >= 8
        self.far(dlg, 80 if is_long else 300)
        self.assertIn("short one" if is_long else "long one", dlg.lbl_last.text())
        self.far(dlg, 80, (min(dlg.flicks.right) + 2) % 8)
        self.assertIn("✗ That was", dlg.lbl_last.text())
        self.far(dlg, 20)
        self.assertIn("too little", dlg.lbl_last.text())
        self.assertEqual(len(dlg._flown), 1)  # only the first try counts
        for n in range(3):
            if n:
                QTest.keyClick(dlg, Qt.Key.Key_T)
            while dlg.stack.currentWidget() is dlg.rings:
                self.far(dlg, 260 if min(dlg.flicks.right) >= 8 else 100)
                self.step(dlg, tw.SHOW_S)
            self.assertIs(dlg.stack.currentWidget(), dlg.spread)
            self.assertEqual(CustomChannelClient(self.main.xfer).read_all(), before)
        self.assertIn("Too few", dlg.lbl_title.text())
        self.assertEqual(len(dlg.spread.flicks), 15)
        dlg.grab()
        QTest.keyClick(dlg, Qt.Key.Key_Space)
        self.assertIs(dlg.stack.currentWidget(), dlg.end_page)
        self.assertEqual(len(training_stats.load()[LONG]), 3)
        self.begin(dlg, LONG)
        self.assertTrue(100 < dlg.rings.limit < 260)  # learned
        self.assertEqual(self.main._auto_state[0], AUTO_PRACTICE)
        dlg.reject()
        self.assertEqual(CustomChannelClient(self.main.xfer).read_all(), before)

    def test_a_long_round_can_end_early(self):
        dlg = self.open()
        dlg.again(LONG)
        for _ in range(3):
            QTest.keyClick(dlg, Qt.Key.Key_C)
        dlg.btn_go.click()
        self.assertEqual(len(dlg.flicks.tasks), 40)
        self.assertEqual(sum(min(t[1]) >= 8 for t in dlg.flicks.tasks), 20)
        for _ in range(7):
            self.far(dlg, 260 if min(dlg.flicks.right) >= 8 else 100)
            self.step(dlg, tw.SHOW_S)
        QTest.keyClick(dlg, Qt.Key.Key_Space)
        self.assertIs(dlg.stack.currentWidget(), dlg.spread)
        self.assertEqual((training_stats.load()[LONG][0]["of"], len(dlg.spread.flicks)), (7, 7))
        dlg.btn_go.click()
        self.assertTrue(dlg.results[LONG][0].startswith("7 of 7"))

    def test_choosing_at_the_top(self):
        dlg = self.open()
        dlg._nav[SCROLL].click()
        self.assertEqual((dlg.now, dlg.stack.currentWidget()), (SCROLL, dlg.intro))
        self.assertTrue(dlg._nav[SCROLL].isChecked())
        dlg._nav[DIRECTIONS].click()
        dlg.btn_go.click()
        self.step(dlg)
        self.assertEqual(self.main._auto_state[0], AUTO_PRACTICE)
        QTest.keyClick(dlg, Qt.Key.Key_4)  # out of an exercise in which the pointer stands still
        self.assertEqual((dlg.now, self.main._auto_state[0]), (SNIPER, AUTO_OFF))
        self.assertNotIn(DIRECTIONS, dlg.results)
        dlg._skip()
        self.assertEqual(dlg.now, ACCELERATION)  # the next one follows
        self.assertIn("✓", dlg._nav[SNIPER].text())
        dlg.btn_go.click()
        self.targets(dlg, 2)
        before = dlg._trial.before
        dlg._nav[OWN_GESTURES].click()
        self.assertEqual(CustomChannelClient(self.main.xfer).read_all(), before)
        for _ in range(9):
            if dlg.now is not None:
                dlg._skip()
        self.assertIs(dlg.stack.currentWidget(), dlg.end_page)

    def test_nothing_to_choose_without_a_backup(self):
        with mock.patch.object(self.win.store, "save_full_backup", side_effect=OSError("disk full")):
            dlg = self.open()
        self.assertFalse(any(b.isEnabled() for b in dlg._nav.values()))
        QTest.keyClick(dlg, Qt.Key.Key_1)
        self.assertIs(dlg.stack.currentWidget(), dlg.start_page)

    def test_the_film_plays_and_stops(self):
        dlg = self.open()
        dlg.again(SNIPER)
        film = dlg._movies.currentWidget()
        self.assertTrue(film.playing)
        self.assertEqual(film.btn_play.text(), "Stop (P)")
        film.btn_play.click()
        self.assertEqual((film.playing, film.btn_play.text()), (False, "Play (P)"))
        QTest.keyClick(dlg, Qt.Key.Key_P)
        self.assertTrue(film.playing)
        dlg.again(ACCELERATION)
        self.assertFalse(film.playing)
        dlg.again(SNIPER)
        self.assertTrue(film.playing)  # each time it is seen

    def test_the_page_before_an_exercise(self):
        self.main.set_keycode(0, 3, 0x7E48)
        dlg = self.open()
        dlg.again(SNIPER)
        self.assertIn("button 4", dlg.lbl_have.text())
        self.assertIs(dlg._movies.currentWidget().picture.__class__, tw.SniperPicture)
        dlg.again(ACCELERATION)
        self.assertRegex(dlg.lbl_have.text(), "is (on|off)")
        QTest.keyClick(dlg, Qt.Key.Key_S)
        self.assertEqual(dlg.results[ACCELERATION][0], "Skipped")
        self.assertEqual(training_stats.load(), {})
        dlg.again(OWN_GESTURES)
        self.assertIn(next(iter(tw.own_labels(dlg.link).values())), [a for a, _k in dlg.overview.labels])
        with mock.patch.object(dlg, "_open_page") as page:
            QTest.keyClick(dlg, Qt.Key.Key_B)
            page.assert_called_once_with("gestures")

    def test_statistics(self):
        dlg = self.open()
        for wrong in (1, 0, 0):
            self.begin(dlg, DIRECTIONS)
            if wrong:
                missed = dlg.flicks.asked
                self.flick(dlg, (min(dlg.flicks.right) + 1) % 8)
            else:
                self.assertIn(missed, [t[0] for t in dlg.flicks.tasks])  # comes again until it works
            self.play_flicks(dlg)
            dlg._finish()
        runs = training_stats.load()[DIRECTIONS]
        self.assertEqual([(r["right"], r["of"], len(r["missed"])) for r in runs], [(4, 5, 1), (5, 5, 0), (5, 5, 0)])
        self.assertNotIn("SERIAL", (self.tmp / training_stats.FILE_NAME).read_text())
        self.assertEqual(len(dlg.findChildren(tw.Trend)[-1].values), 3)
        with mock.patch.object(tw.QMessageBox, "question", return_value=tw.QMessageBox.StandardButton.Yes):
            dlg.btn_clear.click()
        self.assertEqual(training_stats.load(), {})
        self.assertTrue(dlg.btn_clear.isHidden())

    def test_a_missed_target_stays(self):
        dlg = self.open()
        self.begin(dlg, SNIPER)
        self.click(dlg, 60)  # beside the dot in the middle: nothing counts yet
        self.click(dlg)
        spot = dlg.field.spot
        self.click(dlg, 30)
        self.assertEqual((dlg.field.spot, dlg._rounds[0].missed), (spot, 1))
        self.assertIn("missed", dlg.lbl_last.text())
        self.click(dlg)
        self.assertNotEqual(dlg.field.spot, spot)

    def test_sniper_comes_back_after_a_sniper_button(self):
        dlg = self.open()
        self.begin(dlg, SNIPER)
        self.targets(dlg, 2)
        self.main._rt_sniper = False
        self.step(dlg, 1)
        self.assertTrue(self.main._rt_sniper)
        dlg._skip()
        self.assertFalse(self.main._rt_sniper)

    def test_keeping_acceleration(self):
        client = CustomChannelClient(self.main.xfer)
        before = client.read_all()
        dlg = self.open()
        self.begin(dlg, ACCELERATION)
        self.targets(dlg, 2)
        self.targets(dlg, 2)
        QTest.keyClick(dlg, Qt.Key.Key_T)
        self.assertNotEqual(client.read_all(), before)  # the other one comes first now
        self.targets(dlg, 2)
        self.targets(dlg, 2)
        self.assertFalse(dlg.btn_keep.isHidden())
        QTest.keyClick(dlg, Qt.Key.Key_K)
        self.assertIn("Everything else", dlg.lbl_text.text())
        with mock.patch.object(self.win, "_read_after_training") as again:
            dlg.btn_go.click()
            tb.qt_app().processEvents()
            again.assert_called_once()
        client.reload_eeprom()
        now = client.read_all()
        self.assertNotEqual(now.hardware.accel_enabled, before.hardware.accel_enabled)
        now.hardware.accel_enabled = before.hardware.accel_enabled
        self.assertEqual(now, before)

    def test_leaving_in_the_middle_puts_acceleration_back(self):
        client = CustomChannelClient(self.main.xfer)
        before = client.read_all()
        for way in ("reject", "close", "_skip"):
            dlg = self.open()
            self.begin(dlg, ACCELERATION)
            self.targets(dlg, 2)
            self.assertNotEqual(client.read_all(), before)
            client.commit_eeprom()  # a trackball button that stores
            getattr(dlg, way)()
            client.reload_eeprom()
            self.assertEqual(client.read_all(), before)
            self.win._close_training()

    def test_the_question_waits_for_another_window_and_comes_then(self):
        client = CustomChannelClient(self.main.xfer)
        before = client.read_all()
        tried = client.read_all()
        tried.hardware.accel_enabled = not tried.hardware.accel_enabled
        training.Trial(client, "E660SERIALa").set(tried)
        with mock.patch.object(tw.QMessageBox, "question", return_value=tw.QMessageBox.StandardButton.Yes) as q, \
                mock.patch.object(self.win, "refresh_device_list"):
            with mock.patch.object(tw.QApplication, "activeModalWidget", return_value=self.win):
                self.win._put_training_back()
                self.win._put_training_back()
            q.assert_not_called()
            later = self.win._put_back_later
            self.assertTrue(later.isActive())
            self.assertNotEqual(client.read_all(), before)
            later.stop()
            later.timeout.emit()
            q.assert_called_once()
        self.assertEqual(client.read_all(), before)
        self.assertFalse((self.tmp / training.FILE_NAME).exists())

    def test_without_a_serial_number_it_asks_too(self):
        self.win._serial = ""
        client = CustomChannelClient(self.main.xfer)
        before = client.read_all()
        tried = client.read_all()
        tried.hardware.accel_enabled = not tried.hardware.accel_enabled
        training.Trial(client, self.win._training_owner()).set(tried)
        with mock.patch.object(tw.QMessageBox, "question", return_value=tw.QMessageBox.StandardButton.Yes) as q, \
                mock.patch.object(self.win, "refresh_device_list"):
            self.win._put_training_back()
            q.assert_called_once()
        self.assertEqual(client.read_all(), before)

    def test_the_log_has_no_path(self):
        error = PermissionError(13, "Permission denied", "/home/somebody/.config/kloopy/training-results.json")
        self.assertEqual(tw._why(error), "Permission denied")
        self.assertEqual(tw._why(HidDeviceError("gone")), "gone")
        dlg = self.open()
        dlg.now = SNIPER
        with mock.patch.object(training_stats, "add", side_effect=error), mock.patch.object(dlg, "_log") as log:
            dlg._record({})
        self.assertNotIn("somebody", log.call_args.args[0])

    def test_after_a_crash_it_asks(self):
        client = CustomChannelClient(self.main.xfer)
        before = client.read_all()
        trial = training.Trial(client, "E660SERIALa")
        tried = CustomChannelClient(self.main.xfer).read_all()
        tried.hardware.accel_enabled = not tried.hardware.accel_enabled
        trial.set(tried)
        with mock.patch.object(tw.QMessageBox, "question", return_value=tw.QMessageBox.StandardButton.Yes) as q, \
                mock.patch.object(self.win, "refresh_device_list") as again:
            self.win._update_training_hint()
            tb.qt_app().processEvents()
            self.win._put_training_back()  # not a second time
            q.assert_called_once()
            again.assert_called_once()
        self.assertEqual(client.read_all(), before)
        self.assertFalse((self.tmp / training.FILE_NAME).exists())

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
