"""MainWindow's part of the MIDI layer view (midi_layer_view.py): what the layer in the tabs does now, and
writing what a row chooses into the button map, as the Buttons page would."""

from __future__ import annotations

from typing import Callable, List, Optional

from PyQt6.QtWidgets import QInputDialog

from . import basic_words, guide_start, midi_controls
from .keycodes import QK_TG, describe_keycode
from .plain_text import QMessageBox
from .midi_controls import KNOB
from .midi_layer_view import TRANSPARENT, LayerState, Row, suggestion
from .way_out import gesture_button_on

GESTURE_KEY = 0x7E44  # PKC_GESTURE: held, the ball makes gestures


class MidiLayerMixin:
    """For MainWindow."""

    ask_midi_name: Optional[Callable[[str], Optional[str]]] = None  # tests answer here
    ask_fill: Optional[Callable[[str], bool]] = None  # and here: True = fill
    _midi_view_chosen = False

    def _build_midi_layer(self) -> None:
        view = self.custom_fw_panel.midi_layer_view
        view.keyChosen.connect(self._midi_layer_key)
        view.newControlRequested.connect(self._midi_layer_new)
        view.otherRequested.connect(self._midi_layer_other)
        view.testRequested.connect(lambda i: self.custom_fw_panel.test_midi_control(midi_controls.TEST_UP, i))
        view.wheelsRequested.connect(self._midi_layer_wheels)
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
            title = f"Flick {basic_words.FLICKS[col - first]}"
        else:
            title = f"{col + 1}  {self.model.buttons[col].name}"
        known = (code == TRANSPARENT or code == midi_controls.BALL_SCROLL or code == self._midi_leave_code()
                 or midi_controls.control_of_ball_key(code) is not None
                 or (midi_controls.is_key(code) and not (code - midi_controls.FIRST_KEY) & 1
                     and self._midi_press_control(code)))
        other = "" if known or code == 0 else self._midi_key_name(layer, code)
        under = self.keymap[self._base_layer()][col] if layer != self._base_layer() else TRANSPARENT
        return Row(col, title, code, other,
                   "" if under in (0, TRANSPARENT) else self._midi_key_name(self._base_layer(), under))

    def _midi_wheel_knobs(self, cols) -> list:
        """The ball knobs of this layer, each once: (index, name, what its wheels turn meanwhile or "")."""
        controls, out = self._midi_controls(), {}
        if controls is None:
            return []
        name = lambda i: controls.slots[i].name or f"MIDI {i + 1}"  # noqa: E731
        for col in cols:
            ball = midi_controls.control_of_ball_key(self.keymap[self.current_layer][col])
            if ball is None or ball[0] in out or controls.slots[ball[0]] is None:
                continue
            left, right = controls.wheels.turns(ball[0], controls)
            words = ", ".join(f"{side} wheel {name(to)}" for side, to in (("left", left), ("right", right))
                              if to is not None)
            out[ball[0]] = (ball[0], name(ball[0]), words)
        return list(out.values())

    def _midi_layer_wheels(self, knob: int) -> None:
        """The choice is the knob's: it is made in the knob's details."""
        panel = self.custom_fw_panel
        panel.show_midi_view(1)
        panel.show_midi_control(knob)
        panel.midi_with["left"].setFocus()

    def _midi_key_name(self, layer: int, code: int) -> str:
        return self._macro_name(code) or describe_keycode(code, self.layer_action_names.get(layer))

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
        cfg = self._layer_key_cfg()
        _into, back = basic_words.layer_ways(self.keymap, self.model, cfg, layer)
        if back:
            text = f"{back}."
        elif layer in self.layer_bar.stuck:
            return "no button leaves this layer. Give one “Leave this layer”, or you only get out by unplugging.", True
        else:
            text = "no button here leaves the layer."
        rows = self.keymap
        if back != "let go" and not any(0x00D1 in (rows[layer][c], rows[base][c] if rows[layer][c] == TRANSPARENT else 0)
                                        for c in range(self.model.real_cols)):
            text += " There is no left click on it: the layer is for the ball."
        return text, False

    def _midi_getting_there(self) -> str:
        layer, cfg = self.current_layer, self._layer_key_cfg()
        into, _back = basic_words.layer_ways(self.keymap, self.model, cfg, layer)
        if into:
            return f"{into} on the first layer."
        if basic_words.reachable(self.keymap, self.model, cfg, layer):
            return "by way of another layer."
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
            ball_knobs=self._fw_has("has_ball_knobs"), knob_wheels=panel.has_knob_wheels(),
            wheel_knobs=self._midi_wheel_knobs(cols), rows=[self._midi_layer_row(c) for c in cols], flicks=flicks,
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

    def _ask_fill(self, layer: int, plan) -> bool:
        """The layer has actions of its own: show what would change, and ask."""
        labels = midi_controls.key_labels(self._midi_controls())

        def name(code: int) -> str:
            if code == TRANSPARENT:
                return "as the layer below"
            return labels.get(code) or ("Ball: Scroll" if code == midi_controls.BALL_SCROLL else
                                        "Leave this layer" if code == self._midi_leave_code() else
                                        self._midi_key_name(layer, code))

        lines = "\n".join(f"{self._midi_layer_row(col).title}: {name(self.keymap[layer][col])} → {name(code)}"
                          for col, code in plan)
        text = f"This layer has actions of its own. Filling it changes:\n\n{lines}"
        if self.ask_fill is not None:
            return self.ask_fill(text)
        box = QMessageBox(QMessageBox.Icon.Question, "Fill the layer", text, QMessageBox.StandardButton.NoButton, self)
        fill = box.addButton("Fill layer", QMessageBox.ButtonRole.AcceptRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        return box.clickedButton() is fill

    def _midi_layer_suggest(self) -> None:
        panel = self.custom_fw_panel
        controls = self._midi_controls()
        if controls is None or self.current_layer == self._base_layer():
            return
        before = list(controls.slots)
        if not any(c is not None for c in before):
            panel.add_midi_set("reaper")  # Volume, Pan, Scrub: a start; how they are sent is set under Controls
        cols = self._midi_layer_cols()
        layer = self.current_layer
        plan = []
        if cols and self.model.is_gesture_cell(cols[0]) and not gesture_button_on(
                self.keymap, self.model, self._layer_key_cfg(), layer):
            plan.append((0, GESTURE_KEY))  # flicks need a gesture button on this layer
        plan += suggestion(cols, controls, self._midi_leave_code())
        plan = [(col, code) for col, code in plan if self.keymap[layer][col] != code]
        lost = [(col, code) for col, code in plan if self.keymap[layer][col] not in (0, TRANSPARENT)]
        if lost and not self._ask_fill(layer, plan):
            if controls.slots != before:
                controls.slots[:] = before  # the set was only for this
                panel._midi_changed()
            return
        outer, self._undo_stack = self._undo_stack, []
        try:
            for col, code in plan:
                self._write_single_keycode(layer, col, code)
        finally:
            steps, self._undo_stack = self._undo_stack, outer
            if steps:
                self._push_undo(steps[0])  # the button map from before: one step back undoes the whole fill
            self.btn_undo.setEnabled(bool(self._undo_stack))
        self._refresh_canvas_and_summary()
        self._report("The layer is filled. Change any row; “Test” sends a control for your program's MIDI learn.", 10000)

