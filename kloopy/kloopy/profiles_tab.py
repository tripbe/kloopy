"""The Profiles tab: what you saved and the backups Kloopy made, with what is in each file.

The tab manages the files; saving, previewing and exporting go to the main window (signals).
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable, List, Optional

from PyQt6.QtCore import QFile, Qt, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QCheckBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QRadioButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .plain_text import QMessageBox, plain
from .basic_ui import heading, muted
from . import profile_library as lib
from .devices import MODELS_BY_ID
from .profiles import ProfileStore

NAME, DATE, CONTENTS, DEVICE = range(4)


def move_to_trash(path: Path) -> bool:
    done = QFile.moveToTrash(str(path))
    return bool(done[0] if isinstance(done, tuple) else done)


class ProfilesTab(QWidget):
    copyRequested = pyqtSignal()
    saveRequested = pyqtSignal()
    previewRequested = pyqtSignal(object)  # Path
    exportRequested = pyqtSignal(object)  # Path
    convertRequested = pyqtSignal(object)  # Path
    replaceRequested = pyqtSignal(object)  # Path: save what is on the trackball now under that name
    filesChanged = pyqtSignal()  # a saved profile was renamed, copied or removed
    statusMessage = pyqtSignal(str)

    def __init__(self, store_fn: Callable[[], ProfileStore], model_fn: Callable[[], object], parent=None) -> None:
        super().__init__(parent)
        self._store_fn, self._model_fn = store_fn, model_fn
        self._entries: dict = {}
        v = QVBoxLayout(self)

        self._expert = True
        self.lbl_title = heading("Profiles")
        self.lbl_note = muted("Kloopy makes a backup before every import, profile switch and firmware change.")
        v.addWidget(self.lbl_title)
        v.addWidget(self.lbl_note)
        top = QHBoxLayout()
        self.rb_profiles, self.rb_backups = QRadioButton("My profiles"), QRadioButton("Backups")
        self.rb_backups.setToolTip("Kloopy makes one before every import, profile switch and flash")
        group = QButtonGroup(self)
        for rb in (self.rb_profiles, self.rb_backups):
            group.addButton(rb)
            top.addWidget(rb)
        self.rb_profiles.setChecked(True)
        self.rb_backups.toggled.connect(lambda _on: self._view_changed())
        self.edt_search = QLineEdit()
        self.edt_search.setPlaceholderText("Search…")
        self.edt_search.setClearButtonEnabled(True)
        self.edt_search.textChanged.connect(lambda _t: self.refresh())
        top.addWidget(self.edt_search, stretch=100)
        self.chk_this_model = QCheckBox("Only for this trackball")
        self.chk_this_model.setChecked(True)
        self.chk_this_model.toggled.connect(lambda _on: self.refresh())
        top.addWidget(self.chk_this_model)
        top.addStretch(1)
        v.addLayout(top)

        self.tree = QTreeWidget()
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(True)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tree.setHeaderLabels(["Name", "Date", "Contents", "Trackball"])
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(NAME, QHeaderView.ResizeMode.Stretch)
        for c in (DATE, CONTENTS, DEVICE):
            self.tree.header().setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.setSortingEnabled(True)
        self.tree.sortByColumn(DATE, Qt.SortOrder.DescendingOrder)
        self.tree.itemActivated.connect(lambda _it, _c: self._preview())
        self.tree.itemSelectionChanged.connect(self._selection_changed)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._popup)
        v.addWidget(self.tree, stretch=1)

        self.lbl_info = QLabel()
        self.lbl_info.setWordWrap(True)
        self.lbl_info.setTextFormat(Qt.TextFormat.PlainText)
        v.addWidget(self.lbl_info)

        self.buttons = QHBoxLayout()
        self.btn_save = QPushButton("Save Current…")
        self.btn_save.setToolTip("Saves the whole trackball: button map, macros, settings and names")
        self.btn_save.clicked.connect(lambda: self.saveRequested.emit())
        self.btn_tidy = QPushButton("Tidy Up…")
        self.btn_tidy.setToolTip(f"Keeps the newest {lib.KEEP_BACKUPS} backups of each trackball; "
                                 "the older ones go to the trash (asks first)")
        self.btn_tidy.clicked.connect(self.tidy_up)
        self.btn_preview = QPushButton("Preview on My Trackball")
        self.btn_preview.setToolTip("Shows it in this window first; nothing is written until you put it there. "
                                    "The tray icon's Switch Profile writes at once.")
        self.btn_preview.clicked.connect(self._preview)
        self.btn_more = QPushButton("More")
        self.btn_more.clicked.connect(
            lambda: self._show_menu(self.btn_more.mapToGlobal(self.btn_more.rect().bottomLeft())))
        for b in (self.btn_save, self.btn_tidy, self.btn_preview, self.btn_more):
            self.buttons.addWidget(b)
        v.addLayout(self.buttons)
        self.btn_copy = QPushButton("Copy to Another Trackball…")
        self.btn_copy.setToolTip("Copies buttons, gestures, macros and settings to a second trackball of the same model")
        self.btn_copy.clicked.connect(lambda: self.copyRequested.emit())
        self.btn_copy.hide()  # the main window shows it when there is one
        v.addWidget(self.btn_copy, alignment=Qt.AlignmentFlag.AlignLeft)
        self.menu: Optional[QMenu] = None
        self._view_changed()

    def set_expert(self, on: bool) -> None:
        self._expert = on
        for w in (self.edt_search, self.chk_this_model):
            w.setVisible(on)
        for w in (self.lbl_title, self.lbl_note):
            w.setVisible(not on)
        if not on:  # hidden filters must not hide anything
            self.edt_search.clear()
            self.chk_this_model.setChecked(True)
        self.btn_preview.setText("Preview on My Trackball" if on else "Preview")
        self._view_changed()

    # ---- the list ---------------------------------------------------------
    @property
    def backups(self) -> bool:
        return self.rb_backups.isChecked()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.refresh()  # imports and flashes make backups in the meantime

    def _view_changed(self) -> None:
        self.btn_save.setVisible(not self.backups)
        self.btn_tidy.setVisible(self.backups and self._expert)
        self.tree.setHeaderLabels(["Made" if self.backups else "Name", "Date", "Contents", "Trackball"])
        self.refresh()

    def refresh(self, select: Optional[Path] = None) -> None:
        keep = select or self.selected_path()
        model = self._model_fn()
        only = self.chk_this_model.isChecked()
        words = self.edt_search.text().lower().split()
        self._entries, hidden = {}, 0
        self.tree.blockSignals(True)
        self.tree.setSortingEnabled(False)
        self.tree.clear()
        for e in lib.entries(self._store_fn(), self.backups):
            text = f"{e.name} {e.when} {e.contents} {e.notes} {e.trackball}".lower()
            if not all(w in text for w in words):
                continue
            if only and e.device != model.model_id:
                hidden += 1
                continue
            device = MODELS_BY_ID[e.device].short_name if e.device in MODELS_BY_ID else e.device
            if e.trackball:
                device = f"{e.trackball} ({device.removeprefix('Ploopy ')})"
            it = QTreeWidgetItem([e.name, e.when, e.contents, device])
            it.setData(NAME, Qt.ItemDataRole.UserRole, str(e.path))
            it.setToolTip(NAME, plain(f"{e.name}\n{e.path}" + (f"\n\n{e.notes}" if e.notes else "")))
            it.setToolTip(CONTENTS, plain(e.contents))
            self._entries[str(e.path)] = e
            self.tree.addTopLevelItem(it)
        self.tree.setColumnHidden(DEVICE, only and not any(e.trackball for e in self._entries.values()))
        self.tree.setSortingEnabled(True)
        self.tree.blockSignals(False)
        self._hidden = hidden
        self._unreadable = lib.unreadable(self._store_fn(), self.backups)
        self.select(keep)
        self._selection_changed()

    def select(self, path: Optional[Path]) -> bool:
        for i in range(self.tree.topLevelItemCount()):
            it = self.tree.topLevelItem(i)
            if path is not None and it.data(NAME, Qt.ItemDataRole.UserRole) == str(path):
                self.tree.setCurrentItem(it)
                return True
        return False

    def selected_path(self) -> Optional[Path]:
        items = self.tree.selectedItems()
        return Path(items[0].data(NAME, Qt.ItemDataRole.UserRole)) if items else None

    def selected(self) -> Optional[lib.Entry]:
        path = self.selected_path()
        return self._entries.get(str(path)) if path is not None else None

    def names(self) -> List[str]:
        return [self.tree.topLevelItem(i).text(NAME) for i in range(self.tree.topLevelItemCount())]

    def _selection_changed(self) -> None:
        e = self.selected()
        self.btn_preview.setEnabled(e is not None)
        self.btn_more.setEnabled(e is not None)
        n = self.tree.topLevelItemCount()
        what = "backup" if self.backups else "profile"
        if e is not None and e.notes:
            text = f"Notes: {e.notes}"
        elif n:
            text = f"{n} {what}{'' if n == 1 else 's'}. Double-click one to see it in the picture."
        elif self.edt_search.text().strip():
            text = "Nothing found."
        else:
            text = ("No backups yet. Kloopy makes one before every import, profile switch and flash."
                    if self.backups else "No profiles yet. \"Save Current…\" keeps the trackball as it is now.")
        if self._unreadable:
            k = len(self._unreadable)
            names = ", ".join(self._unreadable[:3]) + ("…" if k > 3 else "")
            text += f" {k} file{'' if k == 1 else 's'} can't be read: {names}."
        if self._hidden:
            text += f" ({self._hidden} for other trackballs hidden)"
        self.lbl_info.setText(text)

    # ---- actions ----------------------------------------------------------
    def _preview(self) -> None:
        path = self.selected_path()
        if path is not None:
            self.previewRequested.emit(path)

    def build_menu(self) -> QMenu:
        m = QMenu(self)
        m.addAction("Preview on my trackball", self._preview)
        m.addAction("Convert for another system…", lambda: self.convertRequested.emit(self.selected_path()))
        m.addSeparator()
        if self.backups:
            m.addAction("Keep as a profile…", lambda: self._copy("Keep as a profile"))
        else:
            if self._can_replace(self.selected()):
                m.addAction("Replace with current…", self._replace)
            m.addAction("Rename…", self._rename)
            m.addAction("Duplicate…", lambda: self._copy("Duplicate"))
            if self._expert:
                m.addAction("Notes…", self._notes)
        if not self._expert:
            m.addSeparator()
            m.addAction("Move to trash…", self._delete)
            return m
        m.addAction("Export…", lambda: self.exportRequested.emit(self.selected_path()))
        m.addAction("Open folder", lambda: QDesktopServices.openUrl(
            QUrl.fromLocalFile(str(self.selected_path().parent))))
        m.addSeparator()
        m.addAction("Move to trash…", self._delete)
        return m

    def _show_menu(self, pos) -> None:
        if self.selected() is None:
            return
        if self.menu is not None:
            self.menu.deleteLater()
        self.menu = self.build_menu()
        self.menu.popup(pos)

    def _popup(self, pos) -> None:
        if self.tree.itemAt(pos) is not None:
            self._show_menu(self.tree.viewport().mapToGlobal(pos))

    def _changed(self, path: Optional[Path], message: str) -> None:
        self.refresh(select=path)
        self.filesChanged.emit()
        self.statusMessage.emit(message)

    def _ask_name(self, title: str, name: str, work: Callable[[str], Path]) -> Optional[Path]:
        """Ask until the name is free (or the user gives up)."""
        label = "Name:"
        while True:
            name, ok = QInputDialog.getText(self, title, plain(label), text=name)
            if not ok:
                return None
            try:
                return work(name)
            except (FileExistsError, ValueError) as exc:
                label = f"{exc}\nName:"
            except OSError as exc:
                QMessageBox.warning(self, title, str(exc))
                return None

    def _can_replace(self, e: Optional[lib.Entry]) -> bool:
        """Not a file with single layers: the whole trackball isn't the same thing."""
        return e is not None and e.device == self._model_fn().model_id and not e.contents.startswith("Layer")

    def _replace(self) -> None:
        e = self.selected()
        if not self._can_replace(e) or QMessageBox.question(
                self, "Replace with Current",
                f"Replace what is saved in '{e.name}' ({e.when}) with the trackball as it is now?\n\n"
                "The name and the notes stay. What the profile held until now is gone.",
        ) != QMessageBox.StandardButton.Yes:
            return
        self.replaceRequested.emit(e.path)

    def _rename(self) -> None:
        e = self.selected()
        if e is None:
            return
        new = self._ask_name("Rename Profile", e.name, lambda n: lib.rename(self._store_fn(), e.path, n))
        if new is not None:
            self._changed(new, f"Renamed '{e.name}' to '{new.stem}'")

    def _copy(self, title: str) -> None:
        e = self.selected()
        if e is None:
            return
        store = self._store_fn()
        start = f"{e.when[:10]} {e.name}" if self.backups else lib.free_name(store, e.name)
        new = self._ask_name(title, start, lambda n: lib.copy_to_profiles(store, e.path, n))
        if new is not None:
            self.rb_profiles.setChecked(True)
            self._changed(new, f"Saved as '{new.stem}' in My profiles")

    def _notes(self) -> None:
        e = self.selected()
        if e is None:
            return
        text, ok = QInputDialog.getMultiLineText(self, "Notes", plain(f"Notes for '{e.name}':"), e.notes)
        if not ok:
            return
        try:
            lib.set_notes(e.path, text)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Notes", str(exc))
            return
        self._changed(e.path, f"Saved the notes of '{e.name}'")

    def _trash(self, items: List[lib.Entry]) -> int:
        """Moves the files to the trash; without one, deletes them only after asking again."""
        failed = [e for e in items if not move_to_trash(e.path)]
        left = [e for e in failed if e.path.exists()]
        if left and QMessageBox.question(
                self, "No Trash", f"{len(left)} file(s) couldn't be moved to the trash. Delete for good?"
        ) == QMessageBox.StandardButton.Yes:
            for e in left:
                try:
                    e.path.unlink(missing_ok=True)
                except OSError as exc:
                    QMessageBox.warning(self, "Delete", str(exc))
                    break
        return sum(not e.path.exists() for e in items)

    def _delete(self) -> None:
        e = self.selected()
        if e is None or QMessageBox.question(
                self, "Move to Trash", f"Move '{e.name}' ({e.when}) to the trash?") != QMessageBox.StandardButton.Yes:
            return
        if self._trash([e]):
            self._changed(None, f"Removed '{e.name}'")

    def tidy_up(self) -> None:
        old = lib.old_backups(self._store_fn())
        if not old:
            QMessageBox.information(self, "Tidy Up", f"Nothing to do: no trackball has more than "
                                                     f"{lib.KEEP_BACKUPS} backups.")
            return
        if QMessageBox.question(
                self, "Tidy Up",
                f"Move the {len(old)} oldest backup(s) to the trash?\n\nThe newest {lib.KEEP_BACKUPS} of each "
                f"trackball stay. The removed ones are from {old[-1].when[:10]} to {old[0].when[:10]}."
        ) != QMessageBox.StandardButton.Yes:
            return
        n = self._trash(old)
        self._changed(None, f"Removed {n} old backup(s)")
