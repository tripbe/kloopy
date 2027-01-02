"""PyQt6 UI tabs for Ploopy VIA Custom Channel 0x50: Wheels, Gestures, LEDs, Hardware, Extras."""

from __future__ import annotations

import copy
from typing import Callable, Dict, List, Optional, Set

from PyQt6.QtCore import pyqtSignal, QPoint, Qt
from PyQt6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSlider, QSpinBox, QVBoxLayout, QWidget,
)

from . import firmware_log, platform_support
from .basic_ui import heading, muted
from .custom_channel import (
    CAP_EXTRAS, CAP_GESTURES, CAP_HARDWARE, CAP_LEDS, CAP_TAPHOLD, CAP_WHEELS, CustomChannelClient, CustomFwConfig,
    LedSettings, LiveTelemetry, LongFlicks, MidiControls, MoreSettings, TAPHOLD_SLOTS,
)
from .devices import MODELS_BY_ID
from .firmware_page import FirmwareCard
from .handedness import can_mirror, mirror_wheel, mirror_wheels
from .keycodes import format_keycode, PICKER_CATEGORIES, with_key_sign
from .pages import set_row_visible
from .panel_firmware import FirmwarePanelMixin
from .panel_gestures import GesturesPanelMixin
from .panel_hardware import HardwarePanelMixin
from .panel_leds import LedsPanelMixin
from .panel_midi import MidiPanelMixin
from .panel_taphold import TapHoldPanelMixin
from .panel_wheels import WheelsPanelMixin
from .plain_text import QMessageBox
from .reconnect import overlay


_PRESET_KEYS = [a for cat in ("KDE Plasma 6", "Editing & Browser", "Media & System") for a in PICKER_CATEGORIES[cat]]


OWN_CHANGES = ("wheels", "gestures", "leds", "hardware", "extras")  # settings the trackball's buttons can change


class CustomFirmwarePanel(
        FirmwarePanelMixin, WheelsPanelMixin, GesturesPanelMixin, LedsPanelMixin, HardwarePanelMixin,
        TapHoldPanelMixin, MidiPanelMixin, QWidget,
):
    """Live editor for the KDE custom QMK firmware (Channel 0x50) on A+, Nano 2 and Adept."""

    ledColorsChanged = pyqtSignal(dict)  # Dict[int, QColor] for TrackballCanvas
    handRequested = pyqtSignal()  # change between left and right hand (left_hand.py)
    rereadWanted = pyqtSignal()  # what is on the trackball isn't known any more: connect again
    settingsReset = pyqtSignal(dict)  # everything set to defaults; carries the old settings
    tapHoldDone = pyqtSignal()  # write the tap/hold slots
    configEdited = pyqtSignal()
    shows_preview = staticmethod(lambda: False)  # set by the window: nothing goes to the trackball
    statusMessage = pyqtSignal(str)
    bootloaderRequested = pyqtSignal()
    gestureSelected = pyqtSignal(int)  # a direction of the wheel clicked
    gestureMenuRequested = pyqtSignal(int, QPoint)  # right-click on a direction
    gestureCellAssigned = pyqtSignal(int, int)  # direction, keycode: per-layer firmware
    gestureCellsSwapped = pyqtSignal(int, int)  # two directions: per-layer firmware
    buildFlashRequested = pyqtSignal()
    trainingRequested = pyqtSignal()
    addFileRequested = pyqtSignal()
    backupRequested = pyqtSignal()
    flashRowRequested = pyqtSignal(object)  # firmware_list.Row
    firmwareInfoRequested = pyqtSignal()
    pageRequested = pyqtSignal(str)
    tapHoldEdited = pyqtSignal()  # slot contents changed (not yet saved)
    midiDone = pyqtSignal()  # write the MIDI controls
    midiEdited = pyqtSignal()  # a control changed (not yet saved)
    midiUseRequested = pyqtSignal(str, int)  # "wheel:left", "wheel:right", "buttons" or "gestures"; the control
    midiTurnRequested = pyqtSignal(str, int)  # "wheel:left", "wheel:right", "ball:up", "ball:left"; the knob, -1 = none
    midiBallButtonRequested = pyqtSignal()  # choose the button that makes the ball turn the knobs
    midiMonitorRequested = pyqtSignal()  # the window that shows what the trackball sends
    midiRemoveRequested = pyqtSignal(int)  # the window looks first where it is used
    midiClearRequested = pyqtSignal()  # set what points to a missing control to "nothing"
    assignTabRequested = pyqtSignal()  # "← Back to Buttons" on the Tap / Hold page
    flatProfileRequested = pyqtSignal()  # switch KDE's own pointer acceleration off
    importPresetsRequested = pyqtSignal()  # "Import Presets…" in the Tap / Hold preset list

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._preset_combos: List[QComboBox] = []
        self._dragact_combos: List[QComboBox] = []  # these offer the MIDI controls, too
        self.client: Optional[CustomChannelClient] = None
        self.telemetry: Optional[LiveTelemetry] = None
        self.cfg: CustomFwConfig = CustomFwConfig()
        self._saved_snapshot: Optional[Dict] = None  # what is stored on the trackball, part by part
        self._own_seen: Optional[Dict] = None  # for refresh_own_changes()
        self.undo_base: Optional[Dict] = None  # the settings before the edits that have no undo step yet
        self._syncing: bool = False
        self._current_layer: int = 0
        self._selected_gesture_dir: int = 0
        self._layer_color_btns: List[QPushButton] = []
        # set by the main window: opens the Assign list in a dialog, returns a keycode or None
        self.pick_keycode: Optional[Callable[[str], Optional[int]]] = None
        self.before_reset: Optional[Callable[[], bool]] = None  # asks about waiting changes; False: stop

        self._build_ui()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(4, 4, 4, 4)

        outer.addWidget(heading("Firmware", 1.2))
        outer.addWidget(muted("The program inside the trackball."))
        outer.addWidget(self._build_running_card())
        self._fw_model_id, self._fw_serial = "", None
        self.firmware_card = FirmwareCard()
        self.firmware_card.flashRequested.connect(self.flashRowRequested.emit)
        self.firmware_card.addRequested.connect(self.addFileRequested.emit)
        self.firmware_card.buildRequested.connect(self.buildFlashRequested.emit)
        self.firmware_card.changed.connect(self.refresh_firmware_list)
        outer.addWidget(self.firmware_card)
        self.backup_card = self._build_backup_card()
        outer.addWidget(self.backup_card)

        # The settings by subject. The main window puts them on its pages (pages.py); this
        # panel itself is the Firmware page.
        self.sections: Dict[str, QWidget] = {
            "wheels": self._build_wheels_tab(),
            "gestures": self._build_gestures_tab(),
            "leds": self._build_leds_tab(),
            "hardware": self._build_hardware_tab(),
            "extras": self._build_extras_tab(),
            "taphold": self._build_taphold_tab(),
        }
        self.midi_page = self._build_midi_tab()  # not among the sections: without MIDI it shows the way to it
        self._gestures_below: Dict[int, int] = {}
        self._sections_on: Dict[str, bool] = {key: True for key in self.sections}
        self._expert = True
        self._model_wheels = self._model_leds = True
        self._per_layer = False
        self._layer_titles: List[str] = []
        self._hidden_layers: Set[int] = set()
        outer.addStretch(1)

        # Save / Reset footer
        footer = QHBoxLayout()
        self.btn_reset_custom = QPushButton("Reset settings to defaults…")
        self.btn_reset_custom.clicked.connect(self._reset_defaults)
        footer.addWidget(self.btn_reset_custom)
        footer.addWidget(self._build_bootloader_button())
        footer.addStretch(1)
        outer.addLayout(footer)

    # ---- 1. Scroll Wheels Tab ----

    @staticmethod
    def _speed_slider(spin: QSpinBox) -> QSlider:
        """Slider from slow (left) to fast (right) for a divisor spin box (1 = fastest)."""
        sld = QSlider(Qt.Orientation.Horizontal)
        lo, hi = spin.minimum(), spin.maximum()
        sld.setRange(lo, hi)
        sld.setValue(hi + lo - spin.value())
        sld.setToolTip("Left: slower, right: faster")
        sld.valueChanged.connect(lambda v: spin.setValue(hi + lo - v))
        spin.valueChanged.connect(
            lambda d: (sld.blockSignals(True), sld.setValue(hi + lo - d), sld.blockSignals(False))
        )
        return sld

    @staticmethod
    def _slider_row(sld: QSlider, spin: QSpinBox) -> QWidget:
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(QLabel("slow"))
        h.addWidget(sld, stretch=1)
        h.addWidget(QLabel("fast"))
        h.addWidget(spin)  # the exact divisor (expert mode)
        return row

    def _with_preset_picker(self, line_edit: QLineEdit, on_pick=None) -> QWidget:
        row_w = QWidget()
        h = QHBoxLayout(row_w)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(line_edit, stretch=1)
        cmb = QComboBox()
        cmb.addItem("Preset…", None)
        for label, code in _PRESET_KEYS:
            cmb.addItem(with_key_sign(label, code), code)
        self._preset_combos.append(cmb)
        cmb.currentIndexChanged.connect(
            lambda idx, c=cmb, e=line_edit: self._pick_preset_into(c, e, idx, on_pick)
        )
        h.addWidget(cmb)
        return row_w

    def show_key_signs(self) -> None:
        """Another keyboard layout: the same shortcuts with other signs."""
        for cmb in self._preset_combos:
            for i, (label, code) in enumerate(_PRESET_KEYS, cmb.count() - len(_PRESET_KEYS)):  # after "Preset…" and MIDI
                cmb.setItemText(i, with_key_sign(label, code))

    def _pick_preset_into(self, combo: QComboBox, edit: QLineEdit, idx: int, on_pick=None) -> None:
        code = combo.itemData(idx)
        if code is not None:
            edit.setText(format_keycode(int(code)))
            combo.setCurrentIndex(0)
            (on_pick or self._on_wheel_layer_edited)()

    # ------------------------------------------------------------------
    # Binding & Live Sync
    # ------------------------------------------------------------------

    def attach_client(
        self,
        client: Optional[CustomChannelClient],
        is_supported: bool,
        is_offline: bool,
        uf2_name: str = "",
        model_id: str = "",
        serial: Optional[str] = None,
    ) -> bool:
        """Probe custom firmware channel 0x50 and populate UI. Returns True if supported.

        is_supported: the selected model has a KDE custom firmware (DeviceModel.supports_custom_fw).
        serial: the trackball's, "" if it has none; None: a preview, so nothing was ever flashed to it.
        """
        self._midi_let_go()  # a note that Test still holds
        self.client = None
        self.telemetry = None
        self._own_seen = None
        self._has_leds = False
        self._sections_on = {key: True for key in self.sections}  # stock firmware reports none
        self._per_layer = False
        self.chk_hw_lefty.hide()
        self._set_running_text(None)
        self._installed = firmware_log.Installed(firmware_log.UNKNOWN)
        self._show_flashed()
        self._fw_model_id, self._fw_serial = model_id if is_supported else "", serial
        self.refresh_firmware_list()
        self.btn_fw_info.setVisible(is_supported)
        self.lbl_led_update.hide()
        if not is_supported:
            self.fw_banner.setText("No Kloopy firmware exists for this model; its settings are unavailable.")
            self._set_controls_enabled(False)
            self.btn_bootloader.setEnabled(False)
            self.btn_backup.setEnabled(False)
            return False

        self.btn_bootloader.setEnabled(not is_offline)
        self.btn_backup.setEnabled(not is_offline and client is not None)
        telemetry = client.probe_telemetry(strict=True) if client is not None else None
        if client is not None and serial is not None:
            self._installed = firmware_log.installed(model_id, serial, telemetry)
            self._show_flashed()
            self.refresh_firmware_list()
        if telemetry is None:
            if client is None:
                self.fw_banner.setText("No trackball is connected.")
            else:
                self.fw_banner.setText("Firmware that isn't Kloopy's, for example Ploopy's original")
                self._set_running_text("Buttons and layers work. Choosing gestures, scrolling and the settings kept "
                                       "on the trackball need Kloopy's firmware.")
            self._set_controls_enabled(False)
            return False

        self.client = client
        self.telemetry = telemetry
        self.chk_hw_lefty.setVisible(model_id in MODELS_BY_ID and can_mirror(MODELS_BY_ID[model_id]))
        self._has_leds = telemetry.has(CAP_LEDS)
        self._apply_capabilities(telemetry)
        self.cfg = client.read_all()
        self._name_midi(self.cfg)
        self.fw_banner.setText("Kloopy's firmware" + (" (offline preview)" if is_offline else ""))
        self.btn_fw_info.hide()
        if not is_offline or telemetry.recipe_id:
            self._show_running_firmware(model_id, telemetry)
        self._set_controls_enabled(True)
        self.load_config_into_ui(self.cfg)
        self.mark_saved()
        return True

    # ---- what is stored on the trackball (saving.py decides when) ----
    def ui_snapshot(self) -> Dict:
        """The settings as shown, part by part."""
        return copy.deepcopy(self.collect_config_from_ui().to_dict())

    def mark_saved(self, part: Optional[str] = None) -> None:
        """What is on the trackball now: everything, or one part ("wheels", "leds") after a
        partial save."""
        if self.client is None:
            self._saved_snapshot = None
            self.undo_base = None
        elif part is None or self._saved_snapshot is None:
            self._saved_snapshot = self.ui_snapshot()
            self.undo_base = copy.deepcopy(self._saved_snapshot)
        else:
            self._saved_snapshot[part] = self.ui_snapshot()[part]
            self.undo_base[part] = copy.deepcopy(self._saved_snapshot[part])
        self._show_taphold_state()
        self._show_midi_state()

    def saved_part(self, part: str):
        return copy.deepcopy(self._saved_snapshot[part])

    def saved_snapshot(self) -> Dict:
        """What is stored on the trackball, as far as known here, part by part."""
        return copy.deepcopy(self._saved_snapshot)

    def dirty_parts(self) -> List[str]:
        """The parts that differ from the trackball."""
        if self.client is None or self._saved_snapshot is None:
            return []
        now = self.ui_snapshot()
        return [p for p in now if now[p] != self._saved_snapshot.get(p)]

    @property
    def _has_more(self) -> bool:
        """The firmware has the bigger settings memory (build option, experimental)."""
        return bool(getattr(getattr(self, "client", None), "has_more", False))

    def is_dirty(self) -> bool:
        return bool(self.dirty_parts())

    def _commit(self, parts: List[str]) -> None:
        """Store `parts`, already written to the trackball. A commit stores all its current
        settings, also LED changes only shown so far: those step aside for it."""
        saved = (self._saved_snapshot or {}).get("leds")
        live = self.collect_config_from_ui().leds
        aside = saved is not None and "leds" not in parts and live.to_dict() != saved
        if aside:
            self.client.write_leds(LedSettings.from_dict(saved))
        try:
            self.client.commit_eeprom()
        finally:
            if aside:
                self.client.write_leds(live)
        for part in parts:
            self.mark_saved(part)
        self._own_seen = None  # what we wrote is no change made on the trackball

    def commit_wheels(self) -> None:
        """Store wheel settings already written to the trackball."""
        self._commit(["wheels"])

    def refresh_own_changes(self) -> bool:
        """Show what was changed with the trackball's own buttons since the last look. True: something was.
        Not while something here waits to be saved: store() puts both together."""
        if self.client is None or self._saved_snapshot is None or self.dirty_parts():
            return False
        client, now = self.client, CustomFwConfig()
        now.wheels, now.leds, now.hardware = client.read_wheels(), client.read_leds(), client.read_hardware()
        if client.has_extras:
            now.extras, now.hardware.sensor_angle_deg = client.read_extras()
        got = now.to_dict()
        theirs = {p: got[p] for p in ("wheels", "leds", "hardware", "extras")}
        before, self._own_seen = self._own_seen, theirs
        if before == theirs:
            return False
        shown = self.ui_snapshot()
        self.load_config_into_ui(CustomFwConfig.from_dict({**self.ui_snapshot(), **theirs}))
        self.mark_saved()
        if self.ui_snapshot() == shown:
            return False
        self.configEdited.emit()
        return True

    def _take_over_own_changes(self, parts: List[str]) -> None:
        """The trackball's buttons change settings too (DPI step, drag scroll on and off, brightness):
        show those in these parts, which are about to be written, unless they were changed here as well."""
        if self._saved_snapshot is None:
            return
        client, now = self.client, CustomFwConfig()
        if "wheels" in parts:
            now.wheels = client.read_wheels()
        if "gestures" in parts:
            now.gestures = client.read_gestures()
        if "leds" in parts:
            now.leds = client.read_leds()
        if "hardware" in parts or "extras" in parts:
            now.hardware = client.read_hardware()
            if client.has_extras:
                now.extras, now.hardware.sensor_angle_deg = client.read_extras()
        theirs, mine = now.to_dict(), self.ui_snapshot()
        merged = {p: overlay(self._saved_snapshot[p], mine[p], theirs[p]) for p in parts if p in OWN_CHANGES}
        if any(merged[p] != mine[p] for p in merged):
            self.load_config_into_ui(CustomFwConfig.from_dict({**mine, **merged}))

    def store(self, parts: List[str]) -> None:
        """Write and store only these parts as shown; the others stay as they are."""
        if self.client is None or not parts:
            return
        parts = list(parts)
        self._take_over_own_changes(parts)
        cfg, client = self.collect_config_from_ui(), self.client
        if "wheels" in parts:
            client.write_wheels(cfg.wheels)
        if "gestures" in parts:
            client.write_gestures(cfg.gestures)
        if "leds" in parts:
            client.write_leds(cfg.leds)
        if "hardware" in parts:
            client.write_hardware(cfg.hardware)
        if client.has_extras and ("hardware" in parts or "extras" in parts):
            # carries the full-range angle that the hardware value clamps
            client.write_extras(cfg.extras, cfg.hardware.sensor_angle_deg)
        if "more" in parts and client.has_more:
            client.write_more(cfg.more)
        if "long" in parts and client.has_long:
            client.write_long(cfg.long)
        if "taphold" in parts and client.has_taphold:
            for i, slot in enumerate(cfg.taphold[:TAPHOLD_SLOTS]):
                client.write_taphold(i, slot)
        if "midi" in parts and client.has_midi and cfg.midi is not None:
            client.write_midi(cfg.midi)
            if self.store_midi_names is not None:  # the trackball has no room for them
                self.store_midi_names({i: c.name for i, c in enumerate(cfg.midi.slots) if c is not None and c.name})
        self._commit(parts)

    def show_config(self, cfg: CustomFwConfig) -> None:
        """Show `cfg` here, and its LEDs on the ring; nothing is stored."""
        self.load_config_into_ui(cfg)
        if self._has_leds:
            try:
                self.client.write_leds(self.cfg.leds)
            except Exception:
                pass  # unplugged: it starts with the saved settings anyway
        self.configEdited.emit()

    def discard_changes(self, parts: Optional[List[str]] = None) -> None:
        """Back to what is stored: everything, or only these parts."""
        if self.client is None or self._saved_snapshot is None:
            return
        parts = [p for p in self.dirty_parts() if parts is None or p in parts]
        if not parts:
            return
        old = {p: self.saved_part(p) for p in parts}
        self.show_config(CustomFwConfig.from_dict({**self.ui_snapshot(), **old}))
        for p in parts:
            self.undo_base[p] = copy.deepcopy(old[p])
        self._show_taphold_state()
        self._show_midi_state()

    def _apply_capabilities(self, telemetry: LiveTelemetry) -> None:
        """Show only the settings the firmware reports (protocol v2 feature flags)."""
        self._per_layer = telemetry.has_layer_gestures
        self._sections_on = {key: telemetry.has(cap) for key, cap in (
            ("wheels", CAP_WHEELS), ("gestures", CAP_GESTURES), ("leds", CAP_LEDS), ("hardware", CAP_HARDWARE),
            ("extras", CAP_EXTRAS), ("taphold", CAP_TAPHOLD))}
        self.set_expert(self._expert)
        per_layer = telemetry.has_layer_gestures
        self._per_layer = per_layer
        self.lbl_gest_layer.setVisible(per_layer)
        # the compass shows the current layer's cells (set_layer_gestures); clicking a
        # direction selects that cell for the Assign pane. The global table isn't used.
        self._btn_kde_gest.setEnabled(not per_layer)
        self._refresh_compass()
        # v1 firmware stores the angle as int8 and the UI historically offered ±60°
        limit = 180 if telemetry.has(CAP_EXTRAS) else 60
        self.spn_sensor_angle.setRange(-limit, limit)
        for sp in self._dpi_spins:
            sp.setRange(telemetry.dpi_min, telemetry.dpi_max)
        # v2 firmware scales below the sensor minimum in software, so sniper can always go to 100
        sniper_min = 100 if telemetry.protocol_version >= 2 else telemetry.dpi_min
        self.spn_sniper_dpi.setRange(sniper_min, min(4000, telemetry.dpi_max))

    def _set_controls_enabled(self, enabled: bool) -> None:
        # Disable only the settings: the pages and their scroll areas stay usable, so the
        # settings can be browsed on stock firmware too.
        for section in self.sections.values():
            section.setEnabled(enabled)
        self.btn_reset_custom.setEnabled(enabled)

    def set_model(self, model) -> None:
        """The parts this trackball has. On stock firmware nothing reports them."""
        self._model_wheels, self._model_leds = model.has_wheels, model.has_leds

    def section_on(self, key: str) -> bool:
        """Whether this trackball has these settings."""
        return self._sections_on[key] and {"wheels": self._model_wheels, "leds": self._model_leds}.get(key, True)

    def set_expert(self, on: bool) -> None:
        """Basic mode hides the finer settings; their values stay as they are."""
        self._expert = on
        for wheel in (self.compass, self.side_compass):
            wheel.set_plain(not on)
        self.firmware_card.set_expert(on)
        self.backup_card.setVisible(on and not platform_support.IS_WINDOWS)  # see backup_dialog.available
        self.btn_bootloader.setVisible(on)
        self.btn_reset_custom.setVisible(on)
        self.lbl_fw_details.setVisible(on and bool(self.lbl_fw_details.text()))
        self._show_flashed()
        for key in ("wheels", "hardware", "extras"):  # basic mode: basic_ui.BasicPointerPage
            self.sections[key].setVisible(self.section_on(key) and on)
        tel = self.telemetry
        self._btn_kde_gest.setVisible(not self._per_layer)
        self.gest_tiles.setVisible(not on)  # expert mode has the full list there
        if on:
            self._gest_left.addWidget(self.gest_options)
        else:
            self._gest_side.insertWidget(self._gest_side.count() - 1, self.gest_options)
        self.lbl_gest_title.setVisible(not on)
        self.lbl_gest_how.setText("Hold the gesture button and flick the ball. " + (
            "Each layer has its own gestures. " if self._per_layer else "")
            + "Drag an action onto a direction, or click the direction and then the action.")
        self.chk_guide.setVisible(tel is not None and tel.has_events)
        self.gest_layers_box.setVisible(on and self._has_more)
        self.dragact2_box.setVisible(self._has_more)
        set_row_visible(self.spn_dragact_pause, self._has_more)
        set_row_visible(self.spn_mode_idle, tel is not None and tel.has_modes)
        for w in (self.spn_vertical, self.lbl_vertical, self.spn_acc_smooth):
            set_row_visible(w, tel is not None and tel.has_pointer_extras)
        self._show_long()
        for w in (self.chk_gest_4way, self.spn_gest_thresh):
            set_row_visible(w, on)
        step = tel is not None and tel.has_layer_step
        set_row_visible(self.spn_gest_off, step)
        set_row_visible(self.chk_gest_button, tel is not None and tel.has_button_end)
        self.gest_tiles.set_layer_step(step)
        # the LED page is the same in both modes, apart from numbers and a few words
        set_row_visible(self.chk_gest_blink, self._model_leds)
        set_row_visible(self.chk_led_fade, tel is None or tel.has_led_fade)
        set_row_visible(self.pulse_box, tel is None or tel.has_led_pulse)
        ext = tel is None or tel.has_led_ext
        for w in (self.chk_led_sniper, self.chk_led_caps):
            set_row_visible(w, ext)
        for w in (self.chk_led_dim, self.btn_col_sniper, self.btn_col_caps):
            w.setVisible(ext)
        self.cmb_pulse_speed.setVisible(ext)
        self._layer_fx_ok = tel is None or tel.has_layer_fx
        self._dirs_ok = tel is None or tel.has_dirs
        self.fx_all_box.setVisible(self._layer_fx_ok)
        set_row_visible(self.cmb_led_theme, self._layer_fx_ok)
        self.lbl_led_update.setVisible(not self._dirs_ok and self._has_leds)
        self._update_led_deps()
        self.spn_led_bright.setVisible(on)
        self.spn_led_idle.setVisible(on)
        self.cmb_led_idle.setVisible(not on)
        scroll = "drag scroll is on" if on else "you scroll with the ball"
        self.chk_led_drag.setText(f"Own colour while {scroll}")
        self.chk_pulse_drag.setText("Drag scroll" if on else "Scrolling")
        self._refresh_swatch_titles()

    def set_layer_titles(self, titles: List[str], hidden: Set[int]) -> None:
        """The colours by the layers' names; in basic mode without the hidden layers."""
        if (titles, hidden) != (self._layer_titles, self._hidden_layers):
            self._layer_titles, self._hidden_layers = list(titles), set(hidden)
            self._refresh_swatch_titles()

    def sync_selected_layer(self, layer: int) -> None:
        if 0 <= layer < 8:
            self._current_layer = layer
            self.wheel_layer_combo.setCurrentIndex(layer)

    def load_config_into_ui(self, cfg: CustomFwConfig) -> None:
        self._syncing = True
        try:
            if not self._has_more:
                cfg.more = None  # no place for them on the trackball
            elif cfg.more is None:  # a file that says nothing about them
                cfg.more = copy.deepcopy(self.cfg.more) or MoreSettings()
            if not getattr(getattr(self, "client", None), "has_long", False):
                cfg.long = None
            elif cfg.long is None:
                cfg.long = copy.deepcopy(self.cfg.long) or LongFlicks()
            if not self._has_midi:
                cfg.midi = None
            elif cfg.midi is None:
                cfg.midi = copy.deepcopy(self.cfg.midi) or MidiControls()
            elif self.cfg.midi is not None and cfg.midi is not self.cfg.midi:
                cfg.midi.keep_names(self.cfg.midi)  # read from the trackball, they come without
            cfg.keep_unsaid(self.cfg)
            self.cfg = cfg
            # Wheels global
            w = cfg.wheels
            self.spn_vert_div.setValue(w.vert_speed_div)
            self.spn_horiz_div.setValue(w.horiz_speed_div)
            self.spn_key_tick.setValue(w.keycode_tick_size)
            self.spn_vol_tick.setValue(w.volume_tick_size)
            self.spn_deadzone.setValue(w.deadzone)
            self.cmb_hires.setCurrentIndex(w.hires_mode)
            self.chk_inv_left.setChecked(w.invert_left)
            self.chk_inv_right.setChecked(w.invert_right)
            self.chk_suppress_press.setChecked(w.suppress_while_pressed)
            self._populate_wheel_layer_fields(self.wheel_layer_combo.currentIndex())

            # Gestures
            g = cfg.gestures
            self.chk_gest_enabled.setChecked(g.enabled)
            self.chk_gest_4way.setChecked(g.four_way_only)
            self.chk_gest_blink.setChecked(g.blink_on_trigger)
            self.spn_gest_thresh.setValue(g.threshold)
            self.spn_gest_off.setValue(g.auto_off_s)
            self.chk_gest_button.setChecked(cfg.extras.button_ends_gestures)
            self._refresh_compass()

            # LEDs
            l = cfg.leds
            self.chk_led_enabled.setChecked(l.enabled)
            self.spn_led_bright.setValue(l.brightness)
            self.chk_led_drag.setChecked(l.show_drag_scroll_color)
            self.chk_led_blink.setChecked(l.blink_on_change)
            self.chk_led_fade.setChecked(l.fade)
            idx = self.cmb_led_pulse.findData(l.pulse_style)
            self.cmb_led_pulse.setCurrentIndex(max(0, idx))
            self.chk_pulse_drag.setChecked(l.pulse_drag_scroll)
            self.chk_pulse_gesture.setChecked(l.pulse_gesture)
            self.chk_pulse_layers.setChecked(l.pulse_layers)
            self.chk_pulse_sniper.setChecked(l.pulse_sniper)
            self.spn_led_idle.setValue(l.idle_timeout_sec)
            self.chk_led_dim.setChecked(l.idle_dim)
            self.chk_led_sniper.setChecked(l.sniper_color)
            self.chk_led_caps.setChecked(l.caps_color)
            self.cmb_pulse_speed.setCurrentIndex(max(0, self.cmb_pulse_speed.findData(l.pulse_speed)))
            for cmb, fx in zip(self._layer_fx_cmbs, l.layer_fx):
                cmb.setCurrentIndex(max(0, cmb.findData(fx)))
            for cmb, name in zip(self._dir_cmbs, l.dir_colors):
                cmb.setCurrentIndex(max(0, cmb.findData(name)))
            self._refresh_color_swatches()

            # Hardware
            hw = cfg.hardware
            for i, sp in enumerate(self._dpi_spins):
                sp.setValue(hw.dpi_presets[i])
            self.cmb_active_dpi.setCurrentIndex(hw.active_dpi_index)
            self.spn_sniper_dpi.setValue(hw.sniper_dpi)
            self.spn_sensor_angle.setValue(hw.sensor_angle_deg)
            self.chk_hw_lefty.setChecked(hw.left_handed or hw.mirrored)
            self.cmb_drag_mode.setCurrentIndex(1 if hw.drag_scroll_toggle else 0)
            self.spn_drag_v.setValue(hw.drag_scroll_div_v)
            self.spn_drag_h.setValue(hw.drag_scroll_div_h)
            self.chk_drag_inv_v.setChecked(hw.drag_scroll_invert_v)
            self.chk_drag_inv_h.setChecked(hw.drag_scroll_invert_h)
            self.chk_drag_v_only.setChecked(hw.drag_scroll_vertical_only)
            self.chk_accel_en.setChecked(hw.accel_enabled)
            self.spn_acc_takeoff.setValue(hw.accel_takeoff)
            self.spn_acc_growth.setValue(hw.accel_growth)
            self.spn_acc_offset.setValue(hw.accel_offset)
            self.spn_acc_limit.setValue(hw.accel_limit)

            self._load_extras_into_ui(cfg.extras)
        finally:
            self._syncing = False
        self._th_refresh_list()
        self._th_slot_selected(max(0, self.th_list.currentRow()))
        self._show_taphold_state()  # a slot may have changed from outside the page: Save Slots is then on
        if self.cfg.taphold != self._th_told:  # most loads leave the slots alone
            self._tell_taphold()
        self.refresh_midi()
        if self.cfg.midi != self._midi_told or [c and c.name for c in (self.cfg.midi.slots if self.cfg.midi else ())] \
                != self._midi_told_names:
            self._tell_midi()

    def collect_config_from_ui(self) -> CustomFwConfig:
        self._save_current_wheel_layer_fields()
        self.cfg.wheels.vert_speed_div = self.spn_vert_div.value()
        self.cfg.wheels.horiz_speed_div = self.spn_horiz_div.value()
        self.cfg.wheels.keycode_tick_size = self.spn_key_tick.value()
        self.cfg.wheels.volume_tick_size = self.spn_vol_tick.value()
        self.cfg.wheels.deadzone = self.spn_deadzone.value()
        self.cfg.wheels.hires_mode = self.cmb_hires.currentIndex()
        self.cfg.wheels.invert_left = self.chk_inv_left.isChecked()
        self.cfg.wheels.invert_right = self.chk_inv_right.isChecked()
        self.cfg.wheels.suppress_while_pressed = self.chk_suppress_press.isChecked()

        self.cfg.gestures.enabled = self.chk_gest_enabled.isChecked()
        self.cfg.gestures.four_way_only = self.chk_gest_4way.isChecked()
        self.cfg.gestures.blink_on_trigger = self.chk_gest_blink.isChecked()
        self.cfg.gestures.threshold = self.spn_gest_thresh.value()
        if self.telemetry is not None and self.telemetry.has_layer_step:  # else keep the value
            self.cfg.gestures.auto_off_s = self.spn_gest_off.value()
        if self.telemetry is not None and self.telemetry.has_button_end:  # it is stored with the extras
            self.cfg.extras.button_ends_gestures = self.chk_gest_button.isChecked()

        self.cfg.leds.enabled = self.chk_led_enabled.isChecked()
        self.cfg.leds.brightness = self.spn_led_bright.value()
        self.cfg.leds.show_drag_scroll_color = self.chk_led_drag.isChecked()
        self.cfg.leds.blink_on_change = self.chk_led_blink.isChecked()
        tel = self.telemetry
        if tel is not None and tel.has_led_fade:  # else keep its bit
            self.cfg.leds.fade = self.chk_led_fade.isChecked()
        if tel is not None and tel.has_led_pulse:  # else keep its value
            self.cfg.leds.pulse_style = self.cmb_led_pulse.currentData() or "off"
            self.cfg.leds.pulse_drag_scroll = self.chk_pulse_drag.isChecked()
            self.cfg.leds.pulse_gesture = self.chk_pulse_gesture.isChecked()
            self.cfg.leds.pulse_layers = self.chk_pulse_layers.isChecked()
            self.cfg.leds.pulse_sniper = self.chk_pulse_sniper.isChecked()
        self.cfg.leds.idle_timeout_sec = -(-self.spn_led_idle.value() // 10) * 10  # as it is stored
        if tel is not None and tel.has_led_ext:  # else keep the values
            self.cfg.leds.idle_dim = self.chk_led_dim.isChecked()
            self.cfg.leds.sniper_color = self.chk_led_sniper.isChecked()
            self.cfg.leds.caps_color = self.chk_led_caps.isChecked()
            self.cfg.leds.pulse_speed = self.cmb_pulse_speed.currentData() or "normal"
        if tel is not None and tel.has_layer_fx:
            self.cfg.leds.layer_fx = [c.currentData() or "auto" for c in self._layer_fx_cmbs]
        if tel is not None and tel.has_dirs:
            self.cfg.leds.dir_colors = [c.currentData() or "layer" for c in self._dir_cmbs]

        hw = self.cfg.hardware
        hw.dpi_presets = [sp.value() for sp in self._dpi_spins]
        hw.active_dpi_index = self.cmb_active_dpi.currentIndex()
        hw.sniper_dpi = self.spn_sniper_dpi.value()
        hw.sensor_angle_deg = self.spn_sensor_angle.value()
        hw.drag_scroll_toggle = self.cmb_drag_mode.currentIndex() == 1
        hw.drag_scroll_div_v = self.spn_drag_v.value()
        hw.drag_scroll_div_h = self.spn_drag_h.value()
        hw.drag_scroll_invert_v = self.chk_drag_inv_v.isChecked()
        hw.drag_scroll_invert_h = self.chk_drag_inv_h.isChecked()
        hw.drag_scroll_vertical_only = self.chk_drag_v_only.isChecked()
        hw.accel_enabled = self.chk_accel_en.isChecked()
        hw.accel_takeoff = self.spn_acc_takeoff.value()
        hw.accel_growth = self.spn_acc_growth.value()
        hw.accel_offset = self.spn_acc_offset.value()
        hw.accel_limit = self.spn_acc_limit.value()

        self._collect_extras_from_ui()
        return self.cfg

    # ---- Device Commit / Reset ----

    def _on_lefty_clicked(self) -> None:
        """The box shows the hand; the layout has to change for it, not only this setting."""
        hw = self.cfg.hardware
        self.chk_hw_lefty.setChecked(hw.left_handed or hw.mirrored)
        self.handRequested.emit()

    def push_to_device_and_save(self) -> bool:
        if self.client is None:
            return False
        cfg = self.collect_config_from_ui()
        try:
            self.client.write_all(cfg, save=True)
            self.mark_saved()
            self.configEdited.emit()
            self.statusMessage.emit("Showing the settings." if self.shows_preview() else
                                    "Saved the settings on the trackball.")
            return True
        except Exception as exc:
            QMessageBox.warning(self, "Custom Channel Write Error", str(exc))
            return False

    def _reset_defaults(self) -> None:
        if self.client is None:
            return
        ans = QMessageBox.question(
            self,
            "Reset settings to defaults",
            "Reset the scroll wheels, gestures, LED ring, DPI, drag scroll and tap/hold slots to defaults?"
            + (" It stays set up for the left hand." if self.chk_hw_lefty.isChecked() else ""),
        )
        if ans != QMessageBox.StandardButton.Yes or self.before_reset is not None and not self.before_reset():
            return
        old, hw = copy.deepcopy(self._saved_snapshot), self.cfg.hardware
        try:
            self.client.reset_defaults()
        except Exception as exc:
            QMessageBox.warning(self, "Reset Failed", str(exc))
            return
        try:
            self.cfg = self.client.read_all()
            if hw.mirrored or hw.left_handed:  # the button map stays, so the hand and its wheels do too
                self.cfg.hardware.mirrored, self.cfg.hardware.left_handed = hw.mirrored, hw.left_handed
                if hw.mirrored:
                    mirror_wheels(self.cfg.wheels)
                else:
                    self.cfg.wheels.layers[1] = mirror_wheel(self.cfg.wheels.layers[0])
                self.client.write_all(self.cfg, save=True)
            self.load_config_into_ui(self.cfg)
            self.mark_saved()
            self.settingsReset.emit(old)
            self.statusMessage.emit("Reset the settings to defaults.")
        except Exception as exc:
            QMessageBox.warning(self, "Settings reset", "The settings are reset, but the trackball didn't answer "
                                f"afterwards. Kloopy reads them again.\n{exc}")
            self.rereadWanted.emit()
            if self.client is not None and old:
                self.settingsReset.emit(old)
