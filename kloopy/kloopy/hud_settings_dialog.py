"""Settings for the on-screen gesture guide (``kloopy --hud``), inside Kloopy.

The guide watches its settings file, so saving here applies at once; nothing is stored on
the trackball.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QIcon, QPixmap
from PyQt6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from . import platform_support, ring_themes
from .fitting import HeightScroll, fits_screen
from .hud_preview import GuidePreview
from .hud_esc import can_take_esc
from .hud_settings import PER_TRACKBALL_KEYS, HudSettings, load_settings, save_settings
from .plain_text import QMessageBox

THEME_NAMES = (("Dark", "dark"), ("Like the desktop (light or dark)", "desktop"), ("Light", "light"),
               ("High contrast", "contrast"), ("Highlight in the layer's colour", "layer"),
               ("Your own colours", "custom"))


def _select(cmb: QComboBox, value) -> None:
    """Choose the entry with this value (the first one if there is none)."""
    cmb.setCurrentIndex(max(0, cmb.findData(value)))


def _combo(items, current, tip: str = "") -> QComboBox:
    """A choice of (label, value) entries with `current` chosen."""
    cmb = QComboBox()
    for label, key in items:
        cmb.addItem(label, key)
    _select(cmb, current)
    if tip:
        cmb.setToolTip(tip)
    return cmb


def _check(text: str, checked: bool, tip: str = "") -> QCheckBox:
    chk = QCheckBox(text)
    chk.setChecked(checked)
    if tip:
        chk.setToolTip(tip)
    return chk


def _ms_spin(value: int, tip: str) -> QSpinBox:
    """How long a message stays: 300 to 3000 ms."""
    spin = QSpinBox()
    spin.setRange(300, 3000)
    spin.setSingleStep(100)
    spin.setSuffix(" ms")
    spin.setValue(value)
    spin.setToolTip(tip)
    return spin


def _choice_with_ms(choice: QWidget, spin: QSpinBox, follow: bool = True) -> QHBoxLayout:
    """A message's choice with its time beside it; the time is only open while the message is
    on (follow=False: left as it is, for a choice that can't be made here)."""
    if follow:
        if isinstance(choice, QCheckBox):
            spin.setEnabled(choice.isChecked())
            choice.toggled.connect(spin.setEnabled)
        else:
            spin.setEnabled(choice.currentData() != "off")
            choice.currentIndexChanged.connect(lambda _i: spin.setEnabled(choice.currentData() != "off"))
    row = QHBoxLayout()
    row.addWidget(choice)
    row.addWidget(spin)
    row.addStretch(1)
    return row


def _read(w: QWidget):
    """A control's value: on/off, the chosen entry's value or the number."""
    if isinstance(w, QCheckBox):
        return w.isChecked()
    if isinstance(w, QComboBox):
        return w.currentData()
    return w.value()


def _writer(w: QWidget) -> Callable[[object], None]:
    if isinstance(w, QCheckBox):
        return w.setChecked
    if isinstance(w, QComboBox):
        return lambda v: _select(w, v)
    return w.setValue


def guide_running() -> bool:
    """True when a guide holds its single-instance name (also one that doesn't answer)."""
    from .hud import guide_name_taken

    return guide_name_taken()


def known_trackballs(settings: HudSettings) -> List[Tuple[str, str]]:
    """(serial, title) of the trackballs the window can have settings for: those connected that
    report a serial number, then those with settings of their own that aren't connected. The
    title is the user's name or the model (with what tells two apart); never logged."""
    from . import trackball_names

    out: List[Tuple[str, str]] = []
    try:
        from .hid_device import list_connected_ploopy_devices

        found = [d for d in list_connected_ploopy_devices() if d.model.supports_custom_fw and d.serial]
    except Exception:
        found = []
    for d in found:
        alone = sum(1 for o in found if o.model.model_id == d.model.model_id) == 1
        if all(d.serial != k for k, _t in out):
            out.append((d.serial, trackball_names.title(d, alone)))
    away = 0
    for serial in settings.trackballs:
        if all(serial != k for k, _t in out):
            name = trackball_names.get(serial)
            away += not name
            out.append((serial, f"{name} (not connected)" if name else f"Another trackball {away} (not connected)"))
    return out


def _start_guide() -> None:
    platform_support.start_detached(platform_support.hud_command())


class HudSettingsDialog(QDialog):
    """On/off, start at login, delay, size, placement and opacity of the guide."""

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        *,
        settings_path=None,
        running: Callable[[], bool] = guide_running,
        start: Optional[Callable[[], None]] = None,
        trackballs: Optional[Callable[[HudSettings], List[Tuple[str, str]]]] = None,
        example_programs=None,  # () -> made-up programs for "Example: Launcher" (tests, pictures)
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("On-screen gesture guide")
        self._path = settings_path
        self._running = running
        self._start = start
        self._default_start = _start_guide
        if start is None:
            self._start = _start_guide
        s = load_settings(settings_path)

        lay = QVBoxLayout(self)
        intro = QLabel(
            "While a gesture button is held, the guide shows the gestures of the active layer "
            "around the pointer, and what was triggered. It needs firmware with gesture "
            "events (Build & Flash: “On-screen gesture guide support”)."
        )
        intro.setWordWrap(True)
        inside = QWidget()  # scrolls where the screen is too low for all of it
        page = QVBoxLayout(inside)
        page.setContentsMargins(0, 0, 0, 0)
        page.addWidget(intro)

        form = QFormLayout()
        self._form = form
        # settings per trackball: shown when there are at least two to choose from
        self._base = s
        self._own: Dict[str, Dict[str, object]] = {k: dict(v) for k, v in s.trackballs.items()}
        self._view = ""  # "" = for all trackballs, else a serial number
        self.cmb_for = QComboBox()
        self.cmb_for.addItem("All trackballs", "")
        for serial, title in (trackballs or known_trackballs)(s):
            self.cmb_for.addItem(title, serial)
        self.cmb_for.setToolTip("A trackball keeps only what you change for it; everything else "
                                "follows the settings for all trackballs")
        self.btn_for_all = QPushButton("Use the settings for all trackballs")
        self.btn_for_all.setToolTip("Forget what this trackball has of its own")
        self.btn_for_all.clicked.connect(self._forget_own)
        for_row = QHBoxLayout()
        for_row.addWidget(self.cmb_for, 1)
        for_row.addWidget(self.btn_for_all)
        form.addRow("Settings for:", for_row)
        self._for_row = for_row
        self.chk_trackball_on = QCheckBox("Show the guide for this trackball")
        form.addRow(self.chk_trackball_on)
        self.lbl_for_hint = QLabel("Bold: this trackball's own. Greyed: the same for all trackballs.")
        self.lbl_for_hint.setWordWrap(True)
        form.addRow(self.lbl_for_hint)

        self.chk_enabled = _check("Show the guide", s.enabled)
        form.addRow(self.chk_enabled)
        self.chk_autostart = _check("Start the guide when I log in", platform_support.autostart_enabled())
        form.addRow(self.chk_autostart)
        self.chk_icon = _check(
            "Show an icon in the system tray (layers, profiles, Kloopy, pause, quit)", s.show_icon,
            "One icon for the guide and Kloopy: while it shows, Kloopy hides its own (unless "
            "\u201cKeep running in the system tray when closed\u201d is on). Off: Kloopy shows its icon "
            "again. Where the desktop has a tray. On Windows 11 new icons start in the hidden area "
            "(^); pin it under Settings › Personalization › Taskbar › Other system tray icons.")
        self.chk_tray_layer = _check(
            "Show the active layer on the tray icon (\u201cL1\u201d in its colour)", s.tray_layer,
            "Read with each lease renewal, so up to 4 s after a layer switch; at once when a gesture starts")
        form.addRow(self.chk_icon)
        form.addRow(self.chk_tray_layer)

        self.spin_delay = QSpinBox()
        self.spin_delay.setRange(0, 2000)
        self.spin_delay.setSingleStep(50)
        self.spin_delay.setSuffix(" ms")
        self.spin_delay.setValue(s.delay_ms)
        self.spin_delay.setToolTip("Quick gestures finish before this and show no guide")
        form.addRow("Show after holding:", self.spin_delay)

        self.chk_message = _check("Show the action's name after a quick gesture", s.action_message,
                                  "When a gesture is done before the guide appears, show "
                                  "\u201c\u2192 Next Desktop\u201d briefly where the guide would be")
        self.spin_message = _ms_spin(s.action_message_ms, "How long the action's name stays")
        form.addRow(_choice_with_ms(self.chk_message, self.spin_message))

        self.cmb_layer_message = _combo(
            (("Off", "off"), ("When a wheel switches layers", "wheel"), ("On every layer change", "all")),
            s.layer_message,
            "Show the new layer's name briefly, in its colour. \u201cEvery change\u201d includes "
            "layers held only briefly with a button. Needs the current firmware.")
        self.spin_layer_message = _ms_spin(s.layer_message_ms, "How long the layer's name stays")
        form.addRow("Layer name:", _choice_with_ms(self.cmb_layer_message, self.spin_layer_message))

        from . import hud as _hud

        self.cmb_copied = _combo((("Off", "off"), ("After a copy with the trackball", "trackball"),
                                  ("After every copy", "all")), "off")
        self.spin_copied = _ms_spin(s.copied_message_ms, "How long \u201cCopied\u201d stays")
        note = _hud.copied_message_note()
        self.lbl_copied_note = QLabel(note)
        self.lbl_copied_note.setWordWrap(True)
        if note:  # nothing tells the guide here: say so instead of offering it
            self.cmb_copied.setCurrentIndex(0)
            self.cmb_copied.setEnabled(False)
            self.spin_copied.setEnabled(False)
            self._copied_kept = s.copied_message  # saved as it was, for another computer
        else:
            self._copied_kept = None
            _select(self.cmb_copied, s.copied_message)
            self.cmb_copied.setToolTip(
                "\u201cCopied\u201d when the clipboard really changed (a Ctrl+C that copies nothing "
                "shows nothing). \u201cWith the trackball\u201d: a gesture or a button that sends Copy. For copies "
                "with the keyboard, choose \u201cAfter every copy\u201d. The guide never reads what was copied.")
        form.addRow("\u201cCopied\u201d:", _choice_with_ms(self.cmb_copied, self.spin_copied, follow=not note))
        form.addRow(self.lbl_copied_note)
        form.setRowVisible(self.lbl_copied_note, bool(note))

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
        _select(self.cmb_position, s.position)
        form.addRow("Placement:", self.cmb_position)

        self.sld_opacity = QSlider(Qt.Orientation.Horizontal)
        self.sld_opacity.setRange(30, 100)
        self.sld_opacity.setValue(round(s.opacity * 100))
        self.spin_opacity = self._number_for(self.sld_opacity, " %")
        form.addRow("Opacity:", self._row(self.sld_opacity, self.spin_opacity))

        self.cmb_style = _combo((("Disc behind the labels", "disc"), ("Pie slices, like the Gestures page", "pie"),
                                 ("Labels only (more of the desktop shows)", "labels"),
                                 ("Minimal: only the action you're flicking towards", "minimal")), s.style)
        form.addRow("Style:", self.cmb_style)

        self.cmb_centre = _combo((("Off", "off"), ("When the gesture would fire", "fires"),
                                  ("Already while rolling towards it", "towards")), s.centre_name,
                                 "The action's full name in the middle of the ring. "
                                 "While rolling towards it, it shows fainter; the action only "
                                 "lights up once letting go would carry it out.")
        form.addRow("Name in the middle:", self.cmb_centre)

        self.cmb_icons = _combo((("Names", "names"), ("Icons and names", "both"), ("Icons only", "icons")), s.icons,
                                "Kloopy's icons for common actions, a program's own icon for a macro that opens it, "
                                "or one you chose in Kloopy's Assign pane. An action without an icon shows its name.")
        form.addRow("Show:", self.cmb_icons)
        self.lbl_icons_hint = QLabel("With icons only, the action's name in the middle of the ring helps: "
                                     "choose \"Already while rolling towards it\" under \"Name in the middle\".")
        self.lbl_icons_hint.setWordWrap(True)
        self.lbl_icons_hint.setTextFormat(Qt.TextFormat.PlainText)
        form.addRow("", self.lbl_icons_hint)
        self.cmb_icons.currentIndexChanged.connect(self._icons_hint)
        self.cmb_centre.currentIndexChanged.connect(self._icons_hint)
        self._icons_hint()

        self.cmb_long = _combo((("Always", "always"), ("Only when you get close", "near")), s.long_band,
                               "The outer ring for long flicks (firmware with long flicks). \"Only when you "
                               "get close\": a direction's field appears once the ball has gone far enough "
                               "for the short flick. Learning and the training always show the whole ring.")
        form.addRow("Long flicks:", self.cmb_long)

        self.cmb_theme = QComboBox()
        self._fill_themes(s.theme)
        form.addRow("Theme:", self.cmb_theme)
        self.btn_theme_edit = QPushButton("Edit a Copy…")
        self.btn_theme_import = QPushButton("Import…")
        self.btn_theme_export = QPushButton("Export…")
        self.btn_theme_delete = QPushButton("Delete")
        for btn, slot in ((self.btn_theme_edit, self._edit_theme), (self.btn_theme_import, self._import_theme),
                          (self.btn_theme_export, self._export_theme), (self.btn_theme_delete, self._delete_theme)):
            btn.setAutoDefault(False)
            btn.clicked.connect(slot)
        form.addRow("", self._row(self.btn_theme_edit, self.btn_theme_import, self.btn_theme_export,
                                  self.btn_theme_delete))
        self.cmb_theme.currentIndexChanged.connect(self._theme_buttons)
        self._theme_buttons()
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

        self.cmb_offset = _combo((("Centred on the pointer", "center"), ("Above the pointer", "above"),
                                  ("Below the pointer", "below"), ("Left of the pointer", "left"),
                                  ("Right of the pointer", "right")), s.offset)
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

        self.chk_keys = _check("Show the shortcut keys under each action", s.show_keys)
        form.addRow(self.chk_keys)
        self.chk_border = _check("Edge in the layer's colour (A+: its LED colour)", s.layer_border)
        form.addRow(self.chk_border)

        self.cmb_buttons = _combo((("Off", "off"), ("List beside the ring while a gesture is held", "gestures"),
                                   ("Picture of the trackball beside the ring", "picture")), s.buttons,
                                  "The active layer's button actions, next to the gestures")
        form.addRow("Button actions:", self.cmb_buttons)

        self.chk_learn_carry = _check("Carry out the actions while learning", s.learn_carry_out,
                                      "For \u201cLearn gestures\u201d in the guide's tray menu. "
                                      "Off: the gestures are only shown, nothing happens.")
        form.addRow(self.chk_learn_carry)

        self.chk_faint = _check("Fade the ring held open while the ball rests", s.held_faint,
                                "For gestures without a held button: after 2 s without movement the ring "
                                "turns see-through, so you see what is under it. It stays on.")
        form.addRow(self.chk_faint)

        self.chk_esc = _check("Esc closes the ring held open", s.esc_closes,
                              "For gestures without a held button: Esc switches them off on the trackball and "
                              "closes the ring. While that ring is open, other programs don't get Esc.")
        form.addRow(self.chk_esc)
        self.lbl_esc_note = QLabel("While that ring is open, other programs don't get Esc.")
        self.lbl_esc_note.setWordWrap(True)
        form.addRow(self.lbl_esc_note)
        self.chk_digits = _check("Number keys choose the layer while the ring is held open", s.digits_choose_layer,
                                 "For gestures without a held button: 0 to 7 switch that trackball to layer 0 to 7 "
                                 "(only the layers it has). Ctrl+1 and the like keep working in other programs.")
        form.addRow(self.chk_digits)
        self.lbl_digits_note = QLabel("While that ring is open, other programs don't get these numbers.")
        self.lbl_digits_note.setWordWrap(True)
        form.addRow(self.lbl_digits_note)
        for w in (self.chk_esc, self.lbl_esc_note, self.chk_digits, self.lbl_digits_note):
            form.setRowVisible(w, can_take_esc())  # only where the guide can take keys

        self.chk_debug = _check("Write a debug log (hud.log in Kloopy's settings folder)", s.debug,
                                "Every gesture and what the guide did with it, for finding out "
                                "why the ring didn't appear. Off: the guide logs nothing.")
        form.addRow(self.chk_debug)
        self.preview = GuidePreview(programs=example_programs)
        side = QVBoxLayout()
        side.addWidget(self.preview)
        side.addStretch(1)
        page.addLayout(form)
        page.addStretch(1)
        self.scroll = HeightScroll(inside, wrapped=True)
        both = QHBoxLayout()
        both.addWidget(self.scroll, 1)
        both.addSpacing(12)
        both.addLayout(side)  # the preview stays in view, and so do the buttons below
        lay.addLayout(both, 1)
        for cmb in (self.cmb_style, self.cmb_centre, self.cmb_icons, self.cmb_long, self.cmb_theme):
            cmb.currentIndexChanged.connect(self._update_preview)
        for sld in (self.sld_opacity, self.sld_text):
            sld.valueChanged.connect(self._update_preview)
        for chk in (self.chk_keys, self.chk_border):
            chk.toggled.connect(self._update_preview)
        self._pt = self._per_trackball_controls()
        for _r, _w, widget in self._pt.values():
            for name in ("toggled", "valueChanged", "currentIndexChanged"):
                if hasattr(widget, name):
                    getattr(widget, name).connect(self._mark)
                    break
        # read now: building the window may have adjusted `s` (no pointer placement here)
        self._base_pt: Dict[str, object] = {k: getattr(s, k) for k in PER_TRACKBALL_KEYS}
        self.cmb_for.currentIndexChanged.connect(self._switch_view)
        # "All" and at least two trackballs, or one with values of its own (else the common
        # values would change while that trackball goes on using its own)
        several = self.cmb_for.count() > 2 or bool(self._own)
        form.setRowVisible(self._for_row, several)
        self._show_view()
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
        # everything in view where there is room for it
        hint, area = self.sizeHint(), self.scroll.sizeHint()
        width = max(hint.width(), self.minimumSizeHint().width())
        content = page.minimumHeightForWidth(inside.minimumSizeHint().width())
        others = max(hint.height() - max(area.height(), side.sizeHint().height()), 0)
        self.resize(fits_screen(self, width, others + max(content, side.sizeHint().height())))

    def _per_trackball_controls(self) -> Dict[str, Tuple[Callable[[], object], Callable[[object], None], QWidget]]:
        """The controls a trackball can have its own value for: key -> (read, write, the widget
        whose font marks "its own")."""
        controls = {"trackball_on": self.chk_trackball_on, "delay_ms": self.spin_delay,
                    "size": (self.sld_size, self.spin_size), "position": self.cmb_position,
                    "offset": self.cmb_offset, "buttons": self.cmb_buttons, "action_message": self.chk_message,
                    "action_message_ms": self.spin_message, "layer_message": self.cmb_layer_message,
                    "layer_message_ms": self.spin_layer_message, "learn_carry_out": self.chk_learn_carry}
        out = {}
        for key, w in controls.items():
            w, marked = w if isinstance(w, tuple) else (w, w)
            out[key] = ((lambda w=w: _read(w)), _writer(w), marked)
        return out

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
        if hasattr(self, "_pt"):
            self.preview.show_look(self.chosen().for_trackball(self._view))
        else:
            self.preview.show_look(self.chosen())

    # -- settings per trackball --

    def _common_widgets(self) -> List[QWidget]:
        pt = {w for _r, _w, w in self._pt.values()} | {self.sld_size, self.chk_trackball_on}
        out = []
        for i in range(self._form.rowCount()):
            for role in (QFormLayout.ItemRole.FieldRole, QFormLayout.ItemRole.SpanningRole):
                item = self._form.itemAt(i, role)
                w = item.widget() if item is not None else None
                if w is not None and w not in pt and w not in (self.cmb_for, self.lbl_for_hint) \
                        and not any(w.isAncestorOf(x) for x in pt):  # e.g. the size row's box
                    out.append(w)
        return out

    def _commit_view(self) -> None:
        """What the controls show goes into the working copy: the values for all, or what the
        chosen trackball has of its own (only what differs from the values for all)."""
        if not hasattr(self, "_pt"):
            return
        values = {k: read() for k, (read, _w, _x) in self._pt.items()}
        if not self._view:
            values["trackball_on"] = True
            self._base_pt = values
            return
        own = {k: v for k, v in values.items() if v != self._base_pt.get(k)}
        if own:
            self._own[self._view] = own
        else:
            self._own.pop(self._view, None)

    def _show_view(self) -> None:
        values = dict(self._base_pt)
        values.update(self._own.get(self._view, {}))
        self._loading = True
        for k, (_r, write, _x) in self._pt.items():
            write(values[k])
        self._loading = False
        one = bool(self._view)
        self._form.setRowVisible(self.chk_trackball_on, one)
        self._form.setRowVisible(self.lbl_for_hint, one)
        self.btn_for_all.setEnabled(one)
        for w in self._common_widgets():
            w.setEnabled(not one)  # the look, the tray, pausing: the same for all trackballs
        if one:
            self.spin_message.setEnabled(self.chk_message.isChecked())
            self.spin_layer_message.setEnabled(self.cmb_layer_message.currentData() != "off")
        self._mark()

    def _switch_view(self, _i: int = 0) -> None:
        self._commit_view()
        self._view = self.cmb_for.currentData() or ""
        self._show_view()
        self._update_preview()

    def _mark(self, *_args) -> None:
        """In a trackball's view, its own values are bold."""
        if getattr(self, "_loading", False) or not hasattr(self, "_pt"):
            return
        self._commit_view()
        own = self._own.get(self._view, {}) if self._view else {}
        for k, (_r, _w, widget) in self._pt.items():
            font = widget.font()
            font.setBold(k in own)
            widget.setFont(font)

    def _forget_own(self) -> None:
        if self._view:
            self._own.pop(self._view, None)
            self._show_view()
            self._update_preview()

    def _icons_hint(self, *_args) -> None:
        self.lbl_icons_hint.setVisible(self.cmb_icons.currentData() == "icons"
                                       and self.cmb_centre.currentData() == "off")

    # -- themes --

    def _fill_themes(self, select: str) -> None:
        """Today's themes, then the shipped theme files, then the user's own; `select` chosen
        (a theme file that is gone stays in the list, shown as missing, so it isn't lost)."""
        self.cmb_theme.blockSignals(True)
        self.cmb_theme.clear()
        for label, key in THEME_NAMES:
            self.cmb_theme.addItem(label, key)
        found = ring_themes.available()
        for own in (False, True):
            items = [(i, t) for i, t, mine in found if mine == own]
            if items:
                self.cmb_theme.insertSeparator(self.cmb_theme.count())
            for theme_id, theme in items:
                self.cmb_theme.addItem(theme.name + (" (yours)" if own else ""),
                                       ring_themes.THEME_KEY_PREFIX + theme_id)
        if select.startswith(ring_themes.THEME_KEY_PREFIX) and self.cmb_theme.findData(select) < 0:
            self.cmb_theme.addItem("A theme that is missing (shown as Dark)", select)
        self.cmb_theme.setCurrentIndex(max(0, self.cmb_theme.findData(select)))
        self.cmb_theme.blockSignals(False)

    def _theme_id(self) -> str:
        key = self.cmb_theme.currentData() or ""
        return key[len(ring_themes.THEME_KEY_PREFIX):] if key.startswith(ring_themes.THEME_KEY_PREFIX) else ""

    def _theme_buttons(self, *_args) -> None:
        theme_id = self._theme_id()
        own = ring_themes.is_own(theme_id) and ring_themes.load(theme_id) is not None
        self.btn_theme_edit.setText("Edit…" if own else "Edit a Copy…")
        self.btn_theme_delete.setEnabled(ring_themes.is_own(theme_id))
        self.btn_theme_export.setEnabled(not theme_id or ring_themes.load(theme_id) is not None)

    def _current_theme_file(self) -> "ring_themes.ThemeFile":
        """The chosen theme as a file: itself, or a copy of a built-in one."""
        from .hud_theme import ring_theme
        from .theme_editor import theme_file_from

        theme_id = self._theme_id()
        theme = ring_themes.load(theme_id) if theme_id else None
        if theme is not None:
            return theme
        rendered = ring_theme(self.chosen(), self.palette())
        return theme_file_from(rendered, self.cmb_theme.currentText())

    def _edit_theme(self) -> None:
        from dataclasses import replace

        from .theme_editor import ThemeEditor

        theme_id = self._theme_id()
        own = ring_themes.is_own(theme_id) and ring_themes.load(theme_id) is not None
        theme = self._current_theme_file()
        if not own:
            name = f"{theme.name} (copy)"
            theme = replace(theme, name=name if len(name) <= ring_themes.MAX_NAME else theme.name)
        editor = ThemeEditor(theme, self.chosen(), "Edit Theme" if own else "Edit a Copy", self)
        if editor.exec() != QDialog.DialogCode.Accepted or editor.result_theme is None:
            return
        try:
            saved = ring_themes.save_own(editor.result_theme, theme_id if own else "")
        except (ring_themes.ThemeError, OSError) as e:
            QMessageBox.warning(self, "Theme Not Saved", f"The theme couldn't be saved: {e}")
            return
        self._fill_themes(ring_themes.THEME_KEY_PREFIX + saved)
        self._theme_buttons()
        self._update_preview()

    def _import_theme(self) -> None:
        path, _f = QFileDialog.getOpenFileName(self, "Import Theme", "", "Kloopy themes (*.json)")
        if not path:
            return
        try:
            saved, _theme = ring_themes.import_file(path)
        except ring_themes.ThemeError as e:
            QMessageBox.warning(self, "Theme Not Imported", f"This file can't be used as a theme: {e}")
            return
        except OSError as e:
            QMessageBox.warning(self, "Theme Not Imported", f"The theme couldn't be saved: {e}")
            return
        self._fill_themes(ring_themes.THEME_KEY_PREFIX + saved)
        self._theme_buttons()
        self._update_preview()

    def _export_theme(self) -> None:
        theme = self._current_theme_file()
        safe = "".join(ch if ch.isalnum() or ch in "-_ " else "-" for ch in theme.name).strip() or "theme"
        path, _f = QFileDialog.getSaveFileName(self, "Export Theme", f"{safe}.json", "Kloopy themes (*.json)")
        if not path:
            return
        try:
            from pathlib import Path

            Path(path).write_text(theme.to_json(), encoding="utf-8")
        except OSError as e:
            QMessageBox.warning(self, "Theme Not Exported", f"The file couldn't be written: {e}")

    def _delete_theme(self) -> None:
        theme_id = self._theme_id()
        if not ring_themes.is_own(theme_id):
            return
        theme = ring_themes.load(theme_id)
        name = theme.name if theme is not None else "this theme"
        if QMessageBox.question(self, "Delete Theme", f"Delete your theme “{name}”? This can't be undone.") \
                != QMessageBox.StandardButton.Yes:
            return
        try:
            ring_themes.delete_own(theme_id)
        except (ring_themes.ThemeError, OSError) as e:
            QMessageBox.warning(self, "Theme Not Deleted", str(e))
            return
        self._fill_themes("dark")
        self._theme_buttons()
        self._update_preview()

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
        """The settings to save: the common ones and those for all trackballs from the
        controls (or the working copy, in a trackball's view), plus each trackball's own."""
        self._commit_view()
        pt = getattr(self, "_base_pt", None)
        if pt is None:  # still building the window
            pt = {k: read() for k, (read, _w, _x) in self._per_trackball_controls().items()}
        pt = {k: v for k, v in pt.items() if k != "trackball_on"}
        common = {"enabled": self.chk_enabled, "show_icon": self.chk_icon, "debug": self.chk_debug,
                  "style": self.cmb_style, "centre_name": self.cmb_centre, "long_band": self.cmb_long,
                  "icons": self.cmb_icons, "layer_border": self.chk_border, "show_keys": self.chk_keys,
                  "text_size": self.sld_text, "tray_layer": self.chk_tray_layer, "theme": self.cmb_theme,
                  "esc_closes": self.chk_esc, "held_faint": self.chk_faint,
                  "digits_choose_layer": self.chk_digits}
        return HudSettings(
            **{k: _read(w) for k, w in common.items()},
            **pt,
            opacity=self.sld_opacity.value() / 100,
            copied_message=self._copied_kept if getattr(self, "_copied_kept", None) else
            (self.cmb_copied.currentData() if hasattr(self, "cmb_copied") else "trackball"),
            copied_message_ms=self.spin_copied.value() if hasattr(self, "spin_copied") else 800,
            trackballs={k: dict(v) for k, v in getattr(self, "_own", {}).items()},
            **self._colors,
        )

    def accept(self) -> None:
        settings = self.chosen()
        try:
            save_settings(settings, self._path)  # a running guide applies it at once
        except OSError as exc:  # said, and the window stays open with the choices in it
            QMessageBox.warning(self, "Settings Not Saved",
                                f"The gesture guide's settings couldn't be saved: {exc.strerror or exc}")
            return
        if self.chk_autostart.isChecked() != platform_support.autostart_enabled():
            try:
                platform_support.set_autostart(self.chk_autostart.isChecked())
            except (OSError, ValueError) as exc:
                QMessageBox.warning(self, "Start at Login", str(exc))
        self._settle(settings)
        super().accept()

    def _settle(self, settings: HudSettings) -> None:
        """Start the background process if it is wanted now and doesn't run (a running one
        applies the file itself, and quits by itself when nothing is on any more)."""
        try:
            from .guide_start import settle  # Kloopy's: also the login entry
        except ImportError:
            settle = None
        if settle is not None and self._start is self._default_start:
            try:
                settle()
            except (OSError, ValueError) as exc:
                QMessageBox.warning(self, "Gesture Guide", str(exc))
            return
        from .hud_apps import APP_LAYERS_FILE, switching_wanted

        rules = Path(self._path).parent / APP_LAYERS_FILE if self._path else None  # beside hud.json
        if (settings.enabled or switching_wanted(rules)) and not self._running():
            self._start()
