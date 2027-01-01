"""The Help window: one window with a topic list, a search and the text.

The text is data/help/troubleshooting.md and settings.md (what the settings are for; explain.py shows
its topics beside the settings). Each topic is a "## Title" with a line
"<!-- id: some-id -->" directly above; `open_help("some-id")` opens it there.
"""

from __future__ import annotations

import platform
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from PyQt6 import sip
from PyQt6.QtCore import PYQT_VERSION_STR, QT_VERSION_STR, Qt, QUrl
from PyQt6.QtGui import QDesktopServices, QKeySequence, QShortcut, QTextCursor
from PyQt6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from . import __version__, platform_support, resources
from .about_dialog import PROJECT_URL
from .basic_ui import muted

HELP_FILE = resources.DATA_DIR / "help" / "troubleshooting.md"
SETTINGS_FILE = resources.DATA_DIR / "help" / "settings.md"

# topics the app links to; a test checks that the file has them
NOT_FOUND = "not-found"
FLASH_STUCK = "flash-stuck"
MAP_GONE = "map-gone"
MACRO_WRONG = "macro-wrong"
# in SETTINGS_FILE
ACCELERATION, SNIPER, DRAG_SCROLL, DRAG_ACTION = "acceleration", "sniper", "drag-scroll", "drag-action"
TASK_SWITCHER, WHEEL_TURNING, WHEEL_RESOLUTION = "task-switcher", "wheel-turning", "wheel-resolution"
GESTURES, LAYERS, LED_RING, TAP_HOLD = "gestures", "layers", "led-ring", "tap-hold"
MIDI_CONTROLS = "midi-controls"
LINKED_TOPICS = (NOT_FOUND, FLASH_STUCK, MAP_GONE, MACRO_WRONG)

_ID = re.compile(r"<!--\s*id:\s*([\w-]+)\s*-->")


@dataclass
class Topic:
    id: str
    title: str
    text: str  # Markdown, without the title
    group: str = ""  # its heading in the list

    def matches(self, words: List[str]) -> bool:
        hay = f"{self.title}\n{self.text}".casefold()
        return all(w in hay for w in words)


def parse_topics(text: str) -> List[Topic]:
    """The introduction (id "") and every topic, in the file's order."""
    topics = [Topic("", "Overview", "")]
    next_id = ""
    for line in text.splitlines():
        found = _ID.fullmatch(line.strip())
        if found:
            next_id = found.group(1)
        elif line.startswith("## "):
            topics.append(Topic(next_id, line[3:].strip(), ""))
            next_id = ""
        elif not line.startswith("# "):
            topics[-1].text += line + "\n"
    return topics


def load_topics(path: Optional[Path] = None) -> List[Topic]:
    try:
        return parse_topics((path or HELP_FILE).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        return [Topic("", "Overview", f"The help text is missing from this copy of Kloopy. "
                                      f"See [Kloopy's page]({PROJECT_URL}) instead.\n")]


class HelpWindow(QDialog):
    def __init__(self, report: Optional[Callable[[], str]] = None, parent: Optional[QWidget] = None,
                 path: Optional[Path] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Help")
        self.setModal(False)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self._report = report
        self.topics = load_topics(path)
        for topic in self.topics[1:]:
            topic.group = "When something doesn't work"
        for topic in load_topics(SETTINGS_FILE):
            if topic.id:  # not the introduction
                topic.group = "What the settings are for"
                self.topics.append(topic)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Search the help")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        self.list = QListWidget()
        self.list.setAccessibleName("Topics")
        self.list.setWordWrap(True)
        self.list.setSpacing(3)
        group = ""
        for topic in self.topics:
            if topic.group != group:
                group = topic.group
                head = QListWidgetItem(group)
                head.setFlags(Qt.ItemFlag.NoItemFlags)
                bold = head.font()
                bold.setBold(True)
                head.setFont(bold)
                self.list.addItem(head)
            item = QListWidgetItem(topic.title)
            item.setData(Qt.ItemDataRole.UserRole, topic)
            self.list.addItem(item)
        self.lbl_none = muted("Nothing found. Try another word.")
        self.lbl_none.hide()
        self.view = QTextBrowser()
        self.view.setOpenLinks(False)
        self.view.anchorClicked.connect(self._open_link)
        self.view.document().setDocumentMargin(14)
        self.list.currentItemChanged.connect(lambda now, _old: self._show(now))

        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        for w in (self.search, self.lbl_none, self.list):
            lv.addWidget(w)
        split = QSplitter()
        split.addWidget(left)
        split.addWidget(self.view)
        split.setStretchFactor(1, 1)
        split.setChildrenCollapsible(False)
        split.setSizes([250, 550])
        v = QVBoxLayout(self)
        v.addWidget(split, stretch=1)
        row = QHBoxLayout()
        self.btn_report = QPushButton("Copy Details for a Report…")
        self.btn_report.setToolTip("Versions, system and trackball, for asking for help. You see the text first.")
        self.btn_report.setVisible(report is not None)
        self.btn_report.clicked.connect(self._show_report)
        btn_close = QPushButton("Close")
        btn_close.clicked.connect(self.close)
        for b in (self.btn_report, btn_close):
            b.setAutoDefault(False)  # Enter in the search field must not press them
        row.addWidget(self.btn_report)
        row.addStretch(1)
        row.addWidget(btn_close)
        v.addLayout(row)
        QShortcut(QKeySequence(QKeySequence.StandardKey.Find), self, activated=self._to_search)
        self.resize(820, 560)
        self.show_topic("")

    def show_topic(self, topic_id: str) -> bool:
        """False when there is no such topic; the window stays where it is then."""
        for i, topic in self._rows():
            if topic is not None and topic.id == topic_id:
                self.search.clear()  # it could hide the topic
                self.list.setCurrentRow(i)
                return True
        return False

    def _rows(self) -> List[Tuple[int, Optional[Topic]]]:
        """Every row of the list with its topic; None: a heading."""
        return [(i, self.list.item(i).data(Qt.ItemDataRole.UserRole)) for i in range(self.list.count())]

    def _to_search(self) -> None:
        self.search.setFocus()
        self.search.selectAll()

    def _words(self) -> List[str]:
        return self.search.text().casefold().split()

    def _filter(self) -> None:
        words = self._words()
        first = None
        groups = {t.group for t in self.topics if t.matches(words)}
        for i, topic in self._rows():
            if topic is None:
                self.list.item(i).setHidden(self.list.item(i).text() not in groups)
                continue
            hit = topic.matches(words)
            self.list.item(i).setHidden(not hit)
            if hit and first is None:
                first = i
        self.lbl_none.setVisible(first is None)
        now = self.list.currentItem()
        if first is not None and (now is None or now.isHidden()):
            self.list.setCurrentRow(first)
        else:
            self._mark()

    def _show(self, item: Optional[QListWidgetItem]) -> None:
        if item is None:
            return
        topic = item.data(Qt.ItemDataRole.UserRole)
        text = f"## {topic.title if topic.id else 'Help'}\n\n{topic.text}"
        if not topic.id:  # the overview leads to every topic
            for group in dict.fromkeys(t.group for t in self.topics if t.id):
                text += f"\n### {group}\n\n" + "".join(
                    f"- [{t.title}](#{t.id})\n" for t in self.topics if t.id and t.group == group)
        self.view.setMarkdown(text)
        self._mark()

    def _mark(self) -> None:
        """Jump to the first search word in the text, and select it."""
        self.view.moveCursor(QTextCursor.MoveOperation.Start)
        for word in self._words():
            if self.view.find(word):
                break

    def _open_link(self, url: QUrl) -> None:
        if url.scheme() in ("http", "https"):
            QDesktopServices.openUrl(url)
        elif not url.scheme() and not url.path():
            self.show_topic(url.fragment())

    def _show_report(self) -> None:
        ReportDialog(self._report(), self).exec()


class ReportDialog(QDialog):
    """Shows the details before anything is copied."""

    def __init__(self, text: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Details for a Report")
        v = QVBoxLayout(self)
        v.addWidget(muted("Add this when you ask for help. It has no names, folders or serial numbers. "
                          "Kloopy sends nothing itself."))
        self.edit = QPlainTextEdit(text)
        self.edit.setReadOnly(True)
        v.addWidget(self.edit, stretch=1)
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        self.btn_copy = box.addButton("Copy", QDialogButtonBox.ButtonRole.ActionRole)
        self.btn_copy.clicked.connect(self._copy)
        box.rejected.connect(self.reject)
        v.addWidget(box)
        self.resize(520, 320)

    def _copy(self) -> None:
        QApplication.clipboard().setText(self.edit.toPlainText())
        self.btn_copy.setText("Copied")


def _system() -> str:
    if platform_support.IS_MACOS:
        return f"macOS {platform.mac_ver()[0]} ({platform.machine()})"
    if platform_support.IS_WINDOWS:
        return f"Windows {platform.release()}, version {platform.version()} ({platform.machine()})"
    try:
        name = platform.freedesktop_os_release().get("PRETTY_NAME", "Linux")
    except OSError:
        name = "Linux"
    return f"{name} ({platform.machine()}), desktop: {platform_support.desktop()}"


def about_lines() -> List[str]:
    return [f"Kloopy {__version__} ({'installed app' if resources.FROZEN else 'from source'})",
            f"System: {_system()}",
            f"Python {platform.python_version()}, Qt {QT_VERSION_STR}, PyQt {PYQT_VERSION_STR}, "
            f"window system: {QApplication.platformName()}"]


def report_text(model=None, telemetry=None, layers: int = 0, state: str = "") -> str:
    """Only what is listed here. No paths, no serial number, no names somebody gave: also not that of
    an own firmware build, nor the text of an error, which can hold a path."""
    lines = [*about_lines(),
             f"Trackball: {model.name if model is not None else 'none'}" + (f" ({state})" if state else "")]
    if model is None:
        return "\n".join(lines) + "\n"
    if layers:
        lines.append(f"Layers: {layers}")
    if telemetry is None:
        lines.append("Firmware: not Kloopy's, or it could not be read")
        return "\n".join(lines) + "\n"
    from .firmware_builder import describe_build_flags
    from .firmware_variants import variant_for_recipe_id

    rid = telemetry.recipe_id
    variant = variant_for_recipe_id(model.model_id, rid) if rid else None
    kind = variant.name if variant is not None else "own build" if rid else "unknown build"
    lines.append(f"Firmware: {kind}" + (f", recipe {rid:08x}" if rid else "")
                 + (f", built on {telemetry.build_date}" if telemetry.build_date else ""))
    flags = (f", {describe_build_flags(telemetry.build_flags, telemetry.build_layer_count or 0)}"
             if telemetry.build_flags is not None else "")
    lines.append(f"Protocol: v{telemetry.protocol_version}{flags}")
    return "\n".join(lines) + "\n"


_window: Optional[HelpWindow] = None


def open_help(topic_id: str = "", parent: Optional[QWidget] = None) -> HelpWindow:
    """Open the one help window at a topic, or bring it there."""
    global _window
    # a window that blocks the others only leaves its own children usable
    owner = QApplication.activeModalWidget() or (parent.window() if parent is not None else None)
    if _window is None or sip.isdeleted(_window):
        main = owner
        while main is not None and not hasattr(main, "report_details"):
            main = main.parentWidget()
        _window = HelpWindow(main.report_details if main is not None else None, owner)
        _follow(owner)
    elif owner is not None and owner is not _window and _window.parentWidget() is not owner:
        _move_to(owner)
    if topic_id or not _window.isVisible():
        _window.show_topic(topic_id)
    if _window.isMinimized():
        _window.showNormal()
    _window.show()
    _window.raise_()
    _window.activateWindow()
    return _window


def _move_to(owner: Optional[QWidget]) -> None:
    where = _window.geometry()
    _window.setParent(owner, _window.windowFlags())  # hides it
    _window.setGeometry(where)
    _follow(owner)


def _follow(owner: Optional[QWidget]) -> None:
    """When the dialog it belongs to closes, the help stays open with the window behind it."""
    if not isinstance(owner, QDialog):
        return

    def closed(_result: int = 0) -> None:
        if _window is None or sip.isdeleted(_window) or _window.parentWidget() is not owner:
            return
        visible = _window.isVisible()
        _move_to(owner.parentWidget())
        if visible:
            _window.show()

    owner.finished.connect(closed)
