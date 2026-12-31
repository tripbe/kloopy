"""Importing or applying a whole profile writes all of it, and backup and Undo cover all of it."""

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
from PyQt6.QtWidgets import QMessageBox

from kloopy import keycodes as kc
from kloopy.devices import MODEL_APLUS
from kloopy.hid_device import HidDeviceError, MockPloopyDevice
from kloopy.macros import MacroSlot, MacroStep, load_action_names, load_layer_action_names, read_slots
from kloopy.main_window import MainWindow
from kloopy.profiles import ProfileStore, load_layout_json

app = qt_app()
DEMO = Path(__file__).resolve().parents[2] / "presets" / "demo" / "kde-aplus.json"
SHOT = kc.parse_keycode("shift+meta+s")
ASK = "kloopy.main_window.QMessageBox.question"


class ProfileApplyTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(kc.set_action_names, {})
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.dev = MockPloopyDevice(model=MODEL_APLUS)
        self.win = MainWindow(device=self.dev, store=ProfileStore(base_dir=self.base))
        self.addCleanup(app.processEvents)
        self.addCleanup(self.win.close)
        self.demo = load_layout_json(DEMO)
        # the user's own state: a macro, a gesture, a layer name and action names
        self.win._write_macros([MacroSlot("Mine", [MacroStep("tap", 0x0004)])])
        self.client = self.win.custom_fw_panel.client
        cfg = self.client.read_all()
        cfg.gestures.keycodes[0] = SHOT
        self.client.write_all(cfg, save=True)
        self.win.custom_fw_panel.load_config_into_ui(cfg)
        self.win.custom_fw_panel.mark_saved()
        self.win._set_layer_name(1, "My layer")
        self.win._save_action_names({SHOT: "Shot"})
        self.win._save_layer_action_names({2: {SHOT: "Shot here"}})
        self.before = self.state()

    def state(self):
        slots = read_slots(self.dev, 16, self.win.macro_names_store.get("aplus"))
        return dict(
            keymap=[list(r) for r in self.dev.get_keymap()],
            macros=[(m.name, m.steps) for m in slots if m.steps],
            settings=self.client.read_all().to_dict(),
            names=self.win.layer_names_store.get("aplus"),
            shown=list(self.win.layer_names),
            actions=load_action_names(self.base),
            layer_actions=load_layer_action_names("aplus", self.base),
        )

    def backup(self):
        return load_layout_json(max((self.base / "backups").glob("*.json"), key=lambda p: p.stat().st_mtime_ns))

    def check_demo_is_on(self):
        now = self.state()
        self.assertEqual([m[0] for m in now["macros"]], [m.name for m in self.demo.macros if m.steps])
        self.assertEqual(now["settings"]["gestures"], self.demo.custom_config.to_dict()["gestures"])
        self.assertEqual(now["names"][1], "Editing")
        self.assertEqual(self.win.layer_names[1], "L1: Editing")
        self.assertEqual(self.win.layer_combo.itemText(1), "L1: Editing")

    def check_backup(self):
        saved = self.backup()
        self.assertEqual(saved.macros[0].name, "Mine")
        self.assertEqual(saved.custom_config.gestures.keycodes[0], SHOT)
        self.assertEqual(saved.layer_names[1], "L1: My layer")

    def test_import_all_layers_and_undo(self):
        self.assertTrue(self.win.import_layout_from_path(DEMO, mapping="all"))
        self.check_demo_is_on()
        self.check_backup()
        self.win._undo()
        self.assertEqual(self.state(), self.before)

    def test_saved_profile_is_previewed_first(self):
        path = self.win.store.save_profile(self.demo)
        self.win._refresh_profile_list()
        self.assertTrue(self.win.profiles_tab.select(path))
        with mock.patch(ASK, return_value=QMessageBox.StandardButton.No) as ask:
            self.win.profiles_tab.btn_preview.click()
            ask.assert_not_called()
            self.assertFalse(self.win.commit_preview())
            self.assertIn("2 macro(s)", ask.call_args[0][2])
        self.win._leave_preview()
        self.assertEqual(self.state(), self.before)
        self.assertEqual(list((self.base / "backups").glob("*.json")), [])
        with mock.patch(ASK, return_value=QMessageBox.StandardButton.Yes):
            self.win.profiles_tab.btn_preview.click()
            self.assertTrue(self.win.commit_preview())
        self.check_demo_is_on()
        self.check_backup()
        self.win._undo()
        self.assertEqual(self.state(), self.before)
        with mock.patch(ASK) as ask:
            self.win._load_and_apply_profile(path)  # the tray's quick switch
            ask.assert_not_called()
        self.check_demo_is_on()

    def test_a_backup_brings_everything_back(self):
        self.win.import_layout_from_path(DEMO, mapping="all")
        saved = max((self.base / "backups").glob("*.json"), key=lambda p: p.stat().st_mtime_ns)
        self.win.import_layout_from_path(saved, mapping="all")
        now = self.state()
        for key in ("keymap", "macros", "settings", "shown"):
            self.assertEqual(now[key], self.before[key], key)

    def test_layer_import_and_undo(self):
        with mock.patch("kloopy.main_window.QMessageBox.information"):
            self.win.import_layout_from_path(DEMO, mapping={1: 5, 2: 2})
        self.assertNotEqual(self.state(), self.before)
        self.check_backup()
        self.win._undo()
        self.assertEqual(self.state(), self.before)

    def test_undo_keeps_what_was_changed_since_in_a_backup(self):
        self.win.import_layout_from_path(DEMO, mapping="all")
        cfg = self.client.read_all()
        cfg.gestures.keycodes[1] = SHOT
        self.client.write_all(cfg, save=True)
        self.win._undo()
        self.assertEqual(self.backup().custom_config.gestures.keycodes[1], SHOT)

    def test_file_without_names_or_macros_leaves_yours(self):
        path = self.win.save_layout_to_path(self.base / "x.layout.json", via_format=True)
        self.assertTrue(self.win.import_layout_from_path(path))
        now = self.state()
        self.assertEqual(now, self.before)

    def test_nothing_more_is_written_after_a_write_error(self):
        with mock.patch.object(self.dev, "set_keymap", side_effect=HidDeviceError("gone")), \
             mock.patch.object(self.win, "_warn"):
            self.assertFalse(self.win.import_layout_from_path(DEMO, mapping="all"))
        self.assertEqual(self.state()["macros"], self.before["macros"])
        self.assertEqual(self.state()["settings"], self.before["settings"])

    def test_saved_layer_file_changes_only_its_layers(self):
        path = self.win.save_layout_to_path(self.base / "profiles" / "one.json", layers=[3])
        self.win._write_single_keycode(3, 0, SHOT)
        self.win._load_and_apply_profile(path)
        self.assertEqual(self.state()["keymap"], self.before["keymap"])


if __name__ == "__main__":
    unittest.main()
