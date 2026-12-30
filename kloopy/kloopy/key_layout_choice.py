"""Choosing the keyboard layout a trackball's shortcuts are for: the box on the Settings page, the question
before anything changes, and MainWindow's part. What is translated, and where, is in key_layouts.py.

The window holds what keys mean, so its own checks see no difference after "same shortcuts": the keys are written
to the trackball directly here, and read back.
"""

from __future__ import annotations

import logging
from typing import Callable, List, Optional, Tuple

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QGroupBox, QHeaderView,
                             QRadioButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from . import key_layouts
from .basic_ui import WrappedLabel
from .convert_dialog import Choice
from .convert_start import place_text
from .convert_system import LINUX, value_at
from .keyboard_layouts import LAYOUTS, US, computer_layout, detect, signs_of
from .keycodes import describe_keycode
from .macros import load_action_names

KEEP, LEAVE = "keep", "leave"
MACRO_LAYOUT_KEY = "macro_layout"  # in the UI state: chosen in the macro editor


def layout_choices() -> List[str]:
    return list(LAYOUTS)  # US, those for this system, the others: it may be set up here for another computer


class KeyLayoutBox(QGroupBox):
    """On the Settings page."""

    def __init__(self, win) -> None:
        super().__init__("Keyboard layout for shortcuts")
        self._win = win
        v = QVBoxLayout(self)
        v.addWidget(self._note("A trackball presses keys by their position, like a keyboard. Choose the layout this "
                               "computer is set to, so that Ctrl+Z on a button really is Ctrl+Z."))
        self.combo = QComboBox()
        self.combo.setAccessibleName("Keyboard layout for shortcuts")
        self.combo.activated.connect(self._chosen)
        v.addWidget(self.combo)
        self.lbl = self._note("")
        self.lbl.setTextFormat(Qt.TextFormat.PlainText)  # the user's name for the trackball
        v.addWidget(self.lbl)
        self.look_again()

    def look_again(self) -> None:
        """The computer's layout may have changed since the page was shown."""
        self._here = detect()
        self._unknown = "" if self._here else computer_layout()[1]  # its name, if Kloopy has no such layout
        self.combo.clear()
        for key in layout_choices():
            self.combo.addItem(LAYOUTS[key].name + (" (this computer)" if key == self._here else ""), key)
        self.show_now()

    @staticmethod
    def _note(text: str) -> WrappedLabel:
        lbl = WrappedLabel(text)
        lbl.setContentsMargins(24, 0, 0, 4)
        return lbl

    def show_now(self) -> None:
        problem = self._win.key_layout_problem()
        self.combo.setCurrentIndex(self.combo.findData(US if problem else self._win.device.key_layout))
        self.combo.setEnabled(not problem)
        other = self._here is not None and self._here != self.combo.currentData()
        self.lbl.setText(problem or f"For this trackball: {self._win.trackball_title()}. "
                         + (f"This computer seems to use “{LAYOUTS[self._here].name}”. " if other else "")
                         + (f"This computer uses “{self._unknown}”, which Kloopy doesn't know. Choose the most similar one: "
                            "keys that differ from it are shown with the wrong sign, and shortcuts with them may not "
                            "work. " if self._unknown else "")
                         + "Text in macros has a layout of its own, on the Macros page.")

    def _chosen(self, _index: int) -> None:
        self._win.choose_key_layout(self.combo.currentData(), self.window())
        self.show_now()


class KeyLayoutDialog(QDialog):
    """What becomes of the shortcuts that are on other keys with the new layout. rows: place, now, if left alone."""

    def __init__(self, trackball: str, new: str, rows: List[Tuple[str, str, str]], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Keyboard Layout for Shortcuts")
        name, n = LAYOUTS[new].name, len(rows)
        v = QVBoxLayout(self)
        top = WrappedLabel(f"{trackball}: with the layout “{name}”, {n} shortcut{'s are' if n != 1 else ' is'} on other "
                           "keys. What should happen?")
        top.setTextFormat(Qt.TextFormat.PlainText)
        v.addWidget(top)
        self.rb_keep = QRadioButton("Keep the shortcuts (suggested)")
        self.rb_leave = QRadioButton("Leave the trackball as it is")
        for rb, text in (
            (self.rb_keep, f"They do what Kloopy shows now, on a computer with the layout “{name}”. Kloopy writes the "
                           "right keys to the trackball. A backup is saved first, and Undo takes it back."),
            (self.rb_leave, "Nothing is written. Kloopy then shows what the keys do with this layout: the last "
                            "column. Right if your shortcuts already work on this computer."),
        ):
            v.addWidget(rb)
            note = WrappedLabel(text)
            note.setContentsMargins(24, 0, 0, 4)
            v.addWidget(note)
        self.rb_keep.setChecked(True)
        self.table = QTableWidget(n, 3)
        self.table.setHorizontalHeaderLabels(["Where", "Kloopy shows now", "If the trackball is left as it is"])
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setAccessibleName("Shortcuts on other keys")
        for y, row in enumerate(rows):
            for x, text in enumerate(row):
                self.table.setItem(y, x, QTableWidgetItem(text))
        head = self.table.horizontalHeader()
        for x, how in enumerate((QHeaderView.ResizeMode.ResizeToContents, QHeaderView.ResizeMode.Stretch,
                                 QHeaderView.ResizeMode.Stretch)):
            head.setSectionResizeMode(x, how)
        v.addWidget(self.table, stretch=1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.btn_ok = buttons.addButton("Use This Layout", QDialogButtonBox.ButtonRole.AcceptRole)
        self.btn_ok.setDefault(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        v.addWidget(buttons)
        self.btn_ok.setFocus()
        self.resize(640, 480)

    @property
    def choice(self) -> str:
        return KEEP if self.rb_keep.isChecked() else LEAVE


class KeyLayoutMixin:
    """For the main window."""

    def trackball_title(self) -> str:
        return self._own_name or self.model.short_name.replace("Ploopy ", "")

    def key_layout_problem(self) -> str:
        """Why no layout can be chosen now; "" if it can."""
        if self._preview is not None:
            return "Not in a preview. Put it on the trackball or discard it first."
        if self._real_device() is None:
            return "Connect a trackball first: each one has a layout of its own."
        if not self._serial:
            return "Not for this trackball: it reports no serial number, so Kloopy couldn't recognise it again."
        return ""

    def _use_macro_layout(self) -> None:
        """What new macros with text start with: chosen for macros, else the trackball's layout, else this computer's."""
        if self.profile_store.load_ui_state().get(MACRO_LAYOUT_KEY):
            return
        self.macro_editor.default_layout = key_layouts.chosen(self._names_of) or detect() or US

    def choose_key_layout(self, new: str, parent: Optional[QWidget] = None) -> bool:
        """The user picked a layout. Asks if that touches any shortcut."""
        if self._blocked_by_flash("Changing the keyboard layout"):
            return False
        problem = self.key_layout_problem()
        if problem:
            self._report(problem, 6000)
            return False
        old = self.device.key_layout
        if new == old or not self._confirm_unsaved("changing the keyboard layout"):
            return False
        try:
            profile = self._read_keys()
        except Exception as exc:  # unplugged
            self._warn("Keyboard Layout Not Changed", f"The trackball doesn't answer: {exc}")
            return False
        found = key_layouts.changes(profile, old, new)
        how = LEAVE
        if found:
            where = Choice(LINUX, LINUX)
            with signs_of(new):
                then = [describe_keycode(key_layouts.reads_as(e.old, old, new)) for e in found]
            rows = [(place_text(self.model, e, where), describe_keycode(e.old), t) for e, t in zip(found, then)]
            dlg = KeyLayoutDialog(self.trackball_title(), new, rows, parent or self)
            try:
                if not dlg.exec():
                    return False
                how = dlg.choice
            finally:
                dlg.deleteLater()
        return self._set_key_layout(new, how == KEEP)

    def _read_keys(self):
        """The whole setup as it is on the trackball, with what its keys mean now. Raises if it doesn't answer."""
        profile = self._full_profile("keyboard layout")
        profile.kde_mouse = None
        profile.keymap = [list(r) for r in self.device.get_keymap()]
        profile.custom_config = self.custom_fw_panel.client.read_all() if self._has_custom_fw else None
        profile.macros = self.macro_editor.saved_slots() if self._macro_count else None
        return profile

    def _write_keys(self, profile) -> None:
        self.device.set_keymap(profile.keymap)
        if profile.custom_config is not None:
            self.custom_fw_panel.client.write_all(profile.custom_config, save=True)

    def _set_key_layout(self, new: str, write: bool, undo: bool = True) -> bool:
        """write: the trackball gets other keys, so that they mean the same with the new layout. Undo is the same
        step the other way: every key can be translated back."""
        old, serial = self.device.key_layout, self._serial
        was_chosen = key_layouts.chosen(serial) is not None
        title = "Keyboard Layout Not Changed"
        try:
            profile = self._read_keys()
            found = key_layouts.changes(profile, old, new)
            backup = self.profile_store.save_full_backup(profile, "pre_keyboard_layout", self._serial) if write and found else None
            key_layouts.put(serial, new)
        except Exception as exc:
            self._warn(title, f"Nothing was changed: {exc}")
            return False
        self.device.key_layout = new
        if write and found:
            try:
                self._write_keys(profile)
                self._check_keys(profile, found)
            except Exception as exc:
                self._log(f"Writing the keys for another layout failed: {exc}", logging.WARNING)
                self._back_to_layout(old, serial, profile, found, backup, exc)
                return False
        if undo:
            def back() -> bool:
                if not self._set_key_layout(old, write, undo=False):
                    return False
                if not was_chosen:
                    key_layouts.forget(serial)
                    self._use_macro_layout()
                return True

            self._push_undo(back)
        if not write:
            self._names_follow_keys(found, old, new)
        self._read_after_layout()
        n, name = len(found), LAYOUTS[new].name
        what = "" if not n else (f" {n} shortcut{'s' if n != 1 else ''} " +
                                 (f"written (backup: {backup.name})." if write else "now shown differently."))
        with signs_of(old):  # named as before; left alone, the keys show what is on them now
            lost = [describe_keycode(c) for c in key_layouts.unreliable(profile, new, lambda c: c)] if write else []
        if lost:
            what += f" Not reliable, as that sign has no key of its own there: {', '.join(lost)}."
        self._report(f"Keyboard layout for shortcuts: {name}.{what}", 15000 if lost else 10000)
        return True

    def _names_follow_keys(self, found, old: str, new: str) -> None:
        """The trackball keeps its keys, but they mean something else now: your names for them go along."""
        moved = {e.old: key_layouts.reads_as(e.old, old, new) for e in found}
        layers = {i: {**{kc: n for kc, n in names.items() if kc not in moved},
                      **{moved[kc]: n for kc, n in names.items() if kc in moved}}
                  for i, names in self.layer_action_names.items() if moved.keys() & names.keys()}
        if layers:
            self._save_layer_action_names(layers)
        names = load_action_names(self.store.base_dir)
        new_ones = {moved[kc]: n for kc, n in names.items() if kc in moved and moved[kc] not in names}
        if new_ones:  # the old ones stay: another trackball may use them
            self._save_action_names({**names, **new_ones})

    def _check_keys(self, profile, found) -> None:
        now = self._read_keys()
        wrong = sum(value_at(now, e) != value_at(profile, e) for e in found)
        if wrong:
            raise OSError(f"{wrong} of {len(found)} shortcuts weren't stored")

    def _back_to_layout(self, old: str, serial: str, profile, found, backup, why: Exception) -> None:
        """Writing stopped halfway: the old layout with its keys, or say what is there."""
        self.device.key_layout = old
        steps: Tuple[Callable[[], None], ...] = (
            lambda: key_layouts.put(serial, old), lambda: self._write_keys(profile),
            lambda: self._check_keys(profile, found))
        failed = False
        for step in steps:
            try:
                step()
            except Exception as exc:
                failed = True
                self._log(f"Going back to the old keyboard layout failed: {exc}", logging.WARNING)
        self._read_after_layout()
        text = f"Writing to the trackball failed: {why}\n"
        if failed:
            text += ("Some shortcuts may now be on the wrong keys. Reconnect the trackball, then load the backup "
                     f"{backup.name} from the Profiles page. It holds everything from before.")
        else:
            text += "The layout and the shortcuts are as they were before."
        self._warn("Keyboard Layout Not Changed", text)

    def _read_after_layout(self) -> None:
        self.reconnect_device()
        self._setup_seen = ()  # changed here, not just read (system_offer.py)


__all__ = ["KEEP", "LEAVE", "KeyLayoutBox", "KeyLayoutDialog", "KeyLayoutMixin", "layout_choices"]
