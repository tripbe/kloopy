"""The "?" beside a setting, and the small window it opens: what the setting is for, with a picture.

The window doesn't block, so the setting can be tried while reading. The texts are the topics of
data/help/settings.md; the Help window has them too. A picture is a widget the page provides.
"""

from __future__ import annotations

import math
from typing import Callable, Optional

from PyQt6 import sip
from PyQt6.QtCore import QEvent, QPoint, QPointF, QRectF, QSize, Qt, QUrl
from PyQt6.QtGui import QColor, QDesktopServices, QPainter, QPainterPath, QPalette, QPen
from PyQt6.QtWidgets import (
    QAbstractButton,
    QDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStyle,
    QStyleOptionGroupBox,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from .basic_ui import muted
from .help_window import ACCELERATION, SETTINGS_FILE, load_topics, open_help


class HelpButton(QAbstractButton):
    """A round "?" that opens the topic; a second click closes it."""

    SIZE = 18

    def __init__(self, topic: str, name: str, picture: Optional[Callable[[], QWidget]] = None,
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.topic, self.picture = topic, picture
        self.setText("?")
        self.setAccessibleName(f"Help: {name}")
        self.setToolTip("What is this for?")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.resize(self.sizeHint())
        self.clicked.connect(lambda: toggle_explanation(self))

    def sizeHint(self) -> QSize:
        return QSize(self.SIZE, self.SIZE)

    minimumSizeHint = sizeHint

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        colors = self.palette()
        on = self.hasFocus() or self.underMouse() or self.isDown()
        ink = colors.color(QPalette.ColorRole.Highlight if on else QPalette.ColorRole.WindowText)
        if not on:
            ink.setAlpha(170)
        p.setPen(QPen(ink, 2 if self.hasFocus() else 1.2))
        p.setBrush(colors.base())
        p.drawEllipse(QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5))
        f = self.font()
        f.setBold(True)
        f.setPixelSize(12)
        p.setFont(f)
        p.setPen(ink)
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "?")


class _BesideTitle(QWidget):
    """Keeps a "?" right after a group box's title: the box itself has no place for it."""

    def __init__(self, box: QGroupBox, button: HelpButton) -> None:
        super().__init__(box)
        self.hide()  # only watches
        self._box, self._button = box, button
        box.installEventFilter(self)
        self.place()

    def place(self) -> None:
        box = self._box
        option = QStyleOptionGroupBox()
        box.initStyleOption(option)
        title = box.style().subControlRect(QStyle.ComplexControl.CC_GroupBox, option,
                                           QStyle.SubControl.SC_GroupBoxLabel, box)
        b = self._button
        x = title.right() + 6 if box.layoutDirection() != Qt.LayoutDirection.RightToLeft else title.left() - 6 - b.width()
        b.move(x, max(0, title.center().y() - b.height() // 2 + 1))
        b.raise_()

    def eventFilter(self, _box, event) -> bool:
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Show, QEvent.Type.FontChange, QEvent.Type.StyleChange,
                            QEvent.Type.LayoutDirectionChange):
            self.place()
        return False


def add_to_title(box: QGroupBox, button: HelpButton) -> None:
    """Call it before the box gets its contents, so that Tab reaches the "?" first."""
    button.setParent(box)
    _BesideTitle(box, button)


def label_with_help(text: str, button: HelpButton, field: Optional[QWidget] = None) -> QWidget:
    """A form's label with a "?" after it."""
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(5)
    label = QLabel(text)
    if field is not None:
        label.setBuddy(field)
        field.setAccessibleName(text.rstrip(":"))
    h.addWidget(label)
    h.addWidget(button)
    h.addStretch(1)
    return w


# ---- the window ----------------------------------------------------------------------------

class ExplainWindow(QDialog):
    def __init__(self, button: HelpButton) -> None:
        super().__init__(button.window())
        self.button = button
        self.topic = button.topic
        self.setModal(False)
        self.finished.connect(self.deleteLater)  # also after Esc
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        found = next((t for t in load_topics(SETTINGS_FILE) if t.id == self.topic), None)
        self.setWindowTitle(found.title if found else "Help")
        v = QVBoxLayout(self)
        self.picture = button.picture() if button.picture is not None else None
        if self.picture is not None:
            v.addWidget(self.picture)
        self.view = QTextBrowser()
        self.view.setOpenLinks(False)
        self.view.anchorClicked.connect(self._open_link)
        self.view.setAccessibleName(self.windowTitle())
        self.view.setMarkdown(found.text if found else "The help text is missing from this copy of Kloopy.")
        v.addWidget(self.view, stretch=1)
        row = QHBoxLayout()
        self.btn_more = QPushButton("More Help…")
        self.btn_more.clicked.connect(lambda: open_help(self.topic, self.parentWidget()))
        self.btn_close = QPushButton("Close")
        self.btn_close.clicked.connect(self.close)
        row.addWidget(self.btn_more)
        row.addStretch(1)
        row.addWidget(self.btn_close)
        v.addLayout(row)
        self.btn_close.setDefault(True)
        self.resize(440, 670)
        if self.picture is None:  # as high as the text needs
            doc = self.view.document().clone(self)
            doc.setTextWidth(400)
            margins = v.contentsMargins()
            need = (doc.size().height() + self.btn_close.sizeHint().height() + v.spacing()
                    + margins.top() + margins.bottom() + 12)
            self.resize(440, max(300, min(670, round(need))))

    def _open_link(self, url: QUrl) -> None:
        if url.scheme() in ("http", "https"):
            QDesktopServices.openUrl(url)
        elif not url.scheme() and not url.path():
            open_help(url.fragment(), self.parentWidget())

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self.picture is None:  # the text can be a little higher than measured
            self.layout().activate()
            more = self.view.verticalScrollBar().maximum()
            most = min(670, self.screen().availableGeometry().height() - 40)
            if more > 0 and self.height() < most:
                self.resize(self.width(), min(most, self.height() + more))

    def place(self) -> None:
        """Beside the main window if there is room, else over its right edge. Wayland decides itself."""
        owner, screen = self.parentWidget(), self.parentWidget().screen()
        if screen is None:
            return
        free, frame = screen.availableGeometry(), owner.frameGeometry()
        self.resize(min(self.width(), free.width()), min(self.height(), free.height() - 40))
        x = min(frame.right() + 8, free.right() - self.width())
        y = self.button.mapToGlobal(QPoint(0, 0)).y() - 40
        self.move(max(free.left(), x), max(free.top(), min(y, free.bottom() - self.height() - 40)))


_window: Optional[ExplainWindow] = None


def explanation() -> Optional[ExplainWindow]:
    """The open window, if there is one."""
    return _window if _window is not None and not sip.isdeleted(_window) and _window.isVisible() else None


def toggle_explanation(button: HelpButton) -> Optional[ExplainWindow]:
    """Open the button's topic in the one small window, or close it if it shows that topic."""
    global _window
    now, _window = explanation(), None
    if now is not None:
        now.close()
        if now.topic == button.topic and now.parentWidget() is button.window():
            return None
    _window = ExplainWindow(button)
    _window.place()
    _window.show()
    return _window


# ---- pictures ------------------------------------------------------------------------------

def acceleration_factor(speed: float, takeoff: float, growth: float, offset: float, minimum: float) -> float:
    """What the trackball multiplies a movement by, as in drashna's pointing_device_accel:
    1 - (1 - minimum) / (1 + e^(takeoff * (speed - offset))) ^ (growth / takeoff).
    `speed` is in counts per millisecond at 1000 DPI, which is inches per second."""
    x = takeoff * (speed - offset)
    log = x + math.log1p(math.exp(-x)) if x > 0 else math.log1p(math.exp(x))  # ln(1 + e^x) without overflow
    return 1 - (1 - minimum) * math.exp(-growth / takeoff * log)


class AccelerationCurve(QWidget):
    """Pointer speed over ball speed, with the values on the page as they are now, saved or not."""

    FASTEST = 20  # inches per second, the end of the axis
    TICK = 5
    speed = None  # of the ball now: a dot on the curve

    def __init__(self, panel) -> None:
        super().__init__()
        self._panel = panel
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.plot = _Plot(self)
        v.addWidget(self.plot, stretch=1)
        self.note = muted("")
        v.addWidget(self.note)
        for spin in (panel.spn_acc_takeoff, panel.spn_acc_growth, panel.spn_acc_offset, panel.spn_acc_limit):
            spin.valueChanged.connect(self.refresh)
        panel.chk_accel_en.toggled.connect(self.refresh)
        self.refresh()

    def values(self) -> tuple:
        p = self._panel
        return p.spn_acc_takeoff.value(), p.spn_acc_growth.value(), p.spn_acc_offset.value(), p.spn_acc_limit.value()

    @property
    def on(self) -> bool:
        return self._panel.chk_accel_en.isChecked()

    def refresh(self, _value=None) -> None:
        values = self.values()
        at = ", ".join(f"{acceleration_factor(s, *values):.0%} at {s}" for s in (1, 5, 10))
        self.note.setText("With your values, saved or not." if self.on else
                          "Acceleration is off. The faint line is what your values would do.")
        self.plot.setAccessibleName("Pointer speed for each speed of the ball")
        self.plot.setAccessibleDescription(
            f"{'On' if self.on else 'Off'}. Part of the full pointer speed at inches per second of the ball: {at}.")
        self.plot.update()


class _Plot(QWidget):
    def __init__(self, curve) -> None:  # an AccelerationCurve, or something with the same values
        super().__init__(curve)
        self._curve = curve
        self.setMinimumSize(300, 190)

    def paintEvent(self, _event) -> None:
        c = self._curve
        takeoff, growth, offset, minimum = values = c.values()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        colors = self.palette()
        ink, line = colors.color(QPalette.ColorRole.WindowText), colors.color(QPalette.ColorRole.Highlight)
        soft, faint = QColor(ink), QColor(ink)
        soft.setAlpha(170)
        faint.setAlpha(45)
        text = p.fontMetrics()
        left = text.horizontalAdvance("100%") + 8
        area = QRectF(left, text.height() + 8, self.width() - left - 12, self.height() - 3 * text.height() - 14)

        def at(speed: float, factor: float) -> QPointF:
            return QPointF(area.left() + area.width() * speed / c.FASTEST, area.bottom() - area.height() * factor)

        def label(x: float, y: float, words: str, align=Qt.AlignmentFlag.AlignHCenter) -> None:
            w = text.horizontalAdvance(words) + 2
            x -= w / 2 if align == Qt.AlignmentFlag.AlignHCenter else w if align == Qt.AlignmentFlag.AlignRight else 0
            p.drawText(QRectF(max(0.0, min(x, self.width() - w)), y, w, text.height()), align, words)

        for part in (0, 0.5, 1):
            p.setPen(QPen(faint, 1))
            p.drawLine(at(0, part), at(c.FASTEST, part))
            p.setPen(soft)
            label(left - 6, at(0, part).y() - text.height() / 2, f"{part:.0%}", Qt.AlignmentFlag.AlignRight)
        for speed in range(0, c.FASTEST + 1, c.TICK):
            label(at(speed, 0).x(), area.bottom() + 3, str(speed))
        label(area.center().x(), area.bottom() + text.height() + 5, "Speed of the ball, inches per second")
        label(0, 0, "Pointer speed", Qt.AlignmentFlag.AlignLeft)

        p.setPen(QPen(soft, 1, Qt.PenStyle.DashLine))
        p.drawLine(at(offset, 0), at(offset, 1))
        p.setPen(soft)
        label(at(offset, 0).x() + 5, area.bottom() - text.height() - 1, "Offset", Qt.AlignmentFlag.AlignLeft)

        path = QPainterPath(at(0, acceleration_factor(0, *values)))
        steps = 240
        for i in range(1, steps + 1):
            speed = c.FASTEST * i / steps
            path.lineTo(at(speed, acceleration_factor(speed, *values)))
        if not c.on:
            line = QColor(line)
            line.setAlpha(90)
        p.setPen(QPen(line, 2.5))
        p.drawPath(path)
        if not c.on:
            p.setPen(QPen(colors.color(QPalette.ColorRole.Highlight), 2.5))
            p.drawLine(at(0, 1), at(c.FASTEST, 1))
        if c.speed is not None:
            speed = min(c.speed, c.FASTEST)
            p.setPen(QPen(colors.color(QPalette.ColorRole.Window), 2))
            p.setBrush(ink)
            p.drawEllipse(at(speed, acceleration_factor(speed, *values) if c.on else 1.0), 6, 6)
