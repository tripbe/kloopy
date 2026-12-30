"""macOS: Esc closes the gesture guide's ring held open (hud_esc.py has the same for KDE).

Esc is registered as a hot key (Carbon's RegisterEventHotKey, which needs no permission) only while such a
ring is on the screen; other programs don't get it meanwhile. macOS gives it back when the process ends, also after
a crash. No other key is seen.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import logging

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

log = logging.getLogger("kloopy.hud")

KEY_ESC = 53                     # kVK_Escape
CLASS_KEYBOARD = 0x6B657962      # 'keyb'
HOT_KEY_PRESSED = 5              # kEventHotKeyPressed
SIGNATURE = 0x4B4C5059           # 'KLPY'


class _EventType(ctypes.Structure):
    _fields_ = [("event_class", ctypes.c_uint32), ("kind", ctypes.c_uint32)]


class _HotKeyID(ctypes.Structure):
    _fields_ = [("signature", ctypes.c_uint32), ("id", ctypes.c_uint32)]


_HANDLER = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)


def _carbon():
    name = ctypes.util.find_library("Carbon")
    if not name:
        raise OSError("Carbon isn't there")
    lib, ptr = ctypes.CDLL(name), ctypes.c_void_p
    lib.GetApplicationEventTarget.restype, lib.GetApplicationEventTarget.argtypes = ptr, []
    lib.InstallEventHandler.restype = lib.RegisterEventHotKey.restype = lib.UnregisterEventHotKey.restype = \
        lib.RemoveEventHandler.restype = ctypes.c_int32
    lib.InstallEventHandler.argtypes = [ptr, _HANDLER, ctypes.c_ulong, ctypes.POINTER(_EventType), ptr,
                                        ctypes.POINTER(ptr)]
    lib.RegisterEventHotKey.argtypes = [ctypes.c_uint32, ctypes.c_uint32, _HotKeyID, ptr, ctypes.c_uint32,
                                        ctypes.POINTER(ptr)]
    lib.UnregisterEventHotKey.argtypes = lib.RemoveEventHandler.argtypes = [ptr]
    return lib


class MacEscKey(QObject):
    """The same as hud_esc.KWinEscKey: `ok`, `held`, grab(), release(), `pressed`, stop()."""

    pressed = pyqtSignal()

    def __init__(self, lib=None) -> None:
        super().__init__()
        self.held = False
        self.ok = False
        self._key = ctypes.c_void_p()
        self._installed = ctypes.c_void_p()
        self._callback = _HANDLER(self._on_hot_key)  # kept: macOS calls it later
        try:
            self._lib = lib or _carbon()
            self._target = self._lib.GetApplicationEventTarget()
            kind = _EventType(CLASS_KEYBOARD, HOT_KEY_PRESSED)
            error = self._lib.InstallEventHandler(self._target, self._callback, 1, ctypes.byref(kind), None,
                                                  ctypes.byref(self._installed))
        except (OSError, AttributeError) as exc:
            log.warning("Esc can't be used for the ring: %s", exc)
            return
        self.ok = error == 0

    def _on_hot_key(self, _next, _event, _data) -> int:
        QTimer.singleShot(0, self.deliver)  # not inside macOS' own call: this may take the hot key away
        return 0

    def grab(self) -> None:
        if not self.ok or self.held:
            return
        error = self._lib.RegisterEventHotKey(KEY_ESC, 0, _HotKeyID(SIGNATURE, 1), self._target, 0,
                                              ctypes.byref(self._key))
        self.held = error == 0  # not held (another program has it): the ring doesn't offer Esc
        if error:
            log.info("Esc isn't free: %d", error)

    def release(self) -> None:
        if not self.held:
            return
        self.held = False
        self._lib.UnregisterEventHotKey(self._key)
        self._key = ctypes.c_void_p()

    def deliver(self) -> None:
        if self.held:
            self.pressed.emit()

    def stop(self) -> None:
        """The guide quits."""
        self.release()
        if self.ok:
            self.ok = False
            self._lib.RemoveEventHandler(self._installed)
