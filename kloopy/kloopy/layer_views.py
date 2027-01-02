"""Layer bar (tabs above the trackball picture) and the "All layers" overview table."""
from __future__ import annotations

from typing import Callable, Dict, List, Optional, Sequence, Tuple, Set

from PyQt6.QtCore import QPoint, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QCheckBox,
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMenu,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QTabBar,
    QTableWidget,
    QTableWidgetItem,
)

from .canvas import INHERITED, faded
from .plain_text import plain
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
    moveRequested = pyqtSignal(int, int)  # from, to (the two layers change places)
    saveRequested = pyqtSignal(int)  # into My profiles
    exportRequested = pyqtSignal(int)  # into a file
    convertRequested = pyqtSignal(int)  # for another system, into another layer
    loadRequested = pyqtSignal(int)
    restoreRequested = pyqtSignal(int)  # back to the defaults
    activateRequested = pyqtSignal(int)  # switch the trackball itself to this layer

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
        self.fixed: Set[int] = {0}  # the layers the trackball starts on: they can't move
        self.empty: Set[int] = set()  # all buttons transparent: a layer can move there
        self.stuck: Dict[int, str] = {}  # layers without a way back → why (way_out.py)
        self._names: List[str] = []
        self._basic = False
        self._active: Optional[int] = None

    def set_active(self, layer: Optional[int]) -> None:
        """Mark the layer the trackball is on; None: not known."""
        if layer != self._active:
            self._active = layer
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        i = self._active
        if i is None or i >= self.count() or not self.isTabVisible(i):
            return
        r = self.tabRect(i)
        p = QPainter(self)
        p.fillRect(r.left() + 8, r.bottom() - 2, r.width() - 16, 2, self.palette().windowText())
        p.end()

    def sizeHint(self) -> QSize:  # noqa: N802
        """Room for every tab: Qt's own hint is capped when the scroll arrows are allowed."""
        width = sum(self.tabSizeHint(i).width() for i in range(self.count()) if self.isTabVisible(i))
        return QSize(width, super().sizeHint().height())

    def set_basic(self, on: bool, hidden: Set[int], unused: Set[int]) -> None:
        """Basic mode: no numbers, and the unused layers greyed."""
        self._basic = on
        self.setDrawBase(not on)  # few tabs: no line running on beside them
        for i in range(min(self.count(), len(self._names))):
            if self.tabText(i) != self._text(i):
                self.setTabText(i, self._text(i))
            self.setTabVisible(i, not on or i not in hidden)
            self.setTabTextColor(i, QColor("gray") if on and i in unused else QColor())  # QColor(): the usual one
        self.updateGeometry()

    def _text(self, i: int) -> str:
        return (("⚠ " if i in self.stuck else "") + ("" if self._basic else f"{i} · ") + layer_short_name(i, self._names[i])
                + (" ●" if i in self._changed else ""))

    def set_changed(self, layers: Set[int]) -> None:
        """Mark the layers a preview changes with a dot."""
        self._changed = set(layers)
        for i in range(min(self.count(), len(self._names))):
            if self.tabText(i) != self._text(i):
                self.setTabText(i, self._text(i))

    def set_layers(self, names: Sequence[str], colors: Dict[int, QColor], current: int) -> None:
        self.blockSignals(True)
        self._names = list(names)
        while self.count() > len(names):
            self.removeTab(self.count() - 1)
        for i, full in enumerate(names):
            text = self._text(i)
            if i >= self.count():
                self.addTab(text)
            elif self.tabText(i) != text:
                self.setTabText(i, text)
            warn = f"\n⚠ You can get stuck here: {self.stuck[i]}." if i in self.stuck else ""
            self.setTabToolTip(i, plain(f"{full}{warn}\nDouble-click to rename; right-click to move, copy, save, "
                                        "load or clear"))
            if i in colors:
                self.setTabIcon(i, _swatch(colors[i]))
        if 0 <= current < self.count():
            self.setCurrentIndex(current)
        self.blockSignals(False)

    def build_menu(self, idx: int) -> QMenu:
        """The right-click menu for layer `idx` (also used by the tests)."""
        m = QMenu(self)
        m.addAction("Switch the trackball to this layer", lambda: self.activateRequested.emit(idx))
        m.addSeparator()
        m.addAction("Rename…", lambda: self.renameRequested.emit(idx))
        if self._basic:
            m.addAction("Restore this layer's defaults…", lambda: self.restoreRequested.emit(idx))
            clear = m.addAction("Clear layer", lambda: self.clearRequested.emit(idx))
            clear.setEnabled(idx != 0)
            return m
        copy = submenu(m, "Copy this layer to")
        for j in range(self.count()):
            if j != idx:
                act = QAction(self.tabText(j), copy)
                act.triggered.connect(lambda _c=False, t=j: self.copyRequested.emit(idx, t))
                copy.addAction(act)
        # the same exchange either way; two entries, so it's clear which one keeps both layers in use
        move, swap = submenu(m, "Move this layer to"), submenu(m, "Swap this layer with")
        for j in range(self.count()):
            if j != idx and j not in self.fixed:
                sub = move if j in self.empty else swap
                act = QAction(self.tabText(j), sub)
                act.triggered.connect(lambda _c=False, t=j: self.moveRequested.emit(idx, t))
                sub.addAction(act)
        for sub, what in ((move, "Move this layer"), (swap, "Swap this layer")):
            if idx in self.fixed:
                sub.setEnabled(False)
                sub.setTitle(f"{what} (not possible: the trackball starts on it)")
            elif not sub.actions():
                sub.setEnabled(False)
                sub.setTitle(f"{what} (no {'empty' if sub is move else 'other used'} layer)")
        m.addSeparator()
        m.addAction("Save layer to My Profiles…", lambda: self.saveRequested.emit(idx))
        m.addAction("Export layer to a file…", lambda: self.exportRequested.emit(idx))
        m.addAction("Load a layer into this one…", lambda: self.loadRequested.emit(idx))
        m.addAction("Convert for another system…", lambda: self.convertRequested.emit(idx))
        m.addSeparator()
        m.addAction("Restore this layer's defaults…", lambda: self.restoreRequested.emit(idx))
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
    menuRequested = pyqtSignal(int, int, QPoint)  # layer, col, global position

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
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)

    def _clicked(self, row: int, col: int) -> None:
        if row < self._button_rows:
            self.cellChosen.emit(col, row)
        else:
            self.extraChosen.emit(col, row - self._button_rows)

    def _menu(self, pos: QPoint) -> None:
        index = self.indexAt(pos)
        if index.isValid() and index.row() < self._button_rows:
            self.setCurrentIndex(index)
            self.menuRequested.emit(index.column(), index.row(), self.viewport().mapToGlobal(pos))

    def populate(
        self,
        button_names: Sequence[str],
        layer_names: Sequence[str],
        keymap: Sequence[Sequence[int]],
        label: Callable[[int], str],
        tooltip: Callable[[int, int], str],
        current: tuple,
        extra_rows: Sequence[Tuple[str, List[str], List[str]]] = (),
        below: Optional[Callable[[int, int], Tuple[int, int]]] = None,
    ) -> None:
        """below(layer, col) → (keycode, its layer) for a transparent button.
        label(keycode, layer) → one-line text; tooltip(layer, col) → rich text; current = (layer, col).
        extra_rows: (header, text per layer, tooltip per layer) shown below the buttons."""
        self.blockSignals(True)
        self._button_rows = len(button_names)
        self.setRowCount(len(button_names) + len(extra_rows))
        self.setColumnCount(len(layer_names))
        self.setVerticalHeaderLabels(list(button_names) + [r[0] for r in extra_rows])
        self.setHorizontalHeaderLabels([f"{i} · {layer_short_name(i, n)}" for i, n in enumerate(layer_names)])
        grey = faded(self.palette().text().color(), self.palette().base().color())
        grey_extra = faded(self.palette().text().color(), self.palette().alternateBase().color())
        for li in range(len(layer_names)):
            row = keymap[li] if li < len(keymap) else []
            for col in range(len(button_names)):
                kc = row[col] if col < len(row) else 0
                if kc == TRANSPARENT and li > 0:
                    it = QTableWidgetItem(INHERITED + (f" {label(*below(li, col))}" if below is not None else ""))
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
                if it.text().startswith(INHERITED):
                    it.setForeground(grey_extra)
                if li < len(tips):
                    it.setToolTip(tips[li])
                self.setItem(len(button_names) + k, li, it)
        layer, col = current
        if 0 <= col < self.rowCount() and 0 <= layer < self.columnCount():
            self.setCurrentCell(col, layer)
        self.blockSignals(False)


class LayerPickDialog(QDialog):
    """Choose layers for an export or an import. On import every layer has its own "Put it
    into" list (default: the same number)."""

    def __init__(self, parent, title: str, intro: str, layers: Sequence[Tuple[int, str, str]],
                 checked: Sequence[int], targets: Optional[Sequence[str]] = None, ok_text: str = "OK",
                 mapping: Optional[Dict[int, int]] = None, what: str = "Buttons",
                 formats: Sequence[Tuple[str, str]] = (), macros: str = "") -> None:
        """layers: (index, name, summary); targets: target layer names (import only);
        mapping: the targets to start with; what: heading of the summaries;
        formats: (label, key) to choose from (export only); "via" always holds every layer;
        macros: the label of the choice whether macros go into the file (export only)."""
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(760, 440)
        v = QVBoxLayout(self)
        lbl = QLabel(intro)
        lbl.setTextFormat(Qt.TextFormat.PlainText)
        lbl.setWordWrap(True)
        v.addWidget(lbl)
        self.tree = QTreeWidget()
        self.tree.setRootIsDecorated(False)
        self.tree.setHeaderLabels(["Layer"] + (["Put it into"] if targets is not None else []) + [what])
        self.targets: Dict[int, QComboBox] = {}
        self._items: Dict[int, QTreeWidgetItem] = {}
        for idx, name, summary in layers:
            it = QTreeWidgetItem(self.tree)
            it.setText(0, f"{idx} · {layer_short_name(idx, name)}")
            it.setCheckState(0, Qt.CheckState.Checked if idx in checked else Qt.CheckState.Unchecked)
            it.setText(self.tree.columnCount() - 1, summary)
            it.setToolTip(self.tree.columnCount() - 1, plain(summary))
            self._items[idx] = it
            if targets is not None:
                combo = QComboBox()
                for i, target in enumerate(targets):
                    combo.addItem(f"{i} · {layer_short_name(i, target)}", i)
                combo.setCurrentIndex(max(0, combo.findData((mapping or {}).get(idx, idx))))
                combo.currentIndexChanged.connect(lambda *_: self._update())
                self.targets[idx] = combo
                self.tree.setItemWidget(it, 1, combo)
        for c in range(self.tree.columnCount() - 1):
            self.tree.resizeColumnToContents(c)
        if targets is not None:
            self.tree.setColumnWidth(1, 190)
        v.addWidget(self.tree, stretch=1)
        row = QHBoxLayout()
        for text, on in (("All", True), ("None", False)):
            b = QPushButton(text)
            b.clicked.connect(lambda _c=False, on=on: self.check(self._items if on else ()))
            row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        self.cmb_format = QComboBox()
        for label, key in formats:
            self.cmb_format.addItem(label, key)
        if formats:
            frow = QHBoxLayout()
            frow.addWidget(QLabel("Format:"))
            frow.addWidget(self.cmb_format, stretch=1)
            v.addLayout(frow)
            self.cmb_format.currentIndexChanged.connect(lambda *_: self._update())
        self.chk_macros = QCheckBox("Include the macros")
        self.chk_macros.setChecked(True)
        self.chk_macros.setVisible(bool(macros))
        v.addWidget(self.chk_macros)
        self.lbl_macros = QLabel(macros)
        self.lbl_macros.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_macros.setWordWrap(True)
        self.lbl_macros.setVisible(bool(macros))
        v.addWidget(self.lbl_macros)
        self.lbl_note = QLabel("")
        self.lbl_note.setWordWrap(True)
        v.addWidget(self.lbl_note)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.ok_button = bb.button(QDialogButtonBox.StandardButton.Ok)
        self.ok_button.setText(ok_text)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self.tree.itemChanged.connect(lambda *_: self._update())
        self._update()

    def check(self, layers) -> None:
        """Tick exactly these layers."""
        for idx, it in self._items.items():
            it.setCheckState(0, Qt.CheckState.Checked if idx in layers else Qt.CheckState.Unchecked)

    def chosen(self) -> List[int]:
        return [i for i, it in self._items.items() if it.checkState(0) == Qt.CheckState.Checked]

    def format(self) -> Optional[str]:
        return self.cmb_format.currentData()

    def mapping(self) -> Dict[int, int]:
        """file layer → target layer."""
        return {i: int(self.targets[i].currentData()) if self.targets else i for i in self.chosen()}

    def _update(self) -> None:
        self.tree.setEnabled(self.format() != "via")
        chosen = self.chosen()
        for i, combo in self.targets.items():
            combo.setEnabled(i in chosen)
        used = list(self.mapping().values())
        twice = sorted({t for t in used if used.count(t) > 1})
        self.ok_button.setEnabled((bool(chosen) or self.format() == "via") and not twice)
        self.lbl_note.setText(f"⚠ Two layers can't go into the same one: layer {twice[0]}." if twice else "")
