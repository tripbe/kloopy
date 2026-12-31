"""Tests for data/presets.json and macro_presets (macro, tap/hold and demo presets)."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import macro_presets as mp  # noqa: E402
from kloopy.custom_channel import TAPHOLD_SLOTS  # noqa: E402
from kloopy.macros import encode_buffer, steps_for_keycode  # noqa: E402

DEMO_MACRO_BUDGET = 1024  # bytes; the trackball has about 3.6 KB for all macros


class PresetFileTests(unittest.TestCase):
    def test_every_system_has_macros_taphold_and_a_demo(self):
        for system in mp.SYSTEMS:
            with self.subTest(system=system):
                self.assertGreaterEqual(len(mp.SYSTEM_PRESETS[system]), 6)
                self.assertGreaterEqual(len(mp.taphold_presets(system)), 8)
                self.assertIsNotNone(mp.demo_set(system))

    def test_menus_keep_their_presets(self):
        # names the menus had before the JSON
        self.assertEqual([p.name for p in mp.TEST_PRESETS], ["Test: type hello", "Test: keys and waits"])
        kde = [p.name for p in mp.SYSTEM_PRESETS["KDE / Linux"]]
        for name in ("Select all + copy", "Copy page address", "Duplicate line", "Terminal: system monitor",
                     "KRunner: system settings", "Hard reload page"):
            self.assertIn(name, kde)
        win = mp.SYSTEM_PRESETS["Windows"][0]
        self.assertEqual(win.items, (("key", 0x0104), ("key", 0x0106)))  # Ctrl+A, Ctrl+C
        th = {p.name: p for p in mp.taphold_presets("KDE / Linux")}
        drag = th["Middle click, hold and roll to drag scroll"]
        self.assertEqual((drag.tap, drag.hold, drag.use), (0x00D3, 0x7E45, True))

    def test_names_unique_per_system(self):
        for system in mp.SYSTEMS:
            for presets in (mp.SYSTEM_PRESETS[system], mp.taphold_presets(system)):
                names = [p.name for p in presets]
                self.assertEqual(len(names), len(set(names)), f"{system}: duplicate names")

    def test_macros_encode(self):
        for preset in mp.all_presets():
            with self.subTest(preset=preset.name):
                self.assertTrue(preset.steps())
                encode_buffer([preset.steps()], 1 << 16)

    def test_demo_set_fits_the_trackball(self):
        for system in mp.SYSTEMS:
            demo = mp.demo_set(system)
            with self.subTest(system=system):
                size = len(encode_buffer([p.steps() for p in demo.macros], 1 << 16))
                self.assertLess(size, DEMO_MACRO_BUDGET)
                self.assertEqual(len(demo.taphold), TAPHOLD_SLOTS)
                # the slot that runs macro 0 pairs with the first demo macro
                pairs = [p for p in demo.taphold if 0x7700 in (p.tap, p.hold, p.double_tap, p.tap_hold)]
                self.assertTrue(pairs)
                self.assertEqual(demo.macros[0].name, "Search selection on the web")

    def test_demo_set_shows_every_taphold_feature(self):
        for system in mp.SYSTEMS:
            slots = [p.slot() for p in mp.demo_set(system).taphold]
            with self.subTest(system=system):
                self.assertTrue(any(s.double_tap for s in slots))
                self.assertTrue(any(s.tap_hold for s in slots))
                self.assertTrue(any(s.movement for s in slots))
                self.assertTrue(any(s.term_ms for s in slots))

    def test_taphold_slots_are_valid(self):
        for system in mp.SYSTEMS:
            for p in mp.taphold_presets(system):
                s = p.slot()
                self.assertFalse(s.empty, p.name)
                self.assertEqual(s.term_ms % 10, 0, p.name)  # stored in 10 ms steps
                for kc in (s.tap, s.hold, s.double_tap, s.tap_hold):
                    self.assertTrue(0 <= kc <= 0xFFFF)

    def test_new_text_presets_avoid_layout_sensitive_letters(self):
        # text is typed as on a US layout: y/z swap on QWERTZ, symbols move on most layouts
        sign_off = next(p for p in mp.SYSTEM_PRESETS["Windows"] if p.name == "Sign off")
        for kind, value in sign_off.items:
            if kind == "text":
                self.assertNotRegex(value.lower(), r"[yz]|[^a-z\s]")

    def test_steps_for_keycodes(self):
        # a key item with modifiers becomes press mod, tap key, release mod
        steps = mp.SYSTEM_PRESETS["Windows"][0].steps()
        self.assertEqual(steps[:3], steps_for_keycode(0x0104))


class PresetLoaderErrorTests(unittest.TestCase):
    def _load(self, data):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            return mp.load_presets(path)

    def test_bad_inputs_are_rejected(self):
        base = {"schema": mp.PRESETS_SCHEMA}
        cases = [
            {"schema": "other"},
            {**base, "macros": [{"name": "x", "items": [["key", "KC_NOPE"]]}]},
            {**base, "macros": [{"name": "x", "items": [["beep", 1]]}]},
            {**base, "macros": [{"name": "x", "systems": ["Amiga"], "items": [["text", "a"]]}]},
            {**base, "taphold": [{"name": "x", "tap": "KC_A", "term_ms": 205}]},
            {**base, "demo": {"Windows": {"macros": ["missing"]}}},
        ]
        for data in cases:
            with self.subTest(data=data):
                with self.assertRaises(ValueError):
                    self._load(data)

    def test_systems_filter(self):
        tests, macros, taphold, demos = self._load({
            "schema": mp.PRESETS_SCHEMA,
            "macros": [{"name": "all", "items": [["text", "a"]]},
                       {"name": "mac", "systems": ["macOS"], "items": [["key", "LGUI(KC_C)"]]}],
            "taphold": [{"name": "t", "tap": "MS_BTN3", "hold": "KC_LCTL", "use": True, "term_ms": 150}],
        })
        self.assertEqual([p.name for p in macros["Windows"]], ["all"])
        self.assertEqual([p.name for p in macros["macOS"]], ["all", "mac"])
        slot = taphold["Windows"][0].slot()
        self.assertEqual((slot.tap, slot.hold, slot.term_ms, slot.movement), (0xD3, 0xE0, 150, True))


if __name__ == "__main__":
    unittest.main()
