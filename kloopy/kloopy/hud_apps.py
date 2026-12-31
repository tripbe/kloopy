"""A layer for the app in front (KDE Wayland and macOS): which app is in front, and
the layer the rules in app_layers.json give it.

Two separate parts, so other desktops can be added later and other features can use the
same app id:

- KWinActiveApp says which app is in front: a small KWin script sends the active window's
  app ids (its resource class and desktop file name, never its title) to the guide over
  D-Bus each time another window becomes active. On macOS it is mac_front_app.MacActiveApp;
  watch_app_in_front() picks the one for this system.
- AppRules (app_layers.json, plain checked data) gives an app its layer; AppLayerChoice
  decides per trackball what to switch to, as agreed: a rule switches when the app in front
  changes; a layer chosen by hand stays until the next app change; for an app without a rule
  the trackball goes back ("otherwise") only if the guide itself had switched it.

The layer is switched at runtime (RT_TARGET_LAYER), never stored on the trackball. App ids
are never logged.
"""

from __future__ import annotations

import json
import logging
import os
import re
import tempfile
import unicodedata
import zlib
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, Iterable, Optional, Tuple, Union

from PyQt6.QtCore import QObject, pyqtSignal, pyqtSlot

from . import platform_support

log = logging.getLogger("kloopy.hud")

APP_LAYERS_FILE = "app_layers.json"
STATUS_FILE = "hud_status.json"  # in the private run folder: how switching by program is doing, for Kloopy
STATE_ON, STATE_RETRYING, STATE_OFF = "on", "retrying", "off"
MAX_RULES = 200
MAX_LAYER = 31
MAX_NAME = 64
DELAY_MS = (0, 3000)
IGNORED = ("kloopy",)  # until the user changes the list: setting up a layer in Kloopy must not switch it

BY_FILE = platform_support.IS_WINDOWS  # an app's id comes from the name of its program file

Layer = Union[int, str]  # a layer's number, or its name as given in Kloopy ("Media")
_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,127}")


# ---------------------------------------------------------------------------
# The rules
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AppRules:
    """app id (lower case: "vlc", "org.kde.konsole") → layer; `otherwise`: the layer for an
    app without a rule, None to leave the layer as it is. A layer is its number or its name,
    which each trackball looks up in its own layer names (Media is 3 on one, 6 on another)."""

    apps: Dict[str, Layer] = field(default_factory=dict)
    otherwise: Optional[Layer] = 0
    on: bool = True  # off keeps the rules; independent of whether the guide shows anything
    ask: bool = False  # ask before switching to a program's layer
    message: bool = True  # say on the screen that the layer was switched
    ignore: Tuple[str, ...] = IGNORED  # app ids that leave the layer as it is, unlike `otherwise`
    delay_ms: int = 300  # a program must be in front this long, so that Alt+Tab past it switches nothing

    def layer_for(self, ids: Iterable[str]) -> Optional[Layer]:
        for app_id in ids:
            layer = self.apps.get(app_id.lower())
            if layer is not None:
                return layer
        return None

    def ignores(self, ids: Iterable[str]) -> bool:
        """While this program is in front, nothing switches: neither to a layer nor back. A layer of its own
        counts more than the list."""
        ids = tuple(ids)
        return self.layer_for(ids) is None and any(i.lower() in self.ignore for i in ids)


def rules_path() -> Path:
    from .profiles import default_config_dir

    return default_config_dir() / APP_LAYERS_FILE


def _valid_layer(value) -> Optional[Layer]:
    if type(value) is int:
        return value if 0 <= value <= MAX_LAYER else None
    if isinstance(value, str) and value.strip() and len(value) <= MAX_NAME and value.isprintable():
        return value.strip()
    return None


def rules_from_dict(d) -> AppRules:
    """Only what is valid: app ids of letters, digits and . _ + -, layers 0–31 or a layer's
    name. Anything else is left out (the rest still counts)."""
    if not isinstance(d, dict):
        return AppRules(apps={})
    apps: Dict[str, Layer] = {}
    raw = d.get("apps")
    if isinstance(raw, dict):
        for app_id, layer in raw.items():
            if len(apps) >= MAX_RULES:
                break
            layer = _valid_layer(layer)
            if isinstance(app_id, str) and _ID_RE.fullmatch(app_id) and layer is not None:
                apps[app_id.lower()] = layer
    otherwise: Optional[Layer] = 0
    if "otherwise" in d:
        o = d["otherwise"]
        otherwise = None if o is None else (_valid_layer(o) if _valid_layer(o) is not None else 0)
    ignore = d.get("ignore")
    if isinstance(ignore, (list, tuple)):  # an empty one is the user's choice, too
        ignore = tuple(dict.fromkeys(i.lower() for i in ignore if isinstance(i, str) and _ID_RE.fullmatch(i)))[:MAX_RULES]
    else:
        ignore = IGNORED
    delay = d.get("delay_ms")
    delay = max(DELAY_MS[0], min(DELAY_MS[1], delay)) if type(delay) is int else AppRules.delay_ms
    return AppRules(apps=apps, otherwise=otherwise, on=d.get("on") is not False, ask=d.get("ask") is True, message=d.get("message") is not False,
                    ignore=ignore, delay_ms=delay)


def layer_number(layer: Optional[Layer], names: Dict[int, str]) -> Optional[int]:
    """A rule's layer on one trackball: the number, or the layer with that name (any case);
    None when it has no layer of that name."""
    if layer is None or type(layer) is int:
        return layer
    want = layer.casefold()
    return next((n for n, name in sorted(names.items()) if name and name.strip().casefold() == want), None)


def read_rules(path: Optional[Path] = None) -> Optional[AppRules]:
    """For a running guide: the rules, or None while the file can't be read (half written by
    an editor). No file: no rules."""
    path = path or rules_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return AppRules(apps={})
    except (OSError, ValueError):
        return None
    return rules_from_dict(data) if isinstance(data, dict) else None


def load_rules(path: Optional[Path] = None) -> AppRules:
    """The rules, or none when the file is missing or damaged (the feature is then off)."""
    path = path or rules_path()
    try:
        return rules_from_dict(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return AppRules(apps={})


def save_rules(rules: AppRules, path: Optional[Path] = None) -> None:
    """Write the rules; only what load_rules would take. The guide reads them when the file changes."""
    path = path or rules_path()
    clean = asdict(rules_from_dict(asdict(rules)))
    platform_support.make_private(path.parent)
    platform_support.write_file(path, json.dumps(clean, indent=2, ensure_ascii=False) + "\n")


def switching_wanted(path: Optional[Path] = None) -> bool:
    """The background process is needed for this, also when the guide itself is switched off."""
    rules = load_rules(path)
    return rules.on and bool(rules.apps)


def app_id(program_id: str) -> Optional[str]:
    """The rule's app id for an installed program (installed_programs.Program.front_id, "org.kde.konsole.desktop"),
    or for a typed one (on Windows the program's file, "vlc" or "vlc.exe"); None if it can't be one."""
    if BY_FILE:
        return exe_id(program_id)
    text = program_id.strip().removesuffix(".desktop").lower()
    return text if _ID_RE.fullmatch(text) else None


def exe_id(file: str) -> Optional[str]:
    """The app id for a program's file on Windows, "C:\\…\\Paint Shop.exe" → "paint_shop": the one place that decides
    it, for the watcher and the list of programs. A name with letters other than A–Z also gets a number made from
    it, so that two such programs differ. None if there is no name."""
    name = file.strip().strip('"').replace("/", "\\").rpartition("\\")[2].lower().removesuffix(".exe").strip()
    plain = "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c))
    text = re.sub(r"[^a-z0-9._+-]+", "_", plain).strip("_")
    if not name.isascii():
        text = f"{text or 'app'}-{zlib.crc32(name.encode('utf-8')):08x}"
    if text and not text[0].isalnum():
        text = "app" + text
    text = text[:128]
    return text if _ID_RE.fullmatch(text) else None


class AppLayerChoice:
    """What to switch each trackball to when the app in front changes. It remembers the layer
    it switched each trackball to, so it can tell a layer chosen by hand from its own."""

    def __init__(self) -> None:
        self._ours: Dict[str, int] = {}  # trackball key → the layer this switched it to

    def target(self, key: str, rules: AppRules, ids: Tuple[str, ...], active_layer: int,
               names: Optional[Dict[int, str]] = None) -> Optional[int]:
        """The layer to switch to now, or None to leave it. names: the trackball's layer
        names, for rules that name the layer."""
        ours = self._ours.get(key)
        if ours is not None and ours != active_layer:
            del self._ours[key]  # changed by hand since: it stays until a rule says otherwise
            ours = None
        want = layer_number(rules.layer_for(ids), names or {})
        if want is None:  # no rule (or none for this trackball): back only from a layer this chose
            if ours is None:
                return None
            want = layer_number(rules.otherwise, names or {})
            if want is None:
                return None
        return None if want == active_layer else want

    def switched(self, key: str, layer: int) -> None:
        self._ours[key] = layer

    def forget(self, key: str) -> None:
        self._ours.pop(key, None)


def switch_layer(layer: int, path: Optional[str]) -> Tuple[bool, str]:
    """Over an own connection (the reader thread owns the link's): only the layer, unlike
    live_layer.go_to_layer, which also ends drag scroll and sniper at layer 0."""
    from .custom_channel import RT_TARGET_LAYER, CustomChannelClient
    from .hid_device import PloopyDevice, list_connected_ploopy_devices

    for d in list_connected_ploopy_devices():
        if not d.model.supports_custom_fw or (path and d.path != path):
            continue
        dev = PloopyDevice(device_path=d.path, model=d.model)
        try:
            info = dev.connect()
            if layer >= info.layer_count:
                return False, f"{d.model.short_name} has layers 0 to {info.layer_count - 1}"
            client = CustomChannelClient(dev.xfer)
            tel = client.probe_telemetry()
            if tel is None or not tel.can_set_layer:
                return False, f"{d.model.short_name}: this firmware can't switch layers"
            client.set_runtime(RT_TARGET_LAYER, layer)
            return True, ""
        except Exception as exc:
            return False, f"{d.model.short_name}: {exc}"
        finally:
            dev.close()
    return False, "the trackball is gone"


# ---------------------------------------------------------------------------
# Which app is in front (KDE: a KWin script)
# ---------------------------------------------------------------------------


def can_watch_apps() -> bool:
    """Kloopy can find out here which program is in front."""
    here = platform_support.desktop()
    return here in ("macos", "windows") or (here == "kde" and platform_support.wayland_session())


def write_status(state: str) -> None:
    """Tell Kloopy how switching by program is doing: STATE_ON (the program in front is
    known), STATE_RETRYING (the desktop didn't take the watcher yet; it is tried again) or
    STATE_OFF. A small file in the private run folder; no program names."""
    try:
        folder = platform_support.private_run_dir()
        platform_support.write_file(folder / STATUS_FILE, json.dumps({"apps": state}) + "\n")
    except OSError as exc:
        log.debug("Status not written: %s", exc)


def read_status() -> Optional[str]:
    """For Kloopy's page: STATE_ON / STATE_RETRYING / STATE_OFF from the running guide, None if
    it says nothing (not running, or an older guide). Check that the guide runs, too: a guide
    that crashed leaves its last word behind."""
    try:
        data = json.loads((platform_support.private_run_dir() / STATUS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    state = data.get("apps") if isinstance(data, dict) else None
    return state if state in (STATE_ON, STATE_RETRYING, STATE_OFF) else None


def watch_app_in_front() -> Optional[QObject]:
    """Tells which program is in front (attributes ok and ids, signal changed, stop()); None if this system
    can't. For the process with the event loop, in its main thread."""
    if not can_watch_apps():
        return None
    if platform_support.desktop() == "macos":
        from .mac_front_app import MacActiveApp

        return MacActiveApp()
    if platform_support.desktop() == "windows":
        from .win_front_app import WinActiveApp

        return WinActiveApp()
    return KWinActiveApp()


class _AppReceiver(QObject):
    """The D-Bus object the KWin script calls."""

    def __init__(self, owner: "KWinActiveApp") -> None:
        super().__init__(owner)
        self._owner = owner

    @pyqtSlot(str, str)
    def app(self, resource_class: str, desktop_file: str) -> None:
        self._owner.deliver(resource_class, desktop_file)


class KWinActiveApp(QObject):
    """KDE Wayland: a KWin script tells the guide which app is in front, each time it changes
    (and once when loaded). Only the window's resource class and desktop file name are sent,
    never its title."""

    PLUGIN = "kloopy-hud-apps"
    RETRY_MS = 10_000  # a script KWin didn't take is tried again this often
    changed = pyqtSignal(tuple)  # the app's ids, e.g. ("vlc", "vlc") or ("konsole", "org.kde.konsole")
    state_changed = pyqtSignal(str)  # STATE_ON, STATE_RETRYING

    def __init__(self) -> None:
        super().__init__()
        from PyQt6.QtDBus import QDBusConnection, QDBusInterface

        self._bus = QDBusConnection.sessionBus()
        self.service = f"org.kloopy.HudApps.p{os.getpid()}"
        self._receiver = _AppReceiver(self)
        self.ok = self._bus.registerService(self.service) and self._bus.registerObject(
            "/apps", "org.kloopy.Hud", self._receiver, QDBusConnection.RegisterOption.ExportAllSlots
        )
        self._kwin = QDBusInterface("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", self._bus)
        self._script: Optional[Path] = None
        self.ids: Tuple[str, ...] = ()
        self.state = STATE_RETRYING
        from PyQt6.QtCore import QTimer

        self._retry = QTimer(self)
        self._retry.setSingleShot(True)
        self._retry.setInterval(self.RETRY_MS)
        self._retry.timeout.connect(self.load)
        if not self.ok:
            return
        try:
            self._script = self._write_script(self.service)
        except OSError as exc:
            log.warning("The script for the app in front can't be written: %s", exc)
            self.ok = False
            return
        from .hud_platform import watch_kwin

        # KWin restarted: its scripts are gone, this one is loaded again
        self._kwin_watch = watch_kwin(self, self._kwin_back)
        self.load()

    def load(self) -> bool:
        """(Again:) into KWin. Not taken (KWin not there, or busy): tried again after RETRY_MS."""
        from .hud_platform import kwin_loaded

        self._retry.stop()
        self._kwin.call("unloadScript", self.PLUGIN)  # one left behind by a guide that crashed
        ok = kwin_loaded(self._kwin.call("loadScript", str(self._script), self.PLUGIN))
        if ok:
            self._kwin.call("start")
        else:
            self._retry.start()
        self._set_state(STATE_ON if ok else STATE_RETRYING)
        return ok

    def _kwin_back(self) -> None:
        log.info("KWin is back: the script for the program in front is loaded again")
        self.ids = ()  # the program in front is told again
        self.load()

    def _set_state(self, state: str) -> None:
        if state != self.state:
            self.state = state
            if state == STATE_RETRYING:
                log.warning("Layers for programs: KWin didn't take the script; trying again")
            self.state_changed.emit(state)

    @staticmethod
    def script_text(service: str) -> str:
        # KWin 6: windowActivated / activeWindow; KWin 5: clientActivated / activeClient
        return (
            "function send(w) {\n"
            "    if (!w) return;\n"
            f'    callDBus("{service}", "/apps", "org.kloopy.Hud", "app", '
            'String(w.resourceClass || ""), String(w.desktopFileName || ""));\n'
            "}\n"
            "var activated = workspace.windowActivated || workspace.clientActivated;\n"
            "activated.connect(send);\n"
            "send(workspace.activeWindow || workspace.activeClient);\n"
        )

    @classmethod
    def _write_script(cls, service: str) -> Path:
        """KWin runs this file, so nobody else may change it or choose where it is written."""
        folder = platform_support.private_run_dir()
        script = folder / "hud_apps.js"
        fd, tmp = tempfile.mkstemp(dir=folder, prefix="hud_apps-")  # a new file, 0600
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(cls.script_text(service))
            os.replace(tmp, script)  # a link in its place is replaced, not followed
        except OSError:
            Path(tmp).unlink(missing_ok=True)
            raise
        return script

    def deliver(self, resource_class: str, desktop_file: str) -> None:
        ids = tuple(dict.fromkeys(i for i in (desktop_file, resource_class) if i))  # in order, once
        if ids and ids != self.ids:
            self.ids = ids
            self.changed.emit(ids)

    def stop(self) -> None:
        """The guide quits: take the script out of KWin."""
        self._retry.stop()
        if self.ok:
            self._kwin.call("unloadScript", self.PLUGIN)
        if self._script is not None:
            try:
                self._script.unlink(missing_ok=True)
            except OSError as exc:
                log.debug("Removing %s: %s", self._script, exc)
