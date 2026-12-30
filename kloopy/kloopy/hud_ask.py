"""The gesture guide's question before it switches the layer for the program in front
(AppRules.ask): "Switch to Media?" with a Switch button, at the pointer.

It must never take the keyboard from the program in front: on KDE Wayland a layer-shell
surface without keyboard interactivity, elsewhere a frameless window that doesn't accept
focus. Unlike the ring it takes clicks. Ignoring it means no: it goes after TIMEOUT_MS.
"""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import QMargins, QPoint, QRect, QRectF, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFontMetricsF, QGuiApplication, QPainter, QPen
from PyQt6.QtWidgets import QWidget

from .hud_platform import make_layer_surface

TIMEOUT_MS = 4000


class AskPrompt(QWidget):
    """One question at a time; a new one replaces it. `answered(True)` when Switch was
    clicked; nothing when it timed out, was clicked beside the button or was cancelled."""

    answered = pyqtSignal(bool)

    def __init__(self, ring, mode: str = "window") -> None:
        flags = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                 | Qt.WindowType.Tool | Qt.WindowType.WindowDoesNotAcceptFocus)
        super().__init__(None, flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setWindowTitle("Kloopy gesture guide: switch layer?")
        self._ring = ring  # its theme, font and size
        self.mode = mode
        self.text = ""
        self.button = "Switch"
        self.color: Optional[QColor] = None
        self.layer = make_layer_surface(self) if mode == "layer-shell" else None
        self._timeout = QTimer(self)
        self._timeout.setSingleShot(True)
        self._timeout.timeout.connect(self.cancel)

    # -- geometry --

    def _font(self, small: bool = False):
        font = self._ring._font()
        size = self._ring.ring_size
        font.setPointSizeF(max(9.0, size / 30) * self._ring.text_scale)
        font.setBold(True)
        return font

    def _layout(self):
        fm = QFontMetricsF(self._font())
        h = fm.height() * 2.0
        text_w = fm.horizontalAdvance(self.text)
        button_w = fm.horizontalAdvance(self.button) + fm.height() * 1.4
        w = h * 0.5 + text_w + h * 0.4 + button_w + h * 0.15
        box = QRectF(2, 2, w, h)
        button = QRectF(box.right() - button_w - h * 0.15, box.top() + h * 0.15, button_w, h * 0.7)
        text = QRectF(box.left() + h * 0.5, box.top(), text_w + 2, h)
        return box, text, button

    def button_rect(self) -> QRectF:
        return self._layout()[2]

    # -- showing --

    def ask(self, text: str, color: Optional[str], pos: Optional[QPoint], timeout_ms: int = TIMEOUT_MS) -> None:
        self.text = text
        self.color = QColor(color) if color else None
        box, _t, button = self._layout()
        self.resize(int(box.width() + 5), int(box.height() + 5))
        screen = QGuiApplication.screenAt(pos) if pos is not None else None
        screen = screen or QGuiApplication.primaryScreen()
        geo = screen.geometry() if screen else QRect(0, 0, 1920, 1080)
        if pos is None or not geo.contains(pos):
            pos = geo.center()
        # the Switch button just above the pointer: one small move up and a click
        x = pos.x() - int(button.center().x())
        y = pos.y() - self.height() - 12
        if y < geo.top():
            y = pos.y() + 24
        x = max(geo.left(), min(geo.right() - self.width(), x))
        if self.layer is not None:
            self.layer.setProperty("screen", screen)
            self.layer.setProperty("margins", QMargins(x - geo.x(), y - geo.y(), 0, 0))
        else:
            self.move(x, y)
        self.show()
        self.update()
        self._timeout.start(timeout_ms)

    def cancel(self) -> None:
        """Gone without an answer (= no)."""
        self._timeout.stop()
        self.hide()

    def asking(self) -> bool:
        return self.isVisible()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        yes = self.button_rect().contains(event.position())
        self.cancel()
        if yes:
            self.answered.emit(True)

    def paintEvent(self, _event) -> None:  # noqa: N802
        t = self._ring.theme()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        box, text, button = self._layout()
        edge = self.color if self.color is not None else (t.edge or t.faded(90))
        p.setPen(QPen(edge, 2.5))
        p.setBrush(t.panel_fill())
        p.drawRoundedRect(box, box.height() / 2, box.height() / 2)
        p.setFont(self._font())
        p.setPen(t.text)
        p.drawText(text, int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft), self.text)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(t.accent)
        p.drawRoundedRect(button, button.height() / 2, button.height() / 2)
        p.setPen(t.on_accent)
        p.drawText(button, int(Qt.AlignmentFlag.AlignCenter), self.button)
        p.end()
