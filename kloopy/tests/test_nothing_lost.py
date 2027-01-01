"""Profiles, backups, layer files and Undo when something is in the way: no room, no cable, other firmware."""

import contextlib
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
from tests_support import patch_window, qt_app  # noqa: E402
from PyQt6.QtWidgets import QInputDialog, QMessageBox

from kloopy import macros as macro_file
from kloopy.custom_channel import WHEEL_MODE_CUSTOM_KEYS, CustomChannelClient, CustomFwConfig
from kloopy.devices import MODEL_APLUS, MODELS_BY_ID
from kloopy.hid_device import HidDeviceError, MockPloopyDevice
from kloopy.keycodes import QK_MACRO, set_action_names
from kloopy.layer_transfer import plan_import
from kloopy.macros import MacroNames, MacroSlot, MacroStep
from kloopy.main_window import MainWindow
from kloopy.profiles import ProfileStore, load_whole_layout_json, save_layout_json

A, B = 0x0004, 0x0005


def macro(name, text):
    return MacroSlot(name, [MacroStep("text", text)])


def whole_file(layers=8, **more):
    return {"schema": "kloopy-profile-v1", "device": "aplus", "name": "Whole",
            "layers": [{"name": f"L{i}: N{i}", "keys": ["KC_B"] * 8} for i in range(layers)], **more}


class WindowCase(unittest.TestCase):
    def setUp(self):
        qt_app()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(set_action_names, {})
        self.tmp, self.boxes, self.windows = Path(tmp.name), [], 0
        for name in ("warning", "information", "question"):
            def box(*args, _name=name, **_kw):
                self.boxes.append((_name, args[1], args[2]))
                return QMessageBox.StandardButton.Yes
            patcher = mock.patch.object(QMessageBox, name, box)
            patcher.start()
            self.addCleanup(patcher.stop)

    def window(self, **device):
        self.windows += 1
        dev = MockPloopyDevice(model=MODELS_BY_ID["aplus"], **device)
        win = MainWindow(device=dev, store=ProfileStore(base_dir=self.tmp / f"cfg{self.windows}"))

        def close():
            if win._preview is not None:
                win._leave_preview()
            with mock.patch.object(win, "_confirm_unsaved", return_value=True):
                win.close()
            win.deleteLater()
        self.addCleanup(close)
        return win, dev

    def file(self, data, name="in.json"):
        path = self.tmp / name
        path.write_text(json.dumps(data))
        return path

    def told(self, kind="warning"):
        return [text for k, _title, text in self.boxes if k == kind]


class FileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def test_a_full_disk_leaves_the_old_file(self):
        store = ProfileStore(base_dir=self.tmp)
        names = MacroNames(self.tmp)
        names.set("aplus", {0: "Mail"}, "one")
        store.update_ui_state(page="keys")
        profile = self.profile()
        path = store.save_profile(profile)
        old = path.read_text()

        with full_disk():
            with self.assertRaises(OSError):
                store.save_profile(profile)
            names.set("aplus", {0: "Other"}, "two")
            store.update_ui_state(page="other")
        self.assertEqual(path.read_text(), old)
        self.assertEqual(names.get("aplus", "one"), {0: "Mail"})
        self.assertEqual(store.load_ui_state()["page"], "keys")
        self.assertEqual([p for p in self.tmp.rglob("*.tmp")], [])

    def profile(self):
        from kloopy.profiles import Profile
        return Profile("P", [[A] * 8], ["L0"])

    def test_names_that_cant_be_read_are_kept_aside(self):
        path = self.tmp / "macro_names.json"
        path.write_text('{"serial": {"0": "Ma')
        MacroNames(self.tmp).set("aplus", {1: "New"})
        self.assertEqual(MacroNames(self.tmp).get("aplus"), {1: "New"})
        self.assertEqual((self.tmp / "macro_names.unreadable").read_text(), '{"serial": {"0": "Ma')

    def test_two_backups_in_one_second(self):
        store = ProfileStore(base_dir=self.tmp)
        with mock.patch("kloopy.profiles.datetime") as clock:
            clock.now.return_value.strftime.return_value = "20260101-120000"
            clock.now.return_value.isoformat.return_value = "2026-01-01T12:00:00"
            paths = {store.save_full_backup(self.profile(), "pre_undo") for _ in range(3)}
        self.assertEqual(len(paths), 3)
        self.assertTrue(all(p.exists() for p in paths))

    def test_a_link_stays_a_link(self):
        real = self.tmp / "real.json"
        real.write_text("{}")
        link = self.tmp / "link.json"
        try:
            link.symlink_to(real)
        except OSError:
            self.skipTest("no links here")
        macro_file.write_file(link, "new")
        self.assertTrue(link.is_symlink())
        self.assertEqual(real.read_text(), "new")

    def test_many_savers_at_once_and_nothing_left_behind(self):
        """Kloopy, the guide and the training may save the same file at the same moment."""
        import threading

        path, failed = self.tmp / "shared.json", []

        def save(n):
            try:
                for _ in range(30):
                    macro_file.write_file(path, json.dumps([n] * 2000))
            except OSError as exc:
                failed.append(exc)

        threads = [threading.Thread(target=save, args=(n,)) for n in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        if os.name != "nt":  # Windows refuses to replace a file that is being replaced: an error, but nothing broken
            self.assertEqual(failed, [])
        self.assertEqual(len(set(json.loads(path.read_text()))), 1)
        self.assertEqual([p.name for p in self.tmp.glob(".shared*")], [])

    def test_a_failed_save_keeps_the_old_file(self):
        path = self.tmp / "x.json"
        path.write_text("old")
        with mock.patch("kloopy.platform_support.os.replace", side_effect=OSError(28, "full")), \
             self.assertRaises(OSError):
            macro_file.write_file(path, "new")
        self.assertEqual(path.read_text(), "old")
        self.assertEqual([p.name for p in self.tmp.glob(".x*")], [])

    def test_everything_saves_this_way(self):
        """No module has a hand-made copy of write_file again."""
        import kloopy

        for source in Path(kloopy.__file__).parent.glob("*.py"):
            if source.name != "platform_support.py":
                self.assertNotRegex(source.read_text(encoding="utf-8"), r"with_suffix\([\"'][.\w]*\.?tmp", source.name)


@contextlib.contextmanager
def full_disk():
    """Files take their first 20 characters, then the disk is full."""
    real = open

    def opened(path, mode="r", *a, **k):
        f = real(path, mode, *a, **k)
        if "r" in mode:
            return f
        write = f.write

        def half(text):
            write(text[:20])
            raise OSError(28, "No space left on device")

        return mock.MagicMock(wraps=f, write=half, __enter__=lambda s: s, __exit__=lambda *_a: f.close())

    with mock.patch("kloopy.platform_support.open", opened, create=True):
        yield


class ExportTests(WindowCase):
    def test_gestures_per_layer_stay_in_the_exported_file(self):
        win, dev = self.window(layer_gestures=True, more_settings=True)
        win._write_single_keycode(3, 10, A)
        for path in (win.store.save_profile(win._full_profile("x")),
                     win.store.save_full_backup(win._snapshot().profile, "test")):
            out = save_layout_json(self.tmp / "out.json", load_whole_layout_json(path))
            before, after = (json.loads(p.read_text()) for p in (path, out))
            self.assertEqual(before["layers"], after["layers"])
            self.assertEqual(len(after["layers"][3]["keys"]), 16)
            self.assertEqual(before["custom_fw"], after["custom_fw"])

    def test_a_second_profile_in_the_same_minute(self):
        win, _dev = self.window()
        with mock.patch.object(QInputDialog, "getText", return_value=("", True)), \
                patch_window("prefixed_profile_name", return_value="A+ now"):
            win._save_profile()
            win._save_profile()
        self.assertEqual(len(win.profile_store.list_profiles()), 2)


class UndoTests(WindowCase):
    def test_a_failed_undo_can_be_tried_again(self):
        win, dev = self.window()
        win._write_single_keycode(0, 0, A)
        win.import_layout_from_path(self.file(whole_file()))
        steps = len(win._undo_stack)
        with mock.patch.object(dev, "set_keymap", side_effect=HidDeviceError("cable out")):
            win._undo()
        self.assertEqual(len(win._undo_stack), steps)
        self.assertTrue(win.btn_undo.isEnabled())
        win._undo()
        self.assertEqual(len(win._undo_stack), steps - 1)
        self.assertEqual(dev.get_keymap()[0][0], A)

    def test_so_can_one_where_only_the_settings_failed(self):
        cfg = CustomFwConfig()
        cfg.gestures.threshold = 77
        win, dev = self.window()
        before = win.custom_fw_panel.client.read_all().gestures.threshold
        win.import_layout_from_path(self.file(whole_file(custom_fw=cfg.to_dict())))
        steps = len(win._undo_stack)
        with mock.patch.object(CustomChannelClient, "write_all", side_effect=HidDeviceError("cable out")):
            win._undo()
        self.assertEqual(len(win._undo_stack), steps)
        win._undo()
        self.assertEqual(win.custom_fw_panel.client.read_all().gestures.threshold, before)

    def test_an_unfinished_macro_isnt_thrown_away(self):
        win, _dev = self.window()
        win.import_layout_from_path(self.file(whole_file()))
        steps = len(win._undo_stack)
        win.macro_editor.append_steps([MacroStep("text", "draft")])
        self.assertTrue(win.macro_editor.is_dirty())
        win._undo()
        self.assertEqual(len(win._undo_stack), steps)
        self.assertTrue(win.macro_editor.is_dirty())

    def test_steps_from_before_firmware_with_more_cells(self):
        win, _dev = self.window()
        win._write_single_keycode(0, 0, A)
        win.import_layout_from_path(self.file(whole_file()))
        wide = MockPloopyDevice(model=MODEL_APLUS, layer_gestures=True, more_settings=True)
        wide.set_keycode(3, 10, B)
        win.device = wide
        win.reconnect_device()
        self.assertEqual(len(win.keymap[0]), 16)
        while win._undo_stack:
            win._undo()
        self.assertEqual({len(row) for row in win.keymap}, {16})
        self.assertEqual(win.keymap[3][10], B)  # what the old map says nothing about


class FittingTests(WindowCase):
    def test_layers_that_dont_fit_are_named(self):
        win, dev = self.window(initial_keymap=MODEL_APLUS.factory_keymap_list(4))
        win.import_layout_from_path(self.file(whole_file()))
        self.assertEqual(len(dev.get_keymap()), 4)
        self.assertTrue(any("layers 4, 5, 6, 7" in t for t in self.told("information")), self.boxes)

    def test_gestures_that_dont_fit_are_named(self):
        data = whole_file()
        data["layers"][3]["keys"] = ["KC_B"] * 16
        win, _dev = self.window()
        path = self.file(data)
        win._load_and_apply_profile(path)
        self.assertTrue(any("gestures of layer 3" in t for t in self.told("information")), self.boxes)

    def test_macros_that_dont_fit(self):
        data = {"schema": "kloopy-profile-v1", "scope": "layers", "device": "aplus", "name": "M",
                "layers": [{"layer": 5, "name": "L5: M", "keys": ["MC_0"] + ["KC_TRNS"] * 7}],
                "layer_macros": [{"slot": 0, "name": "big", "steps": [{"kind": "text", "value": "x" * 900}] * 5}]}
        win, dev = self.window()
        before = dev.get_keymap()
        self.assertFalse(win._load_and_apply_profile(self.file(data)))
        self.assertEqual(len(self.told()), 1)
        self.assertEqual((dev.get_keymap(), win._undo_stack), (before, []))


class BackupTests(WindowCase):
    def full_disk(self):
        return mock.patch.object(ProfileStore, "save_full_backup", side_effect=OSError("No space left on device"))

    def test_the_preview_stays_open(self):
        win, dev = self.window()
        before = dev.get_keymap()
        win.import_layout_from_path(self.file(whole_file()), confirm=True)
        self.assertIsNotNone(win._preview)
        win._write_single_keycode(0, 0, A)
        with self.full_disk():
            self.assertFalse(win.commit_preview())
        self.assertIsNotNone(win._preview)
        self.assertEqual((win.keymap[0][0], dev.get_keymap()), (A, before))
        self.assertEqual(len(self.told()), 1)
        self.assertTrue(win.commit_preview())
        self.assertEqual(dev.get_keymap()[0][0], A)
        self.assertEqual(len(win._undo_stack), 1)
        win._undo()
        self.assertEqual(dev.get_keymap(), before)

    def test_nothing_is_written_without_one(self):
        win, dev = self.window()
        before = dev.get_keymap()
        path = self.file(whole_file())
        with self.full_disk():
            win._load_and_apply_profile(path)
            win._copy_layer(0, 5)
        self.assertEqual((dev.get_keymap(), win._undo_stack), (before, []))
        self.assertEqual(len(self.told()), 2)


class LayerFileTests(WindowCase):
    def with_wheel_macro(self):
        win, _dev = self.window(more_settings=True, layer_gestures=True)
        win._write_macros([macro("a", "a"), MacroSlot(), MacroSlot(), macro("Volume", "v")])
        client = win.custom_fw_panel.client
        cfg = client.read_all()
        wheel = cfg.wheels.layers[5]
        wheel.left_mode, wheel.left_cw = WHEEL_MODE_CUSTOM_KEYS, QK_MACRO + 3
        cfg.long.keys[5][2] = QK_MACRO + 3
        client.write_all(cfg)
        win.reconnect_device()
        return win

    def test_macros_of_a_wheel_and_a_long_flick_travel_along(self):
        path = self.tmp / "layer.json"
        self.with_wheel_macro().save_layout_to_path(path, layers=[5])
        data = json.loads(path.read_text())
        self.assertEqual([m["name"] for m in data["layer_macros"]], ["Volume"])
        other, _dev = self.window(more_settings=True, layer_gestures=True)
        other._write_macros([macro("x", "1"), macro("y", "2"), macro("z", "3"), macro("Mine", "4")])
        other._load_and_apply_profile(path)
        cfg = other.custom_fw_panel.client.read_all()
        slot = cfg.wheels.layers[5].left_cw - QK_MACRO
        self.assertEqual(other.macro_editor.saved_slots()[slot].name, "Volume")
        self.assertEqual(other.macro_editor.saved_slots()[3].name, "Mine")
        self.assertEqual(cfg.long.keys[5][2], QK_MACRO + slot)

    def test_a_copied_layer_takes_its_long_flicks(self):
        win = self.with_wheel_macro()
        win._copy_layer(5, 6)
        keys = win.custom_fw_panel.client.read_all().long.keys
        self.assertEqual(keys[6], keys[5])
        self.assertEqual(keys[6][2], QK_MACRO + 3)

    def test_an_empty_slot_that_something_runs_isnt_free(self):
        path = self.tmp / "layer.json"
        self.with_wheel_macro().save_layout_to_path(path, layers=[5])
        profile = load_whole_layout_json(path)
        keymap = [[1] * 8 for _ in range(8)]
        keymap[1][0] = QK_MACRO  # runs the empty macro 0
        plan = plan_import(keymap, [MacroSlot() for _ in range(4)], profile, {5: 5}, busy={1})
        self.assertEqual(plan.macro_moves, {3: 2})


if __name__ == "__main__":
    unittest.main()
