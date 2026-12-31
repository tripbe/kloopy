"""Windows: Esc closes the ring that is held open (hud_esc.py).

A hot key of Windows' own, registered only while that ring is open: other programs get Esc at all other times. Kloopy
sees no other key. Windows frees it when this process ends, also after a crash.
"""

from __future__ import annotations

import ctypes
import logging
from typing import Callable, Optional

from PyQt6.QtCore import QAbstractNativeEventFilter, QCoreApplication, QObject, QTimer, pyqtSignal

log = logging.getLogger("kloopy.hud")

VK_ESCAPE, MOD_NOREPEAT, WM_HOTKEY = 0x1B, 0x4000, 0x0312
HOTKEY_ID = 0x4B45  # any number below 0xC000, ours within this thread


class _HotKeyFilter(QAbstractNativeEventFilter):
    """Windows sends the hot key to the thread, not to a window; Qt shows each message to this filter."""

    def __init__(self, told: Callable[[], None]) -> None:
        super().__init__()
        self._told = told

    def nativeEventFilter(self, _kind, message):  # noqa: N802
        from ctypes import wintypes

        msg = wintypes.MSG.from_address(int(message))
        if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID:
            self._told()
            return True, 0
        return False, 0


class WindowsKeys:
    """The two calls. The key belongs to the thread that asks for it."""

    def __init__(self) -> None:
        from ctypes import wintypes as w

        user = ctypes.WinDLL("user32", use_last_error=True)
        self._register, self._unregister = user.RegisterHotKey, user.UnregisterHotKey
        self._register.restype, self._register.argtypes = w.BOOL, [w.HWND, ctypes.c_int, w.UINT, w.UINT]
        self._unregister.restype, self._unregister.argtypes = w.BOOL, [w.HWND, ctypes.c_int]

    last_error = 0  # Windows' reason when take() failed (1409: another program has the key)

    def take(self) -> bool:
        """False: another program has it (last_error says why)."""
        ok = bool(self._register(None, HOTKEY_ID, MOD_NOREPEAT, VK_ESCAPE))
        self.last_error = 0 if ok else ctypes.get_last_error()
        return ok

    def give_back(self) -> None:
        self._unregister(None, HOTKEY_ID)


class WinEscKey(QObject):
    """The same as hud_esc.KWinEscKey: `ok`, `held`, grab(), release(), `pressed`, stop(). For the main thread."""

    pressed = pyqtSignal()

    def __init__(self, keys: Optional[WindowsKeys] = None) -> None:
        super().__init__()
        self.held = False
        self._keys = keys or WindowsKeys()
        self._filter = _HotKeyFilter(self._told)  # kept: Qt doesn't
        app = QCoreApplication.instance()
        self.ok = app is not None
        if app is not None:
            app.installNativeEventFilter(self._filter)
        self._soon = QTimer(self)  # `pressed` leads to release(), so not from inside the filter
        self._soon.setSingleShot(True)
        self._soon.timeout.connect(self._press)

    def grab(self) -> None:
        if self.ok and not self.held:
            self.held = self._keys.take()
            if not self.held:
                log.info("Esc isn't free (Windows error %d), so it doesn't close the ring",
                         getattr(self._keys, "last_error", 0))

    def release(self) -> None:
        self._soon.stop()
        if self.held:
            self.held = False
            self._keys.give_back()

    def _told(self) -> None:
        if self.held:
            self._soon.start(0)

    def _press(self) -> None:
        if self.held:
            self.pressed.emit()

    def stop(self) -> None:
        self.release()
        app = QCoreApplication.instance()
        if self.ok and app is not None:
            app.removeNativeEventFilter(self._filter)
        self.ok = False
