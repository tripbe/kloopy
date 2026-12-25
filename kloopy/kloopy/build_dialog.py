"""Build & Flash dialog: build-time firmware options → QMK build → bootloader → flash → reconnect."""

from __future__ import annotations

import html

import logging

import re
from pathlib import Path
import time
from typing import Callable, Dict, Optional

from PyQt6.QtCore import QProcess, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QFont, QTextCursor
from PyQt6.QtWidgets import (
    QComboBox,
    QInputDialog,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QCheckBox,
    QDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from . import file_dialogs
from . import firmware_builder as fb
from . import firmware_manager as fm
from . import firmware_variants as fv
from . import platform_support, resources
from .custom_channel import BOOT_CONFIRMED, BOOT_HOLDING, BOOT_TIMED_OUT, CustomChannelClient, LiveTelemetry
from .devices import DeviceModel
from .hid_device import HidDeviceError, PloopyDevice, list_connected_ploopy_devices
from .log_pane import get_logger

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")

RP2_WAIT_S = 120  # time allowed to get the trackball into the bootloader
# time allowed for the trackball to come back after flashing. Windows sets the device up
# again (new driver binding when the firmware's interfaces changed), which can take a minute.
REAPPEAR_WAIT_S = 90 if platform_support.IS_WINDOWS else 30
WAIT_NOTE_EVERY_S = 15
POLL_MS = 500

# Manual bootloader steps per model (used when the firmware can't be asked to reboot)
MANUAL_BOOT_STEPS: Dict[str, str] = {
    "aplus": "Unplug the A+, hold Button #1 (lower-left, not a wheel) and plug it back in.",
    "nano2": "Unplug the Nano 2, hold its button (or bridge the two gold BOOT vias) and plug it back in.",
    "adept": "Unplug the Adept, hold the bottom-left button (left click) and plug it back in.",
    # QMK bootmagic key, matrix 0,3 (keyboards/ploopyco/<board>/info.json)
    "classic": "Unplug the Classic, hold the back button (lower left) and plug it back in.",
    "thumb": "Unplug the Thumb, hold the middle button and plug it back in.",
    "mouse": "Unplug the Mouse, hold the rear side button (back) and plug it back in.",
}


_children = platform_support.child_pids
kill_process_tree = platform_support.kill_process_tree


class FirmwareLibraryDialog(QDialog):
    """Earlier builds for one product: pick one to flash again, or delete it."""

    def __init__(self, model: DeviceModel, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.model = model
        self.chosen: Optional[fm.LibraryEntry] = None
        self.setWindowTitle(f"Firmware Library — {model.short_name}")
        self.resize(760, 420)
        v = QVBoxLayout(self)
        info = QLabel(
            "Every firmware built here is kept (the newest "
            f"{fm.LIBRARY_KEEP}, plus the one flashed last). Flash one again to go back to it."
        )
        info.setWordWrap(True)
        v.addWidget(info)
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda _i: self._flash())
        v.addWidget(self.list, stretch=1)
        row = QHBoxLayout()
        self.btn_flash = QPushButton("Flash Selected")
        self.btn_flash.clicked.connect(self._flash)
        self.btn_delete = QPushButton("Delete")
        self.btn_delete.clicked.connect(self._delete)
        close = QPushButton("Close")
        close.clicked.connect(self.reject)
        row.addStretch(1)
        for b in (self.btn_flash, self.btn_delete, close):
            row.addWidget(b)
        v.addLayout(row)
        self._reload()

    def _reload(self) -> None:
        self.list.clear()
        for e in fm.list_library(self.model.model_id):
            text = e.summary()
            if e.flashed_at:
                text += f" — last flashed {e.flashed_at[-1]}"
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, e)
            item.setToolTip(str(e.uf2))
            self.list.addItem(item)
        if self.list.count():
            self.list.setCurrentRow(0)
        else:
            self.list.addItem(QListWidgetItem("No builds yet."))
        has = self._selected() is not None
        self.btn_flash.setEnabled(has)
        self.btn_delete.setEnabled(has)

    def _selected(self) -> Optional[fm.LibraryEntry]:
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item is not None else None

    def _flash(self) -> None:
        e = self._selected()
        if e is not None:
            self.chosen = e
            self.accept()

    def _delete(self) -> None:
        e = self._selected()
        if e is None:
            return
        ans = QMessageBox.question(self, "Delete Build", f"Delete this build?\n\n{e.summary()}")
        if ans == QMessageBox.StandardButton.Yes:
            fm.delete_from_library(e)
            self._reload()


class BuildFlashDialog(QDialog):
    """Modal-less dialog driving one build (and optional flash) for a model.

    reboot_to_bootloader: asks the connected trackball to enter its bootloader; returns
    False when it can't (stock firmware, offline), in which case the user is told how,
    "off" when the firmware was built without the jump, and "confirm" when the firmware
    waits for a 2 s hold of a trackball button (then boot_state() reports BOOT_* states).
    """

    # emitted after a successful flash, once after_flash (if any) has run
    flashed = pyqtSignal()

    def __init__(
        self,
        model: DeviceModel,
        reboot_to_bootloader: Callable[[], bool],
        telemetry: Optional[LiveTelemetry] = None,
        keymap_backup: Optional[str] = None,
        after_flash: Optional[Callable[[bool], str]] = None,
        parent: Optional[QWidget] = None,
        boot_state: Optional[Callable[[], Optional[int]]] = None,
        variant_id: str = "",
        ready_made: bool = False,
    ) -> None:
        """after_flash(restore_button_map) reconnects the app and returns a result line.
        variant_id: the ready-made firmware to choose. ready_made: show only what flashing
        ready-made firmware needs (if there is any); every step stays the same."""
        super().__init__(parent)
        self.model = model
        self._reboot = reboot_to_bootloader
        self._boot_state = boot_state
        self._boot_confirming = False
        self._boot_last = None
        self._after_flash = after_flash
        self._proc: Optional[QProcess] = None
        self._timer = QTimer(self)
        self._timer.setInterval(POLL_MS)
        self._timer.timeout.connect(self._poll)
        self._stage = "idle"  # idle | build | wait_rp2 | wait_device | done
        self._deadline = 0.0
        self._mount_tried = False
        self._next_note = 0.0
        self._uf2: Path = fb.uf2_path(model)  # what gets flashed: the build output or a chosen file
        self._file_mode = False
        self._methods = fm.available_methods()
        # building is possible with any of the methods (local QMK, container, cloud)
        if self._methods:
            self._tools_missing = None
        elif resources.FROZEN:
            # the installed app can only build in the cloud
            self._tools_missing = f"{fm.method_missing(fm.METHOD_CLOUD)}, for building with GitHub Actions"
        else:
            self._tools_missing = (
                f"QMK tools ({fb.build_tools_missing()}), Docker or Podman, or the GitHub CLI"
            )
        # ready-made variants that have a file here, the running one (or the default) first
        self._variants = [
            v for v in fv.variants_for(model.model_id) if fb.prebuilt_uf2(model, v.id) is not None
        ]
        self._running_variant = (
            fv.variant_for_recipe_id(model.model_id, telemetry.recipe_id)
            if telemetry is not None else None
        )
        self._variant: Optional[fv.Variant] = None
        self._ready_made = ready_made
        if self._variants:
            self._variant = next(
                (v for v in self._variants if self._running_variant and v.id == self._running_variant.id),
                self._variants[0],
            )
            self._variant = next((v for v in self._variants if v.id == variant_id), self._variant)
        self._prebuilt = fb.prebuilt_uf2(model, self._variant.id) if self._variant else None
        self._library_entry: Optional[fm.LibraryEntry] = None  # what is being flashed, if from the library
        self._build_recipe: Optional[fm.Recipe] = None
        self._build_method = ""
        self._expect_stock = False  # the firmware being flashed is Ploopy's stock firmware
        self._recipe_id_now = telemetry.recipe_id if telemetry is not None else None

        # a window title shows "&" as is; only button and menu texts need "&&"
        self.setWindowTitle(f"Build & Flash Firmware — {model.short_name}")
        self.resize(800, 820)
        v = QVBoxLayout(self)

        intro = QLabel(
            "Most settings change live over USB. These few are fixed when the firmware is built: "
            "change them here, then build and flash. Trackball settings (DPI, gestures, drag scroll, …) "
            "are kept. VIA resets the button map and macros whenever the new firmware was built on "
            "a different day, so the app can put your button map and macros back afterwards."
        )
        intro.setWordWrap(True)
        v.addWidget(intro)

        info = QGroupBox(f"What's in the {model.short_name} firmware")
        il = QVBoxLayout(info)
        for text in (
            f"<b>Hardware:</b> {fb.hardware_summary(model)}",
            "<b>Features:</b> " + ", ".join(fb.COMMON_FEATURES),
            *fb.firmware_notes(model),
        ):
            lbl = QLabel(text)
            lbl.setWordWrap(True)
            il.addWidget(lbl)
        if model.experimental:
            exp = QLabel(
                "<b>Experimental:</b> this firmware builds, but has not been tested on a real "
                f"{model.short_name} yet. Keep the stock firmware at hand (Firmware: Ploopy stock)."
            )
            exp.setWordWrap(True)
            il.addWidget(exp)
        if telemetry is not None and telemetry.build_flags is not None:
            cur = fb.describe_build_flags(telemetry.build_flags, telemetry.build_layer_count or 0)
            cur += self._describe_running_recipe(telemetry.recipe_id)
            il.addWidget(QLabel(f"<b>Currently flashed:</b> {html.escape(cur)}"))
        v.addWidget(info)

        rbox = QGroupBox("Firmware recipe")
        rform = QFormLayout(rbox)
        rrow = QHBoxLayout()
        self.cmb_recipe = QComboBox()
        self.cmb_recipe.setToolTip("Saved combinations of firmware and build options for this product")
        self.cmb_recipe.currentIndexChanged.connect(self._recipe_chosen)
        rrow.addWidget(self.cmb_recipe, stretch=1)
        self.btn_recipe_save = QPushButton("Save As…")
        self.btn_recipe_save.clicked.connect(self._save_recipe)
        self.btn_recipe_delete = QPushButton("Delete")
        self.btn_recipe_delete.clicked.connect(self._delete_recipe)
        self.btn_recipe_import = QPushButton("Import…")
        self.btn_recipe_import.clicked.connect(self._import_recipe)
        self.btn_recipe_export = QPushButton("Export…")
        self.btn_recipe_export.clicked.connect(self._export_recipe)
        for b in (self.btn_recipe_save, self.btn_recipe_delete, self.btn_recipe_import, self.btn_recipe_export):
            rrow.addWidget(b)
        rform.addRow("Recipe:", rrow)
        self.cmb_kind = QComboBox()
        self.cmb_kind.addItem("Kloopy firmware (options below)", fm.KIND_KLOOPY)
        self.cmb_kind.addItem("Ploopy stock firmware (back to stock, with VIA)", fm.KIND_STOCK)
        self.cmb_kind.setToolTip(
            "Stock = Ploopy's own firmware built from Ploopy's QMK source: the board's default "
            "keymap with VIA. Kloopy's extra settings are not available with it."
        )
        self.cmb_kind.currentIndexChanged.connect(lambda _i: self._set_busy(False))
        rform.addRow("Firmware:", self.cmb_kind)
        mrow = QHBoxLayout()
        self.cmb_method = QComboBox()
        for m in (fm.METHOD_LOCAL, fm.METHOD_CONTAINER, fm.METHOD_CLOUD):
            missing = fm.method_missing(m)
            self.cmb_method.addItem(fm.METHOD_LABELS[m] + (f" — needs {missing}" if missing else ""), m)
            item = self.cmb_method.model().item(self.cmb_method.count() - 1)  # type: ignore[union-attr]
            if missing:
                item.setEnabled(False)
            note = fm.platform_note(m)
            if note:
                item.setToolTip(note)
        if self._methods:
            self.cmb_method.setCurrentIndex(self.cmb_method.findData(self._methods[0]))
        mrow.addWidget(self.cmb_method, stretch=1)
        self.btn_library = QPushButton("Firmware Library…")
        self.btn_library.setToolTip("Earlier builds for this product: flash one again or delete it")
        self.btn_library.clicked.connect(self._open_library)
        mrow.addWidget(self.btn_library)
        rform.addRow("Build with:", mrow)
        v.addWidget(rbox)

        box = QGroupBox("Build-time options")
        form = QFormLayout(box)
        self._widgets: Dict[str, QWidget] = {}
        opts = fb.load_options(model)
        for opt in fb.options_for(self.model):
            help_text = fb.option_help(opt, model)
            if opt.is_bool:
                w = QCheckBox(opt.label)
                w.setChecked(bool(opts[opt.key]))
                form.addRow("", w)
            else:
                w = QSpinBox()
                w.setRange(fb.option_minimum(opt, model), opt.maximum)
                w.setValue(int(opts[opt.key]))
                if opt.suffix:
                    w.setSuffix(opt.suffix)
                form.addRow(opt.label + ":", w)
            w.setToolTip(help_text)
            # visible one-line explanation under each option
            cap = QLabel(help_text)
            cap.setWordWrap(True)
            cap.setStyleSheet("color: palette(placeholder-text); font-size: 85%;")
            form.addRow("", cap)
            self._widgets[opt.key] = w
        hires = self._widgets["hires_scroll"]
        assert isinstance(hires, QCheckBox)
        hires.toggled.connect(lambda on: self._widgets["hires_multiplier"].setEnabled(on))
        self._widgets["hires_multiplier"].setEnabled(hires.isChecked())
        # the explanations make the form tall: scroll it so the log stays visible
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidget(box)
        v.addWidget(scroll, stretch=3)
        self.lbl_tools: Optional[QLabel] = None
        if self._tools_missing:
            box.setEnabled(False)
            how = (
                "Use <b>Flash Ready-Made Firmware</b> below, or <b>Choose File…</b> for another .uf2."
                if self._prebuilt
                else "Use <b>Choose File…</b> with a ready-made .uf2, for example the "
                "<i>kloopy-firmware</i> download from the project's GitHub Actions."
            )
            note = QLabel(
                f"<b>This computer can't build firmware</b> (missing: {self._tools_missing}). {how}"
            )
            note.setWordWrap(True)
            v.addWidget(note)
            self.lbl_tools = note
        if self._prebuilt:
            vrow = QHBoxLayout()
            vrow.addWidget(QLabel("<b>Ready-made firmware:</b>"))
            self.cmb_variant = QComboBox()
            for var in self._variants:
                label = var.name
                if self._running_variant and var.id == self._running_variant.id:
                    label += "  (running now)"
                self.cmb_variant.addItem(label, var.id)
                self.cmb_variant.setItemData(
                    self.cmb_variant.count() - 1, var.description, Qt.ItemDataRole.ToolTipRole
                )
            self.cmb_variant.setCurrentIndex(self._variants.index(self._variant))
            self.cmb_variant.currentIndexChanged.connect(self._on_variant_changed)
            vrow.addWidget(self.cmb_variant, stretch=1)
            v.addLayout(vrow)
            self.lbl_variant = QLabel()
            self.lbl_variant.setWordWrap(True)
            v.addWidget(self.lbl_variant)
            self._show_variant()

        self.chk_restore = QCheckBox("Restore my current button map and macros after flashing")
        self._can_restore = bool(keymap_backup)
        if keymap_backup:
            self.chk_restore.setChecked(True)
            self.chk_restore.setToolTip(f"Backup saved to {keymap_backup}")
        else:
            self.chk_restore.setChecked(False)
            self.chk_restore.setEnabled(False)
            self.chk_restore.setToolTip("No trackball connected, so there is no button map to restore")
        v.addWidget(self.chk_restore)

        row = QHBoxLayout()
        self.chk_flash = QCheckBox("Flash after building")
        self.chk_flash.setChecked(True)
        self.btn_defaults = QPushButton("Defaults")
        self.btn_defaults.clicked.connect(self._reset_defaults)
        self.btn_start = QPushButton("Build && Flash")
        self.btn_start.setDefault(True)
        self.btn_start.clicked.connect(self.start)
        self.chk_flash.toggled.connect(
            lambda on: self.btn_start.setText("Build && Flash" if on else "Build")
        )
        self.btn_flash_prebuilt = QPushButton("Flash Ready-Made Firmware")
        self.btn_flash_prebuilt.setToolTip(
            "Flash the firmware shipped with Kloopy (default build options), no build needed"
        )
        self.btn_flash_prebuilt.clicked.connect(self.flash_prebuilt)
        self.btn_flash_prebuilt.setVisible(self._prebuilt is not None)
        self.btn_flash_file = QPushButton("Choose File…")
        self.btn_flash_file.setToolTip(
            "Flash another ready-made .uf2 file (no build needed): the button map and macros "
            "are backed up and restored the same way."
        )
        self.btn_flash_file.clicked.connect(lambda: self.flash_file())
        if self._tools_missing:
            self.btn_start.setEnabled(False)
            self.btn_start.setToolTip(f"Missing build tools: {self._tools_missing}")
            self.chk_flash.setEnabled(False)
            self.btn_defaults.setEnabled(False)
            self.btn_start.setDefault(False)
            (self.btn_flash_prebuilt if self._prebuilt else self.btn_flash_file).setDefault(True)
        self.btn_retry = QPushButton("I've Replugged It — Check Again")
        self.btn_retry.setToolTip("Look for the trackball again, then check its firmware and restore the button map")
        self.btn_retry.clicked.connect(self._retry_wait)
        self.btn_retry.setVisible(False)
        self.btn_ask_again = QPushButton("Ask the Trackball Again")
        self.btn_ask_again.setToolTip("Start another 10 s window to confirm on the trackball")
        self.btn_ask_again.clicked.connect(self._ask_boot_again)
        self.btn_ask_again.setVisible(False)
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setEnabled(False)
        self.btn_cancel.clicked.connect(self.cancel)
        self.btn_close = QPushButton("Close")
        self.btn_close.clicked.connect(self.close)
        row.addWidget(self.chk_flash)
        row.addStretch(1)
        for b in (
            self.btn_defaults,
            self.btn_start,
            self.btn_flash_prebuilt,
            self.btn_flash_file,
            self.btn_retry,
            self.btn_ask_again,
            self.btn_cancel,
            self.btn_close,
        ):
            row.addWidget(b)
        v.addLayout(row)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        mono = QFont("monospace")
        mono.setStyleHint(QFont.StyleHint.Monospace)
        self.log.setFont(mono)
        self.log.setMaximumBlockCount(5000)
        self.log.setMinimumHeight(150)
        v.addWidget(self.log, stretch=2)

        self.status = QLabel("")
        v.addWidget(self.status)
        self._reload_recipes()
        self._set_busy(False)
        if ready_made and self._prebuilt is not None:
            self.setWindowTitle(f"Flash firmware — {model.short_name}")
            intro.setText("Your buttons and macros are backed up and put back afterwards; the trackball's settings "
                          "are kept. Don't unplug the trackball until this window says it's done.")
            for w in (info, rbox, scroll, self.chk_flash, self.btn_defaults, self.btn_start, self.btn_flash_file):
                w.hide()
            if self.lbl_tools is not None:
                self.lbl_tools.hide()
            self.btn_start.setDefault(False)
            self.btn_flash_prebuilt.setDefault(True)
            self.resize(720, 460)

    # ---- options ----

    def options(self) -> Dict[str, fb.OptionValue]:
        out: Dict[str, fb.OptionValue] = {}
        for key, w in self._widgets.items():
            out[key] = w.isChecked() if isinstance(w, QCheckBox) else w.value()  # type: ignore[union-attr]
        return fb.normalize_options(out, self.model)

    def current_recipe(self) -> fm.Recipe:
        saved = self.cmb_recipe.currentData()
        name = saved.name if isinstance(saved, fm.Recipe) else "Custom"
        kind = self.cmb_kind.currentData() or fm.KIND_KLOOPY
        opts = {} if kind == fm.KIND_STOCK else self.options()
        return fm.Recipe(name, self.model.model_id, kind, opts)

    def _apply_recipe(self, recipe: fm.Recipe) -> None:
        self.cmb_kind.setCurrentIndex(max(0, self.cmb_kind.findData(recipe.kind)))
        if not recipe.stock:
            opts = fb.normalize_options(recipe.options, self.model)
            for opt in fb.options_for(self.model):
                w = self._widgets[opt.key]
                if isinstance(w, QCheckBox):
                    w.setChecked(bool(opts[opt.key]))
                else:
                    w.setValue(int(opts[opt.key]))  # type: ignore[union-attr]

    def _reload_recipes(self, select: str = "") -> None:
        self.cmb_recipe.blockSignals(True)
        self.cmb_recipe.clear()
        self.cmb_recipe.addItem("Current options (not saved)", None)
        for r in fm.list_recipes(self.model.model_id):
            self.cmb_recipe.addItem(r.name, r)
            if r.name == select:
                self.cmb_recipe.setCurrentIndex(self.cmb_recipe.count() - 1)
        self.cmb_recipe.blockSignals(False)
        self.btn_recipe_delete.setEnabled(isinstance(self.cmb_recipe.currentData(), fm.Recipe))

    def _recipe_chosen(self, _index: int) -> None:
        r = self.cmb_recipe.currentData()
        self.btn_recipe_delete.setEnabled(isinstance(r, fm.Recipe))
        if isinstance(r, fm.Recipe):
            self._apply_recipe(r)

    def _save_recipe(self) -> None:
        cur = self.cmb_recipe.currentData()
        name, ok = QInputDialog.getText(
            self, "Save Recipe", "Name for this recipe:", text=cur.name if isinstance(cur, fm.Recipe) else ""
        )
        if not ok or not name.strip():
            return
        r = self.current_recipe()
        r.name = name.strip()
        path = fm.save_recipe(r)
        self._say(f"Saved recipe “{r.name}” to {path}")
        self._reload_recipes(select=r.name)

    def _delete_recipe(self) -> None:
        r = self.cmb_recipe.currentData()
        if not isinstance(r, fm.Recipe):
            return
        ans = QMessageBox.question(self, "Delete Recipe", f"Delete the recipe “{r.name}”?")
        if ans == QMessageBox.StandardButton.Yes:
            fm.delete_recipe(r)
            self._reload_recipes()

    def _import_recipe(self) -> None:
        path = file_dialogs.open_file(self, "recipe", "Import Recipe", "Kloopy recipe (*.json)")
        if not path:
            return
        try:
            r = fm.load_recipe(Path(path))
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Not a Recipe", f"{path}: {exc}")
            return
        if r.model_id != self.model.model_id:
            QMessageBox.warning(
                self, "Different Product", f"This recipe is for “{r.model_id}”, not the {self.model.short_name}."
            )
            return
        fm.save_recipe(r)
        self._reload_recipes(select=r.name)
        self._apply_recipe(r)

    def _export_recipe(self) -> None:
        r = self.current_recipe()
        path, _ = file_dialogs.save_file(
            self, "recipe", "Export Recipe", fm.recipe_path(r).name, "Kloopy recipe (*.json)")
        if path:
            import json as _json

            Path(path).write_text(_json.dumps(r.to_json(), indent=2) + "\n")
            self._say(f"Exported recipe to {path}")

    def _describe_running_recipe(self, recipe_id: Optional[int]) -> str:
        if not recipe_id:
            return ""
        entry = fm.find_by_recipe_id(self.model.model_id, recipe_id)
        if entry is not None and entry.recipe is not None:
            return f"; recipe “{entry.recipe.name}” (built {entry.built_at})"
        for r in fm.list_recipes(self.model.model_id):
            if r.recipe_id == recipe_id:
                return f"; recipe “{r.name}”"
        return f"; recipe {recipe_id:08x} (not in this computer's library)"

    def _open_library(self) -> None:
        dlg = FirmwareLibraryDialog(self.model, self)
        if dlg.exec() and dlg.chosen is not None:
            self.flash_file(str(dlg.chosen.uf2), entry=dlg.chosen)

    def _reset_defaults(self) -> None:
        for opt in fb.options_for(self.model):
            w = self._widgets[opt.key]
            if isinstance(w, QCheckBox):
                w.setChecked(bool(opt.default))
            else:
                w.setValue(int(opt.default))  # type: ignore[union-attr]

    # ---- flow ----

    def _append(self, text: str) -> None:
        self.log.moveCursor(QTextCursor.MoveOperation.End)
        self.log.insertPlainText(_ANSI_RE.sub("", text))
        self.log.moveCursor(QTextCursor.MoveOperation.End)

    def _say(self, text: str) -> None:
        self._append(("\n" if self.log.toPlainText() else "") + f"▶ {text}\n")
        self.status.setText(text)
        level = logging.WARNING if text.startswith("✖") else logging.INFO
        get_logger().log(level, f"Build & Flash: {text}", extra={"device": self.model.short_name.replace("Ploopy ", "")})

    def _set_busy(self, busy: bool) -> None:
        if not hasattr(self, "cmb_recipe"):
            return  # still building the window
        can_build = not busy and not self._tools_missing
        stock = self.cmb_kind.currentData() == fm.KIND_STOCK
        self.btn_start.setEnabled(can_build)
        self.btn_defaults.setEnabled(can_build and not stock)
        self.chk_flash.setEnabled(can_build)
        for w in (self.cmb_recipe, self.cmb_kind, self.cmb_method, self.btn_recipe_save,
                  self.btn_recipe_import, self.btn_recipe_export, self.btn_library):
            w.setEnabled(not busy)
        self.btn_recipe_delete.setEnabled(not busy and isinstance(self.cmb_recipe.currentData(), fm.Recipe))
        self.btn_flash_file.setEnabled(not busy)
        self.btn_flash_prebuilt.setEnabled(not busy and self._prebuilt is not None)
        self.chk_restore.setEnabled(not busy and self._can_restore)
        self.btn_cancel.setEnabled(busy)
        for w in self._widgets.values():
            w.setEnabled(can_build and not stock)
        if not busy:
            hires = self._widgets["hires_scroll"]
            self._widgets["hires_multiplier"].setEnabled(hires.isChecked())  # type: ignore[union-attr]

    def start(self) -> None:
        self.log.clear()
        self._file_mode = False
        self._library_entry = None
        recipe = self.current_recipe()
        method = self.cmb_method.currentData() or fm.METHOD_LOCAL
        self._build_recipe, self._build_method = recipe, method
        self._expect_stock = recipe.stock
        self._uf2 = fm.output_uf2(self.model, recipe)
        # The cloud build gets the recipe as JSON; the installed app's bundle is read-only
        frozen_cloud = resources.FROZEN and method == fm.METHOD_CLOUD
        kdir = None if frozen_cloud else fm.prepare_build(self.model, recipe)
        if kdir is not None:
            self._say(f"Wrote build options (recipe {recipe.recipe_id:08x}) to {kdir}/build_opts.*")
        self._stage = "build"
        self._set_busy(True)
        cmd = fm.build_command(self.model, recipe, method)
        self._say(f"Building {fm.describe_recipe(recipe)} with {fm.METHOD_LABELS[method]}")
        if fm.platform_note(method):
            self._say(fm.platform_note(method))
        self._proc = QProcess(self)
        self._proc.setWorkingDirectory(str(fm.method_cwd(method)))
        self._proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self._proc.readyReadStandardOutput.connect(
            lambda: self._append(bytes(self._proc.readAllStandardOutput()).decode(errors="replace"))
        )
        self._proc.finished.connect(self._on_build_finished)
        self._proc.start(cmd[0], cmd[1:])

    def _on_build_finished(self, code: int, _status) -> None:
        if self._stage != "build":
            return
        if code != 0:
            self._fail(f"Build failed (exit {code}). See the log above.")
            return
        uf2 = self._uf2
        try:  # local, container and cloud builds get the same check as a chosen file
            self._say(f"Build OK: {fb.inspect_uf2(uf2)}")
        except (OSError, ValueError) as exc:
            self._fail(f"The build didn't produce usable firmware: {exc}")
            return
        if self._build_recipe is not None:
            try:
                self._library_entry = fm.add_to_library(
                    uf2, self._build_recipe, fm.METHOD_LABELS.get(self._build_method, self._build_method)
                )
                self._say(f"Kept in the firmware library: {self._library_entry.uf2.name}")
            except OSError as exc:
                self._say(f"Could not add the build to the firmware library: {exc}")
        if not self.chk_flash.isChecked():
            self._finish("Done. Flash it later with Flash a Firmware File…")
            return
        self._begin_flash()

    def _on_variant_changed(self, index: int) -> None:
        if 0 <= index < len(self._variants):
            self._variant = self._variants[index]
            self._prebuilt = fb.prebuilt_uf2(self.model, self._variant.id)
            self._show_variant()

    def _show_variant(self) -> None:
        """The chosen variant's description, file and origin under the choice."""
        if self._variant is None or self._prebuilt is None:
            return
        origin = fb.prebuilt_origin(self._prebuilt)
        text = self._variant.description
        if self._variant.experimental:
            text = "<b>Experimental.</b> " + text
        if self._ready_made:
            origin = fb.prebuilt_date(self.model.model_id, self._variant.id)
            origin = f"Built on {origin}." if origin else ""
        self.lbl_variant.setText(
            f"{text}<br><small>{self._prebuilt.name}. {origin}</small>"
        )
        self.lbl_variant.setToolTip(str(self._prebuilt))
        self.cmb_variant.setToolTip(self._variant.description)

    def variant_flash_note(self) -> str:
        """Extra words for the confirmation when flashing the chosen variant."""
        var = self._variant
        if var is None:
            return ""
        notes = []
        if var.experimental:
            notes.append(f"\"{var.name}\" is experimental: it may change or have bugs.")
        was = self._running_variant
        layout_change = var.changes_layout != (was.changes_layout if was else False)
        if layout_change:
            notes.append(
                "This changes the size of the button map, so the firmware starts with an empty one. "
                "Kloopy backs up your button map and macros first and restores them afterwards "
                "(keep \"Restore my current button map and macros\" ticked)."
            )
        return ("\n\n" + "\n\n".join(notes)) if notes else ""

    def flash_prebuilt(self) -> None:
        """Flash the ready-made file of the chosen variant."""
        if self._prebuilt is None:
            return
        self.flash_file(str(self._prebuilt), note=self.variant_flash_note())

    def flash_file(self, path: Optional[str] = None, entry: Optional[fm.LibraryEntry] = None,
                   note: str = "") -> None:
        """Flash a ready-made UF2 (no build): pick it, check it, confirm, then flash."""
        if path is None:
            path = file_dialogs.open_file(
                self, "firmware", f"Firmware for the {self.model.short_name}", "UF2 firmware (*.uf2)")
            if not path:
                return
        uf2 = Path(path)
        try:
            desc = fb.inspect_uf2(uf2)
            fb.verify_prebuilt(uf2)  # ready-made firmware must match its SHA256SUMS
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Not Usable Firmware", str(exc))
            return
        warn = ""
        if not fb.uf2_matches_model(uf2, self.model):
            warn = (
                f"\n\nThe file name does not mention the {self.model.short_name}. Firmware for a "
                "different trackball will not work on this one."
            )
        ans = QMessageBox.question(
            self,
            "Flash Firmware File",
            f"Flash {uf2.name} to the {self.model.short_name}?\n\n{desc}\n\n"
            "This replaces the trackball's firmware." + note + warn,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        self.log.clear()
        self._file_mode = True
        self._library_entry = entry
        self._expect_stock = bool(entry and entry.recipe and entry.recipe.stock)
        self._uf2 = uf2
        self._set_busy(True)
        self._say(f"Flashing {desc}")
        self._begin_flash()

    def _begin_flash(self) -> None:
        self._device_gone = False
        pre = fb.find_rp2_mount()
        if pre is not None:
            # It may belong to another device (a second Ploopy, a Pico): never assume
            if not self._confirm_premounted(pre):
                self._fail(f"Cancelled: unplug the other device or eject {pre}, then try again.")
                return
            self._say(f"Using the bootloader drive that was already mounted at {pre}.")
        else:
            self._request_boot()
        self._stage = "wait_rp2"
        self._mount_tried = False
        self._deadline = time.monotonic() + RP2_WAIT_S
        self._timer.start()

    def _manual_boot_steps(self) -> str:
        return MANUAL_BOOT_STEPS.get(self.model.model_id, "hold its boot button while plugging it in.")

    def _request_boot(self) -> None:
        result = self._reboot()
        self._boot_confirming = result == "confirm"
        self._boot_last = None
        self.btn_ask_again.setVisible(False)
        if result == "confirm":
            self._say(
                "Confirm on the trackball: hold any of its buttons for 2 seconds without moving "
                "the ball (within 10 s). The press isn't sent as a click."
            )
        elif result == "off":
            self._say(
                "This firmware was built without the bootloader jump. Put the trackball into "
                "bootloader mode by hand: " + self._manual_boot_steps()
            )
        elif result:
            self._say("Asked the trackball to reboot into its bootloader…")
        else:
            self._say("Put the trackball into bootloader mode: " + self._manual_boot_steps())

    def _ask_boot_again(self) -> None:
        if self._stage == "wait_rp2":
            self._deadline = time.monotonic() + RP2_WAIT_S
            self._request_boot()

    def _watch_boot_confirmation(self) -> None:
        """While the firmware waits for the hold: report it, and offer another try."""
        if not (self._boot_confirming and self._boot_state):
            return
        try:
            state = self._boot_state()
        except Exception:
            state = None
        if state is None or state == self._boot_last:
            return
        self._boot_last = state
        if state == BOOT_HOLDING:
            self._append("  button held: keep holding…\n")
        elif state == BOOT_CONFIRMED:
            self._say("Confirmed on the trackball; it restarts into its bootloader…")
            self._boot_confirming = False
        elif state == BOOT_TIMED_OUT:
            self._boot_confirming = False
            self.btn_ask_again.setVisible(True)
            self.btn_ask_again.setDefault(True)
            self._say(
                "No 2-second hold on the trackball, so it stays as it is. Click \"Ask the "
                "Trackball Again\", or put it into bootloader mode by hand: " + self._manual_boot_steps()
            )

    def _confirm_premounted(self, mnt) -> bool:
        ans = QMessageBox.question(
            self,
            "Bootloader Drive Already Mounted",
            f"A bootloader drive (RPI-RP2) is already mounted at {mnt}.\n\n"
            "It may belong to another device, such as a second trackball or a Raspberry Pi Pico. "
            f"Firmware for the {self.model.short_name} can damage a different board.\n\n"
            f"Copy the {self.model.short_name} firmware to it?",
        )
        return ans == QMessageBox.StandardButton.Yes

    def _target_present(self) -> list:
        return [d for d in list_connected_ploopy_devices() if d.model.model_id == self.model.model_id]

    def _poll(self) -> None:
        if self._stage == "wait_rp2":
            if not self._target_present():
                self._device_gone = True  # in its bootloader (or unplugged)
                self._boot_confirming = False
                self.btn_ask_again.setVisible(False)
            else:
                self._watch_boot_confirmation()
            mnt = fb.find_rp2_mount()
            if mnt is None and not self._mount_tried and fb.rp2_block_device() is not None:
                self._mount_tried = True
                self._say("Bootloader drive found, mounting…")
                try:
                    mnt = fb.try_mount_rp2()
                except Exception as exc:  # udisksctl missing/timeout: keep waiting for KDE
                    self._append(f"  mount failed: {exc}\n")
            if mnt is not None:
                self._timer.stop()
                try:
                    fb.copy_uf2(self._uf2, mnt)
                except OSError as exc:
                    self._fail(f"Copying the firmware to {mnt} failed: {exc}")
                    return
                self._say(f"Flashed {self._uf2.name} to {mnt}. Waiting for the trackball…")
                self._start_device_wait()
            elif time.monotonic() > self._deadline:
                self._fail("Timed out waiting for the RPI-RP2 bootloader drive.")
        elif self._stage == "wait_device":
            now = time.monotonic()
            if now >= self._next_note:
                self._next_note = now + WAIT_NOTE_EVERY_S
                left = max(0, int(self._deadline - now))
                self._append(f"  still waiting for the trackball ({left} s left)…\n")
            found = self._target_present()
            if not found:
                self._device_gone = True
            if found and not self._device_gone:
                # Still the trackball that never left: the firmware went somewhere else
                if time.monotonic() > self._deadline:
                    self._fail(
                        f"The {self.model.short_name} never restarted, so the firmware was probably "
                        "copied to a different device. Check what is plugged in before trying again."
                    )
                return
            # The hidraw node appears before udev has applied its permissions, so the
            # first open can fail with "Permission denied": keep retrying until the deadline.
            if found and self._report_new_firmware(found[0].path, final=time.monotonic() > self._deadline):
                self._timer.stop()
            elif not found and time.monotonic() > self._deadline:
                self._stall(
                    "The firmware was copied, but the trackball hasn't come back yet. Unplug it, plug "
                    "it back in, then click \"I've Replugged It — Check Again\": the firmware check "
                    "and the button-map restore still run. If it never appears, flash the factory firmware."
                )

    def _report_new_firmware(self, path: str, final: bool = False) -> bool:
        """Query the returned trackball. False = not reachable yet, poll again."""
        dev = PloopyDevice(device_path=path, model=self.model)
        try:
            dev.connect()
            tel = CustomChannelClient(dev.xfer).probe_telemetry()
        except HidDeviceError as exc:
            if not final:
                return False
            self._fail(f"The trackball is back but could not be queried: {exc}")
            return True
        finally:
            dev.close()
        if tel is None:
            if self._expect_stock:
                self._say("Trackball is back with Ploopy's stock firmware.")
            elif not self._file_mode:
                self._finish("Trackball is back, but it does not report the KDE custom firmware.")
                return True
            else:
                # a chosen file may well be stock firmware: still reconnect and restore
                self._say("Trackball is back with firmware that is not Kloopy's custom firmware (e.g. stock).")
        else:
            flags = (
                fb.describe_build_flags(tel.build_flags, tel.build_layer_count or 0)
                if tel.build_flags is not None
                else "build flags not reported"
            )
            self._say(f"Trackball is back: custom firmware v{tel.protocol_version} ({flags}).")
            if self._library_entry is not None and tel.recipe_id is not None:
                want = self._library_entry.meta.get("recipe_id")
                if want and tel.recipe_id != want:
                    self._say(f"Note: it reports recipe {tel.recipe_id:08x}, the flashed build is {want:08x}.")
        restore = self.chk_restore.isChecked()
        if self._after_flash is not None:
            if restore:
                self._say("Restoring your button map and macros…")
            try:
                self._say(self._after_flash(restore))
            except Exception as exc:  # report, don't leave the dialog hanging
                self._fail(f"Reconnecting after the flash failed: {exc}")
                return True
        if self._library_entry is not None:
            try:
                fm.mark_flashed(self._library_entry)
            except OSError:
                pass
        self._finish("✔ Done. You can close this window.")
        self.flashed.emit()
        return True

    def _start_device_wait(self) -> None:
        self._stage = "wait_device"
        self._deadline = time.monotonic() + REAPPEAR_WAIT_S
        self._next_note = time.monotonic() + WAIT_NOTE_EVERY_S
        self.btn_retry.setVisible(False)
        self.btn_ask_again.setVisible(False)
        self._timer.start()

    def _stall(self, msg: str) -> None:
        """Waiting gave up, but the job isn't lost: let the user replug and continue."""
        self._timer.stop()
        self._stage = "stalled"
        self._say("⚠ " + msg)
        self.btn_retry.setVisible(True)
        self.btn_retry.setDefault(True)
        self.btn_cancel.setEnabled(True)

    def _retry_wait(self) -> None:
        self._say("Looking for the trackball again…")
        self._device_gone = True  # it was replugged: whatever appears now is the new firmware
        self._start_device_wait()

    def _finish(self, msg: str) -> None:
        self._stage = "done"
        self._timer.stop()
        self.btn_retry.setVisible(False)
        self.btn_ask_again.setVisible(False)
        self._say(msg)
        self._set_busy(False)

    def _fail(self, msg: str) -> None:
        self._stage = "done"
        self._timer.stop()
        self.btn_retry.setVisible(False)
        self.btn_ask_again.setVisible(False)
        self._say("✖ " + msg)
        self._set_busy(False)

    def cancel(self) -> None:
        if self._proc is not None and self._proc.state() != QProcess.ProcessState.NotRunning:
            kill_process_tree(int(self._proc.processId()))  # make -j runs as children of bash
            self._proc.kill()
            self._proc.waitForFinished(3000)
        self._fail("Cancelled.")

    BUSY_STAGES = ("build", "wait_rp2", "wait_device", "stalled")

    def is_busy(self) -> bool:
        return self._stage in self.BUSY_STAGES

    def confirm_stop(self) -> bool:
        """Before closing while busy: explain what stopping now means and ask.
        True = not busy, or the user chose to stop (the run is cancelled)."""
        if not self.is_busy():
            return True
        if self._stage == "build":
            what = "The firmware is still being built. Nothing has been written to the trackball yet."
        elif self._stage == "wait_rp2":
            what = (
                "Kloopy is waiting for the trackball's bootloader drive (RPI-RP2). If you stop now and "
                "the trackball is already in bootloader mode, unplug and replug it to start its "
                "current firmware again."
            )
        else:
            restore = (
                " and put your button map and macros back (the backup is kept in the settings "
                "folder under backups/)"
                if self.chk_restore.isChecked()
                else ""
            )
            what = (
                "The new firmware has been written. Kloopy is waiting for the trackball to come back "
                f"to check it{restore}. If you close now, that doesn't happen."
            )
        ans = QMessageBox.question(
            self,
            "Firmware Flash in Progress",
            what + "\n\nThe trackball can't be damaged by stopping: it can always be flashed again "
            "from its bootloader.\n\nStop and close?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return False
        self.cancel()
        return True

    def closeEvent(self, event) -> None:  # noqa: N802
        if not self.confirm_stop():
            event.ignore()
            return
        super().closeEvent(event)

    def reject(self) -> None:
        """Esc: same question as closing, never a silent hide while the flash runs on."""
        if not self.confirm_stop():
            return
        super().reject()
