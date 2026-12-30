"""Two small parts of the training's pages for settings: a value to change, and the answers to "How did it feel?"."""

from __future__ import annotations

from typing import Optional, Sequence

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QFont, QFontMetrics
from PyQt6.QtWidgets import QButtonGroup, QHBoxLayout, QLabel, QPushButton, QWidget

from . import training_tune as tt
from .custom_channel import LiveTelemetry

CHANGE_KEYS = (("−", "+"), ("L", "H"), ("X", "C"), ("V", "B"), ("F", "G"))  # lower, higher


def button(text: str = "") -> QPushButton:
    b = QPushButton(text)
    b.setAutoDefault(False)
    b.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # Space is for the big button
    return b


def same(a: float, b: float) -> bool:
    return abs(a - b) < 0.006  # the trackball keeps two decimals


class KnobRow(QWidget):
    """A setting, its value, and one step lower or higher."""

    turned = pyqtSignal(int)  # training_tune.UP or DOWN

    def __init__(self, which: int) -> None:
        super().__init__()
        self._keys = CHANGE_KEYS[which]
        self._widest = "Takeoff: 0.15" if which % 2 else "Minimum factor: 0.15"  # side by side: the same in a column
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.lbl = QLabel()
        self.lbl.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl.setStyleSheet("font-weight: 600;")
        row.addWidget(self.lbl)
        self.btn_low, self.btn_high = button(), button()
        for b, way in ((self.btn_low, tt.DOWN), (self.btn_high, tt.UP)):
            b.clicked.connect(lambda _c=False, w=way: self.turned.emit(w))
            row.addWidget(b)
        self.lbl_own = QLabel()
        self.lbl_own.setTextFormat(Qt.TextFormat.PlainText)
        row.addWidget(self.lbl_own)
        row.addStretch()
        self.set_compact(False)

    def set_compact(self, on: bool) -> None:
        """For two of them side by side."""
        low, high = self._keys
        self.btn_low.setText(f"▼ ({low})" if on else f"Lower ({low})")
        self.btn_high.setText(f"▲ ({high})" if on else f"Higher ({high})")
        font = QFont(self.font())
        font.setWeight(QFont.Weight.DemiBold)
        self.lbl.setMinimumWidth(QFontMetrics(font).horizontalAdvance(self._widest) + 4 if on else 0)
        for b in (self.btn_low, self.btn_high):
            if on:
                b.setFixedWidth(b.fontMetrics().horizontalAdvance("▼ (M)") + 22)
            else:
                b.setMinimumWidth(0)
                b.setMaximumWidth(16777215)

    def show_value(self, knob: tt.Knob, now: float, own: float, tel: Optional[LiveTelemetry]) -> None:
        self.lbl.setText(f"{knob.name}: {knob.text(now)}")
        yours = "" if same(now, own) else f"Yours: {knob.text(own)}"
        self.lbl_own.setText(yours)
        self.lbl.setToolTip(yours)
        for b, way, word in ((self.btn_low, tt.DOWN, "Lower"), (self.btn_high, tt.UP, "Higher")):
            b.setEnabled(tt.next_value(knob, now, way, tel) is not None)
            b.setAccessibleName(f"{knob.name}: {word.lower()}")

    def press(self, text: str) -> bool:
        if text not in self._keys:
            return False
        (self.btn_low, self.btn_high)[self._keys.index(text)].click()
        return True


class Answers(QWidget):
    """Three buttons, one of them pressed at most: it should go up, is right, should go down."""

    answered = pyqtSignal()
    FEELS = (tt.UP, tt.RIGHT, tt.DOWN)

    def __init__(self, keys: str) -> None:
        super().__init__()
        self._keys, self._words = keys, ("", "", "")
        line = QHBoxLayout(self)
        line.setContentsMargins(0, 0, 0, 0)
        self.group = QButtonGroup(self)
        for i in range(3):
            b = button()
            b.setCheckable(True)
            self.group.addButton(b, i)
            line.addWidget(b)
        line.addStretch()
        self.group.idClicked.connect(self._chosen)

    def begin(self, words: Sequence[str], feel: Optional[int] = None) -> None:
        self._words = words
        self.group.setExclusive(False)
        for b, f in zip(self.group.buttons(), self.FEELS):
            b.setChecked(feel is not None and f == feel)
        self.group.setExclusive(True)
        self._show()

    def _show(self) -> None:
        """With a tick: a pressed button alone hardly stands out in a dark theme."""
        for b, text, key in zip(self.group.buttons(), self._words, self._keys):
            b.setText(f"{'✓ ' if b.isChecked() else ''}{text} ({key})")

    def _chosen(self, _id: int) -> None:
        self._show()
        self.answered.emit()

    @property
    def feel(self) -> Optional[int]:
        i = self.group.checkedId()
        return self.FEELS[i] if i >= 0 else None

    def press(self, text: str) -> bool:
        if text not in self._keys:
            return False
        self.group.button(self._keys.index(text)).click()
        return True
