"""The Firmware page's list of all firmware on this computer (firmware_list.py), and what can be done with it.

Nothing here writes to a trackball: "Flash…" opens the firmware window at its check step.
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional

from PyQt6.QtCore import QPoint, Qt, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QSizePolicy,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import file_dialogs, firmware_log
from . import firmware_list as fl
from . import firmware_manager as fm
from .basic_ui import MAIN_STYLE, muted, short_file_name
from .devices import DeviceModel
from .plain_text import QMessageBox, plain

FILTERS = (("All", ""), ("Ready-made", fl.READY), ("My builds", fl.BUILD), ("Files", fl.FILE), ("Backups", fl.BACKUP))
ROW_KEY = Qt.ItemDataRole.UserRole


class FirmwareTable(QTreeWidget):
    """One row for each firmware: name, when it was built, where it is from, marks."""

    MIN_ROWS, MAX_ROWS = 3, 10

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setAccessibleName("Firmware on this computer")
        self.setHeaderLabels(["Name", "Built", "From", ""])
        self.setRootIsDecorated(False)
        self.setUniformRowHeights(True)
        self.setAllColumnsShowFocus(True)
        self.setAlternatingRowColors(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        head = self.header()
        head.setStretchLastSection(False)
        head.setSectionsMovable(False)
        head.setMinimumSectionSize(40)
        head.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for i in (1, 2, 3):
            head.setSectionResizeMode(i, QHeaderView.ResizeMode.ResizeToContents)
        self._rows: Dict[str, fl.Row] = {}

    def show_rows(self, rows: List[fl.Row], select: str = "") -> None:
        self.blockSignals(True)
        self.clear()
        self._rows = {r.key: r for r in rows}
        for r in rows:
            item = QTreeWidgetItem([short_file_name(r.title), r.built or "unknown", r.where, ", ".join(r.marks)])
            item.setData(0, ROW_KEY, r.key)
            item.setToolTip(0, plain(r.title))
            if fl.ON in r.marks:
                font = item.font(0)
                font.setBold(True)
                for i in range(4):
                    item.setFont(i, font)
            self.addTopLevelItem(item)
        self.blockSignals(False)
        shown = max(self.MIN_ROWS, min(self.MAX_ROWS, len(rows)))
        height = self.sizeHintForRow(0) if rows else self.fontMetrics().height() + 6
        self.setFixedHeight(self.header().sizeHint().height() + shown * height + 2 * self.frameWidth() + 2)
        self.select(select if select in self._rows else next(iter(self._rows), ""))

    def select(self, key: str) -> None:
        for i in range(self.topLevelItemCount()):
            item = self.topLevelItem(i)
            if item.data(0, ROW_KEY) == key:
                self.setCurrentItem(item)
                self.scrollToItem(item)
        self.itemSelectionChanged.emit()

    def row(self) -> Optional[fl.Row]:
        item = self.currentItem()
        return self._rows.get(item.data(0, ROW_KEY)) if item is not None else None


class FirmwareCard(QGroupBox):
    flashRequested = pyqtSignal(object)  # firmware_list.Row
    addRequested = pyqtSignal()
    buildRequested = pyqtSignal()
    changed = pyqtSignal()  # the library

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__("Firmware on this computer", parent)
        self._model: Optional[DeviceModel] = None
        self._found: List[fl.Row] = []
        self._runs: Optional[tuple] = None
        self._expert = True
        v = QVBoxLayout(self)
        self.filter_row = QWidget()
        f = QHBoxLayout(self.filter_row)
        f.setContentsMargins(0, 0, 0, 0)
        f.addWidget(QLabel("Show:"))
        self.cmb_filter = QComboBox()
        for title, kind in FILTERS:
            self.cmb_filter.addItem(title, kind)
        self.cmb_filter.currentIndexChanged.connect(lambda _i: self._show())
        f.addWidget(self.cmb_filter)
        f.addStretch(1)
        v.addWidget(self.filter_row)
        self.table = FirmwareTable()
        self.table.itemSelectionChanged.connect(self._show_selected)
        self.table.itemDoubleClicked.connect(lambda *_: self._flash())
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_menu)
        v.addWidget(self.table)
        self.lbl_about = QLabel()
        self.lbl_note = QLabel()
        self.lbl_details = muted("")
        for lbl in (self.lbl_about, self.lbl_note, self.lbl_details):
            lbl.setTextFormat(Qt.TextFormat.PlainText)
            lbl.setWordWrap(True)
            v.addWidget(lbl)
        self.lbl_details.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        row = QHBoxLayout()
        self.btn_flash = QPushButton("Flash…")
        self.btn_flash.setStyleSheet(MAIN_STYLE)
        self.btn_flash.clicked.connect(self._flash)
        self.btn_more = QPushButton("More")
        self.menu = QMenu(self.btn_more)
        self.menu.aboutToShow.connect(lambda: self._fill(self.menu))
        self.btn_more.setMenu(self.menu)
        self.btn_add = QPushButton("Add File…")
        self.btn_add.setToolTip("Keep a copy of a .uf2 file here, without flashing it. Dropping the file on Kloopy's "
                                "window does the same")
        self.btn_add.clicked.connect(self.addRequested.emit)
        self.btn_build = QPushButton("Build New…")
        self.btn_build.setToolTip("Choose build options, a recipe and how to build, or go back to Ploopy's own firmware")
        self.btn_build.clicked.connect(self.buildRequested.emit)
        for b in (self.btn_flash, self.btn_more):
            row.addWidget(b)
        row.addStretch(1)
        for b in (self.btn_add, self.btn_build):
            row.addWidget(b)
        v.addLayout(row)
        v.addWidget(muted("Before flashing, Kloopy shows what would change and backs up your buttons, macros and "
                          "settings. Nothing happens before you confirm."))

    # ---- what is shown ----
    def load(self, model: Optional[DeviceModel], installed: firmware_log.Installed, tel) -> List[fl.Row]:
        """The rows, also for "Update…" and "Go Back"."""
        runs = (model.model_id if model is not None else "", installed, firmware_log.reported(tel))
        key = self.selected_key() if runs == self._runs else ""  # other firmware by now: select that
        self._model, self._runs = model, runs
        self._found = fl.rows(model, installed, tel) if model is not None else []
        if not key:
            recipe = firmware_log.reported(tel)[0]
            first = next((r for r in self._found if fl.ON in r.marks), None) or next(
                (r for r in self._found if recipe and r.recipe_id == recipe), None)
            key = first.key if first is not None else ""
        self._show(key)
        self.setVisible(model is not None)
        return self._found

    def set_expert(self, on: bool) -> None:
        self._expert = on
        self.filter_row.setVisible(on)
        self.btn_build.setVisible(on)
        if not on:
            self.cmb_filter.setCurrentIndex(0)
        self._show_selected()

    def _show(self, key: str = "") -> None:
        kind = self.cmb_filter.currentData()
        self.table.show_rows([r for r in self._found if not kind or r.kind == kind], key or self.selected_key())
        self._show_selected()

    def select(self, key: str) -> None:
        self.cmb_filter.setCurrentIndex(0)
        self.table.select(key)

    def selected(self) -> Optional[fl.Row]:
        return self.table.row()

    def selected_key(self) -> str:
        row = self.selected()
        return row.key if row is not None else ""

    def _show_selected(self) -> None:
        row = self.selected()
        self.btn_flash.setEnabled(row is not None)
        self.btn_more.setEnabled(row is not None)
        self.btn_more.setVisible(self._expert or any(r.entry is not None for r in self._found))
        if row is None:
            texts = ("Nothing here yet." if self._model is not None else "", "", "")
        else:
            note = row.entry.note if row.entry is not None else ""
            texts = (row.about, f"Note: {note}" if note else "", self._details(row) if self._expert else "")
        for lbl, text in zip((self.lbl_about, self.lbl_note, self.lbl_details), texts):
            lbl.setText(text)
            lbl.setVisible(bool(text))

    @staticmethod
    def _details(row: fl.Row) -> str:
        out = [short_file_name(row.entry.name if row.entry is not None else row.uf2.name)]
        if row.recipe_id:
            out.append(f"recipe {row.recipe_id:08x}")
        if row.entry is not None and row.entry.meta.get("git_commit"):
            out.append(f"commit {row.entry.meta['git_commit']}")
        if row.sha256:
            out.append(f"SHA-256 {row.sha256[:16]}…")
        if row.entry is not None and row.entry.flashed_at:
            out.append(f"last flashed {row.entry.flashed_at[-1]}")
        return " · ".join(out)

    # ---- what can be done ----
    def _show_menu(self, pos: QPoint) -> None:
        if self.table.itemAt(pos) is None:
            return
        menu = QMenu(self)
        menu.addAction("Flash…", self._flash)
        self._fill(menu, clear=False)
        menu.exec(self.table.viewport().mapToGlobal(pos))
        menu.deleteLater()

    def _fill(self, menu: QMenu, clear: bool = True) -> None:
        if clear:
            menu.clear()
        row = self.selected()
        if row is None:
            return
        kept = row.entry is not None
        if kept:
            menu.addAction("Rename…", self._rename)
            pin = menu.addAction("Pin: Never Tidy Away", self._pin)
            pin.setCheckable(True)
            pin.setChecked(row.entry.pinned)
            if self._expert:
                menu.addAction("Note…", self._note)
        if self._expert:
            menu.addAction("Export…", self._export)
            menu.addAction("Show in Folder", self._folder)
        if kept:
            menu.addSeparator()
            menu.addAction("Delete…", self._delete)
        if menu.isEmpty():  # basic mode, ready-made
            menu.addAction("Comes with Kloopy, so it stays as it is").setEnabled(False)

    def _flash(self) -> None:
        if self.selected() is not None:
            self.flashRequested.emit(self.selected())

    def _update(self, entry: fm.LibraryEntry, **values) -> None:
        try:
            fm.update_entry(entry, **values)
        except OSError as exc:
            QMessageBox.warning(self, "Not Changed", f"That could not be saved: {exc}")
        self.changed.emit()

    def _rename(self) -> None:
        e = self.selected().entry
        text, ok = QInputDialog.getText(self, "Rename", "Name in this list (empty: its own name again):",
                                        QLineEdit.EchoMode.Normal, e.title)
        if ok and text.strip() != e.title:
            self._update(e, title=text.strip()[:80])

    def _note(self) -> None:
        e = self.selected().entry
        text, ok = QInputDialog.getMultiLineText(self, "Note", "Only for you, on this computer:", e.note)
        if ok:
            self._update(e, note=text.strip()[:2000])

    def _pin(self) -> None:
        e = self.selected().entry
        self._update(e, pinned=not e.pinned)

    def _folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.selected().uf2.parent)))

    def _export(self) -> None:
        row = self.selected()
        name = row.entry.name if row.entry is not None else row.uf2.name
        fn, _ = file_dialogs.save_file(self, "firmware", "Export Firmware",
                                       name if name.lower().endswith(".uf2") else f"{name}.uf2", "UF2 firmware (*.uf2)")
        if not fn:
            return
        target = Path(fn if fn.lower().endswith(".uf2") else f"{fn}.uf2")
        try:
            data = row.uf2.read_bytes()
            target.write_bytes(data)
            if target.read_bytes() != data:
                raise OSError("the file differs from the original")
        except OSError as exc:
            QMessageBox.warning(self, "Export Failed", f"{target.name} could not be written: {exc}")
            return
        if row.kind == fl.BACKUP:
            QMessageBox.information(self, "Exported", "This backup also holds your macros. Check what they type before you "
                                    "give the file to anyone.")

    def _delete(self) -> None:
        row = self.selected()
        text = f"Delete this firmware from this computer?\n\n{row.title}, {row.where}, built {row.built or 'at an unknown time'}"
        if row.kind == fl.BACKUP:
            text += "\n\nThis backup can't be made again once the trackball has changed."
        elif fl.ON in row.marks:
            text += "\n\nThe trackball goes on running it, but you can't flash it again from here."
        if row.entry.pinned:
            text += "\n\nYou pinned it."
        ans = QMessageBox.question(
            self, "Delete Firmware", text, QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        if ans == QMessageBox.StandardButton.Yes:
            try:
                fm.delete_from_library(row.entry)
            except OSError as exc:
                QMessageBox.warning(self, "Not Deleted", str(exc))
            self.changed.emit()
