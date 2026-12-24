"""Open and save dialogs that start where the user was last time (per kind of file)."""

from __future__ import annotations

from pathlib import Path
from typing import Optional, Tuple

from PyQt6.QtWidgets import QFileDialog, QWidget

from .profiles import ProfileStore
from .resources import FROZEN, REPO_DIR

_store: Optional[ProfileStore] = None


def use_store(store: ProfileStore) -> None:
    """Where the last folders are remembered (ui_state.json); set by the main window."""
    global _store
    _store = store


def kloopy_dir() -> Path:
    """Where the first open dialog starts: Kloopy's own folder (with presets/ and firmware/);
    in the installed app, which hides those, the settings folder with profiles and backups."""
    if FROZEN or not REPO_DIR.is_dir():
        return _store.base_dir if _store is not None else Path.home()
    return REPO_DIR


def last_dir(key: str, default: Path) -> Path:
    dirs = _store.load_ui_state().get("last_dirs") if _store is not None else None
    saved = dirs.get(key) if isinstance(dirs, dict) else None
    if isinstance(saved, str) and Path(saved).is_dir():
        return Path(saved)
    return default


def remember_dir(key: str, chosen: str) -> None:
    if _store is None or not chosen:
        return
    dirs = _store.load_ui_state().get("last_dirs")
    _store.update_ui_state(last_dirs={**(dirs if isinstance(dirs, dict) else {}), key: str(Path(chosen).parent)})


def open_file(parent: QWidget, key: str, title: str, filters: str) -> str:
    """The chosen file, or "". `key` names the kind of file: layout, recipe, firmware."""
    fn, _ = QFileDialog.getOpenFileName(parent, title, str(last_dir(f"open_{key}", kloopy_dir())), filters)
    remember_dir(f"open_{key}", fn)
    return fn


def save_file(parent: QWidget, key: str, title: str, name: str, filters: str) -> Tuple[str, str]:
    """(chosen file or "", chosen filter)."""
    fn, chosen = QFileDialog.getSaveFileName(
        parent, title, str(last_dir(f"save_{key}", Path.home()) / name), filters)
    remember_dir(f"save_{key}", fn)
    return fn, chosen
