"""Drawn pictures for the "?" windows (explain.py) and the training: most of them move, layers stand still.

Drawn in the app's colours, so they are sharp at every size and fit light and dark themes.
"""

from __future__ import annotations

import math
from typing import Optional, Tuple

from PyQt6.QtCore import QElapsedTimer, QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPalette, QPen, QPolygonF
from PyQt6.QtWidgets import QHBoxLayout, QPushButton, QStyle, QVBoxLayout, QWidget

from .basic_ui import muted

FRAME_MS = 33
FLICK_COUNTS = 38.0  # how far the drawn ball turns in one flick, in pixels


def smooth(x: float) -> float:
    """0…1 with a soft start and end; the same outside."""
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def between(t: float, start: float, end: float) -> float:
    return smooth((t - start) / (end - start))


class Picture(QWidget):
    """Something to draw, with the colours for it."""

    WORDS = ""  # for screen readers

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(320, 190)
        self.setAccessibleName("Picture")
        self.setAccessibleDescription(self.WORDS)

    def color(self, role=QPalette.ColorRole.WindowText, alpha: int = 255) -> QColor:
        c = QColor(self.palette().color(role))
        c.setAlpha(alpha)
        return c

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        # drawn on 360 × 190, as large as fits
        scale = min(self.width() / 360, self.height() / 190)
        p.translate((self.width() - 360 * scale) / 2, (self.height() - 190 * scale) / 2)
        p.scale(scale, scale)
        self.draw(p)

    def draw(self, p: QPainter) -> None:
        raise NotImplementedError

    def ball(self, p: QPainter, center: QPointF, radius: float, rolled: Tuple[float, float]) -> None:
        """A ball with dots, turned by so many pixels to the right and down."""
        p.setPen(QPen(self.color(alpha=170), 1.5))
        p.setBrush(self.color(QPalette.ColorRole.Base))
        p.drawEllipse(center, radius, radius)
        p.setPen(Qt.PenStyle.NoPen)
        ax, ay = rolled[0] / radius, rolled[1] / radius
        for ring in range(1, 6):
            tilt = math.pi * ring / 6
            count = max(1, round(8 * math.sin(tilt)))
            for k in range(count):
                turn = 2 * math.pi * k / count
                x, y, z = math.sin(tilt) * math.cos(turn), math.cos(tilt), math.sin(tilt) * math.sin(turn)
                x, z = x * math.cos(ax) + z * math.sin(ax), z * math.cos(ax) - x * math.sin(ax)
                y, z = y * math.cos(ay) + z * math.sin(ay), z * math.cos(ay) - y * math.sin(ay)
                if z > 0.1:
                    p.setBrush(self.color(alpha=int(60 + 120 * z)))
                    p.drawEllipse(center + QPointF(x, y) * radius * 0.92, 1 + 1.6 * z, 1 + 1.6 * z)

    def key(self, p: QPainter, box: QRectF, text: str, lit: bool = False, dashed: bool = False) -> None:
        """A button of the trackball."""
        fill = QPalette.ColorRole.Highlight if lit else QPalette.ColorRole.Button
        pen = QPen(self.color(QPalette.ColorRole.Highlight if lit or dashed else QPalette.ColorRole.WindowText,
                              255 if lit or dashed else 170), 1.5)
        if dashed:
            pen.setStyle(Qt.PenStyle.DashLine)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush if dashed else self.color(fill))
        p.drawRoundedRect(box, 5, 5)
        p.setPen(self.color(QPalette.ColorRole.HighlightedText if lit else QPalette.ColorRole.WindowText))
        self.text(p, box, text)

    def pointer_at(self, p: QPainter, at: QPointF) -> None:
        shape = ((0, 0), (0, 17), (4, 13), (7, 19), (10, 18), (7, 12), (12, 12))
        p.setPen(QPen(self.color(QPalette.ColorRole.Base), 1.2))
        p.setBrush(self.color())
        p.drawPolygon(QPolygonF([at + QPointF(x, y) for x, y in shape]))

    def text(self, p: QPainter, box: QRectF, text: str, align=Qt.AlignmentFlag.AlignCenter) -> None:
        f = self.font()
        f.setPixelSize(12)
        p.setFont(f)
        p.drawText(box, align, text)


# ---- moving pictures -----------------------------------------------------------------------

class Movie(QWidget):
    """Plays a picture once when it is first seen, and again on request; with `loop` over and over, whenever it is
    seen. The button plays and stops; `key` is only shown on it. With the desktop's animations switched off it waits
    for the click."""

    def __init__(self, picture: "MovingPicture", loop: bool = False, key: str = "") -> None:
        super().__init__()
        self._loop, self._key = loop, f" ({key})" if key else ""
        self.picture = picture
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(picture, stretch=1)
        row = QHBoxLayout()
        self.caption = muted("")
        row.addWidget(self.caption, stretch=1)
        self.btn_play = QPushButton("Play" + self._key)
        self.btn_play.setAutoDefault(False)
        self.btn_play.clicked.connect(self.toggle)
        row.addWidget(self.btn_play)
        v.addLayout(row)
        self._timer = QTimer(self)
        self._timer.setInterval(FRAME_MS)
        self._timer.timeout.connect(self._tick)
        self._clock = QElapsedTimer()
        self._seen = False
        self.show_at(picture.STILL)

    @property
    def playing(self) -> bool:
        return self._timer.isActive()

    def animations_off(self) -> bool:
        return self.style().styleHint(QStyle.StyleHint.SH_Widget_Animation_Duration, None, self) == 0

    def show_at(self, t: float) -> None:
        self.picture.t = t
        self.caption.setText(self.picture.caption())
        self.picture.update()

    def toggle(self) -> None:
        if self.playing:
            self._stop()
        else:
            self.play()

    def play(self) -> None:
        self.btn_play.setText("Stop" + self._key)
        self._clock.start()
        self._timer.start()
        self.show_at(0.0)

    def _tick(self) -> None:
        t = self._clock.elapsed() / 1000 / self.picture.SECONDS
        if t >= 1 and self._loop:
            self.play()
        elif t >= 1:
            self._stop()
        else:
            self.show_at(t)

    def _stop(self) -> None:
        self._timer.stop()
        self.btn_play.setText(("Play" if self._loop else "Play Again") + self._key)
        self.show_at(self.picture.STILL)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if (self._loop or not self._seen) and not self.animations_off():
            self.play()
        self._seen = True

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        if self.playing:
            self._stop()


class MovingPicture(Picture):
    SECONDS = 6.0
    STILL = 0.5  # the moment that says most, shown when nothing moves
    CAPTIONS: Tuple[Tuple[float, str], ...] = ()  # from when, what

    def __init__(self) -> None:
        super().__init__()
        self.t = self.STILL

    def caption(self) -> str:
        return [text for start, text in self.CAPTIONS if self.t >= start][-1]


class DragScrollPicture(MovingPicture):
    WORDS = ("Without the button, rolling the ball moves the pointer. While the button is held, "
             "the pointer stays and the page scrolls.")
    CAPTIONS = ((0.0, "The ball moves the pointer."), (0.30, "Button held: the ball scrolls the page."),
                (0.90, "Let go: it moves the pointer again."))
    SECONDS = 7.0
    STILL = 0.55

    @property
    def held(self) -> bool:
        return 0.30 <= self.t < 0.90

    @property
    def scrolled(self) -> float:
        return 95 * between(self.t, 0.36, 0.62) - 45 * between(self.t, 0.68, 0.84)

    @property
    def pointer(self) -> QPointF:
        go = between(self.t, 0.04, 0.24)
        return QPointF(215 + 62 * go, 55 + 42 * go)

    def draw(self, p: QPainter) -> None:
        self.key(p, QRectF(28, 14, 104, 28), "Drag scroll", lit=self.held)
        at = self.pointer
        self.ball(p, QPointF(80, 112), 52, (at.x(), at.y() + self.scrolled))
        page = QRectF(190, 12, 158, 166)
        p.setPen(QPen(self.color(alpha=170), 1.5))
        p.setBrush(self.color(QPalette.ColorRole.Base))
        p.drawRoundedRect(page, 5, 5)
        p.save()
        p.setClipRect(page.adjusted(2, 2, -2, -2))
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(18):  # lines of text, with a heading now and then
            y = 26 + i * 16 - self.scrolled
            head = i % 6 == 0
            p.setBrush(self.color(QPalette.ColorRole.Text, 200 if head else 70))
            p.drawRoundedRect(QRectF(202, y, 62 if head else 122 - (i * 37) % 40, 7 if head else 5), 2, 2)
        p.setBrush(self.color(QPalette.ColorRole.Text, 110))
        p.drawRoundedRect(QRectF(340, 18 + self.scrolled * 0.9, 4, 46), 2, 2)
        p.restore()
        self.pointer_at(p, at)


class GesturePicture(MovingPicture):
    WORDS = ("The gesture button is held and the ball flicked to the right: the right one of eight directions "
             "lights up. A second flick, up and to the left, lights up another one.")
    CAPTIONS = ((0.0, "Hold the gesture button…"), (0.18, "…and flick the ball to the right: one action."),
                (0.55, "Another direction, another action."), (0.92, "Let go: the ball moves the pointer again."))
    SECONDS = 6.0
    STILL = 0.40
    FLICKS = ((0.20, 0), (0.58, 3))  # when, and where to: 0 is right, then every 45° counter-clockwise

    @property
    def held(self) -> bool:
        return 0.06 <= self.t < 0.92

    @property
    def lit(self) -> Optional[int]:
        """The direction that is lit now."""
        return next((d for start, d in self.FLICKS if start + 0.08 <= self.t < start + 0.32), None)

    @property
    def rolled(self) -> Tuple[float, float]:
        x = y = 0.0
        for start, d in self.FLICKS:
            go = FLICK_COUNTS * between(self.t, start, start + 0.10)
            x += go * math.cos(math.radians(45 * d))
            y -= go * math.sin(math.radians(45 * d))
        return x, y

    def draw(self, p: QPainter) -> None:
        self.key(p, QRectF(16, 81, 92, 28), "Gestures", lit=self.held)
        center = QPointF(232, 95)
        outer, inner = QRectF(144, 7, 176, 176), QRectF(180, 43, 104, 104)
        for d in range(8):
            wedge = QPainterPath()
            start = 45 * d - 20
            wedge.arcMoveTo(outer, start)
            wedge.arcTo(outer, start, 40)
            wedge.arcTo(inner, start + 40, -40)
            wedge.closeSubpath()
            on = d == self.lit
            p.setPen(QPen(self.color(alpha=120), 1))
            p.setBrush(self.color(QPalette.ColorRole.Highlight if on else QPalette.ColorRole.Button,
                                  255 if self.held else 90))
            p.drawPath(wedge)
            a = math.radians(45 * d)
            tip, way = center + QPointF(math.cos(a), -math.sin(a)) * 76, QPointF(math.cos(a), -math.sin(a))
            side = QPointF(-way.y(), way.x())
            p.setPen(QPen(self.color(QPalette.ColorRole.HighlightedText if on else QPalette.ColorRole.WindowText,
                                     255 if on else 150), 2))
            for sign in (1, -1):
                p.drawLine(tip, tip - way * 7 + side * 6 * sign)
        self.ball(p, center, 42, self.rolled)


class _OnScreen(MovingPicture):
    """The ball on the left and a pointer on a screen on the right, that goes its own way."""

    SCREEN = QRectF(160, 12, 188, 166)
    TARGET = QPointF(300, 95)

    @property
    def rolled(self) -> float:
        raise NotImplementedError

    @property
    def pointer(self) -> float:
        """How far right on the screen."""
        raise NotImplementedError

    def screen(self, p: QPainter, target: float) -> None:
        self.ball(p, QPointF(80, 112), 52, (self.rolled, 0))
        p.setPen(QPen(self.color(alpha=170), 1.5))
        p.setBrush(self.color(QPalette.ColorRole.Base))
        p.drawRoundedRect(self.SCREEN, 5, 5)
        at = QPointF(self.pointer, self.TARGET.y())
        hit = abs(at.x() - self.TARGET.x()) <= target
        p.setPen(QPen(self.color(QPalette.ColorRole.Highlight), 1.5))
        p.setBrush(self.color(QPalette.ColorRole.Highlight, 255 if hit else 60))
        p.drawEllipse(self.TARGET, target, target)
        self.pointer_at(p, at)


class SniperPicture(_OnScreen):
    WORDS = ("Without the button the pointer shoots past a small target, and past it again on the way back. While the "
             "button is held it moves slowly and stops on the target.")
    CAPTIONS = ((0.0, "At full speed, a small target is easy to miss."),
                (0.46, "Button held: the ball turns as far, the pointer goes a third of the way."),
                (0.90, "Let go: full speed again."))
    SECONDS = 7.0
    STILL = 0.80
    SLOW = 1 / 3

    @property
    def held(self) -> bool:
        return 0.46 <= self.t < 0.90

    @property
    def _fast(self) -> float:
        return 146 * between(self.t, 0.04, 0.20) - 40 * between(self.t, 0.26, 0.36)

    @property
    def _fine(self) -> float:
        return 72 * between(self.t, 0.52, 0.76)

    @property
    def rolled(self) -> float:
        return self._fast + self._fine

    @property
    def pointer(self) -> float:
        return 170 + self._fast + self._fine * self.SLOW

    def draw(self, p: QPainter) -> None:
        self.key(p, QRectF(28, 14, 104, 28), "Sniper", lit=self.held)
        self.screen(p, 6)


class AccelerationPicture(_OnScreen):
    WORDS = ("The ball is rolled quickly and the pointer crosses the screen. Then it is rolled as far again, but slowly, "
             "and the pointer moves only a little, onto the target.")
    CAPTIONS = ((0.0, "Roll quickly: the pointer crosses the screen."),
                (0.34, "Roll slowly: just as far, but the pointer moves only a little."),
                (0.86, "No button needed."))
    SECONDS = 7.0
    STILL = 0.60

    @property
    def rolled(self) -> float:
        return 110 * between(self.t, 0.08, 0.20) + 110 * between(self.t, 0.36, 0.84)

    @property
    def pointer(self) -> float:
        return 170 + 104 * between(self.t, 0.08, 0.20) + 26 * between(self.t, 0.36, 0.84)

    def draw(self, p: QPainter) -> None:
        self.screen(p, 6)


class SpeedPicture(_OnScreen):
    WORDS = "The ball is rolled twice, as far each time. With a low speed the pointer goes a short way, with a high one far."
    CAPTIONS = ((0.0, "Low speed: precise, but a long way to roll."), (0.50, "High speed: quick, but easy to overshoot."))
    SECONDS = 6.0
    STILL = 0.40
    FAR = (60.0, 130.0)

    @property
    def _second(self) -> bool:
        return self.t >= 0.50

    @property
    def _go(self) -> float:
        start = 0.56 if self._second else 0.08
        return between(self.t, start, start + 0.26)

    @property
    def rolled(self) -> float:
        return 110 * self._go

    @property
    def pointer(self) -> float:
        return 175 + self.FAR[self._second] * self._go

    def draw(self, p: QPainter) -> None:
        self.screen(p, 6)


class BlindPicture(SpeedPicture):
    WORDS = "The ball is rolled twice. The pointer moves differently with setting A and setting B."
    CAPTIONS = ((0.0, "Setting A…"), (0.50, "…or setting B? You don't know which is which."))

    def draw(self, p: QPainter) -> None:
        super().draw(p)
        self.key(p, QRectF(38, 14, 36, 28), "A", lit=not self._second)
        self.key(p, QRectF(86, 14, 36, 28), "B", lit=self._second)


class MazePicture(MovingPicture):
    WORDS = "The pointer follows a path with corners that gets narrower and narrower, without leaving it."
    CAPTIONS = ((0.0, "Follow the path without leaving it."), (0.60, "It gets narrower: Sniper helps."))
    SECONDS = 6.0
    STILL = 0.55
    PATH = ((168, 150), (212, 40), (256, 140), (296, 60), (336, 130))
    WIDTHS = (26, 20, 14, 9)

    @property
    def at(self) -> QPointF:
        way = between(self.t, 0.06, 0.92) * (len(self.PATH) - 1)
        i = min(int(way), len(self.PATH) - 2)
        a, b = QPointF(*self.PATH[i]), QPointF(*self.PATH[i + 1])
        return a + (b - a) * (way - i)

    def draw(self, p: QPainter) -> None:
        at = self.at
        self.ball(p, QPointF(80, 95), 52, (at.x(), at.y()))
        for i, width in enumerate(self.WIDTHS):
            pen = QPen(self.color(QPalette.ColorRole.Mid), width)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawLine(QPointF(*self.PATH[i]), QPointF(*self.PATH[i + 1]))
        self.pointer_at(p, at)


class LongFlickPicture(MovingPicture):
    WORDS = ("The ball is flicked a short way and the inner of two rings lights up. Flicked further in the same direction, "
             "the outer ring lights up.")
    CAPTIONS = ((0.0, "A short flick: the inner ring."), (0.48, "Roll further: the outer ring."))
    SECONDS = 5.0
    STILL = 0.80
    FLICKS = ((0.10, 46.0), (0.56, 78.0))  # when, and how far on the rings

    @property
    def reach(self) -> float:
        start, far = self.FLICKS[self.t >= 0.48]
        return far * between(self.t, start, start + 0.14) if self.t < start + 0.34 else 0.0

    def draw(self, p: QPainter) -> None:
        self.ball(p, QPointF(66, 95), 48, (self.reach * 1.2, 0))
        center = QPointF(240, 95)
        for outer, inner in ((88, 60), (58, 30)):
            for d in range(8):
                box, hole = (QRectF(center.x() - x, center.y() - x, 2 * x, 2 * x) for x in (outer, inner))
                wedge = QPainterPath()
                wedge.arcMoveTo(box, 45 * d - 20)
                wedge.arcTo(box, 45 * d - 20, 40)
                wedge.arcTo(hole, 45 * d + 20, -40)
                wedge.closeSubpath()
                on = d == 0 and inner <= self.reach < outer
                p.setPen(QPen(self.color(alpha=120), 1))
                p.setBrush(self.color(QPalette.ColorRole.Highlight if on else QPalette.ColorRole.Button))
                p.drawPath(wedge)
        p.setPen(QPen(self.color(), 2.5))
        at = center + QPointF(self.reach, 0)
        p.drawLine(center, at)
        p.setBrush(self.color())
        p.drawEllipse(at, 4, 4)


# ---- still ---------------------------------------------------------------------------------

class LayersPicture(Picture):
    WORDS = ("Layer 1 lies on top of layer 0. Its first and third button have their own actions, Copy and Paste. "
             "The second is transparent, so it does what layer 0 has there: Right click.")

    def sheet(self, p: QPainter, y: float, name: str) -> None:
        shape = QPolygonF([QPointF(66, y), QPointF(350, y), QPointF(336, y + 62), QPointF(52, y + 62)])
        p.setPen(QPen(self.color(alpha=150), 1.2))
        p.setBrush(self.color(QPalette.ColorRole.Base, 235))
        p.drawPolygon(shape)
        p.setPen(self.color())
        self.text(p, QRectF(0, y, 52, 62), name)

    def draw(self, p: QPainter) -> None:
        columns = (76, 164, 252)
        self.sheet(p, 118, "Layer 0")
        for x, text in zip(columns, ("Left click", "Right click", "Back")):
            self.key(p, QRectF(x, 135, 76, 28), text, lit=text == "Right click")
        self.sheet(p, 10, "Layer 1")
        for x, text in zip(columns, ("Copy", "transparent", "Paste")):
            self.key(p, QRectF(x, 27, 76, 28), text, dashed=text == "transparent")
        p.setPen(QPen(self.color(QPalette.ColorRole.Highlight), 2))
        x = columns[1] + 38
        p.drawLine(QPointF(x, 58), QPointF(x, 130))
        for sign in (1, -1):
            p.drawLine(QPointF(x, 131), QPointF(x + 5 * sign, 124))
        p.setPen(self.color())
        self.text(p, QRectF(x + 10, 80, 150, 30), "does what is below", Qt.AlignmentFlag.AlignVCenter)
