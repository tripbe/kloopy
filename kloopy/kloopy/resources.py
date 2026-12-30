"""Where Kloopy's own files are: a source checkout, or a frozen (PyInstaller) app.

From a checkout everything sits in the repo as before. A frozen app carries a read-only
copy of the repo's `firmware/` folder (targets.json, prebuilt UF2s) in its bundle, and
writes the firmware it builds or downloads to the per-user cache folder instead.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import List

from . import platform_support

FROZEN = bool(getattr(sys, "frozen", False))

# The GitHub repo the installed app builds firmware in (the cloud method), when there is
# no git checkout to read the remote from. KLOOPY_GITHUB_REPO=owner/name overrides it.
DEFAULT_GITHUB_REPO = "tripbe/kloopy"

if FROZEN:
    # PyInstaller unpacks data next to the executable (one-folder) or into _MEIPASS
    REPO_DIR = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
else:
    REPO_DIR = Path(__file__).resolve().parents[2]

APP_DIR = REPO_DIR / "kloopy"          # build-firmware.sh lives here in a checkout
FIRMWARE_DIR = REPO_DIR / "firmware"   # targets.json, prebuilt/, keymap folders
# presets, collection and help text; the specs put them at kloopy/data in a frozen app
DATA_DIR = REPO_DIR / "kloopy" / "data" if FROZEN else Path(__file__).resolve().parent / "data"


def output_firmware_dir() -> Path:
    """Where built or downloaded UF2 files are written."""
    if FROZEN:
        return platform_support.cache_base_dir() / "kloopy" / "firmware"
    return APP_DIR / "firmware"


def add_tool_paths() -> None:
    """Put the standard install folders of the tools Kloopy runs (GitHub CLI, Docker, QMK) on
    PATH when they are installed but missing from it, e.g. when the app was started by a
    process older than the install. Child processes inherit the result."""
    candidates = []
    if platform_support.IS_WINDOWS:
        pf = [os.environ.get(k) for k in ("ProgramFiles", "ProgramW6432", "LOCALAPPDATA")]
        for base in filter(None, pf):
            candidates += [Path(base) / "GitHub CLI", Path(base) / "Docker" / "Docker" / "resources" / "bin",
                           Path(base) / "RedHat" / "Podman"]
    elif platform_support.IS_MACOS:
        # an app started from Finder gets only /usr/bin:/bin:/usr/sbin:/sbin
        candidates += [Path("/usr/local/bin"), Path("/opt/homebrew/bin"),
                       Path("/Applications/Docker.app/Contents/Resources/bin"),
                       Path("/opt/podman/bin"),
                       # QMK's installer: the qmk command, and the compiler only that knows about
                       Path.home() / ".local" / "bin", Path.home() / "Library" / "Application Support" / "qmk" / "bin"]
    else:
        data = os.environ.get("XDG_DATA_HOME")
        candidates += [Path.home() / ".local" / "bin", (Path(data) if data else Path.home() / ".local" / "share") / "qmk" / "bin"]
    path = os.environ.get("PATH", "")
    have = {p.strip().rstrip("\\").lower() for p in path.split(os.pathsep) if p.strip()}
    extra = [str(c) for c in candidates if c.is_dir() and str(c).rstrip("\\").lower() not in have]
    if extra:
        os.environ["PATH"] = os.pathsep.join([path, *extra]) if path else os.pathsep.join(extra)


def github_repo_override() -> str:
    return os.environ.get("KLOOPY_GITHUB_REPO", "").strip()


def cli_command() -> List[str]:
    """How to start Kloopy's command-line side as a child process.

    From a checkout that is this Python running a module; a frozen app ships a console
    executable (kloopy-cli.exe) next to the windowed one, since a windowed executable
    has no stdout for the parent to read.
    """
    if not FROZEN:
        return [sys.executable]
    exe = Path(sys.executable)
    cli = exe.with_name("kloopy-cli" + exe.suffix)
    return [str(cli if cli.is_file() else exe)]
