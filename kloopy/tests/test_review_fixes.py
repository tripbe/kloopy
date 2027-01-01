"""Fixes from the review of 2026-12-30: recipes, flashing steps, exports, recorded keys, KDE mouse settings."""

import os
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from tests_support import patch_window, qt_app  # noqa: E402
from PyQt6.QtCore import QEvent, Qt  # noqa: E402
from PyQt6.QtGui import QKeyEvent  # noqa: E402
from PyQt6.QtWidgets import QMessageBox  # noqa: E402

from kloopy import firmware_manager as fm  # noqa: E402
from kloopy import keyboard_layouts as kl, platform_support  # noqa: E402
from kloopy.build_dialog import BuildFlashDialog  # noqa: E402
from kloopy.devices import MODEL_APLUS  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402
from kloopy.kde_mouse import KdeMouseSettings  # noqa: E402
from kloopy.macros import MacroSlot, MacroStep  # noqa: E402
from kloopy.main_window import MainWindow  # noqa: E402
from kloopy.shortcut_builder import ShortcutRecorderButton  # noqa: E402
from kloopy.preset_preview import PreviewContext, preview  # noqa: E402
from kloopy.profiles import ProfileStore, load_layout_json  # noqa: E402
from kloopy.qt_keys import shortcut_key  # noqa: E402

app = qt_app()


class RecipeFileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

    def recipe(self, name, **options):
        return fm.Recipe(name, "aplus", fm.KIND_KLOOPY, options).normalized()

    def test_names_that_look_the_same_as_a_file(self):
        names = ["夜", "昼", "My/Recipe", "My Recipe", "Плюс"]
        for n in names:
            fm.save_recipe(self.recipe(n), self.base)
        self.assertEqual(sorted(r.name for r in fm.list_recipes("aplus", self.base)), sorted(names))
        fm.delete_recipe(self.recipe("夜"), self.base)
        self.assertEqual(sorted(r.name for r in fm.list_recipes("aplus", self.base)), sorted(names[1:]))
        fm.save_recipe(self.recipe("昼"), self.base)  # again: still one file
        self.assertEqual(len(fm.list_recipes("aplus", self.base)), len(names) - 1)

    def test_a_plain_name_keeps_its_file(self):
        self.assertEqual(fm.save_recipe(self.recipe("Evening"), self.base).name, "aplus-Evening.json")


class CheckPageTests(unittest.TestCase):
    def test_the_steps_fit_the_firmware_on_the_trackball(self):
        dlg = BuildFlashDialog(MODEL_APLUS, lambda: False, telemetry=None)
        self.addCleanup(dlg.deleteLater)
        self.assertIn("hold Button #1", dlg.lbl_how.text())
        self.assertIn("resets", dlg.lbl_how.text())
        dlg.telemetry = mock.Mock(boot_mode="confirm")
        dlg._show_how()
        self.assertIn("2 seconds", dlg.lbl_how.text())
        self.assertNotIn("Button #1", dlg.lbl_how.text())
        dlg.telemetry = mock.Mock(boot_mode="off")
        dlg._show_how()
        self.assertIn("hold Button #1", dlg.lbl_how.text())


class RecordedKeyTests(unittest.TestCase):
    def test_what_the_trackball_must_send(self):
        for layout, sign, position in (("de", "Ö", 0x33), ("de", "ß", 0x2D), ("de", "+", 0x30), ("de", "<", 0x64),
                                       ("de", "Z", 0x1C), ("fr", "&", 0x1E), ("fr", "1", 0x1E), ("fr", "A", 0x14),
                                       ("us", "!", 0x1E), ("us", ";", 0x33)):
            with self.subTest(layout=layout, sign=sign):
                self.assertEqual(kl.stored_code(shortcut_key(ord(sign), layout), layout), position)

    def test_a_key_that_cant_be_recorded_says_so(self):
        button = ShortcutRecorderButton()
        got = []
        button.shortcutCaptured.connect(got.append)
        button._recording = True

        def press(key, mods=Qt.KeyboardModifier.ControlModifier):
            button.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, key, mods))

        press(0xD6)  # Ö, but the layout is US
        self.assertEqual(got, [])
        self.assertIn("“ö” can't be recorded", button.text())
        button.layout_key = lambda: "de"
        press(0xD6)
        self.assertEqual(got, [0x0833 if platform_support.IS_MACOS else 0x0133])  # Qt calls Cmd "Control"


class WindowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name) / "settings"
        self.elsewhere = Path(tmp.name)
        self.win = MainWindow(device=MockPloopyDevice(model=MODEL_APLUS), store=ProfileStore(base_dir=self.base))
        self.addCleanup(app.processEvents)
        self.addCleanup(self.win.close)

    def export(self, with_macros, fmt="kloopy"):
        out = self.elsewhere / "out.json"
        with patch_window("LayerPickDialog") as dlg, \
                mock.patch("kloopy.main_window.file_dialogs.save_file", return_value=(str(out), "")):
            dlg.return_value.exec.return_value = 1
            dlg.return_value.chosen.return_value = list(range(8))
            dlg.return_value.format.return_value = fmt
            dlg.return_value.chk_macros.isChecked.return_value = with_macros
            self.win._save_layout_json()
        return out, dlg.call_args.kwargs["macros"]

    def test_macros_can_stay_out_of_an_export(self):
        self.win._write_macros([MacroSlot("Login", [MacroStep("text", "secret")]), MacroSlot("Tap", [MacroStep("tap", 4)])])
        for fmt in ("kloopy", "via"):
            out, said = self.export(True, fmt)
            self.assertIn("secret", out.read_text())
            self.assertIn("2 macros", said)
            self.assertIn("type: Login.", said)
            self.assertNotIn("secret", self.export(False, fmt)[0].read_text())

    def preview_with_other_mouse(self, folder):
        path = self.win.save_layout_to_path(folder / "p.json")
        profile = load_layout_json(path)
        profile.kde_mouse = replace(self.win.kde_mouse_settings, scroll_factor=2.5)
        self.assertTrue(self.win.open_preview(profile, path))
        self.addCleanup(lambda: self.win._preview and self.win._leave_preview())
        return self.win.changes_page

    def test_mouse_settings_of_a_file_from_elsewhere_are_off(self):
        page = self.preview_with_other_mouse(self.elsewhere)
        self.assertFalse(page.chk_kde.isHidden())
        self.assertFalse(page.chk_kde.isChecked())
        self.assertIn("Scroll speed: 1 → 2.5", page.lbl_kde.text())
        self.assertIsNone(self.win._kde_from_preview())
        page.chk_kde.setChecked(True)
        self.assertEqual(self.win._kde_from_preview().scroll_factor, 2.5)

    def test_those_of_an_own_profile_are_on(self):
        page = self.preview_with_other_mouse(self.base / "profiles")
        self.assertTrue(page.chk_kde.isChecked())
        with mock.patch("kloopy.preview_mode.QMessageBox.question",
                        return_value=QMessageBox.StandardButton.Yes) as ask:
            self.assertTrue(self.win.commit_preview())
        self.assertIn("KDE mouse settings", ask.call_args.args[2])
        self.assertEqual(self.win.kde_mouse_settings.scroll_factor, 2.5)

    def test_the_same_mouse_settings_arent_mentioned(self):
        path = self.win.save_layout_to_path(self.elsewhere / "p.json")
        self.assertTrue(self.win.open_preview(load_layout_json(path), path))
        self.assertTrue(self.win.changes_page.chk_kde.isHidden())
        self.win._leave_preview()


class FilePreviewTests(unittest.TestCase):
    def test_a_macro_is_shown_as_it_types(self):
        text = "Grüße, Zoe: @"
        slot = kl.stored_slot(MacroSlot("Gruß", [MacroStep("text", text)], "de"))
        with tempfile.TemporaryDirectory() as tmp:
            win = MainWindow(device=MockPloopyDevice(model=MODEL_APLUS), store=ProfileStore(base_dir=Path(tmp)))
            self.addCleanup(win.close)
            win._write_macros([slot])
            data = win.save_layout_to_path(Path(tmp) / "x.json").read_bytes()
        for here, warned in (("de", False), ("us", True)):
            with mock.patch("kloopy.preset_preview.detect", return_value=here):
                shown = preview(data, "x.json", PreviewContext(model=MODEL_APLUS))
            self.assertIn(text, shown.html)
            self.assertIn("German", shown.html)
            self.assertEqual(any("another keyboard layout" in w for w in shown.warnings), warned)


class KdeDifferencesTests(unittest.TestCase):
    def test_words(self):
        self.assertEqual(KdeMouseSettings().differences(KdeMouseSettings(left_handed=True)),
                         ["Left-handed buttons: off → on"])
        self.assertEqual(KdeMouseSettings().differences(KdeMouseSettings()), [])


if __name__ == "__main__":
    unittest.main()
