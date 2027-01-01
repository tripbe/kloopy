"""The setting "Long flicks": the outer ring always, or only the lit direction's field once the
ball has gone far enough for the short flick."""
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

from PyQt6.QtGui import QImage  # noqa: E402

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import hud, platform_support  # noqa: E402
from kloopy.custom_channel import GESTURE_NONE  # noqa: E402

from tests.test_hud import app, setUpModule as _hud_setup, spin_until  # noqa: E402,F401

SIZE = 300
LONG = [("Close Window", "Alt+F4")] + [("", "")] * 3 + [("Maximize", "")] + [("", "")] * 3  # East and West


def setUpModule():
    _hud_setup()
    from tests import test_hud
    unittest.addModuleCleanup(test_hud.tearDownModule)


def east(img):  # inside East's long field
    return img.pixelColor(SIZE - 12, SIZE // 2).alpha()


def west(img):
    return img.pixelColor(12, SIZE // 2).alpha()


def north_band(img):  # where North's field would be: no long action there
    return img.pixelColor(SIZE // 2, 12).alpha()


class SettingTests(unittest.TestCase):
    def test_values(self):
        self.assertEqual(hud.HudSettings().long_band, "always")
        self.assertEqual(hud.HudSettings.from_dict({}).long_band, "always")
        self.assertEqual(hud.HudSettings.from_dict({"long_band": "near"}).long_band, "near")
        for bad in ("Near", "", None, 1, True):
            self.assertEqual(hud.HudSettings.from_dict({"long_band": bad}).long_band, "always", bad)
        self.assertNotIn("long_band", hud.PER_TRACKBALL_KEYS)


class _Ring:
    def ring(self, band="near", style="disc", mode="window", hint=()):
        r = hud.GestureRing(mode, SIZE)
        self.addCleanup(r.deleteLater)
        r.apply_look(hud.HudSettings(style=style, size=SIZE, long_band=band, theme="contrast"))
        r.set_labels([("Next", "")] + [("Other", "")] * 7, False)
        r.set_long(LONG)
        r.set_hint(hint)
        r.begin(40)
        r.opacity = 1.0
        if mode == "embedded":
            r.resize(SIZE, SIZE)
        return r

    def image(self, r):
        img = QImage(SIZE, SIZE, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(0)
        r.render(img)
        return img


class NearTests(_Ring, unittest.TestCase):
    def test_always_as_today(self):
        r = self.ring("always")
        img = self.image(r)
        self.assertGreater(east(img), 0)
        self.assertGreater(west(img), 0)

    def test_nothing_until_the_short_flick(self):
        for style in hud.STYLES:
            r = self.ring(style=style)
            self.assertEqual((east(self.image(r)), west(self.image(r))), (0, 0), style)
            r.move_to(20, 0, GESTURE_NONE)  # rolling East, not far enough
            self.assertEqual(east(self.image(r)), 0, style)
            r.move_to(44, 0, 0)  # the short flick would fire: East's field, nothing else
            img = self.image(r)
            self.assertGreater(east(img), 0, style)
            self.assertEqual((west(img), north_band(img)), (0, 0), style)
            r.move_to(10, 0, GESTURE_NONE)  # back: gone
            self.assertEqual(east(self.image(r)), 0, style)
            r.move_to(-44, 0, 4)  # turned: West's instead
            img = self.image(r)
            self.assertEqual(east(img), 0, style)
            self.assertGreater(west(img), 0, style)

    def test_only_its_piece_of_the_dashed_line(self):
        r = self.ring()
        r.move_to(44, 0, 0)
        img = self.image(r)
        radius = SIZE / 2 - 2
        line_r = radius * r.LONG_SCALE + 1
        c = SIZE / 2
        east_line = any(img.pixelColor(int(c + line_r + dx), int(c + dy)).alpha() for dx in (-1, 0, 1) for dy in range(-30, 30))
        south_line = any(img.pixelColor(int(c + dx), int(c + line_r + dy)).alpha() for dx in range(-30, 30) for dy in (-1, 0, 1)
                         if abs(dx) > 25)  # beside South's box
        self.assertTrue(east_line)
        self.assertFalse(south_line)

    def test_a_direction_without_a_long_action_shows_nothing(self):
        r = self.ring()
        r.move_to(0, 44, 2)  # South: no long action
        img = self.image(r)
        self.assertEqual((east(img), west(img)), (0, 0))

    def test_the_short_ring_keeps_its_size_and_place(self):
        a, b = self.ring("always"), self.ring("near")
        for r in (a, b):
            r.move_to(20, 0, GESTURE_NONE)
        ia, ib = self.image(a), self.image(b)
        inner = int((SIZE / 2 - 2) * a.LONG_SCALE) - 4
        c = SIZE // 2
        same = all(ia.pixel(x, y) == ib.pixel(x, y) for x in range(c - inner, c + inner, 3)
                   for y in range(c - inner, c + inner, 3) if (x - c) ** 2 + (y - c) ** 2 < inner ** 2)
        self.assertTrue(same)

    def test_lit_long_and_fired_long_still_show(self):
        r = self.ring()
        r.move_to(160, 0, 0, is_long=True)
        self.assertGreater(east(self.image(r)), 0)
        r.flash(0, is_long=True)
        self.assertGreater(east(self.image(r)), 0)

    def test_learning_and_the_training_show_all(self):
        learn = self.ring(hint=("Learning: hold still",))
        self.assertGreater(east(self.image(learn)), 0)
        training = self.ring(mode="embedded")
        self.assertGreater(east(self.image(training)), 0)

    def test_fades_in_on_screen(self):
        r = self.ring()
        r.show()
        self.addCleanup(r.hide)
        r.move_to(44, 0, 0)
        self.assertLess(r._near_alpha, 1.0)
        self.assertTrue(spin_until(lambda: r._near_alpha >= 1.0, 2000))  # ms


class DialogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "hud.json"
        for p in (mock.patch.object(platform_support, "autostart_enabled", return_value=False),
                  mock.patch.object(platform_support, "hud_window_mode", return_value="window")):
            p.start()
            self.addCleanup(p.stop)

    def test_choice_saved_and_previewed(self):
        from kloopy.hud_settings_dialog import HudSettingsDialog
        d = HudSettingsDialog(settings_path=self.path, running=lambda: True, start=lambda: None,
                              trackballs=lambda s: [])
        self.addCleanup(d.deleteLater)
        self.assertEqual(d.cmb_long.currentData(), "always")
        self.assertTrue(d.preview.ring.long_labels)
        d.cmb_long.setCurrentIndex(d.cmb_long.findData("near"))
        self.assertEqual(d.preview.ring._near_dir, 0)  # far enough: East's field shows
        d.accept()
        self.assertEqual(json.loads(self.path.read_text())["long_band"], "near")


if __name__ == "__main__":
    unittest.main()
