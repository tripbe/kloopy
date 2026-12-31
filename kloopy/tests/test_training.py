"""The trackball's side of the guided training: nothing stays that the user didn't want."""

import copy
import dataclasses
import json
import tempfile
import unittest
from pathlib import Path

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import training as tr
from kloopy.custom_channel import (
    AUTO_PRACTICE,
    RT_ACTION_ON,
    RT_TARGET_DRAG_SCROLL,
    RT_TARGET_SNIPER,
    CustomChannelClient,
    TapHoldSlot,
)
from kloopy.devices import MODEL_ADEPT, MODEL_APLUS, MODEL_NANO2
from kloopy.hid_device import HidDeviceError, MockPloopyDevice

SERIAL = "TEST0001"


class TrainingTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)

    def trackball(self, model=MODEL_APLUS, **kw):
        dev = MockPloopyDevice(model=model, **kw)
        client = CustomChannelClient(dev.xfer)
        client.probe_telemetry()
        cfg = client.read_all()
        cfg.hardware.accel_takeoff = 3.0
        cfg.taphold[2] = TapHoldSlot(tap=4, hold=5)
        client.write_all(cfg)
        return dev, client

    def tried(self, trial):
        cfg = copy.deepcopy(trial.before)
        cfg.hardware.accel_enabled, cfg.hardware.accel_growth, cfg.hardware.sniper_dpi = True, 0.5, 400
        cfg.gestures.threshold, cfg.leds.fade = 90, not cfg.leds.fade
        trial.set(cfg)
        return cfg

    def test_trying_stores_nothing_and_everything_comes_back(self):
        for model, more in ((MODEL_APLUS, False), (MODEL_APLUS, True), (MODEL_ADEPT, False), (MODEL_NANO2, False)):
            with self.subTest(model=model.model_id, more=more):
                dev, client = self.trackball(model, more_settings=more)
                before, stored = client.read_all(), dict(dev._ext_stored)
                trial = tr.Trial(client, SERIAL, self.base)
                self.tried(trial)
                self.assertTrue(client.read_all().hardware.accel_enabled)
                self.assertEqual(dev._ext_stored, stored)
                self.assertTrue(trial.end())
                self.assertEqual(client.read_all(), before)
                self.assertEqual(dev._ext_stored, stored)
                self.assertFalse((self.base / tr.FILE_NAME).exists())

    def test_a_button_that_stores_during_a_trial(self):
        dev, client = self.trackball()
        before = client.read_all()
        trial = tr.Trial(client, SERIAL, self.base)
        self.tried(trial)
        client.commit_eeprom()  # Cycle DPI on the trackball does the same
        self.assertTrue(trial.end())
        client.reload_eeprom()
        self.assertEqual(client.read_all(), before)

    def test_keep_stays(self):
        dev, client = self.trackball()
        trial = tr.Trial(client, SERIAL, self.base)
        trial.keep(self.tried(trial))
        self.assertTrue(trial.end())
        client.reload_eeprom()
        self.assertEqual(client.read_all().hardware.accel_growth, 0.5)

    def test_unsaved_settings_from_before_are_not_stored(self):
        dev, client = self.trackball()
        before = client.read_all()
        unsaved = copy.deepcopy(before)
        unsaved.hardware.accel_limit = 0.9
        client.write_all(unsaved, save=False)
        trial = tr.Trial(client, SERIAL, self.base)
        self.assertEqual(trial.before, before)

    def test_cut_off(self):
        dev, client = self.trackball()
        before = client.read_all()
        self.tried(tr.Trial(client, SERIAL, self.base))
        client.reload_eeprom()  # unplugged: only what is stored is left, and that is as before
        self.assertIsNone(tr.unfinished(client, SERIAL, self.base))
        self.assertFalse((self.base / tr.FILE_NAME).exists())

        self.tried(tr.Trial(client, SERIAL, self.base))
        client.commit_eeprom()
        self.assertIsNone(tr.unfinished(client, "TEST0002", self.base))  # another trackball
        kept = tr.unfinished(client, SERIAL, self.base)
        self.assertEqual(kept, before)
        self.assertTrue(tr.put_back(client, kept))
        tr.forget(SERIAL, self.base)
        self.assertIsNone(tr.unfinished(client, SERIAL, self.base))

    def test_every_tried_setting_is_remembered(self):
        """A button on the trackball stored the first of four speeds; Kloopy ended during the fourth."""
        dev, client = self.trackball()
        before = client.read_all()
        trial = tr.Trial(client, SERIAL, self.base)
        for n, dpi in enumerate((350, 500, 700, 900)):
            cfg = copy.deepcopy(trial.before)
            cfg.hardware.sniper_dpi = dpi
            trial.set(cfg)
            trial.set(cfg)  # the same again takes no second place
            if n == 0:
                client.commit_eeprom()
        self.assertEqual(len(json.loads((self.base / tr.FILE_NAME).read_text())["trackballs"][SERIAL]["tried"]), 4)
        client.reload_eeprom()
        self.assertEqual(client.read_all().hardware.sniper_dpi, 350)
        self.assertEqual(tr.unfinished(client, SERIAL, self.base), before)

    def test_a_trackball_without_serial_number_goes_by_its_model(self):
        dev, client = self.trackball()
        before = client.read_all()
        who = tr.owner("", "aplus")
        self.assertEqual((who, tr.owner(SERIAL, "aplus")), ("model:aplus", SERIAL))
        self.tried(tr.Trial(client, who, self.base))
        client.commit_eeprom()
        self.assertTrue(tr.cut_off(who, self.base))
        self.assertEqual(tr.unfinished(client, who, self.base), before)

    def test_a_failed_end_says_so_and_keeps_the_file(self):
        dev, client = self.trackball()
        trial = tr.Trial(client, SERIAL, self.base)
        self.tried(trial)
        client.commit_eeprom()
        client.write_all = lambda *a, **k: None
        self.assertFalse(trial.end())
        self.assertIn(SERIAL, json.loads((self.base / tr.FILE_NAME).read_text())["trackballs"])

        def gone(*_a):
            raise HidDeviceError("gone")
        client._xfer = gone
        with self.assertRaises(HidDeviceError):
            trial.end()
        self.assertTrue((self.base / tr.FILE_NAME).exists())

    def test_without_a_serial_number_or_with_a_broken_file(self):
        dev, client = self.trackball()
        self.assertTrue(tr.Trial(client, None, self.base).end())
        self.assertFalse((self.base / tr.FILE_NAME).exists())
        for text in ("no json", json.dumps({"schema": tr.SCHEMA, "trackballs": {SERIAL: {"wheels": 5}}})):
            (self.base / tr.FILE_NAME).write_text(text)
            self.assertIsNone(tr.unfinished(client, SERIAL, self.base))

    def test_what_is_locked(self):
        dev, client = self.trackball()
        tel, cfg = client.probe_telemetry(), client.read_all()
        self.assertEqual(set(tr.locked(tel, cfg).values()), {""})
        self.assertEqual(tr.locked(tel, cfg, own_gestures=2)[tr.OWN_GESTURES], tr.FEW_GESTURES)
        cfg.gestures.enabled = False
        self.assertEqual(tr.locked(tel, cfg)[tr.DIRECTIONS], tr.GESTURES_OFF)
        tel = dataclasses.replace(tel, caps3=None)
        self.assertEqual(tr.locked(tel, cfg)[tr.DIRECTIONS], tr.NEWER)
        self.assertEqual(tr.locked(tel, cfg)[tr.SCROLL], "")
        self.assertEqual(set(tr.locked(None, None)), set(tr.EXERCISES))

    def test_live_modes_end_and_the_layer_comes_back(self):
        dev, client = self.trackball()
        client.request_events(10)
        client.set_runtime(RT_TARGET_DRAG_SCROLL, RT_ACTION_ON)
        client.set_runtime(RT_TARGET_SNIPER, RT_ACTION_ON)
        self.assertTrue(client.set_learning(AUTO_PRACTICE))
        client.go_to_layer(2)
        client.set_runtime(RT_TARGET_DRAG_SCROLL, RT_ACTION_ON)
        tr.live_off(client, 1)
        tel = client.probe_telemetry()
        self.assertEqual((tel.active_layer, tel.drag_scroll_active, tel.sniper_active), (1, False, False))


if __name__ == "__main__":
    unittest.main()
