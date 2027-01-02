"""The wheel of eight directions on the Gestures page: shows, picks and swaps gestures."""

from __future__ import annotations

import math
from typing import Dict, Iterable, List, Optional, Tuple

from PyQt6.QtCore import pyqtSignal, QEvent, QPoint, QPointF, QRectF, Qt
from PyQt6.QtGui import QBrush, QColor, QFont, QFontMetricsF, QImage, QMouseEvent, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QToolTip, QWidget

from .canvas import _blend, faded, INHERITED
from .custom_channel import DEFAULT_KDE_GESTURES, GESTURE_DIRECTIONS
from .dragged import drag_label, dropped_cell, dropped_code, far_enough
from .keycodes import action_label, describe_keycode, gesture_tap_problem
from .icon_chooser import icon_from_image
from .part_focus import PartFocus, way_name

ICON_MIN, ICON_MAX, ICON_GAP = 22.0, 34.0, 3.0  # the icons outside the ring: their size and the gap to it


class GestureCompassWidget(PartFocus, QWidget):
    """Interactive 8-sector compass diagram for editing mouse gestures."""

    directionSelected = pyqtSignal(int)
    actionDropped = pyqtSignal(int, int)  # direction, keycode
    swapped = pyqtSignal(int, int)  # a direction dragged onto another one
    refused = pyqtSignal(str)  # why the action being dragged can't be a gesture
    menuRequested = pyqtSignal(int, QPoint)  # direction, where on the screen
    iconRequested = pyqtSignal(int)  # a direction's icon was clicked (or I pressed on it)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(270, 270)
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.init_part_focus("Gestures")
        self._drop_on: Optional[int] = None
        self._press: Optional[Tuple[int, QPointF]] = None
        self._marked = True
        self._plain = False  # basic mode: no compass letters, the place says the direction
        self._keycodes: List[int] = list(DEFAULT_KDE_GESTURES)
        self._names: Dict[int, str] = {}
        self._four_way: bool = False
        self._selected: int = 0  # 0=East .. 7=NE
        self._hovered: Optional[int] = None
        self._sector_paths: Dict[int, QPainterPath] = {}
        self._changed: frozenset = frozenset()
        self._check: frozenset = frozenset()
        self._inherited: frozenset = frozenset()
        # the icons outside the ring (gesture_icons.py); None: this wheel shows none and keeps its full size
        self._icons: Optional[Dict[int, Tuple[Optional[QImage], bool]]] = None
        self._icon_spots: Dict[int, QRectF] = {}
        self._icon_hover: Optional[int] = None

    def set_icons(self, icons: Optional[Dict[int, Tuple[Optional[QImage], bool]]]) -> None:
        """Per direction that can have an icon: (its picture or None for none yet, whether it is a one-colour
        icon to draw in the text colour)."""
        self._icons = icons
        self.update()

    def _icon_at(self, pos: QPointF) -> Optional[int]:
        for idx, spot in self._icon_spots.items():
            c = spot.center()
            if (pos.x() - c.x()) ** 2 + (pos.y() - c.y()) ** 2 <= (spot.width() / 2 + 2) ** 2:
                return idx
        return None

    def _paint_icons(self, p: QPainter, cx: float, cy: float, r_outer: float, side: float, is_dark: bool) -> None:
        pal = self.palette()
        self._icon_spots = {}
        for idx, (image, one_colour) in (self._icons or {}).items():
            if idx not in self._sector_paths:
                continue
            rad = math.radians((-idx * 45) % 360)
            far = r_outer + ICON_GAP + side / 2
            spot = QRectF(cx + far * math.cos(rad) - side / 2, cy - far * math.sin(rad) - side / 2, side, side)
            self._icon_spots[idx] = spot
            hot = idx == self._icon_hover
            near = hot or idx == self._hovered or (idx == self._selected and self._marked) or idx == self.focus_part()
            if image is None and not near:
                continue  # an action without an icon: the place to add one shows only where the user is
            edge = pal.highlight().color() if hot else QColor("#64748b") if is_dark else QColor("#94a3b8")
            p.setBrush(QBrush(pal.base().color()))
            p.setPen(QPen(edge, 1.6 if hot else 1.0, Qt.PenStyle.SolidLine if image is not None else Qt.PenStyle.DashLine))
            p.drawEllipse(spot)
            inside = spot.adjusted(side * 0.2, side * 0.2, -side * 0.2, -side * 0.2)
            if image is None:
                plus = QColor(pal.text().color())
                plus.setAlpha(255 if hot else 150)
                p.setPen(QPen(plus, 1.6))
                c, arm = spot.center(), side * 0.2
                p.drawLine(QPointF(c.x() - arm, c.y()), QPointF(c.x() + arm, c.y()))
                p.drawLine(QPointF(c.x(), c.y() - arm), QPointF(c.x(), c.y() + arm))
                continue
            px = max(1, round(inside.width() * self.devicePixelRatioF()))
            icon = icon_from_image(image, pal.text().color() if one_colour else None, px).pixmap(px, px)
            p.setOpacity(0.5 if idx in self._inherited else 1.0)
            p.drawPixmap(inside.toRect(), icon)
            p.setOpacity(1.0)

    def event(self, ev) -> bool:  # noqa: D401
        if ev.type() == QEvent.Type.ToolTip:
            idx = self._icon_at(QPointF(ev.pos()))
            if idx is not None:
                has = self._icons[idx][0] is not None
                QToolTip.showText(ev.globalPos(), ("Change the icon" if has else "Choose an icon")
                                  + " this gesture has in the on-screen gesture guide", self)
                return True
        return super().event(ev)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        part = self.focus_part()
        if event.key() == Qt.Key.Key_I and not event.modifiers() and part in (self._icons or {}):
            self.iconRequested.emit(part)
            return
        super().keyPressEvent(event)

    def set_plain(self, on: bool) -> None:
        if on != self._plain:
            self._plain = on
            self.update()

    def set_marked(self, on: bool) -> None:
        """Whether its selected direction is what an action goes to now."""
        if on != self._marked:
            self._marked = on
            self.update()

    def set_check(self, directions) -> None:
        """Directions to look at after converting a setup."""
        if frozenset(directions) != self._check:
            self._check = frozenset(directions)
            self.update()

    def set_changed(self, directions) -> None:
        """Directions a preview changes: with an orange dashed line, as the buttons in the picture."""
        if frozenset(directions) != self._changed:
            self._changed = frozenset(directions)
            self.update()

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        """Right-click, or the menu key for the selected direction."""
        if event.reason() != event.Reason.Mouse:
            self.open_part_menu()
            return
        idx = self._sector_at(QPointF(event.pos()))
        if idx is None:
            return
        self.choose_part(idx)
        self.menuRequested.emit(idx, self.mapToGlobal(event.pos()))

    # ---- keyboard use (PartFocus) -------------------------------------------
    def parts(self) -> Dict[int, QRectF]:
        return {idx: path.boundingRect() for idx, path in self._sector_paths.items()}

    def first_part(self) -> Optional[int]:
        return self._selected

    def part_outline(self, part: int) -> QPainterPath:
        return self._sector_paths[part]

    def step_part(self, part: int, key: int) -> Optional[int]:
        """Around the wheel: right and down go clockwise."""
        order = sorted(self._sector_paths)
        way = 1 if key in (Qt.Key.Key_Right, Qt.Key.Key_Down) else -1
        return order[(order.index(part) + way) % len(order)]

    def part_text(self, part: int) -> str:
        code = self._keycodes[part]
        name = self._names.get(part) or ("nothing" if code in (0, 1) else action_label(code)[0])
        icon = ""
        if part in (self._icons or {}):
            icon = ". Press I to change its icon" if self._icons[part][0] is not None else ". No icon: press I to choose one"
        return (f"Gesture {way_name(GESTURE_DIRECTIONS[part][2])}: {name}"
                + (", selected" if part == self._selected and self._marked else "") + icon)

    def choose_part(self, part: int) -> None:
        self._selected = part
        self.update()
        self.directionSelected.emit(part)

    def part_menu(self, part: int) -> bool:
        self.choose_part(part)
        self.menuRequested.emit(part, self.mapToGlobal(self._sector_paths[part].boundingRect().center().toPoint()))
        return True

    def _sector_at(self, pos: QPointF) -> Optional[int]:
        return next((i for i, path in self._sector_paths.items() if path.contains(pos)), None)

    def set_state(self, keycodes: List[int], four_way: bool, selected: Optional[int] = None,
                  names: Optional[Dict[int, str]] = None, inherited: Iterable[int] = ()) -> None:
        """names: the user's action name per direction, where the layer has its own. inherited: directions that
        are transparent on this layer, so the action comes from below: drawn greyed out."""
        self._inherited = frozenset(inherited)
        self._keycodes = list(keycodes[:8])
        self._names = dict(names or {})
        self._four_way = four_way
        if selected is not None:
            self._selected = selected
        if self._four_way and (self._selected & 1):
            self._selected = 0
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pal = self.palette()
        is_dark = pal.window().color().lightness() < 128
        accent = pal.highlight().color()

        size = min(self.width(), self.height()) - 16
        cx, cy = self.width() / 2.0, self.height() / 2.0
        icon_side = 0.0
        if self._icons is not None:  # the ring gives up a little room for them, also while there are none
            icon_side = min(ICON_MAX, max(ICON_MIN, size * 0.1))
            size -= 2 * (icon_side + ICON_GAP)
        r_outer = size / 2.0
        r_inner = r_outer * 0.34
        outer_rect = QRectF(cx - r_outer, cy - r_outer, r_outer * 2, r_outer * 2)
        inner_rect = QRectF(cx - r_inner, cy - r_inner, r_inner * 2, r_inner * 2)

        self._sector_paths.clear()
        # Direction idx 0=E (0° screen -> 0° Qt), 1=SE (-45° Qt / 315°), 2=S (270°), ..., 6=N (90°), 7=NE (45°)
        for idx, short_dir, _full in GESTURE_DIRECTIONS:
            disabled_diag = self._four_way and (idx & 1)
            qt_center_deg = (-idx * 45) % 360
            start_deg = qt_center_deg - 20.5
            sweep_deg = 41.0

            rad_s = math.radians(start_deg)
            path = QPainterPath()
            path.moveTo(cx + r_inner * math.cos(rad_s), cy - r_inner * math.sin(rad_s))
            path.arcTo(outer_rect, start_deg, sweep_deg)
            path.arcTo(inner_rect, start_deg + sweep_deg, -sweep_deg)
            path.closeSubpath()
            if not disabled_diag:
                self._sector_paths[idx] = path

            if disabled_diag:
                fill = QColor("#1e2228") if is_dark else QColor("#e2e8f0")
                fill.setAlpha(90)
                border = QColor("#333942") if is_dark else QColor("#cbd5e1")
                txt_c = QColor("#64748b")
            elif idx == self._drop_on or (idx == self._selected and self._marked and self._drop_on is None):
                fill = QColor(accent)
                fill.setAlpha(170 if idx == self._drop_on else 100)
                border = accent
                txt_c = QColor("#f8fafc") if is_dark else QColor("#0f172a")
            elif idx == self._hovered:
                fill = QColor("#3a404d") if is_dark else QColor("#f1f5f9")
                border = QColor("#94a3b8")
                txt_c = QColor("#f8fafc") if is_dark else QColor("#0f172a")
            else:
                fill = QColor("#2c313c") if is_dark else QColor("#f8fafc")
                border = QColor("#4b5363") if is_dark else QColor("#94a3b8")
                txt_c = QColor("#e2e8f0") if is_dark else QColor("#1e293b")

            p.setPen(QPen(border, 2.2 if idx == self._selected and self._marked else 1.2))
            p.setBrush(QBrush(fill))
            p.drawPath(path)
            if idx in self._changed:
                p.setPen(QPen(QColor("#f59e0b"), 2.5, Qt.PenStyle.DashLine))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPath(path)

            # Label at mid-radius
            rm = (r_inner + r_outer) * 0.52
            rad_m = math.radians(qt_center_deg)
            lx = cx + rm * math.cos(rad_m)
            ly = cy - rm * math.sin(rad_m)
            kc = self._keycodes[idx]
            desc = "Off" if disabled_diag else self._names.get(idx) or action_label(kc)[0]
            if len(desc) > 12:
                desc = desc[:11] + "…"

            if self._plain:
                short_dir = ""
            if idx in self._check:
                short_dir += " ?"
            below = idx in self._inherited and not disabled_diag
            if below:
                short_dir += f" {INHERITED}"
                txt_c = faded(txt_c, _blend(pal.window().color(), fill, fill.alphaF()))
            # Text box scales with the wheel; the font shrinks until both
            # lines fit, so labels never get clipped at any widget size.
            box_w = r_outer * 0.54
            box_h = r_outer * 0.40
            box = QRectF(lx - box_w / 2, ly - box_h / 2, box_w, box_h)
            f = QFont(self.font())
            f.setBold(not below)
            head = f"{short_dir.strip()}\n" if short_dir.strip() else ""
            f = self._fit_font(f, f"{head}{desc}", box, r_outer * (0.075 if self._plain else 0.068))
            # At the minimum size a long name may still be too wide: elide it.
            desc = QFontMetricsF(f).elidedText(desc, Qt.TextElideMode.ElideRight, box.width())
            p.setFont(f)
            p.setPen(txt_c)
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, f"{head}{desc}")

        # Center yellow gesture ring cue
        p.setPen(QPen(QColor("#facc15"), 3.5))
        p.setBrush(QBrush(QColor("#23262c") if is_dark else QColor("#334155")))
        p.drawEllipse(QPointF(cx, cy), r_inner - 5, r_inner - 5)
        p.setPen(QColor("#fef08a"))
        f_c = QFont(self.font())
        f_c.setBold(True)
        text_rect = inner_rect.adjusted(r_inner * 0.3, r_inner * 0.3, -r_inner * 0.3, -r_inner * 0.3)
        p.setFont(self._fit_font(f_c, "Flick\nBall", text_rect, r_outer * 0.075))
        p.drawText(text_rect, Qt.AlignmentFlag.AlignCenter, "Flick\nBall")
        if self._icons is not None:
            self._paint_icons(p, cx, cy, r_outer, icon_side, is_dark)
        self.paint_focus_ring(p)
        p.end()

    @staticmethod
    def _fit_font(font: QFont, text: str, box: QRectF, preferred_pt: float) -> QFont:
        """Largest point size <= preferred_pt at which every line fits in box."""
        f = QFont(font)
        size = max(6.0, preferred_pt)
        lines = text.split("\n")
        while True:
            f.setPointSizeF(size)
            fm = QFontMetricsF(f)
            width = max(fm.horizontalAdvance(line) for line in lines)
            height = fm.lineSpacing() * len(lines)
            if (width <= box.width() and height <= box.height()) or size <= 6.0:
                return f
            size = max(6.0, size - 0.5)

    # ---- an action dragged onto a direction, or one direction onto another ----
    def _drop_target(self, event) -> Optional[int]:
        cell, code = dropped_cell(event, self), dropped_code(event)
        if cell is not None:
            hit = self._sector_at(event.position())
            return None if hit == cell else hit
        if code is None or gesture_tap_problem(code):
            return None
        return self._sector_at(event.position())

    def _set_drop_on(self, idx: Optional[int]) -> None:
        if idx != self._drop_on:
            self._drop_on = idx
            self.update()

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        code = dropped_code(event)
        if code is not None or dropped_cell(event, self) is not None:
            event.acceptProposedAction()
        problem = gesture_tap_problem(code) if code is not None else None
        if problem:
            self.refused.emit(f"A gesture only taps its action: {describe_keycode(code)} won't work ({problem}).")

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        self._set_drop_on(self._drop_target(event))
        if self._drop_on is None:
            event.ignore()
        else:
            event.acceptProposedAction()

    def dragLeaveEvent(self, _event) -> None:  # noqa: N802
        self._set_drop_on(None)

    def dropEvent(self, event) -> None:  # noqa: N802
        hit, cell, code = self._drop_target(event), dropped_cell(event, self), dropped_code(event)
        self._set_drop_on(None)
        if hit is None:
            event.ignore()
            return
        event.acceptProposedAction()
        if cell is not None:
            self.swapped.emit(cell, hit)
            return
        self._selected = hit
        self.update()
        self.actionDropped.emit(hit, code)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self._press = None
        super().mouseReleaseEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._press is not None and event.buttons() & Qt.MouseButton.LeftButton:
            idx, start = self._press
            if far_enough(start, event.position()):
                self._press = None
                code = self._keycodes[idx]
                text = self._names.get(idx) or action_label(code)[0]
                drag_label(self, f"{GESTURE_DIRECTIONS[idx][1]} {text}", code if code > 0x0001 else None, idx)
            return
        icon = self._icon_at(event.position())
        hit = icon if icon is not None else self._sector_at(event.position())
        if (hit, icon) != (self._hovered, self._icon_hover):
            self._hovered, self._icon_hover = hit, icon
            self.setCursor(
                Qt.CursorShape.PointingHandCursor if hit is not None else Qt.CursorShape.ArrowCursor
            )
            self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._hovered is not None or self._icon_hover is not None:
            self._hovered = self._icon_hover = None
            self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            icon = self._icon_at(event.position())
            if icon is not None:
                self.iconRequested.emit(icon)
                return
            hit = self._sector_at(event.position())
            if hit is not None:
                self._press = (hit, event.position())
                self._selected = hit
                self.update()
                self.directionSelected.emit(hit)
