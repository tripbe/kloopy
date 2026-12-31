"""Layers as a whole: names, the way back, copying, moving, saving, clearing them, and the "All layers" table."""

from __future__ import annotations

import html
import logging
import re
from dataclasses import replace
from pathlib import Path
from typing import Dict, List

from PyQt6.QtGui import QAction, QColor
from PyQt6.QtWidgets import QInputDialog, QMenu, QSystemTrayIcon

from . import button_messages, file_dialogs
from .canvas import INHERITED
from .custom_channel import describe_wheel_turn, turn_inherited, WHEEL_MODE_INHERIT
from .devices import key_in_effect, names_in_effect
from .glyphs import CW
from .hid_device import HidDeviceError
from .keycodes import QK_TO, remap_layer_key, short_button_label
from .layer_transfer import make_layer_profile, remap_wheel, swap_layers
from .layer_views import layer_short_name
from .live_layer import result_text
from .pages import COMPUTER_PAGES
from .plain_text import QMessageBox
from .preview_mode import TrackballSnapshot
from .qt_util import submenu
from .way_out import base_layer, gesture_button_on, stuck_layers, usable_gesture_cells, wheels_with_layer_keys


class LayerActionsMixin:
    """What the layer tabs and the overview do, for MainWindow."""

    # ---- layer bar and overview ------------------------------------------
    def _layer_colors(self) -> Dict[int, QColor]:
        from .canvas import LAYER_RING_COLORS
        colors = {i: QColor(c) for i, c in LAYER_RING_COLORS.items()}
        colors.update(getattr(self.canvas, "_custom_ring_colors", {}) or {})
        return colors

    def _refresh_layer_bar(self) -> None:
        if hasattr(self, "layer_bar"):
            self.layer_bar.fixed = self._fixed_layers()
            names = self._names_of_layers(len(self.layer_names))
            if names != self.layer_names:  # a default name depends on the firmware and the hand
                self.layer_names = names
                for i, name in enumerate(names):
                    self.layer_combo.setItemText(i, name)
                self._update_picker_context()
            if getattr(self, "_tray_layers", None) != self.layer_names:
                self._rebuild_tray_menu()
            self.layer_bar.empty = {i for i, row in enumerate(self.keymap) if all(kc == 0x0001 for kc in row)}
            self.layer_bar.stuck = stuck_layers(self.keymap, self.model, self._layer_key_cfg())
            self.layer_bar.set_layers(self.layer_names, self._layer_colors(), self.current_layer)
            self._show_used_layers()
            self._refresh_stuck_row()
            self.custom_fw_panel.show_gesture_layers(
                self.layer_names, self.layer_bar.stuck, base_layer(self.model, self._layer_key_cfg()))

    def _layer_key_cfg(self):
        return self.custom_fw_panel.cfg if self._has_custom_fw else None

    def _refresh_stuck_row(self) -> None:
        stuck = self.layer_bar.stuck
        self.stuck_row.setVisible(bool(stuck) and self.page not in COMPUTER_PAGES)
        if not stuck:
            return
        here = self.current_layer in stuck
        layer = self.current_layer if here else min(stuck)
        name = layer_short_name(layer, self.layer_names[layer])
        others = [str(i) for i in sorted(stuck) if i != layer]
        self.lbl_stuck.setText(
            f"⚠ Layer {layer} ({name}) can be switched on, but not off again: {stuck[layer]}."
            + (f" The same goes for layer {', '.join(others)}." if others else ""))
        self.btn_way_back.setText("Add a way back…" if here else f"Show layer {layer}")
        self._stuck_layer = layer

    def _on_way_back(self) -> None:
        if self.current_layer != self._stuck_layer:
            self.layer_combo.setCurrentIndex(self._stuck_layer)
            return
        self._way_back_menu = self.build_way_back_menu(self._stuck_layer)
        self._way_back_menu.popup(self.btn_way_back.mapToGlobal(self.btn_way_back.rect().bottomLeft()))

    def build_way_back_menu(self, layer: int) -> QMenu:
        """Pick the gesture or button that becomes "Switch to layer 0" (left-handed A+: 1)."""
        cfg = self._layer_key_cfg()
        base = base_layer(self.model, cfg)
        m = QMenu(self)
        head = m.addAction(f"Switch to layer {base} with…")
        head.setEnabled(False)

        def fill(title: str, cols, everywhere: bool = False) -> QMenu:
            sub = submenu(m, title)
            for col in cols:
                code = self.keymap[0 if everywhere else layer][col]
                now = self._overview_label(code, 0 if everywhere else layer).replace("&", "&&")
                act = QAction(f"{self._cell_name(col)}   (now: {now})", sub)
                act.triggered.connect(lambda _c=False, c=col: self._add_way_back(layer, c, everywhere))
                sub.addAction(act)
            return sub

        cells = usable_gesture_cells(self.keymap, self.model, cfg)
        if cells and gesture_button_on(self.keymap, self.model, cfg, layer):
            fill("A gesture, on this layer", cells)
            fill("A gesture, on every layer that doesn't use it otherwise", cells, everywhere=True)
        elif cells:
            m.addAction("A gesture (no button on this layer starts gestures)").setEnabled(False)
        for side in wheels_with_layer_keys(self.model, cfg, layer):
            m.addAction(f"Turning the {side} wheel, as on layer {base}",
                        lambda s=side: self._wheel_as_on_base(layer, s))
        fill("A button, on this layer", range(self.model.real_cols))
        return m

    def _wheel_as_on_base(self, layer: int, side: str) -> None:
        cfg = self.custom_fw_panel.collect_config_from_ui()
        setattr(cfg.wheels.layers[layer], f"{side}_mode", WHEEL_MODE_INHERIT)
        self._store_wheel_config(cfg)

    def _add_way_back(self, layer: int, col: int, everywhere: bool = False) -> None:
        base = self._base_layer()
        new = [list(r) for r in self.keymap]
        if everywhere:  # a transparent gesture takes layer 0's action
            new[0][col] = QK_TO | base
            new[layer][col] = 0x0001
        else:
            new[layer][col] = QK_TO | base
        self._write_full_keymap(
            new, status_msg=f"{self._cell_name(col)} switches to layer {base}"
                            + (" on every layer that doesn't use it otherwise." if everywhere
                               else f" on layer {layer}."))

    def _overview_label(self, kc: int, layer: int = -1) -> str:
        override = getattr(self.canvas, "_label_overrides", {}).get(kc)
        if override:
            return " ".join(override.split("\n"))
        return short_button_label(kc, self.layer_action_names.get(layer)).replace("\n", " ")

    def _show_layer_on_canvas(self, keymap: List[List[int]], action_names: Dict[int, Dict[int, str]], base: int) -> None:
        layer = self.current_layer
        self.canvas.set_layer_state(layer, keymap[layer],
                                    [key_in_effect(keymap, layer, c, base)[0] for c in range(len(keymap[layer]))])
        self.canvas.set_button_names(names_in_effect(keymap, layer, action_names, base))

    def _overview_wheel_rows(self):
        """The A+ wheel turning per layer, as extra rows of the overview."""
        if self.model.model_id != "aplus":
            return []
        cfg = self.custom_fw_panel.cfg if self._has_custom_fw else None
        rows = []
        for col, right in ((6, False), (7, True)):
            texts, tips = [], []
            for layer in range(len(self.keymap)):
                short, detail = describe_wheel_turn(cfg, layer, is_right_wheel=right,
                                                    layer_names=self.layer_action_names)
                texts.append(f"{INHERITED} {short}" if turn_inherited(cfg, layer, right) else short)
                tips.append(f"<b>#{col + 1} {html.escape(self.model.buttons[col].name)}: turning</b> "
                            f"(layer {layer})<br>{html.escape(detail)}<br><i>Click to change it</i>")
            rows.append((f"{CW} #{col + 1} turning", texts, tips))
        return rows

    def _refresh_overview(self) -> None:
        self.overview.populate(
            # gesture cells go by their arrow, as on the canvas
            [b.name if self.model.is_gesture_cell(b.col) else f"#{b.col + 1} {b.name}"
             for b in self.model.buttons],
            self.layer_names,
            self.keymap,
            self._overview_label,
            lambda layer, col: self._button_tooltip(col, layer),
            (self.current_layer, self.selected_col),
            extra_rows=self._overview_wheel_rows(),
            below=self._effective_keycode,
        )

    def _on_overview_wheel(self, layer: int, index: int) -> None:
        """A wheel-turning cell: select that wheel on that layer and show its turn settings."""
        col = (6, 7)[index] if index in (0, 1) else None
        if col is None:
            return
        self._side_gesture = False
        self.selected_col = col
        if self._has_custom_fw and self.wheel_target() == "press":
            self.wheel_target_buttons["cw"].setChecked(True)  # picks now change the turning
        self.show_page("buttons")
        if layer != self.current_layer:
            self.layer_combo.setCurrentIndex(layer)
        else:
            self._refresh_canvas_and_summary()
        if not self._has_custom_fw:
            self._jump_to_wheel_settings_tab()

    def _on_overview_cell(self, layer: int, col: int) -> None:
        """Select that button on that layer and open where its action is set up."""
        self._side_gesture = False
        self.selected_col = col
        if self.model.model_id == "aplus" and col in (6, 7) and self._has_custom_fw:
            self.wheel_target_buttons["press"].setChecked(True)  # the button row is the press
        if layer != self.current_layer:
            self.layer_combo.setCurrentIndex(layer)  # refreshes through _on_layer_changed
        else:
            self._refresh_canvas_and_summary()
        self._open_editor_for(self.keymap[layer][col])

    def _set_layer_name(self, idx: int, name: str) -> None:
        name = name.strip()
        stored = self.layer_names_store.get(self.model.model_id, self._names_of)
        default = self._default_layer_name(idx)
        if name and name != layer_short_name(idx, default):
            stored[idx] = name
        else:
            stored.pop(idx, None)  # empty or the default name: back to the default
        self.layer_names_store.set(self.model.model_id, stored, self._names_of)
        self.layer_names[idx] = f"L{idx}: {stored[idx]}" if idx in stored else default
        self.layer_combo.setItemText(idx, self.layer_names[idx])
        self._update_picker_context()
        self._refresh_canvas_and_summary()

    def _rename_layer(self, idx: int) -> None:
        if not (0 <= idx < len(self.layer_names)):
            return
        current = layer_short_name(idx, self.layer_names[idx])
        name, ok = QInputDialog.getText(
            self, "Rename layer", f"Name for layer {idx} (stored in Kloopy; empty = default):", text=current
        )
        if ok:
            before = self.layer_names_store.get(self.model.model_id, self._names_of)
            self._set_layer_name(idx, name)
            self._offer_programs_new_name(idx, before.get(idx, "").strip())

    def _offer_programs_new_name(self, idx: int, old: str) -> None:
        """"Layers for programs" finds a layer by its name: after a new name its programs would switch nothing any
        more, without a word. Asked, because the layer may be for something else now, and the rules count for
        every trackball."""
        from . import hud_apps

        if not old or self._preview is not None:
            return
        names = self.layer_names_store.get(self.model.model_id, self._names_of)
        if hud_apps.layer_number(old, names) is not None:  # only written differently, or another layer has it
            return
        rules = hud_apps.read_rules()
        apps = hud_apps.apps_on(rules, old) if rules is not None else []
        if not apps:
            return
        new = names.get(idx, "").strip()
        many = f"{len(apps)} programs switch" if len(apps) > 1 else "One program switches"
        ans = QMessageBox.question(
            self, "Layers for Programs",
            f"{many} to the layer \u201c{old}\u201d, which this trackball no longer has.\n\n"
            f"Switch to \u201c{new or f'layer {idx}'}\u201d instead? This counts for all your trackballs. "
            "With No, choose another layer on the page \u201cLayers for programs\u201d.",
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        rules.apps.update({a: new or idx for a in apps})
        try:
            hud_apps.save_rules(rules)
        except OSError as exc:
            QMessageBox.warning(self, "Layers for Programs", f"The list couldn't be saved: {exc.strerror or 'error'}.")

    def _copy_layer(self, src: int, dst: int) -> None:
        if src == dst or not (0 <= src < len(self.keymap)) or not (0 <= dst < len(self.keymap)):
            return
        ans = QMessageBox.question(
            self, "Copy layer",
            f"Copy {self.layer_names[src]} to {self.layer_names[dst]}, with its wheel turning and names?\n"
            f"This replaces layer {dst} on the trackball (Undo can bring it back).",
        )
        if ans != QMessageBox.StandardButton.Yes or not self._confirm_unsaved("copying the layer"):
            return
        new, moves = self._snapshot(), {src: dst}
        p = new.profile
        p.keymap[dst] = [remap_layer_key(kc, moves) for kc in p.keymap[src]]
        if p.custom_config is not None:
            p.custom_config.wheels.layers[dst] = remap_wheel(p.custom_config.wheels.layers[src], moves)
            long = p.custom_config.long
            if long is not None and max(src, dst) < len(long.keys):
                long.keys[dst] = [remap_layer_key(kc, moves) if kc else 0 for kc in long.keys[src]]
        new.layer_action_names[dst] = {
            remap_layer_key(kc, moves): n for kc, n in new.layer_action_names.get(src, {}).items()}
        self._write_layers(new, f"copy_layer_{src}_to_{dst}", f"Copied layer {src} to layer {dst}")

    def _write_layers(self, new: "TrackballSnapshot", label: str, done: str) -> bool:
        """Back up, then write a snapshot whose layers were rearranged; one Undo step."""
        backup = self._backup_and_push_undo(label)
        if backup is None or not self._write_full_keymap(new.profile.keymap, record_undo=False, status_msg=done):
            return False
        left_out = self._write_profile_parts(replace(new.profile, macros=None, kde_mouse=None))
        self._store_names(new)
        self._refresh_canvas_and_summary()
        self._report(done + (f"; not written: {', '.join(left_out)}" if left_out else "")
                     + f" (backup: {backup.name})", 8000)
        return True

    def _move_layer(self, src: int, dst: int) -> None:
        """Exchange two layers, so nothing is lost; whatever led to a layer still does."""
        n = len(self.keymap)
        if src == dst or not (0 < src < n and 0 < dst < n) or {src, dst} & self.layer_bar.fixed:
            return
        if self._blocked_in_preview("Moving a layer"):
            return
        empty = all(kc == 0x0001 for kc in self.keymap[dst])
        text = (f"Move {self.layer_names[src]} to layer {dst}?" if empty else
                f"Swap {self.layer_names[src]} and {self.layer_names[dst]}? The two change places.")
        ans = QMessageBox.question(
            self, "Move Layer" if empty else "Swap Layers",
            f"{text}\n\nGestures, wheel turning, LED colour and names move along, and every button, gesture or "
            "slot that switches to the layer is changed to its new number. Everything is backed up first; "
            "Undo brings it back.")
        if ans != QMessageBox.StandardButton.Yes or not self._confirm_unsaved("moving the layer"):
            return
        new = self._snapshot()
        shown = {i: self.layer_names[i] for i in (src, dst)}
        swap_layers(new.profile, src, dst)
        moves = {src: dst, dst: src}
        names = {i: v for i, v in new.layer_names.items() if i not in moves}
        for old, target in moves.items():
            short = layer_short_name(old, shown[old])
            if re.fullmatch(r"(Custom|Layer) \d+", short):
                short = re.sub(r"\d+", str(target), short)
            default = self._default_layer_name(target)
            if short != layer_short_name(target, default):
                names[target] = short
        new.layer_names = names
        new.layer_action_names = {
            moves.get(i, i): {remap_layer_key(kc, moves): n for kc, n in own.items()}
            for i, own in new.layer_action_names.items()}
        new.messages = button_messages.swapped(new.messages or {}, src, dst)
        new.action_names = {remap_layer_key(kc, moves): n for kc, n in new.action_names.items()}
        if self._write_layers(new, f"move_layer_{src}_to_{dst}", f"Moved layer {src} to layer {dst}" if empty else f"Swapped layers {src} and {dst}"):
            self.layer_combo.setCurrentIndex(dst)

    def _save_layer(self, idx: int) -> None:
        """One layer as a layer file in My profiles."""
        name, ok = QInputDialog.getText(
            self, "Save layer", f"Name for layer {idx} in My Profiles:",
            text=layer_short_name(idx, self._profile_to_save("").layer_names[idx]))
        if not ok or not name.strip():
            return
        profile = make_layer_profile(self._profile_to_save(name.strip()), [idx])
        path = self.profile_store.profile_path(profile.name)
        if path.exists() and QMessageBox.question(
            self, "Save layer", f"'{path.stem}' already exists. Replace it?"
        ) != QMessageBox.StandardButton.Yes:
            return
        self.profile_store.save_profile(profile)
        self._refresh_profile_list()
        self._report(f"Saved layer {idx} as '{profile.name}' in My Profiles", 5000)

    def _export_layer(self, idx: int) -> None:
        name = re.sub(r"[^A-Za-z0-9]+", "-", layer_short_name(idx, self.layer_names[idx])).strip("-").lower()
        fn, _ = file_dialogs.save_file(self, "layout", f"Export Layer {idx}",
                                       f"{name or f'layer-{idx}'}-{self.model.model_id}.json",
                                       "Kloopy layer file (*.json)")
        if fn:
            self.save_layout_to_path(Path(fn if fn.endswith(".json") else fn + ".json"), layers=[idx])

    def _activate_layer(self, idx: int) -> None:
        """Switch the trackball itself (also from a preview) to a layer: nothing is stored."""
        if self._blocked_by_flash("Switching the layer", self._flash_writing()):  # it would end the 2 s hold
            return
        client = self._preview.live.client if self._preview is not None else self.custom_fw_panel.client
        try:
            if client is None:
                text = f"{self.model.short_name}: this needs the Kloopy firmware (Build & Flash)."
                ok = False
            else:
                ok = client.go_to_layer(idx)
                text = result_text(ok, self.model.short_name, idx)
        except (HidDeviceError, OSError) as exc:
            ok, text = False, f"{self.model.short_name}: {exc}"
        self._report(text, 10000, level=logging.INFO if ok else logging.WARNING)
        if not ok and self.tray_icon is not None and not self.isActiveWindow():
            self.tray_icon.showMessage("Kloopy", text, QSystemTrayIcon.MessageIcon.Warning, 10000)

    def _load_layer(self, idx: int) -> None:
        """The import window; whatever is chosen there goes into layer `idx`."""
        self._import_into = idx
        try:
            self._open_import_dialog()
        finally:
            self._import_into = None

    def _clear_layer(self, idx: int) -> None:
        if idx <= 0 or idx >= len(self.keymap):
            return
        ans = QMessageBox.question(
            self, "Clear layer",
            f"Set every button of {self.layer_names[idx]} to transparent (▽, does what layer 0 does)?\n"
            "Undo can bring it back.",
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        new = [list(r) for r in self.keymap]
        new[idx] = [0x0001] * len(new[idx])
        self._write_full_keymap(new, status_msg=f"Cleared layer {idx}.")
