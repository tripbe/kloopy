"""Shared by several test files."""

import atexit
import itertools
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import safe_env  # noqa: E402,F401  before kloopy
from PyQt6.QtGui import QDropEvent, QFontMetrics  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

_app = None
_numbers = itertools.count(1)


def own_name(start: str) -> str:
    """A name for a guide or window that nothing else uses, also no other test of this run: on Windows a
    name can still be taken for a moment after its test. Short, for macOS's limit on socket paths."""
    return f"{start}{os.getpid()}-{next(_numbers)}"


def shipped(model_id: str) -> list:
    """The ready-made kinds of firmware whose file is there. A new kind has none until GitHub has built it."""
    from kloopy import firmware_builder as fb, firmware_variants as fv
    from kloopy.devices import MODELS_BY_ID

    return [v for v in fv.variants_for(model_id) if fb.prebuilt_uf2(MODELS_BY_ID[model_id], v.id) is not None]


def qt_app() -> QApplication:
    """The one QApplication, kept for the whole run. Held by a test case only, it would go away with
    each finished test while widgets are still there, and Qt may crash when the next one is made."""
    global _app
    if _app is None:
        atexit.register(_close_qt)
    _app = QApplication.instance() or _app or QApplication([])
    return _app


def _close_qt() -> None:
    """Windows first, then the application, while Python is still whole. Left to the interpreter's
    end, PyQt sometimes crashed there after all tests had passed (exit code 139)."""
    global _app
    from PyQt6 import sip

    app, _app = _app, None
    if app is None or sip.isdeleted(app):
        return
    icons = sys.modules.get("kloopy.ring_icons")
    if icons is not None:
        icons._end_all()  # as the app does: a thread that still draws an icon without Qt crashes
    for w in app.topLevelWidgets():
        if not sip.isdeleted(w):
            sip.delete(w)
    sip.delete(app)


def spin(ms: int) -> None:
    """Process events for ms: to see that something does NOT happen, or stays. For something that should
    happen, spin_until() it: how long that takes depends on the computer."""
    end, rounds = time.monotonic() + ms / 1000, 0
    while time.monotonic() < end or rounds < 5:  # on a busy computer one round can take all the time
        QApplication.processEvents()
        rounds += 1
        time.sleep(0.005)


def spin_until(cond, ms: int = 5000) -> bool:
    """Process events until cond() is true, or ms have passed (slow CI machines)."""
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end:
        QApplication.processEvents()
        if cond():
            return True
        time.sleep(0.005)
    return bool(cond())


def wide_font() -> float:
    """How much wider text is than with the usual fonts: Qt's offscreen platform on Windows has one
    about twice as wide."""
    qt_app()
    return max(1.0, QFontMetrics(QApplication.font()).horizontalAdvance("Pointer & Scrolling, LED ring") / 158)


class OwnDrop(QDropEvent):
    """A drop of something dragged inside Kloopy (Qt names the source only during a real drag)."""

    def source(self):
        return self.mimeData()


# Kloopy suggests this computer's keyboard layout for macros; the tests must not depend on it.
from kloopy import keyboard_layouts  # noqa: E402

real_detect_layout = keyboard_layouts.detect
keyboard_layouts.detect = lambda: None

# Nor may they take the real guide out of the login programs.
from kloopy import guide_start  # noqa: E402

real_remove_login_entry = guide_start.remove_login_entry
guide_start.remove_login_entry = lambda: None

# Nor must they read which programs are installed here.
from kloopy import platform_support  # noqa: E402

real_program_sources = platform_support.program_sources
platform_support.program_sources = lambda: platform_support.ProgramSources("linux", [])


class patch_window:
    """mock.patch for a name the main window's code uses, in every module that code is spread over
    (main_window.py and its mixins). Fails if none of them has the name."""

    MODULES = ("main_window", "shortcut_builder", "wheel_box", "kde_mouse_page", "layer_actions", "button_menu",
               "profile_window", "trackball_tools")

    def __init__(self, name, new=None, **kwargs):
        import importlib
        from unittest import mock

        self.new = mock.MagicMock(**kwargs) if new is None else new
        modules = [importlib.import_module("kloopy." + m) for m in self.MODULES]
        self._patches = [mock.patch.object(m, name, self.new) for m in modules if hasattr(m, name)]
        if not self._patches:
            raise AttributeError(f"no module of the main window has {name}")

    def start(self):
        for p in self._patches:
            p.start()
        return self.new

    def stop(self):
        for p in reversed(self._patches):
            p.stop()

    def __enter__(self):
        return self.start()

    def __exit__(self, *_exc):
        self.stop()


def linux_key_names(case) -> None:
    """For the rest of this test, shortcuts have their names as on Linux, also on a Mac or on Windows."""
    from unittest import mock

    from kloopy import keycodes

    p = mock.patch.multiple(keycodes, _IS_WINDOWS=False, _IS_MACOS=False)
    p.start()
    case.addCleanup(p.stop)
