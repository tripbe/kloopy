"""Picking the trackball up again after the cable was out or the computer slept.

The device object stays the same, so everything that talks through it goes on working. Changes that
wait for Save are kept: they are laid over what the trackball holds now. Only the same trackball
counts (its serial number); anything else goes through "Find trackballs" and reads it from scratch.
"""

from __future__ import annotations

import logging
import time

from .hid_device import HidDeviceError, PloopyDevice

RETRY_S = 2.0
REOPENED, ABSENT, OTHER = "reopened", "absent", "other"
NOT_THERE = "The trackball isn't connected. Plug it in; Kloopy picks it up again by itself. Your changes wait here."
NOT_THE_SAME = ("The trackball that was here isn't connected, or its firmware has changed, so these changes can't be "
                "saved on it. To work with the one that is plugged in, click “Find trackballs” and choose Discard.")


class ReconnectMixin:
    """For the main window."""

    _reopen_at: float = 0.0

    def _lost_trackball(self) -> bool:
        """It was connected, and the connection broke. False in previews and while flashing."""
        return (isinstance(self.device, PloopyDevice) and not self.device.connected and not self._no_trackball
                and self._preview is None and not self._flash_dialog_open())

    def _reopen(self) -> str:
        """Connect to the same trackball again and keep the waiting changes."""
        try:
            found = [d for d in self._find_trackballs() if d.model.model_id == self.model.model_id]
        except Exception:  # enumeration trouble: like not being there
            found = []
        same = [d for d in found if not self._serial or d.serial == self._serial]
        if len(same) != 1:
            return OTHER if found else ABSENT
        try:
            self.device.device_path = same[0].path
            info = self.device.connect()
            keymap = self.device.get_keymap()
            client = self.custom_fw_panel.client
            if ([len(r) for r in keymap] != [len(r) for r in self._saved_keymap]
                    or (client is not None and client.probe_telemetry() is None)):
                self.device.close()
                return OTHER
        except (HidDeviceError, OSError):  # Linux may need a moment to give access
            self.device.close()
            return ABSENT
        waiting = [(li, ci, self.keymap[li][ci]) for li, ci in self._pending_cells()]
        self._saved_keymap = [list(r) for r in keymap]
        self.keymap = [list(r) for r in keymap]
        for li, ci, kc in waiting:
            self.keymap[li][ci] = kc
        self._settings_failed = None  # settings that couldn't be stored are tried again
        self._note_moved_device_path()
        self._show_connected(info)
        self._refresh_canvas_and_summary()
        self._report(f"The {self.model.short_name} is connected again.", 5000)
        return REOPENED

    def _reconnect_tick(self) -> None:
        now = time.monotonic()
        if now < self._reopen_at or not self._lost_trackball():
            return
        self._reopen_at = now + RETRY_S
        if self.pending_items() or self._pending_parts() or self._drafts():
            self._reopen()
        elif any(d.model.model_id == self.model.model_id and (not self._serial or d.serial == self._serial)
                 for d in self._find_trackballs()):
            if self._reopen() == OTHER:  # new firmware: read everything
                self.refresh_device_list()

    def _back_for_saving(self) -> str:
        """Before writing: "" when the trackball is there, else what to tell."""
        if not self._lost_trackball():
            return ""
        found = self._reopen()
        if found == REOPENED:
            return ""
        self._log("Not saved: the trackball isn't connected.", logging.WARNING)
        return NOT_THERE if found == ABSENT else NOT_THE_SAME
