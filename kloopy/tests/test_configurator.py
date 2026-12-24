"""Unit and offline-GUI tests for Kloopy."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
import tempfile
import unittest

from kloopy.custom_channel import (
    CustomFwConfig,
    CustomChannelClient,
    WHEEL_MODE_CUSTOM_KEYS,
    hex_to_qmk_hs,
    qmk_hs_to_hex,
)
from kloopy.devices import ALL_MODELS, MODEL_ADEPT, MODEL_APLUS, MODEL_NANO2, model_for_usb
from kloopy.hid_device import MockAplusDevice, MockPloopyDevice
from kloopy.kde_mouse import (
    KdeMouseSettings,
    MockKdeMouseBackend,
    scroll_factor_to_slider,
    slider_to_scroll_factor,
)
from kloopy.keycodes import (
    ploopy_mouse_items_for_model,
    BUILDER_KEYS,
    FACTORY_KEYMAP,
    KDE_LAYER3_PRESET,
    QK_LALT,
    QK_LCTL,
    QK_LGUI,
    QK_MO,
    QK_TG,
    describe_keycode,
    format_human_shortcut,
    format_keycode,
    parse_keycode,
)
from kloopy.profiles import (
    Profile,
    ProfileStore,
    load_layout_json,
    save_layout_json,
)


class KeycodeTests(unittest.TestCase):
    def test_verified_live_codes(self) -> None:
        # Verified directly against live Ploopy A+ VIA v13 EEPROM
        self.assertEqual(format_keycode(0x00D1), "MS_BTN1")
        self.assertEqual(format_keycode(0x00D5), "MS_BTN5")
        self.assertEqual(format_keycode(0x5262), "TG(2)")
        self.assertEqual(format_keycode(0x7E45), "PKC_DRAG_SCROLL")
        self.assertEqual(format_keycode(0x7E44), "PKC_GESTURE")
        self.assertEqual(format_keycode(0x7E47), "PKC_BLINKY_DPI_CONFIG")

    def test_roundtrip_parse_format(self) -> None:
        expressions = [
            "KC_NO",
            "KC_TRNS",
            "MS_BTN1",
            "MS_BTN5",
            "TG(3)",
            "MO(3)",
            "TT(3)",
            "TO(0)",
            "OSL(3)",
            "LT(3, KC_SPC)",
            "LGUI(KC_W)",
            "LCG(KC_LEFT)",
            "LCG(KC_RGHT)",
            "LALT(KC_F4)",
            "LALT(KC_SPC)",
            "PKC_DRAG_SCROLL",
            "PKC_GESTURE",
        ]
        for expr in expressions:
            code = parse_keycode(expr)
            self.assertEqual(format_keycode(code), expr, f"Failed roundtrip for {expr}")

    def test_aliases_and_hex(self) -> None:
        self.assertEqual(parse_keycode("_______"), 0x0001)
        self.assertEqual(parse_keycode("0x5263"), QK_TG | 3)
        self.assertEqual(parse_keycode("LCG(KC_RIGHT)"), QK_LCTL | QK_LGUI | 0x004F)
        self.assertEqual(parse_keycode("USER05"), 0x7E45)
        self.assertEqual(parse_keycode("CUSTOM(5)"), 0x7E45)
        self.assertEqual(parse_keycode("CUSTOM(0)"), 0x7E40)
        self.assertEqual(parse_keycode("DPI_CONFIG"), 0x7E00)
        self.assertEqual(parse_keycode("DRAG_SCROLL"), 0x7E01)
        self.assertEqual(format_keycode(0x7E00), "DPI_CONFIG")
        self.assertEqual(format_keycode(0x7E01), "DRAG_SCROLL")
        self.assertEqual(model_for_usb(0x5043, 0x81DB), MODEL_APLUS)
        self.assertEqual(model_for_usb(0x5043, 0x5C47), MODEL_ADEPT)
        self.assertIsNone(model_for_usb(0x5043, 0x1EAB))  # Mini (ATmega32U4): not supported
        self.assertEqual(
            [m.model_id for m in ALL_MODELS], ["aplus", "adept", "nano2", "classic", "thumb", "mouse"]
        )

    def test_human_shortcuts(self) -> None:
        # Meta+Alt+C -> LAG(KC_C) = 0x0C06
        self.assertEqual(parse_keycode("meta-alt-c"), 0x0C06)
        self.assertEqual(parse_keycode("Meta+Alt+C"), 0x0C06)
        self.assertEqual(format_keycode(parse_keycode("meta-alt-c")), "LAG(KC_C)")
        self.assertEqual(parse_keycode("ctrl+meta+left"), QK_LCTL | QK_LGUI | 0x0050)
        self.assertEqual(parse_keycode("ctrl-meta-left"), QK_LCTL | QK_LGUI | 0x0050)
        self.assertEqual(parse_keycode("alt+space"), 0x042C)
        self.assertEqual(parse_keycode("ctrl+-"), 0x012D)
        self.assertEqual(parse_keycode("ctrl--"), 0x012D)
        self.assertEqual(parse_keycode("ctrl+shift+z"), 0x031D)
        # Every BUILDER_KEYS entry must roundtrip through format_human_shortcut -> parse_keycode
        for _lbl, basic in BUILDER_KEYS:
            combo = QK_LGUI | QK_LALT | basic
            human = format_human_shortcut(combo)
            self.assertIsNotNone(human)
            self.assertEqual(parse_keycode(human), combo)

    def test_kde_preset_structure(self) -> None:
        from unittest import mock

        from kloopy import keycodes

        self.assertEqual(len(KDE_LAYER3_PRESET), 8)
        # Button 5 (col 2) must stay transparent on Layer 3
        self.assertEqual(KDE_LAYER3_PRESET[2], 0x0001)
        # KDE names, not macOS Cmd or Windows ones
        with mock.patch.object(keycodes, "_IS_MACOS", False), mock.patch.object(keycodes, "_IS_WINDOWS", False):
            self.assertIn("Overview", describe_keycode(KDE_LAYER3_PRESET[0]))
            self.assertIn("Prev Desktop", describe_keycode(KDE_LAYER3_PRESET[1]))
            self.assertIn("Next Desktop", describe_keycode(KDE_LAYER3_PRESET[3]))


class ProfileStoreTests(unittest.TestCase):
    def test_save_load_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = ProfileStore(base_dir=Path(tmp))
            km = [list(r) for r in FACTORY_KEYMAP]
            km[0][2] = QK_TG | 3
            km[3] = list(KDE_LAYER3_PRESET)

            prof = Profile(name="KDE Daily", keymap=km, layer_names=[f"L{i}" for i in range(8)])
            saved = store.save_profile(prof)
            self.assertTrue(saved.exists())

            loaded = store.load_profile(saved)
            self.assertEqual(loaded.name, "KDE Daily")
            self.assertEqual(loaded.keymap, km)

            backup = store.save_backup(km, label="test")
            self.assertTrue(backup.exists())

    def test_via_layout_json_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            km = [list(r) for r in FACTORY_KEYMAP]
            km[0][2] = QK_TG | 3
            km[3] = list(KDE_LAYER3_PRESET)
            prof = Profile(name="VIA Export", keymap=km, layer_names=[f"L{i}" for i in range(8)])

            via_path = Path(tmp) / "aplus.layout.json"
            save_layout_json(via_path, prof, via_format=True)
            reloaded = load_layout_json(via_path)
            self.assertEqual(reloaded.keymap, km)

    def test_gui_save_and_import_json(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication
        from kloopy.main_window import MainWindow

        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            mock_dev = MockAplusDevice()
            store = ProfileStore(base_dir=Path(tmp) / "cfg")
            win = MainWindow(device=mock_dev, store=store)
            try:
                # Modify L0 Button 5 + Layer 3, save as JSON, reset device, then re-import
                win._write_single_keycode(0, 2, QK_TG | 3)
                win._write_single_keycode(3, 0, KDE_LAYER3_PRESET[0])
                out_json = Path(tmp) / "my-kde-layout.json"
                win.save_layout_to_path(out_json, via_format=False)
                self.assertTrue(out_json.exists())

                mock_dev.reset_keymap()
                win.reconnect_device()
                self.assertEqual(mock_dev.get_keycode(0, 2), 0x00D5)

                ok = win.import_layout_from_path(out_json, confirm=False)
                self.assertTrue(ok)
                self.assertEqual(mock_dev.get_keycode(0, 2), QK_TG | 3)
                self.assertEqual(mock_dev.get_keycode(3, 0), KDE_LAYER3_PRESET[0])
            finally:
                win.close()
                app.processEvents()

    def test_kde_mouse_tab_and_json_persistence(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication
        from kloopy.main_window import MainWindow

        # Slider <-> scrollFactor roundtrip sanity
        for val in (0.25, 1.0, 2.5, 10.0):
            pos = scroll_factor_to_slider(val)
            back = slider_to_scroll_factor(pos)
            self.assertAlmostEqual(back, val, delta=val * 0.08 + 0.02)

        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            mock_dev = MockAplusDevice()
            mock_kde = MockKdeMouseBackend()
            store = ProfileStore(base_dir=Path(tmp) / "cfg")
            win = MainWindow(device=mock_dev, store=store, kde_mouse_backend=mock_kde)
            try:
                win.spn_scroll_factor.setValue(2.5)
                win.chk_natural_scroll.setChecked(True)
                win.spn_ptr_accel.setValue(-0.35)
                win.rb_accel_flat.setChecked(True)
                win.chk_middle_emu.setChecked(True)

                applied = mock_kde.read_settings()
                self.assertAlmostEqual(applied.scroll_factor, 2.5, places=2)
                self.assertTrue(applied.natural_scroll)
                self.assertAlmostEqual(applied.pointer_acceleration, -0.35, places=2)
                self.assertTrue(applied.flat_acceleration)
                self.assertTrue(applied.middle_emulation)

                # Save layout JSON (includes kde_mouse), reset KDE mouse, then re-import
                out_json = Path(tmp) / "with-kde-mouse.json"
                win.save_layout_to_path(out_json, via_format=False)

                win._reset_kde_mouse_defaults()
                self.assertAlmostEqual(mock_kde.read_settings().scroll_factor, 1.0, places=2)
                self.assertFalse(mock_kde.read_settings().natural_scroll)

                win.import_layout_from_path(out_json, confirm=False)
                restored = mock_kde.read_settings()
                self.assertAlmostEqual(restored.scroll_factor, 2.5, places=2)
                self.assertTrue(restored.natural_scroll)
                self.assertAlmostEqual(restored.pointer_acceleration, -0.35, places=2)
                self.assertTrue(restored.flat_acceleration)
            finally:
                win.close()
                app.processEvents()

    def test_model_specific_ui_switching_and_adept_support(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication
        from kloopy.canvas import TrackballCanvas
        from kloopy.main_window import MainWindow

        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            km = MODEL_ADEPT.factory_keymap_list()
            km[0][2] = QK_TG | 1
            km[1] = list(MODEL_ADEPT.kde_layer_preset)
            prof = Profile(
                name="Adept KDE",
                keymap=km,
                layer_names=list(MODEL_ADEPT.layer_names),
                device="adept",
            )
            via_path = Path(tmp) / "adept.layout.json"
            save_layout_json(via_path, prof, via_format=True)
            reloaded = load_layout_json(via_path)
            self.assertEqual(reloaded.device, "adept")
            self.assertEqual(reloaded.keymap, km)

            canvas = TrackballCanvas(model=MODEL_ADEPT)
            canvas.resize(440, 480)
            canvas.set_layer_state(0, km[0])
            self.assertFalse(canvas.grab().isNull())

            store = ProfileStore(base_dir=Path(tmp) / "cfg")
            win = MainWindow(device=MockPloopyDevice(model=MODEL_APLUS), store=store)
            try:
                # 1. On Ploopy A+, 'Custom Firmware' tab is visible and picker has A+-only keycodes
                self.assertTrue(win.right_tabs.isTabVisible(win._custom_fw_tab_index))
                self.assertEqual(win.right_tabs.tabText(win._custom_fw_tab_index), "Custom Firmware")
                def mouse_labels() -> str:
                    win.picker.select("list", "Mouse")
                    lw = win.picker.list
                    return "\n".join(lw.item(i).text() for i in range(lw.count()))

                aplus_labels = mouse_labels()
                self.assertIn("PKC_GESTURE", aplus_labels)
                self.assertIn("PKC_SNIPER", aplus_labels)
                self.assertNotIn("[DRAG_SCROLL]", aplus_labels)

                # Activate the Custom Firmware tab, then switch to the Adept
                win.right_tabs.setCurrentIndex(win._custom_fw_tab_index)
                win.switch_device_model(MODEL_ADEPT, hid_path=None)

                self.assertEqual(win.model, MODEL_ADEPT)
                # Adept has a KDE custom firmware too; the offline preview simulates it
                self.assertTrue(win.right_tabs.isTabVisible(win._custom_fw_tab_index))
                self.assertTrue(win._has_custom_fw)
                self.assertTrue(win.custom_fw_panel.btn_build_flash.isEnabled())
                self.assertEqual(win.kde_mouse.device.product, 0x5C47)

                adept_labels = mouse_labels()
                self.assertIn("PKC_DRAG_SCROLL_TD", adept_labels)
                self.assertIn("PKC_SNIPER", adept_labels)
                self.assertNotIn("PKC_TGL_VERT_SCRL", adept_labels)  # A+ wheels only
                self.assertNotIn("PKC_ADJUST_LED_BRIGHTNESS", adept_labels)

                # On stock Adept firmware the picker offers the stock Ploopy keys instead
                stock = ploopy_mouse_items_for_model("adept", has_custom_fw=False)
                stock_codes = [c for _, c in stock]
                self.assertIn(0x7E01, stock_codes)  # DRAG_SCROLL
                self.assertIn(0x7E00, stock_codes)  # DPI_CONFIG
                self.assertNotIn(0x7E44, stock_codes)  # PKC_GESTURE

                # Switch back to A+: 'Custom Firmware' tab still there
                win.switch_device_model(MODEL_APLUS, hid_path=None)
                self.assertTrue(win.right_tabs.isTabVisible(win._custom_fw_tab_index))
            finally:
                win.close()
                app.processEvents()

    def test_custom_channel_protocol_and_ui_tabs(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication
        from kloopy.main_window import MainWindow

        # 1. Color conversion sanity
        h, s = hex_to_qmk_hs("#9b5de5")
        hx = qmk_hs_to_hex(h, s)
        self.assertTrue(hx.startswith("#") and len(hx) == 7)

        # 2. Binary wire roundtrip over simulated Channel 0x50 packets
        mock_dev = MockPloopyDevice(model=MODEL_APLUS, simulate_custom_firmware=True)
        client = CustomChannelClient(mock_dev.xfer)
        tel = client.probe_telemetry()
        self.assertIsNotNone(tel)
        self.assertEqual(tel.protocol_version, 2)

        cfg = client.read_all()
        cfg.wheels.vert_speed_div = 2
        cfg.wheels.invert_left = True
        cfg.wheels.layers[3].right_mode = WHEEL_MODE_CUSTOM_KEYS
        cfg.wheels.layers[3].right_cw = parse_keycode("ctrl+meta+right")
        cfg.wheels.layers[3].right_ccw = parse_keycode("ctrl+meta+left")
        cfg.gestures.four_way_only = True
        cfg.gestures.threshold = 65
        cfg.gestures.keycodes[6] = parse_keycode("meta-alt-c")  # North
        cfg.leds.brightness = 180
        cfg.leds.idle_timeout_sec = 300
        cfg.hardware.dpi_presets = [400, 800, 1200, 1800, 3200]
        cfg.hardware.active_dpi_index = 2
        cfg.hardware.sniper_dpi = 250
        cfg.hardware.sensor_angle_deg = -15
        cfg.hardware.drag_scroll_vertical_only = True
        cfg.hardware.drag_scroll_div_v = 0.6
        cfg.hardware.accel_enabled = True

        client.write_all(cfg, save=True)
        read_back = client.read_all()
        self.assertEqual(read_back.wheels.vert_speed_div, 2)
        self.assertTrue(read_back.wheels.invert_left)
        self.assertEqual(read_back.wheels.layers[3].right_mode, WHEEL_MODE_CUSTOM_KEYS)
        self.assertEqual(read_back.wheels.layers[3].right_cw, parse_keycode("LCG(KC_RGHT)"))
        self.assertTrue(read_back.gestures.four_way_only)
        self.assertEqual(read_back.gestures.threshold, 65)
        self.assertEqual(read_back.gestures.keycodes[6], 0x0C06)
        self.assertEqual(read_back.leds.brightness, 180)
        self.assertEqual(read_back.leds.idle_timeout_sec, 300)
        self.assertEqual(read_back.hardware.dpi_presets, [400, 800, 1200, 1800, 3200])
        self.assertEqual(read_back.hardware.sniper_dpi, 250)
        self.assertEqual(read_back.hardware.sensor_angle_deg, -15)
        self.assertTrue(read_back.hardware.drag_scroll_vertical_only)
        self.assertAlmostEqual(read_back.hardware.drag_scroll_div_v, 0.6, places=1)
        self.assertTrue(read_back.hardware.accel_enabled)

        # 3. Stock firmware graceful fallback (no crash, tabs disabled cleanly)
        stock_mock = MockPloopyDevice(model=MODEL_APLUS, simulate_custom_firmware=False)
        self.assertIsNone(CustomChannelClient(stock_mock.xfer).probe_telemetry())

        # 4. Full GUI + JSON export/import roundtrip including CustomFirmwarePanel & Compass render
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            store = ProfileStore(base_dir=Path(tmp) / "cfg")
            win = MainWindow(device=mock_dev, store=store)
            try:
                self.assertTrue(win._has_custom_fw)
                # v2 firmware: the "Drag Scroll & Keys" extras tab is shown, angle range is ±180°
                panel = win.custom_fw_panel
                self.assertTrue(panel.subtabs.isTabVisible(4))
                self.assertEqual(panel.spn_sensor_angle.maximum(), 180)
                # v1 firmware (no extras capability): tab hidden, angle back to ±60°
                from dataclasses import replace as dc_replace
                v1_tel = dc_replace(client.probe_telemetry(), protocol_version=1, capabilities=0x0F)
                panel._apply_capabilities(v1_tel)
                self.assertFalse(panel.subtabs.isTabVisible(4))
                self.assertTrue(panel.subtabs.isTabVisible(0))
                self.assertEqual(panel.spn_sensor_angle.maximum(), 60)
                panel._apply_capabilities(client.probe_telemetry())
                # Render GestureCompassWidget offscreen
                win.custom_fw_panel.compass.resize(280, 280)
                self.assertFalse(win.custom_fw_panel.compass.grab().isNull())

                json_path = Path(tmp) / "full-custom-aplus.json"
                win.save_layout_to_path(json_path, via_format=False)

                # Reset custom defaults on mock device, then re-import JSON and verify restored!
                client.reset_defaults()
                win.reconnect_device()
                self.assertEqual(client.read_hardware().sensor_angle_deg, 0)

                self.assertTrue(win.import_layout_from_path(json_path, confirm=False))
                self.assertEqual(client.read_hardware().sensor_angle_deg, -15)
                self.assertEqual(client.read_gestures().keycodes[6], 0x0C06)
                self.assertEqual(
                    client.read_wheels().layers[3].right_cw, parse_keycode("LCG(KC_RGHT)")
                )

                # 5. Selecting scroll wheel #7 or #8 reveals contextual Wheel Turning card!
                win._on_layer_changed(0)
                win._on_button_selected(2)  # non-wheel button -> hidden
                self.assertTrue(win.wheel_context_box.isHidden())

                win._on_button_selected(6)  # #7 Left Wheel -> visible with Vert Scroll!
                self.assertFalse(win.wheel_context_box.isHidden())
                self.assertIn("Smooth Vertical Scroll", win.selection_summary.text())

                # Edit #8 Right Wheel on Layer 3 directly from the contextual card
                win._on_layer_changed(3)
                win._on_button_selected(7)
                self.assertFalse(win.wheel_context_box.isHidden())
                self.assertIn("LCG(KC_RGHT)", win.selection_summary.text())
                win.chk_ctx_wheel_invert.setChecked(True)  # saved on the trackball at once
                self.assertTrue(client.read_wheels().invert_right)

                # 6. Stock firmware fallback card when selecting wheel #7
                win_stock = MainWindow(device=stock_mock, store=store)
                try:
                    win_stock._on_button_selected(6)
                    self.assertFalse(win_stock.wheel_context_box.isHidden())
                    self.assertFalse(win_stock.wheel_ctx_stock_widget.isHidden())
                    self.assertTrue(win_stock.wheel_ctx_custom_widget.isHidden())
                finally:
                    win_stock.close()
            finally:
                win.close()
                app.processEvents()


class OfflineGuiTests(unittest.TestCase):
    def test_mainwindow_instantiation_and_edit(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication
        from kloopy.main_window import MainWindow

        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            mock_dev = MockAplusDevice()
            store = ProfileStore(base_dir=Path(tmp))
            win = MainWindow(device=mock_dev, store=store)
            try:
                # Select Button 5 (col 2) on Layer 0 and set MO(3)
                win._on_layer_changed(0)
                win._on_button_selected(2)
                win._apply_keycode_to_selected(QK_MO | 3)
                self.assertEqual(mock_dev.get_keycode(0, 2), QK_MO | 3)

                # Undo should revert back to factory MS_BTN5 (0x00D5)
                win._undo()
                self.assertEqual(mock_dev.get_keycode(0, 2), 0x00D5)

                # Test visual Shortcut Builder for Meta+Alt+C (0x0C06)
                win.chk_mod_meta.setChecked(True)
                win.chk_mod_alt.setChecked(True)
                win.builder_key_combo.setCurrentText("C")
                # Builder updates BOTH human_input ('Meta+Alt+C') and raw_input ('LAG(KC_C)')
                self.assertEqual(win.human_input.text(), "Meta+Alt+C")
                self.assertEqual(win.raw_input.text(), "LAG(KC_C)")
                win._apply_builder_shortcut()
                self.assertEqual(mock_dev.get_keycode(0, 2), 0x0C06)

                # Switch away to another button (col 0 = MS_BTN1), then back to col 2:
                win._on_button_selected(0)
                self.assertFalse(win.chk_mod_meta.isChecked())
                self.assertFalse(win.chk_mod_alt.isChecked())
                self.assertEqual(win.human_input.text(), "")
                self.assertEqual(win.raw_input.text(), "MS_BTN1")

                win._on_button_selected(2)
                self.assertTrue(win.chk_mod_meta.isChecked())
                self.assertTrue(win.chk_mod_alt.isChecked())
                self.assertFalse(win.chk_mod_ctrl.isChecked())
                self.assertEqual(win.builder_key_combo.currentText(), "C")
                self.assertEqual(win.human_input.text(), "Meta+Alt+C")
                self.assertEqual(win.raw_input.text(), "LAG(KC_C)")

                # Editing raw_input (e.g. pasting 'LCG(KC_LEFT)') updates human_input & Builder
                win.raw_input.setText("LCG(KC_LEFT)")
                win._on_raw_text_edited("LCG(KC_LEFT)")
                self.assertEqual(win.human_input.text(), "Ctrl+Meta+Left")
                self.assertTrue(win.chk_mod_ctrl.isChecked())
                self.assertTrue(win.chk_mod_meta.isChecked())
                self.assertFalse(win.chk_mod_alt.isChecked())
            finally:
                win.close()
                app.processEvents()

    def test_default_mainwindow_startup(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication
        from kloopy.main_window import MainWindow

        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            win = MainWindow(store=ProfileStore(base_dir=Path(tmp)))
            try:
                self.assertGreaterEqual(win.device_combo.count(), 2)
            finally:
                win.close()
                app.processEvents()


class HidProtocolTests(unittest.TestCase):
    def test_bootloader_jump_uses_custom_channel(self):
        """Stock VIA has no 0x0B handler; the jump must go via channel 0x50 save-op 0xFD."""
        from kloopy.custom_channel import (
            CMD_CUSTOM_SAVE,
            PLOOPY_CUSTOM_CHANNEL,
            SAVE_OP_BOOTLOADER,
        )
        from kloopy.hid_device import PloopyDevice

        dev = PloopyDevice.__new__(PloopyDevice)
        sent = []
        closed = []
        dev._xfer = lambda cmd, *args: sent.append((cmd, *args)) or bytes(32)
        dev.close = lambda: closed.append(True)
        dev.jump_to_bootloader()
        self.assertEqual(sent, [(CMD_CUSTOM_SAVE, PLOOPY_CUSTOM_CHANNEL, SAVE_OP_BOOTLOADER)])
        self.assertEqual(SAVE_OP_BOOTLOADER, 0xFD)
        self.assertEqual(closed, [True])

    def test_bootloader_jump_rejected_keeps_connection(self):
        from kloopy.hid_device import HidDeviceError, PloopyDevice

        dev = PloopyDevice.__new__(PloopyDevice)
        closed = []

        def reject(cmd, *args):
            raise HidDeviceError("Device rejected VIA command 0x09")

        dev._xfer = reject
        dev.close = lambda: closed.append(True)
        with self.assertRaises(HidDeviceError):
            dev.jump_to_bootloader()
        self.assertEqual(closed, [])

    def test_telemetry_protocol_v1_and_v2(self):
        """v1 firmware (A+ only, magic 'PA+\\x01') still parses; v2 adds device type + DPI limits."""
        from kloopy.custom_channel import (
            CAP_LEDS,
            CAP_WHEELS,
            DEVICE_TYPE_APLUS,
            DEVICE_TYPE_NANO2,
        )

        def info(version, caps, extra=b""):
            pkt = bytearray(32)
            pkt[0:3] = bytes([0x08, 0x50, 0x01])
            pkt[3:7] = b"PA+" + bytes([version])
            pkt[7] = caps
            pkt[10] = 1
            pkt[11:13] = (900).to_bytes(2, "big")
            pkt[13 : 13 + len(extra)] = extra
            return bytes(pkt)

        v1 = CustomChannelClient(lambda *a: info(1, 0x0F)).probe_telemetry()
        self.assertIsNotNone(v1)
        self.assertEqual(v1.device_type, DEVICE_TYPE_APLUS)
        self.assertTrue(v1.has(CAP_WHEELS))

        nano_extra = bytes([DEVICE_TYPE_NANO2]) + (480).to_bytes(2, "big") + (4020).to_bytes(2, "big")
        v2 = CustomChannelClient(lambda *a: info(2, 0x0A, nano_extra)).probe_telemetry()
        self.assertEqual(v2.device_type, DEVICE_TYPE_NANO2)
        self.assertEqual((v2.dpi_min, v2.dpi_max), (480, 4020))
        self.assertFalse(v2.has(CAP_WHEELS))
        self.assertFalse(v2.has(CAP_LEDS))

        self.assertIsNone(CustomChannelClient(lambda *a: info(9, 0x0F)).probe_telemetry())

    def test_via_command_ids(self):
        from kloopy import hid_device

        self.assertEqual(hid_device.CMD_EEPROM_RESET, 0x0A)


class GestureEventTests(unittest.TestCase):
    """Event reports (firmware pk_events.h) must never be taken for a command's reply."""

    class FakeTransport:
        def __init__(self, reads):
            self.reads = list(reads)
            self.written = []

        def write(self, payload):
            self.written.append(bytes(payload))
            return len(payload)

        def read(self, timeout_s):
            return self.reads.pop(0) if self.reads else None

        def drain(self):
            pass

        def close(self):
            pass

    @staticmethod
    def event(kind, *payload):
        from kloopy.custom_channel import EVT_MARKER, PLOOPY_CUSTOM_CHANNEL

        pkt = bytes([EVT_MARKER, PLOOPY_CUSTOM_CHANNEL, kind, 7, *payload])
        return pkt + bytes(32 - len(pkt))

    def device(self, reads):
        from kloopy.hid_device import PloopyDevice

        dev = PloopyDevice(device_path="fake", model=MODEL_NANO2, timeout_s=0.2)
        dev._t = self.FakeTransport(reads)
        return dev

    def test_xfer_skips_events_before_the_reply(self):
        from kloopy.custom_channel import EVT_GESTURE_MOVE, EVT_GESTURE_START, parse_event

        reply = bytes([0x08, 0x50, 0x01, *b"PA+"]) + bytes(26)
        start = self.event(EVT_GESTURE_START, 0, 40, 3)
        move = self.event(EVT_GESTURE_MOVE, 0xFF, 0xF3, 0, 13, 0xFF)
        dev = self.device([start, move, reply])
        seen = []
        dev.on_event = seen.append
        self.assertEqual(dev.xfer(0x08, 0x50, 0x01), reply)
        self.assertEqual(seen, [start, move])
        self.assertEqual(parse_event(move).x, -13)
        self.assertEqual(parse_event(move).y, 13)

    def test_xfer_times_out_on_events_only(self):
        from kloopy.custom_channel import EVT_GESTURE_END
        from kloopy.hid_device import HidDeviceError

        dev = self.device([self.event(EVT_GESTURE_END, 0, 1)])  # on_event None: dropped
        with self.assertRaises(HidDeviceError):
            dev.xfer(0x08, 0x50, 0x01)

    def test_request_is_a_get(self):
        """A custom *set* cancels an open bootloader confirmation; renewing must not."""
        from kloopy.custom_channel import CMD_CUSTOM_GET_VALUE, VAL_EVENTS

        sent = []
        client = CustomChannelClient(lambda *a: sent.append(a) or bytes([0x08, 0x50, VAL_EVENTS, 30, 1]) + bytes(27))
        self.assertEqual(client.request_events(99), 30)
        self.assertEqual(sent, [(CMD_CUSTOM_GET_VALUE, 0x50, VAL_EVENTS, 30)])

    def test_mock_lease_and_gesture(self):
        from kloopy.custom_channel import (
            EVT_GESTURE_END,
            EVT_GESTURE_MOVE,
            EVT_GESTURE_START,
            GESTURE_NONE,
            parse_event,
        )

        dev = MockPloopyDevice(model=MODEL_NANO2)
        client = CustomChannelClient(dev.xfer)
        self.assertTrue(client.probe_telemetry().has_events)
        dev.simulate_gesture([(50, 0, 0)], fired=0)
        self.assertIsNone(dev.read_event(), "nothing without a lease")
        self.assertEqual(client.request_events(10), 10)
        dev.simulate_gesture([(-5, 3, GESTURE_NONE), (-60, 2, 4)], fired=4)
        events = []
        while (r := dev.read_event()) is not None:
            events.append(parse_event(r))
        self.assertEqual([e.kind for e in events],
                         [EVT_GESTURE_START, EVT_GESTURE_MOVE, EVT_GESTURE_MOVE, EVT_GESTURE_END])
        self.assertEqual((events[2].x, events[2].direction), (-60, 4))
        self.assertTrue(events[3].sent)
        self.assertEqual(client.request_events(0), 0)
        dev.simulate_gesture([], fired=0)
        self.assertIsNone(dev.read_event())

    def test_old_firmware_has_no_events(self):
        dev = MockPloopyDevice(model=MODEL_NANO2)
        dev.events_supported = False
        self.assertFalse(CustomChannelClient(dev.xfer).probe_telemetry().has_events)


class ExtrasProtocolTests(unittest.TestCase):
    """Protocol v2 VAL_EXTRAS: byte layout must match firmware/common/ploopy_kde.c."""

    def _capture_client(self):
        sent = []
        client = CustomChannelClient(lambda *a: sent.append(a) or bytes(32))
        client.has_extras = True
        return client, sent

    def test_write_extras_byte_layout(self):
        from kloopy.custom_channel import (
            CMD_CUSTOM_SET_VALUE,
            LOCK_TRIGGER_WHEN_OFF,
            LOCK_TRIGGER_WHEN_ON,
            MOD_LGUI,
            VAL_EXTRAS,
            ExtrasSettings,
        )

        client, sent = self._capture_client()
        e = ExtrasSettings(
            end_on_keypress=True,
            straighten_pct=75,
            caps_trigger=LOCK_TRIGGER_WHEN_ON,
            num_trigger=LOCK_TRIGGER_WHEN_OFF,
            layer_a=3,
            drag_action_keys=[0x00A9, 0x00AA, 0x0950, 0x094F],
            drag_action_step=40,
            taskswitch_mods=MOD_LGUI,
            taskswitch_key=0x002B,
            taskswitch_hold_ms=800,
        )
        client.write_extras(e, -135)
        args = sent[-1]
        # args[i] corresponds to firmware data[i] (data[0] = command id)
        self.assertEqual(args[0], CMD_CUSTOM_SET_VALUE)
        self.assertEqual(args[1:3], (0x50, VAL_EXTRAS))
        self.assertEqual(args[3], 0x01)  # ds2_flags: end on keypress
        self.assertEqual(args[4], 75)  # straighten
        self.assertEqual(args[5], 0b001001)  # caps=1, num=2 << 2, scroll=0
        self.assertEqual(args[6:8], (3, 0xFF))  # layer a, layer b off
        self.assertEqual(args[8:16], (0x00, 0xA9, 0x00, 0xAA, 0x09, 0x50, 0x09, 0x4F))
        self.assertEqual(args[16], 40)
        self.assertEqual(args[17], MOD_LGUI)
        self.assertEqual(args[18:20], (0x00, 0x2B))
        self.assertEqual(args[20], 80)  # x10 ms
        self.assertEqual(((args[21] << 8) | args[22]) - 0x10000, -135)

    def test_extras_roundtrip_via_mock_and_angle_merge(self):
        from kloopy.custom_channel import ExtrasSettings

        dev = MockPloopyDevice()
        client = CustomChannelClient(dev.xfer)
        self.assertIsNotNone(client.probe_telemetry())
        self.assertTrue(client.has_extras)

        cfg = client.read_all()
        cfg.extras = ExtrasSettings(straighten_pct=60, layer_b=7, taskswitch_hold_ms=500)
        cfg.hardware.sensor_angle_deg = 170  # beyond the v1 int8-safe ±127 range
        client.write_all(cfg, save=False)

        back = client.read_all()
        self.assertEqual(back.extras.straighten_pct, 60)
        self.assertEqual(back.extras.layer_b, 7)
        self.assertEqual(back.extras.taskswitch_hold_ms, 500)
        self.assertEqual(back.hardware.sensor_angle_deg, 170)

    def test_extras_profile_dict_roundtrip(self):
        from kloopy.custom_channel import CustomFwConfig, ExtrasSettings

        cfg = CustomFwConfig(extras=ExtrasSettings(straighten_pct=90, caps_trigger=2, layer_a=4))
        back = CustomFwConfig.from_dict(cfg.to_dict())
        self.assertEqual(back.extras, cfg.extras)
        # profiles saved before extras existed still load, with defaults
        legacy = cfg.to_dict()
        legacy.pop("extras")
        self.assertEqual(CustomFwConfig.from_dict(legacy).extras, ExtrasSettings())

    def test_v1_firmware_never_sees_extras(self):
        client, sent = self._capture_client()
        client.has_extras = False
        from kloopy.custom_channel import CustomFwConfig, VAL_EXTRAS

        client.write_all(CustomFwConfig(), save=False)
        self.assertFalse(any(a[2] == VAL_EXTRAS for a in sent if len(a) > 2))


class Nano2AndRuntimeTests(unittest.TestCase):
    def test_nano2_model_and_mock_telemetry(self):
        from kloopy.custom_channel import (
            CAP_EXTRAS,
            CAP_LEDS,
            CAP_RUNTIME,
            CAP_WHEELS,
            DEVICE_TYPE_NANO2,
        )
        from kloopy.devices import MODEL_NANO2, custom_uf2_name

        self.assertEqual(model_for_usb(0x5043, 0x4CE5), MODEL_NANO2)
        self.assertTrue(MODEL_NANO2.matches_name("Ploopy Corporation Ploopy Nano 2 Trackball"))
        self.assertEqual(MODEL_NANO2.cols, 1)
        self.assertEqual(custom_uf2_name(MODEL_NANO2), "ploopyco_nano_2_rev2_003_kde_custom.uf2")
        self.assertEqual(custom_uf2_name(MODEL_ADEPT), "ploopyco_madromys_rev1_001_kde_custom.uf2")
        from dataclasses import replace as dc_replace

        self.assertEqual(custom_uf2_name(dc_replace(MODEL_ADEPT, model_id="other", supports_custom_fw=False)), "")

        tel = CustomChannelClient(MockPloopyDevice(model=MODEL_NANO2).xfer).probe_telemetry()
        self.assertEqual(tel.device_type, DEVICE_TYPE_NANO2)
        self.assertEqual((tel.dpi_min, tel.dpi_max), (480, 4020))
        self.assertFalse(tel.has(CAP_WHEELS) or tel.has(CAP_LEDS))
        self.assertTrue(tel.has(CAP_EXTRAS) and tel.has(CAP_RUNTIME))

    def test_runtime_switches(self):
        from kloopy.custom_channel import (
            RT_ACTION_OFF,
            RT_ACTION_TOGGLE,
            RT_TARGET_DRAG_SCROLL,
            RT_TARGET_SNIPER,
        )

        client = CustomChannelClient(MockPloopyDevice().xfer)
        client.set_runtime(RT_TARGET_DRAG_SCROLL, RT_ACTION_TOGGLE)
        self.assertTrue(client.probe_telemetry().drag_scroll_active)
        client.set_runtime(RT_TARGET_DRAG_SCROLL, RT_ACTION_TOGGLE)
        self.assertFalse(client.probe_telemetry().drag_scroll_active)
        client.set_runtime(RT_TARGET_SNIPER, RT_ACTION_TOGGLE)
        self.assertTrue(client.probe_telemetry().sniper_active)
        client.set_runtime(RT_TARGET_SNIPER, RT_ACTION_OFF)
        self.assertFalse(client.probe_telemetry().sniper_active)

        sent = []
        CustomChannelClient(lambda *a: sent.append(a) or bytes(32)).set_runtime(RT_TARGET_SNIPER, 1)
        self.assertEqual(sent, [(0x07, 0x50, 0x60, RT_TARGET_SNIPER, 1)])

    def test_wiggle_flag_packet_bit(self):
        from kloopy.custom_channel import ExtrasSettings

        sent = []
        client = CustomChannelClient(lambda *a: sent.append(a) or bytes(32))
        client.write_extras(ExtrasSettings(wiggle_toggle=True), 0)
        self.assertEqual(sent[-1][3], 0x02)
        client.write_extras(ExtrasSettings(wiggle_toggle=True, end_on_keypress=True), 0)
        self.assertEqual(sent[-1][3], 0x03)

    def test_adept_custom_firmware_offline(self):
        from PyQt6.QtWidgets import QApplication
        from kloopy.custom_channel import CAP_LEDS, CAP_WHEELS, DEVICE_TYPE_ADEPT
        from kloopy.main_window import MainWindow

        self.assertTrue(MODEL_ADEPT.supports_custom_fw)
        tel = CustomChannelClient(MockPloopyDevice(model=MODEL_ADEPT).xfer).probe_telemetry()
        self.assertEqual(tel.device_type, DEVICE_TYPE_ADEPT)
        self.assertFalse(tel.has(CAP_WHEELS) or tel.has(CAP_LEDS))

        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            win = MainWindow(device=MockPloopyDevice(model=MODEL_ADEPT), store=ProfileStore(base_dir=Path(tmp)))
            try:
                self.assertTrue(win._has_custom_fw)
                panel = win.custom_fw_panel
                # wheels, gestures, LEDs, sensor (with acceleration), extras
                self.assertEqual(
                    [panel.subtabs.isTabVisible(i) for i in range(5)], [False, True, False, True, True]
                )
                cfg = panel.collect_config_from_ui()
                cfg.hardware.accel_enabled = True
                panel.client.write_all(cfg, save=False)
                self.assertTrue(panel.client.read_hardware().accel_enabled)
            finally:
                win.close()
                app.processEvents()

    def test_cli_runtime_without_custom_firmware(self):
        from unittest import mock
        from kloopy import app
        from kloopy.custom_channel import RT_TARGET_DRAG_SCROLL

        with mock.patch.object(app, "list_connected_ploopy_devices", return_value=[]):
            self.assertEqual(app.run_cli_runtime(RT_TARGET_DRAG_SCROLL, "toggle"), 1)

    def test_nano2_gui_offline(self):
        from PyQt6.QtWidgets import QApplication
        from kloopy.devices import MODEL_NANO2
        from kloopy.main_window import MainWindow

        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            win = MainWindow(device=MockPloopyDevice(model=MODEL_NANO2), store=ProfileStore(base_dir=Path(tmp)))
            try:
                self.assertEqual(win.model.model_id, "nano2")
                self.assertTrue(win._has_custom_fw)
                self.assertTrue(win.right_tabs.isTabVisible(win._custom_fw_tab_index))
                panel = win.custom_fw_panel
                # tabs: 0 wheels, 1 gestures, 2 LEDs, 3 sensor, 4 extras
                self.assertEqual(
                    [panel.subtabs.isTabVisible(i) for i in range(5)], [False, True, False, True, True]
                )
                self.assertEqual(panel._dpi_spins[0].minimum(), 480)
                self.assertFalse(win.btn_kde_setup.isEnabled())
                win.canvas.resize(420, 460)
                self.assertFalse(win.canvas.grab().isNull())
            finally:
                win.close()
                app.processEvents()


class FirmwareBuilderTests(unittest.TestCase):
    def setUp(self):
        from kloopy import firmware_builder as fb

        self.fb = fb
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        for d in fb.KEYMAP_DIRS.values():
            (self.repo / "firmware" / d).mkdir(parents=True)
        # Build tests use a fake build command, so they must not depend on whether this
        # machine has bash/make/qmk (a Windows laptop doesn't). Tests that need "no tools"
        # patch it again on top.
        from unittest import mock

        tools = mock.patch.object(fb, "build_tools_missing", lambda: None)
        tools.start()
        self.addCleanup(tools.stop)

    def tearDown(self):
        self.tmp.cleanup()

    def test_render_and_normalize(self):
        fb = self.fb
        opts = fb.normalize_options({"hires_scroll": 0, "layer_count": 99, "nkro": 1, "bogus": 5})
        self.assertIs(opts["hires_scroll"], False)
        self.assertEqual(opts["layer_count"], 8)
        self.assertNotIn("bogus", opts)
        hdr = fb.render_header(opts)
        self.assertIn("#define PK_OPT_HIRES_SCROLL 0", hdr)
        self.assertIn("#define PK_OPT_LAYER_COUNT 8", hdr)
        self.assertIn("#define PK_TAPPING_TERM 200", hdr)
        mk = fb.render_makefile(opts)
        self.assertIn("NKRO_ENABLE = yes", mk)
        self.assertIn("CONSOLE_ENABLE = no", mk)

    def test_model_minimums_and_roundtrip(self):
        from kloopy.devices import MODEL_NANO2

        fb = self.fb
        # The A+ keymap needs L0-L2; the Nano 2 can go down to one layer
        self.assertEqual(fb.normalize_options({"layer_count": 1}, MODEL_APLUS)["layer_count"], 3)
        self.assertEqual(fb.normalize_options({"layer_count": 1}, MODEL_NANO2)["layer_count"], 1)

        self.assertEqual(fb.load_options(MODEL_NANO2, self.repo), fb.default_options())
        kdir = fb.write_options(MODEL_NANO2, {"wiggle_flips": 7, "matrix_test": False}, self.repo)
        self.assertTrue((kdir / "build_opts.h").is_file() and (kdir / "build_opts.mk").is_file())
        back = fb.load_options(MODEL_NANO2, self.repo)
        self.assertEqual((back["wiggle_flips"], back["matrix_test"]), (7, False))
        from dataclasses import replace as dc_replace

        no_fw = dc_replace(MODEL_ADEPT, model_id="other", supports_custom_fw=False)
        with self.assertRaises(ValueError):
            fb.keymap_dir(no_fw, self.repo)
        with self.assertRaises(ValueError):
            fb.build_command(no_fw)
        self.assertEqual(fb.keymap_dir(MODEL_ADEPT, self.repo).name, "adept_kde")

    def test_firmware_config_reads_every_macro(self):
        """Each generated macro must be consumed by the real firmware sources."""
        fb = self.fb
        src = "".join(
            p.read_text(encoding="utf-8")
            for p in (fb.REPO_DIR / "firmware").rglob("*")
            if p.suffix in (".h", ".c", ".mk") and "build_opts" not in p.name
        )
        for opt in fb.BUILD_OPTIONS:
            self.assertIn(opt.macro or opt.make_var, src, opt.key)

    def test_device_specific_texts(self):
        from kloopy.devices import MODEL_NANO2

        fb = self.fb
        self.assertEqual(
            fb.hardware_summary(MODEL_APLUS),
            "PMW3360 sensor (100–12000 DPI), 6 buttons, 2 magnetic scroll wheels (with press), LED ring",
        )
        self.assertEqual(
            fb.hardware_summary(MODEL_NANO2), "PAW3222 sensor (480–4020 DPI), 1 button, no scroll wheels, no LEDs"
        )
        self.assertEqual(
            fb.hardware_summary(MODEL_ADEPT), "PMW3360 sensor (100–12000 DPI), 6 buttons, no scroll wheels, no LEDs"
        )
        hires = fb.OPTIONS_BY_KEY["hires_scroll"]
        self.assertIn("two scroll wheels", fb.option_help(hires, MODEL_APLUS))
        self.assertIn("no scroll wheels", fb.option_help(hires, MODEL_ADEPT))
        self.assertIn("at least 3", fb.option_help(fb.OPTIONS_BY_KEY["layer_count"], MODEL_APLUS))
        self.assertIn("only button", fb.option_help(fb.OPTIONS_BY_KEY["tapping_term"], MODEL_NANO2))
        self.assertTrue(any("software" in n for n in fb.firmware_notes(MODEL_NANO2)))
        self.assertFalse(any("software" in n for n in fb.firmware_notes(MODEL_ADEPT)))

    def test_copy_uf2_and_flags(self):
        fb = self.fb
        uf2 = self.repo / "fw.uf2"
        uf2.write_bytes(b"UF2\n" * 64)
        mnt = self.repo / "RPI-RP2"
        mnt.mkdir()
        self.assertEqual(fb.copy_uf2(uf2, mnt).read_bytes(), uf2.read_bytes())
        self.assertEqual(fb.describe_build_flags(0x03, 8), "hi-res on, matrix test on, 8 layers")
        self.assertEqual(fb.describe_build_flags(0x0C, 4), "hi-res off, matrix test off, NKRO, console, 4 layers")

    def test_dialog_build_flash_flow(self):
        """Full dialog flow with a fake build, fake bootloader drive and a mock device."""
        from unittest import mock
        from PyQt6.QtCore import QEventLoop, QTimer
        from PyQt6.QtWidgets import QApplication
        from kloopy import build_dialog
        from kloopy.devices import MODEL_NANO2
        from kloopy.hid_device import DiscoveredDevice

        fb = self.fb
        app = QApplication.instance() or QApplication([])
        uf2 = self.repo / fb.uf2_path(MODEL_NANO2).name
        uf2.write_bytes(self._uf2())  # the dialog checks built firmware too
        mnt = self.repo / "RPI-RP2"
        mnt.mkdir()
        rebooted = []
        state = {"mounted": False}

        def fake_mount():
            return mnt if state["mounted"] else None

        def reboot():
            rebooted.append(True)
            state["mounted"] = True  # the drive appears after the jump
            return True

        disc = DiscoveredDevice(path="/dev/fake", model=MODEL_NANO2, hid_name="Nano 2", vid=0x5043, pid=0x4CE5)
        # the hidraw node is not accessible on the first two attempts (udev race)
        opens = {"n": 0}

        def device_factory(**kw):
            from kloopy.hid_device import HidDeviceError

            dev = MockPloopyDevice(model=kw["model"])
            opens["n"] += 1
            if opens["n"] <= 2:
                def denied():
                    raise HidDeviceError("Permission denied opening /dev/fake")
                dev.connect = denied
            return dev

        with mock.patch.object(fb, "REPO_DIR", self.repo), \
             mock.patch.object(fb, "build_command", lambda m: [sys.executable, "-c", "print('building')"]), \
             mock.patch.object(fb, "uf2_path", lambda m: uf2), \
             mock.patch.object(fb, "find_rp2_mount", fake_mount), \
             mock.patch.object(fb, "rp2_block_device", lambda: None), \
             mock.patch.object(
                 build_dialog, "list_connected_ploopy_devices",
                 # gone while in the bootloader, back once the firmware was copied
                 lambda: [] if state["mounted"] and not (mnt / uf2.name).exists() else [disc]), \
             mock.patch.object(build_dialog, "PloopyDevice", device_factory), \
             mock.patch.object(build_dialog, "POLL_MS", 20):
            dlg = build_dialog.BuildFlashDialog(MODEL_NANO2, reboot_to_bootloader=reboot, keymap_backup="/tmp/x.json")
            dlg._timer.setInterval(20)
            flashed = []
            restores = []
            dlg._after_flash = lambda restore: restores.append(restore) or "Reconnected. Restored your button map."
            dlg.flashed.connect(lambda: flashed.append(True))
            loop = QEventLoop()
            dlg.flashed.connect(loop.quit)
            QTimer.singleShot(10000, loop.quit)
            dlg.start()
            loop.exec()
            log = dlg.log.toPlainText()
            self.assertEqual(flashed, [True], log)
            self.assertEqual(restores, [True])  # restore requested (backup existed)
            self.assertIn("Restored your button map", log)
            self.assertIn("✔ Done", log)
            self.assertIn("Done", dlg.status.text())
            self.assertGreaterEqual(opens["n"], 3)  # retried past the permission race
            self.assertEqual(rebooted, [True])
            self.assertEqual((mnt / uf2.name).read_bytes(), self._uf2())
            self.assertIn("building", log)
            self.assertIn("custom firmware v2", log)
            self.assertTrue((self.repo / "firmware" / "nano2_kde" / "build_opts.h").is_file())
            # the build went into the firmware library and is marked as flashed
            from kloopy import firmware_manager as fm

            self.assertIn("PK_OPT_RECIPE_ID", (self.repo / "firmware" / "nano2_kde" / "build_opts.h").read_text(encoding="utf-8"))
            self.assertTrue(any(e.flashed_at for e in fm.list_library("nano2")), log)
            dlg.close()
            app.processEvents()

    @staticmethod
    def _uf2(family=0xE48BFF56, blocks=3) -> bytes:
        import struct

        out = b""
        for i in range(blocks):
            head = struct.pack("<8I", 0x0A324655, 0x9E5D5157, 0x2000, 0x10000000 + 256 * i, 256, i, blocks, family)
            out += head + bytes(476) + struct.pack("<I", 0x0AB16F30)
        return out

    def test_inspect_uf2(self):
        fb = self.fb
        good = self.repo / "ploopyco_aplus_rev2_001_kde_custom.uf2"
        good.write_bytes(self._uf2())
        self.assertIn("RP2040 UF2, 3 blocks", fb.inspect_uf2(good))
        other = self.repo / "samd.uf2"
        other.write_bytes(self._uf2(family=0x68ED2B88))
        with self.assertRaisesRegex(ValueError, "another chip"):
            fb.inspect_uf2(other)
        junk = self.repo / "notes.uf2"
        junk.write_bytes(b"hello")
        with self.assertRaisesRegex(ValueError, "not UF2"):
            fb.inspect_uf2(junk)
        self.assertTrue(fb.uf2_matches_model(good, MODEL_APLUS))
        self.assertFalse(fb.uf2_matches_model(good, MODEL_ADEPT))

    def test_slow_reappearance_offers_retry_then_restores(self):
        """Windows: after the copy the trackball can take longer than the wait to come back.
        The dialog must not give up: the user replugs and the check and restore still run."""
        from unittest import mock
        from PyQt6.QtCore import QEventLoop, QTimer
        from PyQt6.QtWidgets import QApplication, QMessageBox
        from kloopy import build_dialog
        from kloopy.hid_device import DiscoveredDevice

        fb = self.fb
        app = QApplication.instance() or QApplication([])
        uf2 = self.repo / "ploopyco_aplus_rev2_001_kde_custom.uf2"
        uf2.write_bytes(self._uf2())
        mnt = self.repo / "D_drive"
        mnt.mkdir()
        state = {"mounted": False, "back": False}
        disc = DiscoveredDevice(path="hid#a", model=MODEL_APLUS, hid_name="A+", vid=0x5043, pid=0x81DB)

        def present():
            if not state["mounted"]:
                return [disc]
            return [disc] if state["back"] else []

        def reboot():
            state["mounted"] = True
            return False

        with mock.patch.object(fb, "find_rp2_mount", lambda: mnt if state["mounted"] and not (mnt / uf2.name).exists() else None), \
             mock.patch.object(fb, "rp2_block_device", lambda: None), \
             mock.patch.object(build_dialog, "list_connected_ploopy_devices", present), \
             mock.patch.object(build_dialog, "PloopyDevice", lambda **kw: MockPloopyDevice(model=kw["model"])), \
             mock.patch.object(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes), \
             mock.patch.object(build_dialog, "REAPPEAR_WAIT_S", 0.3):
            dlg = build_dialog.BuildFlashDialog(MODEL_APLUS, reboot_to_bootloader=reboot, keymap_backup="/tmp/x.json")
            dlg._timer.setInterval(20)
            restores = []
            dlg._after_flash = lambda restore: restores.append(restore) or "Reconnected. Restored your button map."
            loop = QEventLoop()
            QTimer.singleShot(3000, loop.quit)
            check = QTimer()
            check.timeout.connect(lambda: loop.quit() if dlg._stage == "stalled" else None)
            check.start(20)
            dlg.flash_file(str(uf2))
            loop.exec()
            self.assertEqual(dlg._stage, "stalled", dlg.log.toPlainText())
            self.assertFalse(dlg.btn_retry.isHidden())
            self.assertEqual(restores, [])
            # the user replugs; the trackball is back
            state["back"] = True
            loop2 = QEventLoop()
            dlg.flashed.connect(loop2.quit)
            QTimer.singleShot(5000, loop2.quit)
            dlg.btn_retry.click()
            loop2.exec()
            check.stop()
            log = dlg.log.toPlainText()
            self.assertEqual(restores, [True], log)
            self.assertIn("✔ Done", log)
            self.assertTrue(dlg.btn_retry.isHidden())
            dlg.close()
            app.processEvents()

    def test_prebuilt_firmware_is_the_default_without_tools(self):
        from unittest import mock
        from PyQt6.QtWidgets import QApplication
        from kloopy import build_dialog
        from kloopy.devices import MODEL_NANO2

        fb = self.fb
        app = QApplication.instance() or QApplication([])
        pre = self.repo / "firmware" / "prebuilt"
        (pre / "standard").mkdir(parents=True)
        (pre / "standard" / fb.custom_uf2_name(MODEL_APLUS)).write_bytes(self._uf2())
        (pre / fb.custom_uf2_name(MODEL_ADEPT)).write_bytes(self._uf2())  # old layout: ignored
        (pre / "README.md").write_text("# x\n\nBuilt by CI run 1 (commit abc).\n\nOther.\n")
        with mock.patch.object(fb, "REPO_DIR", self.repo), \
             mock.patch.object(fb, "build_tools_missing", lambda: "qmk"):
            self.assertEqual(fb.prebuilt_uf2(MODEL_ADEPT), None)  # only the A+ file exists here
            self.assertEqual(fb.prebuilt_origin(fb.prebuilt_uf2(MODEL_APLUS)), "Built by CI run 1 (commit abc).")
            dlg = build_dialog.BuildFlashDialog(MODEL_APLUS, reboot_to_bootloader=lambda: False, keymap_backup="x")
            self.assertFalse(dlg.btn_flash_prebuilt.isHidden())
            self.assertTrue(dlg.btn_flash_prebuilt.isDefault())
            self.assertFalse(dlg.btn_start.isEnabled())
            called = []
            dlg.flash_file = lambda path=None, **kw: called.append(path)
            dlg.btn_flash_prebuilt.click()
            self.assertEqual(called, [str(pre / "standard" / fb.custom_uf2_name(MODEL_APLUS))])
            dlg.close()
            nano = build_dialog.BuildFlashDialog(MODEL_NANO2, reboot_to_bootloader=lambda: False, keymap_backup="x")
            self.assertTrue(nano.btn_flash_prebuilt.isHidden())  # no file for it: Choose File… is the default
            self.assertTrue(nano.btn_flash_file.isDefault())
            nano.close()
            app.processEvents()

    def test_flash_file_without_build_tools(self):
        """Windows/macOS path: no toolchain, stock firmware (button-hold bootloader),
        a ready-made UF2 picked by the user, then copy, reconnect and restore."""
        from unittest import mock
        from PyQt6.QtCore import QEventLoop, QTimer
        from PyQt6.QtWidgets import QApplication, QMessageBox
        from kloopy import build_dialog
        from kloopy.hid_device import DiscoveredDevice

        fb = self.fb
        app = QApplication.instance() or QApplication([])
        uf2 = self.repo / "download" / "ploopyco_aplus_rev2_001_kde_custom.uf2"
        uf2.parent.mkdir()
        uf2.write_bytes(self._uf2())
        mnt = self.repo / "E_drive"
        mnt.mkdir()
        state = {"mounted": False}
        disc = DiscoveredDevice(path=r"\\?\HID#VID_5043&PID_81DB&MI_01", model=MODEL_APLUS,
                                hid_name="A+", vid=0x5043, pid=0x81DB)

        def reboot():
            # stock firmware can't jump; the user holds button #1 while plugging in
            QTimer.singleShot(150, lambda: state.update(mounted=True))
            return False

        with mock.patch.object(fb, "build_tools_missing", lambda: "bash, make, qmk"), \
             mock.patch.object(fb, "find_rp2_mount", lambda: mnt if state["mounted"] else None), \
             mock.patch.object(fb, "rp2_block_device", lambda: None), \
             mock.patch.object(
                 build_dialog, "list_connected_ploopy_devices",
                 lambda: [] if state["mounted"] and not (mnt / uf2.name).exists() else [disc]), \
             mock.patch.object(build_dialog, "PloopyDevice", lambda **kw: MockPloopyDevice(model=kw["model"])), \
             mock.patch.object(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes), \
             mock.patch.object(build_dialog, "POLL_MS", 20):
            dlg = build_dialog.BuildFlashDialog(MODEL_APLUS, reboot_to_bootloader=reboot, keymap_backup="/tmp/x.json")
            dlg._timer.setInterval(20)
            self.assertFalse(dlg.btn_start.isEnabled())  # can't build here
            self.assertTrue(dlg.btn_flash_file.isEnabled())
            restores = []
            dlg._after_flash = lambda restore: restores.append(restore) or "Reconnected. Restored your button map."
            loop = QEventLoop()
            dlg.flashed.connect(loop.quit)
            QTimer.singleShot(10000, loop.quit)
            dlg.flash_file(str(uf2))
            loop.exec()
            log = dlg.log.toPlainText()
            self.assertIn("hold Button #1", log)
            self.assertEqual((mnt / uf2.name).read_bytes(), uf2.read_bytes(), log)
            self.assertEqual(restores, [True], log)
            self.assertIn("✔ Done", log)
            self.assertFalse(dlg.btn_start.isEnabled())  # still no build tools afterwards
            dlg.close()
            app.processEvents()

    def test_after_flash_restores_button_map(self):
        from PyQt6.QtWidgets import QApplication
        from kloopy.main_window import MainWindow

        app = QApplication.instance() or QApplication([])
        dev = MockPloopyDevice()
        with tempfile.TemporaryDirectory() as tmp:
            win = MainWindow(device=dev, store=ProfileStore(base_dir=Path(tmp)))
            try:
                saved = [list(r) for r in win.keymap]
                saved[3][0] = parse_keycode("LGUI(KC_W)")
                # simulate VIA having reset the map to firmware defaults on the new build
                dev.reset_keymap()
                self.assertIn("Restored your button map", win._after_flash(saved))
                self.assertEqual(win.keymap, saved)
                self.assertIn("nothing to restore", win._after_flash(saved))
                self.assertEqual(dev.get_keymap(), saved)
                # restore declined: the map stays as the firmware left it
                dev.reset_keymap()
                self.assertIn("left as the new firmware set it", win._after_flash(None))
                self.assertEqual(win.keymap, dev.get_keymap())
                self.assertNotEqual(win.keymap, saved)
            finally:
                win.close()
                app.processEvents()

    def test_dialog_build_failure(self):
        from unittest import mock
        from PyQt6.QtCore import QEventLoop, QTimer
        from PyQt6.QtWidgets import QApplication
        from kloopy import build_dialog

        fb = self.fb
        app = QApplication.instance() or QApplication([])
        with mock.patch.object(fb, "REPO_DIR", self.repo), \
             mock.patch.object(fb, "build_command", lambda m: [sys.executable, "-c", "import sys; sys.stderr.write('boom\\n'); sys.exit(3)"]):
            dlg = build_dialog.BuildFlashDialog(MODEL_APLUS, reboot_to_bootloader=lambda: self.fail("no reboot"))
            loop = QEventLoop()
            dlg._proc_done = False
            QTimer.singleShot(5000, loop.quit)
            dlg.start()
            dlg._proc.finished.connect(lambda *a: QTimer.singleShot(0, loop.quit))
            loop.exec()
            self.assertIn("Build failed (exit 3)", dlg.log.toPlainText())
            self.assertIn("boom", dlg.log.toPlainText())
            self.assertTrue(dlg.btn_start.isEnabled())
            dlg.close()
            app.processEvents()


class AssignPaneTests(unittest.TestCase):
    def test_catalog_and_search(self) -> None:
        from kloopy.devices import MODEL_APLUS, MODEL_NANO2
        from kloopy.picker import build_catalog, layer_keycode, search_catalog

        names = ["Base", "Left", "KDE"]
        cat = build_catalog(MODEL_APLUS, True, names, macro_count=16, macro_names={2: "Sign-off"}, mac=False,
                            include_kde=True)
        cats = []
        for a in cat:
            if a.path[0] not in cats:
                cats.append(a.path[0])
        self.assertEqual(
            cats,
            ["KDE Plasma", "Mouse", "Editing", "Browsing", "Media & System", "Layers",
             "Tap / Hold", "Macros", "Keyboard Keys", "Special"],
        )
        # nothing from the old picker got lost
        from kloopy.keycodes import PICKER_CATEGORIES
        codes = {a.code for a in cat}
        for cat_name, items in PICKER_CATEGORIES.items():
            if cat_name == "Layers":
                continue
            for label, code in items:
                if code in (0x7E40, 0x7E41, 0x7E42, 0x7E43, 0x7E44, 0x7E45, 0x7E46, 0x7E47,
                            0x7E48, 0x7E49, 0x7E4A, 0x7E4B, 0x7E4C, 0x7E4D, 0x7E4E):
                    continue  # model-specific, checked in the GUI test
                self.assertIn(code, codes, label)

        # search covers labels, shortcuts, QMK names and hex across categories
        self.assertEqual(search_catalog(cat, "ctrl+c")[0].label, "Copy (Ctrl+C)")
        self.assertIn(0x7703 - 1, [a.code for a in search_catalog(cat, "sign-off")])
        self.assertTrue(any(a.code == 0x00AE for a in search_catalog(cat, "KC_MPLY")))
        self.assertTrue(any(a.code == 0x7E45 for a in search_catalog(cat, "0x7e45")))
        self.assertTrue(any(a.path[0] == "Layers" for a in search_catalog(cat, "toggle kde")))
        self.assertEqual(search_catalog(cat, "nothing-matches-this"), [])

        # layer form encodings
        self.assertEqual(layer_keycode("MO", 2), 0x5222)
        self.assertEqual(layer_keycode("TG", 1), 0x5261)
        self.assertEqual(layer_keycode("DF", 0), 0x5240)
        self.assertEqual(layer_keycode("LT", 2, 0x002C), 0x422C)

        # Nano: no A+ wheel keys, no macros when the device reports none
        nano = build_catalog(MODEL_NANO2, True, ["Base"], macro_count=0)
        self.assertNotIn(0x7E41, {a.code for a in nano})
        self.assertNotIn("Macros", {a.path[0] for a in nano})

        # off KDE the KDE shortcut category is not offered; everything else is
        other = build_catalog(MODEL_APLUS, True, names, include_kde=False)
        self.assertNotIn("KDE Plasma", {a.path[0] for a in other})
        self.assertIn("Editing", {a.path[0] for a in other})

    def test_assign_pane_in_window(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication
        from kloopy.devices import MODEL_APLUS
        from kloopy.main_window import MainWindow

        from unittest import mock
        from kloopy import platform_support

        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(platform_support, "desktop", lambda: "kde"), \
                mock.patch.object(platform_support, "IS_MACOS", False):  # Ctrl shortcuts, as on KDE
            store = ProfileStore(base_dir=Path(tmp) / "cfg")
            win = MainWindow(device=MockPloopyDevice(model=MODEL_APLUS), store=store)
            try:
                self.assertEqual(win.right_tabs.tabText(0), "Assign")
                picker = win.picker
                # categories browse with subcategories
                self.assertTrue(picker.select("list", "KDE Plasma", "Desktops"))
                self.assertIn(0x094F, picker.shown_codes())  # Next Virtual Desktop
                self.assertNotIn(0x0119, picker.shown_codes())  # Paste is under Editing
                # searching jumps across categories; Enter assigns the first match
                win.selected_col = 2
                picker.search.setText("paste")
                self.assertEqual(picker.shown_codes()[0], 0x0119)
                picker.search.returnPressed.emit()
                app.processEvents()
                self.assertEqual(win.keymap[win.current_layer][2], 0x0119)
                # typed QMK expressions not in the catalogue are offered too
                picker.search.setText("LT(1, KC_SPC)")
                self.assertIn(0x412C, picker.shown_codes())
                # recent list remembers the assignment and persists it
                picker.search.clear()
                self.assertTrue(picker.select("recent"))
                self.assertEqual(picker.shown_codes()[0], 0x0119)
                self.assertTrue((Path(tmp) / "cfg" / "recent_keycodes.json").exists())
                # layer form
                self.assertTrue(picker.select("layers"))
                self.assertIs(picker.stack.currentWidget(), picker.layer_form)
                form = picker.layer_form
                form.cmb_kind.setCurrentIndex(form.cmb_kind.findData("TG"))
                form.cmb_layer.setCurrentIndex(1)
                form.btn_apply.click()
                app.processEvents()
                self.assertEqual(win.keymap[win.current_layer][2], 0x5261)
                # the shortcut builder lives on the Shortcut… page
                titles = [t for t, _w in picker._pages]
                self.assertTrue(picker.select("page", titles.index("Shortcut…")))
                self.assertTrue(win.human_input.isVisibleTo(picker))
                # Mod-Tap page: hold Ctrl+Shift, tap A
                self.assertTrue(picker.select("page", titles.index("Mod-Tap…")))
                mt = picker.modtap_form
                mt.chk_mods[1].setChecked(True)  # Ctrl is preset; add Shift
                mt.cmb_tap.setCurrentIndex(mt.cmb_tap.findData(0x0004))
                mt.btn_apply.click()
                app.processEvents()
                self.assertEqual(win.keymap[win.current_layer][2], 0x2304)
                self.assertEqual(format_keycode(0x2304), "MT(MOD_LCTL|MOD_LSFT, KC_A)")
            finally:
                win.close()
                app.processEvents()


class MacroCodecTests(unittest.TestCase):
    def test_encode_decode_roundtrip(self) -> None:
        from kloopy.macros import (
            MacroError, MacroStep, decode_buffer, decode_macro, encode_buffer, encode_macro,
            simplify_presses, steps_for_keycode, summarize,
        )

        steps = steps_for_keycode(0x0106)  # Ctrl+C
        self.assertEqual([(s.kind, s.value) for s in steps], [("down", 0xE0), ("tap", 0x06), ("up", 0xE0)])
        steps += [MacroStep("delay", 150), MacroStep("text", "hi there!\n"), MacroStep("tap", 0xD1)]
        raw = encode_macro(steps)
        # exactly the bytes QMK's send_string expects
        self.assertEqual(
            raw,
            b"\x01\x02\xe0\x01\x01\x06\x01\x03\xe0\x01\x04150|hi there!\n\x01\x01\xd1",
        )
        back = decode_macro(raw)
        self.assertEqual([(s.kind, s.value) for s in back], [(s.kind, s.value) for s in steps])
        self.assertEqual(summarize(back, 200), "Ctrl+C, Wait 150 ms, Type “hi there!\n”, Tap Left Click")

        buf = encode_buffer([steps, [], [MacroStep("text", "x")]], 100)
        self.assertEqual(buf.count(0), 3)
        macros = decode_buffer(buf + bytes(20), 5)
        self.assertEqual(len(macros), 5)
        self.assertEqual(macros[1], [])
        self.assertEqual(macros[2][0].value, "x")
        self.assertEqual(macros[3], [])

        with self.assertRaises(MacroError):
            encode_buffer([[MacroStep("text", "a" * 50)]], 20)  # too big
        with self.assertRaises(MacroError):
            encode_macro([MacroStep("text", "Grüße")])  # not US-ASCII
        with self.assertRaises(MacroError):
            steps_for_keycode(0x7E45)  # Ploopy drag scroll: not possible in a macro
        with self.assertRaises(MacroError):
            encode_macro([MacroStep("delay", 999999)])

        rec = [MacroStep("down", 0x04), MacroStep("up", 0x04), MacroStep("down", 0xE1), MacroStep("up", 0xE1)]
        self.assertEqual([(s.kind, s.value) for s in simplify_presses(rec)],
                         [("tap", 0x04), ("down", 0xE1), ("up", 0xE1)])

    def test_slots_device_profile_and_names(self) -> None:
        from kloopy.devices import MODEL_APLUS
        from kloopy.macros import MacroNames, MacroSlot, MacroStep, read_slots, write_slots

        dev = MockPloopyDevice(model=MODEL_APLUS)
        info = dev.connect()
        slots = [MacroSlot() for _ in range(info.macro_count)]
        slots[1] = MacroSlot("Sign", [MacroStep("text", "Regards")])
        used = write_slots(dev, slots, info.macro_buffer_size)
        self.assertEqual(used, 16 + 7)
        again = read_slots(dev, info.macro_count, {1: "Sign"})
        self.assertEqual(again[1].name, "Sign")
        self.assertEqual(again[1].steps[0].value, "Regards")
        self.assertEqual(again[0].steps, [])

        prof = Profile(name="p", keymap=MODEL_APLUS.factory_keymap_list(), layer_names=list(MODEL_APLUS.layer_names),
                       device="aplus", macros=again)
        loaded = Profile.from_dict(json.loads(json.dumps(prof.to_dict())))
        self.assertEqual(loaded.macros[1].name, "Sign")
        self.assertEqual(loaded.macros[1].steps[0].value, "Regards")
        # a profile without macros leaves them alone
        plain = Profile(name="q", keymap=MODEL_APLUS.factory_keymap_list(), layer_names=list(MODEL_APLUS.layer_names))
        self.assertIsNone(Profile.from_dict(plain.to_dict()).macros)

        with tempfile.TemporaryDirectory() as tmp:
            names = MacroNames(Path(tmp))
            names.set("aplus", {1: "Sign", 3: ""})
            self.assertEqual(names.get("aplus"), {1: "Sign"})
            self.assertEqual(names.get("nano2"), {})


class MacroEditorTests(unittest.TestCase):
    def test_macros_tab_in_window(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import QApplication
        from kloopy.devices import MODEL_APLUS
        from kloopy.macros import MacroStep, decode_buffer
        from kloopy.main_window import MainWindow

        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            store = ProfileStore(base_dir=Path(tmp) / "cfg")
            dev = MockPloopyDevice(model=MODEL_APLUS)
            win = MainWindow(device=dev, store=store)
            try:
                self.assertEqual([win.right_tabs.tabText(i) for i in range(3)], ["Assign", "Macros", "Profiles"])
                ed = win.macro_editor
                self.assertEqual(ed.slot_list.count(), 16)
                self.assertFalse(ed.btn_save.isEnabled())

                # edit M2: name + Ctrl+C + text, then save to the trackball
                ed.select_slot(2)
                ed.edt_name.setText("Sig")
                ed.edt_name.textEdited.emit("Sig")
                ed.append_steps([MacroStep("down", 0xE0), MacroStep("tap", 0x06), MacroStep("up", 0xE0)])
                ed.append_steps([MacroStep("text", "Best")])
                self.assertTrue(ed.is_dirty())
                self.assertTrue(ed.btn_save.isEnabled())
                self.assertIn("Ctrl+C", ed.slot_list.item(2).text())
                self.assertTrue(ed.save_to_device())
                on_dev = decode_buffer(dev.read_macro_buffer(), 16)
                self.assertEqual([st.kind for st in on_dev[2]], ["down", "tap", "up", "text"])
                self.assertFalse(ed.is_dirty())
                # names are kept by the app and shown in the Assign pane
                self.assertEqual(win.macro_names_store.get("aplus"), {2: "Sig"})
                win.picker.select("list", "Macros")
                labels = [win.picker.list.item(i).text() for i in range(win.picker.list.count())]
                self.assertTrue(any(lbl.startswith("Macro 2: Sig") for lbl in labels))

                # assign it to button 5
                win.selected_col = 4
                ed.btn_assign.click()
                app.processEvents()
                self.assertEqual(win.keymap[win.current_layer][4], 0x7702)

                # recorder: Shift down, A down/up, pause, Shift up
                rec = ed.recorder
                rec.combine_taps = True
                rec.record_delays = True
                rec.min_delay_ms = 50
                rec.setChecked(True)
                rec.feed("down", int(Qt.Key.Key_Shift), 1000)
                rec.feed("down", int(Qt.Key.Key_A), 1010)
                rec.feed("down", int(Qt.Key.Key_A), 1020)  # auto-repeat ignored
                rec.feed("up", int(Qt.Key.Key_A), 1030)
                rec.feed("up", int(Qt.Key.Key_Shift), 1200)
                ed.select_slot(3)
                rec.setChecked(False)
                got = [(st.kind, st.value) for st in ed.slots()[3].steps]
                self.assertEqual(got, [("down", 0xE1), ("tap", 0x04), ("delay", 170), ("up", 0xE1)])
                ed.revert()
                self.assertEqual(ed.slots()[3].steps, [])

                # profiles carry macros; applying one writes them back
                prof_path = win.save_layout_to_path(Path(tmp) / "p.json")
                data = json.loads(prof_path.read_text(encoding="utf-8"))
                self.assertEqual(data["macros"][2]["name"], "Sig")
                dev.write_macro_buffer(bytes(16))  # wipe
                win._load_and_apply_profile(prof_path)
                self.assertEqual(decode_buffer(dev.read_macro_buffer(), 16)[2][3].value, "Best")

                # after a flash that wiped the macros, they are restored
                snapshot = win._current_macros()
                dev.write_macro_buffer(bytes(64))
                msg = win._after_flash(None, snapshot)
                self.assertIn("Restored your macros", msg)
                self.assertEqual(decode_buffer(dev.read_macro_buffer(), 16)[2][3].value, "Best")
            finally:
                win.close()
                app.processEvents()


class RenameCompatibilityTests(unittest.TestCase):
    def test_old_profiles_and_config_dir(self) -> None:
        from unittest import mock
        from kloopy.custom_channel import CustomFwConfig
        from kloopy.devices import MODEL_APLUS
        from kloopy import profiles as prof_mod

        cfg = CustomFwConfig()
        prof = Profile(name="n", keymap=MODEL_APLUS.factory_keymap_list(),
                       layer_names=list(MODEL_APLUS.layer_names), custom_config=cfg)
        data = prof.to_dict()
        self.assertEqual(data["schema"], "kloopy-profile-v1")
        self.assertIn("custom_fw", data)
        # a profile saved before the rename still loads, settings included
        old = dict(data)
        old["schema"] = "ploopy-aplus-profile-v1"
        old["aplus_custom"] = old.pop("custom_fw")
        loaded = Profile.from_dict(old)
        self.assertIsNotNone(loaded.custom_config)
        self.assertEqual(loaded.custom_config.to_dict(), cfg.to_dict())

        with tempfile.TemporaryDirectory() as home:
            old_dir = Path(home) / ".config" / "ploopy-aplus-config"
            (old_dir / "profiles").mkdir(parents=True)
            (old_dir / "profiles" / "mine.json").write_text("{}")
            # pin the base folder: CI sets XDG_CONFIG_HOME, and Windows/macOS use their own
            from kloopy import platform_support
            with mock.patch.object(platform_support, "config_base_dir", return_value=Path(home) / ".config"):
                new_dir = prof_mod.default_config_dir()
                self.assertEqual(new_dir, Path(home) / ".config" / "kloopy")
                self.assertTrue((new_dir / "profiles" / "mine.json").exists())
                self.assertFalse(old_dir.exists())
                self.assertEqual(prof_mod.default_config_dir(), new_dir)  # second call: no-op


class MatrixStateTests(unittest.TestCase):
    def test_matrix_reply_parsing(self) -> None:
        from kloopy.devices import MODEL_APLUS, MODEL_NANO2
        from kloopy.hid_device import PloopyDevice

        sent = []

        class Fake(PloopyDevice):
            def __init__(self, model, reply):
                super().__init__(device_path="/dev/null", model=model)
                self.reply = reply

            def _xfer(self, cmd, *args):
                sent.append((cmd, args))
                return bytes(self.reply) + bytes(32 - len(self.reply))

        # A+: buttons #1 and #8 held -> row bits 0b1000_0001 in byte 3 (byte 2 is the offset)
        aplus = Fake(MODEL_APLUS, [0x02, 0x03, 0x00, 0x81])
        self.assertEqual(aplus.get_matrix_state(), [True] + [False] * 6 + [True])
        self.assertEqual(sent[-1], (0x02, (0x03, 0)))
        self.assertEqual(Fake(MODEL_NANO2, [0x02, 0x03, 0x00, 0x01]).get_matrix_state(), [True])
        self.assertEqual(Fake(MODEL_NANO2, [0x02, 0x03, 0x00, 0x00]).get_matrix_state(), [False])


class LogPaneTests(unittest.TestCase):
    def test_log_pane_in_window(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        import logging
        from PyQt6.QtWidgets import QApplication
        from kloopy.custom_channel import CustomChannelClient, RT_ACTION_ON, RT_TARGET_DRAG_SCROLL
        from kloopy.devices import MODEL_NANO2
        from kloopy.main_window import MainWindow

        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            dev = MockPloopyDevice(model=MODEL_NANO2)
            win = MainWindow(device=dev, store=ProfileStore(base_dir=Path(tmp) / "cfg"))
            try:
                pane = win.log_pane
                self.assertFalse(win.log_dock.isVisible())
                self.assertIn("Log", [a.text() for a in win.view_menu.actions()])
                self.assertTrue(any("Connected:" in e.message for e in pane.entries()))

                # a button write is logged with old and new value and the device name
                win.selected_col = 0
                win._apply_keycode_to_selected(0x00D1)
                last = pane.entries()[-1]
                self.assertEqual(last.device, "Nano 2")
                self.assertIn("→ Left Click", last.message)

                # warnings are logged and filterable
                win._log("something went wrong", logging.WARNING)
                pane.chk_problems.setChecked(True)
                self.assertEqual(pane.text().count("\n"), 0)
                self.assertIn("WARNING: something went wrong", pane.text())
                pane.chk_problems.setChecked(False)
                pane.edt_filter.setText("left click")
                self.assertIn("Left Click", pane.text())
                self.assertNotIn("something went wrong", pane.text())
                pane.edt_filter.clear()

                # watching logs changes made on the trackball itself
                pane.chk_watch.setChecked(True)
                self.assertTrue(win._watch_timer.isActive())
                win._watch_tick()
                CustomChannelClient(dev.xfer).set_runtime(RT_TARGET_DRAG_SCROLL, RT_ACTION_ON)
                win._watch_ticks = 0  # modes are read every WATCH_STATE_EVERY ticks
                win._watch_tick()
                self.assertIn("drag scroll ON", pane.entries()[-1].message)
                # button presses: what the button does on the active layer, and the release
                states = iter([[False], [True], [False]])
                dev.get_matrix_state = lambda: next(states)
                win.keymap[0][0] = 0x7E4A  # drag scroll hold / double-tap lock
                win._watch_ticks = 1  # skip the telemetry step
                for _ in range(3):
                    win._watch_tick()
                msgs = [e.message for e in pane.entries()[-2:]]
                self.assertTrue(msgs[0].startswith("#1 Button pressed → "), msgs[0])
                self.assertIn("(L0)", msgs[0])
                self.assertTrue(msgs[1].startswith("#1 released after "), msgs[1])
                pane.chk_watch.setChecked(False)
                self.assertFalse(win._watch_timer.isActive())

                pane.clear()
                self.assertEqual(pane.text(), "")
            finally:
                win.close()
                app.processEvents()


class ReviewFixTests(unittest.TestCase):
    def setUp(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    def test_premounted_drive_needs_confirmation_and_a_restart(self) -> None:
        from unittest import mock
        from PyQt6.QtCore import QEventLoop, QTimer
        from PyQt6.QtWidgets import QApplication
        from kloopy import build_dialog
        from kloopy import firmware_builder as fb
        from kloopy.devices import MODEL_NANO2
        from kloopy.hid_device import DiscoveredDevice

        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            uf2 = tmp / "fw.uf2"
            uf2.write_bytes(FirmwareBuilderTests._uf2())
            mnt = tmp / "RPI-RP2"
            mnt.mkdir()
            disc = DiscoveredDevice(path="/dev/fake", model=MODEL_NANO2, hid_name="Nano 2", vid=0x5043, pid=0x4CE5)
            for answer in (False, True):
                with mock.patch.object(fb, "REPO_DIR", tmp), \
                     mock.patch.object(fb, "build_command", lambda m: [sys.executable, "-c", "pass"]), \
                     mock.patch.object(fb, "uf2_path", lambda m: uf2), \
                     mock.patch.object(fb, "find_rp2_mount", lambda: mnt), \
                     mock.patch.object(fb, "rp2_block_device", lambda: None), \
                     mock.patch.object(build_dialog, "list_connected_ploopy_devices", lambda: [disc]), \
                     mock.patch.object(build_dialog, "REAPPEAR_WAIT_S", 0.3), \
                     mock.patch.object(build_dialog.BuildFlashDialog, "_confirm_premounted", lambda self, m: answer):
                    (tmp / "firmware" / "nano2_kde").mkdir(parents=True, exist_ok=True)
                    dlg = build_dialog.BuildFlashDialog(MODEL_NANO2, reboot_to_bootloader=lambda: self.fail("no reboot"))
                    dlg._timer.setInterval(20)
                    loop = QEventLoop()
                    QTimer.singleShot(3000, loop.quit)
                    check = QTimer()
                    check.timeout.connect(lambda: loop.quit() if dlg._stage in ("done", "failed") or "✖" in dlg.log.toPlainText() else None)
                    check.start(20)
                    dlg.start()
                    loop.exec()
                    log = dlg.log.toPlainText()
                    if not answer:
                        self.assertIn("Cancelled", log)
                        self.assertFalse((mnt / uf2.name).exists())
                    else:
                        # copied, but the trackball never left: no false "Done"
                        self.assertTrue((mnt / uf2.name).exists())
                        self.assertIn("never restarted", log)
                        self.assertNotIn("✔ Done", log)
                    dlg.close()
                    app.processEvents()

    def test_copy_tolerates_error_after_last_block(self) -> None:
        from unittest import mock
        from kloopy import firmware_builder as fb

        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "a.uf2"
            src.write_bytes(b"x" * 1000)
            dst = Path(tmp) / "drive"
            dst.mkdir()
            with mock.patch.object(fb.os, "fsync", side_effect=OSError(5, "EIO")):
                self.assertEqual(fb.copy_uf2(src, dst).read_bytes(), b"x" * 1000)

    @unittest.skipUnless(sys.platform.startswith("linux"), "checks the process tree in /proc")
    def test_cancel_kills_the_whole_build(self) -> None:
        import subprocess
        import time as _t
        from kloopy.build_dialog import _children, kill_process_tree

        proc = subprocess.Popen(["bash", "-c", "sleep 30 & sleep 30 & wait"])
        try:
            deadline = _t.monotonic() + 3
            while len(_children(proc.pid)) < 2 and _t.monotonic() < deadline:
                _t.sleep(0.05)
            kids = _children(proc.pid)
            self.assertEqual(len(kids), 2)
            kill_process_tree(proc.pid)
            _t.sleep(0.3)
            for k in kids:
                self.assertFalse(Path(f"/proc/{k}").exists() and "Z" not in Path(f"/proc/{k}/stat").read_text(encoding="utf-8").split()[2])
        finally:
            proc.kill()
            proc.wait()

    def test_after_flash_restores_map_even_if_macros_fail(self) -> None:
        from PyQt6.QtWidgets import QApplication
        from kloopy.hid_device import HidDeviceError
        from kloopy.macros import MacroSlot, MacroStep
        from kloopy.main_window import MainWindow

        app = QApplication.instance() or QApplication([])
        dev = MockPloopyDevice()
        with tempfile.TemporaryDirectory() as tmp:
            win = MainWindow(device=dev, store=ProfileStore(base_dir=Path(tmp)))
            try:
                saved = [list(r) for r in win.keymap]
                saved[2][1] = 0x0119
                dev.reset_keymap()

                def broken(_data):
                    raise HidDeviceError("verify failed")

                dev.write_macro_buffer = broken
                msg = win._after_flash(saved, [MacroSlot("x", [MacroStep("text", "hi")])])
                self.assertEqual(win.keymap, saved)
                self.assertIn("Restored your button map", msg)
                self.assertIn("Macros NOT restored", msg)
            finally:
                win.close()
                app.processEvents()




# The GUI tests must never reach a real trackball: MainWindow rescans for devices, and a
# plugged-in trackball (on a developer's machine, unlike CI) would be opened and queried.
# Tests that need discovery patch it themselves on top of this.
_no_hardware = None


def setUpModule():
    global _no_hardware
    from unittest import mock
    from kloopy import main_window

    _no_hardware = mock.patch.object(main_window, "list_connected_ploopy_devices", lambda: [])
    _no_hardware.start()
    # Firmware manager: only the (patched) local build counts, and recipes / the library
    # live in a temporary settings folder, never the real one
    from kloopy import firmware_manager

    global _fm_tmp
    _fm_tmp = tempfile.TemporaryDirectory()
    for p in (
        mock.patch.object(firmware_manager, "container_runtime", lambda: None),
        mock.patch.object(firmware_manager, "github_repo", lambda repo_dir=None: None),
        mock.patch.object(firmware_manager, "default_config_dir", lambda: Path(_fm_tmp.name)),
        mock.patch.object(firmware_manager, "git_commit", lambda repo_dir=None: "test"),
    ):
        p.start()
        _module_patches.append(p)


_module_patches = []
_fm_tmp = None


def tearDownModule():
    if _no_hardware is not None:
        _no_hardware.stop()
    for p in _module_patches:
        p.stop()
    if _fm_tmp is not None:
        _fm_tmp.cleanup()

class PlatformSupportTests(unittest.TestCase):
    """The per-OS layer: settings folder, bootloader drive, desktop detection, hidapi."""

    def test_config_dir_per_os(self):
        from unittest import mock
        from kloopy import platform_support as ps

        with mock.patch.object(ps, "IS_WINDOWS", True), mock.patch.object(ps, "IS_MACOS", False), \
                mock.patch.dict(os.environ, {"APPDATA": r"C:\Users\u\AppData\Roaming"}):
            self.assertEqual(str(ps.config_base_dir()), r"C:\Users\u\AppData\Roaming")
        with mock.patch.object(ps, "IS_WINDOWS", False), mock.patch.object(ps, "IS_MACOS", True):
            self.assertEqual(ps.config_base_dir(), Path.home() / "Library" / "Application Support")
        with mock.patch.object(ps, "IS_WINDOWS", False), mock.patch.object(ps, "IS_MACOS", False), \
                mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": "/x/cfg"}):
            self.assertEqual(ps.config_base_dir(), Path("/x/cfg"))

    def test_desktop_detection(self):
        from unittest import mock
        from kloopy import platform_support as ps

        cases = {"KDE": "kde", "ubuntu:GNOME": "gnome", "XFCE": "other"}
        for env, want in cases.items():
            with mock.patch.object(ps, "IS_WINDOWS", False), mock.patch.object(ps, "IS_MACOS", False), \
                    mock.patch.dict(os.environ, {"XDG_CURRENT_DESKTOP": env, "DESKTOP_SESSION": ""}):
                self.assertEqual(ps.desktop(), want, env)

    def test_rp2_drive_found_by_marker_file(self):
        from unittest import mock
        from kloopy import platform_support as ps

        with tempfile.TemporaryDirectory() as tmp:
            other, rp2 = Path(tmp) / "USBSTICK", Path(tmp) / "RPI-RP2"
            other.mkdir()
            rp2.mkdir()
            with mock.patch.object(ps, "rp2_candidates", lambda: [other, rp2]):
                self.assertIsNone(ps.find_rp2_mount())  # no INFO_UF2.TXT yet
                (rp2 / "INFO_UF2.TXT").write_text("UF2 Bootloader\n")
                self.assertEqual(ps.find_rp2_mount(), rp2)

    def test_hidapi_backend_with_fake_binding(self):
        """Discovery keeps only the raw HID interface; packets keep the 0x00 report-ID prefix."""
        import sys
        import types
        from unittest import mock
        from kloopy import hid_device as hd
        from kloopy import platform_support as ps

        written, hangs = [], []

        class FakeDev:
            nonblocking = False

            def open_path(self, path):
                self.path = path

            def set_nonblocking(self, on):
                self.nonblocking = bool(on)

            def write(self, data):
                written.append(bytes(data))
                return len(data)

            def read(self, n, timeout_ms):
                if timeout_ms == 0:
                    # real cython-hidapi: read(n, 0) is hid_read, which blocks forever
                    # unless the device was made non-blocking
                    if not self.nonblocking:
                        hangs.append("read(n, 0) on a blocking device")
                    return []
                cmd = written[-1][1]
                return [cmd, 0x00, 0x0C] + [0] * 29 if cmd == 0x01 else [cmd, 8] + [0] * 30

            def close(self):
                pass

        entries = [
            {"vendor_id": 0x5043, "product_id": 0x4CE5, "usage_page": 0x0001, "usage": 0x02,
             "path": b"\\\\?\\hid#mouse", "product_string": "Ploopy Nano 2 Trackball"},
            {"vendor_id": 0x5043, "product_id": 0x4CE5, "usage_page": 0xFF60, "usage": 0x61,
             "path": b"\\\\?\\hid#raw", "product_string": "Ploopy Nano 2 Trackball"},
        ]
        fake = types.SimpleNamespace(device=FakeDev, enumerate=lambda vid, pid: entries)
        with mock.patch.dict(sys.modules, {"hid": fake}), mock.patch.object(ps, "IS_LINUX", False), \
                mock.patch.dict(os.environ, {"KLOOPY_HID_BACKEND": ""}):
            self.assertEqual(hd.hid_backend(), "hidapi")
            found = hd.list_connected_ploopy_devices()
            self.assertEqual([d.path for d in found], ["\\\\?\\hid#raw"])
            dev = hd.PloopyDevice(device_path=found[0].path, model=found[0].model)
            info = dev.connect()
            self.assertEqual((info.protocol_version, info.layer_count), (0x0C, 8))
            resp = dev.xfer(0x01)
            self.assertEqual(written[-1][:2], b"\x00\x01")
            self.assertEqual(len(written[-1]), 33)
            self.assertEqual(resp[0], 0x01)
            self.assertEqual(hangs, [], "would hang on real hidapi")
            dev.close()

    def test_device_labels_short_off_linux(self):
        from unittest import mock
        from kloopy import platform_support as ps
        from kloopy.devices import MODEL_APLUS, MODEL_NANO2
        from kloopy.hid_device import DiscoveredDevice
        from kloopy.main_window import device_labels

        win = r"\\?\HID#VID_5043&PID_81DB&MI_01#8&23e2326c&0&0000#{4d1e55b2-f16f-11cf-88cb-001111000030}"
        found = [
            DiscoveredDevice(path=win + "a", model=MODEL_APLUS, hid_name="A+", vid=0x5043, pid=0x81DB),
            DiscoveredDevice(path=win + "b", model=MODEL_NANO2, hid_name="Nano", vid=0x5043, pid=0x4CE5),
            DiscoveredDevice(path=win + "c", model=MODEL_APLUS, hid_name="A+", vid=0x5043, pid=0x81DB),
        ]
        with mock.patch.object(ps, "IS_LINUX", False):
            a, nano = MODEL_APLUS.short_name, MODEL_NANO2.short_name
            self.assertEqual(device_labels(found), [f"{a} #1", nano, f"{a} #2"])
        with mock.patch.object(ps, "IS_LINUX", True):
            self.assertIn("(", device_labels(found[:1])[0])

    def test_stock_firmware_tab_stays_browsable_and_kde_tab_hidden_off_kde(self):
        """Stock firmware greys out the settings but keeps sub-tabs and scrolling usable
        (reported from Windows: the whole pane ignored clicks and wheel); the KDE Mouse tab
        only exists on KDE."""
        from unittest import mock
        from PyQt6.QtWidgets import QApplication, QScrollArea
        from kloopy import platform_support as ps
        from kloopy.hid_device import MockPloopyDevice
        from kloopy.main_window import MainWindow
        from kloopy.profiles import ProfileStore

        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(ps, "desktop", lambda: "windows"):
            dev = MockPloopyDevice(model=MODEL_APLUS, simulate_custom_firmware=False)
            win = MainWindow(device=dev, store=ProfileStore(Path(tmp)))
            app.processEvents()
            panel = win.custom_fw_panel
            self.assertTrue(panel.subtabs.isEnabled())
            for i in range(panel.subtabs.count()):
                page = panel.subtabs.widget(i)
                self.assertIsInstance(page, QScrollArea)
                self.assertTrue(page.verticalScrollBar().isEnabled())
                self.assertFalse(page.widget().isEnabled())
            self.assertFalse(win.right_tabs.isTabVisible(win.kde_mouse_tab_index))
            win.close()

    def test_missing_hidapi_gives_install_hint(self):
        import sys
        from unittest import mock
        from kloopy import hid_device as hd
        from kloopy import platform_support as ps

        with mock.patch.dict(sys.modules, {"hid": None, "hidraw": None}), mock.patch.object(ps, "IS_LINUX", False):
            with self.assertRaisesRegex(hd.HidDeviceError, "pip install hidapi"):
                hd._list_hidapi()


class FirmwareManagerTests(unittest.TestCase):
    """Product catalogue, recipes, firmware library and build methods."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_catalogue_matches_models_and_keymaps(self):
        from kloopy import firmware_catalog as fc
        from kloopy.devices import ALL_MODELS

        repo = fc.REPO_DIR
        self.assertEqual(set(fc.TARGETS), {m.model_id for m in ALL_MODELS if m.supports_custom_fw})
        for m in ALL_MODELS:
            t = fc.target_for(m.model_id)
            self.assertTrue((repo / "firmware" / t.keymap_src / "keymap.c").is_file(), t)
            self.assertEqual(t.experimental, m.experimental, m.model_id)
            self.assertTrue(m.fw_device_type, m.model_id)
            # every button has a default and the base layer matches the button list
            self.assertEqual(len(m.factory_keymap[0]), m.cols)
            self.assertEqual(sorted(b.col for b in m.buttons), list(range(m.cols)))
            self.assertIn(f"PK_DEVICE_TYPE", (repo / "firmware" / t.keymap_src / "config.h").read_text(encoding="utf-8"))
        self.assertEqual(fc.TARGETS["nano2"].uf2_name(stock=True), "ploopyco_nano_2_rev2_003_default.uf2")

    def test_recipe_fingerprint_and_files(self):
        from kloopy import firmware_manager as fm

        a = fm.Recipe("Work", "nano2")
        b = fm.Recipe("Home", "nano2")
        self.assertEqual(a.recipe_id, b.recipe_id)  # the name is not part of what gets built
        c = fm.Recipe("Work", "nano2", options={**a.options, "layer_count": 4})
        self.assertNotEqual(a.recipe_id, c.recipe_id)
        self.assertNotEqual(a.recipe_id, fm.Recipe("Work", "adept").recipe_id)
        stock = fm.Recipe("Stock", "nano2", fm.KIND_STOCK, {})
        self.assertNotEqual(stock.recipe_id, a.recipe_id)
        path = fm.save_recipe(c, self.base)
        self.assertEqual([r.name for r in fm.list_recipes("nano2", self.base)], ["Work"])
        self.assertEqual(fm.load_recipe(path).options["layer_count"], 4)
        self.assertEqual(fm.list_recipes("adept", self.base), [])
        with self.assertRaises(ValueError):
            fm.Recipe.from_json({"schema": "something-else"})
        with self.assertRaises(ValueError):
            fm.Recipe.from_json({"schema": fm.RECIPE_SCHEMA, "model_id": "trackpad"})
        # out-of-range options are clamped when loaded
        raw = c.to_json()
        raw["options"]["layer_count"] = 99
        self.assertLessEqual(fm.Recipe.from_json(raw).options["layer_count"], 8)
        fm.delete_recipe(c, self.base)
        self.assertEqual(fm.list_recipes("nano2", self.base), [])
        self.assertIn("Layers", fm.describe_recipe(c).title())
        self.assertIn("stock", fm.describe_recipe(stock))

    def test_library_keeps_dedupes_and_prunes(self):
        import datetime as dt
        from kloopy import firmware_manager as fm

        r = fm.Recipe("Work", "adept")
        uf2 = self.base / "x.uf2"
        entries = []
        for i in range(13):
            uf2.write_bytes(b"build %d" % i)
            when = dt.datetime(2026, 12, 1, 10, i)
            entries.append(fm.add_to_library(uf2, r, "test", base=self.base, commit="abc", now=when))
            if i == 1:
                fm.mark_flashed(entries[1], now=when)
        # same file again: not stored twice
        again = fm.add_to_library(uf2, r, "test", base=self.base, commit="abc")
        self.assertEqual(again.uf2, entries[-1].uf2)
        lib = fm.list_library("adept", self.base)
        self.assertEqual(len(lib), fm.LIBRARY_KEEP + 1)  # newest 10 + the one flashed last
        self.assertEqual(lib[0].uf2, entries[-1].uf2)  # newest first
        self.assertIn(entries[1].uf2, [e.uf2 for e in lib])
        self.assertNotIn(entries[0].uf2, [e.uf2 for e in lib])
        self.assertEqual(lib[0].recipe.name, "Work")
        self.assertIn("commit abc", lib[0].summary())
        found = fm.find_by_recipe_id("adept", r.recipe_id, self.base)
        self.assertIsNotNone(found)
        fm.delete_from_library(lib[0])
        self.assertEqual(len(fm.list_library("adept", self.base)), fm.LIBRARY_KEEP)

    def test_build_commands_per_method(self):
        from unittest import mock
        from kloopy import firmware_builder as fb
        from kloopy import firmware_manager as fm
        from kloopy.devices import MODEL_CLASSIC, MODEL_NANO2

        stock = fm.Recipe("Stock", "nano2", fm.KIND_STOCK, {})
        kloopy = fm.Recipe("K", "classic")
        local = fm.build_command(MODEL_NANO2, stock, fm.METHOD_LOCAL)
        self.assertEqual(local[-2:], ["--stock", "nano2"])
        self.assertEqual(fm.output_uf2(MODEL_NANO2, stock).name, "ploopyco_nano_2_rev2_003_default.uf2")
        self.assertEqual(fm.output_uf2(MODEL_CLASSIC, kloopy).name, "ploopyco_trackball_rev1_007_kde_custom.uf2")
        with mock.patch.object(fm, "container_runtime", lambda: "podman"), \
             mock.patch.object(fm, "container_cache_dir", lambda base=None: self.base / "qmk"):
            c = fm.build_command(MODEL_CLASSIC, kloopy, fm.METHOD_CONTAINER)
        self.assertEqual(c[:3], ["podman", "run", "--rm"])
        self.assertIn(fm.CONTAINER_IMAGE, c)
        # security review #3/#7: read-only checkout, writable output folder only, image by
        # digest, and the model passed as an argument instead of inside the shell text
        self.assertIn(f"{fb.REPO_DIR}:/kloopy:ro", c)
        self.assertIn(f"{fb.REPO_DIR / 'kloopy' / 'firmware'}:/kloopy/kloopy/firmware", c)
        self.assertIn("@sha256:", fm.CONTAINER_IMAGE)
        script = c[c.index("-c") + 1]
        self.assertIn('build-firmware.sh "$@"', script)
        self.assertIn("fetch-qmk.sh", script)
        self.assertNotIn("classic", script)
        self.assertEqual(c[-2:], ["build", "classic"])
        with mock.patch.object(fm, "github_repo", lambda repo_dir=None: "someone/kloopy"):
            cloud = fm.build_command(MODEL_NANO2, stock, fm.METHOD_CLOUD)
        self.assertEqual(cloud[1:3], ["-m", "kloopy.cloud_build"])
        self.assertIn("someone/kloopy", cloud)
        self.assertEqual(fm.Recipe.from_json(json.loads(cloud[cloud.index("--recipe") + 1])).kind, fm.KIND_STOCK)
        # no build options for stock firmware
        self.assertIsNone(fm.prepare_build(MODEL_NANO2, stock))

    def test_cloud_prepare_writes_options(self):
        import io
        from contextlib import redirect_stdout
        from unittest import mock
        from kloopy import cloud_build
        from kloopy import firmware_builder as fb
        from kloopy import firmware_manager as fm

        (self.base / "firmware" / "thumb_kde").mkdir(parents=True)
        r = fm.Recipe("T", "thumb", options={**fb.default_options(), "layer_count": 4})
        out = io.StringIO()
        with mock.patch.object(fb, "REPO_DIR", self.base), redirect_stdout(out):
            cloud_build.main(["prepare", "--recipe", json.dumps(r.to_json())])
        self.assertEqual(out.getvalue().split(), ["thumb", "kloopy"])
        h = (self.base / "firmware" / "thumb_kde" / "build_opts.h").read_text(encoding="utf-8")
        self.assertIn("#define PK_OPT_LAYER_COUNT 4", h)
        self.assertIn(f"0x{r.recipe_id:08X}UL", h)

    def test_nano_click_gesture_option_is_nano_only(self):
        from kloopy import firmware_builder as fb
        from kloopy import firmware_manager as fm
        from kloopy.devices import MODEL_APLUS, MODEL_NANO2
        from kloopy.keycodes import format_keycode

        self.assertIn("nano_click_gesture", [o.key for o in fb.options_for(MODEL_NANO2)])
        self.assertNotIn("nano_click_gesture", [o.key for o in fb.options_for(MODEL_APLUS)])
        # dropped for other products, so their recipes and fingerprints don't change
        self.assertNotIn("nano_click_gesture", fb.normalize_options({"nano_click_gesture": True}, MODEL_APLUS))
        a = fm.Recipe("x", "aplus")
        self.assertEqual(a.recipe_id, fm.Recipe("x", "aplus", options={**a.options, "nano_click_gesture": True}).recipe_id)
        on = fm.Recipe("Gestures", "nano2", options={**fb.default_options(MODEL_NANO2), "nano_click_gesture": True})
        self.assertNotEqual(on.recipe_id, fm.Recipe("Gestures", "nano2").recipe_id)
        self.assertIn("#define PK_OPT_NANO_CLICK_GESTURE 1", fb.render_header(on.normalized().options))
        self.assertNotIn("NANO_CLICK", fb.render_header(fb.default_options(MODEL_APLUS)))
        self.assertIn("Click, Hold For Gestures", fm.describe_recipe(on).title())
        self.assertEqual(format_keycode(0x7E4E), "PKC_CLICK_GESTURE")

    def test_telemetry_reports_recipe_id(self):
        from kloopy.custom_channel import CustomChannelClient
        from kloopy.devices import MODEL_THUMB

        dev = MockPloopyDevice(model=MODEL_THUMB)
        dev.connect()
        self.assertIsNone(CustomChannelClient(dev.xfer).probe_telemetry().recipe_id)
        dev.recipe_id = 0x12345678
        tel = CustomChannelClient(dev.xfer).probe_telemetry()
        self.assertEqual(tel.recipe_id, 0x12345678)
        self.assertEqual(tel.device_type, 0x05)

    def test_dialog_stock_kind_and_recipes(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from unittest import mock
        from PyQt6.QtWidgets import QApplication
        from kloopy import build_dialog
        from kloopy import firmware_builder as fb
        from kloopy import firmware_manager as fm
        from kloopy.devices import MODEL_MOUSE

        app = QApplication.instance() or QApplication([])
        with mock.patch.object(fb, "build_tools_missing", lambda: None):
            dlg = build_dialog.BuildFlashDialog(MODEL_MOUSE, reboot_to_bootloader=lambda: False)
            self.assertIn("Experimental", " ".join(
                w.text() for w in dlg.findChildren(build_dialog.QLabel)))
            dlg.cmb_kind.setCurrentIndex(dlg.cmb_kind.findData(fm.KIND_STOCK))
            self.assertFalse(dlg._widgets["layer_count"].isEnabled())
            self.assertTrue(dlg.current_recipe().stock)
            self.assertEqual(dlg.current_recipe().options, {})
            dlg.cmb_kind.setCurrentIndex(dlg.cmb_kind.findData(fm.KIND_KLOOPY))
            self.assertTrue(dlg._widgets["layer_count"].isEnabled())
            dlg._widgets["layer_count"].setValue(3)
            with mock.patch.object(build_dialog.QInputDialog, "getText", lambda *a, **k: ("Lean", True)):
                dlg._save_recipe()
            self.assertEqual(dlg.cmb_recipe.currentText(), "Lean")
            dlg._widgets["layer_count"].setValue(8)
            dlg.cmb_recipe.setCurrentIndex(0)
            dlg.cmb_recipe.setCurrentIndex(dlg.cmb_recipe.findText("Lean"))
            self.assertEqual(dlg._widgets["layer_count"].value(), 3)
            self.assertIn("recipe “Lean”", dlg._describe_running_recipe(dlg.current_recipe().recipe_id))
            self.assertIn("not in this computer", dlg._describe_running_recipe(0xDEADBEEF))
            dlg.close()
            app.processEvents()


class DeviceSelectionMemoryTests(unittest.TestCase):
    """The last selected device survives a rescan and a restart."""

    def test_last_device_is_restored(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from unittest import mock
        from PyQt6.QtWidgets import QApplication
        from kloopy import main_window
        from kloopy.hid_device import DiscoveredDevice
        from kloopy.main_window import MainWindow
        from kloopy.profiles import ProfileStore

        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            store = ProfileStore(Path(tmp))
            win = MainWindow(store=store)  # no trackball: offline previews only
            idx = win.device_combo.findText("Ploopy Nano 2 (Offline Preview)")
            self.assertGreater(idx, 0)
            win.device_combo.setCurrentIndex(idx)
            self.assertEqual(win.model.model_id, "nano2")
            win.refresh_device_list(connect_initial=True)  # Rescan / Read
            self.assertEqual(win.device_combo.currentText(), "Ploopy Nano 2 (Offline Preview)")
            self.assertEqual(win.model.model_id, "nano2")
            win.close()
            win2 = MainWindow(store=store)  # restart
            self.assertEqual(win2.model.model_id, "nano2")
            win2.close()

            # a connected trackball: remembered by path, then by product when the path changed
            adept = DiscoveredDevice(path="/dev/a1", model=main_window.MODELS_BY_ID["adept"],
                                     hid_name="Adept", vid=0x5043, pid=0x5C47)
            nano = DiscoveredDevice(path="/dev/n1", model=main_window.MODELS_BY_ID["nano2"],
                                    hid_name="Nano 2", vid=0x5043, pid=0x4CE5)
            store.update_ui_state(last_device={"kind": "hid", "model_id": "nano2", "path": "/dev/old"})
            with mock.patch.object(main_window, "list_connected_ploopy_devices", lambda: [adept, nano]), \
                 mock.patch.object(main_window, "PloopyDevice",
                                   lambda device_path=None, model=None: MockPloopyDevice(model=model or MODEL_APLUS)):
                win3 = MainWindow(store=store)
                self.assertEqual(win3.device_combo.currentData(), ("hid", "nano2", "/dev/n1"))
                win3.close()
            # remembered trackball unplugged: first entry, not its offline preview
            store.update_ui_state(last_device={"kind": "hid", "model_id": "thumb", "path": "/dev/t"})
            with mock.patch.object(main_window, "list_connected_ploopy_devices", lambda: [adept]), \
                 mock.patch.object(main_window, "PloopyDevice",
                                   lambda device_path=None, model=None: MockPloopyDevice(model=model or MODEL_APLUS)):
                win4 = MainWindow(store=store)
                self.assertEqual(win4.device_combo.currentData(), ("hid", "adept", "/dev/a1"))
                win4.close()
            app.processEvents()


class TapHoldAndDeviceTests(unittest.TestCase):
    """Tap/hold slots (protocol, profiles, editor, picture) and the memory monitor."""

    def test_slot_protocol_and_profile_round_trip(self):
        from kloopy.custom_channel import CustomChannelClient, CustomFwConfig, TapHoldSlot
        from kloopy.devices import MODEL_ADEPT

        dev = MockPloopyDevice(model=MODEL_ADEPT)
        dev.connect()
        c = CustomChannelClient(dev.xfer)
        c.probe_telemetry()
        self.assertTrue(c.has_taphold and c.has_sysinfo)
        cfg = c.read_all()
        self.assertTrue(all(s.empty for s in cfg.taphold))
        cfg.taphold[5] = TapHoldSlot(tap=0x00D3, hold=0x7E44, double_tap=0x0106, term_ms=250, movement=True)
        c.write_all(cfg, save=True)
        back = c.read_all().taphold[5]
        self.assertEqual(back, cfg.taphold[5])
        # profiles carry the slots; old profiles without them load with empty slots
        again = CustomFwConfig.from_dict(cfg.to_dict())
        self.assertEqual(again.taphold[5].hold, 0x7E44)
        old = cfg.to_dict()
        del old["taphold"]
        self.assertEqual(len(CustomFwConfig.from_dict(old).taphold), 8)
        info = c.read_sysinfo()
        self.assertGreater(info.ram_total, info.ram_free)
        self.assertLessEqual(info.settings_used, info.settings_size)

    def test_summaries_and_labels(self):
        from kloopy.custom_channel import TapHoldSlot
        from kloopy.custom_tabs import taphold_button_label, taphold_summary

        s = TapHoldSlot(tap=0x00D3, hold=0x7E44, double_tap=0x0106, movement=True)
        text = taphold_summary(s)
        self.assertIn("Middle", text)
        self.assertIn("hold (at once)", text)
        self.assertIn("2×", text)
        label = taphold_button_label(2, s)
        self.assertTrue(label.startswith("⏱3"))
        self.assertLessEqual(len(label.splitlines()), 3)
        self.assertEqual(taphold_summary(TapHoldSlot()), "")

    def test_editor_canvas_and_monitor(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication
        from kloopy.custom_tabs import TAPHOLD_PRESETS
        from kloopy.devices import MODEL_APLUS
        from kloopy.main_window import MainWindow
        from kloopy.profiles import ProfileStore

        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            dev = MockPloopyDevice(model=MODEL_APLUS, simulate_custom_firmware=True)
            win = MainWindow(device=dev, store=ProfileStore(Path(tmp)))
            panel = win.custom_fw_panel
            self.assertTrue(panel.subtabs.isTabVisible(5) and panel.subtabs.isTabVisible(6))
            # slot 1 from a preset, then assign slot 1 to button 2 on layer 0
            panel.th_list.setCurrentRow(0)
            gi = [n for n, _p in TAPHOLD_PRESETS].index("Click, hold and flick for gestures")
            panel.th_preset.activated.emit(gi + 1)
            self.assertEqual(panel.cfg.taphold[0].hold, TAPHOLD_PRESETS[gi][1].hold)
            mi = [n for n, _p in TAPHOLD_PRESETS].index("Middle click, hold for Ctrl")
            self.assertEqual((TAPHOLD_PRESETS[mi][1].tap, TAPHOLD_PRESETS[mi][1].hold), (0x00D3, 0x00E0))
            self.assertIn("Slot 1:", panel.th_list.item(0).text())
            # the picture shows the slot's summary, the Assign list its name
            self.assertIn(0x7E4F, win.canvas._label_overrides)
            self.assertTrue(win.canvas._label_overrides[0x7E4F].startswith("⏱1"))
            labels = [a.label for a in win.picker._catalog if a.code == 0x7E4F]
            self.assertTrue(labels and "Left Click" in labels[0], labels)
            # picking an action through the dialog hook
            panel.pick_keycode = lambda title: 0x00D2
            panel._th_pick("double_tap")
            self.assertEqual(panel.cfg.taphold[0].double_tap, 0x00D2)
            panel.pick_keycode = lambda title: 0x7E50  # another slot: refused
            from unittest import mock
            with mock.patch("kloopy.custom_tabs.QMessageBox.information"):
                panel._th_pick("tap")
            self.assertEqual(panel.cfg.taphold[0].tap, 0x00D1)
            self.assertTrue(panel.push_to_device_and_save())
            self.assertEqual(panel.client.read_taphold(0).double_tap, 0x00D2)
            # assigning a slot opens its editor; clicking a slot button does too
            win.right_tabs.setCurrentIndex(0)
            win.selected_col = 1
            win._apply_keycode_to_selected(0x7E51)  # slot 3
            self.assertEqual(win.right_tabs.currentIndex(), win._custom_fw_tab_index)
            self.assertEqual(panel.subtabs.currentIndex(), panel.TAPHOLD_TAB)
            self.assertEqual(panel.th_list.currentRow(), 2)
            panel.assignTabRequested.emit()
            self.assertEqual(win.right_tabs.currentIndex(), 0)
            win._on_button_selected(0)  # an ordinary button: stays on Assign
            self.assertEqual(win.right_tabs.currentIndex(), 0)
            win._on_button_selected(1)
            self.assertEqual(panel.th_list.currentRow(), 2)
            self.assertEqual(win.right_tabs.currentIndex(), win._custom_fw_tab_index)
            # memory monitor
            panel.refresh_sysinfo()
            self.assertIn("bytes", panel.sys_bars["ram"].format())
            self.assertIn("267 of 288", panel.sys_bars["settings"].format())
            win.close()
            app.processEvents()


class ProfileNameTests(unittest.TestCase):
    """Saved profiles start with the device and the ISO date/time (no seconds)."""

    def test_prefix(self):
        import datetime
        from kloopy.profiles import prefixed_profile_name, profile_name_prefix

        t = datetime.datetime(2026, 12, 18, 21, 40)
        self.assertEqual(profile_name_prefix("Ploopy Nano 2", t), "Nano 2 2026-12-18T21:40")
        self.assertEqual(prefixed_profile_name("Ploopy A+", "  KDE-Daily ", t), "A+ 2026-12-18T21:40 KDE-Daily")
        self.assertEqual(prefixed_profile_name("Ploopy Adept", "", t), "Adept 2026-12-18T21:40")

    def test_save_dialog_uses_prefix(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from unittest import mock
        from PyQt6.QtWidgets import QApplication
        from kloopy import main_window
        from kloopy.main_window import MainWindow
        from kloopy.profiles import ProfileStore

        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            store = ProfileStore(Path(tmp))
            win = MainWindow(device=MockPloopyDevice(model=MODEL_APLUS), store=store)
            with mock.patch.object(main_window.QInputDialog, "getText", lambda *a, **k: ("Work", True)):
                win._save_profile()
            with mock.patch.object(main_window.QInputDialog, "getText", lambda *a, **k: ("", True)):
                win._save_profile()
            names = sorted(p.name for p in store.list_profiles())
            self.assertEqual(len(names), 2, names)
            self.assertTrue(all(n.startswith("A+_") for n in names), names)
            self.assertTrue(any(n.endswith("_Work.json") for n in names), names)
            win.close()
            app.processEvents()


class FlashCloseProtectionTests(unittest.TestCase):
    """Closing Build & Flash (or Kloopy) during a flash asks first."""

    def test_close_asks_while_busy(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from unittest import mock
        from PyQt6.QtWidgets import QApplication, QMessageBox
        from kloopy import build_dialog, main_window
        from kloopy.main_window import MainWindow
        from kloopy.profiles import ProfileStore

        app = QApplication.instance() or QApplication([])
        No, Yes = QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes
        dlg = build_dialog.BuildFlashDialog(MODEL_APLUS, reboot_to_bootloader=lambda: False)
        dlg.show()
        # idle: closes without a question
        with mock.patch.object(build_dialog.QMessageBox, "question") as q:
            self.assertTrue(dlg.confirm_stop())
            q.assert_not_called()
        dlg._stage = "wait_device"
        asked = []

        def answer(value):
            def f(*a, **k):
                asked.append(a[2])
                return value
            return f

        with mock.patch.object(build_dialog.QMessageBox, "question", answer(No)):
            dlg.close()
            self.assertTrue(dlg.isVisible())
            dlg.reject()  # Esc
            self.assertTrue(dlg.isVisible())
        self.assertIn("has been written", asked[0])
        self.assertEqual(dlg._stage, "wait_device")
        with mock.patch.object(build_dialog.QMessageBox, "question", answer(Yes)):
            dlg.close()
        self.assertFalse(dlg.isVisible())
        self.assertFalse(dlg.is_busy())

        # quitting Kloopy while a flash runs asks too
        with tempfile.TemporaryDirectory() as tmp:
            win = MainWindow(device=MockPloopyDevice(model=MODEL_APLUS), store=ProfileStore(Path(tmp)))
            win._close_to_tray = False
            win.show()
            d2 = build_dialog.BuildFlashDialog(MODEL_APLUS, reboot_to_bootloader=lambda: False, parent=win)
            win._build_flash_dialog = d2
            d2.show()
            d2._stage = "build"
            with mock.patch.object(build_dialog.QMessageBox, "question", answer(No)):
                win.close()
            self.assertTrue(win.isVisible())
            self.assertIn("still being built", asked[-1])
            with mock.patch.object(build_dialog.QMessageBox, "question", answer(Yes)):
                win.close()
            self.assertFalse(win.isVisible())
        app.processEvents()


class MacroPresetTests(unittest.TestCase):
    """Macro presets per system and the macro storage line on the Device page."""

    def test_presets_encode_and_fit(self):
        from kloopy import macro_presets as mp
        from kloopy.macros import encode_buffer, encode_macro

        for preset in mp.all_presets():
            steps = preset.steps()
            self.assertTrue(steps, preset.name)
            encode_macro(steps)  # every step is valid on the trackball
        # each system's set fits the A+'s macro memory together with the tests
        for name, presets in mp.SYSTEM_PRESETS.items():
            data = encode_buffer([p.steps() for p in mp.TEST_PRESETS + presets], 1 << 30)
            self.assertLess(len(data), 900, name)
        ctrl_a = mp.SYSTEM_PRESETS["KDE / Linux"][0].steps()
        self.assertEqual([(s.kind, s.value) for s in ctrl_a[:3]], [("down", 0xE0), ("tap", 0x04), ("up", 0xE0)])
        cmd_a = mp.SYSTEM_PRESETS["macOS"][0].steps()
        self.assertEqual(cmd_a[0].value, 0xE3)  # Cmd = GUI

    def test_editor_menu_fill_and_device_page(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from unittest import mock
        from PyQt6.QtWidgets import QApplication
        from kloopy import macro_editor, macro_presets as mp
        from kloopy.main_window import MainWindow
        from kloopy.profiles import ProfileStore

        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            dev = MockPloopyDevice(model=MODEL_APLUS, simulate_custom_firmware=True)
            win = MainWindow(device=dev, store=ProfileStore(Path(tmp)))
            ed = win.macro_editor
            menu_titles = [a.text() for a in ed.btn_presets.menu().actions()]
            self.assertEqual(menu_titles[0], "Test macros")
            self.assertTrue(any("(this computer)" in t for t in menu_titles), menu_titles)
            ed.slot_list.setCurrentRow(0)
            self.assertTrue(ed.load_preset(mp.TEST_PRESETS[0]))
            self.assertEqual(ed.slots()[0].name, "Test: type hello")
            # a filled slot is only replaced after asking
            with mock.patch.object(macro_editor.QMessageBox, "question",
                                   return_value=macro_editor.QMessageBox.StandardButton.No):
                self.assertFalse(ed.load_preset(mp.TEST_PRESETS[1]))
            placed = ed.fill_empty_slots(mp.SYSTEM_PRESETS["Windows"])
            self.assertEqual(placed, len(mp.SYSTEM_PRESETS["Windows"]))
            self.assertEqual(ed.slots()[1].name, "Select all + copy")
            self.assertTrue(ed.save_to_device())
            used, size, in_use, count = ed.stored_usage()
            self.assertEqual(in_use, 1 + placed)
            fmt = win.custom_fw_panel.sys_bars["macros"].format()
            self.assertIn(f"{used:,} of {size:,} bytes", fmt)
            self.assertIn(f"{in_use} of {count} macros in use", fmt)
            win.close()
            app.processEvents()


class MacShortcutTests(unittest.TestCase):
    """On macOS the Assign pane offers Cmd shortcuts, and buttons name them."""

    def test_catalog_uses_cmd_on_macos(self):
        from kloopy.picker import build_catalog, search_catalog

        mac = build_catalog(MODEL_APLUS, False, [], mac=True)
        pc = build_catalog(MODEL_APLUS, False, [], mac=False)
        by_label = {a.label: a.code for a in mac}
        self.assertEqual(by_label["Copy (Cmd+C)"], 0x0806)
        self.assertEqual(by_label["Redo (Cmd+Shift+Z)"], 0x0A1D)
        self.assertEqual(by_label["Next Tab (Ctrl+Tab)"], 0x012B)       # same on macOS
        self.assertEqual(by_label["Word Left (Option+Left)"], 0x0450)
        self.assertEqual(by_label["Back (Cmd+[)"], 0x082F)
        self.assertNotIn("Redo (Ctrl+Y)", by_label)
        self.assertFalse(any("Ctrl+C" in a.label for a in mac))
        self.assertEqual(search_catalog(mac, "copy")[0].code, 0x0806)
        self.assertIn("Copy (Ctrl+C)", [a.label for a in pc])

    def test_button_labels_on_macos(self):
        from unittest import mock

        from kloopy import keycodes

        with mock.patch.object(keycodes, "_IS_MACOS", True):
            self.assertEqual(keycodes.describe_keycode(0x0806), "Copy (Cmd+C)")
            self.assertEqual(keycodes.describe_keycode(0x0817), "New Tab (Cmd+T)")  # not KDE's Tile Editor
            self.assertEqual(keycodes.describe_keycode(0x0106), "Ctrl+C")
        with mock.patch.object(keycodes, "_IS_MACOS", False), mock.patch.object(keycodes, "_IS_WINDOWS", False):
            self.assertEqual(keycodes.describe_keycode(0x0106), "Copy (Ctrl+C)")
            self.assertEqual(keycodes.describe_keycode(0x0817), "Tile Editor (Meta+T)")


class BootGuardTests(unittest.TestCase):
    """The bootloader jump needs a 2 s hold on the trackball (pk_bootguard.h)."""

    def test_boot_mode_from_val_info(self):
        from kloopy.custom_channel import (BOOT_CONFIRMED, BOOT_DISABLED, BOOT_HOLDING,
                                           CustomChannelClient)

        dev = MockPloopyDevice(model=MODEL_APLUS)
        client = CustomChannelClient(dev.xfer)
        tel = client.probe_telemetry()
        self.assertEqual(tel.boot_mode, "confirm")
        # the mock "holds a button" on the next poll, and the hold completes on the one after
        dev.xfer(0x09, 0x50, 0xFD)  # SAVE_OP_BOOTLOADER arms the window
        self.assertEqual(client.probe_telemetry().boot_state, 1)
        self.assertEqual(client.probe_telemetry().boot_state, BOOT_HOLDING)
        self.assertEqual(client.probe_telemetry().boot_state, BOOT_CONFIRMED)
        # built without the jump: refused
        off = MockPloopyDevice(model=MODEL_ADEPT)
        off.boot_jump = False
        c2 = CustomChannelClient(off.xfer)
        self.assertEqual(c2.probe_telemetry().boot_mode, "off")
        off.xfer(0x09, 0x50, 0xFD)
        self.assertEqual(c2.probe_telemetry().boot_state, BOOT_DISABLED)

    def test_old_firmware_jumps_at_once(self):
        from kloopy.custom_channel import LiveTelemetry

        tel = LiveTelemetry(2, 0xFF, 0, False, False, False, False, 0, 800)
        self.assertIsNone(tel.caps2)
        self.assertEqual(tel.boot_mode, "jump")

    def test_flash_dialog_asks_for_the_hold_and_offers_another_try(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from unittest import mock

        from PyQt6.QtWidgets import QApplication

        from kloopy import build_dialog
        from kloopy import firmware_builder as fb
        from kloopy.custom_channel import BOOT_ARMED, BOOT_HOLDING, BOOT_TIMED_OUT

        app = QApplication.instance() or QApplication([])
        states = iter([BOOT_ARMED, BOOT_HOLDING, BOOT_ARMED, BOOT_TIMED_OUT])
        asked = []
        with mock.patch.object(fb, "find_rp2_mount", lambda: None), \
                mock.patch.object(build_dialog, "list_connected_ploopy_devices",
                                  lambda: [mock.Mock(model=MODEL_APLUS)]):
            dlg = build_dialog.BuildFlashDialog(
                MODEL_APLUS, reboot_to_bootloader=lambda: asked.append(1) or "confirm",
                boot_state=lambda: next(states, BOOT_TIMED_OUT))
            dlg._stage = "wait_rp2"
            dlg._deadline = 1e12
            dlg._request_boot()
            self.assertIn("hold any of its buttons for 2 seconds", dlg.log.toPlainText())
            for _ in range(4):
                dlg._poll()
            text = dlg.log.toPlainText()
            self.assertIn("keep holding", text)
            self.assertIn("No 2-second hold", text)
            self.assertFalse(dlg.btn_ask_again.isHidden())
            dlg._ask_boot_again()
            self.assertEqual(len(asked), 2)
            self.assertTrue(dlg.btn_ask_again.isHidden())
            dlg._timer.stop()
            dlg._stage = "idle"
            dlg.close()

    def test_switched_off_build_gives_manual_steps(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication

        from kloopy import build_dialog

        app = QApplication.instance() or QApplication([])
        dlg = build_dialog.BuildFlashDialog(MODEL_ADEPT, reboot_to_bootloader=lambda: "off")
        dlg._request_boot()
        self.assertIn("built without the bootloader jump", dlg.log.toPlainText())
        self.assertIn(build_dialog.MANUAL_BOOT_STEPS["adept"], dlg.log.toPlainText())
        dlg.close()

    def test_build_option_and_stable_fingerprints(self):
        from kloopy import firmware_builder as fb
        from kloopy import firmware_manager as fm

        opt = next(o for o in fb.BUILD_OPTIONS if o.key == "bootloader_jump")
        self.assertIs(opt.default, True)
        self.assertIn("#define PK_OPT_BOOTLOADER_JUMP 0", fb.render_header({"bootloader_jump": False}))
        base = fm.Recipe("r", "aplus", "kloopy", {})
        on = fm.Recipe("r", "aplus", "kloopy", {"bootloader_jump": True})
        off = fm.Recipe("r", "aplus", "kloopy", {"bootloader_jump": False})
        self.assertEqual(base.recipe_id, on.recipe_id)  # existing recipes keep their fingerprint
        self.assertNotEqual(base.recipe_id, off.recipe_id)

    def test_gesture_events_option_keeps_fingerprints(self):
        from kloopy import firmware_builder as fb
        from kloopy import firmware_manager as fm

        opt = fb.OPTIONS_BY_KEY["gesture_events"]
        self.assertIs(opt.default, True)
        self.assertEqual(opt.macro, "PK_OPT_GESTURE_EVENTS")
        self.assertIn("#define PK_OPT_GESTURE_EVENTS 0", fb.render_header({"gesture_events": False}))
        base = fm.Recipe("r", "nano2", "kloopy", {})
        on = fm.Recipe("r", "nano2", "kloopy", {"gesture_events": True})
        off = fm.Recipe("r", "nano2", "kloopy", {"gesture_events": False})
        self.assertEqual(base.recipe_id, on.recipe_id)
        self.assertNotEqual(base.recipe_id, off.recipe_id)

    def test_bootloader_key_not_offered(self):
        from kloopy.picker import build_catalog

        self.assertNotIn(0x7C00, [a.code for a in build_catalog(MODEL_APLUS, True, [])])


class FirmwareFileChecksTests(unittest.TestCase):
    """Security review finding 4: built and downloaded firmware is checked before flashing;
    repo and branch names are validated before gh sees them."""

    def test_repo_and_ref_validation(self):
        from kloopy import cloud_build as cb

        for good in ("tripbe/kloopy", "a-b/c.d_e"):
            self.assertTrue(cb.valid_repo(good), good)
        for bad in ("", "tripbe", "a/..", "a/.", "-R/x", "a/b/c", "a/b --help", "a b/c"):
            self.assertFalse(cb.valid_repo(bad), bad)
        self.assertTrue(cb.valid_ref("") and cb.valid_ref("main") and cb.valid_ref("feature/x"))
        for bad in ("-x", "--exec=1", "a..b", "/x", "a b"):
            self.assertFalse(cb.valid_ref(bad), bad)
        with self.assertRaises(SystemExit):
            cb.build("--repo=evil", "{}", Path("x.uf2"), "")
        with self.assertRaises(SystemExit):
            cb.build("a/b", "{}", Path("x.uf2"), "-o")

    def test_github_repo_override_must_be_valid(self):
        from unittest import mock

        from kloopy import firmware_manager as fm
        from kloopy import resources

        stub = next(p for p in _module_patches if getattr(p, "attribute", "") == "github_repo")
        stub.stop()  # setUpModule replaced github_repo; test the real one
        try:
            with mock.patch.object(resources, "github_repo_override", lambda: "--evil"):
                self.assertIsNone(fm.github_repo())
            with mock.patch.object(resources, "github_repo_override", lambda: "tripbe/kloopy"):
                self.assertEqual(fm.github_repo(), "tripbe/kloopy")
        finally:
            stub.start()

    def test_cloud_download_must_be_uf2(self):
        from unittest import mock

        from kloopy import cloud_build as cb

        def fake_gh(*args):
            if args[:2] == ("run", "list"):
                return json.dumps([{"databaseId": 7, "displayTitle": "req " + fake_gh.request}])
            if args[:2] == ("run", "download"):
                d = Path(args[args.index("-D") + 1])
                (d / "fw.uf2").write_bytes(b"not firmware")
            return ""

        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(cb, "_gh", fake_gh), \
                mock.patch.object(cb.time, "sleep", lambda s: None), \
                mock.patch.object(cb.uuid, "uuid4", lambda: mock.Mock(hex="abcdef1234567890")), \
                mock.patch.object(cb.subprocess, "run", lambda *a, **k: mock.Mock(returncode=0)):
            fake_gh.request = "abcdef123456"
            out = Path(tmp) / "out.uf2"
            with self.assertRaises(SystemExit) as cm:
                cb.build("a/b", json.dumps({"schema": "kloopy-recipe-v1", "name": "r", "model_id": "aplus",
                                            "kind": "kloopy", "options": {}}), out, "main")
            self.assertIn("not usable firmware", str(cm.exception))
            self.assertFalse(out.exists())


class CloudQueueTests(unittest.TestCase):
    """A build that waits for a runner shows GitHub's generic title until it starts."""

    def test_queued_run_is_waited_for(self):
        from datetime import datetime, timezone
        from unittest import mock

        from kloopy import cloud_build as cb

        now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        calls = {"n": 0}

        def fake_gh(*args):
            if args[:2] == ("run", "list"):
                calls["n"] += 1
                queued = calls["n"] < 60  # three minutes in the queue, longer than FIND_S
                title = "Build firmware recipe" if queued else "Kloopy recipe abcdef123456"
                return json.dumps([
                    {"databaseId": 1, "displayTitle": "Kloopy recipe 000000000000", "event": "workflow_dispatch",
                     "headBranch": "main", "createdAt": now, "status": "in_progress"},
                    {"databaseId": 9, "displayTitle": title, "event": "workflow_dispatch",
                     "headBranch": "main", "createdAt": now, "status": "queued" if queued else "in_progress"},
                ])
            if args[:2] == ("run", "download"):
                raise SystemExit("stop after finding the run")
            return ""

        out = []
        with mock.patch.object(cb, "_gh", fake_gh), \
                mock.patch.object(cb.time, "sleep", lambda s: None), \
                mock.patch.object(cb.uuid, "uuid4", lambda: mock.Mock(hex="abcdef1234567890")), \
                mock.patch.object(cb.subprocess, "run", lambda *a, **k: mock.Mock(returncode=0)), \
                mock.patch("builtins.print", lambda *a, **k: out.append(" ".join(map(str, a)))):
            with self.assertRaises(SystemExit) as cm:
                cb.build("a/b", json.dumps({"schema": "kloopy-recipe-v1", "name": "r", "model_id": "aplus",
                                            "kind": "kloopy", "options": {}}), Path("x.uf2"), "main")
        self.assertIn("stop after finding the run", str(cm.exception))
        self.assertTrue(any("Waiting for a GitHub runner" in line for line in out))
        self.assertTrue(any("actions/runs/9" in line for line in out))

    def test_branch_check_without_gh_installed(self):
        from unittest import mock

        from kloopy import cloud_build as cb

        def no_gh(*a, **k):
            raise FileNotFoundError(2, "No such file or directory", "gh")

        with mock.patch.object(cb.subprocess, "run", no_gh):
            with self.assertRaises(SystemExit) as cm:
                cb._remote_branch_sha("a/b", "main")
        self.assertIn("gh api failed", str(cm.exception))

    def test_no_run_gives_up_after_find_timeout(self):
        from unittest import mock

        from kloopy import cloud_build as cb

        calls = {"n": 0}

        def fake_gh(*args):
            if args[:2] == ("run", "list"):
                calls["n"] += 1
                return "[]"
            return ""

        with mock.patch.object(cb, "_gh", fake_gh), mock.patch.object(cb.time, "sleep", lambda s: None):
            with self.assertRaises(SystemExit) as cm:
                cb.build("a/b", json.dumps({"schema": "kloopy-recipe-v1", "name": "r", "model_id": "aplus",
                                            "kind": "kloopy", "options": {}}), Path("x.uf2"), "main")
        self.assertIn("did not start", str(cm.exception))
        self.assertEqual(calls["n"], cb.FIND_S // 3)

    def test_runs_of_other_branches_or_older_are_not_ours(self):
        from datetime import datetime, timedelta, timezone

        from kloopy import cloud_build as cb

        since = datetime.now(timezone.utc)
        old = (since - timedelta(minutes=5)).isoformat()
        new = (since + timedelta(seconds=5)).isoformat()
        base = {"databaseId": 3, "displayTitle": "Build firmware recipe", "event": "workflow_dispatch",
                "headBranch": "main", "createdAt": new, "status": "queued"}
        self.assertEqual(cb.find_run([base], "abcdef123456", "main", since), ("", True))
        self.assertEqual(cb.find_run([dict(base, headBranch="dev")], "abcdef123456", "main", since), ("", False))
        self.assertEqual(cb.find_run([dict(base, createdAt=old)], "abcdef123456", "main", since), ("", False))
        self.assertEqual(cb.find_run([dict(base, event="push")], "abcdef123456", "main", since), ("", False))


class CanvasClickAndNamesTests(unittest.TestCase):
    """UI step A: click the ball for the layer's LED colour, macro names on the buttons,
    tooltips on the picture."""

    def _window(self, model, custom=True):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication
        from kloopy.hid_device import MockPloopyDevice
        from kloopy.main_window import MainWindow
        from kloopy.profiles import ProfileStore
        self.app = QApplication.instance() or QApplication([])
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        dev = MockPloopyDevice(model=model, simulate_custom_firmware=custom)
        win = MainWindow(device=dev, store=ProfileStore(Path(self._tmp.name)))
        self.addCleanup(win.close)
        return win

    def _fake_dialog(self, pick, accept):
        from PyQt6.QtGui import QColor
        from PyQt6.QtWidgets import QColorDialog

        class FakeSignal:
            def __init__(self):
                self.fns = []

            def connect(self, fn):
                self.fns.append(fn)

        class FakeDialog:
            DialogCode = QColorDialog.DialogCode
            opened = []

            def __init__(self, color, parent=None):
                self.currentColorChanged = FakeSignal()
                self.start = QColor(color)
                FakeDialog.opened.append(self)

            def setWindowTitle(self, t):
                self.title = t

            def exec(self):
                for fn in self.currentColorChanged.fns:
                    fn(QColor(pick))
                return QColorDialog.DialogCode.Accepted if accept else QColorDialog.DialogCode.Rejected

            def selectedColor(self):
                return QColor(pick) if accept else QColor()

        return FakeDialog

    def test_ball_click_saves_layer_colour(self):
        from unittest import mock
        from kloopy import custom_tabs
        from kloopy.custom_channel import hex_to_qmk_hs
        from kloopy.devices import MODEL_APLUS
        win = self._window(MODEL_APLUS)
        win.current_layer = 2
        win._refresh_canvas_and_summary()
        self.assertTrue(win.canvas._ball_clickable)
        self.assertIn("layer 2", win.canvas._ball_hint)
        fake = self._fake_dialog("#00ff00", accept=True)
        client = win.custom_fw_panel.client
        with mock.patch.object(custom_tabs, "QColorDialog", fake), \
             mock.patch.object(client, "commit_eeprom") as commit:
            win.canvas.ballClicked.emit()
        self.assertEqual(len(fake.opened), 1)
        self.assertIn("Layer 2", fake.opened[0].title)
        self.assertEqual(tuple(win.custom_fw_panel.cfg.leds.layer_hs[2]), tuple(hex_to_qmk_hs("#00ff00")))
        commit.assert_called_once()
        self.assertEqual(client.read_leds().layer_hs[2], win.custom_fw_panel.cfg.leds.layer_hs[2])

    def test_ball_click_cancel_restores_colour(self):
        from unittest import mock
        from kloopy import custom_tabs
        from kloopy.devices import MODEL_APLUS
        win = self._window(MODEL_APLUS)
        old = tuple(win.custom_fw_panel.cfg.leds.layer_hs[0])
        fake = self._fake_dialog("#ff0000", accept=False)
        client = win.custom_fw_panel.client
        with mock.patch.object(custom_tabs, "QColorDialog", fake), \
             mock.patch.object(client, "commit_eeprom") as commit:
            win.canvas.ballClicked.emit()
        self.assertEqual(tuple(win.custom_fw_panel.cfg.leds.layer_hs[0]), old)
        self.assertEqual(tuple(client.read_leds().layer_hs[0]), old)  # preview undone on the trackball
        commit.assert_not_called()

    def test_ball_on_nano_opens_nothing(self):
        from unittest import mock
        from kloopy import custom_tabs
        from kloopy.devices import MODELS_BY_ID
        win = self._window(MODELS_BY_ID["nano2"])
        self.assertFalse(win.canvas._ball_clickable)
        self.assertIn("no LEDs", win.canvas._ball_hint)
        fake = self._fake_dialog("#00ff00", accept=True)
        with mock.patch.object(custom_tabs, "QColorDialog", fake):
            win.canvas.ballClicked.emit()
        self.assertEqual(fake.opened, [])

    def test_canvas_reports_ball_clicks(self):
        from PyQt6.QtCore import QPoint, Qt
        from PyQt6.QtTest import QTest
        from kloopy.devices import MODEL_APLUS
        win = self._window(MODEL_APLUS)
        c = win.canvas
        c.resize(420, 460)
        c.grab()  # paints, which records where the ball is
        got = []
        c.ballClicked.disconnect()  # only the signal is tested here, not the colour window
        c.ballClicked.connect(lambda: got.append(1))
        centre, _r = c._ball_geom
        QTest.mouseClick(c, Qt.MouseButton.LeftButton, pos=QPoint(int(centre.x()), int(centre.y())))
        self.assertEqual(got, [1])

    def test_macro_names_on_buttons_summary_and_tooltip(self):
        from kloopy.devices import MODEL_APLUS
        from kloopy.keycodes import QK_MACRO
        from kloopy.macros import MacroSlot, MacroStep, macro_title
        win = self._window(MODEL_APLUS)
        slots = [MacroSlot(name="Git status", steps=[MacroStep("text", "git status\n")]),
                 MacroSlot(name="", steps=[MacroStep("text", "hello")])]
        win.macro_editor.set_slots(win.device, slots, 1024)
        win.keymap[win.current_layer][1] = QK_MACRO + 0
        win.keymap[win.current_layer][2] = QK_MACRO + 1
        win.selected_col = 1
        win._on_macros_saved()
        overrides = win.canvas._label_overrides
        self.assertEqual(overrides[QK_MACRO], "M0\nGit status")
        self.assertIn("hello", overrides[QK_MACRO + 1])  # unnamed: start of the text
        self.assertIn("Git status", win.selection_summary.text())
        tip = win._button_tooltip(2)
        self.assertIn("hello", tip)
        self.assertEqual(macro_title(5, MacroSlot()), "Macro 5")
        actions = [a.label for a in win.picker._catalog if a.code == QK_MACRO]
        self.assertTrue(any("Git status" in a for a in actions), actions)

    def test_tooltip_names_wheel_turn(self):
        from kloopy.devices import MODEL_APLUS
        win = self._window(MODEL_APLUS)
        self.assertIn("Turn:", win._button_tooltip(6))
        self.assertNotIn("Turn:", win._button_tooltip(0))



class KeyboardPageTests(unittest.TestCase):
    """UI step B: the drawn US keyboard in the Assign pane."""

    def setUp(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication
        self.app = QApplication.instance() or QApplication([])

    def _click(self, view, code):
        from PyQt6.QtCore import QPoint, Qt
        from PyQt6.QtTest import QTest
        key = next(k for k in view.keys() if k.code == code)
        c = view._rect(key).center()
        QTest.mouseClick(view, Qt.MouseButton.LeftButton, pos=QPoint(int(c.x()), int(c.y())))

    def _page(self, mac=False):
        from kloopy.keyboard_view import KeyboardPage
        page = KeyboardPage(mac=mac)
        page.resize(700, 320)
        page.show()
        self.app.processEvents()
        self.addCleanup(page.close)
        got = []
        page.keycodeChosen.connect(got.append)
        return page, got

    def test_layout_covers_the_us_keyboard(self):
        from kloopy.keyboard_view import _layout
        main, pad = _layout(False)
        codes = {k.code for k in main}
        for code in list(range(0x04, 0x53)) + [0x65] + list(range(0xE0, 0xE8)):
            if code in (0x32,):  # non-US # key, not on ANSI
                continue
            self.assertIn(code, codes, hex(code))
        self.assertEqual({k.code for k in pad}, set(range(0x53, 0x64)))
        self.assertEqual(len(codes), len(main))  # no key twice

    def test_click_assigns_key_and_modifiers(self):
        from kloopy.keycodes import QK_LCTL, QK_LSFT
        page, got = self._page()
        self._click(page.view, 0x06)  # C
        self.assertEqual(got, [0x06])
        page.mod_buttons[QK_LCTL].setChecked(True)
        page.mod_buttons[QK_LSFT].setChecked(True)
        self._click(page.view, 0x06)
        self.assertEqual(got[-1], QK_LCTL | QK_LSFT | 0x06)
        self.assertFalse(page.mod_buttons[QK_LCTL].isChecked())  # one combination per click

    def test_numpad_switch(self):
        page, got = self._page()
        self.assertFalse(any(k.code == 0x62 for k in page.view.keys()))
        page.chk_numpad.setChecked(True)
        page.resize(900, 360)
        self.app.processEvents()
        self._click(page.view, 0x62)  # KP 0
        self.assertEqual(got, [0x62])

    def test_mac_labels(self):
        from kloopy.keycodes import QK_LGUI
        page, _ = self._page(mac=True)
        self.assertEqual(page.mod_buttons[QK_LGUI].text(), "Cmd")
        self.assertIn("Cmd", [k.label for k in page.view.keys()])

    def test_gui_key_label_per_system(self):
        from kloopy.keyboard_view import KeyboardPage, gui_key_name
        from kloopy.keycodes import QK_LGUI
        self.assertEqual(gui_key_name("windows"), "Win")
        self.assertEqual(gui_key_name("macos", "kde"), "Cmd")
        self.assertEqual(gui_key_name("linux", "kde"), "Meta")
        self.assertEqual(gui_key_name("linux", "gnome"), "Super")
        self.assertEqual(gui_key_name("linux", ""), "Super")
        for label in ("Meta", "Super", "Win"):
            page = KeyboardPage(gui=label)
            self.addCleanup(page.close)
            self.assertEqual(page.mod_buttons[QK_LGUI].text(), label)
            keys = [k for k in page.view.keys() if k.code in (0xE3, 0xE7)]
            self.assertEqual({k.label for k in keys}, {label})

    def test_highlight_follows_selected_button(self):
        from kloopy.devices import MODEL_APLUS
        from kloopy.hid_device import MockPloopyDevice
        from kloopy.main_window import MainWindow
        from kloopy.profiles import ProfileStore
        with tempfile.TemporaryDirectory() as tmp:
            win = MainWindow(device=MockPloopyDevice(model=MODEL_APLUS), store=ProfileStore(Path(tmp)))
            win.keymap[0][1] = 0x0106  # Ctrl+C
            win.selected_col = 1
            win._refresh_canvas_and_summary()
            self.assertEqual((win.picker.keyboard.view._current_key, win.picker.keyboard.view._current_mods),
                             (0x06, 0x0100))
            self.assertTrue(win.picker.select("keyboard"))
            self.assertIs(win.picker.stack.currentWidget(), win.picker.keyboard)
            # clicking a key assigns it to the selected button
            win.resize(1400, 900)
            win.show()
            self.app.processEvents()
            self._click(win.picker.keyboard.view, 0x19)  # V
            self.assertEqual(win.keymap[0][1], 0x19)
            win.close()



class WheelUiTests(unittest.TestCase):
    """UI step C: wheel presets, assigning to a turn direction, both directions on the picture,
    one layer selector, speed sliders."""

    def _window(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication
        from kloopy.devices import MODEL_APLUS
        from kloopy.hid_device import MockPloopyDevice
        from kloopy.main_window import MainWindow
        from kloopy.profiles import ProfileStore
        self.app = QApplication.instance() or QApplication([])
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        win = MainWindow(device=MockPloopyDevice(model=MODEL_APLUS, simulate_custom_firmware=True),
                         store=ProfileStore(Path(tmp.name)))
        self.addCleanup(win.close)
        return win

    def test_presets_per_system(self):
        from kloopy.custom_channel import WHEEL_MODE_INHERIT
        from kloopy.keycodes import QK_LCTL, QK_LGUI
        from kloopy.wheel_presets import wheel_presets
        lin = {p.label: p for p in wheel_presets("linux", kde=True, base_layer=False)}
        mac = {p.label: p for p in wheel_presets("macos", kde=False, base_layer=True)}
        win = {p.label: p for p in wheel_presets("windows")}
        self.assertIn("Desktops", lin)
        self.assertNotIn("Desktops", mac)
        self.assertEqual(lin["Zoom"].cw, QK_LCTL | 0x2E)
        self.assertEqual(mac["Zoom"].cw, QK_LGUI | 0x2E)
        self.assertEqual(win["Undo / Redo"].cw, QK_LCTL | 0x1C)  # Ctrl+Y
        self.assertEqual(lin["Same as base"].mode, WHEEL_MODE_INHERIT)
        self.assertNotIn("Same as base", mac)

    def test_preset_sets_both_directions_and_saves(self):
        from unittest import mock
        from kloopy.custom_channel import WHEEL_MODE_CUSTOM_KEYS, WHEEL_MODE_VOLUME
        win = self._window()
        win._on_layer_changed(3)
        win._on_button_selected(7)
        client = win.custom_fw_panel.client
        with mock.patch.object(client, "commit_eeprom") as commit:
            win._wheel_preset_buttons["Volume"].click()
        commit.assert_called_once()
        self.assertEqual(client.read_wheels().layers[3].right_mode, WHEEL_MODE_VOLUME)
        self.assertIn("Vol+", win.canvas._wheel_turn_labels[7])
        self.assertTrue(win._wheel_preset_buttons["Volume"].isChecked())
        win._wheel_preset_buttons["Zoom"].click()
        wl = client.read_wheels().layers[3]
        self.assertEqual(wl.right_mode, WHEEL_MODE_CUSTOM_KEYS)
        self.assertNotEqual(wl.right_cw, 0)
        self.assertNotEqual(wl.right_ccw, 0)
        from kloopy.glyphs import CCW, CW
        self.assertIn(CW, win.canvas._wheel_turn_labels[7])
        self.assertIn(CCW, win.canvas._wheel_turn_labels[7])

    def test_assign_to_turn_direction(self):
        from kloopy.custom_channel import WHEEL_MODE_CUSTOM_KEYS
        win = self._window()
        win._on_button_selected(6)
        press_before = win.keymap[0][6]
        win.wheel_target_buttons["cw"].click()
        self.assertEqual(win.wheel_target(), "cw")
        win._apply_keycode_to_selected(0x0052)  # Up arrow
        wl = win.custom_fw_panel.client.read_wheels().layers[0]
        self.assertEqual((wl.left_mode, wl.left_cw, wl.left_ccw), (WHEEL_MODE_CUSTOM_KEYS, 0x52, 0))
        self.assertEqual(win.keymap[0][6], press_before)  # the press is unchanged
        self.assertEqual(win.picker.keyboard.view._current_key, 0x52)  # highlight shows the turn key
        win.wheel_target_buttons["ccw"].click()
        win._apply_keycode_to_selected(0x0051)
        wl = win.custom_fw_panel.client.read_wheels().layers[0]
        self.assertEqual((wl.left_cw, wl.left_ccw), (0x52, 0x51))
        win.wheel_target_buttons["press"].click()
        win._apply_keycode_to_selected(0x0004)
        self.assertEqual(win.keymap[0][6], 0x0004)
        # another (non-wheel) button always gets the press
        win.wheel_target_buttons["cw"].click()
        win._on_button_selected(1)
        self.assertEqual(win.wheel_target(), "press")

    def test_one_layer_selector_and_speed_slider(self):
        win = self._window()
        panel = win.custom_fw_panel
        self.assertTrue(panel.wheel_layer_combo.isHidden())
        win._on_layer_changed(5)
        self.assertEqual(panel.wheel_layer_combo.currentIndex(), 5)
        self.assertIn("Layer 5", panel.lbl_wheel_layer.text())
        sld, spin = panel.sld_vert_speed, panel.spn_vert_div
        sld.setValue(sld.maximum())  # fastest
        self.assertEqual(spin.value(), spin.minimum())
        spin.setValue(spin.maximum())  # slowest
        self.assertEqual(sld.value(), sld.minimum())
        panel.mark_saved()  # not saved on purpose; don't let closing the window ask about it



class LayerBarAndOverviewTests(unittest.TestCase):
    """UI step D: layer tabs (colours, names, copy, clear) and the all-layers table."""

    def _window(self, base=None):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication
        from kloopy.devices import MODEL_APLUS
        from kloopy.hid_device import MockPloopyDevice
        from kloopy.main_window import MainWindow
        from kloopy.profiles import ProfileStore
        self.app = QApplication.instance() or QApplication([])
        if base is None:
            tmp = tempfile.TemporaryDirectory()
            self.addCleanup(tmp.cleanup)
            base = Path(tmp.name)
        self.base = base
        dev = MockPloopyDevice(model=MODEL_APLUS, simulate_custom_firmware=True)
        win = MainWindow(device=dev, store=ProfileStore(base))
        self.addCleanup(win.close)
        return win, dev

    def test_tabs_follow_layers_and_switch(self):
        win, _ = self._window()
        bar = win.layer_bar
        self.assertEqual(bar.count(), len(win.keymap))
        self.assertTrue(win.layer_combo.isHidden())
        bar.setCurrentIndex(2)
        self.assertEqual(win.current_layer, 2)
        win.layer_combo.setCurrentIndex(4)  # e.g. from the overview or a profile
        self.assertEqual(bar.currentIndex(), 4)
        self.assertFalse(bar.tabIcon(0).isNull())  # colour swatch

    def test_rename_is_stored_and_survives_restart(self):
        win, _ = self._window()
        win._set_layer_name(3, "Browser")
        self.assertEqual(win.layer_names[3], "L3: Browser")
        self.assertIn("Browser", win.layer_bar.tabText(3))
        self.assertTrue(any("Browser" in a.label for a in win.picker._catalog))
        win.close()
        win2, _ = self._window(self.base)
        self.assertEqual(win2.layer_names[3], "L3: Browser")
        win2._set_layer_name(3, "")  # empty: back to the default
        self.assertNotIn("Browser", win2.layer_names[3])

    def test_copy_and_clear_ask_and_write(self):
        from unittest import mock
        from PyQt6.QtWidgets import QMessageBox
        from kloopy import main_window
        win, dev = self._window()
        yes = mock.patch.object(main_window.QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes)
        no = mock.patch.object(main_window.QMessageBox, "question", return_value=QMessageBox.StandardButton.No)
        with no:
            win._copy_layer(0, 5)
        self.assertNotEqual(win.keymap[5], win.keymap[0])
        with yes:
            win._copy_layer(0, 5)
        self.assertEqual(win.keymap[5], win.keymap[0])
        self.assertEqual(dev.get_keymap()[5], win.keymap[0])  # written to the trackball
        with yes:
            win._clear_layer(5)
            win._clear_layer(0)  # the base layer is never cleared
        self.assertEqual(win.keymap[5], [0x0001] * win.model.cols)
        self.assertNotEqual(win.keymap[0], [0x0001] * win.model.cols)
        menu = win.layer_bar.build_menu(0)
        clear = [a for a in menu.actions() if a.text().startswith("Clear")][0]
        self.assertFalse(clear.isEnabled())

    def test_overview_table(self):
        from kloopy.keycodes import QK_MACRO
        from kloopy.macros import MacroSlot, MacroStep
        win, _ = self._window()
        win.macro_editor.set_slots(win.device, [MacroSlot("Git status", [MacroStep("text", "x")])], 1024)
        win.keymap[2][1] = QK_MACRO
        win._on_macros_saved()
        win.btn_overview.setChecked(True)
        win._refresh_overview()
        t = win.overview
        # every button, plus the two A+ wheels' turning
        self.assertEqual((t.rowCount(), t.columnCount()), (win.model.cols + 2, len(win.keymap)))
        self.assertIn("Git status", t.item(1, 2).text())
        self.assertEqual(t.item(0, 4).text(), "▽")  # transparent on an upper layer
        t.cellChosen.emit(2, 1)  # layer 2, button #2
        self.assertEqual((win.current_layer, win.selected_col), (2, 1))
        self.assertIn("Git status", t.item(1, 2).toolTip())



class DragDropAndUnsavedTests(unittest.TestCase):
    """UI step E: drag an action onto a button; marker and reminder for unsaved settings."""

    def _window(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication
        from kloopy.devices import MODEL_APLUS
        from kloopy.hid_device import MockPloopyDevice
        from kloopy.main_window import MainWindow
        from kloopy.profiles import ProfileStore
        self.app = QApplication.instance() or QApplication([])
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        win = MainWindow(device=MockPloopyDevice(model=MODEL_APLUS, simulate_custom_firmware=True),
                         store=ProfileStore(Path(tmp.name)))
        self.addCleanup(lambda: (win.custom_fw_panel.mark_saved(), win.close()))
        return win

    def _drop(self, canvas, col, code):
        from PyQt6.QtCore import QMimeData, QPointF, Qt
        from PyQt6.QtGui import QDropEvent
        from kloopy.canvas import KEYCODE_MIME
        canvas.resize(420, 460)
        canvas.grab()  # paints, which records the button shapes
        pos = canvas._hit_shapes[col].boundingRect().center()
        md = QMimeData()
        md.setData(KEYCODE_MIME, str(code).encode("ascii"))
        ev = QDropEvent(QPointF(pos), Qt.DropAction.CopyAction, md,
                        Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        canvas.dropEvent(ev)

    def test_drop_assigns_to_that_button(self):
        win = self._window()
        win.selected_col = 0
        self._drop(win.canvas, 4, 0x0106)
        self.assertEqual(win.selected_col, 4)
        self.assertEqual(win.keymap[win.current_layer][4], 0x0106)

    def test_list_and_keyboard_give_drag_data(self):
        from kloopy.canvas import KEYCODE_MIME
        win = self._window()
        win.picker.select("list", "Mouse")
        lst = win.picker.list
        item = next(lst.item(i) for i in range(lst.count()) if lst.item(i).data(0x0100) is not None)
        md = lst.mimeData([item])
        self.assertEqual(int(bytes(md.data(KEYCODE_MIME)).decode()), int(item.data(0x0100)))
        page = win.picker.keyboard
        page.mod_buttons[0x0100].setChecked(True)
        self.assertEqual(page.view.combine(0x06), 0x0106)  # a dragged key carries the modifiers

    def test_keyboard_click_still_assigns(self):
        from PyQt6.QtCore import QPoint, Qt
        from PyQt6.QtTest import QTest
        from PyQt6.QtWidgets import QApplication
        from kloopy.keyboard_view import KeyboardPage
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        self.app = QApplication.instance() or QApplication([])
        page = KeyboardPage()
        page.resize(700, 320)
        page.show()
        self.addCleanup(page.close)
        got = []
        page.keycodeChosen.connect(got.append)
        key = next(k for k in page.view.keys() if k.code == 0x04)
        c = page.view._rect(key).center()
        QTest.mouseClick(page.view, Qt.MouseButton.LeftButton, pos=QPoint(int(c.x()), int(c.y())))
        self.assertEqual(got, [0x04])

    def test_unsaved_marker_and_partial_saves(self):
        win = self._window()
        panel = win.custom_fw_panel
        self.assertFalse(panel.check_unsaved())
        panel.spn_vol_tick.setValue(panel.spn_vol_tick.value() + 40)
        self.assertTrue(panel.check_unsaved())
        self.assertIn("•", win.right_tabs.tabText(win._custom_fw_tab_index))
        self.assertIn("unsaved", panel.btn_apply_eeprom.text())
        self.assertTrue(panel.push_to_device_and_save())
        self.assertFalse(panel.check_unsaved())
        self.assertNotIn("•", win.right_tabs.tabText(win._custom_fw_tab_index))
        # a wheel preset saves only the wheels: an unsaved LED change stays marked
        panel.spn_led_bright.setValue((panel.spn_led_bright.value() + 30) % 255)
        win._on_button_selected(6)
        win._wheel_preset_buttons["Volume"].click()
        self.assertTrue(panel.check_unsaved())

    def test_wheel_preset_does_not_store_unsaved_leds(self):
        win = self._window()
        panel = win.custom_fw_panel
        client, saved = panel.client, panel.spn_led_bright.value()
        panel.spn_led_bright.setValue(33)
        stored, commit = [], client.commit_eeprom

        def spy():
            stored.append(client.read_all().leds.brightness)
            commit()

        client.commit_eeprom = spy
        win._on_button_selected(6)
        win._wheel_preset_buttons["Volume"].click()
        self.assertEqual(stored, [saved])
        self.assertEqual(client.read_all().leds.brightness, 33)  # still shown on the ring
        self.assertTrue(panel.check_unsaved())

    def test_discard_puts_the_leds_and_fields_back(self):
        from unittest import mock
        from PyQt6.QtWidgets import QMessageBox
        from kloopy import main_window
        win = self._window()
        panel = win.custom_fw_panel
        before = panel.client.read_all().to_dict()
        tick = panel.spn_vol_tick.value()
        panel.spn_led_bright.setValue(33)
        panel.spn_vol_tick.setValue(tick + 40)
        with mock.patch.object(main_window.QMessageBox, "question", return_value=QMessageBox.StandardButton.Discard):
            self.assertTrue(win._confirm_unsaved("closing Kloopy"))
        self.assertEqual(panel.client.read_all().to_dict(), before)
        self.assertEqual(panel.spn_vol_tick.value(), tick)
        self.assertFalse(panel.check_unsaved())

    def test_reminder_on_close_and_device_switch(self):
        from unittest import mock
        from PyQt6.QtWidgets import QMessageBox
        from kloopy import main_window
        win = self._window()
        panel = win.custom_fw_panel
        panel.spn_vol_tick.setValue(panel.spn_vol_tick.value() + 40)
        ask = mock.patch.object(main_window.QMessageBox, "question")
        with ask as q:
            q.return_value = QMessageBox.StandardButton.Cancel
            self.assertFalse(win._confirm_unsaved("closing Kloopy"))
            q.return_value = QMessageBox.StandardButton.Discard
            self.assertTrue(win._confirm_unsaved("closing Kloopy"))
            panel.spn_vol_tick.setValue(panel.spn_vol_tick.value() + 40)
            q.return_value = QMessageBox.StandardButton.Save
            self.assertTrue(win._confirm_unsaved("closing Kloopy"))
        self.assertFalse(panel.check_unsaved())  # Save wrote it
        with mock.patch.object(main_window.QMessageBox, "question") as q:
            self.assertTrue(win._confirm_unsaved("closing Kloopy"))
            q.assert_not_called()  # nothing unsaved: no question



class OverviewJumpTests(unittest.TestCase):
    """The All layers table: wheel turning rows, and a click opens the right editor."""

    def _window(self, model=None):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication
        from kloopy.devices import MODEL_APLUS
        from kloopy.hid_device import MockPloopyDevice
        from kloopy.main_window import MainWindow
        from kloopy.profiles import ProfileStore
        self.app = QApplication.instance() or QApplication([])
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        win = MainWindow(device=MockPloopyDevice(model=model or MODEL_APLUS, simulate_custom_firmware=True),
                         store=ProfileStore(Path(tmp.name)))
        self.addCleanup(lambda: (win.custom_fw_panel.mark_saved(), win.close()))
        win.btn_overview.setChecked(True)
        win._refresh_overview()
        return win

    def test_wheel_rows_and_click(self):
        win = self._window()
        t = win.overview
        row = win.model.cols + 1  # right wheel turning
        self.assertIn("turning", t.verticalHeaderItem(row).text())
        self.assertIn("Scroll", t.item(row, 0).text())
        t.extraChosen.emit(3, 1)
        self.assertEqual((win.current_layer, win.selected_col), (3, 7))
        self.assertEqual(win.wheel_target(), "cw")  # picks now change the turning
        self.assertFalse(win.wheel_context_box.isHidden())
        self.assertIs(win.right_tabs.currentWidget(), win.picker)
        # the wheel's button row means the press again
        t.cellChosen.emit(3, 7)
        self.assertEqual(win.wheel_target(), "press")

    def test_no_wheel_rows_on_nano(self):
        from kloopy.devices import MODELS_BY_ID
        win = self._window(MODELS_BY_ID["nano2"])
        self.assertEqual(win.overview.rowCount(), win.model.cols)

    def test_click_opens_the_right_editor(self):
        from kloopy.keycodes import QK_MACRO
        from kloopy.macros import MacroSlot, MacroStep
        win = self._window()
        win.macro_editor.set_slots(win.device, [MacroSlot("A", [MacroStep("text", "a")]),
                                                MacroSlot("B", [MacroStep("text", "b")])], 1024)
        win._macro_count = max(win._macro_count, 2)
        win.keymap[1][0] = QK_MACRO + 1
        win.keymap[1][1] = 0x5222  # MO(2)
        win.keymap[1][2] = 0x0106  # Ctrl+C
        win.keymap[1][3] = 0x7E4F  # tap/hold slot 1
        self.assertEqual(win._open_editor_for(QK_MACRO + 1), "macro")
        self.assertEqual(win.right_tabs.currentIndex(), win.macros_tab_index)
        self.assertEqual(win._open_editor_for(0x5222), "layers")
        self.assertEqual(win.picker._current_key, ("layers",))
        self.assertEqual(win._open_editor_for(0x0106), "keyboard")
        self.assertIs(win.picker.stack.currentWidget(), win.picker.keyboard)
        self.assertEqual(win._open_editor_for(0x7E4F), "taphold")
        self.assertEqual(win.right_tabs.currentIndex(), win._custom_fw_tab_index)
        self.assertEqual(win._open_editor_for(0x00F0), "assign")  # e.g. a mouse button
        win.overview.cellChosen.emit(1, 2)
        self.assertEqual((win.current_layer, win.selected_col), (1, 2))
        self.assertIs(win.picker.stack.currentWidget(), win.picker.keyboard)



class MacSharedOpenTests(unittest.TestCase):
    """macOS: hidapi must not open the trackball exclusively (second connection failed after
    a flash, so the button map was not restored)."""

    def test_switches_exclusive_off_after_init(self):
        from unittest import mock
        from kloopy import hid_device
        calls = []

        class FakeLib:
            def hid_init(self):
                calls.append("init")
                return 0

            def hid_darwin_set_open_exclusive(self, v):
                calls.append(("exclusive", v))

        fake_hid = mock.Mock(__file__="/fake/hid.so")
        with mock.patch.object(hid_device, "_macos_shared", False), \
             mock.patch("ctypes.CDLL", return_value=FakeLib()) as cdll:
            self.assertTrue(hid_device._share_devices_on_macos(fake_hid))
            cdll.assert_called_once_with("/fake/hid.so")
        self.assertEqual(calls, ["init", ("exclusive", 0)])

    def test_missing_function_is_harmless(self):
        from unittest import mock
        from kloopy import hid_device

        class OldLib:
            def hid_init(self):
                return 0

        with mock.patch.object(hid_device, "_macos_shared", False), \
             mock.patch("ctypes.CDLL", return_value=OldLib()):
            self.assertFalse(hid_device._share_devices_on_macos(mock.Mock(__file__="/x.so")))

    def test_only_on_macos(self):
        from unittest import mock
        from kloopy import hid_device
        fake = mock.Mock()
        with mock.patch.dict(sys.modules, {"hid": fake, "hidraw": fake}), \
             mock.patch.object(hid_device, "_share_devices_on_macos") as share:
            with mock.patch.object(hid_device.platform_support, "IS_MACOS", False), \
                 mock.patch.object(hid_device.platform_support, "IS_LINUX", False):
                hid_device._hid_module()
            share.assert_not_called()
            with mock.patch.object(hid_device.platform_support, "IS_MACOS", True), \
                 mock.patch.object(hid_device.platform_support, "IS_LINUX", False):
                hid_device._hid_module()
            share.assert_called_once()



class LayerTransferTests(unittest.TestCase):
    """Export some layers to a layer file; import some layers (wheels and macros come along)."""

    def _profile_with_layer3(self):
        from kloopy.custom_channel import CustomFwConfig, WHEEL_MODE_CUSTOM_KEYS
        from kloopy.keycodes import QK_MACRO
        from kloopy.macros import MacroSlot, MacroStep
        from kloopy.profiles import Profile
        keymap = [[0x0001] * 8 for _ in range(8)]
        keymap[0] = [0x00D1] * 8
        keymap[3] = [0x0029, QK_MACRO + 2, 0x0018, 0x0115, 0x0001, 0x0225, 0x5200, 0x0037]
        cfg = CustomFwConfig()
        wl = cfg.wheels.layers[3]
        wl.left_mode, wl.left_cw, wl.left_ccw = WHEEL_MODE_CUSTOM_KEYS, 0x000D, 0x000E  # j / k
        save = [MacroStep("down", 0xE1), MacroStep("tap", 0x33), MacroStep("up", 0xE1),
                MacroStep("tap", 0x1A), MacroStep("tap", 0x28)]  # :w⏎
        macros = [MacroSlot(), MacroSlot(), MacroSlot("Save", save)]
        names = [f"L{i}: Layer {i}" for i in range(8)]
        names[3] = "L3: Vim"
        return Profile(name="t", keymap=keymap, layer_names=names, device="aplus", custom_config=cfg, macros=macros)

    def test_layer_file_round_trip(self):
        from kloopy import layer_transfer as lt
        from kloopy.profiles import Profile
        part = lt.make_layer_profile(self._profile_with_layer3(), [3])
        d = part.to_dict()
        self.assertEqual(d["scope"], "layers")
        self.assertEqual([l["layer"] for l in d["layers"]], [3])
        self.assertIn("3", d["wheels"])
        self.assertEqual([m["slot"] for m in d["layer_macros"]], [2])
        back = Profile.from_dict(json.loads(json.dumps(d)))
        self.assertEqual(back.layer_indices, [3])
        self.assertEqual(back.keymap[0][0], 0x0029)
        self.assertEqual(back.layer_wheels[3].left_cw, 0x000D)
        self.assertEqual(back.layer_macros[2].name, "Save")

    def test_bad_layer_file_is_refused(self):
        from kloopy.profiles import Profile
        bad = {"schema": "kloopy-profile-v1", "device": "aplus", "scope": "layers",
               "layers": [{"layer": 3, "keys": ["KC_A"] * 8}, {"layer": 3, "keys": ["KC_B"] * 8}]}
        with self.assertRaises(ValueError):
            Profile.from_dict(bad)
        with self.assertRaises(ValueError):
            Profile.from_dict({"scope": "layers", "device": "aplus", "layers": [{"keys": ["KC_A"] * 8}]})

    def test_plan_moves_macros_and_keeps_other_layers(self):
        from kloopy import layer_transfer as lt
        from kloopy.keycodes import QK_MACRO
        from kloopy.macros import MacroSlot, MacroStep
        part = lt.make_layer_profile(self._profile_with_layer3(), [3])
        current_keymap = [[0x0004 + i] * 8 for i in range(8)]
        mine = [MacroSlot("Mine", [MacroStep("text", "x")]), MacroSlot(), MacroSlot(), MacroSlot()]
        plan = lt.plan_import(current_keymap, mine, part, {3: 4})
        self.assertEqual(plan.macro_moves, {2: 1})  # first empty slot
        self.assertEqual(plan.keymap[4][1], QK_MACRO + 1)  # button re-pointed
        self.assertEqual(plan.keymap[4][0], 0x0029)
        for i in (0, 1, 2, 3, 5, 6, 7):
            self.assertEqual(plan.keymap[i], current_keymap[i])  # untouched
        self.assertEqual(plan.names, {4: "Vim"})
        self.assertIn(4, plan.wheels)
        # the same macro already on the trackball: reused, nothing new written
        mine[3] = MacroSlot("Save", part.layer_macros[2].steps)
        plan2 = lt.plan_import(current_keymap, mine, part, {3: 3})
        self.assertEqual(plan2.macro_moves, {2: 3})
        self.assertEqual(plan2.macros, {})
        # no free slot: a note, and the button keeps the old number
        full = [MacroSlot("x", [MacroStep("text", "a")]) for _ in range(4)]
        plan3 = lt.plan_import(current_keymap, full, part, {3: 3})
        self.assertTrue(any("doesn't fit" in n for n in plan3.notes))

    def test_taphold_keys_get_a_note(self):
        from kloopy import layer_transfer as lt
        prof = self._profile_with_layer3()
        prof.keymap[3][4] = 0x7E4F
        plan = lt.plan_import([[1] * 8 for _ in range(8)], [], lt.make_layer_profile(prof, [3]), {3: 3})
        self.assertTrue(any("tap/hold slot 1" in n for n in plan.notes))

    def _window(self, tmp, custom=True):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication
        from kloopy.devices import MODEL_APLUS
        from kloopy.hid_device import MockPloopyDevice
        from kloopy.main_window import MainWindow
        from kloopy.profiles import ProfileStore
        self.app = QApplication.instance() or QApplication([])
        win = MainWindow(device=MockPloopyDevice(model=MODEL_APLUS, simulate_custom_firmware=custom),
                         store=ProfileStore(Path(tmp)))
        self.addCleanup(lambda: (win.custom_fw_panel.mark_saved(), win.close()))
        return win

    def test_export_and_import_one_layer_in_the_app(self):
        from kloopy.custom_channel import WHEEL_MODE_VOLUME
        from kloopy.keycodes import QK_MACRO
        from kloopy.macros import MacroSlot, MacroStep
        with tempfile.TemporaryDirectory() as t1, tempfile.TemporaryDirectory() as t2:
            a = self._window(t1)
            a.keymap[3] = [0x0029, QK_MACRO + 0, 0x0018, 0x0115, 0x0001, 0x0225, 0x5200, 0x0037]
            a.macro_editor.set_slots(a.device, [MacroSlot("Save", [MacroStep("tap", 0x1A)])], 1024)
            a._on_layer_changed(3)
            a._on_button_selected(6)
            a._wheel_preset_buttons["Volume"].click()
            a._set_layer_name(3, "Vim")
            out = a.save_layout_to_path(Path(t1) / "vim.json", layers=[3])
            data = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(data["scope"], "layers")

            b = self._window(t2)
            before = [list(r) for r in b.keymap]
            self.assertTrue(b.import_layout_from_path(out, mapping={3: 4}))
            self.assertEqual(b.keymap[4][0], 0x0029)
            slot = b.keymap[4][1] - QK_MACRO
            self.assertEqual(b.macro_editor.saved_slots()[slot].name, "Save")
            for i in (0, 1, 2, 3, 5, 6, 7):
                self.assertEqual(b.keymap[i], before[i])
            self.assertEqual(b.device.get_keymap()[4][0], 0x0029)  # written to the trackball
            self.assertEqual(b.custom_fw_panel.client.read_wheels().layers[4].left_mode, WHEEL_MODE_VOLUME)
            self.assertEqual(b.layer_names[4], "L4: Vim")

    def test_import_dialog_choices(self):
        from unittest import mock
        from PyQt6.QtCore import Qt
        from kloopy import layer_views
        from kloopy.profiles import save_layout_json
        with tempfile.TemporaryDirectory() as tmp:
            win = self._window(tmp)
            full = Path(tmp) / "full.json"
            save_layout_json(full, self._profile_with_layer3())
            from kloopy.profiles import load_layout_json
            prof = load_layout_json(full)

            def accept_all(dlg):
                return layer_views.QDialog.DialogCode.Accepted

            with mock.patch.object(layer_views.LayerPickDialog, "exec", accept_all):
                self.assertEqual(win._ask_layer_import(prof, full), "all")

            def only_layer3_into_5(dlg):
                dlg.check([3])
                dlg.targets[3].setCurrentIndex(dlg.targets[3].findData(5))
                return layer_views.QDialog.DialogCode.Accepted

            with mock.patch.object(layer_views.LayerPickDialog, "exec", only_layer3_into_5):
                self.assertEqual(win._ask_layer_import(prof, full), {3: 5})

    def test_vim_example_file(self):
        from kloopy import layer_transfer as lt
        from kloopy.profiles import load_layout_json
        path = Path(__file__).resolve().parents[2] / "presets" / "layers" / "vim-layer-aplus.json"
        prof = load_layout_json(path)
        self.assertEqual(prof.layer_indices, [4])
        self.assertEqual(prof.device, "aplus")
        layer = lt.file_layers(prof)[0]
        self.assertIsNotNone(layer.wheel)
        self.assertEqual(sorted(prof.layer_macros), lt.used_macros([layer]))

    def test_preview_of_a_layer_file(self):
        from kloopy import preset_preview as pp
        path = Path(__file__).resolve().parents[2] / "presets" / "layers" / "vim-layer-aplus.json"
        r = pp.preview(path.read_bytes(), path.name)
        self.assertIn("Layer file", r.html)
        self.assertIn("<td nowrap>4: L4: Vim</td>", r.html)  # its real layer number
        from kloopy.glyphs import CCW, CW
        self.assertIn(f"{CW} KC_J {CCW} KC_K", r.html)  # wheel turning shown
        self.assertIn("Vim: save (:w)", r.html)  # the macro it brings is listed



class GlyphAndLayerTabTests(unittest.TestCase):
    def setUp(self):
        from PyQt6.QtWidgets import QApplication
        self.app = QApplication.instance() or QApplication([])

    def test_windows_gets_plain_rotation_labels(self):
        from unittest import mock
        import importlib
        from kloopy import glyphs, platform_support
        try:
            with mock.patch.object(platform_support, "IS_WINDOWS", True):
                importlib.reload(glyphs)
                self.assertEqual((glyphs.CW, glyphs.CCW), ("CW", "CCW"))
            with mock.patch.object(platform_support, "IS_WINDOWS", False):
                importlib.reload(glyphs)
                self.assertEqual((glyphs.CW, glyphs.CCW), ("↻", "↺"))
        finally:
            importlib.reload(glyphs)

    def test_rotation_icons_are_drawn(self):
        from kloopy.glyphs import rotation_icon
        a = rotation_icon(True, 16).pixmap(16, 16).toImage()
        b = rotation_icon(False, 16).pixmap(16, 16).toImage()
        self.assertFalse(a.isNull())
        self.assertNotEqual(a, b)  # mirrored arrows

    def test_layer_tabs_keep_full_names_when_narrow(self):
        from PyQt6.QtGui import QColor
        from kloopy.layer_views import LayerBar
        bar = LayerBar()
        names = [f"L{i}: A rather long layer name {i}" for i in range(8)]
        bar.set_layers(names, {i: QColor("red") for i in range(8)}, 0)
        bar.resize(220, 30)
        bar.show()
        self.app.processEvents()
        fm = bar.fontMetrics()
        for i in range(bar.count()):
            self.assertGreaterEqual(bar.tabRect(i).width(), fm.horizontalAdvance(bar.tabText(i)))
        bar.close()



class AboutDialogTests(unittest.TestCase):
    def setUp(self):
        from PyQt6.QtWidgets import QApplication
        self.app = QApplication.instance() or QApplication([])

    def test_about_shows_version_links_and_credits(self):
        from kloopy import __version__
        from kloopy.about_dialog import AboutDialog, about_html
        html = about_html()
        self.assertIn(__version__, html)
        self.assertIn("https://github.com/tripbe/kloopy", html)
        for name in ("Ploopy", "QMK", "drashna", "plodah", "ChibiOS", "PyQt6", "GPL-3.0"):
            self.assertIn(name, html)
        self.assertIn("THIRD_PARTY_NOTICES.md", html)
        self.assertIn("not affiliated", html)
        AboutDialog().close()

    def test_help_menu_has_about(self):
        import tempfile
        from pathlib import Path
        from kloopy.devices import MODEL_APLUS
        from kloopy.hid_device import MockPloopyDevice
        from kloopy.main_window import MainWindow
        from kloopy.profiles import ProfileStore
        with tempfile.TemporaryDirectory() as tmp:
            w = MainWindow(device=MockPloopyDevice(model=MODEL_APLUS), store=ProfileStore(Path(tmp)))
            titles = [a.text() for a in w._help_menu.actions()]
            self.assertIn("&About Kloopy", titles)
            w.close()



class FirmwareVariantChoiceTests(unittest.TestCase):
    """Flash Ready-Made offers every variant with a file; the tab names the running one."""

    def setUp(self):
        import tempfile
        from kloopy import firmware_builder as fb
        self.fb = fb
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        pre = self.repo / "firmware" / "prebuilt"
        for vid in ("standard", "layer-gestures"):
            (pre / vid).mkdir(parents=True)
            (pre / vid / fb.custom_uf2_name(MODEL_APLUS)).write_bytes(b"x")

    def tearDown(self):
        self.tmp.cleanup()

    def _dialog(self, telemetry=None):
        from unittest import mock
        from PyQt6.QtWidgets import QApplication
        from kloopy import build_dialog
        self.app = QApplication.instance() or QApplication([])  # keep it alive
        self._p = [mock.patch.object(self.fb, "REPO_DIR", self.repo),
                   mock.patch.object(self.fb, "build_tools_missing", lambda: "qmk")]
        for p in self._p:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in self._p])
        return build_dialog.BuildFlashDialog(MODEL_APLUS, reboot_to_bootloader=lambda: False,
                                             keymap_backup="x", telemetry=telemetry)

    def test_lists_variants_with_files_default_first(self):
        dlg = self._dialog()
        ids = [dlg.cmb_variant.itemData(i) for i in range(dlg.cmb_variant.count())]
        self.assertEqual(ids, ["standard", "layer-gestures"])  # no Nano-only variant, no missing file
        self.assertEqual(dlg._prebuilt.parent.name, "standard")
        dlg.cmb_variant.setCurrentIndex(1)
        self.assertEqual(dlg._prebuilt.parent.name, "layer-gestures")
        self.assertIn("Experimental", dlg.lbl_variant.text())
        called = []
        dlg.flash_file = lambda path=None, note="", **kw: called.append((path, note))
        dlg.btn_flash_prebuilt.click()
        path, note = called[0]
        self.assertEqual(Path(path).parent.name, "layer-gestures")
        self.assertEqual(Path(path).name, self.fb.custom_uf2_name(MODEL_APLUS))
        self.assertIn("experimental", note)
        self.assertIn("button map", note)  # the layout changes from standard
        dlg.close()

    def test_running_variant_is_preselected(self):
        import dataclasses
        from kloopy import firmware_variants as fv
        from kloopy.custom_channel import CustomChannelClient
        from kloopy.hid_device import MockPloopyDevice
        rid = next(v for v in fv.load_variants() if v.id == "layer-gestures").recipe("aplus").recipe_id
        dev = MockPloopyDevice(MODEL_APLUS)
        dev.connect()
        tel = dataclasses.replace(CustomChannelClient(dev.xfer).probe_telemetry(), recipe_id=rid)
        dlg = self._dialog(tel)
        self.assertEqual(dlg.cmb_variant.currentData(), "layer-gestures")
        self.assertIn("running now", dlg.cmb_variant.currentText())
        dlg.cmb_variant.setCurrentIndex(0)  # back to standard: layout changes again
        self.assertIn("button map", dlg.variant_flash_note())
        self.assertNotIn("experimental", dlg.variant_flash_note())
        dlg.close()

    def test_running_line_texts(self):
        from kloopy import firmware_variants as fv
        from kloopy.custom_tabs import running_firmware_text
        std = next(v for v in fv.load_variants() if v.id == "standard")
        self.assertIn("Standard", running_firmware_text("aplus", std.recipe("aplus").recipe_id))
        self.assertIn("custom build", running_firmware_text("aplus", 0x12345678))
        self.assertIn("unknown", running_firmware_text("aplus", 0))
        exp = next(v for v in fv.load_variants() if v.id == "layer-gestures")
        self.assertIn("experimental", running_firmware_text("nano2", exp.recipe("nano2").recipe_id))



class CloudBuildNoAccessTests(unittest.TestCase):
    """A clone of someone else's repo gets a clear "fork it" message, not a bare 403."""

    MSG_403 = ("gh workflow run failed: could not create workflow dispatch event: "
               "HTTP 403: Must have admin rights to Repository. (https://api.github.com/...)")

    def test_hint_for_403(self):
        from kloopy import cloud_build as cb
        hint = cb.no_access_hint("tripbe/kloopy", self.MSG_403)
        self.assertIn("no write access", hint)
        self.assertIn("gh repo fork tripbe/kloopy --clone", hint)
        self.assertIn("Actions tab", hint)

    def test_no_hint_for_other_errors(self):
        from kloopy import cloud_build as cb
        self.assertEqual(cb.no_access_hint("a/b", "gh workflow run failed: HTTP 422: bad ref"), "")
        self.assertEqual(cb.no_access_hint("a/b", "gh: command not found"), "")

    def test_build_adds_hint_when_dispatch_refused(self):
        import tempfile
        from pathlib import Path
        from unittest import mock
        from kloopy import cloud_build as cb
        from kloopy import firmware_manager as fm
        from kloopy import firmware_builder as fb
        recipe = fm.Recipe("A", "aplus", options=fb.default_options())

        def fake_gh(*args, capture=True):
            if args[:2] == ("workflow", "run"):
                raise SystemExit(self.MSG_403)
            raise AssertionError("should stop after the refused dispatch")

        with mock.patch.object(cb, "_gh", side_effect=fake_gh), \
                mock.patch.object(cb, "_remote_branch_sha", return_value="abc"), \
                tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(SystemExit) as ctx:
                cb.build("tripbe/kloopy", json.dumps(recipe.to_json()), Path(tmp), "main")
        text = str(ctx.exception)
        self.assertIn("HTTP 403", text)
        self.assertIn("gh repo fork tripbe/kloopy --clone", text)



class CloudBuildBranchCheckTests(unittest.TestCase):
    """The cloud builds the branch on GitHub: say so when it's missing or behind."""

    def _build(self, remote, head="1111111aaaa", current="feature-x", ref=""):
        import io
        import tempfile
        from contextlib import redirect_stdout
        from pathlib import Path
        from unittest import mock
        from kloopy import cloud_build as cb
        from kloopy import firmware_builder as fb
        from kloopy import firmware_manager as fm
        recipe = fm.Recipe("A", "aplus", options=fb.default_options())
        calls = []

        def fake_gh(*args, capture=True):
            calls.append(args[:2])
            raise SystemExit("stop after dispatch")

        out = io.StringIO()
        patches = [mock.patch.object(cb, "_gh", side_effect=fake_gh),
                   mock.patch.object(cb, "_local_head", return_value=head),
                   mock.patch.object(cb, "_current_branch", return_value=current)]
        if isinstance(remote, BaseException):
            patches.append(mock.patch.object(cb, "_remote_branch_sha", side_effect=remote))
        else:
            patches.append(mock.patch.object(cb, "_remote_branch_sha", return_value=remote))
        with patches[0], patches[1], patches[2], patches[3], \
                tempfile.TemporaryDirectory() as tmp, redirect_stdout(out):
            with self.assertRaises(SystemExit) as ctx:
                cb.build("someone/kloopy", json.dumps(recipe.to_json()), Path(tmp), ref)
        return str(ctx.exception), out.getvalue(), calls

    def test_missing_branch_stops_before_dispatch(self):
        err, _out, calls = self._build(remote="")
        self.assertIn("'feature-x' isn't in someone/kloopy", err)
        self.assertIn("git push -u origin feature-x", err)
        self.assertIn("git switch main", err)
        self.assertEqual(calls, [])  # no workflow started

    def test_local_commits_not_pushed_get_a_note(self):
        err, out, calls = self._build(remote="2222222bbbb")
        self.assertEqual(err, "stop after dispatch")
        self.assertIn("differs from feature-x on GitHub (2222222)", out)
        self.assertEqual(calls, [("workflow", "run")])

    def test_same_commit_no_note(self):
        _err, out, _calls = self._build(remote="1111111aaaa")
        self.assertNotIn("differs", out)

    def test_explicit_ref_no_checkout_note(self):
        _err, out, _calls = self._build(remote="2222222bbbb", ref="main")
        self.assertNotIn("differs", out)

    def test_cannot_check_still_dispatches(self):
        err, _out, calls = self._build(remote=SystemExit("gh api failed: offline"))
        self.assertEqual(err, "stop after dispatch")
        self.assertEqual(calls, [("workflow", "run")])

    def test_remote_branch_sha_parses_gh(self):
        from unittest import mock
        from kloopy import cloud_build as cb
        ok = mock.Mock(returncode=0, stdout="abc123\n", stderr="")
        missing = mock.Mock(returncode=1, stdout="", stderr="gh: Branch not found (HTTP 404)")
        other = mock.Mock(returncode=1, stdout="", stderr="gh: Not Found (HTTP 404)")
        with mock.patch.object(cb.subprocess, "run", return_value=ok):
            self.assertEqual(cb._remote_branch_sha("a/b", "main"), "abc123")
        with mock.patch.object(cb.subprocess, "run", return_value=missing):
            self.assertEqual(cb._remote_branch_sha("a/b", "x"), "")
        with mock.patch.object(cb.subprocess, "run", return_value=other):
            with self.assertRaises(SystemExit):
                cb._remote_branch_sha("a/b", "x")


if __name__ == "__main__":
    unittest.main()
