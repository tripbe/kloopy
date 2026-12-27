"""Presets & profiles from GitHub (or a local file): list, preview, then add or import.

Nothing is written to the trackball here: presets go to the settings folder (menus
"From GitHub"), and a profile is handed to the main window's import, which asks first.
"""

from __future__ import annotations

import html
import threading
from dataclasses import dataclass
import json
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from PyQt6.QtCore import QObject, Qt, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSplitter,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from .plain_text import QMessageBox, plain
from .platform_support import make_private
from . import collection, file_dialogs, profile_library
from . import github_files as gh
from . import macro_presets as mp
from .devices import MODELS_BY_ID
from .preset_preview import KIND_PRESETS, KIND_PROFILE, Preview, PreviewContext, preview
from .profiles import ProfileStore


COLLECTION, MY_PROFILES, BACKUPS, GITHUB = "collection", "profiles", "backups", "github"


@dataclass
class Row:
    """One line of the list, and how to get its file (runs in the background)."""

    label: str
    heading: str
    tooltip: str
    load: Callable[[], Tuple[str, bytes]]


def read_capped(p: Path) -> bytes:
    if p.stat().st_size > gh.MAX_FILE_BYTES:
        raise gh.GitHubError(f"{p.name} is larger than {gh.MAX_FILE_BYTES // 1024} KB.")
    return p.read_bytes()


class _Relay(QObject):
    """Carries results from the worker thread back to the GUI thread."""

    done = pyqtSignal(object, object)  # callback, result-or-exception


class GitHubFilesDialog(QDialog):
    presetsChanged = pyqtSignal()  # a preset file was added or removed
    importProfile = pyqtSignal(str, bytes)  # file name, contents: main window imports (asks first)
    profileAdded = pyqtSignal(object)  # Path: a layout was added to the saved profiles
    applyPresets = pyqtSignal(object)  # UserPresetFile: main window fills empty slots (asks first)

    def __init__(self, context_fn: Callable[[], PreviewContext], source: str = gh.DEFAULT_SOURCE,
                 parent: Optional[QWidget] = None, store: Optional[ProfileStore] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Import Presets & Layouts")
        self.resize(980, 640)
        self._context_fn = context_fn
        self._store = store
        self._items: List[collection.Item] = []  # the Kloopy collection
        self._files: List[gh.RemoteFile] = []  # the GitHub folder
        self._rows: List[Row] = []  # what the list shows
        self._load_token = 0
        self._current: Optional[Preview] = None
        self._current_name = ""
        self._current_data = b""
        self._relay = _Relay()
        self._relay.done.connect(lambda cb, res: cb(res))

        v = QVBoxLayout(self)
        tabs = QTabWidget()
        v.addWidget(tabs, stretch=1)

        # ---- Browse ----
        browse = QWidget()
        bv = QVBoxLayout(browse)
        row = QHBoxLayout()
        row.addWidget(QLabel("Show:"))
        self.cmb_source = QComboBox()
        for label, key in (("Kloopy collection", COLLECTION), ("My profiles", MY_PROFILES),
                           ("Backups", BACKUPS), ("GitHub folder…", GITHUB)):
            if key in (MY_PROFILES, BACKUPS) and store is None:
                continue
            self.cmb_source.addItem(label, key)
        self.cmb_source.currentIndexChanged.connect(lambda _i: self._source_changed())
        row.addWidget(self.cmb_source)
        self.cmb_system = QComboBox()
        for key in collection.SYSTEMS:
            self.cmb_system.addItem(f"for {collection.SYSTEM_LABELS[key]}", key)
        self.cmb_system.addItem("for all systems", None)
        self.cmb_system.setCurrentIndex(max(0, self.cmb_system.findData(context_fn().system)))
        self.cmb_system.currentIndexChanged.connect(lambda _i: self._show_files())
        row.addWidget(self.cmb_system)
        self.edt_search = QLineEdit()
        self.edt_search.setPlaceholderText("Search…")
        self.edt_search.setClearButtonEnabled(True)
        self.edt_search.textChanged.connect(lambda _t: self._show_files())
        row.addWidget(self.edt_search, stretch=1)
        btn_local = QPushButton("Open File…")
        btn_local.setToolTip("A JSON file on this computer (presets, Kloopy layout or VIA .layout.json)")
        btn_local.clicked.connect(self._open_local)
        row.addWidget(btn_local)
        bv.addLayout(row)

        self.github_row = QWidget()
        gr = QHBoxLayout(self.github_row)
        gr.setContentsMargins(0, 0, 0, 0)
        gr.addWidget(QLabel("Folder:"))
        self.edt_source = QLineEdit(source)
        self.edt_source.setToolTip("owner/repo, optionally @branch and :folder, e.g. " + gh.DEFAULT_SOURCE)
        self.edt_source.returnPressed.connect(self.fetch)
        gr.addWidget(self.edt_source, stretch=1)
        self.btn_fetch = QPushButton("Fetch")
        self.btn_fetch.clicked.connect(self.fetch)
        gr.addWidget(self.btn_fetch)
        btn_web = QPushButton("Open on GitHub")
        btn_web.clicked.connect(self._open_web)
        gr.addWidget(btn_web)
        bv.addWidget(self.github_row)

        split = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        self.chk_this_model = QCheckBox("Only for this trackball")
        self.chk_this_model.setChecked(True)
        self.chk_this_model.toggled.connect(lambda _on: self._show_files())
        lv.addWidget(self.chk_this_model)
        self.lst_files = QListWidget()
        # selection, not just the current row: also reacts to keyboard and accessibility selection
        self.lst_files.itemActivated.connect(lambda _it: self._open_row())
        self.lst_files.itemSelectionChanged.connect(
            lambda: self._file_selected(self.lst_files.selectedItems()[0].data(Qt.ItemDataRole.UserRole))
            if self.lst_files.selectedItems() else None)
        lv.addWidget(self.lst_files)
        split.addWidget(left)
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        self.preview_view = QTextBrowser()
        self.preview_view.setOpenExternalLinks(False)
        rv.addWidget(self.preview_view, stretch=1)
        self.lbl_warn = QLabel()
        self.lbl_warn.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_warn.setWordWrap(True)
        self.lbl_warn.setStyleSheet("color: #e5a50a;")
        rv.addWidget(self.lbl_warn)
        split.addWidget(right)
        split.setSizes([260, 720])
        bv.addWidget(split, stretch=1)

        act_row = QHBoxLayout()
        self.lbl_status = QLabel()
        self.lbl_status.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_status.setWordWrap(True)
        act_row.addWidget(self.lbl_status, stretch=1)
        self.btn_apply = QPushButton("Apply to Trackball…")
        self.btn_apply.setToolTip("Puts this file's presets for this computer (its demo set if it has "
                                  "one) into the empty macro and tap/hold slots and saves them (asks first)")
        self.btn_apply.clicked.connect(self._apply_presets)
        act_row.addWidget(self.btn_apply)
        self.btn_add = QPushButton("Add to My Presets")
        self.btn_add.setToolTip("Keeps the file in the settings folder; its presets appear under "
                                "\"My Presets\" in the Macros and Tap / Hold preset menus")
        self.btn_add.clicked.connect(self._add_presets)
        act_row.addWidget(self.btn_add)
        self.btn_add_profile = QPushButton("Add to My Profiles…")
        self.btn_add_profile.setToolTip("Keeps the layout on the Profiles page, for later. "
                                        "Nothing changes on the trackball.")
        self.btn_add_profile.clicked.connect(self._add_profile)
        act_row.addWidget(self.btn_add_profile)
        self.btn_import = QPushButton("Preview on My Trackball")
        self.btn_import.setToolTip("Shows the layout in the main window, on a copy of your "
                                   "trackball. Nothing is written until you put it there.")
        self.btn_import.clicked.connect(self._import_profile)
        act_row.addWidget(self.btn_import)
        bv.addLayout(act_row)
        tabs.addTab(browse, "Browse")

        # ---- My presets ----
        mine = QWidget()
        mv = QVBoxLayout(mine)
        mv.addWidget(QLabel("Preset files you added. They show under \"My Presets\" in the Macros and "
                            "Tap / Hold preset menus."))
        self.lst_mine = QListWidget()
        mv.addWidget(self.lst_mine, stretch=1)
        mrow = QHBoxLayout()
        mrow.addStretch(1)
        btn_folder = QPushButton("Open Folder")
        btn_folder.clicked.connect(self._open_folder)
        mrow.addWidget(btn_folder)
        btn_remove = QPushButton("Remove")
        btn_remove.clicked.connect(self._remove_mine)
        mrow.addWidget(btn_remove)
        mv.addLayout(mrow)
        tabs.addTab(mine, "My Presets")

        bottom = QHBoxLayout()
        bottom.addStretch(1)
        btn_close = QPushButton("Close")
        btn_close.clicked.connect(self.accept)
        bottom.addWidget(btn_close)
        v.addLayout(bottom)

        self._refresh_mine()
        self._load_collection()

    # ---- background work ----
    def _run(self, work: Callable[[], object], callback: Callable[[object], None]) -> None:
        def target():
            try:
                res = work()
            except Exception as exc:  # delivered to the callback, shown there
                res = exc
            self._relay.done.emit(callback, res)

        threading.Thread(target=target, daemon=True).start()

    # ---- browse ----
    @property
    def _source(self) -> str:
        return self.cmb_source.currentData()

    def _source_changed(self) -> None:
        self.github_row.setVisible(self._source == GITHUB)
        self.cmb_system.setVisible(self._source == COLLECTION)
        self._set_preview(None)
        self._show_files()
        if self._source == GITHUB and not self._files:
            self.fetch()

    def _load_collection(self) -> None:
        """The list that came with Kloopy at once; the installed app then asks GitHub for a newer one."""
        self._items = collection.bundled()
        self._source_changed()
        if collection.local_root() is None:
            self._run(collection.newest, self._newer_collection)

    def _newer_collection(self, res) -> None:
        if isinstance(res, Exception):  # offline: the bundled list stays
            if self._source == COLLECTION and not self.lst_files.selectedItems():
                self.lbl_status.setText(f"Showing the list that came with Kloopy ({res})")
        elif res and res != self._items:
            self._items = res
            if self._source == COLLECTION and not self.lst_files.selectedItems():
                self._show_files()

    def fetch(self) -> None:
        try:
            source = gh.parse_source(self.edt_source.text())
        except gh.GitHubError as exc:
            self.lbl_status.setText(str(exc))
            return
        self.btn_fetch.setEnabled(False)
        self.lbl_status.setText(f"Fetching the file list of {source} …")
        self._run(lambda: gh.list_json_files(source), self._fetched)

    def _fetched(self, res) -> None:
        self.btn_fetch.setEnabled(True)
        self._files = [] if isinstance(res, Exception) else list(res)
        self.cmb_source.setCurrentIndex(self.cmb_source.findData(GITHUB))
        self._show_files()
        if isinstance(res, Exception):
            self.lbl_status.setText(str(res))

    def _for_other_model(self, f: gh.RemoteFile) -> bool:
        """The file's name says it's for another trackball (demo/kde-aplus.json …)."""
        model = getattr(self._context_fn(), "model", None)
        if model is None:
            return False
        words = set(f.name.lower().rsplit(".", 1)[0].replace("_", "-").split("-"))
        named = words & set(MODELS_BY_ID)
        return bool(named) and model.model_id not in named

    def _show_files(self) -> None:
        self._load_token += 1  # a download still under way isn't wanted any more
        self.lst_files.clear()
        self._rows: List[Row] = []
        hidden = {COLLECTION: self._collection_rows, GITHUB: self._github_rows}.get(
            self._source, self._own_rows)()
        heading = None
        for i, r in enumerate(self._rows):
            if r.heading != heading:
                heading = r.heading
                if heading:
                    head = QListWidgetItem(heading)
                    font = head.font()
                    font.setBold(True)
                    head.setFont(font)
                    head.setFlags(Qt.ItemFlag.NoItemFlags)
                    self.lst_files.addItem(head)
            it = QListWidgetItem(("    " if r.heading else "") + r.label)
            it.setData(Qt.ItemDataRole.UserRole, i)
            it.setToolTip(plain(r.tooltip))
            self.lst_files.addItem(it)
        n = len(self._rows)
        more = f" ({hidden} for other trackballs hidden)" if hidden else ""
        what = {MY_PROFILES: "saved profile", BACKUPS: "backup", GITHUB: "JSON file"}.get(self._source, "entr")
        plural = ("ies" if n != 1 else "y") if what == "entr" else ("s" if n != 1 else "")
        self.lbl_status.setText(f"{n} {what}{plural}{more}. Pick one to see what's in it." if n
                                else "Nothing found." + more)

    def _collection_rows(self) -> int:
        model = self._context_fn().model
        found = collection.choices(self._items, model, self.cmb_system.currentData(),
                                   self.chk_this_model.isChecked(), self.edt_search.text())
        for group, rows in found.items():
            for c in rows:
                note = " (needs other firmware)" if c.needs_gestures else ""
                tip = c.item.path + ("\nNeeds the \"Gestures per layer\" firmware (Build & Flash): with yours "
                                     "the gestures are left out." if c.needs_gestures else "")
                self._rows.append(Row(c.label + note, group, tip,
                                      lambda item=c.item: (item.name, collection.load(item))))
        return 0

    def _github_rows(self) -> int:
        hidden = 0
        for f in self._files:
            if self.chk_this_model.isChecked() and self._for_other_model(f):
                hidden += 1
            elif self.edt_search.text().lower().strip() in f.path.lower():
                self._rows.append(Row(
                    f.name, f.folder.replace("-", " ").replace("_", " ").capitalize(),
                    f"{f.path} · {max(1, f.size // 1024)} KB", lambda f=f: (f.name, gh.download(f))))
        return hidden

    def _own_rows(self) -> int:
        """Saved profiles by name, backups by date (newest first)."""
        backups = self._source == BACKUPS
        model = self._context_fn().model
        hidden = 0
        found = []
        for e in profile_library.entries(self._store, backups):
            label = f"{e.when} · {e.name}" if backups else e.name
            if self.edt_search.text().lower().strip() not in f"{label} {e.path.name}".lower():
                continue
            if self.chk_this_model.isChecked() and model is not None and e.device != model.model_id:
                hidden += 1
                continue
            if not self.chk_this_model.isChecked() and e.device in MODELS_BY_ID:
                label += f" · {MODELS_BY_ID[e.device].short_name}"
            found.append(Row(label, "", str(e.path), lambda p=e.path: (p.name, read_capped(p))))
        self._rows = found if backups else sorted(found, key=lambda r: r.label.lower())
        return hidden

    def _file_selected(self, row) -> None:
        if row is None or not 0 <= row < len(self._rows):
            return  # a heading
        r = self._rows[row]
        self._load_token += 1
        token = self._load_token
        self.lbl_status.setText(f"Loading {r.label.strip()} …")
        self._set_preview(None)
        self._run(r.load, lambda res: self._downloaded(res) if token == self._load_token else None)

    def _open_row(self) -> None:
        """Double-click or Enter: straight to the preview on the trackball picture."""
        if self._current is not None and self._current.kind == KIND_PROFILE:
            self._import_profile()

    def _downloaded(self, res) -> None:
        if isinstance(res, Exception):
            self.lbl_status.setText(str(res))
            return
        name, data = res
        self._show(name, data)

    def _open_local(self) -> None:
        fn = file_dialogs.open_file(self, "layout", "Open Presets or Layout", "JSON (*.json);;All Files (*)")
        if fn:
            self.open_file(Path(fn))

    def open_file(self, p: Path) -> None:
        """Preview a local file (same checks and actions as a downloaded one)."""
        if p.stat().st_size > gh.MAX_FILE_BYTES:
            self.lbl_status.setText(f"{p.name} is larger than {gh.MAX_FILE_BYTES // 1024} KB.")
            return
        self.show_file(p.name, p.read_bytes())

    def show_file(self, name: str, data: bytes) -> None:
        self._load_token += 1
        self.lst_files.clearSelection()
        self._show(name, data)

    def _show(self, name: str, data: bytes) -> None:
        try:
            pv = preview(data, name, self._context_fn())
        except Exception as exc:  # parse errors from the app's loaders
            self._set_preview(None)
            self.preview_view.setHtml(
                f"<p><b>{html.escape(str(name))}</b> can't be used:</p><p>{html.escape(str(exc))}</p>")
            self.lbl_status.setText("Not a file Kloopy can use.")
            return
        self._current_name, self._current_data = name, data
        self._set_preview(pv)
        self.lbl_status.setText(f"{name}: " + ("presets" if pv.kind == KIND_PRESETS else "layout") +
                                ". Nothing is changed until you choose below.")

    def _set_preview(self, pv: Optional[Preview]) -> None:
        self._current = pv
        if pv is None:
            self.preview_view.setHtml("")
        else:
            self.preview_view.setHtml(pv.html)
        warnings = pv.warnings if pv else []
        self.lbl_warn.setText("\n".join("⚠ " + w for w in warnings))
        self.lbl_warn.setVisible(bool(warnings))
        # only the actions that fit this file: preset files are applied or kept, layouts imported
        # (three buttons with two always disabled made people click the wrong one)
        presets = pv is not None and pv.kind == KIND_PRESETS
        layout = pv is not None and pv.kind == KIND_PROFILE
        # one of the saved profiles is there already
        mine = self._source == MY_PROFILES and bool(self.lst_files.selectedItems())
        for btn, fits in ((self.btn_apply, presets), (self.btn_add, presets), (self.btn_import, layout),
                          (self.btn_add_profile, layout and self._store is not None and not mine)):
            btn.setEnabled(fits)
            btn.setVisible(fits)
            btn.setDefault(False)
        if presets:
            self.btn_apply.setDefault(True)
        elif layout:
            self.btn_import.setDefault(True)

    def _add_presets(self) -> None:
        if self._current is None or self._current.kind != KIND_PRESETS:
            return
        try:
            path = mp.add_user_presets(self._current_data, self._current_name)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Add Presets", f"Could not add {self._current_name}:\n{exc}")
            return
        self._refresh_mine()
        self.presetsChanged.emit()
        self.lbl_status.setText(f"Added as {path.name}: find the presets under \"My Presets\" in the "
                                "Macros tab's Presets menu and on the Tap / Hold page.")

    def _apply_presets(self) -> None:
        if self._current is None or self._current.kind != KIND_PRESETS or self._current.presets is None:
            return
        self.applyPresets.emit(self._current.presets)

    def _import_profile(self) -> None:
        if self._current is None or self._current.kind != KIND_PROFILE:
            return
        self.importProfile.emit(self._current_name, self._current_data)

    def _add_profile(self) -> None:
        """Keep the shown layout among the saved profiles, under a name that is free."""
        pv = self._current
        if pv is None or pv.profile is None or self._store is None:
            return
        name, label = pv.profile.name, "Name:"
        while True:
            name, ok = QInputDialog.getText(self, "Add to My Profiles", plain(label), text=name)
            if not ok:
                return
            try:
                path = profile_library.add(self._store, name, self._profile_data(pv.profile))
                break
            except (FileExistsError, ValueError) as exc:
                label = f"{exc}\nName:"
            except OSError as exc:
                QMessageBox.warning(self, "Add to My Profiles", str(exc))
                return
        self.profileAdded.emit(path)
        self.lbl_status.setText(f"Added as '{path.stem}': find it on the Profiles page.")

    def _profile_data(self, profile) -> dict:
        """Kloopy's own files as they are, anything else (VIA) in Kloopy's format."""
        data = json.loads(self._current_data.decode("utf-8-sig"))
        return data if "schema" in data else profile.to_dict()

    def _open_web(self) -> None:
        try:
            QDesktopServices.openUrl(QUrl(gh.parse_source(self.edt_source.text()).web_url))
        except gh.GitHubError as exc:
            self.lbl_status.setText(str(exc))

    # ---- my presets ----
    def _refresh_mine(self) -> None:
        self.lst_mine.clear()
        for f in mp.user_preset_files():
            here = mp.system_for_this_computer()
            n_m = len(f.tests) + len(f.macros.get(here, ()))
            n_t = len(f.taphold.get(here, ()))
            it = QListWidgetItem(f"{f.title}  ({f.path.name}: {n_m} macros, {n_t} tap/hold for {here})")
            it.setData(Qt.ItemDataRole.UserRole, str(f.path))
            self.lst_mine.addItem(it)

    def _remove_mine(self) -> None:
        it = self.lst_mine.currentItem()
        if it is None:
            return
        path = Path(it.data(Qt.ItemDataRole.UserRole))
        if QMessageBox.question(self, "Remove Presets", f"Remove {path.name} from your presets?") \
                != QMessageBox.StandardButton.Yes:
            return
        try:
            mp.remove_user_presets(path)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Remove Presets", str(exc))
            return
        self._refresh_mine()
        self.presetsChanged.emit()

    def _open_folder(self) -> None:
        folder = mp.user_presets_dir()
        make_private(folder)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
