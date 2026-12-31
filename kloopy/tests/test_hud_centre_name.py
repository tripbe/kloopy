"""The setting "Name in the middle": off, once the gesture would fire, or already (fainter)
while the ball rolls towards a direction."""
from __future__ import annotations

import json
import math
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import hud, platform_support  # noqa: E402
from kloopy.custom_channel import GESTURE_NONE  # noqa: E402

from tests.test_hud import app, setUpModule as _hud_setup  # noqa: E402,F401

REPO = Path(__file__).resolve().parents[2]


def setUpModule():
    _hud_setup()
    from tests import test_hud
    unittest.addModuleCleanup(test_hud.tearDownModule)


def c_direction(x: float, y: float) -> int:
    """pk_gesture_direction's arithmetic, step by step as C does it (without the threshold)."""
    split = 8
    d = 180 * math.atan2(y, x) / math.pi
    i = int(d)  # (int16_t) cuts towards zero
    return ((i + 360 + 360 // split // 2) % 360 // (360 // split)) % split


class SettingTests(unittest.TestCase):
    def test_default_and_values(self):
        self.assertEqual(hud.HudSettings().centre_name, "towards")
        self.assertEqual(hud.HudSettings.from_dict({}).centre_name, "towards")  # files without the key
        for value in hud.CENTRE_NAMES:
            self.assertEqual(hud.HudSettings.from_dict({"centre_name": value}).centre_name, value)
        for bad in ("Off", "", None, 1, ["off"], {"a": 1}):
            self.assertEqual(hud.HudSettings.from_dict({"centre_name": bad}).centre_name, "towards", bad)

    def test_saved_and_read_back_the_same_for_all_trackballs(self):
        self.assertNotIn("centre_name", hud.PER_TRACKBALL_KEYS)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "hud.json"
            hud.save_settings(hud.HudSettings(centre_name="fires"), path)
            self.assertEqual(json.loads(path.read_text())["centre_name"], "fires")
            self.assertEqual(hud.load_settings(path).centre_name, "fires")
            path.write_text(json.dumps({"style": "pie", "theme": "custom", "color_back": "#102030"}))
            self.assertEqual(hud.load_settings(path).centre_name, "towards")  # an older file


class DirectionTests(unittest.TestCase):
    def test_the_firmware_still_computes_it_so(self):
        src = (REPO / "firmware" / "common" / "pk_gestures.c").read_text()
        body = src[src.index("uint8_t pk_gesture_direction("):]
        body = body[:body.index("\n}\n")]
        self.assertIn("int16_t id = (int16_t)d;", body)
        self.assertIn("const int directional_split = 8;", body)
        self.assertRegex(re.sub(r"\s+", " ", body), re.escape(
            "return ((id + 360 + 360 / directional_split / 2) % 360 / (360 / directional_split)) % directional_split;"))

    def test_same_slices_as_the_firmware(self):
        for tenth in range(0, 3600):
            a = math.radians(tenth / 10)
            for r in (11, 40, 300):
                x, y = r * math.cos(a), r * math.sin(a)
                self.assertEqual(hud.firmware_direction(x, y), c_direction(x, y), (tenth / 10, r))
        for x, y in ((1, 0), (0, 1), (-1, 0), (0, -1), (-5, 0.0001), (-5, -0.0001)):
            self.assertEqual(hud.firmware_direction(x, y), c_direction(x, y), (x, y))

    def test_nothing_for_a_small_movement(self):
        self.assertEqual(hud.towards_direction(9, 0, 40), GESTURE_NONE)  # under 25 %
        self.assertEqual(hud.towards_direction(10, 0, 40), 0)
        self.assertEqual(hud.towards_direction(0, 12, 40), 2)  # South: y grows downwards

    def test_hysteresis_at_the_borders(self):
        def at(deg, previous):
            a = math.radians(deg)
            return hud.towards_direction(30 * math.cos(a), 30 * math.sin(a), 40, previous)
        self.assertEqual(at(25, GESTURE_NONE), 1)  # without a previous one: the firmware's slice
        self.assertEqual(at(25, 0), 0)             # just past the border: stays
        self.assertEqual(at(28, 0), 0)
        self.assertEqual(at(30, 0), 1)             # clearly in the next one
        self.assertEqual(at(-26, 0), 0)
        self.assertEqual(at(-30, 0), 7)

    def test_four_way_diagonals_announce_nothing(self):
        self.assertEqual(hud.towards_direction(20, 20, 40, four_way=True), GESTURE_NONE)
        self.assertEqual(hud.towards_direction(20, 2, 40, four_way=True), 0)


class _Ring:
    LABELS = [("Next Desktop", "Ctrl+Right"), ("", "")] + [("Other", "")] * 6

    def ring(self, centre="towards", style="disc"):
        r = hud.GestureRing("window", 360)
        self.addCleanup(r.deleteLater)
        r.apply_look(hud.HudSettings(style=style, size=360, centre_name=centre))
        r.set_labels(list(self.LABELS), False)
        r.set_layer(1, "Browsing")
        r.begin(40)
        r.opacity = 1.0
        return r

    def image(self, ring):
        from PyQt6.QtGui import QImage, QPainter
        img = QImage(ring.ring_size, ring.ring_size, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(0)
        ring._paint(QPainter(img))
        return img

    def spy(self, ring):
        drawn = []
        ring._paint_centre_name = lambda p, box, name, size, t, faint=False: drawn.append((name, faint))
        badges = []
        real = ring._paint_layer_badge
        ring._paint_layer_badge = lambda *a: (badges.append(1), real(*a))
        return drawn, badges


class EachValueTests(_Ring, unittest.TestCase):
    def test_off_keeps_the_layer(self):
        for style in ("disc", "labels", "pie"):
            r = self.ring("off", style)
            drawn, badges = self.spy(r)
            r.move_to(20, 0, GESTURE_NONE)
            self.image(r)
            r.move_to(60, 0, 0)
            self.image(r)
            self.assertEqual(drawn, [], style)
            self.assertEqual(len(badges), 2, style)

    def test_fires_only_once_it_would_fire(self):
        for style in ("disc", "labels", "pie"):
            r = self.ring("fires", style)
            drawn, badges = self.spy(r)
            r.move_to(20, 0, GESTURE_NONE)
            self.image(r)
            self.assertEqual((drawn, len(badges)), ([], 1), style)
            r.move_to(60, 0, 0)
            self.image(r)
            self.assertEqual(drawn, [("Next Desktop", False)], style)

    def test_towards_faint_first_solid_at_the_threshold(self):
        for style in ("disc", "labels", "pie"):
            r = self.ring("towards", style)
            drawn, badges = self.spy(r)
            r.move_to(5, 0, GESTURE_NONE)  # too little yet
            self.image(r)
            r.move_to(20, 0, GESTURE_NONE)
            self.image(r)
            r.move_to(60, 0, 0)
            self.image(r)
            r.flash(0)
            self.image(r)
            self.assertEqual(drawn, [("Next Desktop", True), ("Next Desktop", False), ("Next Desktop", False)], style)
            self.assertEqual(len(badges), 1, style)  # the layer only while nothing is announced

    def test_towards_a_direction_without_an_action_shows_nothing(self):
        r = self.ring()
        drawn, badges = self.spy(r)
        r.move_to(20, 20, GESTURE_NONE)  # South-East: no action
        self.image(r)
        self.assertEqual((drawn, len(badges)), ([], 1))

    def test_training_never_gives_the_answer_away(self):
        r = self.ring()
        r.set_labels([("", "")] * 8, False)
        r.set_target(0)
        drawn, _badges = self.spy(r)
        r.move_to(20, 0, GESTURE_NONE)
        self.image(r)
        r.move_to(60, 0, 0)
        self.image(r)
        self.assertEqual(drawn, [])

    def test_long_flicks(self):
        r = self.ring()
        r.set_long([("Close Window", "Alt+F4")] + [("", "")] * 7)
        drawn, _badges = self.spy(r)
        r.move_to(20, 0, GESTURE_NONE)
        self.image(r)
        r.move_to(60, 0, 0)
        self.image(r)
        r.move_to(160, 0, 0, is_long=True)
        self.image(r)
        self.assertEqual(drawn, [("Next Desktop", True), ("Next Desktop", False), ("Close Window", False)])


class NoEarlyLightingTests(_Ring, unittest.TestCase):
    def test_only_the_middle_changes(self):
        """Before the threshold "towards" draws the same ring as "off", apart from the middle:
        no box or slice lights up early."""
        for style in ("disc", "labels", "pie"):
            pics = []
            for centre in ("towards", "off"):
                r = self.ring(centre, style)
                r._paint_centre_name = lambda *a, **kw: None
                r._paint_layer_badge = lambda *a: None
                r.move_to(30, 2, GESTURE_NONE)
                self.assertEqual(r.hot, GESTURE_NONE)
                pics.append(self.image(r))
            self.assertEqual(pics[0], pics[1], style)

    def test_towards_draws_something_in_the_middle(self):
        r = self.ring()
        before = self.image(r)
        r.move_to(30, 2, GESTURE_NONE)
        r._paint_layer_badge = lambda *a: None
        with_name = self.image(r)
        r._paint_centre_name = lambda *a, **kw: None
        self.assertNotEqual(with_name, self.image(r))
        self.assertNotEqual(before, with_name)


class MinimalTests(_Ring, unittest.TestCase):
    def test_towards_shows_the_box_fainter_before(self):
        r = self.ring("towards", "minimal")
        empty = self.image(r)
        r.move_to(30, 2, GESTURE_NONE)
        faint = self.image(r)
        self.assertNotEqual(empty, faint)
        r.move_to(60, 0, 0)
        solid = self.image(r)
        self.assertNotEqual(faint, solid)
        # faint means fainter: less covered in total
        def cover(img):
            return sum(img.pixelColor(x, y).alpha() for x in range(0, 360, 3) for y in range(0, 360, 3))
        self.assertLess(cover(faint), cover(solid))

    def test_off_and_fires_stay_as_always(self):
        for centre in ("off", "fires"):
            r = self.ring(centre, "minimal")
            empty = self.image(r)
            r.move_to(30, 2, GESTURE_NONE)
            self.assertEqual(self.image(r), empty, centre)  # nothing before the threshold
            r.move_to(60, 0, 0)
            self.assertNotEqual(self.image(r), empty, centre)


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
        self.assertEqual(d.cmb_centre.currentData(), "towards")
        ring = d.preview.ring
        self.assertEqual((ring.hot, ring.toward), (GESTURE_NONE, 0))  # announced, not lit
        d.cmb_centre.setCurrentIndex(d.cmb_centre.findData("fires"))
        self.assertEqual(ring.hot, 0)
        self.assertEqual(d.chosen().centre_name, "fires")
        d.accept()
        self.assertEqual(json.loads(self.path.read_text())["centre_name"], "fires")


if __name__ == "__main__":
    unittest.main()
