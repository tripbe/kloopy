"""Gesture guide fixes for 0.9 (review findings 1.4-1.8, 5.8): each test fails without its fix."""
from __future__ import annotations

import json
import logging
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from kloopy import hud, hud_settings  # noqa: E402

from tests.test_hud import FakeCursor, app, setUpModule as _hud_setup, spin, spin_until  # noqa: E402,F401


def setUpModule():
    _hud_setup()
    from tests import test_hud
    unittest.addModuleCleanup(test_hud.tearDownModule)


class DamagedSettingsTests(unittest.TestCase):
    """1.8: a damaged hud.json means the guide is off, and a copy is kept before it is overwritten."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "hud.json"

    def test_missing_file_is_as_before(self):
        self.assertTrue(hud_settings.load_settings(self.path).enabled)

    def test_damaged_means_off(self):
        for text in ("{not json", "[1, 2]", "\\xff\\xfe", ""):
            self.path.write_text(text, encoding="utf-8")
            self.assertFalse(hud_settings.load_settings(self.path).enabled, repr(text))

    def test_a_copy_is_kept_before_the_next_save(self):
        self.path.write_text('{"enabled": true, "size": 400', encoding="utf-8")
        hud_settings.save_settings(hud.HudSettings(size=300), self.path)
        copy = self.path.with_name("hud.json.damaged")
        self.assertEqual(copy.read_text(encoding="utf-8"), '{"enabled": true, "size": 400')
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8"))["size"], 300)

    def test_a_good_file_keeps_unknown_keys_and_no_copy(self):
        self.path.write_text('{"enabled": false, "from_a_later_version": 7}', encoding="utf-8")
        hud_settings.save_settings(hud.HudSettings(enabled=False), self.path)
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8"))["from_a_later_version"], 7)
        self.assertFalse(self.path.with_name("hud.json.damaged").exists())


class AppLayerTimingTests(unittest.TestCase):
    """1.7: after the training's pause the program's layer is applied; a trackball that connects
    gets it, the others keep a layer chosen by hand."""

    def setUp(self):
        from kloopy import hud_link
        from kloopy.devices import MODEL_NANO2
        from kloopy.hid_device import MockPloopyDevice
        from kloopy.hud_apps import AppRules
        p = mock.patch.object(hud_link, "load_macro_names", lambda model_id, serial="": {})
        p.start()
        self.addCleanup(p.stop)
        self.devs = {k: MockPloopyDevice(model=MODEL_NANO2, layer_gestures=True) for k in ("a", "b")}
        self.present = {"a", "b"}
        self.ring = hud.GestureRing("window", 300)
        self.addCleanup(self.ring.deleteLater)

        def open_devices(known):
            out = []
            for key in sorted(self.present):
                if key not in known:
                    link = hud.DeviceLink(self.devs[key], key)
                    if link.start():
                        out.append(link)
            return out

        self.ctl = hud.HudController(self.ring, FakeCursor(), hud.HudSettings(delay_ms=0),
                                     open_devices=open_devices, present_keys=lambda: set(self.present))
        self.ctl.app_rules = AppRules(apps={"vlc": 3}, otherwise=0, delay_ms=0)
        self.addCleanup(self.ctl.stop)
        self.ctl.scan()

    def test_after_the_trainings_pause(self):
        self.ctl.pause(10)
        self.ctl.app_in_front(("vlc",))
        self.assertEqual(self.devs["a"].active_layer, 0)  # paused: nothing switches
        self.ctl._pause_until = 0.0
        self.ctl._pause_over()
        self.assertEqual([d.active_layer for d in self.devs.values()], [3, 3])

    def test_a_trackball_that_connects_gets_it_the_others_keep_theirs(self):
        from kloopy.devices import MODEL_NANO2
        from kloopy.hid_device import MockPloopyDevice
        self.present = {"a"}
        self.ctl.links.pop("b").stop()
        self.ctl.app_in_front(("vlc",))
        self.assertEqual(self.devs["a"].active_layer, 3)
        self.devs["a"].active_layer = self.ctl.links["a"].active_layer = 1  # chosen by hand
        self.devs["b"] = MockPloopyDevice(model=MODEL_NANO2, layer_gestures=True)
        self.present = {"a", "b"}
        self.ctl.scan()  # b plugged in
        self.assertEqual(self.devs["b"].active_layer, 3)
        self.assertEqual(self.devs["a"].active_layer, 1)


if __name__ == "__main__":
    unittest.main()
