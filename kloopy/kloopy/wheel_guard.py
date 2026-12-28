"""Scrolling a page must not change what is under the pointer.

Qt lets the wheel turn number fields, lists and sliders it only passes over; with "save at once"
such a change went straight to the trackball. For the whole application the wheel now goes to the
page behind them, also when the field has the focus: one clicks a field and then scrolls on.
Clicks, arrow keys and typing change them as before, and the open list of a combo box scrolls.
"""

from __future__ import annotations

from PyQt6.QtCore import QEvent, QObject
from PyQt6.QtWidgets import QAbstractSlider, QAbstractSpinBox, QApplication, QComboBox, QScrollBar


class WheelGuard(QObject):
    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Wheel and isinstance(obj, (QAbstractSpinBox, QComboBox, QAbstractSlider)) \
                and not isinstance(obj, QScrollBar):
            event.ignore()  # Qt then offers it to the parent: the page scrolls
            return True
        return False


def install(app: QApplication) -> None:
    if app.findChild(WheelGuard) is None:
        app.installEventFilter(WheelGuard(app))


def remove(app: QApplication) -> None:
    """Before the application object goes: Qt still asked the guard while it was being
    deleted, and Kloopy crashed at every quit, after its window had closed."""
    guard = app.findChild(WheelGuard)
    if guard is not None:
        app.removeEventFilter(guard)
