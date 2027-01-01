"""Changing settings in the training's exercises: tried in a round, kept only with a "Keep" button."""

import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import safe_env  # noqa: E402,F401  before kloopy
import test_button_test as tb  # noqa: E402
import test_training_window as ttw  # noqa: E402
from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402

from kloopy import training, training_stats  # noqa: E402
from kloopy import training_accel as ta  # noqa: E402
from kloopy import training_tune as tt  # noqa: E402
from kloopy import training_tune_row as tr  # noqa: E402
from kloopy.custom_channel import CustomChannelClient  # noqa: E402
from kloopy.hid_device import HidDeviceError  # noqa: E402
from kloopy.training import ACCELERATION, DIRECTIONS, MAZE, SCROLL, SNIPER  # noqa: E402
from kloopy.training_targets import Round  # noqa: E402
from kloopy.training_tune_window import round_score  # noqa: E402


class TuneTests(ttw.WindowTests):
    def live(self):
        return CustomChannelClient(self.main.xfer).read_all()

    def knob(self, exercise, which=0):
        return tt.KNOBS[exercise][which]

    def sniper_round(self, dlg):
        self.begin(dlg, SNIPER)
        self.targets(dlg, 2)
        self.targets(dlg, 3)
        self.assertIs(dlg.stack.currentWidget(), dlg.tune_page)

    def test_sniper_during_the_round(self):
        before, knob = self.live(), self.knob(SNIPER)
        dlg = self.open()
        self.begin(dlg, SNIPER)
        self.assertFalse(dlg.tune_bar.isHidden())
        self.targets(dlg, 2)
        self.click(dlg)
        self.click(dlg)
        QTest.keyClicks(dlg, "+")
        higher = tt.next_value(knob, tt.value(before, knob), tt.UP, dlg._tel)
        self.assertEqual(tt.value(self.live(), knob), higher)
        self.assertEqual((dlg._rounds[1].at, dlg._rounds[1].times), (-1, []))  # one round is one value
        self.assertEqual(len(dlg._rounds[0].times), 2)
        self.assertIn(knob.text(tt.value(before, knob)), dlg.knob_rows[0].lbl_own.text())
        self.assertTrue(self.main._rt_sniper)
        self.targets(dlg, 3)
        self.assertEqual(self.live(), before)  # the pointer as always on the page after it
        self.assertFalse(self.main._rt_sniper)
        dlg.btn_go.click()
        self.assertEqual(self.live(), before)
        tried = training_stats.load()[SNIPER][-1]["tried"]
        self.assertEqual(len(tried), 1)
        self.assertNotIn("SERIAL", (self.tmp / training_stats.FILE_NAME).read_text())

    def test_an_answer_leads_to_a_value_to_try_and_keep(self):
        before, knob = self.live(), self.knob(SNIPER)
        dlg = self.open()
        self.sniper_round(dlg)
        q = dlg.questions[0]
        self.assertTrue(q.btn_keep.isHidden())
        QTest.keyClicks(dlg, "q")
        self.assertEqual(q.feel, tt.UP)
        value = dlg._picked[0]
        self.assertGreater(value, tt.value(before, knob))
        self.assertIn(knob.text(value), dlg.btn_repeat.text())
        self.assertEqual(self.live(), before)
        QTest.keyClick(dlg, Qt.Key.Key_T)
        self.assertEqual(tt.value(self.live(), knob), value)
        self.targets(dlg, 3)  # only the part with Sniper again
        self.assertEqual(len(training_stats.load()[SNIPER]), 1)  # the first one, with its answer
        dlg._picked[0] = value
        dlg._show_picked()
        QTest.keyClicks(dlg, "k")
        self.assertIn("Stored", q.lbl_advice.text())
        CustomChannelClient(self.main.xfer).reload_eeprom()
        self.assertEqual(self.live(), tt.with_value(before, knob, value))  # this one setting
        dlg._finish()
        self.assertIn(knob.name, dlg.lbl_text.text())
        dlg.reject()
        self.assertEqual(self.live(), tt.with_value(before, knob, value))
        self.assertEqual(len(training_stats.load()[SNIPER]), 2)

    def test_it_goes_on_from_the_value_of_the_round(self):
        before, knob = self.live(), self.knob(SNIPER)
        dlg = self.open()
        self.begin(dlg, SNIPER)
        self.targets(dlg, 2)
        QTest.keyClicks(dlg, "+")
        played = tt.value(self.live(), knob)
        self.targets(dlg, 3)
        QTest.keyClicks(dlg, "w")
        self.assertEqual(dlg._picked, [played])
        self.assertIn(knob.text(played), dlg.questions[0].btn_keep.text())
        self.assertFalse(dlg.questions[0].btn_keep.isHidden())
        QTest.keyClicks(dlg, "q")
        self.assertEqual(dlg._picked, [tt.next_value(knob, played, tt.UP, dlg._tel)])
        QTest.keyClicks(dlg, "e")
        self.assertEqual(dlg._picked, [tt.value(before, knob)])
        self.assertTrue(dlg.questions[0].btn_keep.isHidden())

    def test_every_way_out_puts_it_back(self):
        before = self.live()
        for way in ("reject", "close", "_skip"):
            for exercise in (SNIPER, SCROLL, DIRECTIONS, MAZE):
                with self.subTest(way=way, exercise=exercise):
                    dlg = self.open()
                    self.begin(dlg, exercise)
                    if exercise == SNIPER:
                        self.targets(dlg, 2)
                    with mock.patch.object(dlg, "underMouse", lambda: True):
                        dlg.knob_rows[0].btn_high.click()
                    self.assertNotEqual(self.live(), before)
                    self.assertFalse(dlg._paused)
                    getattr(dlg, way)()
                    self.assertEqual(self.live(), before)
                    self.win._close_training()
                    self.assertFalse((self.tmp / training.FILE_NAME).exists())
        self.assertEqual(training_stats.load(), {})  # skipped rounds aren't recorded

    def test_acceleration_only_while_it_is_on(self):
        before = self.live()
        dlg = self.open()
        self.begin(dlg, ACCELERATION)
        for _ in range(2):
            self.assertEqual(dlg.tune_bar.isHidden(), not dlg._accel[dlg._round])
            self.targets(dlg, 2)
        self.assertTrue(all(q.isHidden() for q in dlg.questions))
        self.assertFalse(dlg.btn_keep.isHidden())
        self.assertTrue(dlg.set_panel.btn_keep.isHidden())
        dlg.set_panel.rows[0].btn_high.click()
        self.assertFalse(dlg.set_panel.btn_keep.isHidden())
        QTest.keyClick(dlg, Qt.Key.Key_K)  # acceleration itself, without the value that was only picked
        self.assertNotEqual(self.live().hardware.accel_enabled, before.hardware.accel_enabled)
        now = self.live()
        now.hardware.accel_enabled = before.hardware.accel_enabled
        self.assertEqual(now, before)

    def roll_to_target(self, dlg):
        """Quick at first, slow close to it."""
        f, (a, b) = dlg.field, (dlg._from, dlg.field.place())
        t = 0.0
        while t < 1:
            t = min(1.0, t + (0.06 if t < 0.7 else 0.01))
            self.now += 0.01
            f.moved.emit(a.x() + (b.x() - a.x()) * t, a.y() + (b.y() - a.y()) * t)
        dlg._from = b
        self.click(dlg)

    def accel_round(self, dlg):
        while dlg.stack.currentWidget() is dlg.field:
            if dlg._rounds[dlg._round].at < 0:
                dlg._from = dlg.field.place()
                self.click(dlg)
            else:
                self.roll_to_target(dlg)

    def test_the_speed_of_the_ball(self):
        with mock.patch.object(ttw.tw, "counts_per_pixel", lambda *a: 1.0):
            dlg = self.open()
            dlg.resize(900, 640)
            self.begin(dlg, ACCELERATION)
            self.assertFalse(dlg.curve.isHidden())
            self.click(dlg)
            for x in range(5):
                self.now += 0.02
                dlg.field.moved.emit(100.0 + 20 * x, 100.0)
            self.assertGreater(dlg.curve.speed, 0)
            dlg.grab()
            self.step(dlg, 0.2)
            self.assertIsNone(dlg.curve.speed)  # it rests
            self.main._rt_sniper = True
            self.step(dlg, 1)
            self.now += 0.02
            dlg.field.moved.emit(250.0, 100.0)
            self.assertIsNone(dlg.curve.speed)  # not with a Sniper button held
            self.main._rt_sniper = False
            dlg.resize(640, 640)
            self.assertTrue(dlg.curve.isHidden())
            dlg.resize(900, 640)
            for _ in range(2):
                self.begin(dlg, ACCELERATION)
                self.accel_round(dlg)
                self.assertTrue(dlg.curve.isHidden())
            self.assertIn("inches per second", dlg.set_panel.lbl_measured.text())
            self.leave(dlg)
        runs = training_stats.load()[ACCELERATION]
        self.assertEqual([len(r["speeds_to"]) for r in runs], [4, 4])

    def test_a_part_played_again_isnt_measured_twice(self):
        with mock.patch.object(ttw.tw, "counts_per_pixel", lambda *a: 1.0):
            dlg = self.open()
            self.begin(dlg, ACCELERATION)
            self.accel_round(dlg)
            dlg.set_panel.rows[0].btn_high.click()
            QTest.keyClick(dlg, Qt.Key.Key_T)
            self.accel_round(dlg)
            self.leave(dlg)
        self.assertEqual([len(r["speeds_to"]) for r in training_stats.load()[ACCELERATION]], [4, 2])
        self.assertEqual([[v[1] for v in r["pair"].values()] for r in training_stats.load()[ACCELERATION]], [[2, 2], [0, 2]])

    def test_a_system_that_changes_the_speed(self):
        with mock.patch.object(ttw.tw, "counts_per_pixel", lambda *a: None):
            dlg = self.open()
            self.begin(dlg, ACCELERATION)
            self.assertIn("No dot", dlg.curve.note.text())
            self.accel_round(dlg)
            self.assertIsNone(dlg.curve.speed)
            self.leave(dlg)
        self.assertNotIn("speeds_to", training_stats.load()[ACCELERATION][0])

    def store(self, *values):
        """The user's own values."""
        client = CustomChannelClient(self.main.xfer)
        cfg = tt.with_values(client.read_all(), tt.ACCEL, values)
        cfg.hardware.accel_enabled = True
        client.write_hardware(cfg.hardware)
        client.commit_eeprom()
        return self.live()

    def to_the_on_part(self, dlg):
        if not dlg._accel[dlg._round]:
            self.targets(dlg, 2)

    def test_all_four_values_during_the_round(self):
        before = self.store(0.3, 3, 0.4, 3)
        dlg = self.open()
        self.begin(dlg, ACCELERATION)
        self.to_the_on_part(dlg)
        self.assertFalse(dlg.btn_own.isEnabled())
        self.assertFalse(dlg.btn_defaults.isHidden())
        QTest.keyClicks(dlg, "-hcv")
        self.assertEqual(tt.values(self.live(), tt.ACCEL), (0.25, 4, 0.6, 2))
        self.assertEqual(dlg.curve.values(), (2, 0.6, 4, 0.25))
        QTest.keyClicks(dlg, "d")
        self.assertEqual(tt.values(self.live(), tt.ACCEL), tt.defaults(tt.ACCEL))
        self.assertFalse(dlg.btn_defaults.isEnabled())
        QTest.keyClicks(dlg, "m")
        self.assertEqual(self.live(), before)
        QTest.keyClicks(dlg, "d")
        self.accel_round(dlg)
        self.assertIn("the defaults", dlg.lbl_round.text())
        self.assertEqual(self.live(), before)
        dlg.reject()
        CustomChannelClient(self.main.xfer).reload_eeprom()
        self.assertEqual(self.live(), before)
        self.assertEqual(len(training_stats.load()[ACCELERATION][0]["tried"]), 5)

    def test_averaging_is_the_fifth(self):
        def live():
            client = CustomChannelClient(self.main.xfer)
            client.probe_telemetry()  # finds out that there is averaging
            return client.read_all()

        self.store(0.3, 3, 0.4, 3)
        before = live()
        dlg = self.open()
        self.begin(dlg, ACCELERATION)
        self.to_the_on_part(dlg)
        self.assertTrue(dlg.knob_rows[4].isVisible())
        self.assertEqual(dlg.knob_rows[4].lbl.text(), "Averaging: off")
        QTest.keyClicks(dlg, "gg")
        self.assertEqual(live().extras.accel_smooth_ms, 10)
        self.accel_round(dlg)
        self.assertEqual(live(), before)
        p = dlg.set_panel
        self.assertEqual(p.which.checkedId(), 4)
        QTest.keyClicks(dlg, "e")
        self.assertEqual(dlg._picked[4], 5)
        QTest.keyClicks(dlg, "n")
        dlg.reject()
        CustomChannelClient(self.main.xfer).reload_eeprom()
        self.assertEqual(live(), tt.with_value(before, tt.ACCEL_SMOOTH, 5))

    def test_older_firmware_has_four(self):
        self.main.xfer.__self__.pointer_extras = False
        self.store(0.3, 3, 0.4, 3)
        dlg = self.open()
        self.begin(dlg, ACCELERATION)
        self.to_the_on_part(dlg)
        self.assertFalse(dlg.knob_rows[4].isVisible())
        self.accel_round(dlg)
        self.assertFalse(dlg.set_panel.rows[4].isVisible() or dlg.set_panel.which.button(4).isVisible())
        self.assertEqual(len(dlg._picked), 4)

    def test_no_defaults_button_with_the_defaults(self):
        self.store(*tt.defaults(tt.ACCEL))
        dlg = self.open()
        self.begin(dlg, ACCELERATION)
        self.to_the_on_part(dlg)
        self.assertTrue(dlg.btn_defaults.isHidden())
        self.accel_round(dlg)
        self.assertTrue(dlg.set_panel.sets["D"][0].isHidden())

    def test_any_values_can_be_tried_and_kept_at_once(self):
        before = self.store(0.3, 3, 0.4, 3)
        dlg = self.open()
        self.begin(dlg, ACCELERATION)
        self.accel_round(dlg)
        p = dlg.set_panel
        self.assertIn("your values", p.lbl_advice.text())
        self.assertIn("Both", dlg.btn_repeat.text())
        QTest.keyClicks(dlg, "+lxb")
        free = (0.4, 2.5, 0.3, 4)
        self.assertEqual(tuple(dlg._picked), (*free, 0))
        QTest.keyClicks(dlg, "t")
        self.assertEqual(tt.values(self.live(), tt.ACCEL), free)
        self.accel_round(dlg)  # only the part with acceleration
        self.assertEqual(p.played, (*free, 0))
        QTest.keyClicks(dlg, "r")
        self.assertEqual(tuple(dlg._picked), (*free, 0))
        with mock.patch.object(dlg._trial, "keep", wraps=dlg._trial.keep) as keep:
            QTest.keyClicks(dlg, "n")
            keep.assert_called_once()
        self.assertIn("Stored", p.lbl_advice.text())
        self.assertTrue(p.btn_keep.isHidden())
        dlg.reject()
        CustomChannelClient(self.main.xfer).reload_eeprom()
        self.assertEqual(self.live(), tt.with_values(before, tt.ACCEL, free))

    def test_answers_lead_on_from_the_round(self):
        self.store(0.3, 3, 0.4, 3)
        dlg = self.open()
        self.begin(dlg, ACCELERATION)
        self.to_the_on_part(dlg)
        QTest.keyClicks(dlg, "c")
        self.accel_round(dlg)
        p = dlg.set_panel
        self.assertEqual(p.which.checkedId(), 2)  # the one that isn't the user's own
        QTest.keyClicks(dlg, "e")
        self.assertEqual(tuple(dlg._picked), (0.3, 3, 0.4, 3, 0))
        QTest.keyClicks(dlg, "aq")
        self.assertEqual(p.which.checkedId(), 3)
        self.assertEqual(tuple(dlg._picked), (0.3, 3, 0.4, 4, 0))
        self.leave(dlg)
        tried = training_stats.load()[ACCELERATION][0]["tried"]
        self.assertEqual([t["feel"] for t in tried], [None, None, tt.DOWN, tt.UP, None])

    def test_the_defaults_are_suggested(self):
        self.store(0.3, 3, 0.4, 3)
        dlg = self.open()
        self.begin(dlg, ACCELERATION)
        for n in range(tt.ROUNDS):
            self.accel_round(dlg)
            if n < tt.ROUNDS - 1:
                QTest.keyClicks(dlg, "t")
        self.assertIn("defaults", dlg.set_panel.lbl_advice.text())
        self.assertIn("the Defaults", dlg.btn_repeat.text())
        QTest.keyClicks(dlg, "t")
        self.assertEqual(tt.values(self.live(), tt.ACCEL), tt.defaults(tt.ACCEL))

    def test_the_measured_offset_is_one_click(self):
        self.store(0.3, 7, 0.25, 2)  # 0.3: with 0.2 a measured 2.2 is the defaults, which have a button already
        with mock.patch.object(ttw.tw, "counts_per_pixel", lambda *a: 1.0):
            dlg = self.open()
            self.begin(dlg, ACCELERATION)
            self.accel_round(dlg)
            QTest.keyClicks(dlg, "t")
            self.accel_round(dlg)
            b = dlg.set_panel.sets["O"][0]
            self.assertFalse(b.isHidden())
            QTest.keyClicks(dlg, "o")
            self.assertEqual(dlg._picked[1], dlg._measured)
            self.assertLess(dlg._measured, 7)

    def test_unused_rows_take_no_room(self):
        dlg = self.open()
        self.begin(dlg, MAZE)
        height = dlg.maze.height()
        tb.qt_app().processEvents()
        self.assertEqual(dlg.maze.height(), height)

    def test_every_key_has_one_button(self):
        dlg = self.open()
        self.store(0.3, 3, 0.4, 3)
        keys = [k for pair in tr.CHANGE_KEYS for k in pair] + [*ta.FEEL_KEYS, ta.NEXT_KEY, ta.KEEP_KEY, *dlg.set_panel.sets, "K", "T"]
        self.assertEqual(len(keys), len(set(keys)))

    def test_unplugged_after_a_round(self):
        dlg = self.open()
        self.sniper_round(dlg)
        with mock.patch.object(dlg.client, "_xfer", side_effect=HidDeviceError("gone")):
            QTest.keyClick(dlg, Qt.Key.Key_T)
            self.assertIn("gone", dlg.lbl_title.text())
            dlg.btn_go.click()
        self.assertEqual(len(training_stats.load()[SNIPER]), 1)
        self.assertNotIn("SERIAL", json.dumps(training_stats.load()))

    def test_score(self):
        quick, slow, missed = (Round("", [(0.9, 0.5)]) for _ in range(3))
        for r, seconds in ((quick, 0.5), (slow, 1.0), (missed, 0.5)):
            r.times = [seconds]
        missed.missed = 1
        self.assertGreater(round_score(quick, 800, 400, 6), round_score(slow, 800, 400, 6))
        self.assertGreater(round_score(quick, 800, 400, 6), round_score(missed, 800, 400, 6))
        self.assertEqual(round_score(Round("", []), 800, 400, 6), 0.0)


# the tests of the base class run in their own file
for _name in [n for n in dir(ttw.WindowTests) if n.startswith("test_")]:
    if _name not in TuneTests.__dict__:
        setattr(TuneTests, _name, None)


if __name__ == "__main__":
    unittest.main()
