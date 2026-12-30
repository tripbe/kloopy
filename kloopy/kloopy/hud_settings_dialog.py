"""Settings for the on-screen gesture guide (``kloopy --hud``), inside Kloopy.

The guide watches its settings file, so saving here applies at once; nothing is stored on
the trackball.
"""

from __future__ import annotations

from typing import Callable, Dict, List, Optional, Tuple

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPixmap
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
from .canvas import LAYER_RING_COLORS
from .custom_channel import GESTURE_NONE, recommended_gestures
from .hud import (PER_TRACKBALL_KEYS, GestureRing, HudSettings, gesture_label, instance_name, load_settings,
                  save_settings)
from .plain_text import QMessageBox

THEME_NAMES = (("Dark", "dark"), ("Like the desktop (light or dark)", "desktop"), ("Light", "light"),
               ("High contrast", "contrast"), ("Highlight in the layer's colour", "layer"),
               ("Your own colours", "custom"))


def guide_running() -> bool:
    """True when a guide holds its single-instance name (also one that doesn't answer)."""
    from .hud import guide_name_taken

    return guide_name_taken()


class GuidePreview(QWidget):
    """The ring as it will look, over something light and something dark."""

    SIZE = 330

    # with fewer programs than this the example is filled up with Kloopy's own icons
    LAUNCHER_FILL = (("Copy", "copy"), ("Paste", "paste"), ("Next Desktop", "desktop-next"), ("Undo", "undo"))

    def __init__(self, parent: Optional[QWidget] = None, programs=None) -> None:
        """programs: () -> made-up programs for the example (docs pictures, tests); None: the
        programs on this computer, read only once icons are switched on."""
        super().__init__(parent)
        self.setFixedSize(self.SIZE + 20, self.SIZE + 20)
        self.setAccessibleName("Preview of the gesture guide")
        self.ring = GestureRing("window", self.SIZE)  # never shown, only painted
        self.ring.setParent(self, Qt.WindowType.Widget)
        self.ring.hide()
        self._codes = recommended_gestures(platform_support.desktop())[1]
        self._programs = programs
        self._loader = None  # ring_icons.IconLoader, made once icons are on
        self._settings: Optional[HudSettings] = None

    def _launcher(self):
        """Labels and icons for "Example: Launcher": programs found here that have an icon (up to
        eight), filled up with Kloopy's icons. Nothing is written; nothing is logged."""
        from . import ring_icons

        if self._loader is None:
            self._loader = ring_icons.IconLoader(self._programs, parent=self)
            self._loader.changed.connect(self._loaded)
        programs = sorted(self._loader.installed() or [], key=lambda p: p.name.lower())
        self._loader.want([f"app:{p.ident}" for p in programs if p.ident])
        shown = [(p.name, self._loader.image(f"app:{p.ident}"), False) for p in programs
                 if p.ident and self._loader.image(f"app:{p.ident}") is not None][:8]
        for name, icon in self.LAUNCHER_FILL:
            if len(shown) >= 4:
                break
            shown.append((name, ring_icons.shipped_image(icon), True))
        labels = [(name, "") for name, _i, _t in shown] + [("", "")] * (8 - len(shown))
        icons = [(image, tint) for _n, image, tint in shown] + [None] * (8 - len(shown))
        return labels, icons

    def _loaded(self) -> None:
        if self._settings is not None and self._settings.icons != "names":
            self.show_look(self._settings)

    def show_look(self, settings: HudSettings) -> None:
        self._settings = settings
        if settings.icons != "names":
            labels, icons = self._launcher()
            color = LAYER_RING_COLORS[3].name()
            self.ring.set_labels(labels, False)
            self.ring.set_layer(3, "Example: Launcher", color)
        else:
            labels, icons = [gesture_label(k) for k in self._codes], []
            color = LAYER_RING_COLORS[2].name()
            self.ring.set_labels(labels, False)
            self.ring.set_layer(2, "Control", color)
        self.ring.set_layer_color(color if settings.layer_border else None)
        self.ring.apply_look(settings)
        self.ring.set_icons(icons)
        self.ring.set_ring_size(self.SIZE)
        # a long flick East, so both "Long flicks" choices show (an example; the trackball may have none)
        self.ring.set_long([("Example: Close Window", "")] + [("", "")] * 3 + [("Example: Maximize", "")] + [("", "")] * 3)
        self.ring.begin(40)
        if settings.centre_name == "towards" and settings.long_band != "near":  # announced only
            self.ring.move_to(26, 3, GESTURE_NONE)
        else:  # far enough for the short flick: with "Only when you get close" East's field shows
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
        trackballs: Optional[Callable[[HudSettings], List[Tuple[str, str]]]] = None,
        example_programs=None,  # () -> made-up programs for "Example: Launcher" (tests, pictures)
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

        self.chk_enabled = QCheckBox("Show the guide")
        self.chk_enabled.setChecked(s.enabled)
        form.addRow(self.chk_enabled)
        self.chk_autostart = QCheckBox("Start the guide when I log in")
        self.chk_autostart.setChecked(platform_support.autostart_enabled())
        form.addRow(self.chk_autostart)
        self.chk_icon = QCheckBox("Show an icon in the system tray (layers, profiles, Kloopy, pause, quit)")
        self.chk_icon.setChecked(s.show_icon)
        self.chk_tray_layer = QCheckBox("Show the active layer on the tray icon (\u201cL1\u201d in its colour)")
        self.chk_tray_layer.setChecked(s.tray_layer)
        self.chk_tray_layer.setToolTip("Read with each lease renewal, so up to 4 s after a layer "
                                       "switch; at once when a gesture starts")
        self.chk_icon.setToolTip(
            "One icon for the guide and Kloopy: while it shows, Kloopy hides its own (unless "
            "\u201cKeep running in the system tray when closed\u201d is on). Off: Kloopy shows its icon "
            "again. Where the desktop has a tray. On Windows 11 new icons start in the hidden area "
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

        from . import hud as _hud

        self.cmb_copied = QComboBox()
        self.cmb_copied.addItem("Off", "off")
        self.cmb_copied.addItem("After a copy with a gesture", "trackball")
        self.cmb_copied.addItem("After every copy", "all")
        self.spin_copied = QSpinBox()
        self.spin_copied.setRange(300, 3000)
        self.spin_copied.setSingleStep(100)
        self.spin_copied.setSuffix(" ms")
        self.spin_copied.setValue(s.copied_message_ms)
        self.spin_copied.setToolTip("How long \u201cCopied\u201d stays")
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
            self.cmb_copied.setCurrentIndex(max(0, self.cmb_copied.findData(s.copied_message)))
            self.cmb_copied.setToolTip(
                "\u201cCopied\u201d when the clipboard really changed (a Ctrl+C that copies nothing "
                "shows nothing). For copies with a "
                "button or the keyboard, choose \u201cAfter every copy\u201d. The guide never reads what was copied.")
            self.spin_copied.setEnabled(self.cmb_copied.currentData() != "off")
            self.cmb_copied.currentIndexChanged.connect(
                lambda _i: self.spin_copied.setEnabled(self.cmb_copied.currentData() != "off"))
        copied_row = QHBoxLayout()
        copied_row.addWidget(self.cmb_copied)
        copied_row.addWidget(self.spin_copied)
        copied_row.addStretch(1)
        form.addRow("\u201cCopied\u201d:", copied_row)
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

        self.cmb_centre = QComboBox()
        self.cmb_centre.addItem("Off", "off")
        self.cmb_centre.addItem("When the gesture would fire", "fires")
        self.cmb_centre.addItem("Already while rolling towards it", "towards")
        self.cmb_centre.setCurrentIndex(max(0, self.cmb_centre.findData(s.centre_name)))
        self.cmb_centre.setToolTip("The action's full name in the middle of the ring. "
                                   "While rolling towards it, it shows fainter; the action only "
                                   "lights up once letting go would carry it out.")
        form.addRow("Name in the middle:", self.cmb_centre)

        self.cmb_icons = QComboBox()
        self.cmb_icons.addItem("Names", "names")
        self.cmb_icons.addItem("Icons and names", "both")
        self.cmb_icons.addItem("Icons only", "icons")
        self.cmb_icons.setCurrentIndex(max(0, self.cmb_icons.findData(s.icons)))
        self.cmb_icons.setToolTip("Kloopy's icons for common actions, a program's own icon for a macro that opens it, "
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

        self.cmb_long = QComboBox()
        self.cmb_long.addItem("Always", "always")
        self.cmb_long.addItem("Only when you get close", "near")
        self.cmb_long.setCurrentIndex(max(0, self.cmb_long.findData(s.long_band)))
        self.cmb_long.setToolTip("The outer ring for long flicks (firmware with long flicks). \"Only when you "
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
        self.preview = GuidePreview(programs=example_programs)
        side = QVBoxLayout()
        side.addWidget(self.preview)
        side.addStretch(1)
        both = QHBoxLayout()
        both.addLayout(form, 1)
        both.addSpacing(12)
        both.addLayout(side)
        lay.addLayout(both)
        for cmb in (self.cmb_style, self.cmb_centre, self.cmb_icons, self.cmb_long, self.cmb_theme):
            cmb.currentIndexChanged.connect(self._update_preview)
        for sld in (self.sld_opacity, self.sld_text):
            sld.valueChanged.connect(self._update_preview)
        for chk in (self.chk_keys, self.chk_border):
            chk.toggled.connect(self._update_preview)
        # per-trackball controls: key -> (read, write, widget whose font marks "its own")
        self._pt = {
            "trackball_on": (self.chk_trackball_on.isChecked, self.chk_trackball_on.setChecked, self.chk_trackball_on),
            "delay_ms": (self.spin_delay.value, self.spin_delay.setValue, self.spin_delay),
            "size": (self.sld_size.value, self.sld_size.setValue, self.spin_size),
            "position": (self.cmb_position.currentData,
                         lambda v: self.cmb_position.setCurrentIndex(max(0, self.cmb_position.findData(v))),
                         self.cmb_position),
            "offset": (self.cmb_offset.currentData,
                       lambda v: self.cmb_offset.setCurrentIndex(max(0, self.cmb_offset.findData(v))),
                       self.cmb_offset),
            "buttons": (self.cmb_buttons.currentData,
                        lambda v: self.cmb_buttons.setCurrentIndex(max(0, self.cmb_buttons.findData(v))),
                        self.cmb_buttons),
            "action_message": (self.chk_message.isChecked, self.chk_message.setChecked, self.chk_message),
            "action_message_ms": (self.spin_message.value, self.spin_message.setValue, self.spin_message),
            "layer_message": (self.cmb_layer_message.currentData,
                              lambda v: self.cmb_layer_message.setCurrentIndex(
                                  max(0, self.cmb_layer_message.findData(v))),
                              self.cmb_layer_message),
            "layer_message_ms": (self.spin_layer_message.value, self.spin_layer_message.setValue,
                                 self.spin_layer_message),
            "learn_carry_out": (self.chk_learn_carry.isChecked, self.chk_learn_carry.setChecked,
                                self.chk_learn_carry),
        }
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
        from .hud import ring_theme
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
            pt = {"delay_ms": self.spin_delay.value(), "size": self.sld_size.value(),
                  "position": self.cmb_position.currentData(), "offset": self.cmb_offset.currentData(),
                  "buttons": self.cmb_buttons.currentData(),
                  "learn_carry_out": self.chk_learn_carry.isChecked(),
                  "action_message": self.chk_message.isChecked(),
                  "action_message_ms": self.spin_message.value(),
                  "layer_message": self.cmb_layer_message.currentData(),
                  "layer_message_ms": self.spin_layer_message.value()}
        pt = {k: v for k, v in pt.items() if k != "trackball_on"}
        return HudSettings(
            enabled=self.chk_enabled.isChecked(),
            delay_ms=pt["delay_ms"],
            size=pt["size"],
            position=pt["position"],
            opacity=self.sld_opacity.value() / 100,
            show_icon=self.chk_icon.isChecked(),
            buttons=pt["buttons"],
            debug=self.chk_debug.isChecked(),
            style=self.cmb_style.currentData(),
            centre_name=self.cmb_centre.currentData(),
            long_band=self.cmb_long.currentData(),
            icons=self.cmb_icons.currentData(),
            layer_border=self.chk_border.isChecked(),
            show_keys=self.chk_keys.isChecked(),
            text_size=self.sld_text.value(),
            offset=pt["offset"],
            tray_layer=self.chk_tray_layer.isChecked(),
            learn_carry_out=pt["learn_carry_out"],
            action_message=pt["action_message"],
            action_message_ms=pt["action_message_ms"],
            layer_message=pt["layer_message"],
            layer_message_ms=pt["layer_message_ms"],
            copied_message=self._copied_kept if getattr(self, "_copied_kept", None) else
            (self.cmb_copied.currentData() if hasattr(self, "cmb_copied") else "trackball"),
            copied_message_ms=self.spin_copied.value() if hasattr(self, "spin_copied") else 800,
            trackballs={k: dict(v) for k, v in getattr(self, "_own", {}).items()},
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
