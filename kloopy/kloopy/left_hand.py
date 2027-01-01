"""The window's side of left-hand mode and of a layer's defaults (the logic is in handedness.py).

The hand is changed by rewriting the layout, never by a setting alone: the "Left-handed" boxes only
show what is on the trackball, and a click on one comes here.
"""

from __future__ import annotations

import copy
import hashlib
import time
from types import SimpleNamespace
from typing import List, Set

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QCheckBox, QDialog, QDialogButtonBox, QLabel, QVBoxLayout

from .custom_channel import WheelLayerConfig
from .firmware_list import running_options
from .handedness import (
    LayerDefaults, can_mirror, is_old_left_layer, layer_defaults, left_layer_to_base, mirror_profile, mirror_row,
    mirror_wheel,
)
from .layer_transfer import layer_is_left
from .layer_views import layer_short_name
from .plain_text import QMessageBox

OFFERS_KEY = "hand_offers"  # what was offered already, as "trackball:offer" (see _offer_id)
OFFER_MS = 700
# what layers 0 and 1 of the A+ were called before 0.6: not names a user gave
OLD_DEFAULT_NAMES = {0: "Base (Right)", 1: "Base (Left)"}


class RestoreLayerDialog(QDialog):
    """Which parts of a layer go back to their defaults."""

    def __init__(self, parent, title: str, parts) -> None:
        """parts: (key, text) for what this trackball has."""
        super().__init__(parent)
        self.setWindowTitle("Restore defaults")
        v = QVBoxLayout(self)
        v.addWidget(QLabel(f"Put these back to how the firmware ships them, on {title}:"))
        self.boxes = {}
        for key, text in parts:
            box = self.boxes[key] = QCheckBox(text)
            box.setChecked(True)
            box.toggled.connect(self._update)
            v.addWidget(box)
        v.addWidget(QLabel("Everything is backed up first; Undo brings it back."))
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.ok_button = bb.button(QDialogButtonBox.StandardButton.Ok)
        self.ok_button.setText("Restore")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def _update(self) -> None:
        self.ok_button.setEnabled(bool(self.chosen()))

    def chosen(self) -> Set[str]:
        return {key for key, box in self.boxes.items() if box.isChecked()}


class LeftHandMixin:
    """For the main window."""

    def _init_left_hand(self) -> None:
        self._offer_due = False
        self._offer_timer = QTimer(self)
        self._offer_timer.setInterval(OFFER_MS)
        self._offer_timer.timeout.connect(self._offer_tick)
        self.custom_fw_panel.handRequested.connect(self.change_hand)

    # ---- which hand, and what follows from it ------------------------------
    def _hardware(self):
        return self.custom_fw_panel.cfg.hardware if self._has_custom_fw and can_mirror(self.model) else None

    def _is_left(self) -> bool:
        hw = self._hardware()
        return hw is not None and (hw.mirrored or hw.left_handed)

    def _starts_on_layer_1(self) -> bool:
        """The older way for the left hand: layer 1 as the base layer."""
        hw = self._hardware()
        return hw is not None and hw.left_handed

    def _fixed_layers(self) -> Set[int]:
        """Layers with a job of their own: Ploopy's firmware keeps layer 1 for the left hand."""
        reserved = can_mirror(self.model) and (not self._has_custom_fw or self._starts_on_layer_1())
        return {0, 1} if reserved else {0}

    def _layer_defaults(self, layer: int) -> LayerDefaults:
        hw = self._hardware()
        if layer == 1 and self._starts_on_layer_1():  # the base layer: it can't be empty
            old = layer_defaults(self.model, 1, False, stock=True)
            return old._replace(wheel=mirror_wheel(layer_defaults(self.model, 0, False).wheel))
        return self._shipped(layer, hw is not None and hw.mirrored)

    def _shipped(self, layer: int, left: bool = False) -> LayerDefaults:
        """The layer as the firmware on the trackball ships it."""
        options = running_options(self.model, self.custom_fw_panel.telemetry) if self._has_custom_fw else {}
        return layer_defaults(self.model, layer, left, stock=not self._has_custom_fw,
                              click_gesture=bool(options.get("nano_click_gesture")))

    def _default_layer_name(self, layer: int) -> str:
        return self._layer_defaults(layer).name

    def _is_default_name(self, layer: int, short: str) -> bool:
        """`short` is no name of the user's: this or an older version's default."""
        return (short in ("", layer_short_name(layer, self._default_layer_name(layer)), f"Layer {layer}")
                or (can_mirror(self.model) and short in (
                    OLD_DEFAULT_NAMES.get(layer), layer_short_name(layer, self.model.layer_names[layer])
                    if layer < len(self.model.layer_names) else None)))

    def _ask(self, title: str, text: str, yes: str, no: str = "Cancel") -> bool:
        box = QMessageBox(QMessageBox.Icon.Question, title, text, parent=self)
        ok = box.addButton(yes, QMessageBox.ButtonRole.AcceptRole)
        box.addButton(no, QMessageBox.ButtonRole.RejectRole)
        box.exec()
        return box.clickedButton() is ok

    # ---- changing it -------------------------------------------------------
    def change_hand(self) -> bool:
        """A click on "Left-handed"."""
        hw = self._hardware()
        if hw is None or self._blocked_in_preview("Changing the hand"):
            return False
        if hw.left_handed:
            return self._convert_left_layer()
        hand = "right" if hw.mirrored else "left"
        if not self._ask(
                f"Set up for the {hand} hand",
                "The buttons and both wheels change sides on every layer. Back and Forward keep their order, and "
                "gestures stay as they are.\n\nEverything is backed up first; Undo brings it back.",
                "Change sides") or not self._confirm_unsaved("changing the hand"):
            return False
        new = self._snapshot()
        mirror_profile(self.model, new.profile)
        return self._write_layers(new, f"{hand}_hand", f"Set up for the {hand} hand.")

    def _convert_left_layer(self) -> bool:
        if not self._ask(
                "Left-handed setup",
                "This trackball uses the older left-hand setting: it starts on layer 1 instead of layer 0. Kloopy can "
                "change it, so that you start on layer 0 and layer 1 is free.\n\n"
                "Your left-hand layer moves from layer 1 to layer 0 and replaces the right-hand one there. The other "
                "layers stay as they are.\n\nEverything is backed up first; Undo brings it back.",
                "Convert", "Not now") or not self._confirm_unsaved("converting"):
            return False
        new = self._snapshot()
        left_layer_to_base(new.profile)
        if 1 in new.layer_names:
            new.layer_names[0] = new.layer_names.pop(1)
        new.layer_action_names[0] = new.layer_action_names.pop(1, {})
        if not self._write_layers(new, "left_hand_layer", "Converted: you start on layer 0, and layer 1 is free."):
            return False
        if self.current_layer == 1:
            self.layer_combo.setCurrentIndex(0)
        return True

    def _clear_old_left_layer(self) -> bool:
        if not self._ask(
                "Layer 1 is free now",
                "Layer 1 still has the left-handed layout from older firmware, which you don't use. “Layer up” and "
                "“Layer down” now stop there. Clear it?\n\nEverything is backed up first; Undo brings it back.",
                "Clear layer 1", "Not now") or not self._confirm_unsaved("clearing layer 1"):
            return False
        new = self._snapshot()
        new.profile.keymap[1] = [0x0001] * len(new.profile.keymap[1])
        new.profile.custom_config.wheels.layers[1] = WheelLayerConfig()
        return self._write_layers(new, "clear_layer_1", "Cleared layer 1.")

    # ---- offers after connecting -------------------------------------------
    def _queue_hand_offer(self) -> None:
        self._offer_due = self._has_custom_fw and can_mirror(self.model)
        if self._offer_due:
            self._offer_timer.start()

    def _offer_id(self, kind: str) -> str:
        """Each trackball is asked for itself. Its serial number is kept only as a short hash."""
        serial = getattr(self, "_serial", None)
        which = hashlib.sha256(serial.encode()).hexdigest()[:12] if serial else f"model:{self.model.model_id}"
        return f"{which}:{kind}"

    def _hand_offer(self) -> str:
        """What to offer: "convert", "clear" or ""."""
        hw = self._hardware()
        if hw is None:
            return ""
        kind = "convert" if hw.left_handed else "clear" if is_old_left_layer(
            SimpleNamespace(custom_config=self.custom_fw_panel.cfg, keymap=self.keymap)) else ""
        asked = self.profile_store.load_ui_state().get(OFFERS_KEY)
        return "" if isinstance(asked, list) and self._offer_id(kind) in asked else kind

    def _offer_tick(self) -> None:
        if not self._offer_due or self._preview is not None:  # leaving a preview connects again
            self._offer_timer.stop()
            return
        if (not self.isVisible() or self.isMinimized() or self._flash_dialog_open()
                or self._busy_here(time.monotonic())):
            return
        self._offer_due = False
        self._offer_timer.stop()
        kind = self._hand_offer()
        if not kind:
            return
        asked = self.profile_store.load_ui_state().get(OFFERS_KEY)
        self.profile_store.update_ui_state(**{
            OFFERS_KEY: (asked if isinstance(asked, list) else []) + [self._offer_id(kind)]})
        self._convert_left_layer() if kind == "convert" else self._clear_old_left_layer()

    # ---- one layer back to its defaults ------------------------------------
    def _restore_layer(self, layer: int) -> bool:
        if not 0 <= layer < len(self.keymap):
            return False
        default = self._layer_defaults(layer)
        wheels = self._has_custom_fw and self.model.has_wheels and default.wheel is not None
        leds = self._leds_editable() and default.color is not None
        dlg = RestoreLayerDialog(self, self.layer_names[layer], [
            part for part, there in (
                (("buttons", "Buttons and gestures" if self.model.gesture_cells_col >= 0 else "Buttons"), True),
                (("wheel", "Wheel turning"), wheels),
                (("led", "LED colour and effect" if self.custom_fw_panel.client is not None
                  and self.custom_fw_panel.client.has_layer_fx else "LED colour"), leds),
                (("name", "Name"), True)) if there])
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return False
        parts = dlg.chosen()
        if not parts or not self._confirm_unsaved("restoring the layer"):
            return False
        new = self._snapshot()
        cfg = new.profile.custom_config
        if "buttons" in parts:
            new.profile.keymap[layer] = list(default.keys)
        if "wheel" in parts:
            cfg.wheels.layers[layer] = copy.deepcopy(default.wheel)
        if "led" in parts:
            cfg.leds.layer_hs[layer] = default.color
            cfg.leds.layer_fx[layer] = "auto"
        if "name" in parts:
            new.layer_names.pop(layer, None)
        return self._write_layers(new, f"restore_layer_{layer}", f"Restored the defaults of layer {layer}.")

    # ---- files -------------------------------------------------------------
    def _hand_note(self, profile) -> str:
        """What to say about the hand of a whole profile before it is loaded."""
        if not can_mirror(self.model):
            return ""
        here, cfg = self._is_left(), profile.custom_config
        if cfg is None:
            return ("The file doesn't say which hand it is for, so the buttons are loaded as they are. Your trackball "
                    "is set up for the left hand." if here else "")
        there = cfg.hardware.mirrored or cfg.hardware.left_handed
        if there == here:
            return ""
        return (f"This profile is for the {'left' if there else 'right'} hand; your trackball is set up for the "
                f"{'left' if here else 'right'} hand now.")

    def _match_hand(self, plan, profile, mapping) -> List[str]:
        """Mirror the imported layers of the other hand, in the plan. Returns what to tell."""
        hw, done = self._hardware(), []
        if hw is None:
            return []
        for src, dst in mapping.items():
            theirs = layer_is_left(profile, src)
            if theirs is None or theirs == layer_is_left(SimpleNamespace(
                    custom_config=self.custom_fw_panel.cfg), dst) or dst not in plan.names:
                continue
            plan.keymap[dst] = mirror_row(self.model, plan.keymap[dst])
            if dst in plan.wheels:
                plan.wheels[dst] = mirror_wheel(plan.wheels[dst])
            done.append(dst)
        if not done:
            return []
        hand = "left" if self._is_left() else "right"
        return [f"Layer{'s' if len(done) > 1 else ''} {', '.join(map(str, sorted(done)))}: mirrored for your {hand} hand."]
