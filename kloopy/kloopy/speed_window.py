"""The window Speed Test (speed_test.py): five seconds without touching the ball, then rolling it."""

from __future__ import annotations

import time
from typing import Callable, List, Optional

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QCursor
from PyQt6.QtWidgets import (QDialog, QHBoxLayout, QHeaderView, QLabel, QProgressBar, QPushButton,
                             QTableWidget, QTableWidgetItem, QVBoxLayout)

from . import speed_test as st
from .basic_ui import WrappedLabel, muted
from .plain_text import QMessageBox

REST_S, ROLL_S = 5.0, 8.0
GIVE_UP_S = 40.0  # nobody rolls the ball
TICK_MS = 20

START, REST, ROLL, END = range(4)
INTRO = ("Measures how quickly the trackball's processor answers, at rest and while the ball rolls. Run it once with each "
         "firmware and compare the rows. It takes about 15 seconds and changes nothing on the trackball.")


class SpeedWindow(QDialog):
    def __init__(self, title: str, model_id: str, open_device: Callable[[], object], path: Optional[str],
                 parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Speed Test – {title}")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self._model_id, self._open, self._path = model_id, open_device, path
        self.part, self.asker = START, None
        self._since = self._started = 0.0
        self._rest: List[float] = []
        self._moved: List[float] = []
        self._at = None
        v = QVBoxLayout(self)
        self.lbl_do = QLabel()
        font = self.lbl_do.font()
        font.setPointSizeF(font.pointSizeF() * 1.4)
        font.setBold(True)
        self.lbl_do.setFont(font)
        self.lbl_text = WrappedLabel()
        self.lbl_text.setTextFormat(Qt.TextFormat.PlainText)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Date", "Firmware", "At rest", "Rolling", "Rolling, slowest 1 %"])
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.table.verticalHeader().hide()
        head = self.table.horizontalHeader()
        head.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        head.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        v.addWidget(self.lbl_do)
        v.addWidget(self.lbl_text)
        v.addWidget(self.bar)
        v.addWidget(self.table, stretch=1)
        v.addWidget(muted("Time until an answer arrives; less is better. USB alone takes about 1 ms. Compare only results "
                          "from the same computer and USB port, and take differences below 0.5 ms as equal."))
        row = QHBoxLayout()
        self.btn_clear = QPushButton("Delete Results…")
        self.btn_go = QPushButton("Start")
        self.btn_close = QPushButton("Close")
        for b in (self.btn_clear, self.btn_close):
            b.setAutoDefault(False)
        self.btn_go.setDefault(True)
        self.btn_clear.clicked.connect(self._clear)
        self.btn_go.clicked.connect(self._start)
        self.btn_close.clicked.connect(self.reject)
        row.addWidget(self.btn_clear)
        row.addStretch(1)
        row.addWidget(self.btn_go)
        row.addWidget(self.btn_close)
        v.addLayout(row)
        self.resize(760, 460)
        self._timer = QTimer(self)
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self.tick)
        self._say("Is this firmware fast?", INTRO)
        self._fill()

    def _say(self, title: str, text: str) -> None:
        self.lbl_do.setText(title)
        self.lbl_text.setText(text)

    def _fill(self) -> None:
        tests = [r for r in st.load() if r["model"] == self._model_id][::-1]
        self.table.setRowCount(len(tests))
        for y, r in enumerate(tests):
            for x, text in enumerate((r["day"], r["firmware"], f"{r['rest'][0]:.1f} ms", f"{r['roll'][0]:.1f} ms",
                                      f"{r['roll'][1]:.1f} ms")):
                item = QTableWidgetItem(text)
                item.setToolTip(text)
                if x > 1:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if y == 0 and self.part == END:
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                self.table.setItem(y, x, item)
        self.btn_clear.setEnabled(bool(tests))

    # ---- measuring ----
    def _start(self) -> None:
        self._stop()
        self._rest, self._moved, self._at = [], [], None
        self.asker = st.Asker(self._open, self._path)
        self.part, self._since = REST, time.monotonic()
        self._started = self._since
        self.btn_go.setEnabled(False)
        self._say("Don't touch the ball", "Measuring at rest…")
        self._timer.start()

    def tick(self) -> None:
        now, asker = time.monotonic(), self.asker
        if asker is None or self.part not in (REST, ROLL):
            return
        if asker.failed is not None:
            self._over("The trackball didn't answer", "Unplug it, plug it in again and start the test once more.")
            return
        at = QCursor.pos()
        moved = self._at is not None and at != self._at
        self._at = at
        if moved:
            self._moved.append(now)
        samples = list(asker.samples)
        if self.part == REST:
            if now - self._started > GIVE_UP_S:
                self._over("It never came to rest" if samples else "The trackball didn't answer",
                           "Leave the ball alone for five seconds after you click “Measure Again”." if samples else
                           "Unplug it, plug it in again and start the test once more.")
                return
            if moved or not samples:  # from the last movement on
                self._since = now
            self.bar.setValue(int(500 * min(1.0, (now - self._since) / REST_S)))
            if now - self._since >= REST_S:
                self._rest = [ms for asked, ms in samples if asked >= self._since + 0.2]
                self.part, self._since = ROLL, now
                self._say("Now roll the ball in circles", "Keep the pointer over this window, and don't stop until the bar is full.")
            return
        ms = st.rolling([s for s in samples if s[0] >= self._since], self._moved)
        done = sum(1 for m in self._moved if m >= self._since) * TICK_MS / 1000 / ROLL_S
        self.bar.setValue(500 + int(500 * min(1.0, done)))
        if done >= 1:
            self._result(st.numbers(self._rest), st.numbers(ms))
        elif now - self._since > GIVE_UP_S:
            self._over("Not enough movement", "The ball has to roll for about 8 seconds, with the pointer over this window.")

    def _result(self, rest: Optional[list], roll: Optional[list]) -> None:
        if rest is None or roll is None:
            self._over("Too few answers", "Something else keeps the trackball busy. Close other programs that use it and try again.")
            return
        result = {"model": self._model_id, "firmware": st.firmware_name(self._model_id, self.asker.reading),
                  "rest": rest, "roll": roll}
        before = next((r for r in reversed(st.load()) if r["model"] == self._model_id
                       and r["firmware"] != result["firmware"]), None)
        text = st.verdict(result) + (" " + st.compare(result, before) if before else "")
        try:
            st.add(result)
        except OSError:
            text += " The result couldn't be saved."
        self._over(f"{roll[0]:.1f} ms while rolling, {rest[0]:.1f} ms at rest", text)

    def _over(self, title: str, text: str) -> None:
        self._stop()
        self.part = END
        self._say(title, text)
        self._fill()
        self.btn_go.setText("Measure Again")
        self.btn_go.setEnabled(True)

    def _stop(self) -> None:
        self._timer.stop()
        self.bar.setValue(0)
        if self.asker is not None:
            self.asker.stop()

    def _clear(self) -> None:
        if QMessageBox.question(self, "Delete Results", "Delete all speed test results on this computer, for every "
                                "trackball?") == QMessageBox.StandardButton.Yes:
            st.clear()
            self._fill()

    def done(self, result: int) -> None:
        self._stop()
        super().done(result)
