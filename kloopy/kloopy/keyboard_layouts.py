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

Each keyboard is a file in data/keyboards/, so a new one needs no code (README.md there).
Macs place many characters elsewhere (@ on a German Mac is Option+L), so they have files of their own. macOS takes a
trackball for a US-style keyboard, where the key below Esc and the extra key are the other way round.
"""

from __future__ import annotations

import configparser
import contextlib
import json
import logging
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, Iterator, List, Optional, Sequence, Tuple

from .keycodes import key_signs_shown, set_key_signs
from .macros import MacroError, MacroSlot, MacroStep
from .resources import DATA_DIR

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


KEYBOARDS_DIR = DATA_DIR / "keyboards"
ISO = "iso"  # in the files: the key that US keyboards don't have


@dataclass(frozen=True)
class Layout:
    """One file of data/keyboards/. A space in a row: no character that Linux and Windows agree on."""

    key: str
    name: str
    plain: str
    shift: str
    iso: str = ""  # the extra key: alone, with Shift
    altgr: Dict[str, str] = field(default_factory=dict)  # character → the US character of its key, or "iso"
    altgr_shift: Dict[str, str] = field(default_factory=dict)
    dead: str = ""  # characters that wait for the next key
    printed: Dict[str, str] = field(default_factory=dict)  # for a space in `plain`: the US character of the key → its sign
    xkb: Tuple[str, ...] = ()  # Linux: "de", or with a variant "de(nodeadkeys)"
    windows: Tuple[str, ...] = ()  # Windows: the layout's number, "0407"
    mac: Tuple[str, ...] = ()  # macOS: the layout's name in its settings files, "German"


def read_layout(path: Path) -> Layout:
    """ValueError for a file that can't be right."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if "based_on" in data:
        base = json.loads((path.parent / f"{data['based_on']}.json").read_text(encoding="utf-8"))
        data = {**base, **data}
    lay = Layout(path.stem, data["name"], "".join(data["plain"]), "".join(data["shift"]), data.get("iso", ""),
                 data.get("altgr", {}), data.get("altgr_shift", {}), data.get("dead", ""),
                 data.get("printed", {}), tuple(data.get("xkb", ())), tuple(data.get("windows", ())), tuple(data.get("mac", ())))
    on = {*lay.altgr.values(), *lay.altgr_shift.values(), *lay.printed}
    if (len(lay.plain), len(lay.shift)) != (len(_HID), len(_HID)) or len(lay.iso) not in (0, 2) \
            or not on <= {ISO, *_US_PLAIN}:
        raise ValueError(f"{path.name}: rows or keys are wrong")
    return lay


def _read_all(folder: Path) -> Dict[str, Layout]:
    """US first, then those for this computer's system, by name. A file that can't be read is left out."""
    found = {US: Layout(US, "US", _US_PLAIN, _US_SHIFT, xkb=("us",), windows=("0409",),
                        mac=("US", "ABC", "Australian", "Canadian"))}
    for path in sorted(folder.glob("*.json")):
        try:
            found[path.stem] = read_layout(path)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            logging.getLogger("kloopy").warning("Keyboard layout left out: %s (%s)", path.name, exc)
    return dict(sorted(found.items(), key=lambda kv: (kv[0] != US, bool(kv[1].mac) != (sys.platform == "darwin"),
                                                         kv[1].name)))


LAYOUTS: Dict[str, Layout] = _read_all(KEYBOARDS_DIR)

Atom = Tuple[Tuple[str, object], ...]  # what one character is stored as, as (kind, value) of its steps


def _atoms(lay: Layout) -> Dict[str, Atom]:
    """Character → its steps. Without AltGr comes first, as it is shorter."""
    out: Dict[str, Atom] = {c: (("text", c),) for c in " \n\t"}

    def add(char: str, atom: Atom) -> None:
        if char != " ":
            out.setdefault(char, atom + ((("text", " "),) if char in lay.dead else ()))

    for typed, stored in ((lay.plain, _US_PLAIN), (lay.shift, _US_SHIFT)):
        for char, us in zip(typed, stored):
            add(char, (("text", us),))
    for i, char in enumerate(lay.iso):
        tap = (("tap", ISO_KEY),)
        add(char, (("down", SHIFT), *tap, ("up", SHIFT)) if i else tap)
    for chars, shift in ((lay.altgr, False), (lay.altgr_shift, True)):
        for char, on in chars.items():
            code = ISO_KEY if on == ISO else _HID[_US_PLAIN.index(on)]
            keys = (("down", ALTGR), ("tap", code), ("up", ALTGR))
            add(char, (("down", SHIFT), *keys, ("up", SHIFT)) if shift else keys)
    return out


_ATOMS = {key: _atoms(lay) for key, lay in LAYOUTS.items()}


def key_of_sign(char: str, key: str) -> Optional[int]:
    """The key, by its US name, that has this sign on it, alone or with Shift; None: it needs AltGr, or there is none."""
    lay = LAYOUTS[known(key)]
    for row in (lay.plain, lay.shift):
        if char != " " and char in row:
            code = _HID[row.index(char)]
            return _KEYS_BACK[lay.key].get(code, code)
    return ISO_KEY if char and char in lay.iso else None


def code_of_sign(char: str, key: str) -> Optional[int]:
    """What to assign so that this sign comes out: its key, with Shift where it needs it. None: only a macro can type
    it (AltGr), or nothing can (cannot_type)."""
    code, lay = key_of_sign(char, key), LAYOUTS[known(key)]
    if code is None:
        return None
    alone = char in lay.plain or char in lay.iso[:1] or char.isalpha() and char.lower() in lay.plain
    return code if alone else 0x0200 | code


def without_key(key: str) -> List[int]:
    """The keys, by their US names, whose sign is on no key of its own with this layout: a shortcut with one of them
    goes to some other key, so it may do nothing or something else."""
    lay = LAYOUTS[known(key)]
    return [code for char, code in zip(_US_PLAIN, _HID)
            if not char.isdigit() and char not in lay.plain and not (char == "=" and "+" in lay.plain)
            or char in lay.plain and _KEYS[lay.key][code] != _HID[lay.plain.index(char)] and not char.isdigit()]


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


def _basic_part(code: int) -> bool:
    """Whether the low byte is a key: alone, with modifiers, or the tap of a Mod-Tap or Layer-Tap key."""
    return 0 <= code < 0x5000


def stored_code(code: int, key: str) -> int:
    """The keycode the trackball needs so that a computer with this layout gets `code`, named as on a US keyboard."""
    return code & 0xFF00 | _KEYS[known(key)].get(code & 0xFF, code & 0xFF) if _basic_part(code) else code


def meant_code(code: int, key: str) -> int:
    """The other way round: what a stored keycode does on a computer with this layout."""
    return code & 0xFF00 | _KEYS_BACK[known(key)].get(code & 0xFF, code & 0xFF) if _basic_part(code) else code


def key_signs(key: str) -> Dict[int, str]:
    """What the keys type on a computer with this layout, by their US names: {KC_SCLN: "Ö"} for German. Only those that
    differ from a US keyboard. Everything that shows a key takes its sign from here, through show_signs(); what a
    keycode means and what is stored don't change (DECISIONS 22)."""
    lay = LAYOUTS[known(key)]
    if lay.key == US:
        return {}
    out = {}
    for us, code in zip(_US_PLAIN, _HID):
        i = _HID.index(stored_code(code, lay.key))
        sign = lay.plain[i] if lay.plain[i] != " " else lay.printed.get(_US_PLAIN[i], "")
        if sign and sign != us:
            out[code] = sign.upper() if sign.upper() == lay.shift[i] else sign  # like the letters: Ö, but ß
    if lay.iso:
        out[ISO_KEY] = lay.iso[0]
    return out


def show_signs(key: str) -> None:
    """From now on, name keys as on a computer with this layout, everywhere in this process."""
    set_key_signs(key_signs(key))


@contextlib.contextmanager
def signs_of(key: str) -> Iterator[None]:
    """The same for a moment: a macro can be for another layout than the trackball's shortcuts."""
    before = key_signs_shown()
    show_signs(key)
    try:
        yield
    finally:
        set_key_signs(before)


def meant_keymap(rows: Iterable[Sequence[int]], key: str) -> List[List[int]]:
    return [[meant_code(c, key) for c in row] for row in rows]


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


_WINDOWS = {int(number, 16): lay.key for lay in LAYOUTS.values() for number in lay.windows}
_MAC = {name: lay.key for lay in LAYOUTS.values() for name in lay.mac}
_XKB = {name: lay.key for lay in LAYOUTS.values() for name in lay.xkb}


def _from_xkb(layout: str, variant: str) -> Tuple[Optional[str], str]:
    name = f"{layout}({variant})" if variant else layout
    return _XKB.get(name), name


def _mac_active() -> str:
    """The name of the active layout on macOS, "German"; "" if unknown. Only for the main thread."""
    try:
        import ctypes as c

        carbon = c.CDLL("/System/Library/Frameworks/Carbon.framework/Carbon")
        core = c.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        carbon.TISCopyCurrentKeyboardLayoutInputSource.restype = c.c_void_p
        carbon.TISGetInputSourceProperty.restype = c.c_void_p
        carbon.TISGetInputSourceProperty.argtypes = [c.c_void_p, c.c_void_p]
        core.CFStringGetCString.restype = c.c_bool
        core.CFStringGetCString.argtypes = [c.c_void_p, c.c_char_p, c.c_long, c.c_uint32]
        core.CFRelease.argtypes = [c.c_void_p]
        source = carbon.TISCopyCurrentKeyboardLayoutInputSource()
        if not source:
            return ""
        try:
            name = carbon.TISGetInputSourceProperty(source, c.c_void_p.in_dll(carbon, "kTISPropertyInputSourceID"))
            text = c.create_string_buffer(256)
            if not name or not core.CFStringGetCString(name, text, 256, 0x08000100):  # UTF-8
                return ""
            return text.value.decode("utf-8", "replace").removeprefix("com.apple.keylayout.")
        finally:
            core.CFRelease(source)
    except (AttributeError, OSError, ValueError):
        return ""


def _kde_active() -> int:
    """Which of the layouts set up in Plasma is on: 0 for the first one, also if it can't be asked."""
    try:
        from PyQt6.QtDBus import QDBusConnection, QDBusMessage

        ask = QDBusMessage.createMethodCall("org.kde.keyboard", "/Layouts", "org.kde.KeyboardLayouts", "getLayout")
        ask.setAutoStartService(False)
        got = QDBusConnection.sessionBus().call(ask, timeout=500).arguments()
        return got[0] if len(got) == 1 and type(got[0]) is int and got[0] >= 0 else 0
    except (ImportError, RuntimeError):
        return 0


def detect() -> Optional[str]:
    """The layout this computer seems to use, to suggest it; None if unknown or not in our list."""
    return computer_layout()[0]


def computer_layout() -> Tuple[Optional[str], str]:
    """(our layout or None, the system's own name for it or ""). A name without a layout: one that Kloopy doesn't know.
    On KDE the active one, elsewhere on Linux the first one that is set up."""
    if sys.platform == "win32":
        try:
            import ctypes

            # the high word is the layout, the low word only the input language
            number = (ctypes.windll.user32.GetKeyboardLayout(0) >> 16) & 0xFFFF
            return _WINDOWS.get(number), f"{number:04X}" if number else ""
        except (AttributeError, OSError):
            return None, ""
    if sys.platform == "darwin":
        name = _mac_active()
        return _MAC.get(name), name
    try:
        kde = configparser.ConfigParser(strict=False, interpolation=None)
        kde.read(Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "kxkbrc", encoding="utf-8")
        if kde.get("Layout", "Use", fallback="") == "true" and kde.get("Layout", "LayoutList", fallback=""):
            lists = [kde.get("Layout", k, fallback="").split(",") for k in ("LayoutList", "VariantList")]
            n = _kde_active()
            if n >= len(lists[0]):
                n = 0
            return _from_xkb(*(names[n].strip() if n < len(names) else "" for names in lists))
        system = Path("/etc/X11/xorg.conf.d/00-keyboard.conf").read_text(encoding="utf-8")
    except (OSError, ValueError, configparser.Error):
        return None, ""
    found = {k: v.split(",")[0].strip() for k, v in re.findall(r'"Xkb(Layout|Variant)"\s+"([^"]*)"', system)}
    return _from_xkb(found.get("Layout", ""), found.get("Variant", ""))


__all__ = ["LAYOUTS", "US", "Layout", "cannot_type", "code_of_sign", "computer_layout", "depends_on_layout", "detect", "key_signs", "known", "meant_code", "meant_keymap",
           "show_signs", "signs_of", "stored_code", "stored_slot", "to_stored", "to_typed", "typed_slot"]
