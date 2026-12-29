"""The training window's part for settings: change one during an exercise, say how a round felt, see what is
suggested, try that, keep it. Which settings, and what to suggest, is in training_tune.py.

One round is one value: a change starts the round again. The values are only tried (training.Trial). After a round
the trackball is as it always is, so that the pointer feels normal on that page. Only the "Keep" buttons store, each
one setting. A round is added to the results when its page is left, with the answers given by then.
"""

from __future__ import annotations

import copy
import math
from typing import Dict, List, Optional

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QButtonGroup, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from . import training, training_stats
from . import training_tune as tt
from .custom_channel import CustomFwConfig, LiveTelemetry
from .training import ACCELERATION, MAZE, SCROLL, SNIPER
from .training_games import maze_path, score
from .training_targets import MIDDLE, Round, spots

MOST = max(len(k) for k in tt.KNOBS.values())  # settings of one exercise
CHANGE_KEYS = (("−", "+"), ("L", "H"))  # lower, higher
FEEL_KEYS = ("QWE", "UIO")
KEEP_KEYS = "KNM"  # K is taken when there is acceleration to keep


def _button(text: str = "") -> QPushButton:
    b = QPushButton(text)
    b.setAutoDefault(False)
    b.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # Space is for the big button
    return b


class KnobRow(QWidget):
    """A setting, its value, and one step lower or higher."""

    turned = pyqtSignal(int)  # training_tune.UP or DOWN

    def __init__(self, which: int) -> None:
        super().__init__()
        low, high = CHANGE_KEYS[which]
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.lbl = QLabel()
        self.lbl.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl.setStyleSheet("font-weight: 600;")
        row.addWidget(self.lbl)
        self.btn_low, self.btn_high = _button(f"Lower ({low})"), _button(f"Higher ({high})")
        for b, way in ((self.btn_low, tt.DOWN), (self.btn_high, tt.UP)):
            b.clicked.connect(lambda _c=False, w=way: self.turned.emit(w))
            row.addWidget(b)
        self.lbl_own = QLabel()
        self.lbl_own.setTextFormat(Qt.TextFormat.PlainText)
        row.addWidget(self.lbl_own)
        row.addStretch()

    def show_value(self, knob: tt.Knob, now: float, own: float, tel: Optional[LiveTelemetry]) -> None:
        self.lbl.setText(f"{knob.name}: {knob.text(now)}")
        self.lbl_own.setText("" if same(now, own) else f"Yours: {knob.text(own)}")
        for b, way, word in ((self.btn_low, tt.DOWN, "Lower"), (self.btn_high, tt.UP, "Higher")):
            b.setEnabled(tt.next_value(knob, now, way, tel) is not None)
            b.setAccessibleName(f"{knob.name}: {word.lower()}")


class KnobQuestion(QWidget):
    """After a round: how one setting felt, what is suggested, and the button that keeps it."""

    answered = pyqtSignal()
    keep = pyqtSignal()

    def __init__(self, which: int) -> None:
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        self.lbl_ask = QLabel()
        self.lbl_ask.setTextFormat(Qt.TextFormat.PlainText)
        v.addWidget(self.lbl_ask)
        line = QHBoxLayout()
        self.feels = QButtonGroup(self)
        self.feel_keys = FEEL_KEYS[which]
        for i in range(3):
            b = _button()
            b.setCheckable(True)
            self.feels.addButton(b, i)
            line.addWidget(b)
        line.addStretch()
        self.feels.idClicked.connect(lambda _i: self.answered.emit())
        v.addLayout(line)
        self.lbl_advice = QLabel()
        self.lbl_advice.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_advice.setWordWrap(True)
        v.addWidget(self.lbl_advice)
        self.row = KnobRow(which)
        v.addWidget(self.row)
        self.btn_keep = _button()
        self.btn_keep.setToolTip("Stores this one setting on the trackball")
        self.btn_keep.clicked.connect(self.keep.emit)
        line = QHBoxLayout()
        line.addWidget(self.btn_keep)
        line.addStretch()
        v.addLayout(line)

    def begin(self, knob: tt.Knob, played: float) -> None:
        self.lbl_ask.setText(f"{knob.name}, this round {knob.text(played)}. How did it feel?")
        self.feels.setExclusive(False)
        for b, text, key in zip(self.feels.buttons(), knob.feels, self.feel_keys):
            b.setChecked(False)
            b.setText(f"{text} ({key})")
        self.feels.setExclusive(True)

    @property
    def feel(self) -> Optional[int]:
        return {0: tt.UP, 1: tt.RIGHT, 2: tt.DOWN}.get(self.feels.checkedId())


def same(a: float, b: float) -> bool:
    return abs(a - b) < 0.006  # the trackball keeps two decimals


def round_score(r: Round, width: float, height: float, radius: float) -> float:
    """The mean over the targets of a round."""
    if not r.times:
        return 0.0
    ways = zip([MIDDLE, *r.targets], r.targets, r.times)
    found = [score(math.hypot((x - u) * width, (y - v) * height), 2 * radius, seconds, r.missed / len(r.times))
             for (u, v), (x, y), seconds in ways]
    return sum(found) / len(found)


class TuneMixin:
    """The part of TrainingWindow for this."""

    _playing: Optional[CustomFwConfig] = None  # the settings of this round
    _tel: Optional[LiveTelemetry] = None
    _run: Optional[dict] = None  # the round that was just played, not in the results yet
    _run_of = ""
    _score = 0.0

    # ---- the widgets ----
    def _build_tune_bar(self) -> QWidget:
        self.tune_bar = QWidget()
        v = QVBoxLayout(self.tune_bar)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)
        self.knob_rows = [KnobRow(i) for i in range(MOST)]
        for i, row in enumerate(self.knob_rows):
            row.turned.connect(lambda way, which=i: self._turn(which, way))
            v.addWidget(row)
        self.tune_bar.hide()
        self._picked: List[float] = []  # on the page after a round: the values for the next one
        self._knobs_kept: Dict[str, str] = {}
        return self.tune_bar

    def _build_tune_page(self) -> QWidget:
        self.tune_page = QWidget()
        v = QVBoxLayout(self.tune_page)
        v.setSpacing(22)
        v.addStretch()
        self.lbl_round = QLabel()
        self.lbl_round.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_round.setWordWrap(True)
        v.addWidget(self.lbl_round)
        self.questions = [KnobQuestion(i) for i in range(MOST)]
        for i, q in enumerate(self.questions):
            q.answered.connect(self._answered)
            q.keep.connect(lambda which=i: self._keep_knob(which))
            q.row.turned.connect(lambda way, which=i: self._pick(which, way))
            v.addWidget(q)
        v.addStretch()
        return self.tune_page

    @property
    def _knobs(self):
        return tt.KNOBS.get(self.now, ())

    def _own(self, knob: tt.Knob) -> float:
        return tt.value(self._trial.before, knob)

    def _show_tune_bar(self) -> None:
        """During the round, except where the settings do nothing."""
        page = self.stack.currentWidget()
        off = self.now == ACCELERATION and self._rounds and not self._accel[self._round]
        show = bool(self._knobs and self._playing is not None and self._trial is not None and not off
                    and page in (self.ring, self.strip, self.field, self.maze))
        self.tune_bar.setVisible(show)
        self.tune_bar.setEnabled(not self._paused)
        if show:
            for i, row in enumerate(self.knob_rows):
                row.setVisible(i < len(self._knobs))
                if i < len(self._knobs):
                    knob = self._knobs[i]
                    row.show_value(knob, tt.value(self._playing, knob), self._own(knob), self._tel)

    def _tune_key(self, text: str) -> bool:
        """The keys on those buttons. By character: "+" needs Shift on some keyboards."""
        text = text.upper().replace("-", "−")
        if not text:
            return False
        after = self.stack.currentWidget() is self.tune_page
        if not after and (self.tune_bar.isHidden() or not self.tune_bar.isEnabled()):
            return False
        for i in range(len(self._knobs)):
            row = self.questions[i].row if after else self.knob_rows[i]
            if text in CHANGE_KEYS[i]:
                (row.btn_low, row.btn_high)[CHANGE_KEYS[i].index(text)].click()
                return True
            if after:
                q = self.questions[i]
                if text in FEEL_KEYS[i]:
                    q.feels.button(FEEL_KEYS[i].index(text)).click()
                    return True
                if text == self._keep_key(i) and not q.btn_keep.isHidden():
                    q.btn_keep.click()
                    return True
        return False

    def _keep_key(self, which: int) -> str:
        return KEEP_KEYS[which + (self.now == ACCELERATION)]

    # ---- a round ----
    def _open_trial(self) -> bool:
        def begin() -> bool:
            if self._trial is None:
                self._trial = training.Trial(self.client, self._serial)
                self._tel = self.client.probe_telemetry()
            self._playing = copy.deepcopy(self._trial.before)
            return True
        return bool(self._try(begin))

    def _turn(self, which: int, way: int) -> None:
        """Another value during a round, which starts again with it."""
        if self._paused or self._gone:
            return
        knob = self._knobs[which]
        value = tt.next_value(knob, tt.value(self._playing, knob), way, self._tel)
        if value is None:
            return
        self._playing = tt.with_value(self._playing, knob, value)
        if self.now == SNIPER and not self._round:  # Sniper isn't on yet
            self._show_tune_bar()
            return
        self._play()

    def _play(self) -> None:
        """This round from its start, with the settings in _playing."""
        e = self.now
        self._next_at, self._times, self._paused = None, [], False
        if e in (SNIPER, ACCELERATION):
            r = self._rounds[self._round]
            near, far = (0.15, 0.3) if e == SNIPER else (0.4, 0.9)
            self._rounds[self._round] = Round(self._round_name(self._round), spots(len(r.targets), near, far, self._rng))
            self._begin_round(self._round)
            return

        def switch() -> bool:
            self._hold_sniper = False
            training.live_off(self.client, self._start_layer)
            self._trial.set(self._playing)
            return True
        if not self._try(switch):
            return
        if e == MAZE:
            self._show_maze(maze_path(self._kind, self._rng))
        elif e == SCROLL:
            self._marks = self._stops = 0
            self._first_stop = True
            self.strip.new_mark()
            self._go_on()
            if self._paused_outside:
                self.stack.setCurrentWidget(self.strip)
                self._pause("Move the pointer into this window.")
        else:
            self._deal_flicks()
            self._go_on()

    def _round_name(self, which: int) -> str:
        if self.now == SNIPER:
            return "With Sniper" if which else "Without"
        on, own = self._accel[which], self._trial.before
        changed = [f"{k.name} {k.text(tt.value(self._playing, k))}" for k in self._knobs
                   if on and not same(tt.value(self._playing, k), self._own(k))]
        name = f"Acceleration {'on' if on else 'off'}"
        return name + (f", {', '.join(changed)}" if changed else
                       " (yours)" if on == own.hardware.accel_enabled else "")

    # ---- after it ----
    def _round_over(self) -> None:
        """The result, and what to do about the settings."""
        self._note_result()
        for i, q in enumerate(self.questions):  # before the round counts as played: these answers are the last one's
            q.setVisible(i < len(self._knobs))
            if i < len(self._knobs):
                q.begin(self._knobs[i], tt.value(self._playing, self._knobs[i]))
        self._run, self._run_of = self._this_run(), self.now
        self._score = self._score_now()

        def own() -> bool:
            self._hold_sniper = False
            training.live_off(self.client, self._start_layer)
            self._trial.set(self._trial.before)
            return True
        if not self._try(own):
            return
        result, more = self.results[self.now]
        self.lbl_round.setText("\n".join(t for t in (result if result != "Done" else "", more) if t))
        self._page(self.tune_page, "How did it feel?", "Your answers and results lead to a suggestion. Kloopy stores "
                   "nothing on the trackball unless you choose “Keep”.", "Done")
        self._answered()

    def _score_now(self) -> float:
        """Higher is better; the same formula for every round of an exercise."""
        if self.now in (SNIPER, ACCELERATION):
            which = 1 if self.now == SNIPER else self._accel.index(True)
            f = self.field
            return round_score(self._rounds[which], f.width(), f.height(), f.radius)
        run = self._run
        return run["right"] / run["of"] / max(0.05, run["seconds"])

    def _with_answers(self) -> dict:
        return {**self._run, "tried": [tt.tried(self._playing, k, self._score, q.feel)
                                       for k, q in zip(self._knobs, self.questions)]}

    def _answered(self) -> None:
        """An answer can change what is suggested. One setting at a time: with two changed at once, a round says
        nothing about either."""
        runs = training_stats.load().get(self.now, []) + ([self._with_answers()] if self._run is not None else [])
        self._picked = [self._own(k) for k in self._knobs]
        open_one = False
        for i, (knob, q) in enumerate(zip(self._knobs, self.questions)):
            a = tt.advice(runs, self._trial.before, knob, self._tel)
            q.lbl_advice.setText(a.words)
            if a.value is not None and not open_one:
                self._picked[i] = a.value
                open_one = not same(a.value, self._own(knob))
        self._show_picked()

    def _pick(self, which: int, way: int) -> None:
        value = tt.next_value(self._knobs[which], self._picked[which], way, self._tel)
        if value is not None:
            self._picked[which] = value
            self._show_picked()

    def _changed(self) -> List[int]:
        return [i for i, k in enumerate(self._knobs) if not same(self._picked[i], self._own(k))]

    def _show_picked(self) -> None:
        changed = self._changed()
        for i, (knob, q) in enumerate(zip(self._knobs, self.questions)):
            q.row.show_value(knob, self._picked[i], self._own(knob), self._tel)
            q.btn_keep.setText(f"Keep {knob.text(self._picked[i])} ({self._keep_key(i)})")
            q.btn_keep.setVisible(i in changed)
        self.btn_repeat.setText(
            f"Try {self._knobs[changed[0]].text(self._picked[changed[0]])} (T)" if len(changed) == 1 else
            "Try These (T)" if changed else "Try Both Again (T)" if self.now == ACCELERATION else "Another Round (T)")
        self.btn_repeat.show()
        if self.now == ACCELERATION:
            self.btn_keep.setText(f"Keep Acceleration {'On' if self._other.hardware.accel_enabled else 'Off'} (K)")
            self.btn_keep.show()
        self.btn_go.setText(("Leave It as It Was" if changed or self.now == ACCELERATION else "Done") + " (Space)")

    def _another_round(self) -> None:
        """With the values on that page. Of Sniper and acceleration only the part that they are about."""
        changed = bool(self._changed())
        self._commit_run()
        playing = copy.deepcopy(self._trial.before)
        for knob, value in zip(self._knobs, self._picked):
            if not same(value, tt.value(playing, knob)):
                playing = tt.with_value(playing, knob, value)
        self._playing = playing
        if self.now == ACCELERATION and not changed:
            self._start_acceleration()
            return
        if self.now in (SNIPER, ACCELERATION):
            self._round = 1 if self.now == SNIPER else self._accel.index(True)
        self._play()

    def _keep_knob(self, which: int) -> None:
        """Store this one setting, and stay on the page."""
        knob, value = self._knobs[which], self._picked[which]

        def keep() -> bool:
            self._trial.keep(tt.with_value(self._trial.before, knob, value))
            self.before = copy.deepcopy(self._trial.before)
            return same(self._own(knob), value)
        stored = self._try(keep)
        if self._gone:
            return
        if self.now == ACCELERATION:  # the other choice on this page stays a choice about that alone
            self._other = copy.deepcopy(self._trial.before)
            self._other.hardware.accel_enabled = not self._other.hardware.accel_enabled
        text = f"{knob.name} is now {knob.text(self._own(knob))}."
        if stored:
            self._knobs_kept[knob.key] = text
            self.questions[which].lbl_advice.setText(f"✓ Stored. {text}")
        else:
            self.questions[which].lbl_advice.setText(f"The trackball didn't take it. {text}")
        self._show_picked()

    def _commit_run(self) -> None:
        """Add the round to the results, once."""
        if self._run is None:
            return
        run, exercise = self._with_answers_of(self._run_of), self._run_of
        self._run = None
        self._record(run, exercise)

    def _with_answers_of(self, exercise: str) -> dict:
        now, self.now = self.now, exercise  # unplugged: the window is at no exercise any more
        try:
            return self._with_answers()
        finally:
            self.now = now


__all__ = ["KnobQuestion", "KnobRow", "TuneMixin", "round_score", "same"]
