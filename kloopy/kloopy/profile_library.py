"""The saved profiles and automatic backups as lists: what each file is, and renaming, copying,
notes and tidying up. Used by the Profiles tab and the import window. No Qt windows in here.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from . import backup_origin
from .profiles import ProfileStore, _slugify

KEEP_BACKUPS = 30  # "Tidy up" keeps the newest ones of each trackball

_BACKUP_REASONS = (("pre_flash", "before flashing"), ("pre_undo", "before Undo"),
                   ("pre_import_", "before importing "), ("pre_profile_", "before the profile "),
                   ("not_written_", "couldn't be written: "), ("pre_factory_reset", "before resetting the button map"),
                   ("pre_keyboard_layout", "before changing the keyboard layout"), ("pre_training", "before the training"),
                   ("pre_copy", "before copying from another trackball"),
                   ("cli_import_", "before importing "))
_LAYER_REASONS = ((r"pre_kde_layer(\d+)", r"before setting up layer \1 for KDE"),
                  (r"copy_layer_(\d+)_to_(\d+)", r"before copying layer \1 to layer \2"),
                  (r"move_layer_(\d+)_to_(\d+)", r"before moving layer \1 to layer \2"),
                  (r"swap_wheels_layer_(\d+)", r"before swapping the wheels on layer \1"),
                  (r"restore_layer_(\d+)", r"before restoring the defaults of layer \1"),
                  (r"clear_layer_(\d+)", r"before clearing layer \1"),
                  (r"left_hand_layer", r"before converting the left-hand layer"),
                  (r"(left|right)_wheel_on_layers", r"before changing the \1 wheel on other layers"),
                  (r"(left|right)_hand", r"before setting up for the \1 hand"),
                  (r"pre_(.+)", r"before \1"))  # one this version doesn't know


def backup_reason(stem: str) -> str:
    """"backup_aplus_20261224-135237_pre_import_vlc" → "before importing vlc"."""
    reason = re.sub(r"^backup_[a-z0-9]+_\d{8}-\d{6}_", "", stem)
    for start, words in _BACKUP_REASONS:
        if reason.startswith(start):
            return words + (reason[len(start):] if start.endswith("_") else "")
    for pattern, words in _LAYER_REASONS:
        if re.fullmatch(pattern, reason):
            return re.sub(pattern, words, reason).replace("_", " ")
    return reason.replace("_", " ")


@dataclass(frozen=True)
class Entry:
    path: Path
    name: str  # a profile's own name; a backup's reason
    device: str
    when: str  # "2026-12-24 13:52", sorts as text
    contents: str
    notes: str = ""
    origin: str = ""  # backups: a mark of the trackball it is from; "" = not known
    trackball: str = ""  # backups: the name the user had given it


_cache: Dict[Path, Tuple[Tuple[int, int], Optional[Entry]]] = {}


def _count(n: int, what: str) -> str:
    return f"{n} {what}{'' if n == 1 else 's'}"


def _contents(data: dict) -> str:
    layers = [x for x in data.get("layers") or []]
    if data.get("scope") == "layers":
        names = [re.sub(r"^L\d+:\s*", "", str(x.get("name", ""))) or f"Layer {x.get('layer')}"
                 for x in layers if isinstance(x, dict)]
        parts = [("Layer: " if len(names) == 1 else "Layers: ") + ", ".join(names)]
        macros = data.get("layer_macros")
    else:
        parts = [_count(len(layers), "layer")]
        macros = data.get("macros")
    filled = [m for m in macros or [] if isinstance(m, dict) and m.get("steps")] if isinstance(macros, list) else []
    if filled:
        parts.append(_count(len(filled), "macro"))
    if isinstance(data.get("custom_fw", data.get("aplus_custom")), dict):
        parts.append("settings")
    if isinstance(data.get("kde_mouse"), dict):
        parts.append("mouse")
    return " · ".join(parts)


def _read(path: Path, backup: bool) -> Optional[Entry]:
    try:
        st = path.stat()
        key = (st.st_mtime_ns, st.st_size)
        if path in _cache and _cache[path][0] == key:
            return _cache[path][1]
        entry = None
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if isinstance(data, dict) and isinstance(data.get("layers"), list):
            try:
                when = datetime.fromisoformat(str(data.get("created_at", ""))).replace(tzinfo=None)
            except ValueError:
                when = datetime.fromtimestamp(st.st_mtime)
            raw = data.get(backup_origin.FIELD)
            came = raw if backup and isinstance(raw, dict) else {}
            entry = Entry(path, backup_reason(path.stem) if backup else str(data.get("name") or path.stem),
                          str(data.get("device", "aplus")), f"{when:%Y-%m-%d %H:%M}", _contents(data),
                          "" if backup else str(data.get("notes") or ""), str(came.get("id") or ""),
                          str(came.get("name") or "")[:60])
    except (OSError, ValueError, RecursionError):
        return None
    _cache[path] = (key, entry)
    return entry


def entries(store: ProfileStore, backups: bool = False) -> List[Entry]:
    """Every readable file, newest first."""
    folder = store.backups_dir if backups else store.profiles_dir
    found = [e for e in (_read(p, backups) for p in folder.glob("*.json")) if e is not None]
    return sorted(found, key=lambda e: (e.when, e.path.name), reverse=True)


def unreadable(store: ProfileStore, backups: bool = False) -> List[str]:
    """The names of the files that are damaged or no profile at all."""
    folder = store.backups_dir if backups else store.profiles_dir
    return sorted(p.name for p in folder.glob("*.json") if _read(p, backups) is None and p.exists())


def _write(path: Path, data: dict) -> None:
    """Whole or not at all: a full disk must not leave half a profile."""
    tmp = path.with_suffix(".tmp")
    try:
        tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def rename(store: ProfileStore, path: Path, name: str) -> Path:
    """Only the name changes; the rest of the file stays as it is. FileExistsError if taken."""
    name = " ".join(name.split())
    if not name:
        raise ValueError("A profile needs a name.")
    new = store.profile_path(name)
    same = new.exists() and new.samefile(path)  # also "vlc" → "VLC" where case doesn't count
    if new.exists() and not same:
        raise FileExistsError(f"There is already a profile called '{name}'.")
    _write(path, {**_load(path), "name": name})
    return path.rename(new)


def copy_to_profiles(store: ProfileStore, path: Path, name: str) -> Path:
    """A copy among the saved profiles (of a profile, or of a backup worth keeping)."""
    return add(store, name, _load(path))


def add(store: ProfileStore, name: str, data: dict) -> Path:
    """A new saved profile from a profile file's contents. FileExistsError if the name is taken."""
    name = " ".join(name.split())
    if not name:
        raise ValueError("A profile needs a name.")
    new = store.profile_path(name)
    if new.exists():
        raise FileExistsError(f"There is already a profile called '{name}'.")
    _write(new, {**{k: v for k, v in data.items() if k != backup_origin.FIELD}, "name": name})
    return new


def free_name(store: ProfileStore, name: str) -> str:
    """"VLC" → "VLC (copy)", "VLC (copy 2)" …"""
    n = 1
    while True:
        new = f"{name} (copy)" if n == 1 else f"{name} (copy {n})"
        if not (store.profiles_dir / f"{_slugify(new)}.json").exists():
            return new
        n += 1


def set_notes(path: Path, notes: str) -> None:
    _write(path, {**_load(path), "notes": notes.strip()})


def old_backups(store: ProfileStore, keep: int = KEEP_BACKUPS) -> List[Entry]:
    """What "Tidy up" removes: all but the newest `keep` of each trackball (of each model, where the
    file doesn't say which trackball). Previews that couldn't be written stay: they are the only copy."""
    seen: Dict[str, int] = {}
    out = []
    for e in entries(store, backups=True):
        if "_not_written_" in e.path.stem:
            continue
        which = e.origin or e.device
        seen[which] = seen.get(which, 0) + 1
        if seen[which] > keep:
            out.append(e)
    return out
