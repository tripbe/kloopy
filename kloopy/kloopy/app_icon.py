"""Kloopy's icon, drawn (no image file): the main window, its tray icon and the gesture guide's."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QBrush, QColor, QIcon, QPainter, QPen, QPixmap


def make_app_icon() -> QIcon:
    """Create a crisp vector trackball icon for window & KDE system tray."""
    pm = QPixmap(64, 64)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setPen(QPen(QColor("#3e4451"), 3))
    p.setBrush(QBrush(QColor("#23262c")))
    p.drawRoundedRect(6, 6, 52, 52, 14, 14)
    p.setPen(QPen(QColor("#9b5de5"), 4))
    p.setBrush(QBrush(QColor("#38bdf8")))
    p.drawEllipse(18, 18, 28, 28)
    p.end()
    return QIcon(pm)


def make_layer_icon(layer: int, color: str) -> QIcon:
    """The guide's tray icon while it follows a trackball: "L1" on a dot in the layer's colour
    (the A+ LED colour, or the colour Kloopy shows for the layer)."""
    from PyQt6.QtGui import QFont

    pm = QPixmap(64, 64)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    fill = QColor(color)
    p.setPen(QPen(QColor("#23262c"), 3))
    p.setBrush(QBrush(fill))
    p.drawEllipse(3, 3, 58, 58)
    font = QFont()
    font.setBold(True)
    font.setPixelSize(30 if layer < 10 else 24)
    p.setFont(font)
    p.setPen(QColor("#0f1115") if fill.lightness() > 150 else QColor("#ffffff"))
    p.drawText(pm.rect(), int(Qt.AlignmentFlag.AlignCenter), f"L{layer}")
    p.end()
    return QIcon(pm)


def make_guide_icon() -> QIcon:
    """The gesture guide's tray icon: the ball inside a ring of gesture marks, so it's told
    apart from Kloopy's own icon (both come from the same program on Windows)."""
    import math

    pm = QPixmap(64, 64)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setPen(QPen(QColor("#3e4451"), 3))
    p.setBrush(QBrush(QColor("#23262c")))
    p.drawEllipse(4, 4, 56, 56)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QBrush(QColor("#38bdf8")))
    p.drawEllipse(24, 24, 16, 16)
    p.setBrush(QBrush(QColor("#9b5de5")))
    for i in range(8):  # the eight gesture directions
        a = math.radians(45 * i)
        p.drawEllipse(int(32 + 20 * math.cos(a)) - 3, int(32 + 20 * math.sin(a)) - 3, 6, 6)
    p.end()
    return QIcon(pm)
