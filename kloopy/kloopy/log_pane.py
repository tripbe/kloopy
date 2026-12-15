"""Activity log: Python logging -> a dockable pane and ~/.config/kloopy/kloopy.log."""

from __future__ import annotations

import html
import logging
import logging.handlers
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFileDialog,
    QHBoxLayout,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

LOGGER_NAME = "kloopy"
MAX_ENTRIES = 5000
LOG_FILE_BYTES = 512 * 1024


def get_logger() -> logging.Logger:
    log = logging.getLogger(LOGGER_NAME)
    if log.level == logging.NOTSET:
        log.setLevel(logging.INFO)
        log.addHandler(logging.NullHandler())  # no stderr fallback when no pane/file is attached
    return log


def setup_file_logging(base_dir: Path) -> Optional[Path]:
    """Also write the log to base_dir/kloopy.log (rotated at 512 KB, 3 old files kept)."""
    log = get_logger()
    path = base_dir / "kloopy.log"
    for h in log.handlers:
        if isinstance(h, logging.handlers.RotatingFileHandler):
            return path
    try:
        base_dir.mkdir(parents=True, exist_ok=True)
        handler = logging.handlers.RotatingFileHandler(
            path, maxBytes=LOG_FILE_BYTES, backupCount=3, encoding="utf-8"
        )
    except OSError:
        return None
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)-7s %(device)s%(message)s", "%Y-%m-%d %H:%M:%S")
    )
    handler.addFilter(_DeviceDefault())
    log.addHandler(handler)
    return path


class _DeviceDefault(logging.Filter):
    """Make %(device)s available on every record ('' when not given)."""

    def filter(self, record: logging.LogRecord) -> bool:
        dev = getattr(record, "device", "")
        record.device = f"[{dev}] " if dev and not str(dev).startswith("[") else (dev or "")
        return True


@dataclass
class LogEntry:
    time: datetime
    level: int
    device: str
    message: str

    def plain(self) -> str:
        lvl = "" if self.level < logging.WARNING else f"{logging.getLevelName(self.level)}: "
        dev = f"{self.device:<8} " if self.device else " " * 9
        return f"{self.time:%H:%M:%S}  {dev}{lvl}{self.message}"


class _Bridge(QObject):
    entry = pyqtSignal(object)


class QtLogHandler(logging.Handler):
    """Forwards records to the GUI thread through a Qt signal."""

    def __init__(self) -> None:
        super().__init__(logging.INFO)
        self.bridge = _Bridge()

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = record.getMessage()
            if record.exc_info:
                msg += "\n" + logging.Formatter().formatException(record.exc_info)
            dev = str(getattr(record, "device", "") or "").strip("[] ")
            self.bridge.entry.emit(LogEntry(datetime.fromtimestamp(record.created), record.levelno, dev, msg))
        except Exception:  # never let logging break the app
            pass


class LogPane(QWidget):
    """Filterable activity log with Copy / Clear / Save and a 'Watch trackball' switch."""

    watchToggled = pyqtSignal(bool)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._entries: List[LogEntry] = []

        v = QVBoxLayout(self)
        v.setContentsMargins(4, 2, 4, 4)
        bar = QHBoxLayout()
        self.edt_filter = QLineEdit()
        self.edt_filter.setPlaceholderText("Filter log…")
        self.edt_filter.setClearButtonEnabled(True)
        self.edt_filter.textChanged.connect(self._render)
        self.chk_problems = QCheckBox("Warnings && errors only")
        self.chk_problems.toggled.connect(self._render)
        self.chk_watch = QCheckBox("Watch trackball")
        self.chk_watch.setToolTip(
            "Log drag scroll, sniper, layer and DPI changes made on the trackball itself "
            "(wiggle, lock keys, buttons). Needs the custom firmware."
        )
        self.chk_watch.toggled.connect(self.watchToggled.emit)
        btn_copy = QPushButton("Copy")
        btn_copy.clicked.connect(lambda: QApplication.clipboard().setText(self.text()))
        btn_clear = QPushButton("Clear")
        btn_clear.clicked.connect(self.clear)
        btn_save = QPushButton("Save…")
        btn_save.clicked.connect(self._save)
        bar.addWidget(self.edt_filter, stretch=1)
        for w in (self.chk_problems, self.chk_watch, btn_copy, btn_clear, btn_save):
            bar.addWidget(w)
        v.addLayout(bar)

        self.view = QPlainTextEdit()
        self.view.setReadOnly(True)
        self.view.setMaximumBlockCount(MAX_ENTRIES)
        self.view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        font = self.view.font()
        font.setFamily("monospace")
        font.setStyleHint(font.StyleHint.Monospace)
        self.view.setFont(font)
        v.addWidget(self.view, stretch=1)

        self.handler = QtLogHandler()
        self.handler.bridge.entry.connect(self.add_entry)

    # ---- API --------------------------------------------------------------
    def attach(self) -> None:
        get_logger().addHandler(self.handler)

    def detach(self) -> None:
        get_logger().removeHandler(self.handler)

    def entries(self) -> List[LogEntry]:
        return list(self._entries)

    def text(self) -> str:
        return "\n".join(e.plain() for e in self._entries if self._matches(e))

    def clear(self) -> None:
        self._entries.clear()
        self.view.clear()

    def add_entry(self, entry: LogEntry) -> None:
        self._entries.append(entry)
        if len(self._entries) > MAX_ENTRIES:
            del self._entries[: len(self._entries) - MAX_ENTRIES]
        if self._matches(entry):
            self._append(entry)

    # ---- rendering --------------------------------------------------------
    def _matches(self, e: LogEntry) -> bool:
        if self.chk_problems.isChecked() and e.level < logging.WARNING:
            return False
        needle = self.edt_filter.text().strip().lower()
        return not needle or needle in e.plain().lower()

    def _append(self, e: LogEntry) -> None:
        color = {logging.WARNING: "#d97706", logging.ERROR: "#dc2626", logging.CRITICAL: "#dc2626"}.get(
            e.level if e.level < logging.ERROR else logging.ERROR
        )
        text = html.escape(e.plain()).replace("\n", "<br>")
        line = f'<span style="color:{color}">{text}</span>' if color else text
        self.view.appendHtml(f'<pre style="margin:0">{line}</pre>')
        sb = self.view.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _render(self) -> None:
        self.view.clear()
        for e in self._entries:
            if self._matches(e):
                self._append(e)

    def _save(self) -> None:
        fn, _ = QFileDialog.getSaveFileName(
            self, "Save Log", str(Path.home() / "kloopy-log.txt"), "Text (*.txt);;All Files (*)"
        )
        if fn:
            Path(fn).write_text("\n".join(e.plain() for e in self._entries) + "\n", encoding="utf-8")


def watch_changes(prev, tel) -> List[str]:
    """Human-readable differences between two LiveTelemetry snapshots."""
    if prev is None or tel is None:
        return []
    out: List[str] = []
    if tel.drag_scroll_active != prev.drag_scroll_active:
        out.append(f"drag scroll {'ON' if tel.drag_scroll_active else 'OFF'}")
    if tel.sniper_active != prev.sniper_active:
        out.append(f"sniper {'ON' if tel.sniper_active else 'OFF'}")
    if tel.gesture_active != prev.gesture_active:
        out.append(f"gesture mode {'ON' if tel.gesture_active else 'OFF'}")
    if tel.active_layer != prev.active_layer:
        out.append(f"active layer L{prev.active_layer} → L{tel.active_layer}")
    if tel.current_cpi != prev.current_cpi:
        out.append(f"DPI {prev.current_cpi} → {tel.current_cpi}")
    if tel.left_handed != prev.left_handed:
        out.append(f"{'left' if tel.left_handed else 'right'}-handed mode")
    return out

