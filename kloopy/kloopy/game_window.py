"""What the small games share: the field drawn as glowing lines, and the window with its menu, pause and fire key.

A game is any object with score; LineSky subclasses draw it. The rules are in modules without a window
(meteors.py, city_shield.py)."""

from __future__ import annotations

import logging
import math
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QKeySequence, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QDialog, QFormLayout, QFrame, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from .basic_ui import WrappedLabel
from .log_pane import get_logger
from .meteors import HEIGHT, WIDTH, letters, width_of

MENU, CHECK_TURN, CHECK_PUSH, PLAY, PAUSE, OVER = range(6)
TICK_MS = 16
LINE, FAINT, HOT = QColor("#c8ffe6"), QColor("#4f9f86"), QColor("#ff9d6e")
NOT_FOR_FIRING = {Qt.Key.Key_Escape, Qt.Key.Key_P, Qt.Key.Key_unknown, 0}


class LineSky(QWidget):
    """Everything drawn as glowing lines, in a field that keeps its shape."""

    NAME = "game"

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(500, 350)
        self.setAccessibleName(f"{self.NAME}: the game")
        self.game = None
        self.title, self.line, self.small = "", "", ""
        self.best = 0

    def _place(self) -> Tuple[float, float, float]:
        """Scale, and where the field starts."""
        k = min(self.width() / WIDTH, self.height() / HEIGHT)
        return k, (self.width() - WIDTH * k) / 2, (self.height() - HEIGHT * k) / 2

    def in_field(self, at: QPointF) -> Tuple[float, float]:
        k, x, y = self._place()
        return min(WIDTH, max(0.0, (at.x() - x) / k)), min(HEIGHT, max(0.0, (at.y() - y) / k))

    def things(self, game, path: QPainterPath, faint: QPainterPath, hot: QPainterPath) -> None:
        """Add the game's lines: bright, in the background, or in the warning colour."""

    def solid(self, p: QPainter, game) -> None:
        """What isn't only lines, drawn before them, in the field's measures."""

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("#030807"))
        k, left, top = self._place()
        p.translate(left, top)
        p.scale(k, k)
        p.setClipRect(QRectF(0, 0, WIDTH, HEIGHT))
        path, faint, hot = QPainterPath(), QPainterPath(), QPainterPath()
        if self.game is not None:
            self.solid(p, self.game)
            self.things(self.game, path, faint, hot)
            best = f"BEST {max(self.best, self.game.score)}"
            self.text(path, str(self.game.score), 24, 22, 26)
            self.text(faint, best, WIDTH / 2 - width_of(best, 14) / 2, 22, 14)
        for text, y, h, to in ((self.title, 215, 52, path), (self.line, 305, 20, path), (self.small, 348, 15, faint)):
            self.text(to, text, WIDTH / 2 - width_of(text, h) / 2, y, h)
        for lines, color in ((faint, FAINT), (hot, HOT), (path, LINE)):
            glow = QColor(color)
            glow.setAlpha(50)
            for pen, width in ((glow, 6.0), (color, 1.7)):
                p.setPen(QPen(pen, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
                p.drawPath(lines)
        p.end()

    @staticmethod
    def lines(path: QPainterPath, points: Sequence[Tuple[float, float]], closed: bool = False) -> None:
        path.moveTo(*points[0])
        for point in points[1:]:
            path.lineTo(*point)
        if closed:
            path.closeSubpath()

    @classmethod
    def text(cls, path: QPainterPath, text: str, x: float, y: float, h: float) -> None:
        for stroke in letters(text, x, y, h):
            cls.lines(path, stroke)

    @classmethod
    def shape(cls, path: QPainterPath, points, x: float, y: float, angle: float = 0.0, closed: bool = True,
              reach: float = 0.0) -> None:
        """Turned and moved; with `reach`, also on the other side where it is that near to an edge."""
        c, s = math.cos(angle), math.sin(angle)
        turned = [(px * c - py * s, px * s + py * c) for px, py in points]
        xs = [0.0] + ([WIDTH] if x < reach else [-WIDTH] if reach and x > WIDTH - reach else [])
        ys = [0.0] + ([HEIGHT] if y < reach else [-HEIGHT] if reach and y > HEIGHT - reach else [])
        for ox in xs:
            for oy in ys:
                cls.lines(path, [(x + ox + px, y + oy + py) for px, py in turned], closed)


class GameWindow(QDialog):
    """The menu under the field is hidden while playing. Subclasses: rows(), go(), rest(), step(), fire()."""

    changed = pyqtSignal()  # as the training window has it; a game changes nothing that is stored
    TITLE = "Game"
    FIRES = True
    KEY_TIP = "The trackball's own mouse buttons fire as well"

    def __init__(self, sky: LineSky, load_state: Callable[[], dict], save_state: Callable[[dict], None],
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.TITLE)
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        self.resize(1000, 800)
        self._save = save_state
        state = load_state()
        self.state: dict = state if isinstance(state, dict) else {}
        fire, best = self.state.get("fire"), self.state.get("best")
        self.fire_key = fire if isinstance(fire, int) and fire not in NOT_FOR_FIRING else int(Qt.Key.Key_Space)
        self.best: Dict[str, int] = {k: v for k, v in (best if isinstance(best, dict) else {}).items() if isinstance(v, int)}
        self.part = MENU
        self.game = None
        self._choosing_key = False
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.sky = sky
        v.addWidget(self.sky, stretch=1)
        self.bar = QFrame()
        b = QVBoxLayout(self.bar)
        self.note = WrappedLabel()
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        b.addWidget(self.note)
        self.form = QFormLayout()
        self.btn_key = QPushButton()
        self.btn_key.setToolTip(self.KEY_TIP)
        if self.FIRES:
            self.form.addRow("Fire key:", self.btn_key)
        b.addLayout(self.form)
        row = QHBoxLayout()
        self.btn_go, self.btn_close = QPushButton(), QPushButton("Close (Esc)")
        row.addStretch(1)
        row.addWidget(self.btn_go)
        row.addWidget(self.btn_close)
        b.addLayout(row)
        v.addWidget(self.bar)
        for w in (self.btn_key, self.btn_go, self.btn_close):
            w.setAutoDefault(False)
            w.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # keys belong to the game
        self.btn_go.clicked.connect(lambda _c=False: self.go())
        self.btn_close.clicked.connect(self.reject)
        self.btn_key.clicked.connect(self._choose_key)
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self.tick)

    # ---- for each game ----
    def go(self) -> None:
        """Start, go on, or play again."""

    def tick(self) -> None:
        """Every TICK_MS."""

    def pause(self, why: str = "") -> None:
        """Stop for a moment, if it is running."""

    def fire(self, what, on: bool) -> None:
        """The fire key or a mouse button went down or up while playing."""

    def mode(self) -> str:
        """Which best result counts."""
        return "one"

    def to_store(self) -> dict:
        return {"fire": self.fire_key, "best": self.best}

    # ---- the same in all ----
    @classmethod
    def log(cls, text: str) -> None:
        get_logger().log(logging.INFO, f"{cls.TITLE}: {text}")

    def store(self) -> None:
        self._save(self.to_store())

    def show_menu(self, title: str, line: str = "", small: str = "", go: str = "Start (Enter)", part: int = MENU) -> None:
        self.part = part
        self.sky.title, self.sky.line, self.sky.small = title, line, small
        self.sky.best = self.best.get(self.mode(), 0)
        self.btn_go.setText(go)
        self._show_key()
        self.sky.unsetCursor()
        self.bar.show()
        self.sky.update()

    def new_best(self, score: int) -> bool:
        better = score > self.best.get(self.mode(), 0)
        if better:
            self.best[self.mode()] = score
        self.store()
        return better

    @property
    def running(self) -> bool:
        return self.part in (PLAY, CHECK_TURN, CHECK_PUSH)

    def _show_key(self) -> None:
        self._choosing_key = False
        name = QKeySequence(self.fire_key).toString(QKeySequence.SequenceFormat.NativeText) or Qt.Key(self.fire_key).name[4:]
        self.btn_key.setText(f"{name} – change…")

    def _choose_key(self) -> None:
        self._choosing_key = True
        self.btn_key.setText("Press a key…")

    def keyPressEvent(self, event) -> None:  # noqa: N802
        key = int(event.key())
        if event.isAutoRepeat():
            return
        if self._choosing_key:
            if key == Qt.Key.Key_Escape:
                self._show_key()
            elif key not in NOT_FOR_FIRING:
                self.fire_key = key
                self.store()
                self._show_key()
            return
        if key == Qt.Key.Key_Escape:
            self.pause() if self.running else self.reject()
        elif self.part == PLAY and key == self.fire_key:
            self.fire(key, True)
        elif self.part == PLAY and key == Qt.Key.Key_P:
            self.pause()
        elif not self.running and key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.go()

    def keyReleaseEvent(self, event) -> None:  # noqa: N802
        if not event.isAutoRepeat():
            self.fire(int(event.key()), False)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if self.part == PLAY:
            self.fire(event.button(), True)

    mouseDoubleClickEvent = mousePressEvent  # the second of two quick shots  # noqa: N815

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self.fire(event.button(), False)

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == event.Type.ActivationChange and not self.isActiveWindow() and self.isVisible():
            self.pause("ANOTHER WINDOW CAME TO THE FRONT")

    def done(self, result: int) -> None:
        self._timer.stop()
        self.part = MENU
        self.store()
        super().done(result)
