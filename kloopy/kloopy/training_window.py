"""The training: a window that shows in short exercises what the ball can do. What the trackball's side needs
(what the firmware can do, putting things back) is in training.py.

Most exercises only switch things that are never stored: practice mode, where gestures are reported and not
carried out, Drag Scroll and Sniper. Acceleration tries a setting without storing it (training.Trial) and puts it
back, unless the user keeps it. The button map isn't touched. Some trackball buttons change a setting themselves
(Cycle DPI), so the last page reads the settings again and says what is different.

No exercise has more than STEPS steps, and Space skips all of it. Before each there is a page with a moving picture
and how to set it up. Results are kept on this computer (training_stats.py).

The window blocks the main window. That holds back everything there that would write: _settings_tick(), Save, Undo,
switching the profile, also from the guide's menu, all of them look for an open modal window. It uses the main
window's connection, so the button test and the Trackball Info page have to let go of theirs meanwhile.

In practice mode the pointer stands still: Space or Enter skips, Esc ends. The firmware ends that mode at any
trackball button. Most people hold one for a gesture out of habit, so it is switched on again at once and holding a
button works just as well; two quick presses pause and give the pointer back. So does P. Each button shows its key.
"""

from __future__ import annotations

import copy
import logging
import math
import random
import time
from typing import Callable, Dict, FrozenSet, List, Optional, Sequence, Tuple

from PyQt6.QtCore import QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from . import long_flicks, trackball_names, training, training_stats
from .basic_ui import heading, muted
from .canvas import TrackballCanvas, faded
from .custom_channel import (
    AUTO_LEARN,
    AUTO_PRACTICE,
    EVT_GESTURE_AUTO,
    EVT_GESTURE_END,
    EVT_GESTURE_MOVE,
    EVT_GESTURE_START,
    LONG_MAX,
    LONG_MIN,
    GESTURE_NONE,
    RT_ACTION_ON,
    RT_TARGET_DRAG_SCROLL,
    RT_TARGET_SNIPER,
    CustomChannelClient,
    CustomFwConfig,
)
from .devices import GESTURE_ARROWS, buttons_only
from .explain_pictures import AccelerationPicture, DragScrollPicture, GesturePicture, LongFlickPicture, Movie, SniperPicture
from .flash_settings import changed_parts
from .hid_device import HidDeviceError
from .hud import LEASE_S, RENEW_MS, DeviceLink, GestureRing, HudSettings, pause_guide
from .log_pane import get_logger
from .plain_text import QMessageBox
from .training import ACCELERATION, BLIND, DIRECTIONS, GAMES, LONG, MAZE, NEWER, NO_KLOOPY, OWN_GESTURES, SCROLL, SNIPER, SPEED
from .training_games import FLICKS, GAME_INTROS, GAME_NAMES, GamesMixin, MazeField, SpeedBars, game_pictures
from .ball_speed import counts_per_pixel
from .kde_mouse import KdeMouseError, KdeMouseSettings
from .training_targets import Round, TargetField, spots
from .training_tune import KNOBS
from .training_tune_window import TuneMixin

SEEN_KEY = "training_seen"  # in the UI state: the line in the main window is done with
NAMES = {DIRECTIONS: "Directions", OWN_GESTURES: "Your gestures", SCROLL: "Scrolling", SNIPER: "Sniper",
         ACCELERATION: "Acceleration", LONG: "Short and long", **GAME_NAMES}
ORDER = (DIRECTIONS, OWN_GESTURES, SCROLL, SNIPER, ACCELERATION, LONG)
WAYS = ("to the right", "down and to the right", "down", "down and to the left", "to the left",
        "up and to the left", "up", "up and to the right")
# before each exercise: title, what it is for, how to set it up, the page for that
INTROS = {
    DIRECTIONS: ("One flick, one action", "Hold a button and flick the ball: each of eight directions does something, such as "
                 "going back or showing all windows. Your hand stays where it is.",
                 "On the Buttons page, give a button the action “Mouse Gestures”.", "buttons"),
    OWN_GESTURES: ("Your gestures", "These are yours now. Have a look, then the names go away and you flick from memory.",
                   "On the Gestures page, click a direction to give it another action. Start with three or four that you "
                   "use all day.", "gestures"),
    SCROLL: ("Scroll with the ball", "Quicker than a wheel in long pages, and it goes sideways too, in tables or a timeline.",
             "On the Buttons page, give a button the action “Drag Scroll”. Too fast? Raise the scroll divisor on the "
             "Pointer & Scrolling page.", "buttons"),
    SNIPER: ("Sniper: a steady hand", "Makes the pointer slow while you hold a button, for small targets: the edge of a "
             "window, or one pixel in a picture.", "On the Buttons page, give a button the action “Sniper / Precision DPI”. "
             "Its speed is on the Pointer & Scrolling page; about a third of your normal one is a good start.", "buttons"),
    ACCELERATION: ("Pointer acceleration", "One speed for both: roll slowly and the pointer gets precise, roll fast and it "
                   "crosses the screen.", "On the Pointer & Scrolling page, switch on “Pointer acceleration”. Switch off "
                   "the one in your system, so that only one of them works.", "pointer"),
    LONG: ("Short and long flicks", "The same directions, but a long flick can do something else than a short "
           "one: twice as many gestures.", "Your results show whether the two can be told apart, and where short should end. Firmware "
           "with all features, from Kloopy 0.7 on, can use it. Kloopy raises the flick distance for it and puts it back.\n\nHow many in "
           "one round (C):", ""),
    **GAME_INTROS,
}
PAGE_NAMES = {"buttons": "Buttons", "gestures": "Gestures", "pointer": "Pointer & Scrolling"}
STEPS = 5  # at most, in each exercise
TICK_MS = 25
SHOW_S = 0.7  # how long a right answer is shown before the next task
TWICE_S = 0.5  # two presses within this time pause
REST_S = 170  # the firmware ends practice mode after 180 s without movement (PK_GESTURE_LEARN_MS)
STATE_S = 0.5  # between two looks whether Drag Scroll is still on
STILL_S = 0.6  # without movement for this long: stopped


def own_labels(link: DeviceLink) -> Dict[int, str]:
    """Direction → what the gesture does on layer 0, without the empty ones."""
    ways = range(0, 8, 2) if link.four_way else range(8)
    labels = link.labels_for(0)
    return {d: labels[d][0] for d in ways if labels[d][0]}


class Flicks:
    """Tasks answered with a flick: (what is asked, the directions that are right, whether the ring shows
    them from the start). A wrong one shows the way and is asked for again."""

    def __init__(self, tasks: Sequence[Tuple[str, FrozenSet[int], bool]]) -> None:
        self.tasks, self.at = list(tasks), 0
        self.first_try = 0
        self._tried = False  # a wrong answer to this one already
        self.missed: List[str] = []  # what was asked, not right at the first try
        self.shown = self._ask()

    def _ask(self) -> bool:
        return not self.done and self.tasks[self.at][2]

    @property
    def done(self) -> bool:
        return self.at >= len(self.tasks)

    @property
    def asked(self) -> str:
        return self.tasks[self.at][0]

    @property
    def right(self) -> FrozenSet[int]:
        return self.tasks[self.at][1]

    def miss(self) -> None:
        if self.asked not in self.missed:
            self.missed.append(self.asked)

    def answer(self, direction: int) -> bool:
        if direction in self.right:
            self.first_try += not self._tried
            return True
        self._tried = self.shown = True
        self.miss()
        return False

    def next(self) -> None:
        self.at, self._tried = self.at + 1, False
        self.shown = self._ask()


WEAK = 2  # so many of the tasks are what went wrong lately


def direction_tasks(four_way: bool, rng: random.Random, weak: Sequence[str] = ()) -> List[Tuple[str, FrozenSet[int], bool]]:
    """Different directions, mixed, with the ones that went wrong lately; with four, one comes a second time."""
    ways = list(range(0, 8, 2) if four_way else range(8))
    mixed = [d for w in weak for d in ways if WAYS[d] == w][:WEAK]
    mixed += rng.sample([d for d in ways if d not in mixed], min(STEPS, len(ways)) - len(mixed))
    rng.shuffle(mixed)
    while len(mixed) < STEPS:
        mixed.append(rng.choice([d for d in ways if d != mixed[-1]]))
    return [(WAYS[d], frozenset({d}), True) for d in mixed]


def long_tasks(four_way: bool, rng: random.Random, count: int = STEPS) -> List[Tuple[str, FrozenSet[int], bool]]:
    """Short and long ones mixed. The answer is the direction, and 8 more for a long flick."""
    longs = [i < count // 2 for i in range(count - count % 2)] + [rng.random() < 0.5] * (count % 2)
    rng.shuffle(longs)
    ways = [rng.randrange(0, 8, 2 if four_way else 1) for _ in longs]
    return [(f"{'long' if is_long else 'short'} {WAYS[d]}", frozenset({d + 8 * is_long}), True)
            for d, is_long in zip(ways, longs)]


def gesture_tasks(labels: Dict[int, str], rng: random.Random, weak: Sequence[str] = ()) -> List[Tuple[str, FrozenSet[int], bool]]:
    """Some of the actions, each once; one that is on two directions is right with either."""
    names = list(dict.fromkeys(labels.values()))
    rng.shuffle(names)
    names.sort(key=lambda n: n not in [w for w in weak if w in names][:WEAK])
    names = names[:STEPS]
    rng.shuffle(names)
    return [(name, frozenset(d for d, n in labels.items() if n == name), False) for name in names]


class ScrollStrip(QFrame):
    """A long sheet with a mark on it. Scroll until the mark lies in the band, then stop."""

    HALF = 26  # of the band
    STEP = 40  # pixels for one notch of a wheel

    def __init__(self, rng: random.Random) -> None:
        super().__init__()
        self._rng = rng
        self.offset, self.mark = 0.0, 0.0
        self.moved_at: Optional[float] = None  # since this mark was set
        self.setMinimumSize(320, 260)
        self.setAccessibleName("A sheet to scroll, with a mark on it")

    def new_mark(self) -> None:
        away = self._rng.choice((-1, 1)) * self._rng.uniform(500, 1400)
        self.mark, self.moved_at = self.offset + away, None
        self.update()

    def scroll_by(self, pixels: float) -> None:
        if pixels:
            self.offset -= pixels  # up shows what lies above
            self.moved_at = time.monotonic()
            self.update()

    @property
    def away(self) -> float:
        """From the middle of the band to the mark; positive: further down."""
        return self.mark - self.offset

    def stopped(self) -> bool:
        return self.moved_at is not None and time.monotonic() - self.moved_at >= STILL_S

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.palette()
        base, text, accent = pal.base().color(), pal.text().color(), pal.highlight().color()
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), base)
        mid = h / 2
        band = QRectF(8, mid - self.HALF, w - 16, 2 * self.HALF)
        tint = QColor(accent)
        tint.setAlpha(45)
        p.setBrush(tint)
        p.setPen(QPen(accent, 2, Qt.PenStyle.DashLine))
        p.drawRoundedRect(band, 8, 8)
        # lines and numbers on the sheet, so that the movement can be seen
        soft = faded(text, base)
        p.setPen(soft)
        gap = 60
        first = int((self.offset - mid) // gap)
        for i in range(first, first + h // gap + 3):
            y = i * gap - self.offset + mid
            p.drawLine(24, int(y), 60 if i % 5 else 100, int(y))
            if i % 5 == 0:
                p.drawText(QRectF(108, y - 10, 80, 20), Qt.AlignmentFlag.AlignVCenter, str(i))
        y = mid + self.away
        f = QFont(self.font())
        f.setBold(True)
        p.setFont(f)
        if -20 < y < h + 20:
            p.setPen(QPen(text, 3))
            p.drawLine(int(w * 0.3), int(y), int(w * 0.7), int(y))
            p.drawText(QRectF(w * 0.71, y - 12, w * 0.25, 24), Qt.AlignmentFlag.AlignVCenter, "◀ Mark")
        else:
            up = y < 0
            p.setPen(text)
            p.drawText(QRectF(0, 6 if up else h - 30, w, 24), Qt.AlignmentFlag.AlignCenter,
                       "▲ The mark is further up" if up else "▼ The mark is further down")
        p.end()


class Trend(QWidget):
    """The seconds of the last runs as bars, the newest in colour. Shorter is quicker."""

    RUNS = 10

    def __init__(self, values: Sequence[float]) -> None:
        super().__init__()
        self.values = list(values)[-self.RUNS:]
        self.setFixedSize(self.RUNS * 9, 30)
        self.setToolTip("Seconds for each step, your last rounds. Shorter is quicker.")
        self.setAccessibleName("Seconds for each step, oldest first: " + ", ".join(f"{v:.1f}" for v in self.values))

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        pal = self.palette()
        top = max(self.values, default=0) or 1
        p.setPen(Qt.PenStyle.NoPen)
        for i, v in enumerate(self.values):
            h = max(2.0, v / top * self.height())
            c = QColor(pal.highlight().color() if i == len(self.values) - 1 else pal.windowText().color())
            if i < len(self.values) - 1:
                c.setAlpha(80)
            p.fillRect(QRectF(i * 9, self.height() - h, 7, h), c)
        p.end()


class _Link(DeviceLink):
    """The guide's reader, over the main window's connection. Its stop() is never called: that would end the event
    lease, and there is only one, the guide's too. It runs out by itself."""

    sets_action_names = False


class TrainingWindow(TuneMixin, GamesMixin, QDialog):
    """device: the main window's connected trackball. backup(): saves one and returns its path. open_page(key):
    a page of the main window, after closing this one. changed: settings aren't what they were at the start."""

    changed = pyqtSignal()

    def __init__(self, device, called: str, backup: Callable[[], Optional[str]], open_page: Callable[[str], None],
                 parent: Optional[QWidget] = None, rng: Optional[random.Random] = None,
                 serial: Optional[str] = None,
                 kde_mouse: Callable[[], Optional[KdeMouseSettings]] = lambda: None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Training")
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.resize(900, 640)
        self.setMinimumSize(620, 630)
        self.device, self._open_page, self._rng = device, open_page, rng or random.Random()
        self.link = _Link(device, "training")
        self.client = self.link.client
        self.before: Optional[CustomFwConfig] = None
        self.locked = {e: NO_KLOOPY for e in ORDER + GAMES}
        self.results: Dict[str, Tuple[str, str]] = {}  # exercise → (result, what is left to learn)
        self.now: Optional[str] = None  # the exercise on screen
        self.flicks: Optional[Flicks] = None
        self._serial, self._kde_mouse = serial, kde_mouse
        self._rounds: List[Round] = []  # Sniper and Acceleration
        self._round = 0
        self._trial: Optional[training.Trial] = None
        self._other: Optional[CustomFwConfig] = None  # the settings with acceleration the other way round
        self._kept = ""  # what the user chose to store
        self._not_back = False
        self._skipped = False
        self._keys: List[List[int]] = []
        self._mine_first = self._rng.random() < 0.5  # which setting comes first; the second round is easier
        self._times: List[float] = []  # seconds for each right answer or mark
        self._asked_at = 0.0
        self._ready = False  # a backup was saved, so an exercise can start
        self._hold_sniper = False  # switched on again when a Sniper button is let go of
        self._stroke = long_flicks.Stroke()
        self._flown: List[Tuple[bool, float]] = []  # short and long: this round's flicks
        self._todo: List[str] = []
        self._again: List[Tuple[int, QPushButton]] = []  # on the last page: key → button
        self._start_layer: Optional[int] = None
        self._paused_outside = False
        self._events = self._paused = self._gone = self._ended = False
        self._practising = False  # the trackball has said that practice mode is on
        self._pressed_at = self._moved_at = -1000.0
        self._next_at: Optional[float] = None  # a right answer is being shown until then
        self._renew_at = self._state_at = self._pause_at = 0.0
        self._build()
        self._prepare(called, backup)
        self._timer = QTimer(self)
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self.tick)
        self._timer.start()

    # ---- the pages ----
    def _build(self) -> None:
        v = QVBoxLayout(self)
        v.setContentsMargins(24, 18, 24, 18)
        v.setSpacing(10)
        v.addLayout(self._build_nav())
        self.lbl_title = heading("", 1.7)
        self.lbl_title.setTextFormat(Qt.TextFormat.PlainText)
        v.addWidget(self.lbl_title)
        self.lbl_text = QLabel()
        self.lbl_text.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_text.setWordWrap(True)
        v.addWidget(self.lbl_text)
        v.addWidget(self._build_tune_bar())
        self.stack = QStackedWidget()
        beside = QHBoxLayout()
        beside.setSpacing(0)
        beside.addWidget(self.stack, stretch=1)
        v.addLayout(beside, stretch=1)

        self.start_page = QWidget()
        row = QHBoxLayout(self.start_page)
        model = buttons_only(self.device.model)
        picture = self.picture = TrackballCanvas(model=model)
        picture.set_model(model)
        picture.setMinimumSize(180, 200)
        picture.set_show_codes(False)
        picture.set_wheel_turn_labels("", "")
        picture._selected_col = -1
        picture.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        picture.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        row.addWidget(picture, stretch=2)
        side = QVBoxLayout()
        side.addStretch()
        self._checks = QVBoxLayout()
        self._checks.setSpacing(12)
        side.addLayout(self._checks)
        side.addStretch()
        row.addLayout(side, stretch=3)
        self.stack.addWidget(self.start_page)

        dark = self.palette().window().color().lightness() < 128
        look = HudSettings(style="pie", theme="dark" if dark else "light", show_keys=False)
        self.intro = QWidget()
        row = QHBoxLayout(self.intro)
        row.setSpacing(24)
        self._movies = QStackedWidget()
        self._movie: Dict[str, QWidget] = {}
        for e, kind in ((DIRECTIONS, GesturePicture), (SCROLL, DragScrollPicture), (SNIPER, SniperPicture),
                        (ACCELERATION, AccelerationPicture), (LONG, LongFlickPicture), *game_pictures()):
            self._movie[e] = Movie(kind(), loop=True, key="P")
        self.overview = GestureRing("embedded", 360, parent=self)  # one's own gestures, to look at
        self.overview.apply_look(look)
        self._movie[OWN_GESTURES] = self.overview
        for w in self._movie.values():
            self._movies.addWidget(w)
        row.addWidget(self._movies, stretch=3)
        words = QVBoxLayout()
        words.addStretch()
        self.lbl_setup_title = QLabel("Set it up")
        self.lbl_setup_title.setStyleSheet("font-weight: 600;")
        words.addWidget(self.lbl_setup_title)
        self.lbl_have, self.lbl_setup = QLabel(), QLabel()
        for lbl in (self.lbl_have, self.lbl_setup):
            lbl.setTextFormat(Qt.TextFormat.PlainText)
            lbl.setWordWrap(True)
            words.addWidget(lbl)
        self.btn_setup = QPushButton()
        self.btn_setup.setAutoDefault(False)
        self.btn_setup.setToolTip("Ends the training")
        self.btn_setup.clicked.connect(lambda: self._leave_for(INTROS[self.now][3]))
        line = QHBoxLayout()
        line.addWidget(self.btn_setup)
        line.addStretch()
        words.addLayout(line)
        words.addWidget(self._build_choices())
        words.addStretch()
        row.addLayout(words, stretch=2)
        self.stack.addWidget(self.intro)

        self.ring = GestureRing("embedded", 360, parent=self)
        self.ring.setMinimumSize(240, 240)
        self.ring.apply_look(look)
        self.stack.addWidget(self.ring)
        self.rings = long_flicks.TwoRings()
        self.stack.addWidget(self.rings)
        self.spread = long_flicks.Spread()
        self.stack.addWidget(self.spread)
        self.strip = ScrollStrip(self._rng)
        self.stack.addWidget(self.strip)
        self.field = TargetField()
        self.field.clicked.connect(self._clicked)
        self.stack.addWidget(self.field)
        self.compare = QLabel()
        self.compare.setTextFormat(Qt.TextFormat.PlainText)
        self.compare.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.compare.setWordWrap(True)
        big = QFont(self.compare.font())
        big.setPointSizeF(big.pointSizeF() * 1.3)
        self.compare.setFont(big)
        self.stack.addWidget(self.compare)
        self.stack.addWidget(self._build_tune_page())
        beside.addWidget(self._build_curve())
        self.bars = SpeedBars()
        self.stack.addWidget(self.bars)
        self.maze = MazeField()
        self.maze.finished.connect(self._maze_done)
        self.maze.section_changed.connect(self._maze_section)
        self.stack.addWidget(self.maze)
        self.end_page = QWidget()
        end = QVBoxLayout(self.end_page)
        end.addStretch()
        self._results = QGridLayout()
        self._results.setHorizontalSpacing(20)
        self._results.setVerticalSpacing(14)
        self._results.setColumnStretch(2, 1)
        end.addLayout(self._results)
        self.btn_clear = QPushButton("Delete These Statistics…")
        self.btn_clear.setAutoDefault(False)
        self.btn_clear.setFlat(True)
        self.btn_clear.setToolTip("They are kept on this computer only")
        self.btn_clear.clicked.connect(self._clear_stats)
        line = QHBoxLayout()
        line.addStretch()
        line.addWidget(self.btn_clear)
        end.addSpacing(8)
        end.addLayout(line)
        end.addStretch()
        self.stack.addWidget(self.end_page)

        self.lbl_last = QLabel()  # how it is going, in words
        self.lbl_last.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_last.setWordWrap(True)
        self.lbl_last.setStyleSheet("font-weight: 600;")
        v.addWidget(self.lbl_last)
        self.lbl_hint = QLabel()
        self.lbl_hint.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_hint.setWordWrap(True)
        v.addWidget(self.lbl_hint)
        buttons = QHBoxLayout()
        self.btn_end = QPushButton("Close")
        self.btn_end.setAutoDefault(False)
        self.btn_end.clicked.connect(self._end_clicked)
        self.btn_pause = QPushButton("Pause (P)")
        self.btn_pause.setAutoDefault(False)
        self.btn_pause.setToolTip("Gives the pointer back")
        self.btn_pause.clicked.connect(self._toggle_pause)
        self.btn_page = QPushButton("Open the Gestures Page (G)")
        self.btn_page.setAutoDefault(False)
        self.btn_page.clicked.connect(lambda: self._leave_for("gestures"))
        self.btn_repeat = QPushButton("Try Both Again (T)")
        self.btn_repeat.setAutoDefault(False)
        self.btn_repeat.clicked.connect(self._repeat)
        self.btn_keep = QPushButton()
        self.btn_keep.setAutoDefault(False)
        self.btn_keep.clicked.connect(self._keep)
        self.btn_skip = QPushButton("Skip This One (S)")
        self.btn_skip.setAutoDefault(False)
        self.btn_skip.clicked.connect(self._skip)
        self.btn_go = QPushButton("Start")
        self.btn_go.setDefault(True)
        self.btn_go.setMinimumWidth(130)
        self.btn_go.clicked.connect(self._go)
        buttons.addWidget(self.btn_end)
        buttons.addStretch()
        buttons.addWidget(self.btn_page)
        buttons.addWidget(self.btn_pause)
        for b in self._build_answers():
            buttons.addWidget(b)
        buttons.addWidget(self.btn_repeat)
        buttons.addWidget(self.btn_keep)
        buttons.addWidget(self.btn_skip)
        buttons.addWidget(self.btn_go)
        v.addLayout(buttons)

    def _build_nav(self) -> QGridLayout:
        """Every exercise and game, to go straight to it. The number is its key: in some of them the pointer stands
        still."""
        grid = QGridLayout()
        grid.setHorizontalSpacing(4)
        grid.setVerticalSpacing(2)
        self._nav: Dict[str, QPushButton] = {}
        for row, (name, which) in enumerate((("Exercises", ORDER), ("Games", GAMES))):
            title = QLabel(name)
            grid.addWidget(title, row, 0)
            line = QHBoxLayout()
            line.setSpacing(4)
            for e in which:
                b = self._nav[e] = QPushButton()
                b.setCheckable(True)
                b.setFlat(True)
                b.setAutoDefault(False)
                b.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # Space is for the big button
                b.clicked.connect(lambda _c=False, k=e: self._select(k))
                line.addWidget(b)
            line.addStretch()
            grid.addLayout(line, row, 1)
        grid.setColumnStretch(1, 1)
        return grid

    def _show_nav(self) -> None:
        for i, (e, b) in enumerate(self._nav.items()):
            b.setText(f"{i + 1} {NAMES[e]}" + (" ✓" if e in self.results and e != self.now else ""))
            b.setChecked(e == self.now)
            b.setEnabled(self._ready and not self.locked[e] and not self._gone)
            b.setToolTip(self.locked[e])
            b.setStyleSheet("font-weight: 600;" if e == self.now else "")

    def _select(self, exercise: str) -> None:
        """Straight to this one; after an exercise the ones behind it follow that weren't done yet."""
        if not self._nav[exercise].isEnabled():
            return
        self._todo = [exercise]
        if exercise in ORDER:
            behind = ORDER[ORDER.index(exercise) + 1:]
            self._todo += [e for e in self._planned() if e in behind and e not in self.results]
        self._next_exercise()

    def _page(self, page: QWidget, title: str, text: str, go: str, end: str = "End Training", hint: str = "") -> None:
        self.stack.setCurrentWidget(page)
        self.lbl_title.setText(title)
        self.lbl_text.setText(text)
        self.lbl_hint.setText(hint)
        self.lbl_hint.setVisible(bool(hint))
        self.lbl_last.setVisible(page in (self.intro, self.ring, self.rings, self.strip, self.field, self.maze))
        self.btn_go.setText(f"{go} (Space)")
        self.btn_go.setVisible(bool(go))
        self.btn_end.setText(f"{end} (Esc)")
        self.btn_pause.setVisible(page in (self.ring, self.rings, self.strip) and not self._paused)
        self.btn_end.setVisible(bool(end))
        self.btn_repeat.setText("Try Again (T)" if self.now in GAMES else "Try Both Again (T)")
        self.btn_repeat.setVisible(page in (self.compare, self.bars))
        self.btn_keep.setVisible(page in (self.compare, self.bars))
        for b in (self.btn_a, self.btn_b):
            b.hide()  # _ask_blind() shows them
        self.btn_skip.setVisible(page is self.intro)
        self.btn_page.setVisible(page is self.end_page and not self._gone)
        self._show_nav()
        self._show_tune_bar()
        self._show_curve()
        self.btn_go.setFocus()

    def _planned(self) -> List[str]:
        return [e for e in ORDER if not self.locked[e]]

    # ---- before the start ----
    def _prepare(self, called: str, backup: Callable[[], Optional[str]]) -> None:
        saved = problem = ""
        try:
            tel = self.client.probe_telemetry()
            if tel is not None:
                self.before = self.client.read_all()
                self._start_layer = tel.active_layer
                self._events = tel.has_events and self.link.start()
            own = len(own_labels(self.link)) if self._events else 8
            self.locked = {e: why for e, why in training.locked(tel, self.before, own).items() if e in ORDER + GAMES}
            keys = [list(r) for r in self.device.get_keymap()]
            self._keys = keys
            self.picture.set_layer_state(0, keys[0])
            if self._planned():
                saved = backup() or ""
                problem = "" if saved else "No backup was saved."
        except (HidDeviceError, OSError) as exc:
            problem = str(exc)
            self._log(f"can't start: {exc}")
        self._check(True, called, f"{self.device.model.name}, connected")
        if saved:
            self._check(True, "Backup saved", "Buttons, macros and settings, in the list of profiles and backups")
        elif problem:
            self._check(False, "Not ready", problem)
        for e in ORDER:
            why = self.locked[e]
            page = "" if not why else "firmware" if why in (NEWER, NO_KLOOPY) else "gestures"
            self._check(not why, NAMES[e], why or "Ready", page, locked=bool(why))
        ready = bool(saved and self._planned())
        self.btn_go.setEnabled(ready)
        self._ready = ready
        self._page(self.start_page, "Get to know your trackball",
                   "Short exercises, with five steps at most, and three games. Start, or choose one above. Your buttons and settings stay as they are, unless "
                   "you choose to keep something." if self._planned()
                   else "No exercise works at the moment. Below it says why.", "Start", "Close")

    def _check(self, ok: bool, title: str, text: str, page: str = "", locked: bool = False) -> None:
        box = QVBoxLayout()
        box.setSpacing(1)
        sign = "✓" if ok else "🔒" if locked else "✗"
        top = QLabel(f"{sign}  {title}")
        top.setTextFormat(Qt.TextFormat.PlainText)
        top.setStyleSheet("font-weight: 600;")
        box.addWidget(top)
        sub = QLabel(text)
        sub.setTextFormat(Qt.TextFormat.PlainText)
        sub.setWordWrap(True)
        box.addWidget(sub)
        if page:
            b = QPushButton("Open the Firmware Page" if page == "firmware" else "Open the Gestures Page")
            b.setAutoDefault(False)
            b.clicked.connect(lambda _c=False, k=page: self._leave_for(k))
            line = QHBoxLayout()
            line.addWidget(b)
            line.addStretch()
            box.addLayout(line)
        self._checks.addLayout(box)

    def _leave_for(self, page: str) -> None:
        self.reject()
        self._open_page(page)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        """The keys on the buttons, wherever the focus is. A button that has it takes Space itself; Enter and Esc
        are QDialog's."""
        key = event.key()
        again = next((b for k, b in self._again if k == key), None)
        number = key - Qt.Key.Key_1
        if not event.isAutoRepeat() and not event.modifiers() & ~(
                Qt.KeyboardModifier.KeypadModifier | Qt.KeyboardModifier.ShiftModifier) and self._tune_key(event.text()):
            return
        if event.isAutoRepeat() or event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier:
            super().keyPressEvent(event)
        elif key == Qt.Key.Key_Space and self.btn_go.isEnabled() and not self.btn_go.isHidden():
            self._go()
        elif key == Qt.Key.Key_P and self.stack.currentWidget() is self.intro:
            film = self._movies.currentWidget()
            if isinstance(film, Movie):
                film.toggle()
        elif key == Qt.Key.Key_P and self.stack.currentWidget() in (self.ring, self.rings, self.strip) and not self._gone:
            self._toggle_pause()
        elif key == Qt.Key.Key_S and not self.btn_skip.isHidden():
            self.btn_skip.click()
        elif key == Qt.Key.Key_B and not self.btn_setup.isHidden() and self.stack.currentWidget() is self.intro:
            self.btn_setup.click()
        elif self._game_key(key):
            pass
        elif key == Qt.Key.Key_G and not self.btn_page.isHidden():
            self.btn_page.click()
        elif key == Qt.Key.Key_T and not self.btn_repeat.isHidden():
            self.btn_repeat.click()
        elif key == Qt.Key.Key_K and not self.btn_keep.isHidden():
            self.btn_keep.click()
        elif again is not None and self.stack.currentWidget() is self.end_page and not self._gone:
            again.click()
        elif 0 <= number < len(self._nav) and not self._gone:
            self._select(list(self._nav)[number])
        else:
            super().keyPressEvent(event)

    def _toggle_pause(self) -> None:
        if self._paused:
            self._go_on()
            return
        self._try(lambda: training.live_off(self.client))
        if not self._gone:
            self._pause("")

    # ---- one exercise after the other ----
    def _go(self) -> None:
        """Start, Skip, Go On, Start Scrolling or Close: whatever the button says now."""
        page = self.stack.currentWidget()
        if self._gone or page is self.end_page:
            self.accept()
        elif page is self.start_page:
            self._todo = self._planned()
            self._next_exercise()
        elif page is self.intro:
            self._begin()
        elif self._paused:
            self._go_on()
        elif page is self.compare and self._asking:
            self._blind_choice(None)
        elif page in (self.compare, self.bars, self.spread, self.tune_page):
            self._exercise_done()
        else:
            self._skip()

    def again(self, exercise: str) -> None:
        self._todo = [exercise]
        self._next_exercise()

    def _next_exercise(self) -> None:
        self._commit_run()
        self._next_at, self._paused, self._skipped = None, False, False
        self._hold_sniper = self._asking = False
        self._try(self._end_trial)
        self._playing = None
        if self._gone:
            return
        if not self._todo:
            self._finish()
            return
        self.now = self._todo.pop(0)
        self.results.pop(self.now, None)
        self.lbl_last.setText("")
        self.flicks, self._rounds, self._times = None, [], []
        self._marks = self._stops = 0
        self._show_intro()

    def _show_intro(self) -> None:
        """What it is, with a moving picture, and how to set it up. The pointer works here."""
        e = self.now
        self._paused = True
        title, why, setup, page = INTROS[e][:4]
        if e == OWN_GESTURES:
            self.overview.set_labels(self.link.labels_for(0), self.link.four_way)
        self._movies.setCurrentWidget(self._movie[e])
        have = training.buttons_for(e, self._keys, buttons_only(self.device.model).real_cols, self.before)
        if e == ACCELERATION:
            words = f"It is {'on' if self.before.hardware.accel_enabled else 'off'} on this trackball."
        elif e == LONG or e in GAMES:
            words = self._game_have(e)
        elif have:
            words = "✓ You have it already: " + ", ".join(have[:3]) + ("…" if len(have) > 3 else "") + "."
        else:
            words = "No button does this yet."
        self.lbl_setup_title.setText("How it works" if e in GAMES or e == LONG else "Set it up")
        self.lbl_have.setText(words)
        self.lbl_have.setVisible(bool(words))
        self.btn_setup.setVisible(bool(page))
        self._show_choice(e)
        self.lbl_setup.setText(setup)
        self.btn_setup.setText(f"Open the {PAGE_NAMES.get(page, '')} Page (B)".replace("&", "&&"))
        what = GAME_INTROS[e][4] if e in GAMES else {
            DIRECTIONS: "Exercise: flick the way the wheel shows, five times. You don't need the button here.",
            OWN_GESTURES: "Exercise: Kloopy says the action, you flick the way. Nothing is carried out.",
            SCROLL: f"Exercise: scroll until the mark lies in the dashed band and stop there, {STEPS} times.",
            SNIPER: "Exercise: click small targets, two at your normal speed and three with Sniper.",
            ACCELERATION: "Exercise: click the same two targets with acceleration on and off, then decide.",
            LONG: "Exercise: flick into the ring that is marked, the inner or the outer one. No button needed. More flicks give a "
                  "surer answer; the rounds add up.",
        }[e]
        self._page(self.intro, title, why, "Start", hint=what)

    def _begin(self) -> None:
        if self.now in KNOBS and not (self.now == SCROLL and not self.underMouse()) and not self._open_trial():
            return
        if self.now in GAMES:
            self._paused = False
            self._start_game()
        elif self.now == SNIPER:
            self._paused = False
            self._start_sniper()
        elif self.now == ACCELERATION:
            self._paused = False
            self._start_acceleration()
        elif self.now == LONG:
            self._start_long()
        elif self.now == SCROLL:
            self._first_stop = True
            self.strip.new_mark()
            self._go_on()
        else:
            self._deal_flicks()
            self._ask()
            self._go_on()

    def _deal_flicks(self) -> None:
        weak = training_stats.weak(training_stats.load().get(self.now, []))
        self.flicks = Flicks(direction_tasks(self.link.four_way, self._rng, weak) if self.now == DIRECTIONS else
                             gesture_tasks(own_labels(self.link), self._rng, weak))

    def _go_on(self) -> None:
        """Switch on what the exercise needs; a trackball button may have ended it."""
        def on() -> bool:
            if self.now == SCROLL:
                self.client.set_runtime(RT_TARGET_DRAG_SCROLL, RT_ACTION_ON)
                return True
            return self._practice_on()
        self._paused_outside = self.now == SCROLL and not self.underMouse()
        if self._paused_outside:
            self.lbl_last.setText("Move the pointer into this window first, then press Space or click the button.")
            return
        done = self._try(on)
        if self._gone:
            return
        if not done:
            self._pause("The trackball didn't start practice mode.")
            return
        self._paused, self._state_at = False, time.monotonic() + STATE_S
        self._asked_at = time.monotonic()
        if self.now == SCROLL:
            self._page(self.strip, "Bring the mark into the band, then stop", "The ball scrolls now. Small movements are enough.",
                       "Skip Exercise", hint="Space or Enter skips this exercise, Esc ends the training, P gives the pointer back.")
            self._count_marks("")
        else:
            self._ask()

    def _practice_on(self) -> bool:
        self._keep_guide_quiet()  # before it hears of practice mode
        self.link.poll()  # what is left from before
        # The answer to this request says "off", and comes when practice mode is on already: _event()
        # doesn't take that for a button.
        self._practising, self._moved_at = False, time.monotonic()
        self.client.request_events(LEASE_S)
        return bool(self.client.set_learning(AUTO_PRACTICE))

    def _button_pressed(self) -> None:
        """Practice mode went off: a button, or a long rest."""
        now = time.monotonic()
        twice, self._pressed_at = now - self._pressed_at < TWICE_S, now
        if now - self._moved_at >= REST_S:
            self._pause("The ball rested for some minutes.")
        elif twice:
            self._pause("You pressed a trackball button twice.")
        else:
            self.ring.rest()
            self.rings.rest()
            self._stroke.start()
            if self._next_at is None:
                self.lbl_last.setText("You don't need a button here, just flick. Holding one is fine too.")
            if not self._practice_on():
                self._pause("The trackball didn't start practice mode.")

    def _pause(self, why: str) -> None:
        self._paused = True
        self._page(self.stack.currentWidget(), "Paused", f"{why} The pointer moves again. Press Space or click “Go On” to continue.".strip(), "Go On")

    def _skip(self) -> None:
        """The whole exercise. What was done so far still counts."""
        if self.now == LONG and self.flicks is not None and self.flicks.at:  # a long round may end early
            self.flicks.tasks = self.flicks.tasks[:self.flicks.at]
            self._long_result()
            return
        self._skipped = True
        self._exercise_done()

    def _next_task(self) -> None:
        self._next_at = None
        self.flicks.next()
        if self.flicks.done and self.now == LONG:
            self._long_result()
        elif self.flicks.done:
            self._round_over()
        else:
            self._ask()

    def _ask(self) -> None:
        f = self.flicks
        self._asked_at = time.monotonic()
        if self.now == LONG:
            answer = min(f.right)
            self._page(self.rings, f"A {f.asked.split(' ', 1)[0]} flick {f.asked.split(' ', 1)[1]}",
                       "Watch the dot: a short flick stops in the inner ring, a long one reaches the outer ring.", "Skip Exercise",
                       hint="Space or Enter skips this exercise, Esc ends the training. To get the pointer back, press P, or any "
                       "trackball button twice quickly.")
            self.rings.set_target(answer % 8, answer >= 8)
            return
        own = self.now == OWN_GESTURES
        if own:
            title, text = f"“{f.asked}”: which way?", "Flick the ball the way you would for this action, without a button. Nothing is carried out."
        else:
            title = f"Flick the ball {f.asked}"
            text = "You don't need to hold a button here. A short, relaxed movement is enough. The pointer stands still."
        self._page(self.ring, title, text, "Skip Exercise", hint="Space or Enter skips this exercise, Esc ends the training. To get the pointer back, press P, or any trackball button twice quickly.")
        self._show_way()

    def _show_way(self) -> None:
        f, labels = self.flicks, [("", "")] * 8
        if f.shown:
            for d in f.right:
                labels[d] = (f.asked if self.now == OWN_GESTURES else GESTURE_ARROWS[d], "")
        self.ring.set_labels(labels, self.link.four_way)
        self.ring.rest()
        self.ring.set_target(min(f.right) if f.shown else GESTURE_NONE)
        self.ring.setAccessibleName(self.lbl_title.text())

    def _answer_text(self) -> str:
        arrows = " or ".join(GESTURE_ARROWS[d] for d in sorted(self.flicks.right))
        return f"“{self.flicks.asked}” is {arrows}" if self.now == OWN_GESTURES else arrows

    def _flicked(self, direction: int) -> None:
        f = self.flicks
        if self._next_at is not None:
            return  # the next task isn't on screen yet
        if direction >= 8:
            self.lbl_last.setText("Moved too little. Flick a bit further.")
            self.ring.rest()
            return
        arrow = GESTURE_ARROWS[direction]
        if f.answer(direction):
            self._times.append(time.monotonic() - self._asked_at)
            self.ring.flash(direction)
            self.lbl_last.setText(f"✓ {arrow} is correct.   {f.at + 1} of {len(f.tasks)}")
            self._next_at = time.monotonic() + SHOW_S
            return
        self._show_way()
        self.lbl_last.setText(f"✗ That was {arrow}. " + (f"{self._answer_text()}. " if self.now == OWN_GESTURES else "")
                              + "Try it once more.")

    # ---- scrolling ----
    def wheelEvent(self, event) -> None:  # noqa: N802
        """From anywhere in the window: the pointer can't be moved onto the sheet now."""
        event.accept()
        if self.now != SCROLL or self._paused or self.stack.currentWidget() is not self.strip:
            return
        d = event.pixelDelta().y() or event.angleDelta().y() / 120 * ScrollStrip.STEP
        self.strip.scroll_by(d)

    def _count_marks(self, text: str) -> None:
        self.lbl_last.setText(f"{text}   {self._marks} of {STEPS} marks".strip())

    def _check_stop(self) -> None:
        s = self.strip
        if not s.stopped():
            return
        if abs(s.away) <= s.HALF:
            self._marks += 1
            self._times.append(s.moved_at - self._asked_at)  # without the wait for "stopped"
            self._asked_at = time.monotonic()
            self._stops += self._first_stop
            self._first_stop = True
            if self._marks >= STEPS:
                self._round_over()
                return
            s.new_mark()
            self._count_marks("✓ Stopped on the mark.")
        else:
            s.moved_at = None  # said once per stop
            self._first_stop = False
            self._count_marks("Not in the band yet: the mark is further " + ("down." if s.away > 0 else "up."))

    # ---- short and long flicks ----
    def _start_long(self) -> None:
        cfg = self.before
        self._dpi = cfg.hardware.dpi_presets[cfg.hardware.active_dpi_index % len(cfg.hardware.dpi_presets)]
        rings = self.rings
        rings.four_way, rings.shortest = self.link.four_way, float(cfg.gestures.threshold)
        flown = long_flicks.samples(training_stats.load().get(LONG, []), self._dpi)
        found = long_flicks.best_limit(flown, rings.shortest)
        rings.limit = found[0] if found else long_flicks.first_limit(rings.shortest)
        self._stroke, self._flown = long_flicks.Stroke(), []

        def raise_distance() -> bool:
            self._trial = training.Trial(self.client, self._serial)
            tried = copy.deepcopy(self._trial.before)
            tried.gestures.threshold = long_flicks.THRESHOLD
            self._trial.set(tried)
            return True
        if not self._try(raise_distance):
            return
        self.flicks = Flicks(long_tasks(self.link.four_way, self._rng, FLICKS[self._choices[LONG].checkedId()]))
        self._ask()
        self._go_on()

    def _long_event(self, ev) -> None:
        now = time.monotonic()
        if ev.kind == EVT_GESTURE_START:
            self._stroke.start()
        elif ev.kind == EVT_GESTURE_MOVE:
            if self._stroke.move(ev.x, ev.y, now) and self._next_at is None:
                self.rings.move_to(*self._stroke.vector)
        elif ev.kind == EVT_GESTURE_END and self._stroke.open:
            self._long_over()

    def _long_over(self) -> None:
        x, y = self._stroke.finish(time.monotonic())
        if self._next_at is not None:
            return
        f, part = self.flicks, self.rings.part(x, y)
        if part is None:
            self.lbl_last.setText("Moved too little. Flick a bit further.")
            self.rings.rest()
            return
        way, is_long = part
        asked = min(f.right)
        if len(self._flown) <= f.at:  # only the first try: after "stop sooner" it says less
            self._flown.append((asked >= 8, round(math.hypot(x, y))))
        self.rings.flash(way, is_long)
        if f.answer(way + 8 * is_long):
            self._times.append(time.monotonic() - self._asked_at)
            self.lbl_last.setText(f"✓ Correct.   {f.at + 1} of {len(f.tasks)}")
            self._next_at = time.monotonic() + (SHOW_S if len(f.tasks) <= STEPS else SHOW_S / 2)
        elif way != asked % 8:
            self.lbl_last.setText(f"✗ That was {GESTURE_ARROWS[way]}. Try it once more.")
        else:
            self.lbl_last.setText("✗ That was a long one. Stop sooner." if is_long else
                                  "✗ That was a short one. Roll further.")

    def _long_result(self) -> None:
        """Can it work? All flicks so far, not only this round's."""
        f, now = self.flicks, float(self.before.gestures.threshold)
        each = sum(self._times) / len(self._times) if self._times else 0.0
        self._record({"right": f.first_try, "of": len(f.tasks), "seconds": round(each, 2), "missed": [],
                      "flicks": [[int(a), d] for a, d in self._flown[:len(f.tasks)]], "dpi": self._dpi})
        self._try(self._end_trial)
        self._try(lambda: training.live_off(self.client, self._start_layer))
        if self._gone:
            return
        flown = long_flicks.samples(training_stats.load().get(LONG, []), self._dpi)
        found = long_flicks.best_limit(flown, now)
        self.spread.show_flicks(flown, found[0] if found else self.rings.limit)
        title, why = long_flicks.verdict(flown, now)
        self._page(self.spread, f"Can it work? {title}", why, "Done")
        self._long_found = round(found[0]) if found and self.client.has_long and len(flown) >= long_flicks.LEAST else 0
        if self._long_found:
            self.btn_keep.setText(f"Use {self._long_found} as the Limit (K)")
            self.btn_keep.show()
        self.btn_repeat.setText("Another Round (T)")
        self.btn_repeat.show()

    # ---- targets: Sniper and Acceleration ----
    def _start_sniper(self) -> None:
        self._only = None
        self._rounds = [Round("Without", spots(2, 0.15, 0.3, self._rng)),
                        Round("With Sniper", spots(STEPS - 2, 0.15, 0.3, self._rng))]
        self._begin_round(0)

    def _start_acceleration(self) -> None:
        """Two targets with each setting, the same ones: a long way and then a small target."""
        self._only = None
        self._counts = counts_per_pixel(self._kde_mouse(), self.devicePixelRatioF())
        self._speeds_to.clear()
        self._other = copy.deepcopy(self._trial.before)
        on = self._trial.before.hardware.accel_enabled
        self._other.hardware.accel_enabled = not on
        targets = spots(2, 0.4, 0.9, self._rng)
        self._accel = [on, not on] if self._mine_first else [not on, on]
        self._mine_first = not self._mine_first
        self._rounds = [Round(self._round_name(i), targets) for i in range(2)]
        self._begin_round(0)

    def _begin_round(self, which: int) -> None:
        self._round = which
        if self.now in GAMES:
            self._game_round()
            return

        def switch() -> None:
            if self.now == ACCELERATION:
                cfg = copy.deepcopy(self._playing)
                cfg.hardware.accel_enabled = self._accel[which]
                self._trial.set(cfg)
                self._measure(cfg)
            elif which:
                self._trial.set(self._playing)
                self._sniper_on()
        self._try(switch)
        if self._gone:
            return
        if self.now == SNIPER:
            title = "Now with Sniper" if which else "Click the small targets"
            text = ("The pointer is slower now, so that small things are easier to hit." if which else
                    "First at your normal speed, then with Sniper, which slows the pointer down.")
            hint = "This is what a “Sniper” button does while you hold it. "
        else:
            title = f"Click the targets: acceleration is {'on' if self._accel[which] else 'off'}"
            text = ("The same targets once more. Does it feel better?" if which else
                    "Then the same targets with it the other way round.")
            hint = "With acceleration, slow movements move the pointer less, which makes them more precise. "
        self._page(self.field, title, text, "Skip Exercise", hint=hint + "Space or Enter skips this exercise, Esc ends the training.")
        self.lbl_last.setText("")
        self._show_target()

    def _sniper_on(self) -> None:
        self.client.set_runtime(RT_TARGET_SNIPER, RT_ACTION_ON)
        self._hold_sniper, self._state_at = True, time.monotonic() + STATE_S

    def _show_target(self) -> None:
        r = self._rounds[self._round]
        self.field.show_target(r.spot, 6 if self.now == SNIPER or self._small else 10, r.at < 0)

    def _clicked(self, hit: bool) -> None:
        if self.now not in (SNIPER, ACCELERATION, BLIND, SPEED) or self._gone or self.stack.currentWidget() is not self.field:
            return
        r = self._rounds[self._round]
        if hit:
            self._measure_hit(r.at)
        r.click(hit)
        if r.done:
            left = next((i for i, x in enumerate(self._rounds) if not x.done), None)
            if left is not None:
                self._begin_round(left)
            elif self.now in GAMES:
                self._game_over()
            else:
                self._round_over()
            return
        hits = sum(len(x.times) for x in self._rounds)
        of = sum(len(x.targets) for x in self._rounds)
        self.lbl_last.setText(("" if hit else "Just missed, try it once more.   " if r.at >= 0 else
                               "Click the dot in the middle first.   ") + f"{hits} of {of} targets")
        self._show_target()

    def _keep(self) -> None:
        if self.now in GAMES:
            self._keep_tried()
            return

        if self.now == LONG:
            self._keep_limit()
            return

        def keep() -> bool:
            self._trial.keep(self._other)
            self.before = copy.deepcopy(self._trial.before)
            return self.before.hardware.accel_enabled == self._other.hardware.accel_enabled
        stored = self._try(keep)
        if self._gone:
            return
        if stored:
            self._note_kept("accel_enabled", f"Pointer acceleration is now {'on' if self._other.hardware.accel_enabled else 'off'}.")
        self._exercise_done()

    def _keep_limit(self) -> None:
        """Switch long flicks on, with the limit that was measured."""
        def store() -> bool:
            cfg = self.client.read_all()
            cfg.long.on, cfg.long.limit = True, max(LONG_MIN, min(LONG_MAX, self._long_found))
            self.client.write_long(cfg.long)
            self.client.commit_eeprom()
            self.before = self.client.read_all()
            return self.before.long == cfg.long
        if self._try(store):
            self._note_kept("long", f"Long flicks are on, from {self._long_found} counts. Give them actions on the Gestures page.")
        if not self._gone:
            self._exercise_done()

    def _note_kept(self, key: str, text: str) -> None:
        """For the last page: one line for each setting, the newest."""
        self._knobs_kept.pop(key, None)
        self._knobs_kept[key] = text

    def _end_trial(self) -> None:
        """Back to the settings from before, or to the ones that were kept."""
        trial = self._trial
        ok = training.all_back(trial, self.client, self._start_layer, lambda: self.device.connected)
        self._trial = None  # not before: if it didn't answer, closing tries again
        if not ok:
            self._not_back = True
            self._log("the settings from before couldn't be put back")

    def _record(self, run: dict, exercise: str = "") -> None:
        try:
            training_stats.add(exercise or self.now, run)
        except OSError as exc:
            self._log(f"the results couldn't be kept: {exc}")

    def _clear_stats(self) -> None:
        if QMessageBox.question(self, "Delete Statistics", "Delete the results of all your trainings on this computer?") \
                == QMessageBox.StandardButton.Yes:
            try:
                training_stats.clear()
            except OSError as exc:
                self._log(f"the results couldn't be deleted: {exc}")
            self._show_results()

    def _this_run(self) -> dict:
        """The round that was just finished, for the statistics."""
        each = round(sum(self._times) / len(self._times), 2) if self._times else 0.0
        if self.now == MAZE:
            return self._maze_run()
        if self.now == SCROLL:
            return {"right": self._stops, "of": STEPS, "seconds": each}
        if self.now in (SNIPER, ACCELERATION):
            names = ("without", "with Sniper") if self.now == SNIPER else ["on" if a else "off" for a in self._accel]
            pair = [(n, [round(x.each, 2), len(x.times), x.missed] if self._only in (None, i) else [0, 0, 0])
                    for i, (n, x) in enumerate(zip(names, self._rounds))]
            run = {"pair": dict(sorted(pair) if self.now == ACCELERATION else pair)}
            speeds = [pair for which in sorted(self._speeds_to) for pair in self._speeds_to[which]]
            return {**run, "speeds_to": speeds} if self.now == ACCELERATION and speeds else run
        return {"right": self.flicks.first_try, "of": len(self.flicks.tasks), "seconds": each, "missed": self.flicks.missed}

    def _exercise_done(self) -> None:
        self._note_result()
        self._next_exercise()

    def _note_result(self) -> None:
        """For the last page."""
        each = sum(self._times) / len(self._times) if self._times else 0.0
        took = f", {each:.1f} s each" if each else ""
        if self.now == SCROLL:
            self.results[SCROLL] = ((f"{self._marks} of {STEPS} marks, {self._stops} at the first stop{took}"
                                     if self._marks else "Skipped"), "")
        elif self.now in GAMES:
            self.results[self.now] = ("Skipped", "") if self._skipped else self._game_result
        elif self.now in (SNIPER, ACCELERATION):
            done = [r.result() for r in self._rounds if r.times]
            self.results[self.now] = ("Skipped" if self._skipped else "Done", "\n".join(done))
        else:
            f = self.flicks
            left = ", ".join(f.missed) if f is not None and self.now != LONG else ""
            if f is None or self._skipped and not f.at:
                result = "Skipped"
            else:
                result = f"{f.first_try} of {len(f.tasks)} at the first try{took}"
            self.results[self.now] = (result, f"To practise: {left}" if left else "")

    # ---- the trackball ----
    def _try(self, what: Callable[[], object]) -> object:
        try:
            return what()
        except (HidDeviceError, OSError) as exc:
            self._lost(exc)
            return None

    def _lost(self, exc: Exception) -> None:
        """Unplugged, which ends every live mode on the trackball too, or only an answer that got lost."""
        if self._gone:
            return
        self._gone = True
        self._commit_run()
        self._log(f"stopped, the trackball doesn't answer: {exc}")
        self.now = None
        if self.device.connected and self._back_again():
            self._page(self.end_page, "The trackball didn't answer", "The exercise was stopped"
                       + (". Your settings couldn't be put back: load the backup from the start of this training, in the list "
                          "of profiles and backups." if self._not_back else ", and your settings from before are back. Open the "
                          "training once more to go on."), "Close", "")
            return
        self._page(self.end_page, "The trackball is gone", "Unplugging it also ended the exercise there. "
                   "Plug it in again and open the training once more.", "Close", "")

    def _back_again(self) -> bool:
        """Settings and live modes as before. False: it doesn't answer."""
        try:
            self._end_trial()
            return True
        except (HidDeviceError, OSError) as exc:
            self._log(f"the settings from before couldn't be put back: {exc}")
            return False

    def tick(self) -> None:
        if self._gone or self._ended:
            return
        self._try(self._tick)

    def _keep_guide_quiet(self) -> None:
        """Its ring would open over this window. It comes back by itself when nobody asks any more."""
        self._pause_at = time.monotonic() + RENEW_MS / 1000
        pause_guide()

    def _tick(self) -> None:
        now = time.monotonic()
        if now >= self._pause_at and self.now is not None:
            self._keep_guide_quiet()
        if self._events:
            if now >= self._renew_at:
                self._renew_at = now + RENEW_MS / 1000
                self.client.request_events(LEASE_S)
            for ev in self.link.poll():
                self._event(ev)
        if self._gone or self.now is None or self._paused:
            return
        if self.now == MAZE:
            self._maze_said()
        elif self.now == ACCELERATION:
            self._measure_tick(now)
        if self._hold_sniper and now >= self._state_at:
            self._state_at = now + STATE_S
            tel = self.client.probe_telemetry()
            if tel is not None and not tel.sniper_active:  # a Sniper button was let go of
                self.client.set_runtime(RT_TARGET_SNIPER, RT_ACTION_ON)
        elif self.now == SCROLL:
            if now >= self._state_at:
                self._state_at = now + STATE_S
                tel = self.client.probe_telemetry()
                if tel is not None and not tel.drag_scroll_active:
                    self._pause("A trackball button switched scrolling off.")
                    return
            self._check_stop()
        elif self.now == LONG and self._stroke.rests(now):
            self._long_over()
        elif self._next_at is not None and now >= self._next_at:
            self._next_task()

    def _event(self, ev) -> None:
        if self.flicks is None or self.now not in (DIRECTIONS, OWN_GESTURES, LONG) or self._paused:
            return
        if ev.kind == EVT_GESTURE_AUTO:
            if ev.auto >= AUTO_LEARN:
                self._practising = True
            elif self._practising:
                self._button_pressed()
            return
        self._moved_at = time.monotonic()
        if not self._practising:
            return  # a stroke from before
        if self.now == LONG:
            self._long_event(ev)
            return
        if ev.kind == EVT_GESTURE_START and self._next_at is None:
            self.ring.begin(ev.threshold)
        elif ev.kind == EVT_GESTURE_MOVE and self._next_at is None:
            self.ring.move_to(ev.x, ev.y, ev.direction)
        elif ev.kind == EVT_GESTURE_END:
            self._flicked(ev.direction)

    # ---- the end ----
    def _finish(self) -> None:
        self.now = self.flicks = None

        def look() -> str:
            self._end_trial()
            return changed_parts(self.before, self.client.read_all())
        different = self._try(look)
        if self._gone:
            return
        self._kept = " ".join(self._knobs_kept.values())
        self._show_results()
        if self._not_back:
            self._page(self.end_page, "Your settings couldn't be put back", "Load the backup from the start of this training: "
                       "it is in the list of profiles and backups.", "Close", "")
        elif different:
            self._page(self.end_page, "Done", f"{self._kept} Something is different from the start: {different}. A trackball button such as "
                       "“Cycle DPI” does that. It was left as it is; the backup has the settings from before.".strip(), "Close", "")
        elif self._kept:
            self._page(self.end_page, "Done", f"{self._kept} Everything else is as it was before.", "Close", "")
        else:
            self._page(self.end_page, "Done. Everything is as it was before",
                       "Your settings were read again and compared with the start: no difference.", "Close", "",
                       hint="Next: give a gesture you don't use another action, or show the gestures on the screen while you work.")

    def _show_results(self) -> None:
        while self._results.count():
            w = self._results.takeAt(0).widget()
            w.hide()
            w.deleteLater()
        self._again = []
        kept = training_stats.load()
        for row, e in enumerate(e for e in ORDER + GAMES if e in self.results):
            name = QLabel(NAMES[e])
            name.setStyleSheet("font-weight: 600;")
            number = list(self._nav).index(e)  # the same as above
            b = QPushButton(f"Again ({number + 1})")
            self._again.append((Qt.Key.Key_1 + number, b))
            b.setAutoDefault(False)
            b.setAccessibleName(f"{NAMES[e]} again")
            b.clicked.connect(lambda _c=False, k=e: self.again(k))
            runs = kept.get(e, [])
            if e == MAZE:
                runs = [x for x in runs if runs[-1].get("maze") == x.get("maze")]  # one is harder than the other
            said = training_stats.summary(runs)
            result, left = (QLabel(t) for t in self.results[e])
            if e == LONG and runs:
                said += "\n" + ": ".join(long_flicks.verdict(long_flicks.samples(runs, runs[-1].get("dpi", 0)),
                                                             float(self.before.gestures.threshold)))
            left.setText("\n".join(t for t in (left.text(), said) if t))
            for lbl in (result, left):
                lbl.setTextFormat(Qt.TextFormat.PlainText)
                lbl.setWordWrap(lbl is left)
            trend = Trend([training_stats.seconds(r) for r in runs] if e not in (ACCELERATION, BLIND, SPEED) else [])
            for col, w in enumerate((name, result, left, trend, b)):
                self._results.addWidget(w, row, col)
        self.btn_clear.setVisible(any(kept.values()))

    def _end_clicked(self) -> None:
        self.reject()

    def done(self, result: int) -> None:
        """Every way out comes through here, Esc and the window's X too."""
        if not self._ended:
            self._ended = True
            self._timer.stop()
            self._commit_run()
            different = ""
            if not self._gone or self._trial is not None and self.device.connected:
                try:
                    self._end_trial()
                    if self.before is not None:
                        different = changed_parts(self.before, self.client.read_all())
                except (HidDeviceError, OSError) as exc:
                    self._log(f"the trackball didn't answer at the end: {exc}")
            self.device.on_event = None
            if different:
                self._log(f"different from the start: {different}")
            if different or self._kept or self._knobs_kept:
                self.changed.emit()
        super().done(result)

    @staticmethod
    def _log(text: str) -> None:
        get_logger().log(logging.INFO, f"Training: {text}")


class TrainingHint(QFrame):
    """The line in the main window that says once that there is a training."""

    opened = pyqtSignal()
    closed = pyqtSignal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("trainingHint")
        self.setStyleSheet("#trainingHint { border: 1px solid palette(highlight); border-radius: 6px; }")
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 4, 6, 4)
        lbl = QLabel("New here? A few short exercises show what the ball can do.")
        lbl.setWordWrap(True)
        row.addWidget(lbl, stretch=1)
        self.btn_open = QPushButton("Training…")
        self.btn_open.clicked.connect(self.opened.emit)
        self.btn_close = QPushButton("✕")
        self.btn_close.setAccessibleName("Don't show this again")
        self.btn_close.setToolTip("Don't show this again. The training stays in the Help menu.")
        self.btn_close.setFixedWidth(32)
        self.btn_close.clicked.connect(self.closed.emit)
        row.addWidget(self.btn_open)
        row.addWidget(self.btn_close)
        self.hide()


class TrainingMixin:
    """For the main window."""

    _training: Optional[TrainingWindow] = None

    def _build_training_hint(self) -> TrainingHint:
        hint = self.training_hint = TrainingHint()
        hint.opened.connect(self._open_training)
        hint.closed.connect(self._training_seen)
        return hint

    def _training_seen(self) -> None:
        self.profile_store.update_ui_state(**{SEEN_KEY: True})
        self.training_hint.hide()

    def _update_training_hint(self) -> None:
        """After connecting: only for a real trackball that can do something in there."""
        show = False
        if self._real_device() is not None and self._preview is None and not self.profile_store.load_ui_state().get(SEEN_KEY):
            panel = self.custom_fw_panel
            cfg = panel.cfg if self._has_custom_fw else None
            locked = training.locked(panel.telemetry if self._has_custom_fw else None, cfg)
            show = any(not locked[e] for e in ORDER)
        self.training_hint.setVisible(show)
        if self._real_device() is not None and training.any_cut_off():
            QTimer.singleShot(0, self._put_training_back)

    def _open_training(self) -> None:
        if self._training is not None:
            self._to_front(self._training)
            return
        if self._blocked_in_preview("The training") or self._blocked_by_flash("The training"):
            return
        if self._real_device() is None:
            self._report("Connect a trackball for the training.", 6000)
            return
        if not self._confirm_unsaved("the training"):
            return
        device = self._real_device()  # saving may have found that it is gone
        if device is None:
            self._report("The trackball is no longer connected.", 6000)
            return
        self._training_seen()
        self._close_button_test()
        self.info_page.release()
        dlg = self._training = TrainingWindow(
            device, self._called().screen,
            backup=self._flash_tools("the training", "pre_training")[3], open_page=self.show_page, parent=self,
            serial=self._serial, kde_mouse=self._kde_mouse_now)
        dlg.changed.connect(self._training_changed)
        dlg.finished.connect(self._training_closed)
        dlg.show()

    def _kde_mouse_now(self) -> Optional[KdeMouseSettings]:
        """Read again: they can be changed in the system's settings at any time."""
        if not self._kde_mouse_supported:
            return None
        try:
            self.kde_mouse.discover(model=self.model)
            return self.kde_mouse.read_settings()
        except KdeMouseError:
            return None

    def _open_city_shield(self) -> None:
        """A game with the normal pointer: it needs nothing from the trackball."""
        from .city_shield_window import STATE_KEY, CityShieldWindow

        dlg = CityShieldWindow(lambda: self.profile_store.load_ui_state().get(STATE_KEY, {}),
                               lambda state: self.profile_store.update_ui_state(**{STATE_KEY: state}), parent=self)
        dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dlg.setWindowModality(Qt.WindowModality.ApplicationModal)
        dlg.show()
        self._game_window = dlg  # for the tests

    def _open_meteors(self) -> None:
        from .meteors_window import STATE_KEY, MeteorsWindow

        self._open_ball_game(MeteorsWindow, STATE_KEY)

    def _open_marble(self) -> None:
        from .marble_window import STATE_KEY, MarbleWindow

        self._open_ball_game(MarbleWindow, STATE_KEY)

    def _open_ball_game(self, window, state_key: str) -> None:
        """It borrows the trackball like the training, so both use the same slot."""
        if self._training is not None:
            self._to_front(self._training)
            return
        if self._blocked_in_preview("The game") or self._blocked_by_flash("The game"):
            return
        if self._real_device() is None or not self._has_custom_fw:
            self._report("The game needs a connected trackball with Kloopy's firmware.", 6000)
            return
        if not self._confirm_unsaved("the game"):
            return
        device = self._real_device()
        if device is None:
            self._report("The trackball is no longer connected.", 6000)
            return
        self._close_button_test()
        self.info_page.release()
        dlg = self._training = window(
            device, self._called().screen, self._serial, find=lambda: self._find_trackballs(),
            open_device=lambda found: self._device_for(found),
            load_state=lambda: self.profile_store.load_ui_state().get(state_key, {}),
            save_state=lambda state: self.profile_store.update_ui_state(**{state_key: state}), parent=self)
        dlg.finished.connect(self._training_closed)
        dlg.show()

    def _put_training_back(self) -> None:
        """After connecting: a training was cut off while it tried settings, and those are still there."""
        device = self._real_device()
        if device is None or self._preview is not None or not self._has_custom_fw or self._trackball_taken() \
                or QApplication.activeModalWidget() is not None:
            return
        serial, client = self._serial, CustomChannelClient(device.xfer)
        if not training.cut_off(serial):
            return
        try:
            before = training.unfinished(client, serial)
            if before is None:
                return
            answer = QMessageBox.question(
                self, "Training", "The last training ended too early, and the trackball still has settings that it only tried. "
                "Put back the settings from before?")
            if answer == QMessageBox.StandardButton.Yes and not training.put_back(client, before):
                self._report("The settings from before the training couldn't be put back. A backup is in the list of profiles.", 0)
                return
            training.forget(serial)
        except (HidDeviceError, OSError) as exc:
            self._report(f"Could not check the settings after the training: {exc}", 6000)
            return
        if answer == QMessageBox.StandardButton.Yes:
            self.refresh_device_list(connect_initial=True)

    def _training_closed(self, _result: int = 0) -> None:
        dlg, self._training = self._training, None
        if dlg is not None:
            dlg.deleteLater()
        if self.device.connected and training.cut_off(self._serial):  # it didn't answer at the end, but it is still there
            QTimer.singleShot(0, self._put_training_back)

    def _close_training(self) -> None:
        if self._training is not None:
            self._training.close()

    def _training_changed(self) -> None:
        QTimer.singleShot(0, self._read_after_training)

    def _read_after_training(self) -> None:
        """A trackball button changed a setting: show it, or the next save would undo it."""
        if self.device.connected:  # not while Kloopy is closing
            self.refresh_device_list(connect_initial=True)

    def _trackball_taken(self) -> bool:
        """A window is open that the other readers have to wait for."""
        return self._training is not None or self._flash_dialog_open()
