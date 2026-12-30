"""Choose the keys of a macro by clicking: the Buttons page's picker, with only what a macro can hold."""

from __future__ import annotations

from typing import Callable, List, Optional

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from .devices import MODEL_APLUS
from .keyboard_layouts import LAYOUTS, US
from .keycodes import builtin_description, format_human_shortcut
from .macros import macro_key_problem
from .picker import KeyPickerWidget

RECENT: List[int] = []  # keys chosen here while Kloopy runs; the Buttons page has its own list


def key_label(code: int) -> str:
    return format_human_shortcut(code) or builtin_description(code)


class KeyDialog(QDialog):
    """Without `current`: adds keys until it is closed. With it: one choice replaces that key."""

    keyChosen = pyqtSignal(int)

    def __init__(self, parent: Optional[QWidget] = None, current: Optional[int] = None, single: bool = False,
                 layout: str = US) -> None:
        """single: no shortcuts, for steps that only press or only release a key. layout: the macro's; its signs have
        to be in use while this window is open (keyboard_layouts.signs_of)."""
        super().__init__(parent)
        self._adding = current is None
        self._added: List[int] = []
        self.chosen: Optional[int] = None
        self.setWindowTitle("Add Keys" if self._adding else "Change Key")
        v = QVBoxLayout(self)
        problem: Callable[[int], Optional[str]] = lambda code: macro_key_problem(code, single)
        what = "a key" if single else "a key or shortcut"
        self.picker = KeyPickerWidget(only=problem, only_hint=(
            f"Click {what} to add it to the macro." if self._adding else f"Click {what} to put it in this step."))
        # the model only decides about the trackball's own actions, which no macro can hold
        self.picker.set_layout_key(layout)
        self.picker.keyboard.lbl_layout.setText(f"Keyboard layout of this macro: {LAYOUTS[layout].name}")
        self.picker.set_context(MODEL_APLUS, has_custom_fw=False, layer_names=())
        self.picker.set_recent(RECENT)
        self.picker.set_current_code(current)
        self.picker.select("keyboard")
        self.picker.keycodeChosen.connect(self._on_chosen)
        v.addWidget(self.picker, stretch=1)
        self.lbl_added = QLabel()
        self.lbl_added.setWordWrap(True)
        row = QHBoxLayout()
        row.addWidget(self.lbl_added, stretch=1)
        self.btn_close = QPushButton("Done" if self._adding else "Cancel")
        self.btn_close.setAutoDefault(False)  # Enter in the search field chooses a key
        self.btn_close.clicked.connect(self.reject)
        row.addWidget(self.btn_close)
        v.addLayout(row)
        self.resize(860, 520)
        self.picker.search.setFocus()

    def _on_chosen(self, code: int) -> None:
        RECENT[:] = [code] + [c for c in RECENT if c != code][:11]
        self.chosen = code
        self.keyChosen.emit(code)
        if not self._adding:
            self.accept()
            return
        self._added.append(code)
        names = [key_label(c) for c in self._added]
        more = f"… {len(names) - 8} more, " if len(names) > 8 else ""
        self.lbl_added.setText(f"Added: {more}{', '.join(names[-8:])}")
        self.picker.search.clear()
        self.picker.set_recent(RECENT)
