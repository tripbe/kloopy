"""Below the actions: the user's own text that the gesture guide shows when a button is pressed (button_messages.py)."""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Sequence, Tuple

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QCheckBox, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from . import button_messages as bm, guide_start
from .basic_ui import basic_name, muted
from .custom_channel import BUTTON_DOUBLE_TAP, BUTTON_HOLD, BUTTON_PRESS, BUTTON_TAP, BUTTON_TAP_HOLD
from .keycodes import QK_LAYER_TAP_MIN, QK_MOD_TAP_MIN
from .layer_transfer import TAPHOLD_MIN

WHEN = {BUTTON_PRESS: "Show a message", BUTTON_TAP: "Message for a tap", BUTTON_HOLD: "Message for holding",
        BUTTON_DOUBLE_TAP: "Message for a double tap", BUTTON_TAP_HOLD: "Message for tap, then hold"}
Choice = Tuple[int, str]  # BUTTON_*, what the action is called


class _Line(QWidget):
    def __init__(self, box: "MessageBox", what: int) -> None:
        super().__init__()
        self.what, self._box, self.suggestion, self.stored = what, box, "", ""
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.chk = QCheckBox(WHEN[what] + ":")
        self.chk.setToolTip("The gesture guide shows this text at the pointer when you press the button.\n"
                            "Kept in Kloopy on this computer, not on the trackball.")
        self.chk.clicked.connect(self._ticked)
        row.addWidget(self.chk)
        self.edit = QLineEdit()
        self.edit.setMaxLength(bm.MAX_CHARS)
        self.edit.setAccessibleName(WHEN[what])
        self.edit.editingFinished.connect(self.commit)
        row.addWidget(self.edit, stretch=1)

    def show_text(self, text: str, suggestion: str) -> None:
        self.stored, self.suggestion = text, suggestion
        self.chk.setChecked(bool(text))
        self.edit.setText(text)
        self.edit.setModified(False)
        self.edit.setEnabled(bool(text))

    def _ticked(self, on: bool) -> None:
        self.show_text(self.suggestion if on else "", self.suggestion)
        self._box.textChanged.emit(self._box.place, self.what, self.stored)
        if on:
            self.edit.setFocus()
            self.edit.selectAll()

    def commit(self) -> None:
        if self.edit.isModified():
            self.show_text(bm.clean(self.edit.text()), self.suggestion)
            self._box.textChanged.emit(self._box.place, self.what, self.stored)


class MessageBox(QWidget):
    textChanged = pyqtSignal(object, int, str)  # (layer, button), BUTTON_*, the text ("" = none)
    guideWanted = pyqtSignal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.place: Optional[bm.Key] = None  # (layer, button)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(2)
        self.lines: Dict[int, _Line] = {what: _Line(self, what) for what in WHEN}
        for line in self.lines.values():
            v.addWidget(line)
        self.lbl_guide = muted("The gesture guide shows it, and that is off now. <a href='on'>Switch it on</a>")
        self.lbl_guide.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_guide.linkActivated.connect(lambda _l: self.guideWanted.emit())
        v.addWidget(self.lbl_guide)
        self.hide()

    def show_button(self, place: Optional[bm.Key], texts: Dict[int, str], choices: Sequence[Choice], guide_on: bool) -> None:
        """place None: nothing that could have a message is selected."""
        for line in self.lines.values():
            if place != self.place and self.place is not None:
                line.commit()  # another button was clicked before Enter
        typing = place == self.place and any(line.edit.isModified() for line in self.lines.values())
        self.place = place
        self.setVisible(place is not None and bool(choices))
        if not typing:
            names = dict(choices)
            for what, line in self.lines.items():
                line.setVisible(what in names)
                line.show_text(texts.get(what, ""), bm.clean(names.get(what, "")))
        self.lbl_guide.setVisible(not guide_on and any(line.stored for line in self.lines.values()))


def _short(name: str) -> str:
    """“Copy (Ctrl+C)” → “Copy”."""
    return re.sub(r"(?<=\S) \([^()]*\)$", "", name)


def choices_for(code: int, name: str, slots: Sequence, names: Optional[Dict[int, str]] = None) -> List[Choice]:
    """The actions of a button with this key that can have a text. name: what the action is called."""
    if code in (0, 1):
        return []  # nothing, or the key of the layer below: that one's text counts
    if 0 <= code - TAPHOLD_MIN < len(slots):
        s = slots[code - TAPHOLD_MIN]
        every = ((BUTTON_TAP, s.tap), (BUTTON_HOLD, s.hold), (BUTTON_DOUBLE_TAP, s.double_tap), (BUTTON_TAP_HOLD, s.tap_hold))
        return [(what, _short(basic_name(kc, names))) for what, kc in every if kc]
    if QK_MOD_TAP_MIN <= code <= QK_LAYER_TAP_MIN | 0x0FFF:
        return [(BUTTON_TAP, _short(basic_name(code & 0xFF, names))), (BUTTON_HOLD, _short(name))]
    return [(BUTTON_PRESS, _short(name))]


class MessageMixin:
    """For MainWindow."""

    def _build_message_box(self) -> None:
        box = self.picker.message_box
        box.textChanged.connect(self._store_message)
        box.guideWanted.connect(self._switch_guide_on)

    def _store_message(self, place: bm.Key, what: int, text: str) -> None:
        layer, button = place
        try:
            bm.set_text(text, layer, button, what, self.model.model_id, self._names_of, self.store.base_dir)
        except OSError as exc:
            self._warn("Message Not Saved", str(exc))
        self._show_message_box()

    def _switch_guide_on(self) -> None:
        self._set_guide(True)
        self._show_message_box()

    def _show_message_box(self) -> None:
        layer, col = self.current_layer, self.selected_col
        there = (self._preview is None and self._fw_has("has_button_events") and not self.gesture_chosen
                 and self.wheel_target() == "press" and not self.model.is_gesture_cell(col))
        if not there:
            self.picker.message_box.show_button(None, {}, [], True)
            return
        code, names = self.keymap[layer][col], self.layer_action_names.get(layer)
        name = self._macro_name(code) or basic_name(code, names)
        texts = bm.load(self.model.model_id, self._names_of, self.store.base_dir).get(layer, {})
        self.picker.message_box.show_button(
            (layer, col), {what: t for (button, what), t in texts.items() if button == col},
            choices_for(code, name, self._taphold_slots(), names), guide_start.guide_chosen())
