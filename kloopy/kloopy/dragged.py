"""What is dragged onto a button or gesture: an action, or another button or gesture to swap with."""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import QMimeData, QPoint, Qt
from PyQt6.QtGui import QColor, QDrag, QFontMetrics, QPainter, QPixmap
from PyQt6.QtWidgets import QAbstractItemView, QApplication, QListWidget, QWidget

KEYCODE_MIME = "application/x-kloopy-keycode"  # the keycode, as a decimal number
CELL_MIME = "application/x-kloopy-cell"  # which button or direction it was dragged from

_dragging = False


def run_drag(drag) -> None:
    """Drag until the button is released; other things in the window go on meanwhile."""
    global _dragging
    _dragging = True
    try:
        drag.exec(Qt.DropAction.CopyAction)
    finally:
        _dragging = False


def dragging() -> bool:
    return _dragging


def dropped_code(event) -> Optional[int]:
    """The action a drag brings, or None. Only drags that started in Kloopy count: another
    program could offer the same type, with any number in it."""
    md = event.mimeData()
    if md is None or event.source() is None or not md.hasFormat(KEYCODE_MIME):
        return None
    raw = bytes(md.data(KEYCODE_MIME))
    if len(raw) > 5 or not raw.isdigit() or int(raw) > 0xFFFF:
        return None
    return int(raw)


def dropped_cell(event, here: QWidget) -> Optional[int]:
    """The button or direction of `here` that is being dragged, or None: it is something else, or comes from
    another picture."""
    md = event.mimeData()
    if md is None or event.source() is not here or not md.hasFormat(CELL_MIME):
        return None
    raw = bytes(md.data(CELL_MIME))
    return int(raw) if raw.isdigit() and len(raw) < 4 else None


def far_enough(start, now) -> bool:
    """Further than for other things: with a trackball, the pointer often moves a little during a click."""
    return (now - start).manhattanLength() >= 2 * QApplication.startDragDistance()


def drag_label(source: QWidget, text: str, code: Optional[int], cell: Optional[int] = None) -> None:
    """Drag an action, shown as its text beside the pointer. cell: the button or direction it is on; dropped on
    another one of the same picture, the two swap."""
    md = QMimeData()
    if code is not None:
        md.setData(KEYCODE_MIME, str(code).encode("ascii"))
    if cell is not None:
        md.setData(CELL_MIME, str(cell).encode("ascii"))
    fm = QFontMetrics(source.font())
    text = fm.elidedText(" ".join(text.split()), Qt.TextElideMode.ElideRight, 260)
    ratio = source.devicePixelRatioF()
    w, h = fm.horizontalAdvance(text) + 18, fm.height() + 10
    pix = QPixmap(round(w * ratio), round(h * ratio))
    pix.setDevicePixelRatio(ratio)
    pix.fill(QColor(0, 0, 0, 0))
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setFont(source.font())
    p.setBrush(source.palette().highlight())
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(0, 0, w, h, 6, 6)
    p.setPen(source.palette().highlightedText().color())
    p.drawText(0, 0, w, h, Qt.AlignmentFlag.AlignCenter, text)
    p.end()
    drag = QDrag(source)
    drag.setMimeData(md)
    drag.setPixmap(pix)
    drag.setHotSpot(QPoint(-12, -6))  # beside the pointer: one sees where it goes
    run_drag(drag)


class ActionList(QListWidget):
    """A list whose rows can be dragged onto a button or gesture. first_code: the action of row 0; the others follow."""

    def __init__(self, first_code: int, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.first_code = first_code
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)

    def startDrag(self, _actions) -> None:  # noqa: N802
        if self.currentRow() >= 0:
            drag_label(self, self.currentItem().text(), self.first_code + self.currentRow())
