"""Macros tab: edit, record and store the trackball's QMK dynamic macros."""

from __future__ import annotations

import copy
from typing import Callable, Dict, List, Optional

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from .plain_text import QMessageBox, plain
from .basic_ui import MAIN_STYLE, WrappedLabel
from . import keyboard_layouts as layouts
from . import macro_presets, platform_support
from .program_picker import ask_program
from .qt_util import submenu
from .help_window import MACRO_WRONG, open_help
from .key_dialog import KeyDialog
from .dragged import ActionList
from .keycodes import QK_MACRO, format_keycode
from .macro_recorder import MacroRecorderButton
from .macros import (
    macro_title,
    MacroError,
    MacroSlot,
    MacroStep,
    encode_buffer,
    steps_for_keycode,
    summarize,
    validate_step,
)


HALF_WRITTEN = ("⚠ Saving the macros was interrupted: some below may be mixed up, and the trackball plays none of them. "
                "Correct them and click Save Macros, or load a backup from the Profiles page.")


def _content(slot: MacroSlot) -> dict:
    """What there is to save. The layout doesn't matter to a macro that is the same on all of them."""
    kept = slot.to_dict()
    if not layouts.depends_on_layout(slot.steps):
        kept.pop("layout", None)
    return kept


def recording_hint(desktop: str) -> str:
    """What the recorder can't catch, with this system's examples."""
    taken = {"windows": "Win+R or Alt+Tab", "macos": "Cmd+Space or Cmd+Tab",
             "kde": "Alt+F2 or most with Meta"}.get(desktop, "Alt+F2 or most with Super")
    return (f"Records the keys you type while this window is in front. It can't record mouse clicks, what you type "
            f"in other windows, and shortcuts your system uses itself, such as {taken}. "
            "Add those with the buttons above.")


class MacroEditor(QWidget):
    """List of macro slots + step editor + recorder; writes all slots to the trackball."""

    assignRequested = pyqtSignal(int)  # slot index
    macrosReplaced = pyqtSignal(object)  # the slots as they were before saving, for Undo
    macrosSaved = pyqtSignal()
    statusMessage = pyqtSignal(str)
    TEXT_LABEL = "Text to type. A new line here is the Enter key there."

    layoutChosen = pyqtSignal(str)  # the keyboard layout for text, to suggest it for the next macro
    edited = pyqtSignal()  # the draft changed
    githubRequested = pyqtSignal()  # "Import Presets…" in the presets menu (the Import window)

    def __init__(self, parent: Optional[QWidget] = None, single: bool = False) -> None:
        """single: for one macro in a window of its own, which saves it (macro_dialogs.py)."""
        super().__init__(parent)
        self._single = single
        self.uses: Callable[[int], List[str]] = lambda _index: []  # what runs a macro, in words
        self._device = None
        self._buffer_size = 0
        # while they are here, text is as it will appear; what the trackball holds comes from stored_slot()
        self._saved: List[MacroSlot] = []
        self._slots: List[MacroSlot] = []
        self.default_layout = layouts.US  # for macros that are the same on every layout so far
        self._current = -1
        self._loading = False

        v = QVBoxLayout(self)
        self.lbl_state = QLabel()
        self.lbl_state.setWordWrap(True)
        v.addWidget(self.lbl_state)

        split = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        self.slot_list = ActionList(QK_MACRO)
        self.slot_list.setToolTip("Drag a macro onto a button in the picture, or onto the gesture wheel")
        self.slot_list.currentRowChanged.connect(self._on_slot_changed)
        lv.addWidget(self.slot_list, stretch=1)
        self.usage = QProgressBar()
        self.usage.setFormat("%v / %m bytes used")
        lv.addWidget(self.usage)
        split.addWidget(left)

        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        self.half_written = False
        self.lbl_half = WrappedLabel(HALF_WRITTEN)
        self.lbl_half.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_half.hide()
        rv.addWidget(self.lbl_half)
        name_row = QHBoxLayout()
        name_row.addWidget(QLabel("Name:"))
        self.edt_name = QLineEdit()
        self.edt_name.setPlaceholderText("for example Signature")
        self.edt_name.textEdited.connect(self._on_name_edited)
        name_row.addWidget(self.edt_name, stretch=1)
        rv.addLayout(name_row)
        self.lbl_uses = WrappedLabel()
        self.lbl_uses.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_uses.setVisible(not single)
        rv.addWidget(self.lbl_uses)

        self.step_list = QListWidget()
        self.step_list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.step_list.model().rowsMoved.connect(self._sync_steps_from_list)
        self.step_list.itemDoubleClicked.connect(self._edit_step)
        self.step_list.currentRowChanged.connect(lambda _row: self._update_step_buttons())
        rv.addWidget(self.step_list, stretch=1)

        add_row = QHBoxLayout()
        self.btn_add_key = QPushButton("+ Key / Shortcut…")
        self.btn_add_key.clicked.connect(self._add_key)
        self.btn_add_text = QPushButton("+ Text…")
        self.btn_add_text.clicked.connect(self._add_text)
        self.btn_add_delay = QPushButton("+ Wait…")
        self.btn_add_delay.clicked.connect(self._add_delay)
        self.btn_launch = QPushButton("+ Start a Program…")
        self.btn_launch.setToolTip("Adds the steps that open a program by its name")
        self.btn_launch.clicked.connect(self._add_launch)
        self.btn_presets = QPushButton("Presets")
        self.btn_presets.setToolTip("Ready-made macros for KDE / Linux, Windows and macOS, and test macros")
        self.btn_presets.setMenu(self._build_preset_menu())
        for b in (self.btn_add_key, self.btn_add_text, self.btn_add_delay):
            add_row.addWidget(b)
        rv.addLayout(add_row)
        more_row = QHBoxLayout()
        more_row.addWidget(self.btn_launch)
        more_row.addWidget(self.btn_presets)
        rv.addLayout(more_row)

        edit_row = QHBoxLayout()
        self.btn_edit = QPushButton("Edit Step…")
        self.btn_edit.setToolTip("Change the selected step. A double click on it does the same.")
        self.btn_edit.clicked.connect(lambda: self._edit_step(self.step_list.currentItem()))
        self.btn_up = QPushButton("↑")
        self.btn_up.setAccessibleName("Move step up")
        self.btn_up.setToolTip("Move the selected step up. You can also drag it.")
        self.btn_up.clicked.connect(lambda: self._move_step(-1))
        self.btn_down = QPushButton("↓")
        self.btn_down.setAccessibleName("Move step down")
        self.btn_down.setToolTip("Move the selected step down. You can also drag it.")
        self.btn_down.clicked.connect(lambda: self._move_step(1))
        self.btn_del = QPushButton("Delete Step")
        self.btn_del.clicked.connect(self._delete_step)
        self.btn_clear = QPushButton("Clear Macro")
        self.btn_clear.clicked.connect(self._clear_macro)
        for b in (self.btn_up, self.btn_down):
            b.setMaximumWidth(44)
        for b in (self.btn_edit, self.btn_up, self.btn_down, self.btn_del, self.btn_clear):
            edit_row.addWidget(b)
        rv.addLayout(edit_row)

        rec_box = QGroupBox("Record")
        rbv = QVBoxLayout(rec_box)
        self.recorder = MacroRecorderButton()
        self.recorder.layout = self._layout_for_new_steps
        self.recorder.recorded.connect(self._on_recorded)
        self.recorder.started.connect(lambda: self._show_rec_notice(""))
        self.recorder.lostKeyboard.connect(self._on_keyboard_lost)
        self.recorder.unknownKeys.connect(self._on_unknown_keys)
        rbv.addWidget(self.recorder)
        self.lbl_rec_notice = WrappedLabel()
        self.lbl_rec_notice.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_rec_notice.hide()
        rbv.addWidget(self.lbl_rec_notice)
        self.btn_rec_help = QPushButton("Help")
        self.btn_rec_help.clicked.connect(lambda: open_help(MACRO_WRONG, self))
        self.btn_rec_help.hide()
        rbv.addWidget(self.btn_rec_help, alignment=Qt.AlignmentFlag.AlignLeft)
        opt_row = QHBoxLayout()
        self.chk_delays = QCheckBox("Record pauses longer than")
        self.chk_delays.setChecked(True)
        self.spn_min_delay = QSpinBox()
        self.spn_min_delay.setRange(10, 5000)
        self.spn_min_delay.setValue(50)
        self.spn_min_delay.setSuffix(" ms")
        self.chk_taps = QCheckBox("One step for pressing and releasing a key")
        self.chk_taps.setChecked(True)
        self.chk_text = QCheckBox("One text step for typed words")
        self.chk_text.setToolTip("Letters, digits and spaces. Pauses under a second between them are left out.\n"
                                 "Off: one step for each key.")
        self.chk_text.setChecked(True)
        for w in (self.chk_delays, self.spn_min_delay):
            opt_row.addWidget(w)
        opt_row.addStretch(1)
        rbv.addLayout(opt_row)
        rbv.addWidget(self.chk_taps)
        rbv.addWidget(self.chk_text)
        rec_hint = WrappedLabel(recording_hint(platform_support.desktop()))
        rec_hint.setStyleSheet("color: gray;")
        rbv.addWidget(rec_hint)
        rv.addWidget(rec_box)
        self.chk_delays.toggled.connect(self._sync_recorder_options)
        self.spn_min_delay.valueChanged.connect(self._sync_recorder_options)
        self.chk_taps.toggled.connect(self._sync_recorder_options)
        self.chk_text.toggled.connect(self._sync_recorder_options)
        self._sync_recorder_options()
        split.addWidget(right)
        split.setSizes([220, 360])
        v.addWidget(split, stretch=1)

        lay_row = QHBoxLayout()
        lay_row.addWidget(QLabel("Keyboard layout of the computer:"))
        self.cmb_layout = QComboBox()
        for lay in layouts.LAYOUTS.values():
            self.cmb_layout.addItem(lay.name, lay.key)
        self.cmb_layout.activated.connect(self._on_layout_chosen)
        lay_row.addWidget(self.cmb_layout, stretch=1)
        rv.insertLayout(2, lay_row)
        note = WrappedLabel("Text and shortcuts come out right only on a computer with the keyboard layout chosen for the macro. "
                            "Macros can be read from the trackball and from backups, so don't put passwords in them.")
        note.setStyleSheet("color: gray;")
        v.addWidget(note)

        bottom = QHBoxLayout()
        self.btn_assign = QPushButton("Set on selected button")
        self.btn_assign.setToolTip("Write the macros to the trackball and give this one to the button that is selected in the picture")
        self.btn_assign.clicked.connect(self._assign)
        self.btn_revert = QPushButton("Cancel")
        self.btn_revert.setToolTip("Drop the changes that aren't saved yet")
        self.btn_revert.clicked.connect(self.revert)
        self.lbl_unsaved = QLabel("Not saved yet")
        self.lbl_unsaved.setStyleSheet("font-weight: bold;")
        self.btn_save = QPushButton("Save Macros")
        self.btn_save.setToolTip("Write the macros to the trackball")
        self.btn_save.clicked.connect(self.save_to_device)
        bottom.addWidget(self.btn_assign)
        bottom.addStretch(1)
        bottom.addWidget(self.lbl_unsaved)
        bottom.addWidget(self.btn_revert)
        bottom.addWidget(self.btn_save)
        v.addLayout(bottom)

        if single:
            v.insertWidget(1, self.usage)
            for w in (self.lbl_state, left, self.btn_assign, self.btn_revert, self.btn_save):
                w.hide()
        self.set_slots(None, [], 0)

    # ---- presets ----------------------------------------------------------

    def _build_preset_menu(self) -> QMenu:
        menu = QMenu(self)
        tests = submenu(menu, "Test macros")
        for preset in macro_presets.TEST_PRESETS:
            self._add_preset_action(tests, preset)
        here = macro_presets.system_for_this_computer()
        demo = macro_presets.demo_set(here)
        if demo is not None and not self._single:
            act = menu.addAction("Demo set: fill the empty slots")
            act.setToolTip("Macros that show what macros can do; slot 0 pairs with the Tap / Hold demo set")
            act.triggered.connect(lambda _c=False, d=demo: self.fill_empty_slots(d.macros))
            menu.addSeparator()
        systems = [here] + [n for n in macro_presets.SYSTEM_PRESETS if n != here]
        for name in systems:
            sub = submenu(menu, name + (" (this computer)" if name == here else ""))
            for preset in macro_presets.SYSTEM_PRESETS[name]:
                self._add_preset_action(sub, preset)
            if self._single:
                continue
            sub.addSeparator()
            act = sub.addAction("Fill the empty slots with all of these")
            act.triggered.connect(lambda _c=False, n=name: self.fill_empty_slots(macro_presets.SYSTEM_PRESETS[n]))
        menu.addSeparator()
        mine = submenu(menu, "My Presets")
        mine.aboutToShow.connect(lambda m=mine: self._fill_user_preset_menu(m))
        if self._single:
            return menu
        get = menu.addAction("Import Presets… (file or GitHub)")
        get.triggered.connect(self.githubRequested.emit)
        return menu

    def _fill_user_preset_menu(self, menu: QMenu) -> None:
        """Presets the user added (settings folder), for this computer's system."""
        menu.clear()
        here = macro_presets.system_for_this_computer()
        files = macro_presets.user_preset_files()
        for f in files:
            presets = list(f.tests) + list(f.macros.get(here, ()))
            if not presets:
                continue
            sub = submenu(menu, f.title)
            for preset in presets:
                self._add_preset_action(sub, preset)
            demo = f.demos.get(here)
            if demo is not None and demo.macros and not self._single:
                sub.addSeparator()
                act = sub.addAction("Demo set: fill the empty slots")
                act.triggered.connect(lambda _c=False, d=demo: self.fill_empty_slots(d.macros))
        if not menu.isEmpty():
            menu.addSeparator()
        else:
            note = menu.addAction("No presets added yet.")
            note.setEnabled(False)
        if self._single:
            return
        get = menu.addAction("Import Presets… (file or GitHub)")
        get.triggered.connect(self.githubRequested.emit)

    def _add_preset_action(self, menu: QMenu, preset: "macro_presets.MacroPreset") -> None:
        act = menu.addAction(preset.name)
        act.setToolTip(plain(preset.description))
        act.setStatusTip(preset.description)
        act.triggered.connect(lambda _c=False, p=preset: self.load_preset(p))
        menu.setToolTipsVisible(True)

    def load_preset(self, preset: "macro_presets.MacroPreset", confirm: bool = True) -> bool:
        """Put a preset into the selected slot (asks before replacing a non-empty one)."""
        if not (0 <= self._current < len(self._slots)):
            return False
        slot = self._slots[self._current]
        if confirm and slot.steps:
            ans = QMessageBox.question(
                self, "Replace Macro", f"Replace macro {self._current} “{slot.name or 'unnamed'}” with “{preset.name}”?"
            )
            if ans != QMessageBox.StandardButton.Yes:
                return False
        self._slots[self._current] = self._from_preset(preset)
        self.edt_name.setText(preset.name)
        self._refresh_steps()
        self._after_edit()
        self.statusMessage.emit(f"Macro {self._current}: “{preset.name}” ({preset.description}). Click Save Macros to use it.")
        return True

    def fill_empty_slots(self, presets) -> int:
        """Put presets into the empty slots, in order. Returns how many were placed."""
        placed = 0
        queue = list(presets)
        for i, slot in enumerate(self._slots):
            if not queue:
                break
            if not slot.steps and not slot.name:
                self._slots[i] = self._from_preset(queue.pop(0))
                placed += 1
        self._rebuild_slot_list(select=max(0, self._current))
        self._update_dirty()
        msg = f"Placed {placed} preset macros in empty slots. Click Save Macros to use them."
        if queue:
            msg += f" {len(queue)} did not fit (no empty slot left)."
        self.statusMessage.emit(msg)
        return placed

    def stored_usage(self):
        """(bytes used, buffer size, slots used, slot count) of the macros on the trackball."""
        try:
            used = len(encode_buffer([s.steps for s in self.saved_slots()], 1 << 30))
        except MacroError:
            used = 0
        in_use = sum(1 for s in self._saved if s.steps)
        return used, self._buffer_size, in_use, len(self._saved)

    # ---- public API -------------------------------------------------------
    def set_slots(self, device, slots: List[MacroSlot], buffer_size: int) -> None:
        """Show the macros read from `device` (None: nothing to edit)."""
        self.recorder.cancel()  # its steps belong to the macros shown before
        self._show_rec_notice("")
        self.half_written = False
        self.lbl_half.hide()
        self.write_failed = False  # the trackball may hold a mix of the old and the new macros
        self._device = device
        self._buffer_size = buffer_size
        self._saved = [layouts.typed_slot(s) for s in slots]
        self._slots = copy.deepcopy(self._saved)
        enabled = device is not None and bool(slots)
        # not findChildren: PyQt can return a deleted widget's old wrapper there, and that crashes
        for w in [b for b in vars(self).values() if isinstance(b, QPushButton)] + [
                self.edt_name, self.step_list, self.slot_list, self.cmb_layout]:
            w.setEnabled(enabled)
        if not enabled:
            self.lbl_state.setText("Connect a trackball to edit its macros.")
        else:
            self.lbl_state.setText(
                "A macro plays keys, text and waits, one after the other. Choose one of the "
                f"{len(slots)} slots, add steps and click Save Macros. Then give the macro to a button: "
                "with the button below, or on the Buttons page under Macros."
            )
        self._rebuild_slot_list(select=max(0, self._current))
        self._update_dirty()

    def slots(self) -> List[MacroSlot]:
        return [layouts.stored_slot(s) for s in self._slots]

    def saved_slots(self) -> List[MacroSlot]:
        return [layouts.stored_slot(s) for s in self._saved]

    def names(self) -> Dict[int, str]:
        return {i: s.name for i, s in enumerate(self._saved) if s.name}

    def rename(self, idx: int, name: str) -> None:
        """From elsewhere in Kloopy: counts at once, as a name is only stored in Kloopy. Unsaved steps stay unsaved."""
        if 0 <= idx < len(self._saved):
            self._saved[idx].name = self._slots[idx].name = name.strip()
            if idx == self._current:
                self.edt_name.setText(self._slots[idx].name)
            if idx < self.slot_list.count():
                self.slot_list.item(idx).setText(self._slot_text(idx))
            self._update_dirty()

    def titles(self) -> Dict[int, str]:
        """Name, or the start of the steps, for every saved macro that is not empty."""
        return {i: macro_title(i, s) for i, s in enumerate(self.saved_slots()) if s.name or s.steps}

    def is_dirty(self) -> bool:
        return [_content(s) for s in self._slots] != [_content(s) for s in self._saved]

    def revert(self) -> None:
        self._slots = copy.deepcopy(self._saved)
        self._rebuild_slot_list(select=self._current)
        self._update_dirty()

    def show_half_written(self) -> None:
        """Read from the trackball after a write that was interrupted: they can be saved without an edit."""
        self.half_written = True
        self.lbl_half.show()
        self._update_dirty()

    def save_to_device(self) -> bool:
        if self._device is None:
            return False
        self.recorder.stop()
        try:
            data = encode_buffer([s.steps for s in self.slots()], self._buffer_size)
            self.write_failed = True
            self._device.write_macro_buffer(data)
            self.write_failed = self.half_written = False
            self.lbl_half.hide()
        except (MacroError, Exception) as exc:  # HidDeviceError comes from the device layer
            QMessageBox.warning(self, "Macros Not Saved", str(exc))
            return False
        self.macrosReplaced.emit(self.saved_slots())
        self._saved = copy.deepcopy(self._slots)
        self._update_dirty()
        self.statusMessage.emit(f"Saved {len(self._slots)} macros ({len(data)} bytes) to the trackball.")
        self.macrosSaved.emit()
        return True

    def show_uses(self) -> None:
        """Under the name: which buttons run this macro."""
        if self._single:
            return
        uses = self.uses(self._current) if self._current >= 0 and self._device is not None else []
        more = f" and {len(uses) - 6} more" if len(uses) > 6 else ""
        self.lbl_uses.setText(f"Used by: {'; '.join(uses[:6])}{more}" if uses else "Used by: nothing yet")

    def current_slot(self) -> int:
        return self._current

    def select_slot(self, idx: int) -> None:
        self.slot_list.setCurrentRow(idx)

    def _from_preset(self, preset: "macro_presets.MacroPreset") -> MacroSlot:
        slot = preset.slot()
        text = "".join(str(s.value) for s in slot.steps if s.kind == "text")
        missing = layouts.cannot_type(text, self.default_layout)
        if not missing:
            slot.layout = self.default_layout
        elif self.default_layout != layouts.US:
            self._show_rec_notice(
                f"⚠ “{preset.name}” types {'  '.join(missing)}, which a {layouts.LAYOUTS[self.default_layout].name} keyboard "
                "has no key for. It is set up for a US keyboard; change its text to use it here.")
        return slot

    # ---- keyboard layout --------------------------------------------------
    def _show_layout(self) -> None:
        if 0 <= self._current < len(self._slots):
            slot = self._slots[self._current]
            if not layouts.depends_on_layout(slot.steps):
                slot.layout = self.default_layout
            self.cmb_layout.setCurrentIndex(self.cmb_layout.findData(slot.layout))

    def _on_layout_chosen(self, _index: int) -> None:
        """Text and shortcuts stay as they are; what the trackball holds for them changes."""
        if not (0 <= self._current < len(self._slots)):
            return
        slot, key = self._slots[self._current], self.cmb_layout.currentData()
        try:
            for step in slot.steps:
                self._check(step, key)
        except MacroError as exc:
            QMessageBox.warning(self, "Not Changed", str(exc))
        else:
            slot.layout = self.default_layout = key
            self.layoutChosen.emit(key)
        self._refresh_steps(select=self.step_list.currentRow())

    @staticmethod
    def _check(step: MacroStep, layout: str) -> None:
        """MacroError if a macro can't hold this step."""
        for part in layouts.to_stored([step], layout):
            validate_step(part)

    def _layout_for_new_steps(self) -> str:
        slot = self._slots[self._current] if 0 <= self._current < len(self._slots) else None
        return slot.layout if slot is not None and layouts.depends_on_layout(slot.steps) else self.default_layout

    def append_steps(self, steps: List[MacroStep]) -> None:
        if not (0 <= self._current < len(self._slots)):
            return
        row = self.step_list.currentRow()
        at = row + 1 if row >= 0 else len(self._slots[self._current].steps)
        slot = self._slots[self._current]
        layout = self._layout_for_new_steps()
        try:
            for step in steps:
                self._check(step, layout)
        except MacroError as exc:
            QMessageBox.warning(self, "Not Added", str(exc))
            return
        slot.layout = layout
        slot.steps[at:at] = steps
        self._refresh_steps(select=at + len(steps) - 1)

    # ---- slots ------------------------------------------------------------
    def _rebuild_slot_list(self, select: int = 0) -> None:
        self._loading = True
        self.slot_list.clear()
        for i, slot in enumerate(self._slots):
            it = QListWidgetItem(self._slot_text(i))
            self.slot_list.addItem(it)
        self._loading = False
        if self._slots:
            self.slot_list.setCurrentRow(min(max(select, 0), len(self._slots) - 1))
        else:
            self._current = -1
            self.step_list.clear()
            self.edt_name.clear()

    def _slot_text(self, i: int) -> str:
        slot = self._slots[i]
        name = slot.name or ("(empty)" if not slot.steps else "")
        with layouts.signs_of(slot.layout):
            body = summarize(slot.steps, 40) if slot.steps else ""
        sep = " — " if name and body else ""
        return f"M{i}  {name}{sep}{body}"

    def _on_slot_changed(self, row: int) -> None:
        if self._loading or row < 0:
            return
        self.recorder.stop()  # what was recorded belongs to the macro shown until now
        self._current = row
        self.edt_name.setText(self._slots[row].name)
        self.show_uses()
        self._refresh_steps()

    def _on_name_edited(self, text: str) -> None:
        if 0 <= self._current < len(self._slots):
            self._slots[self._current].name = text.strip()
            self._after_edit()

    # ---- steps ------------------------------------------------------------
    def _refresh_steps(self, select: int = -1) -> None:
        self.step_list.clear()
        if 0 <= self._current < len(self._slots):
            slot = self._slots[self._current]
            for step in slot.steps:
                with layouts.signs_of(slot.layout):
                    it = QListWidgetItem(self._step_text(step))
                it.setData(Qt.ItemDataRole.UserRole, step)
                self.step_list.addItem(it)
        if select >= 0:
            self.step_list.setCurrentRow(min(select, self.step_list.count() - 1))
        self._after_edit()

    @staticmethod
    def _step_text(step: MacroStep) -> str:
        if step.kind in ("tap", "down", "up"):
            return f"{step.describe()}   [{format_keycode(int(step.value))}]"
        return step.describe()

    def _sync_steps_from_list(self, *_args) -> None:
        if not (0 <= self._current < len(self._slots)):
            return
        self._slots[self._current].steps = [
            self.step_list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.step_list.count())
        ]
        self._after_edit()

    def _after_edit(self) -> None:
        self._show_layout()
        if 0 <= self._current < self.slot_list.count():
            self.slot_list.item(self._current).setText(self._slot_text(self._current))
        self._update_dirty()

    def _update_dirty(self) -> None:
        try:
            used = len(encode_buffer([s.steps for s in self.slots()], 1 << 30))
        except MacroError:
            used = 0
        self._update_step_buttons()
        size = max(self._buffer_size, 1)
        self.usage.setRange(0, size)
        self.usage.setValue(min(used, size))
        too_big = used > self._buffer_size
        dirty = self.is_dirty()
        self.btn_save.setEnabled(self._device is not None and (dirty or self.half_written) and not too_big)
        self.btn_revert.setEnabled(self._device is not None and dirty)
        self.btn_save.setStyleSheet(MAIN_STYLE if self.btn_save.isEnabled() else "")
        self.lbl_unsaved.setText("Too long to save" if too_big else "Not saved yet")
        self.lbl_unsaved.setVisible(dirty and not self._single)
        self.edited.emit()
        if too_big:
            self.statusMessage.emit(f"Macros need {used} bytes; the trackball has {self._buffer_size}.")

    def _update_step_buttons(self) -> None:
        row, count = self.step_list.currentRow(), self.step_list.count()
        for b, on in ((self.btn_edit, row >= 0), (self.btn_del, row >= 0), (self.btn_up, row > 0),
                      (self.btn_down, 0 <= row < count - 1), (self.btn_clear, count > 0)):
            b.setEnabled(self._device is not None and on)

    def _add_launch(self) -> None:
        found = ask_program(self, "Start a Program")
        if found is None:
            return
        name, title = found
        try:
            steps = macro_presets.launch_steps(name, layout=self._layout_for_new_steps())
        except MacroError as exc:
            QMessageBox.warning(self, "Not Added", str(exc))
            return
        slot = self._slots[self._current]
        if not slot.steps and not slot.name:
            slot.name = f"Start {title}"
            self.edt_name.setText(slot.name)
        self.append_steps(steps)

    def _add_key(self) -> None:
        layout = self._layout_for_new_steps()
        with layouts.signs_of(layout):
            dlg = KeyDialog(self, layout=layout)
            dlg.keyChosen.connect(lambda code: self.append_steps(steps_for_keycode(code)))
            dlg.exec()
        dlg.deleteLater()

    def _add_text(self) -> None:
        text, ok = QInputDialog.getMultiLineText(self, "Add Text", self.TEXT_LABEL)
        if not ok or not text:
            return
        self.append_steps([MacroStep("text", text)])

    def _add_delay(self) -> None:
        ms, ok = QInputDialog.getInt(self, "Add Wait", "Wait in milliseconds (1000 = 1 second):", 100, 0, 60000, 10)
        if ok:
            self.append_steps([MacroStep("delay", ms)])

    def _edit_step(self, item: Optional[QListWidgetItem]) -> None:
        if item is None:
            return
        step: MacroStep = item.data(Qt.ItemDataRole.UserRole)
        if step.kind == "delay":
            ms, ok = QInputDialog.getInt(self, "Edit Wait", "Wait in milliseconds (1000 = 1 second):", int(step.value), 0, 60000, 10)
            if not ok:
                return
            new = MacroStep("delay", ms)
        elif step.kind == "text":
            text, ok = QInputDialog.getMultiLineText(self, "Edit Text", self.TEXT_LABEL, str(step.value))
            if not ok or not text:
                return
            new = MacroStep("text", text)
        else:
            row = self.step_list.row(item)
            tap = step.kind == "tap"
            layout = self._layout_for_new_steps()
            with layouts.signs_of(layout):
                dlg = KeyDialog(self, current=int(step.value), single=not tap, layout=layout)
                dlg.exec()
            dlg.deleteLater()
            if dlg.chosen is None:
                return
            # a shortcut in place of a tap takes several steps
            steps = steps_for_keycode(dlg.chosen) if tap else [MacroStep(step.kind, dlg.chosen)]
            self._slots[self._current].steps[row:row + 1] = steps
            self._refresh_steps(select=row + len(steps) - 1)
            return
        try:
            self._check(new, self._slots[self._current].layout)
        except MacroError as exc:
            QMessageBox.warning(self, "Not Changed", str(exc))
            return
        row = self.step_list.row(item)
        self._slots[self._current].steps[row] = new
        self._refresh_steps(select=row)

    def _move_step(self, delta: int) -> None:
        row = self.step_list.currentRow()
        steps = self._slots[self._current].steps if 0 <= self._current < len(self._slots) else []
        new = row + delta
        if row < 0 or not (0 <= new < len(steps)):
            return
        steps[row], steps[new] = steps[new], steps[row]
        self._refresh_steps(select=new)

    def _delete_step(self) -> None:
        row = self.step_list.currentRow()
        if row < 0 or not (0 <= self._current < len(self._slots)):
            return
        del self._slots[self._current].steps[row]
        self._refresh_steps(select=min(row, len(self._slots[self._current].steps) - 1))

    def _clear_macro(self) -> None:
        if 0 <= self._current < len(self._slots):
            self._slots[self._current].steps = []
            self._refresh_steps()

    def _on_recorded(self, steps: List[MacroStep]) -> None:
        self.append_steps(steps)
        self.statusMessage.emit(f"Recorded {len(steps)} steps into M{self._current}. Click "
                                f"{'Save' if self._single else 'Save Macros'} to keep them.")

    def _show_rec_notice(self, text: str) -> None:
        """Under the Record button until the next recording; one can add to another. "" clears it."""
        if text:
            text = "\n".join(filter(None, (self.lbl_rec_notice.text(), text)))
        self.lbl_rec_notice.setText(text)
        self.lbl_rec_notice.setVisible(bool(text))
        self.btn_rec_help.setVisible(bool(text))

    def _on_keyboard_lost(self) -> None:
        self._show_rec_notice(
            "⚠ Another window took the keyboard, so recording stopped. What you typed there is not in the macro: "
            "add it with “+ Text…” and “+ Key / Shortcut…”. To open a program, use “+ Start a Program…”.")

    def _on_unknown_keys(self, keys: List[str]) -> None:
        self._show_rec_notice(f"⚠ Left out, because a macro can't type it: {'  '.join(keys)}")

    def _assign(self) -> None:
        if 0 <= self._current < len(self._slots):
            # the macro first: a button must not run what the slot held before
            if self.is_dirty() and not self.save_to_device():
                return
            self.assignRequested.emit(self._current)

    def _sync_recorder_options(self) -> None:
        self.recorder.record_delays = self.chk_delays.isChecked()
        self.recorder.min_delay_ms = self.spn_min_delay.value()
        self.recorder.combine_taps = self.chk_taps.isChecked()
        self.recorder.join_text = self.chk_text.isChecked()
        self.chk_text.setEnabled(self.chk_taps.isChecked())  # single presses and releases, or words
