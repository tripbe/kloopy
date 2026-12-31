"""Converting a setup between KDE / Linux, Windows and macOS (no window, no trackball)."""

import copy
import unittest

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import convert_system as c
from kloopy.custom_channel import MOD_LGUI, WHEEL_MODE_CUSTOM_KEYS, CustomFwConfig, TapHoldSlot
from kloopy.devices import MODEL_APLUS, with_gesture_cells
from kloopy.keycodes import mod_tap_keycode, parse_keycode as k
from kloopy.macro_presets import SYSTEM_PRESETS, launch_steps
from kloopy.macros import MacroSlot, MacroStep, steps_for_keycode
from kloopy.profiles import Profile

L, W, M = c.LINUX, c.WINDOWS, c.MACOS


def setup(cells=False, layers=4):
    cols = with_gesture_cells(MODEL_APLUS).cols if cells else MODEL_APLUS.cols
    cfg = CustomFwConfig()
    cfg.taphold = [TapHoldSlot() for _ in range(8)]
    return Profile("Test", [[0] * cols for _ in range(layers)], [f"L{i}" for i in range(layers)],
                   custom_config=cfg, macros=[MacroSlot() for _ in range(4)])


class KeyTests(unittest.TestCase):
    def test_table(self):
        for a in c.ACTIONS:
            for s in c.SYSTEMS:
                for code in a.keys[s]:
                    self.assertEqual(1, sum(code in b.keys[s] for b in c.ACTIONS), (a.name, s, hex(code)))
            self.assertFalse([s for s in a.offer if a.keys[s]], a.name)

    def test_known(self):
        for keys, to, want in (("LGUI(KC_W)", W, "LGUI(KC_TAB)"), ("LCTL(KC_C)", M, "LGUI(KC_C)"),
                               ("LCS(KC_LEFT)", M, "LSA(KC_LEFT)"), ("LCG(KC_LEFT)", M, "LCTL(KC_LEFT)")):
            f = c.convert_key(k(keys), L, to)
            self.assertEqual((c.CONVERTED, k(want)), (f.status, f.code), keys)

    def test_there_and_back(self):
        for keys in ("LCTL(KC_C)", "LGUI(KC_W)", "LCG(KC_LEFT)", "LCTL(KC_LEFT)", "PKC_ZOOM"):
            for to in (W, M):
                there = c.convert_key(k(keys), L, to)
                self.assertEqual(k(keys), c.convert_key(there.code, to, L).code, (keys, to))

    def test_same_everywhere(self):
        for keys in ("MS_BTN1", "KC_MPLY", "PKC_SNIPER", "TG(3)", "KC_A", "LSFT(KC_A)", "KC_TRNS", "QK_MACRO_0"):
            for to in (W, M):
                self.assertEqual(c.UNCHANGED, c.convert_key(k(keys), L, to).status, keys)

    def test_not_guessed(self):
        f = c.convert_key(k("LCTL(KC_K)"), L, M)
        self.assertEqual((c.CHECK, k("LCTL(KC_K)"), c.OWN_SHORTCUT, (k("LGUI(KC_K)"),)),
                         (f.status, f.code, f.reason, f.choices))
        self.assertEqual(c.UNCHANGED, c.convert_key(k("LCTL(KC_K)"), L, W).status)
        self.assertEqual(c.CHECK, c.convert_key(k("LGUI(KC_T)"), L, W).status)
        f = c.convert_key(k("LGUI(KC_R)"), L, M)  # Meta shortcuts belong to the system, not to a program
        self.assertEqual((c.CHECK, c.NO_MATCH, ()), (f.status, f.reason, f.choices))
        f = c.convert_key(k("LCTL(KC_F9)"), L, W)
        self.assertEqual((c.CHECK, c.SEVERAL, 2), (f.status, f.reason, len(f.choices)))

    def test_hold_and_tap_key_offers_the_other_modifier(self):
        a, ctrl, cmd = 0x04, c.QK_LCTL >> 8, c.QK_LGUI >> 8
        for source, to, held, other in ((L, M, ctrl, cmd), (W, M, ctrl, cmd), (M, L, cmd, ctrl), (M, W, cmd, ctrl),
                                        (L, M, ctrl | 0x10, cmd | 0x10), (L, M, ctrl | 2, cmd | 2)):
            code, there = mod_tap_keycode(held, a), mod_tap_keycode(other, a)
            f = c.convert_key(code, source, to)
            self.assertEqual((c.CHECK, code, c.SEVERAL, (there, code)), (f.status, f.code, f.reason, f.choices))
        self.assertEqual("Hold Cmd / Tap A", c.key_text(mod_tap_keycode(cmd, a), M))
        self.assertEqual("Hold Ctrl+Shift / Tap Numpad +", c.key_text(mod_tap_keycode(ctrl | 2, 0x57), W))
        self.assertEqual(c.UNCHANGED, c.convert_key(mod_tap_keycode(ctrl, a), L, W).status)
        self.assertEqual(c.UNCHANGED, c.convert_key(mod_tap_keycode(2, a), L, M).status)
        self.assertEqual((), c.convert_key(mod_tap_keycode(4, a), L, M).choices)  # Alt is Option

    def test_almost_the_same_is_only_offered(self):
        for keys, source, to, want in (("LGUI(KC_PGDN)", L, W, "LGUI(KC_DOWN)"), ("LGUI(KC_DOWN)", W, L, "LGUI(KC_PGDN)"),
                                       ("LGUI(KC_DOWN)", L, W, "LGUI(LALT(KC_DOWN))"), ("LGUI(KC_UP)", L, W, "LGUI(LALT(KC_UP))")):
            f = c.convert_key(k(keys), source, to)
            self.assertEqual((c.CHECK, k(keys), (k(want),)), (f.status, f.code, f.choices), keys)


class MacroTests(unittest.TestCase):
    def test_program(self):
        for source in c.SYSTEMS:
            for target in c.SYSTEMS:
                if source == target:
                    continue
                slot = MacroSlot("x", launch_steps("vlc", source))
                new, status, reason, program = c.convert_macro(slot, source, target)
                if c.same_launcher(source, target):  # KDE and GNOME
                    self.assertEqual((slot, c.UNCHANGED, "vlc"), (new, status, program))
                    continue
                self.assertEqual((c.CHECK, c.PROGRAM, "vlc"), (status, reason, program))
                self.assertEqual([(s.kind, s.value) for s in launch_steps("vlc", target) if s.kind != "delay"],
                                 [(s.kind, s.value) for s in new.steps if s.kind != "delay"])

    def test_gnome(self):
        def becomes(key, source, target):
            f = c.convert_key(k(key), source, target)
            return f.status, f.code
        self.assertEqual((c.CONVERTED, k("LGUI(KC_PGUP)")), becomes("LCG(KC_LEFT)", L, c.GNOME))
        self.assertEqual((c.CONVERTED, k("LGUI(KC_UP)")), becomes("LGUI(KC_PGUP)", L, c.GNOME))  # maximize
        self.assertEqual((c.CONVERTED, k("KC_LGUI")), becomes("LGUI(KC_W)", L, c.GNOME))  # overview
        self.assertEqual((c.UNCHANGED, k("KC_LGUI")), becomes("KC_LGUI", c.GNOME, W))  # there it is the Start menu
        self.assertEqual(c.CHECK, becomes("LGUI(KC_D)", L, c.GNOME)[0])  # GNOME has no key for the desktop
        self.assertEqual("Overview (Super)", c._text(k("KC_LGUI"), c.GNOME, "Overview"))
        self.assertEqual("Super+H", c.key_text(k("LGUI(KC_H)"), c.GNOME))

    def test_longer_waits_stay(self):
        steps = [MacroStep("delay", 2000) if s.kind == "delay" else s for s in launch_steps("vlc", L)]
        new = c.convert_macro(MacroSlot("", steps), L, W)[0]
        self.assertEqual([2000, 2000], [s.value for s in new.steps if s.kind == "delay"])

    def test_program_name_as_typed(self):
        from kloopy.keyboard_layouts import stored_slot
        slot = stored_slot(MacroSlot("", launch_steps("system-z", L), "de"))
        new, _status, _reason, program = c.convert_macro(slot, L, W)
        self.assertEqual(("system-z", "de"), (program, new.layout))

    def test_steps_say_the_system(self):
        for s in c.SYSTEMS:
            first = c.LINUX if s == c.GNOME else s
            self.assertEqual((first, "vlc"), c.program_of(MacroSlot("", launch_steps("vlc", s))))
        slot = MacroSlot("", launch_steps("vlc", W))
        self.assertEqual((slot, c.UNCHANGED), c.convert_macro(slot, L, W)[:2])  # it is for Windows already
        self.assertIsNone(c.program_of(MacroSlot("", launch_steps("vlc", L) + [MacroStep("tap", 4)])))

    def test_other_program(self):
        from kloopy.keyboard_layouts import stored_slot
        for steps in (launch_steps("dolphin", W), SYSTEM_PRESETS[W][-1].steps(), launch_steps("a", M)):
            slot = stored_slot(MacroSlot("x", steps, "de"))
            system = (c.program_of(slot) or (None,))[0]
            if system is None:
                continue
            new = c.with_program(slot, " system-z ")
            self.assertEqual((system, "system-z"), c.program_of(new))
            self.assertEqual([s.value for s in slot.steps if s.kind == "delay"],
                             [s.value for s in new.steps if s.kind == "delay"])
        for slot, name in ((MacroSlot("", launch_steps("vlc", L)), " "), (MacroSlot(), "vlc")):
            with self.assertRaises(ValueError):
                c.with_program(slot, name)

    def test_shortcuts(self):
        by = {s: {p.name: p.steps() for p in SYSTEM_PRESETS[s]} for s in c.SYSTEMS}
        for name in ("Select all + copy", "Copy page address", "Search selection on the web"):
            new, status, *_ = c.convert_macro(MacroSlot(name, by[L][name]), L, M)
            self.assertEqual((c.CONVERTED, by[M][name]), (status, new.steps), name)

    def test_never_half(self):
        slot = MacroSlot("", steps_for_keycode(k("LCTL(KC_C)")) + steps_for_keycode(k("LCTL(KC_K)")))
        new, status, *_ = c.convert_macro(slot, L, M)
        self.assertEqual((c.CHECK, slot.steps), (status, new.steps))
        held = MacroSlot("", [MacroStep("down", 0xE0), MacroStep("text", "c"), MacroStep("up", 0xE0)])
        self.assertEqual(c.CHECK, c.convert_macro(held, L, M)[1])
        self.assertEqual(c.UNCHANGED, c.convert_macro(MacroSlot("", [MacroStep("text", "hi")]), L, M)[1])


class SetupTests(unittest.TestCase):
    def test_whole(self):
        p = setup()
        p.keymap[0][0], p.keymap[0][1] = k("LGUI(KC_W)"), k("PKC_TASK_NEXT")
        p.custom_config.wheels.layers[1].left_mode = WHEEL_MODE_CUSTOM_KEYS
        p.custom_config.wheels.layers[1].left_cw = k("LCTL(KC_C)")
        p.custom_config.wheels.layers[2].left_cw = k("LCTL(KC_C)")  # not in use there
        p.custom_config.taphold[0] = TapHoldSlot(tap=k("LCTL(KC_C)"))
        p.macros[0] = MacroSlot("copy", steps_for_keycode(k("LCTL(KC_C)")))
        p.action_names = {k("LGUI(KC_W)"): "Look"}
        before = copy.deepcopy(p)
        r = c.convert_setup(p, L, M)
        self.assertEqual(before, p)
        n = r.profile
        self.assertEqual(k("LCTL(KC_UP)"), n.keymap[0][0])
        self.assertEqual(MOD_LGUI, n.custom_config.extras.taskswitch_mods)
        self.assertEqual((k("LGUI(KC_C)"), k("LCTL(KC_C)")),
                         (n.custom_config.wheels.layers[1].left_cw, n.custom_config.wheels.layers[2].left_cw))
        self.assertEqual(k("LGUI(KC_C)"), n.custom_config.taphold[0].tap)
        self.assertEqual(steps_for_keycode(k("LGUI(KC_C)")), n.macros[0].steps)
        self.assertEqual("Look", n.action_names[k("LCTL(KC_UP)")])
        e = r.entries[0]
        self.assertEqual(("button", 0, 0, "Overview (Meta+W)", "Overview (Control+Up)"),
                         (e.kind, e.layer, e.index, e.old_text, e.new_text))
        self.assertIn("Cmd+Tab", r.entries[1].new_text)
        self.assertTrue([e for e in r.entries if e.kind == "gesture" and e.layer == -1])

    def test_same_system_changes_nothing(self):
        p = setup()
        p.keymap[0][0] = k("LGUI(KC_W)")
        r = c.convert_setup(p, L, L)
        self.assertEqual(p, r.profile)
        self.assertFalse(r.of(c.CONVERTED) + r.of(c.CHECK))

    def test_gesture_cells(self):
        p = setup(cells=True)
        col = p.model.gesture_cells_col
        p.keymap[0][col] = k("LGUI(KC_W)")
        r = c.convert_setup(p, L, W)
        self.assertEqual(k("LGUI(KC_TAB)"), r.profile.keymap[0][col])
        self.assertEqual({("gesture", 0)}, {(e.kind, e.layer) for e in r.entries if e.kind == "gesture"})


class LayerTests(unittest.TestCase):
    def test_copies_shared_slots(self):
        p = setup()
        p.keymap[0][:4] = [k("QK_MACRO_0"), c.TH_FIRST, k("QK_MACRO_0"), k("TO(0)")]
        p.keymap[1][0] = k("QK_MACRO_1")  # empty, but used: not free
        p.macros[0] = MacroSlot("copy", steps_for_keycode(k("LCTL(KC_C)")))
        p.custom_config.taphold[0] = TapHoldSlot(tap=k("LCTL(KC_V)"), hold=k("QK_MACRO_0"))
        p.custom_config.gestures.keycodes = [0] * 8
        r = c.convert_layer(p, 0, 3, L, M)
        n = r.profile
        self.assertEqual(p.keymap[:3], n.keymap[:3])
        self.assertEqual((p.macros[0], p.custom_config.taphold[0]), (n.macros[0], n.custom_config.taphold[0]))
        self.assertEqual([k("QK_MACRO_2"), c.TH_FIRST + 1, k("QK_MACRO_2"), k("TO(3)")], n.keymap[3][:4])
        self.assertEqual(steps_for_keycode(k("LGUI(KC_C)")), n.macros[2].steps)
        self.assertEqual(TapHoldSlot(tap=k("LGUI(KC_V)"), hold=k("QK_MACRO_2")), n.custom_config.taphold[1])
        self.assertFalse(r.of(c.CHECK))

    def test_no_free_slot(self):
        p = setup()
        p.keymap[0][0] = k("QK_MACRO_0")
        p.macros = [MacroSlot(f"m{i}", steps_for_keycode(k("LCTL(KC_C)"))) for i in range(4)]
        r = c.convert_layer(p, 0, 2, L, M)
        self.assertEqual((p.macros, k("QK_MACRO_0")), (r.profile.macros, r.profile.keymap[2][0]))
        self.assertEqual([c.NO_SLOT], [e.reason for e in r.of(c.CHECK)])

    def test_taphold_naming_itself(self):
        p = setup()
        p.keymap[0][0] = c.TH_FIRST
        p.custom_config.taphold[0] = TapHoldSlot(tap=k("LCTL(KC_V)"), hold=c.TH_FIRST + 1)
        p.custom_config.taphold[1] = TapHoldSlot(tap=k("LCTL(KC_C)"), hold=c.TH_FIRST)
        c.convert_layer(p, 0, 1, L, M)  # ends

    def test_same_layer(self):
        with self.assertRaises(ValueError):
            c.convert_layer(setup(), 1, 1, L, M)


if __name__ == "__main__":
    unittest.main()
