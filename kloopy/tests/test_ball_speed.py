"""The ball's speed from the pointer, and the Offset it suggests."""

import unittest
from unittest import mock

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import ball_speed as bs
from kloopy.custom_channel import CustomFwConfig
from kloopy.explain import acceleration_factor
from kloopy.kde_mouse import KdeMouseSettings


def settings(on=False, dpi=1000):
    cfg = CustomFwConfig()
    cfg.hardware.accel_enabled = on
    cfg.hardware.dpi_presets[cfg.hardware.active_dpi_index] = dpi
    return cfg


def factor(speed, cfg):
    hw = cfg.hardware
    return acceleration_factor(speed, hw.accel_takeoff, hw.accel_growth, hw.accel_offset, hw.accel_limit) if hw.accel_enabled else 1


def roll(meter, cfg, counts=1.0, fast=2.0, slow=0.3, far=600.0, every=0.016):
    """To a target `far` pixels to the right, fast at first and slow for the last fifth."""
    dpi = cfg.hardware.dpi_presets[cfg.hardware.active_dpi_index]
    meter.begin()
    x = t = 0.0
    shown = []
    while x < far:
        ball = fast if x < 0.8 * far else slow
        shown.append(meter.move(x, 0, t))
        x += ball * factor(ball, cfg) * dpi / counts * every
        t += every
    return meter.hit(far, 0), shown


class SpeedTests(unittest.TestCase):
    def test_the_curve_turned_round(self):
        cfg = settings(on=True)
        for speed in (0.05, 0.5, 2, 2.2, 6, 20, 60):
            self.assertAlmostEqual(bs.ball_speed(speed * factor(speed, cfg), cfg), speed, places=3)
        self.assertEqual(bs.ball_speed(3, settings()), 3)
        self.assertEqual(bs.ball_speed(0, cfg), 0)

    def test_measured_with_any_dpi_and_acceleration(self):
        for on in (False, True):
            for dpi, counts in ((600, 1.0), (1600, 1.0), (1000, 2.0)):
                with self.subTest(on=on, dpi=dpi, counts=counts):
                    cfg = settings(on, dpi)
                    (way, near), shown = roll(bs.Meter(cfg, counts), cfg, counts)
                    self.assertAlmostEqual(way, 2, delta=0.1)
                    self.assertAlmostEqual(near, 0.3, delta=0.05)
                    self.assertAlmostEqual(max(shown), 2, delta=0.1)

    def test_a_rest_isnt_a_slow_movement(self):
        meter = bs.Meter(settings(), 1.0)
        for i in range(6):
            meter.move(i * 50, 0, i * 0.016)
        fast = meter.move(300, 0, 6 * 0.016)
        self.assertEqual(meter.move(301, 0, 5.0), fast)  # too little to say yet
        self.assertIsNone(bs.Meter(settings(), 1.0).hit(5, 5))

    def test_only_where_the_system_doesnt_change_it(self):
        kde = KdeMouseSettings()
        kde.flat_acceleration, kde.pointer_acceleration = True, 0.0
        self.assertEqual(bs.counts_per_pixel(kde), 1)
        kde.pointer_acceleration = -0.5
        self.assertEqual(bs.counts_per_pixel(kde), 2)
        kde.flat_acceleration = False
        self.assertIsNone(bs.counts_per_pixel(kde))
        for system in ("linux", "darwin"):
            with mock.patch.object(bs.sys, "platform", system):
                self.assertIsNone(bs.counts_per_pixel(None))
        for plain, expected in ((True, 1.5), (False, None)):
            with mock.patch.object(bs.sys, "platform", "win32"), mock.patch.object(bs, "_windows_is_plain", lambda: plain):
                self.assertEqual(bs.counts_per_pixel(None, 1.5), expected)


class OffsetTests(unittest.TestCase):
    def advice(self, pairs, cfg=None):
        return bs.first_offset([{"speeds_to": [list(p) for p in pairs]}], cfg or settings(True))

    def test_suggested(self):
        self.assertIsNone(self.advice([(8, 4)] * 5))
        a = self.advice([(8, 4)] * 6)
        self.assertEqual((a.kind, a.value), ("try", 4.0))

    def test_nothing_to_change(self):
        self.assertEqual(self.advice([(8, 2.1)] * 6).kind, "stay")  # it is 2.2
        self.assertIn("can't help", self.advice([(4, 3.5)] * 6).words)

    def test_broken_results(self):
        runs = [{"speeds_to": x} for x in (5, None, [1], [[1]], [["a", 2]], [[True, 2]], [[float("nan"), 1]])] + [{}]
        self.assertEqual(bs.measured(runs), [])


if __name__ == "__main__":
    unittest.main()
