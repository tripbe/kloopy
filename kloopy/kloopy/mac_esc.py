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
PARAM_DIRECT, TYPE_HOT_KEY_ID = 0x2D2D2D2D, 0x686B6964  # '----', 'hkid': which hot key it was
# number keys choose the layer: the keys by position (kVK_ANSI_0..7: on a French keyboard the
# key with "1" on it, unshifted) and the keypad's (kVK_ANSI_Keypad0..7), plain only
TOP_ROW = (0x1D, 0x12, 0x13, 0x14, 0x15, 0x17, 0x16, 0x1A)
KEYPAD = (0x52, 0x53, 0x54, 0x55, 0x56, 0x57, 0x58, 0x59)
ESC_ID, DIGIT_ID, KEYPAD_ID = 1, 0x10, 0x20  # + n
MAX_DIGITS = 8


def key_of(hot_key_id: int):
    """"esc", a layer number, or None."""
    if hot_key_id == ESC_ID:
        return "esc"
    for base in (DIGIT_ID, KEYPAD_ID):
        if base <= hot_key_id < base + MAX_DIGITS:
            return hot_key_id - base
    return None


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
    lib.GetEventParameter.restype = ctypes.c_int32
    lib.GetEventParameter.argtypes = [ptr, ctypes.c_uint32, ctypes.c_uint32, ptr, ctypes.c_ulong, ptr, ptr]
    return lib


class MacEscKey(QObject):
    """The same as hud_esc.KWinEscKey: `ok`, `held`, grab(), release(), `pressed`, stop()."""

    pressed = pyqtSignal()
    digit = pyqtSignal(int)  # a plain number key 0 .. digits-1

    def __init__(self, lib=None) -> None:
        super().__init__()
        self.held = False
        self.digits = 0
        self.ok = False
        self._key = ctypes.c_void_p()
        self._digit_keys: dict = {}  # hot key id -> its ref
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

    def _on_hot_key(self, _next, event, _data) -> int:
        key = "esc"
        try:
            got = _HotKeyID()
            if event and self._lib.GetEventParameter(event, PARAM_DIRECT, TYPE_HOT_KEY_ID, None,
                                                     ctypes.sizeof(got), None, ctypes.byref(got)) == 0:
                known = key_of(got.id)
                key = "esc" if known is None else known  # not `or`: key 0 is a layer, too
        except (AttributeError, OSError, ctypes.ArgumentError):
            pass
        # not inside macOS' own call: this may take the hot key away
        QTimer.singleShot(0, self.deliver if key == "esc" else (lambda n=key: self.deliver_digit(n)))
        return 0

    def grab(self) -> None:
        if not self.ok or self.held:
            return
        error = self._lib.RegisterEventHotKey(KEY_ESC, 0, _HotKeyID(SIGNATURE, ESC_ID), self._target, 0,
                                              ctypes.byref(self._key))
        self.held = error == 0  # not held (another program has it): the ring doesn't offer Esc
        if error:
            log.info("Esc isn't free: %d", error)

    def release(self) -> None:
        self.release_esc()
        if self.digits and self.ok:
            self.take(False, 0)

    def take(self, esc: bool, digits: int = 0) -> None:
        """Hold Esc (or not) and the number keys 0 .. digits-1; nothing: all given back."""
        if esc and not self.held:
            self.grab()
        elif not esc and self.held:
            self.release_esc()
        digits = max(0, min(MAX_DIGITS, int(digits))) if self.ok else 0
        for n in range(digits, self.digits):
            for hid in (DIGIT_ID + n, KEYPAD_ID + n):
                ref = self._digit_keys.pop(hid, None)
                if ref is not None:
                    self._lib.UnregisterEventHotKey(ref)
        for n in range(self.digits, digits):
            for hid, code in ((DIGIT_ID + n, TOP_ROW[n]), (KEYPAD_ID + n, KEYPAD[n])):
                ref = ctypes.c_void_p()
                if self._lib.RegisterEventHotKey(code, 0, _HotKeyID(SIGNATURE, hid), self._target, 0,
                                                 ctypes.byref(ref)) == 0:
                    self._digit_keys[hid] = ref
        self.digits = digits

    def release_esc(self) -> None:
        if self.held:
            self.held = False
            self._lib.UnregisterEventHotKey(self._key)
            self._key = ctypes.c_void_p()

    def deliver(self) -> None:
        if self.held:
            self.pressed.emit()

    def deliver_digit(self, n: int) -> None:
        if 0 <= n < self.digits:
            self.digit.emit(n)

    def stop(self) -> None:
        """The guide quits."""
        self.release()
        if self.ok:
            self.ok = False
            self._lib.RemoveEventHandler(self._installed)
