"""Text for other keyboard layouts: stored as key positions, shown as it will appear."""

import os
import random
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import safe_env  # noqa: E402,F401  before kloopy
from tests_support import qt_app, real_detect_layout

from kloopy import keyboard_layouts as kl
from kloopy import macro_editor as me
from kloopy.devices import MODEL_APLUS
from kloopy.hid_device import MockPloopyDevice
from kloopy.macros import MacroError, MacroSlot, MacroStep, decode_macro, encode_macro, macro_title
from kloopy.main_window import MainWindow
from kloopy.profiles import ProfileStore

ASCII = "".join(map(chr, range(32, 127)))


def text(value):
    return [MacroStep("text", value)]


def stored(value, key):
    return encode_macro(kl.to_stored(text(value), key))


class LayoutTests(unittest.TestCase):
    def test_tables_are_complete(self):
        for lay in kl.LAYOUTS.values():
            self.assertEqual((len(lay.plain), len(lay.shift)), (47, 47), lay.key)
            missing = {"fr": "`~", "it": "`~", "es": "~", "pl": "~"}.get(lay.key, "")
            self.assertEqual("".join(kl.cannot_type(ASCII, lay.key)), missing, lay.key)
        self.assertEqual(kl.cannot_type("äöüÄÖÜß€§°²³µ", "de"), [])

    def test_us_changes_nothing(self):
        self.assertEqual(stored(ASCII, "us"), ASCII.encode())

    def test_german(self):
        self.assertEqual(stored("Hello from Kloopy!", "de"), b"Hello from Kloopz!")
        self.assertEqual(stored("Grüße (z)", "de"), b"Gr[-e *y(")
        self.assertEqual(stored("a@b", "de"), b"a\x01\x02\xe6\x01\x01\x14\x01\x03\xe6b")
        self.assertEqual(stored("<>", "de"), b"\x01\x01\x64\x01\x02\xe1\x01\x01\x64\x01\x03\xe1")
        self.assertEqual(stored("^", "de"), b"` ")  # a dead key, then a space

    def test_there_and_back(self):
        rnd = random.Random(1)
        for key, lay in kl.LAYOUTS.items():
            chars = [c for c in lay.plain + lay.shift + lay.iso + "".join(lay.altgr) + "".join(lay.altgr_shift) + "\n\t"]
            for _ in range(300):
                typed = "".join(rnd.choices(chars, k=rnd.randint(1, 12)))
                steps = [MacroStep("tap", 0x28), *text(typed), MacroStep("delay", 100)]
                back = kl.to_typed(decode_macro(encode_macro(kl.to_stored(steps, key))), key)
                self.assertEqual(back, steps, (key, typed))

    def test_keys_stay_keys(self):
        steps = [MacroStep("down", 0xE0), MacroStep("tap", 0x06), MacroStep("up", 0xE0)]
        self.assertEqual(kl.to_typed(steps, "de"), steps)
        self.assertEqual(kl.to_stored(steps, "de"), steps)

    def test_shortcuts_mean_the_letter(self):
        def pressed(code, key):
            return kl.to_stored([MacroStep("tap", code)], key)[0].value

        self.assertEqual([pressed(c, "de") for c in (0x1D, 0x1C, 0x2D, 0x2E, 0x36, 0x1E)],  # z y - + , 1
                         [0x1C, 0x1D, 0x38, 0x30, 0x36, 0x1E])
        self.assertEqual([pressed(c, "fr") for c in (0x04, 0x14, 0x1A, 0x1D, 0x10, 0x36, 0x33)],  # a q w z m , ;
                         [0x14, 0x04, 0x1D, 0x1A, 0x33, 0x10, 0x36])
        for key in kl.LAYOUTS:
            self.assertEqual([pressed(c, key) for c in range(0x1E, 0x28)], list(range(0x1E, 0x28)), key)  # digits
            self.assertEqual(pressed(0x15, key), 0x15, key)  # Win+R, which opens programs
            steps = [MacroStep("tap", c) for c in range(0x04, 0xE8)]
            stored_steps = kl.to_stored(steps, key)
            self.assertEqual(len({s.value for s in stored_steps}), len(steps), key)  # no two on one key
            self.assertEqual(kl.to_typed(steps, "us"), steps)
            for step in (s for s in steps if s.value != kl.ISO_KEY):  # that one is shown as its character
                chord = [MacroStep("down", 0xE0), step, MacroStep("up", 0xE0)]
                self.assertEqual(kl.to_typed(kl.to_stored(chord, key), key), chord, (key, step))

    def test_converting_goes_by_the_meaning(self):
        from kloopy.convert_system import CONVERTED, LINUX, MACOS, convert_macro

        def undo(mod):
            return [MacroStep("down", mod), MacroStep("tap", 0x1D), MacroStep("up", mod)]

        new, status, _reason, _program = convert_macro(kl.stored_slot(MacroSlot("", undo(0xE0), "de")), LINUX, MACOS)
        self.assertEqual((status, new.layout, new.steps[1].value), (CONVERTED, "de", 0x1C))
        self.assertEqual(kl.typed_slot(new).steps, undo(0xE3))

    def test_what_cannot_be_shown_unchanged(self):
        self.assertIsNone(kl.to_typed(text("`a"), "de"))  # ^ and a: an â, which has no key of its own

    def test_no_key_for_it(self):
        with self.assertRaisesRegex(MacroError, "German keyboard has no key for: é"):
            kl.to_stored(text("Café"), "de")

    def test_unknown_layout(self):
        self.assertEqual([kl.known(k) for k in ("de", "xx", None, 5)], ["de", "us", "us", "us"])

    def test_a_slot_in_a_profile(self):
        slot = kl.stored_slot(MacroSlot("", text("Kloopy"), "de"))
        data = slot.to_dict()
        self.assertEqual((data["layout"], data["steps"][0]["value"]), ("de", "Kloopz"))  # older versions play it right
        self.assertEqual(macro_title(0, MacroSlot.from_dict(data)), "“Kloopy”")
        self.assertNotIn("layout", MacroSlot("", text("a")).to_dict())
        self.assertEqual(MacroSlot.from_dict({**data, "layout": "xx"}).layout, "us")


class DetectTests(unittest.TestCase):
    def test_kde(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(sys, "platform", "linux"), \
                mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": tmp}):
            for layouts, variants, want in (("us,at", "altgr-weur,nodeadkeys", "us"), ("at,us", "nodeadkeys,", "de-nodead"),
                                            ("de", "", "de"), ("fr", "", "fr"), ("de", "neo", None), ("us", "dvorak", None),
                                            ("pl", "", "pl"), ("cz", "", None)):
                Path(tmp, "kxkbrc").write_text(f"[Layout]\nLayoutList={layouts}\nUse=true\nVariantList={variants}\n")
                self.assertEqual(real_detect_layout(), want, (layouts, variants))
            self.assertEqual(kl.computer_layout(), (None, "cz"))

    def test_windows_and_mac(self):
        import ctypes

        windll = mock.Mock()
        with mock.patch.object(sys, "platform", "win32"), mock.patch.object(ctypes, "windll", windll, create=True):
            for hkl, want in ((0x04070409, "de"), (0x04090407, "us"), (0x0809_0809, "gb"), (-0x0FFDFBF7, None)):
                windll.user32.GetKeyboardLayout.return_value = hkl
                self.assertEqual(real_detect_layout(), want)
        for name, want in (("", None), ("German", "de-mac"), ("Klingon", None)):
            with mock.patch.object(sys, "platform", "darwin"), mock.patch.object(kl, "_mac_active", lambda: name):
                self.assertEqual(real_detect_layout(), want)


class PageTests(unittest.TestCase):
    def setUp(self):
        self.app = qt_app()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = ProfileStore(base_dir=Path(tmp.name))
        self.dev = MockPloopyDevice(model=MODEL_APLUS)
        self.win = MainWindow(device=self.dev, store=self.store)
        self.ed = self.win.macro_editor
        self.addCleanup(lambda: (self.ed.revert(), self.win.close()))

    def choose(self, key):
        self.ed.cmb_layout.setCurrentIndex(self.ed.cmb_layout.findData(key))
        self.ed.cmb_layout.activated.emit(self.ed.cmb_layout.currentIndex())

    def held(self):
        return decode_macro(bytes(self.dev._macro_buf).split(b"\0")[0])

    def test_from_the_page_to_the_trackball_and_back(self):
        self.ed.append_steps(text("Kloopy"))
        self.assertTrue(self.ed.save_to_device())
        self.assertEqual(self.held(), text("Kloopy"))
        self.choose("de")
        self.assertTrue(self.ed.is_dirty())
        self.assertTrue(self.ed.save_to_device())
        self.assertEqual(self.held(), text("Kloopz"))
        self.win.reconnect_device()
        self.assertIn("Kloopy", self.ed.step_list.item(0).text())
        self.assertEqual(self.ed.cmb_layout.currentData(), "de")
        self.assertFalse(self.ed.is_dirty())
        self.assertIn("Kloopy", self.win._macro_detail(0x7700))
        self.assertEqual(self.win._full_profile("x").macros[0].layout, "de")

    def test_the_choice_is_suggested_for_the_next_macro(self):
        self.choose("de")
        self.ed.select_slot(3)
        self.assertEqual(self.ed.cmb_layout.currentData(), "de")
        self.assertFalse(self.ed.is_dirty())
        self.assertEqual(self.store.load_ui_state()["macro_layout"], "de")

    def test_a_recorded_shortcut(self):
        undo = [MacroStep("down", 0xE0), MacroStep("tap", 0x1D), MacroStep("up", 0xE0)]
        self.choose("de")
        self.ed._on_recorded(undo)
        self.assertTrue(self.ed.save_to_device())
        self.assertEqual(self.held()[1], MacroStep("tap", 0x1C))
        self.win.reconnect_device()
        self.assertEqual(self.ed._slots[0].steps, undo)  # still shown as Ctrl+Z

    def test_looking_at_an_older_macro_does_not_change_it(self):
        undo = [MacroStep("down", 0xE0), MacroStep("tap", 0x1D), MacroStep("up", 0xE0)]
        self.ed.append_steps(undo)
        self.ed.save_to_device()
        self.ed.select_slot(3)
        self.choose("de")
        self.ed.select_slot(0)
        self.assertEqual(self.ed.cmb_layout.currentData(), "us")
        self.assertFalse(self.ed.is_dirty())
        self.assertEqual(self.ed.slots()[0].steps, undo)

    def test_a_character_without_a_key(self):
        with mock.patch.object(me.QMessageBox, "warning") as warned:
            self.ed.append_steps(text("Grüße"))
            self.assertIn("ß", warned.call_args.args[2])
            self.assertEqual(self.ed.slots()[0].steps, [])
            self.choose("de")
            self.ed.append_steps(text("Grüße"))
            self.assertEqual(warned.call_count, 1)
            self.choose("us")
        self.assertEqual(warned.call_count, 2)
        self.assertEqual(self.ed.cmb_layout.currentData(), "de")

    def test_undo_brings_the_layout_back(self):
        self.choose("de")
        self.ed.append_steps(text("zy"))
        self.ed.save_to_device()
        self.choose("us")
        self.ed.save_to_device()
        self.assertEqual(self.held(), text("zy"))
        self.win._undo()
        self.assertEqual(self.held(), text("yz"))
        self.assertEqual(self.ed.saved_slots()[0].layout, "de")

    def test_in_a_preview(self):
        self.choose("de")
        self.ed.append_steps(text("zy"))
        self.ed.save_to_device()
        self.win.open_preview(self.win._full_profile("x"), Path("x"))
        self.assertEqual(self.ed.saved_slots()[0].layout, "de")
        self.win._leave_preview()
        self.assertEqual(self.ed.saved_slots()[0].layout, "de")


if __name__ == "__main__":
    unittest.main()
