"""The training's games, with a simulated trackball."""

import os
import random
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PyQt6.QtCore import QPointF, Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402

import test_training_window as ttw  # noqa: E402
from kloopy import training, training_games as tg, training_stats  # noqa: E402
from kloopy.custom_channel import CustomChannelClient  # noqa: E402
from kloopy.training import BLIND, MAZE, SPEED  # noqa: E402


class RuleTests(unittest.TestCase):
    def test_speeds_around(self):
        self.assertEqual(tg.speeds_around(1000), [600, 800, 1000, 1200, 1600])
        self.assertEqual(tg.speeds_around(400), [400, 600, 800, 1000, 1200])
        self.assertEqual(len(tg.speeds_around(12000)), 5)

    def test_score(self):
        self.assertGreater(tg.score(400, 20, 1.0, 0), tg.score(400, 20, 1.5, 0))
        self.assertGreater(tg.score(400, 20, 1.0, 0), tg.score(200, 20, 1.0, 0))
        self.assertGreater(tg.score(400, 20, 1.0, 0), tg.score(400, 20, 1.0, 1))

    def test_a_suggestion_needs_rounds_and_a_clear_difference(self):
        self.assertIn("2 more rounds", tg.suggestion({800: [3.0], 1000: [3.0]}, 1000)[1])
        rounds = {800: [3.0] * 3, 1000: [3.0] * 3, 1200: [3.1] * 3}
        self.assertIsNone(tg.suggestion(rounds, 1000)[0])
        rounds[1200] = [4.0] * 3
        self.assertEqual(tg.suggestion(rounds, 1000)[0], 1200)
        self.assertIsNone(tg.suggestion(rounds, 1200)[0])

    def test_the_stats_file_takes_games(self):
        self.assertTrue(training_stats._good({"what": "x", "chose": ""}))
        self.assertTrue(training_stats._good({"speeds": [[800, 3.2]]}))
        self.assertFalse(training_stats._good({"speeds": [["800", 3.2]]}))
        self.assertIn("acceleration on 2×", training_stats.summary(
            [{"what": "x", "chose": "acceleration on"}] * 2 + [{"what": "y", "chose": "800 DPI"}, {"what": "x", "chose": ""}]))


class GameTests(ttw.WindowTests):
    """Only its helpers: the inherited tests run in their own module."""

    def client(self):
        return CustomChannelClient(self.main.xfer)

    def play(self, dlg, choice=0):
        dlg._choices.button(choice).setChecked(True)
        self.begin(dlg, BLIND)
        self.targets(dlg, 2)
        self.targets(dlg, 2)
        self.assertTrue(dlg._asking)

    def test_blind_all_three(self):
        before = self.client().read_all()
        dlg = self.open()
        for choice in range(3):
            self.play(dlg, choice)
            self.assertEqual(self.client().read_all(), before)  # the own settings while it asks
            self.assertFalse(self.main._rt_sniper)
            self.assertTrue(dlg.btn_keep.isHidden())
            mine = next(i for i, (_n, c) in enumerate(dlg._tried) if c is dlg._trial.before)
            QTest.keyClick(dlg, [Qt.Key.Key_A, Qt.Key.Key_B][mine])
            self.assertIn("your own", dlg.lbl_title.text())
            self.assertTrue(dlg.btn_keep.isHidden())
            QTest.keyClick(dlg, Qt.Key.Key_Space)
            self.assertIs(dlg.stack.currentWidget(), dlg.end_page)
        self.assertEqual(self.client().read_all(), before)
        self.assertEqual(len(training_stats.load()[BLIND]), 3)

    def test_blind_says_nothing_before_the_answer_and_can_keep(self):
        before = self.client().read_all()
        dlg = self.open()
        self.begin(dlg, BLIND)
        said = " ".join((dlg.lbl_title.text(), dlg.lbl_text.text(), dlg.lbl_hint.text())).lower()
        self.assertNotIn("acceleration", said)
        self.targets(dlg, 2)
        self.targets(dlg, 2)
        self.assertNotIn("acceleration", dlg.compare.text())
        mine = next(i for i, (_n, c) in enumerate(dlg._tried) if c is dlg._trial.before)
        dlg._blind_choice(1 - mine)
        QTest.keyClick(dlg, Qt.Key.Key_K)
        self.assertIn("now has", dlg.lbl_text.text())
        self.client().reload_eeprom()
        self.assertNotEqual(self.client().read_all().hardware.accel_enabled, before.hardware.accel_enabled)

    def test_no_difference(self):
        dlg = self.open()
        self.play(dlg)
        QTest.keyClick(dlg, Qt.Key.Key_Space)
        self.assertEqual(training_stats.load()[BLIND][0]["chose"], "")
        QTest.keyClick(dlg, Qt.Key.Key_T)
        self.assertIs(dlg.stack.currentWidget(), dlg.field)

    def test_find_your_speed(self):
        before = self.client().read_all()
        at = before.hardware.active_dpi_index
        dlg = self.open()
        self.begin(dlg, SPEED)
        for n in range(tg.ROUNDS):
            if n:
                dlg._repeat()
            used = []
            for _ in range(5):
                used.append(self.client().read_all().hardware.dpi_presets[at])
                quick = used[-1] == max(tg.speeds_around(before.hardware.dpi_presets[at]))
                self.click(dlg)
                self.now += 0.3 if quick else 1.5
                self.click(dlg)
            self.assertEqual(sorted(used), tg.speeds_around(before.hardware.dpi_presets[at]))
            self.assertIs(dlg.stack.currentWidget(), dlg.bars)
            self.assertEqual(dlg.btn_keep.isHidden(), n < tg.ROUNDS - 1)
        dlg.grab()
        self.assertEqual(self.client().read_all(), before)
        QTest.keyClick(dlg, Qt.Key.Key_K)
        dlg.reject()
        self.client().reload_eeprom()
        self.assertEqual(self.client().read_all().hardware.dpi_presets[at], max(used))

    def walk(self, dlg, leave_in=None):
        m = dlg.maze
        QTest.mouseClick(m, Qt.MouseButton.LeftButton, pos=m.corner(0).toPoint())
        self.assertTrue(m.running)
        for i in range(1, len(m.path)):
            if leave_in == i - 1:
                middle = (m.corner(i - 1) + m.corner(i)) / 2
                m.go_to(middle)
                m.go_to(middle + QPointF(90, 0))
                self.assertTrue(m.outside)
                self.step(dlg)
                self.assertIn("Go back", dlg.lbl_last.text())
                m.go_to(m.dot)
                self.assertFalse(m.outside)
            self.now += 1
            m.go_to(m.corner(i))
            if m.running:
                self.step(dlg)

    def test_maze(self):
        before = self.client().read_all()
        dlg = self.open()
        self.begin(dlg, MAZE)
        dlg.grab()
        self.walk(dlg)
        self.assertIn("5 of 5 parts", dlg.results[MAZE][0])
        self.begin(dlg, MAZE)
        self.walk(dlg, leave_in=1)
        self.assertIn("4 of 5 parts", dlg.results[MAZE][0])
        self.assertFalse(self.main._rt_sniper)
        self.assertEqual(self.client().read_all(), before)

    def test_maze_sniper(self):
        dlg = self.open()
        for own in (False, True):
            if own:
                dlg._keys[0][2] = 0x7E48
            self.begin(dlg, MAZE)
            with mock.patch.object(dlg, "_sniper_on") as on:
                self.walk(dlg)
            self.assertEqual(on.called, not own)

    def test_mazes_can_be_walked(self):
        field = tg.MazeField()
        field.resize(860, 420)
        for seed in range(40):
            field.begin(tg.maze_path(random.Random(seed)))
            field.running = True
            for i in range(len(field.path)):
                field.go_to(field.corner(i))
            self.assertEqual((field.running, field.left_in), (False, []), seed)

    def test_no_short_cut(self):
        field = tg.MazeField()
        field.resize(860, 420)
        field.begin(tg.maze_path(random.Random(1)))
        field.running = True
        field.go_to(field.corner(0))
        field.go_to(field.corner(2))
        self.assertTrue(field.outside)
        self.assertEqual(field.section, 0)

    def test_keys_on_the_first_page(self):
        dlg = self.open()
        QTest.keyClick(dlg, Qt.Key.Key_M)
        self.assertEqual((dlg.now, dlg.stack.currentWidget()), (MAZE, dlg.intro))
        QTest.keyClick(dlg, Qt.Key.Key_S)
        self.assertIs(dlg.stack.currentWidget(), dlg.end_page)
        QTest.keyClick(dlg, Qt.Key.Key_B)
        QTest.keyClick(dlg, Qt.Key.Key_3)
        self.assertEqual(dlg._choices.checkedId(), 2)

    def test_leaving_a_game_puts_all_back(self):
        before = self.client().read_all()
        for game in (BLIND, SPEED):
            dlg = self.open()
            self.begin(dlg, game)
            for _ in range(3):
                self.click(dlg)
            dlg.reject()
            self.assertEqual(self.client().read_all(), before)
            self.assertFalse((self.tmp / training.FILE_NAME).exists())


for _name in [n for n in dir(ttw.WindowTests) if n.startswith("test_") and n not in vars(GameTests)]:
    setattr(GameTests, _name, None)  # not a second time


if __name__ == "__main__":
    unittest.main()
