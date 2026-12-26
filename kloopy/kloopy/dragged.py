"""An action being dragged onto a button or gesture."""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import Qt

KEYCODE_MIME = "application/x-kloopy-keycode"  # the keycode, as a decimal number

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
