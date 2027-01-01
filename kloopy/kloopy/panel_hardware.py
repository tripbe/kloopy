"""The Pointer and Drag Scroll pages of the panel: speed, acceleration, sniper, drag scroll and its keys."""

from __future__ import annotations

from typing import List, Optional, Tuple

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QSlider, QSpinBox, QVBoxLayout, QWidget,
)

from .custom_channel import (
    ACCEL_SMOOTH_MAX_MS, DS_LAYER_OFF, MOD_LALT, MOD_LCTL, MOD_LGUI, MOD_LSFT, MODE_IDLE_MAX_S, VERTICAL_MAX, VERTICAL_MIN,
)
from .explain import AccelerationCurve, add_to_title, HelpButton, label_with_help
from .explain_pictures import DragScrollPicture, Movie, SniperPicture
from .help_window import ACCELERATION, DRAG_ACTION, DRAG_SCROLL, SNIPER, TASK_SWITCHER
from .keycodes import format_keycode, mod_words, parse_keycode


class HardwarePanelMixin:
    """The Pointer and Drag Scroll pages, for CustomFirmwarePanel."""

    def _build_hardware_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)

        dpi_box = QGroupBox("Pointer, on the trackball")
        df = QFormLayout(dpi_box)
        presets_row = QHBoxLayout()
        self._dpi_spins: List[QSpinBox] = []
        for i in range(5):
            sp = QSpinBox()
            sp.setRange(100, 12000)
            sp.setAccessibleName(f"DPI step {i + 1}")
            sp.setSingleStep(100)
            self._dpi_spins.append(sp)
            presets_row.addWidget(sp)
        self._dpi_form, self._dpi_row = df, presets_row
        df.addRow("DPI steps:", presets_row)

        self.cmb_active_dpi = QComboBox()
        for i in range(5):
            self.cmb_active_dpi.addItem("")
            self._dpi_spins[i].valueChanged.connect(self._show_dpi_steps)
        self._show_dpi_steps()
        self.spn_sniper_dpi = QSpinBox()
        self.spn_sniper_dpi.setRange(100, 4000)
        self.spn_sniper_dpi.setSingleStep(50)
        self.spn_vertical = QSpinBox()
        self.spn_vertical.setRange(VERTICAL_MIN, VERTICAL_MAX)
        self.spn_vertical.setSingleStep(5)
        self.spn_vertical.setSuffix(" %")
        self.spn_vertical.setToolTip("How fast the pointer moves up and down, compared with left and right.\n"
                                     "100 % = the same.")
        self.spn_sensor_angle = QSpinBox()
        self.spn_sensor_angle.setRange(-60, 60)
        self.spn_sensor_angle.setSuffix("°")
        self.chk_hw_lefty = QCheckBox("Left-handed")
        self.chk_hw_lefty.setToolTip("Mirrors the buttons and wheels on every layer")
        self.chk_hw_lefty.clicked.connect(self._on_lefty_clicked)

        df.addRow("Speed:", self.cmb_active_dpi)
        df.addRow(label_with_help("Sniper DPI:", self.sniper_help(), self.spn_sniper_dpi),
                  self.spn_sniper_dpi)
        df.addRow("Vertical speed:", self.spn_vertical)
        self.lbl_vertical = QLabel("Left and right follow the DPI alone. To change only those, change the DPI and make up "
                                   "for it here: from 1000 to 800 DPI, set 125 %.")
        self.lbl_vertical.setWordWrap(True)
        df.addRow("", self.lbl_vertical)
        df.addRow("Sensor rotation angle:", self.spn_sensor_angle)
        df.addRow("", self.chk_hw_lefty)
        v.addWidget(dpi_box)

        ds_box = QGroupBox("Drag scroll")
        add_to_title(ds_box, self.drag_scroll_help())
        dsf = QFormLayout(ds_box)
        self.cmb_drag_mode = QComboBox()
        self.cmb_drag_mode.addItems(["Hold to Drag Scroll (Shift-style)", "Toggle Drag Scroll (Caps-Lock style)"])
        self.spn_drag_v = QDoubleSpinBox()
        self.spn_drag_v.setRange(0.1, 20.0)
        self.spn_drag_v.setSingleStep(0.1)
        self.spn_drag_v.setDecimals(1)
        self.spn_drag_h = QDoubleSpinBox()
        self.spn_drag_h.setRange(0.1, 20.0)
        self.spn_drag_h.setSingleStep(0.1)
        self.spn_drag_h.setDecimals(1)
        self.chk_drag_inv_v = QCheckBox("Invert vertical drag scroll")
        self.chk_drag_inv_h = QCheckBox("Invert horizontal drag scroll")
        self.chk_drag_v_only = QCheckBox("Vertical only (no sideways drift)")

        dsf.addRow("The button works as:", self.cmb_drag_mode)
        dsf.addRow("Scroll divisor (lower = faster):", self.spn_drag_v)
        dsf.addRow("Sideways divisor (lower = faster):", self.spn_drag_h)
        dsf.addRow("", self.chk_drag_inv_v)
        dsf.addRow("", self.chk_drag_inv_h)
        dsf.addRow("", self.chk_drag_v_only)
        v.addWidget(ds_box)

        acc_box = QGroupBox("Pointer acceleration, on the trackball")
        self.accel_box = acc_box
        add_to_title(acc_box, self.acceleration_help())
        af = QFormLayout(acc_box)
        intro = QLabel(
            "Slow movements get slower and more precise, fast ones keep the full DPI. By "
            "<a href='https://github.com/drashna/qmk_modules/tree/main/pointing_device_accel'>drashna, "
            "burkfers and Wimads</a>.")
        intro.setWordWrap(True)
        intro.setOpenExternalLinks(True)
        af.addRow(intro)
        self.chk_accel_en = QCheckBox("Acceleration on")
        self.chk_accel_en.toggled.connect(lambda _on: self._show_accel_hint())
        self.lbl_accel_os = QLabel()
        self.lbl_accel_os.setWordWrap(True)
        self.btn_accel_flat = QPushButton("Set KDE to Flat")
        self.btn_accel_flat.clicked.connect(self.flatProfileRequested.emit)
        self.accel_os_row = QWidget()
        osr = QHBoxLayout(self.accel_os_row)
        osr.setContentsMargins(0, 0, 0, 0)
        osr.addWidget(self.lbl_accel_os, stretch=1)
        osr.addWidget(self.btn_accel_flat)
        self._os_flat: Optional[bool] = None
        self.spn_acc_takeoff = QDoubleSpinBox()
        self.spn_acc_takeoff.setRange(0.1, 10.0)
        self.spn_acc_takeoff.setSingleStep(0.1)
        self.spn_acc_growth = QDoubleSpinBox()
        self.spn_acc_growth.setRange(0.01, 2.50)
        self.spn_acc_growth.setSingleStep(0.05)
        self.spn_acc_offset = QDoubleSpinBox()
        self.spn_acc_offset.setRange(0.1, 10.0)
        self.spn_acc_offset.setSingleStep(0.1)
        self.spn_acc_limit = QDoubleSpinBox()
        self.spn_acc_limit.setRange(0.01, 1.00)
        self.spn_acc_limit.setSingleStep(0.05)

        for spin, tip in (
            (self.spn_acc_takeoff, "Higher: the change from slow to fast is more abrupt"),
            (self.spn_acc_growth, "Higher: full speed is reached sooner"),
            (self.spn_acc_offset, "Higher: it stays slow and precise for longer"),
            (self.spn_acc_limit, "Speed of the slowest movements as a part of the DPI: 0.20 at 1000 DPI acts "
                                 "like 200 DPI.\nA good start: DPI a little higher than usual, and this factor "
                                 "where your Sniper DPI would be."),
        ):
            spin.setToolTip(tip)
        af.addRow(self.chk_accel_en)
        af.addRow(self.accel_os_row)
        af.addRow("Takeoff:", self.spn_acc_takeoff)
        af.addRow("Growth rate:", self.spn_acc_growth)
        af.addRow("Offset:", self.spn_acc_offset)
        af.addRow("Minimum factor:", self.spn_acc_limit)
        self.spn_acc_smooth = QSpinBox()
        self.spn_acc_smooth.setRange(0, ACCEL_SMOOTH_MAX_MS)
        self.spn_acc_smooth.setSuffix(" ms")
        self.spn_acc_smooth.setSpecialValueText("off")
        self.spn_acc_smooth.setToolTip("The acceleration goes by the average speed of the last moments, so it changes less "
                                       "abruptly.\nThe movement itself isn't delayed. Try 5 to 20 ms.")
        self.chk_accel_en.toggled.connect(self.spn_acc_smooth.setEnabled)
        self.spn_acc_smooth.setEnabled(False)
        af.addRow("Averaging:", self.spn_acc_smooth)
        v.addWidget(acc_box)
        v.addStretch(1)
        self._show_accel_hint()
        return w

    def acceleration_help(self) -> HelpButton:
        """A "?" for pointer acceleration, with the curve of the values here."""
        return HelpButton(ACCELERATION, "Pointer acceleration", lambda: AccelerationCurve(self))

    @staticmethod
    def sniper_help() -> HelpButton:
        return HelpButton(SNIPER, "Sniper", lambda: Movie(SniperPicture()))

    @staticmethod
    def drag_scroll_help() -> HelpButton:
        return HelpButton(DRAG_SCROLL, "Drag scroll", lambda: Movie(DragScrollPicture()))

    def _show_dpi_steps(self, _value: int = 0) -> None:
        for i, sp in enumerate(self._dpi_spins):
            self.cmb_active_dpi.setItemText(i, f"{sp.value()} DPI (step {i + 1} of 5)")

    def set_os_acceleration(self, flat: Optional[bool]) -> None:
        """Whether KDE's own acceleration is off for this trackball; None: Kloopy can't tell."""
        self._os_flat = flat
        self._show_accel_hint()

    def _show_accel_hint(self) -> None:
        """Two accelerations on top of each other feel wrong: say how to switch off the other."""
        self.accel_os_row.setVisible(self.chk_accel_en.isChecked() and self._os_flat is not True)
        self.btn_accel_flat.setVisible(self._os_flat is False)
        self.lbl_accel_os.setText(
            "KDE accelerates the pointer too (Adaptive). Use only one of them." if self._os_flat is False
            else "Switch off your system's own pointer acceleration, so only one of them works "
                 "(Windows: “Enhance pointer precision”; macOS: “Pointer acceleration”).")

    _LOCK_TRIGGER_LABELS = ("Off", "Drag scroll while lit", "Drag scroll while unlit")

    _TASKSWITCH_MODS = (
        ("{Alt} ({Alt}+Tab)", MOD_LALT),
        ("{Meta} ({Meta}+Tab)", MOD_LGUI),
        ("Ctrl (Ctrl+Tab)", MOD_LCTL),
        ("{Alt}+Shift", MOD_LALT | MOD_LSFT),
    )

    def _build_extras_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)

        trig_box = QGroupBox("Drag scroll: more, and starting by itself")
        add_to_title(trig_box, self.drag_scroll_help())
        tf = QFormLayout(trig_box)
        straighten_row = QWidget()
        sh = QHBoxLayout(straighten_row)
        sh.setContentsMargins(0, 0, 0, 0)
        self.sld_straighten = QSlider(Qt.Orientation.Horizontal)
        self.sld_straighten.setRange(0, 100)
        self.spn_straighten = QSpinBox()
        self.spn_straighten.setRange(0, 100)
        self.spn_straighten.setSuffix(" %")
        self.spn_straighten.setSpecialValueText("Off")
        self.sld_straighten.valueChanged.connect(self.spn_straighten.setValue)
        self.spn_straighten.valueChanged.connect(self.sld_straighten.setValue)
        sh.addWidget(self.sld_straighten, stretch=1)
        sh.addWidget(self.spn_straighten)
        straighten_row.setToolTip(
            "Ignore the lesser scroll direction while the other clearly dominates. "
            "75 % drops sideways scroll that is under 75 % of the vertical scroll; 100 % is fully one-dimensional."
        )
        self.chk_ds_end_on_key = QCheckBox("End drag scroll when any other button is pressed")
        self.chk_ds_wiggle = QCheckBox("Wiggle the ball to turn drag scroll on or off")
        self.chk_ds_wiggle.setToolTip("Roll it back and forth quickly about 3 times, in any direction, then stop")
        self.cmb_ds_caps = QComboBox()
        self.cmb_ds_num = QComboBox()
        self.cmb_ds_scroll = QComboBox()
        for cmb in (self.cmb_ds_caps, self.cmb_ds_num, self.cmb_ds_scroll):
            cmb.addItems(self._LOCK_TRIGGER_LABELS)
        self.cmb_ds_layer_a = QComboBox()
        self.cmb_ds_layer_b = QComboBox()
        for cmb in (self.cmb_ds_layer_a, self.cmb_ds_layer_b):
            cmb.addItem("Off", DS_LAYER_OFF)
            for i in range(8):
                cmb.addItem(f"Layer {i}", i)

        self.spn_mode_idle = QSpinBox()
        self.spn_mode_idle.setRange(0, MODE_IDLE_MAX_S)
        self.spn_mode_idle.setSpecialValueText("never")
        self.spn_mode_idle.setSuffix(" s without movement")
        self.spn_mode_idle.setToolTip("For “Drag Scroll On/Off”, “Drag Action On/Off” and “Zoom On/Off”. Any button of the\n"
                                      "trackball ends them too; it does nothing else then.")
        tf.addRow("Straightening:", straighten_row)
        tf.addRow("", self.chk_ds_end_on_key)
        tf.addRow("", self.chk_ds_wiggle)
        tf.addRow("“… On/Off” ends after:", self.spn_mode_idle)
        tf.addRow("Caps Lock:", self.cmb_ds_caps)
        tf.addRow("Num Lock:", self.cmb_ds_num)
        tf.addRow("Scroll Lock:", self.cmb_ds_scroll)
        tf.addRow("While layer is active:", self.cmb_ds_layer_a)
        tf.addRow("…or while layer is active:", self.cmb_ds_layer_b)
        v.addWidget(trig_box)

        da_box = QGroupBox("Drag action: roll the ball to send keys")
        add_to_title(da_box, HelpButton(DRAG_ACTION, "Drag action"))
        daf = QFormLayout(da_box)
        self._dragact_edits, self.spn_dragact_step, self.spn_dragact_pause = self._drag_action_rows(daf)
        v.addWidget(da_box)
        # firmware with more settings memory only (MoreSettings)
        self.dragact2_box = QGroupBox("Second drag action: another button, other keys")
        add_to_title(self.dragact2_box, HelpButton(DRAG_ACTION, "Second drag action"))
        self._dragact2_edits, self.spn_dragact2_step, self.spn_dragact2_pause = self._drag_action_rows(
            QFormLayout(self.dragact2_box))
        v.addWidget(self.dragact2_box)

        ts_box = QGroupBox("Task Switcher (PKC_TASK_NEXT / PKC_TASK_PREV)")
        add_to_title(ts_box, HelpButton(TASK_SWITCHER, "Task switcher"))
        tsf = QFormLayout(ts_box)
        self.cmb_ts_mods = QComboBox()
        for label, mods in ((t.format(**mod_words()), m) for t, m in self._TASKSWITCH_MODS):
            self.cmb_ts_mods.addItem(label, mods)
        self.edt_ts_key = QLineEdit()
        self.edt_ts_key.setToolTip("Basic key tapped while the modifier is held (default KC_TAB)")
        self.spn_ts_hold = QSpinBox()
        self.spn_ts_hold.setRange(0, 2550)
        self.spn_ts_hold.setSingleStep(100)
        self.spn_ts_hold.setSuffix(" ms")
        self.spn_ts_hold.setToolTip("How long the modifier stays held after release, so repeated presses keep stepping")
        tsf.addRow("Modifier:", self.cmb_ts_mods)
        tsf.addRow("Key:", self.edt_ts_key)
        tsf.addRow("Hold after release:", self.spn_ts_hold)
        v.addWidget(ts_box)

        v.addStretch(1)
        return w

    def _drag_action_rows(self, form: QFormLayout) -> Tuple[List[QLineEdit], QSpinBox, QSpinBox]:
        """The four keys, the step and the pause of one drag action."""
        edits: List[QLineEdit] = []
        for label in ("Roll up:", "Roll down:", "Roll left:", "Roll right:"):
            edt = QLineEdit()
            edits.append(edt)
            form.addRow(label, self._with_preset_picker(edt, on_pick=lambda: None))
            self._dragact_combos.append(self._preset_combos[-1])
        step = QSpinBox()
        step.setRange(5, 255)
        step.setSuffix(" counts per key")
        step.setToolTip("Ball movement (sensor counts) per key tap. Higher = more rolling per tap.")
        form.addRow("Step size:", step)
        pause = QSpinBox()
        pause.setRange(0, 2550)
        pause.setSingleStep(10)
        pause.setSuffix(" ms")
        pause.setSpecialValueText("None")
        pause.setToolTip("After a key, the ball sends nothing for this long, so that one long roll doesn't "
                         "skip several desktops. About 300 ms suits switching desktops; none suits volume.")
        form.addRow("Pause after a key:", pause)
        return edits, step, pause

    def _load_extras_into_ui(self, e) -> None:
        self.sld_straighten.setValue(e.straighten_pct)
        self.chk_ds_end_on_key.setChecked(e.end_on_keypress)
        self.chk_ds_wiggle.setChecked(e.wiggle_toggle)
        self.cmb_ds_caps.setCurrentIndex(e.caps_trigger)
        self.cmb_ds_num.setCurrentIndex(e.num_trigger)
        self.cmb_ds_scroll.setCurrentIndex(e.scroll_trigger)
        for cmb, layer in ((self.cmb_ds_layer_a, e.layer_a), (self.cmb_ds_layer_b, e.layer_b)):
            idx = cmb.findData(layer)
            cmb.setCurrentIndex(idx if idx >= 0 else 0)
        for edt, kc in zip(self._dragact_edits, e.drag_action_keys):
            edt.setText(format_keycode(kc))
        self.spn_dragact_step.setValue(e.drag_action_step)
        self.spn_mode_idle.setValue(e.mode_idle_s)
        self.spn_vertical.setValue(e.vertical_pct)
        self.spn_acc_smooth.setValue(e.accel_smooth_ms)
        if self._has_long:
            self.chk_long.setChecked(self.cfg.long.on)
            self.spn_long.setValue(self.cfg.long.limit)
        self._show_long()
        if self._has_more:
            m = self.cfg.more
            for edt, kc in zip(self._dragact2_edits, m.dragact2_keys):
                edt.setText(format_keycode(kc))
            self.spn_dragact2_step.setValue(m.dragact2_step)
            self.spn_dragact_pause.setValue(m.dragact_pause_ms)
            self.spn_dragact2_pause.setValue(m.dragact2_pause_ms)
            for i, chk in self._gest_layer_chks.items():
                chk.setChecked(i in m.gesture_layers)
        idx = self.cmb_ts_mods.findData(e.taskswitch_mods)
        if idx < 0:
            self.cmb_ts_mods.addItem(f"Custom mods 0x{e.taskswitch_mods:02X}", e.taskswitch_mods)
            idx = self.cmb_ts_mods.count() - 1
        self.cmb_ts_mods.setCurrentIndex(idx)
        self.edt_ts_key.setText(format_keycode(e.taskswitch_key))
        self.spn_ts_hold.setValue(e.taskswitch_hold_ms)

    def _collect_extras_from_ui(self) -> None:
        e = self.cfg.extras
        e.straighten_pct = self.sld_straighten.value()
        e.end_on_keypress = self.chk_ds_end_on_key.isChecked()
        e.wiggle_toggle = self.chk_ds_wiggle.isChecked()
        e.caps_trigger = self.cmb_ds_caps.currentIndex()
        e.num_trigger = self.cmb_ds_num.currentIndex()
        e.scroll_trigger = self.cmb_ds_scroll.currentIndex()
        e.layer_a = int(self.cmb_ds_layer_a.currentData())
        e.layer_b = int(self.cmb_ds_layer_b.currentData())
        e.drag_action_keys = self._keys_from(self._dragact_edits, e.drag_action_keys)
        e.drag_action_step = self.spn_dragact_step.value()
        if self.telemetry is not None and self.telemetry.has_modes:  # else keep the value
            e.mode_idle_s = self.spn_mode_idle.value()
        if self.telemetry is not None and self.telemetry.has_pointer_extras:
            e.vertical_pct, e.accel_smooth_ms = self.spn_vertical.value(), self.spn_acc_smooth.value()
        if self._has_more:  # else keep the values
            m = self.cfg.more
            m.dragact2_keys = self._keys_from(self._dragact2_edits, m.dragact2_keys)
            m.dragact2_step = self.spn_dragact2_step.value()
            m.dragact_pause_ms = round(self.spn_dragact_pause.value(), -1)  # stored in steps of 10
            m.dragact2_pause_ms = round(self.spn_dragact2_pause.value(), -1)
            m.gesture_layers = self._checked_gesture_layers()
        e.taskswitch_mods = int(self.cmb_ts_mods.currentData())
        try:
            e.taskswitch_key = (parse_keycode(self.edt_ts_key.text()) & 0xFF) or 0x002B
        except ValueError:
            pass
        e.taskswitch_hold_ms = self.spn_ts_hold.value()

    @staticmethod
    def _keys_from(edits: List[QLineEdit], old: List[int]) -> List[int]:
        keys = list(old)
        for i, edt in enumerate(edits):
            try:
                keys[i] = parse_keycode(edt.text())
            except ValueError:
                pass  # keep the previous value for an unparsable entry
        return keys
