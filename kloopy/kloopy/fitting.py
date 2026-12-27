"""Widgets that let the main window become small: on a 1920 × 1080 screen at 175 % it has about
1097 × 530 to itself."""

from __future__ import annotations

from typing import List

from PyQt6.QtCore import QEvent, QSize, Qt
from PyQt6.QtWidgets import (
    QFrame, QHBoxLayout, QMenu, QPushButton, QScrollArea, QSplitter, QToolButton, QWidget,
)


class HeightScroll(QScrollArea):
    """Scrolls up and down when there is too little height; never narrower than what is in it."""

    def __init__(self, inner: QWidget, wrapped: bool = False) -> None:
        """wrapped: count the lines of wrapped text, which a layout's minimum size leaves out."""
        super().__init__()
        self._wrapped = wrapped
        # not setWidgetResizable: with wrapped text inside, Qt would take the preferred height, and
        # lists would scroll with the page instead of getting shorter
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setWidget(inner)
        inner.installEventFilter(self)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        inner = self.widget()
        bar = self.verticalScrollBar().sizeHint().width()
        return QSize((inner.minimumSizeHint().width() if inner is not None else 0) + bar, 120)

    def _fit(self) -> None:
        inner = self.widget()
        if inner is not None:
            room = self.maximumViewportSize()
            bar = self.verticalScrollBar().sizeHint().width()
            need = max(inner.minimumSizeHint().height(), inner.minimumHeight())
            if self._wrapped and inner.layout() is not None and inner.layout().hasHeightForWidth():
                need = max(need, inner.layout().minimumHeightForWidth(room.width() - bar))
            bar = bar if need > room.height() else 0
            inner.resize(room.width() - bar, max(room.height(), need))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.LayoutRequest:
            self.updateGeometry()
            self._fit()
        return super().eventFilter(obj, event)


class TopBar(QWidget):
    """The row at the top. When it gets narrow, `extras` go into a "More" menu."""

    def __init__(self) -> None:
        super().__init__()
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.extras = QWidget()
        self._extra_row = QHBoxLayout(self.extras)
        self._extra_row.setContentsMargins(0, 0, 0, 0)
        self._buttons: List[QPushButton] = []
        self.btn_more = QToolButton()
        self.btn_more.setText("More")
        self.btn_more.setToolTip("The buttons that don't fit into the window")
        self.btn_more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.menu = QMenu(self.btn_more)
        self.menu.setToolTipsVisible(True)
        self.menu.aboutToShow.connect(self._fill)
        self.btn_more.setMenu(self.menu)
        self.btn_more.hide()

    def add_extra(self, button: QPushButton) -> None:
        self._buttons.append(button)
        self._extra_row.addWidget(button)

    def add_extras_here(self) -> None:
        self.row.addWidget(self.extras)
        self.row.addWidget(self.btn_more)

    def _shown(self) -> List[QPushButton]:
        return [b for b in self._buttons if not b.isHidden()]

    def _fill(self) -> None:
        self.menu.clear()
        for b in self._shown():
            act = self.menu.addAction(b.text(), b.click)
            act.setToolTip(b.toolTip())
            act.setEnabled(b.isEnabled())
            act.setCheckable(b.isCheckable())
            act.setChecked(b.isChecked())

    def _width(self, more: bool) -> int:
        """What the row needs with the extras, or with "More" instead of them."""
        widths = []
        for i in range(self.row.count()):
            w = self.row.itemAt(i).widget()
            if w is self.extras:
                if self._shown() and not more:
                    widths.append(self._extra_row.minimumSize().width())
            elif w is self.btn_more:
                if self._shown() and more:
                    widths.append(w.sizeHint().width())
            elif w is not None and not w.isHidden():
                widths.append(self.row.itemAt(i).minimumSize().width())
        return sum(widths) + self.row.spacing() * max(0, len(widths) - 1)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(self._width(more=True), self.row.minimumSize().height())

    def fit(self) -> None:
        some = bool(self._shown())
        more = some and self._width(more=False) > self.width()
        self.extras.setVisible(some and not more)
        self.btn_more.setVisible(more)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.fit()

    def event(self, event) -> bool:
        done = super().event(event)
        if event.type() == QEvent.Type.LayoutRequest:
            self.fit()
        return done


class PictureSplitter(QSplitter):
    """The trackball's picture and the page beside it. When both don't fit, the picture gives way."""

    SHARE = 0.47  # the picture's part, until the user moves the handle

    def __init__(self) -> None:
        super().__init__(Qt.Orientation.Horizontal)
        self._share = self.SHARE
        self.setChildrenCollapsible(False)
        self.splitterMoved.connect(self._moved)

    def _moved(self, *_args) -> None:
        left, right = self.sizes()
        if left and right:
            self._share = left / (left + right)

    def _page_needs(self) -> int:
        page = self.widget(1).currentWidget()
        need = page.minimumSizeHint().width()
        for area in page.findChildren(QScrollArea) + ([page] if isinstance(page, QScrollArea) else []):
            if area.widget() is not None and not area.isHidden() and not isinstance(area, HeightScroll) and (
                    area is page or area.parentWidget() is page):
                need = max(need, area.widget().minimumSizeHint().width() + area.verticalScrollBar().sizeHint().width())
        return need

    def share_width(self) -> None:
        left, right = self.widget(0), self.widget(1)
        if left is None or right is None or left.isHidden() or not self.isVisible():
            return
        total = sum(self.sizes())
        want = min(round(total * self._share), total - self._page_needs())
        want = max(want, left.minimumSizeHint().width(), left.minimumWidth())
        if want != self.sizes()[0]:
            self.setSizes([want, total - want])

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.share_width()


def fits_screen(window: QWidget, width: int, height: int) -> QSize:
    """That size, or less where the screen is smaller (its title bar and frame counted in)."""
    screen = window.screen()
    if screen is None:
        return QSize(width, height)
    free = screen.availableGeometry()
    return QSize(min(width, free.width() - 16), min(height, free.height() - 36))
