"""The game City Shield: its rules and its window."""

import os
import random
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_button_test as tb  # noqa: E402
from kloopy import city_shield as cs, game_window as gw  # noqa: E402
from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt  # noqa: E402
from PyQt6.QtGui import QKeyEvent  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402


def quiet_game():
    g = cs.Game(random.Random(1))
    g._to_come = 0
    return g


def run(g, seconds):
    for _ in range(int(seconds * 60)):
        g.step(1 / 60)


class RuleTests(unittest.TestCase):
    def test_a_burst_stops_a_rocket_and_the_next_one(self):
        g = quiet_game()
        g.rockets = [cs.Rocket(500, 300, 500, 0, 500, 1.0), cs.Rocket(530, 300, 530, 0, 530, 1.0)]
        self.assertTrue(g.shoot(480, 300))
        run(g, 2)
        self.assertEqual((g.rockets, g.hit), ([], 2))  # the second one by the burst of the first
        self.assertEqual(g.score, 2 * cs.ROCKET_POINTS + (29 * cs.AMMO_POINTS + 6 * cs.CITY_POINTS))

    def test_the_nearest_base_with_shots(self):
        g = quiet_game()
        g.shoot(100, 200)
        self.assertEqual(g.ammo, [9, 10, 10])
        g.ammo = [0, 10, 10]
        g.shoot(100, 200)
        self.assertEqual(g.ammo, [0, 9, 10])
        g.ammo = [0, 0, 0]
        self.assertFalse(g.shoot(100, 200))
        g.ammo = [1, 0, 0]
        g.shoot(100, cs.HEIGHT)
        self.assertEqual(g.shots[-1].to_y, cs.LOWEST)

    def test_what_a_rocket_hits(self):
        g = quiet_game()
        g.rockets = [cs.Rocket(cs.CITIES[1], 600, 0, 0, cs.CITIES[1], 300), cs.Rocket(cs.BASES[2], 600, 0, 0, cs.BASES[2], 300)]
        run(g, 0.5)
        self.assertEqual(g.cities, [True, False, True, True, True, True])
        self.assertEqual(g.ammo, [10, 10, 0])

    def test_the_next_wave(self):
        g = quiet_game()
        g.ammo = [0, 0, 3]
        run(g, 0.1)
        self.assertIn("6 CITIES SAFE, 3 SHOTS LEFT", g.said)
        self.assertFalse(g.shoot(1, 1))
        run(g, cs.BREAK_S + 0.1)
        self.assertEqual((g.wave, g.said, g.ammo), (2, "", [10, 10, 10]))
        self.assertGreater(g.rocket_speed, quiet_game().rocket_speed)

    def test_a_new_city(self):
        g = quiet_game()
        g.cities[0], g.score = False, cs.NEW_CITY - 10
        run(g, 0.1)
        self.assertTrue(all(g.cities))

    def test_over(self):
        """Nobody shoots: it ends. Somebody who shoots at the rockets lasts longer."""
        ends = []
        for plays in (False, True):
            g = cs.Game(random.Random(3))
            t = 0.0
            while not g.over and t < 900:
                g.step(1 / 30)
                t += 1 / 30
                if plays and g.rockets and not g.shots and round(t * 30) % 10 == 0:
                    low = max(g.rockets, key=lambda r: r.y)
                    g.shoot(low.x + (low.to_x - low.x) * 0.08, low.y + 25)
                for r in g.rockets:
                    self.assertTrue(-1 <= r.x <= cs.WIDTH + 1 and r.y <= cs.GROUND)
            ends.append((g.wave, g.score))
        self.assertTrue(g.over)
        self.assertGreater(ends[1], ends[0])


class WindowTests(tb.ButtonTestCase):
    def open(self):
        self.win._open_city_shield()
        dlg = self.win._game_window
        dlg._timer.setInterval(10 ** 6)  # the tests tick
        return dlg

    def key(self, dlg, key):
        for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            self.app.sendEvent(dlg, QKeyEvent(kind, key, Qt.KeyboardModifier.NoModifier))

    def test_playing(self):
        keymap, stored = self.main.get_keymap(), dict(self.main._ext_stored)
        dlg = self.open()
        self.key(dlg, Qt.Key.Key_Return)
        self.assertEqual(dlg.part, gw.PLAY)
        self.assertTrue(dlg.bar.isHidden())
        self.app.processEvents()
        sky, g = dlg.sky, dlg.game
        at = QPoint(sky.width() // 4, sky.height() // 3)
        QTest.mouseClick(sky, Qt.MouseButton.LeftButton, pos=at)
        self.assertEqual((g.shots[0].to_x, g.shots[0].to_y), sky.in_field(QPointF(at)))
        self.key(dlg, Qt.Key.Key_Space)
        self.assertEqual(g.fired, 2)
        g.bursts.append(cs.Burst(300, 300, age=0.4))
        g.rockets.append(cs.Rocket(500, 300, 400, 0, 500, 60))
        sky.grab()
        self.key(dlg, Qt.Key.Key_P)
        self.assertEqual(dlg.part, gw.PAUSE)
        self.key(dlg, Qt.Key.Key_Space)
        self.assertEqual(g.fired, 2)
        self.key(dlg, Qt.Key.Key_Return)
        self.assertIs(dlg.game, g)  # it goes on
        g.cities, g.bursts, g.score = [False] * 6, [], 700
        self.now += 0.02
        dlg.tick()
        self.assertEqual((dlg.part, dlg.best), (gw.OVER, {"one": 700}))
        dlg.reject()
        again = self.open()
        self.assertEqual(again.sky.best, 700)
        again.reject()
        self.assertEqual((self.main.get_keymap(), self.main._ext_stored), (keymap, stored))

    def test_where_the_pointer_is_in_the_field(self):
        sky = gw.LineSky()
        sky.resize(2000, 700)  # wider than the field: it is in the middle
        self.assertEqual(sky.in_field(QPointF(1000, 350)), (500, 350))
        self.assertEqual(sky.in_field(QPointF(10, 800)), (0, 700))


if __name__ == "__main__":
    unittest.main()
