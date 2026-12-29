"""One tray icon instead of two: Kloopy's own only shows while the gesture guide's doesn't, and the guide's menu
can switch the profile. The guide itself never writes one: it starts Kloopy with --switch-profile, and the open
window (or a new one) does it with the usual backup and checks."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication, QInputDialog

from .plain_text import plain

LOOK_MS = 4000


def guide_shows_icon() -> bool:
    """The gesture guide runs, and its icon isn't switched off."""
    from . import hud
    from .hud_settings_dialog import guide_running

    try:
        return hud.load_settings().show_icon and guide_running()
    except Exception:
        return False  # better two icons than none


class TrayIconMixin:
    _icon_timer: Optional[QTimer] = None

    def _watch_guide_icon(self) -> None:
        self._icon_timer = QTimer(self)
        self._icon_timer.setInterval(LOOK_MS)
        self._icon_timer.timeout.connect(self.update_tray_icon)
        self.update_tray_icon()
        self._icon_timer.start()

    def _stop_watching_icon(self) -> None:
        if self._icon_timer is not None:
            self._icon_timer.stop()

    def update_tray_icon(self) -> None:
        if self.tray_icon is None:
            return
        # a hidden window has only this icon to come back by
        want = self._close_to_tray or not guide_shows_icon()
        if want != self.tray_icon.isVisible():
            self.tray_icon.setVisible(want)

    def _profile_file(self, name: str) -> Optional[Path]:
        """Only a file in the profiles folder, by its name: this comes from another program."""
        return next((p for p in self.profile_store.list_profiles() if p.name == name), None)

    def switch_profile(self, name: str) -> bool:
        """For the guide's menu. False: nothing was tried."""
        if QApplication.activeModalWidget() is not None:
            self._report("The profile was not switched: finish what is open in Kloopy first.", 10000, level=logging.WARNING)
            return False
        path = self._profile_file(name)
        if path is None:
            self._warn("Profile Not Found", "This profile is no longer in the profiles folder.")
            return False
        try:
            profile = self.profile_store.load_profile(path)
            fitting = [d for d in self._find_trackballs() if d.model.model_id == profile.device]
        except Exception as exc:
            self._warn("Failed to Load Profile", str(exc))
            return False
        if not fitting:
            self._warn("No Trackball for This Profile",
                       f"“{profile.name}” is for the {profile.model.name}, and none is connected.")
            return False
        here = getattr(self._real_device(), "device_path", None)
        found = fitting[0]
        if len(fitting) > 1:
            found = self._which_trackball(profile.name, fitting, here)
            if found is None:
                return False
        if found.path != here:
            if self._blocked_by_flash("Switching the profile"):
                return False
            if not (self.close_preview("switching to the other trackball") and self._select_trackball(found)):
                return False
            if self._real_device() is None:  # the window says why it can't be opened
                return False
        self._load_and_apply_profile(path)
        return True

    def _which_trackball(self, profile: str, fitting, here):
        from .main_window import device_labels

        labels = device_labels(fitting)
        label, ok = QInputDialog.getItem(
            self, "Switch Profile", plain(f"Put “{profile}” on which trackball?"), labels,
            next((i for i, d in enumerate(fitting) if d.path == here), 0), False)
        return fitting[labels.index(label)] if ok and label in labels else None
