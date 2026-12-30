"""After a round of the training's acceleration exercise: all its values together. Whole sets of values are compared
(training_tune.set_advice), so any combination can be tried, and the defaults and the user's own are one click away.
"""

from __future__ import annotations

from typing import Dict, List, Optional, Sequence, Tuple

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QButtonGroup, QGridLayout, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from . import training_tune as tt
from .custom_channel import LiveTelemetry
from .training_tune_row import Answers, KnobRow, button

FEEL_KEYS, NEXT_KEY, KEEP_KEY = "QWE", "A", "N"
OWN, DEFAULTS, ROUND, SUGGESTED, MEASURED = "M", "D", "R", "S", "O"  # the keys of the ready sets of values


def set_text(values: tt.Values, own: tt.Values) -> str:
    """What to call a set of values on a button."""
    return "the Defaults" if values != own and values == tt.defaults(tt.ACCEL_ALL[:len(values)]) else "These Values"


class SetPanel(QWidget):
    turned = pyqtSignal(int, int)  # which value, training_tune.UP or DOWN
    answered = pyqtSignal()
    chosen = pyqtSignal(tuple)  # a ready set of values
    keep = pyqtSignal()

    def __init__(self) -> None:
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        self.lbl_advice = QLabel()
        self.lbl_advice.setStyleSheet("font-weight: 600;")
        self.lbl_measured = QLabel()
        for lbl in (self.lbl_advice, self.lbl_measured):
            lbl.setTextFormat(Qt.TextFormat.PlainText)
            lbl.setWordWrap(True)
            v.addWidget(lbl)
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setColumnStretch(2, 1)
        self.rows = [KnobRow(i) for i in range(len(tt.ACCEL_ALL))]
        for i, row in enumerate(self.rows):
            row.set_compact(True)
            row.turned.connect(lambda way, which=i: self.turned.emit(which, way))
            grid.addWidget(row, i // 2, i % 2)
        v.addLayout(grid)
        line = QHBoxLayout()
        self.sets: Dict[str, Tuple[QWidget, tt.Values]] = {}
        for key, text in ((OWN, "My Values"), (DEFAULTS, "Defaults"), (ROUND, "This Round's"), (SUGGESTED, "Suggested"),
                          (MEASURED, "")):
            b = button(f"{text} ({key})")
            b.clicked.connect(lambda _c=False, k=key: self.chosen.emit(self.sets[k][1]))
            self.sets[key] = (b, ())
            line.addWidget(b)
        line.addStretch()
        v.addLayout(line)
        self.btn_keep = button()
        self.btn_keep.setToolTip("Stores these values on the trackball")
        self.btn_keep.clicked.connect(self.keep.emit)
        line = QHBoxLayout()
        line.addWidget(self.btn_keep)
        line.addStretch()
        v.addLayout(line)
        v.addSpacing(14)

        line = QHBoxLayout()
        line.addWidget(QLabel(f"How did it feel ({NEXT_KEY})?"))
        self.which = QButtonGroup(self)
        for i, knob in enumerate(tt.ACCEL_ALL):
            b = button(knob.name)
            b.setCheckable(True)
            self.which.addButton(b, i)
            line.addWidget(b)
        line.addStretch()
        self.which.idClicked.connect(lambda _i: self._show_question())
        v.addLayout(line)
        self.lbl_ask = QLabel()
        self.lbl_ask.setTextFormat(Qt.TextFormat.PlainText)
        v.addWidget(self.lbl_ask)
        self.answers = Answers(FEEL_KEYS)
        self.answers.answered.connect(self._answer)
        v.addWidget(self.answers)
        self.knobs: Sequence[tt.Knob] = tt.ACCEL  # those of this trackball; begin() sets them
        self.feels: List[Optional[int]] = [None] * len(self.knobs)
        self.played: tt.Values = ()

    # ---- the question ----
    def begin(self, played: tt.Values, own: tt.Values) -> None:
        """A new round: no answers yet. Asks first about a value that isn't the user's own."""
        self.knobs = tt.ACCEL_ALL[:len(played)]
        self.played, self.feels = played, [None] * len(played)
        for i, row in enumerate(self.rows):
            row.setVisible(i < len(played))
            self.which.button(i).setVisible(i < len(played))
        first = next((i for i, (a, b) in enumerate(zip(played, own)) if a != b), 0)
        self.which.button(first).setChecked(True)
        self._show_question()

    def _show_question(self) -> None:
        i = self.which.checkedId()
        knob = self.knobs[i]
        for b, k, feel in zip(self.which.buttons(), self.knobs, self.feels):
            b.setText(k.name + (" ✓" if feel is not None else ""))
        self.lbl_ask.setText(f"{knob.name}, this round {knob.text(self.played[i])}:")
        self.answers.begin(knob.feels, self.feels[i])

    def _answer(self) -> None:
        self.feels[self.which.checkedId()] = self.answers.feel
        self._show_question()
        self.answered.emit()

    # ---- the values ----
    def show_picked(self, picked: tt.Values, own: tt.Values, suggested: Optional[tt.Values], measured: Optional[float],
                    tel: Optional[LiveTelemetry]) -> None:
        for row, knob, now, mine in zip(self.rows, self.knobs, picked, own):
            row.show_value(knob, now, mine, tel)
        seen: List[tt.Values] = []
        offset = tt.ACCEL.index(tt.ACCEL_OFFSET)
        ready = {OWN: own, DEFAULTS: tt.defaults(self.knobs), ROUND: self.played, SUGGESTED: suggested,
                 MEASURED: None if measured is None else (*own[:offset], measured, *own[offset + 1:])}
        for key, values in ready.items():
            b = self.sets[key][0]
            b.setVisible(values is not None and values not in seen)  # the same ones under two names help nobody
            if values is not None:
                seen.append(values)
                b.setEnabled(values != picked)
                self.sets[key] = (b, values)
        if measured is not None:
            self.sets[MEASURED][0].setText(f"Offset {tt.ACCEL_OFFSET.text(measured)} ({MEASURED})")
        self.btn_keep.setText(f"Keep {set_text(picked, own)} ({KEEP_KEY})")
        self.btn_keep.setVisible(picked != own)

    def set_narrow(self, narrow: bool) -> None:
        for row in self.rows:
            row.lbl_own.setVisible(not narrow)

    def press(self, text: str) -> bool:
        """The keys of this panel's own buttons, without those of the rows."""
        if text in FEEL_KEYS:
            self.answers.press(text)
        elif text == NEXT_KEY:
            self.which.button((self.which.checkedId() + 1) % len(self.knobs)).click()
        elif text == KEEP_KEY and not self.btn_keep.isHidden():
            self.btn_keep.click()
        elif text in self.sets and not self.sets[text][0].isHidden():
            self.sets[text][0].click()
        else:
            return False
        return True


def after_answers(played: Sequence[float], feels: Sequence[Optional[int]], tel: Optional[LiveTelemetry]) -> tt.Values:
    """The values to go on with: this round's, each a step further where it felt wrong."""
    found = []
    for knob, now, feel in zip(tt.ACCEL_ALL, played, feels):
        further = tt.next_value(knob, now, feel, tel) if feel is not None else None
        found.append(round(now if further is None else further, 2))
    return tuple(found)
