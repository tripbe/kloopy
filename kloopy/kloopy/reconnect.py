"""Picking the trackball up again after the cable was out or the computer slept.

The device object stays the same, so everything that talks through it goes on working. Changes that
wait for Save are kept: they are laid over what the trackball holds now, field by field, as it may have
been changed on another computer. Without any, everything is read again. Only the same trackball counts
(its serial number), and with changes waiting only the same firmware; anything else goes through "Find trackballs" and reads it from scratch.
"""

from __future__ import annotations

import logging
import time

from .custom_channel import CustomChannelClient, CustomFwConfig
from .firmware_log import reported
from .hid_device import HidDeviceError, PloopyDevice
from .macros import read_slots

RETRY_S = 2.0
REOPENED, ABSENT, OTHER = "reopened", "absent", "other"
NOT_THERE = "The trackball isn't connected. Plug it in; Kloopy picks it up again by itself. Your changes wait here."
NOT_THE_SAME = ("The trackball that was here isn't connected, or its firmware has changed, so these changes can't be "
                "saved on it. To work with the one that is plugged in, click “Find trackballs” and choose Discard.")


def overlay(base, mine, theirs):
    """`theirs` with what differs between `base` and `mine`."""
    if mine == base:
        return theirs
    if isinstance(base, dict) and isinstance(mine, dict) and isinstance(theirs, dict):
        return {k: overlay(base.get(k), v, theirs.get(k)) for k, v in mine.items()}
    if (isinstance(base, list) and isinstance(mine, list) and isinstance(theirs, list)
            and len(base) == len(mine) == len(theirs)):
        return [overlay(*x) for x in zip(base, mine, theirs)]
    return mine


def _firmware(tel):
    return None if tel is None else (reported(tel), tel.protocol_version, tel.capabilities, tel.caps2, tel.caps3,
                                     tel.build_flags)


class ReconnectMixin:
    """For the main window."""

    _reopen_at: float = 0.0
    _was_connected: object = None  # the device reconnect_device() connected to

    def _lost_trackball(self) -> bool:
        """It was connected, and the connection broke. False in previews and while the flash window works;
        after a failed run it stays open, and Start Again needs the trackball back."""
        return (isinstance(self.device, PloopyDevice) and self._was_connected is self.device
                and not self.device.connected and not self._no_trackball
                and self._preview is None and self._flash_dialog_busy() is None)

    def _reopen(self) -> str:
        """Connect to the same trackball again and keep the waiting changes."""
        try:
            found = [d for d in self._find_trackballs() if d.model.model_id == self.model.model_id]
        except Exception:  # enumeration trouble: like not being there
            found = []
        waits = bool(self.pending_items() or self._pending_parts() or self._drafts())
        same = [d for d in found if d.serial == self._serial or (self._serial is None and not waits)]
        if len(same) != 1:
            return OTHER if found else ABSENT
        self.device.device_path = same[0].path
        try:
            info = self.device.connect()
            if waits and not self._lay_over(info):
                self.device.close()
                return OTHER
        except (HidDeviceError, OSError):  # Linux may need a moment to give access
            self.device.close()
            return ABSENT
        if not waits:
            self.reconnect_device()
            return REOPENED if self.device.connected else ABSENT
        self._settings_failed = None  # settings that couldn't be stored are tried again
        self._note_moved_device_path()
        self._show_connected(info)
        self._refresh_canvas_and_summary()
        self._report(f"The {self.model.short_name} is connected again.", 5000)
        return REOPENED

    def _lay_over(self, info) -> bool:
        """Read the trackball and put the waiting changes on top. False, with nothing changed here: they
        don't fit, as it runs other firmware or its macros were changed under an unfinished one."""
        panel, editor = self.custom_fw_panel, self.macro_editor
        if _firmware(CustomChannelClient(self.device.xfer).probe_telemetry(strict=True)) != _firmware(panel.telemetry):
            return False
        keymap = self.device.get_keymap()
        if [len(r) for r in keymap] != [len(r) for r in self._saved_keymap]:
            return False
        if editor.is_dirty() and not editor.write_failed:  # else it is our own, half written
            slots = read_slots(self.device, info.macro_count, {})
            if [s.steps for s in slots] != [s.steps for s in editor.saved_slots()]:
                return False
        cfg = panel.client.read_all() if panel.client is not None else None

        # nothing below talks to the trackball, except for showing the LEDs and reading the macros
        waiting = [(li, ci, self.keymap[li][ci]) for li, ci in self._pending_cells()]
        self._rebase_undo(self._saved_keymap, keymap)
        self._saved_keymap = [list(r) for r in keymap]
        self.keymap = [list(r) for r in keymap]
        for li, ci, kc in waiting:
            self.keymap[li][ci] = kc
        if cfg is not None:
            base, mine, undo = panel.saved_snapshot(), panel.ui_snapshot(), panel.undo_base
            panel.load_config_into_ui(cfg)
            panel.mark_saved()
            theirs = panel.ui_snapshot()
            panel.undo_base = overlay(base, undo, theirs)
            panel.show_config(CustomFwConfig.from_dict(overlay(base, mine, theirs)))
        if not editor.is_dirty():
            self._load_macros(info)
        return True

    def _reconnect_tick(self) -> None:
        now = time.monotonic()
        if now < self._reopen_at or not self._lost_trackball():
            return
        self._reopen_at = now + RETRY_S
        self._reopen()

    def _back_for_saving(self) -> str:
        """Before writing: "" when the trackball is there, else what to tell."""
        if not self._lost_trackball():
            return ""
        found = self._reopen()
        if found == REOPENED:
            return ""
        self._log("Not saved: the trackball isn't connected.", logging.WARNING)
        return NOT_THERE if found == ABSENT else NOT_THE_SAME
