"""The gesture guide's "Copied" message: which gestures copy, and watching the clipboard
(Klipper on KDE, Qt elsewhere) for the change that follows."""

from __future__ import annotations

import os
from typing import Optional

from PyQt6.QtCore import QObject, QTimer, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QGuiApplication

from . import platform_support


COPY_WINDOW_S = 1.5  # a clipboard change this soon after a Copy gesture is the trackball's


def is_copy_code(code: int) -> bool:
    """Ctrl+C, Ctrl+Shift+C (terminals), Cmd+C, Ctrl+Insert or the Copy key."""
    from .keycodes import parse_keycode

    if not code:
        return False
    if code == 0x007C:  # the Copy key (HID usage 0x7C, QMK KC_COPY)
        return True
    for name in ("LCTL(KC_C)", "RCTL(KC_C)", "LGUI(KC_C)", "RGUI(KC_C)", "LCTL(KC_INS)", "LCS(KC_C)"):
        try:
            if code == parse_keycode(name):
                return True
        except Exception:
            continue
    return False


class ClipboardWatcher(QObject):
    """Says when the clipboard changed, never what it holds. KDE Plasma: Klipper's D-Bus
    signal clipboardHistoryUpdated (it also comes when the same text is copied again, and
    twice for a new text: collapsed here). X11 and Windows: QClipboard.dataChanged, which
    reports the change without reading anything. Elsewhere (GNOME on Wayland, macOS) nothing
    reports it without tricks: `ok` is False and the settings window says so."""

    changed = pyqtSignal()
    COLLAPSE_MS = 250

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self.ok, self.how = False, ""
        self._collapse = QTimer(self)
        self._collapse.setSingleShot(True)
        self._collapse.setInterval(self.COLLAPSE_MS)
        self._collapse.timeout.connect(self.changed)
        how = clipboard_source()
        if how == "klipper":
            from PyQt6.QtDBus import QDBusConnection

            bus = QDBusConnection.sessionBus()
            self.ok = bus.connect("org.kde.klipper", "/klipper", "org.kde.klipper.klipper",
                                  "clipboardHistoryUpdated", self._signal)
        elif how == "qt":
            QGuiApplication.clipboard().dataChanged.connect(self._signal)
            self.ok = True
        self.how = how if self.ok else ""

    def stop(self) -> None:
        """Stop watching (the guide was switched off)."""
        if self.how == "klipper":
            from PyQt6.QtDBus import QDBusConnection

            QDBusConnection.sessionBus().disconnect("org.kde.klipper", "/klipper", "org.kde.klipper.klipper",
                                                    "clipboardHistoryUpdated", self._signal)
        elif self.how == "qt":
            try:
                QGuiApplication.clipboard().dataChanged.disconnect(self._signal)
            except TypeError:
                pass
        self._collapse.stop()
        self.ok, self.how = False, ""

    @pyqtSlot()
    def _signal(self) -> None:
        if not self._collapse.isActive():
            self._collapse.start()


def clipboard_source() -> str:
    """How the guide can learn that the clipboard changed here: "klipper", "qt" or ""."""
    if platform_support.desktop() == "kde" and _klipper_running():
        return "klipper"
    if platform_support.IS_WINDOWS:
        return "qt"
    wayland = os.environ.get("XDG_SESSION_TYPE") == "wayland" or bool(os.environ.get("WAYLAND_DISPLAY"))
    if platform_support.IS_LINUX and not wayland:
        return "qt"  # X11: the clipboard owner changing is reported to everyone
    return ""


def _klipper_running() -> bool:
    try:
        from PyQt6.QtDBus import QDBusConnection

        iface = QDBusConnection.sessionBus().interface()
        reply = iface.isServiceRegistered("org.kde.klipper") if iface is not None else None
        return bool(reply.value()) if reply is not None else False
    except Exception:
        return False


def copied_message_note() -> str:
    """For the settings window: "" when "Copied" works here, else why it doesn't."""
    if clipboard_source():
        return ""
    if platform_support.desktop() == "kde":
        return "Needs KDE's clipboard (Klipper) running."
    return "This system doesn't tell other programs when something is copied."
