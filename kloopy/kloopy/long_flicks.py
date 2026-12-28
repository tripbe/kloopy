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


GOOD = 0.90  # so many have to be told apart, or it would be annoying in daily use
LEAST = 40  # flicks before anything is said
LATEST = 200  # flicks that count
FOLDS = 10


def told_apart(flicks: Sequence[Sample], shortest: float) -> Optional[int]:
    """How many land on the right side of a limit that was learned from the others: judged by a limit learned from
    themselves they would look better than they are."""
    right = 0
    for fold in range(FOLDS):
        found = best_limit([f for i, f in enumerate(flicks) if i % FOLDS != fold], shortest)
        if found is None:
            return None
        right += sum(is_long == (d >= found[0]) for i, (is_long, d) in enumerate(flicks) if i % FOLDS == fold)
    return right


def surely(right: int, count: int) -> Tuple[float, float]:
    """Between which shares the true one lies, with 95 % certainty (Wilson)."""
    z, p = 1.96, right / count
    mid, half = p + z * z / (2 * count), z * math.sqrt(p * (1 - p) / count + z * z / (4 * count * count))
    return (mid - half) / (1 + z * z / count), (mid + half) / (1 + z * z / count)


def verdict(flicks: Sequence[Sample], shortest: float) -> Tuple[str, str]:
    """Can it work? In a few words, and why."""
    flicks = flicks[-LATEST:]
    count, right = len(flicks), told_apart(flicks, shortest) if len(flicks) >= FOLDS else None
    if right is None:
        return "Too few flicks to say", f"{count} so far. At least {LEAST} are needed, better 100."
    low, high = surely(right, count)
    said = f"{right} of {count} flicks could be told apart ({right / count:.0%}; surely between {low:.0%} and {high:.0%})."
    if count < LEAST:
        return "Too few flicks to say", f"{said} At least {LEAST} are needed."
    if low >= GOOD:
        return "Yes, this can work for you", said
    if high < GOOD:
        return "No, they are mixed up too often", f"{said} At least {GOOD:.0%} would be needed."
    for more in range(10, LATEST + 1, 10):
        l, h = surely(round(right / count * (count + more)), count + more)
        if l >= GOOD or h < GOOD:
            return "Not sure yet", f"{said} About {more} more flicks will tell."
    return "On the edge", f"{said} It is close to the {GOOD:.0%} that would be needed."


class Spread(QWidget):
    """How far the flicks went: a dot for each, short ones above, long ones below, and the limit between them."""

    def __init__(self) -> None:
        super().__init__()
        self.flicks: List[Sample] = []
        self.limit = 150.0

    def show_flicks(self, flicks: Sequence[Sample], limit: float) -> None:
        self.flicks, self.limit = list(flicks)[-LATEST:], limit
        for is_long, name in ((False, "short"), (True, "long")):
            far = [d for asked, d in self.flicks if asked == is_long]
            if far:
                name += f": {min(far):.0f} to {max(far):.0f}"
            self.setAccessibleDescription((self.accessibleDescription() + "; " if is_long else "") + name)
        self.setAccessibleName("How far the short and the long flicks went")
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.palette()
        ink, accent = pal.windowText().color(), pal.highlight().color()
        left, right, middle = 90.0, self.width() - 30.0, self.height() / 2

        def x(far: float) -> float:
            return left + (right - left) * min(1.0, far / FARTHEST)
        for is_long, y, name in ((False, middle - 55, "Short"), (True, middle + 55, "Long")):
            p.setPen(ink)
            p.drawText(QRectF(0, y - 12, left - 16, 24), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, name)
            for i, (_asked, far) in enumerate(f for f in self.flicks if f[0] == is_long):
                wrong = is_long != (far >= self.limit)
                dot = QColor(ink if wrong else accent)
                dot.setAlpha(230 if wrong else 130)
                at = QPointF(x(far), y + (i * 7 % 5 - 2) * 7)  # apart, so that they don't hide each other
                p.setPen(QPen(dot, 2))
                p.setBrush(Qt.BrushStyle.NoBrush if wrong else dot)
                p.drawEllipse(at, 5, 5)
        p.setPen(QPen(ink, 2, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(x(self.limit), middle - 100), QPointF(x(self.limit), middle + 100))
        p.setPen(ink)
        p.drawText(QRectF(x(self.limit) - 110, middle - 124, 220, 22), Qt.AlignmentFlag.AlignCenter, f"Limit: {self.limit:.0f}")
        p.drawText(QRectF(left, middle + 104, right - left, 22), Qt.AlignmentFlag.AlignCenter,
                   "How far the ball went, in sensor counts. Empty dots are on the wrong side.")
        p.end()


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
