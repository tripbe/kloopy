"""The LED Ring page of the panel: colours, effects, brightness."""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, qGray, QIcon, QPixmap
from PyQt6.QtWidgets import (
    QCheckBox, QColorDialog, QComboBox, QFormLayout, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QPushButton,
    QSlider, QSpinBox, QVBoxLayout, QWidget,
)

from .basic_ui import muted
from .custom_channel import color_name, dir_color_hex, DIR_COLORS, hex_to_qmk_hs, LED_THEMES, qmk_hs_to_hex
from .explain import add_to_title, HelpButton
from .help_window import LED_RING


LAYER_FX_LABELS = (("As above", "auto"), ("Breathing", "breathe"), ("Flash", "laser"),
                   ("Rainbow", "rainbow"), ("Follows the ball", "motion"), ("Steady", "steady"))


class LedsPanelMixin:
    """The LED Ring page, for CustomFirmwarePanel."""

    def _build_leds_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)

        gen = QGroupBox("Ring")
        add_to_title(gen, HelpButton(LED_RING, "LED ring"))
        gf = QFormLayout(gen)
        self.chk_led_enabled = QCheckBox("LED ring on")
        self.chk_led_enabled.toggled.connect(self._on_led_live_change)

        b_row = QHBoxLayout()
        self.sld_led_bright = QSlider(Qt.Orientation.Horizontal)
        self.sld_led_bright.setRange(0, 255)
        self.spn_led_bright = QSpinBox()
        self.spn_led_bright.setRange(0, 255)
        self.sld_led_bright.valueChanged.connect(self.spn_led_bright.setValue)
        self.spn_led_bright.valueChanged.connect(self.sld_led_bright.setValue)
        self.spn_led_bright.valueChanged.connect(self._on_led_live_change)
        b_row.addWidget(self.sld_led_bright, stretch=1)
        b_row.addWidget(self.spn_led_bright)

        self.chk_led_drag = QCheckBox("Own colour while drag scroll is on")
        self.chk_led_blink = QCheckBox("Blink to confirm a change")
        self.chk_led_blink.setToolTip(
            "The ring blinks when a button changes the pointer speed (one blink for each step),\n"
            "Sniper, drag scroll or a wheel. Gestures have their own switch on the Gestures page.")
        for chk in (self.chk_led_blink, self.chk_led_drag):
            chk.toggled.connect(self._update_led_deps)
        self.chk_led_sniper = QCheckBox("Own colour while Sniper is on")
        self.chk_led_caps = QCheckBox("Own colour while Caps Lock is on")
        self.chk_led_caps.setToolTip("Shows the keyboard's Caps Lock, as this computer reports it to the trackball.")
        self.chk_led_fade = QCheckBox("Soft colour changes and blinks")
        self.chk_led_fade.setToolTip(
            "The ring fades between layer, gesture and drag-scroll colours instead of\n"
            "jumping, and fades in and out when it blinks. Needs firmware from Kloopy 0.3.3 on."
        )
        self.spn_led_idle = QSpinBox()
        self.spn_led_idle.setRange(0, 2550)
        self.spn_led_idle.setSingleStep(30)
        self.spn_led_idle.setSuffix(" sec (0 = never sleep)")
        self.chk_led_dim = QCheckBox("Dim instead of off")
        self.chk_led_dim.setToolTip("The ring stays on, much darker, so you still see which layer you are on.")
        self.cmb_led_idle = QComboBox()  # basic mode; the value is spn_led_idle's
        self.cmb_led_idle.activated.connect(
            lambda _i: self.spn_led_idle.setValue(self.cmb_led_idle.currentData()))
        self.spn_led_idle.valueChanged.connect(self._show_led_idle)
        self.spn_led_idle.setToolTip("In steps of 10 seconds")
        self.spn_led_idle.editingFinished.connect(
            lambda: self.spn_led_idle.setValue(-(-self.spn_led_idle.value() // 10) * 10))
        self._show_led_idle()
        self.led_idle_box = QWidget()
        ih = QHBoxLayout(self.led_idle_box)
        ih.setContentsMargins(0, 0, 0, 0)
        ih.addWidget(self.spn_led_idle)
        ih.addWidget(self.cmb_led_idle)
        ih.addWidget(self.chk_led_dim)
        ih.addStretch(1)

        self.cmb_led_theme = QComboBox()
        self.cmb_led_theme.addItem("Choose…")
        for name, what, _fields in LED_THEMES:
            self.cmb_led_theme.addItem(f"{name}: {what[0].lower()}{what[1:]}", name)
        self.cmb_led_theme.setToolTip("Sets everything on this page in one go, except the colours and the brightness.")
        self.cmb_led_theme.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_led_theme.setMinimumContentsLength(18)
        self.cmb_led_theme.activated.connect(self._apply_led_theme)
        gf.addRow("Theme:", self.cmb_led_theme)
        gf.addRow("", self.chk_led_enabled)
        gf.addRow("Brightness:", b_row)
        gf.addRow("", self.chk_led_drag)
        gf.addRow("", self.chk_led_sniper)
        gf.addRow("", self.chk_led_caps)
        gf.addRow("", self.chk_led_blink)
        gf.addRow("", self.chk_led_fade)
        self.cmb_led_pulse = QComboBox()
        for label, style in (("Off", "off"), ("Breathing: slowly brighter and darker", "breathe"),
                             ("Flash: a bright flash that fades", "laser")):
            self.cmb_led_pulse.addItem(label, style)
        self.cmb_pulse_speed = QComboBox()
        for label, speed in (("Normal speed", "normal"), ("Slow", "slow"), ("Fast", "fast")):
            self.cmb_pulse_speed.addItem(label, speed)
        self.cmb_pulse_speed.setAccessibleName("Pulse speed")
        self.chk_pulse_drag = QCheckBox("Drag scroll")
        self.chk_pulse_gesture = QCheckBox("Gestures")
        self.chk_pulse_layers = QCheckBox("Other layers")
        self.chk_pulse_sniper = QCheckBox("Sniper")
        self._pulse_checks = (self.chk_pulse_drag, self.chk_pulse_gesture,
                              self.chk_pulse_layers, self.chk_pulse_sniper)
        self.pulse_box = QWidget()
        pv = QVBoxLayout(self.pulse_box)
        pv.setContentsMargins(0, 0, 0, 0)
        srow = QHBoxLayout()
        srow.addWidget(self.cmb_led_pulse, stretch=1)
        srow.addWidget(self.cmb_pulse_speed)
        pv.addLayout(srow)
        prow = QHBoxLayout()
        prow.addWidget(QLabel("While:"))
        for chk in self._pulse_checks:
            prow.addWidget(chk)
        prow.addStretch(1)
        pv.addLayout(prow)
        self.pulse_box.setToolTip("The ring pulses in its current colour while one of the ticked states is on.")
        self.cmb_led_pulse.currentIndexChanged.connect(self._on_pulse_style_changed)
        self.lbl_led_pulse = QLabel("Pulse:")
        gf.addRow(self.lbl_led_pulse, self.pulse_box)
        self._on_pulse_style_changed()
        gf.addRow("Off when unused:", self.led_idle_box)
        v.addWidget(gen)

        col_box = QGroupBox("Colours (click one to change it) and each layer's effect")
        grid = QGridLayout(col_box)
        self._color_grid = grid
        self._layer_color_btns.clear()
        self._layer_fx_cmbs: List[QComboBox] = []
        for i in range(8):
            btn = QPushButton(f"Layer {i}")
            btn.clicked.connect(lambda _c=False, idx=i: self._pick_layer_color(idx))
            self._layer_color_btns.append(btn)
            grid.addWidget(btn, 2 * (i // 4), i % 4)
            cmb = QComboBox()
            for label, fx in LAYER_FX_LABELS:
                cmb.addItem(label, fx)
            cmb.setToolTip("What the ring does while this layer is on.\n"
                           "“As above”: it pulses only if “Other layers” is ticked above.\n"
                           "“Follows the ball”: brighter the faster you roll.")
            cmb.currentIndexChanged.connect(self._update_led_deps)
            self._layer_fx_cmbs.append(cmb)
            grid.addWidget(cmb, 2 * (i // 4) + 1, i % 4)

        self.btn_col_drag = QPushButton("Drag Scroll Active")
        self.btn_col_drag.clicked.connect(lambda: self._pick_state_color("drag"))
        self.btn_col_gest = QPushButton("Gesture Active")
        self.btn_col_gest.clicked.connect(lambda: self._pick_state_color("gesture"))
        self.btn_col_blink = QPushButton("Confirm Blink")
        self.btn_col_blink.clicked.connect(lambda: self._pick_state_color("blink"))
        self.btn_col_sniper = QPushButton("Sniper")
        self.btn_col_sniper.clicked.connect(lambda: self._pick_state_color("sniper"))
        self.btn_col_caps = QPushButton("Caps Lock")
        self.btn_col_caps.clicked.connect(lambda: self._pick_state_color("caps lock"))
        for n, btn in enumerate((self.btn_col_drag, self.btn_col_gest, self.btn_col_blink,
                                 self.btn_col_sniper, self.btn_col_caps)):
            grid.addWidget(btn, 5 + n // 4, n % 4)
        for col in range(4):
            grid.setColumnStretch(col, 1)
        self.fx_all_box = QWidget()
        arow = QHBoxLayout(self.fx_all_box)
        arow.setContentsMargins(0, 0, 0, 0)
        self.cmb_fx_all = QComboBox()
        self.cmb_fx_all.addItem("Choose…", None)
        for label, fx in LAYER_FX_LABELS:
            self.cmb_fx_all.addItem(label, fx)
        self.cmb_fx_all.setAccessibleName("Effect on every layer")
        self.cmb_fx_all.activated.connect(self._set_every_layer_fx)
        arow.addWidget(QLabel("Effect on every layer:"))
        arow.addWidget(self.cmb_fx_all)
        arow.addStretch(1)
        grid.addWidget(self.fx_all_box, 4, 0, 1, 4)
        # "Follows the ball" with a colour for each way; shown while a layer uses it
        self.dir_box = QWidget()
        dv = QVBoxLayout(self.dir_box)
        dv.setContentsMargins(0, 8, 0, 0)
        dv.addWidget(QLabel("Follows the ball: colour for each direction"))
        drow = QGridLayout()
        self._dir_cmbs: List[QComboBox] = []
        for n, way in enumerate(("Up", "Right", "Down", "Left")):
            cmb = QComboBox()
            for name in DIR_COLORS:
                hx = dir_color_hex(name)
                if hx:
                    pix = QPixmap(14, 14)
                    pix.fill(QColor(hx))
                    cmb.addItem(QIcon(pix), name.capitalize(), name)
                else:
                    cmb.addItem("Layer's colour", name)
            cmb.setAccessibleName(f"Colour when rolling {way.lower()}")
            self._dir_cmbs.append(cmb)
            drow.addWidget(QLabel(way), 0, n)
            drow.addWidget(cmb, 1, n)
            drow.setColumnStretch(n, 1)
        dv.addLayout(drow)
        dv.addWidget(muted("Diagonals mix two colours. At rest the ring shows the layer's colour."))
        grid.addWidget(self.dir_box, 7, 0, 1, 4)
        v.addWidget(col_box)
        self.lbl_led_update = QLabel(
            "Some LED settings, such as a colour for each direction of the ball, need newer firmware "
            "than the trackball has: see the <a href='firmware'>Firmware</a> page.")
        self.lbl_led_update.setWordWrap(True)
        self.lbl_led_update.linkActivated.connect(self.pageRequested.emit)
        v.addWidget(self.lbl_led_update)
        v.addStretch(1)
        return w

    def _on_pulse_style_changed(self, *_args) -> None:
        on = (self.cmb_led_pulse.currentData() or "off") != "off"
        for chk in self._pulse_checks:
            chk.setEnabled(on)
        if on and not self._syncing and not any(chk.isChecked() for chk in self._pulse_checks):
            for chk in (self.chk_pulse_drag, self.chk_pulse_sniper):  # the user's own choice should do something
                chk.setChecked(True)
        self._update_led_deps()

    def _update_led_deps(self, *_args) -> None:
        """Two switches do nothing without another one (pk_refresh_leds, pk_trigger_blink)."""
        if not hasattr(self, "cmb_led_pulse"):
            return
        pulse = (self.cmb_led_pulse.currentData() or "off") != "off"
        own = any(c.currentData() in ("breathe", "laser", "rainbow") for c in getattr(self, "_layer_fx_cmbs", ()))
        self.cmb_pulse_speed.setEnabled(pulse or own)
        self.chk_pulse_drag.setEnabled(pulse and self.chk_led_drag.isChecked())
        self.chk_pulse_drag.setToolTip("" if self.chk_led_drag.isChecked() else
                                       "Needs the ring's own colour while scrolling.")
        if hasattr(self, "dir_box"):
            follows = any(c.currentData() == "motion" for c in self._layer_fx_cmbs)
            self.dir_box.setVisible(follows and getattr(self, "_dirs_ok", True))
        self.chk_gest_blink.setEnabled(self.chk_led_blink.isChecked())
        self.chk_gest_blink.setToolTip("" if self.chk_led_blink.isChecked() else
                                       "Needs “Blink to confirm a change” on the LED ring page.")

    def _apply_led_theme(self, _index: int) -> None:
        """Through the controls, like edits by hand: saved and undone the same way."""
        fields = next((f for n, _w, f in LED_THEMES if n == self.cmb_led_theme.currentData()), None)
        self.cmb_led_theme.setCurrentIndex(0)
        if fields is None:
            return
        for chk, key in ((self.chk_led_enabled, "enabled"), (self.chk_led_fade, "fade"),
                         (self.chk_led_drag, "show_drag_scroll_color"), (self.chk_led_blink, "blink_on_change"),
                         (self.chk_led_sniper, "sniper_color"), (self.chk_led_caps, "caps_color"),
                         (self.chk_pulse_drag, "pulse_drag_scroll"), (self.chk_pulse_gesture, "pulse_gesture"),
                         (self.chk_pulse_layers, "pulse_layers"), (self.chk_pulse_sniper, "pulse_sniper"),
                         (self.chk_led_dim, "idle_dim")):
            chk.setChecked(fields[key])
        self.spn_led_idle.setValue(fields["idle_timeout_sec"])
        for cmb, value in [(self.cmb_led_pulse, fields["pulse_style"]), (self.cmb_pulse_speed, fields["pulse_speed"]),
                           *zip(self._layer_fx_cmbs, fields["layer_fx"])]:
            cmb.setCurrentIndex(cmb.findData(value))

    def _set_every_layer_fx(self, _index: int) -> None:
        fx = self.cmb_fx_all.currentData()
        if fx is not None:
            for cmb in self._layer_fx_cmbs:
                cmb.setCurrentIndex(cmb.findData(fx))
        self.cmb_fx_all.setCurrentIndex(0)

    def _show_led_idle(self, *_args) -> None:
        """Basic mode's list, plus the value in use if it isn't one of the usual ones."""
        now = self.spn_led_idle.value()
        items = {0: "Never", 60: "After 1 minute", 300: "After 5 minutes",
                 600: "After 10 minutes", 1800: "After 30 minutes"}
        items.setdefault(now, f"After {now} seconds")
        self.cmb_led_idle.clear()
        for sec, label in sorted(items.items()):
            self.cmb_led_idle.addItem(label, sec)
        self.chk_led_dim.setEnabled(now > 0)
        self.cmb_led_idle.setCurrentIndex(self.cmb_led_idle.findData(now))

    def _refresh_swatch_titles(self) -> None:
        for i, btn in enumerate(self._layer_color_btns):
            self._style_swatch(btn, self._swatch_title(i), self.cfg.leds.layer_hs[i])
            btn.setVisible(self._expert or i not in self._hidden_layers)
            self._layer_fx_cmbs[i].setVisible(not btn.isHidden() and getattr(self, "_layer_fx_ok", True))
            self._layer_fx_cmbs[i].setAccessibleName(f"Effect of {self._swatch_title(i)}")
        shown = [i for i, b in enumerate(self._layer_color_btns) if not b.isHidden()]
        for n, i in enumerate(shown):  # no gaps for the layers left out
            self._color_grid.addWidget(self._layer_color_btns[i], 2 * (n // 4), n % 4)
            self._color_grid.addWidget(self._layer_fx_cmbs[i], 2 * (n // 4) + 1, n % 4)
        self._style_state_swatches()

    def _swatch_title(self, i: int) -> str:
        """The layer's name, in expert mode with its number, like its tab."""
        if i >= len(self._layer_titles):
            return f"Layer {i}"
        name = self._layer_titles[i]
        if self._expert and name != f"Layer {i}":
            name = f"L{i}: {name}"
        if len(name) > 22:  # a long one would widen the page
            name = name[:21].rstrip() + "…"
        return name.replace("&", "&&")

    def _refresh_color_swatches(self) -> None:
        canvas_colors: Dict[int, QColor] = {}
        for i, btn in enumerate(self._layer_color_btns):
            hs = self.cfg.leds.layer_hs[i]
            canvas_colors[i] = QColor(qmk_hs_to_hex(*hs))
            self._style_swatch(btn, self._swatch_title(i), hs)
        self._style_state_swatches()
        # devices without LEDs keep the canvas's default layer colours
        self.ledColorsChanged.emit(canvas_colors if getattr(self, "_has_leds", False) else {})

    def _style_state_swatches(self) -> None:
        self._style_swatch(self.btn_col_drag, "Drag Scroll" if self._expert else "Scrolling",
                           self.cfg.leds.drag_scroll_hs)
        self._style_swatch(self.btn_col_gest, "Gesture", self.cfg.leds.gesture_hs)
        self._style_swatch(self.btn_col_blink, "Blink", self.cfg.leds.blink_hs)
        self._style_swatch(self.btn_col_sniper, "Sniper", self.cfg.leds.sniper_hs)
        self._style_swatch(self.btn_col_caps, "Caps Lock", self.cfg.leds.caps_hs)

    def _style_swatch(self, btn: QPushButton, title: str, hs: Tuple[int, int]) -> None:
        hx = qmk_hs_to_hex(*hs)
        c = QColor(hx)
        fg = "#0f172a" if qGray(c.rgb()) > 150 else "#f8fafc"
        btn.setText(title)
        btn.setAccessibleName(f"{title.replace('&&', '&')}, {color_name(*hs)}")
        btn.setStyleSheet(
            f"background-color: {hx}; color: {fg}; font-weight: bold; padding: 6px; border-radius: 5px; "
            "border: 1px solid palette(mid);"
        )

    def _pick_layer_color(self, layer_idx: int) -> None:
        cur = QColor(qmk_hs_to_hex(*self.cfg.leds.layer_hs[layer_idx]))
        chosen = QColorDialog.getColor(cur, self, f"Pick Layer {layer_idx} LED colour")
        if not chosen.isValid():
            return
        self.cfg.leds.layer_hs[layer_idx] = hex_to_qmk_hs(chosen.name())
        self._refresh_color_swatches()
        self._on_led_live_change()

    def edit_layer_color(self, layer_idx: int, parent: Optional[QWidget] = None) -> bool:
        """Colour window for one layer's LED ring, opened from a click on the ball. The colour
        shows on the trackball while choosing (RAM only); Cancel restores it. True: chosen."""
        if self.client is None or not (0 <= layer_idx < len(self.cfg.leds.layer_hs)):
            return False
        old = tuple(self.cfg.leds.layer_hs[layer_idx])
        dlg = QColorDialog(QColor(qmk_hs_to_hex(*old)), parent or self)
        dlg.setWindowTitle(f"Layer {layer_idx} LED colour")

        def preview(c: QColor) -> None:
            if c.isValid():
                self.cfg.leds.layer_hs[layer_idx] = hex_to_qmk_hs(c.name())
                self._refresh_color_swatches()
                self._on_led_live_change()

        dlg.currentColorChanged.connect(preview)
        accepted = dlg.exec() == QColorDialog.DialogCode.Accepted
        if accepted and dlg.selectedColor().isValid():
            preview(dlg.selectedColor())
            return True
        self.cfg.leds.layer_hs[layer_idx] = old
        self._refresh_color_swatches()
        self._on_led_live_change()
        return False

    def _pick_state_color(self, which: str) -> None:
        attr = {"drag": "drag_scroll_hs", "gesture": "gesture_hs", "blink": "blink_hs",
                "sniper": "sniper_hs", "caps lock": "caps_hs"}[which]
        cur = QColor(qmk_hs_to_hex(*getattr(self.cfg.leds, attr)))
        chosen = QColorDialog.getColor(cur, self, f"Pick {which.title()} LED colour")
        if not chosen.isValid():
            return
        setattr(self.cfg.leds, attr, hex_to_qmk_hs(chosen.name()))
        self._refresh_color_swatches()
        self._on_led_live_change()

    def _on_led_live_change(self) -> None:
        """Preview LED changes immediately in RAM without wearing out flash."""
        if self._syncing or self.client is None:
            return
        self.cfg.leds.enabled = self.chk_led_enabled.isChecked()
        self.cfg.leds.brightness = self.spn_led_bright.value()
        try:
            self.client.write_leds(self.cfg.leds)
        except Exception:
            pass
