"""Files Kloopy didn't write exactly like this: from another version, edited by hand, or broken."""

import json
import tempfile
import unittest
from pathlib import Path

import safe_env  # noqa: F401  before kloopy
from kloopy.custom_channel import LedSettings
from kloopy.devices import MODEL_APLUS
from kloopy.macros import MacroSlot, decode_macro
from kloopy.profiles import Profile, load_layout_json, load_whole_layout_json


def native() -> dict:
    return Profile(name="p", keymap=MODEL_APLUS.factory_keymap_list(), layer_names=list(MODEL_APLUS.layer_names),
                   macros=[MacroSlot()] * 16).to_dict()


class FileTests(unittest.TestCase):
    def load(self, data, how=load_layout_json):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "f.json")
            path.write_text(json.dumps(data), encoding="utf-8")
            return how(path)

    def test_a_name_from_a_newer_version_is_taken_by_its_number(self):
        data = native()
        data["layers"][0]["keys"][1], data["layers"][0]["hex"][1] = "PKC_FROM_THE_FUTURE", "0x7E7F"
        for how in (load_layout_json, load_whole_layout_json):
            got = self.load(data, how)
            self.assertEqual(got.keymap[0][1], 0x7E7F)
            self.assertEqual(got.keymap[0][2:], MODEL_APLUS.factory_keymap_list()[0][2:])
            self.assertEqual(len(got.import_notes), 1)
            self.assertIn("PKC_FROM_THE_FUTURE (layer 0, Top Left)", got.import_notes[0])
            self.assertIn("by their number", got.import_notes[0])

    def test_a_name_nobody_knows_leaves_one_button_empty(self):
        data = native()
        data["layers"][0]["keys"][1] = "NONSENSE"
        del data["layers"][0]["hex"]
        got = self.load(data)
        self.assertEqual(got.keymap[0][:3], [0xD1, 0, 0xD5])
        self.assertIn("NONSENSE", got.import_notes[0])
        self.assertIn("do nothing", got.import_notes[0])

    def test_a_layer_file_too(self):
        data = {**native(), "scope": "layers"}
        data["layers"] = [{**data["layers"][0], "layer": 3}]
        data["layers"][0]["keys"][0] = "PKC_FROM_THE_FUTURE"
        got = self.load(data)
        self.assertEqual((got.layer_indices, got.keymap[0][0], len(got.import_notes)), ([3], 0xD1, 1))

    def test_a_file_without_surprises_has_no_notes(self):
        self.assertEqual(self.load(native()).import_notes, [])

    def test_wrong_kinds_of_values_are_an_unusable_file(self):
        """ValueError is what every caller shows as a message; anything else ends in a crash report."""
        wrong = (None, 5, "x", [], {}, [5], [None], ["x"], {"a": 5}, True, 1e400)
        base = native()
        for key in base:
            for value in wrong:
                self.usable_or_refused({**base, key: value}, f"{key} = {value!r}")
        for key in base["layers"][0]:
            for value in wrong:
                layers = [{**base["layers"][0], key: value}, *base["layers"][1:]]
                self.usable_or_refused({**base, "layers": layers}, f"layer {key} = {value!r}")
                self.usable_or_refused({**base, "scope": "layers", "layers": [{**layers[0], "layer": 1}]}, f"file {key}")
        for value in wrong:
            for step in (value, {"kind": "tap", "value": value}, {"kind": value, "value": 4}):
                self.usable_or_refused({**base, "macros": [{"name": "", "steps": [step]}]}, f"step {step!r}")

    def usable_or_refused(self, data, what):
        with self.subTest(what):
            for how in (load_layout_json, load_whole_layout_json):
                try:
                    self.load(data, how)
                except ValueError:
                    pass

    def test_led_colours_come_back_exactly(self):
        for sat in range(0, 256, 5):
            for hue in range(256):
                leds = LedSettings(gesture_hs=(hue, sat), sniper_hs=(sat, hue))
                leds.layer_hs[7] = (hue, sat)
                self.assertEqual(LedSettings.from_dict(json.loads(json.dumps(leds.to_dict()))), leds)

    def test_a_colour_changed_by_hand_or_without_the_pair(self):
        data = LedSettings(gesture_hs=(28, 250)).to_dict()
        data["gesture_color"] = "#00FF00"
        self.assertEqual(LedSettings.from_dict(data).gesture_hs, (85, 255))
        for wrong in (None, [], [1], "x", [300, 5], [None, None], [True, 1]):
            data["exact_colors"] = {"gesture": wrong, "layers": wrong}
            self.assertEqual(LedSettings.from_dict(data).gesture_hs, (85, 255))
        del data["exact_colors"]  # from an older Kloopy
        self.assertEqual(LedSettings.from_dict(data).gesture_hs, (85, 255))

    def test_every_macro_a_trackball_can_hold_makes_a_backup_that_loads(self):
        for op in range(1, 5):
            for value in range(1, 256):
                steps = decode_macro(bytes([1, op, value, 0x41]))
                slot = MacroSlot("", steps)
                self.assertEqual(MacroSlot.from_dict(slot.to_dict()).steps, steps)


if __name__ == "__main__":
    unittest.main()
