"""Long flicks (an outer band) and ball modes (a message and a tray mark) in the guide,
with the simulated trackball: no hardware, offscreen."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import hud  # noqa: E402
from kloopy import hud_link  # noqa: E402
from kloopy import custom_channel as cc  # noqa: E402
from kloopy.custom_channel import GESTURE_NONE, LongFlicks  # noqa: E402
from kloopy.devices import MODEL_NANO2  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402

from tests.test_hud import FakeCursor, app, setUpModule as _hud_setup, spin, spin_until  # noqa: E402,F401

KC_A, KC_B, KC_C = 0x04, 0x05, 0x06


def setUpModule():
    _hud_setup()
    from tests import test_hud
    unittest.addModuleCleanup(test_hud.tearDownModule)
    p = mock.patch.object(hud_link, "load_macro_names", lambda model_id, serial="": {})
    p.start()
    unittest.addModuleCleanup(p.stop)


class _Base:
    LIMIT = 100

    def make(self, **kw):
        self.dev = MockPloopyDevice(model=MODEL_NANO2, layer_gestures=True, more_settings=True, **kw)
        self.ring = hud.GestureRing("window", 360)

        def open_devices(known):
            if "mock" in known:
                return []
            link = hud.DeviceLink(self.dev, "mock")
            return [link] if link.start() else []

        self.ctl = hud.HudController(self.ring, FakeCursor(), hud.HudSettings(delay_ms=0, action_message=True),
                                     open_devices=open_devices, present_keys=lambda: {"mock"})
        self.ctl.scan()
        self.link = self.ctl.links["mock"]
        self.addCleanup(self.ctl.stop)
        self.addCleanup(self.ring.deleteLater)

    def set_long(self, keys_by_layer):
        m = LongFlicks(on=True, limit=self.LIMIT)
        for layer, row in keys_by_layer.items():
            m.keys[layer] = row
        cc.CustomChannelClient(self.dev.xfer).write_long(m)
        self.link.refresh_labels()

    def deliver(self):
        for ev in self.link.poll():
            self.ctl.handle(self.link, ev)

    def gesture(self, moves, fired=GESTURE_NONE, end=True):
        self.dev.simulate_gesture(moves, fired=fired)
        if not end:
            self.dev._events.pop()
        self.deliver()


class LongFlickTests(_Base, unittest.TestCase):
    def setUp(self):
        self.make()

    def test_band_only_for_directions_with_a_long_action(self):
        self.set_long({0: [KC_C, 0, 0, 0, 0, 0, 0, 0]})  # East has a long action
        self.gesture([(30, 0, 0)], end=False)
        self.assertEqual(self.ring.long_labels[0][0], "C")
        self.assertEqual([n for n, _k in self.ring.long_labels[1:]], [""] * 7)
        spin(30)
        self.ring.grab()  # the band paints

    def test_a_new_long_action_shows_in_the_first_gesture(self):
        """Saved in Kloopy a moment ago: the reader thread reads it again once the gesture has started."""
        m = LongFlicks(on=True, limit=self.LIMIT)
        m.keys[0][0] = KC_C
        cc.CustomChannelClient(self.dev.xfer).write_long(m)  # the guide still has the old ones
        self.gesture([(30, 0, 0)], end=False)
        self.assertEqual(self.ring.long_labels, [])
        self.link.refresh_labels()
        self.ctl._on_reader_labels(self.link.key)
        self.assertEqual(self.ring.long_labels[0][0], "C")

    def test_highlight_moves_out_and_the_long_one_flashes(self):
        self.set_long({0: [KC_C, 0, 0, 0, 0, 0, 0, 0]})
        self.gesture([(30, 0, 0)], end=False)
        self.assertTrue(spin_until(self.ring.isVisible))
        self.assertFalse(self.ring.hot_long)
        self.dev._emit(cc.EVT_GESTURE_MOVE, bytes([0, 150, 0, 0, 0, 1]))  # past the limit: the firmware says long
        self.deliver()
        self.assertTrue(self.ring.hot_long)
        self.dev._emit(cc.EVT_GESTURE_END, bytes([0, 1, 1]))
        self.deliver()
        self.assertEqual(self.ring.fired, 0)
        self.assertTrue(self.ring.fired_long)

    def test_mock_says_long_past_the_limit(self):
        self.set_long({0: [KC_C, 0, 0, 0, 0, 0, 0, 0]})
        self.gesture([(30, 0, 0), (150, 0, 0)], fired=0, end=False)
        self.assertTrue(self.ring.hot_long)

    def test_older_firmware_no_band(self):
        self.dev.modes = False
        self.link.refresh_labels()
        self.gesture([(150, 0, 0)], end=False)
        self.assertEqual(self.ring.long_labels, [])
        self.assertFalse(self.ring.hot_long)

    def test_lookup_like_the_firmware(self):
        cells = self.dev.model.gesture_cells_col
        self.set_long({0: [KC_C, KC_C, 0, 0, 0, 0, 0, 0]})
        self.dev.set_keycode(2, cells, KC_A)  # layer 2 has its own short East: hides the long one
        # layer 2's North-East-ish (direction 1) is transparent: layer 0's long one comes through
        self.link.refresh_labels()
        self.assertEqual(self.link.long_code(2, 0), 0)
        self.assertEqual(self.link.long_code(2, 1), KC_C)
        self.set_long({0: [KC_C, KC_C, 0, 0, 0, 0, 0, 0], 2: [KC_B, 0, 0, 0, 0, 0, 0, 0]})
        self.assertEqual(self.link.long_code(2, 0), KC_B)  # its own long one

    def test_quick_long_flick_message_names_the_long_action(self):
        self.ctl.settings.delay_ms = 5000
        self.set_long({0: [KC_C, 0, 0, 0, 0, 0, 0, 0]})
        self.gesture([(30, 0, 0), (150, 0, 0)], fired=0)
        self.assertIn("C", self.ring.message)

    def test_held_ring_has_the_band_too(self):
        self.set_long({0: [KC_C, 0, 0, 0, 0, 0, 0, 0]})
        self.dev.simulate_auto_gestures(cc.AUTO_LEARN)
        self.deliver()
        self.assertIs(self.ctl._held, self.link)
        self.assertEqual(self.ring.long_labels[0][0], "C")


class BallModeTests(_Base, unittest.TestCase):
    def setUp(self):
        self.make()

    def test_message_when_it_goes_on(self):
        self.dev.simulate_ball_mode(cc.BALL_DRAG_SCROLL, idle_s=10)
        self.deliver()
        self.assertEqual(self.link.ball_mode, cc.BALL_DRAG_SCROLL)
        self.assertIn("Drag Scroll on", self.ring.message)
        self.assertIn("10 s", self.ring.message)

    def test_repeats_and_off_show_nothing_new(self):
        self.dev.simulate_ball_mode(cc.BALL_ZOOM, idle_s=0)
        self.deliver()
        self.assertNotIn("at rest", self.ring.message)  # 0 = never ends by itself
        self.ring.clear_message()
        self.dev._emit(cc.EVT_BALL_MODE, bytes([cc.BALL_ZOOM, 0]))  # after a lease: the same
        self.deliver()
        self.assertEqual(self.ring.message, "")
        self.dev.simulate_ball_mode(cc.BALL_POINTER)
        self.deliver()
        self.assertEqual(self.ring.message, "")
        self.assertEqual(self.link.ball_mode, 0)

    def test_not_over_a_ring_or_while_paused(self):
        self.gesture([(30, 0, 0)], end=False)
        self.dev.simulate_ball_mode(cc.BALL_DRAG_SCROLL)
        self.deliver()
        self.assertEqual(self.ring.message, "")
        self.dev.simulate_ball_mode(cc.BALL_POINTER)
        self.deliver()
        self.ctl.pause()
        self.dev.simulate_ball_mode(cc.BALL_DRAG_SCROLL)
        self.deliver()
        self.assertEqual(self.ring.message, "")
        self.assertEqual(self.link.ball_mode, cc.BALL_DRAG_SCROLL)  # still noted for the tray

    def test_tray_mark_and_tooltip(self):
        with tempfile.TemporaryDirectory() as tmp:
            tray = hud.HudTray(self.ctl, Path(tmp) / "hud.json", app)
            self.addCleanup(tray.icon.hide)
            self.ctl.layer_changed.emit(self.link)  # the icon shows its layer
            plain = tray.icon.icon().pixmap(64, 64).toImage()
            self.dev.simulate_ball_mode(cc.BALL_DRAG_SCROLL)
            self.deliver()
            marked = tray.icon.icon().pixmap(64, 64).toImage()
            self.assertNotEqual(plain, marked)
            self.assertIn("Drag Scroll on", tray.tooltip(self.ctl.settings))
            self.dev.simulate_ball_mode(cc.BALL_POINTER)
            self.deliver()
            self.assertEqual(tray.icon.icon().pixmap(64, 64).toImage(), plain)


if __name__ == "__main__":
    unittest.main()
