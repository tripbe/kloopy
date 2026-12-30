"""The Scroll Wheels page of the panel (A+)."""

from __future__ import annotations

from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QFormLayout, QGroupBox, QLineEdit, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from .custom_channel import WHEEL_MODE_CUSTOM_KEYS, WHEEL_MODE_LABELS
from .explain import add_to_title, HelpButton, label_with_help
from .help_window import WHEEL_RESOLUTION, WHEEL_TURNING
from .keycodes import describe_keycode, format_keycode, parse_keycode, wheel_turn_problem
from .plain_text import QMessageBox


class WheelsPanelMixin:
    """The Scroll Wheels page, for CustomFirmwarePanel."""

    def _build_wheels_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)

        layer_box = self.wheel_layer_box = QGroupBox("Turning the wheels, layer by layer")
        add_to_title(layer_box, self.wheel_turning_help())
        lf = QFormLayout(layer_box)

        self.wheel_layer_combo = QComboBox()
        for i in range(8):
            self.wheel_layer_combo.addItem(f"Layer {i}")
        self.wheel_layer_combo.currentIndexChanged.connect(self._on_wheel_layer_switched)
        lf.addRow("Layer:", self.wheel_layer_combo)

        self.cmb_left_wheel_mode = QComboBox()
        self.cmb_right_wheel_mode = QComboBox()
        for code, lbl in WHEEL_MODE_LABELS:
            self.cmb_left_wheel_mode.addItem(lbl, code)
            self.cmb_right_wheel_mode.addItem(lbl, code)
        self.cmb_left_wheel_mode.currentIndexChanged.connect(self._on_wheel_layer_edited)
        self.cmb_right_wheel_mode.currentIndexChanged.connect(self._on_wheel_layer_edited)

        self.edt_left_cw = QLineEdit()
        self.edt_left_ccw = QLineEdit()
        self.edt_right_cw = QLineEdit()
        self.edt_right_ccw = QLineEdit()
        for edt in (self.edt_left_cw, self.edt_left_ccw, self.edt_right_cw, self.edt_right_ccw):
            edt.setPlaceholderText("e.g. ctrl+meta+right or LCG(KC_RGHT)")
            edt.editingFinished.connect(self._on_wheel_layer_edited)

        lf.addRow("#7 Left Wheel Mode:", self.cmb_left_wheel_mode)
        lf.addRow("  Left Turn CW Key:", self._with_preset_picker(self.edt_left_cw))
        lf.addRow("  Left Turn CCW Key:", self._with_preset_picker(self.edt_left_ccw))
        lf.addRow("#8 Right Wheel Mode:", self.cmb_right_wheel_mode)
        lf.addRow("  Right Turn CW Key:", self._with_preset_picker(self.edt_right_cw))
        lf.addRow("  Right Turn CCW Key:", self._with_preset_picker(self.edt_right_ccw))
        v.addWidget(layer_box)

        glob_box = QGroupBox("Scroll wheels")
        gf = QFormLayout(glob_box)
        self.spn_vert_div = QSpinBox()
        self.spn_vert_div.setRange(1, 32)
        self.spn_vert_div.setToolTip("Scroll divisor: 1 is the fastest (default 4)")
        self.spn_horiz_div = QSpinBox()
        self.spn_horiz_div.setRange(1, 32)
        self.spn_horiz_div.setToolTip("Scroll divisor: 1 is the fastest (default 2)")
        self.spn_key_tick = QSpinBox()
        self.spn_key_tick.setRange(60, 2000)
        self.spn_key_tick.setSingleStep(20)
        self.spn_vol_tick = QSpinBox()
        self.spn_vol_tick.setRange(40, 1500)
        self.spn_vol_tick.setSingleStep(20)
        self.spn_deadzone = QSpinBox()
        self.spn_deadzone.setRange(40, 512)
        self.spn_deadzone.setSingleStep(8)

        self.cmb_hires = QComboBox()
        self.cmb_hires.addItems(["Auto (Hi-Res on Linux/Windows)", "Force Hi-Res Smooth", "Hi-Res Off (one notch per tick)"])
        self.chk_inv_left = QCheckBox("Invert Left Wheel direction")
        self.chk_inv_right = QCheckBox("Invert Right Wheel direction")
        self.chk_suppress_press = QCheckBox("Suppress wheel scroll while wheel button is pressed")

        # Speed sliders: slow … fast, kept in step with the divisor next to them
        self.sld_vert_speed = self._speed_slider(self.spn_vert_div)
        self.sld_horiz_speed = self._speed_slider(self.spn_horiz_div)
        gf.addRow("Vertical scroll speed:", self._slider_row(self.sld_vert_speed, self.spn_vert_div))
        gf.addRow("Horizontal scroll speed:", self._slider_row(self.sld_horiz_speed, self.spn_horiz_div))
        gf.addRow(label_with_help("Scroll resolution:", HelpButton(WHEEL_RESOLUTION, "Scroll resolution"),
                                  self.cmb_hires), self.cmb_hires)

        self.btn_wheel_adv = QPushButton("Advanced ▸")
        self.btn_wheel_adv.setCheckable(True)
        self.btn_wheel_adv.setFlat(True)
        gf.addRow("", self.btn_wheel_adv)
        self.wheel_adv_box = QGroupBox("Advanced")
        af = QFormLayout(self.wheel_adv_box)
        af.addRow("Arrow / Custom keycode tick size:", self.spn_key_tick)
        af.addRow("Volume tick size:", self.spn_vol_tick)
        af.addRow("Resting deadzone:", self.spn_deadzone)
        self.wheel_adv_box.setVisible(False)
        self.btn_wheel_adv.toggled.connect(
            lambda on: (self.wheel_adv_box.setVisible(on),
                        self.btn_wheel_adv.setText("Advanced ▾" if on else "Advanced ▸"))
        )
        gf.addRow("", self.chk_inv_left)
        gf.addRow("", self.chk_inv_right)
        gf.addRow("", self.chk_suppress_press)
        v.addWidget(glob_box)
        v.addWidget(self.wheel_adv_box)
        v.addStretch(1)
        return w

    @staticmethod
    def wheel_turning_help() -> HelpButton:
        return HelpButton(WHEEL_TURNING, "Turning the wheels")

    def _populate_wheel_layer_fields(self, idx: int) -> None:
        if not (0 <= idx < 8):
            return
        was = self._syncing
        self._syncing = True
        try:
            wl = self.cfg.wheels.layers[idx]
            self.cmb_left_wheel_mode.setCurrentIndex(wl.left_mode)
            self.edt_left_cw.setText(format_keycode(wl.left_cw))
            self.edt_left_ccw.setText(format_keycode(wl.left_ccw))
            self.cmb_right_wheel_mode.setCurrentIndex(wl.right_mode)
            self.edt_right_cw.setText(format_keycode(wl.right_cw))
            self.edt_right_ccw.setText(format_keycode(wl.right_ccw))
            self._update_wheel_custom_key_enables()
        finally:
            self._syncing = was

    def _update_wheel_custom_key_enables(self) -> None:
        l_custom = self.cmb_left_wheel_mode.currentData() == WHEEL_MODE_CUSTOM_KEYS
        r_custom = self.cmb_right_wheel_mode.currentData() == WHEEL_MODE_CUSTOM_KEYS
        self.edt_left_cw.parentWidget().setEnabled(l_custom)
        self.edt_left_ccw.parentWidget().setEnabled(l_custom)
        self.edt_right_cw.parentWidget().setEnabled(r_custom)
        self.edt_right_ccw.parentWidget().setEnabled(r_custom)

    def _save_current_wheel_layer_fields(self, tell: bool = False) -> None:
        idx = self.wheel_layer_combo.currentIndex()
        if not (0 <= idx < 8):
            return
        wl = self.cfg.wheels.layers[idx]
        wl.left_mode = int(self.cmb_left_wheel_mode.currentData() or 0)
        wl.right_mode = int(self.cmb_right_wheel_mode.currentData() or 0)
        for attr, edt in (
            ("left_cw", self.edt_left_cw),
            ("left_ccw", self.edt_left_ccw),
            ("right_cw", self.edt_right_cw),
            ("right_ccw", self.edt_right_ccw),
        ):
            self.take_wheel_key(wl, attr, edt.text(), tell)

    def take_wheel_key(self, wl, attr: str, text: str, tell: bool = False) -> None:
        """A typed keycode for a wheel; what can't be read or doesn't work there changes nothing."""
        try:
            code = parse_keycode(text)
        except ValueError:
            return
        tel = self.telemetry
        problem = wheel_turn_problem(code, tel is not None and tel.has_layer_step)
        if problem is None:
            setattr(wl, attr, code)
        elif tell and code != getattr(wl, attr):
            QMessageBox.information(self, "Not Possible",
                                    f"{describe_keycode(code)} doesn't work when a wheel turns: {problem}.")

    def _on_wheel_layer_switched(self, idx: int) -> None:
        if self._syncing:
            return
        self._populate_wheel_layer_fields(idx)

    def _on_wheel_layer_edited(self) -> None:
        if self._syncing:
            return
        self._update_wheel_custom_key_enables()
        self._save_current_wheel_layer_fields(tell=True)
        self._populate_wheel_layer_fields(self.wheel_layer_combo.currentIndex())  # what was refused goes
        self.configEdited.emit()
