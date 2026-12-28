"""A file from the desktop dropped onto the main window.

Not to be confused with dragged.py: actions dragged inside Kloopy. A drop only opens what the
Import… and firmware buttons open; nothing is written before the usual question.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional, Tuple

from PyQt6.QtCore import QEvent, QObject, Qt, QTimer
from PyQt6.QtWidgets import QApplication, QLabel

from .github_files import MAX_FILE_BYTES
from .plain_text import QMessageBox

CAN_OPEN = ("Kloopy can open one file at a time: a profile, layer file, VIA layout or macro presets (.json), "
            "or firmware (.uf2).")
MAX_UF2_BYTES = 33 * 1024 * 1024  # a UF2 for all of the RP2040's 16 MB is twice that


def dropped_file(mime) -> Tuple[Optional[Path], str]:
    """The file a drag brings, or None and why not. Looks at the file's name and size only."""
    urls = mime.urls() if mime is not None else []
    if len(urls) != 1:
        return None, CAN_OPEN
    if not urls[0].isLocalFile():
        return None, "Kloopy only opens files on this computer. Save it first, then drop it here."
    path = Path(urls[0].toLocalFile())
    limit = {".json": MAX_FILE_BYTES, ".uf2": MAX_UF2_BYTES}.get(path.suffix.lower())
    try:
        if limit is None or not path.is_file():
            return None, CAN_OPEN
        if path.stat().st_size > limit:
            return None, f"{path.name} is too large (more than {limit // 1024} KB)."
    except OSError as exc:
        return None, f"{path.name} can't be read: {exc}"
    return path, ""


class FileDrop(QObject):
    """Watches the native window: Qt offers a drag only to the widget under the pointer, and text
    fields or the trackball picture would take or refuse a file that is meant for the window."""

    def __init__(self, window) -> None:
        super().__init__(window)
        self._win = window
        self.hint = QLabel(window)
        self.hint.setObjectName("fileDropHint")
        self.hint.setTextFormat(Qt.TextFormat.PlainText)
        self.hint.setWordWrap(True)
        self.hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hint.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hint.setStyleSheet(
            "#fileDropHint { background: palette(window); color: palette(window-text); font-size: 18pt; "
            "border: 3px dashed palette(highlight); border-radius: 12px; padding: 24px; }")
        self.hint.hide()
        window.setAcceptDrops(True)

    def watch(self) -> None:
        """Called whenever the window is shown: its native window may be a new one.

        Don't keep the handle: Qt deletes it without telling PyQt, which could then return the
        dead one for a new window at nearly the same address, and crash. Installing the filter
        again on the same window is harmless."""
        handle = self._win.windowHandle()
        if handle is not None:
            handle.installEventFilter(self)

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        kind = event.type()
        if kind == QEvent.Type.DragLeave:
            self.hint.hide()
            return False
        if kind not in (QEvent.Type.DragEnter, QEvent.Type.DragMove, QEvent.Type.Drop):
            return False
        mime = event.mimeData()
        if mime is None or not mime.hasUrls():
            return False  # an action or text: Qt's usual way
        copy = bool(event.possibleActions() & Qt.DropAction.CopyAction)
        if not copy or QApplication.activeModalWidget() is not None:
            event.ignore()  # never accept a move: the file manager would delete the file
            self.hint.hide()
            return True
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()
        if kind == QEvent.Type.Drop:
            self.hint.hide()
            path, problem = dropped_file(mime)
            # later: a question asked right here would leave the file manager waiting
            QTimer.singleShot(0, lambda: self._open(path, problem))
        elif kind == QEvent.Type.DragEnter or self.hint.isHidden():
            self._show_hint(mime)
        return True

    def _show_hint(self, mime) -> None:
        path, problem = dropped_file(mime)
        self.hint.setText(problem or ("Drop to add this firmware to Kloopy's list. Nothing is flashed."
                                      if path.suffix.lower() == ".uf2" else "Drop to preview"))
        self.hint.setGeometry(self._win.rect().adjusted(40, 40, -40, -40))
        self.hint.raise_()
        self.hint.show()

    def _open(self, path: Optional[Path], problem: str) -> None:
        self._win.raise_()
        self._win.activateWindow()
        if path is None:
            QMessageBox.information(self._win, "Can't Open This", problem)
        else:
            self._win.open_dropped_file(path)
