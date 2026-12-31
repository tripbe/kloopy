"""The user's own names for actions: "Screenshot" for Shift+Meta+S."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from tests_support import qt_app  # noqa: E402
from PyQt6.QtGui import QFont, QFontMetricsF

from kloopy import keycodes as kc
from kloopy.canvas import wrap_name
from kloopy.custom_channel import WHEEL_MODE_CUSTOM_KEYS, CustomFwConfig, describe_wheel_turn
from kloopy.devices import MODEL_APLUS
from kloopy.hid_device import MockPloopyDevice
from kloopy.layer_transfer import make_layer_profile, plan_import
from kloopy.macros import MacroStep, load_action_names, load_layer_action_names, summarize
from kloopy.main_window import MainWindow
from kloopy.picker import KeyPickerWidget
from kloopy.profiles import Profile, ProfileStore, load_layout_json, save_layout_json

app = qt_app()

SHOT = kc.parse_keycode("shift+meta+s")
COPY = kc.parse_keycode("ctrl+c")
NEXT_DESKTOP = kc.parse_keycode("ctrl+meta+right")


class NamesCase(unittest.TestCase):
    def setUp(self):
        kc.set_action_names({})
        self.addCleanup(kc.set_action_names, {})  # the names are global in the process


class KeycodeNameTests(NamesCase):
    def test_name_shows_and_goes_away(self):
        before = kc.describe_keycode(SHOT), kc.short_button_label(SHOT)
        kc.set_action_names({SHOT: "Screenshot"})
        self.assertEqual(kc.action_label(SHOT)[0], "Screenshot")
        self.assertIn("S", kc.action_label(SHOT)[1])
        self.assertTrue(kc.describe_keycode(SHOT).startswith("Screenshot ("))
        self.assertEqual(kc.short_button_label(SHOT), "Screenshot")
        kc.set_action_names({COPY: "Copy it"})  # replaces all: the old name is gone
        self.assertEqual((kc.describe_keycode(SHOT), kc.short_button_label(SHOT)), before)

    def test_own_name_beats_the_built_in_one(self):
        keys = kc.action_label(NEXT_DESKTOP)[1]
        kc.set_action_names({NEXT_DESKTOP: "Workspace (right)"})
        self.assertEqual(kc.action_label(NEXT_DESKTOP)[0], "Workspace (right)")
        if keys:  # the built-in name's keys, not the whole built-in text
            self.assertEqual(kc.action_label(NEXT_DESKTOP)[1], keys)

    def test_what_cannot_be_named(self):
        for code in (0x0000, 0x0001, kc.QK_MACRO, kc.QK_MACRO_MAX, kc.QK_MO + 1, kc.QK_TO, kc.QK_TG + 3,
                     kc.QK_LAYER_TAP_MIN | 0x0104, 0x7E4F, 0x7E56):
            self.assertFalse(kc.can_name(code), hex(code))
        for code in (SHOT, 0x00D1, 0x7E45, 0x7E4E):
            self.assertTrue(kc.can_name(code), hex(code))
        kc.set_action_names({kc.QK_MACRO: "x", SHOT: "  "})
        self.assertEqual(kc.action_names(), {})

    def test_names_are_cleaned(self):
        self.assertEqual(kc.clean_action_name("  two\n words\t"), "two words")
        self.assertLessEqual(len(kc.clean_action_name("x" * 90)), kc.ACTION_NAME_MAX)
        self.assertNotIn("<", kc.clean_action_name("<img src=x>"))

    def test_macro_steps_keep_the_real_key(self):
        step = [MacroStep("tap", 0x0004)]
        before = summarize(step)
        kc.set_action_names({0x0004: "Select"})
        self.assertEqual(summarize(step), before)

    def test_wheel_with_custom_keys(self):
        cfg = CustomFwConfig()
        wl = cfg.wheels.layers[0]
        wl.left_mode, wl.left_cw, wl.left_ccw = WHEEL_MODE_CUSTOM_KEYS, SHOT, COPY
        kc.set_action_names({SHOT: "Screenshot"})
        short, detail = describe_wheel_turn(cfg, 0, is_right_wheel=False)
        self.assertIn("Screenshot", short)
        self.assertIn("Screenshot", detail)
        here = {0: {SHOT: "Zoom in"}}
        self.assertIn("Zoom in", describe_wheel_turn(cfg, 0, is_right_wheel=False, layer_names=here)[0])

    def test_wrap_name(self):
        fm = QFontMetricsF(QFont())
        width = fm.horizontalAdvance("Screenshot")
        self.assertEqual(wrap_name("Take Screenshot", fm, width, 2), ["Take", "Screenshot"])
        for lines in (wrap_name("Take a very long Screenshot", fm, width, 2), wrap_name("Take it all", fm, 10, 1)):
            self.assertLessEqual(len(lines), 2)
            self.assertTrue(all(fm.horizontalAdvance(l) <= width for l in lines))


class StorageTests(NamesCase):
    def test_unreadable_files_mean_no_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            self.assertEqual(load_action_names(base), {})
            for text in ("", "nonsense", "[1]", '{"all": 3}', '{"all": {"²": "x", "5": 7}}'):
                (base / "action_names.json").write_text(text, encoding="utf-8")
                self.assertEqual(load_action_names(base), {}, text)

    def _profile(self):
        keymap = [[0x0001] * MODEL_APLUS.cols for _ in range(8)]
        keymap[0][0], keymap[1][0] = SHOT, COPY
        return Profile(name="p", keymap=keymap, layer_names=[f"L{i}" for i in range(8)],
                       action_names={SHOT: "Screenshot", COPY: "Copy it", NEXT_DESKTOP: "Unused"})

    def test_profile_carries_only_the_names_it_uses(self):
        with tempfile.TemporaryDirectory() as tmp:
            full = load_layout_json(save_layout_json(Path(tmp) / "full.json", self._profile()))
            self.assertEqual(full.action_names, {SHOT: "Screenshot", COPY: "Copy it"})
            layer = load_layout_json(
                save_layout_json(Path(tmp) / "layer.json", make_layer_profile(self._profile(), [1])))
            self.assertEqual(layer.action_names, {COPY: "Copy it"})

    def test_names_from_the_settings_are_carried(self):
        p = self._profile()
        p.custom_config = CustomFwConfig()
        p.custom_config.gestures.keycodes[0] = NEXT_DESKTOP
        self.assertIn(f"0x{NEXT_DESKTOP:04X}", p.to_dict()["action_names"])

    def test_old_and_odd_files(self):
        data = self._profile().to_dict()
        del data["action_names"]
        self.assertEqual(Profile.from_dict(data).action_names, {})
        data["action_names"] = {"junk": "x", f"0x{SHOT:04X}": "<b>Shot</b>", "0x0006": 5, "0x99999": "big"}
        names = Profile.from_dict(data).action_names
        self.assertEqual(list(names), [SHOT])
        self.assertNotIn("<", names[SHOT])

    def test_layer_import_takes_only_the_chosen_layers_names(self):
        p = self._profile()
        plan = plan_import([[0x0001] * MODEL_APLUS.cols for _ in range(8)], [], p, {1: 3})
        self.assertEqual(plan.action_names, {COPY: "Copy it"})


class WindowTests(NamesCase):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.win = MainWindow(device=MockPloopyDevice(model=MODEL_APLUS), store=ProfileStore(base_dir=self.base))
        self.addCleanup(app.processEvents)
        self.addCleanup(self.win.close)
        self.win.selected_col = 0
        self.win._write_single_keycode(self.win.current_layer, 0, SHOT)
        self.win._refresh_canvas_and_summary()

    def _type(self, text):
        edit = self.win.picker.name_edit
        edit.setText(text)
        edit.setModified(True)

    def test_name_field_names_the_selected_button(self):
        picker = self.win.picker
        self.assertFalse(picker.name_row.isHidden())
        self._type("Screenshot")
        picker.name_edit.editingFinished.emit()
        self.assertEqual(load_action_names(self.base), {SHOT: "Screenshot"})
        self.assertIn("Screenshot", self.win.selection_summary.text())
        self.assertIn("Screenshot", self.win._overview_label(SHOT))
        self.assertTrue(picker.select("list", "My names"))
        self.assertEqual(picker.shown_codes(), [SHOT])
        picker.search.setText("screenshot")
        self.assertEqual(picker.shown_codes().count(SHOT), 1)
        picker.search.clear()
        picker.build_name_menu(SHOT).actions()[1].trigger()  # Remove name
        self.assertEqual(load_action_names(self.base), {})
        self.assertEqual(picker.name_edit.text(), "")
        self.assertFalse(picker.select("list", "My names"))

    def test_typed_name_survives_a_refresh_and_a_click_elsewhere(self):
        self._type("Screenshot")
        self.win._refresh_canvas_and_summary()
        self.assertEqual(self.win.picker.name_edit.text(), "Screenshot")
        self.win._write_single_keycode(self.win.current_layer, 1, COPY)
        self.win._on_button_selected(1)
        self.assertEqual(load_action_names(self.base), {SHOT: "Screenshot"})
        self.assertEqual(self.win.picker.name_edit.text(), "")

    def _name_here(self, text):
        self._type(text)
        self.win.picker.name_only_here.click()  # ticked after typing: the text is kept
        self.assertEqual(self.win.picker.name_edit.text(), text)
        self.win.picker.name_edit.editingFinished.emit()

    def test_name_for_one_layer_only(self):
        win, picker = self.win, self.win.picker
        layer = win.current_layer
        win._set_action_name(SHOT, "Everywhere")
        self._name_here("Only here")
        self.assertEqual(load_layer_action_names("aplus", self.base), {layer: {SHOT: "Only here"}})
        self.assertEqual(load_action_names(self.base), {SHOT: "Everywhere"})
        self.assertIn("Only here", win.selection_summary.text())
        self.assertEqual(win.canvas._button_names, {0: "Only here"})
        self.assertEqual(win._overview_label(SHOT, layer), "Only here")
        self.assertEqual(win._overview_label(SHOT, layer + 1), "Everywhere")
        self.assertIn("Only here", win._button_tooltip(0, layer))
        win.canvas.grab()
        # the same key on another layer
        win._write_single_keycode(layer + 1, 0, SHOT)
        win.layer_combo.setCurrentIndex(layer + 1)
        self.assertFalse(picker.name_only_here.isChecked())
        self.assertEqual(picker.name_edit.text(), "Everywhere")
        win.layer_combo.setCurrentIndex(layer)
        self.assertTrue(picker.name_only_here.isChecked())
        # listed under its layer, and removable there
        self.assertTrue(picker.select("list", "My names", f"Only on layer {layer}"))
        self.assertEqual(picker.shown_codes(), [SHOT])
        picker.build_name_menu(SHOT, layer).actions()[1].trigger()
        self.assertEqual(load_layer_action_names("aplus", self.base), {})
        self.assertEqual(load_action_names(self.base), {SHOT: "Everywhere"})

    def test_layer_file_round_trip(self):
        win = self.win
        win._write_single_keycode(4, 0, SHOT)
        win._save_layer_action_names({4: {SHOT: "VLC shot", COPY: "not used there"}})
        path = win.save_layout_to_path(self.base / "l4.json", layers=[4])
        entry = json.loads(path.read_text(encoding="utf-8"))["layers"][0]
        self.assertEqual(entry["action_names"], {f"0x{SHOT:04X}": "VLC shot"})
        win._save_layer_action_names({4: {}, 5: {COPY: "old"}})
        with mock.patch("kloopy.main_window.QMessageBox.information"):
            win.import_layout_from_path(path, mapping={4: 5})
        self.assertEqual(load_layer_action_names("aplus", self.base), {5: {SHOT: "VLC shot"}})

    def test_full_profile_round_trip(self):
        win = self.win
        win._save_layer_action_names({win.current_layer: {SHOT: "Here"}})
        path = win.save_layout_to_path(self.base / "full.json")
        win._save_layer_action_names({win.current_layer: {}, 3: {COPY: "old"}})
        win._load_and_apply_profile(path)
        self.assertEqual(load_layer_action_names("aplus", self.base), {win.current_layer: {SHOT: "Here"}})
        plain = json.loads(path.read_text(encoding="utf-8"))
        for entry in plain["layers"]:
            entry.pop("action_names", None)
        path.write_text(json.dumps(plain), encoding="utf-8")
        win._load_and_apply_profile(path)  # an older file: your names stay
        self.assertEqual(load_layer_action_names("aplus", self.base), {win.current_layer: {SHOT: "Here"}})

    def test_field_hidden_for_layer_keys(self):
        self.win._write_single_keycode(self.win.current_layer, 0, kc.QK_MO + 1)
        self.win._refresh_canvas_and_summary()
        self.assertTrue(self.win.picker.name_edit.isHidden())
        self.assertIsNone(self.win.picker.build_name_menu(kc.QK_MO + 1))

    def test_import_keeps_your_own_name(self):
        self.win._set_action_name(SHOT, "Mine")
        prof = self.win._full_profile("x")
        self.assertEqual(prof.action_names, {SHOT: "Mine"})
        prof.keymap = [list(r) for r in prof.keymap]
        prof.keymap[0][1] = COPY
        prof.action_names = {SHOT: "Theirs", COPY: "Copy it"}
        path = save_layout_json(self.base / "in.json", prof)
        self.assertTrue(self.win.import_layout_from_path(path))
        self.assertEqual(load_action_names(self.base), {SHOT: "Mine", COPY: "Copy it"})

    def test_a_new_window_loads_the_names(self):
        (self.base / "action_names.json").write_text(json.dumps({"all": {str(SHOT): "Screenshot"}}))
        kc.set_action_names({})
        win = MainWindow(device=MockPloopyDevice(model=MODEL_APLUS), store=ProfileStore(base_dir=self.base))
        self.addCleanup(win.close)
        self.assertEqual(kc.user_action_name(SHOT), "Screenshot")
        win.canvas.grab()  # paints with a name

    def test_dialog_picker_has_no_name_field(self):
        picker = KeyPickerWidget()
        self.addCleanup(picker.deleteLater)
        picker.set_current_code(SHOT)
        self.assertTrue(picker.name_row.isHidden())


if __name__ == "__main__":
    unittest.main()
