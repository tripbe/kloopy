"""Kloopy tells the running gesture guide when it has stored something on a trackball, so that the guide reads the
gestures again at the next one, instead of at each of them (hud.tell_guide_trackball_written)."""

from __future__ import annotations

from typing import Callable, Optional

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from . import hid_device

AFTER_MS = 400  # after the last command: saving is dozens of them


class GuideNews(QObject):
    """Lives as long as the app; one message after each run of writes, from whatever window or thread."""

    _wrote = pyqtSignal()

    def __init__(self, parent: Optional[QObject] = None, tell: Optional[Callable[[], object]] = None) -> None:
        super().__init__(parent)
        self._tell = tell
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(AFTER_MS)
        self._timer.timeout.connect(self._now)
        self._wrote.connect(self._timer.start)
        hid_device.on_write = self._wrote.emit

    def _now(self) -> None:
        if self._tell is None:
            from .hud import tell_guide_trackball_written as tell  # late: only once something was written
        else:
            tell = self._tell
        tell()

    def close(self) -> None:
        """Kloopy quits: what was just written is still told."""
        hid_device.on_write = None
        if self._timer.isActive():
            self._timer.stop()
            self._now()
