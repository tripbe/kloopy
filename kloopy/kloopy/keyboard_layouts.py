"""Text in macros for keyboards other than a US one.

A trackball sends key positions; the computer's keyboard layout decides which character comes out. In a
macro, text is stored as the character each key has on a US keyboard. So for a German computer "z" has to
be stored as "y". This module translates between the text as it should appear ("typed") and the steps as
they are stored ("stored"), both ways. The firmware knows nothing about it.

- A key alone or with Shift stays one character of text (1 byte).
- The key beside the left Shift that US keyboards don't have, and characters with AltGr, become key steps.
- A key or shortcut means the letter or sign on it: Ctrl+Z is stored as Ctrl+Y for a German computer. Digits keep
  their place (on a French keyboard they need Shift, but shortcuts go by the key).
- A dead key (^ on a German keyboard) is followed by a space, which makes it appear at once.

The tables are for Linux and Windows. Macs place some characters elsewhere (@ on a German Mac is Option+L).
"""

from __future__ import annotations

import configparser
import os
import re
import sys
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from .macros import MacroError, MacroSlot, MacroStep

ALTGR, SHIFT, SPACE, ISO_KEY = 0xE6, 0xE1, 0x2C, 0x64
US = "us"

# The keys that type characters, as US characters: alone, then with Shift. The rows of the tables
# below follow the same order.
_US_PLAIN = "`1234567890-=" + "qwertyuiop[]" + "asdfghjkl;'\\" + "zxcvbnm,./"
_US_SHIFT = "~!@#$%^&*()_+" + "QWERTYUIOP{}" + "ASDFGHJKL:\"|" + "ZXCVBNM<>?"
_HID = ([0x35, *range(0x1E, 0x28), 0x2D, 0x2E]
        + [0x14, 0x1A, 0x08, 0x15, 0x17, 0x1C, 0x18, 0x0C, 0x12, 0x13, 0x2F, 0x30]
        + [0x04, 0x16, 0x07, 0x09, 0x0A, 0x0B, 0x0D, 0x0E, 0x0F, 0x33, 0x34, 0x31]
        + [0x1D, 0x1B, 0x06, 0x19, 0x05, 0x11, 0x10, 0x36, 0x37, 0x38])


@dataclass(frozen=True)
class Layout:
    key: str
    name: str
    plain: str
    shift: str
    iso: str  # the extra key: alone, with Shift
    altgr: Dict[str, object]  # character → the US character of its key, or ISO_KEY
    dead: str = ""  # characters among plain, shift and altgr that wait for the next key


LAYOUTS: Dict[str, Layout] = {lay.key: lay for lay in (
    Layout(US, "US", _US_PLAIN, _US_SHIFT, "", {}),
    Layout("de", "German",
           "^1234567890ß´" + "qwertzuiopü+" + "asdfghjklöä#" + "yxcvbnm,.-",
           "°!\"§$%&/()=?`" + "QWERTZUIOPÜ*" + "ASDFGHJKLÖÄ'" + "YXCVBNM;:_",
           "<>",
           {"{": "7", "[": "8", "]": "9", "}": "0", "\\": "-", "@": "q", "€": "e", "~": "]", "|": ISO_KEY,
            "²": "2", "³": "3", "µ": "m"},
           "^´`"),
    Layout("gb", "UK",
           "`1234567890-=" + "qwertyuiop[]" + "asdfghjkl;'#" + "zxcvbnm,./",
           "¬!\"£$%^&*()_+" + "QWERTYUIOP{}" + "ASDFGHJKL:@~" + "ZXCVBNM<>?",
           "\\|",
           {"€": "4"}),
    Layout("fr", "French",
           "²&é\"'(-è_çà)=" + "azertyuiop\x00$" + "qsdfghjklmù*" + "wxcvbn,;:!",
           "\x001234567890°+" + "AZERTYUIOP¨£" + "QSDFGHJKLM%µ" + "WXCVBN?./§",
           "<>",
           # not ~ and `: dead keys on Windows, but not on Linux. ^ has a second key that is dead on both
           {"#": "3", "{": "4", "[": "5", "|": "6", "\\": "8", "^": "9", "@": "0", "]": "-",
            "}": "=", "€": "e"},
           "¨"),
)}


LAYOUTS["de-nodead"] = replace(LAYOUTS["de"], key="de-nodead", name="German, no dead keys", dead="")

Atom = Tuple[Tuple[str, object], ...]  # what one character is stored as, as (kind, value) of its steps


def _atoms(lay: Layout) -> Dict[str, Atom]:
    """Character → its steps. Without AltGr comes first, as it is shorter."""
    out: Dict[str, Atom] = {c: (("text", c),) for c in " \n\t"}

    def add(char: str, atom: Atom) -> None:
        if char != "\x00":
            out.setdefault(char, atom + ((("text", " "),) if char in lay.dead else ()))

    for typed, stored in ((lay.plain, _US_PLAIN), (lay.shift, _US_SHIFT)):
        for char, us in zip(typed, stored):
            add(char, (("text", us),))
    for i, char in enumerate(lay.iso):
        tap = (("tap", ISO_KEY),)
        add(char, (("down", SHIFT), *tap, ("up", SHIFT)) if i else tap)
    for char, on in lay.altgr.items():
        code = on if isinstance(on, int) else _HID[_US_PLAIN.index(on)]
        add(char, (("down", ALTGR), ("tap", code), ("up", ALTGR)))
    return out


_ATOMS = {key: _atoms(lay) for key, lay in LAYOUTS.items()}


def _keys(lay: Layout) -> Dict[int, int]:
    """Key as meant, by its US name → key to press. Each key is used once, so it can be read back; a key whose
    sign has no key of its own on this layout keeps its place where that is free."""
    digits = range(0x1E, 0x28)
    place = {char: code for char, code in zip(lay.plain, _HID) if code not in digits and char not in "1234567890"}
    if "=" not in place and "+" in place:  # the key of Ctrl++ (zoom in), which is = on a US keyboard
        place["="] = place["+"]
    out = {code: place[char] for char, code in zip(_US_PLAIN, _HID) if char in place}
    free = [code for code in _HID if code not in out.values()]
    rest = [code for code in _HID if code not in out]
    out.update({code: code for code in rest if code in free})
    out.update(zip([c for c in rest if c not in free], [c for c in free if c not in rest]))
    return out


_KEYS = {key: _keys(lay) for key, lay in LAYOUTS.items()}
_KEYS_BACK = {key: {to: code for code, to in keys.items()} for key, keys in _KEYS.items()}


def _key_step(step: MacroStep, keys: Dict[int, int]) -> MacroStep:
    return MacroStep(step.kind, keys.get(int(step.value), step.value)) if step.kind in ("tap", "down", "up") else step


def depends_on_layout(steps: Iterable[MacroStep]) -> bool:
    """Whether what these steps do can differ from one keyboard layout to another."""
    return any(s.kind == "text" or s.kind in ("tap", "down", "up") and int(s.value) in _KEYS[US] for s in steps)


def known(key: object) -> str:
    """The layout's key, or US for one this version doesn't have."""
    return key if isinstance(key, str) and key in LAYOUTS else US


def cannot_type(text: str, key: str) -> List[str]:
    """The characters of `text` this layout has no key for."""
    return sorted({c for c in text if c not in _ATOMS[known(key)]})


def to_stored(steps: Iterable[MacroStep], key: str) -> List[MacroStep]:
    """What the trackball needs to hold so that a computer with this layout gets the text."""
    atoms, out = _ATOMS[known(key)], []
    for step in steps:
        if step.kind != "text":
            out.append(_key_step(step, _KEYS[known(key)]))
            continue
        missing = cannot_type(str(step.value), key)
        if missing:
            raise MacroError(f"A {LAYOUTS[known(key)].name} keyboard has no key for: {'  '.join(missing)}")
        text = ""
        for kind, value in (part for c in str(step.value) for part in atoms[c]):
            if kind == "text":
                text += value
                continue
            if text:
                out.append(MacroStep("text", text))
                text = ""
            out.append(MacroStep(kind, value))
        if text:
            out.append(MacroStep("text", text))
    return _joined(out)


def _joined(steps: Iterable[MacroStep]) -> List[MacroStep]:
    """Text beside text is one step, as it is when read from the trackball."""
    out: List[MacroStep] = []
    for step in steps:
        if step.kind == "text" and out and out[-1].kind == "text":
            out[-1] = MacroStep("text", str(out[-1].value) + str(step.value))
        else:
            out.append(step)
    return out


def to_typed(steps: Sequence[MacroStep], key: str) -> Optional[List[MacroStep]]:
    """The steps with the text as it appears on a computer with this layout. None if they can't be
    shown that way without changing them, for example a dead key without the space after it."""
    parts = [(s.kind, c) for s in steps for c in (str(s.value) if s.kind == "text" else [s.value])]
    by_length = sorted(((atom, c) for c, atom in _ATOMS[known(key)].items()), key=lambda a: -len(a[0]))
    out: List[MacroStep] = []
    i = 0
    while i < len(parts):
        for atom, char in by_length:
            if tuple(parts[i:i + len(atom)]) == atom:
                out.append(MacroStep("text", char))
                i += len(atom)
                break
        else:
            out.append(_key_step(MacroStep(*parts[i]), _KEYS_BACK[known(key)]))
            i += 1
    out = _joined(out)
    try:
        same = to_stored(out, key) == _joined(steps)
    except MacroError:
        same = False
    return out if same else None


def typed_slot(slot: MacroSlot) -> MacroSlot:
    """A stored macro for showing and editing: its text as it appears. As US if it doesn't fit its layout."""
    steps = to_typed(slot.steps, slot.layout)
    return MacroSlot(slot.name, list(slot.steps), US) if steps is None else MacroSlot(slot.name, steps, known(slot.layout))


def stored_slot(slot: MacroSlot) -> MacroSlot:
    """The other way round, for the trackball, profiles and backups."""
    return MacroSlot(slot.name, to_stored(slot.steps, slot.layout), known(slot.layout))


_WINDOWS = {0x0409: US, 0x0407: "de", 0x0809: "gb", 0x040C: "fr"}


def _from_xkb(layout: str, variant: str) -> Optional[str]:
    layout = {"at": "de"}.get(layout, layout)
    if layout == "de" and variant == "nodeadkeys":
        return "de-nodead"
    ours = {"us": ("", "altgr-weur", "altgr-intl"), "de": ("",), "gb": ("",), "fr": ("",)}
    return layout if variant in ours.get(layout, ()) else None


def detect() -> Optional[str]:
    """The layout this computer seems to use, to suggest it; None if unknown or not in our list.
    On Linux the first one that is set up, as the active one can't be asked for everywhere."""
    if sys.platform == "win32":
        try:
            import ctypes

            # the high word is the layout, the low word only the input language
            return _WINDOWS.get((ctypes.windll.user32.GetKeyboardLayout(0) >> 16) & 0xFFFF)
        except (AttributeError, OSError):
            return None
    if sys.platform == "darwin":
        return None
    try:
        kde = configparser.ConfigParser(strict=False, interpolation=None)
        kde.read(Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "kxkbrc", encoding="utf-8")
        if kde.get("Layout", "Use", fallback="") == "true" and kde.get("Layout", "LayoutList", fallback=""):
            return _from_xkb(*(kde.get("Layout", k, fallback="").split(",")[0].strip()
                               for k in ("LayoutList", "VariantList")))
        system = Path("/etc/X11/xorg.conf.d/00-keyboard.conf").read_text(encoding="utf-8")
    except (OSError, ValueError, configparser.Error):
        return None
    found = {k: v.split(",")[0].strip() for k, v in re.findall(r'"Xkb(Layout|Variant)"\s+"([^"]*)"', system)}
    return _from_xkb(found.get("Layout", ""), found.get("Variant", ""))


__all__ = ["LAYOUTS", "US", "Layout", "cannot_type", "depends_on_layout", "detect", "known", "stored_slot", "to_stored", "to_typed", "typed_slot"]
