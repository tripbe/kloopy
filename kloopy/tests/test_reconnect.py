"""The trackball was unplugged, or the computer slept: go on without losing what waits for Save."""

import unittest
from types import SimpleNamespace
from unittest import mock

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import reconnect
from kloopy.devices import MODELS_BY_ID
from kloopy.hid_device import HidDeviceError, MockPloopyDevice
from kloopy.saving import AT_ONCE, ON_SAVE
from test_saving import CANCEL, KC_A, Base as SavingBase

KC_B = 0x05


class Trackball(MockPloopyDevice):
    """Fails like the real one while it is unplugged."""

    plugged = connected = True

    def connect(self):
        if not self.plugged:
            raise HidDeviceError("open failed")
        return super().connect()

    def _need(self):
        if not self.plugged:
            self.connected = False
        if not self.connected:
            raise HidDeviceError("Not connected to it")

    def set_keycode(self, *a, **k):
        self._need()
        return super().set_keycode(*a, **k)

    def get_keymap(self, *a, **k):
        self._need()
        return super().get_keymap(*a, **k)

    def xfer(self, *a):
        self._need()
        return super().xfer(*a)


class Case(SavingBase):
    MODE = ON_SAVE

    def setUp(self):
        for target, new in (("test_saving.MockPloopyDevice", Trackball), ("kloopy.reconnect.PloopyDevice", Trackball)):
            p = mock.patch(target, new)
            p.start()
            self.addCleanup(p.stop)
        super().setUp()
        self.serial, self.path = "S1", "/dev/hidraw1"
        self.dev.device_path = self.path
        self.win._serial = "S1"
        self.win._look_up_serial = lambda: self.serial  # simulated trackballs have none
        self.win._find_trackballs = lambda: [SimpleNamespace(
            path=self.path, serial=self.serial, model=MODELS_BY_ID["aplus"], hid_name="x")] if self.dev.plugged else []

    def unplug(self):
        self.dev.plugged = self.dev.connected = False

    def tick(self):
        self.win._reopen_at = 0
        self.win._settings_tick()

    def key(self, layer, col):
        return self.dev._keymap[layer][col]


class ReconnectTest(Case):
    def test_comes_back_by_itself_and_keeps_the_changes(self):
        self.unplug()
        self.win._write_single_keycode(0, 4, KC_A)
        self.panel.spn_led_bright.setValue(33)
        self.tick()
        self.assertFalse(self.dev.connected)
        self.dev.plugged, self.path = True, "/dev/hidraw7"
        self.tick()
        self.assertTrue(self.dev.connected)
        self.assertEqual(self.dev.device_path, "/dev/hidraw7")
        self.assertNotEqual(self.key(0, 4), KC_A)  # nothing is written without Save
        self.assertNotIn("Disconnected", self.win.status_badge.text())
        self.assertTrue(self.win.save_pending())
        self.assertEqual(self.key(0, 4), KC_A)
        self.assertEqual(self.client.read_all().leds.brightness, 33)
        self.warning.assert_not_called()

    def test_nothing_is_lost_before_the_first_connection(self):
        """A slow start: the window's timer runs before Kloopy has connected."""
        self.unplug()
        self.dev.plugged = True
        self.win._was_connected = None
        del self.win._serial
        self.tick()
        self.assertFalse(self.dev.connected or self.win._lost_trackball())

    def test_save_reconnects(self):
        self.win._write_single_keycode(0, 4, KC_A)
        self.unplug()
        self.dev.plugged = True
        self.assertTrue(self.win.save_pending())
        self.assertEqual(self.key(0, 4), KC_A)

    def test_save_notices_the_break_itself(self):
        self.win._write_single_keycode(0, 4, KC_A)
        real, calls = self.dev.set_keycode, []

        def once(*a):
            calls.append(a)
            if len(calls) == 1:
                self.dev.connected = False
                raise HidDeviceError("HID write failed")
            real(*a)

        self.dev.set_keycode = once
        self.assertTrue(self.win.save_pending())
        self.assertEqual(self.key(0, 4), KC_A)

    def test_find_trackballs_does_not_ask_or_discard(self):
        self.win._write_single_keycode(0, 4, KC_A)
        self.unplug()
        self.dev.plugged = True
        self.win._rescan()
        self.assertEqual(self.asked, [])
        self.assertTrue(self.dev.connected)
        self.assertEqual(self.win.keymap[0][4], KC_A)
        self.assertEqual(len(self.win.pending_items()), 1)

    def test_still_unplugged(self):
        self.win._write_single_keycode(0, 4, KC_A)
        self.unplug()
        self.assertFalse(self.win.save_pending())
        self.assertIn(reconnect.NOT_THERE, self.warning.call_args[0])
        self.assertEqual(len(self.win.pending_items()), 1)

    def test_another_trackball_gets_nothing(self):
        self.win._write_single_keycode(0, 4, KC_A)
        self.unplug()
        self.dev.plugged, self.serial = True, "S2"
        self.tick()
        self.assertFalse(self.win.save_pending())
        self.assertIn(reconnect.NOT_THE_SAME, self.warning.call_args[0])
        self.assertFalse(self.dev.connected)
        self.assertNotEqual(self.key(0, 4), KC_A)
        self.answers = [CANCEL]
        self.win._rescan()
        self.assertEqual(len(self.asked), 1)
        self.assertEqual(len(self.win.pending_items()), 1)

    def test_changed_elsewhere_meanwhile(self):
        self.win._write_single_keycode(0, 4, KC_A)
        self.unplug()
        self.dev._keymap[0][5] = KC_B
        self.dev.plugged = True
        self.tick()
        self.assertEqual((self.win.keymap[0][4], self.win.keymap[0][5]), (KC_A, KC_B))
        self.assertEqual(len(self.win.pending_items()), 1)

    def test_other_firmware_with_fewer_layers(self):
        self.win._write_single_keycode(0, 4, KC_A)
        self.unplug()
        self.dev._keymap = self.dev._keymap[:4]
        self.dev.plugged = True
        self.assertFalse(self.win.save_pending())
        self.assertFalse(self.dev.connected)

    def elsewhere(self, change):
        """Another computer changes the settings while the trackball is away from here."""
        self.dev.plugged = self.dev.connected = True
        cfg = self.client.read_all()
        change(cfg)
        self.client.write_all(cfg, save=True)
        self.unplug()

    def test_settings_changed_elsewhere_survive(self):
        def change(cfg):
            cfg.leds.brightness = 77
            cfg.hardware.sniper_dpi = 450

        for waiting in (True, False):
            with self.subTest(waiting=waiting):
                self.elsewhere(lambda cfg: setattr(cfg.leds, "brightness", 200))
                self.dev.plugged = True
                self.tick()
                self.unplug()
                self.elsewhere(change)
                if waiting:
                    self.panel.chk_led_blink.toggle()
                blink = self.panel.chk_led_blink.isChecked()
                self.assertEqual(self.panel.spn_led_bright.value(), 200)  # not known here yet
                self.dev.plugged = True
                self.tick()
                self.assertEqual(self.panel.spn_led_bright.value(), 77)
                self.assertEqual(self.win.pending_items(), ["LED ring"] if waiting else [])
                self.assertTrue(self.win.save_pending())
                now = self.client.read_all()
                self.assertEqual((now.leds.brightness, now.hardware.sniper_dpi, now.leds.blink_on_change), (77, 450, blink))

    def test_other_firmware(self):
        for waiting in (True, False):
            with self.subTest(waiting=waiting):
                self.unplug()
                if waiting:
                    self.win._write_single_keycode(0, 4, KC_A)
                self.dev.build_date = "2026-12-30" if waiting else "2026-12-31"
                self.dev.plugged = True
                self.tick()
                self.assertEqual(self.dev.connected, not waiting)
                if waiting:  # say so, and lose nothing
                    self.assertFalse(self.win.save_pending())
                    self.assertIn(reconnect.NOT_THE_SAME, self.warning.call_args[0])
                    self.assertEqual(len(self.win.pending_items()), 1)
                    self.win.discard_pending()
                else:
                    self.assertEqual(self.panel.telemetry.build_date, "2026-12-31")

    def test_unknown_serial_number(self):
        self.win._serial = None
        self.win._write_single_keycode(0, 4, KC_A)
        self.unplug()
        self.dev.plugged = True
        self.tick()
        self.assertFalse(self.dev.connected)
        self.win.discard_pending()
        self.tick()
        self.assertTrue(self.dev.connected)

    def test_unfinished_macro(self):
        for changed in (False, True):
            with self.subTest(changed=changed), mock.patch.object(self.win.macro_editor, "is_dirty", return_value=True):
                self.unplug()
                if changed:
                    self.dev._macro_buf[0:2] = b"a\0"
                self.dev.plugged = True
                self.tick()
                self.assertEqual(self.dev.connected, not changed)

    def test_overlay(self):
        base = {"a": 1, "b": [1, 2], "c": {"x": 1, "y": 1}, "d": [1]}
        mine = {"a": 1, "b": [1, 5], "c": {"x": 1, "y": 6}, "d": [1, 2]}
        theirs = {"a": 9, "b": [8, 2], "c": {"x": 7, "y": 1}, "d": [3]}
        self.assertEqual(reconnect.overlay(base, mine, theirs),
                         {"a": 9, "b": [8, 5], "c": {"x": 7, "y": 6}, "d": [1, 2]})

    def test_not_while_flashing_or_in_a_preview(self):
        self.unplug()
        self.dev.plugged = True
        with mock.patch.object(self.win, "_flash_dialog_busy", return_value=object()):
            self.tick()
        self.assertFalse(self.dev.connected)
        with mock.patch.object(self.win, "_preview", object()):
            self.assertFalse(self.win._lost_trackball())
        # still open after a failed run: "Start Again" needs the trackball
        with mock.patch.object(self.win, "_flash_dialog_open", return_value=True):
            self.tick()
        self.assertTrue(self.dev.connected)


class AtOnceTest(Case):
    MODE = AT_ONCE

    def test_settings_changed_while_away_are_stored(self):
        self.unplug()
        self.panel.spn_led_bright.setValue(33)
        for _ in range(3):
            self.tick()
        self.dev.plugged = True
        for _ in range(3):
            self.tick()
        self.assertEqual(self.client.read_all().leds.brightness, 33)


if __name__ == "__main__":
    unittest.main()
