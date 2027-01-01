"""The files in data/keyboards/: complete, and the same as this Linux computer's own tables (libxkbcommon)."""

import ctypes as C
import ctypes.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

import safe_env  # noqa: E402,F401  before kloopy
from tests_support import qt_app  # noqa: F401  (settings folder and paths)

from kloopy import keyboard_layouts as kl

# evdev numbers of the keys, in the order of the files, and the extra key
KEYS = [41, *range(2, 14), *range(16, 28), *range(30, 41), 43, *range(44, 54), 86]
# what a dead key and a space type (Compose); the others type themselves
DEAD = {"dead_circumflex": "^", "dead_grave": "`", "dead_tilde": "~", "dead_acute": "'", "dead_diaeresis": '"'}
KEPT = {("de", "´"), ("fr", "¨")}  # typed as ' and " on Linux; see the README


class _Names(C.Structure):
    _fields_ = [(n, C.c_char_p) for n in ("rules", "model", "layout", "variant", "options")]


def _library():
    name = ctypes.util.find_library("xkbcommon") if sys.platform.startswith("linux") else None
    if not name:
        return None
    lib = C.CDLL(name)
    ptr, u32 = C.c_void_p, C.c_uint32
    for func, result, args in (
            ("xkb_context_new", ptr, [C.c_int]),
            ("xkb_keymap_new_from_names", ptr, [ptr, C.POINTER(_Names), C.c_int]),
            ("xkb_keymap_key_get_syms_by_level", C.c_int, [ptr, u32, u32, u32, C.POINTER(C.POINTER(u32))]),
            ("xkb_keysym_to_utf32", u32, [u32]), ("xkb_keysym_get_name", C.c_int, [u32, C.c_char_p, C.c_size_t])):
        getattr(lib, func).restype, getattr(lib, func).argtypes = result, args
    return lib


XKB = _library()


def _keymap(name):
    layout, _, variant = name.partition("(")
    names = _Names(b"evdev", b"pc105", layout.encode(), variant.rstrip(")").encode(), b"")
    return XKB.xkb_keymap_new_from_names(XKB.xkb_context_new(0), C.byref(names), 0)


def _typed(keymap, key, level):
    """(character, whether the key is dead)"""
    syms = C.POINTER(C.c_uint32)()
    if XKB.xkb_keymap_key_get_syms_by_level(keymap, KEYS[key] + 8, 0, level, C.byref(syms)) < 1:
        return "", False
    name = C.create_string_buffer(64)
    XKB.xkb_keysym_get_name(syms[0], name, 64)
    sym = name.value.decode()
    if sym.startswith("dead_"):
        return DEAD.get(sym, sym), True
    return chr(XKB.xkb_keysym_to_utf32(syms[0])), False


def _places(lay):
    """(level, key, character) of everything a file says."""
    for level, row in enumerate((lay.plain, lay.shift)):
        yield from ((level, i, c) for i, c in enumerate(row) if c != " ")
        yield from ((level, 47, c) for c in lay.iso[level:level + 1])
    for level, chars in ((2, lay.altgr), (3, lay.altgr_shift)):
        for c, on in chars.items():
            yield level, 47 if on == kl.ISO else kl._US_PLAIN.index(on), c


class FileTests(unittest.TestCase):
    def test_every_file_is_read(self):
        self.assertEqual({p.stem for p in kl.KEYBOARDS_DIR.glob("*.json")}, set(kl.LAYOUTS))
        self.assertEqual(next(iter(kl.LAYOUTS)), "us")
        self.assertLess({"de", "de-nodead", "gb", "fr"}, set(kl.LAYOUTS))  # in people's profiles since 0.7

    def test_no_two_claim_the_same(self):
        for field in ("xkb", "windows", "mac"):
            names = [n for lay in kl.LAYOUTS.values() for n in getattr(lay, field)]
            self.assertEqual(len(names), len(set(names)), field)

    def test_a_broken_file_is_left_out(self):
        with tempfile.TemporaryDirectory() as tmp:
            good = json.loads((kl.KEYBOARDS_DIR / "gb.json").read_text(encoding="utf-8"))
            Path(tmp, "good.json").write_text(json.dumps(good), encoding="utf-8")
            Path(tmp, "short.json").write_text(json.dumps({**good, "plain": ["abc"]}), encoding="utf-8")
            Path(tmp, "key.json").write_text(json.dumps({**good, "altgr": {"€": "€"}}), encoding="utf-8")
            Path(tmp, "text.json").write_text("{", encoding="utf-8")
            with self.assertLogs("kloopy", "WARNING") as log:
                self.assertEqual(list(kl._read_all(Path(tmp))), ["us", "good"])
            self.assertEqual(len(log.records), 3)

    @unittest.skipUnless(XKB, "needs libxkbcommon")
    def test_same_as_linux(self):
        for lay in kl.LAYOUTS.values():
            for name in lay.xkb:
                keymap = _keymap(name)
                if not keymap:
                    continue  # this computer doesn't have it
                for level, key, char in _places(lay):
                    if char in lay.dead and (lay.key, char) in KEPT:
                        continue
                    with self.subTest(layout=name, level=level, char=char):
                        self.assertEqual(_typed(keymap, key, level), (char, char in lay.dead))

    def test_same_as_macos(self):
        tables, rows = {}, []
        for line in Path(__file__).with_name("keyboards-mac.txt").read_text(encoding="utf-8").splitlines():
            if line.startswith("== "):
                rows = tables.setdefault(line[3:], [])
            elif not line.startswith("# "):
                rows.append((line[:48], line[49:]))
        self.assertEqual(kl.LAYOUTS["de-mac"].altgr["@"], "l")
        for lay in kl.LAYOUTS.values():
            for name in lay.mac:
                if name not in tables:
                    self.assertEqual(lay.key, kl.US)  # Australian and Canadian: US with other Option keys
                    continue
                for level, key, char in _places(lay):
                    chars, dead = tables[name][level]
                    # on a US-style keyboard, which macOS takes a trackball for, these two are swapped
                    key = {0: 47, 47: 0}.get(key, key)
                    with self.subTest(layout=lay.key, name=name, level=level, char=char):
                        self.assertEqual((chars[key], dead[key] == "x"), (char, char in lay.dead))

    def test_same_as_windows(self):
        tables, rows = {}, []
        for line in Path(__file__).with_name("keyboards-windows.txt").read_text(encoding="utf-8").splitlines():
            if line.startswith("== "):
                rows = tables.setdefault(line[3:], [])
            elif not line.startswith("#"):
                rows.append((line[13:61], line[62:110]))
        for lay in kl.LAYOUTS.values():
            for number in lay.windows:
                for level, key, char in _places(lay):
                    chars, dead = tables[number][level]
                    with self.subTest(layout=lay.key, number=number, level=level, char=char):
                        self.assertEqual((chars[key], dead[key] == "x"), (char, char in lay.dead))


if __name__ == "__main__":
    unittest.main()
