"""Small Qt helpers."""
from __future__ import annotations

from PyQt6.QtWidgets import QMenu


def submenu(parent, title: str) -> QMenu:
    """A submenu created on the Python side, then added to `parent` (a QMenu or QMenuBar).

    QMenu.addMenu("title") lets Qt create the menu; PyQt then looks the new object up by its
    memory address and can hand back a stale wrapper of an object that lived there before.
    The tests crashed that way now and then (segfault while adding an action to the "Test
    macros" submenu). A menu made here is known to PyQt from the start."""
    menu = QMenu(title, parent)
    parent.addMenu(menu)
    return menu
