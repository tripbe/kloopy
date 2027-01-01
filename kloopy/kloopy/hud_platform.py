"""Where the gesture guide's window goes and where the pointer is, per desktop: Qt's cursor,
KWin's cursor through a script on KDE Wayland, the layer-shell surface, XWayland scaling."""

from __future__ import annotations

import logging
import os
from pathlib import Path
import tempfile
from typing import Callable, Optional

from PyQt6.QtCore import QMargins, QObject, QPoint, QTimer, pyqtSlot
from PyQt6.QtGui import QCursor, QGuiApplication
from PyQt6.QtWidgets import QWidget

from . import platform_support

log = logging.getLogger("kloopy.hud")


# ---------------------------------------------------------------------------
# Pointer position
# ---------------------------------------------------------------------------


class QtCursor:
    """X11, Windows, macOS: Qt knows where the pointer is."""

    def request(self, callback: Callable[[Optional[QPoint]], None]) -> None:
        callback(QCursor.pos())


class _CursorReceiver(QObject):
    """The D-Bus object the KWin script calls."""

    def __init__(self, owner: "KWinCursor") -> None:
        super().__init__(owner)
        self._owner = owner

    @pyqtSlot(int, int)
    def cursor(self, x: int, y: int) -> None:
        self._owner.deliver(QPoint(x, y))


class KWinCursor(QObject):
    """KDE Wayland: Qt can't see the pointer outside its own windows. A small KWin script,
    loaded once when the guide starts and kept until it quits, registers a global shortcut
    (no key) whose action sends workspace.cursorPos to this process over D-Bus. Each gesture
    triggers that shortcut through kglobalaccel: no script is loaded or unloaded per gesture
    (Kando saw rare desktop crashes from that pattern). If an answer doesn't come (KWin
    restarted), the script is loaded again for the next request."""

    PLUGIN = "kloopy-hud-cursor"
    # "_k_session:": kglobalaccel never writes it to kglobalshortcutsrc, so nothing is left in
    # System Settings › Shortcuts (it is gone when the script is unloaded)
    SHORTCUT = "_k_session:kloopy-hud-cursor"
    TEXT = "Kloopy gesture guide: pointer position"
    OLD_SHORTCUT = "Kloopy gesture guide: pointer position"  # up to 0.8.9: saved, removed once

    def __init__(self) -> None:
        super().__init__()
        from PyQt6.QtDBus import QDBusConnection, QDBusInterface

        self._callback: Optional[Callable[[Optional[QPoint]], None]] = None
        self._bus = QDBusConnection.sessionBus()
        self.service = f"org.kloopy.Hud.p{os.getpid()}"
        self._receiver = _CursorReceiver(self)
        self.ok = self._bus.registerService(self.service) and self._bus.registerObject(
            "/cursor", "org.kloopy.Hud", self._receiver, QDBusConnection.RegisterOption.ExportAllSlots
        )
        self._kwin = QDBusInterface("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", self._bus)
        self._accel = QDBusInterface("org.kde.kglobalaccel", "/component/kwin",
                                     "org.kde.kglobalaccel.Component", self._bus)
        self._script: Optional[Path] = None
        try:
            self._script = self._write_script(self.service)
        except OSError as exc:  # the guide then asks Qt, which knows less
            log.warning("The script for the pointer position can't be written: %s", exc)
            self.ok = False
        self._loaded = False
        self.map_point: Optional[Callable[[QPoint], QPoint]] = None  # xwayland: into Qt's coordinates
        self._timeout = QTimer(self)
        self._timeout.setSingleShot(True)
        self._timeout.setInterval(300)
        self._timeout.timeout.connect(self._no_answer)
        if self.ok:
            self._forget_old_shortcut()
            self._load()

    def _forget_old_shortcut(self) -> None:
        """The guide up to 0.8.9 left its shortcut in kglobalshortcutsrc (KWin's group): taken
        out once, if it is there. Only that entry; nothing else is touched."""
        from PyQt6.QtDBus import QDBusInterface, QDBusMessage

        reply = self._accel.call("shortcutNames")
        names = reply.arguments()[0] if reply.type() == QDBusMessage.MessageType.ReplyMessage and reply.arguments() \
            else []
        if self.OLD_SHORTCUT in (names or []):
            QDBusInterface("org.kde.kglobalaccel", "/kglobalaccel", "org.kde.KGlobalAccel", self._bus).call(
                "unregister", "kwin", self.OLD_SHORTCUT)
            log.info("The old pointer-position shortcut was removed from KDE's shortcut settings")

    @classmethod
    def _write_script(cls, service: str) -> Path:
        """KWin runs this file, so nobody else may change it or choose where it is written."""
        folder = platform_support.private_run_dir()
        script = folder / "hud_cursor.js"
        fd, tmp = tempfile.mkstemp(dir=folder, prefix="hud_cursor-")  # a new file, 0600
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(f'registerShortcut("{cls.SHORTCUT}", "{cls.TEXT}", "", function () {{\n'
                        f'    callDBus("{service}", "/cursor", "org.kloopy.Hud", "cursor", '
                        "workspace.cursorPos.x, workspace.cursorPos.y);\n});\n")
            os.replace(tmp, script)  # a link in its place is replaced, not followed
        except OSError:
            Path(tmp).unlink(missing_ok=True)
            raise
        return script

    def _load(self) -> None:
        self._kwin.call("unloadScript", self.PLUGIN)  # one left behind by a guide that crashed
        self._kwin.call("loadScript", str(self._script), self.PLUGIN)
        self._kwin.call("start")
        self._loaded = True

    def request(self, callback: Callable[[Optional[QPoint]], None]) -> None:
        if not self.ok:
            callback(None)
            return
        if not self._loaded:
            self._load()
        self._callback = callback
        self._accel.call("invokeShortcut", self.SHORTCUT)
        self._timeout.start()

    def _no_answer(self) -> None:
        self._loaded = False  # KWin restarted, or the script is gone: load it again next time
        self.deliver(None)

    def deliver(self, pos: Optional[QPoint]) -> None:
        self._timeout.stop()
        if pos is not None and getattr(self, "map_point", None) is not None:
            pos = self.map_point(pos)
        cb, self._callback = self._callback, None
        if cb is not None:
            cb(pos)

    def stop(self) -> None:
        """The guide quits: take the script out of KWin."""
        if self.ok:  # also when it isn't known to be loaded (a call that timed out)
            self._kwin.call("unloadScript", self.PLUGIN)
            self._loaded = False
        if self._script is not None:
            try:
                self._script.unlink(missing_ok=True)
            except OSError as exc:
                log.debug("Removing %s: %s", self._script, exc)


def kwin_to_xwayland(pos: QPoint, scale: float, screens=None) -> QPoint:
    """A KWin (logical) position as Qt sees it under XWayland. X11 coordinates are KWin's
    times `scale` (the XWayland scale); Qt's xcb screens keep their X11 position but show a
    size divided by their device pixel ratio, so the point is mapped onto the screen whose
    X11 area holds it. Without this the ring lands on the wrong screen (seen with a 1.6x
    laptop next to a 1x monitor)."""
    nx, ny = pos.x() * scale, pos.y() * scale
    for s in (screens if screens is not None else QGuiApplication.screens()):
        g, dpr = s.geometry(), s.devicePixelRatio()
        if g.x() <= nx < g.x() + g.width() * dpr and g.y() <= ny < g.y() + g.height() * dpr:
            return QPoint(round(g.x() + (nx - g.x()) / dpr), round(g.y() + (ny - g.y()) / dpr))
    return QPoint(round(nx), round(ny))


# ---------------------------------------------------------------------------
# Layer shell (KDE Wayland)
# ---------------------------------------------------------------------------


def make_layer_surface(widget: QWidget) -> Optional[QObject]:
    """Turn the widget's (not yet shown) window into an overlay layer-shell surface that
    never takes keyboard focus. Needs QT_WAYLAND_SHELL_INTEGRATION=layer-shell set before
    the QApplication was made. Returns LayerShellQt::Window (as QObject) or None."""
    import ctypes

    from PyQt6 import sip

    try:
        lib = ctypes.CDLL(platform_support.LAYER_SHELL_LIB)
        get = lib._ZN12LayerShellQt6Window3getEP7QWindow  # LayerShellQt::Window::get(QWindow*)
    except (OSError, AttributeError) as exc:
        log.warning("layer-shell unavailable: %s", exc)
        return None
    get.restype = ctypes.c_void_p
    get.argtypes = [ctypes.c_void_p]
    widget.winId()
    ptr = get(sip.unwrapinstance(widget.windowHandle()))
    if not ptr:
        return None
    lw = sip.wrapinstance(ptr, QObject)
    lw.setProperty("layer", 3)                  # LayerOverlay: above full-screen windows
    lw.setProperty("keyboardInteractivity", 0)  # never focused
    lw.setProperty("scope", "kloopy-hud")
    lw.setProperty("exclusionZone", -1)
    lw.setProperty("activateOnShow", False)
    lw.setProperty("anchors", 1 | 4)            # top + left: margins are the position
    lw.setProperty("margins", QMargins(0, 0, 0, 0))  # the first QMargins set doesn't take
    lw.setProperty("margins", QMargins(0, 0, 0, 0))
    return lw


def kwin_loaded(reply) -> bool:
    """A loadScript answer from KWin: True for a script id, False for an error or -1 (KWin
    refused it, or it was loaded already)."""
    from PyQt6.QtDBus import QDBusMessage

    if reply is None or reply.type() != QDBusMessage.MessageType.ReplyMessage:
        return False
    args = reply.arguments()
    try:
        return bool(args) and int(args[0]) >= 0
    except (TypeError, ValueError):
        return False


def watch_kwin(parent: QObject, came_back: Callable[[], None]) -> Optional[QObject]:
    """Calls `came_back` when KWin's D-Bus service appears again: KWin was restarted, and the
    scripts loaded into it are gone."""
    try:
        from PyQt6.QtDBus import QDBusConnection, QDBusServiceWatcher
    except ImportError:
        return None
    watcher = QDBusServiceWatcher("org.kde.KWin", QDBusConnection.sessionBus(),
                                  QDBusServiceWatcher.WatchModeFlag.WatchForRegistration, parent)
    watcher.serviceRegistered.connect(lambda _name: came_back())
    return watcher
