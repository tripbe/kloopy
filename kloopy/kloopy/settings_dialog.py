"""The Settings window: how Kloopy itself behaves. Every choice counts as soon as it's made."""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from . import guide_start, platform_support
from .pages import EXPERT
from .basic_ui import ModeToggle, WrappedLabel
from .guide_on_quit import CHOICES
from .key_layout_choice import KeyLayoutBox
from .saving import AT_ONCE, ON_SAVE


class SettingsDialog(QDialog):
    def __init__(self, win) -> None:
        super().__init__(win)
        self._win = win
        self._show_first: Optional[QWidget] = None
        self.setWindowTitle("Settings")
        outer = QVBoxLayout(self)
        self.scroll = QScrollArea()  # for small screens
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inside = QWidget()
        v = QVBoxLayout(inside)
        v.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.scroll, stretch=1)

        box = QGroupBox("Saving changes on the trackball")
        b = QVBoxLayout(box)
        self.rb_at_once = QRadioButton("At once")
        self.rb_on_save = QRadioButton("When I click Save")
        for rb, text in (
            (self.rb_at_once, "Every change is on the trackball right away. Undo takes it back."),
            (self.rb_on_save, "Changes wait in Kloopy. A bar lists them, with Save and Discard."),
        ):
            b.addWidget(rb)
            b.addWidget(self._note(text))
        b.addWidget(self._note(
            "In both cases macros and tap/hold slots have a Save button of their own, and imports, "
            "layer moves and resets are written after you confirm them."))
        v.addWidget(box)
        self._show_mode()
        self.rb_on_save.clicked.connect(lambda: self._choose(ON_SAVE))
        self.rb_at_once.clicked.connect(lambda: self._choose(AT_ONCE))

        self.key_layout = KeyLayoutBox(win)
        v.addWidget(self.key_layout)

        mode = QGroupBox("Mode")
        m = QVBoxLayout(mode)
        self.mode_toggle = ModeToggle(win.set_expert)
        self.mode_toggle.setChecked(win.ui_mode == EXPERT)
        m.addWidget(self.mode_toggle)
        m.addWidget(self._note("Basic: what most people need, in plain words. "
                               "Expert: every setting, with key codes, macros and firmware."))
        v.addWidget(mode)

        window = QGroupBox("Window")
        w = QVBoxLayout(window)
        self.chk_tray = QCheckBox("Keep running in the system tray when closed")
        self.chk_tray.setChecked(win._close_to_tray)
        self.chk_tray.setEnabled(win.tray_icon is not None)
        if win.tray_icon is None:
            self.chk_tray.setToolTip("This desktop has no system tray")
        self.chk_tray.toggled.connect(win.set_close_to_tray)
        w.addWidget(self.chk_tray)
        w.addWidget(self._note("Then Kloopy always has an icon of its own there. Otherwise it only has one while the "
                               "gesture guide shows none."))
        v.addWidget(window)

        guide = QGroupBox("Gesture guide")
        g = QVBoxLayout(guide)
        g.addWidget(self._note("Shows the gesture directions on the screen while you hold the gesture button."))
        self.btn_guide = QPushButton("Gesture guide settings…")
        self.btn_guide.clicked.connect(lambda: (win._open_hud_settings(), self._show_login()))
        g.addWidget(self.btn_guide)
        v.addWidget(guide)

        programs = QGroupBox("Layers for programs")
        g = QVBoxLayout(programs)
        g.addWidget(self._note("Switches the trackball to a layer when a program comes to the front, such as Media for "
                               "a player. This works with or without the gesture guide."))
        self.btn_app_layers = QPushButton("Layers for programs…")
        self.btn_app_layers.clicked.connect(lambda: (win._open_app_layers(), self._show_login()))
        g.addWidget(self.btn_app_layers)
        v.addWidget(programs)

        background = QGroupBox("In the background")
        g = QVBoxLayout(background)
        g.addWidget(self._note("The gesture guide and the layers for programs also work without this window."))
        self.chk_login = QCheckBox("Start when I log in")
        self.chk_login.clicked.connect(lambda on: (win.set_login_start(on), self._show_login()))
        g.addWidget(self.chk_login)
        self._show_login()
        row = QHBoxLayout()
        row.addWidget(QLabel("When I quit Kloopy:"))
        self.cmb_guide = QComboBox()
        self.cmb_guide.setAccessibleName("When I quit Kloopy, what runs in the background")
        for value, text in CHOICES:
            self.cmb_guide.addItem(text, value)
        self.cmb_guide.setCurrentIndex(self.cmb_guide.findData(win.guide_on_quit))
        self.cmb_guide.activated.connect(lambda _i: win.set_guide_on_quit(self.cmb_guide.currentData()))
        row.addWidget(self.cmb_guide, stretch=1)
        g.addLayout(row)
        v.addWidget(background)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        v.addStretch(1)
        self.scroll.setWidget(inside)
        outer.addWidget(buttons)
        self.setMinimumWidth(460)
        width = 480
        margins = outer.contentsMargins()
        room = width - margins.left() - margins.right()
        height = max(v.heightForWidth(room), inside.sizeHint().height()) + buttons.sizeHint().height() + outer.spacing() \
            + margins.top() + margins.bottom()
        screen = win.screen() or self.screen()
        self.resize(width, min(height, screen.availableGeometry().height() - 60))

    def show_key_layout(self) -> None:
        self.key_layout.combo.setFocus()
        self._show_first = self.key_layout

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self._show_first is not None:  # on a small screen it may be further down
            self.layout().activate()
            self.scroll.ensureWidgetVisible(self._show_first)
            self._show_first = None

    def _show_login(self) -> None:
        """The same entry as in the guide's settings."""
        on, useful = platform_support.autostart_enabled(), guide_start.login_useful()
        self.chk_login.setChecked(on)
        self.chk_login.setEnabled(useful or on)
        self.chk_login.setToolTip("" if useful else "Switch on the gesture guide or the layers for programs first")

    @staticmethod
    def _note(text: str) -> QLabel:
        lbl = WrappedLabel(text)
        lbl.setContentsMargins(24, 0, 0, 4)
        return lbl

    def _show_mode(self) -> None:
        on_save = self._win.saving_mode == ON_SAVE
        self.rb_on_save.setChecked(on_save)
        self.rb_at_once.setChecked(not on_save)

    def _choose(self, mode: str) -> None:
        if not self._win.set_saving_mode(mode):
            self._show_mode()  # cancelled
