"""Saving at once (with Undo) and when the user clicks Save, for every kind of change."""

import copy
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
from PyQt6.QtGui import QCloseEvent
from PyQt6.QtWidgets import QApplication, QMessageBox

from kloopy.devices import MODELS_BY_ID
from kloopy.hid_device import HidDeviceError, MockPloopyDevice
from kloopy.macros import MacroStep
from kloopy.main_window import MainWindow
from kloopy.profiles import ProfileStore
from kloopy.saving import AT_ONCE, ON_SAVE
from kloopy.settings_page import SettingsPage

SAVE, DISCARD, CANCEL = (QMessageBox.StandardButton.Save, QMessageBox.StandardButton.Discard,
                         QMessageBox.StandardButton.Cancel)
KC_A = 0x04


class Base(unittest.TestCase):
    MODE = AT_ONCE

    def setUp(self):
        self.app = qt_app()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = ProfileStore(base_dir=Path(tmp.name))
        self.store.update_ui_state(saving=self.MODE)
        self.dev = MockPloopyDevice(model=MODELS_BY_ID["aplus"], simulate_custom_firmware=True)
        self.answers, self.asked = [], []
        patcher = mock.patch.object(QMessageBox, "question", self.answer)
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in ("warning", "information"):
            box = mock.patch.object(QMessageBox, name)
            setattr(self, name, box.start())
            self.addCleanup(box.stop)
        self.win = MainWindow(device=self.dev, store=self.store)
        self.win._settings_timer.stop()  # the tests tick by hand
        self.addCleanup(self.win.deleteLater)
        self.panel, self.client = self.win.custom_fw_panel, self.win.custom_fw_panel.client
        # a commit stores everything the trackball holds at that moment
        self.stored = [self.client.read_all().to_dict()]
        commit = self.client.commit_eeprom

        def spy():
            self.stored.append(self.client.read_all().to_dict())
            commit()

        self.client.commit_eeprom = spy

    def answer(self, _parent, title, text, *args, **_kw):
        self.asked.append((title, text))
        return self.answers.pop(0)

    def ticks(self, n=2):
        for _ in range(n):
            self.win._settings_tick()

    def key(self, layer, col):
        return self.dev.get_keymap()[layer][col]

    def write_macro(self, text="x"):
        ed = self.win.macro_editor
        ed.select_slot(0)
        ed.append_steps([MacroStep("text", text)])
        return ed


class AtOnceTests(Base):
    def test_settings_are_stored_when_left_alone(self):
        self.panel.spn_vol_tick.setValue(240)
        self.ticks(1)
        self.assertEqual(len(self.stored), 1)  # still being edited
        self.panel.spn_vol_tick.setValue(280)
        self.ticks(2)
        self.assertEqual(len(self.stored), 2)  # one write for the whole edit
        self.assertEqual(self.stored[-1]["wheels"]["volume_tick_size"], 280)
        self.assertFalse(self.panel.is_dirty())
        self.ticks(5)
        self.assertEqual(len(self.stored), 2)

    def test_nothing_is_stored_while_a_window_is_open(self):
        self.panel.spn_led_bright.setValue(33)
        with mock.patch.object(QApplication, "activeModalWidget", return_value=self.win):
            self.ticks(5)
        self.assertEqual(len(self.stored), 1)

    def test_only_the_changed_part_is_written(self):
        cfg = self.client.read_all()
        cfg.hardware.active_dpi_index = 3  # switched with a button on the trackball
        self.client.write_hardware(cfg.hardware)
        self.panel.spn_vol_tick.setValue(240)
        self.ticks()
        self.assertEqual(self.client.read_all().hardware.active_dpi_index, 3)

    def test_undo_covers_each_part(self):
        before = copy.deepcopy(self.stored[0])
        edits = (
            lambda: self.panel.spn_vol_tick.setValue(240),
            lambda: self.panel.spn_gest_thresh.setValue(self.panel.spn_gest_thresh.value() + 9),
            lambda: self.panel.spn_led_bright.setValue(33),
            lambda: self.panel.spn_sniper_dpi.setValue(500),
            lambda: self.panel.spn_sensor_angle.setValue(15),
        )
        states = [before]
        for edit in edits:
            edit()
            self.ticks()
            states.append(self.stored[-1])
            self.assertNotEqual(states[-1], states[-2])
        for wanted in reversed(states[:-1]):
            self.win._undo()
            self.assertEqual(self.stored[-1], wanted)
            self.assertEqual(self.panel.ui_snapshot(), wanted)
        self.assertFalse(self.win.btn_undo.isEnabled())

    def test_undo_right_after_an_edit(self):
        self.panel.spn_vol_tick.setValue(240)
        self.win._undo()  # no tick yet
        self.assertEqual(self.stored[-1], self.stored[0])

    def test_wheel_preset_has_an_undo_step(self):
        self.win._on_button_selected(6)
        self.win._wheel_preset_buttons["Volume"].click()
        self.assertNotEqual(self.stored[-1]["wheels"], self.stored[0]["wheels"])
        self.win._undo()
        self.assertEqual(self.stored[-1], self.stored[0])

    def test_ball_click_colour_is_stored_and_undone(self):
        def pick(layer, _parent):
            self.panel.cfg.leds.layer_hs[layer] = (10, 200)
            return True
        with mock.patch.object(self.panel, "edit_layer_color", pick):
            self.win._on_ball_clicked()
        self.assertNotEqual(self.stored[-1]["leds"], self.stored[0]["leds"])
        self.win._undo()
        self.assertEqual(self.stored[-1], self.stored[0])

    def test_reset_can_be_undone(self):
        self.panel.spn_vol_tick.setValue(240)
        self.ticks()
        changed = self.stored[-1]
        self.answers = [QMessageBox.StandardButton.Yes]
        self.panel._reset_defaults()
        self.assertNotEqual(self.client.read_all().to_dict(), changed)
        self.win._undo()
        self.assertEqual(self.stored[-1], changed)

    def test_button_is_written_and_undone(self):
        old = self.key(0, 4)
        self.win._write_single_keycode(0, 4, KC_A)
        self.assertEqual(self.key(0, 4), KC_A)
        self.assertTrue(self.win.pending_bar.isHidden())
        self.win._undo()
        self.assertEqual(self.key(0, 4), old)

    def test_macro_waits_for_done_and_can_be_undone(self):
        ed = self.write_macro()
        self.ticks(5)
        self.assertEqual(ed.saved_slots()[0].steps, [])
        self.assertFalse(ed.lbl_unsaved.isHidden())
        self.assertIn("highlight", ed.btn_save.styleSheet())
        ed.btn_save.click()
        self.assertTrue(ed.lbl_unsaved.isHidden())
        self.assertFalse(ed.btn_save.isEnabled())
        self.assertEqual(ed.btn_save.styleSheet(), "")
        self.assertEqual(len(ed.saved_slots()[0].steps), 1)
        self.win._undo()
        self.assertEqual(ed.saved_slots()[0].steps, [])
        self.assertFalse(self.win.btn_undo.isEnabled())

    def test_undo_of_a_macro_keeps_a_draft_and_the_step(self):
        self.write_macro().btn_save.click()
        ed = self.write_macro("draft")
        self.win._undo()
        self.assertTrue(ed.is_dirty())
        self.assertTrue(self.win.btn_undo.isEnabled())

    def test_taphold_waits_for_done_and_can_be_undone(self):
        self.panel._th_set("tap", KC_A)
        self.panel.spn_vol_tick.setValue(240)
        self.ticks()
        self.assertEqual(self.stored[-1]["taphold"], self.stored[0]["taphold"])
        self.assertEqual(self.stored[-1]["wheels"]["volume_tick_size"], 240)
        self.panel.btn_th_done.click()
        self.assertEqual(self.stored[-1]["taphold"][0]["tap"], KC_A)
        self.win._undo()
        self.assertEqual(self.stored[-1]["taphold"], self.stored[0]["taphold"])

    def test_undo_of_a_setting_keeps_a_taphold_draft(self):
        self.panel.spn_vol_tick.setValue(240)
        self.ticks()
        self.panel._th_set("tap", KC_A)
        self.win._undo()
        self.assertEqual(self.panel.cfg.taphold[0].tap, KC_A)
        self.assertEqual(self.panel.dirty_parts(), ["taphold"])
        self.panel.btn_th_cancel.click()
        self.assertFalse(self.panel.is_dirty())

    def test_closing_asks_only_about_drafts(self):
        self.panel.spn_vol_tick.setValue(240)
        self.assertTrue(self.win._confirm_unsaved("closing Kloopy"))
        self.assertEqual((self.asked, self.stored[-1]["wheels"]["volume_tick_size"]), ([], 240))
        ed = self.write_macro()
        self.answers = [CANCEL, SAVE]
        self.assertFalse(self.win._confirm_unsaved("closing Kloopy"))
        self.assertIn("macros", self.asked[0][1])
        self.assertTrue(self.win._confirm_unsaved("closing Kloopy"))
        self.assertEqual(len(ed.saved_slots()[0].steps), 1)

    def test_a_failed_write_is_reported_once_and_kept(self):
        self.panel.spn_vol_tick.setValue(240)
        with mock.patch.object(self.panel, "store", side_effect=HidDeviceError("gone")) as store:
            self.ticks(6)
            self.assertEqual(store.call_count, 1)
        self.assertTrue(self.panel.is_dirty())
        self.assertFalse(self.win.btn_undo.isEnabled())
        self.assertTrue(self.win._settle_settings())
        self.assertFalse(self.panel.is_dirty())


class OnSaveTests(Base):
    MODE = ON_SAVE

    def edit_all(self):
        self.win._write_single_keycode(0, 4, KC_A)
        self.panel.spn_vol_tick.setValue(240)
        self.panel.spn_led_bright.setValue(33)
        self.ticks()

    def test_nothing_is_written_before_save(self):
        old = self.key(0, 4)
        self.edit_all()
        self.assertEqual((self.key(0, 4), len(self.stored)), (old, 1))
        self.assertFalse(self.win.pending_bar.isHidden())
        text = self.win.pending_bar.lbl.text()
        for part in ("3 changes", "scroll wheels", "LED ring", "on layer 0"):
            self.assertIn(part, text)
        self.win.pending_bar.btn_save.click()
        self.assertEqual(self.key(0, 4), KC_A)
        self.assertEqual(self.stored[-1]["wheels"]["volume_tick_size"], 240)
        self.assertEqual(self.stored[-1]["leds"]["brightness"], 33)
        self.assertTrue(self.win.pending_bar.isHidden())

    def test_discard_and_its_undo(self):
        old = self.key(0, 4)
        self.edit_all()
        self.assertEqual(self.client.read_all().leds.brightness, 33)  # shown on the ring
        self.win.pending_bar.btn_discard.click()
        self.assertEqual(self.win.keymap[0][4], old)
        self.assertEqual(self.client.read_all().to_dict(), self.stored[0])
        self.assertEqual(self.win.pending_items(), [])
        self.win._undo()
        self.assertEqual(len(self.win.pending_items()), 3)
        self.assertEqual((self.key(0, 4), len(self.stored)), (old, 1))

    def test_undo_steps_back_through_waiting_changes(self):
        self.edit_all()
        self.win._undo()
        self.assertEqual(len(self.win.pending_items()), 1)
        self.win._undo()
        self.assertEqual((self.win.pending_items(), len(self.stored)), ([], 1))

    def test_undo_after_save_waits_again(self):
        old = self.key(0, 4)
        self.win._write_single_keycode(0, 4, KC_A)
        self.win.save_pending()
        self.win._undo()
        self.assertEqual((self.key(0, 4), self.win.keymap[0][4]), (KC_A, old))
        self.assertEqual(len(self.win.pending_items()), 1)

    def test_wheel_preset_and_whole_layer_edits_wait(self):
        self.win._on_button_selected(6)
        self.win._wheel_preset_buttons["Volume"].click()
        self.answers = [QMessageBox.StandardButton.Yes]
        before = self.dev.get_keymap()
        self.win._clear_layer(2)
        self.assertEqual((self.dev.get_keymap(), len(self.stored)), (before, 1))
        self.assertIn("buttons on layer 2", self.win.pending_bar.lbl.text())

    def test_done_does_not_store_a_waiting_led_change(self):
        self.panel.spn_led_bright.setValue(33)
        self.ticks()
        self.panel._th_set("tap", KC_A)
        self.panel.btn_th_done.click()
        self.assertEqual(self.stored[-1]["taphold"][0]["tap"], KC_A)
        self.assertEqual(self.stored[-1]["leds"], self.stored[0]["leds"])
        self.assertEqual(self.client.read_all().leds.brightness, 33)  # still shown
        self.assertEqual(self.win.pending_items(), ["LED ring"])

    def test_a_failed_save_keeps_the_changes(self):
        self.edit_all()
        with mock.patch.object(self.dev, "set_keycode", side_effect=HidDeviceError("gone")):
            self.assertFalse(self.win.save_pending())
        self.assertEqual(len(self.win.pending_items()), 3)
        self.assertTrue(self.win.save_pending())

    def test_leaving_asks(self):
        for leave in (lambda: self.win._confirm_unsaved("closing Kloopy"), self.win._rescan,
                      lambda: self.win.set_saving_mode(AT_ONCE)):
            self.win._write_single_keycode(0, 4, KC_A)
            self.answers, self.asked = [CANCEL], []
            leave()
            self.assertEqual(len(self.asked), 1)
            self.assertEqual((self.win.saving_mode, len(self.win.pending_items())), (ON_SAVE, 1))
            self.win.discard_pending()

    def test_close_event_and_quit_ask(self):
        self.win._write_single_keycode(0, 4, KC_A)
        self.answers = [CANCEL, CANCEL]
        event = QCloseEvent()
        self.win.closeEvent(event)
        self.assertFalse(event.isAccepted())
        with mock.patch.object(QApplication, "quit") as quit_:
            self.win._quit_app()
            quit_.assert_not_called()
        self.assertEqual(len(self.asked), 2)

    def test_profile_switch_writes_after_the_question(self):
        profile = self.win._profile_to_save("P")
        profile.keymap[0][5] = KC_A
        path = self.store.save_profile(profile)
        self.win._write_single_keycode(0, 4, KC_A)
        self.answers = [DISCARD]
        self.win._load_and_apply_profile(path)
        self.assertEqual(self.key(0, 5), KC_A)
        self.assertEqual(self.win.pending_items(), [])

    def test_a_preview_still_works_on_its_copy(self):
        profile = self.win._profile_to_save("P")
        path = self.store.save_profile(profile)
        self.win.open_preview(profile, path)
        self.win._write_single_keycode(0, 4, KC_A)
        self.assertEqual(self.win.device.get_keymap()[0][4], KC_A)  # the simulated trackball
        self.assertNotEqual(self.key(0, 4), KC_A)
        self.assertTrue(self.win.pending_bar.isHidden())
        self.answers = [QMessageBox.StandardButton.Yes]
        self.assertTrue(self.win.commit_preview())
        self.assertEqual(self.key(0, 4), KC_A)
        self.assertEqual(self.win.pending_items(), [])


class SettingsWindowTests(Base):
    def test_choice_is_stored_and_cancel_keeps_it(self):
        dlg = SettingsPage(self.win)
        self.addCleanup(dlg.deleteLater)
        self.assertTrue(dlg.rb_at_once.isChecked())
        dlg.rb_on_save.click()
        self.assertEqual((self.win.saving_mode, self.store.load_ui_state()["saving"]), (ON_SAVE, ON_SAVE))
        self.win._write_single_keycode(0, 4, KC_A)
        self.answers = [CANCEL]
        dlg.rb_at_once.click()
        self.assertTrue(dlg.rb_on_save.isChecked())
        self.assertEqual(self.win.saving_mode, ON_SAVE)

    def test_tray_choice_is_remembered(self):
        self.win.set_close_to_tray(True)
        self.assertIs(self.store.load_ui_state()["close_to_tray"], True)

    def test_unknown_stored_value_means_at_once(self):
        self.store.update_ui_state(saving="whatever")
        win = MainWindow(device=MockPloopyDevice(model=MODELS_BY_ID["nano2"]), store=self.store)
        self.addCleanup(win.deleteLater)
        self.assertEqual(win.saving_mode, AT_ONCE)


class AccelerationHintTests(Base):
    def test_hints(self):
        win, panel = self.win, self.panel
        win._kde_mouse_supported = True
        win.rb_accel_adaptive.setChecked(True)
        panel.chk_accel_en.setChecked(False)
        win._update_accel_hints()
        self.assertFalse(win.accel_hint.isHidden())
        self.assertTrue(panel.accel_os_row.isHidden())
        panel.chk_accel_en.setChecked(True)
        self.assertTrue(win.accel_hint.isHidden())
        self.assertFalse(panel.accel_os_row.isHidden())
        self.assertFalse(panel.btn_accel_flat.isHidden())
        panel.btn_accel_flat.click()  # never without the click: it's the computer's setting
        self.assertTrue(win.kde_mouse_settings.flat_acceleration)
        self.assertTrue(panel.accel_os_row.isHidden())
        self.ticks()
        self.assertTrue(self.stored[-1]["hardware"]["accel_enabled"])

    def test_other_desktops_get_the_general_advice(self):
        self.win._kde_mouse_supported = False
        self.panel.chk_accel_en.setChecked(True)
        self.assertFalse(self.panel.accel_os_row.isHidden())
        self.assertTrue(self.panel.btn_accel_flat.isHidden())



class WhatChangedTests(unittest.TestCase):
    """The log names single values: it is how an accidental change is found later."""

    def test_names_one_or_two_values(self):
        from kloopy.custom_channel import CustomFwConfig
        from kloopy.saving import what_changed

        def said(**changes):
            old, new = CustomFwConfig(), CustomFwConfig()
            for name, value in changes.items():
                part = next(getattr(new, p) for p in ("hardware", "leds", "wheels") if hasattr(getattr(new, p), name))
                setattr(part, name, value)
            a, b = old.to_dict(), new.to_dict()
            return what_changed({p: a[p] for p in a if a[p] != b[p]}, b)

        self.assertEqual(said(accel_takeoff=1.6), "Takeoff 2.0 → 1.6")
        self.assertEqual(said(accel_enabled=True, sniper_dpi=250), "Sniper DPI 300 → 250, Acceleration off → on")
        self.assertEqual(said(accel_takeoff=1.6, accel_growth=0.5, sniper_dpi=250), "pointer and drag scroll")
        self.assertEqual(said(dpi_presets=[1, 2, 3, 4, 5]), "pointer and drag scroll")
        self.assertEqual(said(accel_takeoff=1.6, dpi_presets=[1, 2, 3, 4, 5]), "pointer and drag scroll")


if __name__ == "__main__":
    unittest.main()
