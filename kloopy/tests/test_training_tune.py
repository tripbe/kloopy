"""Settings tried in the training: steps, what is kept of a round, and the suggestion."""

import json
import tempfile
import unittest
from pathlib import Path

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import training_stats, training_tune as tt
from kloopy.custom_channel import CustomChannelClient, CustomFwConfig
from kloopy.hid_device import MockPloopyDevice
from kloopy.training import SNIPER
from kloopy.training_tune import DOWN, RIGHT, UP


def _client():
    device = MockPloopyDevice()
    return CustomChannelClient(device.xfer)


class TuneTests(unittest.TestCase):
    def setUp(self):
        self.cfg = CustomFwConfig()  # Sniper at 300 DPI
        self.runs = []

    def play(self, value, score, feel, times=1, knob=tt.SNIPER_DPI, cfg=None):
        for _ in range(times):
            self.runs.append({"tried": [tt.tried(tt.with_value(cfg or self.cfg, knob, value), knob, score, feel)]})

    def advice(self, knob=tt.SNIPER_DPI):
        a = tt.advice(self.runs, self.cfg, knob)
        return a.kind, a.value

    def test_every_setting_is_changed_alone_and_survives_the_trackball(self):
        client = _client()
        client.probe_telemetry()
        before = client.read_all()
        for knob in {k for ks in tt.KNOBS.values() for k in ks} | set(tt.ACCEL_ALL):
            for step in knob.steps:
                with self.subTest(knob.key, step=step):
                    cfg = tt.with_value(before, knob, step)
                    client.write_all(cfg, save=False)
                    back = client.read_all()
                    self.assertAlmostEqual(tt.value(back, knob), step, places=2)
                    self.assertEqual(tt.with_value(back, knob, tt.value(before, knob)), before)

    def test_steps(self):
        k = tt.SNIPER_DPI
        self.assertEqual([tt.next_value(k, 300, f) for f in (UP, RIGHT, DOWN)], [400, None, 250])
        self.assertEqual([tt.next_value(k, 310, f) for f in (UP, DOWN)], [400, 300])  # between two steps
        self.assertIsNone(tt.next_value(k, 100, DOWN))
        client = _client()
        tel = client.probe_telemetry()
        self.assertTrue(all(tel.dpi_min <= s <= tel.dpi_max for s in tt.steps(tt.DPI, tel)))

    def test_the_feel_leads_and_the_rounds_decide(self):
        self.assertEqual(self.advice(), ("more", None))
        self.play(300, 2.0, DOWN)
        self.assertEqual(self.advice(), ("try", 250))
        self.play(250, 2.5, RIGHT, 3)
        self.assertEqual(self.advice(), ("try", 300))  # one round with one's own is no comparison
        self.play(300, 2.0, DOWN, 2)
        self.assertEqual(self.advice(), ("keep", 250))

    def test_worse_isnt_suggested_because_it_feels_right(self):
        self.play(300, 3.0, DOWN, 3)
        self.play(250, 2.0, RIGHT, 3)
        self.assertEqual(self.advice(), ("stay", None))

    def test_better_isnt_suggested_when_it_feels_wrong(self):
        self.play(300, 2.0, RIGHT, 3)
        self.play(400, 3.0, DOWN, 3)
        self.assertEqual(self.advice(), ("stay", None))

    def test_a_little_better_is_chance(self):
        self.play(300, 2.0, RIGHT, 3)
        self.play(400, 2.05, RIGHT, 3)
        self.assertEqual(self.advice(), ("stay", None))

    def test_between_two_that_feel_wrong(self):
        self.play(300, 2.0, DOWN, 3)
        self.play(250, 2.0, UP, 3)
        self.assertEqual(self.advice(), ("stay", None))

    def test_without_answers_the_score_counts(self):
        self.play(300, 2.0, None, 3)
        self.play(400, 3.0, None, 3)
        self.assertEqual(self.advice(), ("keep", 400))

    def test_other_settings_must_be_the_same(self):
        other = tt.with_value(self.cfg, tt.DPI, 2400)
        self.play(40, 1.0, UP, 3, tt.FLICK, other)
        self.assertEqual(self.advice(tt.FLICK), ("more", None))
        self.cfg = other
        self.assertEqual(self.advice(tt.FLICK), ("try", 50))

    def play_set(self, to, score, times=1, feels=(None,) * 4, cfg=None):
        cfg = tt.with_values(cfg or self.cfg, tt.ACCEL, to)
        for _ in range(times):
            self.runs.append({"tried": [tt.tried(cfg, k, score, f) for k, f in zip(tt.ACCEL, feels)]})

    def set_advice(self):
        a = tt.set_advice(self.runs, self.cfg, tt.ACCEL)
        return a.kind, a.values

    def test_the_defaults_against_ones_own(self):
        default, own = tt.defaults(tt.ACCEL), (0.4, 3, 1, 4)
        self.assertEqual(default, (0.2, 2.2, 0.25, 2))
        self.cfg = tt.with_values(self.cfg, tt.ACCEL, own)
        self.assertEqual(self.set_advice(), ("more", own))
        self.play_set(own, 2.0, 3)
        self.assertEqual(self.set_advice(), ("try", default))
        self.play_set(default, 3.0, 2)
        self.assertEqual(self.set_advice(), ("try", default))
        self.play_set(default, 3.0)
        self.assertEqual(self.set_advice(), ("keep", default))

    def test_rounds_from_before_averaging_count_as_without(self):
        own = tt.defaults(tt.ACCEL)
        self.play_set(own, 2.0, 3)
        averaged = tt.with_value(self.cfg, tt.ACCEL_SMOOTH, 10)
        for _ in range(3):
            self.runs.append({"tried": [tt.tried(averaged, k, 3.0, None) for k in tt.ACCEL_ALL]})
        a = tt.set_advice(self.runs, self.cfg, tt.ACCEL_ALL)
        self.assertEqual((a.kind, a.values), ("keep", (*own, 10)))
        self.assertIn("Averaging 10 ms", a.words)

    def test_any_values_tried_freely_can_win(self):
        free = (0.1, 1, 0.6, 8)
        self.play_set(tt.defaults(tt.ACCEL), 2.0, 3)  # the user's own are the defaults
        self.assertEqual(self.set_advice(), ("stay", None))
        self.play_set(free, 2.05)
        self.assertEqual(self.set_advice(), ("stay", None))
        self.play_set(free, 3.0, 2)
        self.assertEqual(self.set_advice(), ("keep", free))
        self.play_set(free, 3.0, 4, (None, tt.UP, None, None))
        self.assertEqual(self.set_advice(), ("stay", None))  # went well, but felt wrong

    def test_sets_of_another_dpi_or_broken_ones_dont_count(self):
        own = tt.defaults(tt.ACCEL)
        self.play_set(own, 2.0, 3, cfg=tt.with_value(self.cfg, tt.DPI, 2400))
        self.runs += [{}, {"tried": 5}, {"tried": [3, {"knob": []}]}, {"tried": [tt.tried(self.cfg, tt.ACCEL_LIMIT, 1, None)]}]
        self.assertEqual(self.set_advice(), ("more", own))

    def test_kept_with_the_results(self):
        with tempfile.TemporaryDirectory() as folder:
            t = tt.tried(self.cfg, tt.SNIPER_DPI, 2.0, UP)
            pair = {"without": [1, 2, 0], "with Sniper": [1, 3, 0]}
            for broken in (t, {**t, "value": "x"}, {**t, "feel": 7}, 3, {**t, "score": None}):
                training_stats.add(SNIPER, {"pair": pair, "tried": [broken]}, Path(folder))
            training_stats.add(SNIPER, {"pair": pair, "tried": 5}, Path(folder))
            runs = training_stats.load(Path(folder))[SNIPER]
            self.assertEqual(len(runs), 6)  # a broken part doesn't cost the result
            self.assertEqual(tt.rounds(runs, self.cfg, tt.SNIPER_DPI), [json.loads(json.dumps(t))])


if __name__ == "__main__":
    unittest.main()
