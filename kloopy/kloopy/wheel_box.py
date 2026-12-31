"""What turning a scroll wheel does: the box next to the picture when a wheel is selected (A+)."""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QToolButton, QVBoxLayout, QWidget,
)

from . import platform_support
from .basic_ui import WrappedLabel
from .custom_channel import WHEEL_MODE_CUSTOM_KEYS, WHEEL_MODE_LABELS
from .custom_tabs import CustomFirmwarePanel
from .glyphs import rotation_icon
from .keycodes import format_keycode
from .pages import EXPERT


class WheelBoxMixin:
    """The wheel box of the Buttons page, for MainWindow."""

    def _build_wheel_context_box(self) -> QGroupBox:
        box = QGroupBox("Scroll Wheel Turning Settings")
        v = QVBoxLayout(box)
        v.setContentsMargins(8, 6, 8, 6)
        v.setSpacing(4)

        self.lbl_wheel_ctx_info = WrappedLabel()
        v.addWidget(self.lbl_wheel_ctx_info)

        # Custom FW inline editor row
        self.wheel_ctx_custom_widget = QWidget()
        cf = QVBoxLayout(self.wheel_ctx_custom_widget)
        cf.setContentsMargins(0, 0, 0, 0)
        cf.setSpacing(4)

        # What a click in the Assign pane changes: the press, or one turn direction
        tr = QHBoxLayout()
        tr.addWidget(QLabel("Assign to:"))
        self.wheel_target_group = QButtonGroup(box)
        self.wheel_target_buttons = {}
        for key, title, tip in (
            ("press", "Press", "Actions from the list go to pressing the wheel"),
            ("cw", "Turn", "Actions from the list go to turning clockwise"),
            ("ccw", "Turn", "Actions from the list go to turning counter-clockwise"),
        ):
            b = QPushButton(title)
            if key != "press":
                b.setIcon(rotation_icon(key == "cw"))
            b.setCheckable(True)
            b.setToolTip(tip)
            self.wheel_target_group.addButton(b)
            self.wheel_target_buttons[key] = b
            tr.addWidget(b)
        tr.addWidget(CustomFirmwarePanel.wheel_turning_help())
        self.wheel_target_buttons["press"].setChecked(True)
        self.wheel_target_group.buttonToggled.connect(lambda *_: self._on_wheel_target_changed())
        tr.addStretch(1)
        cf.addLayout(tr)

        # One click sets both directions
        self.wheel_preset_box = QWidget()
        self.wheel_preset_grid = QGridLayout(self.wheel_preset_box)
        self.wheel_preset_grid.setContentsMargins(0, 0, 0, 0)
        self.wheel_preset_grid.setSpacing(3)
        cf.addWidget(self.wheel_preset_box)
        self._wheel_preset_buttons = {}

        self.btn_wheel_advanced = QToolButton()
        self.btn_wheel_advanced.setText("Advanced ▸")
        self.btn_wheel_advanced.setCheckable(True)
        self.btn_wheel_advanced.setAutoRaise(True)
        cf.addWidget(self.btn_wheel_advanced)
        self.wheel_ctx_advanced = QWidget()
        self.wheel_ctx_advanced.setVisible(False)
        self.btn_wheel_advanced.toggled.connect(self._toggle_wheel_advanced)
        adv = QVBoxLayout(self.wheel_ctx_advanced)
        adv.setContentsMargins(0, 0, 0, 0)
        cf.addWidget(self.wheel_ctx_advanced)

        row1 = QHBoxLayout()
        row1.addWidget(QLabel("Turn Mode:"))
        self.cmb_ctx_wheel_mode = QComboBox()
        for code, lbl in WHEEL_MODE_LABELS:
            self.cmb_ctx_wheel_mode.addItem(lbl, code)
        self.cmb_ctx_wheel_mode.currentIndexChanged.connect(self._on_ctx_wheel_edited)
        row1.addWidget(self.cmb_ctx_wheel_mode, stretch=1)

        self.chk_ctx_wheel_invert = QCheckBox("Invert")
        self.chk_ctx_wheel_invert.toggled.connect(self._on_ctx_wheel_edited)
        row1.addWidget(self.chk_ctx_wheel_invert)
        adv.addLayout(row1)

        self.wheel_ctx_keys_row = QWidget()
        kr = QHBoxLayout(self.wheel_ctx_keys_row)
        kr.setContentsMargins(0, 0, 0, 0)
        kr.addWidget(QLabel("CW:"))
        self.edt_ctx_wheel_cw = QLineEdit()
        self.edt_ctx_wheel_cw.setPlaceholderText("e.g. ctrl+meta+right")
        self.edt_ctx_wheel_cw.editingFinished.connect(self._on_ctx_wheel_edited)
        kr.addWidget(self.edt_ctx_wheel_cw, stretch=1)
        kr.addWidget(QLabel("CCW:"))
        self.edt_ctx_wheel_ccw = QLineEdit()
        self.edt_ctx_wheel_ccw.setPlaceholderText("e.g. ctrl+meta+left")
        self.edt_ctx_wheel_ccw.editingFinished.connect(self._on_ctx_wheel_edited)
        kr.addWidget(self.edt_ctx_wheel_ccw, stretch=1)
        adv.addWidget(self.wheel_ctx_keys_row)

        act_row = QHBoxLayout()
        btn_ctx_more = QPushButton("Speed && All Wheel Settings…")
        btn_ctx_more.clicked.connect(self._jump_to_wheel_settings_tab)
        act_row.addWidget(btn_ctx_more)
        act_row.addStretch(1)
        adv.addLayout(act_row)
        v.addWidget(self.wheel_ctx_custom_widget)

        # Stock FW quick KDE scroll row
        self.wheel_ctx_stock_widget = QWidget()
        sr = QHBoxLayout(self.wheel_ctx_stock_widget)
        sr.setContentsMargins(0, 0, 0, 0)
        btn_jump_kde_mouse = QPushButton("KDE Scroll Speed && Direction…")
        btn_jump_kde_mouse.clicked.connect(
            lambda: self.show_page("pointer", self.computer_section)
        )
        btn_jump_custom_fw = QPushButton("Wheel settings…")
        btn_jump_custom_fw.clicked.connect(self._jump_to_wheel_settings_tab)
        sr.addWidget(btn_jump_kde_mouse)
        btn_jump_kde_mouse.setVisible(self._kde_mouse_supported)
        sr.addWidget(btn_jump_custom_fw)
        sr.addStretch(1)
        v.addWidget(self.wheel_ctx_stock_widget)

        box.setVisible(False)
        return box

    def _jump_to_wheel_settings_tab(self) -> None:
        if self.model.model_id == "aplus":
            self.show_page("pointer", self.custom_fw_panel.sections["wheels"])
            self.custom_fw_panel.sync_selected_layer(self.current_layer)

    def _on_ctx_wheel_edited(self) -> None:
        if self._syncing_wheel_ctx or not self._has_custom_fw or self.selected_col not in (6, 7):
            return
        is_right = self.selected_col == 7
        mode = int(self.cmb_ctx_wheel_mode.currentData() or 0)
        self.wheel_ctx_keys_row.setVisible(mode == WHEEL_MODE_CUSTOM_KEYS)

        cfg = self.custom_fw_panel.collect_config_from_ui()
        wl = cfg.wheels.layers[self.current_layer]
        if is_right:
            wl.right_mode = mode
            cfg.wheels.invert_right = self.chk_ctx_wheel_invert.isChecked()
        else:
            wl.left_mode = mode
            cfg.wheels.invert_left = self.chk_ctx_wheel_invert.isChecked()

        side = "right" if is_right else "left"
        for attr, edt in ((f"{side}_cw", self.edt_ctx_wheel_cw), (f"{side}_ccw", self.edt_ctx_wheel_ccw)):
            self.custom_fw_panel.take_wheel_key(wl, attr, edt.text(), tell=True)
        self._store_wheel_config(cfg)

    def _toggle_wheel_advanced(self, on: bool) -> None:
        self.wheel_ctx_advanced.setVisible(on)
        self.btn_wheel_advanced.setText("Advanced ▾" if on else "Advanced ▸")

    def wheel_target(self) -> str:
        """press | cw | ccw: what an action from the Assign pane changes on a selected wheel."""
        if self.selected_col not in (6, 7) or not self._has_custom_fw or self.model.model_id != "aplus":
            return "press"
        for key, b in self.wheel_target_buttons.items():
            if b.isChecked():
                return key
        return "press"

    def _on_wheel_target_changed(self) -> None:
        self._refresh_canvas_and_summary()

    def _store_wheel_config(self, cfg) -> bool:
        """Show `cfg` and take it over without waiting for the settings timer. False: not stored."""
        self.custom_fw_panel.load_config_into_ui(cfg)
        ok = self._settle_settings()
        self._refresh_canvas_and_summary()
        return ok

    def _set_wheel_turn(self, mode: int, cw: Optional[int] = None, ccw: Optional[int] = None) -> None:
        if self.selected_col not in (6, 7) or not self._has_custom_fw:
            return
        side = "right" if self.selected_col == 7 else "left"
        cfg = self.custom_fw_panel.collect_config_from_ui()
        wl = cfg.wheels.layers[self.current_layer]
        if mode == WHEEL_MODE_CUSTOM_KEYS and getattr(wl, f"{side}_mode") != WHEEL_MODE_CUSTOM_KEYS:
            # switching to keys: don't keep stale keys from an earlier setup in the other direction
            if cw is None:
                setattr(wl, f"{side}_cw", 0)
            if ccw is None:
                setattr(wl, f"{side}_ccw", 0)
        setattr(wl, f"{side}_mode", mode)
        if cw is not None:
            setattr(wl, f"{side}_cw", cw)
        if ccw is not None:
            setattr(wl, f"{side}_ccw", ccw)
        self._store_wheel_config(cfg)

    def apply_wheel_preset(self, preset) -> None:
        if preset.mode == WHEEL_MODE_CUSTOM_KEYS:
            self._set_wheel_turn(preset.mode, preset.cw, preset.ccw)
        else:
            self._set_wheel_turn(preset.mode)

    _wheel_presets_made: list = []

    def _rebuild_wheel_presets(self) -> None:
        from .wheel_presets import wheel_presets
        grid = self.wheel_preset_grid
        base = 1 if (self._has_custom_fw and self.custom_fw_panel.cfg.hardware.left_handed) else 0
        presets = wheel_presets(platform_support.os_name(), kde=platform_support.desktop() == "kde",
                                base_layer=self.current_layer == base,
                                layer_step=self._fw_has("has_layer_step"))
        made = [(pr.label, pr.tooltip, pr.mode, pr.cw, pr.ccw) for pr in presets]
        if made != self._wheel_presets_made:  # the same buttons stay: one of them may have the focus
            self._wheel_presets_made = made
            while grid.count():
                w = grid.takeAt(0).widget()
                if w is not None:
                    w.deleteLater()
            self._wheel_preset_buttons = {}
            for i, pr in enumerate(presets):
                b = QPushButton(pr.label)
                b.setToolTip(pr.tooltip)
                b.setCheckable(True)
                b.clicked.connect(lambda _c=False, p=pr: self.apply_wheel_preset(p))
                grid.addWidget(b, i // 6, i % 6)
                self._wheel_preset_buttons[pr.label] = b
        side = "right" if self.selected_col == 7 else "left"
        wl = self.custom_fw_panel.cfg.wheels.layers[self.current_layer]
        now = (getattr(wl, f"{side}_mode"), getattr(wl, f"{side}_cw"), getattr(wl, f"{side}_ccw"))
        for pr in presets:
            active = now[0] == pr.mode and (pr.mode != WHEEL_MODE_CUSTOM_KEYS or now[1:] == (pr.cw, pr.ccw))
            b = self._wheel_preset_buttons[pr.label]
            b.setChecked(active)  # shows which use is set now
            b.setProperty("active", active)

    def _populate_wheel_context_box(self, is_right: bool, turn_detail: str, speed: str = "") -> None:
        wheel_title = "#8 Right Scroll Wheel" if is_right else "#7 Left Scroll Wheel"
        self.wheel_context_box.setTitle(f"{wheel_title} — Turning (Layer {self.current_layer})")

        # basic mode: no key codes; the picture says what the wheel does, and the choice is marked
        self.lbl_wheel_ctx_info.setVisible(self.ui_mode == EXPERT or not self._has_custom_fw)
        if self._has_custom_fw:
            self.wheel_ctx_custom_widget.setVisible(True)
            self.wheel_ctx_stock_widget.setVisible(False)
            self._rebuild_wheel_presets()
            cfg = self.custom_fw_panel.cfg
            wl = cfg.wheels.layers[self.current_layer]
            mode = wl.right_mode if is_right else wl.left_mode
            cw = wl.right_cw if is_right else wl.left_cw
            ccw = wl.right_ccw if is_right else wl.left_ccw
            inv = cfg.wheels.invert_right if is_right else cfg.wheels.invert_left
            div_info = (
                f"Vert divisor {cfg.wheels.vert_speed_div} • "
                f"Horiz divisor {cfg.wheels.horiz_speed_div} • "
                f"Tick {cfg.wheels.keycode_tick_size}"
            )
            self.lbl_wheel_ctx_info.setText(f"Active: <b>{turn_detail}</b><br><small>{div_info}{speed}</small>")

            self._syncing_wheel_ctx = True
            try:
                self.cmb_ctx_wheel_mode.setCurrentIndex(mode)
                self.chk_ctx_wheel_invert.setChecked(inv)
                self.edt_ctx_wheel_cw.setText(format_keycode(cw))
                self.edt_ctx_wheel_ccw.setText(format_keycode(ccw))
                self.wheel_ctx_keys_row.setVisible(mode == WHEEL_MODE_CUSTOM_KEYS)
            finally:
                self._syncing_wheel_ctx = False
        else:
            self.wheel_ctx_custom_widget.setVisible(False)
            self.wheel_ctx_stock_widget.setVisible(True)
            kde_info = (
                f"KDE Scroll Speed: <b>{self.kde_mouse_settings.scroll_factor:.2f}×</b> "
                f"({'Natural / Inverted' if self.kde_mouse_settings.natural_scroll else 'Standard direction'})"
                if self.kde_mouse.available
                else "Stock firmware (toggle Scroll vs Arrow keys via Control Layer)"
            )
            self.lbl_wheel_ctx_info.setText(f"Stock Turn: <b>{turn_detail}</b><br>{kde_info}")
