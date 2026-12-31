"""Esc closes the gesture guide's ring held open (gestures without a held button), KDE on
Wayland (macOS: mac_esc.py; esc_key() picks the one for this system). The ring never takes the keyboard, so Esc is taken as a global shortcut, and only
while such a ring is on the screen.

A small KWin script holds it: registerShortcut with a "_k_session:" name, which kglobalaccel
never writes to kglobalshortcutsrc, and which is given back when the script is unloaded. The
guide loads the script when the ring opens and unloads it when it closes. So that a crashed
guide can't keep Esc, the script watches the guide itself: every WATCH_MS it asks D-Bus whether
the guide's connection still exists (NameHasOwner) and unloads itself when it doesn't, and in any
case after MAX_MS unless the guide loads it again (it does so every RELOAD_MS while the ring
stays). A KWin restart drops the script, and with it Esc.
"""

from __future__ import annotations

import logging
import os
import tempfile
from pathlib import Path
from typing import Optional

from PyQt6.QtCore import QObject, QTimer, pyqtSignal, pyqtSlot

from . import platform_support

log = logging.getLogger("kloopy.hud")

PLUGIN = "kloopy-hud-esc"
SHORTCUT = "_k_session:kloopy-hud-esc"  # "_k_session:": never saved in kglobalshortcutsrc
WATCH_MS = 500    # the script checks this often that the guide still exists
MAX_MS = 90_000   # ... and gives Esc back after this long unless loaded again
RELOAD_MS = 60_000  # the guide loads it again this often while the ring stays open


def can_take_esc() -> bool:
    """The guide can take Esc here while its ring is held open."""
    here = platform_support.desktop()
    return here in ("macos", "windows") or (here == "kde" and platform_support.hud_window_mode() in ("layer-shell", "xwayland"))


def esc_key() -> Optional[QObject]:
    """What takes Esc on this system (ok, held, grab(), release(), pressed, stop()); None if nothing can."""
    if not can_take_esc():
        return None
    if platform_support.desktop() == "macos":
        from .mac_esc import MacEscKey

        return MacEscKey()
    if platform_support.desktop() == "windows":
        from .win_esc import WinEscKey

        return WinEscKey()
    return KWinEscKey()


DIGIT_SHORTCUT = "_k_session:kloopy-hud-layer-{n}"  # number keys choose the layer (also never saved)
MAX_DIGITS = 8  # keys 0-7 for layers 0-7


def script_text(service: str, guide: str, esc: bool = True, digits: int = 0) -> str:
    """The KWin script: Esc and the number keys 0 .. digits-1 (plain, without modifiers) call the
    guide; it unloads itself when the guide's connection (`guide`, its unique D-Bus name) is
    gone, or after MAX_MS."""
    for value in (service, guide):
        if not value or not all(c.isalnum() or c in ".:_-" for c in value):
            raise ValueError("not a D-Bus name")
    keys = ""
    if esc:
        keys += (f'registerShortcut("{SHORTCUT}", "Kloopy gesture guide: Esc closes the ring", "Escape", function () {{\n'
                 f'    callDBus("{service}", "/esc", "org.kloopy.Hud", "esc");\n'
                 "});\n")
    for n in range(max(0, min(MAX_DIGITS, int(digits)))):
        keys += (f'registerShortcut("{DIGIT_SHORTCUT.format(n=n)}", "Kloopy gesture guide: layer {n}", "{n}", function () {{\n'
                 f'    callDBus("{service}", "/esc", "org.kloopy.Hud", "digit", {n});\n'
                 "});\n")
    return (
        f'var plugin = "{PLUGIN}";\n'
        "function unload() {\n"
        '    callDBus("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", "unloadScript", plugin);\n'
        "}\n"
        + keys +
        "var left = " + str(MAX_MS // WATCH_MS) + ";\n"
        "var watch = new QTimer();\n"
        f"watch.interval = {WATCH_MS};\n"
        "watch.timeout.connect(function () {\n"
        "    left -= 1;\n"
        "    if (left <= 0) { watch.stop(); unload(); return; }\n"
        '    callDBus("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "NameHasOwner",\n'
        f'             "{guide}", function (alive) {{ if (!alive) {{ watch.stop(); unload(); }} }});\n'
        "});\n"
        "watch.start();\n"
    )


class _EscReceiver(QObject):
    def __init__(self, owner: "KWinEscKey") -> None:
        super().__init__(owner)
        self._owner = owner

    @pyqtSlot()
    def esc(self) -> None:
        self._owner.deliver()

    @pyqtSlot(int)
    def digit(self, n: int) -> None:
        self._owner.deliver_digit(n)


class KWinEscKey(QObject):
    """take(esc, digits) while the ring is held open, release() when it closes; `pressed` on
    plain Esc, `digit(n)` on a plain number key 0 .. digits-1."""

    pressed = pyqtSignal()
    digit = pyqtSignal(int)

    def __init__(self) -> None:
        super().__init__()
        from PyQt6.QtDBus import QDBusConnection, QDBusInterface

        self._bus = QDBusConnection.sessionBus()
        self.service = f"org.kloopy.HudEsc.p{os.getpid()}"
        self._receiver = _EscReceiver(self)
        self.ok = self._bus.registerService(self.service) and self._bus.registerObject(
            "/esc", "org.kloopy.Hud", self._receiver, QDBusConnection.RegisterOption.ExportAllSlots
        )
        self._kwin = QDBusInterface("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", self._bus)
        self._script: Optional[Path] = None
        self.held = False  # Esc
        self.digits = 0    # number keys 0 .. digits-1
        self._reload = QTimer(self)
        self._reload.setInterval(RELOAD_MS)
        self._reload.timeout.connect(self._load)
        if not self.ok:
            return
        try:
            script_text(self.service, self._bus.baseService())  # the names are fit for a script
        except ValueError as exc:
            log.warning("The script for Esc can't be written: %s", exc)
            self.ok = False
            return
        self._kwin.call("unloadScript", PLUGIN)  # one left behind (its watchdog would end it soon)
        from .hud_platform import watch_kwin

        # KWin restarted while the ring was held open: Esc went with its scripts; taken again
        self._kwin_watch = watch_kwin(self, self._kwin_back)

    def _kwin_back(self) -> None:
        if self.held or self.digits:
            self._load()

    @staticmethod
    def _write_script(text: str) -> Path:
        """KWin runs this file, so nobody else may change it or choose where it is written."""
        folder = platform_support.private_run_dir()
        script = folder / "hud_esc.js"
        fd, tmp = tempfile.mkstemp(dir=folder, prefix="hud_esc-")  # a new file, 0600
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(text)
            os.replace(tmp, script)  # a link in its place is replaced, not followed
        except OSError:
            Path(tmp).unlink(missing_ok=True)
            raise
        return script

    def _load(self) -> None:
        """(Again:) a fresh script with the keys held now, so its time limit starts again."""
        try:
            self._script = self._write_script(script_text(self.service, self._bus.baseService(),
                                                          self.held, self.digits))
        except (OSError, ValueError) as exc:
            log.warning("The script for Esc can't be written: %s", exc)
            self.held, self.digits = False, 0  # so the ring doesn't offer keys that do nothing
            self._reload.stop()
            self._kwin.call("unloadScript", PLUGIN)
            return
        self._kwin.call("unloadScript", PLUGIN)
        self._kwin.call("loadScript", str(self._script), PLUGIN)
        self._kwin.call("start")

    def take(self, esc: bool, digits: int = 0) -> None:
        """Hold Esc (or not) and the number keys 0 .. digits-1; nothing held: all given back."""
        digits = max(0, min(MAX_DIGITS, int(digits))) if self.ok else 0
        esc = bool(esc) and self.ok
        if (esc, digits) == (self.held, self.digits):
            return
        self.held, self.digits = esc, digits
        if not esc and not digits:
            self._reload.stop()
            self._kwin.call("unloadScript", PLUGIN)
            return
        self._reload.start()
        self._load()

    def grab(self) -> None:
        self.take(True, self.digits)

    def release(self) -> None:
        self.take(False, 0)

    def deliver(self) -> None:
        if self.held:
            self.pressed.emit()

    def deliver_digit(self, n: int) -> None:
        if 0 <= n < self.digits:
            self.digit.emit(n)

    def stop(self) -> None:
        """The guide quits."""
        self.release()
        if self._script is not None:
            try:
                self._script.unlink(missing_ok=True)
            except OSError as exc:
                log.debug("Removing %s: %s", self._script, exc)
