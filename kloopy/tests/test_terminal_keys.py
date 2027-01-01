"""Safe shortcuts in a terminal: the list the guide gives the trackball, when, and what it says."""

import re
import sys
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

import safe_env  # noqa: F401  before kloopy

from kloopy import custom_channel as cc, hud, hud_apps, terminal_keys as tk
from kloopy.hud_apps import AppRules

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.test_hud import setUpModule, spin_until, tearDownModule  # noqa: E402,F401
from tests.test_hud_apps import ControllerTests  # noqa: E402

FIRMWARE = Path(__file__).resolve().parents[2] / "firmware" / "common"
CTRL_C, CTRL_X, CTRL_Z = 0x0106, 0x011B, 0x011D
KONSOLE = ("org.kde.konsole", "konsole")


class ListTests(unittest.TestCase):
    def test_same_as_the_firmware(self):
        text = (FIRMWARE / "pk_terminal.h").read_text() + (FIRMWARE / "ploopy_kde.h").read_text()
        for name, value in (("PK_CAP4_TERMINAL", cc.CAP4_TERMINAL), ("PK_TERM_MAX_LEASE_S", cc.TERMINAL_MAX_LEASE_S),
                            ("PK_TERM_SWAPS", cc.TERMINAL_SWAPS), ("PK_TERM_BLOCKS", cc.TERMINAL_BLOCKS)):
            self.assertEqual(int(re.search(rf"#define {name} (\w+)", text).group(1), 0), value, name)
        self.assertIn(f"VAL_TERMINAL     = 0x{cc.VAL_TERMINAL:02X}", text)
        self.assertIn(f"PK_EVT_HELD_BACK     = 0x{cc.EVT_HELD_BACK:02X}", (FIRMWARE / "pk_events.h").read_text())

    def test_build_option(self):
        from kloopy import firmware_builder as fb, firmware_manager as fm, firmware_variants as fv
        self.assertIs(fb.OPTIONS_BY_KEY["terminal"].default, False)
        self.assertIn("#define PK_OPT_TERMINAL 1", fb.render_header({"terminal": True}))
        ids = [fm.Recipe("r", "nano2", "kloopy", o).recipe_id for o in ({}, {"terminal": False}, {"terminal": True})]
        self.assertEqual(ids[0], ids[1])  # existing recipes keep their fingerprint
        self.assertNotEqual(ids[0], ids[2])
        for v in fv.load_variants():  # none of the ready-made firmware
            self.assertFalse(v.options.get("terminal"), v.id)

    def test_names_fit_their_keys(self):
        from kloopy.keycodes import parse_keycode
        self.assertEqual([tk.name_of(i) for i in range(len(tk.BLOCKED))],
                         [f"Ctrl+{k}" for k in "XZDSW"])
        self.assertEqual(list(tk.BLOCKED), [parse_keycode(f"LCTL(KC_{k})") for k in "XZDSW"])
        self.assertEqual(tk.name_of(200), "This shortcut")

    def test_copy_on_each_system(self):
        with mock.patch.object(tk.platform_support, "IS_MACOS", False):
            self.assertEqual(tk.swaps(), [(CTRL_C, 0x0306), (0x0119, 0x0319)])
        with mock.patch.object(tk.platform_support, "IS_MACOS", True):
            self.assertEqual(tk.swaps(), [(CTRL_C, 0x0806), (0x0119, 0x0819)])

    def test_which_programs(self):
        self.assertTrue(all(i == i.lower() and hud_apps._ID_RE.fullmatch(i) for i in tk.KNOWN))
        rules = hud_apps.rules_from_dict({"safe_keys": True, "terminals": ["My.Term", "../x", 3]})
        self.assertEqual(rules.terminals, ("my.term",))
        self.assertTrue(rules.protects(KONSOLE) and rules.protects(("MY.term",)))
        self.assertFalse(rules.protects(("firefox",)) or rules.protects(()))
        self.assertFalse(replace(rules, safe_keys=False).protects(KONSOLE))
        self.assertTrue(rules.wanted and not rules.switches)
        for shell in ("windowsterminal", "cmd", "powershell", "mintty", "bash"):  # as Windows 11 reported them
            self.assertTrue(rules.protects((shell,)), shell)
        self.assertFalse(AppRules().safe_keys)  # off until the user wants it


class GuideTests(unittest.TestCase):
    def setUp(self):
        ControllerTests.setUp(self)
        self.dev.terminal_supported = True
        self.link.telemetry = self.link.client.probe_telemetry()
        self.shown = []
        self.ctl._show_message = lambda text, color, ms, link=None: self.shown.append(text)
        self.ctl.app_rules = AppRules(apps={}, safe_keys=True)

    def deliver(self):
        for ev in self.link.poll():
            self.ctl.handle(self.link, ev)

    def test_only_while_a_terminal_is_in_front(self):
        self.assertEqual(self.dev.simulate_tap(CTRL_C), CTRL_C)
        self.ctl.app_in_front(KONSOLE)
        self.assertEqual([self.dev.simulate_tap(c) for c in (CTRL_C, CTRL_X, 0x0006)], [tk.swaps()[0][1], 0, 0x0006])
        self.assertTrue(self.ctl._terminal_renew.isActive())
        self.assertLess(hud.RENEW_MS, hud.LEASE_S * 1000 / 2)
        self.ctl.app_in_front(("firefox",))
        self.assertIsNone(self.dev.terminal)  # at once, not when the lease is over
        self.assertFalse(self.ctl._terminal_renew.isActive())
        self.assertEqual(self.dev.active_layer, 0)

    def test_together_with_a_layer(self):
        self.ctl.app_rules = AppRules(apps={"org.kde.konsole": 2}, safe_keys=True, delay_ms=0)
        self.ctl.app_in_front(KONSOLE)
        self.assertEqual((self.dev.active_layer, self.dev.simulate_tap(CTRL_X)), (2, 0))

    def test_a_german_keyboard_has_z_elsewhere(self):
        self.dev.key_layout = "de"
        self.ctl.app_in_front(KONSOLE)
        self.assertEqual(self.dev.simulate_tap(0x011C), 0)  # its Ctrl+Z is stored as Ctrl+Y
        self.assertEqual(self.dev.simulate_tap(CTRL_Z), CTRL_Z)

    def test_a_trackball_connected_later(self):
        self.ctl.app_in_front(KONSOLE)
        self.dev.terminal = None
        del self.ctl.links["mock"]
        self.ctl.scan()
        self.assertIsNotNone(self.dev.terminal)

    def test_ends_with_the_guide_a_pause_and_the_setting(self):
        for end in (lambda: self.ctl.stop(), lambda: self.ctl.set_suspended(True)):
            self.ctl.app_in_front(KONSOLE)
            self.assertIsNotNone(self.dev.terminal)
            end()
            self.assertIsNone(self.dev.terminal)
            self.dev.connected = True
            self.ctl.suspended = False
            self.ctl.start()
            self.link = self.ctl.links["mock"]
            self.ctl.app_in_front(())
        self.ctl.app_in_front(KONSOLE)
        self.assertIsNotNone(self.dev.terminal)
        with mock.patch.object(hud_apps, "read_rules", return_value=AppRules()):
            self.ctl.rules_path = Path("x")
            self.ctl.settings_folder_changed()
        self.assertIsNone(self.dev.terminal)

    def test_older_firmware_is_not_asked(self):
        self.dev.terminal_supported = False
        self.link.telemetry = self.link.client.probe_telemetry()
        self.assertFalse(self.link.telemetry.has_terminal)
        with mock.patch.object(self.link.client, "protect_terminal") as asked:
            self.ctl.app_in_front(KONSOLE)
        asked.assert_not_called()

    def test_without_the_guide_on_the_screen(self):
        from kloopy.hud_settings import HudSettings
        real = self.ctl._open_devices

        def quiet(known, quiet=False):
            links = real(known)
            for link in links:
                link.quiet = quiet
            return links
        self.ctl._open_devices = quiet
        self.ctl._running = True
        self.ctl.apply_settings(HudSettings(enabled=False))
        self.assertTrue(self.ctl.wanted and self.ctl._quiet)
        self.ctl.app_in_front(KONSOLE)
        self.assertIsNotNone(self.dev.terminal)

    def test_says_what_was_not_sent(self):
        self.ctl.app_in_front(KONSOLE)
        self.dev.simulate_tap(CTRL_X)
        self.deliver()
        self.assertEqual(self.shown, ["Ctrl+X isn't sent in a terminal"])

    def test_after_a_gesture_and_without_naming_its_action(self):
        self.ctl.settings.action_message = True
        self.ctl.app_in_front(KONSOLE)
        self.dev.simulate_gesture([(60, 0, 0)], fired=0)
        end = self.dev._events.pop()
        self.deliver()
        self.dev.simulate_tap(CTRL_Z)
        self.deliver()
        self.assertEqual(self.shown, [])  # the ring is still there
        self.dev._events.append(end)
        with mock.patch.object(self.ring, "show_message") as action:
            self.deliver()
        action.assert_not_called()
        self.assertTrue(spin_until(lambda: self.shown, 4000))
        self.assertEqual(self.shown, ["Ctrl+Z isn't sent in a terminal"])

    def test_in_a_ring_held_open(self):
        self.ctl.app_in_front(KONSOLE)
        self.dev.simulate_auto_gestures(1)
        self.deliver()
        self.assertIsNotNone(self.ctl._held)
        with mock.patch.object(self.ring, "set_hint") as hint:
            self.dev.simulate_tap(CTRL_X)
            self.deliver()
            hint.assert_called_with(("Ctrl+X isn't sent", "in a terminal"))
            self.ctl._held_back_over()
            self.assertNotIn("Ctrl+X", str(hint.call_args))
        self.assertEqual(self.shown, [])

    def test_the_list_must_be_valid(self):
        client = self.link.client
        self.assertEqual(client.protect_terminal(99, tk.swaps(), list(tk.BLOCKED)), cc.TERMINAL_MAX_LEASE_S)
        with self.assertRaises(ValueError):
            client.protect_terminal(5, tk.swaps() * 3, [])
        self.assertEqual(client.protect_terminal(5, [(0x0006, CTRL_C)], []), 0)  # a letter


if __name__ == "__main__":
    unittest.main()
