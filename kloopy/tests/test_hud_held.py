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

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import hud  # noqa: E402
from kloopy import hud_link  # noqa: E402
from kloopy import custom_channel as cc  # noqa: E402
from kloopy.custom_channel import GESTURE_NONE  # noqa: E402
from kloopy.devices import MODEL_NANO2  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402
from PyQt6.QtGui import QColor  # noqa: E402

from tests.test_hud import FakeCursor, app, setUpModule as _hud_setup, spin, spin_until  # noqa: E402,F401


def setUpModule():
    _hud_setup()
    from tests import test_hud
    unittest.addModuleCleanup(test_hud.tearDownModule)  # its patches are started again by the next module
    p = mock.patch.object(hud_link, "load_macro_names", lambda model_id, serial="": {})
    p.start()
    unittest.addModuleCleanup(p.stop)


class _HeldBase:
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

class HeldRingTests(_HeldBase, unittest.TestCase):
    def test_on_shows_at_once_and_stays(self):
        self.auto(cc.AUTO_ON)
        self.assertTrue(self.ring.isVisible())
        self.assertEqual(self.cursor.requests, 1)
        self.assertEqual(self.ring.opacity, 1.0)
        spin(hud.FLASH_MS + hud.FADE_MS + 200)
        self.assertTrue(self.ring.isVisible())

    def test_first_circle_uses_the_events_threshold(self):
        self.ring.threshold = 40
        self.dev._emit(cc.EVT_GESTURE_AUTO, bytes([cc.AUTO_ON, 0, 0x03, 0, 0, 90]))
        self.deliver()
        self.assertEqual(self.ring.threshold, 90)

    def test_threshold_zero_keeps_the_last(self):
        self.ring.threshold = 55
        self.dev._emit(cc.EVT_GESTURE_AUTO, bytes([cc.AUTO_ON, 0, 0x03, 0, 0, 0]))
        self.deliver()
        self.assertEqual(self.ring.threshold, 55)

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

    def test_stays_clearly_visible_by_default(self):
        """It looked switched off when it turned faint while still on: by default it doesn't."""
        self.ctl._idle.setInterval(100)
        self.auto(cc.AUTO_ON)
        spin(100 + hud.FADE_MS + 300)
        self.assertTrue(self.ring.isVisible())
        self.assertEqual(self.ring.opacity, 1.0)

    def test_faint_setting_off_with_the_ring_faint_comes_back(self):
        self.ctl.apply_settings(hud.HudSettings(delay_ms=5000, held_faint=True))
        self.ctl._idle.setInterval(100)
        self.auto(cc.AUTO_ON)
        self.assertTrue(spin_until(lambda: self.ring.opacity <= hud.HELD_FAINT + 0.01, 100 + hud.FADE_MS + 2000))
        self.ctl.apply_settings(hud.HudSettings(delay_ms=5000))
        self.assertEqual(self.ring.opacity, 1.0)

    def test_faint_when_idle_back_on_movement(self):
        self.ctl.apply_settings(hud.HudSettings(delay_ms=5000, held_faint=True))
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


class ActionMessageTests(_HeldBase, unittest.TestCase):
    """After a quick gesture whose ring wasn't shown: "→ Next Desktop" for a moment."""

    def setUp(self):
        super().setUp()
        self.ctl.settings.action_message = True
        self.ctl.settings.action_message_ms = 300

    def test_quick_gesture_shows_the_name(self):
        self.gesture([(80, 0, 0)], fired=0)  # delay 5000: the ring never appeared
        self.assertTrue(self.ring.isVisible())
        self.assertEqual(self.ring.message, "\u2192 Next Desktop")
        self.ring.grab()  # paints
        self.assertTrue(spin_until(lambda: not self.ring.isVisible(), 300 + hud.FADE_MS + 2000))
        self.assertEqual(self.ring.message, "")

    def test_off_by_default(self):
        self.assertFalse(hud.HudSettings().action_message)
        self.assertEqual(hud.HudSettings.from_dict({}).action_message_ms, 800)
        self.assertEqual(hud.HudSettings.from_dict({"action_message_ms": 99999}).action_message_ms, 3000)
        self.ctl.settings.action_message = False
        self.gesture([(80, 0, 0)], fired=0)
        self.assertFalse(self.ring.isVisible())

    def test_nothing_sent_no_message(self):
        self.gesture([(80, 0, 0)], fired=0, sent=False)
        self.assertFalse(self.ring.isVisible())
        self.gesture([(5, 5, GESTURE_NONE)])  # no direction
        self.assertFalse(self.ring.isVisible())

    def test_not_when_the_ring_was_shown(self):
        self.ctl.settings.delay_ms = 0
        self.gesture([(80, 0, 0)], fired=0, end=False)
        self.assertTrue(spin_until(self.ring.isVisible))
        self.dev._emit(cc.EVT_GESTURE_END, bytes([0, 1]))
        self.deliver()
        self.assertEqual(getattr(self.ring, "message", ""), "")
        self.assertEqual(self.ring.fired, 0)  # the usual flash instead

    def test_not_in_the_open_ring(self):
        self.auto(cc.AUTO_ON)
        self.gesture([(80, 0, 0)], fired=0)
        self.assertEqual(getattr(self.ring, "message", ""), "")

    def test_new_gesture_replaces_it_at_once(self):
        self.gesture([(80, 0, 0)], fired=0)
        self.assertTrue(self.ring.isVisible())
        self.gesture([(10, 0, GESTURE_NONE)], end=False)  # a new START
        self.assertFalse(self.ring.isVisible())
        self.assertEqual(self.ring.message, "")


class LayerMessageTests(_HeldBase, unittest.TestCase):
    """EVT_LAYER: the new layer's name briefly, as the settings want it."""

    def setUp(self):
        super().setUp()
        self.ctl.settings.layer_message_ms = 300
        self.link.layer_names = {1: "Browsing", 2: "Desktops", 3: "Media"}

    def layer(self, n, by_wheel=True):
        self.dev.simulate_layer(n, by_wheel=by_wheel)
        self.deliver()

    def test_wheel_switch_shows_the_name(self):
        self.layer(1)
        self.assertTrue(self.ring.isVisible())
        self.assertEqual(self.ring.message, "Browsing")
        self.assertEqual(self.ring.border_color.name(), self.link.layer_color(1))
        self.assertTrue(spin_until(lambda: not self.ring.isVisible(), 300 + hud.FADE_MS + 2000))

    def test_in_its_colour_without_the_ring_edge(self):
        self.ctl.settings.layer_border = False  # about the ring, not about this message
        self.layer(1)
        self.assertEqual(self.ring.border_color.name(), self.link.layer_color(1))

    def test_tray_and_active_layer_at_once(self):
        changed = []
        self.ctl.layer_changed.connect(lambda l: changed.append(l.active_layer))
        self.layer(2, by_wheel=False)
        self.assertEqual(self.link.active_layer, 2)
        self.assertEqual(changed, [2])

    def test_modes(self):
        self.layer(1, by_wheel=False)  # default "wheel": a button doesn't show it
        self.assertFalse(self.ring.isVisible())
        self.ctl.settings.layer_message = "all"
        self.layer(2, by_wheel=False)
        self.assertEqual(self.ring.message, "Desktops")
        self.ring.clear_message()
        self.ctl.settings.layer_message = "off"
        self.layer(3)
        self.assertFalse(self.ring.isVisible())

    def test_fast_turning_updates_in_place(self):
        self.layer(1)
        pos = self.ring.pos()
        timer = self.ctl._message
        with mock.patch.object(self.ring, "show_at") as show, mock.patch.object(timer, "start", wraps=timer.start) as started:
            self.layer(2)
            self.layer(3)
            show.assert_not_called()  # no move, no new window
        self.assertEqual(self.ring.message, "Media")
        self.assertEqual(self.ring.pos(), pos)
        self.assertEqual(self.ring.opacity, 1.0)
        self.assertEqual(started.call_count, 2)  # its time starts again with each one
        self.assertTrue(self.ring.isVisible())
        self.assertEqual(self.cursor.requests, 1)

    def test_open_ring_wins(self):
        self.auto(cc.AUTO_ON)
        with mock.patch.object(self.ring, "show_message") as msg:
            self.layer(2)
            msg.assert_not_called()
        self.assertTrue(self.ring.showing_ring())
        self.assertEqual(self.ring.shown_layer, 2)  # the open ring shows the new layer
        self.auto(cc.AUTO_ON)  # the AUTO repeat for the same change: nothing more

    def test_gesture_in_progress_wins(self):
        self.gesture([(10, 0, GESTURE_NONE)], end=False)
        self.layer(1)
        self.assertEqual(getattr(self.ring, "message", ""), "")

    def test_ring_fading_is_not_covered(self):
        self.ctl.settings.delay_ms = 0
        self.gesture([(80, 0, 0)], fired=0, end=False)
        self.assertTrue(spin_until(self.ring.isVisible))
        self.dev._emit(cc.EVT_GESTURE_END, bytes([0, 1]))
        self.deliver()  # flashing, then fading
        self.assertTrue(self.ring.showing_ring())
        self.layer(1)
        self.assertEqual(getattr(self.ring, "message", ""), "")

    def test_gesture_replaces_it(self):
        self.layer(1)
        self.gesture([(10, 0, GESTURE_NONE)], end=False)
        self.assertFalse(self.ring.isVisible())

    def test_newer_wins_with_action_message(self):
        self.ctl.settings.action_message = True
        self.ctl.settings.action_message_ms = 300
        self.layer(1)
        self.gesture([(80, 0, 0)], fired=0)  # quick gesture: the action message replaces it
        self.assertTrue(self.ring.message.startswith("\u2192 "))
        self.layer(2)  # and a layer change replaces that, in place
        self.assertEqual(self.ring.message, "Desktops")

    def test_old_firmware_sends_nothing(self):
        self.gesture([(80, 0, 0)], fired=0)
        self.assertFalse(self.ring.isVisible())

    def test_settings_defaults(self):
        s = hud.HudSettings.from_dict({})
        self.assertEqual((s.layer_message, s.layer_message_ms), ("wheel", 800))
        s = hud.HudSettings.from_dict({"layer_message": "sometimes", "layer_message_ms": 5})
        self.assertEqual((s.layer_message, s.layer_message_ms), ("wheel", 300))

    def test_picture(self):
        self.layer(1)
        img = self.ring.grab().toImage()  # paints; the pill sits in the middle, the rest is clear
        self.assertNotEqual(img.pixelColor(img.width() // 2, img.height() // 2).alpha(), 0)
        self.assertEqual(img.pixelColor(2, 2).alpha(), 0)

class LayerWithBallGesturesTests(_HeldBase, unittest.TestCase):
    """Leaving or entering a layer where the ball makes gestures by itself: EVT_GESTURE_AUTO
    and EVT_LAYER arrive together (bug: the fading ring swallowed the layer's name)."""

    def setUp(self):
        super().setUp()
        self.ctl.settings.layer_message_ms = 300
        self.link.layer_names = {2: "Desktops", 3: "Ball", 4: "Editing"}

    def switch(self, n, auto):
        """The firmware's order on a wheel step: the mode first, then the layer."""
        self.dev.active_layer = n
        self.dev.simulate_auto_gestures(auto)
        self.dev._emit(cc.EVT_LAYER, bytes([n, 1]))
        self.deliver()

    def open_on_3(self):
        self.dev.active_layer = 3
        self.auto(cc.AUTO_ON)
        self.assertIs(self.ctl._held, self.link)

    def test_leaving_shows_the_name_at_once(self):
        self.open_on_3()
        self.switch(4, cc.AUTO_OFF)
        self.assertIsNone(self.ctl._held)
        self.assertEqual(self.ring.message, "Editing")
        self.assertTrue(self.ring.isVisible())
        self.assertEqual(self.ring.opacity, 1.0)  # the fading ring was replaced
        self.assertTrue(spin_until(lambda: not self.ring.isVisible(), 300 + hud.FADE_MS + 2000))

    def test_leaving_by_a_gesture_waits_for_the_flash(self):
        # a flick on L3 whose action goes to L4: END, then the mode off, then the layer
        self.open_on_3()
        self.dev.simulate_gesture([(80, 0, 0)], fired=0)
        self.switch(4, cc.AUTO_OFF)
        self.assertEqual(self.ring.fired, 0)  # the flash runs first
        self.assertEqual(getattr(self.ring, "message", ""), "")
        self.assertTrue(spin_until(lambda: self.ring.message == "Editing", hud.FLASH_MS + 2000))
        self.assertTrue(spin_until(lambda: not self.ring.isVisible(), 300 + hud.FADE_MS + 2000))

    def test_wheel_during_the_flash(self):
        self.open_on_3()
        self.gesture([(80, 0, 0)], fired=0)  # flash running in the held ring
        self.switch(4, cc.AUTO_OFF)
        self.assertTrue(spin_until(lambda: self.ring.message == "Editing", hud.FLASH_MS + 2000))

    def test_a_gesture_drops_a_waiting_message(self):
        self.open_on_3()
        self.gesture([(80, 0, 0)], fired=0)
        self.switch(4, cc.AUTO_OFF)
        self.gesture([(10, 0, GESTURE_NONE)], end=False)  # new START before the flash ends
        spin(hud.FLASH_MS + 200)
        self.assertEqual(getattr(self.ring, "message", ""), "")

    def test_entering_opens_the_ring_with_the_layer_in_the_middle(self):
        self.dev.active_layer = 2
        self.ctl.settings.layer_border = False  # the user's setting: no coloured edge
        self.switch(3, cc.AUTO_ON)
        self.assertIs(self.ctl._held, self.link)
        self.assertEqual(getattr(self.ring, "message", ""), "")  # the ring wins
        self.assertEqual((self.ring.shown_layer, self.ring.layer_name), (3, "Ball"))
        self.assertIsNone(self.ring.border_color)
        # "L3 · Ball" in the middle still in the layer's colour
        t = self.ring.theme()
        self.assertEqual(self.ring._layer_text_color(t), t.readable(QColor(self.link.layer_color(3))))
        self.ring.grab()

    def test_fast_scrolling_ends_right(self):
        self.dev.active_layer = 2
        self.switch(3, cc.AUTO_ON)
        self.switch(4, cc.AUTO_OFF)
        self.switch(3, cc.AUTO_ON)
        self.assertIs(self.ctl._held, self.link)
        self.assertEqual(self.ring.shown_layer, 3)
        self.assertEqual(getattr(self.ring, "message", ""), "")
        self.switch(2, cc.AUTO_OFF)
        self.assertIsNone(self.ctl._held)
        self.assertEqual(self.ring.message, "Desktops")
        self.assertTrue(spin_until(lambda: not self.ring.isVisible(), 300 + hud.FADE_MS + 2000))
        self.assertEqual(self.link.active_layer, 2)


if __name__ == "__main__":
    unittest.main()



class LearnModeTests(_HeldBase, unittest.TestCase):
    """The tray's "Learn gestures": set_learning over the link, the mode back via the event."""

    def results(self):
        got = []
        self.ctl.learning_result.connect(lambda ok, text: got.append((ok, text)))
        return got

    def test_start_learning_carries_out(self):
        got = self.results()
        self.ctl.set_learning(self.link, True)
        self.assertTrue(got and got[0][0], got)
        self.deliver()  # the firmware answers with EVT_GESTURE_AUTO
        self.assertIs(self.ctl._held, self.link)
        self.assertTrue(self.ring.isVisible())
        self.assertEqual(self.ctl._auto_mode["mock"], cc.AUTO_LEARN)
        self.assertEqual(self.ring.hint, hud.LEARN_HINTS[cc.AUTO_LEARN])
        self.assertTrue(self.ctl.learning)

    def test_practice_when_not_carried_out(self):
        self.ctl.settings.learn_carry_out = False
        self.ctl.set_learning(self.link, True)
        self.deliver()
        self.assertEqual(self.ctl._auto_mode["mock"], cc.AUTO_PRACTICE)
        self.assertIn("nothing is carried out", " ".join(self.ring.hint))
        # practice: END says not sent, but the recognised direction still flashes
        self.gesture([(80, 0, 0)], fired=0, sent=False)
        self.assertEqual(self.ring.fired, 0)

    def test_tick_follows_the_events(self):
        changes = []
        self.ctl.learning_changed.connect(changes.append)
        self.ctl.set_learning(self.link, True)
        self.assertEqual(changes, [])  # not from the click
        self.deliver()
        self.assertEqual(changes, [True])
        self.auto(cc.AUTO_OFF)  # the firmware ended it (a button, 3 minutes, …)
        self.assertEqual(changes, [True, False])
        self.assertTrue(spin_until(lambda: not self.ring.isVisible(), hud.FADE_MS + 2000))
        self.assertEqual(self.ring.hint, hud.LEARN_HINTS[cc.AUTO_LEARN])  # fades with it
        self.auto(cc.AUTO_ON)
        self.assertEqual(self.ring.hint, ())  # plain "on": no learning line

    def test_end_learning(self):
        self.ctl.set_learning(self.link, True)
        self.deliver()
        self.ctl.set_learning(self.link, False)
        self.deliver()
        self.assertFalse(self.ctl.learning)
        self.assertIsNone(self.ctl._held)

    def test_refused_says_so(self):
        got = self.results()
        with mock.patch.object(self.link.client, "set_learning", return_value=False):
            self.ctl.set_learning(self.link, True)
        self.assertEqual(got[0][0], False)
        self.assertIn("can't start learning", got[0][1])
        self.assertFalse(self.ctl.learning)

    def test_unplugged_ends_learning(self):
        changes = []
        self.ctl.learning_changed.connect(changes.append)
        self.ctl.set_learning(self.link, True)
        self.deliver()
        self.ctl._drop("mock", Exception("unplugged"))
        self.assertEqual(changes, [True, False])

    def test_settings_default_and_old_files(self):
        self.assertTrue(hud.HudSettings.from_dict({}).learn_carry_out)
        self.assertFalse(hud.HudSettings.from_dict({"learn_carry_out": False}).learn_carry_out)
        self.assertTrue(hud.HudSettings.from_dict({"learn_carry_out": "no"}).learn_carry_out)

    def test_tray_entry(self):
        import tempfile
        from pathlib import Path as P
        with tempfile.TemporaryDirectory() as tmp:
            tray = hud.HudTray(self.ctl, P(tmp) / "hud.json", app)
            self.addCleanup(tray.icon.hide)
            tray.act_learn.trigger()  # click: asks, but the tick waits for the event
            self.assertFalse(tray.act_learn.isChecked())
            self.deliver()
            self.assertTrue(tray.act_learn.isChecked())
            self.ring.grab()  # the hint paints

