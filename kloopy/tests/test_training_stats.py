"""The training's results: what is kept, and what is said about them."""

import tempfile
import unittest
from pathlib import Path

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import training_stats as st
from kloopy.custom_channel import CustomFwConfig, TapHoldSlot
from kloopy.training import DIRECTIONS, SCROLL, SNIPER, buttons_for


def run(right, seconds, *missed):
    return {"right": right, "of": 5, "seconds": seconds, "missed": list(missed)}


class StatsTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)

    def test_kept_and_cleared(self):
        for i in range(st.KEPT + 5):
            st.add(DIRECTIONS, run(5, i), self.base)
        runs = st.load(self.base)[DIRECTIONS]
        self.assertEqual((len(runs), runs[-1]["seconds"]), (st.KEPT, st.KEPT + 4))
        st.clear(self.base)
        st.clear(self.base)
        self.assertEqual(st.load(self.base), {})

    def test_a_broken_file(self):
        path = self.base / st.FILE_NAME
        for text in ("no json", "[]", '{"schema": "%s", "exercises": {"%s": [1, {"right": 1}, {"pair": {"a": [1]}}]}}'
                     % (st.SCHEMA, DIRECTIONS)):
            path.write_text(text)
            self.assertFalse(any(st.load(self.base).values()))
        st.add(DIRECTIONS, run(5, 1), self.base)
        self.assertEqual(len(st.load(self.base)[DIRECTIONS]), 1)

    def test_a_part_that_wasnt_played_again(self):
        st.add(SNIPER, {"pair": {"without": [2, 2, 1], "with Sniper": [1, 3, 0]}}, self.base)
        st.add(SNIPER, {"pair": {"without": [0, 0, 0], "with Sniper": [2, 3, 0]}}, self.base)
        st.add(SNIPER, {"pair": {"without": [0, 0, 0], "with Sniper": [0, 0, 0]}}, self.base)
        runs = st.load(self.base)[SNIPER]
        self.assertEqual(len(runs), 2)
        self.assertEqual(st.summary(runs), "All 2 rounds: without 2.0 s, 1 missed; with Sniper 1.5 s, 0 missed")

    def test_being_right_comes_before_being_quick(self):
        self.assertEqual(st.summary([run(5, 2.0)]), "First round")
        self.assertIn("Best of 2 rounds: 5 of 5, 2.0 s", st.summary([run(5, 2.0), run(4, 0.5)]))
        self.assertIn("★", st.summary([run(5, 2.0), run(5, 1.5)]))
        self.assertNotIn("★", st.summary([run(5, 2.0), run(5, 2.0)]))

    def test_two_settings_over_all_rounds(self):
        a = {"pair": {"without": [2.0, 2, 1], "with Sniper": [1.0, 3, 0]}}
        b = {"pair": {"without": [4.0, 2, 1], "with Sniper": [2.0, 3, 0]}}
        self.assertEqual(st.summary([a]), "")
        self.assertEqual(st.summary([a, b]), "All 2 rounds: without 3.0 s, 2 missed; with Sniper 1.5 s, 0 missed")
        self.assertEqual(st.seconds(b), 2.0)

    def test_what_still_goes_wrong(self):
        self.assertEqual(st.weak([run(3, 1, "a", "b"), run(4, 1, "b")]), ["b", "a"])
        self.assertEqual(st.weak([run(4, 1, "a")] + [run(5, 1)] * st.RECENT), [])

    def test_own_buttons(self):
        cfg = CustomFwConfig()
        cfg.taphold[1] = TapHoldSlot(tap=1, hold=0x7E45)
        keys = [[0, 0x7E45, 0, 0x7E50], [0x7E01, 0, 0, 0]]
        self.assertEqual(buttons_for(SCROLL, keys, 4, cfg), ["button 2", "button 4", "button 1 on layer 1"])
        self.assertEqual(buttons_for(SCROLL, keys, 1, cfg), ["button 1 on layer 1"])
        self.assertEqual(buttons_for(SNIPER, keys, 4, cfg), [])


if __name__ == "__main__":
    unittest.main()
