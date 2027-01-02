"""Icons for the gesture guide's ring: which icon an action has, and loading it without delay.

An action's icon is named by an id, never a path:
- "kloopy:<name>": one of Kloopy's own one-colour icons (data/icons, from Tabler Icons, MIT), tinted
  with the theme's text colour;
- "app:<ident>": a program installed on this computer, by the plain name installed_programs gives
  it (the .desktop file's id, the shortcut's or app's name). Its own icon is used: Linux reads the
  icon theme, Windows and macOS ask the system (platform_support.program_icon);
- "own:<hash>": a picture the user added (add_own). Kloopy keeps a small PNG it made itself in the
  settings folder, icons/<hash>.png; the file it came from is read once, in Kloopy, never by the guide.

Which one: the user's choice for the action (action_icons.json: per keycode, for all trackballs and
per layer, as the names), else the program a macro opens, else the icon for a built-in action by its
name. A program that isn't installed any more counts as no choice. Images are read in a thread,
size-limited, and kept in memory; until one is there, and for a damaged one, the name shows.

What is installed is personal: nothing about programs or their icons goes into logs or reports.
"""

from __future__ import annotations

import atexit
import configparser
import hashlib
import json
import os
import re
import threading
import time
import weakref
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from PyQt6.QtCore import QBuffer, QByteArray, QIODevice, QObject, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QImage, QImageReader, QPainter

from . import platform_support

ICON_PX = 96                   # images are kept at this size; the ring scales them down
MAX_ICON_BYTES = 512 * 1024    # an icon file bigger than this is no icon
MAX_ICON_SIDE = 1024           # nor is a picture larger than this (it would be read whole)
MAX_THEME_DEPTH = 4            # Inherits= followed this far
SHIPPED_STROKE = "2.5"         # Tabler's 2 is thin at the ring's sizes
ICONS_FILE = "action_icons.json"
SLOTS = "slots"  # "<serial or model>:slots": the icons of that trackball's macros, tap/hold slots and layers
_ON_MAIN = object()  # the loader: this one is read on the main thread
OWN_DIR = "icons"
OWN_PX = 192                   # own pictures are kept no larger than this
MAX_OWN = 200
MAX_PICTURE_BYTES = 20 * 1024 * 1024   # a photo from a phone is fine
MAX_PICTURE_PIXELS = 40_000_000
PICTURE_FORMATS = ("png", "jpeg", "ico")  # by what is in the file, not its name; and plain SVG
ID_RE = re.compile(r"(own:[0-9a-f]{16}|kloopy:[a-z0-9-]{1,40}|app:[^\x00-\x1f/\\]{1,120})")

# a built-in action's icon by its name (keycodes.builtin_description), the same on every system
NAME_ICONS = {
    "Copy": "copy", "Cut": "cut", "Paste": "paste", "Undo": "undo", "Redo": "redo",
    "Next Desktop": "desktop-next", "Prev Desktop": "desktop-prev",
    "New Tab": "tab-new", "Close Tab": "tab-close", "Next Tab": "tab-next", "Prev Tab": "tab-prev",
    "Close Window": "close", "Maximize": "maximize", "Minimize": "minimize", "Restore / Minimize": "minimize",
    "Tile Left": "tile-left", "Snap Left": "tile-left", "Tile Right": "tile-right", "Snap Right": "tile-right",
    "Show Desktop": "show-desktop", "Peek Desktop": "show-desktop",
    "Present Windows": "overview", "KDE Overview": "overview", "Task View": "overview", "Grid View": "overview",
    "All Desktops Windows": "overview", "Search": "search", "KRunner": "search",
    "Lock": "lock", "Lock Screen": "lock", "Screenshot Region": "screenshot",
    "Zoom In": "zoom-in", "Zoom Out": "zoom-out",
    "Play / Pause": "play-pause", "Next Track": "next-track", "Prev Track": "prev-track",
    "Volume Up": "volume-up", "Volume Down": "volume-down", "Mute Audio": "mute",
    "Browser Back": "back", "Browser Forward": "forward", "Browser Refresh": "reload",
    "Back": "back", "Forward": "forward",
    "Up": "up", "Down": "down", "Left": "left", "Right": "right", "Page Up": "page-up", "Page Down": "page-down",
    "Home": "line-start", "End": "line-end", "Enter": "enter", "Backspace": "backspace", "Delete": "delete",
    "Desktop Above": "desktop-up", "Desktop Below": "desktop-down", "Tile Top": "tile-top", "Tile Bottom": "tile-bottom",
    "Switch Window": "switch-window", "Prev Window": "switch-window", "Zoom Reset": "zoom-reset",
    "Media Stop": "stop", "Brightness Up": "brightness-up", "Brightness Down": "brightness-down",
    "Calculator": "calculator", "System Sleep": "sleep", "Print Screen": "screenshot",
    "Scroll Up": "up", "Scroll Down": "down", "Scroll Left": "left", "Scroll Right": "right",
    "Task Switch Next": "switch-window", "Task Switch Previous": "switch-window", "Sniper DPI Toggle": "crosshair",
    "Drag Scroll On/Off": "up-down", "System Power": "power", "My Computer / Files": "folder",
}
# shortcuts shown as their keys ("Ctrl+S") that mean the same in nearly every program
SHORTCUT_ICONS = {0x0116: "save", 0x0109: "search", 0x0104: "select-all", 0x0113: "print",
                  0x0306: "copy", 0x0319: "paste", 0x0450: "back", 0x044F: "forward",
                  0x0808: "folder", 0x0819: "clipboard-list", 0x0837: "emoji"}
SHORTCUT_ICONS_MAC = {0x0816: "save", 0x0809: "search", 0x0804: "select-all", 0x0813: "print"}


# -- the shipped set --


def shipped_dir() -> Path:
    from .resources import DATA_DIR

    return DATA_DIR / "icons"


_shipped: Dict[Path, List[str]] = {}  # folder → names: asked for with every icon, and the folder doesn't change


def shipped_names() -> List[str]:
    folder = shipped_dir()
    if not _shipped.get(folder):
        try:
            _shipped[folder] = sorted(p.stem for p in folder.glob("*.svg") if re.fullmatch(r"[a-z0-9-]{1,40}", p.stem))
        except OSError:
            return []
    return list(_shipped[folder])


def builtin_icon(keycode: int) -> str:
    """The shipped icon's id for a built-in action, "" if it has none."""
    from .keycodes import _IS_MACOS, builtin_description

    text = builtin_description(keycode)
    name = text[:-1].split(" (", 1)[0] if text.endswith(")") and " (" in text else text
    icon = NAME_ICONS.get(name) or (SHORTCUT_ICONS_MAC if _IS_MACOS else SHORTCUT_ICONS).get(keycode)
    return f"kloopy:{icon}" if icon else ""


# -- the user's choices --


def _clean(raw) -> Dict[int, str]:
    out: Dict[int, str] = {}
    if isinstance(raw, dict):
        for k, v in raw.items():
            try:
                code = int(k)
            except (TypeError, ValueError):
                continue
            if 0 < code <= 0xFFFF and isinstance(v, str) and ID_RE.fullmatch(v):
                out[code] = v
    return out


def icons_path(base_dir: Optional[Path] = None) -> Path:
    from .profiles import default_config_dir

    return (base_dir or default_config_dir()) / ICONS_FILE


def load_choices(base_dir: Optional[Path] = None) -> Dict[str, Dict[int, str]]:
    """{"all": keycode → id, "<serial or model>:<layer>": keycode → id}; {} if none or unreadable.
    Values are checked: a bad entry is left out."""
    try:
        with open(icons_path(base_dir), "rb") as f:
            data = json.loads(f.read(256 * 1024).decode("utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(k): c for k, v in data.items() if isinstance(k, str) and (c := _clean(v))}


def save_choice(keycode: int, icon_id: str, scope: str = "all", base_dir: Optional[Path] = None) -> None:
    """Set (or with icon_id "" remove) the user's icon for a keycode, in `scope` ("all", or
    "<serial or model>:<layer>" for one layer only)."""
    from .platform_support import write_file

    if icon_id and not ID_RE.fullmatch(icon_id):
        raise ValueError("not an icon id")
    data = load_choices(base_dir)
    entries = dict(data.get(scope, {}))
    if icon_id:
        entries[int(keycode)] = icon_id
    else:
        entries.pop(int(keycode), None)
    data[scope] = entries
    out = {k: {str(code): v for code, v in sorted(e.items())} for k, e in data.items() if e}
    path = icons_path(base_dir)
    platform_support.make_private(path.parent)
    write_file(path, json.dumps(out, indent=2) + "\n")


def _slot_choices(choices: Dict[str, Dict[int, str]], model_id: str, serial: str = "") -> Dict[int, str]:
    """Icons of macros, tap/hold slots and layer keys: they count on every layer, but only on their own trackball."""
    return (choices.get(f"{serial}:{SLOTS}", {}) if serial else {}) or choices.get(f"{model_id}:{SLOTS}", {})


def slot_scope(model_id: str, serial: str = "") -> str:
    """Where the icon of a macro, a tap/hold slot or a layer key goes."""
    return f"{serial or model_id}:{SLOTS}"


def is_slot(keycode: int) -> bool:
    """A macro, a tap/hold slot or a layer key: the same number is something else on another trackball."""
    from .keycodes import QK_DF, QK_MACRO, QK_MACRO_MAX, QK_MO, QK_OSL, QK_TG, QK_TO, QK_TT

    return (QK_MACRO <= keycode <= QK_MACRO_MAX or 0x7E4F <= keycode <= 0x7E56
            or keycode & ~0x1F in (QK_TO, QK_MO, QK_DF, QK_TG, QK_OSL, QK_TT))


def forget_empty_macros(empty: Iterable[int], model_id: str, serial: str = "", base_dir: Optional[Path] = None) -> None:
    """A macro that was removed takes its icon along, so that the next one in its slot doesn't get it."""
    from .keycodes import QK_MACRO

    have = load_choices(base_dir).get(slot_scope(model_id, serial), {})
    for i in empty:
        if QK_MACRO + i in have:
            save_choice(QK_MACRO + i, "", slot_scope(model_id, serial), base_dir)


def layer_choices(choices: Dict[str, Dict[int, str]], model_id: str, serial: str = "") -> Dict[int, Dict[int, str]]:
    """What counts on each layer of this trackball: the layer's own choices, then those for its macros and slots."""
    layers, slots = _own_layers(choices, model_id, serial), _slot_choices(choices, model_id, serial)
    return {i: {**slots, **layers.get(i, {})} for i in range(32)} if slots else layers


def _own_layers(choices: Dict[str, Dict[int, str]], model_id: str, serial: str = "") -> Dict[int, Dict[int, str]]:
    """layer → keycode → id: the trackball's own entries ("<serial>:<layer>"), else its model's,
    the same order as the layer-only names (MacroNames.get_per_layer)."""
    def of(owner: str) -> Dict[int, Dict[int, str]]:
        out = {}
        for key, entries in choices.items():
            name, _, layer = key.rpartition(":")
            if name == owner and layer.isdecimal():
                out[int(layer)] = entries
        return out

    return (of(serial) if serial else {}) or of(model_id)


def scope_for(model_id: str, layer: int, serial: str = "", base_dir: Optional[Path] = None) -> str:
    """Where a layer-only choice goes. A trackball's first own entry takes its model's other
    layers along, as the names do, so none of them is lost."""
    if not serial:
        return f"{model_id}:{layer}"
    choices = load_choices(base_dir)
    if not _own_layers(choices, "", serial):
        for other, entries in _own_layers(choices, model_id).items():
            for code, icon in entries.items():
                save_choice(code, icon, f"{serial}:{other}", base_dir)
    return f"{serial}:{layer}"


def for_backup(model_id: str, serial: str = "", base_dir: Optional[Path] = None) -> Dict[str, Dict[str, str]]:
    """The user's choices for a backup file: "all" and layer numbers → keycode → id. Only Kloopy's own icons: which
    programs are installed is nobody's business, and neither are the user's own pictures."""
    choices = load_choices(base_dir)
    found = {"all": choices.get("all", {}), SLOTS: _slot_choices(choices, model_id, serial),
             **{str(i): e for i, e in _own_layers(choices, model_id, serial).items()}}
    own = {k: {str(code): v for code, v in e.items() if v.startswith("kloopy:")} for k, e in found.items()}
    return {k: e for k, e in own.items() if e}


def from_backup(raw) -> Dict[str, Dict[int, str]]:
    """What for_backup() wrote, checked."""
    if not isinstance(raw, dict):
        return {}
    out = {k: {c: v for c, v in _clean(e).items() if v.startswith("kloopy:")} for k, e in raw.items()
           if k in ("all", SLOTS) or (isinstance(k, str) and k.isdecimal() and int(k) < 32)}
    return {k: e for k, e in out.items() if e}


def fill_in(icons: Dict[str, Dict[int, str]], model_id: str, serial: str = "", base_dir: Optional[Path] = None) -> None:
    """Icons from a backup, where the user has none chosen now."""
    for where, entries in icons.items():
        scope = "all" if where == "all" else slot_scope(model_id, serial) if where == SLOTS else scope_for(model_id, int(where), serial, base_dir)
        have = load_choices(base_dir).get(scope, {})
        for code, icon in entries.items():
            if code not in have:
                save_choice(code, icon, scope, base_dir)


# -- the user's own pictures --


class PictureError(ValueError):
    """Why a file can't be used, for the user."""


def own_dir(base_dir: Optional[Path] = None) -> Path:
    return icons_path(base_dir).parent / OWN_DIR


def own_ids(base_dir: Optional[Path] = None) -> List[str]:
    """The user's pictures, the newest first."""
    try:
        found = [(p.stat().st_mtime, p.stem) for p in own_dir(base_dir).glob("*.png")]
    except OSError:
        return []
    return [i for _t, name in sorted(found, reverse=True) if ID_RE.fullmatch(i := f"own:{name}")]


def own_image(icon_id: str, base_dir: Optional[Path] = None, size: int = ICON_PX) -> Optional[QImage]:
    if not re.fullmatch(r"own:[0-9a-f]{16}", icon_id):
        return None
    data = _read_limited(own_dir(base_dir) / f"{icon_id[len('own:'):]}.png")
    return image_from_bytes(data, svg=False, size=size) if data and data.startswith(b"\x89PNG") else None


def _picture(data: bytes) -> QImage:
    """The picture in a file's bytes, at most OWN_PX large; PictureError if there is none."""
    head = data[:4096].lstrip(b"\xef\xbb\xbf \t\r\n")
    if head.startswith(b"<"):
        # only shapes: nothing that refers to another file or multiplies itself
        if b"<svg" not in data or b"\x00" in data or re.search(rb"<!ENTITY|<image|@import|href\s*=\s*[\"'](?!#)|url\(\s*[\"']?(?!#)", data, re.I):
            raise PictureError("Kloopy can't use this SVG file. A PNG works.")
        img = image_from_bytes(data, svg=True, size=OWN_PX) if len(data) <= MAX_ICON_BYTES else None
        if img is None:
            raise PictureError("This SVG file is damaged or too large.")
        return img
    buf = QBuffer()
    buf.setData(QByteArray(data))
    buf.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(buf)
    if bytes(reader.format()).decode("ascii", "replace").lower() not in PICTURE_FORMATS:
        raise PictureError("This isn't a PNG, JPEG, ICO or SVG picture.")
    if reader.imageCount() > 1:  # an .ico has several sizes
        sizes = []
        for i in range(min(reader.imageCount(), 32)):
            if reader.jumpToImage(i):
                sizes.append((reader.size().width(), i))
        if sizes:
            reader.jumpToImage(max(sizes)[1])
    dims = reader.size()
    if not dims.isValid() or dims.width() * dims.height() > MAX_PICTURE_PIXELS:
        raise PictureError("This picture is damaged or too large.")
    if max(dims.width(), dims.height()) > OWN_PX:
        reader.setScaledSize(dims.scaled(OWN_PX, OWN_PX, Qt.AspectRatioMode.KeepAspectRatio).expandedTo(QSize(1, 1)))
    reader.setAutoTransform(True)  # photos held upright
    img = reader.read()
    if img.isNull():
        raise PictureError("This picture is damaged.")
    return img


def add_own(path: Path, base_dir: Optional[Path] = None) -> str:
    """Take a picture over: a small square PNG of Kloopy's own making, without anything else that was in the file
    (a photo's place, for one). Returns its id. PictureError says why not; OSError when it can't be read or saved."""
    path = Path(path)
    if not path.is_file():
        raise PictureError("This isn't a file.")
    with open(path, "rb") as f:
        data = f.read(MAX_PICTURE_BYTES + 1)
    if len(data) > MAX_PICTURE_BYTES:
        raise PictureError("This file is too large.")
    img = _picture(data)
    side = max(img.width(), img.height())
    square = QImage(side, side, QImage.Format.Format_ARGB32_Premultiplied)
    square.fill(0)
    p = QPainter(square)
    p.drawImage((side - img.width()) // 2, (side - img.height()) // 2, img)
    p.end()
    out = QBuffer()
    out.open(QIODevice.OpenModeFlag.WriteOnly)
    if not square.save(out, "PNG"):
        raise PictureError("This picture can't be used.")
    png = bytes(out.data())
    name = hashlib.sha256(png).hexdigest()[:16]
    folder = own_dir(base_dir)
    if f"own:{name}" not in (have := own_ids(base_dir)):
        if len(have) >= MAX_OWN:
            raise PictureError(f"There are {MAX_OWN} pictures already. Delete one first.")
        platform_support.make_private(folder.parent)
        platform_support.make_private(folder)
        platform_support.write_file(folder / f"{name}.png", png)
    return f"own:{name}"


def uses(icon_id: str, base_dir: Optional[Path] = None) -> int:
    return sum(v == icon_id for entries in load_choices(base_dir).values() for v in entries.values())


def delete_own(icon_id: str, base_dir: Optional[Path] = None) -> None:
    """Remove a picture and the choices of it: those actions are automatic again."""
    if not re.fullmatch(r"own:[0-9a-f]{16}", icon_id):
        return
    for scope, entries in load_choices(base_dir).items():
        for code, icon in entries.items():
            if icon == icon_id:
                save_choice(code, "", scope, base_dir)
    (own_dir(base_dir) / f"{icon_id[len('own:'):]}.png").unlink(missing_ok=True)


# -- reading images --


def _read_limited(path: Path) -> Optional[bytes]:
    try:
        if not path.is_file() or path.stat().st_size > MAX_ICON_BYTES:
            return None
        with open(path, "rb") as f:
            data = f.read(MAX_ICON_BYTES + 1)
    except OSError:
        return None
    return data if len(data) <= MAX_ICON_BYTES else None


def image_from_bytes(data: bytes, svg: bool, size: int = ICON_PX) -> Optional[QImage]:
    """A square image of `size` from a PNG/SVG file's bytes; None if it is damaged or too big."""
    if not data:
        return None
    try:
        if svg:
            from PyQt6.QtSvg import QSvgRenderer

            renderer = QSvgRenderer(QByteArray(data))
            if not renderer.isValid():
                return None
            img = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
            img.fill(0)
            box = renderer.viewBoxF()
            p = QPainter(img)
            if box.width() > 0 and box.height() > 0:
                scale = size / max(box.width(), box.height())
                w, h = box.width() * scale, box.height() * scale
                renderer.render(p, QRectF((size - w) / 2, (size - h) / 2, w, h))
            else:
                renderer.render(p)
            p.end()
            return img
        buf = QBuffer()
        buf.setData(QByteArray(data))
        buf.open(QIODevice.OpenModeFlag.ReadOnly)
        reader = QImageReader(buf)
        dims = reader.size()
        if not dims.isValid() or dims.width() > MAX_ICON_SIDE or dims.height() > MAX_ICON_SIDE:
            return None
        img = reader.read()
        if img.isNull():
            return None
        return img.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio,
                          Qt.TransformationMode.SmoothTransformation)
    except Exception:  # a damaged icon is no icon; never logged (it would name a program)
        return None


def shipped_image(name: str, size: int = ICON_PX) -> Optional[QImage]:
    if name not in shipped_names():
        return None
    data = _read_limited(shipped_dir() / f"{name}.svg")
    if data is None:
        return None
    data = data.replace(b'stroke-width="2"', f'stroke-width="{SHIPPED_STROKE}"'.encode())
    return image_from_bytes(data, svg=True, size=size)


# -- Linux: the icon theme --


def _data_dirs() -> List[Path]:
    home = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    rest = (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")
    return [Path(d) for d in dict.fromkeys([home, *rest]) if d]


def icon_bases() -> List[Path]:
    return [Path.home() / ".icons", *(d / "icons" for d in _data_dirs())]


def _ini_value(path: Path, section: str, key: str) -> str:
    data = _read_limited(path)
    if not data:
        return ""
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        parser.read_string(data.decode("utf-8", "replace"))
        return parser.get(section, key, fallback="").strip()
    except (configparser.Error, ValueError):
        return ""


def desktop_icon_theme() -> str:
    """The icon theme the desktop set: KDE's kdeglobals, else GTK's settings; "" if neither says."""
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    for path, section, key in ((config / "kdeglobals", "Icons", "Theme"),
                               (config / "gtk-4.0" / "settings.ini", "Settings", "gtk-icon-theme-name"),
                               (config / "gtk-3.0" / "settings.ini", "Settings", "gtk-icon-theme-name")):
        value = _ini_value(path, section, key)
        if value and re.fullmatch(r"[\w .+-]{1,64}", value):
            return value
    return ""


def theme_chain(first: str = "") -> List[str]:
    """The themes to look in: the desktop's (or `first`), what it inherits, then breeze (KDE's
    default when kdeglobals names none), hicolor and Adwaita."""
    out: List[str] = []

    def add(name: str, depth: int) -> None:
        if not name or name in out or depth > MAX_THEME_DEPTH or not re.fullmatch(r"[\w .+-]{1,64}", name):
            return
        out.append(name)
        for base in icon_bases():
            inherits = _ini_value(base / name / "index.theme", "Icon Theme", "Inherits")
            if inherits:
                for parent in inherits.split(","):
                    add(parent.strip(), depth + 1)
                break

    add(first or desktop_icon_theme(), 0)
    for name in ("breeze", "hicolor", "Adwaita"):
        add(name, 0)
    return out


def _theme_dirs(theme_dir: Path) -> List[str]:
    """A theme's folders, scalable and large ones first."""
    index = theme_dir / "index.theme"
    names = _ini_value(index, "Icon Theme", "Directories")
    names = ",".join(filter(None, [names, _ini_value(index, "Icon Theme", "ScaledDirectories")]))
    dirs = [d.strip() for d in names.split(",") if d.strip() and ".." not in d]

    def rank(d: str) -> Tuple[int, int]:
        if "scalable" in d:
            return (0, 0)
        sizes = [int(n) for n in re.findall(r"\d+", d)]
        size = max(sizes) if sizes else 0
        return (1, -size) if size >= 32 else (2, -size)

    return sorted(dict.fromkeys(dirs), key=rank)


def find_linux_icon(icon: str, chain: Optional[Sequence[str]] = None) -> Optional[Path]:
    """The file for a .desktop file's Icon= value: a name looked up in the themes, or a file of
    its own inside the system's icon folders (no other path is read)."""
    icon = icon.strip()
    if not icon or len(icon) > 200 or "\x00" in icon:
        return None
    if icon.startswith("/"):
        path = Path(icon)
        allowed = [*icon_bases(), *(d / "pixmaps" for d in _data_dirs())]
        try:
            real = path.resolve()
        except OSError:
            return None
        inside = any(str(real).startswith(str(a.resolve()) + os.sep) for a in allowed if a.exists())
        return real if inside and real.suffix.lower() in (".png", ".svg") and real.is_file() else None
    if "/" in icon or icon.startswith("."):
        return None
    name = icon[:-4] if icon.lower().endswith((".png", ".svg", ".xpm")) else icon
    for theme in (chain if chain is not None else theme_chain()):
        for base in icon_bases():
            folder = base / theme
            if not folder.is_dir():
                continue
            for sub in _theme_dirs(folder):
                for ext in ("svg", "png"):
                    path = folder / sub / f"{name}.{ext}"
                    if path.is_file():
                        return path
    for d in _data_dirs():
        for ext in ("svg", "png"):
            path = d / "pixmaps" / f"{name}.{ext}"
            if path.is_file():
                return path
    return None


def linux_program_image(icon: str, chain: Optional[Sequence[str]] = None, size: int = ICON_PX) -> Optional[QImage]:
    path = find_linux_icon(icon, chain)
    if path is None:
        return None
    data = _read_limited(path)
    return image_from_bytes(data or b"", svg=path.suffix.lower() == ".svg", size=size)


# -- the loader --


class _Life:
    """Whether a loader may still be told something: its window can be deleted, and the program can end, while the
    thread reads. Touching Qt then crashes."""

    def __init__(self) -> None:
        self.lock = threading.RLock()  # held while the thread emits, so that end() waits for it
        self.wake = threading.Event()
        self.gone = False
        self.thread: Optional[threading.Thread] = None

    def end(self, _obj=None) -> None:
        with self.lock:
            self.gone = True
        self.wake.set()


_lives: "weakref.WeakSet[_Life]" = weakref.WeakSet()


@atexit.register  # after PyQt's own, so it runs before it
def _end_all() -> None:
    lives = list(_lives)
    for life in lives:
        life.end()
    for life in lives:
        if life.thread is not None:
            life.thread.join(2)


MAIN_BUSY_S, MAIN_PAUSE_MS = 0.010, 5  # reading program icons on the main thread


class IconLoader(QObject):
    """Loads icon images in a thread and keeps them; `changed` when new ones are there.

    want(ids) asks for them; image(id) gives the image, None while loading or for no icon.
    Windows and macOS give a program's icon only on the main thread: those are read there for a few
    milliseconds at a time, with pauses for the mouse and the keyboard (issue 45)."""

    changed = pyqtSignal()
    icon_ready = pyqtSignal(str)     # this one is there now (an image or none); before `changed`
    programs_ready = pyqtSignal()    # installed() is there, or was read again
    _main_wanted = pyqtSignal()

    def __init__(self, programs: Optional[Callable[[], Sequence]] = None, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._programs_source = programs  # for tests: made-up programs
        self._lock = threading.Lock()
        self._images: Dict[str, Optional[QImage]] = {}
        self._queue: List[str] = []
        self._main_queue: List[Tuple[str, str]] = []
        self._pending: Set[str] = set()                      # asked for and not there yet, in whichever queue
        self._read_again = False
        self._programs: Optional[Dict[str, object]] = None   # ident → Program
        self._by_typed: Dict[str, str] = {}                  # what a macro types → ident
        self._chain: Optional[List[str]] = None
        self._life = _Life()
        _lives.add(self._life)
        self.destroyed.connect(self._life.end)
        self._main_timer = QTimer(self)
        self._main_timer.setSingleShot(True)
        self._main_timer.timeout.connect(self._load_on_main)
        self._main_wanted.connect(self._main_soon, Qt.ConnectionType.QueuedConnection)

    # what the guide asks

    def image(self, icon_id: str) -> Optional[QImage]:
        with self._lock:
            return self._images.get(icon_id)

    def known(self, icon_id: str) -> bool:
        """It was looked for (an image or none)."""
        with self._lock:
            return icon_id in self._images

    def want(self, ids: Iterable[str]) -> None:
        with self._lock:
            new = [i for i in dict.fromkeys(ids) if i and i not in self._images and i not in self._pending]
            self._pending.update(new)
            self._queue += new
        if new:
            self._start()
            self._life.wake.set()

    def program_for_typed(self, typed: str) -> str:
        """The ident of the installed program a macro opens ("" if none, or not read yet)."""
        with self._lock:
            return self._by_typed.get(typed.strip().lower(), "")

    def installed(self) -> Optional[List[object]]:
        """The installed programs (None while reading), for the chooser."""
        with self._lock:
            return None if self._programs is None else list(self._programs.values())

    def refresh_programs(self) -> None:
        """Read the installed programs again in the background; icons that are there stay."""
        with self._lock:
            self._read_again = True
        self._start()
        self._life.wake.set()

    def forget(self) -> None:
        """Read everything again (after the setting or the user's choices changed)."""
        with self._lock:
            self._images.clear()

    # the thread

    def _start(self) -> None:
        life = self._life
        if not life.gone and (life.thread is None or not life.thread.is_alive()):
            life.thread = threading.Thread(target=self._run, name="kloopy-icons", daemon=True)
            life.thread.start()

    def _keep(self, icon_id: str, image: Optional[QImage]) -> None:
        with self._lock:
            self._images[icon_id] = image
            self._pending.discard(icon_id)

    def _tell(self, signal: str, *args) -> None:
        """Emit from the thread, unless the loader is gone."""
        with self._life.lock:
            if not self._life.gone:
                try:
                    getattr(self, signal).emit(*args)
                except RuntimeError:
                    self._life.gone = True  # deleted without a word

    def _read_programs(self) -> None:
        try:
            if self._programs_source is not None:
                found = list(self._programs_source())
            else:
                from .installed_programs import read

                found = read()
        except Exception:  # not logged: it would name programs
            found = []
        programs = {p.ident: p for p in found if getattr(p, "ident", "")}
        by_typed = {p.typed.strip().lower(): p.ident for p in found if getattr(p, "ident", "")}
        with self._lock:
            self._programs, self._by_typed = programs, by_typed
        self._tell("programs_ready")
        self._tell("changed")  # macros' programs can be matched now

    def _run(self) -> None:
        while not self._life.gone:
            self._life.wake.clear()  # before looking: what is wanted from now on wakes it again
            with self._lock:
                read, self._read_again = self._read_again or self._programs is None, False
            if read:
                self._read_programs()
            with self._lock:
                icon_id = self._queue.pop(0) if self._queue else None
            if icon_id is None:
                if not self._life.wake.wait(30):
                    with self._lock:
                        if not self._queue and not self._read_again:
                            self._life.thread = None
                            return  # idle: the thread ends, a new want() starts another
                continue
            image = self._load(icon_id)
            if image is _ON_MAIN:
                continue
            self._keep(icon_id, image)
            self._tell("icon_ready", icon_id)
            self._tell("changed")

    def _load(self, icon_id: str):
        if icon_id.startswith("kloopy:"):
            return shipped_image(icon_id[len("kloopy:"):])
        if icon_id.startswith("own:"):
            return own_image(icon_id)
        if icon_id.startswith("app:"):
            program = (self._programs or {}).get(icon_id[len("app:"):])
            if program is None or not program.icon:
                return None  # not installed (any more): automatic, then the name
            if platform_support.IS_LINUX:
                if self._chain is None:
                    self._chain = theme_chain()
                return linux_program_image(program.icon, self._chain)
            with self._lock:
                self._main_queue.append((icon_id, program.icon))
            self._tell("_main_wanted")
            return _ON_MAIN
        return None

    def _main_soon(self) -> None:
        if not self._main_timer.isActive():  # one is under way: it takes this one, too
            self._main_timer.start(0)

    def _load_on_main(self) -> None:
        """Windows and macOS: program icons for MAIN_BUSY_S, then a pause in which the window can react.
        A queued signal instead of the timer would run them all in one go: Qt delivers those first."""
        end = time.monotonic() + MAIN_BUSY_S
        while True:
            with self._lock:
                item = self._main_queue.pop(0) if self._main_queue else None
            if item is None:
                return
            icon_id, ref = item
            try:
                image = platform_support.program_icon(ref, ICON_PX)
            except Exception:
                image = None
            self._keep(icon_id, image)
            self.icon_ready.emit(icon_id)
            self.changed.emit()
            if time.monotonic() >= end:
                break
        self._main_timer.start(MAIN_PAUSE_MS)
