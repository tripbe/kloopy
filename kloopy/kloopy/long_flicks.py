"""Short and long flicks, tried out in the training before any firmware can do them.

The firmware sees a flick only up to twice the flick distance. For the test that setting is raised to its highest
value, without storing it, and Kloopy measures by itself: how far the ball went, which way, and whether that was
short or long. Where short ends is learned from the flicks so far, for the same DPI. Distances are in sensor counts.
"""

from __future__ import annotations

import math
from typing import List, Optional, Sequence, Tuple

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QWidget

THRESHOLD = 240  # the highest flick distance that can be set
FARTHEST = 2 * THRESHOLD  # PK_GESTURE_TRAVEL_CAP
STILL_S = 0.12  # without movement for this long: the flick is over
AGAIN_S = 0.25  # movement after this is a new one, though the firmware may still count on
ENOUGH = 3  # flicks of each kind before the limit is learned

Sample = Tuple[bool, float]  # a long one was asked for, how far it went


class Stroke:
    """One flick at a time, from the firmware's positions."""

    def __init__(self) -> None:
        self.open = False
        self._from = self._last = self._peak = (0, 0)
        self._moved_at = self._over_at = -1000.0

    def start(self) -> None:
        """The firmware counts from zero again."""
        self.open, self._from, self._last, self._peak = False, (0, 0), (0, 0), (0, 0)
        self._over_at = -1000.0

    def move(self, x: int, y: int, now: float) -> bool:
        """False: what is left of the flick that is over."""
        if not self.open:
            if now - self._over_at < AGAIN_S:
                self._last, self._over_at = (x, y), now
                return False
            self.open, self._from, self._peak = True, self._last, (0, 0)
        self._last, self._moved_at = (x, y), now
        here = self.vector
        if math.hypot(*here) >= math.hypot(*self._peak):
            self._peak = here
        return True

    @property
    def vector(self) -> Tuple[int, int]:
        return self._last[0] - self._from[0], self._last[1] - self._from[1]

    def rests(self, now: float) -> bool:
        return self.open and now - self._moved_at >= STILL_S

    def finish(self, now: float) -> Tuple[float, float]:
        """The farthest point, and from now on the flick is over."""
        self.open, self._over_at = False, now
        return self._peak


def direction(x: float, y: float, four_way: bool) -> int:
    """0 is right, then clockwise on the screen, as in the firmware."""
    step = 90 if four_way else 45
    return int((math.degrees(math.atan2(y, x)) + 360 + step / 2) % 360 // step) * (step // 45)


def samples(runs: Sequence[dict], dpi: int) -> List[Sample]:
    """The flicks of earlier rounds with this DPI."""
    found = []
    for run in runs:
        flicks = run.get("flicks")
        if run.get("dpi") != dpi or not isinstance(flicks, list):
            continue
        for f in flicks:
            if isinstance(f, list) and len(f) == 2 and all(isinstance(v, (int, float)) for v in f):
                found.append((bool(f[0]), float(f[1])))
    return found


def best_limit(flicks: Sequence[Sample], shortest: float) -> Optional[Tuple[float, int]]:
    """The limit with the fewest flicks on the wrong side, in the middle of the gap, and how many those are.
    None: too few to say."""
    longs = sum(1 for is_long, _d in flicks if is_long)
    if min(longs, len(flicks) - longs) < ENOUGH:
        return None
    at = sorted({d for _l, d in flicks})
    best = None
    for low, high in zip(at, at[1:]):
        limit = (low + high) / 2
        wrong = sum(is_long != (d >= limit) for is_long, d in flicks)
        if best is None or (wrong, low - high) < best[0]:
            best = ((wrong, low - high), limit)
    if best is None:
        return None
    limit = max(1.5 * shortest, min(0.75 * FARTHEST, best[1]))
    return limit, sum(is_long != (d >= limit) for is_long, d in flicks)


def first_limit(shortest: float) -> float:
    return min(0.75 * FARTHEST, max(150.0, 3 * shortest))


def verdict(flicks: Sequence[Sample], shortest: float) -> str:
    found = best_limit(flicks, shortest)
    if found is None:
        return "A few more rounds will show where short should end."
    limit, wrong = found
    right = round(100 * (len(flicks) - wrong) / len(flicks))
    return f"All {len(flicks)} flicks: {right} % can be told apart, with the limit at {limit:.0f}"


class TwoRings(QWidget):
    """Short flicks end in the inner ring, long ones in the outer."""

    PARTS = (0.22, 0.60, 1.0)  # of the radius: nothing yet, short, long

    def __init__(self) -> None:
        super().__init__()
        self.setMinimumSize(240, 240)
        self.four_way = False
        self.shortest, self.limit = 40.0, 150.0
        self.target: Optional[Tuple[int, bool]] = None  # direction, long?
        self.vector: Tuple[float, float] = (0, 0)
        self.fired: Optional[Tuple[int, bool]] = None

    def set_target(self, way: int, is_long: bool) -> None:
        self.target, self.fired, self.vector = (way, is_long), None, (0, 0)
        self.update()

    def rest(self) -> None:
        self.vector, self.fired = (0, 0), None
        self.update()

    def move_to(self, x: float, y: float) -> None:
        self.vector, self.fired = (x, y), None
        self.update()

    def flash(self, way: int, is_long: bool) -> None:
        self.fired = (way, is_long)
        self.update()

    def part(self, x: float, y: float) -> Optional[Tuple[int, bool]]:
        far = math.hypot(x, y)
        return None if far < self.shortest else (direction(x, y, self.four_way), far >= self.limit)

    def _radius(self, far: float) -> float:
        """0…1: where a distance is drawn."""
        a, b, c = self.PARTS
        if far < self.shortest:
            return a * far / self.shortest
        if far < self.limit:
            return a + (b - a) * (far - self.shortest) / (self.limit - self.shortest)
        return b + (c - b) * min(1.0, (far - self.limit) / (FARTHEST - self.limit))

    def _wedge(self, center: QPointF, radius: float, way: int, is_long: bool) -> QPainterPath:
        inner, outer = (self.PARTS[1], self.PARTS[2]) if is_long else self.PARTS[:2]
        half = (45 if self.four_way else 22.5) - 1.5
        big, small = radius * outer - 2, radius * inner + 2
        ro = QRectF(center.x() - big, center.y() - big, 2 * big, 2 * big)
        ri = QRectF(center.x() - small, center.y() - small, 2 * small, 2 * small)
        path = QPainterPath()
        path.arcMoveTo(ro, -45 * way - half)
        path.arcTo(ro, -45 * way - half, 2 * half)
        path.arcTo(ri, -45 * way + half, -2 * half)
        path.closeSubpath()
        return path

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.palette()
        ink, accent = pal.windowText().color(), pal.highlight().color()
        center, radius = QPointF(self.width() / 2, self.height() / 2), min(self.width(), self.height()) / 2 - 2
        lit = self.fired or self.part(*self.vector)
        soft = QColor(ink)
        soft.setAlpha(90)
        for is_long in (True, False):
            for way in range(0, 8, 2 if self.four_way else 1):
                p.setPen(QPen(soft, 1))
                p.setBrush(accent if lit == (way, is_long) else pal.base().color())
                p.drawPath(self._wedge(center, radius, way, is_long))
        if self.target is not None:  # by its outline, not only by colour
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(ink, max(3.0, radius / 40), Qt.PenStyle.DashLine, Qt.PenCapStyle.RoundCap))
            p.drawPath(self._wedge(center, radius, *self.target))
        far = math.hypot(*self.vector)
        at = center
        if far > 0:
            at = center + QPointF(*self.vector) / far * self._radius(far) * radius
            p.setPen(QPen(ink, 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(center, at)
        p.setPen(QPen(pal.base().color(), 1.5))
        p.setBrush(ink)
        p.drawEllipse(at, 6, 6)
        p.end()
