"""System files: which keys do what on a desktop or system. Values only, never code.

A system file is JSON: a name, how the system starts a program by name, and the keys for actions that Kloopy
knows (convert_system.ACTION_NAMES). It holds no code, no paths and no links. Every value is checked here, and
a file that fails a check is refused as a whole, as with the guide's themes (docs/DECISIONS.md 23 and 25).

Only plain keys with modifiers are allowed: nothing that starts a macro, changes a layer or restarts the
trackball. Kloopy's own files are in kloopy/data/systems. No window code.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Tuple

from .keycodes import parse_keycode

FORMAT = 1  # "kloopy_system": what this Kloopy reads; higher is refused
MAX_BYTES = 32 * 1024
MAX_NAME = 40
MAX_KEYS = 4  # for one action
WAIT_MS = (50, 5000)
KEYS = ("kloopy_system", "name", "launcher", "shortcuts", "instead")
ID_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,40}")
SHIPPED = ("kde", "gnome", "windows", "macos")  # also the order in lists


class SystemFileError(ValueError):
    """A system file that can't be used; the message says why, for the user."""


@dataclass(frozen=True)
class SystemFile:
    name: str
    launcher: Tuple[str, str, int]  # what to call it, its keys, how long it takes to open (ms)
    shortcuts: Dict[str, Tuple[int, ...]]  # action id: its keys; the first is used, the others are recognised
    instead: Dict[str, Tuple[int, ...]]  # action id: what to offer, as the system has nothing that is the same
    ignored: List[str] = field(default_factory=list, compare=False)  # what a later Kloopy may know


def _shown(text: object, limit: int = 40) -> str:
    out = "".join(ch if unicodedata.category(ch)[0] != "C" else "?" for ch in str(text))
    return out if len(out) <= limit else out[:limit - 1] + "…"


def _once(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise SystemFileError(f"\"{_shown(key)}\" is in the file twice.")
        out[key] = value
    return out


def _text(value: object, what: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SystemFileError(f"The {what} is missing.")
    value = value.strip()
    if len(value) > MAX_NAME or any(unicodedata.category(ch)[0] == "C" or ch in "\u2028\u2029" for ch in value):
        raise SystemFileError(f"The {what} must be plain text of at most {MAX_NAME} characters.")
    return value


def key_code(text: str) -> int:
    """A plain key with or without modifiers; SystemFileError for anything else."""
    try:
        code = parse_keycode(text)
    except ValueError:
        code = 0
    key = code & 0xFF  # below: keyboard and media keys, then the modifiers; between them are mouse keys
    if not 0x0004 <= code <= 0x1FFF or not (0x04 <= key <= 0xC2 or 0xE0 <= key <= 0xE7):
        raise SystemFileError(f"\"{_shown(text)}\" isn't a key or shortcut that a system file may use.")
    return code


def _key_lists(raw: object, what: str) -> Dict[str, Tuple[int, ...]]:
    if not isinstance(raw, dict):
        raise SystemFileError(f"\"{what}\" must be a list of actions with their keys.")
    out = {}
    for action, text in raw.items():
        if not ID_RE.fullmatch(action):
            raise SystemFileError(f"\"{_shown(action)}\" isn't the name of an action.")
        if not isinstance(text, str) or not 1 <= len(text.split()) <= MAX_KEYS:
            raise SystemFileError(f"\"{action}\" needs one to {MAX_KEYS} shortcuts, with a space between them.")
        out[action] = tuple(key_code(t) for t in text.split())
    return out


def parse(data: bytes) -> SystemFile:
    if len(data) > MAX_BYTES:
        raise SystemFileError(f"The file is larger than a system file can be ({MAX_BYTES // 1024} KB).")
    try:
        raw = json.loads(data.decode("utf-8"), object_pairs_hook=_once)
    except SystemFileError:
        raise
    except (ValueError, RecursionError):
        raise SystemFileError("The file isn't valid JSON in UTF-8.") from None
    version = raw.get("kloopy_system") if isinstance(raw, dict) else None
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        raise SystemFileError("The file isn't a Kloopy system file (\"kloopy_system\": 1 is missing).")
    if version > FORMAT:
        raise SystemFileError("This file was made for a newer Kloopy.")
    launcher = raw.get("launcher")
    if not isinstance(launcher, dict):
        raise SystemFileError("The file doesn't say how the system starts a program (\"launcher\").")
    wait = launcher.get("wait_ms")
    if isinstance(wait, bool) or not isinstance(wait, int) or not WAIT_MS[0] <= wait <= WAIT_MS[1]:
        raise SystemFileError(f"\"wait_ms\" must be a whole number from {WAIT_MS[0]} to {WAIT_MS[1]}.")
    keys = _text(launcher.get("keys"), "launcher's shortcut")
    key_code(keys)
    shortcuts = _key_lists(raw.get("shortcuts"), "shortcuts")
    instead = _key_lists(raw.get("instead", {}), "instead")
    both = sorted(set(shortcuts) & set(instead))
    if both:
        raise SystemFileError(f"\"{both[0]}\" can't be in \"shortcuts\" and in \"instead\".")
    return SystemFile(_text(raw.get("name"), "system's name"), (_text(launcher.get("label"), "launcher's name"), keys, wait),
                      shortcuts, instead, [_shown(k, 30) for k in raw if k not in KEYS])


def read(path: Path) -> SystemFile:
    try:
        with open(path, "rb") as f:
            data = f.read(MAX_BYTES + 1)
    except OSError:
        raise SystemFileError("The file can't be read.") from None
    return parse(data)


def _shipped() -> Dict[str, SystemFile]:
    from .resources import DATA_DIR

    files = [read(DATA_DIR / "systems" / f"{name}.json") for name in SHIPPED]
    return {f.name: f for f in files}


BUILT_IN: Dict[str, SystemFile] = _shipped()  # by name: "KDE / Linux", "Windows", "macOS"
