"""Layer bar (tabs above the trackball picture) and the "All layers" overview table."""
from __future__ import annotations

from typing import Callable, Dict, Sequence

from PyQt6.QtCore import QPoint, Qt, pyqtSignal
from PyQt6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QMenu,
    QTabBar,
    QTableWidget,
    QTableWidgetItem,
)

TRANSPARENT = 0x0001  # KC_TRNS


def layer_short_name(index: int, full: str) -> str:
    """'L2: Control' → 'Control' (the tab and table already show the number)."""
    prefix = f"L{index}: "
    return full[len(prefix):] if full.startswith(prefix) else full


def _swatch(color: QColor, size: int = 12) -> QIcon:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(color.darker(140))
    p.setBrush(color)
    p.drawEllipse(1, 1, size - 2, size - 2)
    p.end()
    return QIcon(pm)


class LayerBar(QTabBar):
    """One tab per layer, with the layer's ring colour. Double-click renames; the right-click
    menu renames, copies a layer to another one or clears it."""

    renameRequested = pyqtSignal(int)
    copyRequested = pyqtSignal(int, int)  # from, to
    clearRequested = pyqtSignal(int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setExpanding(False)
        self.setUsesScrollButtons(True)
        self.setElideMode(Qt.TextElideMode.ElideRight)
        self.setDocumentMode(True)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)
        self.tabBarDoubleClicked.connect(lambda i: i >= 0 and self.renameRequested.emit(i))
        self.menu: QMenu = QMenu(self)

    def set_layers(self, names: Sequence[str], colors: Dict[int, QColor], current: int) -> None:
        self.blockSignals(True)
        while self.count() > len(names):
            self.removeTab(self.count() - 1)
        for i, full in enumerate(names):
            text = f"{i} · {layer_short_name(i, full)}"
            if i >= self.count():
                self.addTab(text)
            elif self.tabText(i) != text:
                self.setTabText(i, text)
            self.setTabToolTip(i, f"{full}\nDouble-click to rename; right-click to copy or clear")
            if i in colors:
                self.setTabIcon(i, _swatch(colors[i]))
        if 0 <= current < self.count():
            self.setCurrentIndex(current)
        self.blockSignals(False)

    def build_menu(self, idx: int) -> QMenu:
        """The right-click menu for layer `idx` (also used by the tests)."""
        m = QMenu(self)
        m.addAction("Rename…", lambda: self.renameRequested.emit(idx))
        copy = m.addMenu("Copy this layer to")
        for j in range(self.count()):
            if j != idx:
                act = QAction(self.tabText(j), copy)
                act.triggered.connect(lambda _c=False, t=j: self.copyRequested.emit(idx, t))
                copy.addAction(act)
        clear = m.addAction("Clear layer (all buttons transparent)", lambda: self.clearRequested.emit(idx))
        if idx == 0:
            clear.setEnabled(False)
            clear.setToolTip("The base layer can't be cleared: the trackball would have no buttons.")
        return m

    def _menu(self, pos: QPoint) -> None:
        idx = self.tabAt(pos)
        if idx < 0:
            return
        self.menu = self.build_menu(idx)
        self.menu.popup(self.mapToGlobal(pos))


class LayersOverview(QTableWidget):
    """Rows: buttons. Columns: layers. A click selects that button on that layer."""

    cellChosen = pyqtSignal(int, int)  # layer, col

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        self.setWordWrap(False)
        self.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.cellClicked.connect(lambda r, c: self.cellChosen.emit(c, r))

    def populate(
        self,
        button_names: Sequence[str],
        layer_names: Sequence[str],
        keymap: Sequence[Sequence[int]],
        label: Callable[[int], str],
        tooltip: Callable[[int, int], str],
        current: tuple,
    ) -> None:
        """label(keycode) → one-line text; tooltip(layer, col) → rich text; current = (layer, col)."""
        self.blockSignals(True)
        self.setRowCount(len(button_names))
        self.setColumnCount(len(layer_names))
        self.setVerticalHeaderLabels(list(button_names))
        self.setHorizontalHeaderLabels([f"{i} · {layer_short_name(i, n)}" for i, n in enumerate(layer_names)])
        grey = self.palette().placeholderText().color()
        for li in range(len(layer_names)):
            row = keymap[li] if li < len(keymap) else []
            for col in range(len(button_names)):
                kc = row[col] if col < len(row) else 0
                if kc == TRANSPARENT and li > 0:
                    it = QTableWidgetItem("▽")
                    it.setForeground(grey)
                else:
                    it = QTableWidgetItem(label(kc))
                it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                it.setToolTip(tooltip(li, col))
                self.setItem(col, li, it)
        layer, col = current
        if 0 <= col < self.rowCount() and 0 <= layer < self.columnCount():
            self.setCurrentCell(col, layer)
        self.blockSignals(False)
