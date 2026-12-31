"""Choosing the keyboard layout for shortcuts, with a simulated trackball."""

import unittest
from unittest import mock

import safe_env  # noqa: E402,F401  before kloopy
import test_button_test as tb  # noqa: E402  (sets up Qt)

from kloopy import key_layout_choice as kc  # noqa: E402
from kloopy import key_layouts, profiles  # noqa: E402
from kloopy.hid_device import HidDeviceError  # noqa: E402
from kloopy.keyboard_layouts import US  # noqa: E402
from kloopy.plain_text import QMessageBox  # noqa: E402
from kloopy.settings_page import SettingsPage  # noqa: E402

UNDO, REDO, COPY = 0x011D, 0x011C, 0x0106  # Ctrl+Z, Ctrl+Y, Ctrl+C on a US keyboard
SERIAL = "E660SERIALa"


class ChoiceTests(tb.ButtonTestCase):
    def setUp(self):
        super().setUp()
        self.patch(mock.patch.object(profiles, "default_config_dir", lambda: self.tmp))
        self.patch(mock.patch.object(kc, "detect", lambda: "de"))
        self.patch(mock.patch.object(self.win, "_look_up_serial", lambda: SERIAL))
        self.warned = []
        self.patch(mock.patch.object(QMessageBox, "warning", lambda _p, _t, text, *a, **k: self.warned.append(text)))
        self.asked, self.answer = [], kc.KEEP
        self.patch_exec()
        self.main.set_keycode(0, 2, UNDO)
        self.main.set_keycode(0, 3, COPY)
        self.win.reconnect_device()
        cfg = self.win.custom_fw_panel.client.read_all()
        cfg.gestures.keycodes[0] = UNDO
        cfg.taphold[1].hold = UNDO
        self.win.custom_fw_panel.client.write_all(cfg, save=True)
        self.win.reconnect_device()
        self.before = self.raw()

    def patch_exec(self):
        """exec() of the question, with the answer of the test."""
        test = self

        def run(dlg):
            test.asked.append([[dlg.table.item(y, x).text() for x in range(3)] for y in range(dlg.table.rowCount())])
            dlg.rb_leave.setChecked(test.answer == kc.LEAVE)
            return test.answer is not None

        self.patch(mock.patch.object(kc.KeyLayoutDialog, "exec", run))

    def raw(self):
        """What the trackball holds: button map, gesture, Tap / Hold."""
        was, self.main.key_layout = self.main.key_layout, US
        try:
            cfg = self.win.custom_fw_panel.client.read_all()
            return self.main.get_keymap(), cfg.to_dict()
        finally:
            self.main.key_layout = was

    def keys(self):
        keymap, cfg = self.raw()
        return keymap[0][2], keymap[0][3], cfg["gestures"]["keycodes"][0], cfg["taphold"][1]["hold"]

    def shown(self):
        cfg = self.win.custom_fw_panel.cfg
        return self.win.keymap[0][2], self.win.keymap[0][3], cfg.gestures.keycodes[0], cfg.taphold[1].hold

    def choose(self, key, answer=kc.KEEP):
        self.answer = answer
        return self.win.choose_key_layout(key)

    def test_same_shortcuts(self):
        self.assertTrue(self.choose("de"))
        self.assertEqual(self.keys(), (REDO, COPY, REDO, REDO))
        self.assertEqual(self.shown(), (UNDO, COPY, UNDO, UNDO))
        self.assertEqual((key_layouts.get(SERIAL), self.main.key_layout), ("de", "de"))
        rows = {r[0]: r[1:] for r in self.asked[0]}
        self.assertEqual(rows["Button 3"], ["Undo (Ctrl+Z)", "Redo (Ctrl+Y)"])
        self.assertNotIn("Button 4", rows)
        self.assertTrue(list((self.tmp / "s").rglob("*pre_keyboard_layout*")))
        self.win._undo()
        self.assertEqual(self.raw(), self.before)
        self.assertEqual((key_layouts.get(SERIAL), self.main.key_layout), (US, US))
        self.assertEqual(self.shown(), (UNDO, COPY, UNDO, UNDO))
        self.assertEqual(self.warned, [])

    def test_trackball_stays(self):
        self.assertTrue(self.choose("de", kc.LEAVE))
        self.assertEqual(self.raw(), self.before)
        self.assertEqual(self.shown(), (REDO, COPY, REDO, REDO))
        self.win._undo()
        self.assertEqual(self.raw(), self.before)
        self.assertEqual((self.shown(), key_layouts.get(SERIAL)), ((UNDO, COPY, UNDO, UNDO), US))

    def test_an_older_step_is_undone_with_its_own_layout(self):
        self.win._write_single_keycode(0, 2, REDO)
        for how in (kc.KEEP, kc.LEAVE):
            self.choose("de", how)
            self.win._undo()
        self.win._undo()
        self.assertEqual(self.raw(), self.before)

    def test_cancel(self):
        self.assertFalse(self.choose("de", None))
        self.assertEqual((self.raw(), key_layouts.get(SERIAL), self.main.key_layout), (self.before, US, US))

    def test_nothing_to_ask(self):
        with mock.patch.object(key_layouts, "changes", return_value=[]):
            self.assertTrue(self.choose("de"))
        self.assertEqual(self.asked, [])
        self.assertEqual((self.raw(), key_layouts.get(SERIAL)), (self.before, "de"))

    def fail(self, times):
        """The settings can't be written, after the button map was."""
        client, left = self.win.custom_fw_panel.client, [times]
        real = type(client).write_all

        def write(this, *a, **k):
            if left[0]:
                left[0] -= 1
                raise HidDeviceError("cable")
            return real(this, *a, **k)

        self.patch(mock.patch.object(type(client), "write_all", write))

    def test_writing_fails_halfway(self):
        self.fail(1)
        steps = len(self.win._undo_stack)
        self.assertFalse(self.choose("de"))
        self.assertEqual((self.raw(), key_layouts.get(SERIAL), self.main.key_layout), (self.before, US, US))
        self.assertIn("as they were before", self.warned[0])
        self.assertEqual(len(self.win._undo_stack), steps)

    def test_and_the_way_back_too(self):
        self.fail(2)
        self.assertFalse(self.choose("de"))
        self.assertEqual((key_layouts.get(SERIAL), self.main.key_layout), (US, US))
        self.assertIn("pre_keyboard_layout", self.warned[0])
        self.assertNotIn(SERIAL, self.warned[0])

    def test_not_stored_by_the_trackball(self):
        with mock.patch.object(self.main, "set_keymap", lambda _k: None):
            self.assertFalse(self.choose("de"))
        self.assertEqual((self.raw(), key_layouts.get(SERIAL)), (self.before, US))

    def test_a_failed_undo_can_be_tried_again(self):
        self.choose("de")
        self.fail(1)
        self.win._undo()
        self.assertEqual(self.keys(), (REDO, COPY, REDO, REDO))
        self.assertEqual(key_layouts.get(SERIAL), "de")
        self.win._undo()
        self.assertEqual(self.raw(), self.before)

    def test_unsaved_changes_come_first(self):
        self.win.set_saving_mode("on_save")
        self.win._write_single_keycode(0, 4, UNDO)
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Cancel):
            self.assertFalse(self.choose("de"))
        self.assertEqual(self.raw(), self.before)
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Save):
            self.assertTrue(self.choose("de"))
        self.assertEqual(self.raw()[0][0][4], REDO)

    def test_settings_window(self):
        for mode in ("basic", "expert"):
            self.win.set_ui_mode(mode)
            dlg = SettingsPage(self.win)
            self.addCleanup(dlg.deleteLater)
            box = dlg.key_layout
            self.assertTrue(box.combo.isEnabled())
            self.assertEqual((box.combo.currentText(), box.combo.currentData()), ("US", US))
            self.assertIn("German (this computer)", [box.combo.itemText(i) for i in range(box.combo.count())])
        self.assertIn("seems to use “German”", box.lbl.text())
        self.answer = None
        box.combo.setCurrentIndex(box.combo.findData("de"))
        box.combo.activated.emit(box.combo.currentIndex())
        self.assertEqual(box.combo.currentData(), US)  # cancelled
        self.answer = kc.KEEP
        box.combo.setCurrentIndex(box.combo.findData("de"))
        box.combo.activated.emit(box.combo.currentIndex())
        self.assertEqual((box.combo.currentData(), self.main.key_layout), ("de", "de"))
        self.assertNotIn("seems to use", box.lbl.text())

    def test_why_not(self):
        self.assertEqual(self.win.key_layout_problem(), "")
        self.win._serial = ""
        self.assertIn("no serial number", self.win.key_layout_problem())
        dlg = SettingsPage(self.win)
        self.addCleanup(dlg.deleteLater)
        self.assertFalse(dlg.key_layout.combo.isEnabled())
        self.assertIn("no serial number", dlg.key_layout.lbl.text())
        with mock.patch.object(self.win, "_real_device", return_value=None):
            self.assertIn("Connect a trackball", self.win.key_layout_problem())
        self.win._preview = object()
        self.assertIn("preview", self.win.key_layout_problem())
        self.assertFalse(self.win.choose_key_layout("de"))
        self.win._preview = None

    def test_new_macros(self):
        editor = self.win.macro_editor
        self.assertEqual(editor.default_layout, "de")  # this computer's
        self.choose("fr")
        self.assertEqual(editor.default_layout, "fr")
        editor.default_layout = "de"
        editor.layoutChosen.emit("de")
        self.choose(US)
        self.assertEqual(editor.default_layout, "de")  # chosen there


if __name__ == "__main__":
    unittest.main()
