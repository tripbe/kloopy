"""A profile carried over to another trackball model."""

import copy
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from tests_support import qt_app  # noqa: E402

from kloopy import keycodes as kc  # noqa: E402
from kloopy import model_transfer as mt  # noqa: E402
from kloopy.basic_ui import basic_name  # noqa: E402
from kloopy.carry_dialog import CarryOverDialog  # noqa: E402
from kloopy.devices import ALL_MODELS, MODEL_ADEPT, MODEL_APLUS, MODEL_NANO2, MODELS_BY_ID  # noqa: E402
from kloopy.handedness import mirror_profile  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402
from kloopy.macros import MacroSlot, MacroStep  # noqa: E402
from kloopy.main_window import MainWindow  # noqa: E402
from kloopy.profiles import ProfileStore, load_whole_layout_json  # noqa: E402

app = qt_app()
A, B, C = 0x0004, 0x0005, 0x0006
TRNS = 0x0001


class CarryOverTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(kc.set_action_names, {})
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.n = 0

    def window(self, model, wide=True):
        self.n += 1
        dev = MockPloopyDevice(model=MODELS_BY_ID[model], layer_gestures=wide, more_settings=wide)
        win = MainWindow(device=dev, store=ProfileStore(base_dir=self.base / str(self.n)))
        self.addCleanup(app.processEvents)
        self.addCleanup(win.close)
        return win

    def aplus_file(self, wide=True, mirrored=False):
        """Layer 4: its own buttons, a gesture and a wheel; a macro and a tap/hold slot."""
        win = self.window("aplus", wide)
        win._write_macros([MacroSlot("Hello", [MacroStep("text", "hi")])])
        profile = win._full_profile("From A+")
        profile.keymap = [list(r) for r in profile.keymap]
        profile.keymap[4][:8] = [A, B, C, 0x7E45, 0x7700, 0x7E4F, 0x0007, 0x0008]
        if wide:
            profile.keymap[4][8] = A
        cfg = profile.custom_config = copy.deepcopy(profile.custom_config)
        cfg.gestures.keycodes[2] = B
        if wide:
            profile.keymap[0][10] = B
        cfg.taphold[0].tap = C
        cfg.hardware.dpi_presets = [100, 900, 1200, 1600, 12000]
        cfg.hardware.sensor_angle_deg = 30
        cfg.leds.brightness = 11
        profile.layer_names = list(profile.layer_names)
        profile.layer_names[4] = "L4: Mine"
        if mirrored:
            mirror_profile(win.model, profile)
        return win.profile_store.save_profile(profile)

    def carried(self, path, win, mapping=None):
        profile = load_whole_layout_json(path)
        return mt.carry_over(profile, mapping or mt.suggest(profile.model, win.model), win._snapshot().profile)

    def test_suggestions(self):
        self.assertEqual(mt.suggest(MODEL_APLUS, MODEL_ADEPT), {i: i for i in range(6)})
        self.assertEqual(mt.suggest(MODEL_ADEPT, MODEL_APLUS), {**{i: i for i in range(6)}, 6: None, 7: None})
        self.assertEqual(mt.suggest(MODEL_APLUS, MODEL_NANO2), {0: 3})
        for a in ALL_MODELS:
            for b in ALL_MODELS:
                got = mt.suggest(a, b)
                self.assertEqual(sorted(got), list(range(b.real_cols)))
                self.assertTrue(all(v is None or v < a.real_cols for v in got.values()))

    def test_from_the_aplus_to_the_adept(self):
        win = self.window("adept")
        out = self.carried(self.aplus_file(), win)
        self.assertEqual(out.device, "adept")
        self.assertEqual(out.keymap[4][:6], [A, B, C, 0x7E45, 0x7700, 0x7E4F])
        self.assertEqual(out.keymap[4][6], A)  # the gesture to the right
        self.assertEqual(out.keymap[0][6 + 2], B)
        self.assertEqual([len(r) for r in out.keymap], [14] * 8)
        self.assertEqual(out.layer_names[4], "L4: Mine")
        self.assertEqual(out.layer_names[3], MODEL_ADEPT.layer_names[3])  # not the A+'s "KDE Linux"
        cfg, here = out.custom_config, win._snapshot().profile.custom_config
        self.assertEqual(cfg.taphold[0].tap, C)
        self.assertEqual(cfg.hardware.sensor_angle_deg, here.hardware.sensor_angle_deg)
        self.assertEqual(cfg.leds, here.leds)
        self.assertEqual(cfg.wheels, here.wheels)
        self.assertIn("Left Wheel Press", " ".join(out.import_notes))
        self.assertFalse(out.complete)
        self.assertIsNone(out.kde_mouse)

    def test_to_firmware_without_gestures_per_layer(self):
        out = self.carried(self.aplus_file(), self.window("adept", wide=False))
        self.assertEqual([len(r) for r in out.keymap], [6] * 8)
        self.assertEqual(out.custom_config.gestures.keycodes[2], B)
        self.assertTrue(any("gestures of layer 4 were left out" in n for n in out.import_notes), out.import_notes)

    def test_from_firmware_without_gestures_per_layer(self):
        win = self.window("adept")
        out = self.carried(self.aplus_file(wide=False), win)
        self.assertEqual(out.keymap[0][8], B)
        self.assertEqual(out.keymap[4][6:], win.keymap[4][6:])  # stay as they are

    def test_the_nano_has_one_button_and_its_own_sensor(self):
        out = self.carried(self.aplus_file(), self.window("nano2"))
        self.assertEqual(out.keymap[4][0], 0x7E45)
        low, high = MODEL_NANO2.sensor_dpi_range
        self.assertEqual(out.custom_config.hardware.dpi_presets, [low, 900, 1200, 1600, high])
        self.assertTrue(any("DPI" in n for n in out.import_notes))

    def test_buttons_without_a_match_stay(self):
        adept = self.window("adept")
        path = adept.profile_store.save_profile(adept._full_profile("From Adept"))
        win = self.window("aplus")
        keymap = [list(r) for r in win.keymap]
        keymap[0][6] = A
        win._write_full_keymap(keymap)
        out = self.carried(path, win)
        self.assertEqual(out.keymap[0][6:8], [A, win.keymap[0][7]])
        self.assertEqual(out.custom_config.wheels, win._snapshot().profile.custom_config.wheels)

    def test_a_left_handed_file_and_trackball(self):
        right = self.carried(self.aplus_file(), self.window("adept"))
        left = self.carried(self.aplus_file(mirrored=True), self.window("adept"))
        self.assertEqual(left.keymap, right.keymap)
        adept = self.window("adept")
        path = adept.profile_store.save_profile(adept._full_profile("From Adept"))
        win = self.window("aplus")
        profile = win._full_profile("x")
        profile.custom_config = copy.deepcopy(profile.custom_config)
        mirror_profile(win.model, profile)
        win._apply_whole_profile(profile, "x", "x")
        out = self.carried(path, win)
        self.assertTrue(out.custom_config.hardware.mirrored)
        self.assertEqual(out.keymap[0][5], 0x00D1)  # the left click is on the right side
        self.assertEqual(out.custom_config.wheels, win._snapshot().profile.custom_config.wheels)

    def test_a_layer_file(self):
        src = self.window("aplus")
        src.import_layout_from_path(self.aplus_file())
        path = src.save_layout_to_path(self.base / "layer.json", layers=[4])
        win = self.window("adept")
        out = self.carried(path, win)
        self.assertEqual(out.layer_indices, [4])
        self.assertEqual(out.keymap[0][:3], [A, B, C])
        self.assertEqual(out.layer_wheels, {})

    def test_through_the_window(self):
        path, win = self.aplus_file(), self.window("adept")
        before = win._snapshot().key()
        chosen = {**{i: i for i in range(6)}, 5: 6}
        with mock.patch("kloopy.carry_dialog.ask", return_value=chosen):
            self.assertTrue(win.import_layout_from_path(path, confirm=True))
        self.assertEqual(win.keymap[4][5], 0x0007)  # the wheel press
        self.assertEqual(win._preview.live.device.get_keymap()[4][5], TRNS)  # nothing written yet
        with mock.patch("kloopy.preview_mode.QMessageBox.question", return_value=mock.ANY):
            win._leave_preview()
        self.assertEqual(win._snapshot().key(), before)
        with mock.patch("kloopy.carry_dialog.ask", return_value=None):
            self.assertFalse(win.import_layout_from_path(path, confirm=True))
        self.assertIsNone(win._preview)

    def test_the_window_that_asks(self):
        dlg = CarryOverDialog(load_whole_layout_json(self.aplus_file()), MODEL_ADEPT, basic_name)
        self.addCleanup(dlg.deleteLater)
        self.assertEqual(dlg.mapping(), {i: i for i in range(6)})
        self.assertIn("Left Wheel Press", dlg.lbl_left.text())
        dlg.combos[5].setCurrentIndex(dlg.combos[5].findData(6))
        self.assertNotIn("Left Wheel Press", dlg.lbl_left.text())
        self.assertIn("Lower Right", dlg.lbl_left.text())


if __name__ == "__main__":
    unittest.main()
