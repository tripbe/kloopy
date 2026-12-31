"""Macros: signs recorded on other keyboards, macros written halfway or not readable, and edits that aren't any."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from tests_support import linux_key_names, qt_app  # noqa: E402
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QMessageBox

from kloopy import macro_editor, macro_presets, platform_support
from kloopy.devices import MODELS_BY_ID
from kloopy.hid_device import HidDeviceError, MockPloopyDevice
from kloopy.macro_editor import MacroEditor
from kloopy.macro_recorder import MacroRecorderButton
from kloopy.macros import MacroError, MacroSlot, MacroStep, summarize
from kloopy.main_window import MainWindow
from kloopy.profiles import ProfileStore

K = Qt.Key
SHIFT, ALTGR, CTRL = (K.Key_Shift, "", 50), (K.Key_AltGr, "", 108), (K.Key_Control, "", 37)


class RecordingTests(unittest.TestCase):
    def setUp(self):
        qt_app()

    def record(self, layout, *events, gap=20):
        """events: ("down"/"up", (Qt key, text, key on the keyboard))"""
        rec = MacroRecorderButton()
        rec.layout = lambda: layout
        steps, self.unknown = [], []
        rec.recorded.connect(steps.extend)
        rec.unknownKeys.connect(self.unknown.extend)
        rec.setChecked(True)
        for i, (kind, (key, text, place)) in enumerate(events):
            rec.feed(kind, int(key), i * gap, text if kind == "down" else "", place)
        rec.setChecked(False)
        return [(s.kind, s.value) for s in steps]

    @staticmethod
    def tap(*key):
        return [("down", key), ("up", key)]

    def test_signs_on_a_german_keyboard(self):
        paren, at, hash_ = (K.Key_ParenLeft, "(", 17), (K.Key_At, "@", 24), (K.Key_NumberSign, "#", 51)
        self.assertEqual(self.record("de", ("down", SHIFT), *self.tap(*paren), ("up", SHIFT)), [("text", "(")])
        self.assertEqual(self.record("de", ("down", ALTGR), *self.tap(*at), ("up", ALTGR)), [("text", "@")])
        self.assertEqual(self.record("de", *self.tap(*hash_)), [("text", "#")])
        self.assertEqual(self.record("de", *self.tap(K.Key_Udiaeresis, "ü", 34)), [("text", "ü")])

    def test_words_with_signs_are_one_text(self):
        a, b, slash = (K.Key_A, "a", 38), (K.Key_B, "b", 56), (K.Key_Slash, "/", 16)
        self.assertEqual(self.record("de", *self.tap(*a), ("down", SHIFT), *self.tap(*slash), ("up", SHIFT),
                                     *self.tap(*b)), [("text", "a/b")])

    def test_shift_let_go_before_the_key(self):
        down, up = (K.Key_Slash, "/", 16), (K.Key_7, "7", 16)
        a = (K.Key_A, "a", 38)
        self.assertEqual(self.record("de", ("down", SHIFT), ("down", down), ("up", SHIFT), ("up", up), *self.tap(*a),
                                     ("down", SHIFT), ("down", down), ("up", up), ("up", SHIFT)), [("text", "/a/")])

    def test_shift_goes_on_after_a_sign(self):
        paren, left = (K.Key_ParenLeft, "(", 17), (K.Key_Left, "", 113)
        self.assertEqual(self.record("de", ("down", SHIFT), *self.tap(*paren), *self.tap(*left), ("up", SHIFT)),
                         [("text", "("), ("down", 0xE1), ("tap", 0x50), ("up", 0xE1)])

    def test_shortcuts_stay_keys(self):
        for mac, ctrl in ((False, 0xE0), (True, 0xE3)):  # Qt calls Cmd "Control" on a Mac
            with self.subTest(mac=mac), mock.patch.object(platform_support, "IS_MACOS", mac):
                self.assertEqual(self.record("de", ("down", CTRL), *self.tap(K.Key_C, "\x03", 54), ("up", CTRL)),
                                 [("down", ctrl), ("tap", 0x06), ("up", ctrl)])
                self.assertEqual(self.record("de", ("down", CTRL), *self.tap(K.Key_Plus, "+", 35), ("up", CTRL))[0],
                                 ("down", ctrl))

    def test_altgr_on_windows_comes_as_ctrl_and_alt(self):
        alt = (K.Key_Alt, "", 108)
        with mock.patch.multiple(platform_support, IS_WINDOWS=True, IS_MACOS=False):
            self.assertEqual(self.record("de", ("down", CTRL), ("down", alt), *self.tap(K.Key_At, "@", 24),
                                         ("up", CTRL), ("up", alt)), [("text", "@")])

    def test_a_us_keyboard_records_as_before(self):
        self.assertEqual(self.record("us", ("down", SHIFT), *self.tap(K.Key_ParenLeft, "(", 18), ("up", SHIFT)),
                         [("down", 0xE1), ("tap", 0x26), ("up", 0xE1)])
        self.assertEqual(self.record("us", *self.tap(K.Key_Udiaeresis, "ü", 34)), [])
        self.assertEqual(self.unknown, ["ü"])

    def test_stopped_while_a_sign_is_held(self):
        self.assertEqual(self.record("de", ("down", SHIFT), ("down", (K.Key_ParenLeft, "(", 17))), [("text", "(")])


class EditorTests(unittest.TestCase):
    def setUp(self):
        qt_app()
        self.dev = MockPloopyDevice(model=MODELS_BY_ID["aplus"])
        self.editor = MacroEditor()
        self.addCleanup(self.editor.deleteLater)

    def show(self, *slots, layout="de"):
        self.editor.default_layout = layout
        self.editor.set_slots(self.dev, [*slots, MacroSlot()], 1000)

    def test_looking_at_a_macro_without_letters_is_no_edit(self):
        self.show(MacroSlot("Enter", [MacroStep("tap", 0x28)]))
        self.editor.select_slot(1)
        self.editor.select_slot(0)
        self.assertFalse(self.editor.is_dirty())
        self.editor.default_layout = "fr"
        self.editor.select_slot(1)
        self.assertFalse(self.editor.is_dirty())

    def test_the_layout_of_added_text_is_kept(self):
        self.show(MacroSlot())
        self.editor.append_steps([MacroStep("text", "ü(")])
        self.assertTrue(self.editor.is_dirty())
        self.assertEqual(self.editor.slots()[0].layout, "de")

    def test_a_recording_stays_in_its_macro(self):
        self.show(MacroSlot(), MacroSlot())
        self.editor.recorder.setChecked(True)
        self.editor.recorder.feed("down", int(K.Key_A), 0, "a", 38)
        self.editor.select_slot(1)
        self.assertFalse(self.editor.recorder.isChecked())
        self.assertEqual([bool(s.steps) for s in self.editor.saved_slots()], [False] * 3)
        self.assertTrue(self.editor._slots[0].steps)
        self.assertFalse(self.editor._slots[1].steps)

    def test_a_program_with_an_umlaut(self):
        self.show(MacroSlot())
        with mock.patch.object(macro_editor, "ask_program", return_value=("Systemüberwachung", "Systemüberwachung")):
            self.editor._add_launch()
        self.assertIn(MacroStep("text", "Systemüberwachung"), self.editor._slots[0].steps)
        with self.assertRaises(MacroError):
            macro_presets.launch_steps("Systemüberwachung", layout="us")

    def test_a_preset_this_keyboard_cant_type_says_so(self):
        self.show(MacroSlot(), layout="fr")
        preset = macro_presets.MacroPreset("Path", "", (("text", "cd ~"),))
        with mock.patch.object(macro_editor.layouts, "cannot_type", return_value=["~"]):
            self.editor.load_preset(preset, confirm=False)
        self.assertIn("~", self.editor.lbl_rec_notice.text())

    def test_a_lone_meta_press_is_shown(self):
        linux_key_names(self)
        meta = [MacroStep("down", 0xE3), MacroStep("up", 0xE3)]
        self.assertIn("Meta", summarize([*meta, MacroStep("text", "cmd")], None))
        self.assertEqual(summarize([meta[0], MacroStep("tap", 0x15), meta[1]], None).count("Meta"), 1)


class WindowTests(unittest.TestCase):
    def setUp(self):
        qt_app()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.warned = []
        patcher = mock.patch.object(QMessageBox, "warning", lambda *a, **_k: self.warned.append(a[2]))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.dev = MockPloopyDevice(model=MODELS_BY_ID["aplus"])
        self.win = MainWindow(device=self.dev, store=ProfileStore(base_dir=Path(tmp.name)))

        def close():
            with mock.patch.object(self.win, "_confirm_unsaved", return_value=True):
                self.win.close()
            self.win.deleteLater()
        self.addCleanup(close)

    def test_macros_written_halfway_are_told_and_can_be_saved_again(self):
        editor = self.win.macro_editor
        self.assertTrue(editor.lbl_half.isHidden())
        self.dev._macro_buf[-1] = 0xFF
        self.win.reconnect_device()
        self.assertFalse(editor.lbl_half.isHidden())
        self.assertTrue(editor.btn_save.isEnabled())
        self.dev._macro_buf[-1] = 0
        self.assertTrue(editor.save_to_device())
        self.assertTrue(editor.lbl_half.isHidden())
        self.assertFalse(editor.btn_save.isEnabled())

    def test_macros_that_cant_be_read(self):
        with mock.patch.object(self.dev, "read_macros_raw", side_effect=HidDeviceError("no answer")):
            self.win.reconnect_device()
            self.assertFalse(self.win.new_macro("steps"))
            self.assertFalse(self.win.edit_macro())
        self.assertEqual(len(self.warned), 2)
        self.assertIn("couldn't be read", self.warned[0])


if __name__ == "__main__":
    unittest.main()
