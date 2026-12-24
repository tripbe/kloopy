"""Layer bar (tabs above the trackball picture) and the "All layers" overview table."""
from __future__ import annotations

from typing import Callable, Dict, List, Optional, Sequence, Tuple, Set

from PyQt6.QtCore import QPoint, Qt, pyqtSignal
from PyQt6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QVBoxLayout,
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
        # full names; scroll arrows appear when the tabs don't fit (no cut-off names)
        self.setElideMode(Qt.TextElideMode.ElideNone)
        self.setDocumentMode(True)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)
        self.tabBarDoubleClicked.connect(lambda i: i >= 0 and self.renameRequested.emit(i))
        self.menu: QMenu = QMenu(self)
        self._changed: Set[int] = set()

    def set_changed(self, layers: Set[int]) -> None:
        """Mark the layers a preview changes with a dot."""
        for i in range(self.count()):
            if (i in layers) != (i in self._changed):
                text = self.tabText(i).removesuffix(" ●")
                self.setTabText(i, text + (" ●" if i in layers else ""))
        self._changed = set(layers)

    def set_layers(self, names: Sequence[str], colors: Dict[int, QColor], current: int) -> None:
        self.blockSignals(True)
        while self.count() > len(names):
            self.removeTab(self.count() - 1)
        for i, full in enumerate(names):
            text = f"{i} · {layer_short_name(i, full)}" + (" ●" if i in self._changed else "")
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
        """label(keycode, layer) → one-line text; tooltip(layer, col) → rich text; current = (layer, col).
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
                    it = QTableWidgetItem(label(kc, li))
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


class LayerPickDialog(QDialog):
    """Choose layers for an export or an import. With exactly one layer ticked on import, a
    "Put it into" list chooses the target layer (default: the same number)."""

    def __init__(self, parent, title: str, intro: str, layers: Sequence[Tuple[int, str, str]],
                 checked: Sequence[int], targets: Optional[Sequence[str]] = None, ok_text: str = "OK") -> None:
        """layers: (index, name, summary); targets: target layer names (import only)."""
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(640, 420)
        v = QVBoxLayout(self)
        lbl = QLabel(intro)
        lbl.setWordWrap(True)
        v.addWidget(lbl)
        self.list = QListWidget()
        for idx, name, summary in layers:
            it = QListWidgetItem(f"{idx} · {layer_short_name(idx, name)}  —  {summary}")
            it.setData(Qt.ItemDataRole.UserRole, idx)
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Checked if idx in checked else Qt.CheckState.Unchecked)
            it.setToolTip(summary)
            self.list.addItem(it)
        v.addWidget(self.list, stretch=1)
        row = QHBoxLayout()
        for text, state in (("All", Qt.CheckState.Checked), ("None", Qt.CheckState.Unchecked)):
            b = QPushButton(text)
            b.clicked.connect(lambda _c=False, s=state: self._set_all(s))
            row.addWidget(b)
        row.addStretch(1)
        self.target = None
        if targets is not None:
            row.addWidget(QLabel("Put it into:"))
            self.target = QComboBox()
            for i, name in enumerate(targets):
                self.target.addItem(f"{i} · {layer_short_name(i, name)}", i)
            self.target.activated.connect(lambda *_: setattr(self, "_target_touched", True))
            row.addWidget(self.target)
        v.addLayout(row)
        self.lbl_note = QLabel("")
        self.lbl_note.setWordWrap(True)
        self.lbl_note.setStyleSheet("color: gray;")
        v.addWidget(self.lbl_note)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.button(QDialogButtonBox.StandardButton.Ok).setText(ok_text)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        self.ok_button = bb.button(QDialogButtonBox.StandardButton.Ok)
        v.addWidget(bb)
        self.list.itemChanged.connect(lambda *_: self._update())
        self._update()

    def _set_all(self, state) -> None:
        for i in range(self.list.count()):
            self.list.item(i).setCheckState(state)

    def chosen(self) -> List[int]:
        return [self.list.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.list.count())
                if self.list.item(i).checkState() == Qt.CheckState.Checked]

    def mapping(self) -> Dict[int, int]:
        """file layer → target layer."""
        chosen = self.chosen()
        if self.target is not None and len(chosen) == 1:
            return {chosen[0]: int(self.target.currentData())}
        return {i: i for i in chosen}

    def _update(self) -> None:
        chosen = self.chosen()
        self.ok_button.setEnabled(bool(chosen))
        if self.target is not None:
            single = len(chosen) == 1
            self.target.setEnabled(single)
            if single:
                i = self.target.findData(chosen[0])
                if i >= 0 and not getattr(self, "_target_touched", False):
                    self.target.setCurrentIndex(i)
            self.lbl_note.setText("" if single else "Tick one layer to put it into a different layer number.")
