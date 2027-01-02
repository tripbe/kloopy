"""The pages and the Basic | Expert switch (pages.py)."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from tests_support import qt_app, wide_font  # noqa: E402
from PyQt6.QtCore import QEvent, QItemSelectionModel, QPoint, QPointF, Qt  # noqa: E402
from PyQt6.QtGui import QMouseEvent  # noqa: E402
from tests_support import OwnDrop  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtCore import QSize  # noqa: E402
from PyQt6.QtWidgets import QAbstractButton, QAbstractSpinBox, QComboBox, QSlider, QSpinBox  # noqa: E402

from kloopy import backup_dialog
from kloopy import app as app_module  # noqa: E402
from kloopy.basic_ui import WrappedLabel  # noqa: E402
from kloopy.devices import MODELS_BY_ID  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402
from kloopy.hud_settings_dialog import HudSettingsDialog  # noqa: E402
from kloopy.main_window import MainWindow  # noqa: E402
from kloopy import hud_settings, platform_support  # noqa: E402
from kloopy.custom_channel import CustomChannelClient, LedSettings, color_name  # noqa: E402
from kloopy.pages import EXPERT, PAGES, BASIC  # noqa: E402
from kloopy.profiles import ProfileStore  # noqa: E402
from kloopy.settings_page import SettingsPage  # noqa: E402

COMMON = {"overview", "buttons", "pointer", "gestures", "apps", "profiles", "memory", "firmware", "settings"}


class PagesTests(unittest.TestCase):
    def setUp(self):
        self.app = qt_app()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

    def window(self, mode=None, model="aplus", custom=True, **kw):
        store = ProfileStore(base_dir=self.base)
        if mode:
            store.update_ui_state(mode=mode)
        dev = MockPloopyDevice(model=MODELS_BY_ID[model], simulate_custom_firmware=custom, **kw)
        win = MainWindow(device=dev, store=store)
        self.addCleanup(lambda: (win.custom_fw_panel.mark_saved(), win.close()))
        return win

    def shown(self, win):
        return {k for k, item in win._nav_items.items() if not item.isHidden()}

    def test_pages_of_each_mode_and_trackball(self):
        # without what is for previews, without a trackball, and for basic mode only
        everything = {k for k, _t, _e in PAGES} - {"changes", "connect", "overview"}
        win = self.window()
        self.assertEqual(win.ui_mode, EXPERT)  # nothing stored: whoever upgrades keeps everything
        self.assertEqual(self.shown(win), everything)
        win.set_ui_mode(BASIC)
        self.assertEqual(self.shown(win), COMMON | {"leds"})
        for model in ("nano2", "adept"):
            other = self.window(BASIC, model)
            self.assertEqual(self.shown(other), COMMON, model)
            other.set_ui_mode(EXPERT)
            self.assertEqual(self.shown(other), everything - {"leds"}, model)

    def test_every_setting_can_be_reached_in_expert_mode(self):
        seen, controls = set(), set()
        for per_layer in (False, True):  # each firmware has settings the other one lacks
            win = self.window(EXPERT, more_settings=True, layer_gestures=per_layer, midi=True)
            win.resize(1400, 900)
            win.show()
            panel = win.custom_fw_panel
            panel.btn_wheel_adv.setChecked(True)
            for key in win.page_index:
                self.assertEqual(win.show_page(key), key not in ("changes", "connect", "overview"))
                for kind in ("", "knob", "note", "fixed") if key == "midi" else ("",):  # each kind has its fields
                    if kind:
                        panel.add_midi_control(kind)
                    elif key == "midi":
                        panel.show_midi_view(1)  # the controls; the MIDI layer has its own tests
                    self.app.processEvents()
                    seen |= {name for name, w in vars(panel).items() if isinstance(
                        w, (QAbstractButton, QAbstractSpinBox, QComboBox, QSlider)) and w.isVisible()}
            controls |= {name for name, w in vars(panel).items()
                         if isinstance(w, (QAbstractButton, QAbstractSpinBox, QComboBox, QSlider))}
        # these show only in some situations, whatever the mode
        sometimes = {"btn_fw_info", "btn_accel_flat", "cmb_led_idle", "btn_update", "btn_go_back",
                     "btn_midi_firmware", "btn_midi_clear"}  # without MIDI firmware; with keys that lost their control
        if not backup_dialog.available():  # Windows
            sometimes.add("btn_backup")
        self.assertLessEqual(controls - seen, sometimes)

    def test_the_picture_keeps_its_size(self):
        """Nothing covers it, and selecting a wheel, which shows the wheel's card, doesn't shrink it."""
        for mode in (EXPERT, BASIC):
            win = self.window(mode)
            win.show_page("buttons")
            win.show()
            sizes = {}
            for col, advanced in ((2, False), (7, False), (7, True), (6, False)):
                if advanced and mode == BASIC:
                    continue  # only expert mode has it
                win._on_button_selected(col)
                win.btn_wheel_advanced.setChecked(advanced)
                for size in (QSize(1244, 740), QSize(1300, 820)):
                    with self.subTest(mode=mode, col=col, advanced=advanced, size=(size.width(), size.height())):
                        for _ in range(4):  # wrapped text settles its height in steps
                            win.resize(size)
                            self.app.processEvents()
                        text, card = win.selection_summary, win.wheel_context_box
                        self.assertEqual(card.isVisible(), col >= 6)
                        scale = round(win.canvas._compute_geometry()[0], 2)
                        self.assertEqual(sizes.setdefault(size.width(), scale), scale)
                        if text.isVisible():
                            self.assertLess(win.canvas.geometry().bottom(), text.geometry().top())
                            self.assertGreaterEqual(text.height(), text.heightForWidth(text.width()))
                        info = win.lbl_wheel_ctx_info
                        self.assertEqual(info.isVisible(), mode == EXPERT and col >= 6)
                        if info.isVisible():
                            self.assertGreaterEqual(info.height(), info.heightForWidth(info.width()))
                        self.assertLessEqual(win.minimumSizeHint().height(), 740)

    def test_every_page_fits_a_small_window(self):
        """A 1920 × 1080 screen at 175 % has room for about 1097 × 530."""
        for model in ("aplus", "nano2", "adept"):
            for mode in (EXPERT, BASIC):
                win = self.window(mode, model=model)
                win.show()
                for key in win.page_index:
                    if not win.show_page(key):
                        continue
                    for _ in range(4):
                        win.resize(1000, 530)
                        self.app.processEvents()
                    if key == "buttons" and win.model.has_wheels:
                        win._on_button_selected(6)
                        self.app.processEvents()
                    need = win.minimumSizeHint()
                    with self.subTest(model=model, mode=mode, page=key):
                        self.assertLessEqual(need.width(), 1000 * wide_font())
                        self.assertLessEqual(need.height(), 530 * wide_font())

    def test_nothing_on_the_macro_page_is_squashed(self):
        win = self.window(EXPERT)
        win.show()
        win.show_page("macros")
        for _ in range(4):
            win.resize(1000, 530)
            self.app.processEvents()
        for w in win.macro_editor.findChildren(QAbstractButton):
            if w.isVisible():
                self.assertGreaterEqual(w.height(), w.minimumSizeHint().height(), w.text())

    def test_the_picture_gives_way_to_the_page(self):
        win = self.window(EXPERT)
        win.show()
        win.show_page("leds")
        widths, small = [], win.minimumSizeHint().width()
        for w in (3000, small + 60, small, small + 60, 3000):  # and comes back
            win.resize(w, 700)
            self.app.processEvents()
            widths.append(win.canvas.width())
        self.assertEqual(widths, widths[::-1])
        self.assertTrue(widths[0] > widths[1] >= widths[2])

    def test_buttons_that_do_not_fit_are_in_the_more_menu(self):
        win = self.window(EXPERT)
        win.show()
        bar = win.top_bar
        win.resize(3000, 700)
        self.app.processEvents()
        self.assertTrue(win.btn_export.isVisible())
        self.assertFalse(bar.btn_more.isVisible())
        # as narrow as the row can get: with wide fonts another part keeps the window wider than that
        bar.setMaximumWidth(bar.minimumSizeHint().width())
        self.app.processEvents()
        self.assertFalse(win.btn_export.isVisible())
        self.assertTrue(bar.btn_more.isVisible())
        bar.menu.aboutToShow.emit()
        entries = {a.text(): a for a in bar.menu.actions()}
        self.assertLessEqual({win.btn_export.text(), win.btn_live_test.text(), win.btn_reconnect.text()}, set(entries))
        entries[win.btn_live_test.text()].trigger()
        self.assertTrue(win._button_test.isVisible())
        win._close_button_test()
        win.set_ui_mode(BASIC)  # nothing left for the menu
        self.app.processEvents()
        self.assertFalse(bar.btn_more.isVisible())

    def test_wrapped_text_gives_height_back(self):
        label = WrappedLabel("some words " * 30)
        self.addCleanup(label.deleteLater)
        label.resize(400, 100)
        label.show()
        self.app.processEvents()
        before = label.minimumHeight()
        label.resize(120, 100)
        self.app.processEvents()
        self.assertGreater(label.minimumHeight(), before)
        label.resize(400, 100)
        self.app.processEvents()
        self.assertEqual(label.minimumHeight(), before)

    def test_the_page_list_follows_the_selection(self):
        """Screen readers select an entry without making it the current one."""
        win = self.window(EXPERT)
        changes = []
        win.right_tabs.currentChanged.connect(changes.append)
        nav, pointer, leds = win.nav, win._nav_items["pointer"], win._nav_items["leds"]
        nav.selectionModel().select(nav.indexFromItem(pointer), QItemSelectionModel.SelectionFlag.ClearAndSelect)
        self.assertEqual((win.page, len(changes)), ("pointer", 1))
        self.assertIs(nav.currentItem(), pointer)
        # Windows (SelectionItem.Select) adds to the selection
        nav.selectionModel().select(nav.indexFromItem(leds), QItemSelectionModel.SelectionFlag.Select)
        self.assertEqual((win.page, len(changes)), ("leds", 2))
        self.assertEqual(nav.selectedItems(), [leds])
        nav.setCurrentItem(pointer)
        nav.setCurrentItem(leds)
        self.assertEqual((win.page, len(changes)), ("leds", 4))
        changes = changes[2:]
        nav.clearSelection()
        self.assertEqual((win.page, len(changes)), ("leds", 2))
        self.assertEqual(nav.selectedItems(), [leds])
        self.assertTrue(leds.isSelected())

    def test_expert_mode_has_a_number_next_to_every_slider(self):
        win = self.window(EXPERT)
        win.show()
        for key in win.page_index:
            win.show_page(key)
            self.app.processEvents()
            for sld in win.right_tabs.currentWidget().findChildren(QSlider):
                if sld.isVisible():
                    spins = [s for s in sld.parentWidget().findChildren(QAbstractSpinBox) if s.isVisible()]
                    self.assertTrue(spins, f"a slider on {key} has no number field")
        panel = win.custom_fw_panel
        panel.spn_straighten.setValue(75)
        self.assertEqual(panel.sld_straighten.value(), 75)
        panel.spn_vert_div.setValue(7)
        self.assertEqual(panel.collect_config_from_ui().wheels.vert_speed_div, 7)

    def test_guide_settings_have_numbers_too(self):
        with mock.patch("kloopy.platform_support.config_base_dir", return_value=Path(self.base)):
            dlg = HudSettingsDialog(running=lambda: False, trackballs=lambda s: [])  # never the real guide or trackballs
        self.addCleanup(dlg.deleteLater)
        for spin, slider in ((dlg.spin_size, dlg.sld_size), (dlg.spin_opacity, dlg.sld_opacity),
                             (dlg.spin_text, dlg.sld_text)):
            self.assertIsInstance(spin, QSpinBox)
            spin.setValue(spin.minimum() + 5)
            self.assertEqual(slider.value(), slider.minimum() + 5)

    def test_switching_changes_no_setting(self):
        win = self.window(EXPERT)
        panel = win.custom_fw_panel
        panel.spn_sensor_angle.setValue(15)
        panel.chk_led_fade.setChecked(not panel.chk_led_fade.isChecked())
        panel.cmb_led_pulse.setCurrentIndex(1)
        before = panel.collect_config_from_ui().to_dict()
        keymap = [list(row) for row in win.keymap]
        win.set_ui_mode(BASIC)
        self.assertEqual(panel.collect_config_from_ui().to_dict(), before)
        win.set_ui_mode(EXPERT)
        self.assertEqual(panel.collect_config_from_ui().to_dict(), before)
        self.assertEqual(win.keymap, keymap)

    def test_mode_is_remembered_and_in_the_settings_window(self):
        win = self.window()
        dlg = SettingsPage(win)
        self.addCleanup(dlg.deleteLater)
        self.assertTrue(dlg.mode_toggle.isChecked())
        dlg.mode_toggle.click()
        self.assertEqual(win.ui_mode, BASIC)
        self.assertFalse(win.mode_switch.isChecked())  # one toggle: on = expert
        self.assertEqual(self.window().ui_mode, BASIC)
        win.mode_switch.click()
        self.assertEqual(self.window().ui_mode, EXPERT)

    def test_basic_mode_leaves_an_expert_page(self):
        win = self.window(EXPERT)
        win.show_page("macros")
        win.set_ui_mode(BASIC)
        self.assertEqual(win.page, "buttons")
        self.assertFalse(win.show_page("macros"))
        self.assertEqual(win.nav.currentItem().text(), "Buttons")

    def test_tap_hold_button_in_basic_mode_stays_on_buttons(self):
        win = self.window(BASIC)
        win._write_single_keycode(0, 1, 0x7E4F)
        win._on_button_selected(1)
        self.assertEqual(win.page, "buttons")

    def test_basic_mode_says_when_an_expert_setting_is_in_use(self):
        win = self.window(EXPERT)
        win.custom_fw_panel.spn_sensor_angle.setValue(15)
        win.custom_fw_panel.collect_config_from_ui()
        win.show_page("pointer")
        self.assertTrue(win.expert_note.isHidden())
        win.set_ui_mode(BASIC)
        self.assertFalse(win.expert_note.isHidden())
        self.assertIn("rotation (15°)", win.lbl_expert_note.text())
        win.show_page("profiles")
        self.assertTrue(win.expert_note.isHidden())

    def tile(self, win, text):
        return next(b for b, _c in win.picker.tiles.tiles if b.text() == text)

    def test_tiles_set_the_button(self):
        win = self.window(BASIC)
        win._on_button_selected(2)
        self.assertEqual(win.picker.lbl_title.text(), "Button 3: Forward")
        self.assertTrue(self.tile(win, "Forward").isChecked())
        self.tile(win, "Copy").click()
        self.assertEqual(win.device.get_keycode(0, 2), self.tile(win, "Copy").property("code"))
        self.assertTrue(self.tile(win, "Copy").isChecked())
        self.assertFalse(self.tile(win, "Forward").isChecked())
        steps = len(win._undo_stack)
        self.tile(win, "Copy").click()  # already set: nothing to write or undo
        self.assertEqual(len(win._undo_stack), steps)
        self.assertTrue(self.tile(win, "Copy").isChecked())

    def test_search_shortcut_and_layers_come_back_to_the_tiles(self):
        win = self.window(BASIC)
        picker = win.picker
        win._on_button_selected(2)
        picker.search.setText("volume up")
        self.assertTrue(picker.tiles.isHidden())
        self.assertTrue(picker.tree.isHidden())
        item = picker.list.item(0)
        self.assertNotIn("[", item.text())
        picker._on_item_activated(item)
        self.assertFalse(picker.tiles.isHidden())
        self.assertEqual(picker.search.text(), "")
        picker.tiles.btn_shortcut.click()
        self.assertIs(picker.stack.currentWidget(), picker._pages[1][1])
        self.assertFalse(picker.btn_back.isHidden())
        picker.btn_back.click()
        self.assertFalse(picker.tiles.isHidden())
        picker.tiles.btn_layer.click()
        self.assertIs(picker.stack.currentWidget(), picker.layer_form)
        win._on_button_selected(3)  # another button: its tiles
        self.assertFalse(picker.tiles.isHidden())
        win.set_ui_mode(EXPERT)
        self.assertTrue(picker.tiles.isHidden())
        self.assertFalse(picker.tree.isHidden())

    def test_no_key_codes_in_basic_mode(self):
        win = self.window(BASIC)
        self.assertTrue(win.selection_summary.isHidden())
        win.picker.search.setText("sniper")
        texts = "\n".join(win.picker.list.item(i).text() for i in range(win.picker.list.count()))
        self.assertIn("Sniper", texts)
        self.assertNotIn("PKC_", texts)
        self.assertNotIn("Mod-Tap…", [win.picker.tree.topLevelItem(i).text(0)
                                       for i in range(win.picker.tree.topLevelItemCount())])
        win.set_ui_mode(EXPERT)
        self.assertIn("MS_BTN", win.selection_summary.text())

    def test_one_button_trackball_asks_what_it_should_do(self):
        win = self.window(BASIC, "nano2")
        tiles = win.picker.tiles
        self.assertFalse(tiles.one.isHidden())
        self.assertTrue(tiles.common.isHidden())
        next(b for b, c in tiles.tiles if c == 0x7E4E).click()
        self.assertEqual(win.keymap[0][0], 0x7E4E)
        tiles.btn_else.click()
        self.assertFalse(tiles.common.isHidden())

    def test_basic_mode_shows_the_layers_in_use_and_expert_mode_all(self):
        win = self.window(BASIC)
        bar = win.layer_bar
        self.assertEqual(bar.count(), 8)
        self.assertEqual([i for i in range(8) if bar.isTabVisible(i)], [0, 2])  # Base and Control
        self.assertEqual((bar.tabText(1), bar.tabText(2)), ("Custom 1", "Control"))
        win._set_layer_name(1, "Video")  # a name of the user's: in use
        self.assertEqual([i for i in range(8) if bar.isTabVisible(i)], [0, 1, 2])
        self.assertEqual((bar.tabText(1), bar.tabTextColor(1)), ("Video", bar.tabTextColor(2)))
        self.assertIn(3, win._unused_layers())
        win.set_ui_mode(EXPERT)
        self.assertEqual(bar.tabTextColor(3), bar.tabTextColor(2))
        self.assertTrue(all(bar.isTabVisible(i) for i in range(bar.count())))
        self.assertTrue(bar.tabText(2).startswith("2 · "))

    def test_the_first_name_of_basic_mode_still_loads(self):
        self.window().profile_store.update_ui_state(mode="simple")
        self.assertEqual(self.window().ui_mode, BASIC)

    def test_basic_mode_has_the_led_effects(self):
        win = self.window(BASIC)
        panel = win.custom_fw_panel
        win.show_page("leds")
        for w in (panel.chk_led_blink, panel.chk_led_fade, panel.chk_led_drag, panel.cmb_led_pulse,
                  panel.chk_pulse_sniper, panel.cmb_led_idle, panel.btn_col_drag, panel.btn_col_blink):
            self.assertTrue(w.isVisibleTo(panel.sections["leds"]), w)
        for w in (panel.spn_led_bright, panel.spn_led_idle):
            self.assertFalse(w.isVisibleTo(panel.sections["leds"]), w)
        self.assertEqual(panel.btn_col_drag.text(), "Scrolling")
        panel.cmb_led_pulse.setCurrentIndex(panel.cmb_led_pulse.findData("breathe"))
        panel.cmb_led_idle.setCurrentIndex(panel.cmb_led_idle.findData(300))
        panel.cmb_led_idle.activated.emit(panel.cmb_led_idle.currentIndex())
        leds = panel.collect_config_from_ui().leds
        self.assertEqual((leds.pulse_style, leds.idle_timeout_sec), ("breathe", 300))
        win._update_expert_note()
        self.assertTrue(win.expert_note.isHidden())  # nothing on this page is hidden any more

    def test_an_unusual_led_time_is_kept(self):
        panel = self.window(EXPERT).custom_fw_panel
        panel.spn_led_idle.setValue(90)
        self.assertEqual(panel.cmb_led_idle.currentText(), "After 90 seconds")
        self.assertEqual(panel.collect_config_from_ui().leds.idle_timeout_sec, 90)
        panel.spn_led_idle.setValue(0)
        self.assertEqual(panel.cmb_led_idle.currentText(), "Never")
        self.assertEqual(panel.cmb_led_idle.count(), 5)

    def test_firmware_page_says_what_is_running(self):
        from kloopy.firmware_variants import load_variants

        variant = next(v for v in load_variants() if v.id == "layer-gestures")
        for mode in (BASIC, EXPERT):
            win = self.window(mode)
            panel = win.custom_fw_panel
            win.device.recipe_id = variant.recipe("aplus").recipe_id
            panel.attach_client(CustomChannelClient(win.device.xfer), True, False, model_id="aplus")
            win._refresh_pages()
            self.assertTrue(win.show_page("firmware"))
            self.assertEqual(panel.fw_banner.text(), "Kloopy's firmware")
            self.assertIn(variant.name, panel.lbl_running.text())
            self.assertIn("2026-12-25", panel.lbl_running.text())
            card = panel.firmware_card
            self.assertEqual(card.selected().variant_id, "layer-gestures")
            self.assertFalse(panel.btn_update.isHidden())  # what ships is newer
            with mock.patch.object(win, "_open_build_flash_dialog") as flash:
                panel.btn_update.click()
            flash.assert_called_once_with(variant_id="layer-gestures", entry=None)
            self.assertEqual((card.btn_build.isHidden(), card.filter_row.isHidden()), (mode == BASIC,) * 2)
            self.assertEqual(panel.lbl_fw_details.isHidden(), mode == BASIC)
            with mock.patch.object(win, "_open_build_flash_dialog") as flash:
                card.select("variant:standard")
                card.btn_flash.click()
            flash.assert_called_once_with(variant_id="standard", entry=None)

    def test_firmware_page_on_stock_firmware_and_without_a_trackball(self):
        win = self.window(BASIC, custom=False)
        panel = win.custom_fw_panel
        self.assertTrue(win.show_page("firmware"))
        self.assertEqual(panel.fw_banner.text(),
                         "Firmware that isn't Kloopy's, for example Ploopy's original")
        self.assertFalse(panel.btn_fw_info.isHidden())
        self.assertEqual(panel.firmware_card.selected().variant_id, "standard")
        self.assertTrue(panel.btn_update.isHidden() and panel.btn_go_back.isHidden())
        panel.attach_client(None, True, True, model_id="aplus")
        self.assertIn("No trackball", panel.fw_banner.text())

    def test_running_text_knows_a_newer_ready_made_build(self):
        from kloopy.panel_firmware import running_firmware_text
        from kloopy.firmware_variants import default_variant

        rid = default_variant("aplus").recipe("aplus").recipe_id
        for ready, built, newer in (("2027-01-02", "2026-12-30", True), ("2026-12-30", "2026-12-30", False),
                                    ("2027-01-02", "", True), ("2026-12-23", "", False), ("", "2026-12-30", False)):
            with mock.patch("kloopy.firmware_builder.prebuilt_date", return_value=ready):
                self.assertEqual("newer" in running_firmware_text("aplus", rid, built), newer, (ready, built))

    def test_firmware_window_goes_step_by_step(self):
        from kloopy import build_dialog as bd

        for basic in (True, False):
            dlg = bd.BuildFlashDialog(MODELS_BY_ID["nano2"], lambda: self.fail("asked before Flash"),
                                      backup=lambda: "x.json", variant_id="nano-click-gestures", basic=basic)
            self.addCleanup(dlg.deleteLater)
            self.assertEqual(dlg.cmb_variant.currentData(), "nano-click-gestures")
            self.assertEqual(dlg._sources["build"].isHidden(), basic)
            self.assertFalse(dlg._sources["file"].isHidden())  # your own firmware, in both modes
            dlg.btn_next.click()
            self.assertEqual(dlg.pages.currentIndex(), bd.PAGE_CHECK)
            self.assertIn("ready-made", dlg.lbl_new.text())
            self.assertTrue(dlg.chk_sure.isHidden() and dlg.btn_next.isEnabled())
            self.assertTrue(dlg.chk_restore.isChecked())
            dlg.btn_back.click()
            self.assertEqual(dlg.pages.currentIndex(), bd.PAGE_CHOOSE)

    def test_load_a_firmware_file_from_the_page(self):
        for mode in (BASIC, EXPERT):
            win = self.window(mode)
            self.assertFalse(win.custom_fw_panel.firmware_card.btn_add.isHidden())
            with mock.patch.object(win, "_open_build_flash_dialog") as flash, \
                    mock.patch("kloopy.file_dialogs.open_file", return_value="") as ask:
                win.custom_fw_panel.firmware_card.btn_add.click()
            ask.assert_called_once()
            flash.assert_not_called()  # only kept

    def test_newer_led_settings(self):
        win = self.window(EXPERT)
        panel, client = win.custom_fw_panel, CustomChannelClient(win.device.xfer)
        client.probe_telemetry()
        self.assertFalse(client.read_leds().sniper_color)
        panel.chk_led_sniper.setChecked(True)
        panel.chk_led_caps.setChecked(True)
        panel.spn_led_idle.setValue(60)
        panel.chk_led_dim.setChecked(True)
        panel.cmb_pulse_speed.setCurrentIndex(panel.cmb_pulse_speed.findData("fast"))
        panel.cfg.leds.sniper_hs = (10, 200)
        leds = panel.collect_config_from_ui().leds
        client.write_leds(leds)
        back = client.read_leds()
        self.assertEqual(back.to_dict(), leds.to_dict())
        self.assertEqual((back.sniper_color, back.caps_color, back.idle_dim, back.pulse_speed, back.sniper_hs),
                         (True, True, True, "fast", (10, 200)))
        self.assertEqual(LedSettings.from_dict(leds.to_dict()).to_dict(), leds.to_dict())
        self.assertEqual(win.device._ext_buf[(0x31, 0)][3], 0x80 | 0x40 | 0x20 | 0x01 | 0x02 | 0x04 | (2 << 3))  # LED_EXT_*

    def test_an_effect_for_each_layer(self):
        for mode in (BASIC, EXPERT):
            win = self.window(mode)
            panel, client = win.custom_fw_panel, CustomChannelClient(win.device.xfer)
            client.probe_telemetry()
            self.assertEqual(client.read_leds().layer_fx, ["auto"] * 8)
            win.show_page("leds")
            shown = [i for i, c in enumerate(panel._layer_fx_cmbs) if not c.isHidden()]
            self.assertEqual(shown, [i for i, b in enumerate(panel._layer_color_btns) if not b.isHidden()])
            self.assertFalse(panel.cmb_pulse_speed.isEnabled())
            panel.cmb_fx_all.setCurrentIndex(panel.cmb_fx_all.findData("breathe"))
            panel.cmb_fx_all.activated.emit(panel.cmb_fx_all.currentIndex())
            panel._layer_fx_cmbs[0].setCurrentIndex(panel._layer_fx_cmbs[0].findData("steady"))
            self.assertTrue(panel.cmb_pulse_speed.isEnabled())
            leds = panel.collect_config_from_ui().leds
            self.assertEqual(leds.layer_fx, ["steady"] + ["breathe"] * 7)
            client.write_leds(leds)
            self.assertEqual(list(win.device._ext_buf[(0x31, 0)][8:16]), [3] + [1] * 7)
            self.assertEqual(client.read_leds().layer_fx, leds.layer_fx)
        self.assertEqual(LedSettings.from_dict(leds.to_dict()).layer_fx, leds.layer_fx)
        self.assertEqual(LedSettings.from_dict({"layer_effects": ["laser", "disco"]}).layer_fx,
                         ["laser"] + ["auto"] * 7)

    def test_a_colour_for_each_direction_of_the_ball(self):
        for mode in (BASIC, EXPERT):
            win = self.window(mode)
            panel, client = win.custom_fw_panel, CustomChannelClient(win.device.xfer)
            client.probe_telemetry()
            win.show_page("leds")
            self.assertTrue(panel.dir_box.isHidden())  # only with an effect that uses them
            panel.cmb_led_theme.setCurrentIndex(panel.cmb_led_theme.findData("Follows the ball"))
            panel.cmb_led_theme.activated.emit(panel.cmb_led_theme.currentIndex())
            self.assertFalse(panel.dir_box.isHidden())
            for cmb, name in zip(panel._dir_cmbs, ("red", "layer", "white", "blue")):
                cmb.setCurrentIndex(cmb.findData(name))
            win._settle_settings()
            self.assertEqual(list(win.device._ext_buf[(0x31, 0)][16:18]), [0x01, 0xAF])
            leds = client.read_leds()
            self.assertEqual(leds.dir_colors, ["red", "layer", "white", "blue"])
            self.assertEqual(LedSettings.from_dict(leds.to_dict()).dir_colors, leds.dir_colors)
            win.btn_undo.click()
            self.assertEqual(client.read_leds().dir_colors, ["layer"] * 4)
        self.assertEqual(LedSettings.from_dict({"direction_colors": ["pink", "red"]}).dir_colors,
                         ["layer", "red", "layer", "layer"])
        client.has_dirs = False  # firmware from before them: left out of the packet
        with mock.patch.object(client, "_xfer", wraps=client._xfer) as xfer:
            client.write_leds(leds)
        sent = xfer.call_args_list[-1].args
        self.assertEqual((sent[3] & 0x40, len(sent)), (0, 16))

    def test_the_settings_are_a_page(self):
        win = self.window(BASIC)
        win.show()
        for width in (win.minimumSizeHint().width(), 1500):
            win.resize(width, 700)
            win._open_settings("background")
            self.app.processEvents()
            page = win.settings_page.made
            self.assertEqual(win.page, "settings")
            for w in (page.rb_at_once, page.key_layout.combo, page.mode_toggle, page.chk_tray, page.btn_guide,
                      page.chk_login, page.cmb_guide):
                self.assertTrue(w.isVisible())
                self.assertLessEqual(w.mapTo(page.scroll.viewport(), w.rect().topRight()).x(),
                                     page.scroll.viewport().width())
            self.assertFalse(page.chk_login.visibleRegion().isEmpty())
        win.mode_switch.click()
        self.assertTrue(page.mode_toggle.isChecked())
        self.assertEqual(win.page, "settings")

    def test_the_last_menu_items_after_a_line(self):
        for mode in (BASIC, EXPERT):
            win = self.window(mode)
            nav = win.nav
            win.show()
            self.app.processEvents()
            shown = [nav.item(i) for i in range(nav.count()) if not nav.item(i).isHidden()]
            self.assertEqual([i.text() for i in shown[-4:]], ["", "Trackball Info", "Firmware", "Settings"])
            self.assertTrue(shown[-5].text())  # one line, not two
            rule = nav.itemWidget(shown[-4])
            self.assertTrue(rule.isVisible() and rule.geometry().height() > 0)

    def test_ring_colours_have_names_not_codes(self):
        self.assertEqual([color_name(*hs) for hs in ((0, 255), (85, 255), (170, 255), (0, 0), (250, 255), (0, 100))],
                         ["red", "green", "blue", "white", "red", "light red"])
        for mode in (BASIC, EXPERT):
            win = self.window(mode=mode)
            panel = win.custom_fw_panel
            panel.cfg.leds.layer_hs[0] = (170, 255)
            panel._refresh_color_swatches()
            buttons = panel._layer_color_btns + [panel.btn_col_drag, panel.btn_col_gest, panel.btn_col_blink,
                                                 panel.btn_col_sniper, panel.btn_col_caps]
            for b in buttons:
                self.assertNotIn("#", b.text() + b.accessibleName() + b.toolTip())
                self.assertRegex(b.accessibleName(), r", [a-z ]+$")
            self.assertTrue(buttons[0].accessibleName().endswith(", blue"))
        self.assertEqual(buttons[0].text(), "L0: Base")

    def test_ring_colours_show_the_layers_names(self):
        for mode, title, long in ((BASIC, "Tiling && more", "A very long layer nam…"),
                                  (EXPERT, "L3: Tiling && more", "L3: A very long layer…")):
            win = self.window(mode=mode)
            button = win.custom_fw_panel._layer_color_btns[3]
            for name, shown in (("Tiling & more", title), ("A very long layer name indeed", long)):
                win.layer_names_store.set(win.model.model_id, {3: name})
                win._sync_layer_combo(len(win.keymap))
                win._refresh_canvas_and_summary()
                self.assertEqual(button.text(), shown)

    def test_led_themes(self):
        from kloopy.custom_channel import LAYER_FX, LED_THEMES
        for name, _what, fields in LED_THEMES:
            win = self.window(BASIC)
            panel = win.custom_fw_panel
            win.show_page("leds")
            before = panel.collect_config_from_ui().leds.to_dict()
            panel.cmb_led_theme.setCurrentIndex(panel.cmb_led_theme.findData(name))
            panel.cmb_led_theme.activated.emit(panel.cmb_led_theme.currentIndex())
            leds = panel.collect_config_from_ui().leds
            self.assertEqual({k: getattr(leds, k) for k in fields}, fields, name)
            self.assertEqual(leds.to_dict()["layer_colors"], before["layer_colors"])
            self.assertEqual(leds.brightness, before["brightness"])
            self.assertTrue(set(fields["layer_fx"]) <= set(LAYER_FX))
            win._settle_settings()
            client = CustomChannelClient(win.device.xfer)
            client.probe_telemetry()
            self.assertEqual(client.read_leds().to_dict(), leds.to_dict(), name)
            self.assertEqual(win._expert_in_use(), [], name)
            win.btn_undo.click()  # one step takes the whole theme back
            self.assertEqual(client.read_leds().to_dict(), before, name)

    def test_firmware_without_layer_effects(self):
        client = CustomChannelClient(self.window(EXPERT).device.xfer)
        client.probe_telemetry()
        client.has_layer_fx = False
        with mock.patch.object(client, "_xfer", wraps=client._xfer) as xfer:
            client.write_leds(LedSettings(layer_fx=["laser"] * 8))
        sent = xfer.call_args_list[-1].args
        self.assertEqual((sent[2], sent[3] & 0x20, len(sent)), (0x31, 0, 8))

    def test_older_firmware_keeps_the_newer_led_settings_away(self):
        win = self.window(BASIC)
        panel = win.custom_fw_panel
        win.device.build_date = ""  # from before the third capability byte
        client = CustomChannelClient(win.device.xfer)
        panel.attach_client(client, True, False, model_id="aplus")
        win._refresh_pages()
        self.assertFalse(panel.telemetry.has_led_ext)
        for w in (panel.chk_led_dim, panel.btn_col_sniper, panel.btn_col_caps, panel.cmb_pulse_speed):
            self.assertTrue(w.isHidden())
        self.assertFalse(panel.lbl_led_update.isHidden())
        with mock.patch.object(client, "_xfer", wraps=client._xfer) as xfer:
            client.write_leds(panel.cfg.leds)
        self.assertEqual([c.args[2] for c in xfer.call_args_list], [0x30])
        panel.lbl_led_update.linkActivated.emit("firmware")
        self.assertEqual(win.page, "firmware")

    def test_led_switches_that_need_another_one(self):
        panel = self.window(BASIC).custom_fw_panel
        panel.cmb_led_pulse.setCurrentIndex(1)
        panel.chk_led_drag.setChecked(False)
        panel.chk_led_blink.setChecked(False)
        self.assertFalse(panel.chk_pulse_drag.isEnabled() or panel.chk_gest_blink.isEnabled())
        panel.chk_led_drag.setChecked(True)
        panel.chk_led_blink.setChecked(True)
        self.assertTrue(panel.chk_pulse_drag.isEnabled() and panel.chk_gest_blink.isEnabled())

    def drop(self, target, pos, md):
        ev = OwnDrop(QPointF(pos), Qt.DropAction.CopyAction, md, Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.NoModifier)
        target.dropEvent(ev)
        return ev

    def test_a_tile_dropped_on_a_button(self):
        win = self.window(BASIC)
        win._on_button_selected(2)
        win.canvas.resize(420, 460)
        win.canvas.grab()  # painting records the shapes
        copy = self.tile(win, "Copy")
        self.drop(win.canvas, win.canvas._hit_shapes[4].boundingRect().center(), copy.drag_data())
        self.assertEqual(win.keymap[0][4], int(copy.property("code")))
        self.assertEqual(win.selected_col, 4)

    def test_dragging_a_tile_is_not_a_click(self):
        win = self.window(BASIC)
        win.show()
        tile, before = self.tile(win, "Copy"), [list(r) for r in win.keymap]
        with mock.patch("kloopy.basic_ui.QDrag") as drag:
            QTest.mousePress(tile, Qt.MouseButton.LeftButton, pos=QPoint(10, 10))
            ev = QMouseEvent(QEvent.Type.MouseMove, QPointF(60, 10), QPointF(tile.mapToGlobal(QPoint(60, 10))),
                             Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
            tile.mouseMoveEvent(ev)
            drag.return_value.exec.assert_called_once()
            QTest.mouseRelease(tile, Qt.MouseButton.LeftButton, pos=QPoint(12, 10))
        self.assertEqual(win.keymap, before)

    def test_actions_dropped_on_the_gesture_wheel(self):
        for mode in (BASIC, EXPERT):
            for per_layer in (False, True):
                win = self.window(mode, layer_gestures=per_layer)
                panel = win.custom_fw_panel
                win.show_page("gestures")
                panel.compass.resize(400, 400)
                panel.compass.grab()

                def action(direction):
                    if per_layer:
                        return win.keymap[win.current_layer][win.model.gesture_cells_col + direction]
                    return panel.collect_config_from_ui().gestures.keycodes[direction]

                tile = next(b for b, _c in panel.gest_tiles.tiles if b.text() == "Mute")
                at = panel.compass._sector_paths[2].boundingRect().center()
                self.assertTrue(self.drop(panel.compass, at, tile.drag_data()).isAccepted())
                self.assertEqual(action(2), 0xA8)
                self.assertTrue(tile.isChecked())
                self.assertIn("Mute", panel.lbl_gest_pick.text())
                panel.compass.directionSelected.emit(4)  # a click, then a tile
                self.assertEqual(win.page, "gestures")
                next(b for b, _c in panel.gest_tiles.tiles if b.text() == "Copy").click()
                self.assertEqual(action(4), 0x0106 if not platform_support.IS_MACOS else 0x0806)
                self.assertEqual(action(2), 0xA8)
                with mock.patch.object(panel, "pick_keycode", return_value=0x0068):
                    panel.gest_tiles.btn_shortcut.click()
                self.assertEqual(action(4), 0x0068)
                md = tile.drag_data()
                md.setData("application/x-kloopy-keycode", str(0x5221).encode())  # MO(1) needs a hold
                self.assertFalse(self.drop(panel.compass, at, md).isAccepted())
                self.assertEqual(action(2), 0xA8)

    def test_gestures_are_on_their_own_page(self):
        for per_layer in (False, True):
            win = self.window(EXPERT, layer_gestures=per_layer)
            panel, first = win.custom_fw_panel, win.model.gesture_cells_col
            self.assertEqual(win.canvas._model.cols, 8)  # no gestures in the picture
            win._on_button_selected(2)
            win.show_page("gestures")
            self.assertTrue(win.left_panel.isHidden() and panel.gest_tiles.isHidden())
            self.assertGreaterEqual(panel.gest_picker_slot.indexOf(win.picker), 0)
            self.assertTrue(win.picker._tap_only)
            panel.compass.directionSelected.emit(4)
            before = [r[:8] for r in win.keymap]
            win.picker._choose(0xA8)  # Mute
            self.assertEqual(panel.gesture_code(), 0xA8)
            self.assertEqual([r[:8] for r in win.keymap], before)  # no button changed
            if per_layer:
                self.assertEqual(win.device.get_keymap()[0][first + 4], 0xA8)
            win.show_page("buttons")  # the button from before is selected again
            self.assertEqual((win.selected_col, win.picker._tap_only), (2, False))
            self.assertGreaterEqual(win._buttons_slot.indexOf(win.picker), 0)
            win.picker._choose(0xA9)
            self.assertEqual((win.keymap[0][2], panel.gesture_code()), (0xA9, 0xA8))
            win.show_page("gestures")
            self.assertEqual(panel.selected_gesture, 4)
            win.set_ui_mode(BASIC)
            self.assertGreaterEqual(win._buttons_slot.indexOf(win.picker), 0)
            self.assertFalse(panel.gest_tiles.isHidden())

    def test_right_click_on_the_gesture_wheel(self):
        win = self.window(EXPERT, layer_gestures=True)
        win.show_page("gestures")
        win.custom_fw_panel.compass.menuRequested.emit(6, QPoint(0, 0))
        self.addCleanup(win._button_menu.close)
        self.assertIn("Gesture", win._button_menu.actions()[0].text())
        win = self.window(EXPERT)
        win.custom_fw_panel.compass.menuRequested.emit(6, QPoint(0, 0))  # one set for all layers: no menu
        self.assertFalse(hasattr(win, "_button_menu"))

    def test_a_dropped_gesture_can_be_undone(self):
        win = self.window(BASIC, layer_gestures=True)
        col = win.model.gesture_cells_col
        before = win.keymap[0][col]
        win.custom_fw_panel.compass.actionDropped.emit(0, 0xA8)
        self.assertEqual(win.device.get_keymap()[0][col], 0xA8)
        win.btn_undo.click()
        self.assertEqual(win.device.get_keymap()[0][col], before)

    def test_layer_tabs_get_the_room_they_need(self):
        win = self.window(BASIC)
        win.resize(3000, 800)  # room for all tabs with any font: the Windows runner's is twice as wide
        win.show()
        for mode in (BASIC, EXPERT):
            win.set_ui_mode(mode)
            self.app.processEvents()
            bar = win.layer_bar
            last = max(i for i in range(bar.count()) if bar.isTabVisible(i))
            self.assertLessEqual(bar.tabRect(last).right(), bar.width(), mode)
            self.assertGreaterEqual(bar.tabRect(0).left(), 0, mode)

    def test_basic_sliders_move_the_expert_settings(self):
        win = self.window(BASIC)
        panel, sp = win.custom_fw_panel, win.basic_pointer
        before = panel.collect_config_from_ui().to_dict()
        for _ in range(3):  # showing a value must never change it
            sp.refresh()
        self.assertEqual(panel.collect_config_from_ui().to_dict(), before)
        spin = sp._dpi_spin()
        sp.pointer.slider.setValue(100)
        self.assertEqual(spin.value(), 4000)
        panel.spn_drag_v.setValue(2.0)
        panel.spn_drag_h.setValue(4.0)
        sp.refresh()
        for x in (30, 90, 60):
            sp.ball.slider.setValue(x)
        self.assertAlmostEqual(panel.spn_drag_h.value(), 2 * panel.spn_drag_v.value(), delta=0.11)
        sp.wheels.slider.setValue(100)
        self.assertEqual(panel.spn_vert_div.value(), 1)
        sp.sniper.slider.setValue(0)
        self.assertEqual(panel.spn_sniper_dpi.value(), panel.spn_sniper_dpi.minimum())
        sp.chk_accel.click()
        self.assertTrue(panel.chk_accel_en.isChecked())
        panel.chk_inv_left.setChecked(True)
        sp.refresh()
        self.assertTrue(sp.chk_left_wheel.isChecked())

    def test_stock_firmware_shows_what_could_be_unlocked(self):
        win = self.window(BASIC, "nano2", custom=False)
        self.assertEqual(self.shown(win), COMMON)
        self.assertEqual(win._nav_items["gestures"].text(), "Gestures · locked")
        self.assertTrue(win.basic_pointer.on_trackball.isHidden())
        self.assertFalse(win.basic_pointer.lock.isHidden())
        self.assertFalse(win._lock_sides["gestures"][0].isHidden())
        self.assertTrue(win.custom_fw_panel.gest_right.isHidden())
        win.set_ui_mode(EXPERT)
        self.assertTrue(win.custom_fw_panel.sections["wheels"].isHidden())  # it has none
        self.assertTrue(all(not bar.isHidden() for bar in win._lock_bars))
        self.assertTrue(win._lock_sides["gestures"][0].isHidden())
        aplus = self.window(BASIC, "aplus", custom=False)
        self.assertEqual(self.shown(aplus), COMMON | {"leds"})
        self.assertFalse(aplus._lock_sides["leds"][0].isHidden())
        nano = self.window(BASIC, "nano2").custom_fw_panel  # its firmware reports no wheels
        nano.attach_client(None, is_supported=True, is_offline=False)  # then a stock A+
        nano.set_model(MODELS_BY_ID["aplus"])
        self.assertTrue(nano.section_on("wheels") and nano.section_on("leds"))

    def test_firmware_window_leads_to_the_installer_only_when_wanted(self):
        win = self.window(BASIC, "nano2", custom=False)
        with mock.patch.object(win, "_open_build_flash_dialog") as install:
            with mock.patch("kloopy.pages.FirmwareInfoDialog.exec", return_value=0):
                win.basic_pointer.lock.btn_more.click()
            install.assert_not_called()
            with mock.patch("kloopy.pages.FirmwareInfoDialog.exec", return_value=1):
                win.basic_pointer.lock.btn_more.click()
            install.assert_called_once()

    def test_first_start_question(self):
        from kloopy.basic_ui import ModeQuestionDialog

        win = self.window()
        with mock.patch.object(ModeQuestionDialog, "exec", lambda d: None):
            win.ask_ui_mode()  # closed without an answer: ask again next time
        self.assertNotIn("mode", win.profile_store.load_ui_state())
        with mock.patch.object(ModeQuestionDialog, "exec", lambda d: d.btn_basic.click()):
            win.ask_ui_mode()
        self.assertEqual((win.ui_mode, win.profile_store.load_ui_state()["mode"]), (BASIC, BASIC))

    def test_the_question_comes_once(self):
        asked = []

        class Win:
            tray_icon = None

            def __init__(self, **_kw):
                pass

            def show(self):
                pass

            def ask_ui_mode(self):
                asked.append(True)

        store = lambda: ProfileStore(base_dir=self.base)  # noqa: E731
        with mock.patch.object(app_module, "ProfileStore", store), \
                mock.patch("PyQt6.QtWidgets.QApplication", mock.Mock()), \
                mock.patch("PyQt6.QtCore.QTimer.singleShot", lambda _ms, f: f()), \
                mock.patch("kloopy.log_pane.setup_file_logging", lambda _d: "log"), \
                mock.patch("sys.excepthook"), \
                mock.patch("kloopy.main_window.MainWindow", Win):
            app_module.main(["--offline"])
            self.assertEqual(len(asked), 1)
            store().update_ui_state(mode=EXPERT)
            app_module.main(["--offline"])
            self.assertEqual(len(asked), 1)

    def test_guide_switch(self):
        win = self.window(BASIC)
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch("kloopy.hud_settings.settings_path", lambda: Path(tmp) / "hud.json"), \
                mock.patch("kloopy.hud_apps.rules_path", lambda: Path(tmp) / "app_layers.json"), \
                mock.patch("kloopy.hud_settings_dialog.guide_running", return_value=False), \
                mock.patch("kloopy.platform_support.has_screen", return_value=True), \
                mock.patch("kloopy.platform_support.start_detached") as start:
            win._set_guide(False)
            self.assertFalse(hud_settings.load_settings().enabled)
            start.assert_not_called()
            win._set_guide(True)
            self.assertTrue(hud_settings.load_settings().enabled)
            start.assert_called_once()


if __name__ == "__main__":
    unittest.main()
