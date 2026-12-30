"""Shortcuts put together from keys, recorded or typed: the page in the Assign pane, and the KDE layer 3 wizard."""

from __future__ import annotations

import html
from typing import Optional

from PyQt6.QtCore import pyqtSignal, Qt
from PyQt6.QtGui import QKeyEvent
from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QFrame, QGroupBox, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QRadioButton, QScrollArea, QVBoxLayout, QWidget,
)

from . import platform_support
from .devices import DeviceModel, MODEL_APLUS
from .handedness import mirror_row
from .keycodes import (
    describe_keycode, format_human_shortcut, format_keycode, parse_keycode, QK_LALT, QK_LCTL, QK_LGUI, QK_LSFT, QK_MO,
    QK_TG, QK_TT,
)
from .picker import fill_keys
from .qt_keys import shortcut_key
from .way_out import base_layer


class ShortcutRecorderButton(QPushButton):
    """Button that captures a keyboard shortcut and translates it into a QMK keycode."""

    shortcutCaptured = pyqtSignal(int)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__("Record Keyboard Shortcut…", parent)
        self._recording = False
        self.layout_key = lambda: "us"  # the keyboard layout set for the trackball
        self.setCheckable(True)
        self.clicked.connect(self._toggle_recording)

    def _toggle_recording(self, checked: bool) -> None:
        self._recording = checked
        if checked:
            self.setText("Press a key combination now (Esc alone cancels)…")
            self.grabKeyboard()
        else:
            self.releaseKeyboard()
            self.setText("Record Keyboard Shortcut…")

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if not self._recording:
            super().keyPressEvent(event)
            return

        key = event.key()
        # Ignore standalone modifier presses until a main key arrives
        if key in (
            Qt.Key.Key_Control,
            Qt.Key.Key_Shift,
            Qt.Key.Key_Alt,
            Qt.Key.Key_Meta,
            Qt.Key.Key_Super_L,
            Qt.Key.Key_Super_R,
            Qt.Key.Key_AltGr,
        ):
            event.accept()
            return

        mods = event.modifiers()
        if key == Qt.Key.Key_Escape and mods == Qt.KeyboardModifier.NoModifier:
            self.setChecked(False)
            self._toggle_recording(False)
            event.accept()
            return

        basic = shortcut_key(key, self.layout_key())
        if basic is None:
            sign = f"“{chr(key).lower()}”" if 0x20 < key < 0x10000 else "That key"
            self.setText(f"{sign} can't be recorded. Press another, or Esc")
            self.setToolTip("Kloopy goes by the layout chosen in Settings, “Keyboard layout for shortcuts”")
            event.accept()
            return

        qmk_mod = 0
        mac = platform_support.IS_MACOS  # Qt calls Cmd "Control" there, and Control "Meta"
        if mods & Qt.KeyboardModifier.ControlModifier:
            qmk_mod |= QK_LGUI if mac else QK_LCTL
        if mods & Qt.KeyboardModifier.ShiftModifier:
            qmk_mod |= QK_LSFT
        if mods & Qt.KeyboardModifier.AltModifier:
            qmk_mod |= QK_LALT
        if mods & Qt.KeyboardModifier.MetaModifier:
            qmk_mod |= QK_LCTL if mac else QK_LGUI

        code = qmk_mod | basic
        self.setChecked(False)
        self._toggle_recording(False)
        self.shortcutCaptured.emit(code)
        event.accept()


class KdeLayer3Dialog(QDialog):
    """Quick setup dialog to configure a KDE Plasma 6 layer for the active Ploopy model."""

    def __init__(self, model: DeviceModel = MODEL_APLUS, parent: Optional[QWidget] = None,
                 left: bool = False, base: int = 0) -> None:
        """left: mirrored for the left hand; base: the layer that gets the button to it."""
        super().__init__(parent)
        self.model = model
        self.preset, self.trigger_col = list(model.kde_layer_preset), model.kde_trigger_col
        if left:
            self.preset = mirror_row(model, self.preset)
            self.trigger_col = model.mirror_cols.index(self.trigger_col)
        layer_idx = model.kde_layer_index
        trig_btn = model.buttons[self.trigger_col]

        self.setWindowTitle(f"Quick Setup: KDE Plasma 6 Layer {layer_idx} ({model.short_name})")
        self.setMinimumWidth(460)

        layout = QVBoxLayout(self)

        intro = QLabel(
            f"Configure <b>#{trig_btn.col + 1} {trig_btn.name}</b> on Layer {base} to activate "
            f"<b>Layer {layer_idx}</b> with a ready-to-use <b>KDE Plasma 6</b> button map for "
            f"<b>{model.name}</b>.\n"
            "Your current button map will be backed up automatically first."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        mode_box = QGroupBox(f"#{trig_btn.col + 1} {trig_btn.name} activation mode (Layer {base})")
        mode_layout = QVBoxLayout(mode_box)
        self.rb_toggle = QRadioButton(
            f"Toggle Layer {layer_idx} — TG({layer_idx})  (tap once to enter, tap again to exit)"
        )
        self.rb_hold = QRadioButton(
            f"Hold Layer {layer_idx} — MO({layer_idx})  (active while holding button)"
        )
        self.rb_taptoggle = QRadioButton(
            f"Tap-Toggle — TT({layer_idx})  (hold momentary, or multi-tap to lock)"
        )
        self.rb_toggle.setChecked(True)
        mode_layout.addWidget(self.rb_toggle)
        mode_layout.addWidget(self.rb_hold)
        mode_layout.addWidget(self.rb_taptoggle)
        layout.addWidget(mode_box)

        preview_box = QGroupBox(f"Layer {layer_idx} button map to apply")
        preview_layout = QFormLayout(preview_box)
        for btn, kc in zip(model.buttons, self.preset):
            lbl = describe_keycode(kc)
            if btn.col == self.trigger_col:
                lbl = f"Transparent (stays Layer {layer_idx} toggle/hold)"
            preview_layout.addRow(
                f"#{btn.col + 1} {btn.name}:", QLabel(f"{lbl}  [{format_keycode(kc)}]")
            )
        layout.addWidget(preview_box)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(
            f"Backup && Apply to {model.short_name}"
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def selected_trigger_keycode(self) -> int:
        layer_idx = self.model.kde_layer_index
        if self.rb_hold.isChecked():
            return QK_MO | layer_idx
        if self.rb_taptoggle.isChecked():
            return QK_TT | layer_idx
        return QK_TG | layer_idx

    selected_button5_keycode = selected_trigger_keycode


class ShortcutBuilderMixin:
    """The shortcut page of the Assign pane, for MainWindow."""

    def _build_shortcut_page(self) -> None:
        """The Assign pane's "Shortcut…" page: put together, typed, as a keycode, or recorded."""
        # Custom Shortcut / Raw QMK tab
        custom_tab = QWidget()
        cv = QVBoxLayout(custom_tab)

        # Visual Shortcut Builder (works even for KDE global shortcuts like Meta+Alt+C!)
        mac = platform_support.IS_MACOS
        builder_group = QGroupBox("Shortcut Builder (works for the system's own shortcuts)" if mac
                                  else "Shortcut Builder (works for KDE global shortcuts)")
        bv = QVBoxLayout(builder_group)
        bv_hint = QLabel(
            "Build combos macOS takes for itself (e.g. Cmd+Tab, Ctrl+Left) without triggering them:" if mac else
            "Build combos intercepted by KDE (e.g. Meta+Alt+C, Meta+W, Ctrl+Meta+Left) "
            "without triggering them:"
        )
        bv_hint.setWordWrap(True)
        bv.addWidget(bv_hint)

        mod_row = QHBoxLayout()
        self.chk_mod_ctrl = QCheckBox("Ctrl")
        self.chk_mod_shift = QCheckBox("Shift")
        self.chk_mod_alt = QCheckBox("Option" if mac else "Alt")
        self.chk_mod_meta = QCheckBox("Cmd" if mac else "Meta (Super)")
        for chk in (
            self.chk_mod_ctrl,
            self.chk_mod_shift,
            self.chk_mod_alt,
            self.chk_mod_meta,
        ):
            chk.toggled.connect(self._update_builder_preview)
            mod_row.addWidget(chk)
        bv.addLayout(mod_row)

        key_row = QHBoxLayout()
        key_row.addWidget(QLabel("Key:"))
        self.builder_key_combo = QComboBox()
        fill_keys(self.builder_key_combo)
        self.builder_key_combo.currentIndexChanged.connect(self._update_builder_preview)
        key_row.addWidget(self.builder_key_combo, stretch=1)
        btn_apply_builder = QPushButton("Set")
        btn_apply_builder.clicked.connect(self._apply_builder_shortcut)
        key_row.addWidget(btn_apply_builder)
        bv.addLayout(key_row)

        self.builder_preview = QLabel("")
        bv.addWidget(self.builder_preview)
        cv.addWidget(builder_group)

        human_group = QGroupBox("Type Human Shortcut")
        human_layout = QVBoxLayout(human_group)
        human_hint = QLabel("Examples: Cmd+Option+C, cmd-option-c, ctrl+cmd+left, option+space" if mac else
                            "Examples: Meta+Alt+C, meta-alt-c, ctrl+meta+left, alt+space")
        human_hint.setWordWrap(True)
        human_layout.addWidget(human_hint)
        human_row = QHBoxLayout()
        self.human_input = QLineEdit()
        self.human_input.setPlaceholderText("e.g. Cmd+Option+C or ctrl+cmd+left…" if mac else
                                           "e.g. Meta+Alt+C or ctrl+meta+left…")
        self.human_input.returnPressed.connect(self._apply_human_input)
        self.human_input.textEdited.connect(self._on_human_text_edited)
        btn_apply_human = QPushButton("Set")
        btn_apply_human.clicked.connect(self._apply_human_input)
        human_row.addWidget(self.human_input, stretch=1)
        human_row.addWidget(btn_apply_human)
        human_layout.addLayout(human_row)
        cv.addWidget(human_group)

        self.shortcut_extras = [human_group]
        raw_group = self.raw_group = QGroupBox("Raw QMK Keycode / Hex (copy && paste)")
        raw_layout = QVBoxLayout(raw_group)
        raw_hint = QLabel(
            "Canonical QMK expression or hex: LAG(KC_C), LCG(KC_LEFT), TG(3), MO(3), MS_BTN1, 0x0C06"
        )
        raw_hint.setWordWrap(True)
        raw_layout.addWidget(raw_hint)
        raw_row = QHBoxLayout()
        self.raw_input = QLineEdit()
        self.raw_input.setPlaceholderText("e.g. LAG(KC_C) or TG(3) or 0x0C06…")
        self.raw_input.returnPressed.connect(self._apply_raw_input)
        self.raw_input.textEdited.connect(self._on_raw_text_edited)
        btn_copy_raw = QPushButton("Copy")
        btn_copy_raw.setToolTip("Copy Raw QMK keycode to clipboard")
        btn_copy_raw.clicked.connect(lambda: QApplication.clipboard().setText(self.raw_input.text()))
        btn_apply_raw = QPushButton("Set")
        btn_apply_raw.clicked.connect(self._apply_raw_input)
        raw_row.addWidget(self.raw_input, stretch=1)
        raw_row.addWidget(btn_copy_raw)
        raw_row.addWidget(btn_apply_raw)
        raw_layout.addLayout(raw_row)
        self.raw_preview = QLabel("")
        self.raw_preview.setTextFormat(Qt.TextFormat.PlainText)
        self.raw_input.textChanged.connect(self._update_raw_preview)
        raw_layout.addWidget(self.raw_preview)
        cv.addWidget(raw_group)

        rec_group = QGroupBox("Keyboard Recorder (non-global shortcuts)")
        rv = QVBoxLayout(rec_group)
        self.recorder_btn = ShortcutRecorderButton()
        self.recorder_btn.layout_key = lambda: getattr(self.device, "key_layout", "us")
        self.recorder_btn.shortcutCaptured.connect(self._apply_keycode_to_selected)
        rv.addWidget(self.recorder_btn)
        cv.addWidget(rec_group)

        cv.addStretch(1)
        shortcut_scroll = QScrollArea()
        shortcut_scroll.setWidgetResizable(True)
        shortcut_scroll.setFrameShape(QFrame.Shape.NoFrame)
        shortcut_scroll.setWidget(custom_tab)
        self.picker.add_page("Shortcut…", shortcut_scroll)
        self._update_builder_preview()

    def _builder_keycode(self) -> int:
        mods = 0
        if self.chk_mod_ctrl.isChecked():
            mods |= QK_LCTL
        if self.chk_mod_shift.isChecked():
            mods |= QK_LSFT
        if self.chk_mod_alt.isChecked():
            mods |= QK_LALT
        if self.chk_mod_meta.isChecked():
            mods |= QK_LGUI
        basic = int(self.builder_key_combo.currentData() or 0x0004)
        return mods | basic

    def _set_builder_widgets_for_keycode(self, kc: int) -> None:
        kc &= 0xFFFF
        if 0x0004 <= kc <= 0x1FFF:
            basic = kc & 0x00FF
            idx = self.builder_key_combo.findData(basic)
            if idx >= 0:
                mods = kc & 0x0F00
                self.chk_mod_ctrl.setChecked(bool(mods & QK_LCTL))
                self.chk_mod_shift.setChecked(bool(mods & QK_LSFT))
                self.chk_mod_alt.setChecked(bool(mods & QK_LALT))
                self.chk_mod_meta.setChecked(bool(mods & QK_LGUI))
                self.builder_key_combo.setCurrentIndex(idx)
                self._render_builder_preview(kc)
                return

        self.chk_mod_ctrl.setChecked(False)
        self.chk_mod_shift.setChecked(False)
        self.chk_mod_alt.setChecked(False)
        self.chk_mod_meta.setChecked(False)
        self.builder_preview.setText(
            f"<b>Assigned:</b> {html.escape(describe_keycode(kc))} — "
            f"<code>{format_keycode(kc)}</code> (<code>0x{kc:04X}</code>)"
        )

    def _sync_all_shortcut_fields_from_keycode(
        self, kc: int, skip_human: bool = False, skip_raw: bool = False
    ) -> None:
        """Keep Shortcut Builder, Human Shortcut field, and Raw QMK field in sync."""
        self._syncing_shortcut_fields = True
        try:
            self._set_builder_widgets_for_keycode(kc)
            if not skip_human:
                human = format_human_shortcut(kc)
                if human is not None:
                    self.human_input.setText(human)
                elif 0x0004 <= kc <= 0x00FF and self.builder_key_combo.findData(kc) >= 0:
                    lbl = describe_keycode(kc)
                    self.human_input.setText(format_keycode(kc) if lbl.isdigit() else lbl)
                else:
                    self.human_input.setText("")
            if not skip_raw:
                self.raw_input.setText(format_keycode(kc))
        finally:
            self._syncing_shortcut_fields = False

    def _render_builder_preview(self, kc: int) -> None:
        human = format_human_shortcut(kc)
        disp = f"{human} → " if human else ""
        self.builder_preview.setText(
            f"<b>Preview:</b> {disp}<code>{format_keycode(kc)}</code> (<code>0x{kc:04X}</code>)"
        )

    def _update_builder_preview(self) -> None:
        kc = self._builder_keycode()
        self._render_builder_preview(kc)
        if not self._syncing_shortcut_fields and hasattr(self, "raw_input"):
            self._syncing_shortcut_fields = True
            try:
                human = format_human_shortcut(kc)
                lbl = describe_keycode(kc)
                self.human_input.setText(
                    human if human is not None else (format_keycode(kc) if lbl.isdigit() else lbl)
                )
                self.raw_input.setText(format_keycode(kc))
            finally:
                self._syncing_shortcut_fields = False

    def _on_human_text_edited(self, text: str) -> None:
        if self._syncing_shortcut_fields:
            return
        try:
            kc = parse_keycode(text)
        except ValueError:
            return
        self._sync_all_shortcut_fields_from_keycode(kc, skip_human=True, skip_raw=False)

    def _on_raw_text_edited(self, text: str) -> None:
        if self._syncing_shortcut_fields:
            return
        try:
            kc = parse_keycode(text)
        except ValueError:
            return
        self._sync_all_shortcut_fields_from_keycode(kc, skip_human=False, skip_raw=True)

    def _apply_human_input(self) -> None:
        try:
            kc = parse_keycode(self.human_input.text())
        except ValueError as exc:
            self._warn("Invalid Shortcut", str(exc))
            return
        self._apply_keycode_to_selected(kc)

    def _apply_builder_shortcut(self) -> None:
        self._apply_keycode_to_selected(self._builder_keycode())

    def _update_raw_preview(self, text: str) -> None:
        try:
            kc = parse_keycode(text)
            self.raw_preview.setText(
                f"Valid: {describe_keycode(kc)} — {format_keycode(kc)} (0x{kc:04X})"
            )
        except ValueError as exc:
            self.raw_preview.setText(f"Invalid: {exc}")

    def _apply_raw_input(self) -> None:
        try:
            kc = parse_keycode(self.raw_input.text())
        except ValueError as exc:
            self._warn("Invalid QMK Keycode", str(exc))
            return
        self._apply_keycode_to_selected(kc)

    def _run_kde_layer3_wizard(self) -> None:
        base = base_layer(self.model, self._layer_key_cfg())
        dlg = KdeLayer3Dialog(model=self.model, parent=self, left=self._is_left(), base=base)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        trig_kc = dlg.selected_trigger_keycode()
        layer_idx = self.model.kde_layer_index
        trig_col = dlg.trigger_col
        backup_path = self._save_backup_or_warn(self._snapshot().profile, f"pre_kde_layer{layer_idx}")
        if backup_path is None:
            return

        updated = [list(r) for r in self.keymap]
        updated[base][trig_col] = trig_kc
        if layer_idx < len(updated):
            updated[layer_idx][:len(dlg.preset)] = dlg.preset

        self._write_full_keymap(
            updated,
            record_undo=True,
            status_msg=(
                f"Applied KDE Layer {layer_idx} ({format_keycode(trig_kc)} on "
                f"#{trig_col + 1} {self.model.buttons[trig_col].name}). "
                f"Backup saved to {backup_path.name}"
            ),
        )
        if layer_idx < self.layer_combo.count():
            self.layer_combo.setCurrentIndex(layer_idx)
