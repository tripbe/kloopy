"""An action being dragged onto a button or gesture."""

from __future__ import annotations

from typing import Optional

KEYCODE_MIME = "application/x-kloopy-keycode"  # the keycode, as a decimal number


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
