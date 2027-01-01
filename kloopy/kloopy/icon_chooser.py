"""Choosing an action's icon for the gesture guide, from the Assign pane: Kloopy's own icons or an
installed program's, or a picture of the user's own. Stored as an id in action_icons.json (ring_icons), never a path.

The installed programs are read in the background and stay in this window: nothing about them is
logged or reported.
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional

from PyQt6.QtCore import QPoint, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from . import icon_words, ring_icons
from .fitting import fits_screen
from .plain_text import QMessageBox

ICON_SIDE = 32
PROGRAM_SIDE = 24
ROWS_AHEAD = 12  # programs below the ones in view whose icons are read, too
AUTOMATIC = ""  # the id for "no choice of my own"


def icon_from_image(image: Optional[QImage], tint: Optional[QColor] = None, side: int = ICON_SIDE) -> QIcon:
    """A QIcon for a list or a button; one-colour icons tinted (with the text colour)."""
    if image is None or image.isNull():
        return QIcon()
    pm = QPixmap.fromImage(image.scaled(side, side, Qt.AspectRatioMode.KeepAspectRatio,
                                        Qt.TransformationMode.SmoothTransformation))
    if tint is not None:
        p = QPainter(pm)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        p.fillRect(pm.rect(), tint)
        p.end()
    return QIcon(pm)


def guide_shows_icons(base_dir: Optional[Path] = None) -> bool:
    from .hud import SETTINGS_FILE, load_settings, settings_path

    path = (base_dir / SETTINGS_FILE) if base_dir is not None else settings_path()
    return load_settings(path).icons != "names"


class _Search(QLineEdit):
    """Enter or the down arrow goes to what was found, instead of closing the window."""

    to_results = pyqtSignal()

    def keyPressEvent(self, event) -> None:
        enter = event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.text().strip()
        if event.key() == Qt.Key.Key_Down or enter:
            self.to_results.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class IconChooser(QDialog):
    """Pick an icon; chosen_id after accept() ("" = automatic)."""

    def __init__(self, action: str, current: str = "", base_dir: Optional[Path] = None,
                 loader: Optional[ring_icons.IconLoader] = None, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Icon in the Gesture Guide")
        self.chosen_id = current
        self._base_dir = base_dir
        self._loader = loader or ring_icons.IconLoader(parent=self)
        lay = QVBoxLayout(self)
        title = QLabel(f"The icon for “{action}” in the on-screen gesture guide.")
        title.setTextFormat(Qt.TextFormat.PlainText)
        title.setWordWrap(True)
        lay.addWidget(title)
        self.lbl_off = QLabel("Icons are off in the gesture guide: switch them on under View › On-screen "
                              "Gesture Guide… › Show.")
        self.lbl_off.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_off.setWordWrap(True)
        self.lbl_off.setVisible(not guide_shows_icons(base_dir))
        lay.addWidget(self.lbl_off)

        self.ed_search = _Search()
        self.ed_search.setPlaceholderText("Search icons and programs, such as “arrow” or “sound”")
        self.ed_search.setAccessibleName("Search icons and programs")
        self.ed_search.setClearButtonEnabled(True)
        self.ed_search.textChanged.connect(self._filter_icons)
        self.ed_search.textChanged.connect(self._fill_programs)
        self.ed_search.to_results.connect(self._to_results)
        lay.addWidget(self.ed_search)

        self.list_kloopy = QListWidget()
        self.list_kloopy.setViewMode(QListWidget.ViewMode.IconMode)
        self.list_kloopy.setIconSize(QSize(ICON_SIDE, ICON_SIDE))
        self.list_kloopy.setGridSize(QSize(ICON_SIDE + 52, ICON_SIDE + 40))
        self.list_kloopy.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.list_kloopy.setMovement(QListWidget.Movement.Static)
        self.list_kloopy.setWordWrap(True)
        self.list_kloopy.setAccessibleName("Kloopy's icons")
        auto = QListWidgetItem("Automatic")
        auto.setData(Qt.ItemDataRole.UserRole, AUTOMATIC)
        auto.setToolTip("Kloopy's icon for a known action, the program's own for a macro that opens one; "
                        "else the name")
        self.list_kloopy.addItem(auto)
        tint = self.palette().text().color()
        for name in icon_words.in_order(ring_icons.shipped_names()):
            item = QListWidgetItem(icon_from_image(ring_icons.shipped_image(name, 64), tint), name.replace("-", " "))
            item.setData(Qt.ItemDataRole.UserRole, f"kloopy:{name}")
            self.list_kloopy.addItem(item)
        self.lbl_kloopy = QLabel("Kloopy's icons:")
        lay.addWidget(self.lbl_kloopy)
        lay.addWidget(self.list_kloopy, 4)

        lay.addWidget(QLabel("Or a program on this computer:"))
        self.list_programs = QListWidget()
        self.list_programs.setIconSize(QSize(PROGRAM_SIDE, PROGRAM_SIDE))
        self.list_programs.setAccessibleName("Programs on this computer")
        lay.addWidget(self.list_programs, 3)
        self.lbl_reading = QLabel("Reading the programs on this computer…")
        lay.addWidget(self.lbl_reading)

        own_row = QHBoxLayout()
        own_row.addWidget(QLabel("Or a picture of your own:"), 1)
        self.btn_add = QPushButton("Add Picture…")
        self.btn_add.setAutoDefault(False)
        self.btn_add.setToolTip("PNG, JPEG, ICO or SVG. Kloopy keeps a small copy; the file itself isn't needed any more.")
        self.btn_add.clicked.connect(self._add_picture)
        self.btn_delete = QPushButton("Delete Picture…")
        self.btn_delete.setAutoDefault(False)
        self.btn_delete.clicked.connect(self._delete_picture)
        own_row.addWidget(self.btn_add)
        own_row.addWidget(self.btn_delete)
        lay.addLayout(own_row)
        self.list_own = QListWidget()
        self.list_own.setViewMode(QListWidget.ViewMode.IconMode)
        self.list_own.setIconSize(QSize(ICON_SIDE, ICON_SIDE))
        self.list_own.setGridSize(QSize(ICON_SIDE + 16, ICON_SIDE + 12))
        self.list_own.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.list_own.setMovement(QListWidget.Movement.Static)
        self.list_own.setAccessibleName("Your own pictures")
        self.list_own.setMinimumHeight(ICON_SIDE + 20)
        lay.addWidget(self.list_own, 1)
        self.list_own.currentItemChanged.connect(lambda *_a: self._own_buttons())
        self._fill_own()

        for lst in (self.list_kloopy, self.list_programs, self.list_own):
            lst.itemClicked.connect(self._picked)
            lst.itemSelectionChanged.connect(lambda lst=lst: self._picked(lst.selectedItems()[0])  # arrow keys
                                             if lst.hasFocus() and lst.selectedItems() else None)
            lst.itemDoubleClicked.connect(lambda item: (self._picked(item), self.accept()))

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        self.resize(fits_screen(self, 560, 700))
        self._shown_programs: List[str] = []
        self._program_rows: Dict[str, QListWidgetItem] = {}
        blank = QPixmap(PROGRAM_SIDE, PROGRAM_SIDE)  # so that the name doesn't move when the icon comes
        blank.fill(Qt.GlobalColor.transparent)
        self._blank = QIcon(blank)
        self._view_timer = QTimer(self)
        self._view_timer.setSingleShot(True)
        self._view_timer.setInterval(30)
        self._view_timer.timeout.connect(self._want_in_view)
        bar = self.list_programs.verticalScrollBar()
        bar.valueChanged.connect(lambda _v: self._look_soon())
        bar.rangeChanged.connect(lambda _a, _b: self._look_soon())
        self._loader.programs_ready.connect(self._programs_ready)
        self._loader.icon_ready.connect(self._program_icon_ready)
        self._loader.refresh_programs()  # in the background
        self._programs_ready()
        self._select(current)

    def _programs_ready(self) -> None:
        programs = self._loader.installed()
        if programs is None:
            return
        self.lbl_reading.setVisible(False)
        self._fill_programs()

    def _look_soon(self) -> None:
        if not self._view_timer.isActive():  # not put off again and again while the list is being scrolled
            self._view_timer.start()

    def _want_in_view(self) -> None:
        """Read the icons of the programs in view and a few more; the others when they are scrolled to. With
        hundreds of programs, reading all would keep a Mac busy for long (issue 45)."""
        lst = self.list_programs
        if not lst.count() or not self.isVisible():
            return
        first = max(0, lst.indexAt(QPoint(4, 2)).row())
        last = lst.indexAt(QPoint(4, lst.viewport().height() - 2)).row()
        last = lst.count() - 1 if last < 0 else min(lst.count() - 1, last + ROWS_AHEAD)
        self._loader.want(lst.item(i).data(Qt.ItemDataRole.UserRole) for i in range(first, last + 1))

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._look_soon()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "_view_timer"):
            self._look_soon()

    def _program_icon_ready(self, icon_id: str) -> None:
        item = self._program_rows.get(icon_id)
        image = self._loader.image(icon_id) if item is not None else None
        if image is not None:
            item.setIcon(icon_from_image(image, side=PROGRAM_SIDE))

    def _filter_icons(self, text: str) -> None:
        found = 0
        for i in range(self.list_kloopy.count()):
            icon_id = self.list_kloopy.item(i).data(Qt.ItemDataRole.UserRole)
            name = icon_id[len("kloopy:"):]
            hit = icon_words.matches(name, text) if name else not text.strip()  # "Automatic": only without a search
            self.list_kloopy.setRowHidden(i, not hit)
            found += hit
        self.lbl_kloopy.setText("Kloopy's icons:" if found else "Kloopy's icons: none found")
        self.list_kloopy.doItemsLayout()
        self.list_kloopy.scrollToTop()

    def _to_results(self) -> None:
        for lst in (self.list_kloopy, self.list_programs):
            row = next((i for i in range(lst.count()) if not lst.isRowHidden(i)), None)
            if row is not None:
                lst.setCurrentRow(row)
                lst.setFocus()
                self._picked(lst.item(row))
                return

    def _fill_programs(self, *_args) -> None:
        programs = self._loader.installed() or []
        text = self.ed_search.text().strip().lower()
        shown = sorted((p for p in programs if p.ident and (not text or text in p.name.lower())),
                       key=lambda p: p.name.lower())
        current = [f"app:{p.ident}" for p in shown]
        if current == self._shown_programs and self.list_programs.count():
            return
        self._shown_programs = current
        self._program_rows = {}
        self.list_programs.clear()
        for p in shown:
            icon_id = f"app:{p.ident}"
            image = self._loader.image(icon_id)
            item = QListWidgetItem(self._blank if image is None else icon_from_image(image, side=PROGRAM_SIDE), p.name)
            item.setData(Qt.ItemDataRole.UserRole, icon_id)
            self.list_programs.addItem(item)
            self._program_rows[icon_id] = item
        self.list_programs.scrollToTop()  # what a search found first; the chosen one scrolls into view by itself
        self._select(self.chosen_id)
        self._look_soon()

    # -- the user's own pictures --

    def _fill_own(self) -> None:
        self.list_own.clear()
        for n, icon_id in enumerate(ring_icons.own_ids(self._base_dir), 1):
            item = QListWidgetItem(icon_from_image(ring_icons.own_image(icon_id, self._base_dir)), "")
            item.setData(Qt.ItemDataRole.UserRole, icon_id)
            item.setData(Qt.ItemDataRole.AccessibleTextRole, f"Your picture {n}")
            self.list_own.addItem(item)
        self.list_own.setVisible(self.list_own.count() > 0)
        self._own_buttons()

    def _own_buttons(self) -> None:
        self.btn_delete.setVisible(self.list_own.count() > 0)
        self.btn_delete.setEnabled(self.chosen_id.startswith("own:"))

    def _add_picture(self) -> None:
        path, _f = QFileDialog.getOpenFileName(self, "Add Picture", "", "Pictures (*.png *.jpg *.jpeg *.ico *.svg)")
        if not path:
            return
        try:
            icon_id = ring_icons.add_own(Path(path), self._base_dir)
        except ring_icons.PictureError as exc:
            QMessageBox.warning(self, "Picture Not Added", str(exc))
            return
        except OSError as exc:
            QMessageBox.warning(self, "Picture Not Added", f"The picture couldn't be read or saved: {exc.strerror or 'error'}.")
            return
        self._fill_own()
        self.choose(icon_id)

    def _delete_picture(self) -> None:
        icon_id = self.chosen_id
        if not icon_id.startswith("own:"):
            return
        used = ring_icons.uses(icon_id, self._base_dir)
        text = "Delete this picture from Kloopy?"
        if used:
            text += f"\n\nIt is in use in {used} place{'s' if used > 1 else ''}; the automatic icon comes back there."
        if QMessageBox.question(self, "Delete Picture", text) != QMessageBox.StandardButton.Yes:
            return
        try:
            ring_icons.delete_own(icon_id, self._base_dir)
        except OSError as exc:
            QMessageBox.warning(self, "Delete Picture", f"The picture couldn't be deleted: {exc.strerror or 'error'}.")
        self.chosen_id = AUTOMATIC
        self._fill_own()
        self._select(AUTOMATIC)

    def _select(self, icon_id: str) -> None:
        for lst in (self.list_kloopy, self.list_programs, self.list_own):
            for i in range(lst.count()):
                if lst.item(i).data(Qt.ItemDataRole.UserRole) == icon_id:
                    lst.setCurrentRow(i)
                    self._show_only(lst)
                    return

    def _picked(self, item: QListWidgetItem) -> None:
        self.chosen_id = item.data(Qt.ItemDataRole.UserRole) or AUTOMATIC
        self._show_only(item.listWidget())

    def _show_only(self, chosen: QListWidget) -> None:
        for lst in (self.list_kloopy, self.list_programs, self.list_own):
            if lst is not chosen:
                lst.clearSelection()
        self._own_buttons()

    def choose(self, icon_id: str) -> None:
        """For tests and keyboard users: pick by id."""
        self.chosen_id = icon_id
        self._select(icon_id)
