"""The user's own names for their trackballs, such as "Desk" and "Travel".

Kept on this computer only (trackball-names.json in the settings folder), by USB serial number: the
name stays with the trackball through flashing, other USB ports and copying another one's setup to it.
A trackball that reports no serial number can't have one.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional

from .hid_device import DiscoveredDevice
from .platform_support import make_private
from .profiles import default_config_dir

FILE_NAME = "trackball-names.json"
SCHEMA = "kloopy-trackball-names-v1"
MAX_LENGTH = 24


@dataclass(frozen=True)
class Called:
    """What a window calls the trackball it is about."""

    screen: str  # can hold the end of the serial number, so never for the log or for files
    log: str  # the user's name for it, or the model
    name: str = ""  # only the user's name for it


def _path(base: Optional[Path]) -> Path:
    return (base or default_config_dir()) / FILE_NAME


def _load(base: Optional[Path]) -> Dict[str, str]:
    try:
        raw = json.loads(_path(base).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    names = raw.get("names") if isinstance(raw, dict) and raw.get("schema") == SCHEMA else None
    return {k: clean(v) for k, v in names.items() if isinstance(v, str)} if isinstance(names, dict) else {}


def clean(name: str) -> str:
    return " ".join("".join(c if c.isprintable() else " " for c in name).split())[:MAX_LENGTH].strip()


def get(serial: Optional[str], base: Optional[Path] = None) -> str:
    return _load(base).get(serial, "") if serial else ""


def put(serial: str, name: str, base: Optional[Path] = None) -> str:
    """Returns the name as it was stored; "" removes it. ValueError: another trackball has it already."""
    if not serial:
        raise ValueError("This trackball reports no serial number, so Kloopy can't recognise it again.")
    names, name = _load(base), clean(name)
    if name and any(k != serial and v.casefold() == name.casefold() for k, v in names.items()):
        raise ValueError(f"Another trackball is already called “{name}”.")
    names.pop(serial, None)
    if name:
        names[serial] = name
    path = _path(base)
    make_private(path.parent)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"schema": SCHEMA, "names": names}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return name


def title(d: DiscoveredDevice, alone: bool = True, base: Optional[Path] = None) -> str:
    """For lists: "Desk (A+)". Without a name "A+", or if there are more of its model, what tells them
    apart: "A+ …1A2B, USB 3-1.1"."""
    name, model = get(d.serial, base), d.model.short_name.removeprefix("Ploopy ")
    if name:
        return f"{name} ({model})"
    marks = [f"…{d.short_serial}"] * bool(d.serial) + [f"USB {d.usb_port}"] * bool(d.usb_port)
    return model if alone or not marks else f"{model} {', '.join(marks)}"


def called(d: DiscoveredDevice, alone: bool = True, base: Optional[Path] = None) -> Called:
    name = get(d.serial, base)
    return Called(title(d, alone, base), name or d.model.short_name.removeprefix("Ploopy "), name)


def only_model(short_name: str) -> Called:
    """Nothing is known but the model."""
    return Called(short_name, short_name.removeprefix("Ploopy "))
