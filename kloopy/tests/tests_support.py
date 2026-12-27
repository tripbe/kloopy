"""Shared by several test files."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtGui import QDropEvent, QFontMetrics  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

_app = None


def qt_app() -> QApplication:
    """The one QApplication, kept for the whole run. Held by a test case only, it would go away with
    each finished test while widgets are still there, and Qt may crash when the next one is made."""
    global _app
    _app = QApplication.instance() or _app or QApplication([])
    return _app


def wide_font() -> float:
    """How much wider text is than with the usual fonts: Qt's offscreen platform on Windows has one
    about twice as wide."""
    qt_app()
    return max(1.0, QFontMetrics(QApplication.font()).horizontalAdvance("Pointer & Scrolling, LED ring") / 158)


class OwnDrop(QDropEvent):
    """A drop of something dragged inside Kloopy (Qt names the source only during a real drag)."""

    def source(self):
        return self.mimeData()
