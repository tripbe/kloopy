"""KDE's own mouse settings for the trackball (speed, acceleration, scrolling): their page. KDE Plasma only."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox, QDoubleSpinBox, QGroupBox, QHBoxLayout, QLabel, QPushButton, QRadioButton, QSlider, QVBoxLayout,
    QWidget,
)

from .kde_mouse import (
    KdeMouseError, KdeMouseSettings, MockKdeMouseBackend, scroll_factor_to_slider, slider_to_scroll_factor,
)


class KdeMousePageMixin:
    """The KDE mouse page, for MainWindow."""

    def _build_kde_mouse_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)

        self.kde_mouse_status = QLabel("Detecting Ploopy A+ in KWin…")
        self.kde_mouse_status.setWordWrap(True)
        self.kde_mouse_status.setStyleSheet("font-weight: bold; padding: 4px 0;")
        layout.addWidget(self.kde_mouse_status)

        # Scrolling settings
        scroll_group = QGroupBox("Scrolling, on this computer")
        sg = QVBoxLayout(scroll_group)

        sf_row = QHBoxLayout()
        sf_row.addWidget(QLabel("Scroll speed:"))
        self.sld_scroll_factor = QSlider(Qt.Orientation.Horizontal)
        self.sld_scroll_factor.setRange(0, 100)
        self.sld_scroll_factor.setValue(scroll_factor_to_slider(1.0))
        self.sld_scroll_factor.valueChanged.connect(self._on_scroll_slider_changed)
        sf_row.addWidget(self.sld_scroll_factor, stretch=1)

        self.spn_scroll_factor = QDoubleSpinBox()
        self.spn_scroll_factor.setRange(0.10, 20.00)
        self.spn_scroll_factor.setSingleStep(0.10)
        self.spn_scroll_factor.setDecimals(2)
        self.spn_scroll_factor.setSuffix("×")
        self.spn_scroll_factor.setValue(1.00)
        self.spn_scroll_factor.valueChanged.connect(self._on_scroll_spin_changed)
        sf_row.addWidget(self.spn_scroll_factor)
        sg.addLayout(sf_row)

        self.chk_natural_scroll = QCheckBox("Invert scroll direction (Natural scrolling)")
        self.chk_natural_scroll.toggled.connect(self._on_kde_mouse_control_changed)
        sg.addWidget(self.chk_natural_scroll)
        layout.addWidget(scroll_group)

        # Pointer settings
        ptr_group = QGroupBox("Pointer, on this computer")
        pg = QVBoxLayout(ptr_group)

        pa_row = QHBoxLayout()
        pa_row.addWidget(QLabel("Pointer speed:"))
        self.sld_ptr_accel = QSlider(Qt.Orientation.Horizontal)
        self.sld_ptr_accel.setRange(-100, 100)
        self.sld_ptr_accel.setValue(0)
        self.sld_ptr_accel.valueChanged.connect(self._on_ptr_slider_changed)
        pa_row.addWidget(self.sld_ptr_accel, stretch=1)

        self.spn_ptr_accel = QDoubleSpinBox()
        self.spn_ptr_accel.setRange(-1.00, 1.00)
        self.spn_ptr_accel.setSingleStep(0.05)
        self.spn_ptr_accel.setDecimals(2)
        self.spn_ptr_accel.setValue(0.00)
        self.spn_ptr_accel.valueChanged.connect(self._on_ptr_spin_changed)
        pa_row.addWidget(self.spn_ptr_accel)
        pg.addLayout(pa_row)

        prof_row = QHBoxLayout()
        prof_row.addWidget(QLabel("Acceleration profile:"))
        self.rb_accel_adaptive = QRadioButton("Adaptive (Standard)")
        self.rb_accel_flat = QRadioButton("Flat (No acceleration)")
        self.rb_accel_adaptive.setChecked(True)
        self.rb_accel_adaptive.toggled.connect(self._on_kde_mouse_control_changed)
        self.rb_accel_flat.toggled.connect(self._on_kde_mouse_control_changed)
        prof_row.addWidget(self.rb_accel_adaptive)
        prof_row.addWidget(self.rb_accel_flat)
        prof_row.addStretch(1)
        pg.addLayout(prof_row)
        self.accel_hint = QWidget()
        hint = QHBoxLayout(self.accel_hint)
        hint.setContentsMargins(0, 0, 0, 0)
        lbl = QLabel("Your trackball can accelerate the pointer itself: precise when slow, fast when fast, "
                     "and the same on every computer.")
        lbl.setWordWrap(True)
        hint.addWidget(lbl, stretch=1)
        btn = QPushButton("Show…")
        btn.clicked.connect(self._show_trackball_acceleration)
        hint.addWidget(btn)
        self.accel_hint.setVisible(False)
        pg.addWidget(self.accel_hint)
        layout.addWidget(ptr_group)

        # General / Ergonomics
        gen_group = QGroupBox("Buttons, on this computer")
        gg = QVBoxLayout(gen_group)
        self.chk_middle_emu = QCheckBox("Middle-click emulation (press Left + Right together)")
        self.chk_middle_emu.toggled.connect(self._on_kde_mouse_control_changed)
        gg.addWidget(self.chk_middle_emu)

        self.chk_left_handed = QCheckBox("Left-handed mode (OS-level Left/Right swap)")
        self.chk_left_handed.toggled.connect(self._on_kde_mouse_control_changed)
        gg.addWidget(self.chk_left_handed)
        layout.addWidget(gen_group)

        # Action buttons
        btn_row = QHBoxLayout()
        btn_refresh = QPushButton("Read again")
        btn_refresh.clicked.connect(self.refresh_kde_mouse)
        btn_defaults = QPushButton("Reset to defaults")
        btn_defaults.clicked.connect(self._reset_kde_mouse_defaults)
        btn_row.addWidget(btn_refresh)
        btn_row.addWidget(btn_defaults)
        btn_row.addStretch(1)
        layout.addLayout(btn_row)

        note = QLabel(
            "Changes apply live via KWin D-Bus exclusively to the currently selected Ploopy "
            "trackball and are saved alongside your layout when exporting JSON or Profiles."
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addStretch(1)

        self._kde_mouse_controls = [
            scroll_group,
            ptr_group,
            gen_group,
            btn_defaults,
        ]
        return tab

    def _show_trackball_acceleration(self) -> None:
        self.show_page("pointer", self.custom_fw_panel.accel_box)
        self.custom_fw_panel.chk_accel_en.setFocus()

    def _set_flat_profile(self) -> None:
        """The trackball accelerates: KDE's own acceleration goes off for it."""
        self.rb_accel_flat.setChecked(True)

    def _update_accel_hints(self) -> None:
        panel = self.custom_fw_panel
        kde = self._kde_mouse_supported and self.kde_mouse.available
        panel.set_os_acceleration(self.kde_mouse_settings.flat_acceleration if kde else None)
        self.accel_hint.setVisible(self._has_custom_fw and panel.client is not None
                                   and not panel.chk_accel_en.isChecked())

    def refresh_kde_mouse(self) -> None:
        if not self._kde_mouse_supported and not isinstance(self.kde_mouse, MockKdeMouseBackend):
            return  # no KWin here (and maybe no QtDBus): the tab is hidden anyway
        try:
            cap = self.kde_mouse.discover(model=self.model)
            settings = self.kde_mouse.read_settings()
        except KdeMouseError as exc:
            self.kde_mouse_status.setText(f"Unavailable: {exc}")
            for w in self._kde_mouse_controls:
                w.setEnabled(False)
            return

        self.kde_mouse_settings = settings
        self.kde_mouse_status.setText(
            f"KWin Device: {cap.name} ({cap.sys_name}, {cap.vendor:04x}:{cap.product:04x})"
        )
        for w in self._kde_mouse_controls:
            w.setEnabled(True)
        self._populate_kde_mouse_ui(settings)
        self._update_accel_hints()

    def _populate_kde_mouse_ui(self, s: KdeMouseSettings) -> None:
        self._syncing_kde_ui = True
        try:
            self.spn_scroll_factor.setValue(s.scroll_factor)
            self.sld_scroll_factor.setValue(scroll_factor_to_slider(s.scroll_factor))
            self.chk_natural_scroll.setChecked(s.natural_scroll)
            self.spn_ptr_accel.setValue(s.pointer_acceleration)
            self.sld_ptr_accel.setValue(int(round(s.pointer_acceleration * 100)))
            self.rb_accel_flat.setChecked(s.flat_acceleration)
            self.rb_accel_adaptive.setChecked(not s.flat_acceleration)
            self.chk_middle_emu.setChecked(s.middle_emulation)
            self.chk_left_handed.setChecked(s.left_handed)
        finally:
            self._syncing_kde_ui = False

    def _collect_kde_mouse_ui(self) -> KdeMouseSettings:
        return KdeMouseSettings(
            scroll_factor=float(self.spn_scroll_factor.value()),
            natural_scroll=self.chk_natural_scroll.isChecked(),
            pointer_acceleration=float(self.spn_ptr_accel.value()),
            flat_acceleration=self.rb_accel_flat.isChecked(),
            middle_emulation=self.chk_middle_emu.isChecked(),
            left_handed=self.chk_left_handed.isChecked(),
        )

    def _on_scroll_slider_changed(self, pos: int) -> None:
        if self._syncing_kde_ui:
            return
        self._syncing_kde_ui = True
        self.spn_scroll_factor.setValue(slider_to_scroll_factor(pos))
        self._syncing_kde_ui = False
        self._apply_kde_mouse_ui()

    def _on_scroll_spin_changed(self, val: float) -> None:
        if self._syncing_kde_ui:
            return
        self._syncing_kde_ui = True
        self.sld_scroll_factor.setValue(scroll_factor_to_slider(val))
        self._syncing_kde_ui = False
        self._apply_kde_mouse_ui()

    def _on_ptr_slider_changed(self, pos: int) -> None:
        if self._syncing_kde_ui:
            return
        self._syncing_kde_ui = True
        self.spn_ptr_accel.setValue(pos / 100.0)
        self._syncing_kde_ui = False
        self._apply_kde_mouse_ui()

    def _on_ptr_spin_changed(self, val: float) -> None:
        if self._syncing_kde_ui:
            return
        self._syncing_kde_ui = True
        self.sld_ptr_accel.setValue(int(round(val * 100)))
        self._syncing_kde_ui = False
        self._apply_kde_mouse_ui()

    def _on_kde_mouse_control_changed(self) -> None:
        if self._syncing_kde_ui:
            return
        self._apply_kde_mouse_ui()

    def _apply_kde_mouse_ui(self) -> None:
        settings = self._collect_kde_mouse_ui()
        self._apply_kde_mouse_settings(settings)

    def _apply_kde_mouse_settings(self, settings: KdeMouseSettings) -> None:
        self.kde_mouse_settings = settings
        self._update_accel_hints()
        if not self.kde_mouse.available:
            return
        try:
            self.kde_mouse.apply_settings(settings)
            self._report(
                f"Applied KDE mouse settings (scroll {settings.scroll_factor:.2f}×, "
                f"speed {settings.pointer_acceleration:+.2f}, "
                f"{'flat' if settings.flat_acceleration else 'adaptive'})",
                3000,
            )
            if self.model.model_id == "aplus" and self.selected_col in (6, 7):
                self._refresh_canvas_and_summary()
        except KdeMouseError as exc:
            self._report(f"KDE mouse update failed: {exc}", 6000)

    def _reset_kde_mouse_defaults(self) -> None:
        defaults = KdeMouseSettings()
        self._populate_kde_mouse_ui(defaults)
        self._apply_kde_mouse_settings(defaults)
