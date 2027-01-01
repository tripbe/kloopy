"""System files: Kloopy's own are complete, and a bad file is refused as a whole."""

import json
import unittest

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import convert_system as cs
from kloopy import system_files as sf

GOOD = {"kloopy_system": 1, "name": "My desktop",
        "launcher": {"label": "Meta+Space", "keys": "LGUI(KC_SPC)", "wait_ms": 300},
        "shortcuts": {"copy": "LCTL(KC_C) LCTL(KC_INS)"}, "instead": {"overview": "LGUI(KC_TAB)"}}


def parse(**changes):
    return sf.parse(json.dumps({**GOOD, **changes}).encode())


class SystemFileTests(unittest.TestCase):
    def test_a_good_file(self):
        f = parse()
        self.assertEqual((f.name, f.launcher), ("My desktop", ("Meta+Space", "LGUI(KC_SPC)", 300)))
        self.assertEqual(f.shortcuts, {"copy": (0x0106, 0x0149)})
        self.assertEqual(f.instead, {"overview": (0x082B,)})

    def test_what_a_later_kloopy_knows_is_left_out(self):
        self.assertEqual(parse(colours=1).ignored, ["colours"])

    def test_only_plain_keys(self):
        for keys in ("MO(1)", "TG(2)", "QK_BOOT", "QK_REBOOT", "0x7700", "0x7C00", "0x7E4F", "KC_NO", "KC_TRNS", "MS_BTN1",
                     "LCTL_T(KC_A)", "0x0100", "0x99999", "nonsense", "", " ", 5, None, ["KC_A"], "KC_A " * 5):
            with self.subTest(keys=keys):
                with self.assertRaises(sf.SystemFileError):
                    parse(shortcuts={"copy": keys})
                with self.assertRaises(sf.SystemFileError):
                    parse(launcher={**GOOD["launcher"], "keys": keys})

    def test_damaged_files(self):
        for changes in ({"kloopy_system": 2}, {"kloopy_system": 0}, {"kloopy_system": True}, {"kloopy_system": "1"},
                        {"name": ""}, {"name": "x" * 41}, {"name": "a\nb"}, {"name": "a\u202eb"}, {"name": 3},
                        {"launcher": None}, {"launcher": {}}, {"launcher": {**GOOD["launcher"], "wait_ms": 10 ** 9}},
                        {"launcher": {**GOOD["launcher"], "wait_ms": 1.5}}, {"shortcuts": []}, {"shortcuts": None},
                        {"shortcuts": {"../copy": "KC_A"}}, {"instead": {"copy": "KC_A"}}):
            with self.subTest(changes=changes), self.assertRaises(sf.SystemFileError):
                parse(**changes)
        for data in (b"", b"[]", b"3", b"{", b"\xff\xfe", b"[" * 20000, b'{"name": "a", "name": "b"}', b" " * (sf.MAX_BYTES + 1)):
            with self.subTest(data=data[:20]), self.assertRaises(sf.SystemFileError):
                sf.parse(data)

    def test_kloopys_own(self):
        ids = {row[0] for row in cs.ACTION_NAMES}
        self.assertEqual(len(ids), len(cs.ACTION_NAMES))
        self.assertEqual(tuple(sf.BUILT_IN), ("KDE / Linux", "GNOME", "Windows", "macOS"))
        used = set()
        for f in sf.BUILT_IN.values():
            self.assertFalse(f.ignored)
            self.assertLessEqual(set(f.shortcuts) | set(f.instead), ids, f.name)
            used |= set(f.shortcuts)
        self.assertEqual(used, ids)


if __name__ == "__main__":
    unittest.main()
