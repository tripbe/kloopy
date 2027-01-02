"""Interactive vector canvas for Ploopy Trackballs (Ploopy A+ and Ploopy Adept)."""

from __future__ import annotations

import math
from typing import Callable, Dict, List, Optional, Sequence, Set, Tuple

from PyQt6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetricsF,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)
from PyQt6.QtWidgets import QSizePolicy, QToolTip, QWidget

from .custom_channel import GESTURE_DIRECTIONS
from .glyphs import CW
from .devices import GESTURE_ARROWS, DeviceModel, MODEL_APLUS
from .keycodes import action_label, format_keycode, short_button_label, user_action_name
from .basic_ui import basic_button_label
from .dragged import KEYCODE_MIME, drag_label, dropped_cell, dropped_code, far_enough  # noqa: F401
from .part_focus import PartFocus, way_name


def wrap_name(text: str, fm: QFontMetricsF, width: float, max_lines: int) -> List[str]:
    """`text` in at most max_lines lines of `width`; what doesn't fit is cut with "…"."""
    lines: List[str] = []
    words = text.split()
    while words:
        if len(lines) == max_lines - 1:
            lines.append(" ".join(words))
            break
        line = words.pop(0)
        while words and fm.horizontalAdvance(f"{line} {words[0]}") <= width:
            line += " " + words.pop(0)
        lines.append(line)
    return [fm.elidedText(line, Qt.TextElideMode.ElideRight, width) for line in lines]

INHERITED = "▽"  # beside what a layer takes over from below


def contrast(a: QColor, b: QColor) -> float:
    """WCAG contrast ratio, 1 to 21."""
    def light(c: QColor) -> float:
        parts = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in (c.redF(), c.greenF(), c.blueF())]
        return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]
    hi, lo = sorted((light(a), light(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def faded(text: QColor, fill: QColor) -> QColor:
    """`text` greyed out on `fill`, but never harder to read than 4.5:1."""
    for step in range(12, 0, -1):
        c = _blend(text, fill, step * 0.05)
        if contrast(c, fill) >= 4.6:
            return c
    end = QColor("#000000") if fill.lightness() >= 128 else QColor("#ffffff")  # too faint already
    return next((c for c in (_blend(text, end, step * 0.05) for step in range(1, 20)) if contrast(c, fill) >= 4.6), end)


LAYER_RING_COLORS: Dict[int, QColor] = {
    0: QColor("#2d8cf0"),  # Layer 0: Nav Blue
    1: QColor("#2db764"),  # Layer 1: Green (A+ LH / Classic KDE)
    2: QColor("#e04848"),  # Layer 2: Red (A+ Control)
    3: QColor("#9b5de5"),  # Layer 3: Plasma Purple (A+ KDE)
    4: QColor("#00bbf9"),  # Cyan
    5: QColor("#f59e0b"),  # Amber
    6: QColor("#14b8a6"),  # Teal
    7: QColor("#ec4899"),  # Pink
}


def _toward(a: Tuple[float, float], b: Tuple[float, float], dist: float) -> Tuple[float, float]:
    """The point `dist` from a towards b, at most 45 % of the way."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dx, dy)
    if length < 1e-6:
        return a
    t = min(0.45, dist / length)
    return (a[0] + dx * t, a[1] + dy * t)


BALL = -2  # the ball, as a part the keyboard can go to


class TrackballCanvas(PartFocus, QWidget):
    """Clickable diagram of the Ploopy A+ (8 buttons) or Ploopy Adept (6 buttons)."""

    buttonSelected = pyqtSignal(int)  # emits matrix col 0..(cols-1)
    menuRequested = pyqtSignal(int, QPoint)  # right-click: col, global position
    ballClicked = pyqtSignal()  # the ball or its LED ring was clicked
    keycodeDropped = pyqtSignal(int, int)  # col, keycode dragged from the Assign pane or a list
    buttonsSwapped = pyqtSignal(int, int)  # col dragged onto another col (with `movable`)

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        model: DeviceModel = MODEL_APLUS,
    ) -> None:
        super().__init__(parent)
        self._show_codes = True
        self.setMinimumSize(270, 290)  # it shrinks only when the window is small
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.init_part_focus("Buttons of the trackball")

        self.movable = False  # buttons can be dragged
        self._press: Optional[Tuple[int, QPointF]] = None

        self._model: DeviceModel = model
        self._layer: int = 0
        self._keycodes: List[int] = [0x0001] * model.cols
        self._selected_col: int = min(model.kde_trigger_col, model.cols - 1)
        self._hovered_col: Optional[int] = None
        self._pressed_cols: List[bool] = [False] * model.cols
        self._hit_shapes: Dict[int, QPainterPath] = {}
        self._custom_ring_colors: Dict[int, QColor] = {}
        self._wheel_turn_labels: Dict[int, str] = {6: f"{CW} Vert Scrl", 7: f"{CW} Horiz Scrl"}
        self._turn_below: Set[int] = set()
        self._below: List[int] = []
        self._ball_geom: Optional[Tuple[QPointF, float]] = None  # centre, ring radius (last paint)
        self._ball_clickable = False
        self._ball_hint = ""
        self._tooltip_provider: Optional[Callable[[int], str]] = None

    # The gesture panel (A+ / Adept with the gestures-per-layer firmware): a 3x3 grid next
    # to the device when the widget is wide, below it otherwise. Logical units, like the
    # device drawing (420 x 460).
    PANEL = 300.0
    PANEL_CHIP = (92.0, 76.0)
    PANEL_GAP = 8.0
    # grid cell (column, row) of each direction, E SE S SW W NW N NE
    PANEL_GRID = ((2, 1), (2, 2), (1, 2), (0, 2), (0, 1), (0, 0), (1, 0), (2, 0))

    def _panel_mode(self) -> Optional[str]:
        if self._model.gesture_cells_col < 0 or self._model.model_id == "nano2":
            return None
        return "right" if self.width() >= 1.25 * self.height() else "below"

    def _panel_origin(self, mode: str) -> Tuple[float, float]:
        return (428.0, 80.0) if mode == "right" else (60.0, 466.0)

    def set_ball_action(self, clickable: bool, hint: str) -> None:
        """Whether clicking the ball does something (the LED colour) and its tooltip."""
        self._ball_clickable = clickable
        self._ball_hint = hint

    def set_tooltip_provider(self, provider: Optional[Callable[[int], str]]) -> None:
        """provider(col) returns the tooltip (rich text) for a button."""
        self._tooltip_provider = provider

    def set_label_overrides(self, labels: Dict[int, str]) -> None:
        """Labels to draw for some keycodes instead of the generic one (tap/hold slots)."""
        if labels != getattr(self, "_label_overrides", {}):
            self._label_overrides = dict(labels)
            self.update()

    def set_custom_ring_colors(self, colors: Dict[int, QColor]) -> None:
        self._custom_ring_colors = dict(colors)
        self.update()

    def set_wheel_turn_labels(self, left_turn: str, right_turn: str, inherited: Tuple[bool, bool] = (False, False)) -> None:
        """inherited: (left, right) is taken over from the base layer, and drawn like that."""
        updated, below = {6: left_turn, 7: right_turn}, {c for c, on in zip((6, 7), inherited) if on}
        if (updated, below) != (self._wheel_turn_labels, self._turn_below):
            self._wheel_turn_labels, self._turn_below = updated, below
            self.update()

    _layer_word = ""  # basic mode: the layer's name on the ball, in place of its number

    def set_layer_word(self, name: str) -> None:
        if name != self._layer_word:
            self._layer_word = name
            self.update()

    def set_show_codes(self, on: bool) -> None:
        """The key code under each button's action (expert mode)."""
        self._show_codes = on
        self.update()

    def set_model(self, model: DeviceModel) -> None:
        self._model = model
        # room for the gesture panel below the device when the window is narrow
        panel = model.gesture_cells_col >= 0 and model.model_id != "nano2"
        self.setMinimumSize(270, 400 if panel else 290)
        self._keycodes, self._below = [0x0001] * model.cols, []
        self._pressed_cols = [False] * model.cols
        self._selected_col = min(self._selected_col, model.cols - 1)
        self._hovered_col = None
        self.update()

    def set_layer_state(self, layer: int, keycodes: List[int], below: Sequence[int] = ()) -> None:
        """below: what each button does in the end (devices.key_in_effect). A transparent one shows that,
        greyed out; without `below` only the sign for transparent."""
        self._layer = layer
        self._below = list(below)
        self._keycodes = list(keycodes[: self._model.cols])
        self.update()

    def set_button_names(self, names: Dict[int, str]) -> None:
        """The user's own action name per button or gesture cell (column → name)."""
        if names != getattr(self, "_button_names", {}):
            self._button_names = dict(names)
            self.update()

    def set_changed_cols(self, cols: Set[int]) -> None:
        """Buttons a preview changes: drawn with an orange dashed frame."""
        if cols != getattr(self, "_changed_cols", set()):
            self._changed_cols = set(cols)
            self.update()

    def set_check_cols(self, cols: Set[int]) -> None:
        """Buttons to look at after converting a setup: a "?" beside the number."""
        if cols != getattr(self, "_check_cols", set()):
            self._check_cols = set(cols)
            self.update()

    def set_selected_col(self, col: int) -> None:
        if 0 <= col < self._model.cols and col != self._selected_col:
            self._selected_col = col
            self.update()

    def clear_selected(self) -> None:
        """Something else is selected, for example a gesture."""
        if self._selected_col != -1:
            self._selected_col = -1
            self.update()

    def set_pressed_cols(self, pressed: List[bool]) -> None:
        trimmed = list(pressed[: self._model.cols])
        if trimmed != self._pressed_cols:
            self._pressed_cols = trimmed
            self.update()

    def _compute_geometry(self):
        w = self.width()
        h = self.height()
        logical_w, logical_h = 420.0, 460.0
        mode = self._panel_mode()
        if mode == "right":
            logical_w += self.PANEL + 18.0
        elif mode == "below":
            logical_h += self.PANEL + 16.0
        scale = min((w - 24) / logical_w, (h - 24) / logical_h)
        ox = (w - logical_w * scale) / 2.0
        oy = (h - logical_h * scale) / 2.0

        def rect(x: float, y: float, rw: float, rh: float) -> QRectF:
            return QRectF(ox + x * scale, oy + y * scale, rw * scale, rh * scale)

        def pt(x: float, y: float) -> QPointF:
            return QPointF(ox + x * scale, oy + y * scale)

        return scale, rect, pt

    def _build_aplus_shapes(
        self, scale: float, rect, pt
    ) -> Tuple[Dict[int, QPainterPath], Dict[int, QRectF], Dict[int, QPointF]]:
        """Build CAD-grade curved 8-button Ploopy A+ geometry (6 curved buttons + 2 large wheels)."""
        cx, cy = 210.0, 198.0
        r_well = 90.0
        well_rect = rect(cx - r_well, cy - r_well, r_well * 2, r_well * 2)

        # Larger scroll wheels positioned closer to the ball, protruding below buttons #1 and #6
        lw_cx, lw_cy = 144.0, 348.0
        rw_cx, rw_cy = 276.0, 348.0
        r_wheel = 59.0
        r_wheel_well = 70.0
        lw_well_rect = rect(
            lw_cx - r_wheel_well, lw_cy - r_wheel_well, r_wheel_well * 2, r_wheel_well * 2
        )
        rw_well_rect = rect(
            rw_cx - r_wheel_well, rw_cy - r_wheel_well, r_wheel_well * 2, r_wheel_well * 2
        )

        def on_circle(ox: float, oy: float, r: float, deg: float) -> Tuple[float, float]:
            rad = math.radians(deg)
            return (ox + r * math.cos(rad), oy - r * math.sin(rad))

        def qt_angle_deg(ox: float, oy: float, px: float, py: float) -> float:
            return math.degrees(math.atan2(-(py - oy), px - ox)) % 360.0

        def circle_intersection_left(
            x1: float, y1: float, r1: float, x2: float, y2: float, r2: float
        ) -> Tuple[float, float]:
            """Return the outer-left intersection of two circles in screen coords."""
            dx, dy = x2 - x1, y2 - y1
            d = math.hypot(dx, dy)
            a = (r1 * r1 - r2 * r2 + d * d) / (2.0 * d)
            h = math.sqrt(max(0.0, r1 * r1 - a * a))
            mx = x1 + a * (dx / d)
            my = y1 + a * (dy / d)
            # Two candidates: pick the one with smaller x (left side)
            cand1 = (mx + h * (dy / d), my - h * (dx / d))
            cand2 = (mx - h * (dy / d), my + h * (dx / d))
            return cand1 if cand1[0] < cand2[0] else cand2

        def build_top_button(
            pts: List[Tuple[float, float]],
            arc_start_deg: float,
            arc_end_deg: float,
            corner_radii: List[float],
        ) -> QPainterPath:
            p = QPainterPath()
            p.moveTo(pt(*pts[0]))
            for i in range(1, len(pts) - 1):
                rad = corner_radii[i]
                if rad > 0:
                    p.lineTo(pt(*_toward(pts[i], pts[i - 1], rad)))
                    p.quadTo(pt(*pts[i]), pt(*_toward(pts[i], pts[i + 1], rad)))
                else:
                    p.lineTo(pt(*pts[i]))
            p.lineTo(pt(*pts[-1]))
            p.arcTo(well_rect, arc_start_deg, arc_end_deg - arc_start_deg)
            p.closeSubpath()
            return p

        dy_gap = 5.5
        ang_top_mid = math.degrees(math.asin(dy_gap / r_well))
        ang_center = math.degrees(math.asin(5.0 / r_well))
        outer_l, outer_r = 42.0, 378.0

        shapes: Dict[int, QPainterPath] = {}

        # #2 (col 1): Top-Left
        a2_top, a2_bot = 131.0, 180.0 - ang_top_mid
        shapes[1] = build_top_button(
            [on_circle(cx, cy, r_well, a2_bot), (outer_l, cy - dy_gap), (outer_l, 28), (114, 28), on_circle(cx, cy, r_well, a2_top)],
            arc_start_deg=a2_top,
            arc_end_deg=a2_bot,
            corner_radii=[0, 9, 40, 9, 0],
        )

        # #3 (col 2): Top-Mid-Left
        a3_r, a3_l = 90.0 + ang_center, 125.0
        shapes[2] = build_top_button(
            [on_circle(cx, cy, r_well, a3_l), (125, 28), (205, 28), on_circle(cx, cy, r_well, a3_r)],
            arc_start_deg=a3_r,
            arc_end_deg=a3_l,
            corner_radii=[0, 9, 9, 0],
        )

        # #4 (col 3): Top-Mid-Right
        a4_l, a4_r = 90.0 - ang_center, 55.0
        shapes[3] = build_top_button(
            [on_circle(cx, cy, r_well, a4_l), (215, 28), (295, 28), on_circle(cx, cy, r_well, a4_r)],
            arc_start_deg=a4_r,
            arc_end_deg=a4_l,
            corner_radii=[0, 9, 9, 0],
        )

        # #5 (col 4): Top-Right
        a5_bot, a5_top = ang_top_mid, 49.0
        shapes[4] = build_top_button(
            [on_circle(cx, cy, r_well, a5_top), (306, 28), (outer_r, 28), (outer_r, cy - dy_gap), on_circle(cx, cy, r_well, a5_bot)],
            arc_start_deg=a5_bot,
            arc_end_deg=a5_top,
            corner_radii=[0, 9, 40, 9, 0],
        )

        # #1 (col 0) & #6 (col 5): Compact curved side buttons with C1-tangent nose fillet
        # into ONE single continuous circular arc around the larger scroll wheels.
        r_nose = 8.0
        nf_lx, nf_ly = circle_intersection_left(
            cx, cy, r_well + r_nose, lw_cx, lw_cy, r_wheel_well + r_nose
        )
        nose_l_rect = rect(nf_lx - r_nose, nf_ly - r_nose, r_nose * 2, r_nose * 2)

        # Tangency angles for #1 (left)
        a0_ball_start = 180.0 + ang_top_mid
        a0_ball_end = qt_angle_deg(cx, cy, nf_lx, nf_ly)
        nf_l_start = (a0_ball_end + 180.0) % 360.0
        w0_arc_start = qt_angle_deg(lw_cx, lw_cy, nf_lx, nf_ly)
        nf_l_end = (w0_arc_start + 180.0) % 360.0
        nf_l_sweep = -((nf_l_start - nf_l_end) % 360.0)  # clockwise round over the nose

        # Bottom rounded U-tip tangent to both outer_l (x=42) and lw_well (r=70)
        # Center at x = outer_l + r_tip, distance (r_wheel_well + r_tip) from (lw_cx, lw_cy)
        r_tip = (lw_cx - outer_l - r_wheel_well) / 2.0  # (144 - 42 - 70)/2 = 16.0 -> tangent at y=lw_cy!
        tip_lx, tip_ly = outer_l + r_tip, lw_cy
        tip_l_rect = rect(tip_lx - r_tip, tip_ly - r_tip, r_tip * 2, r_tip * 2)
        w0_arc_end = 180.0  # exact horizontal tangency at (lw_cx - r_wheel_well, lw_cy)

        p0 = QPainterPath()
        p0_top_inner = on_circle(cx, cy, r_well, a0_ball_start)
        p0_top_y = p0_top_inner[1]
        r_tl = 9.0
        p0.moveTo(pt(outer_l + r_tl, p0_top_y))
        p0.lineTo(pt(p0_top_inner[0] - r_tl * 0.4, p0_top_y))
        p0.arcTo(well_rect, a0_ball_start, a0_ball_end - a0_ball_start)
        p0.arcTo(nose_l_rect, nf_l_start, nf_l_sweep)
        # Single uninterrupted concave curve down along the left scroll wheel!
        p0.arcTo(lw_well_rect, w0_arc_start, w0_arc_end - w0_arc_start)
        # Smooth tangent U-bottom back to outer left vertical edge
        p0.arcTo(tip_l_rect, 0.0, -180.0)
        p0.lineTo(pt(outer_l, p0_top_y + r_tl))
        p0.quadTo(pt(outer_l, p0_top_y), pt(outer_l + r_tl, p0_top_y))
        p0.closeSubpath()
        shapes[0] = p0

        # #6 (col 5): Exact mirror of #1 across x = 210
        nf_rx = 420.0 - nf_lx
        nf_ry = nf_ly
        nose_r_rect = rect(nf_rx - r_nose, nf_ry - r_nose, r_nose * 2, r_nose * 2)
        a5_ball_end = 360.0 - ang_top_mid
        a5_ball_start = qt_angle_deg(cx, cy, nf_rx, nf_ry)
        w5_arc_end = qt_angle_deg(rw_cx, rw_cy, nf_rx, nf_ry)
        w5_arc_start = 0.0
        nf_r_start = (w5_arc_end + 180.0) % 360.0
        nf_r_end = (a5_ball_start + 180.0) % 360.0
        nf_r_sweep = -((nf_r_start - nf_r_end) % 360.0)

        tip_rx, tip_ry = outer_r - r_tip, rw_cy
        tip_r_rect = rect(tip_rx - r_tip, tip_ry - r_tip, r_tip * 2, r_tip * 2)

        p5 = QPainterPath()
        p5_top_inner = on_circle(cx, cy, r_well, a5_ball_end)
        p5.moveTo(pt(p5_top_inner[0] + r_tl * 0.4, p0_top_y))
        p5.lineTo(pt(outer_r - r_tl, p0_top_y))
        p5.quadTo(pt(outer_r, p0_top_y), pt(outer_r, p0_top_y + r_tl))
        p5.lineTo(pt(outer_r, tip_ry))
        p5.arcTo(tip_r_rect, 0.0, -180.0)
        # Single uninterrupted concave curve up along the right scroll wheel!
        p5.arcTo(rw_well_rect, w5_arc_start, w5_arc_end - w5_arc_start)
        p5.arcTo(nose_r_rect, nf_r_start, nf_r_sweep)
        p5.arcTo(well_rect, a5_ball_start, a5_ball_end - a5_ball_start)
        p5.closeSubpath()
        shapes[5] = p5

        # #7 (col 6) & #8 (col 7): Larger circular scroll wheels
        for col, (wx, wy) in ((6, (lw_cx, lw_cy)), (7, (rw_cx, rw_cy))):
            pw = QPainterPath()
            pw.addEllipse(rect(wx - r_wheel, wy - r_wheel, r_wheel * 2, r_wheel * 2))
            shapes[col] = pw

        label_boxes: Dict[int, QRectF] = {
            0: rect(42, 226, 56, 74),     # #1 Compact Lower-Left
            1: rect(44, 52, 78, 134),     # #2 Top-Left
            2: rect(144, 46, 59, 64),     # #3 Top-Mid-Left
            3: rect(217, 46, 59, 64),     # #4 Top-Mid-Right
            4: rect(298, 52, 78, 134),    # #5 Top-Right
            5: rect(322, 226, 56, 74),    # #6 Compact Lower-Right
            6: rect(lw_cx - 48, lw_cy - 26, 96, 70),  # #7 Larger Left Wheel
            7: rect(rw_cx - 48, rw_cy - 26, 96, 70),  # #8 Larger Right Wheel
        }
        badge_centers: Dict[int, QPointF] = {
            0: pt(56, 220),
            1: pt(60, 48),
            2: pt(138, 42),
            3: pt(229, 42),
            4: pt(360, 48),
            5: pt(364, 220),
            6: pt(lw_cx, lw_cy - 42),
            7: pt(rw_cx, rw_cy - 42),
        }
        return shapes, label_boxes, badge_centers

    def _build_nano2_shapes(
        self, scale: float, rect, pt
    ) -> Tuple[Dict[int, QPainterPath], Dict[int, QRectF], Dict[int, QPointF]]:
        """Ploopy Nano 2: a small board with the ball and a single button below it. The
        experimental "gestures per layer" firmware adds 8 gesture cells around the ball."""
        first = self._model.gesture_cells_col
        btn = QPainterPath()
        btn_y = 344.0 if first >= 0 else 330.0
        btn.addRoundedRect(rect(120, btn_y, 180, 70 if first >= 0 else 78), 22.0 * scale, 22.0 * scale)
        shapes = {0: btn}
        label_boxes = {0: rect(130, btn_y + 10, 160, 52 if first >= 0 else 58)}
        badge_centers = {0: pt(134, btn_y + 6)}
        if first >= 0:
            # compass around the ball (centre 210/180), East first, clockwise on screen
            w, h = 86.0, 46.0
            for i in range(8):
                ang = math.radians(-45.0 * i)
                cx = 210.0 + 150.0 * math.cos(ang)
                cy = 180.0 - 128.0 * math.sin(ang)
                chip = QPainterPath()
                chip.addRoundedRect(rect(cx - w / 2, cy - h / 2, w, h), 12.0 * scale, 12.0 * scale)
                shapes[first + i] = chip
                label_boxes[first + i] = rect(cx - w / 2 + 14, cy - h / 2 + 2, w - 16, h - 4)
                badge_centers[first + i] = pt(cx - w / 2 + 2, cy - h / 2 + 2)
        return shapes, label_boxes, badge_centers

    def _build_gesture_panel(
        self, scale: float, rect, pt, mode: str
    ) -> Tuple[Dict[int, QPainterPath], Dict[int, QRectF], Dict[int, QPointF], QRectF, QRectF]:
        """The 8 gesture chips in a 3x3 grid; also the panel's outline and centre tile."""
        x0, y0 = self._panel_origin(mode)
        cw, ch = self.PANEL_CHIP
        gap = self.PANEL_GAP
        top = 30.0  # room for the panel's title
        first = self._model.gesture_cells_col
        shapes: Dict[int, QPainterPath] = {}
        label_boxes: Dict[int, QRectF] = {}
        badges: Dict[int, QPointF] = {}
        gx = x0 + (self.PANEL - (3 * cw + 2 * gap)) / 2.0
        for i, (c, r) in enumerate(self.PANEL_GRID):
            x = gx + c * (cw + gap)
            y = y0 + top + r * (ch + gap)
            chip = QPainterPath()
            chip.addRoundedRect(rect(x, y, cw, ch), 14.0 * scale, 14.0 * scale)
            shapes[first + i] = chip
            label_boxes[first + i] = rect(x + 4, y + 18, cw - 8, ch - 20)
            badges[first + i] = pt(x + 14, y + 14)
        outline = rect(x0, y0, self.PANEL, top + 3 * ch + 2 * gap + 12)
        centre = rect(gx + cw + gap, y0 + top + ch + gap, cw, ch)
        return shapes, label_boxes, badges, outline, centre

    def _build_generic_shapes(
        self, scale: float, rect, pt
    ) -> Tuple[Dict[int, QPainterPath], Dict[int, QRectF], Dict[int, QPointF]]:
        """Simple layout for products without a drawn outline yet (Classic, Thumb, Mouse):
        the first half of the buttons in a row above the ball, the rest below it."""
        n = self._model.cols
        top = (n + 1) // 2
        rows = [(list(range(top)), 24.0), (list(range(top, n)), 292.0)]
        shapes: Dict[int, QPainterPath] = {}
        label_boxes: Dict[int, QRectF] = {}
        badge_centers: Dict[int, QPointF] = {}
        for cols, y in rows:
            if not cols:
                continue
            gap = 8.0
            width = (340.0 - gap * (len(cols) - 1)) / len(cols)
            for i, col in enumerate(cols):
                x = 40.0 + i * (width + gap)
                path = QPainterPath()
                path.addRoundedRect(rect(x, y, width, 88), 18.0 * scale, 18.0 * scale)
                shapes[col] = path
                label_boxes[col] = rect(x + 6, y + 14, width - 12, 64)
                badge_centers[col] = pt(x + 12, y + 12)
        return shapes, label_boxes, badge_centers

    def _build_adept_shapes(
        self, scale: float, rect, pt
    ) -> Tuple[Dict[int, QPainterPath], Dict[int, QRectF], Dict[int, QPointF]]:
        """Build authentic curved 6-button Ploopy Adept shapes wrapping around the central ball."""
        cx, cy = 210.0, 218.0
        r_well = 92.0  # cutout radius around ball (ball r=70, ring r=78)
        well_rect = rect(cx - r_well, cy - r_well, r_well * 2, r_well * 2)

        def on_well(deg: float) -> Tuple[float, float]:
            rad = math.radians(deg)
            return (cx + r_well * math.cos(rad), cy - r_well * math.sin(rad))

        def build_curved_button(
            pts: List[Tuple[float, float]],
            arc_start_deg: float,
            arc_end_deg: float,
            corner_radii: List[float],
        ) -> QPainterPath:
            """Create a closed path: polygon chain `pts` (rounded corners) + well arc from last->first."""
            p = QPainterPath()
            n = len(pts)

            # Start at the arc end (pts[0] is on the well circle at arc_end_deg)
            p.moveTo(pt(*pts[0]))
            for i in range(1, n - 1):
                prev_pt = pts[i - 1]
                curr_pt = pts[i]
                next_pt = pts[i + 1]
                rad = corner_radii[i]
                if rad > 0:
                    enter = _toward(curr_pt, prev_pt, rad)
                    leave = _toward(curr_pt, next_pt, rad)
                    p.lineTo(pt(*enter))
                    p.quadTo(pt(*curr_pt), pt(*leave))
                else:
                    p.lineTo(pt(*curr_pt))

            # Connect to arc start point (pts[-1] is on the well circle at arc_start_deg)
            p.lineTo(pt(*pts[-1]))
            # Sweep along the circular trackball socket back to pts[0]
            sweep = arc_end_deg - arc_start_deg
            p.arcTo(well_rect, arc_start_deg, sweep)
            p.closeSubpath()
            return p

        # Midline gap around y=218: upper buttons end at y=212, lower start at y=224
        dy_gap = 6.0
        ang_top_mid = math.degrees(math.asin(dy_gap / r_well))  # ~3.74 deg
        ang_center = math.degrees(math.asin(5.0 / r_well))      # ~3.11 deg

        shapes: Dict[int, QPainterPath] = {}

        # #2 (col 1): Top-Left — wraps top-left of ball from 131° down to 176.3°
        a2_top, a2_bot = 131.0, 180.0 - ang_top_mid
        shapes[1] = build_curved_button(
            [on_well(a2_bot), (36, 212), (36, 32), (112, 32), on_well(a2_top)],
            arc_start_deg=a2_top,
            arc_end_deg=a2_bot,
            corner_radii=[0, 10, 28, 10, 0],
        )

        # #3 (col 2): Top-Mid-Left — wraps upper-left arc from 93.1° to 125°
        a3_r, a3_l = 90.0 + ang_center, 125.0
        shapes[2] = build_curved_button(
            [on_well(a3_l), (124, 32), (205, 32), on_well(a3_r)],
            arc_start_deg=a3_r,
            arc_end_deg=a3_l,
            corner_radii=[0, 10, 10, 0],
        )

        # #4 (col 3): Top-Mid-Right — mirror of #3 (55° to 86.9°)
        a4_l, a4_r = 90.0 - ang_center, 55.0
        shapes[3] = build_curved_button(
            [on_well(a4_l), (215, 32), (296, 32), on_well(a4_r)],
            arc_start_deg=a4_r,
            arc_end_deg=a4_l,
            corner_radii=[0, 10, 10, 0],
        )

        # #5 (col 4): Top-Right — mirror of #2 (3.7° to 49°)
        a5_bot, a5_top = ang_top_mid, 49.0
        shapes[4] = build_curved_button(
            [on_well(a5_top), (308, 32), (384, 32), (384, 212), on_well(a5_bot)],
            arc_start_deg=a5_bot,
            arc_end_deg=a5_top,
            corner_radii=[0, 10, 28, 10, 0],
        )

        # #1 (col 0): Bottom-Left — wraps lower-left arc from 183.7° to 238°, then straight down
        a0_top, a0_bot = 180.0 + ang_top_mid, 238.0
        bx0, _ = on_well(a0_bot)
        shapes[0] = build_curved_button(
            [on_well(a0_bot), (bx0, 370), (36, 370), (36, 224), on_well(a0_top)],
            arc_start_deg=a0_top,
            arc_end_deg=a0_bot,
            corner_radii=[0, 12, 28, 10, 0],
        )

        # #6 (col 5): Bottom-Right — mirror of #1 (302° to 356.3°)
        a5b_bot, a5b_top = 302.0, 360.0 - ang_top_mid
        bx5, _ = on_well(a5b_bot)
        shapes[5] = build_curved_button(
            [on_well(a5b_top), (384, 224), (384, 370), (bx5, 370), on_well(a5b_bot)],
            arc_start_deg=a5b_bot,
            arc_end_deg=a5b_top,
            corner_radii=[0, 10, 28, 12, 0],
        )

        # Tailored label boxes & badge positions inside the meaty area of each curved button
        label_boxes: Dict[int, QRectF] = {
            0: rect(42, 260, 108, 104),   # #1 Bottom-Left
            1: rect(40, 58, 82, 148),     # #2 Top-Left
            2: rect(144, 52, 59, 68),     # #3 Top-Mid-Left (stays clear of angled left edge)
            3: rect(217, 52, 59, 68),     # #4 Top-Mid-Right (stays clear of angled right edge)
            4: rect(298, 58, 82, 148),    # #5 Top-Right
            5: rect(270, 260, 108, 104),  # #6 Bottom-Right
        }
        badge_centers: Dict[int, QPointF] = {
            0: pt(52, 240),
            1: pt(54, 48),
            2: pt(138, 45),
            3: pt(229, 45),
            4: pt(366, 48),
            5: pt(368, 240),
        }
        return shapes, label_boxes, badge_centers

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        pal = self.palette()
        is_dark = pal.window().color().lightness() < 128
        accent = pal.highlight().color()

        scale, rect, pt = self._compute_geometry()
        model_id = self._model.model_id
        is_adept = model_id == "adept"
        is_nano2 = model_id == "nano2"
        if is_adept:
            self._hit_shapes, custom_label_boxes, custom_badge_centers = self._build_adept_shapes(
                scale, rect, pt
            )
        elif is_nano2:
            self._hit_shapes, custom_label_boxes, custom_badge_centers = self._build_nano2_shapes(
                scale, rect, pt
            )
        elif model_id != "aplus":
            self._hit_shapes, custom_label_boxes, custom_badge_centers = self._build_generic_shapes(
                scale, rect, pt
            )
        else:
            self._hit_shapes, custom_label_boxes, custom_badge_centers = self._build_aplus_shapes(
                scale, rect, pt
            )

        panel_mode = self._panel_mode()
        panel_geom = None
        if panel_mode:
            p_shapes, p_labels, p_badges, p_outline, p_centre = self._build_gesture_panel(
                scale, rect, pt, panel_mode
            )
            self._hit_shapes = {**self._hit_shapes, **p_shapes}
            custom_label_boxes = {**custom_label_boxes, **p_labels}
            custom_badge_centers = {**custom_badge_centers, **p_badges}
            panel_geom = (p_outline, p_centre)

        # Chassis silhouette
        body_fill = QColor("#23262c") if is_dark else QColor("#e3e7ee")
        body_border = QColor("#3e4451") if is_dark else QColor("#bcc5d3")
        painter.setPen(QPen(body_border, max(1.5, 2.0 * scale)))
        painter.setBrush(QBrush(body_fill))
        if is_adept:
            body_rect = rect(18, 14, 384, 432)
            painter.drawRoundedRect(body_rect, 44.0 * scale, 44.0 * scale)
            # Subtle bottom triangular Ploopy Adept logo wedge
            wedge = QPainterPath()
            wedge.moveTo(pt(210, 344))
            wedge.quadTo(pt(215, 344), pt(246, 412))
            wedge.quadTo(pt(248, 420), pt(238, 422))
            wedge.lineTo(pt(182, 422))
            wedge.quadTo(pt(172, 420), pt(174, 412))
            wedge.quadTo(pt(205, 344), pt(210, 344))
            wedge.closeSubpath()
            painter.setPen(QPen(body_border, max(1.0, 1.5 * scale)))
            painter.setBrush(QBrush(QColor("#2c313a") if is_dark else QColor("#cfd7e3")))
            painter.drawPath(wedge)
        elif is_nano2:
            body_rect = rect(90, 40, 240, 390)
            painter.drawRoundedRect(body_rect, 36.0 * scale, 36.0 * scale)
        else:
            body_rect = rect(22, 12, 376, 428)
            painter.drawRoundedRect(body_rect, 78.0 * scale, 78.0 * scale)

        # Central trackball + layer ring
        ring_color = self._custom_ring_colors.get(
            self._layer, LAYER_RING_COLORS.get(self._layer, QColor("#9b5de5"))
        )
        if is_adept:
            ball_center = pt(210, 218)
            ring_radius = 80.0 * scale
            ball_radius = 71.0 * scale
        elif is_nano2 and self._model.gesture_cells_col >= 0:
            ball_center = pt(210, 180)  # smaller, inside the gesture compass
            ring_radius = 80.0 * scale
            ball_radius = 71.0 * scale
        elif is_nano2:
            ball_center = pt(210, 180)
            ring_radius = 98.0 * scale
            ball_radius = 89.0 * scale
        else:
            ball_center = pt(210, 198)
            ring_radius = 78.0 * scale
            ball_radius = 69.0 * scale
        self._ball_geom = (QPointF(ball_center), ring_radius)

        glow = QRadialGradient(ball_center, ring_radius * 1.15)
        glow_c = QColor(ring_color)
        glow_c.setAlpha(110)
        glow_outer = QColor(ring_color)
        glow_outer.setAlpha(0)
        glow.setColorAt(0.70, glow_c)
        glow.setColorAt(1.0, glow_outer)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(glow))
        painter.drawEllipse(ball_center, ring_radius * 1.15, ring_radius * 1.15)

        painter.setPen(QPen(ring_color, max(3.5, 6.5 * scale)))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(ball_center, ring_radius - 3.5 * scale, ring_radius - 3.5 * scale)

        ball_grad = QRadialGradient(
            QPointF(ball_center.x() - 20 * scale, ball_center.y() - 22 * scale),
            ball_radius * 1.35,
        )
        ball_grad.setColorAt(0.0, QColor("#5c6473") if is_dark else QColor("#7c8798"))
        ball_grad.setColorAt(0.55, QColor("#2c313a") if is_dark else QColor("#454e5d"))
        ball_grad.setColorAt(1.0, QColor("#17191e") if is_dark else QColor("#262b34"))
        painter.setPen(QPen(QColor("#111318"), max(1.0, 1.5 * scale)))
        painter.setBrush(QBrush(ball_grad))
        painter.drawEllipse(ball_center, ball_radius, ball_radius)

        # Model + Layer label inside trackball
        ball_text_font = QFont(self.font())
        ball_text_font.setBold(True)
        ball_text_font.setPointSizeF(max(7.5, 10.5 * scale))
        painter.setFont(ball_text_font)
        painter.setPen(QColor("#e6edf3"))
        painter.drawText(
            QRectF(
                ball_center.x() - ball_radius,
                ball_center.y() - 24 * scale,
                ball_radius * 2,
                48 * scale,
            ),
            Qt.AlignmentFlag.AlignCenter,
            f"{self._model.short_name}\n" + (self._layer_word or f"Layer {self._layer}"),
        )

        if panel_geom is not None:
            self._paint_panel_frame(painter, scale, is_dark, *panel_geom)

        # Draw buttons & wheels
        for col, shape in self._hit_shapes.items():
            stored = kc = self._keycodes[col] if col < len(self._keycodes) else 0x0001
            inherited = self.is_inherited(col)
            if inherited:
                kc = self._below[col]
            elif kc == 0x0001 and self._layer == 0:
                kc = 0  # nothing lies below: it does nothing
            is_selected = col == self._selected_col
            is_hovered = col == self._hovered_col
            is_pressed = col < len(self._pressed_cols) and self._pressed_cols[col]
            is_round_wheel = (model_id == "aplus") and col in (6, 7)

            if is_pressed:
                fill = QColor("#22c55e")
                border = QColor("#bbf7d0")
                text_color = QColor("#052e16")
            elif is_selected:
                base = QColor("#313640") if is_dark else QColor("#ffffff")
                fill = _blend(base, accent, 0.28)
                border = accent
                text_color = QColor("#f8fafc") if is_dark else QColor("#0f172a")
            elif is_hovered:
                fill = QColor("#3a404d") if is_dark else QColor("#f5f7fb")
                border = QColor("#64748b") if is_dark else QColor("#94a3b8")
                text_color = QColor("#f1f5f9") if is_dark else QColor("#1e293b")
            else:
                if is_round_wheel:
                    fill = QColor("#2b303a") if is_dark else QColor("#d6dde8")
                else:
                    fill = QColor("#303540") if is_dark else QColor("#f8fafc")
                border = QColor("#4b5363") if is_dark else QColor("#aeb8c7")
                text_color = QColor("#e2e8f0") if is_dark else QColor("#1e293b")

            strong = text_color
            if inherited:
                text_color = faded(strong, fill)
            pen_w = max(2.0, 3.0 * scale) if (is_selected or is_pressed) else max(1.0, 1.5 * scale)
            painter.setPen(QPen(border, pen_w))
            painter.setBrush(QBrush(fill))
            painter.drawPath(shape)
            if col in getattr(self, "_changed_cols", ()):
                painter.setPen(QPen(QColor("#f59e0b"), max(2.0, 3.0 * scale), Qt.PenStyle.DashLine))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPath(shape)

            bounds = shape.boundingRect()
            if is_round_wheel:
                inner = bounds.adjusted(6 * scale, 6 * scale, -6 * scale, -6 * scale)
                painter.setPen(QPen(border, max(1.0, 1.0 * scale), Qt.PenStyle.DotLine))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(inner)

            # Button number badge (1..N, matching col + 1)
            badge_r = 9.0 * scale
            if col in custom_badge_centers:
                badge_center = custom_badge_centers[col]
            elif is_round_wheel:
                badge_center = QPointF(bounds.center().x(), bounds.top() + 14.0 * scale)
            else:
                badge_center = QPointF(bounds.left() + 14.0 * scale, bounds.top() + 14.0 * scale)
            badge_bg = (
                QColor("#15803d")
                if is_pressed
                else (accent if is_selected else (QColor("#1c2026") if is_dark else QColor("#cbd5e1")))
            )
            badge_fg = (
                QColor("#ffffff")
                if (is_pressed or is_selected or is_dark)
                else QColor("#0f172a")
            )
            if col in getattr(self, "_check_cols", ()):
                side = -1 if badge_center.x() > bounds.center().x() + 1 else 1
                self._draw_question(painter, badge_center + QPointF(side * 2.2 * badge_r, 0), badge_r)
            if inherited:
                side = -1 if badge_center.x() > bounds.center().x() + 1 else 1
                away = 4.4 if col in getattr(self, "_check_cols", ()) else 2.1
                self._draw_sign(painter, badge_center + QPointF(side * away * badge_r, 0), badge_r, text_color)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(badge_bg))
            painter.drawEllipse(badge_center, badge_r, badge_r)

            badge_font = QFont(self.font())
            badge_font.setBold(True)
            badge_font.setPointSizeF(max(6.5, 7.5 * scale))
            painter.setFont(badge_font)
            painter.setPen(badge_fg)
            painter.drawText(
                QRectF(
                    badge_center.x() - badge_r,
                    badge_center.y() - badge_r,
                    badge_r * 2,
                    badge_r * 2,
                ),
                Qt.AlignmentFlag.AlignCenter,
                (GESTURE_ARROWS[col - self._model.gesture_cells_col]
                 if self._model.is_gesture_cell(col) else str(col + 1)),
            )

            # Friendly label & keycode footer
            text_box = custom_label_boxes.get(col, bounds)
            is_narrow_top = (is_adept or model_id == "aplus") and col in (2, 3)
            is_aplus_cheek = (model_id == "aplus") and col in (0, 5)
            label_font = QFont(self.font())
            label_font.setBold(not inherited)
            label_font.setPointSizeF(
                max(7.0, (8.4 if (is_adept or is_narrow_top or is_aplus_cheek or is_round_wheel) else 9.5) * scale)
            )
            if kc in getattr(self, "_label_overrides", {}):
                # tap/hold slot: two lines of detail in the same box, smaller and not bold
                label_font.setBold(False)
                label_font.setPointSizeF(max(6.0, label_font.pointSizeF() * (0.8 if is_narrow_top else 0.9)))
            painter.setFont(label_font)
            painter.setPen(text_color)

            if col in custom_label_boxes:
                if is_round_wheel:
                    label_rect = text_box.adjusted(2 * scale, 0, -2 * scale, -30 * scale)
                    turn_rect = QRectF(
                        text_box.left() + 2 * scale,
                        text_box.bottom() - 31 * scale,
                        text_box.width() - 4 * scale,
                        15 * scale,
                    )
                    code_rect = QRectF(
                        text_box.left() + 2 * scale,
                        text_box.bottom() - 16 * scale,
                        text_box.width() - 4 * scale,
                        14 * scale,
                    )
                else:
                    turn_rect = None
                    label_rect = text_box.adjusted(2 * scale, 2 * scale, -2 * scale, -18 * scale)
                    code_rect = QRectF(
                        text_box.left() + 2 * scale,
                        text_box.bottom() - 18 * scale,
                        text_box.width() - 4 * scale,
                        16 * scale,
                    )
            else:
                turn_rect = None
                top_pad = 24 * scale if is_round_wheel else 18 * scale
                label_rect = bounds.adjusted(4 * scale, top_pad, -4 * scale, -22 * scale)
                code_rect = QRectF(
                    bounds.left() + 4 * scale,
                    bounds.bottom() - 22 * scale,
                    bounds.width() - 8 * scale,
                    16 * scale,
                )

            own_name = getattr(self, "_button_names", {}).get(col) or user_action_name(kc)
            override = getattr(self, "_label_overrides", {}).get(kc)
            if override:
                # one line per entry, shortened to fit (narrow buttons would wrap to 4 lines)
                fm = QFontMetricsF(label_font)
                lines = [
                    fm.elidedText(line, Qt.TextElideMode.ElideRight, label_rect.width())
                    for line in override.split("\n")
                ]
                painter.drawText(label_rect, Qt.AlignmentFlag.AlignCenter, "\n".join(lines))
            elif self._model.is_gesture_cell(col):
                # small gesture cell: the action's name on one line, the keys in the footer
                label_font.setPointSizeF(max(6.5, 8.0 * scale))
                painter.setFont(label_font)
                text = own_name or short_button_label(kc).replace("\n", " ").split(" (")[0]
                fm = QFontMetricsF(label_font)
                painter.drawText(label_rect, Qt.AlignmentFlag.AlignCenter,
                                 fm.elidedText(text, Qt.TextElideMode.ElideRight, label_rect.width()))
            elif own_name:
                # the user's own name can be long: wrap it, then smaller text, then cut it
                name = own_name
                while True:
                    fm = QFontMetricsF(label_font)
                    room = max(1, int(label_rect.height() / fm.lineSpacing()))
                    lines = wrap_name(name, fm, label_rect.width(), room)
                    size = label_font.pointSizeF()
                    if " ".join(lines) == name or size <= 6.5 * scale:
                        break
                    label_font.setPointSizeF(max(6.5 * scale, size - 0.5 * scale))
                painter.setFont(label_font)
                painter.drawText(label_rect, Qt.AlignmentFlag.AlignCenter, "\n".join(lines))
            else:
                painter.drawText(
                    label_rect,
                    Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                    short_button_label(kc) if self._show_codes else basic_button_label(kc),
                )

            # On Ploopy A+ scroll wheels (#7 and #8), show configured wheel turning mode too
            if turn_rect is not None and col in self._wheel_turn_labels:
                turn_font = QFont(self.font())
                turn_font.setBold(True)
                turn_font.setPointSizeF(max(6.0, 6.8 * scale))
                painter.setFont(turn_font)
                turn_color = (
                    QColor("#052e16")
                    if is_pressed
                    else (QColor("#38bdf8") if is_dark else QColor("#0369a1"))
                )
                turn_text = self._wheel_turn_labels[col]
                if col in self._turn_below:
                    turn_text, turn_color = f"{INHERITED} {turn_text}", faded(strong, fill)
                    turn_font.setBold(False)
                    painter.setFont(turn_font)
                painter.setPen(turn_color)
                fm = QFontMetricsF(turn_font)
                wide = fm.horizontalAdvance(turn_text)
                if wide > turn_rect.width():  # both directions: smaller text before cutting it
                    turn_font.setPointSizeF(max(5.0, turn_font.pointSizeF() * turn_rect.width() / wide))
                    painter.setFont(turn_font)
                    fm = QFontMetricsF(turn_font)
                    turn_text = fm.elidedText(turn_text, Qt.TextElideMode.ElideRight, turn_rect.width())
                painter.drawText(turn_rect, Qt.AlignmentFlag.AlignCenter, turn_text)

            if not self._show_codes:
                continue
            # Small QMK keycode footer
            code_font = QFont("monospace")
            code_font.setPointSizeF(max(5.5, (5.8 if (is_narrow_top or is_aplus_cheek) else 6.8) * scale))
            painter.setFont(code_font)
            sub_color = QColor(text_color)
            if not inherited:  # that is as faint as it may get
                sub_color.setAlpha(175)
            painter.setPen(sub_color)
            code_txt = format_keycode(stored)
            max_chars = 10 if (is_narrow_top or is_aplus_cheek or is_round_wheel) else 13
            if len(code_txt) > max_chars:
                code_txt = code_txt[: max_chars - 1] + "…"
            painter.drawText(code_rect, Qt.AlignmentFlag.AlignCenter, code_txt)

        self.paint_focus_ring(painter)
        painter.end()

    # ---- keyboard use (PartFocus) -------------------------------------------
    def parts(self) -> Dict[int, QRectF]:
        found = {col: shape.boundingRect() for col, shape in self._hit_shapes.items()}
        if self._ball_clickable and self._ball_geom is not None:
            c, r = self._ball_geom
            found[BALL] = QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r)
        return found

    def first_part(self) -> Optional[int]:
        return self._selected_col if self._selected_col in self._hit_shapes else min(self._hit_shapes, default=None)

    def part_outline(self, part: int) -> QPainterPath:
        if part != BALL:
            return self._hit_shapes[part]
        path = QPainterPath()
        path.addEllipse(self.parts()[BALL])
        return path

    def part_text(self, part: int) -> str:
        if part == BALL:
            return f"Trackball. {self._ball_hint}".strip()
        code = self._below[part] if self.is_inherited(part) else self._keycodes[part]
        first = self._model.gesture_cells_col
        what = f"Gesture {way_name(GESTURE_DIRECTIONS[part - first][2])}" if 0 <= first <= part else f"Button {part + 1}"
        name = (getattr(self, "_button_names", {}).get(part) or user_action_name(code)
                or (getattr(self, "_label_overrides", {}).get(code) or "").replace("\n", " ")
                or ("nothing" if code in (0, 1) else action_label(code)[0]))
        return f"{what}: {name}" + (", selected" if part == self._selected_col else "")

    def choose_part(self, part: int) -> None:
        if part == BALL:
            self.ballClicked.emit()
            return
        self._selected_col = part
        self.update()
        self.buttonSelected.emit(part)

    def part_menu(self, part: int) -> bool:
        if part == BALL:
            return False
        self.choose_part(part)
        self.menuRequested.emit(part, self.mapToGlobal(self._hit_shapes[part].boundingRect().center().toPoint()))
        return True

    def is_inherited(self, col: int) -> bool:
        """This button is transparent on the layer shown, and the picture shows what lies below."""
        return (self._layer > 0 and col < len(self._below) and col < len(self._keycodes)
                and self._keycodes[col] == 0x0001)

    def _draw_sign(self, painter: QPainter, center: QPointF, r: float, color: QColor) -> None:
        font = QFont(self.font())
        font.setPointSizeF(max(6.5, r * 0.95))
        painter.setFont(font)
        painter.setPen(color)
        painter.drawText(QRectF(center.x() - 1.5 * r, center.y() - 1.5 * r, 3 * r, 3 * r),
                         Qt.AlignmentFlag.AlignCenter, INHERITED)

    def _draw_question(self, painter: QPainter, center: QPointF, r: float) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor("#b45309")))
        painter.drawEllipse(center, r, r)
        font = QFont(self.font())
        font.setBold(True)
        font.setPointSizeF(max(6.5, r * 0.85))
        painter.setFont(font)
        painter.setPen(QColor("#ffffff"))
        painter.drawText(QRectF(center.x() - r, center.y() - r, 2 * r, 2 * r), Qt.AlignmentFlag.AlignCenter, "?")

    def _paint_panel_frame(self, painter: QPainter, scale: float, is_dark: bool,
                           outline: QRectF, centre: QRectF) -> None:
        """The gesture panel's background, title and centre tile (the chips are buttons)."""
        painter.setPen(QPen(QColor("#3e4451") if is_dark else QColor("#bcc5d3"), max(1.0, 1.5 * scale)))
        painter.setBrush(QBrush(QColor("#23262c") if is_dark else QColor("#e3e7ee")))
        painter.drawRoundedRect(outline, 24.0 * scale, 24.0 * scale)
        title_font = QFont(self.font())
        title_font.setBold(True)
        title_font.setPointSizeF(max(7.5, 9.5 * scale))
        painter.setFont(title_font)
        text = QColor("#e2e8f0") if is_dark else QColor("#1e293b")
        painter.setPen(text)
        painter.drawText(QRectF(outline.left(), outline.top() + 6 * scale, outline.width(), 20 * scale),
                         Qt.AlignmentFlag.AlignCenter, f"Gestures · Layer {self._layer}")
        # centre: which button starts gestures here
        painter.setPen(QPen(QColor("#4b5363") if is_dark else QColor("#aeb8c7"),
                            max(1.0, 1.0 * scale), Qt.PenStyle.DashLine))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(centre, 14.0 * scale, 14.0 * scale)
        small = QFont(self.font())
        small.setPointSizeF(max(6.0, 7.2 * scale))
        painter.setFont(small)
        sub = QColor(text)
        sub.setAlpha(190)
        painter.setPen(sub)
        painter.drawText(centre.adjusted(4 * scale, 4 * scale, -4 * scale, -4 * scale),
                         Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                         "Hold the gesture button and flick the ball")

    def _hit_test(self, pos: QPointF) -> Optional[int]:
        for col, path in self._hit_shapes.items():
            if path.contains(pos):
                return col
        return None

    def _on_ball(self, pos: QPointF) -> bool:
        if self._ball_geom is None:
            return False
        c, r = self._ball_geom
        dx, dy = pos.x() - c.x(), pos.y() - c.y()
        return dx * dx + dy * dy <= r * r

    def event(self, ev) -> bool:  # noqa: D401
        if ev.type() == QEvent.Type.ToolTip:
            pos = QPointF(ev.pos())
            col = self._hit_test(pos)
            text = ""
            if col is not None and self._tooltip_provider is not None:
                text = self._tooltip_provider(col)
            elif col is None and self._on_ball(pos):
                text = self._ball_hint
            if text:
                QToolTip.showText(ev.globalPos(), text, self)
            else:
                QToolTip.hideText()
                ev.ignore()
            return True
        return super().event(ev)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._press is not None and event.buttons() & Qt.MouseButton.LeftButton:
            col, start = self._press
            if far_enough(start, event.position()):
                self._press = None
                self._drag_button(col)
            return
        hit = self._hit_test(event.position())
        on_ball = hit is None and self._ball_clickable and self._on_ball(event.position())
        self.setCursor(
            Qt.CursorShape.PointingHandCursor if (hit is not None or on_ball) else Qt.CursorShape.ArrowCursor
        )
        if hit != self._hovered_col:
            self._hovered_col = hit
            self.update()

    # ---- drag and drop: an action, or one button onto another --------------
    def _drag_button(self, col: int) -> None:
        code = self._below[col] if self.is_inherited(col) else self._keycodes[col]
        text = getattr(self, "_label_overrides", {}).get(code) or action_label(code)[0]
        drag_label(self, f"#{col + 1} {text}", code if code > 0x0001 else None, col)

    def _takes(self, event, hit: Optional[int]) -> bool:
        cell = dropped_cell(event, self)
        return hit is not None and (cell != hit if cell is not None else dropped_code(event) is not None)

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if dropped_code(event) is not None or dropped_cell(event, self) is not None:
            event.acceptProposedAction()

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        hit = self._hit_test(event.position())
        if hit != self._hovered_col:
            self._hovered_col = hit
            self.update()
        if self._takes(event, hit):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event) -> None:  # noqa: N802
        self._hovered_col = None
        self.update()

    def dropEvent(self, event) -> None:  # noqa: N802
        hit = self._hit_test(event.position())
        cell, code = dropped_cell(event, self), dropped_code(event)
        self._hovered_col = None
        if not self._takes(event, hit):
            event.ignore()
            return
        event.acceptProposedAction()
        if cell is not None:
            self.buttonsSwapped.emit(cell, hit)
        else:
            self.keycodeDropped.emit(hit, code)

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._hovered_col is not None:
            self._hovered_col = None
            self.update()

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        """Right-click, or the menu key for the selected button."""
        if event.reason() != event.Reason.Mouse:
            self.open_part_menu()
            return
        col = self._hit_test(QPointF(event.pos()))
        if col is None:
            return
        self._selected_col = col
        self.update()
        self.buttonSelected.emit(col)
        self.menuRequested.emit(col, self.mapToGlobal(event.pos()))

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self._press = None
        if event.button() == Qt.MouseButton.LeftButton:
            hit = self._hit_test(event.position())
            if hit is not None:
                self._press = (hit, event.position()) if self.movable else None
                self._selected_col = hit
                self.update()
                self.buttonSelected.emit(hit)
            elif self._on_ball(event.position()):
                self.ballClicked.emit()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self._press = None
        super().mouseReleaseEvent(event)


def _blend(base: QColor, overlay: QColor, alpha: float) -> QColor:
    inv = 1.0 - alpha
    return QColor(
        int(base.red() * inv + overlay.red() * alpha),
        int(base.green() * inv + overlay.green() * alpha),
        int(base.blue() * inv + overlay.blue() * alpha),
    )
