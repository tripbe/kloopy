"""The firmware on this computer as one list, without a window: ready-made firmware, own builds, files from disk
and backups from the trackball. Also which one was on the trackball before, and what another one would change.

The window is firmware_page.py; the files are kept by firmware_manager.py, what was flashed is in firmware_log.py.
"""

from __future__ import annotations

import functools
import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from . import firmware_builder as fb
from . import firmware_log
from . import firmware_manager as fm
from . import firmware_news
from . import firmware_variants as fv
from .devices import DeviceModel

READY, BUILD, FILE, BACKUP = "ready", "build", "file", "backup"
KINDS = (READY, FILE, BUILD, BACKUP)  # in this order in the list
ON, NEWER, OLDER = "On the trackball", "Newer", "Older"  # than what is on the trackball
EXPERIMENTAL, PINNED = "Experimental", "Pinned"
GESTURE_CELLS = 8  # devices.with_gesture_cells
MORE_SETTINGS_BYTES = 224  # firmware/common/pk_more.h: taken from the macros


@dataclass(frozen=True)
class Row:
    kind: str
    title: str
    built: str  # "2026-12-26 23:43", or only the day, or ""
    where: str
    uf2: Path
    sha256: str
    about: str = ""
    marks: Tuple[str, ...] = ()
    recipe_id: int = 0
    variant_id: str = ""  # of the ready-made firmware that comes with Kloopy
    entry: Optional[fm.LibraryEntry] = None  # what the library keeps: only this can be renamed or deleted

    @property
    def key(self) -> str:
        return f"variant:{self.variant_id}" if self.entry is None else self.uf2.name


@functools.lru_cache(maxsize=64)
def _look(path: str, _size: int, _changed: int) -> Tuple[str, str]:
    data = Path(path).read_bytes()
    try:
        built = fv.uf2_built(data)
    except ValueError:
        built = ""
    return hashlib.sha256(data).hexdigest(), built


def _shipped(model: DeviceModel) -> List[Row]:
    """The ready-made firmware that comes with this Kloopy."""
    out = []
    for v in fv.variants_for(model.model_id):
        uf2 = fb.prebuilt_uf2(model, v.id)
        if uf2 is None:
            continue
        try:
            st = uf2.stat()
            sha, built = _look(str(uf2), st.st_size, st.st_mtime_ns)
        except OSError:
            continue
        out.append(Row(READY, _plain_name(v), built or fb.prebuilt_date(model.model_id, v.id), "Ready-made by Kloopy", uf2,
                       sha, v.description, (EXPERIMENTAL,) if v.experimental else (),
                       v.recipe(model.model_id).recipe_id, v.id))
    return out


def _plain_name(v: "fv.Variant") -> str:
    return v.name.replace(" (experimental)", "")


def _kept(entry: fm.LibraryEntry) -> Row:
    added = str(entry.meta.get("added_at", ""))
    if entry.from_trackball:
        what = ("Firmware, settings, buttons and macros." if entry.meta.get("settings") else "Firmware only.")
        kind, where, about = BACKUP, "Backup from the trackball", f"{what} Made on {added}."
    elif entry.from_ready:
        kind, where, about = READY, "Ready-made, kept copy", "Kept when it was flashed, so that you can go back to it."
    elif entry.from_file:
        kind, where, about = FILE, "File from disk", f"Added on {added}." if added else ""
    else:
        cloud = entry.meta.get("source") in (fm.METHOD_CLOUD, fm.METHOD_LABELS[fm.METHOD_CLOUD])
        kind, where = BUILD, "Your build, on GitHub" if cloud else "Your build"
        about = fm.describe_recipe(entry.recipe) if entry.recipe else ""
    return Row(kind, entry.title, entry.built_at, where, entry.uf2, str(entry.meta.get("uf2_sha256", "")), about,
               (PINNED,) if entry.pinned else (), int(entry.meta.get("recipe_id") or 0), "", entry)


def _is_on(row: Row, installed: firmware_log.Installed, running: Tuple[int, str]) -> bool:
    """Is this the very firmware the trackball runs? By the flash record, else by what it reports."""
    if installed.status in (firmware_log.SURE, firmware_log.LIKELY) and installed.flashed.sha256:
        return row.sha256 == installed.flashed.sha256
    recipe, built = running
    if not recipe or recipe != row.recipe_id or not built or not row.built or row.kind == BACKUP:
        return False
    # a day alone fits several own builds, but only one ready-made one
    n = min(len(built), len(row.built))
    return built[:n] == row.built[:n] and (n > 10 or row.kind == READY)


def rows(model: DeviceModel, installed: Optional[firmware_log.Installed] = None, tel=None,
         base: Optional[Path] = None) -> List[Row]:
    """Ready-made first, then files, own builds and backups, each kind newest first."""
    installed = installed or firmware_log.Installed(firmware_log.UNKNOWN)
    running = firmware_log.reported(tel)
    shipped = _shipped(model)
    here = {r.sha256 for r in shipped}
    kept = [r for r in map(_kept, fm.list_library(model.model_id, base)) if r.kind != READY or r.sha256 not in here]
    out = []
    for r in shipped + sorted(kept, key=lambda r: KINDS.index(r.kind)):
        first: Tuple[str, ...] = ()
        if _is_on(r, installed, running):
            first = (ON,)
        elif r.variant_id and r.recipe_id == running[0] and is_newer(r.built, running[1]):
            first = (NEWER,)
        elif r.variant_id and r.built and running[1] and is_newer(running[1], r.built):
            first = (OLDER,)
        out.append(Row(**{**r.__dict__, "marks": first + r.marks}))
    return out


def is_newer(built: str, than: str) -> bool:
    """than "": firmware that can't say when it was built, so older than all that can."""
    than = than or fb.REPORTS_DATE_SINCE
    n = min(len(built), len(than))
    return built[:n] > than[:n]


def update(found: List[Row]) -> Optional[Row]:
    """A newer build of what the trackball runs."""
    return next((r for r in found if NEWER in r.marks), None)


def add_file(path: Path, model: DeviceModel, base: Optional[Path] = None) -> str:
    """Check a file and keep a copy, without flashing. Returns its Row.key. Raises ValueError for a file that
    can't be right, OSError if it can't be read or kept."""
    found = fb.check_firmware_file(path, model)
    shipped = next((r for r in _shipped(model) if r.sha256 == found.sha256), None)
    return shipped.key if shipped else fm.add_file_to_library(found, model.model_id, base).uf2.name


# ---- the one before ----

@dataclass(frozen=True)
class Previous:
    flashed: firmware_log.Flashed
    row: Optional[Row]  # None: its file is no longer here

    @property
    def name(self) -> str:
        return self.row.title if self.row is not None else self.flashed.name or self.flashed.file


def previous(model: DeviceModel, serial: Optional[str], installed: firmware_log.Installed, found: List[Row],
             base: Optional[Path] = None) -> Optional[Previous]:
    """What to go back to: the firmware flashed before the present one. If the trackball was flashed elsewhere
    since, the last one from here."""
    if serial is None or installed.status == firmware_log.UNKNOWN:
        return None
    before = firmware_log.history(model.model_id, serial, base)
    if installed.status != firmware_log.OTHER:
        before = [f for f in before if f.sha256 != before[0].sha256]
    if not before:
        return None
    return Previous(before[0], next((r for r in found if r.sha256 and r.sha256 == before[0].sha256), None))


# ---- what would change ----

@dataclass
class Comparison:
    known: bool = False  # False: nothing to compare, or not possible
    changes: List[str] = field(default_factory=list)  # "Gestures per layer: off → on"
    warnings: List[str] = field(default_factory=list)  # what no longer fits
    news: List[str] = field(default_factory=list)  # new in the firmware since the one on the trackball


def running_options(model: DeviceModel, tel) -> Dict[str, fb.OptionValue]:
    """The build options of the firmware on the trackball, as far as they are known; {} if none are."""
    if tel is None:
        return {}
    out: Dict[str, fb.OptionValue] = {}
    if tel.recipe_id:
        variant = fv.variant_for_recipe_id(model.model_id, tel.recipe_id)
        entry = None if variant else fm.find_by_recipe_id(model.model_id, tel.recipe_id)
        recipe = variant.recipe(model.model_id) if variant else entry.recipe if entry else None
        if recipe is not None and not recipe.stock:
            out = dict(recipe.normalized(model).options)
    if tel.build_flags is not None:  # what it says itself counts
        out.update(hires_scroll=bool(tel.build_flags & 1), matrix_test=bool(tel.build_flags & 2),
                   nkro=bool(tel.build_flags & 4), console=bool(tel.build_flags & 8),
                   terminal=tel.has_terminal)
        if tel.build_layer_count:
            out["layer_count"] = tel.build_layer_count
    if tel.caps2 is not None:
        out.update(gesture_events=tel.has_events, layer_gestures=tel.has_layer_gestures)
    if tel.caps3 is not None:
        out["more_settings"] = tel.has_more
        out["midi"] = tel.has_midi
    return out


def _shown(opt: fb.BuildOption, value: fb.OptionValue) -> str:
    return ("on" if value else "off") if opt.is_bool else f"{value}{opt.suffix}"


def _taken(model: DeviceModel, options: Dict[str, fb.OptionValue]) -> int:
    """Bytes of the settings memory that the macros don't get, apart from what is the same in every build."""
    cells = model.real_cols + (GESTURE_CELLS if options.get("layer_gestures") else 0)
    return int(options["layer_count"]) * cells * 2 + (MORE_SETTINGS_BYTES if options.get("more_settings") else 0)


def compare(model: DeviceModel, tel, recipe: Optional[fm.Recipe], built: str = "",
            macros: Optional[Callable[[], Optional[Tuple[int, int]]]] = None) -> Comparison:
    """What flashing a build of `recipe` changes. macros(): (bytes used, bytes there are) on the trackball."""
    now = running_options(model, tel)
    if not now or recipe is None or recipe.stock:
        return Comparison()
    new = recipe.normalized(model).options
    out = Comparison(True)
    for opt in fb.options_for(model):
        if opt.key in now and opt.key in new and now[opt.key] != new[opt.key]:
            out.changes.append(f"{opt.label.replace(' (experimental)', '')}: "
                               f"{_shown(opt, now[opt.key])} → {_shown(opt, new[opt.key])}")
    if not out.changes:
        was = firmware_log.reported(tel)[1]
        n = min(len(built), len(was))
        age = "" if not n else (", newer" if built[:n] > was[:n] else ", older" if built[:n] < was[:n] else
                                ", built at the same time" if n > 10 else ", built on the same day")
        out.changes.append(f"The same build options{age}")
    out.news = firmware_news.between(model, firmware_log.reported(tel)[1], built)
    if "layer_count" not in now:
        return out
    had, gets = int(now["layer_count"]), int(new["layer_count"])
    if gets < had:
        gone = f"Layer {gets} is" if gets == had - 1 else f"Layers {gets} to {had - 1} are"
        out.warnings.append(f"This firmware has {gets} layer{'s' * (gets != 1)} instead of {had}. {gone} then "
                            "only in the backup.")
    use = macros() if macros is not None else None
    if use is not None:
        used, size = use
        room = size + _taken(model, now) - _taken(model, new)
        if used > room:
            out.warnings.append(f"Your macros need {used} bytes, and this firmware has room for {max(0, room)}. They "
                                "are then only in the backup, unless you shorten them first.")
    return out
