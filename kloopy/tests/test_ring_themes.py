"""Theme files for the gesture guide: values only, every value checked, never half applied."""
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
from kloopy import hud, ring_themes as rt  # noqa: E402

from tests.test_hud import app, setUpModule as _hud_setup  # noqa: E402,F401

REPO = Path(__file__).resolve().parents[2]
GOOD = {"kloopy_theme": 1, "name": "Mine", "colors": {"back": "#102030", "text": "#F0F0F0", "accent": "#3daee9"}}


def setUpModule():
    _hud_setup()
    from tests import test_hud
    unittest.addModuleCleanup(test_hud.tearDownModule)


def raw(d) -> bytes:
    return json.dumps(d).encode()


class _TempConfig:
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.object(rt, "user_dir", lambda: Path(self.tmp.name) / "themes")
        p.start()
        self.addCleanup(p.stop)
        rt.forget()
        self.addCleanup(rt.forget)


class ParseTests(unittest.TestCase):
    def test_three_colours_are_a_theme(self):
        t = rt.parse(raw(GOOD))
        self.assertEqual((t.name, t.colors["text"], t.numbers, t.font), ("Mine", "#f0f0f0", {}, ""))

    def test_everything(self):
        d = dict(GOOD, colors=dict(GOOD["colors"], box="#111111", edge="#222222", line="#333333",
                                   lit_text="#444444"),
                 back_alpha=80, box_alpha=55.5, corner=20, line_width=4, edge_width=0, font="Noto Sans")
        t = rt.parse(raw(d))
        self.assertEqual(t.numbers, {"back_alpha": 80, "box_alpha": 55.5, "corner": 20, "line_width": 4, "edge_width": 0})
        self.assertEqual(set(t.colors), set(rt.COLORS))

    def test_numbers_clamped(self):
        t = rt.parse(raw(dict(GOOD, back_alpha=-5, box_alpha=5, corner=900, line_width=-3, edge_width=1e300)))
        self.assertEqual(t.numbers, {"back_alpha": 0, "box_alpha": 30, "corner": 50, "line_width": 1, "edge_width": 6})

    def refused(self, data, words):
        with self.assertRaises(rt.ThemeError) as cm:
            rt.parse(data if isinstance(data, bytes) else raw(data))
        self.assertIn(words, str(cm.exception))

    def test_bad_files(self):
        self.refused(b"\xef\xbb\xbf" + raw(GOOD), "byte order mark")
        self.refused("{}".encode("utf-16"), "byte order mark")
        self.refused(b'{"name": "\xff"}', "UTF-8")
        self.refused(b"{" * 5, "valid JSON")
        self.refused(b"[" * 5000, "valid JSON")  # nested too deep for Python
        self.refused(b"[1]", "one JSON object")
        self.refused(b" " * (rt.MAX_BYTES + 1), "larger")
        self.refused(raw(dict(GOOD, kloopy_theme=2)), "newer Kloopy")
        self.refused(raw(dict(GOOD, kloopy_theme=0)), "isn't one Kloopy knows")
        self.refused(raw(dict(GOOD, kloopy_theme=True)), "isn't a Kloopy theme")
        self.refused(raw({k: v for k, v in GOOD.items() if k != "kloopy_theme"}), "isn't a Kloopy theme")
        self.refused(raw(dict(GOOD, colors={"back": "#102030"})), '"text", "accent"')
        self.refused(raw(dict(GOOD, colors=dict(GOOD["colors"], text="red"))), "#rrggbb")
        self.refused(raw(dict(GOOD, colors=dict(GOOD["colors"], text="#12345"))), "#rrggbb")
        self.refused(raw(dict(GOOD, colors=dict(GOOD["colors"], text="#1234567"))), "#rrggbb")
        self.refused(raw(dict(GOOD, colors="#102030")), "no \"colors\"")
        self.refused(raw(dict(GOOD, corner=True)), "must be a number")
        self.refused(raw(dict(GOOD, corner="10")), "must be a number")
        self.refused(raw(dict(GOOD, corner=None)), "must be a number")
        self.refused(b'{"kloopy_theme": 1, "name": "x", "colors": {}, "corner": NaN}', "not a number")
        self.refused(b'{"kloopy_theme": 1, "name": "x", "colors": {}, "corner": Infinity}', "not a number")
        self.refused(b'{"kloopy_theme": 1, "name": "x", "colors": {}, "corner": -Infinity}', "not a number")
        self.refused(raw(GOOD)[:-1] + b', "corner": 1' + b"0" * 400 + b"}", "too large")
        self.refused(b'{"kloopy_theme": 1, "name": "a", "name": "b", "colors": {}}', "twice")
        self.refused(raw(dict(GOOD, name="")), "empty")
        self.refused(raw(dict(GOOD, name="   ")), "empty")
        self.refused(raw(dict(GOOD, name="x" * 41)), "longer than 40")
        self.refused(raw(dict(GOOD, name=7)), "must be text")
        for bad in ("a\nb", "a\x00b", "a‮b", "a b"):
            self.refused(raw(dict(GOOD, name=bad)), "plain text")
        self.refused(raw(dict(GOOD, font="x" * 65)), "longer than 64")
        self.refused(raw(dict(GOOD, font=["Noto"])), "must be text")

    def test_messages_never_carry_control_characters(self):
        with self.assertRaises(rt.ThemeError) as cm:
            rt.parse(b'{"kloopy_theme": 1, "name": "x", "x\\u001b[31m": 1, "x\\u001b[31m": 2, "colors": {}}')
        self.assertNotIn("\x1b", str(cm.exception))

    def test_unknown_keys_are_left_out_with_a_log_line(self):
        d = dict(GOOD, glow=3, colors=dict(GOOD["colors"], shadow="#000000"))
        with self.assertLogs("kloopy.hud", "INFO") as logs:
            t = rt.parse(raw(d))
        self.assertEqual(t.ignored, ["glow", "colors.shadow"])
        self.assertIn("glow", "\n".join(logs.output))
        self.assertNotIn("shadow", t.colors)

    def test_written_readably_in_a_fixed_order(self):
        d = dict(font="Noto Sans", corner=20.0, line_width=2.5, name="Mine", kloopy_theme=1,
                 colors={"lit_text": "#444444", "accent": "#3daee9", "text": "#f0f0f0", "back": "#102030"})
        text = rt.parse(raw(d)).to_json()
        self.assertTrue(text.endswith("}\n"))
        self.assertEqual(list(json.loads(text)), ["kloopy_theme", "name", "colors", "corner", "line_width", "font"])
        self.assertEqual(list(json.loads(text)["colors"]), ["back", "text", "accent", "lit_text"])
        self.assertIn('\n  "corner": 20,\n', text)
        self.assertEqual(rt.parse(text.encode()).to_json(), text)


class FilesTests(_TempConfig, unittest.TestCase):
    def test_save_load_export_import_delete(self):
        own = rt.save_own(rt.parse(raw(GOOD)))
        self.assertRegex(own, r"^own-[0-9a-f]{8}$")
        self.assertEqual(rt.load(own).name, "Mine")
        out = Path(self.tmp.name) / "out.json"
        rt.export_file(own, out)
        again, theme = rt.import_file(out)
        self.assertNotEqual(again, own)
        self.assertEqual(theme.name, "Mine")
        self.assertEqual([t.name for i, t, mine in rt.available() if mine], ["Mine", "Mine"])
        rt.delete_own(own)
        self.assertIsNone(rt.load(own))
        with self.assertRaises(rt.ThemeError):
            rt.delete_own("nord")  # shipped ones can't be deleted

    def test_a_name_is_never_a_path(self):
        own = rt.save_own(rt.parse(raw(dict(GOOD, name="../../evil"))))
        files = [p.name for p in (Path(self.tmp.name) / "themes").iterdir()]
        self.assertEqual(files, [f"{own}.json"])
        for bad in ("../hud", "/etc/passwd", "own-1234", "own-12345678/../x", "Nord", "", "file:nord", "own-zzzzzzzz"):
            if bad != "Nord":
                self.assertTrue(rt.theme_path(bad) is None or rt.theme_path(bad).parent == rt.shipped_dir(), bad)
        self.assertIsNone(rt.theme_path("../hud"))
        self.assertIsNone(rt.theme_path("own-12345678/../x"))

    def test_damaged_files_are_left_out(self):
        folder = Path(self.tmp.name) / "themes"
        folder.mkdir()
        (folder / "own-0000000a.json").write_text("{nonsense")
        (folder / "own-0000000b.json").write_text(json.dumps(GOOD))
        (folder / "notes.json").write_text(json.dumps(GOOD))  # not an own id: not offered
        with self.assertLogs("kloopy.hud", "WARNING"):
            own = [i for i, t, mine in rt.available() if mine]
        self.assertEqual(own, ["own-0000000b"])
        with self.assertLogs("kloopy.hud", "WARNING"):
            self.assertIsNone(rt.load("own-0000000a"))


class ShippedTests(unittest.TestCase):
    IDS = ["breeze-dark", "breeze-light", "dracula", "nord", "solarized-dark", "solarized-light"]

    def test_shipped_themes(self):
        shipped = [(i, t) for i, t, mine in rt.available() if not mine]
        self.assertEqual(sorted(i for i, _t in shipped), self.IDS)
        for theme_id, theme in shipped:
            self.assertFalse(theme_id.startswith("own-"))
            self.assertEqual(theme.ignored, [])
            path = rt.shipped_dir() / f"{theme_id}.json"
            self.assertEqual(path.read_text(encoding="utf-8"), theme.to_json(), theme_id)  # as written

    def test_readable(self):
        for theme_id in self.IDS:
            t = hud.theme_from_file(rt.load(theme_id))
            self.assertGreaterEqual(hud.contrast(t.text, t.back), 7, theme_id)
            self.assertGreaterEqual(hud.contrast(t.text, t.box), 7, theme_id)
            self.assertGreaterEqual(hud.contrast(t.on_accent, t.accent), 4, theme_id)
            faint = hud._mix(t.back, t.text, hud.TOWARDS_FAINT)  # the name while rolling towards it
            self.assertGreaterEqual(hud.contrast(faint, t.back), 4.5, theme_id)
        for name in hud.THEMES:  # today's themes, the name while rolling towards it too
            if name in ("custom", "layer"):
                continue
            from PyQt6.QtWidgets import QApplication
            t = hud.ring_theme(hud.HudSettings(theme=name), QApplication.palette())
            self.assertGreaterEqual(hud.contrast(hud._mix(t.back, t.text, hud.TOWARDS_FAINT), t.back), 4.5, name)

    def test_packaged(self):
        for spec in ("linux", "macos", "windows"):
            text = (REPO / "packaging" / spec / "kloopy.spec").read_text()
            self.assertIn('(str(REPO / "kloopy" / "kloopy" / "data"), "kloopy/data")', text, spec)
        self.assertEqual(rt.shipped_dir(), REPO / "kloopy" / "kloopy" / "data" / "themes")


class SettingsTests(_TempConfig, unittest.TestCase):
    def path(self):
        return Path(self.tmp.name) / "hud.json"

    def test_old_settings_still_load(self):
        self.path().write_text(json.dumps({"theme": "custom", "color_back": "#102030",
                                           "color_text": "#f0f0f0", "color_accent": "#ff8800"}))
        s = hud.load_settings(self.path())
        self.assertEqual((s.theme, s.color_accent), ("custom", "#ff8800"))
        t = hud.ring_theme(s, app.palette())
        self.assertEqual((t.back.name(), t.text.name(), t.accent.name(), t.alpha), ("#102030", "#f0f0f0", "#ff8800", 228))

    def test_file_theme_saved_so_an_older_kloopy_keeps_it(self):
        hud.save_settings(hud.HudSettings(theme="file:nord"), self.path())
        data = json.loads(self.path().read_text())
        self.assertEqual((data["theme"], data["theme_file"]), ("dark", "nord"))
        self.assertEqual(hud.load_settings(self.path()).theme, "file:nord")
        # an older Kloopy: reads "dark", saves it again, keeps the key it doesn't know
        data["show_keys"] = False
        self.path().write_text(json.dumps(data))
        self.assertEqual(hud.load_settings(self.path()).theme, "file:nord")
        data["theme"] = "light"  # ... and the user chose another theme there
        self.path().write_text(json.dumps(data))
        self.assertEqual(hud.load_settings(self.path()).theme, "light")
        hud.save_settings(hud.HudSettings(theme="contrast"), self.path())
        self.assertEqual(json.loads(self.path().read_text())["theme_file"], "")

    def test_bad_ids_in_the_settings(self):
        for bad in ("../x", 3, None, "own-12", "own-1234567g"):
            s = hud.HudSettings.from_dict({"theme": "dark", "theme_file": bad})
            self.assertEqual(s.theme, "dark", bad)

    def test_gone_or_damaged_shows_dark_and_keeps_the_choice(self):
        own = rt.save_own(rt.parse(raw(GOOD)))
        s = hud.HudSettings(theme="file:" + own)
        self.assertEqual(hud.ring_theme(s, app.palette()).back.name(), "#102030")
        path = rt.theme_path(own)
        path.write_text("{damaged")
        rt.forget()
        dark = hud.ring_theme(hud.HudSettings(), app.palette())
        with self.assertLogs("kloopy.hud", "WARNING"):
            t = hud.ring_theme(s, app.palette())
        self.assertEqual((t.back.name(), t.text.name()), (dark.back.name(), dark.text.name()))
        hud.save_settings(s, self.path())
        self.assertEqual(hud.load_settings(self.path()).theme, "file:" + own)  # kept
        path.unlink()
        rt.forget()
        self.assertEqual(hud.ring_theme(s, app.palette()).back.name(), dark.back.name())
        rt.save_own(rt.parse(raw(GOOD)), own)  # restored: works again
        rt.forget()
        self.assertEqual(hud.ring_theme(s, app.palette()).back.name(), "#102030")


class SeeThroughTests(_TempConfig, unittest.TestCase):
    """"Background solid" at 0 %: the disc is gone, edge and lines stay; boxes, slices and the
    long ring keep a fill of their own; panels and messages stay solid."""

    def ring(self, style, box=False, state="lit"):
        colors = dict(GOOD["colors"], **({"box": "#405060"} if box else {}))
        own = rt.save_own(rt.parse(raw(dict(GOOD, colors=colors, back_alpha=0))))
        r = hud.GestureRing("window", 300)
        self.addCleanup(r.deleteLater)
        r.apply_look(hud.HudSettings(style=style, size=300, theme="file:" + own))
        r.set_labels([("Next", "Ctrl+Right")] + [("Other", "")] * 7, False)
        r.set_layer_color("#40c080")
        if state == "long":
            r.set_long([("Close", "Alt+F4")] + [("", "")] * 7)
        r.begin(40)
        r.opacity = 1.0
        return r

    def image(self, r):
        from PyQt6.QtGui import QImage
        r.resize(r.ring_size + r.panel_width(), r.ring_size)
        img = QImage(r.width(), r.height(), QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(0)
        r.render(img)
        return img

    def test_the_disc_and_the_pies_middle_are_gone(self):
        t = hud.theme_from_file(rt.parse(raw(dict(GOOD, back_alpha=0))))
        for more in (0, 10, 20, 255):
            self.assertEqual(t.disc_fill(more).alpha(), 0)
        self.assertEqual(t.fill(10).alpha(), hud.RingTheme.PANEL_FLOOR + 10)  # boxes: as solid as the panel
        self.assertGreaterEqual(t.panel_fill().alpha(), 205)
        self.assertTrue(t.see_through)
        disc = self.image(self.ring("disc"))
        self.assertEqual(disc.pixelColor(150, 85).alpha(), 0)    # on the disc, between North's box and the middle
        self.assertGreater(disc.pixelColor(150, 2).alpha(), 0)   # the layer's edge stays
        pie = self.image(self.ring("pie"))
        self.assertEqual(pie.pixelColor(150, 175).alpha(), 0)    # the pie's middle, beside the ball's dot

    def test_boxes_slices_and_long_ring_keep_a_fill(self):
        for box in (False, True):
            disc = self.image(self.ring("disc", box))
            self.assertGreaterEqual(disc.pixelColor(52, 150).alpha(), hud.RingTheme.PANEL_FLOOR - 1, box)  # West's box
            pie = self.image(self.ring("pie", box))
            self.assertGreaterEqual(pie.pixelColor(150, 255).alpha(), hud.RingTheme.PANEL_FLOOR - 1, box)  # a slice
            long = self.image(self.ring("disc", box, "long"))
            self.assertGreaterEqual(long.pixelColor(288, 150).alpha(), hud.RingTheme.PANEL_FLOOR - 1, box)  # East's long field
            self.assertEqual(long.pixelColor(150, 288).alpha(), 0, box)  # no long action South: empty, as before

    def test_boxes_solid_also_without_a_box_colour(self):
        t = hud.theme_from_file(rt.parse(raw(dict(GOOD, back_alpha=0, box_alpha=40))))
        self.assertEqual((t.box_fill(t.fill(10)).alpha(), t.box_fill(t.fill(10)).name()), (102, "#102030"))
        plain = hud.theme_from_file(rt.parse(raw(GOOD)))
        self.assertEqual(plain.box_fill(QColor("#ff0000")).name(), "#ff0000")  # nothing set: as always

    def test_panels_and_messages_stay_solid(self):
        r = self.ring("disc")
        r.set_buttons([("#1 Left", "Left Click", "")], "Control")
        self.assertGreaterEqual(self.image(r).pixelColor(300 + 40, 150).alpha(), 200)
        m = self.ring("disc")
        m.message = "Copied"
        self.assertGreaterEqual(self.image(m).pixelColor(150, 150).alpha(), 200)

    def test_built_in_themes_unchanged(self):
        from PyQt6.QtWidgets import QApplication
        for name in hud.THEMES:
            t = hud.ring_theme(hud.HudSettings(theme=name), QApplication.palette())
            self.assertFalse(t.see_through, name)
            self.assertEqual((t.fill(10).alpha(), t.disc_fill().alpha(), t.panel_fill().alpha()),
                             (min(255, t.alpha + 10), t.alpha, t.alpha), name)

    def test_the_editor_says_it_depends_on_the_desktop(self):
        from kloopy import theme_editor as te
        dim = hud.theme_from_file(rt.parse(raw(dict(GOOD, back_alpha=20,
                                                    colors=dict(GOOD["colors"], text="#203040")))))
        self.assertFalse([w for w in te.readability(dim) if "background" in w])  # no number for text on it
        solid = hud.theme_from_file(rt.parse(raw(dict(GOOD, colors=dict(GOOD["colors"], text="#203040")))))
        self.assertTrue([w for w in te.readability(solid) if "background" in w])


class LookTests(_TempConfig, unittest.TestCase):
    def image(self, ring):
        from PyQt6.QtGui import QImage, QPainter
        img = QImage(ring.ring_size, ring.ring_size, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(0)
        ring._paint(QPainter(img))
        return img

    def ring(self, theme, style="disc"):
        r = hud.GestureRing("window", 240)
        self.addCleanup(r.deleteLater)
        r.apply_look(hud.HudSettings(style=style, size=240, theme=theme))
        r.set_labels([("Next", "Ctrl+Right")] + [("Other", "")] * 7, False)
        r.begin(40)
        r.move_to(44, 0, 0)
        r.opacity = 1.0
        return r

    def test_a_three_colour_file_looks_like_custom(self):
        own = rt.save_own(rt.parse(raw(GOOD)))
        for style in hud.STYLES:
            custom = hud.GestureRing("window", 240)
            self.addCleanup(custom.deleteLater)
            custom.apply_look(hud.HudSettings(style=style, size=240, theme="custom", color_back="#102030",
                                              color_text="#f0f0f0", color_accent="#3daee9"))
            custom.set_labels([("Next", "Ctrl+Right")] + [("Other", "")] * 7, False)
            custom.begin(40)
            custom.move_to(44, 0, 0)
            custom.opacity = 1.0
            self.assertEqual(self.image(self.ring("file:" + own, style)), self.image(custom), style)

    def test_each_value_changes_the_picture(self):
        base = rt.save_own(rt.parse(raw(GOOD)))
        plain = {s: self.image(self.ring("file:" + base, s)) for s in hud.STYLES}
        changes = {"box": ("disc", {"colors": dict(GOOD["colors"], box="#ff0000")}),
                   "edge": ("pie", {"colors": dict(GOOD["colors"], edge="#ff0000")}),
                   "line": ("disc", {"colors": dict(GOOD["colors"], line="#ff0000")}),
                   "lit_text": ("disc", {"colors": dict(GOOD["colors"], lit_text="#ff0000")}),
                   "back_alpha": ("disc", {"back_alpha": 40}),
                   "box_alpha": ("labels", {"colors": dict(GOOD["colors"], box="#204060"), "box_alpha": 40}),
                   "corner": ("labels", {"corner": 0}),
                   "line_width": ("disc", {"line_width": 8}),
                   "edge_width": ("pie", {"edge_width": 6})}
        for key, (style, extra) in changes.items():
            own = rt.save_own(rt.parse(raw(dict(GOOD, **extra))))
            self.assertNotEqual(self.image(self.ring("file:" + own, style)), plain[style], key)

    def test_a_font_that_isnt_installed_is_the_systems(self):
        own = rt.save_own(rt.parse(raw(dict(GOOD, font="No Such Font 9000"))))
        r = self.ring("file:" + own)
        self.assertEqual(r._font().family(), r.font().family())
        from PyQt6.QtGui import QFontDatabase
        families = QFontDatabase.families()
        if families:
            other = next((f for f in families if f != r.font().family()), families[0])
            own2 = rt.save_own(rt.parse(raw(dict(GOOD, font=other))))
            self.assertEqual(self.ring("file:" + own2)._font().family(), other)


if __name__ == "__main__":
    unittest.main()
