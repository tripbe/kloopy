"""The gesture guide's ring (GestureRing): the eight (or four) actions around the pointer, the
long flicks' band, the panel beside it and the messages, in the four styles."""

from __future__ import annotations

import math
import time
from typing import List, Optional, Tuple

from PyQt6.QtCore import (
    QEasingCurve,
    QMargins,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSize,
    QVariantAnimation,
    Qt,
)
from PyQt6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QGuiApplication,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PyQt6.QtWidgets import QWidget

from . import ring_themes
from .custom_channel import GESTURE_NONE
from .devices import GESTURE_ARROWS
from .hud_settings import HudSettings
from .hud_theme import RingTheme, _mix, font_installed, ring_theme
from .hud_platform import make_layer_surface


FADE_MS = 160
NEAR_FADE_MS = 120
TOWARDS_FROM = 0.25      # of the flick distance: below it nothing is announced (no flicker)
TOWARDS_HYSTERESIS = 6.0  # degrees past a slice's border before the announced one changes
TOWARDS_FAINT = 0.7      # opacity of what is only announced (0.5 was too weak on light themes)


# ---------------------------------------------------------------------------
# The ring
# ---------------------------------------------------------------------------


def _wrap_lines(text: str, fm: QFontMetricsF, width: float) -> List[str]:
    """text on lines no wider than `width`: broken between words, inside a word only when
    the word alone is wider."""
    lines: List[str] = []
    line = ""
    for word in text.split():
        joined = f"{line} {word}" if line else word
        if fm.horizontalAdvance(joined) <= width:
            line = joined
            continue
        if line:
            lines.append(line)
        while len(word) > 1 and fm.horizontalAdvance(word) > width:
            cut = len(word) - 1
            while cut > 1 and fm.horizontalAdvance(word[:cut]) > width:
                cut -= 1
            lines.append(word[:cut])
            word = word[cut:]
        line = word
    if line:
        lines.append(line)
    return lines


def firmware_direction(x: float, y: float) -> int:
    """The slice the firmware picks for a movement (pk_gesture_direction, without its
    threshold): 8 x 45 degrees, East first, clockwise on screen; the angle cut to whole
    degrees towards zero as C's (int16_t) cast does."""
    degrees = int(math.degrees(math.atan2(y, x)))  # int() cuts towards zero, like C
    return ((degrees + 360 + 22) % 360) // 45 % 8


def towards_direction(x: float, y: float, threshold: int, previous: int = GESTURE_NONE,
                      four_way: bool = False) -> int:
    """The direction the ball is rolling towards before the gesture would fire: none below
    TOWARDS_FROM of the threshold; the previous one is kept until the ball is
    TOWARDS_HYSTERESIS degrees past the border, so it doesn't flicker there. With the 4-way
    lock the diagonals send nothing in the firmware, so they announce nothing."""
    if math.hypot(x, y) < TOWARDS_FROM * max(1, threshold):
        return GESTURE_NONE
    d = firmware_direction(x, y)
    if 0 <= previous < 8 and d != previous:
        off = abs((math.degrees(math.atan2(y, x)) - 45 * previous + 180) % 360 - 180)
        if off <= 22.5 + TOWARDS_HYSTERESIS:
            d = previous
    if four_way and d % 2:
        return GESTURE_NONE
    return d


FIT_SMALLEST = 0.82  # a name too wide for its box is set up to this much smaller before it is cut


def _fitted(text: str, font: QFont, width: float):
    """(font, text) that fit `width`: the font as it is when the text fits (the usual case,
    so nothing changes then), else a little smaller, and only then cut with "…". Wider fonts
    (Windows' Segoe UI, a stretched font) keep "Prev Desktop" whole that way."""
    fm = QFontMetricsF(font)
    if fm.horizontalAdvance(text) <= width:
        return font, text
    size = font.pointSizeF()
    if size > 0:
        smaller = QFont(font)
        step = size * 0.04
        points = size - step
        while points >= size * FIT_SMALLEST - 1e-6:
            smaller.setPointSizeF(points)
            sfm = QFontMetricsF(smaller)
            if sfm.horizontalAdvance(text) <= width:
                return smaller, text
            points -= step
        smaller.setPointSizeF(size * FIT_SMALLEST)
        return smaller, QFontMetricsF(smaller).elidedText(text, Qt.TextElideMode.ElideRight, width)
    return font, fm.elidedText(text, Qt.TextElideMode.ElideRight, width)


def _lit_fill(t: RingTheme, fired: bool) -> QColor:
    """A lit direction's fill: the highlight, a little lighter for the one that fired."""
    return t.accent.lighter(115) if fired else t.accent


def _outlined_text(p: QPainter, x: float, baseline: float, font: QFont, text: str, fill: QColor,
                   outline: QColor, width: float) -> None:
    """Text with a round outline in `outline` around it, readable on anything (a line crossing
    it, no disc behind it)."""
    path = QPainterPath()
    path.addText(x, baseline, font, text)
    p.setPen(QPen(outline, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(fill)
    p.drawPath(path)


class GestureRing(QWidget):
    """Transparent, click-through ring with the gesture actions. Mode "embedded" (with a
    parent): an ordinary child widget for another window (Kloopy's training), that follows
    the size its layout gives it, centred, and never fades, hides or moves itself."""

    def __init__(self, mode: str, size: int = 360, parent: Optional[QWidget] = None) -> None:
        if mode == "embedded":
            super().__init__(parent)
        else:
            flags = (
                Qt.WindowType.FramelessWindowHint
                | Qt.WindowType.WindowStaysOnTopHint
                | Qt.WindowType.Tool
                | Qt.WindowType.WindowTransparentForInput
                | Qt.WindowType.WindowDoesNotAcceptFocus
            )
            super().__init__(None, flags)
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
            # macOS hides tool windows while their app is inactive, and the guide never is active
            self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)
            self.setWindowTitle("Kloopy gesture guide")
        self.mode = mode
        self.embedded = mode == "embedded"
        self.target = GESTURE_NONE  # set_target: the direction asked for (training)
        # long flicks: an outer band for the directions that have a long action now
        self.long_labels: List[Tuple[str, str]] = []  # per direction, ("", "") = none; [] = no band
        self.long_icons: list = []  # per direction None or (QImage, tint), as `icons`
        self.hot_long = False    # the ball is past where long begins (MOVE is_long)
        self.fired_long = False  # the flash is the long action (END is_long)
        self.labels: List[Tuple[str, str]] = [("", "")] * 8
        self.icons: list = []    # set_icons: per direction None or (QImage, tint)
        self._icon_cache: dict = {}  # _draw_icon's pixmaps
        self.paints = 0          # how often it painted, and the longest paint (for the log)
        self.paint_max = 0.0
        self.four_way = False
        self.title = ""  # the active layer, when gestures are per layer
        self.shown_layer: Optional[int] = None  # shown in the middle ("L1" in its colour)
        self.layer_name = ""              # the name given in Kloopy, under it
        self.vector = (0, 0)
        self.threshold = 40
        self.hot = GESTURE_NONE      # direction it would fire now
        self.fired = GESTURE_NONE    # direction that fired (flash)
        self.toward = GESTURE_NONE   # direction the ball rolls towards, not far enough yet
        self.message = ""            # show_message: only this text in a pill, no ring
        self.hint: Tuple[str, ...] = ()  # set_hint: lines under the centre (learn mode)
        self.opacity = 0.0
        self.max_opacity = 1.0  # HudSettings.opacity
        self._fade = QVariantAnimation(self)
        self._fade.setDuration(FADE_MS)
        self._fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade.valueChanged.connect(self._set_opacity)
        self._fade.finished.connect(self._fade_done)
        # "Only when you get close": the one long field shown, and how far it has faded in
        self._near_dir = GESTURE_NONE
        self._near_alpha = 0.0
        self._near_fade = QVariantAnimation(self)
        self._near_fade.setDuration(NEAR_FADE_MS)
        self._near_fade.setStartValue(0.0)
        self._near_fade.setEndValue(1.0)
        self._near_fade.valueChanged.connect(self._set_near_alpha)
        self.layer = make_layer_surface(self) if mode == "layer-shell" else None
        self.buttons: List[Tuple[str, str, str]] = []  # the button panel beside the ring
        self.picture = None  # or a QPixmap of the trackball (panel as a picture)
        self.buttons_title = ""
        self.panel_left = False  # the panel goes left of the ring near the screen's right edge
        self.ring_size = size
        # the look (HudSettings, through apply_look)
        self.style = "disc"
        self.look = HudSettings()
        self.layer_color: Optional[QColor] = None   # for the theme "layer"
        self.border_color: Optional[QColor] = None  # the layer's colour, when shown as the edge
        self.show_keys = True
        self.text_scale = 1.0
        self.offset = "center"
        self.set_ring_size(size)
        if self.embedded:
            self.opacity = 1.0
            self.setMinimumSize(120, 120)

    # -- state --

    def set_ring_size(self, size: int) -> None:
        if self.embedded:  # the layout decides (resizeEvent)
            self.ring_size = max(1, min(self.width(), self.height())) if self.isVisible() else size
            self.update()
            return
        self.ring_size = size
        self.resize(size + self.panel_width(), size)

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt)
        return QSize(self.ring_size, self.ring_size) if self.embedded else super().sizeHint()

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt)
        if self.embedded:
            self.ring_size = max(1, min(self.width(), self.height()))
        super().resizeEvent(event)

    def set_target(self, direction: int) -> None:
        """The direction asked for (GESTURE_NONE: none): a thick dashed outline around its
        part of the ring, without fill, so it can't be taken for where the ball points (hot,
        fired), also without colour; both show when they meet. Kept by begin() and rest()."""
        if direction != self.target:
            self.target = direction
            self.update()

    def panel_width(self) -> int:
        if self.picture is not None:
            return int(self.ring_size * 0.9)
        return int(self.ring_size * 0.62) if self.buttons else 0

    def ring_x(self) -> int:
        """Where the ring starts in the window (the panel may be on its left)."""
        return self.panel_width() if self.panel_left else 0

    def set_buttons(self, buttons: List[Tuple[str, str, str]], title: str = "", picture=None) -> None:
        """The panel beside the ring: a list of (button, action, keys), or, with `picture`
        (a function (width, height) -> QPixmap), a picture of the trackball."""
        self.buttons, self.buttons_title = list(buttons), title
        self.picture = None
        if picture is not None:
            self.picture = True  # panel_width() now gives the picture's width
            w = self.panel_width() - 24
            self.picture = picture(w, int(self.ring_size * 0.86))
        self.set_ring_size(self.ring_size)
        self.update()

    def apply_look(self, settings: "HudSettings") -> None:
        ring_themes.forget()  # a theme file may have changed with the settings
        self.look = settings
        self.max_opacity = settings.opacity
        self.style = settings.style
        self.show_keys = settings.show_keys
        self.text_scale = settings.text_size / 100
        self.offset = settings.offset
        if not self.isVisible() or self.embedded:  # a ring on screen keeps its size until it closes
            self.set_ring_size(settings.size)
        self.update()

    def theme(self) -> RingTheme:
        return ring_theme(self.look, self.palette(), self.layer_color)

    def _font(self) -> QFont:
        """The widget's font, in the theme's family when it has one that is installed."""
        f = QFont(self.font())
        family = self.theme().font
        if family and font_installed(family):
            f.setFamily(family)
        return f

    def set_layer(self, layer: Optional[int], name: str = "", color: Optional[str] = None) -> None:
        """The active layer for the middle of the ring: "L1", and the name under it. color: the
        layer's, for the theme that takes it."""
        self.shown_layer, self.layer_name = layer, name
        self.layer_color = QColor(color) if color else None
        self.update()

    def set_layer_color(self, color: Optional[str]) -> None:
        """The layer's colour for the ring's edge, or None for no coloured edge."""
        self.border_color = QColor(color) if color else None
        self.update()

    def set_labels(self, labels: List[Tuple[str, str]], four_way: bool, title: str = "") -> None:
        self.labels, self.four_way, self.title = list(labels), four_way, title
        self.update()

    def set_icons(self, icons) -> None:
        """Per direction None or (QImage, tint): tint for a one-colour icon that takes the
        theme's text colour (lit: the lit text's); a program's own icon keeps its colours."""
        self.icons = list(icons)
        self._icon_cache = {}
        self.update()

    def set_long_icons(self, icons) -> None:
        """The outer band's icons per direction, as set_icons."""
        self.long_icons = list(icons)
        self.update()

    def _long_icon_at(self, d: int):
        if self.look.icons == "names" or d >= len(self.long_icons):
            return None
        return self.long_icons[d]

    def _icon_at(self, d: int):
        """The icon to draw for direction d, None for its name (as always with "Names")."""
        if self.look.icons == "names" or d >= len(self.icons):
            return None
        return self.icons[d]

    def _draw_icon(self, p: QPainter, rect: QRectF, entry, color: QColor) -> None:
        """An icon in `rect` (square), drawn from a pixmap made once per size and colour."""
        image, tint = entry
        side = max(1, int(round(min(rect.width(), rect.height()))))
        ratio = max(1.0, self.devicePixelRatioF())
        key = (image.cacheKey(), side, color.rgba() if tint else 0, ratio)
        cache = self._icon_cache
        pm = cache.get(key)
        if pm is None:
            px = max(1, int(round(side * ratio)))
            pm = QPixmap.fromImage(image.scaled(px, px, Qt.AspectRatioMode.KeepAspectRatio,
                                                Qt.TransformationMode.SmoothTransformation))
            pm.setDevicePixelRatio(ratio)
            if tint and not pm.isNull():
                tinted = QPixmap(pm.size())
                tinted.setDevicePixelRatio(pm.devicePixelRatio())
                tinted.fill(Qt.GlobalColor.transparent)
                q = QPainter(tinted)
                q.drawPixmap(0, 0, pm)
                q.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
                q.fillRect(tinted.rect(), color)
                q.end()
                pm = tinted
            if len(cache) > 256:
                cache.clear()
            cache[key] = pm
        p.drawPixmap(QRectF(rect.center().x() - side / 2, rect.center().y() - side / 2, side, side), pm,
                     QRectF(pm.rect()))

    def begin(self, threshold: int) -> None:
        self.vector, self.threshold = (0, 0), max(1, threshold)
        self.hot = self.fired = self.toward = GESTURE_NONE
        self.hot_long = self.fired_long = False
        self._update_near()
        self.update()

    def move_to(self, x: int, y: int, direction: int, is_long: bool = False) -> None:
        self.vector, self.hot, self.hot_long = (x, y), direction, is_long
        self.toward = direction if direction != GESTURE_NONE else towards_direction(
            x, y, self.threshold, self.toward, self.four_way)
        self._update_near()
        self.update()

    def flash(self, direction: int, is_long: bool = False) -> None:
        self.fired, self.hot = direction, direction
        self.fired_long = self.hot_long = is_long
        self._update_near()
        self.update()

    def set_long(self, labels: List[Tuple[str, str]]) -> None:
        """The long flicks' actions per direction for the outer band; [] or all empty: none
        (the ring as before)."""
        labels = list(labels) if any(n for n, _k in labels) else []
        if labels != self.long_labels:
            self.long_labels = labels
            self._update_near()
            self.update()

    def _long_always(self) -> bool:
        """The whole long ring shows: the setting says so, or the ring teaches (the training's
        rings are embedded; learn mode has its line in the middle)."""
        return self.look.long_band != "near" or self.embedded or bool(self.hint)

    def _update_near(self) -> None:
        """"Only when you get close": the field of the lit direction, once the ball has gone far
        enough for the short flick and that direction has a long action; faded in quickly, gone
        at once when the ball comes back or turns."""
        d = self.fired if self.fired != GESTURE_NONE else self.hot
        if d == GESTURE_NONE or d >= len(self.long_labels) or not self.long_labels[d][0] \
                or d not in self.directions():
            d = GESTURE_NONE
        if d == self._near_dir:
            return
        self._near_dir = d
        self._near_fade.stop()
        self._near_alpha = 0.0
        if d != GESTURE_NONE:
            if self.isVisible() and not self.embedded:
                self._near_fade.start()
            else:  # nothing on screen to fade: a picture or a test shows it at once
                self._near_alpha = 1.0

    def _set_near_alpha(self, value) -> None:
        self._near_alpha = float(value)
        self.update()

    LONG_SCALE = 0.76  # with long flicks, the ring of short ones takes this share of the size

    def show_message(self, text: str, center: Optional[QPoint]) -> None:
        """Only `text` in a small pill where the ring would be (after a quick gesture, or a
        layer change). A message already showing is replaced in place: no move, no flicker."""
        if self.isVisible():  # a message, or a ring fading out: replaced where it is
            self.message = text
            self._fade.stop()
            self.opacity = 1.0
            self.update()
            return
        self.message = text
        self.show_at(center)

    def showing_ring(self) -> bool:
        """The ring itself is on screen (open, flashing or fading), not just a message."""
        return self.isVisible() and not self.message

    def clear_message(self) -> None:
        """Gone at once (a new gesture replaces it)."""
        if self.embedded:
            self.message = ""
            self.update()
            return
        if self.message:
            self.message = ""
            self._fade.stop()
            self.opacity = 0.0
            self.hide()

    def set_hint(self, lines: Tuple[str, ...] = ()) -> None:
        """Short lines inside the ring, under its centre ("Learning: …"); () for none."""
        lines = tuple(lines)
        if lines != self.hint:
            self.hint = lines
            self.update()

    def rest(self) -> None:
        """Back to rest between gestures, for a ring that stays open: no path, nothing lit."""
        self.vector, self.hot, self.fired = (0, 0), GESTURE_NONE, GESTURE_NONE
        self.hot_long = self.fired_long = False
        self.update()

    def dim(self, level: float) -> None:
        """Fade to `level` and stay visible (a ring held open that isn't in use)."""
        if not self.isVisible() or self.embedded:
            return
        self._fade.stop()
        self._fade.setStartValue(self.opacity)
        self._fade.setEndValue(level)
        self._fade.start()

    def undim(self) -> None:
        """Full strength again at once."""
        if self.isVisible() and self.opacity < 1.0:
            self._fade.stop()
            self.opacity = 1.0
            self.update()

    # -- showing --

    def show_at(self, center: Optional[QPoint]) -> None:
        if self.embedded:  # its window places it
            self.show()
            self.update()
            return
        screen = QGuiApplication.screenAt(center) if center is not None else None
        screen = screen or QGuiApplication.primaryScreen()
        geo = screen.geometry() if screen else QRect(0, 0, 1920, 1080)
        if center is None or not geo.contains(center):
            center = geo.center()
        w, h = self.width(), self.height()
        size = self.ring_size
        gap = size // 2 + 24  # "above" etc.: the ring's edge clears the pointer
        dx, dy = {"above": (0, -gap), "below": (0, gap), "left": (-gap, 0), "right": (gap, 0)}.get(
            self.offset, (0, 0))
        center = QPoint(center.x() + dx, center.y() + dy)
        # the ring is centred on that point; the panel goes right of it, or left near the edge
        self.panel_left = self.panel_width() > 0 and center.x() + size // 2 + self.panel_width() > geo.right()
        x = max(geo.left(), min(geo.right() - w, center.x() - size // 2 - self.ring_x()))
        y = max(geo.top(), min(geo.bottom() - h, center.y() - h // 2))
        if self.layer is not None:
            self.layer.setProperty("screen", screen)
            self.layer.setProperty("margins", QMargins(x - geo.x(), y - geo.y(), 0, 0))
        elif self.mode in ("window", "xwayland"):
            self.move(x, y)
        self._fade.stop()
        self.opacity = 1.0
        self.show()
        self.update()

    def fade_out(self) -> None:
        if not self.isVisible() or self.embedded:
            return
        self._fade.stop()
        self._fade.setStartValue(self.opacity)
        self._fade.setEndValue(0.0)
        self._fade.start()

    def _set_opacity(self, v) -> None:
        self.opacity = float(v)
        self.update()

    def _fade_done(self) -> None:
        if self.opacity <= 0.01:
            self.hide()
            self.message = ""

    # -- painting --

    def directions(self) -> List[int]:
        return [0, 2, 4, 6] if self.four_way else list(range(8))

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt)
        if self.opacity <= 0.0:
            return
        started = time.perf_counter()
        try:
            if self.message:
                self._paint_message(self._painter())
                return
            if self.long_labels:  # the short ones move in, the long ones get the outer band
                self._paint(self._painter(), ring=False)
                self._paint(self._inner_painter(), panel=False)
                self._paint_long(self._painter())
            else:
                self._paint(self._painter())
            if self.hint:
                self._paint_hint(self._painter())
            if 0 <= self.target < 8:
                self._paint_target(self._inner_painter() if self.long_labels else self._painter())
        finally:
            took = time.perf_counter() - started
            self.paints += 1
            self.paint_max = max(self.paint_max, took)

    def _painter(self) -> QPainter:
        """A painter for one layer of the picture; embedded, the ring sits in the middle."""
        p = QPainter(self)
        if self.embedded:
            p.translate((self.width() - self.ring_size) / 2, (self.height() - self.ring_size) / 2)
        return p

    def _paint_target(self, p: QPainter) -> None:
        """The direction asked for: a thick dashed outline of its part of the ring, no fill."""
        t = self.theme()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setOpacity(self.opacity * self.max_opacity)
        size = self.ring_size
        radius = size / 2 - 2
        c = QPointF(self.ring_x() + size / 2, size / 2)
        half = (45.0 if self.four_way else 22.5) - 2.0
        mid = -45.0 * self.target  # E first, clockwise on screen; Qt counts anticlockwise
        width = max(3.0, size / 70)
        outer = radius - width / 2
        inner = radius * 0.5
        ro = QRectF(c.x() - outer, c.y() - outer, 2 * outer, 2 * outer)
        ri = QRectF(c.x() - inner, c.y() - inner, 2 * inner, 2 * inner)
        path = QPainterPath()
        path.arcMoveTo(ro, mid - half)
        path.arcTo(ro, mid - half, 2 * half)
        path.arcTo(ri, mid + half, -2 * half)
        path.closeSubpath()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(t.back, width + 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                      Qt.PenJoinStyle.RoundJoin))
        p.drawPath(path)  # a halo, so the dashes read on any fill
        p.setPen(QPen(t.text, width, Qt.PenStyle.DashLine, Qt.PenCapStyle.RoundCap,
                      Qt.PenJoinStyle.RoundJoin))
        p.drawPath(path)
        p.end()

    def _inner_painter(self) -> QPainter:
        """A painter that draws the ring of short flicks smaller, inside the long ones' band."""
        p = self._painter()
        c = QPointF(self.ring_x() + self.ring_size / 2, self.ring_size / 2)
        p.translate(c)
        p.scale(self.LONG_SCALE, self.LONG_SCALE)
        p.translate(-c)
        return p

    def _paint_long(self, p: QPainter) -> None:
        """The outer band: one field per direction with a long action, its name in it, lit
        while the ball is past where long begins (the band's inner edge, drawn dashed)."""
        t = self.theme()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setOpacity(self.opacity * self.max_opacity)
        size = self.ring_size
        radius = size / 2 - 2
        c = QPointF(self.ring_x() + size / 2, size / 2)
        inner = radius * self.LONG_SCALE + 3
        dirs = self.directions()
        sweep = 360 / len(dirs) - 4
        outer_rect = QRectF(c.x() - radius, c.y() - radius, radius * 2, radius * 2)
        inner_rect = QRectF(c.x() - inner, c.y() - inner, inner * 2, inner * 2)
        near = not self._long_always()
        if near and (self._near_dir == GESTURE_NONE or self._near_alpha <= 0):
            p.end()  # nothing yet; the short flicks' ring keeps its size and place
            return
        p.setPen(QPen(t.faded(120), max(1.5, size / 220), Qt.PenStyle.DashLine))
        p.setBrush(Qt.BrushStyle.NoBrush)
        line_r = inner - 2
        if near:  # only the piece at the field: how much further to go
            p.setOpacity(self.opacity * self.max_opacity * self._near_alpha)
            line_rect = QRectF(c.x() - line_r, c.y() - line_r, line_r * 2, line_r * 2)
            arc = QPainterPath()
            arc.arcMoveTo(line_rect, -45 * self._near_dir - sweep / 2)
            arc.arcTo(line_rect, -45 * self._near_dir - sweep / 2, sweep)
            p.drawPath(arc)
        else:
            p.drawEllipse(c, line_r, line_r)  # where long begins
        font = self._font()
        font.setPointSizeF(max(7.0, size / 46) * min(self.text_scale, 1.2))
        font.setBold(True)
        fm = QFontMetricsF(font)
        p.setFont(font)
        for d in dirs:
            name = self.long_labels[d][0] if d < len(self.long_labels) else ""
            if not name or near and d != self._near_dir:
                continue
            start = -45 * d - sweep / 2
            path = QPainterPath()
            path.arcMoveTo(inner_rect, start)
            path.arcTo(outer_rect, start, sweep)
            path.arcTo(inner_rect, start + sweep, -sweep)
            path.closeSubpath()
            fired = d == self.fired and self.fired_long
            lit = fired or (d == self.hot and self.hot_long)
            p.setPen(t.edge_pen(t.faded(70), max(1.2, size / 300)))
            p.setBrush(_lit_fill(t, fired) if lit else t.box_fill(t.fill(10)))
            p.drawPath(path)
            angle = math.radians(45 * d)
            mid = (radius + inner) / 2
            pt = c + QPointF(math.cos(angle), math.sin(angle)) * mid
            # along the band, upright: at the sides it reads downwards (E) or upwards (W)
            width = math.radians(sweep) * mid * 0.92
            turn = (45 * d + 90) % 360
            if 90 < turn < 270:
                turn = (turn + 180) % 360
            color = t.on_accent if lit else t.text
            icon = self._long_icon_at(d)
            if icon is not None:  # upright, in the band; with "Icons and names" before the name
                side = min((radius - inner) * 0.72, width * 0.8)
                text = "" if self.look.icons == "icons" else fm.elidedText(
                    name, Qt.TextElideMode.ElideRight, max(0.0, width - side - 4))
                text_w = fm.horizontalAdvance(text) if text else 0.0
                total = side + (4 + text_w if text else 0.0)
                along = math.radians(turn)
                at = pt + QPointF(math.cos(along), math.sin(along)) * (-total / 2 + side / 2)
                self._draw_icon(p, QRectF(at.x() - side / 2, at.y() - side / 2, side, side), icon, color)
                if text:
                    p.save()
                    p.translate(pt)
                    p.rotate(turn)
                    p.setPen(color)
                    p.drawText(QRectF(-total / 2 + side + 4, -fm.height() / 2, text_w + 1, fm.height()),
                               int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), text)
                    p.restore()
                continue
            text = fm.elidedText(name, Qt.TextElideMode.ElideRight, width)
            p.save()
            p.translate(pt)
            p.rotate(turn)
            p.setPen(color)
            p.drawText(QRectF(-width / 2, -fm.height() / 2, width, fm.height()),
                       int(Qt.AlignmentFlag.AlignCenter), text)
            p.restore()
        p.end()

    def _paint(self, p: QPainter, panel: bool = True, ring: bool = True) -> None:
        t = self.theme()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setOpacity(self.opacity * self.max_opacity)
        size = self.ring_size
        c = QPointF(self.ring_x() + size / 2, size / 2)
        radius = size / 2 - 2
        if not panel:
            pass
        elif self.picture is not None:
            self._paint_picture(p, size, t)
        elif self.buttons:
            self._paint_buttons(p, size, t)
        if not ring:
            p.end()
            return

        if self.style == "minimal":
            self._paint_minimal(p, c, size, t)
            p.end()
            return
        if self.style == "pie":
            self._paint_pie(p, c, size, radius, t)
            p.end()
            return
        if self.style == "disc":
            p.setPen(t.edge_pen(None, 2) if self.border_color is None else QPen(Qt.PenStyle.NoPen))
            p.setBrush(t.disc_fill())
            p.drawEllipse(c, radius, radius)
        if self.border_color is not None and self.style == "disc":  # the layer's colour as the edge
            width = max(3.0, size / 80)
            p.setPen(QPen(self.border_color, width))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(c, radius - width / 2, radius - width / 2)

        # threshold circle and the ball's path so far
        scale = (radius * 0.30) / self.threshold
        if self.style == "disc":  # "labels only": no circles at all
            p.setPen(QPen(t.faded(50), 1.5, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(c, self.threshold * scale, self.threshold * scale)
        full_name, faint = self._centre_name()
        if self.shown_layer is None and self.title and not full_name:
            title_font = self._font()
            title_font.setPointSizeF(max(7.0, size / 44))
            p.setFont(title_font)
            p.setPen(t.soft)
            p.drawText(QRectF(c.x() - radius * 0.4, c.y() + radius * 0.34, radius * 0.8, radius * 0.16),
                       Qt.AlignmentFlag.AlignCenter, self.title)
        self._paint_ball_path(p, c, scale, radius * 0.42, t)
        # in the middle, over the line: the highlighted action's full name, else the layer
        centre_name = None
        if full_name:  # the area the eight boxes leave free, above a learn line if there is one
            bottom = c.y() + (radius * 0.30 if self.hint else size * 0.17)
            top = c.y() - size * 0.17
            centre_name = QRectF(c.x() - size * 0.18, top, size * 0.36, bottom - top)
        elif self.shown_layer is not None:
            self._paint_layer_badge(p, c, size, radius, t)

        name_font = self._font()
        name_font.setPointSizeF(max(8.0, size / 36) * self.text_scale)
        name_font.setBold(True)
        keys_font = self._font()
        keys_font.setPointSizeF(max(7.0, size / 48) * self.text_scale)
        # the boxes keep their place and size (bigger ones would overlap): larger text is
        # shortened with "…" where it doesn't fit; for more room, make the ring bigger
        box_w, box_h = size * 0.30, size * 0.105
        for d in self.directions():
            name, keys = self.labels[d] if d < len(self.labels) else ("", "")
            angle = math.radians(45 * d)  # 0 = east, clockwise on screen
            pt = c + QPointF(math.cos(angle), math.sin(angle)) * (radius * 0.70)
            box = QRectF(pt.x() - box_w / 2, pt.y() - box_h / 2, box_w, box_h)
            icon = self._icon_at(d)
            if icon is not None and self.look.icons == "icons":  # a square for the icon alone
                side = box_h * 1.3
                box = QRectF(pt.x() - side / 2, pt.y() - side / 2, side, side)
            if d in (self.fired, self.hot):
                fill, text = _lit_fill(t, d == self.fired), t.on_accent
            elif self.style == "labels":  # no disc behind: each label carries its own dark box
                fill = t.box_fill(t.fill(10))
                text = t.text if name else t.faint
            else:
                # a tint over the disc; on a see-through disc a fill of their own, as "Labels only"
                fill = t.box_fill(t.fill(10) if t.see_through else t.faded(28))
                text = t.text if name else t.faint
            line = (self.border_color or t.edge) if self.style == "labels" else None
            edge = t.pen(line, max(1.5, size / 180))
            p.setPen(edge)  # "labels only": the layer colour goes on the boxes' edges
            p.setBrush(fill)
            corner = t.rounded(box_h, 1 / 3)
            p.drawRoundedRect(box, corner, corner)
            if icon is not None and self.look.icons == "icons":
                self._draw_icon(p, box.adjusted(box_h * 0.2, box_h * 0.2, -box_h * 0.2, -box_h * 0.2), icon, text)
                continue
            if icon is not None:  # "Icons and names": the icon above, the name under it at full width
                side = box_h * 0.44
                self._draw_icon(p, QRectF(box.center().x() - side / 2, box.top() + box_h * 0.08, side, side),
                                icon, text)
                p.setPen(text)
                font, shown = _fitted(name or "—", name_font, box.width() - 8)
                p.setFont(font)
                p.drawText(box.adjusted(4, side + box_h * 0.06, -4, -1), Qt.AlignmentFlag.AlignCenter, shown)
                continue
            name_f, name = _fitted(name, name_font, box.width() - 8) if name else (name_font, name)
            keys_f, keys = _fitted(keys, keys_font, box.width() - 8) if keys else (keys_font, keys)
            p.setPen(text)
            if keys and self.show_keys:
                p.setFont(name_f)
                p.drawText(box.adjusted(4, 2, -4, -box_h * 0.42), Qt.AlignmentFlag.AlignCenter, name)
                p.setFont(keys_f)
                p.drawText(box.adjusted(4, box_h * 0.52, -4, -2), Qt.AlignmentFlag.AlignCenter, keys)
            else:
                p.setFont(name_f)
                p.drawText(box.adjusted(4, 2, -4, -2), Qt.AlignmentFlag.AlignCenter, name or "—")
        if centre_name is not None:
            self._paint_centre_name(p, centre_name, full_name, size, t, faint=faint)
        p.end()

    def _paint_ball_path(self, p: QPainter, c: QPointF, scale: float, max_len: float, t: RingTheme) -> None:
        """How far the ball has moved, as a line with a dot at its end."""
        vx, vy = self.vector
        length = math.hypot(vx, vy)
        if length * scale > max_len:
            vx, vy = vx / length * max_len / scale, vy / length * max_len / scale
        tip = c + QPointF(vx * scale, vy * scale)
        width = 3.0 if t.line_width is None else t.line_width
        p.setPen(QPen(t.line_color, width))
        p.drawLine(c, tip)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(t.line_color)
        dot = 5 + (width - 3) / 2
        p.drawEllipse(tip, dot, dot)

    def _paint_pie(self, p: QPainter, c: QPointF, size: int, radius: float, t: RingTheme) -> None:
        """"Pie slices": the wheel of Kloopy's Gestures page. The ball's path fills the middle; it
        reaches a slice where the gesture would trigger."""
        inner = radius * 0.34
        dirs = self.directions()
        sweep = 360 / len(dirs) - 4  # the desktop shows through the gaps
        outer_rect = QRectF(c.x() - radius, c.y() - radius, radius * 2, radius * 2)
        inner_rect = QRectF(c.x() - inner, c.y() - inner, inner * 2, inner * 2)
        line = t.edge_pen(t.faded(70), max(1.2, size / 300))
        for d in dirs:
            start = -45 * d - sweep / 2  # Qt counts counter-clockwise
            path = QPainterPath()
            path.arcMoveTo(inner_rect, start)
            path.arcTo(outer_rect, start, sweep)
            path.arcTo(inner_rect, start + sweep, -sweep)
            path.closeSubpath()
            name, keys = self.labels[d] if d < len(self.labels) else ("", "")
            lit = d in (self.fired, self.hot)
            p.setPen(line)
            p.setBrush(_lit_fill(t, d == self.fired) if lit else t.box_fill(t.fill(20)))
            p.drawPath(path)
            angle = math.radians(45 * d)
            pt = c + QPointF(math.cos(angle), math.sin(angle)) * (radius * 0.69)
            # a slice is wider across the page than along it only at the sides
            w = size * (0.29 if d in (0, 4) else 0.36 if self.four_way else 0.23)
            box = QRectF(pt.x() - w / 2, pt.y() - size * 0.09, w, size * 0.18)
            color = t.on_accent if lit else t.text if name else t.faint
            icon = self._icon_at(d)
            if icon is not None and self.look.icons == "icons":
                side = size * 0.11
                self._draw_icon(p, QRectF(pt.x() - side / 2, pt.y() - side / 2, side, side), icon, color)
                continue
            if icon is not None:  # "Icons and names": the icon above, the name under it
                side = size * 0.07
                self._draw_icon(p, QRectF(pt.x() - side / 2, pt.y() - size * 0.085, side, side), icon, color)
                box = QRectF(pt.x() - w / 2, pt.y() - size * 0.01, w, size * 0.10)
                self._paint_slice_text(p, box, name or "—", "", size, color)
                continue
            self._paint_slice_text(p, box, name or "—", keys if self.show_keys else "", size, color)
        width = max(3.0, size / 90)
        p.setPen(QPen(self.border_color or t.edge or t.faded(110), width))
        p.setBrush(t.disc_fill(20))
        p.drawEllipse(c, inner - width - 2, inner - width - 2)
        self._paint_ball_path(p, c, inner / self.threshold, inner + radius * 0.06, t)
        full_name, faint = self._centre_name()
        if full_name:  # a box whose corners stay inside the circle in the middle
            hole = inner - width * 1.5 - 2
            box = QRectF(c.x() - hole * 0.83, c.y() - hole * 0.55, hole * 1.66, hole * 1.1)
            self._paint_centre_name(p, box, full_name, size, t, faint=faint)
        elif self.shown_layer is not None:
            self._paint_layer_badge(p, c, size, radius * 0.8, t)

    def _paint_slice_text(self, p: QPainter, box: QRectF, name: str, keys: str, size: int, color: QColor) -> None:
        """An action's name on up to two lines, the shortcut under it."""
        font = self._font()
        font.setPointSizeF(max(8.0, size / 38) * self.text_scale)
        font.setBold(True)
        small = self._font()
        small.setPointSizeF(max(7.0, size / 52) * self.text_scale)
        fm, sfm = QFontMetricsF(font), QFontMetricsF(small)
        lines, words = [name], name.split()
        if fm.horizontalAdvance(name) > box.width() and len(words) > 1:
            cut = min(range(1, len(words)), key=lambda i: max(
                fm.horizontalAdvance(" ".join(words[:i])), fm.horizontalAdvance(" ".join(words[i:]))))
            lines = [" ".join(words[:cut]), " ".join(words[cut:])]
        y = box.center().y() - (fm.height() * len(lines) + (sfm.height() if keys else 0)) / 2
        p.setPen(color)
        for text, f, m in [(x, font, fm) for x in lines] + ([(keys, small, sfm)] if keys else []):
            p.setFont(f)
            p.drawText(QRectF(box.left(), y, box.width(), m.height()), Qt.AlignmentFlag.AlignCenter,
                       m.elidedText(text, Qt.TextElideMode.ElideRight, box.width()))
            y += m.height()

    def _highlighted(self) -> Tuple[int, bool]:
        """The direction that is lit (the flash first) and whether it is the long one."""
        if self.fired != GESTURE_NONE:
            return self.fired, self.fired_long
        return self.hot, self.hot_long

    def _highlighted_name(self) -> str:
        """The lit action's full name, "" when none is lit or it has no action. The long
        action's while the long one is lit."""
        d, is_long = self._highlighted()
        if d == GESTURE_NONE or d not in self.directions():
            return ""
        if is_long and d < len(self.long_labels) and self.long_labels[d][0]:
            return self.long_labels[d][0]
        return self.labels[d][0] if d < len(self.labels) else ""

    def _toward_shown(self) -> int:
        """The direction announced before the threshold ("towards"), GESTURE_NONE if none:
        only while nothing is lit, and only a direction with an action."""
        if self.look.centre_name != "towards" or self._highlighted()[0] != GESTURE_NONE:
            return GESTURE_NONE
        d = self.toward
        if d == GESTURE_NONE or d not in self.directions() or d >= len(self.labels) or not self.labels[d][0]:
            return GESTURE_NONE
        return d

    def _centre_name(self) -> Tuple[str, bool]:
        """What goes in the middle instead of the layer: (name, faint); ("", False) for the
        layer. "Minimal" shows the name itself, big, so there it is always the layer's turn."""
        if self.style == "minimal" or self.look.centre_name == "off":
            return "", False
        name = self._highlighted_name()
        if name:
            return name, False
        d = self._toward_shown()
        return (self.labels[d][0], True) if d != GESTURE_NONE else ("", False)

    def _fit_centre_name(self, name: str, width: float, height: float, size: int
                         ) -> Tuple[QFont, List[str]]:
        """The font and lines for `name` in width x height: smaller letters for a long name,
        and "…" only when it doesn't fit even then."""
        font = self._font()
        font.setBold(True)
        points = max(9.0, size / 30) * self.text_scale
        smallest = min(points, 7.0)
        while True:
            font.setPointSizeF(points)
            fm = QFontMetricsF(font)
            lines = _wrap_lines(name, fm, width)
            room = max(1, int(height // fm.height()))
            if len(lines) <= room:
                return font, lines
            if points <= smallest:
                rest = " ".join(lines[room - 1:])
                return font, lines[:room - 1] + [fm.elidedText(rest, Qt.TextElideMode.ElideRight, width)]
            points = max(smallest, points - 0.5)

    def _paint_centre_name(self, p: QPainter, box: QRectF, name: str, size: int, t: RingTheme,
                           faint: bool = False) -> None:
        """The highlighted action's full name in the middle of the ring, where the layer
        otherwise is; the layer moves to a small line above it. faint: only announced (the
        ball rolls towards it), the name drawn fainter."""
        outline = max(2.5, size / 130)
        inside = box.adjusted(outline, outline, -outline, -outline)
        tag = self.title
        if self.shown_layer is not None:
            tag = f"L{self.shown_layer}" + (f" · {self.layer_name}" if self.layer_name else "")
        small = self._font()
        small.setPointSizeF(max(7.0, size / 52) * min(self.text_scale, 1.1))
        sfm = QFontMetricsF(small)
        tag_h = sfm.height() if tag and inside.height() >= sfm.height() * 2 else 0.0
        font, lines = self._fit_centre_name(name, inside.width(), inside.height() - tag_h, size)
        fm = QFontMetricsF(font)
        rows = [(line, font, fm, t.text, faint) for line in lines]
        if tag_h:
            rows.insert(0, (sfm.elidedText(tag, Qt.TextElideMode.ElideRight, inside.width()),
                            small, sfm, self._layer_text_color(t), False))
        y = inside.center().y() - (tag_h + fm.height() * len(lines)) / 2
        full = p.opacity()
        for text, f, m, color, dim in rows:
            p.setOpacity(full * TOWARDS_FAINT if dim else full)
            # outlined: readable where the direction line crosses it
            _outlined_text(p, box.center().x() - m.horizontalAdvance(text) / 2, y + m.ascent(), f, text,
                           color, t.back, outline)
            y += m.height()
        p.setOpacity(full)

    def _layer_text_color(self, t: RingTheme) -> QColor:
        """"L3" and its name in the layer's colour, also without the coloured edge
        (layer_border is about the edge; this says which layer is active)."""
        color = self.border_color if self.border_color is not None else self.layer_color
        return t.readable(color) if color is not None else t.soft

    def _paint_message(self, p: QPainter) -> None:
        t = self.theme()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setOpacity(self.opacity * self.max_opacity)
        size = self.ring_size
        c = QPointF(self.ring_x() + size / 2, size / 2)
        font = self._font()
        font.setPointSizeF(max(10.0, size / 26) * self.text_scale)
        font.setBold(True)
        fm = QFontMetricsF(font)
        first, _, more = self.message.partition("\n")  # a second line, smaller (the wheels' knobs)
        text = fm.elidedText(first, Qt.TextElideMode.ElideRight, size * 0.95)
        w, h = fm.horizontalAdvance(text) + fm.height() * 1.4, fm.height() * 1.8
        small = QFont(font)
        small.setBold(False)
        small.setPointSizeF(font.pointSizeF() * 0.85)
        sfm = QFontMetricsF(small)
        more = sfm.elidedText(more, Qt.TextElideMode.ElideRight, size * 0.95) if more else ""
        if more:
            w = max(w, sfm.horizontalAdvance(more) + fm.height() * 1.4)
            h += sfm.height()
        box = QRectF(c.x() - w / 2, c.y() - h / 2, w, h)
        # without a layer colour a thin outline, so a light pill shows on a light window too
        p.setPen(QPen(self.border_color, max(2.0, size / 120)) if self.border_color is not None
                 else QPen(t.edge or t.faded(90), 1.5))
        p.setBrush(t.panel_fill())
        p.drawRoundedRect(box, h / 2, h / 2)
        p.setPen(t.text)
        p.setFont(font)
        if not more:
            p.drawText(box, int(Qt.AlignmentFlag.AlignCenter), text)
        else:
            top = box.top() + (h - fm.height() - sfm.height()) / 2
            p.drawText(QRectF(box.left(), top, w, fm.height()), int(Qt.AlignmentFlag.AlignCenter), text)
            p.setFont(small)
            p.drawText(QRectF(box.left(), top + fm.height(), w, sfm.height()), int(Qt.AlignmentFlag.AlignCenter), more)
        p.end()

    def _paint_hint(self, p: QPainter) -> None:
        t = self.theme()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setOpacity(self.opacity * self.max_opacity)
        size = self.ring_size
        radius = size / 2 - 2
        c = QPointF(self.ring_x() + size / 2, size / 2)
        font = self._font()
        font.setPointSizeF(max(7.0, size / 46) * min(self.text_scale, 1.2))
        fm = QFontMetricsF(font)
        y = c.y() + radius * 0.34
        for line in self.hint:
            text = fm.elidedText(line, Qt.TextElideMode.ElideRight, radius * 1.25)
            # outlined, like the layer name: readable on anything
            _outlined_text(p, c.x() - fm.horizontalAdvance(text) / 2, y + fm.ascent(), font, text,
                           t.accent, t.back, max(2.5, size / 130))
            y += fm.height()
        p.end()

    def _paint_layer_badge(self, p: QPainter, c: QPointF, size: int, radius: float, t: RingTheme) -> None:
        scale = min(self.text_scale, 1.1) if self.style == "pie" else self.text_scale  # stays in the middle
        font = self._font()
        font.setPointSizeF(max(9.0, size / 15) * scale)
        font.setBold(True)
        fm = QFontMetricsF(font)
        h = fm.height()
        text = f"L{self.shown_layer}"
        # an outline keeps it readable where the direction line crosses it
        _outlined_text(p, c.x() - fm.horizontalAdvance(text) / 2, c.y() + fm.ascent() / 2 - fm.descent() / 2,
                       font, text, self._layer_text_color(t), t.back, max(3.0, size / 90))
        if self.layer_name:
            small = self._font()
            small.setPointSizeF(max(7.0, size / 44) * scale)
            sfm = QFontMetricsF(small)
            name = sfm.elidedText(self.layer_name, Qt.TextElideMode.ElideRight, radius * 0.64)
            # outlined: readable without a disc behind it
            _outlined_text(p, c.x() - sfm.horizontalAdvance(name) / 2, c.y() + h / 2 + sfm.ascent(), small, name,
                           t.soft, t.back, max(2.5, size / 130))

    def _paint_minimal(self, p: QPainter, c: QPointF, size: int, t: RingTheme) -> None:
        """"Minimal": only what the gesture would do now, big, where the ring would be; nothing
        before the ball has moved past the flick distance."""
        d, is_long = self._highlighted()
        faint = False
        if d == GESTURE_NONE:  # "towards": the box already, fainter, not lit
            d, is_long, faint = self._toward_shown(), False, True
        if d == GESTURE_NONE or d >= len(self.labels) or d not in self.directions():
            return
        if faint:
            p.setOpacity(p.opacity() * TOWARDS_FAINT)
        name, keys = self.labels[d]
        icon = self._icon_at(d)
        if is_long and d < len(self.long_labels) and self.long_labels[d][0]:
            name, keys = self.long_labels[d]
            icon = None  # the icon is the short flick's action
        only_icon = icon is not None and self.look.icons == "icons"
        text = GESTURE_ARROWS[d] if only_icon else f"{GESTURE_ARROWS[d]}  {name or '—'}"
        font = self._font()
        font.setPointSizeF(max(10.0, size / 22) * self.text_scale)
        font.setBold(True)
        keys_font = self._font()
        keys_font.setPointSizeF(max(8.0, size / 36) * self.text_scale)
        fm, kfm = QFontMetricsF(font), QFontMetricsF(keys_font)
        show_keys = bool(keys) and self.show_keys and not only_icon
        icon_side = fm.height() * (1.6 if only_icon else 1.1) if icon is not None else 0.0
        gap = fm.height() * 0.35 if icon is not None else 0.0
        w = min(size - 8.0, max(fm.horizontalAdvance(text) + icon_side + gap,
                                kfm.horizontalAdvance(keys) if show_keys else 0) + 36)
        h = max(fm.height(), icon_side) + (kfm.height() if show_keys else 0) + 20
        box = QRectF(c.x() - w / 2, c.y() - h / 2, w, h)
        fill = _lit_fill(t, True) if d == self.fired else t.box_fill(t.fill(20))
        line = self.border_color or t.edge
        edge = t.pen(line, max(2.0, size / 120))
        p.setPen(edge)
        p.setBrush(fill)
        corner = t.rounded(h, 1 / 3)
        p.drawRoundedRect(box, corner, corner)
        if self.shown_layer is not None:  # a small tag with the layer above the label
            tag_font = self._font()
            tag_font.setPointSizeF(max(7.0, size / 40) * self.text_scale)
            tag_font.setBold(True)
            p.setFont(tag_font)
            p.setPen(self._layer_text_color(t))
            tag = f"L{self.shown_layer}" + (f" · {self.layer_name}" if self.layer_name else "")
            tfm = QFontMetricsF(tag_font)
            p.drawText(QRectF(box.left(), box.top() - tfm.height() - 4, box.width(), tfm.height()),
                       Qt.AlignmentFlag.AlignCenter, tfm.elidedText(tag, Qt.TextElideMode.ElideRight, box.width()))
        text_color = t.on_accent if d == self.fired else t.text
        p.setPen(text_color)
        p.setFont(font)
        top = box.adjusted(10, 8, -10, -(kfm.height() + 8) if show_keys else -8)
        if icon is not None:  # the arrow, the icon, the name: centred together
            shown = fm.elidedText(text, Qt.TextElideMode.ElideRight, w - 20 - icon_side - gap)
            arrow = GESTURE_ARROWS[d]
            arrow_w = fm.horizontalAdvance(arrow + ("  " if not only_icon else " "))
            rest = shown[len(arrow):].lstrip() if shown.startswith(arrow) else shown
            total = arrow_w + icon_side + (gap + fm.horizontalAdvance(rest) if rest else 0)
            x = top.center().x() - total / 2
            p.drawText(QRectF(x, top.top(), arrow_w, top.height()),
                       int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), arrow)
            x += arrow_w
            self._draw_icon(p, QRectF(x, top.center().y() - icon_side / 2, icon_side, icon_side), icon, text_color)
            if rest:
                p.drawText(QRectF(x + icon_side + gap, top.top(), top.right() - x - icon_side - gap, top.height()),
                           int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), rest)
        else:
            p.drawText(top, Qt.AlignmentFlag.AlignCenter, fm.elidedText(text, Qt.TextElideMode.ElideRight, w - 20))
        if show_keys:
            p.setFont(keys_font)
            p.setPen(text_color if d == self.fired else t.soft)
            p.drawText(QRectF(box.left() + 10, box.bottom() - kfm.height() - 8, w - 20, kfm.height()),
                       Qt.AlignmentFlag.AlignCenter, kfm.elidedText(keys, Qt.TextElideMode.ElideRight, w - 20))

    def _paint_picture(self, p: QPainter, size: int, t: RingTheme) -> None:
        """The trackball's picture beside the ring, on the same panel as the list."""
        pw = self.panel_width()
        x0 = 0 if self.panel_left else size
        panel = QRectF(x0 + 6, 4, pw - 12, size - 8)
        p.setPen(t.edge_pen(None, 2))
        p.setBrush(t.panel_fill(10))
        p.drawRoundedRect(panel, 14, 14)
        if self.buttons_title:
            head = self._font()
            head.setPointSizeF(max(7.0, size / 46) * self.text_scale)
            head.setBold(True)
            p.setFont(head)
            p.setPen(t.soft)
            p.drawText(QRectF(panel.left() + 12, panel.top() + 2, panel.width() - 24, size * 0.07),
                       Qt.AlignmentFlag.AlignVCenter, self.buttons_title)
        pm = self.picture
        top = panel.top() + size * 0.07
        p.drawPixmap(int(panel.left() + (panel.width() - pm.width() / pm.devicePixelRatio()) / 2),
                     int(top), pm)

    def _paint_buttons(self, p: QPainter, size: int, t: RingTheme) -> None:
        """The layer's button actions in a panel beside the ring."""
        pw = self.panel_width()
        x0 = 0 if self.panel_left else size
        n = len(self.buttons)
        row_h = min(size * 0.11, (size * 0.86) / max(1, n + 1))
        height = row_h * (n + 1) + 12
        top = (size - height) / 2
        panel = QRectF(x0 + 6, top, pw - 12, height)
        p.setPen(t.edge_pen(None, 2))
        p.setBrush(t.panel_fill())
        p.drawRoundedRect(panel, 14, 14)
        head = self._font()
        head.setPointSizeF(max(7.0, size / 46) * self.text_scale)
        head.setBold(True)
        small = self._font()
        small.setPointSizeF(max(6.5, size / 52) * self.text_scale)
        bold = self._font()
        bold.setPointSizeF(max(7.0, size / 44) * self.text_scale)
        bold.setBold(True)
        inner = panel.adjusted(12, 6, -12, -6)
        p.setFont(head)
        p.setPen(t.soft)
        p.drawText(QRectF(inner.left(), inner.top(), inner.width(), row_h), Qt.AlignmentFlag.AlignVCenter,
                   f"Buttons · {self.buttons_title}" if self.buttons_title else "Buttons")
        name_w = inner.width() * 0.42
        for i, (button, action, keys) in enumerate(self.buttons):
            y = inner.top() + row_h * (i + 1)
            p.setFont(small)
            p.setPen(_mix(t.text, t.back, 0.3))
            fm = QFontMetricsF(small)
            p.drawText(QRectF(inner.left(), y, name_w - 6, row_h), Qt.AlignmentFlag.AlignVCenter,
                       fm.elidedText(button, Qt.TextElideMode.ElideRight, name_w - 6))
            p.setFont(bold)
            p.setPen(t.text if action else t.faint)
            text = action or "—"
            if keys and keys != "Switch layer" and self.show_keys:
                text = f"{text} ({keys})" if action else keys
            fm = QFontMetricsF(bold)
            w = inner.width() - name_w
            p.drawText(QRectF(inner.left() + name_w, y, w, row_h), Qt.AlignmentFlag.AlignVCenter,
                       fm.elidedText(text, Qt.TextElideMode.ElideRight, w))
