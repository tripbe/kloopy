"""The Gestures page of the panel: short and long flicks, the layers they work on."""

from __future__ import annotations

import html
from typing import Dict, List, Optional

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QButtonGroup, QCheckBox, QFormLayout, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QPushButton, QSpinBox,
    QVBoxLayout, QWidget,
)

from . import platform_support
from .basic_ui import ActionTiles, heading, muted
from .basic_words import FLICKS
from .custom_channel import GESTURE_DIRECTIONS, LONG_MAX, LONG_MIN, recommended_gestures
from .explain import add_to_title, HelpButton
from .explain_pictures import GesturePicture, Movie
from .gesture_compass import GestureCompassWidget
from .help_window import GESTURES
from .keycodes import action_label, describe_keycode, gesture_tap_problem, wheel_turn_problem
from .layer_views import layer_short_name


class GesturesPanelMixin:
    """The Gestures page, for CustomFirmwarePanel."""

    def _build_gestures_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)

        # per-layer firmware: whose gestures the compass shows
        self.lbl_gest_layer = QLabel()
        self.lbl_gest_layer.setWordWrap(True)
        self.lbl_gest_layer.setVisible(False)
        v.addWidget(self.lbl_gest_layer)

        top = QHBoxLayout()
        self.compass = GestureCompassWidget()
        self.compass.directionSelected.connect(self._on_gesture_dir_selected)
        self.compass.actionDropped.connect(self._on_gesture_dropped)
        self.compass.menuRequested.connect(self.gestureMenuRequested.emit)
        # the same wheel once more, beside the picture on other pages (pages.py); who shows it connects the rest
        self.side_compass = GestureCompassWidget()
        self.side_compass.setMinimumSize(210, 118)
        self.side_compass.menuRequested.connect(self.gestureMenuRequested.emit)
        for wheel in (self.compass, self.side_compass):
            wheel.swapped.connect(self.swap_gestures)
            wheel.refused.connect(self.statusMessage.emit)
        self._gest_left = QVBoxLayout()  # expert mode: the options are under the wheel
        self._gest_left.addWidget(self._build_long_switch())
        self._gest_left.addWidget(self.compass, stretch=1)
        top.addLayout(self._gest_left, stretch=1)

        self.gest_right = QWidget()
        right = self._gest_side = QVBoxLayout(self.gest_right)
        right.setContentsMargins(0, 0, 0, 0)
        self.lbl_gest_title, self.lbl_gest_how = heading("Gestures"), muted("")
        right.addWidget(self.lbl_gest_title)
        right.addWidget(self.lbl_gest_how)
        self.lbl_gest_pick = heading("", 1.05)
        self.lbl_gest_pick.setTextFormat(Qt.TextFormat.PlainText)
        right.addWidget(self.lbl_gest_pick)
        self.gest_tiles = ActionTiles(gestures=True)
        self.gest_tiles.chosen.connect(lambda code: self.set_gesture(self._selected_gesture_dir, code))
        self.gest_tiles.shortcutRequested.connect(self._pick_gesture_action)
        right.addWidget(self.gest_tiles)
        self.gest_picker_slot = QVBoxLayout()  # expert mode: the full list of actions (pages.py)
        right.addLayout(self.gest_picker_slot, stretch=1)

        self.gest_options = QWidget()
        opts = QVBoxLayout(self.gest_options)
        opts.setContentsMargins(0, 0, 0, 0)
        opt_box = QGroupBox("How gestures work")
        add_to_title(opt_box, HelpButton(GESTURES, "How gestures work", lambda: Movie(GesturePicture())))
        of = QFormLayout(opt_box)
        self.chk_gest_enabled = QCheckBox("Gestures on")
        self.chk_gest_4way = QCheckBox("Four directions only")
        self.chk_gest_4way.setToolTip("Only the four main directions: prevents diagonal mis-flicks")
        self.chk_gest_blink = QCheckBox("Blink the LED ring when a gesture is made")
        self.spn_gest_thresh = QSpinBox()
        self.spn_gest_thresh.setRange(10, 240)
        self.spn_gest_thresh.setSuffix(" counts")

        for chk in (self.chk_gest_enabled, self.chk_gest_4way, self.chk_gest_blink):
            chk.toggled.connect(self._on_gesture_opts_changed)
        self.spn_gest_off = QSpinBox()
        self.spn_gest_off.setRange(0, 30)
        self.spn_gest_off.setSpecialValueText("never")
        self.spn_gest_off.setSuffix(" s without movement")
        self.spn_gest_off.setToolTip("“Gestures on / off” switches itself off when the ball rests this long.\n"
                                     "Layers where the ball always makes gestures don't use it.")
        self.chk_gest_button = QCheckBox("Any trackball button ends it")
        self.chk_gest_button.setToolTip("For “Gestures on / off”: the button then does nothing else.\n"
                                        "Layers where the ball always makes gestures are left out, because their "
                                        "buttons have to work.")
        self.chk_gest_button.toggled.connect(self._on_gesture_opts_changed)
        for spn in (self.spn_gest_thresh, self.spn_gest_off):
            spn.valueChanged.connect(self._on_gesture_opts_changed)

        # full-width rows: an empty label column next to them made the tab wider than needed
        of.addRow(self.chk_gest_enabled)
        of.addRow(self.chk_gest_4way)
        of.addRow(self.chk_gest_blink)
        of.addRow("Flick distance:", self.spn_gest_thresh)
        of.addRow("“Gestures on / off” ends after:", self.spn_gest_off)
        of.addRow(self.chk_gest_button)
        opts.addWidget(opt_box)
        opts.addWidget(self._build_long_box())

        # the set for this computer's desktop (Windows 11 or KDE Plasma 6); app-side only
        gest_name, _ = recommended_gestures(platform_support.desktop())
        btn_kde_gest = QPushButton(f"Load Recommended {gest_name} Gestures")
        btn_kde_gest.clicked.connect(self._load_kde_gestures)
        opts.addWidget(btn_kde_gest)
        self._btn_kde_gest = btn_kde_gest
        self.chk_guide = QCheckBox("Show the gestures on the screen")
        self.chk_guide.setToolTip("The gesture guide: they appear at the pointer while the gesture button is held")
        opts.addWidget(self.chk_guide)
        self.btn_training = QPushButton("Training…")
        self.btn_training.setToolTip("Short exercises: the directions, your own gestures, and scrolling with the ball")
        self.btn_training.clicked.connect(self.trainingRequested.emit)
        line = QHBoxLayout()
        line.addWidget(self.btn_training)
        line.addStretch()
        opts.addLayout(line)
        opts.addWidget(self._build_gesture_layers_box())
        right.addWidget(self.gest_options)
        right.addStretch(0)

        top.addWidget(self.gest_right, stretch=1)
        v.addLayout(top)
        return w

    def _build_long_switch(self) -> QWidget:
        """Which actions the wheel shows: those of short or of long flicks."""
        self.long_switch = QWidget()
        h = QHBoxLayout(self.long_switch)
        h.setContentsMargins(0, 0, 0, 0)
        self._long_group = QButtonGroup(self)
        for i, (text, tip) in enumerate((("Short flicks", "What the gestures do as usual"),
                                         ("Long flicks", "What they do when the ball goes further"))):
            b = QPushButton(text)
            b.setCheckable(True)
            b.setToolTip(tip)
            self._long_group.addButton(b, i)
            h.addWidget(b)
        h.addStretch()
        self._long_group.button(0).setChecked(True)
        self._long_group.idClicked.connect(self._on_long_shown)
        self.long_switch.hide()
        return self.long_switch

    def _build_long_box(self) -> QWidget:
        """Firmware with long flicks only (LongFlicks)."""
        self.long_box = QGroupBox("Long flicks")
        f = QFormLayout(self.long_box)
        self.chk_long = QCheckBox("A long flick can do something else")
        self.chk_long.setToolTip("Off: a flick does the same, however far the ball goes. Your long actions are kept.")
        self.chk_long.toggled.connect(self._on_long_changed)
        self.spn_long = QSpinBox()
        self.spn_long.setRange(LONG_MIN, LONG_MAX)
        self.spn_long.setSingleStep(10)
        self.spn_long.setSuffix(" counts")
        self.spn_long.setToolTip("How far the ball has to go. “Short and long” in the training finds your value.\n"
                                 "It depends on the pointer speed (DPI), like the flick distance.")
        self.spn_long.valueChanged.connect(self._on_long_changed)
        f.addRow(self.chk_long)
        f.addRow("Long from:", self.spn_long)
        self.lbl_long = muted("Choose “Long flicks” above the wheel, then an action for a direction. A direction without "
                              "a long action does its short one.")
        f.addRow(self.lbl_long)
        return self.long_box

    @property
    def _has_long(self) -> bool:
        return bool(getattr(getattr(self, "client", None), "has_long", False)) and self.cfg.long is not None

    @property
    def shows_long(self) -> bool:
        """The wheel shows the long flicks' actions, and choosing one changes those."""
        return self._has_long and self.cfg.long.on and self._long_group.checkedId() == 1

    def _long_below(self, idx: int) -> int:
        """Layer 0's long action, which the firmware takes where this layer's direction is transparent; else 0."""
        return self.cfg.long.keys[0][idx] if self._current_layer and self._gestures_below.get(idx) == 0 else 0

    def _show_long(self) -> None:
        self.long_box.setVisible(self._has_long)
        self.long_switch.setVisible(self._has_long and self.cfg.long.on)
        self.spn_long.setEnabled(self.chk_long.isChecked())

    def _on_long_changed(self) -> None:
        if self._syncing or not self._has_long:
            return
        self.cfg.long.on, self.cfg.long.limit = self.chk_long.isChecked(), self.spn_long.value()
        if not self.cfg.long.on:
            self._long_group.button(0).setChecked(True)
        self._show_long()
        self._refresh_compass()
        self.configEdited.emit()

    def _on_long_shown(self) -> None:
        self._refresh_compass()
        self.gestureSelected.emit(self._selected_gesture_dir)  # the list marks the action that is set

    def _build_gesture_layers_box(self) -> QWidget:
        """Layers on which the ball makes gestures by itself (firmware with more settings memory)."""
        self.gest_layers_box = QGroupBox("Ball makes gestures on these layers")
        v = QVBoxLayout(self.gest_layers_box)
        v.addWidget(muted("No gesture button needed: while such a layer is the top one, flicks of the ball are "
                          "gestures and the pointer stays where it is. They don't end at rest."))
        grid = QGridLayout()
        self._gest_layer_chks: Dict[int, QCheckBox] = {}
        for i in range(1, 8):
            chk = self._gest_layer_chks[i] = QCheckBox(f"Layer {i}")
            chk.toggled.connect(self._on_gesture_layer_toggled)
            grid.addWidget(chk, (i - 1) // 2, (i - 1) % 2)
        v.addLayout(grid)
        self.lbl_gest_layers_warn = QLabel()
        self.lbl_gest_layers_warn.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_gest_layers_warn.setWordWrap(True)
        self.lbl_gest_layers_warn.hide()
        v.addWidget(self.lbl_gest_layers_warn)
        return self.gest_layers_box

    def _on_gesture_layer_toggled(self) -> None:
        if self._syncing or not self._has_more:
            return
        self.cfg.more.gesture_layers = self._checked_gesture_layers()
        self.configEdited.emit()  # what a layer can do has changed: is there still a way back?

    def _checked_gesture_layers(self) -> List[int]:
        return [i for i, chk in self._gest_layer_chks.items() if chk.isChecked()]

    def show_gesture_layers(self, names: List[str], stuck: Dict[int, str], base: int) -> None:
        """Names for the check boxes, and a warning for the layers you couldn't leave."""
        warn = []
        for i, chk in self._gest_layer_chks.items():
            chk.setVisible(i < len(names))
            if i >= len(names):
                continue
            chk.setText(f"{i} · {layer_short_name(i, names[i])}".replace("&", "&&"))
            # the base layer of a left-handed A+: the pointer would never move
            chk.setEnabled(i != base or chk.isChecked())
            chk.setToolTip("The trackball starts on this layer, so the pointer would not move at all."
                           if i == base else "")
            if chk.isChecked() and i == base:
                warn.append(f"⚠ The trackball starts on layer {i}: the pointer doesn't move there.")
            elif chk.isChecked() and i in stuck:
                warn.append(f"⚠ You can get stuck on layer {i}: {stuck[i]}.")
        self.lbl_gest_layers_warn.setText("\n".join(warn))
        self.lbl_gest_layers_warn.setVisible(bool(warn))

    def set_layer_gestures(self, layer: int, codes: List[int], title: str,
                           names: Optional[Dict[int, str]] = None, trigger: str = "",
                           inherited: Optional[Dict[int, int]] = None) -> None:
        """inherited: direction → the layer a transparent one takes its action from.
        Per-layer firmware: the 8 gesture actions in effect on `layer` (transparent cells
        already resolved), shown in the compass instead of the unused global table."""
        self._layer_codes = list(codes[:8])
        self._layer_gesture_names = dict(names or {})
        self._gestures_below = dict(inherited or {})
        self.lbl_gest_layer.setText(f"<b>Gestures on layer {layer}</b>" + (f" · {html.escape(title)}" if title else "")
                                    + (f"<br>{html.escape(trigger)}." if trigger else ""))
        self._refresh_compass()

    def _compass_codes(self) -> List[int]:
        if self.shows_long:
            return self.cfg.long.keys[self._current_layer]
        if getattr(self, "_per_layer", False) and getattr(self, "_layer_codes", None):
            return self._layer_codes
        return self.cfg.gestures.keycodes

    def _refresh_compass(self) -> None:
        if self.shows_long:
            own = self._compass_codes()
            codes = [code or self._long_below(i) for i, code in enumerate(own)]
            for wheel in (self.compass, self.side_compass):
                wheel.set_state(codes, self.chk_gest_4way.isChecked(), self._selected_gesture_dir,
                                {i: "as short" for i, code in enumerate(codes) if not code},
                                [i for i, code in enumerate(own) if not code])
            self._show_gesture_choice()
            return
        for wheel in (self.compass, self.side_compass):
            wheel.set_state(self._compass_codes(), self.chk_gest_4way.isChecked(), self._selected_gesture_dir,
                            getattr(self, "_layer_gesture_names", {}) if getattr(self, "_per_layer", False) else {},
                            self._gestures_below if self._per_layer else ())

        self._show_gesture_choice()

    def _show_gesture_choice(self) -> None:
        """The selected direction above the tiles, and its action framed."""
        idx = self._selected_gesture_dir
        if self.chk_gest_4way.isChecked() and idx & 1:
            idx = self._selected_gesture_dir = 0  # as the wheel does
        code = self._compass_codes()[idx]
        if self.shows_long:
            self.lbl_gest_pick.setText(f"{GESTURE_DIRECTIONS[idx][2]}, long: "
                                       + (action_label(code)[0] if code else
                                          f"{action_label(self._long_below(idx))[0]} (from layer 0)" if self._long_below(idx)
                                          else "does the same as a short one"))
            self.gest_tiles.set_current(code, True)
            return
        names = getattr(self, "_layer_gesture_names", {}) if self._per_layer else {}
        where = GESTURE_DIRECTIONS[idx][2] if getattr(self, "_expert", True) else f"Flick {FLICKS[idx]}"
        self.lbl_gest_pick.setText(f"{where}: {names.get(idx) or action_label(code)[0]}"
                                   + (f" (transparent: from layer {self._gestures_below[idx]})"
                                      if self._per_layer and idx in self._gestures_below else ""))
        self.gest_tiles.set_current(code, True)

    def set_gesture(self, idx: int, code: int) -> None:
        """Give a direction an action: from the tiles, the list or a drop on the wheel."""
        problem = gesture_tap_problem(code)
        if problem:
            self.statusMessage.emit(f"A gesture only taps its action: {describe_keycode(code)} won't work ({problem}).")
            return
        if self.shows_long:
            problem = wheel_turn_problem(code, True)  # sent the same way
            if problem:
                self.statusMessage.emit(f"{describe_keycode(code)} won't work for a long flick ({problem}).")
                return
            self._selected_gesture_dir = idx
            self.cfg.long.keys[self._current_layer][idx] = 0 if code == 0x0001 else code
            self._refresh_compass()
            self.configEdited.emit()
            return
        self._selected_gesture_dir = idx
        if self._per_layer:
            self.gestureCellAssigned.emit(idx, code)
            return
        self.cfg.gestures.keycodes[idx] = code
        self._refresh_compass()

    def swap_gestures(self, a: int, b: int) -> None:
        """One direction was dragged onto another."""
        self._selected_gesture_dir = b
        if self._per_layer and not self.shows_long:
            self.gestureCellsSwapped.emit(a, b)
            return
        if self.shows_long:
            keys = self.cfg.long.keys[self._current_layer]
            does = {i: keys[i] or self._long_below(i) for i in (a, b)}
            if any(not does[other] and self._long_below(i) for i, other in ((a, b), (b, a))):
                self._refresh_compass()
                self.statusMessage.emit("Not swapped: one of them has no long flick here, and layer 0's would take its place.")
                return
            for i, other in ((a, b), (b, a)):
                keys[i] = 0 if does[other] == self._long_below(i) else does[other]
        else:
            keys = self.cfg.gestures.keycodes
            keys[a], keys[b] = keys[b], keys[a]
        self._refresh_compass()
        self.configEdited.emit()
        self.statusMessage.emit(f"Swapped the {'long ' if self.shows_long else ''}gestures "
                                f"{GESTURE_DIRECTIONS[a][2]} and {GESTURE_DIRECTIONS[b][2]}.")

    def show_long(self, on: bool) -> None:
        """What the wheels show, chosen beside the picture."""
        self._long_group.button(1 if on else 0).setChecked(True)
        self._refresh_compass()

    def _on_gesture_dropped(self, idx: int, code: int) -> None:
        if self.midi_key_for is not None:  # a knob dragged from the MIDI controls page: up or down?
            code = self.midi_key_for(code)
        if code is not None:
            self.set_gesture(idx, code)

    def _pick_gesture_action(self) -> None:
        if self.pick_keycode is None:
            return
        idx = self._selected_gesture_dir
        code = self.pick_keycode(f"Gesture {GESTURE_DIRECTIONS[idx][2]}: action")
        if code is not None:
            self.set_gesture(idx, code)

    def _on_gesture_dir_selected(self, idx: int) -> None:
        self._selected_gesture_dir = idx
        self._show_gesture_choice()
        self.gestureSelected.emit(self._selected_gesture_dir)

    def select_gesture(self, idx: int) -> int:
        """Select a direction from outside; returns the one selected (four directions only: no diagonals)."""
        self._selected_gesture_dir = idx
        self._refresh_compass()
        return self._selected_gesture_dir

    @property
    def selected_gesture(self) -> int:
        return self._selected_gesture_dir

    def gesture_code(self) -> int:
        """The action of the selected direction."""
        return self._compass_codes()[self._selected_gesture_dir]

    def refresh_action_names(self) -> None:
        """The user renamed an action: show it on the gesture wheel and the tap/hold slots."""
        self._th_refresh_list()
        self._th_slot_selected(self.th_list.currentRow())
        # only what shows names: walking all children also met Qt's internal ones, which can be
        # deleted meanwhile (a rare crash)
        self.compass.update()
        self.side_compass.update()

    def _on_gesture_opts_changed(self) -> None:
        if self._syncing:
            return
        self._refresh_compass()

    def _load_kde_gestures(self) -> None:
        """Load the recommended set for this computer (name kept: tests and callers use it)."""
        name, keycodes = recommended_gestures(platform_support.desktop())
        self.cfg.gestures.keycodes = list(keycodes)
        self._refresh_compass()
        self.statusMessage.emit(f"Loaded {name} gesture defaults.")
