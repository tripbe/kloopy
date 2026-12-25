"""Settings for the on-screen gesture guide (``kloopy --hud``), inside Kloopy.

The guide watches its settings file, so saving here applies at once; nothing is stored on
the trackball.
"""

from __future__ import annotations

from typing import Callable, Optional

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from . import platform_support
from .hud import HudSettings, instance_name, load_settings, save_settings


def guide_running() -> bool:
    """True when a guide holds its single-instance name."""
    from PyQt6.QtNetwork import QLocalSocket

    sock = QLocalSocket()
    sock.connectToServer(instance_name())
    ok = sock.waitForConnected(200)
    if ok:
        sock.disconnectFromServer()
    return ok


class HudSettingsDialog(QDialog):
    """On/off, start at login, delay, size, placement and opacity of the guide."""

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        *,
        settings_path=None,
        running: Callable[[], bool] = guide_running,
        start: Callable[[], None] = lambda: platform_support.start_detached(
            platform_support.hud_command()
        ),
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("On-screen gesture guide")
        self._path = settings_path
        self._running = running
        self._start = start
        s = load_settings(settings_path)

        lay = QVBoxLayout(self)
        intro = QLabel(
            "While a gesture button is held, the guide shows the gestures of the active layer "
            "around the pointer, and what was triggered. It needs firmware with gesture "
            "events (Build & Flash: “On-screen gesture guide support”)."
        )
        intro.setWordWrap(True)
        lay.addWidget(intro)

        form = QFormLayout()
        self.chk_enabled = QCheckBox("Show the guide")
        self.chk_enabled.setChecked(s.enabled)
        form.addRow(self.chk_enabled)
        self.chk_autostart = QCheckBox("Start the guide when I log in")
        self.chk_autostart.setChecked(platform_support.autostart_enabled())
        form.addRow(self.chk_autostart)
        self.chk_icon = QCheckBox("Show an icon in the system tray (pause, settings, quit)")
        self.chk_icon.setChecked(s.show_icon)
        self.chk_tray_layer = QCheckBox("Show the active layer on the tray icon (\u201cL1\u201d in its colour)")
        self.chk_tray_layer.setChecked(s.tray_layer)
        self.chk_tray_layer.setToolTip("Read with each lease renewal, so up to 4 s after a layer "
                                       "switch; at once when a gesture starts")
        self.chk_icon.setToolTip(
            "Where the desktop has a tray. On Windows 11 new icons start in the hidden area "
            "(^); pin it under Settings › Personalization › Taskbar › Other system tray icons."
        )
        form.addRow(self.chk_icon)
        form.addRow(self.chk_tray_layer)

        self.spin_delay = QSpinBox()
        self.spin_delay.setRange(0, 2000)
        self.spin_delay.setSingleStep(50)
        self.spin_delay.setSuffix(" ms")
        self.spin_delay.setValue(s.delay_ms)
        self.spin_delay.setToolTip("Quick gestures finish before this and show no guide")
        form.addRow("Show after holding:", self.spin_delay)

        self.sld_size = QSlider(Qt.Orientation.Horizontal)
        self.sld_size.setRange(200, 800)
        self.sld_size.setSingleStep(20)
        self.sld_size.setValue(s.size)
        self.spin_size = self._number_for(self.sld_size, " px")
        form.addRow("Size:", self._row(self.sld_size, self.spin_size))

        self.cmb_position = QComboBox()
        self.cmb_position.addItem("At the pointer", "pointer")
        self.cmb_position.addItem("Centre of the screen", "center")
        if platform_support.hud_window_mode() == "plain":
            # Wayland without layer-shell (e.g. GNOME): no pointer position, no placement
            self.cmb_position.model().item(0).setEnabled(False)
            self.cmb_position.setToolTip("This desktop doesn't let the guide appear at the pointer")
            if s.position == "pointer":
                s.position = "center"
        self.cmb_position.setCurrentIndex(max(0, self.cmb_position.findData(s.position)))
        form.addRow("Placement:", self.cmb_position)

        self.sld_opacity = QSlider(Qt.Orientation.Horizontal)
        self.sld_opacity.setRange(30, 100)
        self.sld_opacity.setValue(round(s.opacity * 100))
        self.spin_opacity = self._number_for(self.sld_opacity, " %")
        form.addRow("Opacity:", self._row(self.sld_opacity, self.spin_opacity))

        self.cmb_style = QComboBox()
        self.cmb_style.addItem("Dark disc behind the labels", "disc")
        self.cmb_style.addItem("Labels only (more of the desktop shows)", "labels")
        self.cmb_style.addItem("Minimal: only the action you're flicking towards", "minimal")
        self.cmb_style.setCurrentIndex(max(0, self.cmb_style.findData(s.style)))
        form.addRow("Style:", self.cmb_style)

        self.cmb_offset = QComboBox()
        for label, key in (("Centred on the pointer", "center"), ("Above the pointer", "above"),
                           ("Below the pointer", "below"), ("Left of the pointer", "left"),
                           ("Right of the pointer", "right")):
            self.cmb_offset.addItem(label, key)
        self.cmb_offset.setCurrentIndex(max(0, self.cmb_offset.findData(s.offset)))
        form.addRow("Relative to the pointer:", self.cmb_offset)
        # only matters at the pointer, not in the middle of the screen
        self.cmb_position.currentIndexChanged.connect(
            lambda _i: self.cmb_offset.setEnabled(self.cmb_position.currentData() == "pointer"))
        self.cmb_offset.setEnabled(self.cmb_position.currentData() == "pointer")

        self.sld_text = QSlider(Qt.Orientation.Horizontal)
        self.sld_text.setRange(80, 150)
        self.sld_text.setSingleStep(10)
        self.sld_text.setValue(s.text_size)
        self.spin_text = self._number_for(self.sld_text, " %")
        form.addRow("Text size:", self._row(self.sld_text, self.spin_text))

        self.chk_keys = QCheckBox("Show the shortcut keys under each action")
        self.chk_keys.setChecked(s.show_keys)
        form.addRow(self.chk_keys)
        self.chk_border = QCheckBox("Edge in the layer's colour (A+: its LED colour)")
        self.chk_border.setChecked(s.layer_border)
        form.addRow(self.chk_border)

        self.cmb_buttons = QComboBox()
        self.cmb_buttons.addItem("Off", "off")
        self.cmb_buttons.addItem("List beside the ring while a gesture is held", "gestures")
        self.cmb_buttons.addItem("Picture of the trackball beside the ring", "picture")
        self.cmb_buttons.setCurrentIndex(max(0, self.cmb_buttons.findData(s.buttons)))
        self.cmb_buttons.setToolTip("The active layer's button actions, next to the gestures")
        form.addRow("Button actions:", self.cmb_buttons)

        self.chk_debug = QCheckBox("Write a debug log (hud.log in Kloopy's settings folder)")
        self.chk_debug.setChecked(s.debug)
        self.chk_debug.setToolTip("Every gesture and what the guide did with it, for finding out "
                                  "why the ring didn't appear. Off: the guide logs nothing.")
        form.addRow(self.chk_debug)
        lay.addLayout(form)

        self.lbl_status = QLabel()
        self.lbl_status.setWordWrap(True)
        lay.addWidget(self.lbl_status)
        self._update_status()

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    @staticmethod
    def _number_for(slider: QSlider, suffix: str) -> QSpinBox:
        """A number field next to a slider, for an exact value."""
        spin = QSpinBox()
        spin.setRange(slider.minimum(), slider.maximum())
        spin.setSingleStep(slider.singleStep())
        spin.setSuffix(suffix)
        spin.setValue(slider.value())
        slider.valueChanged.connect(spin.setValue)
        spin.valueChanged.connect(slider.setValue)
        return spin

    @staticmethod
    def _row(*widgets: QWidget) -> QWidget:
        from PyQt6.QtWidgets import QHBoxLayout

        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        for x in widgets:
            h.addWidget(x)
        return w

    def _update_status(self) -> None:
        self.lbl_status.setText(
            "The guide is running." if self._running() else "The guide is not running."
        )

    def chosen(self) -> HudSettings:
        return HudSettings(
            enabled=self.chk_enabled.isChecked(),
            delay_ms=self.spin_delay.value(),
            size=self.sld_size.value(),
            position=self.cmb_position.currentData(),
            opacity=self.sld_opacity.value() / 100,
            show_icon=self.chk_icon.isChecked(),
            buttons=self.cmb_buttons.currentData(),
            debug=self.chk_debug.isChecked(),
            style=self.cmb_style.currentData(),
            layer_border=self.chk_border.isChecked(),
            show_keys=self.chk_keys.isChecked(),
            text_size=self.sld_text.value(),
            offset=self.cmb_offset.currentData(),
            tray_layer=self.chk_tray_layer.isChecked(),
        )

    def accept(self) -> None:
        settings = self.chosen()
        save_settings(settings, self._path)  # a running guide applies it at once
        if self.chk_autostart.isChecked() != platform_support.autostart_enabled():
            platform_support.set_autostart(self.chk_autostart.isChecked())
        if settings.enabled and not self._running():
            self._start()
        super().accept()
