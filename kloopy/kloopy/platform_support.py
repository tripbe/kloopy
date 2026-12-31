"""Operating-system and desktop specifics, kept in one place.

Everything else in Kloopy is plain Python and Qt. What differs between Linux, Windows and
macOS lives here: where settings are stored, how the RP2040 bootloader drive is found,
how a build is stopped, and what to tell the user when the trackball can't be opened.
"""

from __future__ import annotations

import logging
import os
import re
import secrets
import shlex
import signal
import stat
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

RP2_LABEL = "RPI-RP2"
RP2_MARKER = "INFO_UF2.TXT"
_RP2_BOARD = re.compile(rb"^Board-ID:\s*RPI-RP2\s*$", re.M)

IS_LINUX = sys.platform.startswith("linux")
IS_WINDOWS = sys.platform == "win32"
IS_MACOS = sys.platform == "darwin"

if IS_WINDOWS:
    # Helper programs (gh, git, docker, taskkill) are started by name. Windows then looks for them on PATH and in its
    # own folders, as Linux and macOS do, and not in the current folder first. Counts for subprocess, QProcess, the
    # programs they start and, from Python 3.12, shutil.which.
    os.environ.setdefault("NoDefaultCurrentDirectoryInExePath", "1")


def os_name() -> str:
    """'linux', 'windows' or 'macos' (other Unixes count as linux)."""
    if IS_WINDOWS:
        return "windows"
    if IS_MACOS:
        return "macos"
    return "linux"


def desktop() -> str:
    """The desktop whose shortcuts and mouse settings apply: kde, gnome, windows, macos or other."""
    if IS_WINDOWS:
        return "windows"
    if IS_MACOS:
        return "macos"
    current = os.environ.get("XDG_CURRENT_DESKTOP", "") + ":" + os.environ.get("DESKTOP_SESSION", "")
    current = current.lower()
    if "kde" in current or "plasma" in current:
        return "kde"
    if "gnome" in current or "unity" in current or "ubuntu" in current:
        return "gnome"
    return "other"


LAYER_SHELL_LIB = "libLayerShellQtInterface.so.6"


def wayland_session() -> bool:
    """A Wayland session that Qt will use as such (not forced to X11 or offscreen)."""
    if not IS_LINUX:
        return False
    qpa = os.environ.get("QT_QPA_PLATFORM", "")
    if qpa and not qpa.startswith("wayland"):
        return False
    return os.environ.get("XDG_SESSION_TYPE") == "wayland" or bool(os.environ.get("WAYLAND_DISPLAY"))


def layer_shell_available() -> bool:
    """layer-shell-qt (KDE's wlr-layer-shell for Qt) is installed: its Qt plugin and the
    library the gesture guide calls. Without it on Wayland a window can't stay on top
    without taking the keyboard focus."""
    if not wayland_session():
        return False
    import ctypes

    try:
        ctypes.CDLL(LAYER_SHELL_LIB)
    except OSError:
        return False
    return layer_shell_plugin_present()


def layer_shell_plugin_present() -> bool:
    """The Qt that runs here has the layer-shell plugin. A bundled Qt (the AppImage) has
    only Qt's own Wayland shells, and the system's plugin, built for the system's Qt
    version, can't load into it."""
    try:
        from PyQt6.QtCore import QLibraryInfo
    except ImportError:
        return False
    plugins = Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.PluginsPath))
    return (plugins / "wayland-shell-integration" / "liblayer-shell.so").is_file()


def xwayland_scale() -> float:
    """KDE's scale for X11 apps (System Settings › Display › Legacy applications): with
    "apply scaling themselves" X11 coordinates are KWin's logical ones times this (kwinrc
    [Xwayland] Scale); with "scaled by the system" it is 1."""
    import configparser

    cfg = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        cfg.read(Path.home() / ".config" / "kwinrc", encoding="utf-8")
        return max(0.5, min(4.0, float(cfg.get("Xwayland", "Scale", fallback="1"))))
    except (configparser.Error, ValueError, OSError):
        return 1.0


def hud_window_mode() -> str:
    """How the on-screen gesture guide shows itself: "layer-shell" (KDE and other wlroots-
    style Wayland compositors: on top, never focused, placed exactly), "window" (X11,
    Windows, macOS: a frameless always-on-top tool window), "xwayland" (KDE Wayland without
    a usable layer-shell, e.g. the AppImage's bundled Qt: the same window through XWayland,
    placed with the pointer position KWin reports) or "plain" (Wayland without either,
    e.g. GNOME: on top and placement aren't guaranteed)."""
    if wayland_session():
        if layer_shell_available():
            return "layer-shell"
        if desktop() == "kde" and os.environ.get("DISPLAY"):
            return "xwayland"
        return "plain"
    return "window"


def config_base_dir() -> Path:
    """The per-user folder that holds Kloopy's own settings folder."""
    if IS_WINDOWS:
        appdata = os.environ.get("APPDATA")
        return Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
    if IS_MACOS:
        return Path.home() / "Library" / "Application Support"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    return Path(xdg) if xdg else Path.home() / ".config"


def cache_base_dir() -> Path:
    """The per-user cache folder (downloads and checkouts that can be rebuilt)."""
    if IS_WINDOWS:
        local = os.environ.get("LOCALAPPDATA")
        return Path(local) if local else Path.home() / "AppData" / "Local"
    if IS_MACOS:
        return Path.home() / "Library" / "Caches"
    xdg = os.environ.get("XDG_CACHE_HOME")
    return Path(xdg) if xdg else Path.home() / ".cache"


def write_file(path: Path, text: str | bytes) -> None:
    """Replace a file in one step: a full disk or a crash leaves the old one, never half of the new one. For
    everything Kloopy saves. The file it writes first has a name nobody can guess, and must not exist yet: the
    guide may save at the same moment, and the folder may be one others can write to."""
    path = Path(os.path.realpath(path))  # through a link, not in its place
    tmp = path.with_name(f".{path.name[:80]}.{secrets.token_hex(8)}.tmp")
    try:
        with open(tmp, "xb") if isinstance(text, bytes) else open(tmp, "x", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    except OSError:
        tmp.unlink(missing_ok=True)
        raise


def make_private(folder: Path) -> None:
    """Create a folder for Kloopy's settings, and whatever is missing above it, for this user only:
    macros and backups can hold private text. Folders that exist stay as they are. On Windows the
    user's profile is private already (and Python would set access rules of its own for 0700)."""
    if os.name != "posix":
        folder.mkdir(parents=True, exist_ok=True)
        return
    for d in (*reversed(folder.parents), folder):
        if not d.is_dir():
            d.mkdir(mode=0o700, exist_ok=True)


def private_run_dir() -> Path:
    """A folder only this user can enter, for what running Kloopy programs tell each other: the guide's status
    and, on Linux and macOS, their sockets. On Windows the user's profile is private already, see make_private."""
    run = os.environ.get("XDG_RUNTIME_DIR")
    folder = Path(run) / "kloopy" if run and os.path.isabs(run) else cache_base_dir() / "kloopy" / "run"
    if not hasattr(os, "getuid"):  # Windows: no user numbers or permission bits
        folder.mkdir(parents=True, exist_ok=True)
        return folder
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    st = os.lstat(folder)
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid():
        raise PermissionError(f"{folder} belongs to someone else")
    if st.st_mode & 0o077:
        os.chmod(folder, 0o700)
    return folder


def windows_pipe_exists(name: str) -> Optional[bool]:
    """Windows: is there a named pipe `name` (a QLocalServer listening)? Read from the pipe
    folder's listing, without connecting: a connection would block for seconds when the
    server never accepts (the 0.5.0 guide), and each one uses up one of its few pipe
    instances. A pipe goes away with its process, so it exists only while that runs.
    None elsewhere, or when the listing can't be read."""
    if not IS_WINDOWS:
        return None
    try:
        names = os.listdir("\\\\.\\pipe\\")
    except OSError:
        return None
    wanted = name.lower()
    return any(n.lower() == wanted for n in names)


_held_names: Dict[str, int] = {}  # mutex handles, for as long as this process runs


def windows_hold(name: str) -> bool:
    """Windows: take `name` for this process, in one step, so of two programs started together only one
    gets it (several can listen on one pipe name there). False: another process has it. It is free
    again when the process ends, however that happens. Elsewhere always True: there the socket does this."""
    if not IS_WINDOWS or name in _held_names:
        return True
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
        kernel32.CreateMutexW.restype = wintypes.HANDLE
        kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel32.CreateMutexW(None, False, name)
        error = ctypes.get_last_error()  # type: ignore[attr-defined]
    except (AttributeError, OSError):
        return True
    if not handle:
        return error != 5  # access denied: it exists, made by a program with other rights
    if error == 183:  # ERROR_ALREADY_EXISTS
        kernel32.CloseHandle(handle)
        return False
    _held_names[name] = handle
    return True


def windows_release(name: str) -> None:
    handle = _held_names.pop(name, None)
    if handle is not None:
        import ctypes

        ctypes.WinDLL("kernel32").CloseHandle(ctypes.c_void_p(handle))  # type: ignore[attr-defined]


def windows_mark_running() -> None:
    """The mutex the uninstaller looks for (packaging/windows/kloopy.iss). Kloopy and the guide both make it."""
    if IS_WINDOWS:
        try:
            import ctypes

            ctypes.windll.kernel32.CreateMutexW(None, False, "KloopyRunning")  # held until the process ends
        except (AttributeError, OSError):
            pass


def windows_restart_after_update(args: str) -> None:
    """Have the installer start this program again with `args` after it closed it for an update."""
    if IS_WINDOWS:
        try:
            import ctypes

            # not after a crash, a hang or a restart of the computer (that is what start at login is for)
            ctypes.windll.kernel32.RegisterApplicationRestart(ctypes.c_wchar_p(args), 1 | 2 | 8)
        except (AttributeError, OSError):
            pass


def windows_allow_foreground() -> None:
    """Let the program that is about to be told so bring its window to the front: Windows allows that
    only to the one the user has just started, which is this one."""
    if IS_WINDOWS:
        try:
            import ctypes

            ctypes.windll.user32.AllowSetForegroundWindow(ctypes.c_ulong(0xFFFFFFFF))  # ASFW_ANY
        except (AttributeError, OSError):
            pass


def socket_name(name: str) -> str:
    """The name for a QLocalServer. A bare name would be a file in /tmp, where another user of
    this computer could take it first. Windows has no files for it (see single_window.server)."""
    if IS_WINDOWS:
        return name
    try:
        return str(private_run_dir() / name)
    except OSError as exc:
        logging.getLogger(__name__).warning("No private folder for %s: %s", name, exc)
        return str(Path(tempfile.mkdtemp(prefix="kloopy-")) / name)  # two windows rather than an open door


def _udev_command() -> str:
    """Reads the rule as the user and only writes as root: root can't look into a running AppImage."""
    from .resources import REPO_DIR

    rule = shlex.quote(str(REPO_DIR / "udev" / "70-ploopy.rules"))
    return (f"cat {rule} | sudo tee /etc/udev/rules.d/70-ploopy.rules >/dev/null"
            " && sudo udevadm control --reload && sudo udevadm trigger")


def bootloader_access_hint() -> Tuple[str, str]:
    """(what to do, command) when the bootloader can't be opened to read the flash."""
    if IS_LINUX:
        return ("Install Kloopy's udev rule with this command, in a terminal, then click “Try Again”. The trackball can "
                "stay plugged in. If you installed the rule before Kloopy 0.6, it needs the new one."), _udev_command()
    return "Close other programs that use the trackball's bootloader, then click “Try Again”.", ""


def permission_hint(path: str) -> str:
    """What to do when the trackball's raw HID interface can't be opened."""
    if IS_LINUX:
        if getattr(sys, "frozen", False):  # AppImage: the rule ships inside the app
            return (
                f"Permission denied opening {path}. Install Kloopy's udev rule once, then replug "
                f"the trackball:\n  {_udev_command()}"
            )
        return (
            f"Permission denied opening {path}. Install the udev rule from this repo "
            f"(udev/70-ploopy.rules, see README.md) and replug the trackball."
        )
    if IS_MACOS:
        return (
            f"Permission denied opening the trackball ({path}). If macOS asked about "
            f"Input Monitoring, allow Kloopy (or your terminal) in System Settings → "
            f"Privacy & Security, then restart Kloopy."
        )
    return (
        f"Could not open the trackball ({path}). Close other apps that talk to it "
        f"(VIA in a browser, other configurators) and replug it."
    )


# ---------------------------------------------------------------------------
# RP2040 bootloader drive
# ---------------------------------------------------------------------------


def _linux_candidates() -> List[Path]:
    user = os.environ.get("USER", "")
    paths = [Path(f"/run/media/{user}/{RP2_LABEL}"), Path(f"/media/{user}/{RP2_LABEL}"), Path(f"/mnt/{RP2_LABEL}")]
    try:
        for line in Path("/proc/mounts").read_text().splitlines():
            fields = line.split()
            # a second one is mounted as "RPI-RP21"
            if len(fields) > 1 and re.search(rf"/{RP2_LABEL}\d*$", fields[1].replace("\\040", " ")):
                paths.append(Path(fields[1].replace("\\040", " ")))
    except OSError:
        pass
    return paths


def _macos_candidates() -> List[Path]:
    vols = Path("/Volumes")
    try:
        # a second RP2040 drive mounts as "RPI-RP2 1"
        return sorted(p for p in vols.iterdir() if p.name.startswith(RP2_LABEL))
    except OSError:
        return []


def _windows_removable_drives() -> List[Path]:
    """Removable drive roots (skips network and optical drives, which can be slow)."""
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        mask = kernel32.GetLogicalDrives()
        roots = []
        for i in range(26):
            if not mask & (1 << i):
                continue
            root = f"{chr(65 + i)}:\\"
            if kernel32.GetDriveTypeW(ctypes.c_wchar_p(root)) == 2:  # DRIVE_REMOVABLE
                roots.append(Path(root))
        return roots
    except Exception:
        return [Path(f"{chr(c)}:\\") for c in range(ord("D"), ord("Z") + 1)]


def rp2_candidates() -> List[Path]:
    if IS_WINDOWS:
        return _windows_removable_drives()
    if IS_MACOS:
        return _macos_candidates()
    return _linux_candidates()


def find_rp2_mounts() -> List[Path]:
    """The mounted RP2040 bootloader drives, recognised by their INFO_UF2.TXT. Other boards have such a
    file too (RP2350, many with a bootloader of their own), with another Board-ID."""
    out: List[Path] = []
    for p in rp2_candidates():
        try:
            if p not in out and (p / RP2_MARKER).is_file():
                with open(p / RP2_MARKER, "rb") as f:
                    if _RP2_BOARD.search(f.read(4096)):
                        out.append(p)
        except OSError:
            continue
    return out


def find_rp2_mount() -> Optional[Path]:
    """The first mounted RP2040 bootloader drive, if any."""
    return next(iter(find_rp2_mounts()), None)


def rp2_block_device() -> Optional[Path]:
    """Linux only: the unmounted bootloader drive, so it can be mounted with udisks."""
    if not IS_LINUX:
        return None
    dev = Path(f"/dev/disk/by-label/{RP2_LABEL}")
    return dev if dev.exists() else None


# ---------------------------------------------------------------------------
# Stopping a build
# ---------------------------------------------------------------------------


def _children_linux(pid: int) -> List[int]:
    out = []
    for entry in Path("/proc").glob("[0-9]*/stat"):
        try:
            fields = entry.read_text().rsplit(")", 1)[1].split()
        except (OSError, IndexError):
            continue
        if len(fields) > 1 and int(fields[1]) == pid:
            out.append(int(entry.parent.name))
    return out


def _children_pgrep(pid: int) -> List[int]:
    try:
        out = subprocess.run(["pgrep", "-P", str(pid)], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return [int(x) for x in out.split() if x.isdigit()]


def child_pids(pid: int) -> List[int]:
    return _children_linux(pid) if IS_LINUX else _children_pgrep(pid)


# For subprocess' creationflags, when Kloopy only wants a program's answer. The installed app has no console, so
# Windows would open one for each such program: it flashes up and takes the focus from Kloopy's window.
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def kill_process_tree(pid: int) -> None:
    """Stop pid's descendants (deepest first), so Cancel also stops make and the compilers."""
    if pid <= 0:
        return
    if IS_WINDOWS:
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            capture_output=True,
            timeout=15,
            creationflags=NO_WINDOW,
        )
        return
    todo, seen = [pid], []
    while todo:
        p = todo.pop()
        for c in child_pids(p):
            seen.append(c)
            todo.append(c)
    for p in reversed(seen):
        try:
            os.kill(p, signal.SIGTERM)
        except OSError:
            pass


# ---------------------------------------------------------------------------
# Starting the on-screen gesture guide (``kloopy --hud``) at login
# ---------------------------------------------------------------------------

AUTOSTART_NAME = "kloopy-hud"
_MAC_AGENT_ID = "io.github.tripbe.kloopy.hud"
_WIN_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_WIN_APPROVED_KEY = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"


def kloopy_command(*args: str) -> List[str]:
    """The command that starts Kloopy with `args`: the installed app, the AppImage, or the
    source launcher."""
    if getattr(sys, "frozen", False):
        # Inside an AppImage sys.executable is a temporary mount. Only then: Kloopy started from
        # another program's AppImage (a terminal, say) inherits that program's APPIMAGE.
        appimage = os.environ.get("APPIMAGE")
        if IS_LINUX and appimage and os.path.isfile(appimage):
            return [appimage, *args]
        return [sys.executable, *args]
    launcher = Path(__file__).resolve().parents[1] / "bin" / "kloopy"
    return [sys.executable, str(launcher), *args]


def hud_command() -> List[str]:
    """The command that starts the on-screen gesture guide."""
    return kloopy_command("--hud")


def switch_profile_command(name: str) -> List[str]:
    """The command that puts a saved profile on the trackball, in Kloopy's window. name: the file's name in the
    profiles folder, without a path."""
    return kloopy_command(f"--switch-profile={name}")


def hud_settings_command() -> List[str]:
    """The command that opens only the guide's settings window (see HudTray.open_settings)."""
    return kloopy_command("--hud-settings")


def desktop_exec(cmd: List[str]) -> str:
    """`cmd` for the Exec line of a .desktop file (Desktop Entry Specification: quoting, then the
    escaping of every string value, and % is a field code)."""
    out = []
    for arg in cmd:
        if any(ord(c) < 32 or ord(c) == 127 for c in arg):
            raise ValueError(f"Kloopy can't start by itself from a folder with this name: {arg!r}")
        if not arg or any(c in arg for c in " \"'\\><~|&;$*?#()`"):
            for c in '\\"`$':
                arg = arg.replace(c, "\\" + c)
            arg = f'"{arg}"'
        out.append(arg.replace("\\", "\\\\").replace("%", "%%"))
    return " ".join(out)


def autostart_path() -> Optional[Path]:
    """The file that starts the guide at login (None on Windows, which uses the registry)."""
    if IS_WINDOWS:
        return None
    if IS_MACOS:
        return Path.home() / "Library" / "LaunchAgents" / f"{_MAC_AGENT_ID}.plist"
    return config_base_dir() / "autostart" / f"{AUTOSTART_NAME}.desktop"


def autostart_enabled() -> bool:
    if IS_WINDOWS:
        try:
            import winreg  # type: ignore[import-not-found]

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _WIN_RUN_KEY) as key:
                winreg.QueryValueEx(key, AUTOSTART_NAME)
        except OSError:
            return False
        try:  # switched off in the Task Manager: the entry stays, and this says so
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _WIN_APPROVED_KEY) as key:
                state = winreg.QueryValueEx(key, AUTOSTART_NAME)[0]
            return not (isinstance(state, bytes) and state[:1] and state[0] & 1)
        except OSError:
            return True
    path = autostart_path()
    return bool(path and path.is_file())


def _mac_app_not_installed(program: str) -> bool:
    """Kloopy.app was opened from the disk image, or macOS runs a shadow copy of it because it was never
    moved out of Downloads. Both are mounted read-only and gone later: the guide would silently not start."""
    if ".app/Contents/" not in program:
        return False
    try:
        return bool(os.statvfs(program).f_flag & os.ST_RDONLY)
    except OSError:
        return False


def set_autostart(on: bool, command: Optional[List[str]] = None) -> None:
    """Start the guide at login (XDG autostart entry, LaunchAgent, or the Windows Run key),
    or stop doing so."""
    cmd = command or hud_command()
    if IS_WINDOWS:
        import winreg  # type: ignore[import-not-found]

        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _WIN_RUN_KEY) as key:
            if on:
                winreg.SetValueEx(key, AUTOSTART_NAME, 0, winreg.REG_SZ,
                                  subprocess.list2cmdline(cmd))
                try:  # else the Task Manager's "disabled" would still count
                    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _WIN_APPROVED_KEY, 0, winreg.KEY_SET_VALUE) as k:
                        winreg.DeleteValue(k, AUTOSTART_NAME)
                except OSError:
                    pass
            else:
                try:
                    winreg.DeleteValue(key, AUTOSTART_NAME)
                except OSError:
                    pass
        return
    path = autostart_path()
    assert path is not None
    if not on:
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        return
    if IS_MACOS and _mac_app_not_installed(cmd[0]):
        raise ValueError("Move Kloopy to the Applications folder first, then open it from there. "
                         "From where it is now, it can't start at login.")
    path.parent.mkdir(parents=True, exist_ok=True)
    if IS_MACOS:
        from xml.sax.saxutils import escape

        args = "\n".join(f"        <string>{escape(a)}</string>" for a in cmd)
        text = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
            '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
            '<plist version="1.0">\n<dict>\n'
            f"    <key>Label</key>\n    <string>{_MAC_AGENT_ID}</string>\n"
            f"    <key>ProgramArguments</key>\n    <array>\n{args}\n    </array>\n"
            "    <key>RunAtLoad</key>\n    <true/>\n"
            "</dict>\n</plist>\n"
        )
    else:
        text = (
            "[Desktop Entry]\nType=Application\nName=Kloopy gesture guide\n"
            "Comment=Shows the trackball's gestures on screen while a gesture button is held\n"
            f"Exec={desktop_exec(cmd)}\n"
            "Icon=kloopy\nTerminal=false\nNoDisplay=true\nX-GNOME-Autostart-enabled=true\n"
        )
    path.write_text(text, encoding="utf-8")


def has_screen() -> bool:
    """False when Qt draws nowhere (tests, screenshots). A gesture guide started from there would
    be invisible and, being the only one allowed, keep the real one from starting."""
    from PyQt6.QtGui import QGuiApplication

    return QGuiApplication.platformName() not in ("offscreen", "minimal")


def session_ending() -> bool:
    """The computer is logging out or shutting down, as far as the system tells: nothing should hold
    it up then. Asking must not start a service, so only running ones are asked."""
    if IS_WINDOWS:
        try:
            import ctypes

            return bool(ctypes.windll.user32.GetSystemMetrics(0x2000))  # SM_SHUTTINGDOWN
        except (AttributeError, OSError):
            return False
    if IS_MACOS or desktop() != "kde":
        return False
    # Plasma on Wayland closes the windows without the session signal Qt has for this
    try:
        from PyQt6.QtDBus import QDBusConnection, QDBusMessage

        bus = QDBusConnection.sessionBus()
        names = bus.interface()
        if names is None:
            return False
        if names.isServiceRegistered("org.kde.Shutdown").value():  # runs only during a logout
            return True
        if not names.isServiceRegistered("org.kde.ksmserver").value():
            return False
        ask = QDBusMessage.createMethodCall("org.kde.ksmserver", "/KSMServer",
                                            "org.kde.KSMServerInterface", "isShuttingDown")
        return bus.call(ask, timeout=500).arguments() == [True]
    except (ImportError, RuntimeError):
        return False


_OWN_ENV: Dict[str, Optional[str]] = {}  # name -> the value before set_own_env changed it


def set_own_env(name: str, value: str) -> None:
    """Set an environment variable for this process only (the guide's layer-shell or xcb):
    programs it starts with start_detached get the value it had before."""
    _OWN_ENV.setdefault(name, os.environ.get(name))
    os.environ[name] = value


def _env_for_others() -> Optional[Dict[str, str]]:
    if not _OWN_ENV:
        return None  # nothing changed: inherit as it is
    env = dict(os.environ)
    for name, before in _OWN_ENV.items():
        if before is None:
            env.pop(name, None)
        else:
            env[name] = before
    return env


def start_detached(cmd: List[str]) -> None:
    """Start a program that keeps running after Kloopy exits, with the environment as it was
    before set_own_env (Kloopy started from the guide's tray must not become a layer surface)."""
    kwargs = {}
    if IS_WINDOWS:
        kwargs["creationflags"] = (getattr(subprocess, "DETACHED_PROCESS", 0)
                                   | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    else:
        kwargs["start_new_session"] = True
    subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, close_fds=True, env=_env_for_others(), **kwargs)


_MAC_ACTIVITY: List[int] = []


def macos_background_app() -> bool:
    """macOS: make this process an accessory app (no Dock icon, never becomes the active
    app), for the gesture guide. Call after the QApplication exists. Returns True when set."""
    if not IS_MACOS:
        return False
    import ctypes
    import ctypes.util

    try:
        objc = ctypes.cdll.LoadLibrary(ctypes.util.find_library("objc"))
        objc.objc_getClass.restype = ctypes.c_void_p
        objc.objc_getClass.argtypes = [ctypes.c_char_p]
        objc.sel_registerName.restype = ctypes.c_void_p
        objc.sel_registerName.argtypes = [ctypes.c_char_p]
        send = ctypes.cast(objc.objc_msgSend, ctypes.c_void_p).value
        get = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(send)
        set_policy = ctypes.CFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p,
                                      ctypes.c_long)(send)
        sel = objc.sel_registerName
        app = get(objc.objc_getClass(b"NSApplication"), sel(b"sharedApplication"))
        if not app:
            return False
        # NSApplicationActivationPolicyAccessory = 1
        ok = bool(set_policy(app, sel(b"setActivationPolicy:"), 1))
        # No App Nap: a background app without visible windows gets its timers slowed down,
        # and the guide polls events every few ms and renews its event lease every 4 s.
        make_str = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                                    ctypes.c_char_p)(send)
        begin = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                                 ctypes.c_uint64, ctypes.c_void_p)(send)
        info = get(objc.objc_getClass(b"NSProcessInfo"), sel(b"processInfo"))
        reason = make_str(objc.objc_getClass(b"NSString"), sel(b"stringWithUTF8String:"),
                          b"Kloopy gesture guide follows the trackball")
        # NSActivityUserInitiatedAllowingIdleSystemSleep | NSActivityLatencyCritical
        token = begin(info, sel(b"beginActivityWithOptions:reason:"),
                      0x00EFFFFF | 0xFF00000000, reason)
        if token:
            get(token, sel(b"retain"))
            _MAC_ACTIVITY.append(token)  # keep it for the life of the process
        return ok
    except (OSError, AttributeError, TypeError):
        return False


# ---- installed programs (installed_programs.py reads them) ----

@dataclass
class ProgramSources:
    """Where this system keeps its list of programs."""

    system: str  # as os_name()
    folders: List[Tuple[Path, str]]  # and how the folder is written in Win+R
    desktop: str = ""
    languages: Tuple[str, ...] = ()  # for names in .desktop files, the best first
    path_dirs: Tuple[Path, ...] = ()
    app_paths: Dict[str, str] = field(default_factory=dict)  # Windows: "vlc.exe" → its file


def _languages() -> Tuple[str, ...]:
    text = os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or ""
    out: List[str] = []
    for lang in [*os.environ.get("LANGUAGE", "").split(":"), text]:
        lang = re.split(r"[.@]", lang)[0]
        if lang in ("", "C", "POSIX"):
            continue
        out += [lang, lang.split("_")[0]]
    return tuple(dict.fromkeys(out))


def _windows_app_paths() -> Dict[str, str]:
    """The programs Win+R knows by name besides those on the PATH."""
    import winreg

    out: Dict[str, str] = {}
    for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(root, r"Software\Microsoft\Windows\CurrentVersion\App Paths") as key:
                for i in range(winreg.QueryInfoKey(key)[0]):
                    name = winreg.EnumKey(key, i)
                    try:
                        out[name] = os.path.expandvars(str(winreg.QueryValue(key, name))).strip('"')
                    except OSError:
                        continue
        except OSError:
            continue
    return out


def program_icon(ref: str, size: int):
    """Windows and macOS: a program's own icon as a QImage of `size`, from its .exe, .lnk or .app,
    as the system's file manager shows it; None if there is none. Main thread only (the system's
    icon calls are); the program is never started. Linux reads the icon theme (ring_icons)."""
    from PyQt6.QtCore import QFileInfo, QSize
    from PyQt6.QtWidgets import QFileIconProvider

    if not ref or "\x00" in ref:
        return None
    path = Path(ref)
    if IS_WINDOWS:
        if path.suffix.lower() not in (".exe", ".lnk") or not path.is_file():
            return None
    elif IS_MACOS:
        if path.suffix.lower() != ".app" or not path.is_dir():
            return None
    else:
        return None
    icon = QFileIconProvider().icon(QFileInfo(str(path)))
    if icon.isNull():
        return None
    image = icon.pixmap(QSize(size, size)).toImage()
    return None if image.isNull() else image


def program_sources() -> ProgramSources:
    path_dirs = tuple(Path(p) for p in os.environ.get("PATH", "").split(os.pathsep) if p)
    if IS_WINDOWS:
        menu = r"Microsoft\Windows\Start Menu\Programs"
        folders = [(Path(os.environ[var]) / menu, f"%{var}%\\{menu}") for var in ("ProgramData", "AppData") if os.environ.get(var)]
        return ProgramSources("windows", folders, "windows", path_dirs=path_dirs, app_paths=_windows_app_paths())
    if IS_MACOS:
        names = ("/Applications", "/System/Applications", str(Path.home() / "Applications"))
        return ProgramSources("macos", [(Path(p), "") for p in names], "macos")
    data = [os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local/share"),
            *(os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")]
    folders = [(Path(d) / "applications", "") for d in dict.fromkeys(data) if d]
    return ProgramSources("linux", folders, desktop(), _languages(), path_dirs)
