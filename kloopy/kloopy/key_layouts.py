"""The keyboard layout of the computer a trackball is used on, for buttons, gestures, wheels, Tap / Hold and drag
actions.

A trackball sends key positions, so "Undo (Ctrl+Z)" has to be stored as Ctrl+Y for a German computer. Kloopy, its
profiles and its backups hold what a key means. It is translated in one place, where keys go to the trackball and
come from it: hid_device.py for the button map, custom_channel.py for the settings. The trackball keeps no layout;
it is kept here, on this computer, by serial number (key_layouts.json). Without one it is US, where both are the same.

So after choosing another layout there are two ways to go on, and the user is asked:

- the keys do the same as before: write the profile again, which stores other keys (what `changes` lists)
- the trackball keeps its keys: read it again, and the names change

Macros have a layout of their own each (keyboard_layouts.py), as their text depends on it too. No window code.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Dict, List, Optional

from .keyboard_layouts import US, known, meant_code, stored_code, without_key
from .macros import write_file
from .platform_support import make_private

FILE = "key_layouts.json"


def _path(base: Optional[Path]) -> Path:
    if base is None:
        from .profiles import default_config_dir  # late import: profiles needs modules that use this one

        base = default_config_dir()
    return base / FILE


def _load(base: Optional[Path]) -> Dict[str, str]:
    try:
        data = json.loads(_path(base).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, str)} if isinstance(data, dict) else {}


def chosen(serial: Optional[str], base: Optional[Path] = None) -> Optional[str]:
    """None: the user hasn't chosen one for this trackball."""
    key = _load(base).get(serial) if serial else None
    return None if key is None else known(key)


def get(serial: Optional[str], base: Optional[Path] = None) -> str:
    return chosen(serial, base) or US


def put(serial: str, key: str, base: Optional[Path] = None) -> None:
    """ValueError for a trackball without a serial number: Kloopy couldn't recognise it again."""
    if not serial:
        raise ValueError("This trackball reports no serial number, so Kloopy can't recognise it again.")
    data = _load(base)
    data[serial] = known(key)
    path = _path(base)
    make_private(path.parent)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def forget(serial: str, base: Optional[Path] = None) -> None:
    """As if none had been chosen."""
    data = _load(base)
    if data.pop(serial, None) is not None:
        write_file(_path(base), json.dumps(data, indent=2) + "\n")


def changes(profile, old: str, new: str) -> List:
    """The places (convert_system.Entry, macros left out) that need another key on the trackball to do the same
    with the layout `new` as with `old`. `profile` holds what the keys mean with `old`."""
    from . import convert_system as cs

    return [e for e in cs.convert_setup(profile, cs.LINUX, cs.LINUX).entries
            if e.kind != "macro" and stored_code(e.old, old) != stored_code(e.old, new)]


def unreliable(profile, new: str, reads) -> List[int]:
    """What the setup sends that has no key of its own with the layout `new`. reads: code → what it means then."""
    from . import convert_system as cs

    odd = set(without_key(new))
    codes = (reads(e.old) for e in cs.convert_setup(profile, cs.LINUX, cs.LINUX).entries if e.kind != "macro")
    return list(dict.fromkeys(c for c in codes if c <= 0x1FFF and c & 0xFF in odd))


def reads_as(code: int, old: str, new: str) -> int:
    """What a key that means `code` with the layout `old` means with `new`, if the trackball keeps it."""
    return meant_code(stored_code(code, old), new)
