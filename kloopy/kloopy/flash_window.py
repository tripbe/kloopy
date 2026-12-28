"""One flash, backup or copy window at a time, and what the main window must not do meanwhile.

The flash window doesn't block the main window, as building takes minutes. While it is open the trackball
stays the chosen one: its firmware is chosen for that model and the backup reads the chosen trackball.
From the backup until the settings are back, nothing else may write to the trackball: such a change would
end the wait for the 2 s hold, fail while the trackball is away, or be undone by putting the backup back.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QLabel

from .custom_channel import LiveTelemetry

WRITING = ("backup", "wait_rp2", "wait_device", "stalled", "copying")


def _runs(tel: Optional[LiveTelemetry]):
    return None if tel is None else (tel.recipe_id, tel.build_date, tel.build_time, tel.build_flags, tel.caps2, tel.caps3)


class FlashWindowMixin:
    """For the main window."""

    _build_flash_dialog = None

    def _open_flash_dialog(self):
        """The flash window if it is on screen, on whatever step."""
        dlg = self._build_flash_dialog
        try:
            return dlg if dlg is not None and dlg.isVisible() else None
        except RuntimeError:  # already deleted (WA_DeleteOnClose)
            return None

    def _flash_dialog_open(self) -> bool:
        return self._open_flash_dialog() is not None

    def _flash_dialog_busy(self):
        """The flash window while it builds or flashes."""
        dlg = self._open_flash_dialog()
        return dlg if dlg is not None and dlg.is_busy() else None

    def _flash_writing(self) -> bool:
        dlg = self._flash_dialog_busy()
        return dlg is not None and dlg.stage in WRITING

    @staticmethod
    def _to_front(dlg) -> None:
        if dlg.isMinimized():
            dlg.showNormal()
        dlg.raise_()
        dlg.activateWindow()

    def _use_open_flash_dialog(self, variant_id: str = "", source: str = "", file: Optional[Path] = None,
                               kind: str = "flash", entry=None) -> bool:
        """Bring the open flash window to the front, at what was asked for. False: a new one is needed."""
        dlg = self._open_flash_dialog()
        if dlg is None:
            return False
        if dlg.is_busy():
            self._to_front(dlg)
            if variant_id or source or file is not None or entry is not None or kind != dlg.kind:
                self._report("The firmware window is still busy: choose again when it is done.", 6000)
            return True
        # after a flash, or with another trackball by now, what it shows is out of date
        if (kind != dlg.kind or dlg.finished_run() or dlg.model.model_id != self.model.model_id
                or (kind != "copy" and _runs(dlg.telemetry) != _runs(self.custom_fw_panel.telemetry))):
            dlg.close()
            return False
        if kind == "flash" and not dlg.offers(source):
            dlg.close()
            return False
        self._to_front(dlg)
        if kind == "flash":
            dlg.switch_to(variant_id, source, file, entry)
        return True

    def _blocked_by_flash(self, what: str, blocks: bool = True) -> bool:
        """blocks: whether the flash window's present step forbids it."""
        dlg = self._open_flash_dialog()
        if dlg is None or not blocks:
            return False
        self._to_front(dlg)
        self._report(f"{what} has to wait until the firmware window is closed." if not self._flash_writing() else
                     f"{what} has to wait until the trackball is {dlg.doing}.", 6000)
        return True

    def _build_locked_bar(self) -> QLabel:
        bar = self.lbl_locked = QLabel()
        bar.setTextFormat(Qt.TextFormat.PlainText)
        bar.setWordWrap(True)
        # the colours of the preview bar; white also while the window is disabled
        bar.setStyleSheet("background: #b45309; color: white; font-weight: bold; border-radius: 6px; padding: 8px 10px;")
        bar.hide()
        return bar

    def _on_flash_stage(self, stage: str) -> None:
        """Nothing in the window can be changed while the trackball is being flashed."""
        root, on = self.centralWidget(), stage not in WRITING
        if root.isEnabled() == on:
            return
        root.setEnabled(on)
        self.overview.setEnabled(on)
        self.lbl_locked.setVisible(not on)  # greyed out alone is easy to miss, above all in dark mode on Windows
        if not on:
            dlg = self._open_flash_dialog()
            text = (f"The trackball is being {dlg.doing if dlg is not None else 'flashed'}. "
                    "Until it is done, nothing can be changed here.")
            self.lbl_locked.setText(text)
            self._report(text, 0)
