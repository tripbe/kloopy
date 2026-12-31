"""In a preview: buttons, gestures and wheels that stay as they are on the trackball."""

import copy
import functools
import unittest
from pathlib import Path
from unittest import mock

import safe_env  # noqa: E402,F401  before kloopy
import test_preview_mode as base
from PyQt6.QtWidgets import QMessageBox

from kloopy.custom_channel import TapHoldSlot
from kloopy.hid_device import MockPloopyDevice
from kloopy.keep_mine import value
from kloopy.keycodes import QK_MACRO, QK_TG
from kloopy.layer_transfer import make_layer_profile, TAPHOLD_MIN
from kloopy.macros import MacroSlot, MacroStep

KC_A, KC_B, KC_C = 4, 5, 6


def macro(name, text):
    return MacroSlot(name, [MacroStep("text", text)])


class KeepMineTests(base.PreviewTests):
    # only the setup of the other class, not its tests
    for _name in [n for n in dir(base.PreviewTests) if n.startswith("test_")]:
        locals()[_name] = None
    del _name

    def setUp(self):
        full = functools.partial(MockPloopyDevice, layer_gestures=True, more_settings=True)
        with mock.patch.object(base, "MockPloopyDevice", full):
            super().setUp()
        self.answers = [base.YES] * 9

    def own(self, col, code, layer=4):
        self.win._write_single_keycode(layer, col, code)

    def file(self, edit, layers=(4,)):
        """A file made from this trackball, changed by `edit`, in a preview."""
        full = copy.deepcopy(self.win._snapshot().profile)
        full.layer_action_names = copy.deepcopy(self.win.layer_action_names)
        edit(full)
        if layers is not None:
            full = make_layer_profile(full, layers)
        full.name = "File"
        self.assertTrue(self.win.open_preview(full, Path("file.json")))
        if layers is not None:
            self.win._preview_set_target(4)  # by itself, one layer goes to an empty one
        self.assertEqual(self.win._preview.notes, [])
        return self.win._preview

    def menu(self, col, layer=4):
        self.win.layer_combo.setCurrentIndex(layer)
        return {a.text().split(":")[0]: a for a in self.win.build_button_menu(col).actions()
                if a.text().startswith(("Keep", "Use"))}

    def lines(self):
        return {r.place: (r.tick.isChecked(), r.label.text()) for r in self.win.changes_page.rows}

    def test_back_and_forth(self):
        self.own(0, KC_A)
        self.own(1, KC_A)

        def edit(p):
            p.keymap[4][0], p.keymap[4][1] = KC_B, KC_C
        for mode in ("basic", "expert"):
            self.win.set_ui_mode(mode)
            st = self.file(edit)
            self.assertEqual(self.lines()[("key", 4, 0)], (True, "Button 1: B, instead of A"))
            self.assertEqual(list(self.menu(0)), ["Keep mine"])
            self.menu(0)["Keep mine"].trigger()
            self.assertEqual(self.win.keymap[4][:2], [KC_A, KC_C])
            self.assertEqual(self.lines()[("key", 4, 0)], (False, "Button 1: A stays, not B"))
            self.assertEqual(st.changes.buttons, {4: {1}})
            self.assertTrue(self.win._preview_edited())  # another target or closing asks
            self.assertEqual(list(self.menu(0)), ["Use the file's"])
            self.win.changes_page.rows[0].tick.click()
            self.assertEqual(self.win._snapshot().key(), st.applied)  # as if nothing had happened
            self.win.changes_page.rows[0].label.mouseReleaseEvent(None)
            self.assertEqual(self.win.keymap[4][0], KC_A)
            self.win._undo()
            self.assertEqual(self.win.keymap[4][0], KC_B)
            self.own(0, 7)  # neither mine nor the file's
            self.assertEqual(list(self.menu(0)), ["Keep mine", "Use the file's"])
            self.win._leave_preview()
            self.assertEqual(self.menu(0), {})

    def test_only_the_rest_is_written(self):
        self.own(0, KC_A)
        self.own(1, KC_A)

        def edit(p):
            p.keymap[4][0], p.keymap[4][1] = KC_B, KC_C
        self.file(edit)
        self.menu(0)["Keep mine"].trigger()
        self.answers = [base.YES]
        self.assertTrue(self.win.commit_preview())
        self.assertEqual(self.live.get_keymap()[4][:2], [KC_A, KC_C])

    def test_an_empty_layer_has_nothing_to_keep(self):
        self.file(lambda p: p.keymap[4].__setitem__(0, KC_B))
        self.assertEqual((self.menu(0), self.win.changes_page.rows), ({}, []))
        self.assertIn("New layer", self.win.changes_page.lbl.text())
        self.assertIn("Button 1: B", self.win.changes_page.lbl.text())

    def test_pressing_and_turning_are_separate(self):
        self.own(6, KC_A)

        def edit(p):
            p.keymap[4][6] = KC_B
            wl = p.custom_config.wheels.layers[4]
            wl.left_mode, wl.left_cw, wl.left_ccw = 4, KC_B, KC_C
        st = self.file(edit)
        turn = ("turn", 4, "left")
        self.assertNotEqual(value(st.filled, turn), value(st.baseline, turn))
        self.assertEqual(list(self.menu(6)), ["Keep mine", "Keep my turning"])
        self.menu(6)["Keep my turning"].trigger()
        now = self.win._snapshot()
        self.assertEqual((value(now, turn), now.profile.keymap[4][6]), (value(st.baseline, turn), KC_B))
        self.menu(6)["Use the file's turning"].trigger()
        self.assertEqual(self.win._snapshot().key(), st.applied)

    def test_a_long_flick_goes_with_its_gesture(self):
        first = self.win.model.gesture_cells_col
        self.own(first, KC_A)

        def edit(p):
            p.keymap[4][first] = KC_B
            p.custom_config.long.keys[4][0] = KC_C
        st = self.file(edit)
        self.assertTrue(self.lines()[("key", 4, first)][1].startswith("Gesture →: B"))
        self.assertIn("long: C", self.lines()[("key", 4, first)][1])
        self.menu(first)["Keep mine"].trigger()
        self.assertEqual(self.win._snapshot().profile.custom_config.long.keys[4][0], 0)
        self.assertFalse(st.changes)
        self.menu(first)["Use the file's"].trigger()
        self.assertEqual(self.win._snapshot().key(), st.applied)

    def test_what_only_a_kept_button_used_is_dropped(self):
        self.own(0, KC_A)

        def edit(p):
            p.macros[5] = macro("Sign", "x")
            p.custom_config.taphold[3] = TapHoldSlot(tap=QK_MACRO + 5)
            p.keymap[4][0] = TAPHOLD_MIN + 3
        st = self.file(edit)
        self.assertTrue(st.changes.macros and st.changes.settings)
        self.menu(0)["Keep mine"].trigger()
        self.assertEqual((st.changes.macros, st.changes.settings), ([], False))
        self.menu(0)["Use the file's"].trigger()
        self.assertEqual(self.win._snapshot().key(), st.applied)

    def test_a_kept_button_with_an_empty_slot_gets_nothing_of_the_files(self):
        """The file's slot doesn't go where a key of the filled layer already points."""
        empty = next(i for i, s in enumerate(self.win.custom_fw_panel.cfg.taphold) if s.empty)
        self.own(0, TAPHOLD_MIN + empty)

        def edit(p):
            p.custom_config.taphold[empty] = TapHoldSlot(tap=KC_B)
            p.keymap[4][0], p.keymap[4][1] = KC_C, TAPHOLD_MIN + empty
        self.file(edit)
        self.menu(0)["Keep mine"].trigger()
        now = self.win._snapshot().profile
        self.assertEqual(now.keymap[4][0], TAPHOLD_MIN + empty)
        self.assertNotEqual(now.keymap[4][1], now.keymap[4][0])
        self.assertTrue(now.custom_config.taphold[empty].empty)

    def test_a_whole_profile_with_other_macros(self):
        self.win._write_macros([macro("Mine", "m")])
        self.own(0, QK_MACRO)
        self.own(1, KC_A)

        def edit(p):
            p.macros[0] = macro("Theirs", "t")
            p.keymap[4][0], p.keymap[4][1] = KC_B, QK_MACRO
        st = self.file(edit, layers=None)
        with mock.patch.object(QMessageBox, "information") as told:
            self.menu(0)["Keep mine"].trigger()  # button 2 runs the file's macro in the same slot
        self.assertIn("macro 0", told.call_args.args[2])
        self.assertEqual(self.win.keymap[4][0], KC_B)
        self.assertTrue(self.lines()[("key", 4, 0)][0])
        self.menu(1)["Keep mine"].trigger()
        self.menu(0)["Keep mine"].trigger()
        self.assertEqual(self.win.keymap[4][0], QK_MACRO)
        self.assertEqual(self.win.macro_editor.saved_slots()[0].name, "Mine")
        self.menu(0)["Use the file's"].trigger()
        self.menu(1)["Use the file's"].trigger()
        self.assertEqual(self.win._snapshot().key(), st.applied)

    def test_names(self):
        self.own(0, KC_A)
        self.own(1, KC_C)
        self.win._save_layer_action_names({4: {KC_A: "My A"}})

        def edit(p):
            p.keymap[4][0], p.keymap[4][1] = KC_B, KC_A
            p.layer_action_names[4] = {KC_A: "File A", KC_B: "File B"}
        st = self.file(edit)
        self.assertEqual(self.win.layer_action_names[4], {KC_A: "File A", KC_B: "File B"})
        self.menu(0)["Keep mine"].trigger()  # both have A now: the user's name counts
        self.assertEqual(self.win.layer_action_names[4], {KC_A: "My A"})
        self.menu(0)["Use the file's"].trigger()
        self.assertEqual(self.win._snapshot().key(), st.applied)

    def test_the_way_to_the_new_layer(self):
        self.own(0, KC_A, 0)
        st = self.file(lambda p: p.keymap[4].__setitem__(0, KC_B))
        self.win._preview_set_reach(3)
        was = st.reach_old
        self.assertEqual(self.win.keymap[0][3], QK_TG | 4)
        self.assertEqual(list(self.menu(3, 0)), ["Keep mine"])
        self.menu(3, 0)["Keep mine"].trigger()
        self.assertEqual((self.win.keymap[0][3], st.reach), (was, None))
        self.assertIsNone(self.win.preview_bar.cmb_reach.currentData())
        self.assertFalse(self.win._preview_edited())


if __name__ == "__main__":
    unittest.main()
