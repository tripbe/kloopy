"""The game Meteors: its rules, and that the trackballs have their settings back afterwards."""

import math
import os
import random
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_button_test as tb  # noqa: E402
from kloopy import ball_game as bg, game_window as gw, mac_scroll, meteors as mt, meteors_window as mw, training  # noqa: E402
from kloopy.custom_channel import CustomChannelClient, CustomFwConfig  # noqa: E402
from kloopy.hid_device import HidDeviceError  # noqa: E402
from PyQt6.QtCore import QEvent, Qt  # noqa: E402
from PyQt6.QtGui import QKeyEvent  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402


def quiet_game():
    g = mt.Game(random.Random(1))
    g.rocks, g.safe = [mt.Rock(5, 5, size=mt.BIG, shape=[(0, 0)])], 0
    return g


class RuleTests(unittest.TestCase):
    def test_turning_and_drifting(self):
        g = quiet_game()
        g.turn(math.pi / 2)
        g.push(100)
        self.assertAlmostEqual(g.ship.vx, 100)
        self.assertAlmostEqual(g.ship.vy, 0)
        x = g.ship.x
        for _ in range(50):
            g.step(0.02)
        self.assertGreater(g.ship.x, x + 70)
        self.assertLess(g.ship.vx, 70)
        for _ in range(50):
            g.push(100)
        self.assertAlmostEqual(math.hypot(g.ship.vx, g.ship.vy), mt.TOP_SPEED)

    def test_a_rock_breaks_twice(self):
        g = quiet_game()
        for size, points, left in ((mt.BIG, 20, 2), (mt.MIDDLE, 70, 3), (mt.SMALL, 170, 2)):
            rock = next(r for r in g.rocks if r.size == size)
            for i, r in enumerate(g.rocks):
                r.x, r.y = 100 + 200 * i, 300  # apart, so that the shot can only hit one
            g.shots = [mt.Shot(rock.x, rock.y)]
            g._hits()
            self.assertEqual((g.score, len(g.rocks), g.shots), (points, left, []))
        self.assertEqual(g.hit, 3)

    def test_three_ships(self):
        g = quiet_game()
        for left in (2, 1, 0):
            self.assertIsNotNone(g.ship)
            g.safe = 0
            g.rocks = [mt.Rock(g.ship.x, g.ship.y, size=mt.SMALL, shape=[(0, 0)]), mt.Rock(5, 5, shape=[(0, 0)])]
            g._hits()
            self.assertEqual((g.lives, g.ship), (left, None))
            for _ in range(80):
                g.step(0.02)
        self.assertTrue(g.over)

    def test_a_new_ship_is_safe_for_a_moment(self):
        g = mt.Game(random.Random(2))
        g.rocks = [mt.Rock(g.ship.x, g.ship.y, shape=[(0, 0)])]
        g._hits()
        self.assertEqual(g.lives, mt.LIVES)

    def test_across_the_edges(self):
        self.assertAlmostEqual(mt.gap(5, 5, mt.WIDTH - 5, mt.HEIGHT - 5), math.hypot(10, 10))

    def test_an_extra_ship(self):
        g = quiet_game()
        g.score = mt.EXTRA_LIFE - 10
        g._points(20)
        self.assertEqual(g.lives, mt.LIVES + 1)

    def test_many_games_played_blindly(self):
        """Nothing gets stuck or out of the field, whatever happens."""
        for seed in range(6):
            rng = random.Random(seed)
            g = mt.Game(rng)
            g.firing = True
            for _ in range(20000):
                g.turn(rng.uniform(-0.2, 0.25))
                g.push(rng.uniform(-5, 6))
                g.step(1 / 60)
                if g.over:
                    break
                for t in (*g.rocks, *g.shots):
                    self.assertTrue(0 <= t.x <= mt.WIDTH and 0 <= t.y <= mt.HEIGHT)
            self.assertTrue(g.over)
            self.assertGreater(g.score, 0)

    def test_letters(self):
        for text in ("METEORS", "ROLL SIDEWAYS TO TURN, FORWARDS TO FLY", "0123456789: %/-.!'"):
            for stroke in mt.letters(text, 0, 0, 40):
                self.assertGreater(len(stroke), 1)
                self.assertTrue(all(0 <= y <= 40 for _x, y in stroke))
        for char in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789":
            self.assertTrue(mt.letters(char, 0, 0, 40), char)


class BallGameCase(tb.ButtonTestCase):
    """What the tests of all games with the ball need."""

    OPENS = "_open_meteors"

    def setUp(self):
        super().setUp()
        self.patch(mock.patch.object(bg, "pause_guide", lambda: True))
        self.patch(mock.patch.object(training, "default_config_dir", lambda: self.tmp))
        self.patch(mock.patch.object(bg.BallGameWindow, "underMouse", lambda _s: self.over_it))
        self.over_it = True
        for b, model in ((self.main, "own"), (self.other, "second")):
            c = CustomChannelClient(b.xfer)
            c.probe_telemetry()
            cfg = c.read_all()
            cfg.hardware.drag_scroll_invert_v = True
            cfg.hardware.drag_scroll_div_v = 0.7
            cfg.extras.end_on_keypress = True
            c.write_all(cfg)

    def open(self):
        self.stored = [dict(b._ext_stored) for b in (self.main, self.other)]
        getattr(self.win, self.OPENS)()
        dlg = self.win._training
        dlg._timer.stop()  # the tests tick
        self.addCleanup(lambda: self.win._close_training())
        return dlg

    def settings(self, ball):
        c = CustomChannelClient(ball.xfer)
        tel = c.probe_telemetry()
        return c.read_all(), tel.drag_scroll_active

    def roll(self, dlg, dx, dy, times=60):
        for _ in range(times):
            dlg.rolled(dx, dy)

    def ready(self, dlg):
        dlg.go()
        self.assertEqual(dlg.part, gw.CHECK_TURN)
        self.roll(dlg, -21, 3)  # right is minus on this system
        self.assertEqual(dlg.part, gw.CHECK_PUSH)
        self.roll(dlg, 2, -21)
        self.assertEqual((dlg.part, dlg.steps.right, dlg.steps.forwards), (gw.PLAY, -1, -1))

    def key(self, dlg, key, down=True, repeat=False):
        kind = QEvent.Type.KeyPress if down else QEvent.Type.KeyRelease
        self.app.sendEvent(dlg, QKeyEvent(kind, key, Qt.KeyboardModifier.NoModifier, "", repeat))


class WindowTests(BallGameCase):
    def test_one_trackball(self):
        dlg = self.open()
        self.assertEqual(dlg.cmb_crew.count(), 1)
        self.ready(dlg)
        self.assertTrue(dlg.bar.isHidden())
        cfg, scrolls = self.settings(self.main)
        self.assertTrue(scrolls)
        self.assertFalse(cfg.hardware.drag_scroll_invert_v or cfg.hardware.accel_enabled or cfg.extras.end_on_keypress)
        self.assertEqual((cfg.hardware.drag_scroll_div_v, cfg.hardware.drag_scroll_div_h), (1.0, 1.0))
        g = dlg.game
        g.ship = mt.Thing(500, 350)
        dlg.rolled(-dlg.pilots[0].dpi, 0)  # an inch to the right
        self.assertAlmostEqual(g.ship.angle, mw.TURN_PER_INCH, 5)
        dlg.rolled(-100, -40)  # not quite straight: only turns
        self.assertEqual((g.ship.vx, g.ship.vy), (0, 0))
        dlg.rolled(0, -400)
        self.assertGreater(math.hypot(g.ship.vx, g.ship.vy), 10)
        dlg.sky.grab()
        dlg.reject()
        self.assertEqual(self.main._ext_stored, self.stored[0])
        self.assertFalse(self.settings(self.main)[1])
        self.assertFalse((self.tmp / training.FILE_NAME).exists() and training.any_cut_off())
        self.assertIsNone(self.win._training)

    def test_two_trackballs(self):
        self.list.append(self.found("b"))
        dlg = self.open()
        self.assertEqual(dlg.cmb_crew.count(), 3)
        dlg.cmb_crew.setCurrentIndex(1)  # the window's one turns
        self.ready(dlg)
        turns, flies = (self.settings(b)[0].hardware for b in (self.main, self.other))
        self.assertEqual((turns.drag_scroll_div_h, turns.drag_scroll_div_v), (bg.OPEN, bg.SHUT))
        self.assertTrue(flies.drag_scroll_vertical_only and self.settings(self.other)[1])
        dlg.rolled(-100, -40)  # both at once
        self.assertGreater(math.hypot(dlg.game.ship.vx, dlg.game.ship.vy), 1)
        dlg.pause()
        self.assertFalse(self.settings(self.main)[1] or self.settings(self.other)[1])
        dlg.go()
        self.assertEqual(dlg.part, gw.PLAY)  # not asked again
        dlg.game.lives, dlg.game.ship, dlg.game.sparks, dlg.game.score = 0, None, [], 1230
        self.now += 0.02
        dlg.tick()
        self.assertEqual((dlg.part, dlg.best), (gw.OVER, {"two": 1230}))
        dlg.cmb_crew.setCurrentIndex(2)
        dlg.go()
        self.assertEqual(dlg.part, gw.CHECK_TURN)  # the other way round: asked again
        self.assertTrue(self.settings(self.main)[0].hardware.drag_scroll_vertical_only)
        dlg.reject()
        self.assertEqual([self.main._ext_stored, self.other._ext_stored], self.stored)
        self.assertFalse(self.other.connected)
        self.assertTrue(self.main.connected)

    def test_firing(self):
        dlg = self.open()
        dlg.btn_key.click()
        self.key(dlg, Qt.Key.Key_X)
        self.assertIn("X", dlg.btn_key.text())
        self.ready(dlg)
        g = dlg.game
        g.rocks = [mt.Rock(5, 5, shape=[(0, 0)])]
        self.key(dlg, Qt.Key.Key_Space)
        self.assertFalse(dlg._held)
        self.key(dlg, Qt.Key.Key_X)
        self.key(dlg, Qt.Key.Key_X, repeat=True)
        for _ in range(20):
            self.now += 0.02
            dlg.tick()
        self.assertGreaterEqual(g.fired, 2)  # held: it goes on
        self.key(dlg, Qt.Key.Key_X, down=False)
        self.assertFalse(dlg._held)
        QTest.mousePress(dlg.sky, Qt.MouseButton.LeftButton)
        self.assertTrue(dlg._held)
        QTest.mouseRelease(dlg.sky, Qt.MouseButton.LeftButton)
        self.assertFalse(dlg._held)
        self.key(dlg, Qt.Key.Key_Escape)
        self.assertEqual(dlg.part, gw.PAUSE)
        dlg.reject()
        self.assertEqual(self.open().fire_key, Qt.Key.Key_X)

    def test_a_button_ends_the_scrolling(self):
        dlg = self.open()
        self.ready(dlg)
        self.main._rt_drag_scroll = False
        self.now += 1.1
        dlg.tick()
        self.assertEqual(dlg.part, gw.PAUSE)
        self.assertFalse(dlg.bar.isHidden())

    def test_unplugged(self):
        dlg = self.open()
        self.ready(dlg)
        with mock.patch.object(dlg.pilots[0].client, "_xfer", side_effect=HidDeviceError("Timed out")):
            self.now += 1.1
            dlg.tick()
        self.assertEqual((dlg.part, dlg.pilots), (gw.MENU, []))
        self.assertIn("can't play", dlg.note.text())
        self.assertTrue(training.cut_off("E660SERIALa"))  # so Kloopy offers to put them back

    def test_the_pointer_must_be_in_the_window(self):
        dlg = self.open()
        self.over_it = False
        dlg.go()
        self.assertEqual((dlg.part, dlg.pilots), (gw.MENU, []))

    def test_macos_gives_the_real_amount(self):
        """Qt makes one notch of each event there; the game goes by what the system says."""
        amounts = [((0.0, 0.0), (0.1, 0.0)), ((1.5, 0.0), (0.1, 0.0)), ((30.0, 0.0), (4.0, 0.0)), None]
        for raw in (True, False):
            mac = mac_scroll.MacScroll(mock.Mock(amounts=mock.Mock(
                side_effect=[a if raw or a is None else ((0.0, 0.0), a[1]) for a in amounts])))
            for _ in amounts[:-1]:
                mac.nativeEventFilter(b"mac_generic_NSEvent", 1)
            mac.nativeEventFilter(b"other", 1)  # not looked at
            mac.nativeEventFilter(b"mac_generic_NSEvent", 1)
            self.assertEqual((mac.events, mac.has_raw), (3, raw))
            x, y = mac.take()
            self.assertAlmostEqual(x, 31.5 if raw else 4.2)
            self.assertEqual((y, mac.take()), (0.0, (0.0, 0.0)))
        dlg = self.open()
        dlg._mac = mock.Mock(events=9, has_raw=True)
        dlg.go()
        for amount in [(1.5, 0.0)] + [(60.0, 0.0)] * 20 + [(0.0, 90.0)] * 20:
            dlg._mac.take.return_value = amount
            dlg.wheelEvent(mock.Mock())
        self.assertEqual(dlg.part, gw.PLAY)
        dlg.game.ship = mt.Thing(500, 350)
        dlg._mac.take.return_value = (1.5 * dlg.pilots[0].dpi, 0.0)  # an inch, in one event
        dlg.wheelEvent(mock.Mock())
        self.assertAlmostEqual(dlg.game.ship.angle, mw.TURN_PER_INCH, 5)
        dlg._mac = None

    def test_systems_with_whole_notches(self):
        s = bg.Steps()
        self.assertEqual(s.units(0, 240), (0, 2))
        self.assertEqual(s.units(-7, 120), (-7, 120))

    def test_settings_of_older_firmware(self):
        cfg = CustomFwConfig()
        cfg.more = None
        self.assertTrue(bg.flying(cfg, bg.PUSHES).hardware.drag_scroll_vertical_only)
        self.assertFalse(cfg.hardware.drag_scroll_vertical_only)


if __name__ == "__main__":
    unittest.main()
