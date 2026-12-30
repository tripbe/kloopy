"""The Settings page: how Kloopy itself behaves. Every choice counts as soon as it's made."""

from __future__ import annotations

from PyQt6.QtCore import QTimer, Qt
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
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
from .basic_ui import ModeToggle, WrappedLabel
from .guide_on_quit import CHOICES
from .key_layout_choice import KeyLayoutBox
from .more_pages import Columns
from .pages import EXPERT
from .saving import AT_ONCE, ON_SAVE


class SettingsPage(QWidget):
    def __init__(self, win) -> None:
        super().__init__()
        self._win = win
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.scroll = QScrollArea()  # for small screens
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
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
        self._show_mode()
        self.rb_on_save.clicked.connect(lambda: self._choose(ON_SAVE))
        self.rb_at_once.clicked.connect(lambda: self._choose(AT_ONCE))

        self.key_layout = KeyLayoutBox(win)

        mode = QGroupBox("Mode")
        m = QVBoxLayout(mode)
        self.mode_toggle = ModeToggle(win.set_expert)
        self.mode_toggle.setChecked(win.ui_mode == EXPERT)
        m.addWidget(self.mode_toggle)
        m.addWidget(self._note("Basic: what most people need, in plain words. "
                               "Expert: every setting, with key codes, macros and firmware."))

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

        guide = QGroupBox("Gesture guide")
        g = QVBoxLayout(guide)
        g.addWidget(self._note("Shows the gesture directions on the screen while you hold the gesture button."))
        self.btn_guide = QPushButton("Gesture guide settings…")
        self.btn_guide.clicked.connect(lambda: (win._open_hud_settings(), self._show_login()))
        g.addWidget(self.btn_guide)
        background = self.background = QGroupBox("In the background")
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
        boxes = [box, self.key_layout, mode, window, guide, background]
        for b in boxes:  # without a parent they count as hidden, and Columns would leave them so
            b.setParent(self)
            b.show()
        self.columns = Columns(boxes,
                               {1: [[0, 1, 2, 3, 4, 5]], 2: [[0, 1], [2, 3, 4, 5]]})
        self.scroll.setWidget(self.columns)

    def refresh(self) -> None:
        """The page is shown again, or the trackball or the mode changed: everything as it is now."""
        self._show_mode()
        self.key_layout.look_again()
        self.mode_toggle.setChecked(self._win.ui_mode == EXPERT)
        self.chk_tray.blockSignals(True)
        self.chk_tray.setChecked(self._win._close_to_tray)
        self.chk_tray.blockSignals(False)
        self.cmb_guide.setCurrentIndex(self.cmb_guide.findData(self._win.guide_on_quit))
        self._show_login()

    def show_part(self, part: str) -> None:
        """part: "key_layout" or "background"."""
        box, first = {"key_layout": (self.key_layout, self.key_layout.combo),
                      "background": (self.background, self.chk_login)}[part]
        first.setFocus()
        self.columns.layout().activate()
        QTimer.singleShot(0, lambda: self.scroll.ensureWidgetVisible(box))  # once the page has its size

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
