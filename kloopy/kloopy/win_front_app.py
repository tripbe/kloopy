"""Windows: which program is in front, for "Layers for programs" (hud_apps.py).

Windows calls back each time another window comes to the front (SetWinEventHook, no polling and no code in other
programs). Only the name of the program's file is used, never a window's title, and nothing is logged.

- The taskbar, the Start menu and Alt+Tab come to the front for a moment too. They are no programs: the one before
  stays the program in front.
- A program that doesn't tell its file is sent without an id, as on macOS: it counts as one of "all other
  programs". Keeping the layer of the program before would be wrong for it.
- Store apps are shown by a frame of Windows' own. The app is found by its window inside the frame.
"""

from __future__ import annotations

import ctypes
import logging
import os
from typing import Callable, Optional, Tuple

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from .hud_apps import exe_id

log = logging.getLogger("kloopy.hud")

UNKNOWN = ""  # no rule can name it
FRAME = "applicationframehost"
APP_WINDOW = "Windows.UI.Core.CoreWindow"
FRAME_TRIES, FRAME_WAIT_MS = 5, 200  # a Store app's window can come a moment after its frame

# not programs: ids of files, and windows of Explorer other than its folders and the desktop
SHELL_IDS = frozenset(("startmenuexperiencehost", "searchhost", "searchapp", "searchui", "shellexperiencehost",
                       "shellhost", "lockapp", "textinputhost"))
SHELL_WINDOWS = frozenset(("Shell_TrayWnd", "Shell_SecondaryTrayWnd", "XamlExplorerHostIslandWindow", "XamlExplorerHostIslandWindow_WASDK", "ForegroundStaging",
                           "MultitaskingViewFrame", "TaskSwitcherWnd", "TaskSwitcherOverlayWnd", "NotifyIconOverflowWindow",
                           "TopLevelWindowForOverflowXamlIsland", "Windows.UI.Input.InputSite.WindowClass"))

EVENT_SYSTEM_FOREGROUND = 0x0003
WINEVENT_OUTOFCONTEXT, WINEVENT_SKIPOWNPROCESS = 0x0000, 0x0002
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000  # also works for programs that run as administrator


class WindowsApi:
    """The few calls that are needed. Handles are pointers, so every type is given."""

    def __init__(self) -> None:
        from ctypes import wintypes as w

        user, kernel = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
        self._w = w
        self._proc = ctypes.WINFUNCTYPE(None, w.HANDLE, w.DWORD, w.HWND, w.LONG, w.LONG, w.DWORD, w.DWORD)
        self._child_proc = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)

        def call(dll, name, result, *args):
            f = getattr(dll, name)
            f.restype, f.argtypes = result, args
            return f

        self._hook = call(user, "SetWinEventHook", w.HANDLE, w.DWORD, w.DWORD, w.HMODULE, self._proc, w.DWORD, w.DWORD, w.DWORD)
        self._unhook = call(user, "UnhookWinEvent", w.BOOL, w.HANDLE)
        self.foreground = call(user, "GetForegroundWindow", w.HWND)
        self._class = call(user, "GetClassNameW", ctypes.c_int, w.HWND, w.LPWSTR, ctypes.c_int)
        self._pid = call(user, "GetWindowThreadProcessId", w.DWORD, w.HWND, ctypes.POINTER(w.DWORD))
        self._children = call(user, "EnumChildWindows", w.BOOL, w.HWND, self._child_proc, w.LPARAM)
        self._open = call(kernel, "OpenProcess", w.HANDLE, w.DWORD, w.BOOL, w.DWORD)
        self._close = call(kernel, "CloseHandle", w.BOOL, w.HANDLE)
        self._file = call(kernel, "QueryFullProcessImageNameW", w.BOOL, w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD))
        self._callback = None

    def hook(self, told: Callable[[], None]) -> Optional[int]:
        self._callback = self._proc(lambda *_: told())  # kept: Windows only has its address
        return self._hook(EVENT_SYSTEM_FOREGROUND, EVENT_SYSTEM_FOREGROUND, None, self._callback, 0, 0,
                          WINEVENT_OUTOFCONTEXT | WINEVENT_SKIPOWNPROCESS)

    def unhook(self, handle: int) -> None:
        self._unhook(handle)
        self._callback = None

    def window_class(self, window: int) -> str:
        text = ctypes.create_unicode_buffer(256)
        self._class(window, text, 256)
        return text.value

    def pid(self, window: int) -> int:
        pid = self._w.DWORD()
        self._pid(window, ctypes.byref(pid))
        return pid.value

    def app_in_frame(self, window: int) -> int:
        """The process of the Store app inside this frame, 0 if it isn't there (yet)."""
        own, found = self.pid(window), []

        def look(child, _):
            if self.window_class(child) == APP_WINDOW and self.pid(child) != own:
                found.append(self.pid(child))
            return not found

        self._children(window, self._child_proc(look), 0)
        return found[0] if found else 0

    def file(self, pid: int) -> str:
        """The program's file, "" if Windows doesn't say."""
        handle = self._open(PROCESS_QUERY_LIMITED_INFORMATION, False, pid) if pid else None
        if not handle:
            return ""
        try:
            size = self._w.DWORD(32768)
            text = ctypes.create_unicode_buffer(size.value)
            return text.value if self._file(handle, 0, text, ctypes.byref(size)) else ""
        finally:
            self._close(handle)


class WinActiveApp(QObject):
    """The same interface as hud_apps.KWinActiveApp. Needs the thread's event loop, and stop() on the same thread."""

    changed = pyqtSignal(tuple)  # the app's id, ("vlc",)

    def __init__(self, api: Optional[WindowsApi] = None) -> None:
        super().__init__()
        self.ids: Tuple[str, ...] = ()
        self._api = api or WindowsApi()
        self._tries = 0
        self._failed = False  # the last look failed (said once)
        self._soon = QTimer(self)  # Windows' callback only starts it
        self._soon.setSingleShot(True)
        self._soon.timeout.connect(self._look)
        self._hook = self._api.hook(self._told)
        self.ok = bool(self._hook)
        if self.ok:
            self._told()  # the program that is in front already
        else:
            log.warning("Windows doesn't tell which program is in front")

    def _told(self) -> None:
        self._tries = 0
        self._soon.start(0)

    def _look(self) -> None:
        try:
            self._look_now()
        except Exception as exc:  # said once, until a look works again; the next window is told anyway
            if not self._failed:
                self._failed = True
                log.warning("The program in front can't be read: %s", exc)
            return
        self._failed = False

    def _look_now(self) -> None:
        window = self._api.foreground()
        if not window:
            return  # between two windows: the next one is told, too
        pid = self._api.pid(window)
        if pid == os.getpid() or self._api.window_class(window) in SHELL_WINDOWS:
            return
        app = exe_id(self._api.file(pid)) or UNKNOWN
        if app == FRAME:
            pid = self._api.app_in_frame(window)
            if not pid and self._tries < FRAME_TRIES:
                self._tries += 1
                self._soon.start(FRAME_WAIT_MS)
                return
            app = exe_id(self._api.file(pid)) or UNKNOWN
        if app not in SHELL_IDS and (app,) != self.ids:
            self.ids = (app,)
            self.changed.emit(self.ids)

    def stop(self) -> None:
        self._soon.stop()
        if self._hook:
            self._api.unhook(self._hook)
            self._hook = None
