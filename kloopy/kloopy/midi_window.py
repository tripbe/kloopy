"""The MIDI controls in the main window: their names wherever a key is shown, where they are used, putting
them on wheels, buttons and gestures, and what a removed one leaves behind (page: panel_midi.py).

The names are kept for this trackball in midi_names.json, like the names of its macros and layers; they go
into no log and no report."""

from __future__ import annotations

from typing import Callable, List, Optional, Tuple

from PyQt6.QtGui import QCursor
from PyQt6.QtWidgets import QMenu

from . import keycodes, midi_controls
from .custom_channel import (
    GESTURE_DIRECTIONS, WHEEL_MODE_CUSTOM_KEYS, WHEEL_MODE_HORIZ_SCROLL, WHEEL_MODE_INHERIT, WHEEL_MODE_VERT_SCROLL,
)
from .macros import MacroNames
from .midi_controls import KNOB, MIDI_NAMES_FILE, NOTHING, MidiControls, key_labels  # noqa: F401  (the guide uses them too)
from .panel_midi import dragging_control
from .picker import MIDI_CATEGORY
from .plain_text import QMessageBox

Use = Tuple[Tuple, int, str]  # (where as a key, keycode, where in words)


DRAG_ACTION_KEYS = (0x7E4B, 0x7E5F)  # held, on / off


class MidiWindowMixin:
    """For MainWindow."""

    ask_midi_direction: Optional[Callable[[str], Optional[bool]]] = None  # tests answer here: True = down
    _midi_ball_shown = None  # what the Assign pane last heard about the ball

    def _build_midi(self) -> None:
        panel = self.custom_fw_panel
        self.midi_names_store = MacroNames(self.store.base_dir, MIDI_NAMES_FILE)
        panel.midi_names = lambda: self.midi_names_store.get(self.model.model_id, self._names_of)
        panel.store_midi_names = lambda names: self.midi_names_store.set(self.model.model_id, names, self._names_of)
        panel.midi_used = self._uses_of_midi
        panel.midi_key_for = lambda code: self._midi_key_for(code, "this gesture")
        panel.midiDone.connect(self._save_midi_page)
        panel.midiEdited.connect(self._on_midi_edited)
        panel.midiUseRequested.connect(self._use_midi)
        panel.midiRemoveRequested.connect(self._remove_midi)
        panel.midiTurnRequested.connect(self._turn_midi)
        panel.midiBallButtonRequested.connect(self._choose_ball_button)
        panel.midiMonitorRequested.connect(self._open_midi_monitor)
        panel.midi_ball_starts = self._midi_ball_starts
        # a button may have got a control on another page meanwhile
        self.right_tabs.currentChanged.connect(lambda _i: self.page == "midi" and (panel.refresh_midi(), self._show_midi_layer()))
        panel.midi_dead = lambda: list(dict.fromkeys(w.strip().rstrip(",") for _k, _c, w in self._dead_midi_uses()))
        panel.midiClearRequested.connect(self._clear_dead_midi)
        panel.midiViewChanged = self._show_midi_layer
        self._build_midi_layer()

    def _midi_controls(self) -> Optional[MidiControls]:
        """The controls as the page shows them; None without such firmware."""
        panel = self.custom_fw_panel
        if not self._has_custom_fw or panel.client is None or not panel.client.has_midi:
            return None
        return panel.cfg.midi

    def _show_midi_names(self) -> None:
        controls = self._midi_controls()
        keys = self.custom_fw_panel.cfg.extras.drag_action_keys if controls is not None else ()
        # while the ball sends MIDI, its two keys are "MIDI ball …" wherever a key is shown, else "Drag Action"
        keycodes.set_midi_labels({**key_labels(controls), **midi_controls.ball_labels(keys, controls)}
                                 if controls is not None else {})
        ball = (midi_controls.ball_turns(keys, controls), [c and (c.kind, c.name) for c in controls.slots]) \
            if controls is not None else None
        if ball != self._midi_ball_shown:  # the Assign pane's entries say what the ball turns
            self._midi_ball_shown = ball
            self._update_picker_context()
        if self.page == "midi" and controls is not None:
            self.custom_fw_panel._show_midi_use()  # a button may just have got one

    def _midi_key_words(self, key_name: str) -> str:
        """A MIDI key's label with the control's name, from the key's own name ("PKC_MIDI_1_UP"); for the status bar."""
        code = next((c for c in self._midi_key_codes() if keycodes.format_keycode(c) == key_name), None)
        return keycodes.describe_keycode(code) if code is not None else key_name

    @staticmethod
    def _midi_key_codes() -> range:
        return range(midi_controls.FIRST_KEY, midi_controls.BALL_SCROLL)

    def _on_midi_edited(self) -> None:
        self._update_picker_context()
        self._refresh_canvas_and_summary()

    def _midi_name(self, index: int) -> str:
        controls = self._midi_controls()
        control = controls.slots[index] if controls is not None else None
        return (control.name if control is not None else "") or f"MIDI {index + 1}"

    # ---- where they are used -------------------------------------------------
    def _midi_uses(self) -> List[Use]:
        """Everything that sends a MIDI control, as the window shows it now."""
        out: List[Use] = []

        def add(key: Tuple, code: int, where: str) -> None:
            if midi_controls.is_key(code):
                out.append((key, code, where))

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
                if getattr(wl, f"{side}_mode") != WHEEL_MODE_CUSTOM_KEYS:
                    continue
                for turn, arrow in (("cw", "↻"), ("ccw", "↺")):
                    add(("wheel", layer, side, turn), getattr(wl, f"{side}_{turn}"),
                        f"wheel {number}, turning {arrow},{self._on_layer(layer)}")
        for i, slot in enumerate(cfg.taphold):
            for part in ("tap", "hold", "double_tap", "tap_hold"):
                add(("taphold", i, part), getattr(slot, part), f"tap/hold slot {i + 1}")
        for i, code in enumerate(cfg.extras.drag_action_keys):
            add(("drag", i), code, f"the ball, rolled {('up', 'down', 'left', 'right')[i % 4]}")
        for i, code in enumerate(cfg.more.dragact2_keys if cfg.more is not None else ()):
            add(("drag2", i), code, "the second drag action")
        for layer, row in enumerate(cfg.long.keys if cfg.long is not None else ()):
            for i, code in enumerate(row):
                add(("long", layer, i), code, f"the long gesture {GESTURE_DIRECTIONS[i][2]}{self._on_layer(layer)}")
        return out

    def _uses_of_midi(self, index: int) -> List[str]:
        """In words, with the direction for a knob: "wheel 7, turning ↻, on layer 0 (▲)"."""
        out = []
        for _key, code, where in self._midi_uses():
            i, down = midi_controls.control_of_key(code)
            if i == index:
                knob = self._midi_controls() is not None and getattr(self._midi_controls().slots[i], "kind", "") == KNOB
                sign = f" ({midi_controls.DOWN_SIGN if down else midi_controls.UP_SIGN})" if knob else ""
                out.append(where.strip().rstrip(",") + sign)
        return list(dict.fromkeys(out))

    def _dead_midi_uses(self) -> List[Use]:
        """Keys that point to no control, or to the side of a note that it doesn't have: they do nothing."""
        controls = self._midi_controls()
        if controls is None:
            return []
        return [u for u in self._midi_uses()
                if u[1] not in midi_controls.keys_of(midi_controls.control_of_key(u[1])[0],
                                                     controls.slots[midi_controls.control_of_key(u[1])[0]])]

    # ---- putting one somewhere -------------------------------------------------
    def _midi_key_for(self, code: int, what: str = "", whole: Optional[bool] = None) -> Optional[int]:
        """A knob has two keys. Dragged as a whole from the page's list onto one button or gesture, ask which
        way that one turns it. Returns the key to use, None when cancelled; any other code comes back as it is."""
        controls = self._midi_controls()
        found = midi_controls.control_of_key(code)
        whole = dragging_control() if whole is None else whole
        if controls is None or found is None or not whole:
            return code
        control = controls.slots[found[0]]
        if control is None or control.kind != KNOB:
            return code
        name = self._midi_name(found[0])
        if self.ask_midi_direction is not None:
            down = self.ask_midi_direction(name)
        else:
            menu = QMenu(self)
            menu.setToolTipsVisible(True)
            title = menu.addAction(f"{name}: which way{(' for ' + what) if what else ''}?")
            title.setEnabled(False)
            up = menu.addAction(f"{name} {midi_controls.UP_SIGN}  up")
            dn = menu.addAction(f"{name} {midi_controls.DOWN_SIGN}  down")
            chosen = menu.exec(QCursor.pos())
            down = None if chosen not in (up, dn) else chosen is dn
        return None if down is None else code + (1 if down else 0)

    def _midi_onto_wheel(self, col: int, code: int, whole: Optional[bool] = None) -> bool:
        """A knob dropped on a wheel of the picture: turning it one way is ▲, the other way ▼. True: done."""
        controls = self._midi_controls()
        found = midi_controls.control_of_key(code)
        whole = dragging_control() if whole is None else whole
        if controls is None or found is None or not whole or self.model.model_id != "aplus" or col not in (6, 7):
            return False
        control = controls.slots[found[0]]
        if control is None or control.kind != KNOB:
            return False
        up = midi_controls.FIRST_KEY + 2 * found[0]
        self._side_gesture = False
        self.selected_col = col
        self._set_wheel_turn(WHEEL_MODE_CUSTOM_KEYS, cw=up, ccw=up + 1)
        # the status line goes into the log: the control by its number, not by the user's name for it
        self._report(f"Turning wheel {col + 1} on layer {self.current_layer} now sends MIDI control {found[0] + 1}.", 5000)
        return True

    def _midi_onto_ball(self, sideways: bool, up: int) -> None:
        """The drag action: while its button is held, rolling the ball turns the knob. Up and right are ▲."""
        cfg = self.custom_fw_panel.collect_config_from_ui()
        keys = list(cfg.extras.drag_action_keys)  # up, down, left, right
        keys[2 if sideways else 0], keys[3 if sideways else 1] = (up + 1, up) if sideways else (up, up + 1)
        cfg.extras.drag_action_keys = keys
        if not self._store_wheel_config(cfg):
            return
        self.custom_fw_panel.refresh_midi()
        ways = "left and right" if sideways else "up and down"
        control = midi_controls.control_of_key(up)[0] + 1
        if self._midi_ball_starts():
            self._report(f"Rolling the ball {ways} now sends MIDI control {control}, with the button you gave it.", 8000)
        else:  # the page says so beside the button for it; nothing jumps away
            self._report(f"Rolling {ways} sends MIDI control {control}, once a button starts it: “Choose a button…”.", 12000)

    def _midi_ball_words(self) -> Optional[str]:
        """For the Assign pane: what the ball turns ("Volume ↕, Pan ↔", "" for nothing yet); None: no MIDI."""
        controls = self._midi_controls()
        if controls is None:
            return None
        return midi_controls.ball_turns(self.custom_fw_panel.cfg.extras.drag_action_keys, controls)

    def _midi_ball_starts(self) -> List[str]:
        """What makes the ball turn the knobs, in words: "button 4 (while held), on layer 0"."""
        out = []

        def add(code: int, where: str) -> None:
            if code in DRAG_ACTION_KEYS:
                out.append(f"{where.strip()} ({'while held' if code == midi_controls.BALL_HELD else 'on / off'})")

        for layer, row in enumerate(self.keymap):
            for col, code in enumerate(row):
                add(code, self._basic_cell(col) + self._on_layer(layer))
        if self._has_custom_fw:
            cfg = self.custom_fw_panel.cfg
            if self.model.gesture_cells_col < 0:
                for i, code in enumerate(cfg.gestures.keycodes):
                    add(code, f"the gesture {GESTURE_DIRECTIONS[i][2]}")
            for i, slot in enumerate(cfg.taphold):
                for code in dict.fromkeys((slot.tap, slot.hold, slot.double_tap, slot.tap_hold)):
                    add(code, f"tap/hold slot {i + 1}")
        return list(dict.fromkeys(out))

    def _choose_ball_button(self) -> None:
        if self.show_page("buttons"):
            self.picker.select("list", MIDI_CATEGORY)
            self._report("Select a button, then click “MIDI ball (while held)” or “MIDI ball on / off”.", 12000)

    def _turn_midi(self, where: str, index: int) -> None:
        """A row under "Turn it with": this wheel, or this way of the ball, turns that knob; -1: none any more."""
        panel = self.custom_fw_panel
        controls = self._midi_controls()
        if controls is None:
            return
        if where.startswith("wheel:"):
            side = where.split(":")[1]
            if index >= 0:
                self._midi_onto_wheel(7 if side == "right" else 6, midi_controls.FIRST_KEY + 2 * index, whole=True)
            elif panel._midi_wheel_knob(side)[0] is not None:  # back to what this layer's wheel does by itself
                base = 1 if panel.cfg.hardware.left_handed else 0
                usual = WHEEL_MODE_INHERIT if self.current_layer != base else \
                    WHEEL_MODE_HORIZ_SCROLL if side == "right" else WHEEL_MODE_VERT_SCROLL
                self._side_gesture = False
                self.selected_col = 7 if side == "right" else 6
                self._set_wheel_turn(usual, cw=0, ccw=0)
        elif index >= 0:
            self._midi_onto_ball(where.endswith("left"), midi_controls.FIRST_KEY + 2 * index)
        else:
            cfg = panel.collect_config_from_ui()
            keys, at = list(cfg.extras.drag_action_keys), 2 if where.endswith("left") else 0
            if midi_controls.is_key(keys[at]) or midi_controls.is_key(keys[at + 1]):
                keys[at] = keys[at + 1] = 0
                cfg.extras.drag_action_keys = keys
                self._store_wheel_config(cfg)
        panel.refresh_midi()

    def _after_ball_key(self, code: int) -> None:
        """"MIDI ball …" was chosen in the Assign pane's group, and the ball turns no knob yet: lead to where
        that is set, instead of leaving a button that does nothing."""
        controls = self._midi_controls()
        if code not in DRAG_ACTION_KEYS or controls is None or self.picker._current_key != ("list", MIDI_CATEGORY):
            return
        if midi_controls.ball_turns(self.custom_fw_panel.cfg.extras.drag_action_keys, controls):
            return
        knobs = [i for i, c in enumerate(controls.slots) if c is not None and c.kind == KNOB]
        if knobs and self.show_page("midi"):
            self.custom_fw_panel.show_midi_control(knobs[0])
            self._report("The button is set. Now choose what the ball turns: “Ball ↕” and “Ball ↔” under “Turn it with”.",
                         12000)

    def _use_midi(self, where: str, index: int) -> None:
        """The buttons under a control's details."""
        if index < 0:
            return
        up = midi_controls.FIRST_KEY + 2 * index
        if where.startswith("wheel:"):
            self._midi_onto_wheel(7 if where.endswith("right") else 6, up, whole=True)
            self.custom_fw_panel.refresh_midi()
            return
        if self.show_page(where):
            self.picker.select("list", MIDI_CATEGORY)
            self._report(f"Select a {'button' if where == 'buttons' else 'direction'}, then click the control in the "
                         "list.", 8000)

    # ---- removing ----------------------------------------------------------------
    def _remove_midi(self, index: int) -> None:
        """Keys that point to a removed control do nothing: offer to clear them with it."""
        if index < 0:
            return
        name, panel = self._midi_name(index), self.custom_fw_panel
        uses = [u for u in self._midi_uses() if midi_controls.control_of_key(u[1])[0] == index]
        if uses:
            words = "; ".join(dict.fromkeys(w.strip().rstrip(",") for _k, _c, w in uses))
            box = QMessageBox(QMessageBox.Icon.Question, "Remove the control",
                              f"{name} is used on: {words}.\n\nWithout the control, these do nothing. Clear them too?",
                              QMessageBox.StandardButton.NoButton, self)
            clear = box.addButton("Remove and clear them", QMessageBox.ButtonRole.AcceptRole)
            keep = box.addButton("Remove only the control", QMessageBox.ButtonRole.DestructiveRole)
            box.addButton(QMessageBox.StandardButton.Cancel)
            box.exec()
            if box.clickedButton() not in (clear, keep):
                return
            if box.clickedButton() is clear:
                self._clear_midi_uses(uses)
        panel.remove_midi_control(index)
        self._report(f"Removed MIDI control {index + 1}. It goes from the trackball with Save Controls.", 6000)

    def _clear_dead_midi(self) -> None:
        self._clear_midi_uses(self._dead_midi_uses())
        self.custom_fw_panel.refresh_midi()

    def _clear_midi_uses(self, uses: List[Use]) -> None:
        """Take the control's keys away: a button or gesture gets "nothing", a wheel direction too."""
        panel = self.custom_fw_panel
        cfg = panel.collect_config_from_ui()
        settings = False
        for key, _code, _where in uses:
            kind = key[0]
            if kind == "cell":
                self._write_single_keycode(key[1], key[2], 0x0000)
            elif kind == "gesture":
                cfg.gestures.keycodes[key[1]], settings = 0, True
            elif kind == "wheel":
                setattr(cfg.wheels.layers[key[1]], f"{key[2]}_{key[3]}", 0)
                settings = True
            elif kind == "taphold":
                setattr(cfg.taphold[key[1]], key[2], 0)
                settings = True
            elif kind == "long" and cfg.long is not None:
                cfg.long.keys[key[1]][key[2]], settings = 0, True
            elif kind == "drag":
                cfg.extras.drag_action_keys[key[1]], settings = 0, True
            elif kind == "drag2" and cfg.more is not None:
                cfg.more.dragact2_keys[key[1]], settings = 0, True
        if settings:
            self._store_wheel_config(cfg)
        if any(key[0] == "taphold" for key, _code, _where in uses):  # a draft of its own, like the controls
            self._report("Cleared. The tap/hold slots are written with Save Slots on the Tap / Hold page.", 8000)
