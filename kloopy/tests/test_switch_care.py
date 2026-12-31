"""Switching between systems and keyboard layouts: what must come back, and what must be asked first."""

import copy
import os
import random
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from tests_support import qt_app  # noqa: E402
from PyQt6.QtWidgets import QMessageBox

from kloopy import convert_system as cs, key_layouts, system_offer, system_switch as sw
from kloopy.custom_channel import MOD_LALT, MOD_LGUI, CustomChannelClient, CustomFwConfig, LongFlicks, MoreSettings
from kloopy.devices import MODELS_BY_ID
from kloopy.handedness import left_layer_to_base
from kloopy.hid_device import HidDeviceError, MockPloopyDevice
from kloopy.keyboard_layouts import without_key
from kloopy.keycodes import QK_TO, parse_keycode, set_action_names
from kloopy.macros import MacroSlot, MacroStep
from kloopy.main_window import MainWindow
from kloopy.profiles import Profile, ProfileStore

L, W, M = cs.LINUX, cs.WINDOWS, cs.MACOS
YES, NO, CANCEL = (getattr(QMessageBox.StandardButton, b) for b in ("Yes", "No", "Cancel"))


def key(text):
    return parse_keycode(text)


def setup(*keys):
    row = [key(k) for k in keys]
    cfg = CustomFwConfig(more=MoreSettings(), long=LongFlicks())
    return Profile("p", [row + [1] * (8 - len(row))] + [[1] * 8 for _ in range(7)], [f"L{i}" for i in range(8)],
                   custom_config=cfg)


class SwitchTests(unittest.TestCase):
    def there_and_back(self, mine, here, other):
        """Set up `here`, switched on the other computer without changing a thing, and switched back."""
        at_home, away = sw.Memory(), sw.Memory()
        sw.note_own(at_home, mine)
        res = sw.switch_setup(mine, here, other, away)
        return sw.switch_setup(res.profile, other, here, at_home)

    def test_shortcuts_that_were_left_alone_come_back(self):
        mine = setup("LGUI(KC_V)", "LGUI(KC_LEFT)", "LGUI(KC_UP)", "LCTL(KC_C)", "LALT(KC_F4)")
        for other in (M, W):
            back = self.there_and_back(mine, L, other)
            self.assertEqual(back.profile.keymap, mine.keymap, other)
            self.assertEqual(back.of(cs.CHECK), [])

    def test_random_setups_come_back(self):
        rnd = random.Random(8)
        for here, other in ((L, M), (L, W), (W, M), (W, L), (M, L), (M, W)):
            codes = [k for a in cs.ACTIONS for k in a.keys[here]]
            for _ in range(15):
                mine = setup()
                mine.keymap = [[rnd.choice(codes) for _c in range(8)] for _l in range(8)]
                self.assertEqual(self.there_and_back(mine, here, other).profile.keymap, mine.keymap)

    def test_the_window_switchers_key_comes_back(self):
        for mods in (MOD_LALT, MOD_LGUI):
            mine = setup("LCTL(KC_C)")
            mine.custom_config.extras.taskswitch_mods = mods
            self.assertEqual(self.there_and_back(mine, L, M).profile.custom_config.extras.taskswitch_mods, mods)

    def test_split_between_two_other_systems(self):
        p = setup("LCTL(KC_C)", "LCTL(KC_V)")
        self.assertIsNone(sw.system_of(p))
        self.assertIsNone(sw.system_of(p, L))
        self.assertIn(sw.system_of(p, M), (L, W))

    def test_a_key_that_means_something_there_is_asked_about(self):
        code = key("LCTL(KC_Q)")
        self.assertFalse([a for a in cs.ACTIONS if code in a.keys[W]])
        self.assertTrue([a for a in cs.ACTIONS if code in a.keys[L]])
        self.assertEqual(cs.convert_key(code, W, L).status, cs.CHECK)


class PlacesTests(unittest.TestCase):
    def test_one_layer_takes_its_long_flicks(self):
        p = setup("LCTL(KC_C)")
        p.custom_config.long.keys[0][2] = key("LCTL(KC_V)")
        p.custom_config.long.keys[3][4] = 0x0004
        new = cs.convert_layer(p, 0, 3, L, M).profile.custom_config.long.keys
        self.assertEqual(new[3], [0, 0, key("LGUI(KC_V)")] + [0] * 5)
        self.assertEqual(new[0], p.custom_config.long.keys[0])

    def test_a_slot_only_a_drag_or_a_long_flick_runs_isnt_free(self):
        p = setup("MC_0")
        p.macros = [MacroSlot("x", [MacroStep("down", 0xE0), MacroStep("tap", 0x06), MacroStep("up", 0xE0)])] + [
            MacroSlot() for _ in range(3)]
        p.custom_config.extras.drag_action_keys[0] = key("MC_1")
        p.custom_config.long.keys[5][0] = key("MC_2")
        new = cs.convert_layer(p, 0, 3, L, M).profile
        self.assertEqual(new.keymap[3][0], key("MC_3"))

    def test_the_old_left_layer_moves_with_everything(self):
        p, cfg = setup(), None
        cfg = p.custom_config
        cfg.hardware.left_handed = True
        cfg.long.keys[1][3] = 0x0004
        cfg.taphold[0].hold = cfg.extras.drag_action_keys[1] = cfg.long.keys[4][0] = QK_TO | 1
        left_layer_to_base(p)
        self.assertEqual((cfg.long.keys[0][3], cfg.long.keys[1]), (0x0004, [0] * 8))
        self.assertEqual((cfg.taphold[0].hold, cfg.extras.drag_action_keys[1], cfg.long.keys[4][0]), (QK_TO,) * 3)


class WindowTests(unittest.TestCase):
    def setUp(self):
        qt_app()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(set_action_names, {})
        self.asked, self.answer, self.warned = [], YES, []

        def question(*args, **_kw):
            self.asked.append(args[2])
            return self.answer
        for name, box in (("question", question), ("warning", lambda *a, **_k: self.warned.append(a[2]))):
            patcher = mock.patch.object(QMessageBox, name, box)
            patcher.start()
            self.addCleanup(patcher.stop)
        base = mock.patch.object(key_layouts, "_path", lambda _base=None: Path(tmp.name) / "key_layouts.json")
        base.start()
        self.addCleanup(base.stop)
        self.dev = MockPloopyDevice(model=MODELS_BY_ID["aplus"])
        self.win = MainWindow(device=self.dev, store=ProfileStore(base_dir=Path(tmp.name)))
        self.win._serial = "SERIAL"
        self.win._real_device = lambda: self.dev
        self.win._look_up_serial = lambda: "SERIAL"

        def close():
            if self.win._preview is not None:
                self.win._leave_preview()
            with mock.patch.object(self.win, "_confirm_unsaved", return_value=True):
                self.win.close()
            self.win.deleteLater()
        self.addCleanup(close)

    def test_the_layout_is_asked_for_first(self):
        self.win._write_single_keycode(0, 0, key("LCTL(KC_Z)"))
        with mock.patch.object(system_offer, "detect", return_value="de"), \
                mock.patch.object(self.win, "choose_key_layout", return_value=True) as choose:
            self.assertTrue(self.win._layout_known())
            choose.assert_called_once_with("de")
            self.answer = CANCEL
            self.assertFalse(self.win._layout_known())
            self.answer = NO
            self.assertTrue(self.win._layout_known())
            self.assertEqual(key_layouts.chosen("SERIAL"), "us")
            self.assertTrue(self.win._layout_known())
        self.assertEqual(len(self.asked), 3)

    def test_it_isnt_where_it_makes_no_difference(self):
        with mock.patch.object(system_offer, "detect", return_value="us"):
            self.assertTrue(self.win._layout_known())
        self.assertEqual(self.asked, [])

    def test_names_go_along_and_undo_forgets_the_choice(self):
        redo, undo = key("LCTL(KC_Y)"), key("LCTL(KC_Z)")
        self.win._write_single_keycode(0, 0, redo)
        self.win._save_action_names({redo: "My undo"})
        self.win._save_layer_action_names({0: {redo: "Here"}})
        self.assertTrue(self.win._set_key_layout("de", write=False))
        self.assertEqual(self.win.keymap[0][0], undo)
        self.assertEqual(self.win.layer_action_names[0], {undo: "Here"})
        from kloopy.macros import load_action_names
        self.assertEqual(load_action_names(self.win.store.base_dir), {redo: "My undo", undo: "My undo"})
        self.win._undo()
        self.assertEqual(self.win.keymap[0][0], redo)
        self.assertEqual(self.win.layer_action_names[0], {redo: "Here"})
        self.assertIsNone(key_layouts.chosen("SERIAL"))

    def test_signs_without_a_key_are_named(self):
        self.assertEqual(without_key("us"), [])
        self.assertIn(0x2D, without_key("fr"))
        self.assertNotIn(0x2D, without_key("de"))
        self.win._write_single_keycode(0, 0, key("LCTL(KC_MINS)"))
        said = []
        with mock.patch.object(self.win, "_report", lambda msg, *_a, **_k: said.append(msg)):
            self.assertTrue(self.win._set_key_layout("fr", write=True))
        self.assertTrue(any("Not reliable" in s for s in said), said)

    def test_a_switch_that_stopped_halfway(self):
        self.win._write_single_keycode(0, 0, key("LCTL(KC_C)"))
        before = self.win._snapshot()
        res = cs.convert_setup(before.profile, L, M)
        res.profile.custom_config.gestures.threshold = 99
        steps = len(self.win._undo_stack)
        with mock.patch.object(CustomChannelClient, "write_all", side_effect=HidDeviceError("cable out")), \
                mock.patch.object(self.win, "_remember_setup") as remember:
            self.assertFalse(self.win._write_switched(before, res, system_offer.Choice(L, M), Path("switched.json")))
            remember.assert_not_called()
        self.assertTrue(any("Undo brings the old ones back" in w for w in self.warned), self.warned)
        self.assertEqual(len(self.win._undo_stack), steps + 1)
        self.win._undo()
        self.assertEqual(self.win.keymap[0][0], key("LCTL(KC_C)"))


if __name__ == "__main__":
    unittest.main()
