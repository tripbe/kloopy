"""Games in the training, started one at a time: a blind test of two settings, finding one's pointer speed, and a maze.

Settings are only tried (training.Trial) and put back, unless the user keeps one. GamesMixin is the part of the
training window that belongs to them.
"""

from __future__ import annotations

import bisect
import copy
import math
import random
import time
from typing import Dict, List, Optional, Sequence, Tuple

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen, QPolygonF
from PyQt6.QtWidgets import QButtonGroup, QFrame, QPushButton, QStackedWidget, QVBoxLayout, QWidget

from . import training, training_stats
from .canvas import faded
from .custom_channel import CustomFwConfig
from .explain_pictures import BlindPicture, MazePicture, SpeedPicture
from .training import BLIND, GAMES, LONG, MAZE, SNIPER, SPEED
from .training_targets import Round, Spot, spots
from .training_tune import surely_better

GAME_NAMES = {BLIND: "Blind test", SPEED: "Find your speed", MAZE: "Maze"}
# title, what it is for, more about it, the page for the setting, what to do
GAME_INTROS = {
    BLIND: ("Blind test: A or B?", "Two settings, and you don't know which is which. So you judge by the feel, not by what "
            "you expect.", "Choose what to compare (C):", "",
            "Two targets with A, the same two with B. Then say which felt better, and see what it was."),
    SPEED: ("Find your speed", "Which pointer speed are you quickest and surest with? Five targets, each with another speed.",
            "Play it three times or more, better on different days: Kloopy adds the rounds up and then suggests a speed.",
            "pointer", "For each target, click the dot in the middle first, then the target. Quick, but without missing."),
    MAZE: ("Maze", "A path in five parts, each narrower than the one before. For a steady hand, and for practising Sniper.",
           "", "buttons", "Choose a path (C). Click the dot at the start, then follow the path without holding a button. Outside? Go back to the dot."),
}
ACCEL, POINTER, SLOW = "Pointer acceleration", "Pointer speed", "Sniper speed"
COMPARED = (ACCEL, POINTER, SLOW)
FLICKS = (5, 10, 20, 40)  # short and long flicks in one round
SPEEDS = (400, 600, 800, 1000, 1200, 1600, 2000, 2400, 3200)  # always the same ones, so that rounds add up
ROUNDS = 3  # of a speed before it counts
CLEARLY = 1.05  # so much better than the speed now, or it isn't worth changing
WIDTHS = (44, 34, 26, 19, 13)  # of the maze's parts, in pixels


def game_pictures():
    return (BLIND, BlindPicture), (SPEED, SpeedPicture), (MAZE, MazePicture)


# ---- find your speed ----
def speeds_around(now: int, count: int = 5, low: int = 0, high: int = 99999) -> List[int]:
    """The nearest ones to the speed in use, by ratio, that this trackball can have."""
    near = sorted((d for d in SPEEDS if low <= d <= high), key=lambda d: abs(math.log(d / max(1, now))))[:count]
    return sorted(near)


def score(distance: float, width: float, seconds: float, missed: int) -> float:
    """Bits per second (Fitts): a far or small target may take longer. A miss costs time already, and a bit more."""
    return math.log2(distance / width + 1) / max(0.05, seconds) / (1 + 0.25 * missed)


def suggestion(scores: Dict[int, List[float]], now: int) -> Tuple[Optional[int], str]:
    """The speed to change to, or None, and what to say."""
    enough = {d: sum(v) / len(v) for d, v in scores.items() if len(v) >= ROUNDS}
    if len(enough) < 3:
        more = ROUNDS - max((len(v) for v in scores.values()), default=0)
        return None, (f"{more} more round{'s' if more != 1 else ''} for a suggestion." if more > 0 else
                      "One more round for a suggestion.")
    best = max(enough, key=enough.get)
    nearest = min(enough, key=lambda d: abs(math.log(d / max(1, now))))
    if best == nearest or enough[best] < CLEARLY * enough[nearest]:
        return None, f"Your {now} DPI suit you: no other speed is clearly better."
    if not surely_better({d: scores[d] for d in enough}, best, nearest):
        return None, f"{best} DPI went best, but that can be chance. A few more rounds will tell."
    return best, f"You do best with {best} DPI. Yours is {now} DPI."


class SpeedBars(QWidget):
    """The score of each speed so far. Higher is better."""

    def __init__(self) -> None:
        super().__init__()
        self.scores: Dict[int, List[float]] = {}
        self.best: Optional[int] = None

    def set_scores(self, scores: Dict[int, List[float]], best: Optional[int]) -> None:
        self.scores, self.best = dict(sorted(scores.items())), best
        self.setAccessibleName("Score of each speed: " + ", ".join(
            f"{d} DPI {sum(v) / len(v):.1f}" for d, v in self.scores.items()))
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        if not self.scores:
            return
        p = QPainter(self)
        pal = self.palette()
        means = {d: sum(v) / len(v) for d, v in self.scores.items()}
        top = max(means.values()) or 1
        slot = min(110.0, self.width() / len(means))
        left = (self.width() - slot * len(means)) / 2
        high = min(260.0, self.height() - 70.0)
        floor = (self.height() + high) / 2 - 12
        soft = QColor(pal.windowText().color())
        soft.setAlpha(80)
        for i, (dpi, mean) in enumerate(means.items()):
            x, h = left + i * slot, max(3.0, high * mean / top)
            p.fillRect(QRectF(x + slot * 0.2, floor - h, slot * 0.6, h), pal.highlight().color() if dpi == self.best else soft)
            p.setPen(pal.windowText().color())
            count = len(self.scores[dpi])
            p.drawText(QRectF(x, floor - h - 22, slot, 20), Qt.AlignmentFlag.AlignCenter, f"{mean:.1f}")
            p.drawText(QRectF(x, floor + 4, slot, 20), Qt.AlignmentFlag.AlignCenter, f"{dpi}")
            p.drawText(QRectF(x, floor + 22, slot, 20), Qt.AlignmentFlag.AlignCenter, f"{count}×")
        p.end()


# ---- the mazes ----
SURPRISE, ZIGZAG, STAIRS, WAVES, SNAKE, SPIRAL = "Surprise", "Zigzag", "Stairs", "Waves", "Snake", "Spiral"
MAZES = (ZIGZAG, STAIRS, WAVES, SNAKE, SPIRAL)


def _straight(corners: Sequence[Spot], each: int = 24) -> List[Spot]:
    points = [corners[0]]
    for (x, y), (u, v) in zip(corners, corners[1:]):
        points += [(x + (u - x) * i / each, y + (v - y) * i / each) for i in range(1, each + 1)]
    return points


def maze_path(kind: str, rng: random.Random) -> List[Spot]:
    """Points close together, from the start to the end; the loops of a path keep apart. Mirrored by chance."""
    if kind == ZIGZAG:
        path = _straight([(0.07 + 0.86 * i / 5, rng.uniform(0.62, 0.88) if i % 2 else rng.uniform(0.12, 0.38))
                          for i in range(6)])
    elif kind == STAIRS:
        corners, high = [(0.07, rng.uniform(0.15, 0.3))], False
        for i in range(1, 6):
            x = 0.07 + 0.86 * i / 5
            corners.append((x, corners[-1][1]))
            if i < 5:
                corners.append((x, rng.uniform(0.12, 0.35) if high else rng.uniform(0.65, 0.88)))
            high = not high
        path = _straight(corners)
    elif kind == WAVES:
        turns, high = rng.choice((2, 2.5, 3)), rng.uniform(0.24, 0.34)
        path = [(0.07 + 0.86 * i / 240, 0.5 - high * math.sin(2 * math.pi * turns * i / 240)) for i in range(241)]
    elif kind == SNAKE:
        path, left, right = [], 0.16, 0.84
        for row, y in enumerate((0.15, 0.5, 0.85)):
            a, b = (left, right) if row % 2 == 0 else (right, left)
            path += [(a + (b - a) * i / 50, y) for i in range(51)]
            if row < 2:  # half a circle to the next row
                out = 1 if b == right else -1
                path += [(b + out * 0.09 * math.sin(math.pi * i / 30), y + 0.175 * (1 - math.cos(math.pi * i / 30)))
                         for i in range(1, 30)]
    elif kind == SPIRAL:
        turns, path = 2.25, []
        for i in range(301):
            t = i / 300
            a, away = 2 * math.pi * turns * t, 0.44 - 0.38 * t
            path.append((0.5 + away * math.cos(a), 0.5 + away * math.sin(a)))
    else:
        raise ValueError(kind)
    if rng.random() < 0.5:
        path = [(x, 1 - y) for x, y in path]
    if rng.random() < 0.5:
        path = [(1 - x, y) for x, y in path]
    return path


class MazeField(QFrame):
    """The pointer has to stay on the path. Where it left, a dot waits for it. The path has five parts of the same
    length; places on it are pixels from its start."""

    finished = pyqtSignal()
    section_changed = pyqtSignal(int)
    WINDOW = 36  # only so much of the path around the last place counts: no jumping to the next loop

    def __init__(self) -> None:
        super().__init__()
        self.setMinimumSize(320, 260)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setAccessibleName("A path to follow with the pointer")
        self.begin([])

    def begin(self, path: Sequence[Spot]) -> None:
        self.path = list(path)
        self.running = self.outside = False
        self.place, self.far, self.section = 0.0, 0.0, 0
        self.left_in: List[int] = []  # the part, each time the path was left
        self.seconds = 0.0
        self._since = 0.0
        self._last: Optional[QPointF] = None
        self._lay()
        self.update()

    def _lay(self) -> None:
        """The path in pixels of this size."""
        w, h = self.width(), self.height()
        self.points = [QPointF(x * w, y * h) for x, y in self.path]
        self.at = [0.0]
        for a, b in zip(self.points, self.points[1:]):
            self.at.append(self.at[-1] + math.hypot(b.x() - a.x(), b.y() - a.y()))
        self.length = self.at[-1]
        self.scale = max(0.6, min(1.0, h / 400))

    def resizeEvent(self, event) -> None:  # noqa: N802
        done = self.far / self.length if self.length else 0.0
        self._lay()
        self.far = self.place = done * self.length
        super().resizeEvent(event)

    def width_in(self, section: int) -> float:
        return WIDTHS[section] * self.scale

    def section_at(self, place: float) -> int:
        return min(len(WIDTHS) - 1, int(place / self.length * len(WIDTHS)))

    def point_at(self, place: float) -> QPointF:
        i = max(1, min(len(self.at) - 1, bisect.bisect_left(self.at, place)))
        a, b, start, end = self.points[i - 1], self.points[i], self.at[i - 1], self.at[i]
        return a + (b - a) * ((place - start) / (end - start) if end > start else 0.0)

    @property
    def dot(self) -> QPointF:
        return self.point_at(self.far)

    @property
    def clean(self) -> int:
        return len(WIDTHS) - len(set(self.left_in))

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if self.path and not self.running and event.button() == Qt.MouseButton.LeftButton:
            off = event.position() - self.points[0]
            if math.hypot(off.x(), off.y()) <= self.width_in(0) / 2:
                self.running, self._since, self._last = True, time.monotonic(), event.position()
                self.update()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        self.go_to(event.position())

    def go_to(self, to: QPointF) -> None:
        """Also what lies between two reports: a quick pointer must not jump over a corner."""
        if not self.running:
            return
        start = self._last or to
        way = to - start
        steps = max(1, math.ceil(math.hypot(way.x(), way.y()) / 4))
        for i in range(1, steps + 1):
            self._step(start + way * (i / steps))
            if not self.running:
                break
        self._last = to
        self.update()

    def nearest(self, p: QPointF) -> Tuple[float, float]:
        """The nearest place on the path around the last one, and how far beside it."""
        first = max(0, bisect.bisect_left(self.at, self.place - self.WINDOW) - 1)
        last = min(len(self.points) - 1, bisect.bisect_right(self.at, self.place + self.WINDOW))
        best = (self.place, math.inf)
        for i in range(first, last):
            a, d = self.points[i], self.points[i + 1] - self.points[i]
            t = max(0.0, min(1.0, QPointF.dotProduct(p - a, d) / max(1e-6, QPointF.dotProduct(d, d))))
            off = p - (a + d * t)
            beside = math.hypot(off.x(), off.y())
            if beside < best[1]:
                best = (self.at[i] + t * (self.at[i + 1] - self.at[i]), beside)
        return best

    def _step(self, p: QPointF) -> None:
        if self.outside:
            off = p - self.dot
            if math.hypot(off.x(), off.y()) <= max(8.0, self.width_in(self.section) / 2):
                self.outside, self.place = False, self.far
            return
        place, beside = self.nearest(p)
        if beside > self.width_in(self.section_at(place)) / 2:
            self.outside = True
            self.left_in.append(self.section)
            return
        self.place, self.far = place, max(self.far, place)
        now = self.section_at(self.far)
        if now != self.section:
            self.section = now
            self.section_changed.emit(now)
        if self.far >= self.length - 4:
            self.running = False
            self.seconds = time.monotonic() - self._since
            self.finished.emit()

    def _part(self, start: float, end: float) -> QPolygonF:
        inner = self.points[bisect.bisect_right(self.at, start):bisect.bisect_left(self.at, end)]
        return QPolygonF([self.point_at(start), *inner, self.point_at(end)])

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.palette()
        base, ink, accent = pal.base().color(), pal.text().color(), pal.highlight().color()
        p.fillRect(self.rect(), base)
        if not self.path:
            return
        cap, join = Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin
        part = self.length / len(WIDTHS)
        for color, more in ((faded(ink, base), 3), (pal.window().color(), 0)):  # an edge, then the path itself
            for i in range(len(WIDTHS)):
                p.setPen(QPen(color, self.width_in(i) + more, Qt.PenStyle.SolidLine, cap, join))
                p.drawPolyline(self._part(i * part, (i + 1) * part))
        if self.far > 0:
            p.setPen(QPen(accent, 3, Qt.PenStyle.SolidLine, cap, join))
            p.drawPolyline(self._part(0, self.far))

        def label(at: QPointF, text: str) -> None:
            f = p.fontMetrics()
            w = f.horizontalAdvance(text) + 10
            y = at.y() + 26 if at.y() + 48 < self.height() else at.y() - 46
            box = QRectF(max(4.0, min(self.width() - w - 4.0, at.x() - w / 2)), y, w, f.height() + 2)
            back = QColor(base)
            back.setAlpha(210)
            p.fillRect(box, back)
            p.setPen(ink)
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)
        if not self.running and self.far == 0:
            p.setPen(QPen(accent, 2))
            p.drawEllipse(self.points[0], 14 * self.scale, 14 * self.scale)
            label(self.points[-1], "End")
            label(self.points[0], "Click here to begin")
        else:
            label(self.points[-1], "End")
        if self.outside:
            p.setPen(QPen(base, 2))
            p.setBrush(accent)
            p.drawEllipse(self.dot, 9, 9)
        p.end()


# ---- the part of the window ----
class GamesMixin:
    _asking = False
    _small = False

    def _build_choices(self) -> QWidget:
        """What to choose before some of them: what the blind test compares, which maze, how many flicks."""
        self.choice = QStackedWidget()
        self._choices: Dict[str, QButtonGroup] = {}
        self._choice_box: Dict[str, QWidget] = {}
        self._game_result = ("", "")
        last = training_stats.load().get(LONG, [])
        flicks = min(FLICKS, key=lambda n: abs(n - last[-1]["of"])) if last else FLICKS[0]
        for e, names, first in ((BLIND, COMPARED, 0), (MAZE, (SURPRISE, *MAZES), 0),
                                (LONG, [f"{n} flicks" for n in FLICKS], FLICKS.index(flicks))):
            box, group = QWidget(), QButtonGroup(self)
            v = QVBoxLayout(box)
            v.setContentsMargins(0, 0, 0, 0)
            v.setSpacing(3)
            for i, name in enumerate(names):
                b = QPushButton(name)
                b.setCheckable(True)
                b.setAutoDefault(False)
                b.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # Space starts
                group.addButton(b, i)
                v.addWidget(b)
            v.addStretch()
            group.button(first).setChecked(True)
            self._choices[e], self._choice_box[e] = group, box
            self.choice.addWidget(box)
        return self.choice

    def _show_choice(self, exercise: str) -> None:
        self.choice.setVisible(exercise in self._choices)
        if exercise in self._choices:
            self.choice.setCurrentWidget(self._choice_box[exercise])

    def _build_answers(self) -> List[QPushButton]:
        self.btn_a, self.btn_b = QPushButton("A Felt Better (A)"), QPushButton("B Felt Better (B)")
        for i, b in enumerate((self.btn_a, self.btn_b)):
            b.setAutoDefault(False)
            b.clicked.connect(lambda _c=False, which=i: self._blind_choice(which))
        return [self.btn_a, self.btn_b]

    def _game_key(self, key: int) -> bool:
        page = self.stack.currentWidget()
        if self._asking and page is self.compare and key in (Qt.Key.Key_A, Qt.Key.Key_B):
            self._blind_choice(0 if key == Qt.Key.Key_A else 1)
        elif page is self.intro and self.now in self._choices and key == Qt.Key.Key_C:
            group = self._choices[self.now]
            group.button((group.checkedId() + 1) % len(group.buttons())).setChecked(True)
        else:
            return False
        return True

    def _game_have(self, game: str) -> str:
        if game != MAZE:
            return ""
        self._own_sniper = training.buttons_for(SNIPER, self._keys, self.picture._model.real_cols, self.before)
        return (f"Hold your Sniper button ({self._own_sniper[0]}) where it gets narrow." if self._own_sniper else
                "None of your buttons is a Sniper button yet, so Kloopy switches Sniper on for the two narrowest parts.")

    # -- starting --
    def _dpi_now(self) -> int:
        hw = self._trial.before.hardware
        return hw.dpi_presets[hw.active_dpi_index % len(hw.dpi_presets)]

    def _start_game(self) -> None:
        self._small = False
        self._game_result = ("", "")
        if self.now == MAZE:
            chosen = self._choices[MAZE].checkedId()
            others = [m for m in MAZES if m != getattr(self, "_kind", None)]  # a surprise isn't the same one twice
            self._kind = MAZES[chosen - 1] if chosen else self._rng.choice(others)
            self._show_maze(maze_path(self._kind, self._rng))
            return

        def begin() -> bool:
            if self._trial is None:
                self._trial = training.Trial(self.client, self._serial)
                self._tel = self.client.probe_telemetry()
            return True
        if not self._try(begin):
            return
        (self._deal_blind if self.now == BLIND else self._deal_speeds)()
        self._begin_round(0)

    def _show_maze(self, path: List[Spot]) -> None:
        self.maze.begin(path)
        self._page(self.maze, f"Follow the path: {self._kind}", "Stay on it. Each part is narrower than the one before.", "Stop the Game",
                   hint=self._game_have(MAZE) + " Space or Enter stops the game, Esc ends the training.")
        self.lbl_last.setText("")

    def _with_dpi(self, dpi: int) -> CustomFwConfig:
        cfg = copy.deepcopy(self._trial.before)
        cfg.hardware.dpi_presets[cfg.hardware.active_dpi_index % len(cfg.hardware.dpi_presets)] = dpi
        return cfg

    def _another(self, mine: int, factors: Sequence[float], least: int) -> int:
        """Another speed that this trackball can have, never the same one."""
        tel = self._tel
        low, high = max(least, tel.dpi_min if tel is not None else 0), min(4000, tel.dpi_max if tel is not None else 4000)
        found = [max(low, min(high, round(mine * f / 50) * 50)) for f in factors]
        return next((d for d in found if abs(d - mine) >= 0.1 * mine), found[-1])

    def _deal_blind(self) -> None:
        """The own setting and another one, as A and B in any order."""
        self._what = COMPARED[self._choices[BLIND].checkedId()]
        mine, hw = self._trial.before, self._trial.before.hardware
        higher = self._rng.random() < 0.5
        if self._what == ACCEL:
            other = copy.deepcopy(mine)
            other.hardware.accel_enabled = not hw.accel_enabled
            names = [f"acceleration {'on' if c.hardware.accel_enabled else 'off'}" for c in (mine, other)]
        elif self._what == POINTER:
            dpi = self._another(self._dpi_now(), (1.35, 0.74) if higher else (0.74, 1.35), 200)
            other = self._with_dpi(dpi)
            names = [f"{d} DPI" for d in (self._dpi_now(), dpi)]
        else:
            other = copy.deepcopy(mine)
            other.hardware.sniper_dpi = self._another(hw.sniper_dpi, (1.6, 0.6) if higher else (0.6, 1.6), 100)
            names = [f"Sniper at {c.hardware.sniper_dpi} DPI" for c in (mine, other)]
        self._small = self._what == SLOW
        self._tried = [(names[0], mine), (names[1], other)]
        self._rng.shuffle(self._tried)
        targets = spots(2, *((0.15, 0.3) if self._small else (0.4, 0.9)), self._rng)
        self._rounds = [Round(letter, targets) for letter in "AB"]

    def _deal_speeds(self) -> None:
        """One target for each speed, in any order and all about as far."""
        tel = self._tel
        speeds = speeds_around(self._dpi_now(), low=tel.dpi_min, high=tel.dpi_max) if tel is not None else \
            speeds_around(self._dpi_now())
        self._rng.shuffle(speeds)
        self._tried = [(f"{d} DPI", self._with_dpi(d)) for d in speeds]
        self._speeds = speeds
        self._rounds = [Round(f"{d} DPI", spots(1, 0.3, 0.5, self._rng)) for d in speeds]

    def _game_round(self) -> None:
        def switch() -> None:
            self._trial.set(self._tried[self._round][1])
            if self.now == BLIND and self._small:
                self._sniper_on()
        self._try(switch)
        if self._gone:
            return
        if self.now == BLIND:
            title = f"Setting {'AB'[self._round]}"
            text = "The same targets. Does it feel better or worse?" if self._round else "Click the targets, and mind how it feels."
        else:
            title = f"Speed {self._round + 1} of {len(self._rounds)}"
            text = "The pointer has another speed now. Click the dot, then the target."
        self._page(self.field, title, text, "Stop the Game", hint="Space or Enter stops the game, Esc ends the training.")
        self.lbl_last.setText("")
        self._show_target()

    # -- the end of a game --
    def _repeat(self) -> None:
        if self.stack.currentWidget() is self.tune_page:
            self._another_round()
        elif self.now in GAMES:
            self._start_game()
        elif self.now == LONG:
            self._start_long()

    def _game_over(self) -> None:
        def own() -> None:
            """The next page is for the pointer as it always is."""
            self._hold_sniper = False
            training.live_off(self.client, self._start_layer)
            self._trial.set(self._trial.before)
        self._try(own)
        if self._gone:
            return
        if self.now == BLIND:
            self._asking = True
            self.compare.setText("A   or   B ?")
            self._page(self.compare, "Which one felt better?", "Go by the feel. Then you see what it was.", "No Difference")
            for b in (self.btn_a, self.btn_b):
                b.show()
            self.btn_keep.hide()
            self.btn_repeat.hide()
            return
        found = []
        for dpi, r in zip(self._speeds, self._rounds):
            x, y = r.targets[0]
            distance = math.hypot((x - 0.5) * self.field.width(), (y - 0.5) * self.field.height())
            found.append([dpi, round(score(distance, 2 * self.field.radius, r.each, r.missed), 2)])
        accel = bool(self._trial.before.hardware.accel_enabled)
        self._record({"speeds": found, "accel": accel})
        scores = training_stats.speed_scores(training_stats.load().get(SPEED, []), accel)
        if self._tel is not None:  # rounds with another trackball may have had other speeds
            scores = {d: v for d, v in scores.items() if self._tel.dpi_min <= d <= self._tel.dpi_max}
        now = self._dpi_now()
        best, words = suggestion(scores, now)
        self._chosen = (f"{best} DPI", self._with_dpi(best)) if best else None
        self._game_result = (words, "")
        self.bars.set_scores({d: scores[d] for d in scores if d in self._speeds or d == best}, best)
        self._page(self.bars, "Your speeds so far", f"{words} The bars show how quick and sure you were: higher is better.",
                   "Leave It as It Was" if best else "Done")
        self._offer_to_keep()

    def _blind_choice(self, which: Optional[int]) -> None:
        self._asking = False
        mine = next(i for i, (_n, cfg) in enumerate(self._tried) if cfg is self._trial.before)
        chosen = None if which is None else self._tried[which]
        self._record({"what": self._what, "chose": chosen[0] if chosen else ""})
        self._chosen = chosen if chosen is not None and which != mine else None
        self.compare.setText("\n\n".join(
            f"{letter} was {name}" + (" (yours)" if i == mine else "") + f"\n{r.each:.1f} s for a target, "
            + (f"{r.missed} missed" if r.missed else "none missed")
            for i, (letter, (name, _c), r) in enumerate(zip("AB", self._tried, self._rounds))))
        title = ("No difference for you" if chosen is None else
                 "You chose your own setting" if which == mine else f"You chose {chosen[0]}")
        self._game_result = (title, "")
        self._page(self.compare, title, "Once can be chance. Try it a few times before you change something.",
                   "Leave It as It Was" if self._chosen else "Done")
        self._offer_to_keep()

    def _offer_to_keep(self) -> None:
        self.btn_keep.setVisible(self._chosen is not None)
        if self._chosen is not None:
            self.btn_keep.setText(f"Keep {self._chosen[0][0].upper()}{self._chosen[0][1:]} (K)")
            self.btn_keep.setToolTip("Stores this one setting on the trackball")

    def _keep_tried(self) -> None:
        name, cfg = self._chosen

        def keep() -> bool:
            self._trial.keep(cfg)
            self.before = copy.deepcopy(self._trial.before)
            return self.before.hardware == cfg.hardware
        stored = self._try(keep)
        if self._gone:
            return
        key = "dpi" if self.now == SPEED else {ACCEL: "accel_enabled", POINTER: "dpi", SLOW: "sniper_dpi"}[self._what]
        self._note_kept(key, f"The trackball now has: {name}." if stored else
                        f"The trackball stored something else than “{name}”: look at its settings.")
        self._exercise_done()

    def _maze_section(self, section: int) -> None:
        if self.now == MAZE and section >= len(WIDTHS) - 2 and not self._own_sniper and not self._hold_sniper:
            self._try(self._sniper_on)

    def _maze_said(self) -> None:
        """While the game runs: how it is going."""
        m = self.maze
        if m.running:
            self.lbl_last.setText(("Outside. Go back to the dot.   " if m.outside else "")
                                  + f"Part {m.section + 1} of {len(WIDTHS)}, left the path {len(m.left_in)}×")

    def _maze_done(self) -> None:
        m = self.maze
        self._game_result = (f"{self._kind}: {m.clean} of {len(WIDTHS)} parts without leaving the path, {m.seconds:.1f} s", "")
        self._round_over()

    def _maze_run(self) -> dict:
        m = self.maze
        return {"right": m.clean, "of": len(WIDTHS), "seconds": round(m.seconds / len(WIDTHS), 2), "missed": [],
                "maze": self._kind}
