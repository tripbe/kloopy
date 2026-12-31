"""Esc closes the ring held open (gestures without a held button): when Esc is taken and given
back, what Esc does, and the KWin script's text. A stand-in for the KWin part; no desktop."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import custom_channel as cc  # noqa: E402
from kloopy import hud, hud_esc, hud_link  # noqa: E402
from kloopy.devices import MODEL_NANO2  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402

from tests.test_hud import FakeCursor, app, setUpModule as _hud_setup  # noqa: E402,F401


def setUpModule():
    _hud_setup()
    from tests import test_hud
    unittest.addModuleCleanup(test_hud.tearDownModule)
    p = mock.patch.object(hud_link, "load_macro_names", lambda model_id, serial="": {})
    p.start()
    unittest.addModuleCleanup(p.stop)


class FakeEsc:
    def __init__(self):
        self.held = False
        self.log = []

    def grab(self):
        self.held = True
        self.log.append("grab")

    def release(self):
        self.held = False
        self.log.append("release")


class _EscBase:
    def setUp(self, **settings):
        self.dev = MockPloopyDevice(model=MODEL_NANO2)
        self.ring = hud.GestureRing("window", 300)
        self.addCleanup(self.ring.deleteLater)

        def open_devices(known):
            if "mock" in known:
                return []
            link = hud.DeviceLink(self.dev, "mock")
            return [link] if link.start() else []

        self.ctl = hud.HudController(self.ring, FakeCursor(), hud.HudSettings(delay_ms=0, **settings),
                                     open_devices=open_devices, present_keys=lambda: {"mock"})
        self.esc = FakeEsc()
        self.ctl.esc = self.esc
        self.addCleanup(self.ctl.stop)
        self.ctl.scan()
        self.link = self.ctl.links["mock"]

    def deliver(self):
        for ev in self.link.poll():
            self.ctl.handle(self.link, ev)

    def auto(self, mode):
        self.dev.simulate_auto_gestures(mode)
        self.deliver()



class EscTests(_EscBase, unittest.TestCase):
    def test_taken_only_while_the_ring_is_held_open(self):
        self.assertFalse(self.esc.held)
        self.auto(cc.AUTO_ON)
        self.assertTrue(self.esc.held)
        self.auto(cc.AUTO_OFF)  # switched off on the trackball: given back
        self.assertFalse(self.esc.held)
        self.assertEqual(self.esc.log, ["grab", "release"])

    def test_never_for_a_gesture_with_the_button_held(self):
        self.dev.simulate_gesture([(30, 0, 0)], fired=0)
        self.deliver()
        self.assertEqual(self.esc.log, [])

    def test_esc_switches_the_gestures_off_and_closes(self):
        self.auto(cc.AUTO_ON)
        self.ctl.esc_pressed()
        self.deliver()
        self.assertIsNone(self.ctl._held)
        self.assertFalse(self.esc.held)
        self.assertEqual(self.ctl._auto_mode.get("mock"), cc.AUTO_OFF)  # the trackball said so

    def test_failure_is_said_and_the_ring_stays(self):
        # any button ends only learning; Gestures on / off ends with its own button
        for mode, way_out in ((cc.AUTO_ON, "press the button for it again"), (cc.AUTO_LEARN, "press any trackball button")):
            with self.subTest(mode=mode):
                self.auto(mode)
                self.assertTrue(self.esc.held)
                with mock.patch.object(self.link.client, "set_learning", side_effect=OSError("gone")):
                    self.ctl.esc_pressed()
                self.assertIs(self.ctl._held, self.link)
                self.assertFalse(self.esc.held)  # other programs mustn't go without it for nothing
                self.assertIn(way_out, self.ring.hint)
                self.auto(cc.AUTO_OFF)

    def test_learn_mode_ends_with_esc_too(self):
        self.auto(cc.AUTO_LEARN)
        self.assertTrue(self.esc.held)
        self.ctl.esc_pressed()
        self.deliver()
        self.assertFalse(self.ctl.learning)
        self.assertFalse(self.esc.held)

    def test_given_back_when_paused_unplugged_or_stopped(self):
        self.auto(cc.AUTO_ON)
        self.ctl.pause(10)  # Kloopy's training (it uses Esc itself)
        self.assertFalse(self.esc.held)
        self.ctl._pause_until = 0.0
        self.ctl._held = None
        self.auto(cc.AUTO_OFF)
        self.auto(cc.AUTO_ON)
        self.assertTrue(self.esc.held)
        self.ctl._drop("mock", Exception("unplugged"))
        self.assertFalse(self.esc.held)

    def test_stop_gives_it_back(self):
        self.auto(cc.AUTO_ON)
        self.ctl.stop()
        self.assertFalse(self.esc.held)

    def test_setting_off(self):
        self.ctl.apply_settings(hud.HudSettings(delay_ms=0, esc_closes=False))
        self.auto(cc.AUTO_ON)
        self.assertFalse(self.esc.held)
        self.ctl.apply_settings(hud.HudSettings(delay_ms=0))  # on with the ring open: taken now
        self.assertTrue(self.esc.held)

    def test_firmware_without_switching_gestures_off(self):
        from dataclasses import replace
        self.link.telemetry = replace(self.link.telemetry, caps3=0x80)  # valid, but no CAP3_BALL_KEYS
        self.assertFalse(self.link.telemetry.has_ball_keys)
        self.auto(cc.AUTO_ON)
        self.assertIsNotNone(self.ctl._held)
        self.assertFalse(self.esc.held)  # Esc isn't taken at all


class HintTests(_EscBase, unittest.TestCase):
    """Gestures on / off: the ring's line says Esc ends it, only while Esc is really taken
    (any trackball button ends only learning, not this mode, so that isn't said)."""

    def test_esc_line_only_when_taken(self):
        self.auto(cc.AUTO_ON)
        self.assertEqual(self.ring.hint, hud.ESC_HINT)
        self.ctl.apply_settings(hud.HudSettings(delay_ms=0, esc_closes=False))
        self.assertEqual(self.ring.hint, ())

    def test_no_line_without_the_kwin_part(self):
        self.ctl.esc = None
        self.auto(cc.AUTO_ON)
        self.assertEqual(self.ring.hint, ())

    def test_learning_keeps_its_own_line(self):
        self.auto(cc.AUTO_LEARN)
        self.assertEqual(self.ring.hint, hud.LEARN_HINTS[cc.AUTO_LEARN])


class ScriptTests(unittest.TestCase):
    def test_text(self):
        text = hud_esc.script_text("org.kloopy.HudEsc.p12", ":1.234")
        self.assertIn('registerShortcut("_k_session:kloopy-hud-esc"', text)  # never saved
        self.assertIn('"Escape"', text)
        self.assertIn("NameHasOwner", text)
        self.assertIn('":1.234"', text)
        self.assertIn("unloadScript", text)
        self.assertIn("left -= 1", text)  # the hard limit

    def test_names_are_checked(self):
        with self.assertRaises(ValueError):
            hud_esc.script_text('x"); evil("', ":1.2")
        with self.assertRaises(ValueError):
            hud_esc.script_text("org.kloopy.x", "")

    def test_settings(self):
        self.assertTrue(hud.HudSettings().esc_closes)
        self.assertFalse(hud.HudSettings.from_dict({"esc_closes": False}).esc_closes)
        self.assertTrue(hud.HudSettings.from_dict({"esc_closes": "no"}).esc_closes)



class MacEscTests(unittest.TestCase):
    def key(self, register=0):
        from kloopy.mac_esc import MacEscKey

        lib = mock.Mock()
        lib.InstallEventHandler.return_value = 0
        lib.RegisterEventHotKey.return_value = register
        return MacEscKey(lib), lib

    def test_esc_is_taken_only_while_held(self):
        key, lib = self.key()
        got = []
        key.pressed.connect(lambda: got.append(1))
        key.deliver()
        self.assertEqual((got, key.held), ([], False))
        lib.RegisterEventHotKey.assert_not_called()
        key.grab()
        key.grab()
        lib.RegisterEventHotKey.assert_called_once()
        self.assertEqual(lib.RegisterEventHotKey.call_args.args[:2], (53, 0))  # plain Esc
        key.deliver()
        key.release()
        key.deliver()  # pressed just before the ring closed
        self.assertEqual(got, [1])
        lib.UnregisterEventHotKey.assert_called_once()
        key.grab()
        key.stop()
        self.assertEqual(lib.UnregisterEventHotKey.call_count, 2)
        lib.RemoveEventHandler.assert_called_once()
        key.grab()
        self.assertFalse(key.held)

    def test_taken_by_another_program(self):
        key, lib = self.key(register=-9878)
        key.grab()
        self.assertFalse(key.held)  # so the ring doesn't say "Esc to end"
        key.release()
        lib.UnregisterEventHotKey.assert_not_called()

    def test_each_system_gets_its_own(self):
        from kloopy import hud_esc

        for desktop, mode, name in (("macos", "window", "mac"), ("kde", "layer-shell", "kwin"), ("kde", "window", None),
                                    ("windows", "window", "win"), ("gnome", "plain", None)):
            with mock.patch.object(hud_esc.platform_support, "desktop", lambda d=desktop: d), \
                    mock.patch.object(hud_esc.platform_support, "hud_window_mode", lambda m=mode: m), \
                    mock.patch.object(hud_esc, "KWinEscKey", lambda: "kwin"), \
                    mock.patch("kloopy.win_esc.WinEscKey", lambda: "win"), \
                    mock.patch("kloopy.mac_esc.MacEscKey", lambda: "mac"):
                self.assertEqual((hud_esc.esc_key(), hud_esc.can_take_esc()), (name, name is not None))


if __name__ == "__main__":
    unittest.main()
