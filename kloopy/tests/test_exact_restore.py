"""A backup or saved profile puts back exactly what was there; a file from someone else deletes nothing."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from tests_support import patch_window, qt_app  # noqa: E402
from PyQt6.QtWidgets import QInputDialog, QMessageBox  # noqa: E402

from kloopy import keycodes as kc  # noqa: E402
from kloopy.devices import MODEL_APLUS  # noqa: E402
from kloopy.hid_device import HidDeviceError, MockPloopyDevice  # noqa: E402
from kloopy.macros import MacroSlot, MacroStep  # noqa: E402
from kloopy.main_window import MainWindow  # noqa: E402
from kloopy.preview_mode import compare  # noqa: E402
from kloopy.profiles import ProfileStore, load_layout_json  # noqa: E402

app = qt_app()
COPY, LEFT = kc.parse_keycode("LCTL(KC_C)"), 0x00D1
ASK = "kloopy.main_window.QMessageBox.question"


class ExactRestoreTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(kc.set_action_names, {})
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.win = MainWindow(device=MockPloopyDevice(model=MODEL_APLUS), store=ProfileStore(base_dir=Path(tmp.name)))
        self.addCleanup(app.processEvents)
        self.addCleanup(self.win.close)
        self.win._write_macros([])
        self.win._write_full_keymap([[COPY, *self.win.keymap[0][1:]], *self.win.keymap[1:]])

    def later(self):
        self.win._write_macros([MacroSlot("Later", [MacroStep("text", "x")])])
        self.win._set_layer_name(1, "Later")
        self.win._save_action_names({COPY: "Later", 0x0004: "Not in the backup"})
        self.win._save_layer_action_names({0: {LEFT: "Later"}})

    def names(self):
        s = self.win._snapshot()
        return s.layer_names, s.action_names, s.layer_action_names

    def filled(self):
        return [m.name for m in self.win.macro_editor.saved_slots() if m.steps]

    def test_macros_and_names_added_later_go(self):
        self.win._save_action_names({COPY: "Old name"})
        backup = self.win.store.save_full_backup(self.win._full_profile("x"), "pre_flash")
        self.later()
        self.win._load_and_apply_profile(backup, preview=True)
        changes = self.win._preview.changes
        self.assertEqual(changes.macros, [0])
        self.assertTrue(changes.names)
        with mock.patch(ASK, return_value=QMessageBox.StandardButton.Yes):
            self.assertTrue(self.win.commit_preview())
        self.assertEqual(self.filled(), [])
        self.assertEqual(self.names(), ({}, {COPY: "Old name", 0x0004: "Not in the backup"}, {}))
        self.win._undo()
        self.assertEqual(self.filled(), ["Later"])
        self.assertEqual(self.names()[0], {1: "Later"})

    def test_a_saved_profile_too(self):
        path = self.win.profile_store.save_profile(self.win._profile_to_save("Clean"))
        self.later()
        self.win._load_and_apply_profile(path)
        self.assertEqual(self.filled(), [])
        self.assertEqual(self.names()[0], {})

    def test_an_exported_file_deletes_nothing(self):
        path = self.win.save_layout_to_path(self.win.store.base_dir / "export.json")
        data = json.loads(path.read_text())
        self.assertNotIn("complete", data)
        self.assertNotIn("macros", data)
        self.later()
        before = self.names()
        self.win.import_layout_from_path(path)
        self.assertEqual(self.filled(), ["Later"])
        self.assertEqual(self.names(), before)

    def test_exporting_a_backup_makes_a_file_for_others(self):
        backup = self.win.store.save_full_backup(self.win._full_profile("x"), "pre_flash")
        out = self.win.store.base_dir / "shared.json"
        with patch_window("LayerPickDialog") as dlg, \
                mock.patch("kloopy.main_window.file_dialogs.save_file", return_value=(str(out), "")):
            dlg.return_value.exec.return_value = 1
            dlg.return_value.chosen.return_value = list(range(8))
            dlg.return_value.format.return_value = "kloopy"
            self.win._export_saved_profile(backup)
        self.assertTrue(load_layout_json(backup).complete)
        self.assertFalse(load_layout_json(out).complete)

    def test_an_older_backup_keeps_macros_and_says_so(self):
        backup = self.win.store.save_full_backup(self.win._full_profile("x"), "pre_flash")
        data = json.loads(backup.read_text())
        del data["complete"], data["macros"]
        backup.write_text(json.dumps(data))
        self.later()
        self.win._load_and_apply_profile(backup, preview=True)
        self.assertTrue(any("older backup" in n for n in self.win._preview.notes), self.win._preview.notes)
        self.assertEqual(self.win._preview.changes.macros, [])
        self.win._leave_preview()

    def test_no_macros_and_empty_macros_are_the_same(self):
        a, b = self.win._snapshot(), self.win._snapshot()
        b.profile.macros = None
        self.assertFalse(compare(a, b))

    def test_unreadable_macros_are_never_left_out_silently(self):
        store = self.win.profile_store
        with mock.patch.object(self.win, "_need_macros", side_effect=HidDeviceError("x")), \
                mock.patch.object(QInputDialog, "getText", return_value=("Mine", True)):
            with mock.patch(ASK, return_value=QMessageBox.StandardButton.No) as ask:
                self.win._save_profile()
            self.assertEqual(ask.call_count, 1)
            self.assertEqual(store.list_profiles(), [])
            self.win._macros_unread = True
            with mock.patch(ASK, return_value=QMessageBox.StandardButton.Yes):
                self.win._save_profile()
        path, = store.list_profiles()
        self.assertIsNone(load_layout_json(path).macros)  # restoring it leaves the macros alone


if __name__ == "__main__":
    unittest.main()
