"""What Kloopy's training window needs from the guide: the ring inside a window, the
direction asked for, and a guide that keeps quiet meanwhile ("pause")."""
from __future__ import annotations

import os
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PyQt6.QtWidgets import QVBoxLayout, QWidget  # noqa: E402

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import hud  # noqa: E402
from kloopy import hud_link  # noqa: E402
from kloopy import custom_channel as cc  # noqa: E402
from kloopy.custom_channel import GESTURE_NONE  # noqa: E402
from kloopy.devices import MODEL_NANO2  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402

from tests.tests_support import own_name  # noqa: E402
from tests.test_hud import FakeCursor, app, setUpModule as _hud_setup, spin, spin_until  # noqa: E402,F401


def setUpModule():
    _hud_setup()
    from tests import test_hud
    unittest.addModuleCleanup(test_hud.tearDownModule)
    p = mock.patch.object(hud_link, "load_macro_names", lambda model_id, serial="": {})
    p.start()
    unittest.addModuleCleanup(p.stop)


class EmbeddedRingTests(unittest.TestCase):
    def setUp(self):
        self.win = QWidget()
        self.win.resize(500, 300)
        lay = QVBoxLayout(self.win)
        self.ring = hud.GestureRing("embedded", 200, parent=self.win)
        lay.addWidget(self.ring)
        self.ring.apply_look(hud.HudSettings(style="pie", theme="light"))
        self.ring.set_labels([(f"A{i}", "") for i in range(8)], False)
        self.win.show()
        app.processEvents()
        self.addCleanup(self.win.deleteLater)

    def test_a_child_widget_that_follows_its_layout(self):
        self.assertFalse(self.ring.isWindow())
        self.assertIs(self.ring.parent(), self.win)
        self.assertEqual(self.ring.opacity, 1.0)
        self.assertEqual(self.ring.ring_size, min(self.ring.width(), self.ring.height()))
        self.win.resize(700, 600)
        app.processEvents()
        self.assertEqual(self.ring.ring_size, min(self.ring.width(), self.ring.height()))
        self.ring.set_ring_size(999)  # apply_look's size doesn't fight the layout
        self.assertEqual(self.ring.ring_size, min(self.ring.width(), self.ring.height()))

    def test_never_fades_hides_or_moves(self):
        pos = self.ring.pos()
        self.ring.begin(40)
        self.ring.move_to(60, 0, 0)
        self.ring.flash(0)
        self.ring.fade_out()
        self.ring.dim(0.2)
        self.ring.show_at(None)
        self.ring.clear_message()
        spin(hud.FADE_MS + 100)
        self.assertTrue(self.ring.isVisible())
        self.assertEqual(self.ring.opacity, 1.0)
        self.assertEqual(self.ring.pos(), pos)

    def test_target_kept_and_drawn(self):
        self.ring.set_target(2)
        self.ring.begin(40)
        self.ring.rest()
        self.assertEqual(self.ring.target, 2)
        with_target = self.ring.grab().toImage()
        self.ring.set_target(GESTURE_NONE)
        without = self.ring.grab().toImage()
        self.assertNotEqual(with_target, without)
        # the ball pointing at the same direction: both drawn, the mark on top of the highlight
        self.ring.set_target(2)
        self.ring.move_to(0, 60, 2)
        both = self.ring.grab().toImage()
        self.ring.set_target(GESTURE_NONE)
        only_hot = self.ring.grab().toImage()
        self.assertNotEqual(both, only_hot)
        self.ring.four_way = True
        self.ring.set_target(4)
        self.ring.grab()  # four-way: a quarter


class GuidePauseTests(unittest.TestCase):
    def setUp(self):
        self.dev = MockPloopyDevice(model=MODEL_NANO2, layer_gestures=True)
        self.ring = hud.GestureRing("window", 300)

        def open_devices(known):
            if "mock" in known:
                return []
            link = hud.DeviceLink(self.dev, "mock")
            return [link] if link.start() else []

        self.ctl = hud.HudController(self.ring, FakeCursor(),
                                     hud.HudSettings(delay_ms=0, action_message=True, layer_message="all"),
                                     open_devices=open_devices, present_keys=lambda: {"mock"})
        self.ctl.scan()
        self.link = self.ctl.links["mock"]

    def tearDown(self):
        self.ctl.stop()
        self.ring.deleteLater()

    def deliver(self):
        for ev in self.link.poll():
            self.ctl.handle(self.link, ev)

    def test_pause_hides_and_ignores_gestures(self):
        self.dev.simulate_gesture([(80, 0, 0)], fired=0)
        self.dev._events.pop()
        self.deliver()
        self.assertTrue(spin_until(self.ring.isVisible))
        self.ctl.pause()
        self.assertFalse(self.ring.isVisible())
        self.dev.simulate_gesture([(80, 0, 0)], fired=0)
        self.deliver()
        spin(30)
        self.assertFalse(self.ring.isVisible())
        self.assertEqual(self.ring.message, "")

    def test_layer_follows_but_no_message(self):
        changed = []
        self.ctl.layer_changed.connect(lambda l: changed.append(l.active_layer))
        self.ctl.pause()
        self.dev.simulate_layer(2, by_wheel=True)
        self.deliver()
        self.assertEqual(changed, [2])  # the tray still follows
        self.assertFalse(self.ring.isVisible())

    def test_practice_started_meanwhile_opens_no_ring_later(self):
        self.ctl.pause(0.2)
        self.dev.simulate_auto_gestures(cc.AUTO_PRACTICE)  # the training's practice mode
        self.deliver()
        self.assertFalse(self.ring.isVisible())
        self.assertTrue(spin_until(lambda: not self.ctl.paused, 2000))
        spin(250)
        self.dev.simulate_auto_gestures(cc.AUTO_PRACTICE)  # the repeat after a lease
        self.deliver()
        self.assertFalse(self.ring.isVisible())
        self.assertIsNone(self.ctl._held)
        self.dev.simulate_auto_gestures(cc.AUTO_OFF)  # then a new start is the guide's again
        self.deliver()
        self.dev.simulate_auto_gestures(cc.AUTO_ON)
        self.deliver()
        self.assertTrue(self.ring.isVisible())

    def test_renewed_and_over_by_itself(self):
        self.ctl.pause(60)
        self.ctl._pause_until -= 50  # as if 50 s had passed
        self.ctl.pause(60)  # renewed
        self.assertGreater(self.ctl._pause_until - time.monotonic(), 30)
        self.assertGreater(self.ctl._unpause.remainingTime(), 30_000)
        self.ctl.pause(0.1)
        self.assertTrue(spin_until(lambda: not self.ctl.paused, 2000))
        self.assertTrue(spin_until(lambda: not self.link.keep_lease))
        self.dev.simulate_gesture([(80, 0, 0)], fired=0)
        self.dev._events.pop()
        self.deliver()
        self.assertTrue(spin_until(self.ring.isVisible))

    def test_lease_kept_while_paused(self):
        self.ctl.pause()
        self.assertTrue(self.link.keep_lease)
        with mock.patch.object(self.link.client, "request_events") as req:
            self.ctl.stop()  # pausing the guide or quitting it meanwhile
        self.assertNotIn(mock.call(0), req.call_args_list)  # the training's lease goes on

    def test_lease_released_normally(self):
        with mock.patch.object(self.link.client, "request_events") as req:
            self.ctl.stop()
        self.assertIn(mock.call(0), req.call_args_list)

    def test_no_learn_mode_change(self):
        with mock.patch.object(self.link.client, "set_learning") as learn:
            self.ctl.pause()
            self.dev.simulate_auto_gestures(cc.AUTO_PRACTICE)
            self.deliver()
            self.dev.simulate_auto_gestures(cc.AUTO_OFF)
            self.deliver()
        learn.assert_not_called()


class PauseMessageTests(unittest.TestCase):
    def setUp(self):
        self.name = own_name("kp")
        p = mock.patch.object(hud, "instance_name", return_value=self.name)
        p.start()
        self.addCleanup(p.stop)

    def test_no_guide(self):
        t = time.monotonic()
        self.assertFalse(hud.pause_guide())
        self.assertLess(time.monotonic() - t, 1.0)

    def test_listener_gets_pause(self):
        server = hud._single_instance(app)
        self.addCleanup(server.close)
        got = []
        server.listener.pauseRequested.connect(lambda: got.append("pause"))
        server.listener.quitRequested.connect(lambda: got.append("quit"))
        # sent from beside the listener, as Kloopy and the guide are two programs: a Windows pipe finishes
        # sending only while somebody reads
        sent = []
        sender = threading.Thread(target=lambda: sent.append(hud.pause_guide()), daemon=True)
        sender.start()
        self.assertTrue(spin_until(lambda: got and sent, 5000))
        sender.join(1)
        self.assertEqual(sent, [True])
        self.assertEqual(got, ["pause"])

    def test_raises_nothing(self):
        with mock.patch.object(hud, "guide_name_taken", side_effect=OSError("gone")):
            self.assertFalse(hud.pause_guide())


if __name__ == "__main__":
    unittest.main()
