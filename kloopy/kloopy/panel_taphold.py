"""The Tap / Hold page of the panel, and how a tap/hold slot is described in words."""

from __future__ import annotations

import copy

from typing import Dict, Optional

from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QPainter, QPen
from PyQt6.QtWidgets import (
    QComboBox, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QPushButton, QRadioButton, QSpinBox, QVBoxLayout, QWidget,
)

from . import macro_presets
from .basic_ui import MAIN_STYLE, muted
from .custom_channel import TAPHOLD_SLOTS, TapHoldSlot
from .dragged import ActionList
from .explain import HelpButton, label_with_help
from .help_window import TAP_HOLD
from .keycodes import describe_keycode, format_keycode, short_button_label
from .plain_text import plain, QMessageBox


# The four tap/hold actions: field, label, press pattern drawn as a small timeline
TAPHOLD_ROWS = (
    ("tap", "Tap", "_-_"),
    ("hold", "Hold", "_----"),
    ("double_tap", "Double tap", "_-_-_"),
    ("tap_hold", "Tap + hold", "_-_---"),
)


class PressPatternWidget(QWidget):
    """A press pattern as a small step curve ("_-_" = up, down, up)."""

    def __init__(self, pattern: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._pattern = pattern
        self.setFixedSize(16 * len(pattern) + 4, 20)
        self.setToolTip("Press pattern: high = button held down")

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(QPen(self.palette().text().color(), 1.6))
        high, low = 4.0, float(self.height() - 4)
        x, prev = 2.0, None
        for ch in self._pattern:
            y = high if ch == "-" else low
            if prev is not None and prev != y:
                p.drawLine(QPointF(x, prev), QPointF(x, y))
            p.drawLine(QPointF(x, y), QPointF(x + 16, y))
            x += 16
            prev = y
        p.end()


def press_patterns() -> QWidget:
    """The four ways to press, for the "?" window."""
    w = QWidget()
    g = QGridLayout(w)
    g.setContentsMargins(4, 4, 4, 4)
    g.setHorizontalSpacing(14)
    for i, (_key, label, pattern) in enumerate(TAPHOLD_ROWS):
        g.addWidget(QLabel(label), i // 2, 3 * (i % 2))
        g.addWidget(PressPatternWidget(pattern), i // 2, 3 * (i % 2) + 1)
        g.setColumnStretch(3 * (i % 2) + 2, 1)
    g.addWidget(muted("High: the button is down."), 2, 0, 1, 6)
    return w


# One-click starting points for a slot, for this computer's system (data/presets.json)
TAPHOLD_PRESETS = tuple((p.name, p.slot()) for p in macro_presets.taphold_presets())
TAPHOLD_PRESET_TIPS = tuple(p.description for p in macro_presets.taphold_presets())


def taphold_summary(slot: TapHoldSlot) -> str:
    """One line, e.g. "Middle Click · hold Mouse Gestures · 2× Copy"."""
    if slot.empty:
        return ""
    parts = [describe_keycode(slot.tap) if slot.tap else "—"]
    if slot.hold:
        parts.append(("hold (at once) " if slot.movement else "hold ") + describe_keycode(slot.hold))
    if slot.double_tap:
        parts.append("2× " + describe_keycode(slot.double_tap))
    if slot.tap_hold:
        parts.append("tap+hold " + describe_keycode(slot.tap_hold))
    return " · ".join(parts)


def taphold_button_label(index: int, slot: TapHoldSlot) -> str:
    """Two short lines for the button picture: the tap action, then hold (or double tap).
    Narrow buttons have no room for more; the full summary is in the Assign list."""
    if slot.empty:
        return f"⏱{index + 1}\n(empty)"

    def short(kc: int) -> str:
        return short_button_label(kc).replace("\n", " ")

    first = f"⏱{index + 1} " + (short(slot.tap) if slot.tap else "—")
    if slot.hold:
        second = ("↯ " if slot.movement else "hold ") + short(slot.hold)
    elif slot.double_tap:
        second = "2× " + short(slot.double_tap)
    elif slot.tap_hold:
        second = "tap+hold " + short(slot.tap_hold)
    else:
        return first
    return f"{first}\n{second}"


class TapHoldPanelMixin:
    """The Tap / Hold page, for CustomFirmwarePanel."""

    def _build_taphold_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.addWidget(label_with_help("Eight slots, each with up to four actions for one button.",
                                    HelpButton(TAP_HOLD, "Tap / Hold", press_patterns)))
        row = QHBoxLayout()
        self.th_list = ActionList(0x7E4F)
        self.th_list.setToolTip("Drag a slot onto a button in the picture")
        self.th_list.setMaximumWidth(330)
        for i in range(TAPHOLD_SLOTS):
            self.th_list.addItem(f"Slot {i + 1}")
        self.th_list.currentRowChanged.connect(self._th_slot_selected)
        row.addWidget(self.th_list)
        box = QGroupBox("Slot")
        self.th_box = box
        g = QGridLayout(box)
        self.th_action_btns: Dict[str, QPushButton] = {}
        for r, (key, label, pattern) in enumerate(TAPHOLD_ROWS):
            g.addWidget(QLabel(label), r, 0)
            g.addWidget(PressPatternWidget(pattern), r, 1)
            btn = QPushButton("— none —")
            btn.setToolTip(f"Choose the {label.lower()} action")
            btn.clicked.connect(lambda _c=False, k=key: self._th_pick(k))
            g.addWidget(btn, r, 2)
            clr = QPushButton("Clear")
            clr.clicked.connect(lambda _c=False, k=key: self._th_set(k, 0))
            g.addWidget(clr, r, 3)
            self.th_action_btns[key] = btn
        self.th_rb_time = QRadioButton("time (held longer than the timing)")
        self.th_rb_move = QRadioButton("use: roll, scroll or another button (hold starts at once)")
        self.th_rb_time.setChecked(True)
        self.th_rb_move.toggled.connect(self._th_options_changed)
        dec = QVBoxLayout()
        dec.addWidget(self.th_rb_time)
        dec.addWidget(self.th_rb_move)
        g.addWidget(QLabel("Hold means"), len(TAPHOLD_ROWS), 0, 1, 2)
        g.addLayout(dec, len(TAPHOLD_ROWS), 2, 1, 2)
        self.th_term = QSpinBox()
        self.th_term.setRange(0, 2550)
        self.th_term.setSingleStep(10)
        self.th_term.setSuffix(" ms")
        self.th_term.setSpecialValueText("Default (build option)")
        self.th_term.setToolTip("How long a press may last to count as a tap, and how long to wait for a second tap")
        self.th_term.valueChanged.connect(self._th_options_changed)
        g.addWidget(QLabel("Timing"), len(TAPHOLD_ROWS) + 1, 0, 1, 2)
        g.addWidget(self.th_term, len(TAPHOLD_ROWS) + 1, 2, 1, 2)
        self.th_preset = QComboBox()
        self._th_preset_entries: list = []  # per combo row: None, ("slot", TapHoldSlot) or ("fill", presets)
        self.refresh_taphold_presets()
        self.th_preset.activated.connect(self._th_apply_preset)
        g.addWidget(self.th_preset, len(TAPHOLD_ROWS) + 2, 0, 1, 3)
        clear_all = QPushButton("Clear slot")
        clear_all.clicked.connect(self._th_clear_slot)
        g.addWidget(clear_all, len(TAPHOLD_ROWS) + 2, 3)
        g.setColumnStretch(2, 1)
        row.addWidget(box, stretch=1)
        v.addLayout(row)
        note_row = QHBoxLayout()
        note = QLabel("The slots are written to the trackball with <b>Save Slots</b>.")
        note_row.addWidget(note, stretch=1)
        self.btn_th_cancel = QPushButton("Cancel")
        self.btn_th_cancel.setToolTip("Drop the changes that aren't saved yet")
        self.btn_th_cancel.clicked.connect(lambda: self.discard_changes(["taphold"]))
        self.btn_th_done = QPushButton("Save Slots")
        self.btn_th_done.clicked.connect(self.tapHoldDone.emit)
        note_row.addWidget(self.btn_th_cancel)
        note_row.addWidget(self.btn_th_done)
        back = QPushButton("← Back to Buttons")
        back.setToolTip("Give the selected button another action")
        back.clicked.connect(self.assignTabRequested.emit)
        note_row.addWidget(back)
        v.addLayout(note_row)
        v.addStretch(1)
        self.th_list.setCurrentRow(0)
        return w

    def show_taphold_slot(self, slot: int) -> None:
        if 0 <= slot < self.th_list.count():
            self.th_list.setCurrentRow(slot)

    def _th_current(self) -> TapHoldSlot:
        return self.cfg.taphold[max(0, self.th_list.currentRow())]

    def _th_refresh_list(self) -> None:
        for i, slot in enumerate(self.cfg.taphold[:TAPHOLD_SLOTS]):
            text = taphold_summary(slot)
            self.th_list.item(i).setText(f"Slot {i + 1}: {text}" if text else f"Slot {i + 1}: (empty)")

    def _th_slot_selected(self, row: int) -> None:
        if row < 0 or row >= len(self.cfg.taphold):
            return
        slot = self.cfg.taphold[row]
        self.th_box.setTitle(f"Slot {row + 1}")
        self._syncing = True
        for key, btn in self.th_action_btns.items():
            kc = getattr(slot, key)
            btn.setText(f"{describe_keycode(kc)}  [{format_keycode(kc)}]" if kc else "— none —")
        (self.th_rb_move if slot.movement else self.th_rb_time).setChecked(True)
        self.th_term.setValue(slot.term_ms)
        self._syncing = False

    def _th_changed(self) -> None:
        self._th_refresh_list()
        self._show_taphold_state()
        self._th_slot_selected(self.th_list.currentRow())
        self._tell_taphold()

    def _th_set(self, key: str, kc: int) -> None:
        setattr(self._th_current(), key, kc & 0xFFFF)
        self._th_changed()

    def _th_pick(self, key: str) -> None:
        if self.pick_keycode is None:
            return
        label = dict((k, lbl) for k, lbl, _p in TAPHOLD_ROWS)[key]
        kc = self.pick_keycode(f"Slot {self.th_list.currentRow() + 1}: {label} action")
        if kc is None:
            return
        if 0x7E4F <= kc <= 0x7E4F + TAPHOLD_SLOTS - 1:
            QMessageBox.information(self, "Not Possible", "A tap/hold slot can't contain another slot.")
            return
        self._th_set(key, kc)

    def _th_options_changed(self) -> None:
        if self._syncing:
            return
        slot = self._th_current()
        slot.movement = self.th_rb_move.isChecked()
        slot.term_ms = self.th_term.value()
        self._th_refresh_list()
        self._show_taphold_state()
        self._tell_taphold()

    _th_told = None  # the slots as the window last heard of them

    def _tell_taphold(self) -> None:
        self._th_told = copy.deepcopy(self.cfg.taphold)
        self.tapHoldEdited.emit()

    def refresh_taphold_presets(self) -> None:
        """(Re)build the preset list: built-in presets, the demo set, then files the user
        added (My Presets, settings folder), all for this computer's system, and a way to
        import more."""
        combo, entries = self.th_preset, []
        combo.clear()

        def add(text: str, entry, tip: str = "") -> None:
            combo.addItem(text)
            entries.append(entry)
            if tip:
                combo.setItemData(combo.count() - 1, plain(tip), Qt.ItemDataRole.ToolTipRole)

        def separator() -> None:
            combo.insertSeparator(combo.count())
            entries.append(None)

        add("Start from a preset…", None)
        for (name, slot), tip in zip(TAPHOLD_PRESETS, TAPHOLD_PRESET_TIPS):
            add(name, ("slot", slot), tip)
        demo = macro_presets.demo_set()
        if demo is not None:
            separator()
            add("Fill the empty slots with the demo set", ("fill", demo.taphold),
                "Eight slots that show every feature; pairs with the Macros tab's demo set "
                "(one slot holds macro 0)")
        here = macro_presets.system_for_this_computer()
        for f in macro_presets.user_preset_files():
            presets = f.taphold.get(here, ())
            if not presets:
                continue
            separator()
            for p in presets:
                add(f"My Presets · {f.title}: {p.name}", ("slot", p.slot()), p.description)
            if len(presets) > 1:
                add(f"My Presets · {f.title}: fill the empty slots", ("fill", presets))
        separator()
        add("Import Presets… (file or GitHub)", ("import", None),
            "Opens the Import window: preview a presets file, then apply it or add it to My Presets")
        self._th_preset_entries = entries

    def _th_apply_preset(self, index: int) -> None:
        entry = self._th_preset_entries[index] if 0 <= index < len(self._th_preset_entries) else None
        self.th_preset.setCurrentIndex(0)
        if entry is None:
            return
        kind, payload = entry
        if kind == "import":
            self.importPresetsRequested.emit()
            return
        if kind == "fill":
            self.fill_empty_taphold_slots(payload)
            return
        self.cfg.taphold[max(0, self.th_list.currentRow())] = TapHoldSlot(**payload.to_dict())
        self._th_changed()

    def fill_empty_taphold_slots(self, presets=None) -> int:
        """Put presets (default: this computer's demo set) into the empty slots, in order."""
        if presets is None:
            demo = macro_presets.demo_set()
            presets = demo.taphold if demo else ()
        queue = list(presets)
        placed = 0
        for i, slot in enumerate(self.cfg.taphold):
            if not queue:
                break
            if slot.empty:
                self.cfg.taphold[i] = queue.pop(0).slot()
                placed += 1
        msg = f"Placed {placed} tap/hold presets in empty slots. Click Save Slots to use them."
        if queue:
            msg += f" {len(queue)} did not fit (no empty slot left)."
        self.statusMessage.emit(msg)
        if placed:
            self._th_changed()
        return placed

    def _th_clear_slot(self) -> None:
        self.cfg.taphold[max(0, self.th_list.currentRow())] = TapHoldSlot()
        self._th_changed()

    def _show_taphold_state(self) -> None:
        dirty = "taphold" in self.dirty_parts()
        self.btn_th_done.setEnabled(dirty)
        self.btn_th_done.setStyleSheet(MAIN_STYLE if dirty else "")
        self.btn_th_cancel.setEnabled(dirty)
