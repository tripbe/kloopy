"""The window follows the trackball: which layer is on there, and going to it when it changes."""

from __future__ import annotations

import logging
import time
from typing import Any, Optional

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import QAbstractSpinBox, QApplication, QCheckBox, QLineEdit, QPlainTextEdit, QTextEdit, QWidget

from . import dragged
from .hid_device import HidDeviceError

UI_KEY = "follow_layer"
TICK_MS = 150
SETTLE_S = 0.25  # a layer held for a moment, or passed while turning a wheel, doesn't count
TYPING_S = 10.0  # a text field left alone for this long doesn't hold the window back any more
RETRY_S = 5.0  # a trackball that doesn't answer costs up to a second per try

TIP = ("When the layer changes on the trackball, show that layer here.\n"
       "The line under a tab marks the layer the trackball is on.")
TIP_STOCK = "Not possible with this firmware: it can't say which layer is on. The Kloopy firmware can (Firmware page)."


def _typed_text(w: Optional[QWidget]) -> Optional[str]:
    """What is in the text field `w`; None for an empty or read-only one, or another widget."""
    if isinstance(w, QAbstractSpinBox):
        return None if w.isReadOnly() else w.text()
    if isinstance(w, QLineEdit):
        return None if w.isReadOnly() else w.text() or None
    if isinstance(w, (QTextEdit, QPlainTextEdit)):
        return None if w.isReadOnly() else w.toPlainText() or None
    return None


class FollowLayerMixin:
    """For the main window. It only reads from the trackball."""

    def _build_follow_layer(self) -> QCheckBox:
        self._fl_reset()
        self._fl_typed: Any = None  # (field, its text)
        self._fl_typed_at = 0.0
        self.chk_follow = QCheckBox("Follow trackball")
        self.chk_follow.setToolTip(TIP)
        self.chk_follow.setChecked(self.profile_store.load_ui_state().get(UI_KEY) is True)
        self.chk_follow.toggled.connect(self._on_follow_toggled)
        self._follow_timer = QTimer(self)
        self._follow_timer.setInterval(TICK_MS)
        self._follow_timer.timeout.connect(self._follow_tick)
        self._follow_timer.start()
        return self.chk_follow

    def _fl_reset(self) -> None:
        self._fl_device: Any = None
        self._fl_seen: Optional[int] = None  # the last reading
        self._fl_since = 0.0  # when it was first read
        self._fl_done: Optional[int] = None  # the last layer that was dealt with
        self._fl_retry_at = 0.0
        self._fl_dpi_shown, self._fl_active = None, False

    def _on_follow_toggled(self, on: bool) -> None:
        self.profile_store.update_ui_state(**{UI_KEY: on})
        if on:
            self._fl_done = None  # go to the active layer once
            self._follow_tick()

    def _refresh_follow_layer(self) -> None:
        """After connecting to a trackball."""
        if self._preview is None:
            self.chk_follow.setEnabled(self._has_custom_fw)
            self.chk_follow.setToolTip(TIP if self._has_custom_fw else TIP_STOCK)
            if not self._has_custom_fw:
                self._fl_reset()
                self.layer_bar.set_active(None)

    def _follow_tick(self) -> None:
        if self._preview is not None:  # it shows a file
            self.layer_bar.set_active(None)
            return
        if (not self._has_custom_fw or not self.device.connected or not self.isVisible() or self.isMinimized()
                or self._trackball_taken()):
            return
        now = time.monotonic()
        if self._fl_device is not self.device:
            self._fl_reset()
            self._fl_device = self.device
        layer = self._read_active_layer(now)
        if layer is None:
            return
        self._look_at_settings(now)
        if layer != self._fl_seen:
            self._fl_seen, self._fl_since = layer, now
        self.layer_bar.set_active(layer)
        if now - self._fl_since < SETTLE_S and self._fl_done is not None:
            return
        if not self.chk_follow.isChecked():
            self._fl_done = layer
        elif layer != self._fl_done and not self._busy_here(now):
            self._fl_done = layer
            if layer < self.layer_combo.count():
                self.layer_combo.setCurrentIndex(layer)

    _fl_dpi: Optional[int] = None  # the DPI step, read along with the layer
    _fl_dpi_shown: Optional[int] = None
    _fl_active = False  # this window was the active one at the last look

    def _look_at_settings(self, now: float) -> None:
        """The trackball's buttons change settings: a new DPI step shows at once, as it comes with the layer. The
        rest takes 13 packets, so only when the user comes back to this window."""
        active = self.isActiveWindow()
        step = self._fl_dpi is not None and self._fl_dpi != self._fl_dpi_shown
        if not active:
            self._fl_active = False
        if not (step or (active and not self._fl_active)) or self._busy_here(now):
            return
        try:
            if self.custom_fw_panel.refresh_own_changes():
                self._log("Settings were changed on the trackball.")
            self._fl_dpi_shown, self._fl_active = self._fl_dpi, active
        except (HidDeviceError, OSError):
            pass  # the next look at the layer notices a lost connection

    def _read_active_layer(self, now: float) -> Optional[int]:
        self._fl_dpi = None
        if self._watch_timer.isActive():  # it reads the same thing
            self._fl_dpi = self._watch_last.active_dpi_index if self._watch_last is not None else None
            return self._watch_last.active_layer if self._watch_last is not None else None
        client = self.custom_fw_panel.client
        if client is None or now < self._fl_retry_at:
            return None
        tel = client.probe_telemetry()
        if tel is not None:
            self._fl_dpi = tel.active_dpi_index
            return tel.active_layer
        self._fl_retry_at = time.monotonic() + RETRY_S
        if not self.device.connected:
            self.layer_bar.set_active(None)
            self.status_badge.setText("Disconnected")
            self._report(f"The connection to the {self.model.short_name} is gone.", 8000, level=logging.WARNING)
        return None

    def _busy_here(self, now: float) -> bool:
        """The user is in the middle of something that a jump would disturb."""
        focus = QApplication.focusWidget()
        text = _typed_text(focus)
        typed = None if text is None else (focus, text)
        if typed != self._fl_typed:
            self._fl_typed, self._fl_typed_at = typed, now
        return (dragged.dragging()
                or QApplication.activeModalWidget() is not None or QApplication.activePopupWidget() is not None
                or QWidget.keyboardGrabber() is not None  # recording a shortcut
                or self.macro_editor.recorder.isChecked()
                or QApplication.mouseButtons() != Qt.MouseButton.NoButton
                or (typed is not None and now - self._fl_typed_at < TYPING_S))
