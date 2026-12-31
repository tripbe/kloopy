"""The window's left-hand mode and the restoring of a layer's defaults (left_hand.py)."""

import copy
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from tests_support import qt_app  # noqa: E402
from PyQt6.QtWidgets import QDialog, QMessageBox  # noqa: E402

from kloopy import handedness as hand  # noqa: E402
from kloopy.custom_channel import (  # noqa: E402
    WHEEL_MODE_HORIZ_SCROLL as HORIZ, WHEEL_MODE_INHERIT as INHERIT, WHEEL_MODE_VERT_SCROLL as VERT,
    WHEEL_MODE_VOLUME as VOLUME, CustomChannelClient, WheelLayerConfig,
)
from kloopy.devices import MODELS_BY_ID  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402
from kloopy.keycodes import (  # noqa: E402
    KDE_LAYER3_PRESET, MIRROR_KEY, QK_TG, QK_TO, STOCK_LEFT_LAYER, ploopy_mouse_items_for_model,
)
from kloopy.layer_transfer import make_layer_profile  # noqa: E402
from kloopy.left_hand import RestoreLayerDialog  # noqa: E402
from kloopy.main_window import MainWindow  # noqa: E402
from kloopy.shortcut_builder import KdeLayer3Dialog  # noqa: E402
from kloopy.pages import BASIC, EXPERT  # noqa: E402
from kloopy.profiles import Profile, ProfileStore, load_layout_json, save_layout_json  # noqa: E402
from kloopy.saving import ON_SAVE  # noqa: E402

T = 0x0001
A_PLUS = MODELS_BY_ID["aplus"]
Accepted = QDialog.DialogCode.Accepted


class HandCase(unittest.TestCase):
    def setUp(self):
        self.app = qt_app()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.store = ProfileStore(base_dir=self.base / "cfg")
        self.info = mock.patch.object(QMessageBox, "information")
        self.info.start()
        self.addCleanup(self.info.stop)

    def window(self, custom=True, model="aplus", setup=None, names=None, **kw):
        """setup(keymap, config): what is on the trackball."""
        self.dev = dev = MockPloopyDevice(model=MODELS_BY_ID[model], simulate_custom_firmware=custom, **kw)
        keymap = dev.get_keymap()
        if custom:
            client = CustomChannelClient(dev.xfer)
            client.probe_telemetry()
            cfg = client.read_all()
            if setup:
                setup(keymap, cfg)
            client.write_all(cfg, save=True)
        elif setup:
            setup(keymap, None)
        dev.set_keymap(keymap)
        if names:
            from kloopy.macros import MacroNames
            MacroNames(self.store.base_dir, "layer_names.json").set(model, names)
        win = MainWindow(device=dev, store=self.store)
        win._ask = self.ask = mock.Mock(return_value=True)
        self.addCleanup(lambda: (win.discard_pending(drafts=True), win.custom_fw_panel.mark_saved(), win.close()))
        return win

    def state(self, win):
        client = win.custom_fw_panel.client
        return self.dev.get_keymap(), client.read_all().to_dict() if client else None

    def cfg(self, win):
        return win.custom_fw_panel.client.read_all()


def old_left(keymap, cfg):
    """The older way, with a left layer of the user's own."""
    keymap[0][:8] = [0x04 + i for i in range(8)]
    keymap[1][:8] = STOCK_LEFT_LAYER
    keymap[1][2] = T
    keymap[3][0] = QK_TO | 1
    cfg.hardware.left_handed = True
    cfg.wheels.layers[1] = WheelLayerConfig(left_mode=HORIZ, right_mode=VERT)


def old_right(keymap, _cfg):
    keymap[1][:8] = STOCK_LEFT_LAYER


class SwitchTests(HandCase):
    def test_changes_sides_in_one_step_and_undo(self):
        for mode in (EXPERT, BASIC):
            with self.subTest(mode=mode):
                win = self.window(setup=lambda km, cfg: (
                    km[4].__setitem__(0, 0x10), setattr(cfg.wheels, "invert_left", True),
                    cfg.wheels.layers.__setitem__(3, WheelLayerConfig(left_mode=VOLUME))))
                win.set_ui_mode(mode)
                before = self.state(win)
                box = win.custom_fw_panel.chk_hw_lefty if mode == EXPERT else self.basic_box(win)
                with mock.patch.object(win.store, "save_full_backup", wraps=win.store.save_full_backup) as backup:
                    box.click()
                backup.assert_called_once()
                self.assertTrue(box.isChecked())
                keymap, cfg = self.dev.get_keymap(), self.cfg(win)
                self.assertEqual(keymap, [hand.mirror_row(A_PLUS, r) for r in before[0]])
                self.assertEqual((keymap[4][5], cfg.wheels.layers[3].right_mode), (0x10, VOLUME))
                self.assertTrue(cfg.hardware.mirrored and cfg.wheels.invert_right)
                self.assertFalse(cfg.hardware.left_handed)
                self.assertEqual(len(win._undo_stack), 1)
                win._undo()
                self.assertFalse(box.isChecked())
                self.assertEqual(self.state(win), before)
                box.click()
                box.click()  # and back to the right hand
                self.assertEqual(self.state(win), before)

    def basic_box(self, win):
        from PyQt6.QtWidgets import QCheckBox
        return next(b for b in win.findChildren(QCheckBox) if "left hand" in b.text())

    def test_no_means_no(self):
        win = self.window()
        before = self.state(win)
        self.ask.return_value = False
        for box in (win.custom_fw_panel.chk_hw_lefty, self.basic_box(win)):
            box.click()
            self.assertFalse(box.isChecked())
        self.assertEqual((self.state(win), win._undo_stack), (before, []))

    def test_unsaved_edits(self):
        win = self.window()
        win.set_saving_mode(ON_SAVE)
        win._write_single_keycode(0, 0, 0x10)
        before = self.dev.get_keymap()
        button = QMessageBox.StandardButton
        with mock.patch.object(QMessageBox, "question", return_value=button.Cancel):
            win.change_hand()
        self.assertEqual((self.dev.get_keymap(), win.keymap[0][0]), (before, 0x10))
        with mock.patch.object(QMessageBox, "question", return_value=button.Save):
            win.change_hand()
        self.assertEqual(self.dev.get_keymap()[0][5], 0x10)
        self.assertEqual(win.pending_items(), [])

    def test_other_settings_keep_the_hand(self):
        win = self.window()
        win.change_hand()
        win.custom_fw_panel.spn_sniper_dpi.setValue(450)
        win._settle_settings()
        self.assertEqual((self.cfg(win).hardware.mirrored, self.cfg(win).hardware.sniper_dpi), (True, 450))
        win._undo()  # only the DPI
        self.assertTrue(self.cfg(win).hardware.mirrored)

    def test_where_it_is_shown(self):
        for kw, there in (({}, True), ({"custom": False}, False), ({"model": "nano2"}, False),
                          ({"model": "adept"}, False)):
            with self.subTest(**kw):
                win = self.window(**kw)
                self.assertEqual(not win.custom_fw_panel.chk_hw_lefty.isHidden(), there and win._has_custom_fw)
                if not there:
                    before = self.dev.get_keymap()
                    self.assertFalse(win.change_hand())
                    self.ask.assert_not_called()
                    self.assertEqual(self.dev.get_keymap(), before)

    def test_not_in_a_preview(self):
        win = self.window()
        win.open_preview(copy.deepcopy(win._snapshot().profile), Path("Test"))
        self.assertFalse(win.change_hand())
        self.ask.assert_not_called()
        win._leave_preview()

    def test_older_kloopy_firmware(self):
        win = self.window()
        self.dev.build_date, self.dev.can_set_layer = "", False  # from before 0.5
        win.reconnect_device()
        self.assertEqual(win.custom_fw_panel.telemetry.build_date, "")
        before = self.dev.get_keymap()
        self.assertTrue(win.change_hand())
        self.assertEqual(self.dev.get_keymap()[0], hand.mirror_row(A_PLUS, before[0]))
        win.reconnect_device()
        self.assertTrue(win.custom_fw_panel.chk_hw_lefty.isChecked())

    def test_gestures_stay(self):
        win = self.window(layer_gestures=True)
        before = self.dev.get_keymap()
        win.change_hand()
        self.assertEqual([r[8:] for r in self.dev.get_keymap()], [r[8:] for r in before])


class OfferTests(HandCase):
    def connect(self, setup, **kw):
        win = self.window(setup=setup, **kw)
        win._offer_timer.setInterval(10 ** 8)  # the tests call _offer_tick(); a slow computer must not be first
        win.show()
        self.app.processEvents()
        return win

    def test_converts_the_older_way(self):
        win = self.connect(old_left, names={1: "Mine", 2: "Two"})
        win._save_layer_action_names({1: {0x00D3: "Wheel click"}})
        win.layer_combo.setCurrentIndex(1)
        before = self.state(win)
        self.assertTrue(win.custom_fw_panel.chk_hw_lefty.isChecked())
        self.assertEqual(win.layer_bar.fixed, {0, 1})
        win._offer_tick()
        keymap, cfg = self.dev.get_keymap(), self.cfg(win)
        self.assertEqual(keymap[0][:8], STOCK_LEFT_LAYER[:2] + [0x06] + STOCK_LEFT_LAYER[3:])
        self.assertEqual((set(keymap[1]), keymap[3][0]), ({T}, QK_TO))
        self.assertEqual((cfg.hardware.left_handed, cfg.hardware.mirrored), (False, True))
        self.assertEqual((cfg.wheels.layers[0].left_mode, cfg.wheels.layers[1].left_mode), (HORIZ, INHERIT))
        self.assertEqual(win.layer_names[:3], ["L0: Mine", "L1: Custom 1", "L2: Two"])
        self.assertEqual(win.layer_action_names[0], {0x00D3: "Wheel click"})
        self.assertEqual((win.current_layer, win.layer_bar.fixed), (0, {0}))
        self.assertTrue(win.custom_fw_panel.chk_hw_lefty.isChecked())
        win._undo()
        self.assertEqual(self.state(win), before)
        self.assertEqual(win.layer_names[1], "L1: Mine")

    def test_not_now_leaves_it_and_asks_once(self):
        win = self.connect(old_left)
        self.ask.return_value = False
        before = self.state(win)
        win._offer_tick()
        win._offer_tick()
        win.reconnect_device()
        win._offer_tick()
        self.assertEqual(self.ask.call_count, 1)
        self.assertEqual(self.state(win), before)
        self.assertEqual(win.layer_names[1], "L1: Base (Left)")
        win.custom_fw_panel.chk_hw_lefty.click()  # the same offer
        self.assertEqual(self.ask.call_count, 2)
        self.assertEqual(self.ask.call_args.args[2], "Convert")
        self.assertTrue(win.custom_fw_panel.chk_hw_lefty.isChecked())
        self.assertEqual(self.state(win), before)

    def test_each_trackball_is_asked_for_itself(self):
        win = self.connect(old_left)
        self.ask.return_value = False
        for serial, asked in (("E6614103E7", 1), ("E6614103E7", 1), ("E6614103E8", 2), ("", 3), ("", 3)):
            with mock.patch.object(win, "_look_up_serial", return_value=serial):
                win.reconnect_device()
            win._offer_tick()
            self.assertEqual(self.ask.call_count, asked)
        kept = "".join(p.read_text() for p in self.store.base_dir.rglob("*.json"))
        self.assertIn("model:aplus:convert", kept)
        self.assertNotIn("E6614103", kept)  # only a hash

    def test_clears_the_unused_left_layer(self):
        win = self.connect(old_right)
        before = self.state(win)
        win._offer_tick()
        self.assertEqual(self.ask.call_args.args[2], "Clear layer 1")
        self.assertEqual(set(self.dev.get_keymap()[1]), {T})
        self.assertEqual(self.dev.get_keymap()[0], before[0][0])
        win._undo()
        self.assertEqual(self.state(win), before)

    def test_nothing_to_offer(self):
        for setup, kw in ((None, {}), (old_right, {"custom": False}), (None, {"model": "nano2"}), (None, {"model": "adept"}),
                          (lambda km, cfg: setattr(cfg.hardware, "mirrored", True), {})):
            win = self.connect(setup, **kw)
            win._offer_tick()
            self.ask.assert_not_called()

    def test_waits_for_a_flash_and_leaves_previews_alone(self):
        win = self.connect(old_left)
        win._build_flash_dialog = mock.Mock(isVisible=lambda: True, is_busy=lambda: False)
        win._offer_tick()
        self.ask.assert_not_called()
        win._build_flash_dialog = None
        win.open_preview(copy.deepcopy(win._snapshot().profile), Path("Test"))
        win._offer_tick()
        self.ask.assert_not_called()
        win._leave_preview()
        win.hide()
        win._offer_tick()
        self.ask.assert_not_called()
        win.show()
        win._offer_tick()
        self.ask.assert_called_once()


class LayerTests(HandCase):
    def test_layer_1_is_a_normal_layer(self):
        win = self.window()
        self.assertEqual((win.layer_bar.fixed, win.layer_names[1]), ({0}, "L1: Custom 1"))
        win.set_ui_mode(BASIC)
        self.assertIn(1, win._unused_layers())
        win._set_layer_name(1, "Video")
        self.assertNotIn(1, win._unused_layers())
        win._set_layer_name(1, "")
        win = self.window(custom=False)
        self.assertEqual((win.layer_bar.fixed, win.layer_names[1]), ({0, 1}, "L1: Base (Left)"))
        self.assertIn(1, win._hidden_layers() | {win.current_layer})
        for model in ("nano2", "adept"):
            win = self.window(model=model)
            self.assertEqual(win.layer_bar.fixed, {0})
            self.assertEqual(win.layer_names, [win.model.layer_names[i] for i in range(len(win.layer_names))])

    def restore(self, win, layer, parts=None):
        def run(dlg):
            self.offered = {k: b.text() for k, b in dlg.boxes.items()}
            self.assertEqual(dlg.chosen(), set(dlg.boxes))  # all ticked
            for k, b in dlg.boxes.items():
                b.setChecked(parts is None or k in parts)
            return Accepted
        with mock.patch.object(RestoreLayerDialog, "exec", run):
            next(a for a in win.layer_bar.build_menu(layer).actions() if a.text().startswith("Restore this")).trigger()

    def test_restore_a_layer(self):
        def setup(km, cfg):
            km[0][0] = km[2][0] = 0x10
            cfg.wheels.layers[2] = WheelLayerConfig(left_mode=HORIZ)
            cfg.leds.layer_hs[2] = (7, 200)
            cfg.leds.layer_fx[2] = "pulse"
        for left in (False, True):
            with self.subTest(left=left):
                win = self.window(setup=lambda km, cfg: (setup(km, cfg), setattr(cfg.hardware, "mirrored", left)),
                                  names={2: "Mine"})
                before, want = self.state(win), hand.layer_defaults(A_PLUS, 2, left)
                self.restore(win, 2)
                self.assertEqual(set(self.offered), {"buttons", "wheel", "led", "name"})
                keymap, cfg = self.dev.get_keymap(), self.cfg(win)
                self.assertEqual((keymap[2], cfg.wheels.layers[2]), (want.keys, want.wheel))
                self.assertEqual((tuple(cfg.leds.layer_hs[2]), cfg.leds.layer_fx[2]), (tuple(want.color), "auto"))
                self.assertEqual((win.layer_names[2], keymap[0][0]), ("L2: Control", 0x10))
                self.assertEqual(len(win._undo_stack), 1)
                win._undo()
                self.assertEqual((self.state(win), win.layer_names[2]), (before, "L2: Mine"))
                self.restore(win, 0, {"buttons"})
                self.assertEqual(self.dev.get_keymap()[0], hand.layer_defaults(A_PLUS, 0, left).keys)
                self.assertEqual(self.cfg(win).wheels.layers[0].to_dict(), before[1]["wheels"]["layers"][0])

    def test_restore_the_older_left_layer(self):
        win = self.window(setup=old_left)
        self.restore(win, 1)
        self.assertEqual(self.dev.get_keymap()[1][:8], STOCK_LEFT_LAYER)  # not empty: it starts there
        wheel = self.cfg(win).wheels.layers[1]
        self.assertEqual((wheel.left_mode, wheel.right_mode), (HORIZ, VERT))

    def test_restore_elsewhere(self):
        for kw, parts in (({"custom": False}, {"buttons", "name"}), ({"model": "nano2"}, {"buttons", "name"}),
                          ({"model": "adept", "layer_gestures": True}, {"buttons", "name"})):
            with self.subTest(**kw):
                win = self.window(setup=lambda km, _c: km[0].__setitem__(0, 0x10), **kw)
                self.restore(win, 0)
                self.assertEqual(set(self.offered), parts)
                self.assertEqual("gestures" in self.offered["buttons"], "layer_gestures" in kw)
                self.assertEqual(self.dev.get_keymap()[0], win.model.factory_keymap_list()[0])
        win = self.window(custom=False)
        self.restore(win, 1)
        self.assertEqual(self.dev.get_keymap()[1], STOCK_LEFT_LAYER)

    def test_restore_in_a_preview(self):
        win = self.window(setup=lambda km, _c: km[0].__setitem__(0, 0x10))
        before = self.state(win)
        win.open_preview(copy.deepcopy(win._snapshot().profile), Path("Test"))
        self.restore(win, 0)
        self.assertEqual(win.keymap[0][0], A_PLUS.factory_keymap[0][0])
        win._leave_preview()
        self.assertEqual(self.state(win), before)

    def test_mirror_key_is_not_offered(self):
        self.assertNotIn(MIRROR_KEY, [c for _l, c in ploopy_mouse_items_for_model("aplus", True)])
        self.assertIn(MIRROR_KEY, [c for _l, c in ploopy_mouse_items_for_model("aplus", False)])


class ResetTests(HandCase):
    def lefty(self, **kw):
        win = self.window(**kw)
        win.change_hand()
        return win

    def yes(self):
        return mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes)

    def test_reset_settings_keeps_the_hand(self):
        win = self.lefty()
        want = self.cfg(win).wheels
        cfg = win.custom_fw_panel.collect_config_from_ui()
        cfg.wheels.layers[0] = WheelLayerConfig(left_mode=VOLUME)
        cfg.hardware.sniper_dpi = 500
        win._store_wheel_config(cfg)
        before = self.state(win)
        with self.yes():
            win.custom_fw_panel._reset_defaults()
        got = self.cfg(win)
        self.assertTrue(got.hardware.mirrored)
        self.assertEqual((got.wheels.layers, got.hardware.sniper_dpi), (want.layers, 300))
        win._undo()
        self.assertEqual(self.state(win), before)

    def test_reset_settings_with_the_older_way(self):
        win = self.window(setup=old_left)
        with self.yes():
            win.custom_fw_panel._reset_defaults()
        got = self.cfg(win)
        self.assertTrue(got.hardware.left_handed)
        self.assertEqual((got.wheels.layers[1].left_mode, got.wheels.layers[1].right_mode), (HORIZ, VERT))

    def test_reset_the_button_map(self):
        win = self.lefty()
        want = self.dev.get_keymap()
        win._write_single_keycode(0, 0, 0x10)
        with self.yes():
            win._restore_factory_defaults()
        self.assertEqual(self.dev.get_keymap(), want)
        win = self.window(model="nano2")
        with self.yes():
            win._restore_factory_defaults()
        self.assertEqual(self.dev.get_keymap(), win.model.factory_keymap_list())

    def test_after_a_flash(self):
        win = self.lefty()
        mine = self.dev.get_keymap()
        self.dev.set_keymap(A_PLUS.factory_keymap_list())  # the flash reset the map, not the settings
        win._after_flash(mine)
        self.assertEqual(self.dev.get_keymap(), mine)
        self.dev.set_keymap(A_PLUS.factory_keymap_list())
        self.assertIn("left hand", win._after_flash(None))
        self.assertEqual(self.dev.get_keymap(), mine)
        self.assertTrue(self.cfg(win).hardware.mirrored)

    def test_after_a_flash_that_reset_the_older_way(self):
        win = self.window(setup=old_left)
        self.dev.set_keymap(A_PLUS.factory_keymap_list())
        self.assertIn("left hand", win._after_flash(None))
        self.assertEqual(self.dev.get_keymap()[1][:8], STOCK_LEFT_LAYER)  # its base layer isn't empty

    def test_kde_layer(self):
        for left in (False, True):
            win = self.lefty() if left else self.window()
            with mock.patch.object(KdeLayer3Dialog, "exec", return_value=Accepted):
                win._run_kde_layer3_wizard()
            keymap = self.dev.get_keymap()
            want = list(KDE_LAYER3_PRESET)
            self.assertEqual(keymap[3], hand.mirror_row(A_PLUS, want) if left else want)
            self.assertEqual(keymap[0][3 if left else 2], QK_TG | 3)
            self.assertEqual(keymap[3][3 if left else 2], T)
        win = self.window(layer_gestures=True)  # its rows are longer than the preset
        with mock.patch.object(KdeLayer3Dialog, "exec", return_value=Accepted):
            win._run_kde_layer3_wizard()
        self.assertEqual(len(self.dev.get_keymap()[3]), 16)


class FileTests(HandCase):
    def full(self, left=False):
        win = self.window(setup=lambda km, cfg: (km[4].__setitem__(0, 0x10), cfg.wheels.layers.__setitem__(
            4, WheelLayerConfig(left_mode=VOLUME))))
        if left:
            win.change_hand()
        return copy.deepcopy(win._snapshot().profile)

    def test_a_whole_profile_brings_its_hand(self):
        p = self.full(left=True)
        win = self.window()
        win.open_preview(p, Path("Test"))
        self.assertTrue(any("left hand" in n for n in win._preview.notes))
        asked = []
        with mock.patch.object(QMessageBox, "question", side_effect=lambda *a, **k: asked.append(a[2])
                               or QMessageBox.StandardButton.Yes):
            self.assertTrue(win.commit_preview())
        self.assertIn("Set up for the left hand", asked[0])
        self.assertEqual(self.dev.get_keymap(), p.keymap)
        self.assertTrue(self.cfg(win).hardware.mirrored)
        win._apply_whole_profile(self.full(), "x", "Done")
        self.assertEqual(win._hand_note(p) != "", True)

    def test_same_hand_or_unknown(self):
        win = self.window()
        self.assertEqual(win._hand_note(self.full()), "")
        p = self.full()
        p.custom_config = None
        win = self.window()
        self.assertEqual(win._hand_note(p), "")
        win.change_hand()
        self.assertIn("doesn't say", win._hand_note(p))

    def test_one_layer_changes_to_the_hand_in_use(self):
        full = self.full()
        layer = make_layer_profile(full, [4])
        self.assertEqual(layer.hand, "right")
        path = save_layout_json(self.base / "l.json", layer)
        loaded = load_layout_json(path, expected_model=A_PLUS)
        self.assertEqual(loaded.hand, "right")
        for source in (loaded, full):  # a layer file, or one layer of a whole profile
            win = self.window()
            win.change_hand()
            win._apply_layer_import(source, {4: 5}, path)
            self.assertEqual((self.dev.get_keymap()[5][5], self.dev.get_keymap()[5][0]), (0x10, T))
            self.assertEqual(self.cfg(win).wheels.layers[5].right_mode, VOLUME)
            self.assertIn("mirrored for your left hand", " ".join(win._import_notes))
        win = self.window()
        win._apply_layer_import(loaded, {4: 5}, path)
        self.assertEqual((self.dev.get_keymap()[5][0], win._import_notes), (0x10, []))
        loaded.hand = ""  # not known: as it is
        win.change_hand()
        win._apply_layer_import(loaded, {4: 6}, path)
        self.assertEqual(self.dev.get_keymap()[6][0], 0x10)

    def test_the_layer_files_we_ship_say_their_hand(self):
        root = Path(__file__).resolve().parents[2] / "presets"
        seen = 0
        for f in root.rglob("*.json"):
            d = json.loads(f.read_text(encoding="utf-8"))
            if isinstance(d, dict) and d.get("scope") == "layers":
                self.assertEqual(d.get("hand"), "right" if d["device"] == "aplus" else None, f.name)
                seen += 1
        self.assertGreater(seen, 20)

    def test_older_default_names_are_no_names(self):
        p = self.full()
        p.layer_names[:3] = ["L0: Base (Right)", "L1: Base (Left)", "L2: Mine"]
        win = self.window()
        win._apply_whole_profile(p, "x", "Done")
        self.assertEqual(win.layer_names[:3], ["L0: Base", "L1: Custom 1", "L2: Mine"])


if __name__ == "__main__":
    unittest.main()
