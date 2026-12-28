"""macOS: how far a wheel really turned.

Qt makes one notch (120) of every scroll event of a mouse there, however much is in it (qnsview_mouse.mm: "use either
-120 or 120 as delta"). For the games the ball's speed matters, so this reads the system's own event: the raw amount,
which newer versions of macOS have, or else the one with the system's acceleration."""

from __future__ import annotations

import ctypes
from typing import Optional, Tuple

from PyQt6.QtCore import QAbstractNativeEventFilter, QCoreApplication

from . import platform_support

SCROLL = 22  # NSEventTypeScrollWheel
CONTINUOUS = 88  # kCGScrollWheelEvent…: a trackpad, not a wheel
RAW = (177, 178)  # RawDeltaAxis2 (sideways), RawDeltaAxis1
LINES = (94, 93)  # FixedPtDeltaAxis2, FixedPtDeltaAxis1


class _System:
    def __init__(self) -> None:
        objc = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
        objc.sel_registerName.restype = ctypes.c_void_p
        objc.sel_registerName.argtypes = [ctypes.c_char_p]
        send = ctypes.cast(objc.objc_msgSend, ctypes.c_void_p).value
        self._type = ctypes.CFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p)(send)
        self._cg = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(send)
        self._sel_type, self._sel_cg = objc.sel_registerName(b"type"), objc.sel_registerName(b"CGEvent")
        cg = ctypes.CDLL("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
        self._value = cg.CGEventGetDoubleValueField
        self._value.restype, self._value.argtypes = ctypes.c_double, [ctypes.c_void_p, ctypes.c_uint32]

    def amounts(self, ns_event: int) -> Optional[Tuple[Tuple[float, float], Tuple[float, float]]]:
        """(raw, accelerated), each sideways and up or down; None: it isn't a wheel's event."""
        if self._type(ns_event, self._sel_type) != SCROLL:
            return None
        event = self._cg(ns_event, self._sel_cg)
        if not event or self._value(event, CONTINUOUS):
            return None
        raw, lines = (tuple(self._value(event, f) for f in fields) for fields in (RAW, LINES))
        return raw, lines


class MacScroll(QAbstractNativeEventFilter):
    """Adds up what wheels did since the last take()."""

    def __init__(self, system=None) -> None:
        super().__init__()
        self._system = system or _System()
        self._raw, self._lines = [0.0, 0.0], [0.0, 0.0]
        self.has_raw = False
        self.events = 0

    def nativeEventFilter(self, kind, message):  # noqa: N802
        if bytes(kind) == b"mac_generic_NSEvent" and message is not None:
            got = self._system.amounts(int(message))
            if got is not None:
                self.events += 1
                for total, new in zip((self._raw, self._lines), got):
                    total[0] += new[0]
                    total[1] += new[1]
                self.has_raw = self.has_raw or any(got[0])
        return False, 0

    def take(self) -> Tuple[float, float]:
        x, y = self._raw if self.has_raw else self._lines
        self._raw, self._lines = [0.0, 0.0], [0.0, 0.0]
        return x, y


def watch() -> Optional[MacScroll]:
    """Only on macOS; None also where the system's functions aren't as expected."""
    if not platform_support.IS_MACOS or QCoreApplication.instance() is None:
        return None
    try:
        scroll = MacScroll()
    except (OSError, AttributeError):
        return None
    QCoreApplication.instance().installNativeEventFilter(scroll)
    return scroll


def stop(scroll: Optional[MacScroll]) -> None:
    if scroll is not None and QCoreApplication.instance() is not None:
        QCoreApplication.instance().removeNativeEventFilter(scroll)
