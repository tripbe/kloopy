"""usevia.app .layout.json files: its key names, macros as text, and what was left out."""
import json
import time
import unittest

import safe_env  # noqa: E402,F401  before kloopy
from kloopy.devices import MODEL_APLUS
from kloopy.macros import MacroError, MacroSlot, MacroStep, from_via_expression, to_via_expression
from kloopy.profiles import Profile
from kloopy.via_names import VIA_CODES, format_via, parse_via

VPID = MODEL_APLUS.via_vendor_product_id


def via(layers, **more):
    return {"name": "Ploopy A+", "vendorProductId": VPID, "layers": layers, "encoders": [], **more}


class ViaNameTests(unittest.TestCase):
    def test_names_usevia_uses(self):
        for name, code in {
            "KC_MS_BTN1": 0x00D1, "KC_MS_WH_UP": 0x00D9, "KC_WWW_BACK": 0x00B6, "KC_NLCK": 0x0053,
            "KC_CALC": 0x00B2, "MACRO(3)": 0x7703, "CUSTOM(68)": 0x7E44, "LT(2,KC_MS_BTN1)": 0x42D1,
            "MT(MOD_LCTL | MOD_LSFT,KC_A)": 0x2304, "LCTL(LSFT(KC_C))": 0x0306, "OSM(MOD_LSFT)": 0x52A2,
            "LM(1,MOD_LCTL)": 0x5021, "0x7e57": 0x7E57,
        }.items():
            self.assertEqual(parse_via(name), code, name)

    def test_written_names_read_back(self):
        codes = list(VIA_CODES.values()) + [0x7E44, 0x7E57, 0x7703, 0x5203, 0x42D1, 0x2329, 0x0306, 0x0906]
        for code in codes:
            self.assertEqual(parse_via(format_via(code)), code)
        self.assertEqual(format_via(0x00D1), "KC_MS_BTN1")  # it doesn't know MS_BTN1
        self.assertEqual(format_via(0x0306), "LCTL(LSFT(KC_C))")  # nor LCS()

    def test_unknown_names(self):
        for bad in ("", "RGB_NOPE", "MACRO(500)", "CUSTOM(300)"):
            with self.assertRaises(ValueError):
                parse_via(bad)


class ViaMacroTests(unittest.TestCase):
    def test_reads_every_kind(self):
        steps = from_via_expression(r"Hi \{x}{KC_ENT}{KC_LCTL,KC_LSFT,KC_T}{250}{+KC_LALT}{KC_TAB}{-KC_LALT}")
        self.assertEqual([(s.kind, s.value) for s in steps], [
            ("text", "Hi {x}"), ("tap", 0x28), ("down", 0xE0), ("down", 0xE1), ("tap", 0x17), ("up", 0xE1),
            ("up", 0xE0), ("delay", 250), ("down", 0xE2), ("tap", 0x2B), ("up", 0xE2)])

    def test_round_trip(self):
        steps = [MacroStep("text", r"a\{b} | c"), MacroStep("tap", 0xD1), MacroStep("delay", 12000)]
        back = from_via_expression(to_via_expression(steps))
        self.assertEqual("".join("\\" if s.value == 0x31 else str(s.value) for s in back if s.kind == "text"
                                 or s.value == 0x31), r"a\{b} | c")
        self.assertEqual(sum(s.value for s in back if s.kind == "delay"), 12000)

    def test_open_braces_take_no_time(self):
        n = 50_000
        start = time.perf_counter()
        for text in ("{" * n, "{\n" * n, "{KC_A}" + "{" * n):
            steps = from_via_expression(text)
            self.assertEqual(steps[-1].kind, "text")
        for text in ("{" * n + "}", "{KC_A{KC_B}"):  # as before: refused, not typed
            with self.assertRaises(MacroError):
                from_via_expression(text)
        self.assertLess(time.perf_counter() - start, 0.5)

    def test_bad_macros(self):
        for bad in ("{}", "{KC_NOPE}", "{MO(1)}", "ä"):
            with self.assertRaises(MacroError):
                from_via_expression(bad)


class ViaFileTests(unittest.TestCase):
    ROW = ["KC_MS_BTN1", "KC_A", "MACRO(0)", "CUSTOM(68)", "KC_NO", "KC_TRNS", "TO(1)", "KC_MS_BTN2"]

    def test_complete_file(self):
        p = Profile.from_dict(via([self.ROW] * 8, macros=["{KC_A}", ""]), expected_model=MODEL_APLUS)
        self.assertEqual(p.keymap[0][:8], [0xD1, 0x04, 0x7700, 0x7E44, 0, 1, 0x5201, 0xD2])
        self.assertEqual([len(m.steps) for m in p.macros], [1, 0])
        self.assertEqual(p.import_notes, [])
        self.assertNotIn("import_notes", p.to_dict())

    def test_no_macros_leaves_the_trackballs_alone(self):
        self.assertIsNone(Profile.from_dict(via([self.ROW] * 8, macros=["", ""])).macros)

    def test_notes(self):
        row = ["RGB_NOPE"] + self.ROW[1:]
        p = Profile.from_dict(via([row], macros=["{KC_NOPE}", "{KC_B}"], encoders=[[["KC_A", "KC_B"]]]))
        self.assertEqual(p.keymap[0][0], 0)
        self.assertEqual([len(m.steps) for m in p.macros], [0, 1])
        text = " ".join(p.import_notes)
        for part in ("1 layers", "Macro 0", "RGB_NOPE (layer 0, Lower Left)", "Encoder"):
            self.assertIn(part, text)

    def test_other_keyboard(self):
        p = Profile.from_dict(dict(via([self.ROW] * 8), vendorProductId=1, name="Planck"), expected_model=MODEL_APLUS)
        self.assertIn("another keyboard (Planck)", p.import_notes[0])

    def test_files_from_older_kloopy(self):
        d = via([["CUSTOM(4)"] + self.ROW[1:]] * 8)
        del d["encoders"]  # it counted CUSTOM(n) from the A+'s first own key
        self.assertEqual(Profile.from_dict(d).keymap[0][0], 0x7E44)

    def test_export(self):
        p = Profile.from_dict(via([self.ROW] * 8))
        d = p.to_via_layout_dict()
        self.assertNotIn("macros", d)  # usevia.app takes [] for a wrong count
        self.assertEqual(d["layers"][0][:4], ["KC_MS_BTN1", "KC_A", "MACRO(0)", "CUSTOM(68)"])
        p.macros = [MacroSlot("x", [MacroStep("tap", 4)]), MacroSlot()]
        d = json.loads(json.dumps(p.to_via_layout_dict()))
        self.assertEqual(d["macros"], ["{KC_A}", ""])
        self.assertEqual(Profile.from_dict(d).keymap, p.keymap)


if __name__ == "__main__":
    unittest.main()
