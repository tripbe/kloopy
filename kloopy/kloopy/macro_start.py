"""Macros at the button, gesture or wheel that gets them, in both modes: MainWindow's part.

The macro is written first, then the button, as one Undo step. The windows are in macro_dialogs.py.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Callable, List, Optional, Set, Tuple

from PyQt6.QtWidgets import QInputDialog, QMenu

from . import macro_dialogs as md
from .custom_channel import GESTURE_DIRECTIONS
from .hid_device import HidDeviceError, MockPloopyDevice
from .keycodes import QK_MACRO
from .macros import MacroError, MacroSlot, encode_buffer, macro_title
from .plain_text import QMessageBox
from .qt_util import submenu

TEXT, PROGRAM, STEPS = "text", "program", "steps"
NEW_MACRO = ((TEXT, "Type a text…"), (PROGRAM, "Open a program…"), (STEPS, "Several steps…"))


@dataclass(frozen=True)
class Target:
    """What gets the macro."""

    key: Tuple  # as in _macro_uses
    code: int
    where: str  # "button 3"
    how: str  # "Now press button 3"


class MacroStartMixin:
    # ---- where ---------------------------------------------------------------
    def _on_layer(self, layer: int) -> str:
        return f" on layer {layer}" if len(self.keymap) > 1 else ""

    def _target_for_cell(self, layer: int, col: int) -> Target:
        where = self._basic_cell(col)
        how = f"Now make the gesture: {where}" if self.model.is_gesture_cell(col) else f"Now press {where}"
        return Target(("cell", layer, col), self.keymap[layer][col], where,
                      how + (f", with layer {layer} on" if layer else ""))

    def _macro_target(self) -> Target:
        """What the Assign pane changes now."""
        layer, panel = self.current_layer, self.custom_fw_panel
        if self.gesture_chosen:
            idx = panel.selected_gesture
            if self.model.gesture_cells_col >= 0:
                return self._target_for_cell(layer, self.model.gesture_cells_col + idx)
            where = f"the gesture {GESTURE_DIRECTIONS[idx][2]}"
            return Target(("gesture", idx), panel.gesture_code(), where, f"Now make {where}")
        turn = self.wheel_target()
        if turn != "press":
            side = "right" if self.selected_col == 7 else "left"
            where = f"wheel {self.selected_col + 1}, turning {'↻' if turn == 'cw' else '↺'}"
            return Target(("wheel", layer, side, turn), getattr(panel.cfg.wheels.layers[layer], f"{side}_{turn}"), where,
                          f"Now turn wheel {self.selected_col + 1} {'↻' if turn == 'cw' else '↺'}"
                          + (f", with layer {layer} on" if layer else ""))
        return self._target_for_cell(layer, self.selected_col)

    def _macro_uses(self) -> List[Tuple[Tuple, int, str]]:
        """(key, slot, where) for everything that runs a macro."""
        out = []

        def add(key: Tuple, code: int, where: str) -> None:
            if 0 <= code - QK_MACRO < self._macro_count:
                out.append((key, code - QK_MACRO, where))

        for layer, row in enumerate(self.keymap):
            for col, code in enumerate(row):
                add(("cell", layer, col), code, self._basic_cell(col) + self._on_layer(layer))
        if not self._has_custom_fw:
            return out
        cfg = self.custom_fw_panel.collect_config_from_ui()
        if self.model.gesture_cells_col < 0:
            for i, code in enumerate(cfg.gestures.keycodes):
                add(("gesture", i), code, f"the gesture {GESTURE_DIRECTIONS[i][2]}")
        for layer, wl in enumerate(cfg.wheels.layers):
            for side, number in (("left", 7), ("right", 8)):
                for turn, arrow in (("cw", "↻"), ("ccw", "↺")):
                    add(("wheel", layer, side, turn), getattr(wl, f"{side}_{turn}"),
                        f"wheel {number}, turning {arrow},{self._on_layer(layer)}")
        for i, slot in enumerate(cfg.taphold):
            for code in {slot.tap, slot.hold, slot.double_tap, slot.tap_hold}:
                add(("taphold", i), code, f"tap/hold slot {i}")
        for code in {*cfg.extras.drag_action_keys, cfg.extras.taskswitch_key}:
            add(("drag",), code, "a drag action")
        for code in set(cfg.more.dragact2_keys if cfg.more is not None else ()):
            add(("drag2",), code, "the second drag action")
        for layer, row in enumerate(cfg.long.keys if cfg.long is not None else ()):
            for i, code in enumerate(row):
                add(("long", layer, i), code, f"the long gesture {GESTURE_DIRECTIONS[i][2]}{self._on_layer(layer)}")
        return out

    def _macro_name(self, code: int) -> str:
        """For basic mode: the macro's own name or how it starts; "" if `code` is something else."""
        return self.macro_editor.titles().get(code - QK_MACRO, "")

    def _uses_of_macro(self, index: int) -> List[str]:
        return [where for _key, i, where in self._macro_uses() if i == index]

    # ---- slots ---------------------------------------------------------------
    def _slot_for_new_macro(self) -> Optional[int]:
        """An empty slot nothing runs; if there is none, one the user gives up. None: cancelled."""
        used: Set[int] = {i for _key, i, _where in self._macro_uses()}
        # a change that waits for Save: the trackball still runs the old one
        used |= {code - QK_MACRO for row in self._saved_keymap for code in row}
        slots = self.macro_editor.saved_slots()
        for i, slot in enumerate(slots):
            if not slot.steps and not slot.name and i not in used:
                return i
        spare = [i for i in range(len(slots)) if i not in used]
        if not spare:
            self._warn("No Free Macro", f"All {len(slots)} macros are in use. Give one of their buttons another action first, "
                                        "or change a macro you have with “Edit Macro…”.")
            return None
        names = [f"{i}: {macro_title(i, slots[i])}" for i in spare]
        name, ok = QInputDialog.getItem(
            self, "Replace a Macro", f"All {len(slots)} macros are taken. No button runs these. Which one may be replaced?",
            names, 0, False)
        return spare[names.index(name)] if ok and name in names else None

    def _with_macro(self, index: int, slot: MacroSlot) -> List[MacroSlot]:
        slots = self.macro_editor.saved_slots()
        slots[index] = slot
        return slots

    def _macro_size(self) -> int:
        return self.macro_editor.stored_usage()[1]

    def _macro_problem(self, index: int) -> Callable[[MacroSlot], str]:
        def problem(slot: MacroSlot) -> str:
            size = self._macro_size()
            used = len(encode_buffer([s.steps for s in self._with_macro(index, slot)], 1 << 30))
            return f"Too long: the macros would need {used} bytes, and the trackball has {size}." if used > size else ""
        return problem

    # ---- making and changing one ---------------------------------------------
    def _macros_ready(self) -> bool:
        if self._blocked_in_preview("Making a macro") or not self._macro_count:
            return False
        if self.macro_editor.is_dirty():
            self._warn("Unfinished Macro", "Finish the macro you are editing on the Macros page first (Save Macros or Cancel).")
            return False
        problem = self._back_for_saving()
        if problem:
            self._warn("Not saved on the trackball", problem)
            return False
        try:
            self._need_macros()
        except HidDeviceError as exc:
            self._warn("Macros Not Readable", str(exc))
            return False
        return True

    def _can_try_macros(self) -> bool:
        """Only a real trackball types, and only what is on it."""
        return (bool(self.device.connected) and not isinstance(self.device, MockPloopyDevice) and self._preview is None
                and not self._holding())

    def new_sign_macro(self, sign: str) -> bool:
        """A sign that needs AltGr on the keyboard the trackball's shortcuts are for."""
        return self.new_macro(TEXT, text=sign)

    def new_macro(self, kind: str, target: Optional[Target] = None, text: str = "") -> bool:
        """text: what a macro that types starts with, for the trackball's keyboard layout."""
        if not self._macros_ready():
            return False
        target = target or self._macro_target()
        index = self._slot_for_new_macro()
        if index is None:
            return False
        return self._macro_dialog(kind, target, index, MacroSlot(), text=text)

    def edit_macro(self, target: Optional[Target] = None) -> bool:
        if not self._macros_ready():
            return False
        target = target or self._macro_target()
        index = target.code - QK_MACRO
        if not 0 <= index < self._macro_count:
            return False
        others = [where for key, i, where in self._macro_uses() if i == index and key != target.key]
        note = ""
        if others:
            more = f" and {len(others) - 3} more" if len(others) > 3 else ""
            box = QMessageBox(QMessageBox.Icon.Question, "Used More Than Once",
                              f"This macro is also on: {'; '.join(others[:3])}{more}. Change it everywhere?", parent=self)
            everywhere = box.addButton("Change Everywhere", QMessageBox.ButtonRole.AcceptRole)
            here = box.addButton(f"Only {target.where}", QMessageBox.ButtonRole.ActionRole)
            box.addButton(QMessageBox.StandardButton.Cancel)
            box.exec()
            clicked = box.clickedButton()
            if clicked is here:
                free = self._slot_for_new_macro()
                if free is None:
                    return False
                note = f"This is a copy, only for {target.where}."
                return self._macro_dialog(STEPS, target, free, self.macro_editor.saved_slots()[index], note)
            if clicked is not everywhere:
                return False
            note = "Changes everything that runs this macro."
        return self._macro_dialog(STEPS, target, index, self.macro_editor.saved_slots()[index], note)

    def try_macro(self, target: Optional[Target] = None) -> None:
        target = target or self._macro_target()
        index = target.code - QK_MACRO
        if 0 <= index < self._macro_count and self._can_try_macros() and self._macros_ready():
            self._try_macro(index, target)

    def _macro_dialog(self, kind: str, target: Target, index: int, slot: MacroSlot, note: str = "",
                      text: str = "") -> bool:
        layout, problem, can_try = self.macro_editor.default_layout, self._macro_problem(index), self._can_try_macros()
        if kind == STEPS:
            others = len(encode_buffer([s.steps for s in self._with_macro(index, MacroSlot())], 1 << 30)) - 1
            dlg = md.StepsMacroDialog(f"Macro for {target.where}", slot, self._macro_size() - others, layout, problem,
                                      can_try, note, self)
        else:
            dlg = (md.TextMacroDialog if kind == TEXT else md.ProgramMacroDialog)(
                target.where, self.picker.keyboard.view.layout_key if text else layout, problem, can_try, self)
            if text:
                dlg.edt_text.setPlainText(text)
        try:
            if not dlg.exec() or dlg.slot is None:
                return False
            new, key, try_it = dlg.slot, dlg.layout_key, dlg.try_it
        finally:
            dlg.deleteLater()
        if not self._store_macro(index, new, target):
            return False
        if key != self.macro_editor.default_layout:
            self.macro_editor.default_layout = key
            self.macro_editor.layoutChosen.emit(key)
        if try_it:
            self._try_macro(index, target)
        return True

    def _store_macro(self, index: int, slot: MacroSlot, target: Optional[Target] = None) -> bool:
        """The macro first: a button must not run what the slot held before. One Undo step for both."""
        problem = self._back_for_saving()
        if problem:
            self._warn("Macro Not Saved", problem)
            return False
        self._settle_settings()  # an edit made just before is a step of its own
        old = self.macro_editor.saved_slots()
        outer, self._undo_stack = self._undo_stack, []
        try:
            self._write_macros(self._with_macro(index, slot))
            self._push_undo(lambda: self._restore_macros(old))
            if target is not None and target.code != QK_MACRO + index:
                self._assign_macro(target, QK_MACRO + index)
                self._settle_settings()
            else:
                self._report(f"Saved the macro “{macro_title(index, slot)}”.", 5000)
        except (MacroError, OSError, RuntimeError) as exc:  # HidDeviceError is one of them
            self._warn("Macro Not Saved", str(exc))
            return False
        finally:
            steps, self._undo_stack = self._undo_stack, outer
            if steps:
                self._push_undo(lambda: self._undo_together(steps))
            self.btn_undo.setEnabled(bool(self._undo_stack))
        return True

    def _assign_macro(self, target: Target, code: int) -> None:
        if target.key[0] == "cell":
            self._write_single_keycode(target.key[1], target.key[2], code)
            self.picker.note_recent(code)
        else:
            self._apply_keycode_to_selected(code)

    def _undo_together(self, steps: List) -> bool:
        while steps:
            if not self._undo_step(steps[-1]):
                return False  # what is left stays for the next try
            steps.pop()
        return True

    def _try_macro(self, index: int, target: Target) -> None:
        dlg = md.TryMacroDialog(copy.deepcopy(self.macro_editor.saved_slots()[index]), target.how,
                                lambda slot: self._store_macro(index, slot), self)
        dlg.exec()
        dlg.deleteLater()

    # ---- menus ---------------------------------------------------------------
    def _add_macro_actions(self, menu: QMenu, layer: int, col: int) -> None:
        """In the right-click menu of a button or gesture."""
        if not self._macro_count or self._preview is not None:
            return
        target = self._target_for_cell(layer, col)
        sub = submenu(menu, "Macro")
        if 0 <= target.code - QK_MACRO < self._macro_count:
            sub.addAction("Edit Macro…", lambda: self.edit_macro(target))
            sub.addAction("Try It…", lambda: self.try_macro(target)).setEnabled(self._can_try_macros())
            sub.addSeparator()
        for kind, text in NEW_MACRO:
            sub.addAction(text, lambda k=kind: self.new_macro(k, target))

    def _show_macro_buttons(self) -> None:
        there = bool(self._macro_count) and self._preview is None
        code = self._macro_target().code if there else 0
        for tiles in (self.picker.tiles, self.custom_fw_panel.gest_tiles):
            tiles.set_macros(there)
        self.picker.set_macro_buttons(there, there and 0 <= code - QK_MACRO < self._macro_count, self._can_try_macros())
        self.macro_editor.show_uses()
