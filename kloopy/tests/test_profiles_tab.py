"""The Profiles tab: saved profiles and backups, managing them, and the one Export."""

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
from PyQt6.QtWidgets import QInputDialog, QMessageBox

from kloopy import file_dialogs, profile_library as lib, profiles_tab
from kloopy.devices import MODELS_BY_ID
from kloopy.hid_device import MockPloopyDevice
from kloopy.keycodes import QK_MACRO, parse_keycode as K
from kloopy.layer_views import LayerPickDialog
from kloopy.macros import MacroSlot, MacroStep
from kloopy.main_window import MainWindow
from kloopy.profiles import Profile, ProfileStore, load_layout_json

YES, NO = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No


class ProfilesTabTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = qt_app()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.store = ProfileStore(base_dir=self.tmp / "cfg")
        self.dev = MockPloopyDevice(model=MODELS_BY_ID["aplus"])
        self.win = MainWindow(device=self.dev, store=self.store)
        self.addCleanup(self.win.close)
        self.tab = self.win.profiles_tab
        # never the real trash
        trash = mock.patch.object(profiles_tab, "move_to_trash", side_effect=lambda p: p.unlink() or True)
        self.trash = trash.start()
        self.addCleanup(trash.stop)

    def profile(self, name, device="aplus", when="2026-12-20T10:00:00", **kw):
        model = MODELS_BY_ID[device]
        p = Profile(name=name, keymap=[[K("KC_A")] * model.cols] * 8, layer_names=[f"L{i}" for i in range(8)],
                    device=device, created_at=when, **kw)
        path = self.store.save_profile(p)
        self.win._refresh_profile_list()
        return path

    def backup(self, stamp, device="aplus", label="pre_flash"):
        path = self.store.backups_dir / f"backup_{device}_{stamp}_{label}.json"
        when = f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:8]}T{stamp[9:11]}:{stamp[11:13]}:00"
        path.write_text(json.dumps({"device": device, "created_at": when, "layers": [{"keys": []}] * 8}))
        return path

    def ask(self, *names):
        return mock.patch.object(QInputDialog, "getText", side_effect=[(n, n is not None) for n in names])

    def test_list_newest_first_with_contents(self):
        self.profile("Old", when="2026-12-01T08:00:00")
        self.profile("New", macros=[MacroSlot("m", [MacroStep("tap", 4)]), MacroSlot()], notes="for work")
        self.profile("Nano", device="nano2")
        (self.store.profiles_dir / "broken.json").write_text("{")
        self.win._refresh_profile_list()
        self.assertEqual(self.tab.names(), ["New", "Old"])
        it = self.tab.tree.topLevelItem(0)
        self.assertEqual((it.text(1), it.text(2)), ("2026-12-20 10:00", "8 layers · 1 macro"))
        self.assertIn("1 for other trackballs hidden", self.tab.lbl_info.text())
        self.tab.chk_this_model.setChecked(False)
        self.assertIn("Nano", self.tab.names())
        self.assertFalse(self.tab.tree.isColumnHidden(profiles_tab.DEVICE))
        self.tab.edt_search.setText("work")
        self.assertEqual(self.tab.names(), ["New"])

    def test_layer_files_say_which_layer(self):
        with self.ask("My VLC"):
            self.win._set_layer_name(4, "VLC")
            self.win._save_layer(4)
        self.assertEqual(self.tab.tree.topLevelItem(0).text(2), "Layer: VLC")

    def test_save_selects_the_new_one(self):
        self.tab.rb_backups.setChecked(True)
        with self.ask("Daily"):
            self.tab.btn_save.click()
        self.assertFalse(self.tab.backups)
        self.assertTrue(self.tab.selected().name.endswith("Daily"))
        self.assertIn("settings", self.tab.selected().contents)

    def test_rename_keeps_the_rest_and_never_overwrites(self):
        path = self.profile("One", notes="n")
        data = json.loads(path.read_text())
        path.write_text(json.dumps({**data, "from_a_newer_kloopy": 1}))
        self.profile("Two")
        self.tab.select(path)
        with self.ask("Two", "", "Three & more") as ask:  # taken, empty, fine
            self.tab._rename()
        self.assertIn("already", ask.call_args_list[1][0][2])
        self.assertEqual(sorted(self.tab.names()), ["Three & more", "Two"])
        self.assertFalse(path.exists())
        new = json.loads(self.tab.selected_path().read_text())
        self.assertEqual((new["name"], new["from_a_newer_kloopy"], new["layers"]),
                         ("Three & more", 1, data["layers"]))
        self.assertEqual(list(self.store.profiles_dir.glob("*.tmp")), [])

    def test_duplicate_and_notes(self):
        path = self.profile("One")
        self.tab.select(path)
        self.assertEqual(lib.free_name(self.store, "One"), "One (copy)")
        with self.ask("One (copy)"):
            self.tab._copy("Duplicate")
        self.assertEqual(self.tab.selected().name, "One (copy)")
        self.assertEqual(lib.free_name(self.store, "One"), "One (copy 2)")
        with mock.patch.object(QInputDialog, "getMultiLineText", return_value=(" for the sofa ", True)):
            self.tab._notes()
        self.assertEqual(self.tab.lbl_info.text(), "Notes: for the sofa")
        self.assertEqual(load_layout_json(self.tab.selected_path()).notes, "for the sofa")
        self.assertEqual(load_layout_json(path).notes, "")

    def test_delete_asks_and_uses_the_trash(self):
        path = self.profile("One")
        self.tab.select(path)
        with mock.patch.object(QMessageBox, "question", return_value=NO):
            self.tab._delete()
        self.assertTrue(path.exists())
        with mock.patch.object(QMessageBox, "question", return_value=YES):
            self.tab._delete()
        self.trash.assert_called_once_with(path)
        self.assertEqual(self.tab.names(), [])
        self.assertFalse(self.tab.btn_preview.isEnabled())

    def test_without_a_trash_it_asks_again(self):
        path = self.profile("One")
        self.tab.select(path)
        self.trash.side_effect = lambda p: False
        with mock.patch.object(QMessageBox, "question", side_effect=[YES, NO]):
            self.tab._delete()
        self.assertTrue(path.exists())
        with mock.patch.object(QMessageBox, "question", side_effect=[YES, YES]):
            self.tab._delete()
        self.assertFalse(path.exists())

    def test_backups_say_why_and_can_be_restored_or_kept(self):
        before = self.dev.get_keymap()
        backup = self.win._backup_and_push_undo("pre_import_vlc")
        self.dev.set_keycode(0, 0, K("KC_Z"))
        self.win.reconnect_device()
        self.tab.rb_backups.setChecked(True)
        self.assertEqual(self.tab.names(), ["before importing vlc"])
        self.tab.select(backup)
        with self.ask("Before VLC"):
            next(a for a in self.tab.build_menu().actions() if a.text().startswith("Keep as")).trigger()
        self.assertEqual(self.tab.names(), ["Before VLC"])
        self.tab.rb_backups.setChecked(True)
        self.tab.select(backup)
        self.tab.btn_preview.click()
        self.assertIsNotNone(self.win._preview)
        with mock.patch.object(QMessageBox, "question", return_value=YES):
            self.assertTrue(self.win.commit_preview())
        self.assertEqual(self.dev.get_keymap(), before)

    def test_reasons_in_plain_words(self):
        for label, words in (("pre_factory_reset", "before resetting the button map"), ("pre_flash", "before flashing"),
                             ("pre_keyboard_layout", "before changing the keyboard layout"),
                             ("copy_layer_1_to_2", "before copying layer 1 to layer 2"),
                             ("pre_kde_layer3", "before setting up layer 3 for KDE"),
                             ("left_hand", "before setting up for the left hand"),
                             ("cli_import_my_file", "before importing my_file"), ("pre_some_thing", "before some thing")):
            self.assertEqual(lib.backup_reason(f"backup_aplus_20261224-135237_{label}"), words)

    def test_replace_with_current(self):
        path = self.profile("Work", notes="for work")
        self.tab.select(path)
        self.dev.set_keycode(0, 0, K("KC_Z"))
        self.win.reconnect_device()
        before = path.read_text()

        def click():
            next(a for a in self.tab.build_menu().actions() if a.text().startswith("Replace with")).trigger()

        with mock.patch.object(QMessageBox, "question", return_value=NO):
            click()
        self.assertEqual(path.read_text(), before)
        with mock.patch.object(QMessageBox, "question", return_value=YES):
            click()
        now = load_layout_json(path)
        self.assertEqual((now.name, now.notes, now.keymap[0][0], now.complete), ("Work", "for work", K("KC_Z"), True))
        self.assertEqual(self.tab.names(), ["Work"])

    def test_what_cannot_be_replaced(self):
        path = self.profile("Nano", device="nano2")
        self.tab.chk_this_model.setChecked(False)
        self.tab.select(path)
        self.assertFalse([a for a in self.tab.build_menu().actions() if a.text().startswith("Replace")])

    def test_a_damaged_file_is_named(self):
        (self.store.profiles_dir / "broken.json").write_text("{")
        self.win._refresh_profile_list()
        self.assertIn("1 file can't be read: broken.json.", self.tab.lbl_info.text())
        (self.store.profiles_dir / "list.json").write_text("[]")
        self.win._refresh_profile_list()
        self.assertIn("2 files can't be read: broken.json, list.json.", self.tab.lbl_info.text())

    def test_tidy_up_keeps_the_newest_of_each_trackball(self):
        old = self.backup("20261101-080000")
        unwritten = self.backup("20261101-070000", label="not_written_vlc")
        nano = self.backup("20261001-080000", device="nano2")
        for i in range(lib.KEEP_BACKUPS):
            self.backup(f"202612{i % 28 + 1:02d}-{i:02d}0000" if i < 24 else f"20261224-10{i:02d}00")
        self.tab.rb_backups.setChecked(True)
        self.assertEqual([e.path for e in lib.old_backups(self.store)], [old])
        with mock.patch.object(QMessageBox, "question", return_value=NO):
            self.tab.tidy_up()
        self.assertTrue(old.exists())
        with mock.patch.object(QMessageBox, "question", return_value=YES):
            self.tab.tidy_up()
        self.assertFalse(old.exists())
        self.assertTrue(unwritten.exists() and nano.exists())
        with mock.patch.object(QMessageBox, "information") as info:
            self.tab.tidy_up()
        self.assertIn("Nothing to do", info.call_args[0][2])

    def export(self, call, choose, file):
        """Run an export: `choose` acts on the layer dialog; returns the file it wrote."""
        def run(dlg):
            choose(dlg)
            return LayerPickDialog.DialogCode.Accepted
        with mock.patch.object(LayerPickDialog, "exec", run), \
                mock.patch.object(file_dialogs, "save_file", return_value=(str(self.tmp / file), "")) as save:
            call()
        self.offered = save.call_args[0][3]
        return self.tmp / file

    def test_one_export_for_the_trackball(self):
        out = self.export(self.win._save_layout_json, lambda d: None, "all.json")
        self.assertIsNone(load_layout_json(out).layer_indices)
        self.assertEqual(json.loads(out.read_text())["name"], "all")
        out = self.export(self.win._save_layout_json, lambda d: d.check([2, 4]), "some")
        self.assertEqual(load_layout_json(out.with_suffix(".json")).layer_indices, [2, 4])

        def via(dlg):
            dlg.check([])
            self.assertFalse(dlg.ok_button.isEnabled())
            dlg.cmb_format.setCurrentIndex(1)
            self.assertTrue(dlg.ok_button.isEnabled())
            self.assertFalse(dlg.tree.isEnabled())
        out = self.export(self.win._save_layout_json, via, "v.layout.json")
        self.assertEqual(self.offered, "ploopy-aplus.layout.json")
        self.assertEqual(len(json.loads(out.read_text())["layers"]), 8)
        self.assertIn("vendorProductId", json.loads(out.read_text()))

    def test_export_a_saved_profile_not_the_trackball(self):
        path = self.profile("Mine")
        self.tab.select(path)
        self.dev.set_keycode(0, 0, K("KC_Z"))
        out = self.export(lambda: self.win._export_saved_profile(path), lambda d: None, "x.json")
        self.assertEqual(json.loads(out.read_text())["name"], "Mine")
        self.assertEqual(load_layout_json(out).keymap[0][0], K("KC_A"))

    def test_export_some_layers_of_a_layer_file(self):
        full = self.win._full_profile("two")
        full.keymap = [list(r) for r in full.keymap]
        full.keymap[2][0], full.keymap[4][0] = QK_MACRO, QK_MACRO + 1
        full.macros = [MacroSlot("a", [MacroStep("tap", 4)]), MacroSlot("b", [MacroStep("tap", 5)])]
        path = self.store.save_profile(self._layers(full, [2, 4]))
        out = self.export(lambda: self.win._export_saved_profile(path), lambda d: d.check([4]), "one.json")
        got = load_layout_json(out)
        self.assertEqual((got.layer_indices, list(got.layer_macros), list(got.layer_wheels)), ([4], [1], [4]))

    @staticmethod
    def _layers(full, layers):
        from kloopy.layer_transfer import make_layer_profile
        return make_layer_profile(full, layers)


if __name__ == "__main__":
    unittest.main()
