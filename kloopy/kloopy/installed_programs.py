"""The programs installed on this computer, and what its launcher needs typed to open each.

Only names are read; nothing found here is started. They stay in the window that asked: no logs, no reports.
Where to look comes from platform_support.program_sources().
"""

from __future__ import annotations

import os
import plistlib
import re
import shlex
import shutil
import struct
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Sequence, Tuple

from . import platform_support
from .platform_support import ProgramSources

MOST = 5000  # files looked at: a broken folder must not keep the thread busy for ever
BIGGEST = 256 * 1024


@dataclass(frozen=True)
class Program:
    name: str  # as the system shows it
    typed: str  # what opens it in the launcher
    # for the gesture guide's icons, not part of what makes two the same:
    ident: str = field(default="", compare=False)  # a plain name for it: the .desktop file's id, the shortcut's or app's name
    icon: str = field(default="", compare=False)   # Linux: Icon= (a name or a file); Windows: the .exe or .lnk; macOS: the .app
    app_id: str = field(default="", compare=False)  # what the system calls it when it is in front, if that isn't ident

    @property
    def front_id(self) -> str:
        """For "Layers for programs". `ident` stays as it is: chosen icons are stored with it."""
        return self.app_id or self.ident


def _files(folder: Path, ending: str, folders: bool = False, deep: int = 4) -> Iterator[Path]:
    """Files (or macOS app folders) with this ending, also in sub-folders. Links to folders aren't followed."""
    seen = 0
    for top, dirs, files in os.walk(folder):
        here = Path(top)
        found = dirs if folders else files
        for name in sorted(found):
            seen += 1
            if seen > MOST:
                return
            if name.lower().endswith(ending) and not name.startswith("."):
                yield here / name
        dirs[:] = [] if len(here.relative_to(folder).parts) >= deep else sorted(
            d for d in dirs if not d.lower().endswith(".app"))


def _read(path: Path) -> bytes:
    if not path.is_file():  # a pipe would never end
        return b""
    with path.open("rb") as f:
        return f.read(BIGGEST)


# ---- Linux ----

def _entry(text: str) -> Dict[str, str]:
    """The [Desktop Entry] part of a .desktop file."""
    out: Dict[str, str] = {}
    inside = False
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("["):
            inside = line == "[Desktop Entry]"
        elif inside and "=" in line and not line.startswith("#"):
            key, value = line.split("=", 1)
            out.setdefault(key.strip(), value.strip())
    return out


def _command(value: str) -> List[str]:
    """An Exec line without the places for files (%U)."""
    try:
        parts = shlex.split(value.replace("\\\\", "\\"))
    except ValueError:
        return []
    return [p.replace("%%", "%") for p in parts if not re.fullmatch(r"%[a-zA-Z]", p) and not p.startswith("@@")
            and p != "--file-forwarding"]


def _linux(src: ProgramSources) -> List[Program]:
    out, seen = [], set()
    path = os.pathsep.join(str(p) for p in src.path_dirs)
    for folder, _prefix in src.folders:
        for file in _files(folder, ".desktop"):
            ident = "-".join(file.relative_to(folder).parts)
            if ident in seen:
                continue  # the first folder wins, also with an entry that hides the program
            seen.add(ident)
            try:
                e = _entry(_read(file).decode("utf-8", "replace"))
            except OSError:
                continue
            only, never = (set(filter(None, e.get(k, "").lower().split(";"))) for k in ("OnlyShowIn", "NotShowIn"))
            if e.get("Type") != "Application" or "true" in (e.get("NoDisplay"), e.get("Hidden")) \
                    or only and src.desktop not in only or src.desktop in never:
                continue
            if e.get("TryExec") and shutil.which(e["TryExec"], path=path) is None:
                continue
            name = next((e[f"Name[{lang}]"] for lang in src.languages if f"Name[{lang}]" in e), e.get("Name", ""))
            command = _command(e.get("Exec", ""))
            in_terminal = e.get("Terminal") == "true"
            if src.desktop == "kde":  # KRunner finds names and commands; a bare command is the clearer one
                plain = len(command) == 1 and "/" not in command[0] and not in_terminal
                typed = command[0] if plain else name
            else:  # Alt+F2 runs commands there
                typed = "" if in_terminal else shlex.join(command)
            if name and typed:
                out.append(Program(name, typed, ident, e.get("Icon", "")))
    return out


# ---- Windows ----

def shortcut_target(data: bytes) -> str:
    """The file a .lnk leads to, "" if it doesn't say (Store apps and some installers)."""
    try:
        if data[:4] != b"\x4c\0\0\0":
            return ""
        flags, at = struct.unpack_from("<I", data, 0x14)[0], 0x4C
        if flags & 1:
            at += 2 + struct.unpack_from("<H", data, at)[0]
        if not flags & 2:
            return ""
        size, head, kind = struct.unpack_from("<III", data, at)
        if not kind & 1:
            return ""
        info = data[at:at + size]
        if head >= 0x24:
            start = struct.unpack_from("<I", info, 0x1C)[0]
            text = info[start:start + (len(info) - start) // 2 * 2].decode("utf-16-le", "replace")
        else:
            text = info[struct.unpack_from("<I", info, 0x10)[0]:].decode("latin-1")
        return text.split("\0", 1)[0]
    except struct.error:
        return ""


def _with_arguments(data: bytes) -> bool:
    """The shortcut starts its program with arguments: the program alone would do something else."""
    return len(data) >= 0x18 and bool(data[0x14] & 0x20)


def _windows(src: ProgramSources) -> List[Program]:
    """Win+R knows the programs on the PATH and those registered under App Paths; for the others it gets the
    Start menu's shortcut itself."""
    from .hud_apps import exe_id  # late: it is only needed here

    out, seen = [], set()
    known = {target.lower(): name for name, target in src.app_paths.items() if target}  # some have no path
    path = {str(p).rstrip("\\").lower() for p in src.path_dirs}
    for folder, prefix in src.folders:
        for file in _files(folder, ".lnk"):
            parts = file.relative_to(folder).parts
            if re.search(r"(?i)uninstall|deinstall", file.stem) or parts[0].lower() == "startup":
                continue
            try:
                data = _read(file)
                target = shortcut_target(data).lower()
            except OSError:
                continue
            parent, _, exe = target.rpartition("\\")
            if target and not exe.endswith(".exe"):
                continue  # a manual or a web page
            typed = ""
            if target and not _with_arguments(data):
                if (file.stem.lower(), target) in seen:
                    continue  # in the user's menu and in the one for all users
                seen.add((file.stem.lower(), target))
                typed = known.get(target) or (exe if parent in path else "")
            if not typed or " " in typed:  # Win+R takes what follows a space for an argument
                typed = '"' + "\\".join((prefix, *parts)) + '"'
            out.append(Program(file.stem, typed[:-4] if typed.lower().endswith(".exe") else typed, file.stem,
                               target if target.endswith(".exe") else str(file),
                               (exe_id(target) or "") if target.endswith(".exe") else ""))
    return out


# ---- macOS ----

def _bundle_id(app: Path) -> str:
    """"com.apple.Safari", or "" if the app doesn't say (such as iPad apps)."""
    try:
        value = plistlib.loads(_read(app / "Contents" / "Info.plist")).get("CFBundleIdentifier", "")
    except Exception:  # not there, or damaged in any of the ways plistlib knows
        return ""
    return value if isinstance(value, str) else ""


def _macos(src: ProgramSources) -> List[Program]:
    """Spotlight finds an app by its name."""
    return [Program(app.stem, app.stem, app.stem, str(app), _bundle_id(app))
            for folder, _p in src.folders for app in _files(folder, ".app", folders=True, deep=1)]


# ---- all ----

def read(src: Optional[ProgramSources] = None) -> List[Program]:
    """Sorted by name. Takes a moment: use Reader in a window."""
    src = src or platform_support.program_sources()
    found = {"linux": _linux, "windows": _windows, "macos": _macos}[src.system](src)
    return sorted(set(found), key=lambda p: (p.name.lower(), p.typed.lower()))


def matching(programs: Sequence[Program], text: str) -> List[Program]:
    """Those whose name or typed text has `text` in it; the ones that start with it first."""
    text = text.strip().lower()
    hits = [p for p in programs if text in p.name.lower() or text in p.typed.lower()]
    return sorted(hits, key=lambda p: not (p.name.lower().startswith(text) or p.typed.lower().startswith(text)))


class Reader:
    """Reads in a thread. The window looks whether it is done: the thread never touches the window, which may be
    closed by then."""

    def __init__(self) -> None:
        self._result: Optional[Tuple[Program, ...]] = None
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        try:
            found = tuple(read())
        except Exception:  # not logged: the text could hold names. The user can still type one
            found = ()
        self._result = found

    @property
    def programs(self) -> Optional[Tuple[Program, ...]]:
        """None: still reading. Empty: nothing found, or it couldn't be read."""
        return self._result

    def wait(self, seconds: float = 10) -> None:
        self._thread.join(seconds)
