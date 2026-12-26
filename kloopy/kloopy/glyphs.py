"""Rotation arrows for wheel turning, in a form every system's font can show.

The arrows ↻/↺ are missing from Segoe UI, so on Windows Qt borrows them from another font and
they look out of place next to the text. Windows gets plain letters instead; the wheel box's
buttons use drawn icons everywhere.
"""

from __future__ import annotations

import math

from . import platform_support

if platform_support.IS_WINDOWS:
    CW, CCW = "CW", "CCW"
else:
    CW, CCW = "↻", "↺"

BOTH = f"{CW}{CCW}" if not platform_support.IS_WINDOWS else f"{CW}/{CCW}"


def rotation_icon(clockwise: bool, size: int = 16, color=None):
    """A drawn arc with an arrowhead (clockwise or counter-clockwise), font independent."""
    from PyQt6.QtCore import QPointF, QRectF, Qt
    from PyQt6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
    from PyQt6.QtWidgets import QApplication

    if color is None:
        app = QApplication.instance()
        color = app.palette().buttonText().color() if app else QColor("black")
    scale = 2  # sharp on high-DPI screens
    pm = QPixmap(size * scale, size * scale)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(scale, scale)
    w = max(1.4, size / 9)
    p.setPen(QPen(color, w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    m = w + 1.5
    rect = QRectF(m, m, size - 2 * m, size - 2 * m)
    # 300° arc like ↻ and ↺: the arrowhead at the end of the sweep is at the top right or top left
    start, span = (0, -300) if clockwise else (180, 300)
    path = QPainterPath()
    path.arcMoveTo(rect, start)
    path.arcTo(rect, start, span)
    p.drawPath(path)
    end = math.radians(start + span)
    cx, cy, r = rect.center().x(), rect.center().y(), rect.width() / 2
    ex, ey = cx + r * math.cos(end), cy - r * math.sin(end)
    # tangent in the direction of travel (Qt angles are counter-clockwise, y points down)
    sign = -1 if clockwise else 1
    tx, ty = -math.sin(end) * sign, -math.cos(end) * sign
    nx, ny = -ty, tx
    head = size * 0.28
    p.setBrush(color)
    p.setPen(Qt.PenStyle.NoPen)
    p.drawPolygon(QPolygonF([
        QPointF(ex + tx * head, ey + ty * head),
        QPointF(ex + nx * head * 0.6, ey + ny * head * 0.6),
        QPointF(ex - nx * head * 0.6, ey - ny * head * 0.6),
    ]))
    p.end()
    pm.setDevicePixelRatio(scale)
    return QIcon(pm)
