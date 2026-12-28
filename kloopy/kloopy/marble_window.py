"""The window of the game Marble Run (marble.py). How the ball gets here is in ball_game.py."""

from __future__ import annotations

import math
from typing import Optional, Tuple

from PyQt6.QtCore import QPointF
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF
from PyQt6.QtWidgets import QComboBox, QWidget

from . import marble as mb
from .ball_game import BallGameWindow
from .game_window import CHECK_TURN, FAINT, HEIGHT, HOT, LINE, PAUSE, WIDTH, LineSky
from .meteors import width_of

STATE_KEY = "marble"
ACROSS, DOWN, UP = 36.0, 18.0, 31.0  # a cell on the screen, and a height of 1
BALL = 14.0
THICK = 0.45  # of the floor
TOP, LEFT, RIGHT = QColor("#0b1f19"), QColor("#071411"), QColor("#050e0c")
BLIND_S = 0.35  # the view follows this slowly


class Sky(LineSky):
    NAME = "Marble Run"

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.eye: Optional[Tuple[float, float, float]] = None

    def follow(self, dt: float) -> None:
        g = self.game
        to = (g.x + g.vx * 0.25, g.y + g.vy * 0.25, max(g.z, g._ground - 1.5))
        if self.eye is None:
            self.eye = to
        k = 1 - math.exp(-dt / BLIND_S)
        self.eye = tuple(a + (b - a) * k for a, b in zip(self.eye, to))

    def at(self, x: float, y: float, z: float) -> QPointF:
        ex, ey, ez = self.eye
        x, y = x - ex, y - ey
        return QPointF(WIDTH / 2 + (x - y) * ACROSS, HEIGHT / 2 + (x + y) * DOWN - (z - ez) * UP)

    # ---- the course: filled, so that what is behind is hidden ----
    def solid(self, p: QPainter, g: mb.Game) -> None:
        if self.eye is None:
            self.follow(0.0)
        i, j = math.floor(g.x), math.floor(g.y)
        behind, before = [], []
        for (x, y), t in g.course.tiles.items():
            at = self.at(x + 0.5, y + 0.5, t.z[0])
            if not (-60 < at.x() < WIDTH + 60 and -90 < at.y() < HEIGHT + 90):
                continue
            hides = x >= i and y >= j and (x, y) != (i, j) and max(t.z) > g.z + mb.STEP_UP
            (before if hides else behind).append((x + y, x, y, t))
        for _d, x, y, t in sorted(behind, key=lambda e: e[0]):
            self._tile(p, g, x, y, t)
        self._marble(p, g)
        for _d, x, y, t in sorted(before, key=lambda e: e[0]):
            self._tile(p, g, x, y, t)

    def _tile(self, p: QPainter, g: mb.Game, x: int, y: int, t: mb.Tile) -> None:
        a, b, c, d = t.z
        top = [self.at(x, y, a), self.at(x + 1, y, b), self.at(x + 1, y + 1, c), self.at(x, y + 1, d)]
        if not g.solid(t):
            p.setBrush(QColor(0, 0, 0, 0))
            p.setPen(QPen(QColor(FAINT.red(), FAINT.green(), FAINT.blue(), 70), 1.0))
            p.drawPolygon(QPolygonF(top))
            return
        kind = {"pad": LINE, "goal": LINE, "post": HOT, "blink": HOT if g.warns(t) else LINE}.get(t.kind, FAINT)
        tiles = g.course.tiles
        deep = 0.8 + THICK if t.kind == "post" else THICK
        p.setPen(QPen(FAINT if t.kind != "post" else HOT, 1.0))
        for near, (m, n), (zm, zn), color in (((x + 1, y), (1, 2), (b, c), RIGHT), ((x, y + 1), (3, 2), (d, c), LEFT)):
            other = tiles.get(near)
            if other is not None and g.solid(other):
                o = other.z
                if (o[0] + o[3] if near[0] > x else o[0] + o[1]) / 2 >= (zm + zn) / 2 - 0.01:
                    continue  # nothing of this side is seen
            down = QPointF(0, deep * UP)
            p.setBrush(color)
            p.drawPolygon(QPolygonF([top[m], top[n], top[n] + down, top[m] + down]))
        p.setBrush(TOP if t.kind != "goal" or (x + y) % 2 else FAINT)
        p.setPen(QPen(kind, 1.4))
        p.drawPolygon(QPolygonF(top))

    def _marble(self, p: QPainter, g: mb.Game) -> None:
        if not g.lost_for:
            below = g.floor(g.x, g.y)
            if below is not None and below <= g.z + 0.1:  # its shadow: where it will come down
                far = min(1.0, (g.z - below) / 3)
                p.setPen(QPen(LINE, 1.0) if far > 0.05 else QPen(TOP))
                p.setBrush(QColor(0, 0, 0, 170))
                p.drawEllipse(self.at(g.x, g.y, below), BALL * (1 - far / 2), BALL * (1 - far / 2) / 2)
            c = self.at(g.x, g.y, g.z) - QPointF(0, BALL * 0.9)
            glow = QColor(LINE)
            glow.setAlpha(60)
            p.setBrush(QColor("#0f3329"))
            p.setPen(QPen(glow, 6.0))
            p.drawEllipse(c, BALL, BALL)
            p.setPen(QPen(LINE, 1.8))
            p.drawEllipse(c, BALL, BALL)
            path = QPainterPath()
            for one, two in ((0, 1), (1, 2)):  # rings painted on it: one sees it roll
                self._ring(path, c, g.axes[one], g.axes[two])
            p.setBrush(QColor(0, 0, 0, 0))
            p.setPen(QPen(LINE, 1.2))
            p.drawPath(path)
        p.setPen(QPen(HOT, 1.6))
        for s in g.shards:
            p.drawLine(self.at(s.x, s.y, s.z), self.at(s.x + s.vx * 0.08, s.y + s.vy * 0.08, s.z + s.vz * 0.08))

    @staticmethod
    def _ring(path: QPainterPath, c: QPointF, u, v) -> None:
        seen = False
        for k in range(25):
            a = math.tau * k / 24
            x, y, z = (math.cos(a) * m + math.sin(a) * n for m, n in zip(u, v))
            front = (x + y) * 0.612 + z * 0.5 > 0
            if front:
                at = c + QPointF((x - y) * mb.SQRT, (x + y) * mb.SQRT * 0.5 - z * 0.866) * BALL
                path.lineTo(at) if seen else path.moveTo(at)
            seen = front

    # ---- texts ----
    def things(self, g: mb.Game, path: QPainterPath, faint: QPainterPath, hot: QPainterPath) -> None:
        time = str(math.ceil(g.time))
        self.text(hot if g.time < 10 else path, time, WIDTH - 24 - width_of(time, 40), 22, 40)
        self.text(faint, f"{g.number + 1} {g.course.name}", 24, HEIGHT - 36, 14)
        if g.said:
            self.text(path, g.said, WIDTH / 2 - width_of(g.said, 22) / 2, 180, 22)


class MarbleWindow(BallGameWindow):
    TITLE = "Marble Run"
    FIRES = False
    FEEL_TIP = "How hard the marble is pushed when you roll the ball"

    def __init__(self, *args, **kw) -> None:
        super().__init__(Sky(), *args, **kw)
        reached = self.state.get("reached")
        self.reached = max(0, min(len(mb.COURSES) - 1, reached)) if isinstance(reached, int) else 0
        self.cmb_start = QComboBox()
        self.cmb_start.setToolTip("Courses you have reached. Each one keeps its own best result")
        self.form.insertRow(1, "Start with:", self.cmb_start)
        self._fill()
        self.cmb_start.currentIndexChanged.connect(lambda _i: self._show_best())
        self.show_menu("MARBLE RUN", "ROLL THE BALL, AND THE MARBLE ROLLS TOO", "ROLL BACK TO BRAKE. FALLING ONLY COSTS TIME")

    def _fill(self) -> None:
        for i in range(self.cmb_start.count(), self.reached + 1):
            self.cmb_start.addItem(f"{i + 1}. {mb.COURSES[i].name.capitalize()}")

    def _show_best(self) -> None:
        self.sky.best = self.best.get(self.mode(), 0)
        self.sky.update()

    def show_menu(self, *args, **kw) -> None:
        super().show_menu(*args, **kw)
        if hasattr(self, "cmb_start"):
            self.cmb_start.setEnabled(self.part != PAUSE)
            self._fill()

    def mode(self) -> str:
        start = max(0, self.cmb_start.currentIndex())
        return f"from {start + 1}" if start else "one"

    def why(self, part: int, two: bool) -> str:
        return "SO THE MARBLE KNOWS WHERE RIGHT IS" if part == CHECK_TURN else "AWAY FROM YOU"

    def new_game(self) -> mb.Game:
        self.sky.eye = None
        return mb.Game(max(0, self.cmb_start.currentIndex()), self._rng)

    def steer(self, right: float, forwards: float) -> None:
        self.game.push(right, forwards)

    def play_on(self, dt: float) -> None:
        self.game.step(dt)
        self.sky.follow(dt)
        self.reached = max(self.reached, self.game.number)

    def summary(self) -> Tuple[str, str]:
        g = self.game
        falls = f"{g.falls} {'FALL' if g.falls == 1 else 'FALLS'}"
        where = "ALL COURSES DONE" if g.won else f"TIME IS UP ON COURSE {g.number + 1}"
        return f"{g.score} POINTS", f"{where}, {falls}"

    def to_store(self) -> dict:
        return {**super().to_store(), "reached": self.reached}
