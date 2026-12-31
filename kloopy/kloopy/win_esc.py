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
# number keys choose the layer: the top row's keys by position (VK_0..VK_7: on a French keyboard
# the key with "1" on it, unshifted) and the number pad's (VK_NUMPAD0..7), plain only
VK_0, VK_NUMPAD0 = 0x30, 0x60
DIGIT_ID, NUMPAD_ID = 0x4B50, 0x4B60  # + n
MAX_DIGITS = 8


def key_of(hotkey_id: int) -> Optional[object]:
    """"esc", a layer number, or None for a hot key that isn't ours."""
    if hotkey_id == HOTKEY_ID:
        return "esc"
    for base in (DIGIT_ID, NUMPAD_ID):
        if base <= hotkey_id < base + MAX_DIGITS:
            return hotkey_id - base
    return None


class _HotKeyFilter(QAbstractNativeEventFilter):
    """Windows sends the hot key to the thread, not to a window; Qt shows each message to this filter."""

    def __init__(self, told: Callable[[object], None]) -> None:
        super().__init__()
        self._told = told

    def nativeEventFilter(self, _kind, message):  # noqa: N802
        from ctypes import wintypes

        msg = wintypes.MSG.from_address(int(message))
        key = key_of(msg.wParam) if msg.message == WM_HOTKEY else None
        if key is not None:
            self._told(key)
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

    def take_digit(self, n: int) -> bool:
        """The top row's key n and the number pad's; True when at least one is free."""
        top = bool(self._register(None, DIGIT_ID + n, MOD_NOREPEAT, VK_0 + n))
        pad = bool(self._register(None, NUMPAD_ID + n, MOD_NOREPEAT, VK_NUMPAD0 + n))
        if not (top or pad):
            self.last_error = ctypes.get_last_error()
        return top or pad

    def give_back_digit(self, n: int) -> None:
        self._unregister(None, DIGIT_ID + n)
        self._unregister(None, NUMPAD_ID + n)


class WinEscKey(QObject):
    """The same as hud_esc.KWinEscKey: `ok`, `held`, grab(), release(), `pressed`, stop(). For the main thread."""

    pressed = pyqtSignal()
    digit = pyqtSignal(int)  # a plain number key 0 .. digits-1

    def __init__(self, keys: Optional[WindowsKeys] = None) -> None:
        super().__init__()
        self.held = False
        self.digits = 0  # number keys 0 .. digits-1 held
        self._keys = keys or WindowsKeys()
        self._filter = _HotKeyFilter(self._told)  # kept: Qt doesn't
        app = QCoreApplication.instance()
        self.ok = app is not None
        if app is not None:
            app.installNativeEventFilter(self._filter)
        self._soon = QTimer(self)  # `pressed` leads to release(), so not from inside the filter
        self._soon.setSingleShot(True)
        self._soon.timeout.connect(self._press)
        self._waiting: list = []  # keys pressed since: "esc" or a layer number

    def grab(self) -> None:
        if self.ok and not self.held:
            self.held = self._keys.take()
            if not self.held:
                log.info("Esc isn't free (Windows error %d), so it doesn't close the ring",
                         getattr(self._keys, "last_error", 0))

    def take(self, esc: bool, digits: int = 0) -> None:
        """Hold Esc (or not) and the number keys 0 .. digits-1; nothing: all given back."""
        if esc and not self.held:
            self.grab()
        elif not esc and self.held:
            self.held = False
            self._keys.give_back()
        digits = max(0, min(MAX_DIGITS, int(digits))) if self.ok and hasattr(self._keys, "take_digit") else 0
        for n in range(digits, self.digits):  # fewer layers now
            self._keys.give_back_digit(n)
        for n in range(self.digits, digits):
            if not self._keys.take_digit(n):
                log.info("Number key %d isn't free (Windows error %d)", n, getattr(self._keys, "last_error", 0))
        self.digits = digits

    def release(self) -> None:
        self._soon.stop()
        self._waiting = []
        self.take(False, 0)

    def _told(self, key: object = "esc") -> None:
        if key == "esc":
            wanted = self.held
        else:
            wanted = isinstance(key, int) and 0 <= key < self.digits
        if wanted:
            self._waiting.append(key)
            self._soon.start(0)

    def _press(self) -> None:
        waiting, self._waiting = self._waiting, []
        for key in waiting:  # in their order; one given back meanwhile doesn't count any more
            if key == "esc":
                if self.held:
                    self.pressed.emit()
            elif key < self.digits:
                self.digit.emit(key)

    def stop(self) -> None:
        self.release()
        app = QCoreApplication.instance()
        if self.ok and app is not None:
            app.removeNativeEventFilter(self._filter)
        self.ok = False
