"""Converting a setup for another system: MainWindow's part. The logic is in convert_system.py, the window in
convert_dialog.py, the lists in convert_lists.py; the result is shown as a preview (preview_mode.py)."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import List, Optional, Set

from . import convert_system as cs
from .convert_dialog import Choice, ConvertDialog, LayerInfo
from .convert_lists import Item
from .custom_channel import GESTURE_DIRECTIONS
from .flash_settings import changed_parts
from .keyboard_layouts import LAYOUTS, known, typed_slot
from .keycodes import parse_keycode
from .layer_views import layer_short_name
from .macro_presets import LAUNCHERS, system_for_this_computer
from .macros import MacroError
from .way_out import base_layer

TRANSPARENT = 0x0001
TH_PART_NAMES = {"tap": "tap", "hold": "hold", "double_tap": "double tap", "tap_hold": "tap, then hold"}
STATES = {cs.CONVERTED: "converted", cs.UNCHANGED: "unchanged", cs.CHECK: "check"}


@dataclass
class Conversion:
    """What a preview of a converted setup knows about it."""

    choice: Choice
    entries: List[cs.Entry]
    original: object  # the profile before
    result: object
    made: List[object] = field(default_factory=list)  # each entry's place in the preview, before the user's own edits
    ticked: Set[int] = field(default_factory=set)


# ---- an entry's place in a profile ----

def value_at(profile, e: cs.Entry) -> object:
    """The key code, or a macro's steps, at the entry's place; None: there is no such place."""
    cfg = profile.custom_config
    try:
        if e.kind == "macro":
            return copy.deepcopy(profile.macros[e.index].steps)
        if e.kind == "button" or e.kind == "gesture" and e.layer >= 0:
            return profile.keymap[e.layer][e.index]
        if e.kind == "gesture":
            return cfg.gestures.keycodes[e.index]
        if e.kind == "long":
            return cfg.long.keys[e.layer][e.index]
        if e.kind == "wheel":
            return getattr(cfg.wheels.layers[e.layer], e.part)
        if e.kind == "taphold":
            return getattr(cfg.taphold[e.index], e.part)
        return getattr(cfg.extras if e.part == "drag_action_keys" else cfg.more, e.part)[e.index]
    except (AttributeError, IndexError, TypeError):
        return None


def put_at(profile, e: cs.Entry, value) -> None:
    """The other way round, in place. The place must be there."""
    cfg = profile.custom_config
    if e.kind == "macro":
        profile.macros[e.index] = replace(profile.macros[e.index], steps=value)
    elif e.kind == "button" or e.kind == "gesture" and e.layer >= 0:
        profile.keymap[e.layer][e.index] = value
    elif e.kind == "gesture":
        cfg.gestures.keycodes[e.index] = value
    elif e.kind == "long":
        cfg.long.keys[e.layer][e.index] = value
    elif e.kind == "wheel":
        setattr(cfg.wheels.layers[e.layer], e.part, value)
    elif e.kind == "taphold":
        cfg.taphold[e.index] = replace(cfg.taphold[e.index], **{e.part: value})
    else:
        getattr(cfg.extras if e.part == "drag_action_keys" else cfg.more, e.part)[e.index] = value


# ---- in words ----

def place_text(model, e: cs.Entry, choice: Choice) -> str:
    on = f" on layer {e.layer}" if e.layer > 0 and choice.layer is None else ""
    if e.kind == "button":
        return f"Button {e.index + 1}{on}"
    if e.kind == "gesture":
        direction = e.index - model.gesture_cells_col if e.layer >= 0 else e.index
        return f"Gesture {GESTURE_DIRECTIONS[direction][2]}{on}"
    if e.kind == "long":
        return f"Long gesture {GESTURE_DIRECTIONS[e.index][2]}{on}"
    if e.kind == "wheel":
        return f"Wheel {7 + e.index} {'↺' if e.part.endswith('ccw') else '↻'}{on}"
    if e.kind == "taphold":
        return f"Tap / Hold slot {e.index + 1}, {TH_PART_NAMES[e.part]}"
    if e.kind == "macro":
        return f"Macro {e.index}" + (f" “{e.name}”" if e.name else "")
    second = "Second drag action" if e.part == "dragact2_keys" else "Drag action"
    return f"{second}, direction {e.index + 1}"


def reason_text(e: cs.Entry, target: str) -> str:
    if e.reason == cs.PROGRAM:
        keys = cs.key_text(parse_keycode(LAUNCHERS[target][1]), target)
        return f"It is now started with {keys}. Is the program called the same there?"
    if e.reason == cs.SEVERAL:
        return f"There is more than one match on {target}."
    if e.reason == cs.NO_SLOT:
        return "There is no free slot for a converted copy, so it stays as it was."
    if e.reason == cs.OWN_SHORTCUT:
        return f"Probably a program's own shortcut, which may differ on {target}."
    return f"Kloopy knows no exact match on {target}" + (". This comes close:" if len(e.choices) == 1 else ".")


def item_of(model, e: cs.Entry, choice: Choice) -> Item:
    where, old, new = place_text(model, e, choice), e.old_text, e.new_text
    if e.program and e.status == cs.CHECK:
        old, new = f"opens “{e.program}”", ""
    elif e.status == cs.CHECK:
        new = ""  # it keeps what it had
    elif e.status == cs.CONVERTED and e.kind != "macro" and e.old == e.new:  # Task Switch
        new = f"holds {'Cmd' if choice.new == cs.MACOS else 'Alt'}"
    elif e.status == cs.CONVERTED and old == new:  # a macro shows its name
        old, new = "shortcuts", f"those of {choice.new}"
    return Item(STATES[e.status], where, old, new, reason_text(e, choice.new) if e.status == cs.CHECK else "",
                e.choices if e.status == cs.CHECK else (), e.program if e.status == cs.CHECK else "",
                choice.new == system_for_this_computer())


def typing_note(profile) -> str:
    """Which keyboard the macros with text are for: that doesn't change with the system."""
    names = []
    for slot in profile.macros or []:
        if any(s.kind == "text" for s in typed_slot(slot).steps):
            name = LAYOUTS[known(slot.layout)].name
            if name not in names:
                names.append(name)
    if not names:
        return ""
    return f"Text in macros stays made for this keyboard layout: {', '.join(names)}. The other computer needs the same one."


class ConvertMixin:
    # ---- asking ----
    def convert_from_trackball(self, layer: Optional[int] = None) -> bool:
        """The setup in the window. layer: start with this layer alone."""
        if (self._blocked_in_preview("Converting") or self._blocked_by_flash("Converting")
                or not self._confirm_unsaved("converting")):
            return False
        profile = self._snapshot().profile
        profile.kde_mouse = None  # those belong to this computer
        return self._convert(profile, "Your setup", "On the trackball now", Path("converted.json"), layer)

    def convert_saved_profile(self, path: Path) -> bool:
        if self._blocked_in_preview("Converting") or self._blocked_by_flash("Converting"):
            return False
        try:
            profile = self.profile_store.load_profile(path, expected_model=self.model)
        except Exception as exc:
            self._warn("Failed to Load Profile", str(exc))
            return False
        if profile.device != self.model.model_id:
            self._warn("Another Trackball", f"“{profile.name}” is for the {profile.model.name}. Choose that trackball first.")
            return False
        if profile.layer_indices is not None:
            self._warn("Only Some Layers", f"“{profile.name}” holds single layers, not a whole setup. Put it on the trackball "
                                           "first, then use File › Convert for Another System….")
            return False
        profile.kde_mouse = None
        return self._convert(profile, profile.name, f"Profile “{profile.name}”", path, None)

    def _convert(self, profile, name: str, title: str, path: Path, layer: Optional[int]) -> bool:
        fixed = self._fixed_layers() | {base_layer(profile.model, profile.custom_config)}
        layers = [LayerInfo(i, layer_short_name(i, profile.layer_names[i]) if i < len(profile.layer_names) else f"Layer {i}",
                            sum(1 for c in row if c != TRANSPARENT), i in fixed) for i, row in enumerate(profile.keymap)]
        dlg = ConvertDialog(title, layers, system_for_this_computer(), layer, profile.model.gesture_cells_col >= 0, self)
        try:
            choice = dlg.choice if dlg.exec() else None
        finally:
            dlg.deleteLater()
        return choice is not None and self.show_converted(profile, name, path, choice)

    def show_converted(self, profile, name: str, path: Path, choice: Choice) -> bool:
        """Convert and open the preview. Nothing is written to the trackball."""
        if choice.layer is None:
            res = cs.convert_setup(profile, choice.old, choice.new)
        else:
            res = cs.convert_layer(profile, choice.layer, choice.into, choice.old, choice.new)
            names = res.profile.layer_names
            if choice.into < len(names):
                short = layer_short_name(choice.layer, names[choice.layer])
                names[choice.into] = f"L{choice.into}: {short} ({choice.new})"
            name = f"{name}, layer {choice.layer}"
        res.profile.name = f"{name}, converted from {choice.old} to {choice.new}"
        return self.open_preview(res.profile, path, conversion=Conversion(choice, res.entries, profile, res.profile))

    # ---- the lists ----
    def _conversion(self) -> Optional[Conversion]:
        return self._preview.conversion if self._preview is not None else None

    def _mark_conversion_made(self) -> None:
        conv = self._conversion()
        if conv is not None:
            now = self._snapshot().profile
            conv.made = [value_at(now, e) for e in conv.entries]

    def _left_to_check(self, conv: Conversion, profile) -> Set[int]:
        return {i for i, e in enumerate(conv.entries) if e.status == cs.CHECK and i not in conv.ticked
                and conv.made[i] is not None and value_at(profile, e) == conv.made[i]}

    def _show_conversion(self, conv: Conversion, now) -> None:
        """now: the preview's snapshot."""
        if len(conv.made) != len(conv.entries):
            return  # the preview is still being filled
        items, mine = [], 0
        for i, e in enumerate(conv.entries):
            if conv.made[i] is None:  # no such place on this trackball
                continue
            if value_at(now.profile, e) == conv.made[i]:
                items.append((i, item_of(self.model, e, conv.choice)))
            else:
                mine += 1
        self.changes_page.show_converted(items, conv.ticked, self._also_changed(conv, now), self.ui_mode == "expert",
                                         mine, typing_note(now.profile))

    def _also_changed(self, conv: Conversion, now) -> str:
        """What differs from the trackball apart from the converted actions."""
        from .preview_mode import compare

        base = self._preview.baseline
        rest = copy.deepcopy(now)
        for e, made in zip(conv.entries, conv.made):
            old = value_at(conv.original, e)
            if e.kind == "macro" and made is not None and old is not None:
                rest.profile.macros[e.index] = copy.deepcopy(conv.original.macros[e.index])  # a copy's name, too
            elif made is not None and old is not None:
                put_at(rest.profile, e, copy.deepcopy(old))
        cfg, was, done = (p.custom_config for p in (rest.profile, conv.original, conv.result))
        if cfg and was and done and cfg.extras.taskswitch_mods == done.extras.taskswitch_mods:
            cfg.extras.taskswitch_mods = was.extras.taskswitch_mods
        ch = compare(base, rest)
        parts = [f"layer {i}" for i in sorted(ch.layers - {conv.choice.into})]
        if ch.macros:
            parts.append("macros")
        if ch.settings:
            parts.append(changed_parts(base.profile.custom_config, cfg) or "settings")
        return ", ".join(parts)

    def _show_check_marks(self, now, shown: bool) -> None:
        """The "?" on buttons and directions of the layer in the picture."""
        cols: Set[int] = set()
        directions: Set[int] = set()
        conv = self._conversion()
        if conv is not None and conv.made and shown and now is not None:
            for i in self._left_to_check(conv, now.profile):
                e = conv.entries[i]
                if e.kind == "gesture" and e.layer in (-1, self.current_layer):
                    directions.add(e.index - (self.model.gesture_cells_col if e.layer >= 0 else 0))
                    if e.layer >= 0:
                        cols.add(e.index)
                elif e.kind == "button" and e.layer == self.current_layer:
                    cols.add(e.index)
                elif e.kind == "wheel" and e.layer == self.current_layer:
                    cols.add(6 + e.index)
        self.canvas.set_check_cols(cols)
        self.custom_fw_panel.compass.set_check(directions)
        self.custom_fw_panel.side_compass.set_check(directions)

    # ---- what the lists do ----
    def _connect_conversion(self) -> None:
        lists = self.changes_page.lists
        lists.placeClicked.connect(self._show_converted_place)
        lists.chosen.connect(self._choose_match)
        lists.programNamed.connect(self._name_program)
        lists.ticked.connect(self._tick_converted)

    def _tick_converted(self, number: int, on: bool) -> None:
        conv = self._conversion()
        if conv is not None:
            (conv.ticked.add if on else conv.ticked.discard)(number)
            self._refresh_canvas_and_summary()

    def _show_converted_place(self, number: int) -> None:
        """Open the page where this action is changed."""
        conv = self._conversion()
        if conv is None:
            return
        e, first = conv.entries[number], self.model.gesture_cells_col
        if e.layer >= 0 and e.layer != self.current_layer:
            self.layer_combo.setCurrentIndex(e.layer)
        if e.kind == "gesture":
            self._show_gesture(e.index - first if e.layer >= 0 else e.index)
        elif e.kind == "wheel":
            self._on_overview_wheel(e.layer, e.index)
            if self._has_custom_fw:
                self.wheel_target_buttons["ccw" if e.part.endswith("ccw") else "cw"].setChecked(True)
        elif e.kind == "button":
            self.selected_col = e.index
            if "press" in self.wheel_target_buttons:
                self.wheel_target_buttons["press"].setChecked(True)
            self.show_page("buttons")
        elif e.kind == "macro" and self.show_page("macros"):
            self.macro_editor.select_slot(e.index)
        elif e.kind == "taphold" and self.show_page("taphold"):
            self.custom_fw_panel.show_taphold_slot(e.index)
        elif e.kind == "drag" and self.show_page("pointer"):
            pass
        else:
            self._report("This is set up in Expert mode.", 5000)
        self._refresh_canvas_and_summary()

    def _choose_match(self, number: int, code: int) -> None:
        """One click on a match: the preview gets it, as one Undo step."""
        conv = self._conversion()
        if conv is None:
            return
        e = conv.entries[number]
        self._settle_settings()  # an edit made just before is a step of its own
        if value_at(self._snapshot().profile, e) == code:  # it may stay as it is
            self._tick_converted(number, True)
            return
        if e.kind == "button" or e.kind == "gesture" and e.layer >= 0:
            self._write_single_keycode(e.layer, e.index, code)
            return
        panel = self.custom_fw_panel
        holder = replace(self._snapshot().profile, custom_config=panel.collect_config_from_ui())
        put_at(holder, e, code)
        panel.show_config(holder.custom_config)
        if e.kind == "taphold":
            self._save_taphold()
        else:
            self._settle_settings()
        self._refresh_canvas_and_summary()

    def _name_program(self, number: int, name: str) -> None:
        conv = self._conversion()
        if conv is None:
            return
        index = conv.entries[number].index
        old = self.macro_editor.saved_slots()
        if self.macro_editor.is_dirty():
            self._warn("Unfinished Macro", "Finish the macro you are editing on the Macros page first (Save Macros or Cancel).")
            return
        try:
            slots = copy.deepcopy(old)
            slots[index] = cs.with_program(slots[index], name)
            if slots[index].steps == old[index].steps:  # the same name there
                self._tick_converted(number, True)
                return
            self._write_macros(slots)
        except (MacroError, ValueError, OSError, RuntimeError) as exc:
            self._warn("Program Not Changed", str(exc))
            return
        self._push_undo(lambda: self._restore_macros(old))
        self._refresh_canvas_and_summary()
