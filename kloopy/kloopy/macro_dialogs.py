"""The small windows for one macro, opened at the button or gesture that gets it (macro_start.py).

They hand back a MacroSlot as the trackball holds it; nothing here writes to a trackball.
"""

from __future__ import annotations

from typing import Callable, Optional

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from . import keyboard_layouts as layouts
from . import macro_presets, macro_try, platform_support
from .basic_ui import MAIN_STYLE, WrappedLabel, heading
from .macro_editor import MacroEditor
from .macros import MacroError, MacroSlot, MacroStep
from .plain_text import QMessageBox
from .program_picker import ProgramPicker

NAME_MAX = 40
NO_PASSWORDS = "Macros can be read from the trackball and from backups, so don't put passwords in them."
NO_MAC_LAYOUTS = "Kloopy has no Mac keyboard layouts yet, so some characters may come out wrong."


def text_name(text: str) -> str:
    """A macro's name made from what it types."""
    line = " ".join(text.split())
    return line if len(line) <= 24 else line[:23].rstrip() + "…"


def _gray(text: str) -> WrappedLabel:
    lbl = WrappedLabel(text)
    lbl.setStyleSheet("color: gray;")
    return lbl


class _MacroDialog(QDialog):
    """The bottom of every window here: a problem, Cancel, Save, Save and Try It."""

    def __init__(self, title: str, problem: Callable[[MacroSlot], str], can_try: bool, parent=None) -> None:
        """problem(slot): why the trackball can't take it, "" = it can."""
        super().__init__(parent)
        self.setWindowTitle(title)
        self._problem = problem
        self.slot: Optional[MacroSlot] = None  # after Save
        self.try_it = False
        self.v = QVBoxLayout(self)
        self.lbl_problem = WrappedLabel()
        self.lbl_problem.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_problem.setStyleSheet("font-weight: bold;")
        self.lbl_problem.hide()
        self.buttons = QWidget()
        row = QHBoxLayout(self.buttons)
        row.setContentsMargins(0, 0, 0, 0)
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_try = QPushButton("Save and Try It")
        self.btn_try.clicked.connect(lambda: self._save(True))
        self.btn_try.setVisible(can_try)
        self.btn_save = QPushButton("Save")
        self.btn_save.setStyleSheet(MAIN_STYLE)
        self.btn_save.clicked.connect(lambda: self._save(False))
        row.addStretch(1)
        for b in (self.btn_cancel, self.btn_try, self.btn_save):
            b.setAutoDefault(False)
            row.addWidget(b)
        self.btn_save.setDefault(True)

    def _finish_layout(self) -> None:
        self.v.addWidget(self.lbl_problem)
        self.v.addWidget(self.buttons)

    def _say(self, problem: str) -> None:
        self.lbl_problem.setText(problem)
        self.lbl_problem.setVisible(bool(problem))

    def make(self) -> Optional[MacroSlot]:
        """What is entered, as the trackball holds it; None = nothing yet. Raises MacroError."""
        raise NotImplementedError

    def check(self) -> Optional[MacroSlot]:
        """The macro if it can be saved; shows what is wrong otherwise."""
        try:
            slot = self.make()
            problem = self._problem(slot) if slot is not None else ""
        except MacroError as exc:
            slot, problem = None, str(exc)
        self._say(problem)
        ok = slot is not None and not problem
        self.btn_save.setEnabled(ok)
        self.btn_try.setEnabled(ok)
        return slot if ok else None

    def _save(self, try_it: bool) -> None:
        self.slot = self.check()
        if self.slot is not None:
            self.try_it = try_it
            self.accept()


class _TypedDialog(_MacroDialog):
    """With a keyboard layout and a name."""

    def _add_rows(self, layout: str) -> None:
        row = QHBoxLayout()
        row.addWidget(QLabel("Keyboard layout of the computer:"))
        self.cmb_layout = QComboBox()
        for lay in layouts.LAYOUTS.values():
            self.cmb_layout.addItem(lay.name, lay.key)
        self.cmb_layout.setCurrentIndex(max(0, self.cmb_layout.findData(layout)))
        self.cmb_layout.currentIndexChanged.connect(lambda _i: self.check())
        row.addWidget(self.cmb_layout, stretch=1)
        self.v.addLayout(row)
        if platform_support.IS_MACOS:
            self.v.addWidget(_gray(NO_MAC_LAYOUTS))
        row = QHBoxLayout()
        row.addWidget(QLabel("Name:"))
        self.edt_name = QLineEdit()
        self.edt_name.setMaxLength(NAME_MAX)
        row.addWidget(self.edt_name, stretch=1)
        self.v.addLayout(row)
        self.v.addWidget(_gray(NO_PASSWORDS))

    @property
    def layout_key(self) -> str:
        return self.cmb_layout.currentData()

    def _slot(self, name: str, steps) -> MacroSlot:
        self.edt_name.setPlaceholderText(name)
        return layouts.stored_slot(MacroSlot(self.edt_name.text().strip() or name, steps, self.layout_key))


class TextMacroDialog(_TypedDialog):
    def __init__(self, where: str, layout: str, problem: Callable[[MacroSlot], str], can_try: bool = False,
                 parent=None) -> None:
        super().__init__("Type a Text", problem, can_try, parent)
        self.v.addWidget(heading(f"Text that {where} types"))
        self.edt_text = QPlainTextEdit()
        self.edt_text.setTabChangesFocus(True)
        self.edt_text.setPlaceholderText("for example your address")
        self.edt_text.textChanged.connect(self.check)
        self.v.addWidget(self.edt_text, stretch=1)
        self.v.addWidget(_gray("A new line here is the Enter key there."))
        self._add_rows(layout)
        self._finish_layout()
        self.resize(460, 360)
        self.check()
        self.edt_text.setFocus()

    def make(self) -> Optional[MacroSlot]:
        text = self.edt_text.toPlainText()
        return self._slot(text_name(text) or "Text", [MacroStep("text", text)]) if text else None


class ProgramMacroDialog(_TypedDialog):
    def __init__(self, where: str, layout: str, problem: Callable[[MacroSlot], str], can_try: bool = False,
                 parent=None) -> None:
        super().__init__("Open a Program", problem, can_try, parent)
        self.v.addWidget(heading(f"Program that {where} opens"))
        self.picker = ProgramPicker()
        self.edt_program = self.picker.edit
        self.picker.changed.connect(self.check)
        self.v.addWidget(self.picker, stretch=1)
        label = macro_presets.LAUNCHERS[macro_presets.system_for_this_computer()][0]
        self.v.addWidget(_gray(f"The trackball presses {label}, types what is in the field and presses Enter. Any name "
                               "works that opens the program this way."))
        self._add_rows(layout)
        self._finish_layout()
        self.resize(460, 520)
        self.check()
        self.edt_program.setFocus()

    def make(self) -> Optional[MacroSlot]:
        name = self.picker.text
        if not name:
            return None
        # launch_steps itself only takes US characters
        steps = [MacroStep("text", name) if s.kind == "text" else s for s in macro_presets.launch_steps("x")]
        return self._slot(f"Open {text_name(self.picker.name)}", steps)


class StepsMacroDialog(_MacroDialog):
    """The Macros page's editor for one macro."""

    def __init__(self, title: str, slot: MacroSlot, room: int, layout: str, problem: Callable[[MacroSlot], str],
                 can_try: bool = False, note: str = "", parent=None) -> None:
        """room: bytes there are for this macro."""
        super().__init__(title, problem, can_try, parent)
        self.editor = MacroEditor(single=True)
        self.editor.default_layout = layout
        self.editor.set_slots(self, [slot], room)
        for w in vars(self.editor).values():
            if isinstance(w, QPushButton):
                w.setAutoDefault(False)  # Enter in the name field is Save
        self.editor.edited.connect(self.check)
        if note:
            self.v.addWidget(_gray(note))
        self.v.addWidget(self.editor, stretch=1)
        self._finish_layout()
        self.resize(560, 680)
        self.check()

    @property
    def layout_key(self) -> str:
        return self.editor.default_layout

    def make(self) -> Optional[MacroSlot]:
        slot = self.editor.slots()[0]
        return slot if slot.steps and self.editor.is_dirty() else None

    def _save(self, try_it: bool) -> None:
        self.editor.recorder.stop()
        super()._save(try_it)

    def reject(self) -> None:
        self.editor.recorder.stop()
        if self.editor.is_dirty() and QMessageBox.question(
                self, "Drop the Changes?", "The changes to this macro are not saved. Drop them?",
                QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel) != QMessageBox.StandardButton.Discard:
            return
        super().reject()


class TryMacroDialog(QDialog):
    """"Now press button 3": for text it compares what arrives, for everything else it asks."""

    QUIET_MS = 1200  # nothing arrived for so long: what is there is all

    def __init__(self, slot: MacroSlot, how: str, change: Callable[[MacroSlot], bool], parent=None) -> None:
        """how: "Now press button 3". change(slot): writes another version of the macro; False = failed."""
        super().__init__(parent)
        self.setWindowTitle("Try the Macro")
        self.slot, self._change, self._how = slot, change, how
        self._other = ""  # the layout to offer
        v = QVBoxLayout(self)
        self.lbl_how = heading(f"{how}.")
        self.lbl_how.setTextFormat(Qt.TextFormat.PlainText)
        v.addWidget(self.lbl_how)
        self.typed = macro_try.expected_text(slot) is not None
        self.lbl_note = _gray("The text should appear here. Keep the cursor in this field." if self.typed else
                              "Kloopy can't see what happens, so check it yourself."
                              + (" If something is missing because the computer was too slow, click “Wait Longer” and try "
                                 "again." if macro_try.longest_wait(slot) else ""))
        v.addWidget(self.lbl_note)
        self.field = QPlainTextEdit()
        self.field.setAccessibleName("What the macro types")
        self.field.textChanged.connect(self._on_text)
        self.field.setVisible(self.typed)
        v.addWidget(self.field, stretch=1)
        self.lbl_result = WrappedLabel()
        self.lbl_result.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_result.setStyleSheet("font-weight: bold;")
        v.addWidget(self.lbl_result)
        row = QHBoxLayout()
        self.btn_layout = QPushButton()
        self.btn_layout.clicked.connect(lambda: self._apply(lambda: macro_try.for_layout(self.slot, self._other)))
        self.btn_layout.hide()
        self.btn_slower = QPushButton("Wait Longer")
        self.btn_slower.setToolTip("For a program that opens too slowly: doubles the waits in the macro")
        self.btn_slower.clicked.connect(lambda: self._apply(lambda: macro_try.slower(self.slot)))
        self.btn_slower.setVisible(not self.typed and macro_try.longest_wait(slot) > 0)
        self.btn_again = QPushButton("Clear")
        self.btn_again.clicked.connect(self.again)
        self.btn_again.setVisible(self.typed)
        self.btn_close = QPushButton("Close")
        self.btn_close.clicked.connect(self.reject)
        for b in (self.btn_layout, self.btn_slower, self.btn_again):
            row.addWidget(b)
        row.addStretch(1)
        row.addWidget(self.btn_close)
        for b in (self.btn_layout, self.btn_slower, self.btn_again, self.btn_close):
            b.setAutoDefault(False)  # the macro may press Enter
            b.setFocusPolicy(Qt.FocusPolicy.TabFocus)  # a click leaves the cursor in the field
        v.addLayout(row)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._quiet)  # no lambda: it could be gone before the timer, and Qt crashes
        self.resize(460, 300 if self.typed else 170)
        self.field.setFocus()

    def again(self) -> None:
        self.field.clear()
        self.lbl_result.setText("")
        self.btn_layout.hide()
        self.field.setFocus()

    def _on_text(self) -> None:
        self._judge(False)
        self._timer.start(self.QUIET_MS + macro_try.longest_wait(self.slot))

    def _quiet(self) -> None:
        self._judge(True)

    def done(self, result: int) -> None:
        self._timer.stop()
        super().done(result)

    def _judge(self, finished: bool) -> None:
        found = macro_try.compare(self.slot, self.field.toPlainText(), finished)
        self._other = found.layout
        self.lbl_result.setText(found.text)
        self.btn_layout.setVisible(bool(found.layout))
        if found.layout:
            self.btn_layout.setText(f"Change to {layouts.LAYOUTS[found.layout].name}")

    def _apply(self, new: Callable[[], MacroSlot]) -> None:
        try:
            slot = new()
        except MacroError as exc:
            self.lbl_result.setText(str(exc))
            return
        if not self._change(slot):
            return
        self.slot = slot
        self.again()
        self.lbl_result.setText(f"Changed. {self._how} again.")
