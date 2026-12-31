"""macOS: which app is in front, for "Layers for programs" (hud_apps.py).

NSWorkspace tells every program this, without a permission. Kloopy looks a few times a second: one look takes
a few microseconds, and a notification would need an Objective-C class made by hand. Only the app's id and file
name are read ("com.apple.Safari", "Safari"), never a window's title.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import logging
from pathlib import PurePosixPath
from typing import Callable, Optional, Tuple

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

log = logging.getLogger("kloopy.hud")

LOOK_MS = 200
SLOW_MS = 5000  # after a look that failed: the next ones less often, until one works again


def _reader() -> Callable[[], Optional[Tuple[str, ...]]]:
    """A function that returns the ids of the app in front, its bundle id and its file's name (in English in every
    language, and what rules from before 0.8.9 have). ("",) if it has none, None if no app is in front."""
    if not ctypes.util.find_library("AppKit"):
        raise OSError("AppKit isn't there")
    ctypes.CDLL(ctypes.util.find_library("AppKit"))  # brings NSWorkspace
    objc = ctypes.CDLL(ctypes.util.find_library("objc"))
    ptr = ctypes.c_void_p
    for f in (objc.objc_getClass, objc.sel_registerName):
        f.restype, f.argtypes = ptr, [ctypes.c_char_p]
    send = ctypes.cast(objc.objc_msgSend, ptr).value
    get = ctypes.CFUNCTYPE(ptr, ptr, ptr)(send)
    text = ctypes.CFUNCTYPE(ctypes.c_char_p, ptr, ptr)(send)
    front, bundle, utf8, url, path = (objc.sel_registerName(n) for n in (
        b"frontmostApplication", b"bundleIdentifier", b"UTF8String", b"bundleURL", b"path"))
    # the objects these give back are autoreleased: drained after each look, also where no Cocoa
    # event loop drains them (offscreen: the tests, --selftest)
    objc.objc_autoreleasePoolPush.restype, objc.objc_autoreleasePoolPush.argtypes = ptr, []
    objc.objc_autoreleasePoolPop.restype, objc.objc_autoreleasePoolPop.argtypes = None, [ptr]
    workspace = get(objc.objc_getClass(b"NSWorkspace"), objc.sel_registerName(b"sharedWorkspace"))
    if not workspace:
        raise OSError("no NSWorkspace")

    def string(value) -> str:
        return (text(value, utf8) or b"").decode("utf-8", "replace") if value else ""

    def read() -> Optional[Tuple[str, ...]]:
        pool = objc.objc_autoreleasePoolPush()
        try:
            app = get(workspace, front)
            if not app:
                return None
            where = get(app, url)
            file = PurePosixPath(string(get(where, path)) if where else "")
            return tuple(i for i in (string(get(app, bundle)), file.stem if file.suffix == ".app" else "") if i) or ("",)
        finally:
            objc.objc_autoreleasePoolPop(pool)

    return read


class MacActiveApp(QObject):
    """The same as hud_apps.KWinActiveApp: `ok`, `ids`, `changed` when another app comes to the front, stop()."""

    changed = pyqtSignal(tuple)

    def __init__(self, read: Optional[Callable[[], Optional[Tuple[str, ...]]]] = None) -> None:
        super().__init__()
        self.ids: Tuple[str, ...] = ()
        self._timer = QTimer(self)
        self._timer.setInterval(LOOK_MS)
        self._timer.timeout.connect(self.look)
        try:
            self._read = read or _reader()
            self.ok = True
        except (OSError, AttributeError, TypeError) as exc:
            log.warning("The app in front can't be read: %s", exc)
            self.ok = False
            return
        self._timer.start()  # the first look comes after `changed` is connected

    def look(self) -> None:
        try:
            ids = self._read()
        except Exception as exc:  # said once; tried less often until it works again
            if self._timer.interval() != SLOW_MS:
                log.warning("The app in front can't be read: %s", exc)
                self._timer.setInterval(SLOW_MS)
            return
        if self._timer.interval() != LOOK_MS:
            self._timer.setInterval(LOOK_MS)
        if ids is not None and ids != self.ids:  # ("",) is a program without a rule
            self.ids = ids
            self.changed.emit(self.ids)

    def stop(self) -> None:
        self._timer.stop()
