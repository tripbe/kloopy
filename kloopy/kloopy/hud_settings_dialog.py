"""Settings for the on-screen gesture guide (``kloopy --hud``), inside Kloopy.

The guide watches its settings file, so saving here applies at once; nothing is stored on
the trackball.
"""

from __future__ import annotations

from typing import Callable, Optional

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from . import platform_support
from .canvas import LAYER_RING_COLORS
from .custom_channel import recommended_gestures
from .hud import GestureRing, HudSettings, gesture_label, instance_name, load_settings, save_settings
from .plain_text import QMessageBox

THEME_NAMES = (("Dark", "dark"), ("Like the desktop (light or dark)", "desktop"), ("Light", "light"),
               ("High contrast", "contrast"), ("Highlight in the layer's colour", "layer"),
               ("Your own colours", "custom"))


def guide_running() -> bool:
    """True when a guide holds its single-instance name."""
    from PyQt6.QtNetwork import QLocalSocket

    sock = QLocalSocket()
    sock.connectToServer(platform_support.socket_name(instance_name()))
    ok = sock.waitForConnected(200)
    if ok:
        sock.disconnectFromServer()
    return ok


class GuidePreview(QWidget):
    """The ring as it will look, over something light and something dark."""

    SIZE = 330

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setFixedSize(self.SIZE + 20, self.SIZE + 20)
        self.setAccessibleName("Preview of the gesture guide")
        self.ring = GestureRing("window", self.SIZE)  # never shown, only painted
        self.ring.setParent(self, Qt.WindowType.Widget)
        self.ring.hide()
        codes = recommended_gestures(platform_support.desktop())[1]
        self.ring.set_labels([gesture_label(k) for k in codes], False)

    def show_look(self, settings: HudSettings) -> None:
        color = LAYER_RING_COLORS[2].name()
        self.ring.set_layer(2, "Control", color)
        self.ring.set_layer_color(color if settings.layer_border else None)
        self.ring.apply_look(settings)
        self.ring.set_ring_size(self.SIZE)
        self.ring.begin(40)
        self.ring.move_to(44, 0, 0)
        self.ring.opacity = 1.0
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        back = QLinearGradient(0, 0, self.width(), self.height())
        for at, c in ((0.0, "#dfe6ee"), (0.45, "#a9bccd"), (0.55, "#4d6478"), (1.0, "#1d2833")):
            back.setColorAt(at, QColor(c))
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(back)
        p.drawRoundedRect(QRectF(self.rect()), 8, 8)
        p.translate(QPointF(10, 10))
        self.ring._paint(p)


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

        self.chk_message = QCheckBox("Show the action's name after a quick gesture")
        self.chk_message.setChecked(s.action_message)
        self.chk_message.setToolTip("When a gesture is done before the guide appears, show "
                                    "\u201c\u2192 Next Desktop\u201d briefly where the guide would be")
        self.spin_message = QSpinBox()
        self.spin_message.setRange(300, 3000)
        self.spin_message.setSingleStep(100)
        self.spin_message.setSuffix(" ms")
        self.spin_message.setValue(s.action_message_ms)
        self.spin_message.setToolTip("How long the action's name stays")
        self.spin_message.setEnabled(s.action_message)
        self.chk_message.toggled.connect(self.spin_message.setEnabled)
        message_row = QHBoxLayout()
        message_row.addWidget(self.chk_message)
        message_row.addWidget(self.spin_message)
        message_row.addStretch(1)
        form.addRow(message_row)

        self.cmb_layer_message = QComboBox()
        self.cmb_layer_message.addItem("Off", "off")
        self.cmb_layer_message.addItem("When a wheel switches layers", "wheel")
        self.cmb_layer_message.addItem("On every layer change", "all")
        self.cmb_layer_message.setCurrentIndex(max(0, self.cmb_layer_message.findData(s.layer_message)))
        self.cmb_layer_message.setToolTip(
            "Show the new layer's name briefly, in its colour. \u201cEvery change\u201d includes "
            "layers held only briefly with a button. Needs the current firmware.")
        self.spin_layer_message = QSpinBox()
        self.spin_layer_message.setRange(300, 3000)
        self.spin_layer_message.setSingleStep(100)
        self.spin_layer_message.setSuffix(" ms")
        self.spin_layer_message.setValue(s.layer_message_ms)
        self.spin_layer_message.setToolTip("How long the layer's name stays")
        self.spin_layer_message.setEnabled(s.layer_message != "off")
        self.cmb_layer_message.currentIndexChanged.connect(
            lambda _i: self.spin_layer_message.setEnabled(self.cmb_layer_message.currentData() != "off"))
        layer_row = QHBoxLayout()
        layer_row.addWidget(self.cmb_layer_message)
        layer_row.addWidget(self.spin_layer_message)
        layer_row.addStretch(1)
        form.addRow("Layer name:", layer_row)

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
        self.cmb_style.addItem("Disc behind the labels", "disc")
        self.cmb_style.addItem("Pie slices, like the Gestures page", "pie")
        self.cmb_style.addItem("Labels only (more of the desktop shows)", "labels")
        self.cmb_style.addItem("Minimal: only the action you're flicking towards", "minimal")
        self.cmb_style.setCurrentIndex(max(0, self.cmb_style.findData(s.style)))
        form.addRow("Style:", self.cmb_style)

        self.cmb_theme = QComboBox()
        for label, key in THEME_NAMES:
            self.cmb_theme.addItem(label, key)
        self.cmb_theme.setCurrentIndex(max(0, self.cmb_theme.findData(s.theme)))
        form.addRow("Theme:", self.cmb_theme)
        self._colors = {"color_back": s.color_back, "color_text": s.color_text, "color_accent": s.color_accent}
        self.color_buttons = {}
        for key, label in (("color_back", "Background"), ("color_text", "Text"), ("color_accent", "Highlight")):
            btn = self.color_buttons[key] = QPushButton(label)
            btn.setAutoDefault(False)
            btn.clicked.connect(lambda _=False, k=key: self._pick_color(k))
            self._show_color(key)
        self.color_row = self._row(*self.color_buttons.values())
        form.addRow("Colours:", self.color_row)
        self.cmb_theme.currentIndexChanged.connect(
            lambda _i: form.setRowVisible(self.color_row, self.cmb_theme.currentData() == "custom"))
        form.setRowVisible(self.color_row, s.theme == "custom")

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

        self.chk_learn_carry = QCheckBox("Carry out the actions while learning")
        self.chk_learn_carry.setChecked(s.learn_carry_out)
        self.chk_learn_carry.setToolTip("For \u201cLearn gestures\u201d in the guide's tray menu. "
                                        "Off: the gestures are only shown, nothing happens.")
        form.addRow(self.chk_learn_carry)

        self.chk_debug = QCheckBox("Write a debug log (hud.log in Kloopy's settings folder)")
        self.chk_debug.setChecked(s.debug)
        self.chk_debug.setToolTip("Every gesture and what the guide did with it, for finding out "
                                  "why the ring didn't appear. Off: the guide logs nothing.")
        form.addRow(self.chk_debug)
        self.preview = GuidePreview()
        side = QVBoxLayout()
        side.addWidget(self.preview)
        side.addStretch(1)
        both = QHBoxLayout()
        both.addLayout(form, 1)
        both.addSpacing(12)
        both.addLayout(side)
        lay.addLayout(both)
        for cmb in (self.cmb_style, self.cmb_theme):
            cmb.currentIndexChanged.connect(self._update_preview)
        for sld in (self.sld_opacity, self.sld_text):
            sld.valueChanged.connect(self._update_preview)
        for chk in (self.chk_keys, self.chk_border):
            chk.toggled.connect(self._update_preview)
        self._update_preview()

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
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        for x in widgets:
            h.addWidget(x)
        return w

    def _update_preview(self, *_args) -> None:
        self.preview.show_look(self.chosen())

    def _show_color(self, key: str) -> None:
        pm = QPixmap(16, 16)
        pm.fill(QColor(self._colors[key]))
        self.color_buttons[key].setIcon(QIcon(pm))

    def _pick_color(self, key: str) -> None:
        c = QColorDialog.getColor(QColor(self._colors[key]), self, self.color_buttons[key].text())
        if c.isValid():
            self._colors[key] = c.name()
            self._show_color(key)
            self._update_preview()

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
            learn_carry_out=self.chk_learn_carry.isChecked(),
            action_message=self.chk_message.isChecked(),
            action_message_ms=self.spin_message.value(),
            layer_message=self.cmb_layer_message.currentData(),
            layer_message_ms=self.spin_layer_message.value(),
            theme=self.cmb_theme.currentData(),
            **self._colors,
        )

    def accept(self) -> None:
        settings = self.chosen()
        save_settings(settings, self._path)  # a running guide applies it at once
        if self.chk_autostart.isChecked() != platform_support.autostart_enabled():
            try:
                platform_support.set_autostart(self.chk_autostart.isChecked())
            except (OSError, ValueError) as exc:
                QMessageBox.warning(self, "Start at Login", str(exc))
        if settings.enabled and not self._running():
            self._start()
        super().accept()
