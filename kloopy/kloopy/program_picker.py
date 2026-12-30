"""A field for a program's name with the installed programs under it: pick one, or type any name."""

from __future__ import annotations

from typing import Optional, Tuple

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QDialog, QDialogButtonBox, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout, QWidget)

from . import installed_programs, macro_presets
from .basic_ui import WrappedLabel
from .installed_programs import Program
from .plain_text import plain


class ProgramPicker(QWidget):
    changed = pyqtSignal()

    def __init__(self, text: str = "", parent=None, launcher: bool = True) -> None:
        """launcher: the text is typed into the launcher (a macro); else only the program itself counts."""
        super().__init__(parent)
        self._launcher = launcher
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.edit = QLineEdit(text)
        self.edit.setPlaceholderText("for example vlc")
        self.edit.setAccessibleName("Program")
        v.addWidget(self.edit)
        self.list = QListWidget()
        self.list.setAccessibleName("Installed programs")
        self.list.setMinimumHeight(110)
        v.addWidget(self.list, stretch=1)
        self.lbl = WrappedLabel()
        self.lbl.setStyleSheet("color: gray;")
        self.lbl.setAlignment(Qt.AlignmentFlag.AlignTop)
        v.addWidget(self.lbl)
        self._programs: Tuple[Program, ...] = ()
        self._picked: Optional[Program] = None
        self._picking = False
        self.edit.textChanged.connect(self._typed)
        self.list.currentItemChanged.connect(lambda item, _old: self._pick(item))
        self.list.itemClicked.connect(self._pick)
        self._reader = installed_programs.Reader()
        self._timer = QTimer(self)
        self._timer.setInterval(50)
        self._timer.timeout.connect(self._look)
        self._timer.start()
        self.lbl.setText("Looking for installed programs…")
        self._look()

    @property
    def text(self) -> str:
        """What the launcher gets."""
        return self.edit.text().strip()

    @property
    def name(self) -> str:
        """For people: the program's own name if it was picked."""
        return self._picked.name if self._picked is not None and self._picked.typed == self.text else self.text

    @property
    def program(self) -> Optional[Program]:
        """The installed program meant: the one picked, or one whose name was typed in full."""
        if self._picked is not None and self._picked.typed == self.text:
            return self._picked
        text = self.text.casefold()
        return next((p for p in self._programs if text and text in (p.name.casefold(), p.typed.casefold())), None)

    def _look(self) -> None:
        found = self._reader.programs
        if found is None:
            return
        self._timer.stop()
        self._programs = found
        self._show("")  # everything, also with a name in the field already

    def _show(self, text: str) -> None:
        self.list.blockSignals(True)
        self.list.clear()
        hits = installed_programs.matching(self._programs, text)
        names = [p.name for p in hits]
        for p in hits:
            item = QListWidgetItem(p.name if names.count(p.name) == 1 else f"{p.name} ({p.typed})")
            item.setData(Qt.ItemDataRole.UserRole, p)
            item.setToolTip(plain(f"Types: {p.typed}") if self._launcher else "")
            self.list.addItem(item)
        self.list.setCurrentRow(-1)
        self.list.blockSignals(False)
        self.list.setVisible(bool(self._programs))
        self.lbl.setText("Kloopy found no list of programs here. Type the name yourself." if not self._programs else
                         "Not in the list. You can use it anyway." if not hits else "")
        self.lbl.setVisible(bool(self.lbl.text()))

    def _typed(self) -> None:
        if not self._picking and self._reader.programs is not None:
            self._show(self.edit.text())
        self.changed.emit()

    def _pick(self, item: Optional[QListWidgetItem]) -> None:
        if item is None:
            return
        self._picked = item.data(Qt.ItemDataRole.UserRole)
        self._picking = True  # the list stays as it is, so the arrow keys can go on
        self.edit.setText(self._picked.typed)
        self._picking = False


class ProgramDialog(QDialog):
    """Asks for one program."""

    def __init__(self, title: str, text: str = "", parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        v = QVBoxLayout(self)
        self.picker = ProgramPicker(text)
        v.addWidget(self.picker, stretch=1)
        label = macro_presets.LAUNCHERS[macro_presets.system_for_this_computer()][0]
        lbl = WrappedLabel(f"Any name works that opens the program after pressing {label}.")
        lbl.setStyleSheet("color: gray;")
        v.addWidget(lbl)
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        v.addWidget(box)
        self.btn_ok = box.button(QDialogButtonBox.StandardButton.Ok)
        self.picker.changed.connect(self._check)
        self._check()
        self.resize(420, 420)
        self.picker.edit.setFocus()
        self.picker.edit.selectAll()

    def _check(self) -> None:
        self.btn_ok.setEnabled(bool(self.picker.text))


def ask_program(parent, title: str, text: str = "") -> Optional[Tuple[str, str]]:
    """(what the launcher gets, the program's name), or None."""
    dlg = ProgramDialog(title, text, parent)
    try:
        return (dlg.picker.text, dlg.picker.name) if dlg.exec() and dlg.picker.text else None
    finally:
        dlg.deleteLater()
