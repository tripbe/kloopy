"""Keys are shown as on the keyboard chosen for the trackball; what they mean and what is stored stays (DECISIONS 22)."""

import tempfile
import unittest
from pathlib import Path

from PyQt6.QtCore import Qt
import safe_env  # noqa: E402,F401  before kloopy
from tests_support import linux_key_names, qt_app

from kloopy import keyboard_layouts as kl
from kloopy import keycodes as kc, platform_support
from kloopy.devices import MODEL_APLUS
from kloopy.hid_device import MockPloopyDevice
from kloopy.key_dialog import KeyDialog
from kloopy.keyboard_view import KeyboardView
from kloopy.macros import MacroSlot, MacroStep, describe_macro
from kloopy.main_window import MainWindow
from kloopy.profiles import ProfileStore


class SignTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(kl.show_signs, kl.US)
        linux_key_names(self)

    def names(self, layout, *codes):
        with kl.signs_of(layout):
            return [kc.describe_keycode(c) for c in codes]

    def test_us_is_as_before(self):
        self.assertEqual(kl.key_signs("us"), {})
        self.assertEqual(self.names("us", 0x33, 0x64, 0x12E),
                         [";", "Extra key next to left Shift", "Zoom In (Ctrl+=)"])

    def test_what_the_key_types(self):
        self.assertEqual(self.names("de", 0x33, 0x2F, 0x30, 0x64, 0x1D), ["Ö", "Ü", "ß", "<", "Z"])
        self.assertEqual(self.names("fr", 0x2F, 0x34), ["^", "ù"])  # a dead key is shown too
        self.assertEqual(self.names("ch", 0x33), ["ö"])  # Shift gives é there, so no capital
        self.assertEqual(self.names("fr", 0x1F, 0x11F), ["é (key 2)", "Ctrl+2"])

    def test_every_key_has_a_sign_everywhere(self):
        for key, lay in kl.LAYOUTS.items():
            signs = kl.key_signs(key)
            for code in kl._HID:
                sign = lay.plain[kl._HID.index(kl.stored_code(code, key))]
                with self.subTest(layout=key, code=hex(code)):
                    self.assertFalse(sign == " " and code not in signs)
                    self.assertNotIn(" ", signs.get(code, ""))

    def test_shortcuts_keep_their_meaning(self):
        for layout in ("de", "fr", "br"):
            self.assertEqual(self.names(layout, 0x11D), ["Undo (Ctrl+Z)"])
        self.assertEqual(self.names("de", 0x12E, 0x4133), ["Zoom In (Ctrl++)", "Hold L1 / Tap Ö"])

    def test_a_shown_shortcut_can_be_typed_again(self):
        for key in kl.LAYOUTS:
            with kl.signs_of(key):
                for code in (*kl._HID, kl.ISO_KEY):
                    for mods in (0x100, 0xC00):
                        text = kc.format_human_shortcut(mods | code)
                        if text is not None:
                            with self.subTest(layout=key, text=text):
                                self.assertEqual(kc.parse_keycode(text), mods | code)

    def test_a_macro_is_shown_for_its_own_layout(self):
        slot = MacroSlot("", [MacroStep("tap", 0x33)], "de")
        self.assertIn("Ö", describe_macro(slot))
        self.assertIn(";", describe_macro(MacroSlot("", [MacroStep("tap", 0x33)])))
        self.assertEqual(kc.key_signs_shown(), {})


class MacTests(unittest.TestCase):
    def test_option_and_cmd(self):
        from unittest import mock

        codes = (0xE2, 0xE7, 0x0C06, 0x2C04)
        with mock.patch.object(kc, "_IS_WINDOWS", False), mock.patch.object(kc, "_IS_MACOS", False):
            self.assertEqual([kc.describe_keycode(c) for c in codes],
                             ["Left Alt", "Right Meta", "Alt+Meta+C", "Hold Alt+Meta / Tap A"])
        with mock.patch.multiple(kc, _IS_WINDOWS=False, _IS_MACOS=True):
            self.assertEqual([kc.describe_keycode(c) for c in codes],
                             ["Left Option", "Right Cmd", "Option+Cmd+C", "Hold Option+Cmd / Tap A"])
            self.assertEqual(kc.format_human_shortcut(0x0C06), "Cmd+Option+C")
            for code in (0x0C06, 0x1C06, 0x1406, 0x1806):
                self.assertEqual(kc.parse_keycode(kc.format_human_shortcut(code)), code)
            self.assertEqual(kc.format_keycode(0x0C06), "LAG(KC_C)")


class KeyboardTests(unittest.TestCase):
    def setUp(self):
        self.app = qt_app()
        self.view = KeyboardView()

    def rows(self):
        out = {}
        for k in self.view.keys():
            if k.x < 15:
                out.setdefault(k.y, []).append((k.x, k))
        return {y: [k for _x, k in sorted(keys, key=lambda p: p[0])] for y, keys in out.items()}

    def test_german(self):
        us = list(self.view.keys())
        self.view.set_layout_key("de")
        rows = self.rows()
        self.assertEqual("".join(k.label for k in rows[2.5][1:]), "QWERTZUIOPÜ+#")
        shift, extra, first = rows[4.5][:3]
        self.assertEqual((shift.w, extra.label, extra.code, first.label), (1.25, "<", 0x64, "Y"))
        self.assertEqual({k.code for k in self.view.keys()}, {k.code for k in us} | {0x64})
        for k in self.view.keys():  # a click gives the key that is there
            if k.code in kl._HID:
                self.assertEqual(k.code == 0x33, k.label == "Ö")
        self.view.set_layout_key("us")
        self.assertEqual(self.view.keys(), us)

    def test_mac_has_the_two_keys_where_they_are_on_a_mac(self):
        self.view.set_layout_key("de-mac")
        rows = self.rows()
        self.assertEqual((rows[1.5][0].label, rows[1.5][0].code), ("^", 0x64))
        self.assertEqual((rows[4.5][1].label, rows[4.5][1].code), ("<", 0x35))


class WindowTests(unittest.TestCase):
    def setUp(self):
        self.app = qt_app()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(kl.show_signs, kl.US)
        self.device = MockPloopyDevice(model=MODEL_APLUS)
        self.device.key_layout = "de"
        self.device.set_keycode(0, 0, 0x33)
        self.win = MainWindow(device=self.device, store=ProfileStore(base_dir=Path(tmp.name)))
        self.addCleanup(self.win.close)

    def test_the_window(self):
        self.assertEqual(self.win.keymap[0][0], 0x33)
        self.assertEqual(self.device._keymap[0][0], kl.stored_code(0x33, "de"))
        self.assertIn("Ö", self.win._button_tooltip(0))
        self.assertEqual(self.win.picker.keyboard.view.layout_key, "de")
        labels = {a.code: a.label for a in self.win.picker.catalog()}
        zoom, name = (0x82E, "Zoom In (Cmd++)") if platform_support.IS_MACOS else (0x12E, "Zoom In (Ctrl++)")
        self.assertEqual((labels[0x33], labels[0x64], labels[zoom]), ("Ö", "<", name))
        for combo in (self.win.builder_key_combo, self.win.picker.layer_form.cmb_tap, self.win.picker.modtap_form.cmb_tap):
            self.assertEqual(combo.itemText(combo.findData(0x33)), "Ö")

    def test_back_to_us(self):
        self.device.key_layout = "us"
        self.win.reconnect_device()
        self.assertEqual(kc.describe_keycode(0x33), ";")
        self.assertEqual(self.win.picker.keyboard.view.layout_key, "us")
        self.assertEqual(self.win.builder_key_combo.findData(0x64), -1)

    def found(self, text):
        self.win.picker.search.setText(text)
        lst = self.win.picker.list
        return [(lst.item(i).text(), lst.item(i).data(Qt.ItemDataRole.UserRole)) for i in range(lst.count())]

    def test_search_by_the_sign(self):
        self.win.set_ui_mode("expert")
        for sign, code in (("ö", 0x33), ("Ö", 0x33), ("ß", 0x30), ("<", 0x64), ("#", 0x31)):
            self.assertEqual(self.found(sign)[0][1], code, sign)
        self.assertEqual([c for _t, c in self.found("?")][:1], [0x0230])  # Shift+ß
        for sign in "@€":
            self.assertEqual(self.found(sign), [(f"Type “{sign}” with a macro…", None)])
        asked = []
        self.win.picker.macroTextRequested.disconnect()
        self.win.picker.macroTextRequested.connect(asked.append)
        self.win.picker.search.returnPressed.emit()
        self.assertEqual(asked, ["€"])
        self.assertEqual(self.found("ł")[0][1], None)
        self.assertNotIn("macro", self.found("ł")[0][0])

    def test_a_macro_for_a_sign(self):
        from unittest import mock

        from kloopy import macro_dialogs

        def run(dlg):
            self.assertEqual((dlg.edt_text.toPlainText(), dlg.layout_key), ("@", "de"))
            dlg._save(False)
            return True

        self.win._on_button_selected(2)
        with mock.patch.object(macro_dialogs.TextMacroDialog, "exec", run):
            self.assertTrue(self.win.new_sign_macro("@"))
        self.assertEqual(self.win.keymap[0][2], kc.QK_MACRO)
        self.assertEqual(self.win.macro_editor.saved_slots()[0].layout, "de")

    def test_the_line_below_the_keyboard(self):
        line = self.win.picker.keyboard.lbl_layout
        self.assertTrue(line.text().startswith("Layout for shortcuts: German ·"))
        line.linkActivated.emit("layout")
        self.assertEqual(self.win.page, "settings")

    def test_a_layout_kloopy_does_not_know(self):
        from unittest import mock

        from kloopy import key_layout_choice as choice

        with mock.patch.object(choice, "detect", lambda: None), \
                mock.patch.object(choice, "computer_layout", lambda: (None, "cz(qwerty)")), \
                mock.patch.object(self.win, "key_layout_problem", lambda: ""):
            box = choice.KeyLayoutBox(self.win)
            text = box.lbl.text()
        self.assertIn("“cz(qwerty)”, which Kloopy doesn't know", text)

    def test_keys_for_a_macro(self):
        dlg = KeyDialog(self.win, layout="fr")
        self.addCleanup(dlg.deleteLater)
        self.assertEqual(dlg.picker.keyboard.view.layout_key, "fr")


if __name__ == "__main__":
    unittest.main()
