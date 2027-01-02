"""MainWindow's part of the MIDI layer view (midi_layer_view.py): what the layer in the tabs does now, and
writing what a row chooses into the button map, as the Buttons page would."""

from __future__ import annotations

from typing import Callable, List, Optional

from PyQt6.QtWidgets import QInputDialog

from . import guide_start, midi_controls
from .keycodes import LAYER_DOWN, LAYER_UP, QK_MO, QK_TG, QK_TO, QK_TT, describe_keycode
from .midi_controls import KNOB
from .midi_layer_view import TRANSPARENT, LayerState, Row, suggestion
from .way_out import gesture_button_on

GESTURE_KEY = 0x7E44  # PKC_GESTURE: held, the ball makes gestures
FLICK_WORDS = ("right", "down-right", "down", "down-left", "left", "up-left", "up", "up-right")


def _layer_key(code: int):
    for kind, first in (("to", QK_TO), ("hold", QK_MO), ("toggle", QK_TG), ("hold", QK_TT)):
        if first <= code < first + 0x20:
            return kind, code - first
    return None


class MidiLayerMixin:
    """For MainWindow."""

    ask_midi_name: Optional[Callable[[str], Optional[str]]] = None  # tests answer here
    _midi_view_chosen = False

    def _build_midi_layer(self) -> None:
        view = self.custom_fw_panel.midi_layer_view
        view.keyChosen.connect(self._midi_layer_key)
        view.newControlRequested.connect(self._midi_layer_new)
        view.otherRequested.connect(self._midi_layer_other)
        view.testRequested.connect(lambda i: self.custom_fw_panel.test_midi_control(midi_controls.TEST_UP, i))
        view.suggestRequested.connect(self._midi_layer_suggest)
        view.pageRequested.connect(self.show_page)
        view.guideToggled.connect(lambda on: (self._set_guide(on), self._show_midi_layer()))

    # ---- what the view shows -----------------------------------------------
    def _midi_layer_cols(self) -> List[int]:
        """The rows' columns: the buttons; on a trackball with one button, the flicks of this layer."""
        first = self.model.gesture_cells_col
        if self.model.real_cols == 1 and first >= 0:
            return [first + d for d in (6, 0, 4, 2, 7, 1, 5, 3)]  # up, right, left, down, then the diagonals
        return list(range(self.model.real_cols))

    def _midi_layer_row(self, col: int) -> Row:
        layer = self.current_layer
        code = self.keymap[layer][col]
        first = self.model.gesture_cells_col
        if self.model.is_gesture_cell(col):
            title = f"Flick {FLICK_WORDS[col - first]}"
        else:
            title = f"{col + 1}  {self.model.buttons[col].name}"
        known = (code == TRANSPARENT or code == midi_controls.BALL_SCROLL or code == self._midi_leave_code()
                 or midi_controls.control_of_ball_key(code) is not None
                 or (midi_controls.is_key(code) and not (code - midi_controls.FIRST_KEY) & 1
                     and self._midi_press_control(code)))
        other = "" if known else (self._macro_name(code) or describe_keycode(code, self.layer_action_names.get(layer)))
        return Row(col, title, code, other)

    def _midi_press_control(self, code: int) -> bool:
        controls = self._midi_controls()
        index = midi_controls.control_of_key(code)[0]
        c = controls.slots[index] if controls is not None else None
        return c is not None and c.kind != KNOB

    def _midi_leave_code(self) -> int:
        return QK_TG | self.current_layer

    def _midi_ways_out(self) -> tuple:
        """(text, whether one can get stuck)."""
        layer, base = self.current_layer, self._base_layer()
        leaving = []
        for col in self._midi_layer_cols() if self.model.real_cols == 1 else range(self.model.real_cols):
            code = self.keymap[layer][col]
            key = _layer_key(code)
            if code in (LAYER_UP, LAYER_DOWN) or (key and (key == ("toggle", layer) or key[0] == "to" and key[1] != layer)):
                leaving.append(f"flick {FLICK_WORDS[col - self.model.gesture_cells_col]}"
                               if self.model.is_gesture_cell(col) else self._basic_cell(col))
        held = any(_layer_key(c) == ("hold", layer) for c in self.keymap[base])
        if leaving:
            text = f"{', '.join(leaving)} {'leaves' if len(leaving) == 1 else 'leave'} the layer."
        elif held:
            text = "the layer is on while its button is held; letting go leaves it."
        elif layer in self.layer_bar.stuck:
            return "no button leaves this layer. Give one “Leave this layer”, or you only get out by unplugging.", True
        else:
            text = "no button here leaves the layer."
        if not held and not any(self.keymap[layer][c] == 0x00D1 or (self.keymap[layer][c] == TRANSPARENT
                                and self.keymap[base][c] == 0x00D1) for c in range(self.model.real_cols)):
            text += " There is no left click on it: the layer is for the ball."
        return text, False

    def _midi_getting_there(self) -> str:
        layer, base = self.current_layer, self._base_layer()
        ways = []
        for col, code in enumerate(self.keymap[base]):
            key = _layer_key(code)
            if key and key[1] == layer:
                where = (f"flick {FLICK_WORDS[col - self.model.gesture_cells_col]}" if self.model.is_gesture_cell(col)
                         else self._basic_cell(col))
                ways.append(f"{'hold' if key[0] == 'hold' else 'press'} {where}" if not self.model.is_gesture_cell(col)
                            else where)
        if ways:
            return f"{', or '.join(ways[:3])} on the first layer."
        return ("nothing leads here yet. Give a button on the first layer “Go to a layer…”, or let it come on with "
                "your music program in front.")

    def _show_midi_layer(self) -> None:
        panel = self.custom_fw_panel
        controls = self._midi_controls()
        if controls is None or self.page != "midi" or not hasattr(panel, "midi_layer_view"):
            return
        if not self._midi_view_chosen:  # the first look: the layer, where the trackball can do it
            self._midi_view_chosen = True
            if self._fw_has("has_ball_knobs") and panel.midi_view_stack.currentIndex() != 0:
                panel.show_midi_view(0)
                return
        layer = self.current_layer
        cols = self._midi_layer_cols()
        flicks = bool(cols) and self.model.is_gesture_cell(cols[0])
        out, stuck = self._midi_ways_out()
        tel = panel.telemetry
        name = self.layer_names[layer] if layer < len(self.layer_names) else f"L{layer}"
        panel.midi_layer_view.show_state(LayerState(
            layer_name=name.split(": ", 1)[-1], is_base=layer == self._base_layer(),
            ball_knobs=self._fw_has("has_ball_knobs"), rows=[self._midi_layer_row(c) for c in cols], flicks=flicks,
            flicks_work=not flicks or gesture_button_on(self.keymap, self.model, self._layer_key_cfg(), layer),
            controls=controls, leave_code=self._midi_leave_code(), ways_out=out, stuck=stuck,
            getting_there=self._midi_getting_there(), guide_known=tel is not None and tel.has_events,
            guide_on=guide_start.guide_chosen(), can_suggest=layer != self._base_layer()))

    # ---- what a row asks for -----------------------------------------------
    def _midi_layer_key(self, col: int, code: int) -> None:
        if self.keymap[self.current_layer][col] != code:
            if not self.model.is_gesture_cell(col):
                self.selected_col = col
            self._write_single_keycode(self.current_layer, col, code)
        self._refresh_canvas_and_summary()

    def _midi_layer_new(self, col: int, kind: str) -> None:
        """"New knob…": a name is all it asks; the control gets the next free number, and a knob is sent as the
        other knobs are."""
        panel = self.custom_fw_panel
        what = {KNOB: "knob", midi_controls.NOTE: "note"}.get(kind, "fixed value")
        if self.ask_midi_name is not None:
            name = self.ask_midi_name(what)
        else:
            text, ok = QInputDialog.getText(self, f"New {what}", f"Name of the {what}:")
            name = text if ok else None
        name = midi_controls.clean_name(name or "")
        if not name:
            self._refresh_canvas_and_summary()  # the row goes back to what it was
            return
        like = next((c for c in panel.cfg.midi.slots if c is not None and c.kind == KNOB), None)
        index = panel.add_midi_control(kind)
        if index < 0:
            self._report(f"All {midi_controls.CONTROLS} controls are taken. Remove one under Controls first.")
            self._refresh_canvas_and_summary()
            return
        control = panel.cfg.midi.slots[index]
        control.name = name
        if kind == KNOB and like is not None:
            control.relative, control.step = like.relative, like.step
        panel._midi_changed()
        side = name.lower() in ("pan", "balance")
        self._midi_layer_key(col, midi_controls.ball_key(index, side) if kind == KNOB
                             else midi_controls.FIRST_KEY + 2 * index)

    def _midi_layer_other(self, col: int) -> None:
        if self.model.is_gesture_cell(col):
            self._show_gesture(col - self.model.gesture_cells_col)
        elif self.show_page("buttons"):
            self._on_button_selected(col)

    def _midi_layer_suggest(self) -> None:
        panel = self.custom_fw_panel
        controls = self._midi_controls()
        if controls is None or self.current_layer == self._base_layer():
            return
        if not any(c is not None for c in controls.slots):
            panel.add_midi_set("reaper")  # Volume, Pan, Scrub: a start; how they are sent is set under Controls
        cols = self._midi_layer_cols()
        layer = self.current_layer
        if cols and self.model.is_gesture_cell(cols[0]) and not gesture_button_on(
                self.keymap, self.model, self._layer_key_cfg(), layer):
            self._write_single_keycode(layer, 0, GESTURE_KEY)  # flicks need a gesture button on this layer
        for col, code in suggestion(cols, controls, self._midi_leave_code()):
            if self.keymap[self.current_layer][col] != code:
                self._write_single_keycode(self.current_layer, col, code)
        self._refresh_canvas_and_summary()
        self._report("The layer is filled. Change any row; “Test” sends a control for your program's MIDI learn.", 10000)

