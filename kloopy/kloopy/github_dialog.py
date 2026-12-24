"""Presets & profiles from GitHub (or a local file): list, preview, then add or import.

Nothing is written to the trackball here: presets go to the settings folder (menus
"From GitHub"), and a profile is handed to the main window's import, which asks first.
"""

from __future__ import annotations

import html

import threading
from pathlib import Path
from typing import Callable, List, Optional

from PyQt6.QtCore import QObject, Qt, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from . import github_files as gh
from . import macro_presets as mp
from .preset_preview import KIND_PRESETS, KIND_PROFILE, Preview, PreviewContext, preview


class _Relay(QObject):
    """Carries results from the worker thread back to the GUI thread."""

    done = pyqtSignal(object, object)  # callback, result-or-exception


class GitHubFilesDialog(QDialog):
    presetsChanged = pyqtSignal()  # a preset file was added or removed
    importProfile = pyqtSignal(str, bytes)  # file name, contents: main window imports (asks first)
    applyPresets = pyqtSignal(object)  # UserPresetFile: main window fills empty slots (asks first)

    def __init__(self, context_fn: Callable[[], PreviewContext], source: str = gh.DEFAULT_SOURCE,
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Import Presets & Layouts")
        self.resize(980, 640)
        self._context_fn = context_fn
        self._files: List[gh.RemoteFile] = []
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
        btn_local = QPushButton("Open File…")
        btn_local.setToolTip("Preview a JSON file on this computer (presets, Kloopy layout or VIA .layout.json)")
        btn_local.clicked.connect(self._open_local)
        row.addWidget(btn_local)
        row.addSpacing(12)
        row.addWidget(QLabel("or from GitHub:"))
        self.edt_source = QLineEdit(source)
        self.edt_source.setToolTip("owner/repo, optionally @branch and :folder, e.g. " + gh.DEFAULT_SOURCE)
        self.edt_source.returnPressed.connect(self.fetch)
        row.addWidget(self.edt_source, stretch=1)
        self.btn_fetch = QPushButton("Fetch")
        self.btn_fetch.clicked.connect(self.fetch)
        row.addWidget(self.btn_fetch)
        btn_web = QPushButton("Open on GitHub")
        btn_web.clicked.connect(self._open_web)
        row.addWidget(btn_web)
        bv.addLayout(row)

        split = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        self.chk_this_model = QCheckBox("Only files for this trackball")
        self.chk_this_model.setChecked(True)
        self.chk_this_model.setToolTip("Hides files named for another trackball (e.g. the demo "
                                       "profiles for the A+ when a Nano 2 is selected)")
        self.chk_this_model.toggled.connect(lambda _on: self._show_files())
        lv.addWidget(self.chk_this_model)
        self.lst_files = QListWidget()
        # selection, not just the current row: also reacts to keyboard and accessibility selection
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
        self.lbl_warn.setWordWrap(True)
        self.lbl_warn.setStyleSheet("color: #e5a50a;")
        rv.addWidget(self.lbl_warn)
        split.addWidget(right)
        split.setSizes([260, 720])
        bv.addWidget(split, stretch=1)

        act_row = QHBoxLayout()
        self.lbl_status = QLabel("Open a file, or Fetch the JSON files of a GitHub folder and pick one. "
                                 "Every file is previewed before anything changes.")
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

        self._set_preview(None)
        self._refresh_mine()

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
        self.lst_files.clear()
        self._files = []
        if isinstance(res, Exception):
            self.lbl_status.setText(str(res))
            return
        self._files = list(res)
        self._show_files()

    def _for_other_model(self, f: gh.RemoteFile) -> bool:
        """The file's name says it's for another trackball (demo/kde-aplus.json …)."""
        from .devices import MODELS_BY_ID

        model = getattr(self._context_fn(), "model", None)
        if model is None:
            return False
        words = set(f.name.lower().rsplit(".", 1)[0].replace("_", "-").split("-"))
        named = words & set(MODELS_BY_ID)
        return bool(named) and model.model_id not in named

    def _show_files(self) -> None:
        self.lst_files.clear()
        only = self.chk_this_model.isChecked()
        hidden = 0
        folder = None
        for i, f in enumerate(self._files):
            if only and self._for_other_model(f):
                hidden += 1
                continue
            if f.folder != folder:  # a heading per subfolder (presets/layers → "Layers")
                folder = f.folder
                if folder:
                    head = QListWidgetItem(folder.replace("-", " ").replace("_", " ").capitalize())
                    font = head.font()
                    font.setBold(True)
                    head.setFont(font)
                    head.setFlags(Qt.ItemFlag.NoItemFlags)
                    self.lst_files.addItem(head)
            it = QListWidgetItem(("    " if f.folder else "") + f.name)
            it.setData(Qt.ItemDataRole.UserRole, i)
            it.setToolTip(f"{f.path} · {max(1, f.size // 1024)} KB")
            self.lst_files.addItem(it)
        n = len(self._files) - hidden
        more = f" ({hidden} for other trackballs hidden)" if hidden else ""
        self.lbl_status.setText(f"{n} JSON file{'s' if n != 1 else ''}{more}. Pick one to preview it." if n
                                else "No JSON files in that folder." + more)

    def _file_selected(self, row) -> None:
        if row is None or not 0 <= row < len(self._files):
            return  # a folder heading
        f = self._files[row]
        self.lbl_status.setText(f"Downloading {f.name} …")
        self._set_preview(None)
        self._run(lambda: (f.name, gh.download(f)), self._downloaded)

    def _downloaded(self, res) -> None:
        if isinstance(res, Exception):
            self.lbl_status.setText(str(res))
            return
        name, data = res
        self._show(name, data)

    def _open_local(self) -> None:
        fn, _ = QFileDialog.getOpenFileName(self, "Open Presets or Layout", str(Path.home()),
                                            "JSON (*.json);;All Files (*)")
        if fn:
            self.open_file(Path(fn))

    def open_file(self, p: Path) -> None:
        """Preview a local file (same checks and actions as a downloaded one)."""
        if p.stat().st_size > gh.MAX_FILE_BYTES:
            self.lbl_status.setText(f"{p.name} is larger than {gh.MAX_FILE_BYTES // 1024} KB.")
            return
        self.lst_files.clearSelection()
        self._show(p.name, p.read_bytes())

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
        for btn, fits in ((self.btn_apply, presets), (self.btn_add, presets), (self.btn_import, layout)):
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
        folder.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
