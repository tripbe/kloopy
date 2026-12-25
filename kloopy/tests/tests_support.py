"""Shared by several test files."""

from PyQt6.QtGui import QDropEvent


class OwnDrop(QDropEvent):
    """A drop of something dragged inside Kloopy (Qt names the source only during a real drag)."""

    def source(self):
        return self.mimeData()
