"""The ring held open while the firmware's gestures without a held button are on
(EVT_GESTURE_AUTO), with the mock trackball: no hardware, offscreen."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from kloopy import hud  # noqa: E402
from kloopy import custom_channel as cc  # noqa: E402
from kloopy.custom_channel import GESTURE_NONE  # noqa: E402
from kloopy.devices import MODEL_NANO2  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402

from tests.test_hud import FakeCursor, app, setUpModule as _hud_setup, spin, spin_until  # noqa: E402,F401


def setUpModule():
    _hud_setup()
    p = mock.patch.object(hud, "load_macro_names", lambda model_id: {})
    p.start()
    unittest.addModuleCleanup(p.stop)


class HeldRingTests(unittest.TestCase):
    def setUp(self):
        self.dev = MockPloopyDevice(model=MODEL_NANO2)
        self.ring = hud.GestureRing("window", 300)
        self.cursor = FakeCursor()

        def open_devices(known):
            if "mock" in known:
                return []
            link = hud.DeviceLink(self.dev, "mock")
            return [link] if link.start() else []

        # a long delay: the held ring must not wait for it
        self.ctl = hud.HudController(self.ring, self.cursor, hud.HudSettings(delay_ms=5000),
                                     open_devices=open_devices, present_keys=lambda: {"mock"})
        self.ctl.scan()
        self.link = self.ctl.links["mock"]

    def tearDown(self):
        self.ctl.stop()
        self.ring.deleteLater()

    def deliver(self):
        for ev in self.link.poll():
            self.ctl.handle(self.link, ev)

    def auto(self, mode):
        self.dev.simulate_auto_gestures(mode)
        self.deliver()

    def gesture(self, moves, fired=GESTURE_NONE, sent=True, end=True):
        self.dev.simulate_gesture(moves, fired=fired, sent=sent)
        if not end:
            self.dev._events.pop()
        self.deliver()

    def test_on_shows_at_once_and_stays(self):
        self.auto(cc.AUTO_ON)
        self.assertTrue(self.ring.isVisible())
        self.assertEqual(self.cursor.requests, 1)
        self.assertEqual(self.ring.opacity, 1.0)
        spin(hud.FLASH_MS + hud.FADE_MS + 200)
        self.assertTrue(self.ring.isVisible())

    def test_once_shows_too(self):
        self.auto(cc.AUTO_ONCE)
        self.assertTrue(self.ring.isVisible())

    def test_repeats_change_nothing(self):
        self.auto(cc.AUTO_ON)
        pos = self.ring.pos()
        with mock.patch.object(self.ring, "show_at") as show, \
             mock.patch.object(self.ring, "set_labels") as labels, \
             mock.patch.object(self.ring, "update") as upd:
            for _ in range(3):
                self.auto(cc.AUTO_ON)  # after every lease request
            show.assert_not_called()
            labels.assert_not_called()
            upd.assert_not_called()
        self.assertEqual(self.ring.pos(), pos)
        self.assertEqual(self.cursor.requests, 1)

    def test_gestures_update_the_open_ring(self):
        self.auto(cc.AUTO_ON)
        with mock.patch.object(self.ring, "show_at") as show, \
             mock.patch.object(self.ring, "fade_out") as fade:
            self.gesture([(10, 0, GESTURE_NONE), (80, 5, 0)], fired=0, end=False)
            self.assertEqual(self.ring.hot, 0)
            self.assertEqual(self.ring.vector, (80, 5))
            self.dev._emit(cc.EVT_GESTURE_END, bytes([0, 1]))
            self.deliver()
            self.assertEqual(self.ring.fired, 0)  # flashes
            self.assertTrue(spin_until(lambda: self.ring.fired == GESTURE_NONE, hud.FLASH_MS + 2000))
            self.assertEqual(self.ring.vector, (0, 0))  # back to rest
            self.gesture([(5, 5, GESTURE_NONE)])  # no direction: straight back to rest
            self.assertEqual((self.ring.vector, self.ring.hot), ((0, 0), GESTURE_NONE))
            show.assert_not_called()
            fade.assert_not_called()
        self.assertTrue(self.ring.isVisible())
        self.assertEqual(self.cursor.requests, 1)

    def test_layer_change_while_on(self):
        self.auto(cc.AUTO_ON)
        self.dev.active_layer = 2
        with mock.patch.object(self.ring, "show_at") as show:
            self.auto(cc.AUTO_ON)
            show.assert_not_called()
        self.assertEqual(self.ring.shown_layer, 2)
        self.assertEqual(self.link.active_layer, 2)

    def test_off_fades(self):
        self.auto(cc.AUTO_ON)
        self.auto(cc.AUTO_OFF)
        self.assertTrue(spin_until(lambda: not self.ring.isVisible(), hud.FADE_MS + 2000))
        self.assertIsNone(self.ctl._held)

    def test_once_lets_the_flash_finish(self):
        self.auto(cc.AUTO_ONCE)
        self.dev.simulate_gesture([(80, 0, 0)], fired=0)
        self.dev.simulate_auto_gestures(cc.AUTO_OFF)
        self.deliver()
        self.assertEqual(self.ring.fired, 0)
        self.assertTrue(self.ring.isVisible())
        self.assertEqual(self.ring.opacity, 1.0)  # not fading yet
        self.assertTrue(spin_until(lambda: not self.ring.isVisible(), hud.FLASH_MS + hud.FADE_MS + 3000))

    def test_faint_when_idle_back_on_movement(self):
        with mock.patch.object(hud, "HELD_IDLE_MS", 100):
            ctl_idle = self.ctl._idle
            ctl_idle.setInterval(100)
            self.auto(cc.AUTO_ON)
            self.assertTrue(spin_until(lambda: self.ring.opacity <= hud.HELD_FAINT + 0.01, 100 + hud.FADE_MS + 2000))
            self.assertTrue(self.ring.isVisible())
            self.gesture([(10, 0, GESTURE_NONE)], end=False)
            self.assertEqual(self.ring.opacity, 1.0)  # at once

    def test_unplugged_closes(self):
        self.auto(cc.AUTO_ON)
        self.ctl._drop("mock", Exception("unplugged"))
        self.assertTrue(spin_until(lambda: not self.ring.isVisible(), hud.FADE_MS + 2000))
        self.assertIsNone(self.ctl._held)

    def test_lease_lost_closes(self):
        self.auto(cc.AUTO_ON)
        self.ctl._on_reader_lost("mock", "lease lost")
        self.assertTrue(spin_until(lambda: not self.ring.isVisible(), hud.FADE_MS + 2000))

    def test_paused_closes(self):
        self.auto(cc.AUTO_ON)
        self.ctl.apply_settings(hud.HudSettings(enabled=False))
        self.assertTrue(spin_until(lambda: not self.ring.isVisible(), hud.FADE_MS + 2000))
        self.assertIsNone(self.ctl._held)

    def test_replugged_opens_again(self):
        self.auto(cc.AUTO_ON)
        self.ctl._drop("mock", Exception("unplugged"))
        self.ctl.links["mock"] = self.link  # back
        self.auto(cc.AUTO_ON)  # same content as before, but a new start
        self.assertIs(self.ctl._held, self.link)

    def test_held_button_gestures_keep_the_delay(self):
        # mode off: a gesture with a held button waits for delay_ms as before
        self.auto(cc.AUTO_OFF)
        self.gesture([(80, 0, 0)], end=False)
        self.assertFalse(self.ring.isVisible())
        self.assertFalse(self.ctl._delay_done)

    def test_firmware_without_the_event_unchanged(self):
        self.gesture([(80, 0, 0)], end=False)
        self.assertIsNone(self.ctl._held)
        self.assertFalse(self.ring.isVisible())  # waits for the delay as before


if __name__ == "__main__":
    unittest.main()
