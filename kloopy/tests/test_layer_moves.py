"""One layer at a time: save, load, copy, move, and mapping several layers."""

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
from PyQt6.QtWidgets import QInputDialog, QMessageBox, QMenu

from kloopy import file_dialogs
from kloopy.devices import MODELS_BY_ID
from kloopy.hid_device import MockPloopyDevice
from kloopy.keycodes import parse_keycode, remap_layer_key, set_action_names
from kloopy.layer_transfer import plan_import
from kloopy.layer_views import LayerPickDialog
from kloopy.main_window import MainWindow
from kloopy.profiles import ProfileStore, load_layout_json

K = parse_keycode
YES, NO = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No


class RemapTests(unittest.TestCase):
    def test_every_kind_of_layer_key(self):
        moves = {4: 6, 6: 4}
        for name in ("MO", "TG", "TO", "DF", "OSL", "TT"):
            self.assertEqual(remap_layer_key(K(f"{name}(4)"), moves), K(f"{name}(6)"), name)
            self.assertEqual(remap_layer_key(K(f"{name}(5)"), moves), K(f"{name}(5)"), name)
        self.assertEqual(remap_layer_key(0x4404, moves), 0x4604)  # layer-tap: 4 or A
        self.assertEqual(remap_layer_key(0x5000 | 4 << 5 | 2, moves), 0x5000 | 6 << 5 | 2)  # LM
        for other in (0x0004, 0x0001, 0x2104, 0x7704, 0x7E4F, 0x0A16):
            self.assertEqual(remap_layer_key(other, moves), other)


class LayerMoveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = qt_app()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(set_action_names, {})
        self.tmp = Path(tmp.name)
        self.dev = MockPloopyDevice(model=MODELS_BY_ID["aplus"], layer_gestures=True)
        self.store = ProfileStore(base_dir=self.tmp / "cfg")
        self.win = MainWindow(device=self.dev, store=self.store)
        self.addCleanup(self.close_window)
        n = self.win.model.cols
        keymap = self.dev.get_keymap()
        keymap[4] = [K("KC_SPC"), K("TG(4)"), K("MO(6)")] + [1] * (n - 3)
        keymap[4][n - 1] = K("KC_F")  # a gesture
        keymap[5] = [1] * n
        keymap[6] = [K("KC_A")] + [1] * (n - 1)
        keymap[0][4] = K("TG(4)")
        self.dev.set_keymap(keymap)
        client = self.win.custom_fw_panel.client
        cfg = client.read_all()
        cfg.wheels.layers[4].left_mode = 6
        cfg.wheels.layers[4].left_cw, cfg.wheels.layers[4].left_ccw = K("KC_B"), K("TO(4)")
        cfg.leds.layer_hs[4], cfg.leds.layer_hs[5] = (10, 200), (20, 210)
        cfg.taphold[0].hold = K("MO(4)")
        cfg.extras.layer_a = 4
        client.write_all(cfg, save=True)
        self.win.reconnect_device()
        self.win._set_layer_name(4, "VLC")
        self.win._save_layer_action_names({4: {K("KC_SPC"): "Play / Pause"}})
        self.ask = mock.patch.object(QMessageBox, "question", return_value=YES).start()
        self.addCleanup(mock.patch.stopall)

    def close_window(self):
        if self.win._preview is not None:
            self.win._leave_preview()
        self.win.custom_fw_panel.mark_saved()
        self.win.close()

    def test_move_to_an_empty_layer_and_undo(self):
        before = self.win._snapshot().key()
        self.win._move_layer(4, 5)
        km, cfg = self.dev.get_keymap(), self.win.custom_fw_panel.client.read_all()
        self.assertEqual(km[5][:3] + km[5][-1:], [K("KC_SPC"), K("TG(5)"), K("MO(6)"), K("KC_F")])
        self.assertEqual(set(km[4]), {1})
        self.assertEqual(km[0][4], K("TG(5)"))
        self.assertEqual((cfg.wheels.layers[5].left_cw, cfg.wheels.layers[5].left_ccw), (K("KC_B"), K("TO(5)")))
        self.assertEqual((cfg.leds.layer_hs[5], cfg.leds.layer_hs[4]), ((10, 200), (20, 210)))
        self.assertEqual((cfg.taphold[0].hold, cfg.extras.layer_a), (K("MO(5)"), 5))
        self.assertEqual(self.win.layer_names[5], "L5: VLC")
        self.assertEqual(self.win.layer_names[4], self.win.model.layer_names[4])
        self.assertEqual(self.win.layer_action_names, {5: {K("KC_SPC"): "Play / Pause"}})
        self.assertEqual(self.win.current_layer, 5)
        self.win._undo()
        self.assertEqual(self.win._snapshot().key(), before)

    def test_used_layers_change_places(self):
        before = self.win._snapshot().key()
        self.win._move_layer(4, 6)
        self.assertIn("change places", self.ask.call_args[0][2])
        km = self.dev.get_keymap()
        self.assertEqual((km[4][0], km[6][0], km[6][2]), (K("KC_A"), K("KC_SPC"), K("MO(4)")))
        self.win._move_layer(6, 4)  # and back again
        self.assertEqual(self.win._snapshot().key(), before)

    def test_named_by_default_keeps_its_name(self):
        self.win._move_layer(3, 5)
        self.assertEqual(self.win.layer_names[5], "L5: KDE Linux")
        self.assertEqual(self.win.layer_names[3], "L3: Custom 3")

    def test_start_layers_stay_and_no_means_no(self):
        before = self.dev.get_keymap()
        self.win._move_layer(0, 5)
        self.win.custom_fw_panel.cfg.hardware.left_handed = True  # the older way: it starts on layer 1
        self.win._refresh_layer_bar()
        self.win._move_layer(4, 1)
        self.ask.assert_not_called()
        self.ask.return_value = NO
        self.win._move_layer(4, 5)
        self.assertEqual(self.dev.get_keymap(), before)

    def test_copy_takes_wheels_and_names(self):
        self.win._copy_layer(4, 5)
        cfg = self.win.custom_fw_panel.client.read_all()
        self.assertEqual(self.dev.get_keymap()[5][1], K("TG(5)"))
        self.assertEqual(self.dev.get_keymap()[0][4], K("TG(4)"))  # still leads to the original
        self.assertEqual(cfg.wheels.layers[5].left_cw, K("KC_B"))
        self.assertEqual(self.win.layer_action_names[5], {K("KC_SPC"): "Play / Pause"})

    def test_save_one_layer_and_load_it_into_another(self):
        with mock.patch.object(QInputDialog, "getText", return_value=("My VLC", True)):
            self.win._save_layer(4)
        path = self.store.list_profiles()[0]
        saved = load_layout_json(path, expected_model=self.win.model)
        self.assertEqual((saved.name, saved.layer_indices), ("My VLC", [4]))
        self.win._import_into = 6
        self.assertTrue(self.win.import_layout_from_path(path, confirm=True))
        self.win._import_into = None
        self.assertEqual(self.win._preview.target, 6)
        self.assertTrue(self.win.commit_preview())
        self.assertEqual(self.dev.get_keymap()[6][:2], [K("KC_SPC"), K("TG(6)")])  # its own number follows
        self.assertEqual(self.win.custom_fw_panel.client.read_all().wheels.layers[6].left_ccw, K("TO(6)"))
        self.assertEqual(self.dev.get_keymap()[4][1], K("TG(4)"))

    def test_load_one_layer_out_of_a_whole_profile(self):
        whole = self.win.save_layout_to_path(self.tmp / "whole.json")
        self.win._import_into = 5
        with mock.patch.object(QInputDialog, "getItem", lambda *a: (a[3][4], True)):
            self.assertTrue(self.win.import_layout_from_path(whole, confirm=True))
        self.assertEqual(self.win._preview.mapping, {4: 5})
        self.win._leave_preview()
        with mock.patch.object(QInputDialog, "getItem", return_value=("", False)):
            self.assertFalse(self.win.import_layout_from_path(whole, confirm=True))
        self.win._import_into = None
        self.assertIsNone(self.win._preview)

    def test_export_one_layer(self):
        out = self.tmp / "v.json"
        with mock.patch.object(file_dialogs, "save_file", return_value=(str(out), "")) as dlg:
            self.win._export_layer(4)
        self.assertEqual(dlg.call_args[0][3], "vlc-aplus.json")
        self.assertEqual(load_layout_json(out, expected_model=self.win.model).layer_indices, [4])

    def test_mapping_several_layers(self):
        prof = self.win._full_profile("p")
        plan = plan_import(self.win.keymap, [], prof, {4: 6, 6: 5}, gesture_col=8)
        self.assertEqual(plan.keymap[6][:3], [K("KC_SPC"), K("TG(6)"), K("MO(5)")])
        self.assertEqual(plan.keymap[5][0], K("KC_A"))
        dlg = LayerPickDialog(self.win, "t", "i", [(4, "L4: VLC", "x"), (6, "L6: B", "y")], [4, 6],
                              targets=self.win.layer_names, mapping={4: 6, 6: 5})
        self.assertEqual(dlg.mapping(), {4: 6, 6: 5})
        dlg.targets[6].setCurrentIndex(6)
        self.assertFalse(dlg.ok_button.isEnabled())
        self.assertIn("layer 6", dlg.lbl_note.text())
        dlg.check([4])
        self.assertTrue(dlg.ok_button.isEnabled())
        self.assertEqual(dlg.mapping(), {4: 6})

    def test_menu(self):
        moves = {a.text(): a for a in self.win.layer_bar.build_menu(4).actions()}
        self.assertTrue(any(t.startswith("Move this layer to") for t in moves))
        for text in ("Save layer to My Profiles…", "Export layer to a file…", "Load a layer into this one…"):
            self.assertIn(text, moves)
        base = next(a for a in self.win.layer_bar.build_menu(0).actions() if a.text().startswith("Move"))
        self.assertFalse(base.menu().isEnabled())

    def test_move_and_swap_are_separate_entries(self):
        def targets(layer):
            menu = self.win.layer_bar.build_menu(layer)
            return {m.title(): [a.text()[:1] for a in m.actions()] for m in menu.findChildren(QMenu)}
        got = targets(4)
        used = [str(i) for i, r in enumerate(self.dev.get_keymap()) if i > 0 and i != 4 and any(k != 1 for k in r)]
        free = [str(i) for i in range(1, 8) if i != 4 and str(i) not in used]
        self.assertTrue(used and free)
        self.assertEqual((got["Move this layer to"], got["Swap this layer with"]), (free, used))
        self.assertIn("Swap this layer (not possible: the trackball starts on it)", targets(0))
        self.win._move_layer(4, int(used[0]))
        self.assertEqual(self.ask.call_args[0][1], "Swap Layers")


if __name__ == "__main__":
    unittest.main()
