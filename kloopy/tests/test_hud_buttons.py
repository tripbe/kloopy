"""Button messages in the gesture guide (EVT_BUTTON): the user's text for a button, "Copied" for a
button that copies, one message when both would show, and the held ring's line when any button
ends "Gestures on / off". Simulated trackball, a made-up settings folder."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PyQt6.QtCore import QObject, pyqtSignal  # noqa: E402

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import button_messages, hud, hud_link  # noqa: E402
from kloopy import custom_channel as cc  # noqa: E402
from kloopy.custom_channel import BUTTON_HOLD, BUTTON_PRESS, BUTTON_TAP, TAPHOLD_KEY_BASE, TapHoldSlot  # noqa: E402
from kloopy.devices import MODEL_NANO2  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402
from kloopy.keycodes import parse_keycode  # noqa: E402

from tests.test_hud import FakeCursor, app, setUpModule as _hud_setup  # noqa: E402,F401

CTRL_C = parse_keycode("LCTL(KC_C)")
SERIAL = "E6614103E7A1B2C3"


def setUpModule():
    _hud_setup()
    from tests import test_hud
    unittest.addModuleCleanup(test_hud.tearDownModule)
    p = mock.patch.object(hud_link, "load_macro_names", lambda model_id, serial="": {})
    p.start()
    unittest.addModuleCleanup(p.stop)


class FakeClipboard(QObject):
    changed = pyqtSignal()


class FakeEsc:
    held = False

    def grab(self):
        self.held = True

    def release(self):
        self.held = False


class _Base:
    def make(self, **settings):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        p = mock.patch("kloopy.profiles.default_config_dir", lambda: self.base)
        p.start()
        self.addCleanup(p.stop)
        self.dev = MockPloopyDevice(model=MODEL_NANO2, layer_gestures=True)
        self.client = cc.CustomChannelClient(self.dev.xfer)
        self.ring = hud.GestureRing("window", 300)
        self.addCleanup(self.ring.deleteLater)

        def open_devices(known):
            if "k" in known:
                return []
            link = hud.DeviceLink(self.dev, "k", SERIAL)
            return [link] if link.start() else []

        self.ctl = hud.HudController(self.ring, FakeCursor(), hud.HudSettings(delay_ms=5000, **settings),
                                     open_devices=open_devices, present_keys=lambda: {"k"})
        self.addCleanup(self.ctl.stop)
        self.ctl.scan()
        self.link = self.ctl.links["k"]
        self.clip = FakeClipboard()
        self.ctl.attach_clipboard(self.clip)

    def text(self, text, layer=0, button=0, what=BUTTON_PRESS):
        button_messages.set_text(text, layer, button, what, MODEL_NANO2.model_id, SERIAL, self.base)
        self.ctl.settings_folder_changed()  # the guide's folder watcher

    def press(self, button=0, what=BUTTON_PRESS):
        self.dev.simulate_button(button, what)
        for ev in self.link.poll():
            self.ctl.handle(self.link, ev)


class TextTests(_Base, unittest.TestCase):
    def setUp(self):
        self.make()

    def test_the_users_text_shows_and_follows_a_change_without_restarting(self):
        self.press()
        self.assertEqual(self.ring.message, "")  # no text: nothing
        self.text("Screenshot")
        self.press()
        self.assertEqual(self.ring.message, "Screenshot")
        self.assertEqual(self.ctl._message.interval(), self.ctl.settings.copied_message_ms)

    def test_per_action_of_a_tap_hold_button(self):
        self.text("Play", what=BUTTON_TAP)
        self.press(what=BUTTON_HOLD)
        self.assertEqual(self.ring.message, "")
        self.press(what=BUTTON_TAP)
        self.assertEqual(self.ring.message, "Play")

    def test_not_while_paused_off_or_over_a_ring(self):
        self.text("Screenshot")
        self.ctl.pause(10)
        self.press()
        self.assertEqual(self.ring.message, "")
        self.ctl._pause_until = 0.0
        self.ctl.apply_settings(hud.HudSettings(delay_ms=5000, trackballs={SERIAL: {"trackball_on": False}}))
        self.press()
        self.assertEqual(self.ring.message, "")

    def test_never_logged(self):
        self.text("Very private text")
        with self.assertLogs("kloopy.hud", level="DEBUG") as logs:
            self.press()
            hud.log.debug("end")
        self.assertFalse(any("private" in line for line in logs.output))


class CopyTests(_Base, unittest.TestCase):
    def setUp(self):
        self.make()

    def test_a_button_that_copies_counts_as_the_trackballs(self):
        self.dev.set_keycode(0, 0, CTRL_C)
        self.link.refresh_labels()
        self.press()
        self.clip.changed.emit()
        self.assertEqual(self.ring.message, "Copied")

    def test_through_a_tap_hold_slot(self):
        self.client.write_taphold(2, TapHoldSlot(tap=0x04, hold=CTRL_C))
        self.dev.set_keycode(0, 1, TAPHOLD_KEY_BASE + 2)
        self.link.refresh_labels()
        self.press(1, BUTTON_TAP)  # tap: A, not a copy
        self.clip.changed.emit()
        self.assertEqual(self.ring.message, "")
        self.press(1, BUTTON_HOLD)  # hold: Ctrl+C
        self.clip.changed.emit()
        self.assertEqual(self.ring.message, "Copied")

    def test_one_message_the_users_text(self):
        self.dev.set_keycode(0, 0, CTRL_C)
        self.link.refresh_labels()
        self.text("Copy URL")
        self.press()
        self.clip.changed.emit()
        self.assertEqual(self.ring.message, "Copy URL")

    def test_wording(self):
        from kloopy import hud_settings_dialog as hsd, platform_support
        with mock.patch.object(platform_support, "autostart_enabled", return_value=False), \
             mock.patch.object(platform_support, "hud_window_mode", return_value="window"):
            d = hsd.HudSettingsDialog(settings_path=self.base / "hud.json", running=lambda: True,
                                      start=lambda: None, trackballs=lambda s: [])
        self.addCleanup(d.deleteLater)
        texts = [d.cmb_copied.itemText(i) for i in range(d.cmb_copied.count())]
        self.assertIn("After a copy with the trackball", texts)


class HintTests(_Base, unittest.TestCase):
    def setUp(self):
        self.make()
        self.esc = FakeEsc()

    def ends(self, on, gesture_layers=()):
        extras, angle = self.client.read_extras()
        extras.button_ends_gestures = on
        self.client.write_extras(extras, angle)
        self.link.refresh_labels()
        self.link.gesture_layers = set(gesture_layers)

    def auto(self, layer=0):
        self.dev.active_layer = layer
        self.dev.simulate_auto_gestures(cc.AUTO_ON)
        for ev in self.link.poll():
            self.ctl.handle(self.link, ev)

    def test_any_button_line_with_the_setting(self):
        self.ends(True)
        self.assertTrue(self.link.button_ends)
        self.auto()
        self.assertEqual(self.ring.hint, hud.BUTTON_HINT)

    def test_with_esc_too(self):
        self.ctl.esc = self.esc
        self.ends(True)
        self.auto()
        self.assertEqual(self.ring.hint, hud.BUTTON_HINT)  # the shorter line: Esc isn't named too

    def test_not_where_the_layer_makes_the_gestures(self):
        self.ends(True, gesture_layers={2})
        self.auto(layer=2)
        self.assertEqual(self.ring.hint, ())

    def test_without_the_setting(self):
        self.ends(False)
        self.auto()
        self.assertEqual(self.ring.hint, ())


if __name__ == "__main__":
    unittest.main()
