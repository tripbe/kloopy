"""Number keys choose the layer while a ring is held open (HudSettings.digits_choose_layer): when the
keys are taken and given back, with and without Esc, what a key does, and the three systems' parts
with stand-ins (the real keys are tried on Windows and the M1)."""
from __future__ import annotations

import os
import sys
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from kloopy import custom_channel as cc  # noqa: E402
from kloopy import hud, hud_esc, hud_link  # noqa: E402
from kloopy.devices import MODEL_NANO2  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402
from kloopy.hud_apps import AppRules  # noqa: E402

from tests.test_hud import FakeCursor, app, setUpModule as _hud_setup, spin_until  # noqa: E402,F401


def setUpModule():
    _hud_setup()
    from tests import test_hud
    unittest.addModuleCleanup(test_hud.tearDownModule)
    p = mock.patch.object(hud_link, "load_macro_names", lambda model_id, serial="": {})
    p.start()
    unittest.addModuleCleanup(p.stop)


class FakeKeys:
    """Stands in for hud_esc.esc_key(): what is held, and every change."""

    def __init__(self):
        self.held, self.digits, self.log = False, 0, []

    def take(self, esc, digits=0):
        if (esc, digits) != (self.held, self.digits):
            self.log.append((esc, digits))
        self.held, self.digits = esc, digits


class _Base:
    def make(self, **settings):
        self.devs = {k: MockPloopyDevice(model=MODEL_NANO2, layer_gestures=True) for k in ("a", "b")}
        self.ring = hud.GestureRing("window", 300)
        self.addCleanup(self.ring.deleteLater)

        def open_devices(known):
            out = []
            for key, dev in self.devs.items():
                if key not in known:
                    link = hud.DeviceLink(dev, key)
                    if link.start():
                        out.append(link)
            return out

        self.ctl = hud.HudController(self.ring, FakeCursor(), hud.HudSettings(delay_ms=0, **settings),
                                     open_devices=open_devices, present_keys=lambda: set(self.devs))
        self.keys = FakeKeys()
        self.ctl.esc = self.keys
        self.addCleanup(self.ctl.stop)
        self.ctl.scan()

    def deliver(self, key):
        link = self.ctl.links[key]
        for ev in link.poll():
            self.ctl.handle(link, ev)

    def mode(self, key, on=True):
        self.devs[key].simulate_auto_gestures(cc.AUTO_ON if on else cc.AUTO_OFF)
        self.deliver(key)

    def layers(self, key, count):
        link = self.ctl.links[key]
        link.device.info = replace(link.device.info, layer_count=count)


class TakenTests(_Base, unittest.TestCase):
    def test_nothing_with_the_setting_off(self):
        self.make()
        self.mode("a")
        self.assertEqual((self.keys.held, self.keys.digits), (True, 0))  # Esc only (its default)
        self.make(esc_closes=False)
        self.mode("a")
        self.assertEqual(self.keys.log, [])  # nothing at all

    def test_one_key_per_layer_the_trackball_has(self):
        self.make(digits_choose_layer=True)
        self.layers("a", 5)
        self.mode("a")
        self.assertEqual(self.keys.digits, 5)  # 0-4; 5-9 stay with the other programs
        self.mode("a", on=False)
        self.assertEqual((self.keys.held, self.keys.digits), (False, 0))  # the ring closed: all back

    def test_all_four_combinations_and_switched_with_the_ring_open(self):
        self.make(digits_choose_layer=True)
        self.mode("a")
        for esc, digits in ((True, True), (False, True), (True, False), (False, False), (True, True)):
            self.ctl.apply_settings(hud.HudSettings(delay_ms=0, esc_closes=esc, digits_choose_layer=digits))
            self.assertEqual((self.keys.held, self.keys.digits), (esc, 8 if digits else 0), (esc, digits))

    def test_given_back_on_pause_stop_and_unplugging(self):
        self.make(digits_choose_layer=True, esc_closes=False)
        self.mode("a")
        self.assertEqual(self.keys.digits, 8)
        self.ctl.pause(10)  # Kloopy's training uses the keys itself
        self.assertEqual(self.keys.digits, 0)
        self.ctl._pause_until = 0.0
        self.ctl._pause_over()
        self.mode("a", on=False)
        self.mode("a")
        self.assertEqual(self.keys.digits, 8)
        self.ctl._drop("a", Exception("unplugged"))
        self.assertEqual(self.keys.digits, 0)
        self.mode("b")
        self.ctl.stop()
        self.assertEqual(self.keys.digits, 0)

    def test_another_trackball_takes_the_ring_and_its_layers_count(self):
        self.make(digits_choose_layer=True, esc_closes=False)
        self.layers("b", 3)
        self.mode("a")
        self.assertEqual(self.keys.digits, 8)
        dev = self.devs["b"]
        dev.simulate_gesture([(20, 0, 255)], fired=0)  # b's button held: b takes the ring
        dev._events.pop()
        self.deliver("b")
        self.assertEqual(self.keys.digits, 0)  # not for the short ring of a held button
        self.mode("a", on=False)
        dev._emit(hud.EVT_GESTURE_END, bytes([0, 0, 0]))
        self.deliver("b")
        self.ctl._active = None
        self.mode("b")
        self.assertEqual(self.keys.digits, 3)  # b's ring: its three layers


class PressTests(_Base, unittest.TestCase):
    def setUp(self):
        self.make(digits_choose_layer=True)
        self.mode("a")
        self.link = self.ctl.links["a"]

    def test_a_key_switches_that_trackball_and_the_ring_shows_it(self):
        self.ctl.digit_pressed(3)
        self.assertEqual(self.devs["a"].active_layer, 3)
        self.assertEqual(self.devs["b"].active_layer, 0)
        self.assertEqual(self.link.active_layer, 3)
        self.assertEqual(self.ctl._held_layer, 3)
        self.deliver("a")  # the firmware ended the gestures with the switch
        self.assertIsNone(self.ctl._held)
        self.assertEqual((self.keys.held, self.keys.digits), (False, 0))  # typing works again

    def test_the_ring_stays_on_a_layer_that_makes_the_gestures(self):
        from kloopy.custom_channel import CustomChannelClient, MoreSettings
        dev = self.devs["a"]
        dev.more_settings = True
        CustomChannelClient(dev.xfer).write_more(MoreSettings(gesture_layers=[4]))
        self.ctl.digit_pressed(4)
        self.deliver("a")
        self.assertIs(self.ctl._held, self.link)
        self.ctl.digit_pressed(0)
        self.deliver("a")
        self.assertIsNone(self.ctl._held)

    def test_a_waiting_switch_by_program_doesnt_undo_the_key(self):
        self.ctl.app_rules = AppRules(apps={"vlc": 2}, otherwise=0, delay_ms=0)
        self.ctl.app_in_front(("vlc",))  # the user's ring is open on a: only b switches now
        self.assertEqual([self.devs[k].active_layer for k in "ab"], [0, 2])
        self.ctl.digit_pressed(5)
        self.deliver("a")  # the ring closes: what waited for that is out of date
        self.assertIsNone(self.ctl._held)
        self.assertEqual([self.devs[k].active_layer for k in "ab"], [5, 2])

    def test_a_layer_it_doesnt_have_does_nothing(self):
        self.layers("a", 4)
        self.ctl.digit_pressed(6)
        self.assertEqual(self.devs["a"].active_layer, 0)

    def test_chosen_by_hand_for_switching_by_program(self):
        self.mode("a", on=False)  # switching by program waits while a ring is held open
        self.ctl.app_rules = AppRules(apps={"vlc": 2}, otherwise=0, delay_ms=0)
        self.ctl.app_in_front(("vlc",))
        self.assertEqual(self.devs["a"].active_layer, 2)
        self.ctl._app_switched_at.clear()  # later: a mode the user starts, not one the switch started
        self.mode("a")
        self.assertIs(self.ctl._held, self.link)
        self.ctl.digit_pressed(5)  # chosen with a key
        self.mode("a", on=False)
        self.ctl.app_in_front(("firefox",))  # no rule: the guide doesn't take it back
        self.assertEqual(self.devs["a"].active_layer, 5)
        self.ctl.app_in_front(("vlc",))  # the next program with a rule applies as usual
        self.assertEqual(self.devs["a"].active_layer, 2)

    def test_a_press_meanwhile_and_a_failure_dont_block(self):
        from tests.test_hud_apps import FakeReader
        reader = FakeReader()
        self.ctl.readers["a"] = reader  # as if a reader thread owned it
        self.addCleanup(self.ctl.readers.pop, "a", None)

        def run_next(fail=False):
            command = reader.commands.pop(0)
            token = min(t for (k, t) in self.ctl._commands if k == "a")
            if fail:
                ok, text = False, "gone"
            else:
                ok, text = command(self.link)
            self.ctl._on_reader_done("a", token, ok, text)

        self.ctl.digit_pressed(1)
        self.ctl.digit_pressed(2)  # while the first is under way: kept
        self.assertEqual(len(reader.commands), 1)
        run_next(fail=True)  # the first failed
        self.assertEqual(len(reader.commands), 1)  # the kept one goes now
        run_next()
        self.assertEqual(self.devs["a"].active_layer, 2)
        self.ctl.digit_pressed(4)  # and later ones still work
        run_next()
        self.assertEqual(self.devs["a"].active_layer, 4)

    def test_a_kept_press_isnt_for_another_trackballs_ring(self):
        self.ctl._digit_busy = True
        self.ctl.digit_pressed(3)  # meant for a
        self.mode("a", on=False)
        self.mode("b")
        self.ctl._on_digit_done("a", 1, True, "")
        self.assertEqual((self.devs["b"].active_layer, self.ctl._digit_busy), (0, False))

    def test_the_same_key_again_after_a_failure(self):
        self.ctl._digit_busy = True
        self.ctl.digit_pressed(3)
        self.ctl._on_digit_done("a", 3, False, "no answer")
        self.assertEqual(self.devs["a"].active_layer, 3)

    def test_settings(self):
        self.assertFalse(hud.HudSettings().digits_choose_layer)
        self.assertTrue(hud.HudSettings.from_dict({"digits_choose_layer": True}).digits_choose_layer)


class KWinScriptTests(unittest.TestCase):
    def test_plain_number_keys_with_session_names(self):
        text = hud_esc.script_text("org.kloopy.HudEsc.p1", ":1.2", esc=False, digits=3)
        self.assertNotIn('"Escape"', text)
        for n in range(3):
            self.assertIn(f'registerShortcut("_k_session:kloopy-hud-layer-{n}", "Kloopy gesture guide: layer {n}", "{n}"',
                          text)
        self.assertNotIn("kloopy-hud-layer-3", text)
        self.assertNotIn("Ctrl", text)  # plain keys only
        self.assertIn("NameHasOwner", text)  # the same watchdog

    def test_take_rewrites_the_script_when_the_set_changes(self):
        from PyQt6.QtCore import QObject, QTimer
        k = hud_esc.KWinEscKey.__new__(hud_esc.KWinEscKey)
        QObject.__init__(k)
        self.addCleanup(k.deleteLater)
        k.ok, k.held, k.digits, k.service = True, False, 0, "org.kloopy.HudEsc.p1"
        k._bus = mock.Mock(baseService=lambda: ":1.2")
        k._kwin = mock.Mock()
        k._reload = QTimer(k)
        written = []
        k._write_script = lambda text: written.append(text) or Path("/x/hud_esc.js")
        k.take(True, 0)
        k.take(True, 4)
        k.take(True, 4)  # the same: nothing
        k.take(False, 2)
        self.assertEqual(len(written), 3)
        self.assertIn("kloopy-hud-layer-3", written[1])
        self.assertNotIn("Escape", written[2])
        got = []
        k.digit.connect(got.append)
        k.deliver_digit(1)
        k.deliver_digit(5)  # not held
        self.assertEqual(got, [1])
        k.take(False, 0)
        k._kwin.call.assert_called_with("unloadScript", hud_esc.PLUGIN)  # all given back


    def test_no_script_no_keys(self):
        from PyQt6.QtCore import QObject, QTimer
        k = hud_esc.KWinEscKey.__new__(hud_esc.KWinEscKey)
        QObject.__init__(k)
        self.addCleanup(k.deleteLater)
        k.ok, k.held, k.digits, k.service = True, False, 0, "org.kloopy.HudEsc.p1"
        k._bus, k._kwin, k._reload = mock.Mock(baseService=lambda: ":1.2"), mock.Mock(), QTimer(k)
        k._write_script = mock.Mock(side_effect=OSError("disk full"))
        with self.assertLogs("kloopy.hud", "WARNING"):
            k.take(True, 4)
        self.assertEqual((k.held, k.digits, k._reload.isActive()), (False, 0, False))


class WindowsTests(unittest.TestCase):
    def test_keys_pressed_quickly_all_count(self):
        from kloopy import win_esc as we
        k = we.WinEscKey(mock.Mock(take=lambda: True, take_digit=lambda n: True))
        self.addCleanup(k.stop)
        k.take(True, 3)
        got = []
        k.digit.connect(got.append)
        k.pressed.connect(lambda: got.append("esc"))
        for key in (0, 2, "esc"):
            k._told(key)
        app.processEvents()
        self.assertEqual(got, [0, 2, "esc"])

    def test_keys_by_position_and_the_number_pad(self):
        from kloopy import win_esc as we

        class Keys:
            def __init__(self):
                self.taken, self.calls = set(), []

            def take(self):
                return True

            def give_back(self):
                pass

            def take_digit(self, n):
                self.taken.add(n)
                return True

            def give_back_digit(self, n):
                self.taken.discard(n)

        keys = Keys()
        k = we.WinEscKey(keys)
        self.addCleanup(k.stop)
        k.take(False, 3)
        self.assertEqual((k.held, keys.taken), (False, {0, 1, 2}))
        k.take(True, 2)
        self.assertEqual((k.held, keys.taken), (True, {0, 1}))
        self.assertEqual([we.key_of(i) for i in (we.HOTKEY_ID, we.DIGIT_ID + 1, we.NUMPAD_ID + 1, 0x1234)],
                         ["esc", 1, 1, None])
        got = []
        k.digit.connect(got.append)
        k._told(1)
        k._told(7)  # not held
        app.processEvents()
        self.assertEqual(got, [1])
        k.take(False, 0)
        self.assertEqual((k.held, keys.taken), (False, set()))

    def test_registered_plain_top_row_and_pad(self):
        from kloopy import win_esc as we
        keys = we.WindowsKeys.__new__(we.WindowsKeys)
        calls = []
        keys._register = lambda hwnd, hid, mods, vk: calls.append((hid, mods, vk)) or True
        keys._unregister = lambda hwnd, hid: True
        keys.take_digit(2)
        self.assertEqual(calls, [(we.DIGIT_ID + 2, we.MOD_NOREPEAT, 0x32), (we.NUMPAD_ID + 2, we.MOD_NOREPEAT, 0x62)])


class MacTests(unittest.TestCase):
    def key(self):
        from kloopy.mac_esc import MacEscKey
        lib = mock.Mock()
        lib.InstallEventHandler.return_value = 0
        lib.RegisterEventHotKey.return_value = 0
        return MacEscKey(lib), lib

    def test_keys_by_position_and_the_keypad_plain(self):
        from kloopy import mac_esc as me
        k, lib = self.key()
        k.take(False, 2)
        codes = [(c.args[0], c.args[1], c.args[2].id) for c in lib.RegisterEventHotKey.call_args_list]
        self.assertEqual(codes, [(me.TOP_ROW[0], 0, me.DIGIT_ID), (me.KEYPAD[0], 0, me.KEYPAD_ID),
                                 (me.TOP_ROW[1], 0, me.DIGIT_ID + 1), (me.KEYPAD[1], 0, me.KEYPAD_ID + 1)])
        self.assertEqual(k.digits, 2)
        k.take(False, 1)
        self.assertEqual(lib.UnregisterEventHotKey.call_count, 2)  # key 1 and keypad 1 back
        self.assertEqual([me.key_of(i) for i in (me.ESC_ID, me.DIGIT_ID + 1, me.KEYPAD_ID, 99)], ["esc", 1, 0, None])

    def test_the_handler_tells_which_key(self):
        from kloopy import mac_esc as me
        k, lib = self.key()
        k.take(True, 3)
        ids = [me.DIGIT_ID + 2, me.DIGIT_ID, me.KEYPAD_ID, me.ESC_ID]

        def get_param(event, name, kind, actual, size, out_size, data):
            data._obj.signature, data._obj.id = me.SIGNATURE, ids.pop(0)
            return 0
        lib.GetEventParameter.side_effect = get_param
        got = []
        k.digit.connect(got.append)
        k.pressed.connect(lambda: got.append("esc"))
        for _ in range(4):
            k._on_hot_key(None, 1, None)
        spin_until(lambda: len(got) >= 4)
        self.assertEqual(got, [2, 0, 0, "esc"])  # key 0 is layer 0, not Esc


if __name__ == "__main__":
    unittest.main()
