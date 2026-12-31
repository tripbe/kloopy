"""One click to this computer's shortcuts, and back (no window, no trackball)."""

import copy
import tempfile
import unittest
from pathlib import Path

import safe_env  # noqa: E402,F401  before kloopy
from test_convert_system import L, M, W, setup

from kloopy import convert_system as c
from kloopy import system_switch as sw
from kloopy.keycodes import QK_MACRO, parse_keycode as k
from kloopy.macro_presets import launch_steps
from kloopy.macros import MacroSlot

TOP, WIN_TOP, SCRIPT = k("LGUI(KC_UP)"), k("LGUI(LALT(KC_UP))"), k("LSFT(KC_F12)")


def kde():
    p = setup()
    p.keymap[0][:5] = [k("LGUI(KC_W)"), k("LGUI(KC_PGUP)"), TOP, SCRIPT, QK_MACRO]
    p.keymap[1][0] = k("LCTL(KC_C)")
    p.macros[0] = MacroSlot("Editor", launch_steps("kate", L))
    return p


def left(res):
    return [(e.kind, e.index) for e in res.of(c.CHECK)]


class SystemTests(unittest.TestCase):
    def test_which_system(self):
        p = kde()
        self.assertEqual(sw.system_of(p), L)
        self.assertEqual(sw.system_of(c.convert_setup(p, L, W).profile), W)
        self.assertEqual(sw.system_of(c.convert_setup(p, L, M).profile), M)

    def test_kde_or_gnome(self):
        def likely(*keys):
            setup = kde()
            setup.keymap = [[k(key) for key in keys]]
            setup.macros = []
            setup.custom_config = None
            return sw.likely_systems(setup)
        self.assertEqual(likely("LGUI(KC_W)", "LGUI(KC_PGUP)"), [L])
        self.assertEqual(likely("LGUI(KC_H)", "LGUI(KC_PGUP)", "LGUI(KC_UP)"), [c.GNOME])
        self.assertEqual(likely("KC_LGUI"), [])
        self.assertEqual(likely("LALT(KC_GRV)", "LCTL(KC_Q)"), [L, c.GNOME])  # both have them
        self.assertEqual(likely("LGUI(KC_COMM)", "LGUI(LALT(KC_UP))", "LGUI(KC_LEFT)"), [W])

    def test_nothing_to_go_by(self):
        p = setup()
        self.assertIsNone(sw.system_of(p))
        p.keymap[0][:2] = [k("KC_BTN1"), k("LGUI(KC_LEFT)")]  # tiling alike on Linux and Windows
        self.assertIsNone(sw.system_of(p))


class SwitchTests(unittest.TestCase):
    def setUp(self):
        self.linux, self.windows = sw.Memory(), sw.Memory()  # two computers
        self.kde = kde()
        sw.note_own(self.linux, self.kde)

    def to_windows(self):
        """The first time: the user answers what is open."""
        res = sw.switch_setup(self.kde, L, W, self.windows)
        self.first = left(res)
        done = copy.deepcopy(res.profile)
        done.keymap[0][2] = WIN_TOP
        done.keymap[0][3] = k("LCA(KC_F12)")  # his script has another shortcut there
        done.macros[0] = MacroSlot("Editor", launch_steps("notepad", W))
        sw.learn(self.windows, self.kde, done, res.entries)
        return done

    def test_asks_only_once(self):
        done = self.to_windows()
        self.assertEqual(self.first, [("button", 2), ("macro", 0)])
        res = sw.switch_setup(self.kde, L, W, self.windows)
        self.assertEqual(left(res), [])
        self.assertEqual(res.profile.keymap, done.keymap)
        self.assertEqual(res.profile.macros[0].steps, done.macros[0].steps)
        self.assertEqual(self.kde.keymap, kde().keymap)  # the original stays

    def test_back_as_it_was(self):
        done = self.to_windows()
        res = sw.switch_setup(done, W, L, self.linux)
        # Linux never saw Ctrl+Alt+F12 or "notepad", so it can't know those two
        self.assertEqual(left(res), [("button", 3), ("macro", 0)])
        self.assertEqual(res.profile.keymap[0][:3], self.kde.keymap[0][:3])
        sw.learn(self.linux, done, self.kde, res.entries)
        again = sw.switch_setup(done, W, L, self.linux)
        self.assertEqual((left(again), again.profile.keymap), ([], self.kde.keymap))
        self.assertEqual(again.profile.macros[0].steps, self.kde.macros[0].steps)

    def test_changed_on_the_other_computer(self):
        self.to_windows()
        self.kde.keymap[0][2] = k("LGUI(KC_PGUP)")
        self.kde.keymap[2][1] = TOP  # a new place, never answered
        res = sw.switch_setup(self.kde, L, W, self.windows)
        self.assertEqual(res.profile.keymap[0][2], k("LGUI(KC_UP)"))
        self.assertEqual(left(res), [("button", 1)])

    def test_is_own(self):
        self.assertTrue(sw.is_own(self.kde, self.linux))
        self.assertFalse(sw.is_own(self.to_windows(), self.linux))
        self.assertFalse(sw.is_own(self.kde, sw.Memory()))

    def test_names_go_along(self):
        self.kde.action_names[TOP] = "Up you go"
        self.to_windows()
        res = sw.switch_setup(self.kde, L, W, self.windows)
        self.assertEqual(res.profile.action_names[WIN_TOP], "Up you go")

    def test_file(self):
        self.to_windows()
        with tempfile.TemporaryDirectory() as tmp:
            store = sw.SystemSetups(Path(tmp))
            self.assertEqual(store.get("aplus", "A1"), sw.Memory())
            self.assertTrue(store.set("aplus", self.windows, "A1"))
            self.assertTrue(store.set("aplus", self.linux, "B2"))
            self.assertEqual([p.name for p in Path(tmp).iterdir()], [sw.FILE])
            self.assertEqual(left(sw.switch_setup(self.kde, L, W, store.get("aplus", "A1"))), [])
            self.assertEqual(store.get("aplus", "B2"), self.linux)
            for broken in ("[]", "{", '{"A1": 5}', '{"A1": {"own": [], "pairs": {"button:0:2:": 5}}}'):
                (Path(tmp) / sw.FILE).write_text(broken, encoding="utf-8")
                self.assertEqual(store.get("aplus", "A1"), sw.Memory(), broken)

    def test_a_broken_macro_in_the_file(self):
        self.windows.pairs["macro:-1:0:"] = [[sw._plain(self.kde.macros[0].steps), [{"kind": "nonsense"}]]]
        res = sw.switch_setup(self.kde, L, W, self.windows)
        self.assertIn(("macro", 0), left(res))


if __name__ == "__main__":
    unittest.main()
