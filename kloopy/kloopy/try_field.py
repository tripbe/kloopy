"""Basic mode's Pointer page: a small field to move, click and scroll in, so that a changed speed is felt at once
without leaving the page. Nothing is measured or stored; the training window is the place for practice.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPalette, QPen
from PyQt6.QtWidgets import QHBoxLayout, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget

from .basic_ui import heading, muted

SPOTS = ((0.18, 0.30), (0.78, 0.68), (0.50, 0.22), (0.22, 0.74), (0.84, 0.26), (0.48, 0.70))  # where the dot goes
RADII = (16, 11, 7)  # it gets smaller: the third is for the slow, exact moves
LINES = 60


class DotField(QWidget):
    """A dot to move to and click. Each hit sends it elsewhere; after a few it is smaller."""

    hit = pyqtSignal(int)  # how many so far

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.hits = 0
        self.setMinimumSize(200, 150)
        self.setMaximumHeight(260)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setAccessibleName("A dot to move the pointer to and click")
        self.setAccessibleDescription("For feeling the pointer speed. Each click on the dot moves it elsewhere.")

    def spot(self) -> QPointF:
        x, y = SPOTS[self.hits % len(SPOTS)]
        return QPointF(x * self.width(), y * self.height())

    def radius(self) -> int:
        return RADII[min(self.hits // len(SPOTS), len(RADII) - 1)]

    def mousePressEvent(self, event) -> None:  # noqa: N802
        gap = event.position() - self.spot()
        if event.button() == Qt.MouseButton.LeftButton and gap.x() ** 2 + gap.y() ** 2 <= (self.radius() + 2) ** 2:
            self.hits += 1
            self.hit.emit(self.hits)
            self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.palette()
        p.setPen(QPen(pal.color(QPalette.ColorRole.Mid), 1))
        p.setBrush(pal.color(QPalette.ColorRole.Base))
        p.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1), 6, 6)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(pal.color(QPalette.ColorRole.Highlight)))
        r = self.radius()
        p.drawEllipse(self.spot(), r, r)


class TryField(QWidget):
    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        top = QHBoxLayout()
        top.addWidget(heading("Try it here", 1.05), stretch=1)
        self.btn_again = QPushButton("Start over")
        self.btn_again.clicked.connect(self.start_over)
        top.addWidget(self.btn_again)
        v.addLayout(top)
        self.lbl_how = muted("")
        self.lbl_how.setWordWrap(True)
        v.addWidget(self.lbl_how)
        self.dots = DotField()
        self.dots.hit.connect(lambda _n: self._say())
        v.addWidget(self.dots, stretch=3)
        self.page = QPlainTextEdit()
        self.page.setReadOnly(True)
        self.page.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.page.setPlainText("\n".join(
            f"Line {n} of {LINES}" + ("  ·  scroll sideways  ·  " * 5 if n % 10 == 0 else "")
            for n in range(1, LINES + 1)))
        self.page.setAccessibleName("A long page to scroll in")
        self.page.setMinimumHeight(120)
        self.page.setMaximumHeight(220)
        v.addWidget(self.page, stretch=2)
        v.addStretch(1)
        self.setMinimumWidth(240)
        self._wheels = self._acceleration = False
        self.set_waiting(False)

    def set_waiting(self, waiting: bool) -> None:
        """waiting: changes on this page reach the trackball only with Save."""
        self._waiting = waiting
        self._say()

    def set_trackball(self, wheels: bool, acceleration: bool) -> None:
        """What the words may speak of: its wheels, and pointer acceleration as a setting on this page."""
        self._wheels, self._acceleration = wheels, acceleration
        self._say()

    def _say(self) -> None:
        hits = self.dots.hits
        count = f"{hits} hit{'s' if hits != 1 else ''}."
        if hits == 0:
            text = ("Click the dot; it moves on and gets smaller. Scroll in the page below it with the ball"
                    + (" and the wheels." if self._wheels else "."))
        elif self.dots.radius() == RADII[-1]:
            text = f"{count} Too fast for the small dot? Lower the pointer speed" + (
                ", or try pointer acceleration." if self._acceleration else ".")
        else:
            text = count
        if self._waiting:
            text += " A change above is felt after “Save”."
        self.lbl_how.setText(text)
        self.btn_again.setEnabled(hits > 0)

    def start_over(self) -> None:
        self.dots.hits = 0
        self.dots.update()
        self.page.verticalScrollBar().setValue(0)
        self._say()
