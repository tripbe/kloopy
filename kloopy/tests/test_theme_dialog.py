"""The theme list, the editor and import/export/delete in the gesture guide's settings."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PyQt6.QtGui import QColor  # noqa: E402

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import hud, platform_support, ring_themes as rt  # noqa: E402
from kloopy import hud_settings_dialog as hsd  # noqa: E402
from kloopy import theme_editor as te  # noqa: E402

from tests.test_hud import app, setUpModule as _hud_setup  # noqa: E402,F401

GOOD = {"kloopy_theme": 1, "name": "Mine", "colors": {"back": "#102030", "text": "#f0f0f0", "accent": "#3daee9"}}


def setUpModule():
    _hud_setup()
    from tests import test_hud
    unittest.addModuleCleanup(test_hud.tearDownModule)


class _Dialog(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.path = self.dir / "hud.json"
        for p in (mock.patch.object(platform_support, "autostart_enabled", return_value=False),
                  mock.patch.object(platform_support, "hud_window_mode", return_value="window"),
                  mock.patch.object(rt, "user_dir", lambda: self.dir / "themes")):
            p.start()
            self.addCleanup(p.stop)
        rt.forget()
        self.addCleanup(rt.forget)

    def dialog(self):
        d = hsd.HudSettingsDialog(settings_path=self.path, running=lambda: True, start=lambda: None,
                                  trackballs=lambda s: [])
        self.addCleanup(d.deleteLater)
        return d

    def items(self, d):
        return [(d.cmb_theme.itemText(i), d.cmb_theme.itemData(i)) for i in range(d.cmb_theme.count())
                if d.cmb_theme.itemData(i)]

    def choose(self, d, key):
        d.cmb_theme.setCurrentIndex(d.cmb_theme.findData(key))


class ListTests(_Dialog):
    def test_built_in_then_shipped_then_own(self):
        own = rt.save_own(rt.parse(json.dumps(GOOD).encode()))
        keys = [k for _t, k in self.items(self.dialog())]
        self.assertEqual(keys[:6], [k for _l, k in hsd.THEME_NAMES])
        self.assertEqual(keys[6:12], ["file:breeze-dark", "file:breeze-light", "file:dracula", "file:nord",
                                      "file:solarized-dark", "file:solarized-light"])
        self.assertEqual(keys[12:], ["file:" + own])
        self.assertEqual(self.items(self.dialog())[12][0], "Mine (yours)")

    def test_a_missing_theme_stays_chosen(self):
        hud.save_settings(hud.HudSettings(theme="file:own-0000abcd"), self.path)
        d = self.dialog()
        self.assertEqual(d.cmb_theme.currentData(), "file:own-0000abcd")
        self.assertIn("missing", d.cmb_theme.currentText())
        d.accept()
        self.assertEqual(json.loads(self.path.read_text())["theme_file"], "own-0000abcd")

    def test_shipped_ones_only_copied(self):
        d = self.dialog()
        self.choose(d, "file:nord")
        self.assertEqual(d.btn_theme_edit.text(), "Edit a Copy…")
        self.assertFalse(d.btn_theme_delete.isEnabled())
        self.choose(d, "dark")
        self.assertFalse(d.btn_theme_delete.isEnabled())

    def test_preview_follows_the_list(self):
        d = self.dialog()
        self.choose(d, "file:dracula")
        self.assertEqual(d.preview.ring.theme().back.name(), "#282a36")


class EditTests(_Dialog):
    def edit(self, d, change=None, accept=True):
        made = []

        def run(editor):
            made.append(editor)
            if change:
                change(editor)
            if accept:
                editor.accept()
                return hsd.QDialog.DialogCode.Accepted if editor.result_theme else hsd.QDialog.DialogCode.Rejected
            return hsd.QDialog.DialogCode.Rejected

        with mock.patch.object(te.ThemeEditor, "exec", run):
            d._edit_theme()
        return made[0]

    def test_copy_of_a_built_in_theme_looks_the_same(self):
        for key in ("dark", "light", "contrast", "custom"):
            d = self.dialog()
            self.choose(d, key)
            before = d.preview.ring.theme()
            self.edit(d)
            self.assertTrue(d.cmb_theme.currentData().startswith("file:own-"), key)
            after = d.preview.ring.theme()
            for attr in ("back", "text", "accent", "alpha", "edge"):
                a, b = getattr(before, attr), getattr(after, attr)
                self.assertEqual(a.name() if isinstance(a, QColor) else a,
                                 b.name() if isinstance(b, QColor) else b, (key, attr))
            self.assertEqual(before.on_accent.name(), after.on_accent.name(), key)

    def test_copy_of_a_shipped_one_then_edit_own_in_place(self):
        d = self.dialog()
        self.choose(d, "file:nord")
        self.edit(d, lambda e: e.set_color("accent", "#ff0000"))
        own = d.cmb_theme.currentData()
        self.assertEqual(d.cmb_theme.currentText(), "Nord (copy) (yours)")
        self.assertEqual(rt.load("nord").colors["accent"], "#88c0d0")  # the shipped one unchanged
        self.assertEqual(d.btn_theme_edit.text(), "Edit…")
        self.edit(d, lambda e: e.ed_name.setText("Red Nord"))
        self.assertEqual(d.cmb_theme.currentData(), own)  # the same file
        self.assertEqual(d.cmb_theme.currentText(), "Red Nord (yours)")
        self.assertEqual(len(list((self.dir / "themes").glob("*.json"))), 1)

    def test_cancel_saves_nothing(self):
        d = self.dialog()
        self.edit(d, lambda e: e.set_color("accent", "#ff0000"), accept=False)
        self.assertFalse((self.dir / "themes").exists())

    def test_an_empty_name_cant_be_saved(self):
        d = self.dialog()
        editor = self.edit(d, lambda e: e.ed_name.setText("  "))
        self.assertIsNone(editor.result_theme)
        self.assertFalse(editor.buttons.button(editor.buttons.StandardButton.Save).isEnabled())

    def test_readability_warning_and_fix(self):
        d = self.dialog()

        def unreadable(e):
            e.set_color("back", "#202020")
            e.set_color("text", "#303030")
            e.set_color("accent", "#808080")
            e.set_color("lit_text", "#8a8a8a")
            self.assertIn("hard to read", e.lbl_readable.text())
            self.assertFalse(e.btn_fix.isHidden())
            e._fix()
            self.assertEqual(e.lbl_readable.text(), "Easy to read.")
            self.assertTrue(e.btn_fix.isHidden())
            t = hud.theme_from_file(e.theme())
            self.assertGreaterEqual(hud.contrast(t.text, t.back), te.TEXT_MIN)
            self.assertGreaterEqual(hud.contrast(t.on_accent, t.accent), te.LIT_MIN)
        self.edit(d, unreadable)

    def test_high_contrast_stays_readable(self):
        t = hud.ring_theme(hud.HudSettings(theme="contrast"), app.palette())
        self.assertEqual(te.readability(t), [])
        for theme_id, theme, _own in rt.available():
            self.assertEqual(te.readability(hud.theme_from_file(theme)), [], theme_id)

    def test_every_field_reaches_the_file(self):
        d = self.dialog()

        def everything(e):
            for key in ("box", "edge", "line", "lit_text"):
                e.set_color(key, "#123456")
            for key, spin in e.spins.items():
                e.auto_numbers[key].setChecked(False)
                spin.setValue(spin.maximum())
        self.edit(d, everything)
        theme = rt.load(d._theme_id())
        self.assertEqual(set(theme.colors), set(rt.COLORS))
        self.assertEqual(theme.numbers, {k: float(hi) for k, (lo, hi) in rt.NUMBERS.items()})


class FileButtonsTests(_Dialog):
    def test_import_good_and_bad(self):
        d = self.dialog()
        good, bad = self.dir / "good.json", self.dir / "bad.json"
        good.write_text(json.dumps(GOOD))
        bad.write_text(json.dumps(dict(GOOD, colors={"back": "red"})))
        warnings = []
        with mock.patch.object(hsd.QMessageBox, "warning", lambda *a, **k: warnings.append(a[2])), \
                mock.patch.object(hsd.QFileDialog, "getOpenFileName", return_value=(str(bad), "")):
            d._import_theme()
        self.assertEqual(len(warnings), 1)
        self.assertIn("#rrggbb", warnings[0])
        self.assertFalse((self.dir / "themes").exists())  # nothing of it kept
        with mock.patch.object(hsd.QFileDialog, "getOpenFileName", return_value=(str(good), "")):
            d._import_theme()
        self.assertEqual(d.cmb_theme.currentText(), "Mine (yours)")

    def test_export(self):
        d = self.dialog()
        self.choose(d, "file:dracula")
        out = self.dir / "out.json"
        with mock.patch.object(hsd.QFileDialog, "getSaveFileName", return_value=(str(out), "")) as ask:
            d._export_theme()
        self.assertEqual(ask.call_args[0][2], "Dracula.json")
        self.assertEqual(out.read_text(), rt.load("dracula").to_json())
        self.choose(d, "light")  # a built-in one exports as a file too
        with mock.patch.object(hsd.QFileDialog, "getSaveFileName", return_value=(str(out), "")):
            d._export_theme()
        self.assertEqual(rt.parse(out.read_bytes()).colors["back"], "#fafbfd")

    def test_delete_own_only_after_asking(self):
        own = rt.save_own(rt.parse(json.dumps(GOOD).encode()))
        d = self.dialog()
        self.choose(d, "file:" + own)
        with mock.patch.object(hsd.QMessageBox, "question", return_value=hsd.QMessageBox.StandardButton.No):
            d._delete_theme()
        self.assertIsNotNone(rt.load(own))
        with mock.patch.object(hsd.QMessageBox, "question", return_value=hsd.QMessageBox.StandardButton.Yes) as ask:
            d._delete_theme()
        self.assertIn("Mine", ask.call_args[0][2])
        self.assertIsNone(rt.load(own))
        self.assertEqual(d.cmb_theme.currentData(), "dark")


if __name__ == "__main__":
    unittest.main()
