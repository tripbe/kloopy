"""The training and the games: tried settings always go, newer ones stay, and chance isn't a suggestion."""

import json
import os
import random
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import test_training_window as ttw  # noqa: E402

from kloopy import city_shield, speed_test, training, training_stats  # noqa: E402
from kloopy import training_games as tg  # noqa: E402
from kloopy import training_tune as tt  # noqa: E402
from kloopy.ball_game import BOTH, Pilot  # noqa: E402
from kloopy.custom_channel import CustomChannelClient, CustomFwConfig  # noqa: E402
from kloopy.devices import MODELS_BY_ID  # noqa: E402
from kloopy.hid_device import HidDeviceError, MockPloopyDevice  # noqa: E402
from kloopy.training import ACCELERATION, DIRECTIONS, LONG, SCROLL, SNIPER  # noqa: E402

SERIAL = "E660SERIALa"


def late(real, times=1):
    """The first answers don't come; the trackball stays connected."""
    left = [times]

    def xfer(*args):
        if left[0]:
            left[0] -= 1
            raise HidDeviceError("timed out")
        return real(*args)
    return xfer


class LostAnswerTests(ttw.WindowTests):
    def live(self):
        return CustomChannelClient(self.main.xfer).read_all()

    def test_everything_goes_back_after_a_lost_answer(self):
        for exercise in (ACCELERATION, SCROLL, SNIPER, LONG, DIRECTIONS):
            with self.subTest(exercise):
                before = self.live()
                dlg = self.open()
                self.begin(dlg, exercise)
                dlg.client._xfer = late(self.main.xfer)
                dlg._try(dlg.client.read_all)
                self.assertTrue(dlg._gone)
                self.assertIn("didn't answer", dlg.lbl_title.text())
                dlg.btn_go.click()
                self.assertEqual(self.live(), before)
                self.assertFalse(self.main._rt_drag_scroll or self.main._rt_sniper or self.main._auto_state[0])
                self.assertFalse((self.tmp / training.FILE_NAME).exists())

    def test_closing_with_a_lost_answer(self):
        before = self.live()
        dlg = self.open()
        self.begin(dlg, SCROLL)
        self.assertTrue(self.main._rt_drag_scroll)
        dlg.client._xfer = late(self.main.xfer, 2)
        dlg.close()
        self.assertFalse(self.main._rt_drag_scroll)
        self.assertEqual(self.live(), before)

    def test_the_last_page_names_everything_kept(self):
        dlg = self.open()
        dlg._note_kept("accel_enabled", "Acceleration is on.")
        dlg._note_kept("sniper_dpi", "Sniper 300.")
        dlg._note_kept("sniper_dpi", "Sniper 400.")
        dlg._finish()
        self.assertEqual(dlg._kept, "Acceleration is on. Sniper 400.")


# the tests of the base class run in their own module
for _name in [n for n in dir(ttw.WindowTests) if n.startswith("test_")]:
    setattr(LostAnswerTests, _name, None)


class PutBackTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.dev = MockPloopyDevice(model=MODELS_BY_ID["aplus"], more_settings=True)
        self.dev.connect()
        self.client = CustomChannelClient(self.dev.xfer)
        self.client.probe_telemetry()

    def cut_off(self, sniper):
        trial = training.Trial(self.client, SERIAL, self.base)
        cfg = tt.with_value(trial.before, tt.SNIPER_DPI, sniper)
        cfg.hardware.accel_limit = 0.35
        trial.set(cfg)
        return trial.before

    def test_newer_changes_stay(self):
        before = self.cut_off(800)
        now = self.client.read_all()
        now.hardware.sniper_dpi, now.gestures.threshold = 777, 66
        self.client.write_all(now, save=True)
        kept = training.unfinished(self.client, SERIAL, self.base)
        self.assertEqual((kept.hardware.sniper_dpi, kept.gestures.threshold), (777, 66))
        self.assertEqual(kept.hardware.accel_limit, before.hardware.accel_limit)
        self.assertTrue(training.put_back(self.client, kept))
        self.assertEqual(self.client.read_all(), kept)

    def test_nothing_is_asked_when_nothing_tried_is_left(self):
        self.cut_off(800)
        now = self.client.read_all()
        now.hardware.sniper_dpi, now.hardware.accel_limit = 777, 0.5
        self.client.write_all(now, save=True)
        self.assertIsNone(training.unfinished(self.client, SERIAL, self.base))
        self.assertFalse(training.cut_off(SERIAL, self.base))

    def test_a_file_from_an_older_kloopy(self):
        before = self.cut_off(800)
        path = self.base / training.FILE_NAME
        data = json.loads(path.read_text())
        del data["trackballs"][SERIAL]["tried"]
        path.write_text(json.dumps(data))
        self.assertEqual(training.unfinished(self.client, SERIAL, self.base), before)

    def test_a_resting_game_has_the_users_settings(self):
        before = self.client.read_all()
        with mock.patch.object(training, "default_config_dir", lambda: self.base):
            pilot = Pilot(self.dev, SERIAL, own=False)
            pilot.fly(BOTH)
            self.assertNotEqual(self.client.read_all(), before)
            pilot.rest()
            self.assertEqual(self.client.read_all(), before)
            self.assertFalse(self.dev._rt_drag_scroll)
            pilot.fly(BOTH)
            self.assertTrue(self.dev._rt_drag_scroll)
            pilot.client._xfer = late(self.dev.xfer)
            self.assertTrue(pilot.end())
        self.assertEqual(self.client.read_all(), before)

    def test_results_that_cant_be_read_are_set_aside(self):
        path = self.base / training_stats.FILE_NAME
        for text in ('{"schema": "newer", "exercises": {}}', "{broken"):
            path.write_text(text)
            training_stats.add(SCROLL, {"right": 1, "of": 1, "seconds": 1.0, "missed": []}, self.base)
            self.assertEqual(path.with_suffix(".unreadable").read_text(), text)
            self.assertEqual(len(training_stats.load(self.base)[SCROLL]), 1)
        path = self.base / speed_test.FILE_NAME
        path.write_text("{broken")
        speed_test.add({}, self.base)
        self.assertEqual(path.with_suffix(".unreadable").read_text(), "{broken")


class AdviceTests(unittest.TestCase):
    def setUp(self):
        self.cfg = CustomFwConfig()
        self.runs = []

    def play(self, dpi, score, feel, times=1):
        cfg = tt.with_value(self.cfg, tt.DPI, dpi)
        self.runs += [{"tried": [tt.tried(cfg, tt.DPI, score, feel)]}] * times

    def test_not_past_a_value_that_felt_wrong_the_other_way(self):
        mine = tt.value(self.cfg, tt.DPI)
        above = tt.next_value(tt.DPI, mine, tt.UP)
        self.play(mine, 1, tt.UP)
        self.play(above, 1, tt.DOWN, 3)
        self.assertEqual(tt.advice(self.runs, self.cfg, tt.DPI).kind, "stay")

    def test_nothing_from_rounds_without_a_score_or_an_answer(self):
        mine = tt.value(self.cfg, tt.DPI)
        self.play(mine, 0, None, 3)
        self.play(2400, 0, None, 3)
        self.assertEqual(tt.advice(self.runs, self.cfg, tt.DPI).kind, "stay")
        self.runs.clear()
        self.play(mine, 1, tt.UP, 3)
        self.play(tt.next_value(tt.DPI, mine, tt.UP), 1, None, 3)
        self.assertEqual(tt.advice(self.runs, self.cfg, tt.DPI).kind, "more")

    def test_chance_is_seldom_a_suggestion(self):
        rng, speeds, said = random.Random(5), tg.speeds_around(900), 0
        for _ in range(400):
            said += tg.suggestion({d: [2 * 2.718 ** rng.gauss(0, 0.2) for _r in range(3)] for d in speeds}, 900)[0] is not None
        self.assertLess(said / 400, 0.25)
        good = {d: [2.0, 2.1, 1.9] for d in speeds}
        good[1200] = [3.0, 3.1, 2.9]
        self.assertEqual(tg.suggestion(good, 900)[0], 1200)

    def test_maze_settings_know_each_other(self):
        dpi, sniper = tt.KNOBS[training.MAZE]
        self.assertIn(sniper.key, dpi.others)
        self.assertIn(dpi.key, sniper.others)
        self.assertEqual(tt.value(tt.with_value(self.cfg, sniper, 300), sniper), 300)

    def test_speeds_the_trackball_can_have(self):
        self.assertEqual(tg.speeds_around(600, low=480, high=4020), [600, 800, 1000, 1200, 1600])

    def test_speeds_with_and_without_acceleration(self):
        runs = [{"speeds": [[800, 1]], "accel": True}, {"speeds": [[800, 2]], "accel": False}, {"speeds": [[800, 3]]}]
        self.assertEqual(training_stats.speed_scores(runs, True), {800: [1.0, 3.0]})
        self.assertEqual(training_stats.speed_scores(runs), {800: [2.0, 3.0]})


class ShieldTests(unittest.TestCase):
    def test_a_spare_city_is_built_when_all_are_gone(self):
        g = city_shield.Game(random.Random(2))
        g.cities, g._spare, g._to_come, g.rockets = [False] * len(g.cities), 1, 0, []
        for _ in range(400):
            g.step(0.05)
            if any(g.cities):
                break
        self.assertEqual((sum(g.cities), g._spare, g.over), (1, 0, False))


if __name__ == "__main__":
    unittest.main()
