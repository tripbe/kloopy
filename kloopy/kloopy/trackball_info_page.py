"""The page Trackball Info: what is known about each connected trackball (trackball_info.py), to look at or to copy.

The main window's trackball is read through its open connection. Others are opened for a moment, each in
a thread of its own, so one that doesn't answer keeps nobody waiting."""

from __future__ import annotations

import logging
import threading
from typing import Callable, Dict, List, Optional, Tuple

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFormLayout, QFrame, QGroupBox, QHBoxLayout, QLabel,
                             QProgressBar, QPushButton, QScrollArea, QVBoxLayout, QWidget)

from . import trackball_info as ti
from . import trackball_names
from .basic_ui import WrappedLabel, muted
from .help_window import about_lines
from .hid_device import DiscoveredDevice, MockPloopyDevice
from .log_pane import get_logger
from .speed_window import SpeedWindow

LOOK_MS = 2000
SHORT_S = 0.3  # an open connection is read in the window's own thread: don't wait long for an answer


class _Job:
    """Reads one trackball in the background. The page looks for the result; nothing is sent to it, as the window
    may be closed by then."""

    def __init__(self, found: DiscoveredDevice, open_device) -> None:
        self.result: Optional[ti.Reading] = None
        self.failed: Optional[str] = None  # "" = stopped
        self._stop = threading.Event()
        self._found, self._open = found, open_device
        self._thread = threading.Thread(target=self._work, daemon=True)
        self._thread.start()

    def _work(self) -> None:
        dev = None
        try:
            dev = self._open(self._found)
            dev.connect()
            if dev.device_path != self._found.path:  # connect() looks for the model elsewhere when it is gone
                raise ti.HidDeviceError("it is no longer where it was")
            result = ti.read(dev, stopped=self._stop.is_set)
        except ti.Stopped:
            self.failed = ""
        except Exception as exc:
            self.failed = type(exc).__name__
        else:
            self.result = result
        finally:
            if dev is not None:
                try:
                    dev.close()
                except Exception:
                    pass

    @property
    def running(self) -> bool:
        return self._thread.is_alive()

    def stop(self) -> None:
        self._stop.set()


class TrackballInfoPage(QWidget):
    def __init__(self, *, find: Callable[[], List[DiscoveredDevice]], in_window: Callable[[], object],
                 belongs: Callable[[DiscoveredDevice], bool], macros: Callable[[], Optional[tuple]],
                 open_device: Callable[[DiscoveredDevice], object], paused: Callable[[], bool],
                 parent: Optional[QWidget] = None) -> None:
        """in_window(): the main window's device if it is connected, or the simulated one. belongs(found): it is
        the main window's, also while that isn't connected. macros(): memory use of the main window's trackball."""
        super().__init__(parent)
        self._find, self._in_window, self._belongs = find, in_window, belongs
        self._macros, self._open_device, self._paused = macros, open_device, paused
        self._found: List[Optional[DiscoveredDevice]] = []  # [None]: the simulated one
        self._readings: Dict[str, ti.Reading] = {}
        self._notes: Dict[str, str] = {}
        self._jobs: Dict[str, _Job] = {}
        self._was_paused, self._expert = False, True
        self._mine: Optional[str] = None  # the main window's trackball when the list was made
        self._parts: List[ti.Section] = []
        self._drawn: List[Tuple[str, List[Tuple[str, bool]]]] = []  # which rows there are widgets for
        self._values: List[QWidget] = []
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        self.lbl_choose = QLabel("Show:")
        self.list = QComboBox()
        self.list.setAccessibleName("Which trackball to show")
        self.list.setToolTip("Only for this page: the rest of the window stays with its trackball")
        self.list.currentIndexChanged.connect(lambda _i: self._show())
        row.addWidget(self.lbl_choose)
        row.addWidget(self.list, stretch=1)
        v.addLayout(row)
        self.note = WrappedLabel()
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        v.addWidget(self.note)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        v.addWidget(self.scroll, stretch=1)
        buttons = QHBoxLayout()
        self.btn_read = QPushButton("Refresh")
        self.btn_read.clicked.connect(self.refresh)
        self.chk_auto = QCheckBox("Refresh every 2 seconds")
        self.btn_copy = QPushButton("Copy for a Report")
        self.btn_copy.setToolTip("All of it as text. It leaves out the serial number, the names you gave and your own "
                                 "file names.")
        self.btn_copy.clicked.connect(self._copy)
        buttons.addWidget(self.btn_read)
        buttons.addWidget(self.chk_auto)
        self.btn_speed = QPushButton("Speed Test…")
        self.btn_speed.setToolTip("How fast this firmware answers, at rest and while the ball rolls, to compare firmwares")
        self.btn_speed.clicked.connect(self._speed_test)
        buttons.addWidget(self.btn_speed)
        buttons.addStretch(1)
        buttons.addWidget(self.btn_copy)
        v.addLayout(buttons)
        self._timer = QTimer(self)
        self._timer.setInterval(LOOK_MS)
        self._timer.timeout.connect(self._tick)
        self._soon = QTimer(self)  # while something is being read
        self._soon.setInterval(50)
        self._soon.timeout.connect(self._collect)

    # ---- only while the page is on the screen ----
    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self.stop()

    def start(self) -> None:
        self.read_again()
        self._timer.start()

    def stop(self) -> None:
        self._timer.stop()
        self.release()

    def changed(self, expert: bool) -> None:
        """Another mode, trackball or firmware in the main window."""
        self._expert = expert
        if self._timer.isActive():
            self.read_again()

    def refresh(self) -> None:
        """All of them again; until then the old values stay."""
        before = set(self._jobs)
        self.look()
        if self._paused():
            return
        for found in self._found:
            if self._key(found) not in before | set(self._jobs):
                self._read(found)
        self._show()

    def _tick(self) -> None:
        self.look()
        if self.chk_auto.isChecked() and not self._jobs and 0 <= self.list.currentIndex() < len(self._found):
            self._read(self._found[self.list.currentIndex()])
            self._show()

    # ---- which trackballs there are ----
    @staticmethod
    def _key(found: Optional[DiscoveredDevice]) -> str:
        return "" if found is None else f"{found.path}|{found.serial}"

    def look(self) -> None:
        """Something plugged in or out, or free again?"""
        if self._paused():
            self._was_paused = True
            self.release()
            self._show()
            return
        again, self._was_paused = self._was_paused, False
        if again:  # flashed or overwritten meanwhile
            self._readings.clear()
            self._notes.clear()
        try:
            found: List[Optional[DiscoveredDevice]] = list(self._find())
        except Exception as exc:
            get_logger().log(logging.WARNING, f"Trackball info: looking for trackballs failed: {type(exc).__name__}")
            return
        dev = self._in_window()
        if isinstance(dev, MockPloopyDevice) and not getattr(dev, "device_path", None):
            found = [None]
        now = self._key(self._found[self.list.currentIndex()]) if 0 <= self.list.currentIndex() < len(self._found) else None
        changed = [self._key(f) for f in found] != [self._key(f) for f in self._found]
        self._found = found
        keys = {self._key(f) for f in found}
        for kept in (self._readings, self._notes):
            for key in set(kept) - keys:
                del kept[key]
        for key in set(self._jobs) - keys:
            self._jobs.pop(key).stop()
        if dev is not None:  # connected again
            for f in found:
                if f is not None and self._belongs(f):
                    self._notes.pop(self._key(f), None)
        titles = self._titles()
        mine = next((self._key(f) for f in found if f is None or self._belongs(f)), self._mine)
        if changed or mine != self._mine or titles != [self.list.itemText(i) for i in range(self.list.count())]:
            self._fill_list(titles, now)
        new = [f for f in found if self._key(f) not in self._readings and self._key(f) not in self._jobs
               and self._key(f) not in self._notes]
        for f in new:
            self._read(f)
        if changed or new or again:
            self._show()

    def _titles(self) -> List[str]:
        models = [f.model.model_id for f in self._found if f is not None]
        return [f"{self._in_window().model.short_name} (offline preview)" if f is None else
                trackball_names.title(f, models.count(f.model.model_id) == 1) for f in self._found]

    def _fill_list(self, titles: List[str], now: Optional[str]) -> None:
        keys = [self._key(f) for f in self._found]
        mine = next((i for i, f in enumerate(self._found) if f is None or self._belongs(f)), 0)
        if keys and keys[mine] != self._mine:  # like all pages, this one goes along with the window
            self._mine, now = keys[mine], None
        self.list.blockSignals(True)
        self.list.clear()
        self.list.addItems(titles)
        self.list.setCurrentIndex(keys.index(now) if now in keys else mine if keys else -1)
        self.list.blockSignals(False)
        for w in (self.lbl_choose, self.list):
            w.setVisible(len(keys) > 1)

    # ---- reading ----
    def read_again(self) -> None:
        self._readings.clear()
        self._notes.clear()
        self.look()

    def release(self) -> None:
        """Something else needs a trackball: stop reading. look() starts again."""
        for job in self._jobs.values():
            job.stop()
        self._jobs.clear()
        self._soon.stop()

    def _read(self, found: Optional[DiscoveredDevice]) -> None:
        key, dev = self._key(found), self._in_window()
        if found is not None and not self._belongs(found):
            self._jobs[key] = _Job(found, self._open_device)
            self._soon.start()
            return
        if dev is None:  # opened here, the main window couldn't pick it up again
            self._readings.pop(key, None)
            self._notes[key] = "Kloopy isn't connected to it. Click “Find trackballs”."
            return
        before = getattr(dev, "timeout_s", None)
        try:
            if before is not None:
                dev.timeout_s = min(before, SHORT_S)
            self._readings[key] = ti.read(dev, macros=lambda _dev: self._macros())
            self._notes.pop(key, None)
        except Exception as exc:
            self._failed(key, type(exc).__name__)
        finally:
            if before is not None:
                dev.timeout_s = before

    def _failed(self, key: str, why: str) -> None:
        self._readings.pop(key, None)
        self._notes[key] = "It didn't answer. Unplug it, plug it in again, then click “Refresh”."
        get_logger().log(logging.WARNING, f"Trackball info: reading failed ({why})")

    def _collect(self) -> None:
        for key, job in list(self._jobs.items()):
            if job.running:
                continue
            del self._jobs[key]
            if job.result is not None:
                self._readings[key] = job.result
                self._notes.pop(key, None)
            elif job.failed:
                self._failed(key, job.failed)
        if not self._jobs:
            self._soon.stop()
        self._show()

    # ---- showing ----
    def _show(self) -> None:
        i = self.list.currentIndex()
        there = 0 <= i < len(self._found)
        found = self._found[i] if there else None
        key = self._key(found)
        reading = self._readings.get(key) if there else None
        paused = self._paused()
        if paused:
            note = "Waiting until the other window has finished with the trackball."
        elif not there:
            note = "No trackball is connected."
        elif key in self._jobs and reading is None:
            note = "Reading…"
        else:
            note = self._notes.get(key, reading.error if reading is not None else "")
        self.note.setText(note)
        self.note.setVisible(bool(note))
        self.btn_read.setEnabled(not paused)
        self.btn_speed.setEnabled(not paused and found is not None)  # nothing to measure on a simulated one
        dev = self._in_window()
        if there and (found is not None or dev is not None):
            parts = ti.sections(found.model if found is not None else dev.model, found, reading)
        else:
            parts = []
        self.btn_copy.setEnabled(bool(parts))
        if parts != self._parts:
            self.btn_copy.setText("Copy for a Report")
        self._parts = parts
        self._draw()

    def _draw(self) -> None:
        parts = [(s.title, [r for r in s.rows if self._expert or not r.expert]) for s in self._parts]
        rows = [r for _t, rs in parts for r in rs]
        drawn = [(title, [(r.label, r.used is not None) for r in rs]) for title, rs in parts]
        if drawn != self._drawn or self.scroll.widget() is None:
            self._drawn = drawn
            self._build(parts)
        for widget, r in zip(self._values, rows):
            if isinstance(widget, QProgressBar):
                used, size = r.used
                widget.setRange(0, 1000)
                widget.setValue(min(1000, 1000 * used // size))
                widget.setFormat(r.value)
            else:
                lines = r.value.splitlines()
                text = r.value if len(lines) < 2 else "\n".join("• " + line for line in lines)
                if text != widget.text():  # keeps what is selected
                    widget.setText(text)
            widget.setToolTip(r.tip)

    def _build(self, parts: List[Tuple[str, List[ti.Row]]]) -> None:
        at = self.scroll.verticalScrollBar().value()
        page, self._values = QWidget(), []
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 6, 0)
        width = max((self.fontMetrics().horizontalAdvance(r.label + ":") for _t, rows in parts for r in rows), default=0)
        for title, rows in parts:
            box = QGroupBox(title)
            form = QFormLayout(box)
            for r in rows:
                if r.used is not None:
                    value: QWidget = QProgressBar()
                    value.setAccessibleName(r.label)
                else:
                    value = WrappedLabel()
                    value.setTextFormat(Qt.TextFormat.PlainText)
                    value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                label = QLabel(r.label + ":")
                label.setToolTip(r.tip)
                label.setMinimumWidth(width + 6)
                label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
                form.addRow(label, value)
                self._values.append(value)
            v.addWidget(box)
        v.addStretch(1)
        self.scroll.setWidget(page)
        self.scroll.verticalScrollBar().setValue(at)

    def text(self) -> str:
        return "\n".join(about_lines()) + "\n\n" + ti.as_text(self._parts)

    def _speed_test(self) -> None:
        i = self.list.currentIndex()
        found = self._found[i] if 0 <= i < len(self._found) else None
        if found is None or self._paused():
            return
        self.stop()  # its questions would be in the way
        self.speed = SpeedWindow(self.list.itemText(i), found.model.model_id, lambda: self._open_device(found), found.path,
                                 self)
        self.speed.setModal(True)
        self.speed.finished.connect(lambda _r: self.start() if self.isVisible() else None)
        self.speed.show()

    def _copy(self) -> None:
        QApplication.clipboard().setText(self.text())
        self.btn_copy.setText("Copied")


class TrackballInfoMixin:
    """For the main window."""

    info_page: Optional[TrackballInfoPage] = None

    def _build_info_page(self) -> TrackballInfoPage:
        self.info_page = TrackballInfoPage(
            find=lambda: self._find_trackballs(), in_window=self._info_device, belongs=self._is_window_trackball,
            macros=lambda: self.macro_editor.stored_usage() if self._preview is None else None,
            open_device=lambda found: self._device_for(found), paused=self._trackball_taken)
        return self.info_page

    def _info_device(self):
        """The connected trackball, or the simulated one if that is what the window is for."""
        real = self._real_device()
        if real is not None or self._preview is not None or self._no_trackball:
            return real
        return self.device if isinstance(self.device, MockPloopyDevice) and self.device.connected else None
