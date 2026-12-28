"""Games in the training, started one at a time: a blind test of two settings, finding one's pointer speed, and a maze.

Settings are only tried (training.Trial) and put back, unless the user keeps one. GamesMixin is the part of the
training window that belongs to them.
"""

from __future__ import annotations

import copy
import math
import random
import time
from typing import Dict, List, Optional, Sequence, Tuple

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import QButtonGroup, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from . import training, training_stats
from .canvas import faded
from .custom_channel import CustomFwConfig
from .explain_pictures import BlindPicture, MazePicture, SpeedPicture
from .training import BLIND, GAMES, MAZE, SNIPER, SPEED
from .training_targets import Round, Spot, spots

GAME_NAMES = {BLIND: "Blind test", SPEED: "Find your speed", MAZE: "Maze"}
KEYS = {BLIND: ("B", Qt.Key.Key_B), SPEED: ("F", Qt.Key.Key_F), MAZE: ("M", Qt.Key.Key_M)}
# title, what it is for, more about it, the page for the setting, what to do
GAME_INTROS = {
    BLIND: ("Blind test: A or B?", "Two settings, and you don't know which is which. So you judge by the feel, not by what "
            "you expect.", "Choose what to compare:", "",
            "Two targets with A, the same two with B. Then say which felt better, and see what it was."),
    SPEED: ("Find your speed", "Which pointer speed are you quickest and surest with? Five targets, each with another speed.",
            "Play it three times or more, better on different days: Kloopy adds the rounds up and then suggests a speed.",
            "pointer", "For each target, click the dot in the middle first, then the target. Quick, but without missing."),
    MAZE: ("Maze", "A path in five parts, each narrower than the one before. For a steady hand, and for practising Sniper.",
           "", "buttons", "Click the dot at the start, then follow the path without holding a button. Outside? Go back to the dot."),
}
ACCEL, POINTER, SLOW = "Pointer acceleration", "Pointer speed", "Sniper speed"
CHOICES = (ACCEL, POINTER, SLOW)
SPEEDS = (400, 600, 800, 1000, 1200, 1600, 2000, 2400, 3200)  # always the same ones, so that rounds add up
ROUNDS = 3  # of a speed before it counts
CLEARLY = 1.05  # so much better than the speed now, or it isn't worth changing
WIDTHS = (44, 34, 26, 19, 13)  # of the maze's parts, in pixels


def game_pictures():
    return (BLIND, BlindPicture), (SPEED, SpeedPicture), (MAZE, MazePicture)


# ---- find your speed ----
def speeds_around(now: int, count: int = 5) -> List[int]:
    """The nearest ones to the speed in use, by ratio."""
    near = sorted(SPEEDS, key=lambda d: abs(math.log(d / max(1, now))))[:count]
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


# ---- the maze ----
def maze_path(rng: random.Random) -> List[Spot]:
    """Corners from left to right, up and down in turn, so that the parts never cross."""
    up = rng.random() < 0.5
    path = []
    for i in range(len(WIDTHS) + 1):
        y = rng.uniform(0.12, 0.38) if up else rng.uniform(0.62, 0.88)
        path.append((0.07 + 0.86 * i / len(WIDTHS), y))
        up = not up
    return path


def along(p: QPointF, a: QPointF, b: QPointF) -> Tuple[float, float]:
    """How far along the line from a to b (0…1), and how far beside it."""
    d = b - a
    t = max(0.0, min(1.0, QPointF.dotProduct(p - a, d) / max(1e-6, QPointF.dotProduct(d, d))))
    off = p - (a + d * t)
    return t, math.hypot(off.x(), off.y())


class MazeField(QFrame):
    """The pointer has to stay on the path. Where it left, a dot waits for it."""

    finished = pyqtSignal()
    section_changed = pyqtSignal(int)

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
        self.section, self.far = 0, 0.0  # how far on it, 0…1
        self.left_in: List[int] = []  # the part, each time the path was left
        self.seconds = 0.0
        self._since = 0.0
        self._last: Optional[QPointF] = None
        self.update()

    def corner(self, i: int) -> QPointF:
        x, y = self.path[i]
        return QPointF(x * self.width(), y * self.height())

    @property
    def dot(self) -> QPointF:
        a, b = self.corner(self.section), self.corner(self.section + 1)
        return a + (b - a) * self.far

    @property
    def clean(self) -> int:
        return len(WIDTHS) - len(set(self.left_in))

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if self.path and not self.running and event.button() == Qt.MouseButton.LeftButton:
            off = event.position() - self.corner(0)
            if math.hypot(off.x(), off.y()) <= WIDTHS[0] / 2:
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

    def _on(self, p: QPointF, section: int) -> Optional[float]:
        t, beside = along(p, self.corner(section), self.corner(section + 1))
        return t if beside <= WIDTHS[section] / 2 else None

    def _step(self, p: QPointF) -> None:
        if self.outside:
            off = p - self.dot
            self.outside = math.hypot(off.x(), off.y()) > max(8.0, WIDTHS[self.section] / 2)
            return
        t = self._on(p, self.section)
        last = self.section == len(WIDTHS) - 1
        if not last and self.far > 0.8:
            further = self._on(p, self.section + 1)
            if further is not None and (t is None or t > 0.99):
                self.section, self.far = self.section + 1, further
                self.section_changed.emit(self.section)
                return
        if t is None:
            self.outside = True
            self.left_in.append(self.section)
            return
        self.far = max(self.far, t)
        if last and self.far >= 0.98:
            self.running = False
            self.seconds = time.monotonic() - self._since
            self.finished.emit()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.palette()
        base, ink, accent = pal.base().color(), pal.text().color(), pal.highlight().color()
        p.fillRect(self.rect(), base)
        if not self.path:
            return
        soft = faded(ink, base)
        cap, join = Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin
        for color, more in ((soft, 3), (pal.window().color(), 0)):  # an edge, then the path itself
            for i, width in enumerate(WIDTHS):
                p.setPen(QPen(color, width + more, Qt.PenStyle.SolidLine, cap, join))
                p.drawLine(self.corner(i), self.corner(i + 1))
        p.setPen(QPen(accent, 3, Qt.PenStyle.SolidLine, cap, join))
        for i in range(self.section):
            p.drawLine(self.corner(i), self.corner(i + 1))
        p.drawLine(self.corner(self.section), self.dot)
        p.setPen(ink)
        end = self.corner(len(WIDTHS))
        p.drawText(QRectF(end.x() - 40, end.y() + 12, 80, 20), Qt.AlignmentFlag.AlignCenter, "End")
        if not self.running and self.section == 0 and self.far == 0:
            at = self.corner(0)
            p.setPen(QPen(accent, 2))
            p.drawEllipse(at, 14, 14)
            p.setPen(ink)
            p.drawText(QRectF(max(2.0, at.x() - 60), at.y() + 26, 160, 20),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "Click here to begin")
        elif self.outside:
            p.setPen(QPen(base, 2))
            p.setBrush(accent)
            p.drawEllipse(self.dot, 9, 9)
        p.end()


# ---- the part of the window ----
class GamesMixin:
    _asking = False
    _small = False

    def _build_games(self) -> QWidget:
        """The buttons that start a game, for the first and the last page."""
        if not hasattr(self, "_game_buttons"):
            self._game_buttons: List[Tuple[QPushButton, str]] = []
            self._game_result = ("", "")
        box = QWidget()
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        title = QLabel("Games:")
        title.setStyleSheet("font-weight: 600;")
        row.addWidget(title)
        for game in GAMES:
            b = QPushButton(f"{GAME_NAMES[game]} ({KEYS[game][0]})")
            b.setAutoDefault(False)
            b.clicked.connect(lambda _c=False, g=game: self.again(g))
            self._game_buttons.append((b, game))
            row.addWidget(b)
        row.addStretch()
        return box

    def _build_choice(self) -> QWidget:
        """What the blind test compares."""
        self.choice = QWidget()
        v = QVBoxLayout(self.choice)
        v.setContentsMargins(0, 0, 0, 0)
        self._choices = QButtonGroup(self)
        for i, what in enumerate(CHOICES):
            b = QPushButton(f"{what} ({i + 1})")
            b.setCheckable(True)
            b.setAutoDefault(False)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # Space starts
            self._choices.addButton(b, i)
            v.addWidget(b)
        self._choices.button(0).setChecked(True)
        return self.choice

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
        elif page is self.intro and self.now == BLIND and Qt.Key.Key_1 <= key <= Qt.Key.Key_3:
            self._choices.button(key - Qt.Key.Key_1).setChecked(True)
        elif page in (self.start_page, self.end_page) and not self._gone:
            for b, game in self._game_buttons:
                if key == KEYS[game][1] and b.isEnabled() and not b.window().isHidden() and page.isAncestorOf(b):
                    b.click()
                    return True
            return False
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
            self.maze.begin(maze_path(self._rng))
            self._page(self.maze, "Follow the path", "Stay on it. Each part is narrower than the one before.", "Stop the Game",
                       hint=self._game_have(MAZE) + " Space or Enter stops the game, Esc ends the training.")
            self.lbl_last.setText("")
            return

        def begin() -> bool:
            if self._trial is None:
                self._trial = training.Trial(self.client, self._serial)
            return True
        if not self._try(begin):
            return
        (self._deal_blind if self.now == BLIND else self._deal_speeds)()
        self._begin_round(0)

    def _with_dpi(self, dpi: int) -> CustomFwConfig:
        cfg = copy.deepcopy(self._trial.before)
        cfg.hardware.dpi_presets[cfg.hardware.active_dpi_index % len(cfg.hardware.dpi_presets)] = dpi
        return cfg

    def _deal_blind(self) -> None:
        """The own setting and another one, as A and B in any order."""
        self._what = CHOICES[self._choices.checkedId()]
        mine, hw = self._trial.before, self._trial.before.hardware
        higher = self._rng.random() < 0.5
        if self._what == ACCEL:
            other = copy.deepcopy(mine)
            other.hardware.accel_enabled = not hw.accel_enabled
            names = [f"acceleration {'on' if c.hardware.accel_enabled else 'off'}" for c in (mine, other)]
        elif self._what == POINTER:
            dpi = round(self._dpi_now() * (1.35 if higher else 0.74) / 50) * 50
            other = self._with_dpi(max(200, min(4000, dpi)))
            names = [f"{d} DPI" for d in (self._dpi_now(), max(200, min(4000, dpi)))]
        else:
            other = copy.deepcopy(mine)
            other.hardware.sniper_dpi = max(100, min(4000, round(hw.sniper_dpi * (1.6 if higher else 0.6) / 50) * 50))
            names = [f"Sniper at {c.hardware.sniper_dpi} DPI" for c in (mine, other)]
        self._small = self._what == SLOW
        self._tried = [(names[0], mine), (names[1], other)]
        self._rng.shuffle(self._tried)
        targets = spots(2, *((0.15, 0.3) if self._small else (0.4, 0.9)), self._rng)
        self._rounds = [Round(letter, targets) for letter in "AB"]

    def _deal_speeds(self) -> None:
        """One target for each speed, in any order and all about as far."""
        speeds = speeds_around(self._dpi_now())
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
        if self.now in GAMES:
            self._start_game()
        else:
            self._start_acceleration()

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
        self._record({"speeds": found})
        scores = training_stats.speed_scores(training_stats.load().get(SPEED, []))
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
        if stored:
            self._kept = f"The trackball now has: {name}."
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
        self._record({"right": m.clean, "of": len(WIDTHS), "seconds": round(m.seconds / len(WIDTHS), 2), "missed": []})
        self._game_result = (f"{m.clean} of {len(WIDTHS)} parts without leaving the path, {m.seconds:.1f} s", "")
        self._exercise_done()
