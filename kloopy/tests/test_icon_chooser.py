"""The Icon… button next to the action name in the Assign pane, and the icon chooser, in the offline
preview. Programs are made up."""
from __future__ import annotations

import os
import sys
import unittest
from unittest import mock
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import ring_icons as ri  # noqa: E402
from kloopy.devices import MODEL_NANO2  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402
from kloopy.keycodes import parse_keycode  # noqa: E402

from tests.test_hud import app, setUpModule as _hud_setup, spin_until  # noqa: E402,F401
from tests.test_ring_icons import FAKE, _Home  # noqa: E402


def setUpModule():
    _hud_setup()
    from tests import test_hud
    unittest.addModuleCleanup(test_hud.tearDownModule)


class AssignPaneTests(_Home, unittest.TestCase):
    """The offline preview: the Icon… button next to the name field, and the chooser."""

    def test_button_and_chooser(self):
        from kloopy.icon_chooser import IconChooser
        from kloopy.main_window import MainWindow
        from kloopy.profiles import ProfileStore
        store = ProfileStore(base_dir=self.home / "kloopy")
        w = MainWindow(device=MockPloopyDevice(model=MODEL_NANO2), store=store)
        self.addCleanup(w.deleteLater)
        picker = w.picker
        picker.set_current_code(parse_keycode("LCTL(KC_C)"), 0)
        self.assertFalse(picker.btn_icon.isHidden())
        loader = ri.IconLoader(programs=lambda: FAKE)
        dlg = IconChooser("Copy", "", store.base_dir, loader=loader)
        self.addCleanup(dlg.deleteLater)
        self.assertFalse(dlg.lbl_off.isHidden())  # the guide shows names: says where icons are switched on
        self.assertTrue(spin_until(lambda: dlg.list_programs.count() == len(FAKE), 5000))
        dlg.choose("app:fakebrowser.desktop")
        self.assertEqual(dlg.chosen_id, "app:fakebrowser.desktop")
        picker.save_icon(parse_keycode("LCTL(KC_C)"), dlg.chosen_id)
        self.assertEqual(ri.load_choices(store.base_dir), {"all": {parse_keycode("LCTL(KC_C)"): "app:fakebrowser.desktop"}})
        self.assertEqual(picker.btn_icon.text(), "Icon: program…")
        picker.name_only_here.setChecked(True)
        picker.save_icon(parse_keycode("LCTL(KC_C)"), "kloopy:cut")
        self.assertIn("nano2:0", ri.load_choices(store.base_dir))

    def test_macros_and_tap_hold_slots(self):
        from kloopy.keycodes import QK_MACRO
        from kloopy.macros import MacroSlot, MacroStep
        from kloopy.main_window import MainWindow
        from kloopy.profiles import ProfileStore
        store = ProfileStore(base_dir=self.home / "kloopy")
        w = MainWindow(device=MockPloopyDevice(model=MODEL_NANO2), store=store)
        self.addCleanup(w.deleteLater)
        text = [MacroStep("text", "hi")]
        w._write_macros([MacroSlot("One", text), MacroSlot("Two", text)])
        w.macro_editor.select_slot(0)
        w.macro_editor.append_steps(text)  # not saved
        picker, code = w.picker, QK_MACRO + 1
        picker.set_current_code(code, 3)
        self.assertEqual((picker.name_edit.text(), picker.name_edit.isHidden()), ("Two", False))
        self.assertTrue(picker.name_only_here.isHidden())
        picker.name_edit.setText("Mail")
        picker.name_edit.setModified(True)
        picker._commit_name()
        self.assertEqual(w.macro_editor.names(), {0: "One", 1: "Mail"})
        self.assertEqual(w.macro_names_store.get("nano2", w._names_of)[1], "Mail")
        self.assertTrue(w.macro_editor.is_dirty())  # the unsaved step is still there, and still unsaved
        self.assertEqual(len(w.macro_editor.saved_slots()[0].steps), 1)
        picker.set_current_code(code, 3)  # the window went back to its selected button
        self.assertEqual(picker.name_edit.text(), "Mail")
        # its icon: on every layer of this trackball, on no other one
        self.assertFalse(picker.btn_icon.isHidden())
        picker.save_icon(code, "kloopy:copy")
        choices = ri.load_choices(store.base_dir)
        self.assertNotIn("all", choices)
        self.assertEqual(picker._current_icon(), "kloopy:copy")
        for layer in (0, 7):
            self.assertEqual(ri.layer_choices(choices, "nano2", w._names_of)[layer], {code: "kloopy:copy"})
        self.assertEqual(ri.layer_choices(choices, "aplus", "other"), {})
        self.assertEqual(ri.from_backup(ri.for_backup("nano2", w._names_of, store.base_dir)), {"slots": {code: "kloopy:copy"}})
        # tap/hold slots and layer keys have an icon but no name here; a transparent button has neither
        for other in (0x7E4F, 0x5205, 0x5261):
            picker.set_current_code(other, 0)
            self.assertEqual((picker.name_row.isHidden(), picker.name_edit.isHidden(), picker.btn_icon.isHidden()),
                             (False, True, False))
        picker.save_icon(0x5205, "kloopy:cut")
        self.assertEqual(ri.layer_choices(ri.load_choices(store.base_dir), "nano2", w._names_of)[3][0x5205], "kloopy:cut")
        self.assertIn("from the next gesture", w._in_the_ring())
        with mock.patch.object(w, "pending_items", return_value=["x"]):
            self.assertIn("Save on trackball", w._in_the_ring())
        picker.save_icon(0x5205, "")
        picker.set_current_code(1, 0)
        self.assertTrue(picker.name_row.isHidden())
        # a removed macro takes its icon along
        w._write_macros([MacroSlot("One", text)])
        self.assertEqual(ri.load_choices(store.base_dir), {})



if __name__ == "__main__":
    unittest.main()
