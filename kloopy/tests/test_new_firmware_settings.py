"""Vertical speed, averaging and the texts for buttons: the controls for what the 0.8.9 firmware brought."""

import unittest
from unittest import mock

import safe_env  # noqa: E402,F401  before kloopy
import test_preview_mode as base
from PyQt6.QtWidgets import QMessageBox
from tests_support import linux_key_names

from kloopy import button_messages as bm, guide_start, hud_settings
from kloopy.custom_channel import BUTTON_DOUBLE_TAP, BUTTON_HOLD, BUTTON_PRESS, BUTTON_TAP
from kloopy.layer_transfer import TAPHOLD_MIN
from kloopy.message_row import choices_for

COPY, KC_A = 0x0106, 4


class NewSettingsTests(unittest.TestCase):
    setUpClass = base.PreviewTests.__dict__["setUpClass"]
    answer, close_window, open = (base.PreviewTests.__dict__[n] for n in ("answer", "close_window", "open"))

    def setUp(self):
        base.PreviewTests.setUp(self)
        linux_key_names(self)
        for p in (mock.patch.object(guide_start, "settle"), mock.patch.object(hud_settings, "settings_path",
                                                                             lambda *a: self.tmp / "hud.json")):
            p.start()
            self.addCleanup(p.stop)
        self.panel, self.box = self.win.custom_fw_panel, self.win.picker.message_box
        self.win.show()

    def older(self, **kw):
        for name in kw:
            setattr(self.live, name, kw[name])
        self.win.reconnect_device()

    def stored(self):
        return bm.load("aplus", self.win._names_of, self.store.base_dir)

    # ---- the pointer page ----
    def test_they_reach_the_trackball(self):
        self.win.set_ui_mode("expert")
        self.win.show_page("pointer")
        p = self.panel
        self.assertEqual((p.spn_vertical.value(), p.spn_acc_smooth.text()), (100, "off"))
        self.assertTrue(p.spn_vertical.isVisibleTo(self.win) and p.spn_acc_smooth.isVisibleTo(self.win))
        self.assertTrue(p.lbl_vertical.isVisibleTo(self.win))
        p.chk_accel_en.setChecked(False)
        self.assertFalse(p.spn_acc_smooth.isEnabled())
        p.chk_accel_en.setChecked(True)
        self.assertTrue(p.spn_acc_smooth.isEnabled())
        p.spn_vertical.setValue(70)
        p.spn_acc_smooth.setValue(12)
        self.win._settle_settings()
        e = p.client.read_all().extras
        self.assertEqual((e.vertical_pct, e.accel_smooth_ms), (70, 12))
        self.win.set_ui_mode("basic")
        self.win.show_page("pointer")
        for text in ("vertical speed (70 %)", "averaged acceleration (12 ms)"):
            self.assertIn(text, self.win.lbl_expert_note.text())

    def test_older_firmware_keeps_the_values(self):
        self.win.set_ui_mode("expert")
        self.older(pointer_extras=False)
        self.win.show_page("pointer")
        p = self.panel
        self.assertFalse(p.spn_vertical.isVisibleTo(self.win) or p.spn_acc_smooth.isVisibleTo(self.win))
        p.cfg.extras.vertical_pct, p.cfg.extras.accel_smooth_ms = 60, 9
        e = p.collect_config_from_ui().extras
        self.assertEqual((e.vertical_pct, e.accel_smooth_ms), (60, 9))

    # ---- the texts ----
    def select(self, col, code=None, layer=0):
        if code is not None:
            self.win._write_single_keycode(layer, col, code)
        self.win.show_page("buttons")
        self.win._on_button_selected(col)
        self.win.show_page("buttons")

    def test_a_text_for_a_button(self):
        for mode in ("basic", "expert"):
            self.win.set_ui_mode(mode)
            self.select(2, COPY)
            line = self.box.lines[BUTTON_PRESS]
            self.assertTrue(line.isVisible())
            self.assertFalse(line.chk.isChecked() or line.edit.isEnabled())
            line.chk.click()
            self.assertEqual(self.stored(), {0: {(2, BUTTON_PRESS): "Copy"}})
            line.edit.selectAll()
            line.edit.insert("Got it")
            self.win._refresh_canvas_and_summary()  # doesn't take away what is being typed
            self.assertEqual(line.edit.text(), "Got it")
            self.select(3)  # clicked before Enter
            self.assertEqual(self.stored(), {0: {(2, BUTTON_PRESS): "Got it"}})
            self.assertFalse(line.chk.isChecked())
            self.select(2)
            line.chk.click()
            self.assertEqual(self.stored(), {})

    def test_only_for_buttons(self):
        self.select(2, COPY)
        self.assertTrue(self.box.isVisible())
        self.select(2, 0)
        self.assertFalse(self.box.isVisible())
        self.select(6, COPY)
        self.assertTrue(self.box.isVisible())  # pressing the wheel
        with mock.patch.object(self.win, "wheel_target", return_value="cw"):
            self.win._show_message_box()
        self.assertFalse(self.box.isVisible())
        self.select(2, COPY)
        self.win.show_page("gestures")
        self.assertFalse(self.box.isVisible())
        self.older(button_events=False)
        self.select(2)
        self.assertFalse(self.box.isVisible())

    def test_one_text_for_each_action(self):
        slot = self.panel.cfg.taphold[0]
        slot.tap, slot.hold, slot.double_tap, slot.tap_hold = KC_A, COPY, 0, 0
        slots = self.panel.cfg.taphold
        self.assertEqual(choices_for(TAPHOLD_MIN, "", slots), [(BUTTON_TAP, "A"), (BUTTON_HOLD, "Copy")])
        slot.double_tap = COPY
        self.assertEqual([w for w, _n in choices_for(TAPHOLD_MIN, "", slots)], [BUTTON_TAP, BUTTON_HOLD, BUTTON_DOUBLE_TAP])
        self.assertEqual([w for w, _n in choices_for(0x2104, "x", slots)], [BUTTON_TAP, BUTTON_HOLD])
        self.assertEqual(choices_for(1, "", slots), [])
        self.select(2, TAPHOLD_MIN)
        self.assertTrue(self.box.lines[BUTTON_HOLD].isVisible())
        self.box.lines[BUTTON_HOLD].chk.click()
        self.assertEqual(self.stored(), {0: {(2, BUTTON_HOLD): "Copy"}})

    def test_it_says_when_the_guide_is_off(self):
        self.select(2, COPY)
        self.assertFalse(self.box.lbl_guide.isVisible())  # nothing to show yet
        self.box.lines[BUTTON_PRESS].chk.click()
        self.assertTrue(self.box.lbl_guide.isVisible())
        self.box.lbl_guide.linkActivated.emit("on")
        self.assertTrue(guide_start.guide_chosen())
        self.assertFalse(self.box.lbl_guide.isVisible())

    def test_layers_take_their_texts_along(self):
        self.win.layer_combo.setCurrentIndex(3)
        self.select(2, COPY, 3)
        self.box.lines[BUTTON_PRESS].chk.click()
        with mock.patch.object(QMessageBox, "question", return_value=base.YES):
            self.win._move_layer(3, 2)
        self.assertEqual(self.stored(), {2: {(2, BUTTON_PRESS): "Copy"}})
        self.win._undo()
        self.assertEqual(self.stored(), {3: {(2, BUTTON_PRESS): "Copy"}})

    def test_a_preview_leaves_them_alone(self):
        self.select(2, COPY)
        self.box.lines[BUTTON_PRESS].chk.click()
        self.open(base.layer_file())
        self.assertFalse(self.box.isVisible())
        self.answers = [base.YES]
        self.assertTrue(self.win.commit_preview())
        self.assertEqual(self.stored(), {0: {(2, BUTTON_PRESS): "Copy"}})


if __name__ == "__main__":
    unittest.main()
