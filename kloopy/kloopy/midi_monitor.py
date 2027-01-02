"""The MIDI monitor: a window that shows what the trackball sends over MIDI, to keep beside a music program.

Top: one row for each control, with its last value, which way it went and how often it sent; a row lights up
briefly when its control sends. Below: the events as they arrive, with the time. It only listens (midi_input.py).
Nothing of it goes into the log: names and numbers say what the user works with. "Copy" is the user's own doing.
"""

from __future__ import annotations

import time
from typing import Callable, Dict, List, Optional, Tuple

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QBrush, QGuiApplication
from PyQt6.QtWidgets import (
    QAbstractItemView, QCheckBox, QDialog, QHBoxLayout, QHeaderView, QLabel, QPlainTextEdit, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from . import midi_controls
from .basic_ui import WrappedLabel, heading
from .hid_device import MockPloopyDevice
from .midi_controls import FIXED, NOTE, MidiControl, MidiControls
from .midi_input import (
    BUSY, CC, LISTENING, NOTE_OFF, NOTE_ON, OTHER, UNAVAILABLE, FakeBackend, MidiEvent, MidiListener, control_of,
    direction,
)

POLL_MS = 30
LIT_S = 0.25  # how long a row stays lit after its control sent
LINES = 2000  # the list keeps the last ones
UP, DOWN = f"{midi_controls.UP_SIGN} up", f"{midi_controls.DOWN_SIGN} down"
COLUMNS = ("Control", "Sends", "Last value", "Direction", "Count")
Key = Tuple  # ("control", index) or ("other", kind, channel, number)


def sends(kind: str, channel: int, number: int) -> str:
    return f"{'Note' if kind in (NOTE_ON, NOTE_OFF) else 'CC'} {number} · ch {channel}"


def preview_bytes(c: MidiControl, what: int) -> bytes:
    """What "Test" would make the trackball send, for the preview without a trackball."""
    ch = (c.channel - 1) & 0x0F
    if c.kind == NOTE:
        return bytes((0x80 | ch, c.number, 0) if what == midi_controls.TEST_RELEASE else (0x90 | ch, c.number, c.strength))
    if c.kind == FIXED:
        value = c.release if what == midi_controls.TEST_RELEASE else c.press
        return b"" if value is None else bytes((0xB0 | ch, c.number, value))
    if what == midi_controls.TEST_RELEASE:
        return b""
    up, step = what == midi_controls.TEST_UP, max(1, min(c.step, 63))
    value = {1: step if up else 128 - step, 2: 64 + step if up else 64 - step, 3: step if up else 64 + step}.get(
        c.relative, 64 + step if up else 64 - step)
    return bytes((0xB0 | ch, c.number, value & 0x7F))


class MidiMonitorWindow(QDialog):
    """controls: the page's controls as they are now (drafts too). why: a sentence when nothing can arrive and
    the window can tell why ("" otherwise). listener: makes the MidiListener; tests and the preview give a fake."""

    def __init__(self, controls: Callable[[], Optional[MidiControls]], why: Callable[[], str],
                 listener: Callable[[], MidiListener], feed: Optional[Callable[[], None]] = None,
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("MIDI Monitor")
        self.resize(560, 620)
        self._controls, self._why, self._make, self._feed = controls, why, listener, feed
        self.listener: Optional[MidiListener] = None
        self._rows: Dict[Key, int] = {}
        self._last: Dict[Key, int] = {}  # the last value
        self._count: Dict[Key, int] = {}
        self._lit: Dict[Key, float] = {}  # until when
        self._names: tuple = ()
        self.lines = 0
        v = QVBoxLayout(self)
        self.lbl_state = WrappedLabel("")
        self.lbl_state.setTextFormat(Qt.TextFormat.PlainText)
        v.addWidget(self.lbl_state)
        v.addWidget(heading("Controls", 1.05))
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in range(1, len(COLUMNS)):
            self.table.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setAccessibleName("The controls, with what each one sent last")
        v.addWidget(self.table, stretch=2)
        v.addWidget(heading("Events", 1.05))
        self.list = QPlainTextEdit()
        self.list.setReadOnly(True)
        self.list.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.list.setMaximumBlockCount(LINES)
        self.list.setAccessibleName("The events as they arrive, the newest at the bottom")
        v.addWidget(self.list, stretch=3)
        row = QHBoxLayout()
        self.btn_pause = QPushButton("Pause")
        self.btn_pause.setCheckable(True)
        self.btn_pause.setToolTip("Stop the list, to read it. The rows above go on")
        self.btn_pause.toggled.connect(lambda on: self.btn_pause.setText("Go on" if on else "Pause"))
        self.btn_clear = QPushButton("Clear")
        self.btn_clear.clicked.connect(self.clear)
        self.btn_copy = QPushButton("Copy")
        self.btn_copy.setToolTip("Copy the list of events")
        self.btn_copy.clicked.connect(self.copy)
        for b in (self.btn_pause, self.btn_clear, self.btn_copy):
            b.setAutoDefault(False)
            row.addWidget(b)
        row.addStretch(1)
        self.chk_top = QCheckBox("Keep on top")
        self.chk_top.setToolTip("Above other windows, such as your music program's")
        self.chk_top.toggled.connect(self._keep_on_top)
        # a Wayland program can't put its own window above the others: no switch that does nothing
        self.chk_top.setVisible(self.can_keep_on_top())
        row.addWidget(self.chk_top)
        self.lbl_top = QLabel("To keep it on top: right-click the title bar")
        self.lbl_top.setEnabled(False)
        self.lbl_top.setVisible(not self.can_keep_on_top())
        row.addWidget(self.lbl_top)
        v.addLayout(row)
        self._timer = QTimer(self)
        self._timer.setInterval(POLL_MS)
        self._timer.timeout.connect(self.tick)
        self._show_rows()
        self._show_state()

    @staticmethod
    def can_keep_on_top() -> bool:
        return not QGuiApplication.platformName().lower().startswith("wayland")

    def _keep_on_top(self, on: bool) -> None:
        shown = self.isVisible()
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, on)
        if shown:  # a changed flag hides the window
            self.show()

    # ---- listening: only while the window is shown, so that other programs get the input back ----
    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self.listener is None:
            self.listener = self._make()
            self.listener.start()
            self._timer.start()
            self._show_state()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        if not self.isVisible():  # not for the moment a window flag changes
            QTimer.singleShot(0, self._let_go_if_hidden)

    def _let_go_if_hidden(self) -> None:
        if not self.isVisible():
            self.let_go()

    def let_go(self) -> None:
        self._timer.stop()
        listener, self.listener = self.listener, None
        if listener is not None:
            listener.stop()

    def listen_again(self) -> None:
        """With a new listener: what to listen to has changed."""
        if self.listener is not None:
            self.listener.stop()
            self.listener = self._make()
            self.listener.start()

    def tick(self) -> None:
        if self.listener is None:
            return
        if self._feed is not None:
            self._feed()
        got = self.listener.poll()
        self._show_rows()
        if got:
            self.take(got)
        self._dim()
        self._show_state()

    # ---- what is shown ----
    def _show_state(self) -> None:
        listener, why = self.listener, self._why()
        if listener is None:
            text = "Not listening."
        elif listener.state == LISTENING:
            text = "Listening to: " + ", ".join(listener.sources) + "." + (f" {why}" if why else "")
        elif listener.state == BUSY:
            text = ("Another program is using the trackball's MIDI input, so nothing arrives here. Windows lets "
                    "only one program listen at a time: close the input there, or use that program's own monitor.")
        elif listener.state == UNAVAILABLE:
            text = listener.reason or "This computer's MIDI can't be used."
        else:
            text = why or "No trackball's MIDI output is to be seen. Waiting for one."
        if self.lbl_state.text() != text:
            self.lbl_state.setText(text)

    def _name(self, key: Key) -> Tuple[str, str]:
        controls = self._controls()
        if key[0] == "control":
            c = controls.slots[key[1]] if controls is not None else None
            if c is None:
                return f"MIDI {key[1] + 1} (removed)", ""
            return c.name or f"MIDI {key[1] + 1}", sends(NOTE_ON if c.kind == NOTE else CC, c.channel, c.number)
        return "not one of the controls", sends(*key[1:])

    def _show_rows(self) -> None:
        """A row for every control there is, then one for everything else that arrived. Names follow the page."""
        controls = self._controls()
        slots = controls.slots if controls is not None else []
        names = tuple((i, c.name, c.kind, c.channel, c.number) for i, c in enumerate(slots) if c is not None)
        others = [k for k in self._rows if k[0] == "other" or (k[0] == "control" and self._count.get(k))]
        if names == self._names and self.table.rowCount() == len(self._rows):
            return
        self._names = names
        keys: List[Key] = [("control", i) for i, *_rest in names]
        keys += [k for k in others if k not in keys]
        self._rows = {key: row for row, key in enumerate(keys)}
        self.table.setRowCount(len(keys))
        for key, row in self._rows.items():
            for col in range(len(COLUMNS)):
                item = QTableWidgetItem()
                if col >= 2:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(row, col, item)
            self._fill(key)

    def _fill(self, key: Key, way: Optional[int] = None) -> None:
        row = self._rows[key]
        name, what = self._name(key)
        self.table.item(row, 0).setText(name)
        self.table.item(row, 1).setText(what)
        self.table.item(row, 2).setText("" if key not in self._last else str(self._last[key]))
        if way is not None:
            self.table.item(row, 3).setText(UP if way > 0 else DOWN if way < 0 else "")
        self.table.item(row, 4).setText(str(self._count.get(key, 0)) if self._count.get(key) else "")

    def _paint(self, key: Key, lit: bool) -> None:
        pal = self.palette()
        back = QBrush(pal.highlight().color()) if lit else QBrush()
        fore = QBrush(pal.highlightedText().color()) if lit else QBrush()
        font = self.table.font()
        font.setBold(lit)  # not by colour alone
        for col in range(len(COLUMNS)):
            item = self.table.item(self._rows[key], col)
            item.setBackground(back)
            item.setForeground(fore)
            item.setFont(font)

    def _dim(self) -> None:
        now = time.monotonic()
        for key in [k for k, until in self._lit.items() if until <= now]:
            del self._lit[key]
            if key in self._rows:
                self._paint(key, False)

    def lit(self) -> List[str]:
        """The names of the rows that are lit now."""
        return [self.table.item(self._rows[k], 0).text() for k in self._lit if k in self._rows]

    def take(self, got: List[MidiEvent]) -> None:
        """What one poll brought: the rows, and the lines for the list in one step."""
        controls = self._controls()
        lines, ways = [], {}
        for ev in got:
            index = control_of(ev, controls)
            key: Key = ("control", index) if index is not None else ("other", ev.kind, ev.channel, ev.number)
            c = controls.slots[index] if index is not None else None
            way = direction(ev, c, self._last.get(key))
            if key not in self._rows:
                self._rows[key] = -1  # a row for it with the next _show_rows
            if ev.kind != OTHER:
                self._last[key] = ev.value
            self._count[key] = self._count.get(key, 0) + 1
            ways[key] = way
            stamp = time.strftime("%H:%M:%S", time.localtime(ev.at)) + f".{int(ev.at * 1000) % 1000:03d}"
            if ev.kind == OTHER:
                what = "other: " + ev.raw.hex(" ")
            else:
                what = f"{sends(ev.kind, ev.channel, ev.number)} = {ev.value}"
                if ev.kind == NOTE_OFF:
                    what += " (released)"
            name = self._name(key)[0] if index is not None else "–"
            sign = f"  {UP if way > 0 else DOWN}" if way else ""
            lines.append(f"{stamp}  {name}{sign}  ·  {what}")
        if any(row < 0 for row in self._rows.values()):
            self._rows = {k: r for k, r in self._rows.items() if r >= 0} | {
                k: self.table.rowCount() + n for n, k in enumerate(k for k, r in self._rows.items() if r < 0)}
            first = self.table.rowCount()
            self.table.setRowCount(len(self._rows))
            for row in range(first, len(self._rows)):
                for col in range(len(COLUMNS)):
                    item = QTableWidgetItem()
                    if col >= 2:
                        item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    self.table.setItem(row, col, item)
        until = time.monotonic() + LIT_S
        for key, way in ways.items():
            self._fill(key, way)
            self._lit[key] = until
            self._paint(key, True)
        if not self.btn_pause.isChecked():
            self.lines += len(lines)
            self.list.appendPlainText("\n".join(lines[-LINES:]))

    def clear(self) -> None:
        self.list.clear()
        self.lines = 0
        self._last, self._count, self._lit = {}, {}, {}
        self._rows, self._names = {}, ()
        self.table.setRowCount(0)
        self._show_rows()

    def copy(self) -> None:
        QGuiApplication.clipboard().setText(self.list.toPlainText())

    def closeEvent(self, event) -> None:  # noqa: N802
        self.let_go()
        super().closeEvent(event)


class MidiMonitorMixin:
    """MainWindow's part: the window, and in the preview without a trackball what "Test" would send."""

    midi_monitor: Optional[MidiMonitorWindow] = None
    midi_listener: Optional[Callable[[], MidiListener]] = None  # tests put a fake here; None: the system's
    _monitor_fake: Optional[FakeBackend] = None
    _monitor_fed = 0
    _monitor_on = None  # the preview's device the window listens to; None: the real MIDI system

    def _monitor_listener(self) -> MidiListener:
        if self.midi_listener is not None:
            return self.midi_listener()
        self._monitor_fake, self._monitor_on = None, self._monitor_preview_device()
        if self._monitor_on is not None:  # no trackball: what "Test" sends is shown, nothing else can come
            self._monitor_fake = FakeBackend(self.model.name)
            self._monitor_fed = len(self.device.midi_sent)
            return MidiListener("", lambda: self._monitor_fake)
        return MidiListener("ploopy")

    def _monitor_preview_device(self) -> Optional[MockPloopyDevice]:
        return self.device if isinstance(self.device, MockPloopyDevice) and self.device.midi else None

    def _monitor_feed(self) -> None:
        if self.midi_listener is None and self._monitor_preview_device() is not self._monitor_on:
            self.midi_monitor.listen_again()  # a trackball was plugged in, or a preview began or ended
        fake = self._monitor_fake
        if fake is None:
            return
        sent = self.device.midi_sent
        for packet in sent[self._monitor_fed:]:
            control = MidiControl.from_bytes(bytes(packet[:4]))
            data = preview_bytes(control, packet[4]) if control is not None else b""
            if data:
                fake.send(data)
        self._monitor_fed = len(sent)

    def _monitor_why(self) -> str:
        if self._no_trackball:
            return "No trackball is connected."
        if not self.custom_fw_panel._has_midi:
            return ("This trackball's firmware has no MIDI controls, so it sends nothing. The Firmware page has a kind "
                    "with them.")
        if self._monitor_preview_device() is not None and self.midi_listener is None:
            return "This is the preview without a trackball: only what “Test” would send is shown."
        return ""

    def _open_midi_monitor(self) -> None:
        win = self.midi_monitor
        if win is None:
            win = self.midi_monitor = MidiMonitorWindow(
                lambda: self.custom_fw_panel.cfg.midi if self.custom_fw_panel._has_midi else None,
                self._monitor_why, self._monitor_listener, self._monitor_feed, self)
        win.show()
        win.raise_()
        win.activateWindow()

    def _close_midi_monitor(self) -> None:
        if self.midi_monitor is not None:
            self.midi_monitor.close()
