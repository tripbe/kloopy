"""How changes reach the trackball: at once (with Undo), or when the user clicks Save.

The user chooses on the Settings page. Either way there is one path per kind of change:

* buttons and gestures go through MainWindow._write_single_keycode / _write_full_keymap;
* the firmware's settings are edited on their pages and picked up by
  _settings_tick() once they have been left alone for a moment;
* macros and tap/hold slots are drafts until their own Save button, in both modes: half a macro
  must not land on the trackball.

Actions that ask first (importing, moving layers, switching profiles) write when confirmed.
Names and this computer's mouse settings aren't on the trackball; they are stored directly.
"""

from __future__ import annotations

import copy
from typing import Any, Dict, List

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
)

from .plain_text import QMessageBox
from .custom_channel import CustomFwConfig
from .reconnect import REOPENED, overlay

AT_ONCE = "at_once"
ON_SAVE = "on_save"

TICK_MS = 500
TYPING_TICKS = 3  # a half-typed number should not be stored

PART_NAMES = {
    "wheels": "scroll wheels",
    "gestures": "gestures",
    "leds": "LED ring",
    "hardware": "pointer and drag scroll",
    "extras": "drag scroll and drag actions",
    "more": "second drag action, pauses and gesture layers",
    "long": "long flicks",
    "taphold": "tap/hold slots",
    "midi": "MIDI controls",
}
DRAFTS = ("taphold", "midi")  # written with their own button, like the macros


def _drafts_of(snapshot) -> Dict[str, Any]:
    return {p: snapshot[p] for p in DRAFTS if p in snapshot}


def part_names(parts) -> List[str]:
    return [name for part, name in PART_NAMES.items() if part in parts]


# single numbers and switches, named as on their page
VALUE_NAMES = {
    "accel_enabled": "Acceleration", "accel_takeoff": "Takeoff", "accel_growth": "Growth rate",
    "accel_offset": "Offset", "accel_limit": "Minimum factor", "sniper_dpi": "Sniper DPI",
    "sensor_angle_deg": "Sensor rotation angle", "drag_scroll_div_v": "Scroll divisor",
    "drag_scroll_div_h": "Sideways divisor", "drag_scroll_invert_v": "Invert vertical drag scroll",
    "drag_scroll_invert_h": "Invert horizontal drag scroll", "drag_scroll_vertical_only": "Vertical only",
    "straighten_pct": "Straightening", "vert_speed_div": "Vertical scroll divisor",
    "horiz_speed_div": "Horizontal scroll divisor", "deadzone": "Resting deadzone", "brightness": "LED brightness",
    "vertical_pct": "Vertical speed", "accel_smooth_ms": "Averaging",
    "button_ends_gestures": "Any button ends “Gestures on / off”",
}


def what_changed(old: Dict[str, Any], new: Dict[str, Any]) -> str:
    """One or two single values with what they were ("Takeoff 2.0 → 1.6"); otherwise the parts they are in."""
    def show(value) -> str:
        return ("on" if value else "off") if isinstance(value, bool) else str(value)

    found = [(key, old[p].get(key), value) for p in old if isinstance(old[p], dict) and isinstance(new[p], dict)
             for key, value in new[p].items() if value != old[p].get(key)]
    if all(isinstance(old[p], dict) for p in old) and 0 < len(found) <= 2 and all(k in VALUE_NAMES for k, _a, _b in found):
        return ", ".join(f"{VALUE_NAMES[k]} {show(a)} → {show(b)}" for k, a, b in found)
    return ", ".join(part_names(old))


class PendingBar(QFrame):
    """The bar with changes that wait for Save."""

    saveRequested = pyqtSignal()
    discardRequested = pyqtSignal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("pendingBar")
        self.setStyleSheet(
            "#pendingBar { background: #fdf3dc; border: 1px solid #b8860b; border-radius: 6px; }"
            "#pendingBar QLabel { color: #1f2328; }")
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 6, 10, 6)
        self.lbl = QLabel()
        self.lbl.setWordWrap(True)
        self.lbl.setTextFormat(Qt.TextFormat.PlainText)
        row.addWidget(self.lbl, stretch=1)
        self.btn_discard = QPushButton("Discard")
        self.btn_discard.clicked.connect(self.discardRequested.emit)
        self.btn_save = QPushButton("Save on trackball")
        self.btn_save.setStyleSheet("font-weight: bold;")
        self.btn_save.clicked.connect(self.saveRequested.emit)
        row.addWidget(self.btn_discard)
        row.addWidget(self.btn_save)
        self.hide()

    def show_items(self, items: List[str]) -> None:
        n = len(items)
        self.lbl.setText(f"{n} change{'s' if n != 1 else ''} not on the trackball yet: {', '.join(items)}")
        self.setVisible(bool(items))


class SavingMixin:
    """Saving, waiting changes and undo of settings for MainWindow."""

    saving_mode: str = AT_ONCE
    _saved_keymap: List[List[int]] = []
    _settings_seen: Any = None
    _settings_steady: int = 0
    _settings_failed: Any = None

    def _load_saving_mode(self) -> None:
        if self.profile_store.load_ui_state().get("saving") == ON_SAVE:
            self.saving_mode = ON_SAVE

    def set_saving_mode(self, mode: str) -> bool:
        """False when the user cancelled because changes are waiting."""
        if mode == self.saving_mode:
            return True
        if self._blocked_in_preview("Changing how changes are saved"):
            return False
        if not self._confirm_unsaved("changing how changes are saved"):
            return False
        self.saving_mode = mode
        self.profile_store.update_ui_state(saving=mode)
        self._update_pending_bar()
        return True

    def _build_pending_bar(self) -> PendingBar:
        bar = self.pending_bar = PendingBar()
        bar.saveRequested.connect(self.save_pending)
        bar.discardRequested.connect(self.discard_pending)
        return bar

    # ---- what is waiting ---------------------------------------------------
    def _holding(self) -> bool:
        """Changes wait for Save. A preview runs on a copy and has its own way to the trackball."""
        return self.saving_mode == ON_SAVE and self._preview is None

    def _pending_cells(self) -> List[tuple]:
        if not self._holding():
            return []
        return [(li, ci) for li, (now, was) in enumerate(zip(self.keymap, self._saved_keymap))
                for ci, (a, b) in enumerate(zip(now, was)) if a != b]

    def _pending_parts(self) -> List[str]:
        """Settings that aren't stored yet, without the tap/hold drafts."""
        return [p for p in self.custom_fw_panel.dirty_parts() if p not in DRAFTS]

    def pending_items(self) -> List[str]:
        """What waits for Save, in words."""
        if not self._holding():
            return []
        items = []
        layers: Dict[int, List[int]] = {}
        for li, ci in self._pending_cells():
            layers.setdefault(li, []).append(ci)
        for li, cols in layers.items():
            if len(cols) > 3:
                items.append(f"{len(cols)} buttons on layer {li}")
            else:
                items += [f"{self._cell_name(c)} on layer {li}" for c in cols]
        return items + part_names(self._pending_parts())

    def _drafts(self) -> List[str]:
        out = part_names([p for p in self.custom_fw_panel.dirty_parts() if p in DRAFTS])
        if self.macro_editor.is_dirty():
            out.append("macros")
        return out

    def _update_pending_bar(self) -> None:
        items = self.pending_items()
        self.pending_bar.show_items(items)
        self.custom_fw_panel.show_midi_waiting(bool(items))  # "Save Controls" writes them, too

    # ---- settings ----------------------------------------------------------
    def _settings_tick(self) -> None:
        """Take over settings once they were left alone: not while a slider is dragged, a
        number is typed or a window such as the colour chooser is open."""
        if QApplication.activeModalWidget() is not None \
                or QApplication.mouseButtons() != Qt.MouseButton.NoButton:
            self._settings_steady = 0
            return
        self._reconnect_tick()
        panel = self.custom_fw_panel
        if panel.client is not None:
            now = panel.ui_snapshot()
            if now != self._settings_seen:
                self._settings_seen, self._settings_steady = now, 0
            else:
                self._settings_steady += 1
                typing = isinstance(QApplication.focusWidget(), (QLineEdit, QAbstractSpinBox))
                if self._settings_steady >= (TYPING_TICKS if typing else 1) and now != self._settings_failed:
                    self._settle_settings()
        self._update_pending_bar()

    def _settle_settings(self) -> bool:
        """One undo step for the edited settings; at once also stores them. False: not stored."""
        panel = self.custom_fw_panel
        if panel.client is None:
            return True
        now, base = panel.ui_snapshot(), panel.undo_base
        parts = [p for p in now if p not in DRAFTS and now[p] != base.get(p)]
        if not parts:
            return True
        old = {p: base[p] for p in parts}  # before store() moves the base
        if not self._holding():
            try:
                panel.store(parts)
            except Exception as exc:  # unplugged: say it once, try again after the next change
                self._settings_failed = now
                self._report(f"Not saved on the trackball: {exc}", 10000)
                return False
            self._report(f"Saved: {what_changed(old, now)}.", 4000)
            # with what the trackball's own buttons had changed; Undo leaves that alone
            stored = panel.ui_snapshot()
            old, now = {p: overlay(now[p], old[p], stored[p]) for p in parts}, stored
        self._settings_failed = None
        panel.undo_base = {**now, **_drafts_of(base)}
        self._push_undo(lambda: self._restore_settings(old))
        self._update_pending_bar()
        return True

    def _restore_settings(self, old: Dict[str, Any]) -> bool:
        """Undo for settings: only the parts that step changed."""
        panel = self.custom_fw_panel
        if panel.client is None:
            self._report("These settings can't be put back: the trackball isn't there.", 6000)
            return False
        before, base = panel.ui_snapshot(), panel.undo_base
        panel.show_config(CustomFwConfig.from_dict({**before, **copy.deepcopy(old)}))
        panel.undo_base = {**panel.ui_snapshot(), **_drafts_of(panel.undo_base)}
        if not self._holding() or any(p in DRAFTS for p in old):
            try:
                panel.store([p for p in panel.dirty_parts() if p in old])
            except Exception as exc:
                panel.show_config(CustomFwConfig.from_dict(before))  # those are still on the trackball
                panel.undo_base = base
                self._warn("Not saved on the trackball", str(exc))
                return False
        self._refresh_canvas_and_summary()
        self._report(f"Reverted: {', '.join(part_names(old))}.", 5000)
        return True

    def _on_settings_reset(self, old: Dict[str, Any]) -> None:
        """All settings were set to defaults and stored, after asking."""
        self._push_undo(lambda: self._restore_settings(old))
        self._refresh_canvas_and_summary()

    def _save_taphold(self) -> bool:
        """"Save Slots" on the Tap / Hold page."""
        return self._save_draft("taphold", "Saved the tap/hold slots.")

    def _save_midi(self) -> bool:
        """"Save Controls" on the MIDI controls page."""
        return self._save_draft("midi", "Saved the MIDI controls.")

    def _save_midi_page(self) -> bool:
        """The button itself: the controls first, then all that waits for "Save on trackball" (the wheels, the
        ball and the buttons that use them), so that one click leaves nothing half done."""
        if not self._save_midi():
            return False
        self._settle_settings()
        return self.save_pending() if self.pending_items() else True

    def _save_draft(self, part: str, said: str) -> bool:
        panel = self.custom_fw_panel
        if part not in panel.dirty_parts():
            return True
        old = {part: panel.saved_part(part)}
        try:
            panel.store([part])
        except Exception as exc:
            self._warn("Not saved on the trackball", str(exc))
            return False
        self._push_undo(lambda: self._restore_settings(old))
        self._refresh_canvas_and_summary()
        self._report(said, 4000)
        return True

    def _on_macros_replaced(self, old) -> None:
        self._push_undo(lambda: self._restore_macros(old))

    def _restore_macros(self, old) -> bool:
        if self.macro_editor.is_dirty():
            self._report("Finish the macro you are editing first (Save Macros or Cancel).", 6000)
            return False
        try:
            self._write_macros(copy.deepcopy(old))
        except Exception as exc:
            self._warn("Macros not saved", str(exc))
            return False
        self._report("Reverted the macros.", 5000)
        return True

    # ---- Save, Discard, and the question ------------------------------------
    def save_pending(self, drafts: bool = False) -> bool:
        """Write everything that waits; with drafts also unfinished macros and slots."""
        problem = self._back_for_saving()
        if problem:
            self._warn("Not saved on the trackball", problem)
            return False
        self._settle_settings()
        try:
            try:
                self._write_pending()
            except Exception:  # the cable was out, and this was the first try since
                if not self._lost_trackball() or self._reopen() != REOPENED:
                    raise
                self._write_pending()
        except Exception as exc:
            self._warn("Not saved on the trackball", f"{exc}\nWhat wasn't written still waits here.")
            self._update_pending_bar()
            return False
        ok = True
        if drafts:
            ok = self._save_taphold()
            ok = self._save_midi() and ok
            if self.macro_editor.is_dirty():
                ok = self.macro_editor.save_to_device() and ok
        self._refresh_canvas_and_summary()
        if ok:
            self._report("Saved on the trackball.", 5000)
        return ok

    def _write_pending(self) -> None:
        for li, ci in self._pending_cells():
            self.device.set_keycode(li, ci, self.keymap[li][ci])
            self._saved_keymap[li][ci] = self.keymap[li][ci]
        parts = self._pending_parts()
        if parts:
            self.custom_fw_panel.store(parts)

    def discard_pending(self, drafts: bool = False) -> None:
        """Back to what is on the trackball. Undo brings the waiting changes back."""
        panel = self.custom_fw_panel
        self._settle_settings()
        parts = self._pending_parts()
        if self._pending_cells() or parts:
            keymap = [list(r) for r in self.keymap]
            now = panel.ui_snapshot() if parts else {}
            settings = {p: now[p] for p in parts}

            def bring_back() -> bool:
                self._write_full_keymap(keymap, record_undo=False, hold=True, status_msg="The changes wait again.")
                return self._restore_settings(settings) if settings else True

            self._push_undo(bring_back)
            if self._pending_cells():
                self.keymap = [list(r) for r in self._saved_keymap]
        panel.discard_changes(parts + (list(DRAFTS) if drafts else []))
        if drafts:
            self.macro_editor.revert()
        self._refresh_canvas_and_summary()
        self._report("Discarded; the trackball is unchanged.", 5000)

    def _confirm_unsaved(self, what: str) -> bool:
        """Before `what`: nothing may be left waiting. Asks only if something is. True: go on."""
        self._settle_settings()
        self.macro_editor.recorder.stop()  # what was recorded so far counts as unsaved too
        items = (self.pending_items() or part_names(self._pending_parts())) + self._drafts()
        if not items:
            return True
        ans = QMessageBox.question(
            self, "Changes not on the trackball",
            f"Not on the trackball yet: {', '.join(items)}.\nSave before {what}?",
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )
        if ans == QMessageBox.StandardButton.Save:
            return self.save_pending(drafts=True)
        if ans != QMessageBox.StandardButton.Discard:
            return False
        self.discard_pending(drafts=True)
        return True
