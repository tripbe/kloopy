"""Targets to click on, for the training's exercises and games that compare two settings."""

from __future__ import annotations

import math
import random
import time
from typing import List, Optional, Tuple

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QPainter, QPen
from PyQt6.QtWidgets import QFrame

from .canvas import faded

Spot = Tuple[float, float]  # of the field's width and height
MIDDLE: Spot = (0.5, 0.5)


def spots(count: int, near: float, far: float, rng: random.Random) -> List[Spot]:
    """Places for targets, each between near and far from the one before; the first counts from the middle."""
    found, last = [], MIDDLE
    while len(found) < count:
        spot = (rng.uniform(0.08, 0.92), rng.uniform(0.1, 0.9))
        if near <= math.dist(spot, last) <= far:
            found.append(spot)
            last = spot
    return found


class Round:
    """Targets clicked with one setting. Starts at a dot in the middle, so that the first way counts too."""

    def __init__(self, name: str, targets: List[Spot]) -> None:
        self.name, self.targets = name, targets
        self.at = -1  # -1: the dot in the middle
        self.missed = 0
        self.times: List[float] = []
        self._since = 0.0

    @property
    def done(self) -> bool:
        return self.at >= len(self.targets)

    @property
    def spot(self) -> Spot:
        return MIDDLE if self.at < 0 else self.targets[self.at]

    def click(self, hit: bool) -> None:
        now = time.monotonic()
        if not hit:
            self.missed += self.at >= 0
            return
        if self.at >= 0:
            self.times.append(now - self._since)
        self.at, self._since = self.at + 1, now

    @property
    def each(self) -> float:
        return sum(self.times) / len(self.times) if self.times else 0.0

    def result(self) -> str:
        each = self.each
        return f"{self.name}: {each:.1f} s for a target, " + (f"{self.missed} missed" if self.missed else "none missed")


class TargetField(QFrame):
    """One target at a time to click on."""

    clicked = pyqtSignal(bool)  # on the target?
    moved = pyqtSignal(float, float)
    START = 16  # radius of the dot in the middle

    def __init__(self) -> None:
        super().__init__()
        self.spot: Optional[Spot] = None
        self.radius, self.is_start = 8, True
        self.setMinimumSize(320, 260)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setAccessibleName("A field with a target to click on")

    def show_target(self, spot: Optional[Spot], radius: int, is_start: bool) -> None:
        self.spot, self.radius, self.is_start = spot, self.START if is_start else radius, is_start
        self.update()

    def place(self) -> QPointF:
        x, y = self.spot or MIDDLE
        return QPointF(x * self.width(), y * self.height())

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.spot is not None:
            away = event.position() - self.place()
            self.clicked.emit(math.hypot(away.x(), away.y()) <= self.radius + 1)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        self.moved.emit(event.position().x(), event.position().y())

    mouseDoubleClickEvent = mousePressEvent  # noqa: N815  two quick clicks are two clicks

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.palette()
        p.fillRect(self.rect(), pal.base().color())
        if self.spot is not None:
            accent, at = pal.highlight().color(), self.place()
            p.setPen(QPen(accent, 2))
            p.setBrush(Qt.BrushStyle.NoBrush if self.is_start else accent)
            p.drawEllipse(at, self.radius, self.radius)
            if self.is_start:
                p.setPen(pal.text().color())
                p.drawText(QRectF(at.x() - 150, at.y() + self.radius + 4, 300, 24), Qt.AlignmentFlag.AlignCenter,
                           "Click here to begin")
            else:  # a small one is hard to find
                p.setPen(QPen(faded(accent, pal.base().color()), 1))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(at, self.radius + 14, self.radius + 14)
        p.end()
