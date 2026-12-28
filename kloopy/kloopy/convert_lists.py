"""Please check, Converted, Unchanged: a converted setup's lists on the preview's "What changes" page."""

from __future__ import annotations

import html
from dataclasses import dataclass
from typing import List, Sequence, Tuple

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from .basic_ui import WrappedLabel, muted
from .program_picker import ask_program

CONVERTED, UNCHANGED, CHECK = "converted", "unchanged", "check"
SAME_EVERYWHERE = "Mouse buttons, scrolling, layers and Kloopy's own actions work the same on every system."


@dataclass(frozen=True)
class Item:
    """One line, in words. Which place it is, the caller knows by its number."""

    state: str
    where: str
    old: str
    new: str = ""
    reason: str = ""
    choices: Tuple[Tuple[int, str], ...] = ()  # (key code, words)
    program: str = ""  # a macro opens it: its name can be changed
    listed: bool = False  # the programs of the new system are those of this computer


def _button(text: str) -> QPushButton:
    # shown as it is: "&" is no shortcut here
    return QPushButton(text.replace("&", "&&"))


class _CheckRow(QWidget):
    def __init__(self, lists: "ConvertedLists", number: int, item: Item, ticked: bool) -> None:
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 4)
        v.setSpacing(2)
        top = QHBoxLayout()
        self.tick = QCheckBox()
        self.tick.setToolTip("Tick it off when it is right. This is only for you and changes nothing")
        self.tick.setAccessibleName(f"{item.where} is checked")
        self.tick.setChecked(ticked)
        self.tick.toggled.connect(lambda on: lists.ticked.emit(number, on))
        top.addWidget(self.tick, alignment=Qt.AlignmentFlag.AlignTop)
        self.label = _link_label(lists)
        self.label.setText(f"{_link(number, item.where, lists.link_color())}: {html.escape(item.old)}"
                           + (f" → {html.escape(item.new)}" if item.new else "")
                           + (f"<br>{html.escape(item.reason)}" if item.reason else ""))
        top.addWidget(self.label, stretch=1)
        v.addLayout(top)
        self.buttons: List[QPushButton] = []
        if item.choices:
            row = QHBoxLayout()
            row.setContentsMargins(24, 0, 0, 0)
            for code, text in item.choices:
                b = _button(f"Use {text}")
                b.clicked.connect(lambda _c=False, k=code: lists.chosen.emit(number, k))
                self.buttons.append(b)
                row.addWidget(b)
            row.addStretch(1)
            v.addLayout(row)
        self.edt_program = None
        if item.program:
            row = QHBoxLayout()
            row.setContentsMargins(24, 0, 0, 0)
            row.addWidget(QLabel("Its name there:"))
            self.edt_program = QLineEdit(item.program)
            self.edt_program.returnPressed.connect(lambda: self._set_program(lists, number))
            row.addWidget(self.edt_program, stretch=1)
            b = _button("Set")
            b.clicked.connect(lambda: self._set_program(lists, number))
            self.buttons.append(b)
            row.addWidget(b)
            if item.listed:
                b = _button("Choose…")
                b.setToolTip("The programs on this computer")
                b.clicked.connect(lambda: self._choose_program(lists, number))
                self.buttons.append(b)
                row.addWidget(b)
            v.addLayout(row)

    def _choose_program(self, lists: "ConvertedLists", number: int) -> None:
        found = ask_program(lists, "Choose the Program", self.edt_program.text())
        if found is not None:
            lists.programNamed.emit(number, found[0])

    def _set_program(self, lists: "ConvertedLists", number: int) -> None:
        name = self.edt_program.text().strip()
        if name:
            lists.programNamed.emit(number, name)


def _link(number: int, text: str, color: str) -> str:
    """In the text's colour: the usual link blue can't be read on dark. Names come from files too: never as markup."""
    return f"<a href='{number}' style='color: {color}'>{html.escape(text)}</a>"


def _link_label(lists: "ConvertedLists") -> QLabel:
    lbl = WrappedLabel()
    lbl.setTextFormat(Qt.TextFormat.RichText)
    lbl.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse | Qt.TextInteractionFlag.LinksAccessibleByKeyboard)
    lbl.linkActivated.connect(lambda number: lists.placeClicked.emit(int(number)))
    return lbl


class ConvertedLists(QWidget):
    placeClicked = pyqtSignal(int)  # number of the item
    chosen = pyqtSignal(int, int)  # number, key code
    programNamed = pyqtSignal(int, str)
    ticked = pyqtSignal(int, bool)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._expert = False
        self._items: List[Tuple[int, Item]] = []
        self._shown: object = None
        self.rows: List[_CheckRow] = []
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.lbl_count = WrappedLabel()
        v.addWidget(self.lbl_count)
        self.lbl_note = WrappedLabel()
        self.lbl_note.setTextFormat(Qt.TextFormat.PlainText)
        v.addWidget(self.lbl_note)
        self.heads = {}
        self.bodies = {}
        for state in (CHECK, CONVERTED, UNCHANGED):
            head = QPushButton()
            head.setCheckable(True)
            head.setChecked(state != UNCHANGED)
            head.setFlat(True)
            head.setStyleSheet("text-align: left; font-weight: bold; padding: 4px 0;")
            head.toggled.connect(lambda _on: self._show_heads())
            body = QWidget()
            b = QVBoxLayout(body)
            b.setContentsMargins(0, 0, 0, 6)
            self.heads[state], self.bodies[state] = head, body
            v.addWidget(head)
            v.addWidget(body)
        self.lbl_converted = _link_label(self)
        self.bodies[CONVERTED].layout().addWidget(self.lbl_converted)
        self.lbl_same = muted(SAME_EVERYWHERE)
        self.lbl_unchanged = _link_label(self)
        self.bodies[UNCHANGED].layout().addWidget(self.lbl_same)
        self.bodies[UNCHANGED].layout().addWidget(self.lbl_unchanged)

    def show_items(self, items: Sequence[Tuple[int, Item]], ticked=frozenset(), expert: bool = False,
                   mine: int = 0, note: str = "") -> None:
        """items: (number, item), without those the user has changed since (mine: how many).
        note: a line above the lists."""
        color = self.link_color()
        now = (tuple(items), frozenset(ticked), expert, color, mine, note)
        if now == self._shown:
            return  # a refresh must not take the cursor out of a field
        self._shown, self._items, self._expert = now, list(items), expert
        of = {s: [(n, i) for n, i in self._items if i.state == s] for s in self.heads}
        left = [n for n, _i in of[CHECK] if n not in ticked]
        self._counts = {CHECK: (len(left), len(of[CHECK])), CONVERTED: (len(of[CONVERTED]),) * 2,
                        UNCHANGED: (len(of[UNCHANGED]),) * 2}
        self.lbl_count.setText(f"{len(of[CONVERTED])} converted, {len(left)} to check, {len(of[UNCHANGED])} unchanged"
                               + (f", {mine} changed by you" if mine else "") + ".")
        self.lbl_note.setText(note)
        self.lbl_note.setVisible(bool(note))
        box = self.bodies[CHECK].layout()
        for row in self.rows:
            box.removeWidget(row)
            row.hide()
            row.deleteLater()
        self.rows = [_CheckRow(self, n, i, n in ticked) for n, i in of[CHECK]]
        for row in self.rows:
            box.addWidget(row)
        self.lbl_converted.setText("<br>".join(
            f"{_link(n, i.where, color)}: {html.escape(i.old)} → {html.escape(i.new)}" for n, i in of[CONVERTED]))
        self.lbl_unchanged.setText("<br>".join(f"{_link(n, i.where, color)}: {html.escape(i.old)}" for n, i in of[UNCHANGED]))
        self.lbl_unchanged.setVisible(expert)
        self._show_heads()

    def link_color(self) -> str:
        return self.palette().windowText().color().name()

    def _show_heads(self) -> None:
        if self._shown is None:
            return
        for state, title in ((CHECK, "Please check"), (CONVERTED, "Converted"), (UNCHANGED, "Unchanged")):
            left, count = self._counts[state]
            head = self.heads[state]
            number = f"{left}" if left == count else f"{left} of {count} left"
            head.setText(f"{'▾' if head.isChecked() else '▸'} {title} ({number})")
            head.setVisible(count > 0)
            self.bodies[state].setVisible(count > 0 and head.isChecked())
