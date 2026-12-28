"""The game Marble Run: physics, and a robot that must finish every course in time."""

import math
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_meteors as tm  # noqa: E402
from kloopy import game_window as gw, marble as mb  # noqa: E402

DT = 1 / 60


def between(points):
    """Points along the way, a fifth of a cell apart."""
    for (x, y), (u, v) in zip(points, points[1:]):
        n = max(1, int(math.dist((x, y), (u, v)) * 5))
        for i in range(n):
            yield x + (u - x) * i / n, y + (v - y) * i / n


def play(course, seconds=400, hand=2.2, limit=True):
    """Follows the middle of the way with what a hand can do: some inches of ball a second. Returns the game and time."""
    g = mb.Game(course, random.Random(1))
    if not limit:
        g.time = 1e6
    way, at, t, pad = g.course.way, 1, 0.0, 0
    while t < seconds and not g.said and not g.over:
        if g.lost_for:  # back to the last pad: go on from there
            x, y, _z = g.course.pads[g.pad]
            at = 1 + next(i for i, w in enumerate(way) if math.dist(w[:2], (x, y)) < 0.01)
        wx, wy, phase = way[min(at, len(way) - 1)]
        dx, dy = wx - g.x, wy - g.y
        far = math.hypot(dx, dy)
        speed = 4.2 if far > 1.2 else 2.6
        here = g.course.tiles.get((math.floor(g.x), math.floor(g.y)))
        if phase is not None and here is not None and here.kind != "blink":
            speed = 4.2 if (g.clock + phase) % mb.BLINK_S < 0.5 else 0.0  # wait for the tiles to come
        ahead = [w[:2] for w in way[at:at + 3]]
        if any((math.floor(x), math.floor(y)) not in g.course.tiles for x, y in between([(g.x, g.y), *ahead])):
            speed = 6.0  # a run-up
        if far < 0.3 or (at + 1 < len(way) and far < 0.8 and math.dist((g.x, g.y), way[at + 1][:2]) < math.dist((wx, wy), way[at + 1][:2])):
            at += 1
        want = (dx / far * speed, dy / far * speed) if far else (0, 0)
        ex, ey = want[0] - g.vx, want[1] - g.vy
        most = hand * mb.PUSH_PER_INCH * DT
        size = math.hypot(ex, ey)
        if size > most:
            ex, ey = ex / size * most, ey / size * most
        # to inches as seen on the screen
        g.push((ex - ey) * mb.SQRT / mb.PUSH_PER_INCH, (-ex - ey) * mb.SQRT / mb.PUSH_PER_INCH)
        g.step(DT)
        t += DT
    return g, t


class CourseTests(unittest.TestCase):
    def test_every_course_can_be_finished_in_time(self):
        for i, c in enumerate(mb.COURSES):
            g, t = play(i)
            self.assertTrue(g.said, f"{c.name}: only to pad {g.pad} of {len(c.pads) - 1}, {g.falls} falls")
            self.assertLess(t, c.limit * 0.8, c.name)

    def test_nothing_overlaps_and_the_way_is_there(self):
        for c in mb.COURSES:
            self.assertGreater(len(c.pads), 2)
            self.assertEqual(sum(t.kind == "goal" for t in c.tiles.values()) > 0, True)
            for x, y, z in c.pads:
                self.assertEqual(c.tiles[math.floor(x), math.floor(y)].z[0], z)


class RuleTests(unittest.TestCase):
    def game(self, course=0):
        g = mb.Game(course, random.Random(1))
        for _ in range(60):
            g.step(DT)
        self.assertFalse(g.flying)
        return g

    def test_it_goes_where_the_ball_goes(self):
        g = self.game()
        g.push(0.2, 0)
        self.assertTrue(g.vx > 0 > g.vy)  # right on the screen
        g = self.game()
        g.push(0, 0.2)
        self.assertTrue(g.vx < 0 and g.vy < 0)  # up
        g.push(0, -0.2)
        self.assertAlmostEqual(math.hypot(g.vx, g.vy), 0)  # rolled back: it stands

    def test_falling_costs_only_time(self):
        g = self.game()
        g.score, before = 300, g.time
        g.push(0, 2)
        for _ in range(int(3.5 / DT)):
            g.step(DT)
        self.assertEqual((g.falls, g.score, g.pad), (1, 300, 0))
        self.assertFalse(g.lost_for)
        self.assertAlmostEqual(before - g.time, 3.5, 1)

    def test_a_wall_stops_it(self):
        g = self.game()
        (i, j), _t = next((at, t) for at, t in g.course.tiles.items() if t.kind == "post")
        g.x, g.y, g.z, g.vx, g.vy, g.flying = i + 0.5, j - 0.6, g.floor(i + 0.5, j - 0.6), 0.0, 3.0, False
        for _ in range(20):
            g.step(DT)
            self.assertLess(g.y, j)
        self.assertLess(g.vy, 0)

    def test_a_deep_fall_breaks_it(self):
        for deep, breaks in ((1.5, False), (3.5, True)):
            g = self.game()
            g.z, g.vz, g.flying = g.z + deep, 0.0, True
            for _ in range(60):
                g.step(DT)
            self.assertEqual(g.falls, int(breaks))

    def test_vanishing_floor(self):
        g = self.game(4)
        t = next(t for t in g.course.tiles.values() if t.kind == "blink")
        g.clock = -t.phase + 1.0
        self.assertTrue(g.solid(t) and not g.warns(t))
        g.clock = -t.phase + mb.BLINK_ON_S - 0.1
        self.assertTrue(g.solid(t) and g.warns(t))
        g.clock = -t.phase + mb.BLINK_ON_S + 0.1
        self.assertFalse(g.solid(t) or g.warns(t))

    def test_the_next_course_and_the_end(self):
        g, _t = play(0)
        self.assertEqual(g.score, 3 * mb.PAD_POINTS + int(g.time) * mb.SECOND_POINTS)
        left = g.time
        while g.said:
            g.step(DT)
        self.assertEqual((g.number, g.pad), (1, 0))
        self.assertAlmostEqual(g.time, mb.COURSES[1].limit + min(10, left / 2), 1)
        g, _t = play(len(mb.COURSES) - 1)
        while not g.over:
            g.step(DT)
        self.assertTrue(g.won)
        g = self.game()
        g.time = 0.01
        g.step(DT)
        self.assertTrue(g.over and not g.won)


class WindowTests(tm.BallGameCase):
    OPENS = "_open_marble"

    def test_playing(self):
        dlg = self.open()
        self.assertEqual((dlg.cmb_crew.count(), dlg.cmb_start.count()), (1, 1))
        self.assertIsNone(dlg.btn_key.parent())
        self.ready(dlg)
        self.assertTrue(self.settings(self.main)[1])
        g = dlg.game
        for _ in range(50):
            self.now += 0.02
            dlg.tick()
        dlg.rolled(0, dlg.pilots[0].dpi // 5)  # towards oneself: down on the screen
        self.assertTrue(g.vx > 0 and g.vy > 0)
        dlg.sky.grab()
        dlg.pause()
        self.assertFalse(dlg.cmb_start.isEnabled() or self.settings(self.main)[1])
        dlg.go()
        self.assertIs(dlg.game, g)
        g.number, g.score, g.time = 2, 900, 0.001
        self.now += 0.02
        dlg.tick()
        self.assertEqual((dlg.part, dlg.best, dlg.reached), (gw.OVER, {"one": 900}, 2))
        dlg.reject()
        self.assertEqual(self.main._ext_stored, self.stored[0])
        again = self.open()
        self.assertEqual(again.cmb_start.count(), 3)
        again.cmb_start.setCurrentIndex(2)
        self.assertEqual((again.new_game().number, again.mode(), again.sky.best), (2, "from 3", 0))


if __name__ == "__main__":
    unittest.main()
