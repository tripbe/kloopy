"""Layer bar (tabs above the trackball picture) and the "All layers" overview table."""
from __future__ import annotations

from typing import Callable, Dict, List, Sequence, Tuple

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

from .qt_util import submenu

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
        copy = submenu(m, "Copy this layer to")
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
    """Rows: buttons, then extra rows (the A+ wheel turning). Columns: layers.
    A click on a button row selects that button on that layer (cellChosen); a click on an extra
    row emits extraChosen(layer, extra_index)."""

    cellChosen = pyqtSignal(int, int)  # layer, col
    extraChosen = pyqtSignal(int, int)  # layer, index into extra_rows

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        self.setWordWrap(False)
        self.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self._button_rows = 0
        self.cellClicked.connect(self._clicked)

    def _clicked(self, row: int, col: int) -> None:
        if row < self._button_rows:
            self.cellChosen.emit(col, row)
        else:
            self.extraChosen.emit(col, row - self._button_rows)

    def populate(
        self,
        button_names: Sequence[str],
        layer_names: Sequence[str],
        keymap: Sequence[Sequence[int]],
        label: Callable[[int], str],
        tooltip: Callable[[int, int], str],
        current: tuple,
        extra_rows: Sequence[Tuple[str, List[str], List[str]]] = (),
    ) -> None:
        """label(keycode) → one-line text; tooltip(layer, col) → rich text; current = (layer, col).
        extra_rows: (header, text per layer, tooltip per layer) shown below the buttons."""
        self.blockSignals(True)
        self._button_rows = len(button_names)
        self.setRowCount(len(button_names) + len(extra_rows))
        self.setColumnCount(len(layer_names))
        self.setVerticalHeaderLabels(list(button_names) + [r[0] for r in extra_rows])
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
            tint = self.palette().alternateBase()
            for k, (_head, texts, tips) in enumerate(extra_rows):
                it = QTableWidgetItem(texts[li] if li < len(texts) else "")
                it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                it.setBackground(tint)
                if li < len(tips):
                    it.setToolTip(tips[li])
                self.setItem(len(button_names) + k, li, it)
        layer, col = current
        if 0 <= col < self.rowCount() and 0 <= layer < self.columnCount():
            self.setCurrentCell(col, layer)
        self.blockSignals(False)
