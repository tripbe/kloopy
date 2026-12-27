"""The gesture guide with two trackballs plugged in (mock devices): no hardware, offscreen."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from kloopy import hud  # noqa: E402
from kloopy import custom_channel as cc  # noqa: E402
from kloopy.custom_channel import GESTURE_NONE  # noqa: E402
from kloopy.devices import MODEL_NANO2, MODELS_BY_ID  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402
KC_A, KC_B = 0x04, 0x05  # the keys A and B
N = MODEL_NANO2.short_name

from tests.test_hud import FakeCursor, app, setUpModule as _hud_setup, spin, spin_until  # noqa: E402,F401


def setUpModule():
    _hud_setup()
    from tests import test_hud
    unittest.addModuleCleanup(test_hud.tearDownModule)  # its patches are started again by the next module
    p = mock.patch.object(hud, "load_macro_names", lambda model_id: {})
    p.start()
    unittest.addModuleCleanup(p.stop)


class TwoTrackballsTests(unittest.TestCase):
    def setUp(self):
        # gestures per layer: their labels come from each trackball's own button map
        self.devs = {k: MockPloopyDevice(model=MODEL_NANO2, layer_gestures=True) for k in ("a", "b")}
        self.ring = hud.GestureRing("window", 300)

        def open_devices(known):
            out = []
            for key, dev in self.devs.items():
                if key in known:
                    continue
                link = hud.DeviceLink(dev, key)
                if link.start():
                    out.append(link)
            return out

        self.ctl = hud.HudController(self.ring, FakeCursor(), hud.HudSettings(delay_ms=0),
                                     open_devices=open_devices, present_keys=lambda: set(self.devs))
        self.ctl.scan()
        self.a, self.b = self.ctl.links["a"], self.ctl.links["b"]

    def tearDown(self):
        self.ctl.stop()
        self.ring.deleteLater()

    def deliver(self, link):
        for ev in link.poll():
            self.ctl.handle(link, ev)

    def test_b_starts_while_a_is_open(self):
        self.devs["a"].simulate_gesture([(10, 0, GESTURE_NONE)])
        self.devs["a"]._events.pop()  # A's END held back
        self.deliver(self.a)
        self.assertIs(self.ctl._active, self.a)
        self.devs["b"].simulate_gesture([(0, 70, 2)])
        self.devs["b"]._events.pop()
        self.deliver(self.b)
        self.assertIs(self.ctl._active, self.b)
        self.assertEqual((self.ring.vector, self.ring.hot), ((0, 70), 2))
        self.devs["a"]._emit(cc.EVT_GESTURE_END, bytes([0, 1]))  # A's end: ignored
        self.deliver(self.a)
        self.assertIs(self.ctl._active, self.b)
        self.assertEqual(self.ring.fired, GESTURE_NONE)

    def test_held_by_a_then_b_waiting_opens(self):
        self.devs["a"].simulate_auto_gestures(cc.AUTO_ON)
        self.deliver(self.a)
        self.assertIs(self.ctl._held, self.a)
        self.devs["b"].simulate_auto_gestures(cc.AUTO_ON)  # B's mode on while A holds it
        self.deliver(self.b)
        self.devs["b"].simulate_gesture([(80, 0, 0)], fired=0)  # B's gesture: no ring change
        self.deliver(self.b)
        self.assertIs(self.ctl._held, self.a)
        self.assertEqual(self.ring.fired, GESTURE_NONE)
        self.devs["b"].simulate_auto_gestures(cc.AUTO_ON)  # repeats after a lease: still nothing
        self.deliver(self.b)
        self.devs["a"].simulate_auto_gestures(cc.AUTO_OFF)  # A ends: B's turn
        self.deliver(self.a)
        self.assertIs(self.ctl._held, self.b)
        self.assertTrue(self.ring.isVisible())

    def test_unplugging_the_holder(self):
        self.devs["a"].simulate_auto_gestures(cc.AUTO_ON)
        self.deliver(self.a)
        self.ctl._drop("a", Exception("unplugged"))
        self.assertIsNone(self.ctl._held)
        self.assertTrue(spin_until(lambda: not self.ring.isVisible(), hud.FADE_MS + 2000))
        self.assertIn("b", self.ctl.links)

    def test_unplugging_the_holder_hands_over(self):
        self.devs["a"].simulate_auto_gestures(cc.AUTO_ON)
        self.deliver(self.a)
        self.devs["b"].simulate_auto_gestures(cc.AUTO_LEARN)
        self.deliver(self.b)
        self.ctl._drop("a", Exception("unplugged"))
        self.assertIs(self.ctl._held, self.b)
        self.assertEqual(self.ring.hint, hud.LEARN_HINTS[cc.AUTO_LEARN])

    def test_same_model_labels_and_layers_from_the_right_one(self):
        col = self.a.device.model.gesture_cells_col  # the mock's model with gesture cells
        self.devs["a"].set_keycode(0, col, KC_A)
        self.devs["b"].set_keycode(0, col, KC_B)
        self.devs["b"].active_layer = 2
        for link in (self.a, self.b):
            link.refresh_labels()
        self.devs["a"].simulate_gesture([(80, 0, 0)])
        self.devs["a"]._events.pop()
        self.deliver(self.a)
        self.assertEqual(self.ring.labels[0][0], "A")
        self.assertEqual(self.ring.shown_layer, 0)
        self.devs["b"].simulate_gesture([(80, 0, 0)])
        self.devs["b"]._events.pop()
        self.deliver(self.b)
        self.assertEqual(self.ring.labels[0][0], "B")
        self.assertEqual(self.ring.shown_layer, 2)
        self.assertEqual(self.b.active_layer, 2)
        self.assertEqual(self.a.active_layer, 0)

    def test_labels_tell_them_apart(self):
        self.assertEqual(hud.link_label(self.ctl.links, self.a), N + " (1)")
        self.assertEqual(hud.link_label(self.ctl.links, self.b), N + " (2)")
        self.ctl.links["b"] = None  # its firmware has no events: not counted
        self.assertEqual(hud.link_label(self.ctl.links, self.a), N)

    def test_tray_says_which_trackball(self):
        with tempfile.TemporaryDirectory() as tmp:
            tray = hud.HudTray(self.ctl, Path(tmp) / "hud.json", app)
            self.addCleanup(tray.icon.hide)
            self.ctl.layer_changed.emit(self.b)  # B used last
            self.assertEqual(tray.act_learn.text(), f"Learn gestures ({N} (2))")
            self.assertEqual(tray._layers_menu.title(), f"Go to layer ({N} (2))")
            self.assertIn(f"{N} (2): L0", tray.tooltip(self.ctl.settings))
            self.ctl._drop("a", Exception("unplugged"))
            tray.sync(self.ctl.settings)
            self.assertEqual(tray.act_learn.text(), "Learn gestures")  # only one left


if __name__ == "__main__":
    unittest.main()
