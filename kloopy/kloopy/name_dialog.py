"""Ask for the user's own name for a trackball (trackball_names.py keeps it)."""

from __future__ import annotations

from typing import Optional

from PyQt6.QtWidgets import QInputDialog, QLineEdit, QWidget

from . import trackball_names
from .hid_device import DiscoveredDevice
from .plain_text import QMessageBox


def ask_name(d: DiscoveredDevice, parent: Optional[QWidget] = None) -> bool:
    """True: the name was stored, changed or removed."""
    old = text = trackball_names.get(d.serial)
    while True:
        text, ok = QInputDialog.getText(
            parent, "Name This Trackball",
            f"A name for this {d.model.short_name}, for example Desk or Travel.\n"
            "It is kept on this computer and stays with the trackball. Leave it empty for no name.",
            QLineEdit.EchoMode.Normal, text)
        if not ok:
            return False
        try:
            return trackball_names.put(d.serial, text) != old
        except (ValueError, OSError) as exc:
            QMessageBox.warning(parent, "Name This Trackball", str(exc))
            if not d.serial:
                return False
