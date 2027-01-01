"""Keyboard use for the drawn widgets (the trackball picture, the gesture wheel, the on-screen keyboard).

Tab puts the focus on the widget; the arrow keys move a focus ring over its parts, Enter or Space chooses the
part as a click does, the menu key or Shift+F10 opens its menu. The ring is only drawn while the widget has the
keyboard focus, and a click doesn't give it, so nothing changes for the mouse. A screen reader gets the
widget's name and, as its description, the part the ring is on."""

from __future__ import annotations

from typing import Dict, Hashable, Optional

from PyQt6.QtCore import QElapsedTimer, QRectF, Qt
from PyQt6.QtGui import QPainter, QPainterPath, QPainterPathStroker, QPen

__all__ = ["PartFocus", "say", "toward", "way_name"]

_STEPS = {Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0), Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1)}
_CHOOSE = (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space)
RING_GAP = 3.0  # between a part and its ring, so the ring shows on a selected part too
MENU_AGAIN_MS = 300  # a desktop that sends its own menu event for the same key press


def say(widget, text: str) -> None:
    """Tell a screen reader what the focus is on now. PyQt6 has no QAccessible, so this is the widget's
    description: Qt reports its change by itself."""
    if text != widget.accessibleDescription():
        widget.setAccessibleDescription(text)


def way_name(full: str) -> str:
    """A gesture's direction as it is spoken: "down" for "South (Down)", "South-East" as it is."""
    return full.split("(")[1].rstrip(")").lower() if "(" in full else full


def toward(rects: Dict[Hashable, QRectF], current: Hashable, key: int) -> Optional[Hashable]:
    """The nearest part in the direction of an arrow key, or None."""
    if key not in _STEPS or current not in rects:
        return None
    dx, dy = _STEPS[key]
    here = rects[current].center()
    best, best_score = None, 0.0
    for name, rect in rects.items():
        if name == current:
            continue
        there = rect.center()
        x, y = there.x() - here.x(), there.y() - here.y()
        along, across = x * dx + y * dy, abs(x * dy) + abs(y * dx)
        if along <= 1.0:
            continue
        score = along + 2.0 * across
        if best is None or score < best_score:
            best, best_score = name, score
    return best


class PartFocus:
    """Mix into a QWidget (before it). The widget says what its parts are; this does the keys and the ring."""

    _part: Optional[Hashable] = None
    _menu_closed: Optional[QElapsedTimer] = None

    def init_part_focus(self, name: str) -> None:
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAccessibleName(name)

    # ---- what the widget provides ------------------------------------------
    def parts(self) -> Dict[Hashable, QRectF]:
        """Every part that can have the ring, with where it is."""
        raise NotImplementedError

    def first_part(self) -> Optional[Hashable]:
        """Where the ring starts: the selected part, if there is one."""
        return None

    def part_text(self, part: Hashable) -> str:
        return ""

    def choose_part(self, part: Hashable) -> None:
        raise NotImplementedError

    def part_menu(self, part: Hashable) -> bool:
        """Open the part's menu; False when it has none."""
        return False

    def part_outline(self, part: Hashable) -> QPainterPath:
        path = QPainterPath()
        path.addRoundedRect(self.parts()[part], 4.0, 4.0)
        return path

    def step_part(self, part: Hashable, key: int) -> Optional[Hashable]:
        return toward(self.parts(), part, key)

    # ---- the ring ----------------------------------------------------------
    def focus_part(self) -> Optional[Hashable]:
        """The part the ring is on, None without the keyboard focus."""
        return self._settled() if self.hasFocus() else None

    def _settled(self) -> Optional[Hashable]:
        parts = self.parts()
        if self._part not in parts:
            first = self.first_part()
            self._part = first if first in parts else next(iter(sorted(parts, key=str)), None) if parts else None
        return self._part

    def _ring_to(self, part: Optional[Hashable]) -> None:
        self._part = part
        if part is not None:
            say(self, self.part_text(part))
        self.update()

    def paint_focus_ring(self, painter: QPainter) -> None:
        part = self.focus_part()
        if part is None:
            return
        outline = self.part_outline(part)
        wider = QPainterPathStroker()
        wider.setWidth(2 * RING_GAP)
        ring = wider.createStroke(outline).united(outline).simplified()
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(self.palette().highlight().color(), 2.0))
        painter.drawPath(ring)
        painter.restore()

    # ---- events ------------------------------------------------------------
    def focusInEvent(self, event) -> None:  # noqa: N802
        super().focusInEvent(event)
        self._part = None  # start at the selected part again
        self._ring_to(self._settled())

    def focusOutEvent(self, event) -> None:  # noqa: N802
        super().focusOutEvent(event)
        self.update()

    def open_part_menu(self) -> bool:
        """The menu of the part with the ring; once for one key press."""
        part = self._settled()
        closed = self._menu_closed
        if part is None or (closed is not None and closed.isValid() and closed.elapsed() < MENU_AGAIN_MS):
            return False
        shown = self.part_menu(part)
        if shown:
            self._menu_closed = QElapsedTimer()
            self._menu_closed.start()
        return shown

    def keyPressEvent(self, event) -> None:  # noqa: N802
        key, part = event.key(), self._settled()
        shift_f10 = key == Qt.Key.Key_F10 and event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        if part is None or event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier):
            super().keyPressEvent(event)
        elif key in _STEPS:
            nearest = self.step_part(part, key)
            if nearest is not None:
                self._ring_to(nearest)
        elif key in (Qt.Key.Key_Home, Qt.Key.Key_End):
            order = sorted(self.parts(), key=lambda p: (not isinstance(p, int) or p < 0, str(p) if not isinstance(p, int) else p))
            self._ring_to(order[0] if key == Qt.Key.Key_Home else order[-1])
        elif key in _CHOOSE:
            self.choose_part(part)
            say(self, self.part_text(part))
        elif shift_f10:  # the menu key itself comes as a context menu event
            self.open_part_menu()
        else:
            super().keyPressEvent(event)
