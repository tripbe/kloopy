"""Preview mode: a file shown in the main window before it is on the trackball."""

import copy
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tests_support import qt_app  # noqa: E402
from PyQt6.QtWidgets import QInputDialog, QMessageBox

from kloopy.custom_channel import CustomFwConfig
from kloopy.devices import MODELS_BY_ID
from kloopy.hid_device import HidDeviceError, MockPloopyDevice
from kloopy.keycodes import QK_TG, action_names, set_action_names
from kloopy.macros import load_action_names, load_layer_action_names
from kloopy.main_window import MainWindow
from kloopy.preview_mode import switches_to
from kloopy.profiles import ProfileStore, load_layout_json

YES, NO = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No
DISCARD, CANCEL = QMessageBox.StandardButton.Discard, QMessageBox.StandardButton.Cancel


def layer_file(source=5, name="VLC"):
    return {"schema": "kloopy-profile-v1", "scope": "layers", "device": "aplus", "name": name,
            "layers": [{"layer": source, "name": f"L{source}: {name}",
                        "keys": ["KC_SPACE", "KC_F", "KC_M"] + ["KC_TRNS"] * 5,
                        "action_names": {"0x002C": "Play / Pause"}}]}


def whole_file():
    cfg = CustomFwConfig()
    cfg.gestures.threshold = 77
    return {"schema": "kloopy-profile-v1", "device": "aplus", "name": "Whole",
            "layers": [{"name": "L%d: N%d" % (i, i), "keys": ["KC_A"] * 8} for i in range(8)],
            "macros": [{"name": "Run", "steps": [{"kind": "text", "value": "r"}]}],
            "custom_fw": cfg.to_dict()}


class PreviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = qt_app()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(set_action_names, {})
        self.tmp = Path(tmp.name)
        self.live = MockPloopyDevice(model=MODELS_BY_ID["aplus"])
        for col in range(8):
            for layer in (4, 5, 6, 7):
                self.live.set_keycode(layer, col, 1)
        self.store = ProfileStore(base_dir=self.tmp / "cfg")
        self.win = MainWindow(device=self.live, store=self.store)
        self.addCleanup(self.close_window)
        self.answers, self.asked = [], []
        for name in ("warning", "information"):  # never wait for a click
            box = mock.patch.object(QMessageBox, name, side_effect=AssertionError)
            box.start()
            self.addCleanup(box.stop)
        patcher = mock.patch.object(QMessageBox, "question", self.answer)
        patcher.start()
        self.addCleanup(patcher.stop)

    def answer(self, *args, **_kw):
        self.asked.append(args[2])
        return self.answers.pop(0)

    def close_window(self):
        if self.win._preview is not None:
            self.win._leave_preview()
        self.win.custom_fw_panel.mark_saved()
        self.win.close()

    def open(self, data):
        path = self.tmp / "file.json"
        path.write_text(json.dumps(data))
        self.assertTrue(self.win.import_layout_from_path(path, confirm=True))
        return self.win._preview

    def state(self):
        return (self.live.get_keymap(), bytes(self.live._macro_buf),
                self.win._preview.live.client.read_all().to_dict() if self.win._preview
                else self.win.custom_fw_panel.client.read_all().to_dict(),
                load_action_names(self.store.base_dir), load_layer_action_names("aplus", self.store.base_dir))

    def test_the_simulated_copy_equals_the_trackball(self):
        self.win.custom_fw_panel.client.write_wheel_layer(2, copy.deepcopy(self.win.custom_fw_panel.cfg.wheels.layers[1]))
        self.win.reconnect_device()
        st = self.open(layer_file())
        self.assertEqual(st.baseline.key(), st.snapshot.key())

    def test_nothing_is_written_before_confirming_and_discard_restores(self):
        before = self.state()
        set_action_names({0x2C: "Mine"})
        st = self.open(layer_file())
        self.assertEqual(st.target, 5)  # the file's own layer is empty
        self.assertEqual(self.win.keymap[5][:3], [0x2C, 0x09, 0x10])
        self.assertEqual(self.win.layer_action_names[5][0x2C], "Play / Pause")
        self.win._save_action_names({0x04: "Typed in the preview"})
        self.assertEqual(self.state(), before)
        self.assertFalse(self.win.preview_bar.isHidden())
        self.answers = [DISCARD]
        self.assertTrue(self.win.close_preview("closing", always_ask=False))
        self.assertIs(self.win.device, self.live)
        self.assertIs(self.win.store, self.store)
        self.assertTrue(self.win.preview_bar.isHidden())
        self.assertEqual(self.state(), before)
        self.assertNotIn(0x04, action_names())
        self.assertEqual(self.win.layer_bar.tabText(5).count("●"), 0)

    def test_whole_file_put_on_trackball_and_undone(self):
        before = self.state()
        self.open(whole_file())
        self.assertEqual(self.state(), before)
        self.answers = [NO]
        self.assertFalse(self.win.commit_preview())
        self.assertIsNotNone(self.win._preview)
        self.assertIn("Typing text or system shortcuts: Run", self.asked[0])
        self.assertIn("Settings (gestures", self.asked[0])
        self.answers = [YES]
        self.assertTrue(self.win.commit_preview())
        self.assertIsNone(self.win._preview)
        self.assertEqual(self.live.get_keymap()[7], [4] * 8)
        self.assertEqual(self.win.custom_fw_panel.client.read_all().gestures.threshold, 77)
        self.assertEqual(self.win.macro_editor.saved_slots()[0].name, "Run")
        self.assertIn("N7", self.win.layer_names[7])
        self.win._undo()
        self.assertEqual(self.state(), before)

    def test_edits_in_the_preview_are_written_too(self):
        st = self.open(layer_file())
        self.win.selected_col = 4
        self.win._apply_keycode_to_selected(0x0015)
        self.assertIn(4, self.win._preview.changes.buttons[st.target])
        self.win._save_layer_action_names({st.target: {0x0015: "Record"}})
        self.assertNotIn(st.target, load_layer_action_names("aplus", self.store.base_dir))
        self.answers = [CANCEL]
        self.assertFalse(self.win.close_preview("closing", always_ask=False))  # asks: it was edited
        self.answers = [YES]
        self.assertTrue(self.win.commit_preview())
        self.assertEqual(self.live.get_keymap()[st.target][4], 0x0015)
        self.assertEqual(load_layer_action_names("aplus", self.store.base_dir)[st.target][0x0015], "Record")

    def test_target_and_get_there_with(self):
        st = self.open(layer_file())
        self.win._preview_set_target(6)
        self.assertEqual(self.win.keymap[6][0], 0x2C)
        self.assertEqual(self.win.keymap[5][0], 1)
        old = self.win.keymap[0][4]
        self.win._preview_set_reach(4)
        self.assertEqual(self.win.keymap[0][4], QK_TG | 6)
        self.win._preview_set_reach(3)
        self.assertEqual((self.win.keymap[0][4], self.win.keymap[0][3]), (old, QK_TG | 6))
        self.assertFalse(self.win._preview_edited())
        self.answers = [YES]
        self.assertTrue(self.win.commit_preview())
        self.assertEqual(self.live.get_keymap()[0][3], QK_TG | 6)
        self.assertNotIn("Nothing leads", self.asked[-1])

    def test_a_layer_with_the_same_name_is_updated(self):
        self.win.layer_names_store.set("aplus", {6: "VLC"})
        self.assertEqual(self.open(layer_file()).target, 6)

    def test_now_shows_the_trackball_and_cannot_be_edited(self):
        st = self.open(layer_file())
        self.assertEqual(self.win.canvas._changed_cols, {0, 1, 2})
        self.assertIn("●", self.win.layer_bar.tabText(st.target))
        self.win.preview_bar.rb_now.setChecked(True)
        self.assertEqual(self.win.canvas._keycodes[0], 1)
        self.assertFalse(self.win.canvas.isEnabled())
        self.win.preview_bar.rb_preview.setChecked(True)
        self.assertEqual(self.win.canvas._keycodes[0], 0x2C)
        self.assertTrue(self.win.canvas.isEnabled())

    def test_unplugged_keeps_the_preview(self):
        self.open(layer_file())
        with mock.patch.object(self.live, "get_keymap", side_effect=HidDeviceError("gone")), \
             mock.patch.object(QMessageBox, "warning") as warned:
            self.assertFalse(self.win.commit_preview())
        self.assertTrue(warned.called)
        self.assertIsNotNone(self.win._preview)

    def test_changed_meanwhile_is_said(self):
        self.open(layer_file())
        self.live.set_keycode(1, 0, 0x0004)
        self.answers = [YES]
        self.assertTrue(self.win.commit_preview())
        self.assertIn("was changed since", self.asked[-1])
        self.assertEqual(self.live.get_keymap()[1][0], 0x0004)  # not in the preview: stays

    def test_saved_as_a_profile_in_the_real_folder(self):
        self.open(layer_file())
        with mock.patch.object(QInputDialog, "getText", return_value=("Mine", True)):
            self.win._preview_save_profile()
        self.assertEqual(len(self.store.list_profiles()), 1)
        self.assertEqual(len(self.win.profiles_tab.names()), 1)

    def test_now_saves_and_exports_the_trackball(self):
        now = self.live.get_keymap()
        self.open(layer_file())
        self.win.preview_bar.rb_now.setChecked(True)
        self.assertIn("Current", self.win.preview_bar.btn_save.text())
        with mock.patch.object(QInputDialog, "getText", return_value=("Before", True)):
            self.win.preview_bar.btn_save.click()
        saved = self.store.load_profile(self.store.list_profiles()[0], expected_model=MODELS_BY_ID["aplus"])
        self.assertEqual(saved.keymap, now)
        self.assertNotIn(5, saved.layer_action_names)
        self.win.save_layout_to_path(self.tmp / "out.layout.json", via_format=True)
        self.assertEqual(load_layout_json(self.tmp / "out.layout.json").keymap, now)
        self.win.preview_bar.rb_preview.setChecked(True)
        self.assertIn("Preview", self.win.preview_bar.btn_save.text())
        self.assertEqual(self.win.keymap[5][0], 0x2C)

    def test_file_dialogs_remember_the_folder(self):
        from kloopy import file_dialogs

        chosen = self.tmp / "mine" / "a.json"
        chosen.parent.mkdir()
        target = "kloopy.file_dialogs.QFileDialog.getOpenFileName"
        with mock.patch(target, return_value=(str(chosen), "")) as dlg:
            file_dialogs.open_file(self.win, "layout", "t", "f")
            self.assertEqual(dlg.call_args[0][2], str(file_dialogs.REPO_DIR))
        with mock.patch(target, return_value=("", "")) as dlg:  # cancelled: still remembered
            file_dialogs.open_file(self.win, "layout", "t", "f")
            self.assertEqual(file_dialogs.last_dir("open_layout", self.tmp), chosen.parent)
            self.assertEqual(dlg.call_args[0][2], str(chosen.parent))
            file_dialogs.open_file(self.win, "firmware", "t", "f")
            self.assertEqual(dlg.call_args[0][2], str(file_dialogs.REPO_DIR))
        chosen.parent.rmdir()  # the folder is gone
        self.assertEqual(file_dialogs.last_dir("open_layout", self.tmp), self.tmp)

    def test_flashing_and_switching_are_off(self):
        self.open(layer_file())
        dev = self.win.device
        self.win.switch_device_model(MODELS_BY_ID["adept"])
        self.win._open_build_flash_dialog()
        self.win._toggle_live_test(True)
        self.assertIs(self.win.device, dev)
        self.assertFalse(self.win._poll_timer.isActive())
        self.assertFalse(self.win.device_combo.isEnabled())

    def test_import_window_closes_for_the_preview(self):
        from kloopy.github_dialog import GitHubFilesDialog

        data = json.dumps(layer_file()).encode()
        with mock.patch.object(GitHubFilesDialog, "exec", lambda dlg: dlg.importProfile.emit("vlc.json", data)), \
             mock.patch.object(GitHubFilesDialog, "accept") as closed:
            self.win._open_import_dialog()
        self.assertTrue(closed.called)
        self.assertEqual(self.win._preview.target, 5)

    def test_the_preview_says_what_the_file_left_out(self):
        from kloopy import main_window as mw

        real = mw.load_layout_json

        def load(*a, **kw):
            p = real(*a, **kw)
            p.import_notes = ["One macro was left out."]
            return p

        with mock.patch.object(mw, "load_layout_json", load):
            self.open(layer_file())
        self.assertIn("One macro was left out.", self.win.preview_bar.lbl_changes.text())

    def test_closing_the_window_asks(self):
        self.open(layer_file())
        self.answers = [CANCEL]
        self.assertFalse(self.win.close())
        self.assertIsNotNone(self.win._preview)

    def test_switches_to(self):
        for code in (0x5225, 0x5265, 0x5205, 0x5285, 0x52C5, 0x4504):
            self.assertTrue(switches_to(code, 5), hex(code))
        self.assertFalse(switches_to(0x5224, 5))


if __name__ == "__main__":
    unittest.main()
