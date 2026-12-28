"""Telling short from long flicks by the firmware's positions."""

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from kloopy import long_flicks as lf  # noqa: E402


class LongFlickTests(unittest.TestCase):
    def test_a_flick_ends_with_a_short_rest(self):
        s = lf.Stroke()
        s.start()
        for i in range(5):
            self.assertTrue(s.move(20 * i, 0, 1 + i * 0.03))
        s.move(70, 0, 1.15)  # rolls back a little
        self.assertFalse(s.rests(1.2))
        self.assertTrue(s.rests(1.3))
        self.assertEqual(s.finish(1.3), (80, 0))
        self.assertFalse(s.rests(2))

    def test_the_next_one_while_the_firmware_counts_on(self):
        s = lf.Stroke()
        s.start()
        s.move(100, 0, 1.0)
        s.finish(1.15)
        self.assertFalse(s.move(105, 0, 1.2))  # the rest of the first
        self.assertTrue(s.move(105, 50, 1.5))
        self.assertEqual(s.finish(1.7), (0, 50))

    def test_directions(self):
        self.assertEqual([lf.direction(x, y, False) for x, y in ((9, 0), (9, 9), (0, 9), (-9, 0), (0, -9), (9, -9), (9, -1))],
                         [0, 1, 2, 4, 6, 7, 0])
        self.assertEqual([lf.direction(x, y, True) for x, y in ((9, 1), (1, 9), (-9, 1), (1, -9), (9, -8))], [0, 2, 4, 6, 0])

    def test_the_limit_is_learned(self):
        self.assertIsNone(lf.best_limit([(False, 80), (True, 300)], 40))
        clear = [(False, d) for d in (70, 90, 120)] + [(True, d) for d in (240, 300, 400)]
        self.assertEqual(lf.best_limit(clear, 40), (180, 0))
        self.assertIn("100 %", lf.verdict(clear, 40))
        self.assertEqual(lf.best_limit(clear + [(False, 350)], 40), (180, 1))
        self.assertIsNone(lf.best_limit([(i < 3, 200.0) for i in range(6)], 40))

    def test_only_the_same_dpi(self):
        runs = [{"dpi": 800, "flicks": [[1, 300], [0, 90], "x", [1]]}, {"dpi": 1600, "flicks": [[1, 480]]}, {}]
        self.assertEqual(lf.samples(runs, 800), [(True, 300.0), (False, 90.0)])


if __name__ == "__main__":
    unittest.main()
