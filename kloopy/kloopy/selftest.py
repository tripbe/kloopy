"""`kloopy --selftest` (hidden): does this build of Kloopy work? For the three app builds and CI.

It opens Kloopy's window and the gesture guide offscreen with a simulated trackball, makes one gesture
and one switch by program, loads the bundled data (icons, themes, keyboard layouts) and opens the guide's
settings window. It ends with 0 ("Kloopy self-test: ok"), or 1 and what failed. A missing module or data
file in a PyInstaller build shows up here.

Nothing on this computer is touched: a temporary folder stands in for the home and the settings, no real
trackball can be found or opened, and nothing is started (no guide, no login entry). It needs no tests.
"""

from __future__ import annotations

import faulthandler
import os
import shutil
import sys
import tempfile
import traceback
from pathlib import Path
from typing import Callable, List, Tuple

TIMEOUT_S = 120  # a step that hangs (a dialog waiting for an answer) ends the test, with where it hung


def _own_home() -> Path:
    """A temporary home and settings folder; set before any of Kloopy's modules looks."""
    home = Path(tempfile.mkdtemp(prefix="kloopy-selftest-"))
    for name in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME", "XDG_DATA_HOME",
                 "XDG_CACHE_HOME"):
        os.environ[name] = str(home)
    run = home / "run"
    run.mkdir(mode=0o700)
    os.environ["XDG_RUNTIME_DIR"] = str(run)
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    os.environ.pop("QT_WAYLAND_SHELL_INTEGRATION", None)
    config = home / "kloopy"
    config.mkdir()
    (config / "ui_state.json").write_text('{"mode": "expert"}', encoding="utf-8")  # no first-start question
    (config / "hud.json").write_text('{"enabled": true}', encoding="utf-8")  # the guide's question answered
    return home


def _no_real_trackballs() -> None:
    from . import hid_device

    def refuse(path):
        raise hid_device.HidDeviceError(f"the self-test doesn't open real devices: {path}")

    hid_device._list_hidraw = hid_device._list_hidapi = lambda: []
    hid_device._open_transport = refuse


def _spin(app, ms: int = 50) -> None:
    from PyQt6.QtCore import QElapsedTimer

    t = QElapsedTimer()
    t.start()
    while t.elapsed() < ms:
        app.processEvents()


def _main_window(app, home: Path) -> str:
    from .devices import MODEL_NANO2
    from .hid_device import MockPloopyDevice
    from .main_window import MainWindow
    from .profiles import ProfileStore

    win = MainWindow(device=MockPloopyDevice(model=MODEL_NANO2, layer_gestures=True), store=ProfileStore())
    win.show()
    _spin(app, 300)
    win.close()
    win.deleteLater()
    _spin(app, 50)
    return "Kloopy's window"


def _guide(app, home: Path) -> str:
    from . import hud
    from .custom_channel import GESTURE_NONE
    from .devices import MODEL_NANO2
    from .hid_device import MockPloopyDevice
    from .hud_apps import AppRules

    dev = MockPloopyDevice(model=MODEL_NANO2, layer_gestures=True)

    class StillCursor:
        def request(self, callback):
            callback(None)

    def open_devices(known, quiet=False):
        if "selftest" in known:
            return []
        link = hud.DeviceLink(dev, "selftest")
        link.quiet = quiet
        return [link] if link.start() else []

    ring = hud.GestureRing("window", 300)
    ctl = hud.HudController(ring, StillCursor(), hud.HudSettings(delay_ms=0), open_devices=open_devices,
                            present_keys=lambda: {"selftest"})
    try:
        ctl.app_rules = AppRules(apps={"selftest-program": 3}, otherwise=0, delay_ms=0, message=False)
        ctl.start()
        link = ctl.links.get("selftest")
        if link is None:
            raise RuntimeError("the guide didn't open the simulated trackball")
        dev.simulate_gesture([(20, 0, GESTURE_NONE), (60, 0, 0)], fired=0)
        end = dev._events.pop()  # held: the ring shows while the button is down
        for ev in link.poll():
            ctl.handle(link, ev)
        _spin(app, 100)
        if not ring.isVisible() or not any(name for name, _keys in ring.labels):
            raise RuntimeError("the ring didn't show the gestures")
        ring.grab()  # it paints
        dev._events.append(end)
        for ev in link.poll():
            ctl.handle(link, ev)
        _spin(app, 50)
        ctl.app_in_front(("selftest-program",))
        if dev.active_layer != 3:
            raise RuntimeError("switching by program didn't switch the layer")
    finally:
        ctl.stop(wait=True)
        ring.deleteLater()
        _spin(app, 50)
    return "the gesture guide"


def _guide_start(app, home: Path) -> str:
    """build_hud(), as `kloopy --hud` calls it, with the user's files. Stand-ins only for what would reach
    the desktop or another Kloopy: the name only one guide can have, the tray, Esc, the program in front."""
    import json
    import logging

    from PyQt6.QtCore import QObject, pyqtSignal

    from . import hud, hud_apps, hud_esc, platform_support
    from .devices import MODEL_NANO2
    from .hid_device import MockPloopyDevice

    dev = MockPloopyDevice(model=MODEL_NANO2, layer_gestures=True)

    class Front(QObject):
        changed = pyqtSignal(object)
        ok = True

        def stop(self):
            pass

    class Name(QObject):
        quitRequested = pyqtSignal()
        pauseRequested = pyqtSignal(float)
        refreshRequested = pyqtSignal()

        def __init__(self):
            super().__init__()
            self.listener = self

        def close(self):
            pass

    class NoTray:
        @staticmethod
        def isSystemTrayAvailable():
            return False

    def open_devices(known, quiet=False):
        if "selftest" in known:
            return []
        link = hud.DeviceLink(dev, "selftest")
        link.quiet = quiet
        return [link] if link.start() else []

    front, controller = Front(), hud.HudController
    stand_ins = [
        (hud, "QApplication", lambda _args: app),  # there can be only one
        (hud, "_single_instance", lambda _app: Name()),
        (hud, "QSystemTrayIcon", NoTray),
        (hud, "HudController", lambda *a: controller(*a, open_devices=open_devices, present_keys=lambda: {"selftest"})),
        (hud_apps, "can_watch_apps", lambda: True),
        (hud_apps, "watch_app_in_front", lambda: front),
        (hud_esc, "esc_key", lambda: None),
        (platform_support, "hud_window_mode", lambda: "window"),
        (platform_support, "macos_background_app", lambda: False),
    ]
    rules = {"apps": {"selftest-program": 3}, "otherwise": 0, "on": True, "delay_ms": 0, "message": False}
    for path, data in ((hud_apps.rules_path(), rules), (hud.settings_path(), {"enabled": True})):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")
    before = [(module, name, getattr(module, name)) for module, name, _new in stand_ins]
    log = logging.getLogger()
    handlers, hook = list(log.handlers), sys.excepthook
    ctl = None
    try:
        for module, name, new in stand_ins:
            setattr(module, name, new)
        if hud.build_hud([]) is None:
            raise RuntimeError("the guide says there is nothing to run")
        ctl = app._kloopy_hud[0]
        if hud_apps.read_status() != hud_apps.STATE_ON:
            raise RuntimeError("Kloopy can't read what the guide says about switching by program")
        front.changed.emit(("selftest-program",))
        for _ in range(100):  # up to 5 s: a reader thread may own the trackball
            if dev.active_layer == 3:
                break
            _spin(app, 50)
        else:
            raise RuntimeError("the started guide didn't switch the layer")
    finally:
        if ctl is not None:
            ctl.stop(wait=True)
        for module, name, old in before:
            setattr(module, name, old)
        sys.excepthook = hook
        for h in [h for h in log.handlers if h not in handlers]:  # Windows can't delete an open log file
            log.removeHandler(h)
            h.close()
    return "the guide's start"


def _data(app, home: Path) -> str:
    from . import keyboard_layouts, ring_icons, ring_themes
    from .app_icon import make_app_icon

    if ring_icons.shipped_image("copy") is None:
        raise RuntimeError("the guide's icons are missing")
    from PyQt6.QtGui import QImageReader

    if missing := set(ring_icons.PICTURE_FORMATS) - {bytes(f).decode() for f in QImageReader.supportedImageFormats()}:
        raise RuntimeError(f"pictures of these kinds can't be read: {', '.join(sorted(missing))}")
    if not ring_themes.available():
        raise RuntimeError("the guide's themes are missing")
    if len(keyboard_layouts.LAYOUTS) < 2:
        raise RuntimeError("the keyboard layouts are missing")
    if make_app_icon().isNull():
        raise RuntimeError("Kloopy's icon is missing")
    return "the bundled data"


def _guide_settings(app, home: Path) -> str:
    from . import platform_support
    from .hud_settings_dialog import HudSettingsDialog

    platform_support.set_autostart = lambda *a, **k: None  # never a login entry
    d = HudSettingsDialog(settings_path=home / "kloopy" / "hud.json", running=lambda: False,
                          start=lambda: None, trackballs=lambda s: [])
    d.show()
    _spin(app, 100)
    d.reject()
    d.deleteLater()
    _spin(app, 50)
    return "the guide's settings window"


def _close(app) -> None:
    """Windows first, then the application, while Python is still whole. Left to the interpreter's end, PyQt
    crashed there in some runs (1 in 20), after everything had passed."""
    from PyQt6 import sip

    from . import ring_icons

    ring_icons._end_all()  # a thread that still draws an icon without Qt crashes
    for w in app.topLevelWidgets():
        if not sip.isdeleted(w):
            sip.delete(w)
    sip.delete(app)


STEPS: List[Tuple[str, Callable]] = [("data", _data), ("window", _main_window), ("guide", _guide),
                                     ("guide's start", _guide_start),
                                     ("settings", _guide_settings)]


def run(qt_args: List[str]) -> int:
    home = _own_home()
    if sys.stderr is not None:  # Windows' app without a console has none, and faulthandler needs it
        faulthandler.dump_traceback_later(TIMEOUT_S, exit=True)
    step, app = "start", None
    try:
        _no_real_trackballs()
        from PyQt6.QtWidgets import QApplication

        app = QApplication([sys.argv[0], *qt_args])
        done = []
        for step, do in STEPS:
            done.append(do(app, home))
        print(f"Kloopy self-test: ok ({', '.join(done)})")
        return 0
    except BaseException:  # SystemExit from a module included: the build is broken either way
        traceback.print_exc()
        print(f"Kloopy self-test: failed in step '{step}'", file=sys.stderr)
        return 1
    finally:
        if app is not None:
            _close(app)
        faulthandler.cancel_dump_traceback_later()
        shutil.rmtree(home, ignore_errors=True)
