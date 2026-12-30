"""Theme files for the gesture guide's ring: values only.

A theme is a small JSON file with a name and colours (and a few numbers and a font family).
It holds no code, no pictures, no paths and no links, so a theme from anyone can be
loaded without risk; see docs/DECISIONS.md. Every value is checked here, and a file that
fails a check is refused as a whole with one message saying what is wrong.

Kloopy ships some (kloopy/data/themes, through resources.py); the user's own are in Kloopy's
settings folder under themes/, named own-<8 hex digits>.json: a theme's name is never used
as a file name. This module has no Qt in it: hud.py makes a RingTheme from a ThemeFile.
"""

from __future__ import annotations

import json
import logging
import math
import os
import re
import secrets
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

log = logging.getLogger("kloopy.hud")

FORMAT = 1                 # "kloopy_theme": what this Kloopy reads; higher is refused
MAX_BYTES = 8 * 1024       # a theme is a few hundred bytes
MAX_NAME = 40
MAX_FONT = 64
REQUIRED_COLORS = ("back", "text", "accent")
OPTIONAL_COLORS = ("box", "edge", "line", "lit_text")
COLORS = REQUIRED_COLORS + OPTIONAL_COLORS
# key: (lowest, highest); numbers outside are clamped
NUMBERS: Dict[str, Tuple[float, float]] = {
    "back_alpha": (0, 100),    # percent: how solid the disc is; 0: none (edge and lines stay)
    "box_alpha": (30, 100),    # percent: how solid the boxes and slices are
    "corner": (0, 50),         # percent of a box's height: its corners' radius
    "line_width": (1, 8),      # pixels: the ball's line
    "edge_width": (0, 6),      # pixels: every edge line; 0 for none
}
KEYS = ("kloopy_theme", "name", "colors", *NUMBERS, "font")  # also the order on export
COLOR_RE = re.compile(r"#[0-9a-fA-F]{6}")
SHIPPED_ID_RE = re.compile(r"[a-z][a-z0-9-]{0,30}")   # never starting with "own-"
OWN_ID_RE = re.compile(r"own-[0-9a-f]{8}")
THEME_KEY_PREFIX = "file:"  # in HudSettings.theme: "file:<id>"


class ThemeError(ValueError):
    """A theme file that can't be used; the message says why, for the user."""


@dataclass
class ThemeFile:
    name: str
    colors: Dict[str, str]                                # lower-case #rrggbb
    numbers: Dict[str, float] = field(default_factory=dict)
    font: str = ""
    ignored: List[str] = field(default_factory=list)      # keys a later Kloopy may know

    def to_json(self) -> str:
        """Readable, keys in a fixed order, a line break at the end."""
        data: Dict[str, object] = {"kloopy_theme": FORMAT, "name": self.name,
                                   "colors": {k: self.colors[k] for k in COLORS if k in self.colors}}
        for key in NUMBERS:
            if key in self.numbers:
                v = self.numbers[key]
                data[key] = int(v) if float(v).is_integer() else v
        if self.font:
            data["font"] = self.font
        return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


# -- checking --


def _no_duplicates(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ThemeError(f"The key \"{_shown(k)}\" is in the file twice.")
        out[k] = v
    return out


def _no_constants(name):
    raise ThemeError(f"{name} is not a number a theme can use.")


def _shown(text: str, limit: int = 40) -> str:
    """Text from a file, safe to put in a message: no control characters, not too long."""
    text = "".join(ch if unicodedata.category(ch)[0] != "C" else "?" for ch in str(text))
    return text if len(text) <= limit else text[:limit - 1] + "…"


def _plain_text(value, what: str, limit: int, empty_ok: bool) -> str:
    if not isinstance(value, str):
        raise ThemeError(f"The {what} must be text.")
    value = value.strip()
    if not value and not empty_ok:
        raise ThemeError(f"The {what} is empty.")
    if len(value) > limit:
        raise ThemeError(f"The {what} is longer than {limit} characters.")
    if any(unicodedata.category(ch) in ("Cc", "Cf", "Zl", "Zp", "Cs", "Co", "Cn") for ch in value):
        raise ThemeError(f"The {what} contains characters that aren't plain text.")
    return value


def check_name(name) -> str:
    """A theme's name, checked (also for the editor)."""
    return _plain_text(name, "theme's name", MAX_NAME, empty_ok=False)


def parse(data: bytes) -> ThemeFile:
    """A theme from a file's bytes; ThemeError if anything about it is wrong."""
    if not isinstance(data, (bytes, bytearray)):
        raise ThemeError("Not a theme file.")
    if len(data) > MAX_BYTES:
        raise ThemeError(f"The file is larger than a theme can be ({MAX_BYTES // 1024} KB).")
    if data.startswith(b"\xef\xbb\xbf") or data.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise ThemeError("The file starts with a byte order mark; save it as UTF-8 without one.")
    try:
        text = bytes(data).decode("utf-8")
    except UnicodeDecodeError:
        raise ThemeError("The file isn't UTF-8 text.") from None
    try:
        raw = json.loads(text, object_pairs_hook=_no_duplicates, parse_constant=_no_constants)
    except ThemeError:
        raise
    except (ValueError, RecursionError) as e:
        raise ThemeError(f"The file isn't valid JSON ({_shown(e, 80)}).") from None
    if not isinstance(raw, dict):
        raise ThemeError("The file isn't a theme: it must be one JSON object.")

    version = raw.get("kloopy_theme")
    if isinstance(version, bool) or not isinstance(version, int):
        raise ThemeError("The file isn't a Kloopy theme (\"kloopy_theme\": 1 is missing).")
    if version > FORMAT:
        raise ThemeError("This theme was made for a newer Kloopy.")
    if version < 1:
        raise ThemeError("The file's \"kloopy_theme\" number isn't one Kloopy knows.")

    ignored = [k for k in raw if k not in KEYS]
    name = check_name(raw.get("name"))

    colors_raw = raw.get("colors")
    if not isinstance(colors_raw, dict):
        raise ThemeError("The theme has no \"colors\".")
    colors: Dict[str, str] = {}
    for key, value in colors_raw.items():
        if key not in COLORS:
            ignored.append(f"colors.{key}")
            continue
        if not isinstance(value, str) or not COLOR_RE.fullmatch(value):
            raise ThemeError(f"The colour \"{key}\" must be written as #rrggbb.")
        colors[key] = value.lower()
    missing = [k for k in REQUIRED_COLORS if k not in colors]
    if missing:
        raise ThemeError("The theme needs the colours " + ", ".join(f"\"{k}\"" for k in missing) + ".")

    numbers: Dict[str, float] = {}
    for key, (lo, hi) in NUMBERS.items():
        if key not in raw:
            continue
        value = raw[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ThemeError(f"\"{key}\" must be a number.")
        try:
            value = float(value)
        except OverflowError:
            raise ThemeError(f"\"{key}\" is too large a number.") from None
        if not math.isfinite(value):
            raise ThemeError(f"\"{key}\" must be a number.")
        numbers[key] = max(lo, min(hi, value))

    font = _plain_text(raw.get("font", ""), "font name", MAX_FONT, empty_ok=True)
    if ignored:
        log.info("Theme \"%s\": left out what this Kloopy doesn't know: %s",
                 _shown(name), ", ".join(_shown(k, 30) for k in ignored[:10]))
    return ThemeFile(name, colors, numbers, font, [_shown(k, 30) for k in ignored])


def read(path: Path) -> ThemeFile:
    """A theme file from disk (read no further than the size limit)."""
    try:
        with open(path, "rb") as f:
            data = f.read(MAX_BYTES + 1)
    except OSError:
        raise ThemeError("The file can't be read.") from None
    return parse(data)


# -- where they are --


def shipped_dir() -> Path:
    from .resources import DATA_DIR

    return DATA_DIR / "themes"


def user_dir() -> Path:
    from .profiles import default_config_dir

    return default_config_dir() / "themes"


def theme_path(theme_id: str) -> Optional[Path]:
    """The file of a theme id, None for an id that isn't one (never a path from outside)."""
    if OWN_ID_RE.fullmatch(theme_id or ""):
        return user_dir() / f"{theme_id}.json"
    if SHIPPED_ID_RE.fullmatch(theme_id or "") and not theme_id.startswith("own-"):
        return shipped_dir() / f"{theme_id}.json"
    return None


def is_own(theme_id: str) -> bool:
    return bool(OWN_ID_RE.fullmatch(theme_id or ""))


def _ids_in(folder: Path, pattern: re.Pattern) -> List[str]:
    try:
        names = sorted(p.stem for p in folder.glob("*.json"))
    except OSError:
        return []
    return [n for n in names if pattern.fullmatch(n) and (pattern is OWN_ID_RE or not n.startswith("own-"))]


def available() -> List[Tuple[str, ThemeFile, bool]]:
    """(id, theme, own) of the shipped themes, then the user's own, each sorted by name;
    files that fail the checks are left out (and logged)."""
    out = []
    for own, folder, pattern in ((False, shipped_dir(), SHIPPED_ID_RE), (True, user_dir(), OWN_ID_RE)):
        found = []
        for theme_id in _ids_in(folder, pattern):
            try:
                found.append((theme_id, read(folder / f"{theme_id}.json"), own))
            except ThemeError as e:
                log.warning("Theme file %s left out: %s", theme_id, e)
        out += sorted(found, key=lambda x: x[1].name.casefold())
    return out


_cache: Dict[str, Optional[ThemeFile]] = {}


def load(theme_id: str) -> Optional[ThemeFile]:
    """The theme with this id, None if it is gone or damaged (the guide then shows "dark",
    and keeps the choice, so a restored file works again). Kept until forget()."""
    if theme_id not in _cache:
        path = theme_path(theme_id)
        if path is None or not path.is_file():
            log.info("Theme %s isn't there (any more): the guide shows \"dark\"", theme_id if path else "?")
            _cache[theme_id] = None
            return None
        try:
            _cache[theme_id] = read(path)
        except ThemeError as e:
            log.warning("Theme %s can't be used: %s", theme_id, e)
            _cache[theme_id] = None
    return _cache[theme_id]


def forget() -> None:
    """Read theme files again on next use (after the settings changed)."""
    _cache.clear()


def save_own(theme: ThemeFile, theme_id: str = "") -> str:
    """Write one of the user's own themes (a new id unless `theme_id` is one) and return its id."""
    from .platform_support import make_private

    check_name(theme.name)
    if not is_own(theme_id):
        folder = user_dir()
        while True:
            theme_id = f"own-{secrets.token_hex(4)}"
            if not (folder / f"{theme_id}.json").exists():
                break
    path = theme_path(theme_id)
    make_private(path.parent)
    text = theme.to_json()
    parse(text.encode("utf-8"))  # what is written must read back
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)
    _cache.pop(theme_id, None)
    return theme_id


def delete_own(theme_id: str) -> None:
    """Delete one of the user's own themes; shipped ones can't be deleted."""
    if not is_own(theme_id):
        raise ThemeError("Only your own themes can be deleted.")
    try:
        theme_path(theme_id).unlink()
    except FileNotFoundError:
        pass
    _cache.pop(theme_id, None)


def import_file(path: Path) -> Tuple[str, ThemeFile]:
    """Check a file and keep a copy of it as one of the user's own themes."""
    theme = read(path)
    return save_own(theme), theme


def export_file(theme_id: str, path: Path) -> None:
    theme = load(theme_id)
    if theme is None:
        raise ThemeError("The theme can't be read.")
    Path(path).write_text(theme.to_json(), encoding="utf-8")
