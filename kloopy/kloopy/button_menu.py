"""The right-click menu of a button, wheel or gesture: copy, paste, swap, the same on other layers."""

from __future__ import annotations

import copy
from typing import Dict, List, Optional, Tuple

from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import QDialog, QMenu

from .custom_channel import CustomFwConfig, describe_wheel_turn, WHEEL_MODE_INHERIT, wheel_turn
from .devices import key_in_effect
from .keycodes import LAYER_DOWN, layer_of_key, LAYER_UP, TRANSPARENT_LABEL, wheel_turn_problem
from .layer_views import layer_short_name, LayerPickDialog
from .pages import EXPERT
from .qt_util import submenu
from .way_out import base_layer


class ButtonMenuMixin:
    """The right-click menu and what it does, for MainWindow."""

    # ---- the right-click menu of a button or gesture -----------------------
    def _cell_name(self, col: int) -> str:
        spec = self.model.buttons[col]
        return spec.name if self.model.is_gesture_cell(col) else f"#{col + 1} {spec.name}"

    def _popup_button_menu(self, col: int, pos) -> None:
        old = getattr(self, "_button_menu", None)
        if old is not None:
            old.deleteLater()
        self._button_menu = self.build_button_menu(col)
        self._button_menu.popup(pos)

    def _on_overview_menu(self, layer: int, col: int, pos) -> None:
        if self._preview is not None and self._preview.show_now:
            return  # the table and picture show the trackball: nothing to edit
        self._on_overview_cell(layer, col)
        self._popup_button_menu(col, pos)

    def build_button_menu(self, col: int) -> QMenu:
        layer = self.current_layer
        code = self.keymap[layer][col]
        gesture = self.model.is_gesture_cell(col)

        def label(kc: int, on: int = layer) -> str:
            return self._overview_label(kc, on).replace("&", "&&")

        m = QMenu(self)
        head = m.addAction(f"{self._cell_name(col)}, layer {layer}: {label(code)}" if self.ui_mode == EXPERT
                           else self._basic_title(col))
        head.setEnabled(False)
        m.addSeparator()
        self._add_keep_actions(m, col)
        if self.ui_mode != EXPERT:
            self._add_copy_actions(m, col, label)
            self._add_macro_actions(m, layer, col)
            m.addSeparator()
            m.addAction("Nothing", lambda: self._write_single_keycode(layer, col, 0)).setEnabled(code != 0)
            return m
        above = m.addAction("Same on the layers above (transparent)…", lambda: self._clear_above(col))
        # a transparent gesture takes layer 0's action, not the one of the layer below
        above.setEnabled(layer + 1 < len(self.keymap) and code != 0x0001 and not (gesture and layer > 0))
        m.addAction("Copy to other layers…", lambda: self._copy_to_layers(col)).setEnabled(
            code != 0x0001 or bool(self._wheel_side(col)))
        m.addSeparator()
        self._add_copy_actions(m, col, label)
        self._add_macro_actions(m, layer, col)
        m.addSeparator()
        below = m.addAction(TRANSPARENT_LABEL,
                            lambda: self._write_single_keycode(layer, col, 0x0001))
        below.setEnabled(layer > 0 and code != 0x0001)
        m.addAction("Nothing", lambda: self._write_single_keycode(layer, col, 0)).setEnabled(code != 0)
        target = layer_of_key(code)
        if target is not None and target < len(self.keymap) and target != layer:
            m.addSeparator()
            name = layer_short_name(target, self.layer_names[target]).replace("&", "&&")
            m.addAction(f"Show layer {target} · {name}", lambda: self.layer_combo.setCurrentIndex(target))
        return m

    def _add_copy_actions(self, m: QMenu, col: int, label) -> None:
        layer, gesture = self.current_layer, self.model.is_gesture_cell(col)
        code = self.keymap[layer][col]
        m.addAction("Copy action", lambda: setattr(self, "_copied_action", code))
        paste = m.addAction("Paste action" if self._copied_action is None
                            else f"Paste action: {label(self._copied_action)}",
                            lambda: self._write_single_keycode(layer, col, self._copied_action))
        paste.setEnabled(self._copied_action is not None)
        side = self._wheel_side(col)
        if side:
            self._add_turning_actions(m, col)
        swap = submenu(m, "Swap with")
        for other in range(self.model.cols):
            if other != col and self.model.is_gesture_cell(other) == gesture:
                both = "  (pressing and turning)" if side and self._wheel_side(other) else ""
                act = QAction(f"{self._cell_name(other)}: {label(self.keymap[layer][other])}{both}", swap)
                act.triggered.connect(lambda _c=False, o=other: self._swap_buttons(col, o))
                swap.addAction(act)
        swap.setEnabled(bool(swap.actions()))

    def _add_turning_actions(self, m: QMenu, col: int) -> None:
        layer, cfg = self.current_layer, self.custom_fw_panel.collect_config_from_ui()
        turn = wheel_turn(cfg, layer, self._wheel_side(col), base_layer(self.model, cfg))
        m.addAction("Copy turning", lambda: setattr(self, "_copied_turning", turn)).setEnabled(
            turn[0] != WHEEL_MODE_INHERIT)
        copied = self._copied_turning
        paste = m.addAction("Paste turning" if copied is None else
                            f"Paste turning: {self._turning_text(copied)}".replace("&", "&&"),
                            lambda: self._paste_turning(col))
        # copied from a trackball with newer firmware, it may not work on this one
        paste.setEnabled(copied is not None and not any(
            wheel_turn_problem(code, self._fw_has("has_layer_step")) for code in copied[1:]))

    def _turning_text(self, turn: Tuple[int, int, int]) -> str:
        cfg = CustomFwConfig()
        wl = cfg.wheels.layers[0]
        wl.left_mode, wl.left_cw, wl.left_ccw = turn
        return describe_wheel_turn(cfg, 0, is_right_wheel=False,
                                   layer_names={0: self.layer_action_names.get(self.current_layer, {})})[0]

    def _invert_note(self, cfg) -> str:
        """For turning that goes from one wheel to the other."""
        return ("" if cfg.wheels.invert_left == cfg.wheels.invert_right else
                " “Invert” stays with each wheel, so the direction may be reversed.")

    def _paste_turning(self, col: int) -> None:
        """One setting on one layer: like any other edit, it waits for Save if that is set."""
        side, layer = self._wheel_side(col), self.current_layer
        cfg = self.custom_fw_panel.collect_config_from_ui()
        text = self._turning_text(self._copied_turning)
        if wheel_turn(cfg, layer, side, base_layer(self.model, cfg)) == self._copied_turning:
            self._report(f"Turning the {side} wheel does that already: {text}.", 5000)
            return
        wl = cfg.wheels.layers[layer]
        for attr, value in zip(("mode", "cw", "ccw"), self._copied_turning):
            setattr(wl, f"{side}_{attr}", value)
        if not self._store_wheel_config(cfg):
            return  # it has said why
        self._report(f"Turning the {side} wheel on layer {layer}: {text}."
                     + (" “Invert” is on for this wheel." if getattr(cfg.wheels, f"invert_{side}") else ""), 8000)

    def _swap_wheels(self) -> None:
        """Pressing and turning of the two wheels on the current layer."""
        if not self._confirm_unsaved("swapping the wheels"):
            return
        layer, new = self.current_layer, self._snapshot()
        cfg, row = new.profile.custom_config, new.profile.keymap[layer]
        base = base_layer(self.model, cfg)
        old, wl = copy.deepcopy(cfg.wheels.layers[layer]), cfg.wheels.layers[layer]
        does = {s: wheel_turn(cfg, layer, s, base) for s in ("left", "right")}
        if row[6] == row[7] and does["left"] == does["right"]:
            self._report("The two wheels do the same on this layer.", 5000)
            return
        row[6], row[7] = row[7], row[6]
        for side, other in (("left", "right"), ("right", "left")):
            turn = does[other]
            if getattr(old, f"{other}_mode") == WHEEL_MODE_INHERIT and turn == wheel_turn(cfg, base, side, base):
                setattr(wl, f"{side}_mode", WHEEL_MODE_INHERIT)  # this wheel's base turning is the same: follow it
                continue
            for attr, value in zip(("mode", "cw", "ccw"), turn):
                setattr(wl, f"{side}_{attr}", value)
        done = f"Swapped the two wheels on layer {layer}, pressing and turning."
        follow = [str(i) for i, w in enumerate(cfg.wheels.layers[:len(self.keymap)])
                  if i != base and WHEEL_MODE_INHERIT in (w.left_mode, w.right_mode)]
        if layer == base and follow and does["left"] != does["right"]:
            done += f" Turning changes on layers {', '.join(follow)} too: they are set to “Same as base”."
        self._write_layers(new, f"swap_wheels_layer_{layer}", done + self._invert_note(cfg))

    def _wheel_side(self, col: int) -> str:
        """"left" or "right" for a wheel whose turning can be set, else ""."""
        if not (self._has_custom_fw and self.model.has_wheels):
            return ""
        return {6: "left", 7: "right"}.get(col, "")

    def _wheel_now(self, cfg, col: int, layer: int) -> str:
        """Pressing and turning, for a list of layers."""
        turn, _detail = describe_wheel_turn(cfg, layer, is_right_wheel=col == 7, layer_names=self.layer_action_names)
        return f"{self._overview_label(self.keymap[layer][col], layer)}  ·  turning: {turn}"

    def _pick_layers_for(self, col: int, title: str, intro: str, layers: List[int],
                         now: Optional[Dict[int, str]] = None, lost: Optional[Dict[int, List[int]]] = None) -> List[int]:
        """Tick the layers on which button `col` changes; those that may hurt start unticked.
        now: what to show for each layer; lost: the actions that go there. Default: the button's."""
        rows, ticked = [], []
        for i in layers:
            old = self.keymap[i][col]
            text = self._overview_label(old, i) if now is None else now[i]
            if any(layer_of_key(c) is not None or c in (LAYER_UP, LAYER_DOWN)
                   for c in ([old] if lost is None else lost[i])):
                text += "   ⚠ changes layers: maybe your way back from here"
            elif i in self.layer_bar.fixed:
                text += "   ⚠ the base layer for left-handed use" if i else "   ⚠ the base layer"
            else:
                ticked.append(i)
            rows.append((i, self.layer_names[i], text))
        dlg = LayerPickDialog(self, title, intro, rows, checked=ticked, ok_text="Change", what="Now")
        return dlg.chosen() if dlg.exec() == QDialog.DialogCode.Accepted else []

    def _set_on_layers(self, col: int, layers: List[int], code: int) -> None:
        if layers:
            new = [list(r) for r in self.keymap]
            for i in layers:
                new[i][col] = code
            self._write_full_keymap(
                new, status_msg=f"{self._cell_name(col)}: changed on layer(s) {', '.join(map(str, layers))}.")

    def _change_wheel_on_layers(self, col: int, layers: List[int], presses: Dict[int, int],
                                turns: Dict[int, Tuple[int, int, int]], label: str) -> None:
        """Pressing and turning of one wheel on these layers: one backup, one Undo step."""
        side, new = self._wheel_side(col), self._snapshot()
        for i in layers:
            if i in presses:
                new.profile.keymap[i][col] = presses[i]
            if i in turns:
                wl = new.profile.custom_config.wheels.layers[i]
                for attr, value in zip(("mode", "cw", "ccw"), turns[i]):
                    setattr(wl, f"{side}_{attr}", value)
        self._write_layers(new, label, f"The {side} wheel: changed on layer(s) {', '.join(map(str, layers))}")

    def _wheel_changes(self, col: int, above: bool):
        """(config, presses, turns): what "Copy to other layers", or with `above` "Same on the layers
        above", would change, by layer. Nothing is listed that is the same already."""
        layer, side = self.current_layer, self._wheel_side(col)
        cfg = self.custom_fw_panel.collect_config_from_ui()
        base, code = base_layer(self.model, cfg), self.keymap[layer][col]
        here = wheel_turn(cfg, layer, side, base)
        own = cfg.wheels.layers
        others = [i for i in range(layer + 1 if above else 0, len(self.keymap)) if i != layer]
        if above:
            presses = {i: 0x0001 for i in others if self.keymap[i][col] != 0x0001}
            turns = {}
            if here == wheel_turn(cfg, base, side, base):  # else "same as base" wouldn't be "same as here"
                turns = {i: (WHEEL_MODE_INHERIT, getattr(own[i], f"{side}_cw"), getattr(own[i], f"{side}_ccw"))
                         for i in others if i != base and getattr(own[i], f"{side}_mode") != WHEEL_MODE_INHERIT}
            return cfg, presses, turns
        # a transparent press is no action to copy: the presses stay as they are
        presses = {} if code == 0x0001 else {i: code for i in others if self.keymap[i][col] != code}
        mine = tuple(getattr(own[layer], f"{side}_{a}") for a in ("mode", "cw", "ccw"))
        # the base layer can't be "same as base", but then it does the same already
        turns = {i: mine for i in others if wheel_turn(cfg, i, side, base) != here}
        return cfg, presses, turns

    def _copy_wheel(self, col: int, above: bool = False) -> None:
        title = "Same on the layers above" if above else "Copy to other layers"
        side, layer = self._wheel_side(col), self.current_layer

        def changes():
            cfg, presses, turns = self._wheel_changes(col, above)
            if not presses and not turns:
                self._report(f"The {side} wheel is the same on every layer{' above' if above else ''}.", 5000)
            return cfg, presses, turns
        cfg, presses, turns = changes()
        if not presses and not turns:
            return
        # first, because the answer may drop the edits that would be copied
        if not self._confirm_unsaved("changing the wheel on other layers"):
            return
        cfg, presses, turns = changes()
        layers = sorted({*presses, *turns})
        if not layers:
            return
        press = self._overview_label(self.keymap[layer][col], layer)
        turn, _detail = describe_wheel_turn(cfg, layer, is_right_wheel=col == 7, layer_names=self.layer_action_names)
        base = base_layer(self.model, cfg)
        same_as_base = wheel_turn(cfg, layer, side, base) == wheel_turn(cfg, base, side, base)
        if above:
            intro = (f"Pressing the {side} wheel becomes transparent (▽) on the ticked layers, so it does there what "
                     f"it does here: {press}.")
            if layer > 0:
                intro += (f"\nThat works while layer {layer} is on too; otherwise it does what it does on the next "
                          "layer below that is on, usually layer 0.")
            intro += (f"\nTurning it becomes “Same as base”: {turn}." if same_as_base else
                      "\nTurning it stays as it is: a layer can only take over the base layer's turning. "
                      "“Copy to other layers…” copies it.")
        else:
            intro = f"The {side} wheel does on the ticked layers what it does here.\n"
            intro += ("Pressing: transparent here, so pressing it stays as it is on every layer.\n"
                      if self.keymap[layer][col] == 0x0001 else f"Pressing: {press}\n")
            intro += f"Turning: {turn}"
        intro += "\nScroll speed, tick size, dead zone and Invert are the same on all layers anyway."
        lost = {i: ([self.keymap[i][col]] if i in presses else [])
                + (list(wheel_turn(cfg, i, side, base)[1:]) if i in turns else [])
                for i in layers}
        chosen = self._pick_layers_for(col, title, intro, layers,
                                       now={i: self._wheel_now(cfg, col, i) for i in layers}, lost=lost)
        if chosen:
            self._change_wheel_on_layers(col, chosen, presses, turns, f"{side}_wheel_on_layers")

    def _clear_above(self, col: int) -> None:
        if self._wheel_side(col):
            self._copy_wheel(col, above=True)
            return
        layer = self.current_layer
        layers = [i for i in range(layer + 1, len(self.keymap)) if self.keymap[i][col] != 0x0001]
        if not layers:
            self._report(f"{self._cell_name(col)} is already transparent on every layer above.", 5000)
            return
        intro = (f"{self._cell_name(col)} becomes transparent (▽) on the ticked layers, so it does there what it "
                 f"does here: {self._overview_label(self.keymap[layer][col], layer)}.")
        if layer > 0:
            intro += (f"\nThat works while layer {layer} is on too; otherwise the button does what it does on "
                      "the next layer below that is on, usually layer 0.")
        self._set_on_layers(col, self._pick_layers_for(
            col, "Same on the layers above", intro, layers), 0x0001)

    def _copy_to_layers(self, col: int) -> None:
        if self._wheel_side(col):
            self._copy_wheel(col)
            return
        code = self.keymap[self.current_layer][col]
        layers = [i for i, row in enumerate(self.keymap) if i != self.current_layer and row[col] != code]
        if not layers:
            self._report(f"{self._cell_name(col)} is the same on every layer.", 5000)
            return
        self._set_on_layers(col, self._pick_layers_for(
            col, "Copy to other layers",
            f"{self._cell_name(col)} becomes {self._overview_label(code, self.current_layer)} on the ticked layers.",
            layers), code)

    def _swap_buttons(self, a: int, b: int) -> None:
        if self._wheel_side(a) and self._wheel_side(b):
            self._swap_wheels()
            return
        new, layer = [list(r) for r in self.keymap], self.current_layer
        does = {c: self._effective_keycode(layer, c)[0] for c in (a, b)}
        for c, other in ((a, b), (b, a)):  # what one sees moves, also where it comes from a lower layer
            new[layer][c] = 0x0001
            if not layer or key_in_effect(new, layer, c, self._base_layer())[0] != does[other]:
                new[layer][c] = does[other]
        self._write_full_keymap(new, status_msg=f"Swapped {self._cell_name(a)} and {self._cell_name(b)} "
                                                f"on layer {self.current_layer}.")

    def _on_buttons_swapped(self, a: int, b: int) -> None:
        """One button was dragged onto another, or one gesture of this layer."""
        if self._preview is not None and self._preview.show_now:
            self._report("The picture shows the trackball as it is now: nothing to change here.", 5000)
            return
        if not self.model.is_gesture_cell(b):
            self._side_gesture = False
        self.selected_col = b
        self._swap_buttons(a, b)
        self._refresh_canvas_and_summary()
