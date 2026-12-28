"""What Kloopy flashed to which trackball: file name, checksum, when, and what the trackball said afterwards.

The trackball doesn't know the file it was flashed from. It reports its build options (recipe
fingerprint) and when it was built, and older or other firmware not even that. So each record keeps
what was reported right after the flash; while the trackball still reports the same, the record holds.

Kept on this computer only (firmware-flashed.json in the settings folder), by USB serial number.
"""

from __future__ import annotations

import datetime as _dt
import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import List, Optional, Set

from .platform_support import make_private
from .profiles import default_config_dir

FILE_NAME = "firmware-flashed.json"
SCHEMA = "kloopy-flashed-v1"
KEEP = 20  # records per trackball

READY, LIBRARY, FILE = "ready-made", "library", "file"  # where the firmware came from

SURE = "sure"  # the trackball reports this very build
LIKELY = "likely"  # nothing speaks against it, but the firmware can't say exactly
OTHER = "other"  # it runs something else: flashed with another program or computer
UNKNOWN = "unknown"  # Kloopy here has never flashed this trackball


@dataclass(frozen=True)
class Flashed:
    file: str  # name only, no folder
    sha256: str
    source: str  # READY, LIBRARY, FILE
    when: str  # "2026-12-26 23:50"
    name: str = ""  # the variant's or recipe's name
    recipe_id: int = 0  # reported after the flash; 0: nothing reported
    built: str = ""  # reported: "2026-12-26 23:43", or only the day, or ""


@dataclass(frozen=True)
class Installed:
    status: str
    flashed: Optional[Flashed] = None  # the last one from here; None if UNKNOWN


def reported(tel) -> tuple:
    """(recipe id, build time) as the trackball reports them; (0, "") for other firmware."""
    if tel is None:
        return 0, ""
    return tel.recipe_id or 0, f"{tel.build_date} {tel.build_time}".strip()


def _key(model_id: str, serial: str) -> str:
    return serial or f"model:{model_id}"


def _load(base: Optional[Path]) -> dict:
    try:
        raw = json.loads(((base or default_config_dir()) / FILE_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    found = raw.get("trackballs") if isinstance(raw, dict) and raw.get("schema") == SCHEMA else None
    return found if isinstance(found, dict) else {}


def history(model_id: str, serial: str = "", base: Optional[Path] = None) -> List[Flashed]:
    """Newest first."""
    out = []
    rows = _load(base).get(_key(model_id, serial))
    for row in rows if isinstance(rows, list) else []:
        try:
            out.append(Flashed(**row))
        except TypeError:
            continue
    return out


def to_keep(base: Optional[Path] = None) -> Set[str]:
    """Checksums of the files nobody may tidy away: for each trackball the last one, and the one before
    it to go back to."""
    out: Set[str] = set()
    for rows in _load(base).values():
        shas = [r.get("sha256") for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
        out.update(shas[:1] + [s for s in shas if s != shas[0]][:1])
    return out - {None, ""}


def record(model_id: str, serial: str, file: str, sha256: str, source: str, tel, name: str = "",
           base: Optional[Path] = None, now: Optional[_dt.datetime] = None) -> Flashed:
    """After a flash that worked. tel: the telemetry read afterwards, None for other firmware."""
    recipe_id, built = reported(tel)
    new = Flashed(Path(file).name, sha256, source, f"{now or _dt.datetime.now():%Y-%m-%d %H:%M}", name, recipe_id, built)
    folder = base or default_config_dir()
    make_private(folder)
    every = _load(base)
    rows = every.get(_key(model_id, serial))
    every[_key(model_id, serial)] = [asdict(new), *(rows if isinstance(rows, list) else [])][:KEEP]
    tmp = folder / (FILE_NAME + ".tmp")
    tmp.write_text(json.dumps({"schema": SCHEMA, "trackballs": every}, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, folder / FILE_NAME)
    return new


def installed(model_id: str, serial: str, tel, base: Optional[Path] = None) -> Installed:
    """Is what Kloopy flashed last still on the trackball?"""
    last = next(iter(history(model_id, serial, base)), None)
    if last is None:
        return Installed(UNKNOWN)
    if reported(tel) != (last.recipe_id, last.built):
        return Installed(OTHER, last)
    # to the minute: a day alone, or nothing at all, fits other builds too
    return Installed(SURE if last.recipe_id and len(last.built) > 10 else LIKELY, last)
