"""The Settings window: how Kloopy itself behaves. Every choice counts as soon as it's made."""

from __future__ import annotations

from PyQt6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QGroupBox,
    QLabel,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
)

from .pages import EXPERT
from .basic_ui import ModeToggle
from .saving import AT_ONCE, ON_SAVE


class SettingsDialog(QDialog):
    def __init__(self, win) -> None:
        super().__init__(win)
        self._win = win
        self.setWindowTitle("Settings")
        v = QVBoxLayout(self)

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
            "In both cases macros and tap/hold slots are written with “Done”, and imports, "
            "layer moves and resets after you confirm them."))
        v.addWidget(box)
        self._show_mode()
        self.rb_on_save.clicked.connect(lambda: self._choose(ON_SAVE))
        self.rb_at_once.clicked.connect(lambda: self._choose(AT_ONCE))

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
        v.addWidget(window)

        guide = QGroupBox("Gesture guide")
        g = QVBoxLayout(guide)
        g.addWidget(self._note("Shows the gesture directions on the screen while you hold the gesture button."))
        self.btn_guide = QPushButton("Gesture guide settings…")
        self.btn_guide.clicked.connect(win._open_hud_settings)
        g.addWidget(self.btn_guide)
        v.addWidget(guide)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        v.addWidget(buttons)
        self.setMinimumWidth(460)

    @staticmethod
    def _note(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setWordWrap(True)
        lbl.setContentsMargins(24, 0, 0, 4)
        return lbl

    def _show_mode(self) -> None:
        on_save = self._win.saving_mode == ON_SAVE
        self.rb_on_save.setChecked(on_save)
        self.rb_at_once.setChecked(not on_save)

    def _choose(self, mode: str) -> None:
        if not self._win.set_saving_mode(mode):
            self._show_mode()  # cancelled
