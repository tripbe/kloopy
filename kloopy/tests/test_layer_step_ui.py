"""Layer up / layer down and "Gestures on / off" ending at rest, in the windows."""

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

from kloopy import custom_channel as cc, custom_tabs  # noqa: E402
from kloopy.basic_ui import ActionTiles  # noqa: E402
from kloopy.custom_channel import WHEEL_MODE_CUSTOM_KEYS, WHEEL_MODE_INHERIT, CustomFwConfig  # noqa: E402
from kloopy.devices import MODEL_APLUS, MODELS_BY_ID  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402
from kloopy.keycodes import LAYER_DOWN, LAYER_UP, wheel_turn_problem  # noqa: E402
from kloopy.main_window import MainWindow  # noqa: E402
from kloopy.pages import BASIC, EXPERT  # noqa: E402
from kloopy.profiles import ProfileStore  # noqa: E402
from kloopy.way_out import stuck_layers  # noqa: E402

STEPS = {LAYER_UP, LAYER_DOWN}


class LayerStepUiTests(unittest.TestCase):
    def setUp(self):
        self.app = qt_app()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

    def window(self, mode=EXPERT, model="aplus", old=False, **kw):
        if old:  # firmware from before layer up / down
            p = mock.patch("kloopy.hid_device.CAP3_LAYER_STEP", 0)
            p.start()
            self.addCleanup(p.stop)
        store = ProfileStore(base_dir=self.base)
        store.update_ui_state(mode=mode)
        win = MainWindow(device=MockPloopyDevice(model=MODELS_BY_ID[model], **kw), store=store)
        self.addCleanup(lambda: (win.custom_fw_panel.mark_saved(), win.close()))
        return win

    def turning(self, win, target="cw", col=7):
        win.show_page("buttons")
        win._on_button_selected(col)
        win.wheel_target_buttons[target].setChecked(True)

    def test_offered_only_with_the_firmware(self):
        for model in ("aplus", "nano2", "adept"):
            for old in (False, True):
                with self.subTest(model=model, old=old):
                    win = self.window(model=model, old=old)
                    codes = {a.code for a in win.picker.catalog()}
                    self.assertEqual(STEPS <= codes, not old)
                    self.assertEqual(bool(STEPS & codes), not old)
                    form = win.picker.layer_form
                    self.assertEqual(form.cmb_kind.findData(LAYER_UP) >= 0, not old)
                    for tiles in (win.picker.tiles, win.custom_fw_panel.gest_tiles):
                        self.assertEqual([b.isHidden() for b in tiles.step_tiles], [old, old])
                    mock.patch.stopall()

    def test_search_form_and_tile(self):
        win = self.window()
        win._on_button_selected(2)
        win.picker.search.setText("layer up")
        self.assertIn(LAYER_UP, win.picker.shown_codes())
        win.picker.search.clear()
        win.picker.select("layers")
        form = win.picker.layer_form
        form.cmb_kind.setCurrentIndex(form.cmb_kind.findData(LAYER_DOWN))
        self.assertTrue(form.cmb_layer.isHidden())
        form.btn_apply.click()
        self.assertEqual(win.keymap[0][2], LAYER_DOWN)
        form.cmb_kind.setCurrentIndex(0)
        self.assertFalse(form.cmb_layer.isHidden())
        win.set_ui_mode(BASIC)
        win._on_button_selected(3)
        win.picker.tiles.step_tiles[0].click()
        self.assertEqual(win.keymap[0][3], LAYER_UP)

    def test_gesture(self):
        win = self.window(BASIC, layer_gestures=True)
        win.show_page("gestures")
        win.custom_fw_panel.gest_tiles.step_tiles[0].click()
        self.assertEqual(win.custom_fw_panel.gesture_code(), LAYER_UP)

    def test_what_a_wheel_can_do(self):
        for code in (0x0106, 0xA9, 0xD1, 0x0000):
            self.assertIsNone(wheel_turn_problem(code, False))
        for code in (LAYER_UP, 0x7700, 0x5203 | 0x60, 0x7E47):
            self.assertIsNone(wheel_turn_problem(code, True), hex(code))
            self.assertTrue(wheel_turn_problem(code, False), hex(code))
        for code in (0x5220 | 1, 0x7E44, 0x7E45, 0x7E4F, 0x2204, 0x5280 | 1):  # held, slots, one-shot
            self.assertTrue(wheel_turn_problem(code, True), hex(code))

    def test_wheel_choice(self):
        win = self.window()
        self.turning(win)
        win._wheel_preset_buttons["Layers"].click()
        wl = win.custom_fw_panel.cfg.wheels.layers[0]
        self.assertEqual((wl.right_mode, wl.right_cw, wl.right_ccw), (WHEEL_MODE_CUSTOM_KEYS, LAYER_UP, LAYER_DOWN))
        self.assertTrue(win._wheel_preset_buttons["Layers"].isChecked())
        win.picker._choose(0x7E45)  # held only
        self.assertEqual(wl.right_cw, LAYER_UP)
        self.assertIn("when a wheel turns", win.picker.hint.text())
        win.picker._choose(0x7700)
        self.assertEqual(win.custom_fw_panel.cfg.wheels.layers[0].right_cw, 0x7700)

    def test_wheel_with_older_firmware(self):
        win = self.window(old=True)
        self.turning(win)
        self.assertNotIn("Layers", win._wheel_preset_buttons)
        win.picker._choose(0x0106)
        win.picker._choose(0x7700)
        win._apply_keycode_to_selected(0x7700)
        self.assertEqual(win.custom_fw_panel.cfg.wheels.layers[0].right_cw, 0x0106)

    def test_tiles_for_a_wheel(self):
        tiles = ActionTiles()
        self.addCleanup(tiles.deleteLater)
        tiles.set_layer_step(True)
        tiles.set_current(None, False, wheel_turn=True)
        self.assertTrue(tiles.step_tiles[0].isEnabled())
        self.assertFalse(tiles.btn_scroll.isEnabled())
        self.assertIn("turning a wheel", tiles.btn_scroll.toolTip())
        tiles.set_current(None, False)
        self.assertTrue(tiles.btn_scroll.isEnabled())

    def test_typed_wheel_keys(self):
        win = self.window()
        panel = win.custom_fw_panel
        self.turning(win)
        win._wheel_preset_buttons["Layers"].click()
        with mock.patch.object(custom_tabs.QMessageBox, "information") as said:
            win.edt_ctx_wheel_cw.setText("PKC_DRAG_SCROLL")
            win._on_ctx_wheel_edited()
            self.assertEqual(said.call_count, 1)
            self.assertEqual(win.edt_ctx_wheel_cw.text(), "PKC_LAYER_UP")
            panel.wheel_layer_combo.setCurrentIndex(0)
            panel.edt_right_cw.setText("MO(3)")
            panel._on_wheel_layer_edited()
            self.assertEqual(said.call_count, 2)
            self.assertEqual(panel.edt_right_cw.text(), "PKC_LAYER_UP")
        self.assertEqual(panel.cfg.wheels.layers[0].right_cw, LAYER_UP)

    def _wheel_map(self, own_on_3):
        km = [[0x0001] * MODEL_APLUS.cols for _ in range(8)]
        km[0] = [0xD1] * MODEL_APLUS.cols
        km[3][2] = 0x05
        cfg = CustomFwConfig()
        for wl in cfg.wheels.layers[1:]:
            wl.left_mode = wl.right_mode = WHEEL_MODE_INHERIT
        wl = cfg.wheels.layers[0]
        wl.right_mode, wl.right_cw, wl.right_ccw = WHEEL_MODE_CUSTOM_KEYS, LAYER_UP, LAYER_DOWN
        if own_on_3:
            cfg.wheels.layers[3].right_mode = cc.WHEEL_MODE_VOLUME
        return km, cfg

    def test_way_back_by_wheel(self):
        self.assertEqual(stuck_layers(*self._args(False)), {})
        self.assertIn("wheel", stuck_layers(*self._args(True))[3])

    def _args(self, own):
        km, cfg = self._wheel_map(own)
        return km, MODEL_APLUS, cfg

    def test_warning_and_its_cure(self):
        win = self.window()
        km, cfg = self._wheel_map(True)
        win._write_full_keymap(km)
        win._store_wheel_config(cfg)
        self.assertFalse(win.stuck_row.isHidden())
        self.assertIn("wheel", win.lbl_stuck.text())
        act = next(a for a in win.build_way_back_menu(3).actions() if "right wheel" in a.text())
        act.trigger()
        self.assertEqual(win.custom_fw_panel.cfg.wheels.layers[3].right_mode, WHEEL_MODE_INHERIT)
        self.assertTrue(win.stuck_row.isHidden())

    def test_gestures_end_at_rest(self):
        for mode in (BASIC, EXPERT):
            win = self.window(mode)
            panel = win.custom_fw_panel
            win.show_page("gestures")
            win.show()
            self.assertTrue(panel.spn_gest_off.isVisible())
            self.assertEqual(panel.spn_gest_off.value(), 3)
            panel.spn_gest_off.setValue(0)
            self.assertEqual(panel.spn_gest_off.text(), "never")
            win._settle_settings()
            self.assertEqual(panel.client.read_gestures().auto_off_s, 0)
        win = self.window(old=True)
        win.show_page("gestures")
        win.show()
        panel = win.custom_fw_panel
        self.assertFalse(panel.spn_gest_off.isVisible())
        panel.cfg.gestures.auto_off_s = 7
        self.assertEqual(panel.collect_config_from_ui().gestures.auto_off_s, 7)

    def test_any_button_ends_gestures(self):
        for mode in ("basic", "expert"):
            win = self.window(mode)
            panel = win.custom_fw_panel
            win.show_page("gestures")
            win.show()
            self.assertTrue(panel.chk_gest_button.isVisible())
            self.assertFalse(panel.chk_gest_button.isChecked())
            panel.chk_gest_button.click()
            win._settle_settings()
            self.assertTrue(panel.client.read_all().extras.button_ends_gestures)  # it is on the trackball
            win._undo()
            self.assertFalse(panel.client.read_all().extras.button_ends_gestures)
            self.assertFalse(panel.chk_gest_button.isChecked())
        win.device.button_end = False  # older firmware
        win.reconnect_device()
        self.assertFalse(panel.chk_gest_button.isVisible())
        panel.cfg.extras.button_ends_gestures = True
        self.assertTrue(panel.collect_config_from_ui().extras.button_ends_gestures)


if __name__ == "__main__":
    unittest.main()
