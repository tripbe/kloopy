"""The firmware window: choose → check → (QMK build →) backup → bootloader → flash → reconnect."""

from __future__ import annotations

import dataclasses
import datetime
import hashlib
import html
import logging

import re
from pathlib import Path
import time
from typing import Callable, Dict, List, Optional, Tuple

from PyQt6.QtCore import QProcess, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QFont, QTextCursor
from PyQt6.QtWidgets import (
    QComboBox,
    QInputDialog,
    QCheckBox,
    QDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QStackedWidget,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .followed import Followed
from .flash_settings import KeptSettings, gestures_lost, no_place_for, no_place_in_build
from .plain_text import QMessageBox
from .setup_dialog import BuildSetupDialog
from . import file_dialogs
from . import firmware_builder as fb
from . import flash_backup
from . import firmware_list, firmware_log
from . import firmware_manager as fm
from . import firmware_variants as fv
from . import platform_support, resources, trackball_names
from .basic_ui import MAIN_STYLE, heading, muted, short_file_name
from .firmware_page import FirmwareTable
from .help_window import FLASH_STUCK, MAP_GONE, open_help
from .boot_hold import LET_GO, LET_GO_S, BootHoldMixin
from .custom_channel import BOOT_CONFIRMED, CustomChannelClient, LiveTelemetry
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
# a drive that is still there this long after the copy is a new one: the trackball restarts within a second or two
SAME_DRIVE_S = 10

# Manual bootloader steps per model (used when the firmware can't be asked to reboot)
MANUAL_BOOT_STEPS: Dict[str, str] = {
    "aplus": "Unplug the A+, hold Button #1 (lower-left, not a wheel) and plug it back in, then let go.",
    "nano2": "Unplug the Nano 2, hold its button (or bridge the two gold BOOT vias) and plug it back in, then let go.",
    "adept": "Unplug the Adept, hold the bottom-left button (left click) and plug it back in, then let go.",
    # QMK bootmagic key, matrix 0,3 (keyboards/ploopyco/<board>/info.json)
    "classic": "Unplug the Classic, hold the back button (lower left) and plug it back in, then let go.",
    "thumb": "Unplug the Thumb, hold the middle button and plug it back in, then let go.",
    "mouse": "Unplug the Mouse, hold the rear side button (back) and plug it back in, then let go.",
}


# Bootmagic declares the whole memory empty before it starts the bootloader
BOOT_RESETS = ("\n\nHolding the button while plugging in also resets the trackball: its buttons, macros and settings "
               "go back to defaults. Save a profile first (Profiles page), so you can put them back.")

REPLUG_NOTE = "Unplug the trackball and plug it back in to start its current firmware again."
NOT_KLOOPY_NOTE = (
    "With firmware that isn't Kloopy's you can't choose your own gestures or LED colours, the on-screen guide "
    "stays off, and Kloopy can't start flashing by itself: you hold a button while plugging the trackball in, "
    "which also resets its buttons, macros and settings."
)

_children = platform_support.child_pids
kill_process_tree = platform_support.kill_process_tree


PAGE_CHOOSE, PAGE_CHECK, PAGE_FLASH = range(3)
READY, FILE, LIBRARY, BUILD = "ready", "file", "library", "build"  # where the firmware comes from


class BuildFlashDialog(BootHoldMixin, QDialog):
    """New firmware for a model in three steps: choose it, check it, flash it. Not modal.

    reboot_to_bootloader: asks the connected trackball to enter its bootloader; returns
    False when it can't (stock firmware, offline), in which case the user is told how,
    "off" when the firmware was built without the jump, and "confirm" when the firmware
    waits for a 2 s hold of a trackball button (then boot_state() reports BOOT_* states).
    It is only called after the click on Flash, never by turning a page: the hold has 10 s.
    """

    kind = "flash"  # "backup": backup_dialog.py, "copy": copy_dialog.py
    doing = "flashed"
    # emitted after a successful flash, once after_flash (if any) has run
    flashed = pyqtSignal()
    stageChanged = pyqtSignal(str)  # see `stage`

    def __init__(
        self,
        model: DeviceModel,
        reboot_to_bootloader: Callable[[], bool],
        telemetry: Optional[LiveTelemetry] = None,
        backup: Optional[Callable[[], Optional[str]]] = None,
        after_flash: Optional[Callable[[bool], str]] = None,
        parent: Optional[QWidget] = None,
        boot_state: Optional[Callable[[], Optional[int]]] = None,
        withdraw: Optional[Callable[[], None]] = None,
        variant_id: str = "",
        basic: bool = False,
        source: str = "",
        can_backup: Optional[Callable[[], bool]] = None,
        read_settings: Optional[Callable[[], Optional[KeptSettings]]] = None,
        target_path: Optional[Callable[[], Optional[str]]] = None,
        called: Optional[trackball_names.Called] = None,
        macro_use: Optional[Callable[[], Optional[Tuple[int, int]]]] = None,
    ) -> None:
        """backup() keeps the trackball's button map and macros right before flashing and returns
        where (None: the user cancelled; an exception stops the flash). can_backup: whether a
        trackball is connected. after_flash(restore_button_map) reconnects the app and returns a
        result line. variant_id: the ready-made firmware to choose. basic: no building.
        read_settings(): what is on the trackball, to say what the new firmware has no place for.
        source: what to choose first. withdraw(): the trackball stops waiting for the hold.
        target_path(): where the trackball in the main window is, None if it isn't connected.
        macro_use(): bytes its macros use, and bytes there are for them."""
        super().__init__(parent)
        self.model = model
        self.telemetry = telemetry  # of the firmware "on the trackball now"
        self._reboot = reboot_to_bootloader
        self._boot_state = boot_state
        self._withdraw = withdraw
        self._boot_confirming = False
        self._boot_last = None
        self._backup = backup
        self._read_settings = read_settings
        self._macro_use = macro_use
        self._called = called or trackball_names.only_model(model.short_name)
        self._target_path = target_path or (lambda: None)
        self._followed = Followed()
        self._new_build: Tuple[Optional[fm.Recipe], str, bool] = (None, "", False)  # recipe, day, this source
        self._no_place_timer = QTimer(self)  # after the check page is on screen
        self._no_place_timer.setSingleShot(True)
        self._no_place_timer.timeout.connect(self._show_no_place)
        self._can_backup = can_backup or (lambda: backup is not None)
        self._after_flash = after_flash
        self._proc: Optional[QProcess] = None
        self._timer = QTimer(self)
        self._timer.setInterval(POLL_MS)
        self._timer.timeout.connect(self._poll)
        self._backup_file = ""  # the last one made here
        self._stage = "idle"  # idle | build | wait_rp2 | wait_device | stalled | done
        self._deadline = 0.0
        self._mount_in, self._mount_error, self._drive_was_there = 0, "", False
        self._unsure_recipe = False
        self._build_cmd: List[str] = []
        self._next_note = 0.0
        self._uf2: Path = fb.uf2_path(model)  # what gets flashed: the build output or a chosen file
        self._sha = ""  # of that file when it was checked
        self._own_settings = False  # it is a backup that holds a trackball's settings, buttons and macros
        self._want_recipe = 0  # the fingerprint the trackball must report afterwards; 0 = unknown
        self._file_mode = False
        self._succeeded = False
        self._drive_ok: Optional[Path] = None  # the bootloader drive the user said is the right one
        self._device_gone = False
        self._several_drives = False
        self._drive_polls = 0
        self._button_used = True  # a button was held on the way into flashing mode, and may still be
        self._copy_at = 0.0  # not before; 0 = the drive isn't there yet
        self._copied_at = 0.0
        self._drive_left = False  # since the copy
        self._drive_seen = 0  # polls in a row
        self._back_in_bootloader = False  # after the copy: the button was still held
        self._own_settings_lost = False  # ... which erased what came with a backup
        self._basic = basic
        self._setup: Optional[BuildSetupDialog] = None
        # ready-made variants that have a file here, the running one (or the default) first
        self._variants = [
            v for v in fv.variants_for(model.model_id) if fb.prebuilt_uf2(model, v.id) is not None
        ]
        self._running_variant = (
            fv.variant_for_recipe_id(model.model_id, telemetry.recipe_id)
            if telemetry is not None else None
        )
        self._running_date = telemetry.build_date if telemetry is not None else ""
        self._variant: Optional[fv.Variant] = None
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
        self._built = ""  # when the file being flashed says it was built: "2026-12-26 23:43"
        self._expect_stock = False  # the firmware being flashed is Ploopy's stock firmware

        # a window title shows "&" as is; only button and menu texts need "&&"
        self.setWindowTitle(f"Firmware — {self._called.screen}")
        v = QVBoxLayout(self)
        self.lbl_steps = QLabel()
        v.addWidget(self.lbl_steps)
        self.pages = QStackedWidget()
        self.pages.addWidget(self._choose_page(basic))
        self.pages.addWidget(self._check_page(telemetry))
        self.pages.addWidget(self._flash_page(basic))
        v.addWidget(self.pages, stretch=1)

        self.btn_back = QPushButton("Back")
        self.btn_back.clicked.connect(lambda: self._go(PAGE_CHOOSE))
        self.btn_next = QPushButton("Next")
        self.btn_next.setStyleSheet(MAIN_STYLE + "QPushButton:disabled { background: palette(mid); "
                                    "color: palette(placeholder-text); border-color: palette(mid); }")
        self.btn_next.clicked.connect(self.next)
        self.btn_retry = QPushButton("I've Replugged It — Check Again")
        self.btn_retry.setToolTip("Look for the trackball again, then check its firmware and put your buttons, macros and settings back")
        self.btn_retry.clicked.connect(self._retry_wait)
        self.btn_retry.setVisible(False)
        self.btn_ask_again = QPushButton("Ask the Trackball Again")
        self.btn_ask_again.setToolTip("Start another 10 s window to confirm on the trackball")
        self.btn_ask_again.clicked.connect(self._ask_boot_again)
        self.btn_ask_again.setVisible(False)
        self._help_topic = ""
        self.btn_help = QPushButton("Help")
        self.btn_help.setToolTip("What to do now")
        self.btn_help.clicked.connect(lambda: open_help(self._help_topic, self))
        self.btn_help.hide()
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.clicked.connect(self._on_cancel)
        self.btn_close = QPushButton("Close")
        self.btn_close.clicked.connect(self.close)
        row = QHBoxLayout()
        row.addWidget(self.btn_back)
        row.addWidget(self.btn_help)
        row.addStretch(1)
        for b in (self.btn_retry, self.btn_ask_again, self.btn_cancel, self.btn_close, self.btn_next):
            row.addWidget(b)
        v.addLayout(row)

        self._reload_recipes()
        self._show_kind()
        first = next((k for k in (source, READY, FILE) if k in self._sources and self._sources[k].isEnabled()), FILE)
        self._sources[first].setChecked(True)
        self._go(PAGE_CHOOSE)
        self.resize(*((680, 520) if basic else (800, 760)))

    # ---- the three pages ----

    def _choose_page(self, basic: bool) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        which = heading("Which firmware should " + (self._called.screen if self._called.name else
                                                    f"the {self._called.screen}") + " get?")
        which.setTextFormat(Qt.TextFormat.PlainText)  # it can hold the user's name for it
        v.addWidget(which)
        self._sources: Dict[str, QRadioButton] = {}
        self._details = QStackedWidget()
        panels = {READY: self._ready_panel, FILE: self._file_panel, LIBRARY: self._library_panel,
                  BUILD: self._build_panel}
        for key, title in ((READY, "Ready-made by Kloopy"), (FILE, "A firmware file (.uf2) on this computer"),
                           (LIBRARY, "Something kept on this computer: a build, file or backup"),
                           (BUILD, "Build your own, or Ploopy's original firmware")):
            btn = QRadioButton(title)
            self._sources[key] = btn
            v.addWidget(btn)
            panel = panels[key]()
            self._details.addWidget(panel)
            btn.toggled.connect(lambda on, w=panel: on and self._show_source(w))
        self._sources[READY].setVisible(self._prebuilt is not None)
        self._sources[READY].setEnabled(self._prebuilt is not None)
        builds = self.table.row() is not None
        self._sources[LIBRARY].setVisible(builds or not basic)
        self._sources[LIBRARY].setEnabled(builds)
        self._sources[LIBRARY].setToolTip("" if builds else "Nothing kept on this computer yet")
        self._sources[BUILD].setVisible(not basic)
        self.no_tools = QWidget()
        nt = QHBoxLayout(self.no_tools)
        nt.setContentsMargins(24, 0, 0, 0)
        nt.addWidget(muted("Building isn't set up on this computer. The ready-made firmware doesn't need it."), stretch=1)
        self.btn_setup_first = QPushButton("Set Up Building…")
        self.btn_setup_first.clicked.connect(lambda: self._open_setup())
        nt.addWidget(self.btn_setup_first)
        v.addWidget(self.no_tools)
        self._show_build_possible()
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        v.addWidget(line)
        v.addWidget(self._details, stretch=1)
        return page

    def _show_source(self, panel: QWidget) -> None:
        self._details.setCurrentWidget(panel)
        if hasattr(self, "btn_next"):
            self._show_buttons()

    # ---- for the main window, which has one flash window at most ----
    @property
    def stage(self) -> str:
        """idle | build | backup | wait_rp2 | wait_device | stalled | done"""
        return self._stage_now

    @property
    def _stage(self) -> str:
        return self._stage_now

    @_stage.setter
    def _stage(self, stage: str) -> None:
        changed = stage != getattr(self, "_stage_now", "idle")
        self._stage_now = stage
        if changed:
            self.stageChanged.emit(stage)

    def finished_run(self) -> bool:
        return self.pages.currentIndex() == PAGE_FLASH and not self.is_busy()

    def offers(self, source: str) -> bool:
        return not source or not self._sources[source].isHidden()

    def switch_to(self, variant_id: str = "", source: str = "", file: Optional[Path] = None,
                  entry: Optional[fm.LibraryEntry] = None) -> None:
        """Something else was asked for while this window is open: never leaves the check page at the
        choice before. Without any, it stays where it is."""
        if self.is_busy() or not (variant_id or source or file is not None or entry is not None):
            return
        self._go(PAGE_CHOOSE)
        if entry is not None:
            self.check_entry(entry)
            return
        key = FILE if file is not None else READY if variant_id else source
        if not self._sources[key].isEnabled():
            return
        self._sources[key].setChecked(True)
        if file is not None:
            self.check_file(str(file))
        elif variant_id:
            index = self.cmb_variant.findData(variant_id)
            if index >= 0:
                self.cmb_variant.setCurrentIndex(index)
                self.next()

    def check_entry(self, entry: fm.LibraryEntry) -> None:
        """Straight to the check of something in the firmware library."""
        self.table.show_rows([r for r in firmware_list.rows(self.model, tel=self.telemetry) if r.entry is not None],
                             entry.uf2.name)
        self._sources[LIBRARY].setEnabled(True)
        self._sources[LIBRARY].show()
        self._sources[LIBRARY].setChecked(True)
        self.check_file(str(entry.uf2), entry=entry)

    def source(self) -> str:
        return next((k for k, b in self._sources.items() if b.isChecked()), FILE)

    @staticmethod
    def _text_panel(text: str) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 6, 0, 0)
        lbl = QLabel(text)
        lbl.setWordWrap(True)
        v.addWidget(lbl)
        v.addStretch(1)
        return w

    def _file_panel(self) -> QWidget:
        return self._text_panel(
            "Choose a .uf2 file, for example one that you built or downloaded. Kloopy looks into the file "
            "and shows what it finds before anything is flashed.")

    def _library_panel(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 6, 0, 0)
        self.table = FirmwareTable()
        self.table.show_rows([r for r in firmware_list.rows(self.model, tel=self.telemetry) if r.entry is not None])
        self.table.itemDoubleClicked.connect(lambda *_: self.next())
        v.addWidget(self.table)
        v.addWidget(muted("To rename, pin or delete them, use the Firmware page."))
        v.addStretch(1)
        return w

    def _ready_panel(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 6, 0, 0)
        self.cmb_variant = QComboBox()
        for var in self._variants:
            label = var.name
            if self._running_variant and var.id == self._running_variant.id:
                label += "  (running now)"
            self.cmb_variant.addItem(label, var.id)
            self.cmb_variant.setItemData(
                self.cmb_variant.count() - 1, var.description, Qt.ItemDataRole.ToolTipRole
            )
        if self._variant is not None:
            self.cmb_variant.setCurrentIndex(self._variants.index(self._variant))
        self.cmb_variant.currentIndexChanged.connect(self._on_variant_changed)
        v.addWidget(self.cmb_variant)
        self.lbl_variant = QLabel()
        self.lbl_variant.setWordWrap(True)
        v.addWidget(self.lbl_variant)
        v.addStretch(1)
        self._show_variant()
        return w

    def _build_panel(self) -> QWidget:
        model = self.model
        body = QWidget()
        v = QVBoxLayout(body)
        v.setContentsMargins(0, 6, 6, 0)
        rform = QFormLayout()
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
        self.lbl_recipe = muted("")
        self.lbl_recipe.hide()
        rform.addRow("", self.lbl_recipe)
        self.cmb_kind = QComboBox()
        self.cmb_kind.addItem("Kloopy's firmware (options below)", fm.KIND_KLOOPY)
        self.cmb_kind.addItem("Ploopy's original firmware, with VIA", fm.KIND_STOCK)
        self.cmb_kind.setToolTip(
            "Ploopy's original firmware is built from Ploopy's QMK source: the board's default "
            "keymap with VIA. Kloopy's extra settings are not available with it."
        )
        self.cmb_kind.currentIndexChanged.connect(lambda _i: self._show_kind())
        rform.addRow("Firmware:", self.cmb_kind)
        self.cmb_method = QComboBox()
        # what a method needs can be long; it must not make the page wider than the window
        self.cmb_method.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_method.setMinimumContentsLength(20)
        self.cmb_method.currentIndexChanged.connect(lambda _i: self._show_method_note())
        self.btn_setup = QPushButton("Set Up Building…")
        self.btn_setup.setToolTip("What each way of building needs, step by step")
        self.btn_setup.clicked.connect(lambda: self._open_setup(self.cmb_method.currentData() or ""))
        mrow = QHBoxLayout()
        mrow.addWidget(self.cmb_method, stretch=1)
        mrow.addWidget(self.btn_setup)
        rform.addRow("Build with:", mrow)
        self.lbl_method = muted("")
        rform.addRow("", self.lbl_method)
        self._fill_methods()
        v.addLayout(rform)

        self.options_box = QGroupBox("Options that are fixed when the firmware is built")
        form = QFormLayout(self.options_box)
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
        self.btn_defaults = QPushButton("Defaults")
        self.btn_defaults.clicked.connect(self._reset_defaults)
        form.addRow("", self.btn_defaults)
        v.addWidget(self.options_box)
        for text in (
            f"<b>Hardware:</b> {fb.hardware_summary(model)}",
            "<b>Always included:</b> " + ", ".join(fb.COMMON_FEATURES),
            *fb.firmware_notes(model),
        ):
            v.addWidget(muted(text))
        v.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidget(body)
        return scroll

    # ---- the ways to build ----

    def _fill_methods(self, select: str = "") -> None:
        """What can build here now: any of local QMK, a container or the cloud."""
        self._methods = fm.available_methods()
        self.cmb_method.blockSignals(True)
        self.cmb_method.clear()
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
            method = select if select in self._methods else self._methods[0]
            self.cmb_method.setCurrentIndex(self.cmb_method.findData(method))
        self.cmb_method.blockSignals(False)
        self._show_method_note()

    def _show_method_note(self) -> None:
        """Where a cloud build runs: having the GitHub CLI says nothing about being allowed to start one."""
        repo = fm.github_repo() if self._methods and self.cmb_method.currentData() == fm.METHOD_CLOUD else ""
        text = f"Builds run in {repo} on GitHub." if repo else ""
        if repo == resources.DEFAULT_GITHUB_REPO:
            text += " Only its owner can start them there. Everybody else needs their own copy: “Set Up Building…”."
        self.lbl_method.setText(text)
        self.lbl_method.setVisible(bool(text))

    def _show_build_possible(self) -> None:
        self._sources[BUILD].setEnabled(not self._basic and bool(self._methods))
        self.no_tools.setVisible(not self._basic and not self._methods)

    def _open_setup(self, method: str = "") -> None:
        dlg = self._setup = BuildSetupDialog(self, method)
        dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dlg.finished.connect(lambda _r: self._setup_closed())
        dlg.chosen.connect(self._use_method)
        dlg.open()

    def _close_setup(self) -> None:
        if self._setup is not None:
            self._setup.close()

    def _setup_closed(self) -> None:
        """Programs may have been installed, or another fork chosen."""
        self._setup = None
        if not self.is_busy():
            self._fill_methods(self.cmb_method.currentData() or "")
            self._show_build_possible()

    def _use_method(self, method: str) -> None:
        if self.is_busy():
            return
        self._fill_methods(method)
        self._show_build_possible()
        if self._sources[BUILD].isEnabled():
            self._go(PAGE_CHOOSE)  # the check page would still show the choice before
            self._sources[BUILD].setChecked(True)

    def _check_page(self, telemetry: Optional[LiveTelemetry]) -> QWidget:
        from .custom_tabs import running_firmware_text

        body = QWidget()
        v = QVBoxLayout(body)
        v.setContentsMargins(0, 0, 6, 0)
        v.addWidget(heading("Is this right?"))
        now = QGroupBox(f"On {self._called.screen} now".replace("&", "&&") if self._called.name else "On the trackball now")
        nl = QVBoxLayout(now)
        if telemetry is not None:
            text = running_firmware_text(self.model.model_id, telemetry.recipe_id, telemetry.build_date or "",
                                         telemetry.build_time or "")
            if telemetry.build_flags is not None:
                flags = fb.describe_build_flags(telemetry.build_flags, telemetry.build_layer_count or 0)
                text += f"<br><small>{html.escape(flags)}</small>"
        elif self._can_backup():
            text = "Firmware that isn't Kloopy's, for example Ploopy's original."
        else:
            text = "No trackball is connected."
        self.lbl_now = QLabel(text)
        self.lbl_now.setWordWrap(True)
        nl.addWidget(self.lbl_now)
        v.addWidget(now)
        new = QGroupBox("New firmware")
        wl = QVBoxLayout(new)
        self.lbl_new = QLabel()
        self.lbl_new.setWordWrap(True)
        wl.addWidget(self.lbl_new)
        self.lbl_changes = QLabel()
        self.lbl_changes.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_changes.setWordWrap(True)
        wl.addWidget(self.lbl_changes)
        self.lbl_warn = QLabel()
        self.lbl_warn.setWordWrap(True)
        wl.addWidget(self.lbl_warn)
        self.chk_sure = QCheckBox(f"I'm sure this firmware is for the {self.model.short_name}")
        self.chk_sure.toggled.connect(lambda _on: self._show_buttons())
        wl.addWidget(self.chk_sure)
        if self.model.experimental:
            exp = QLabel(
                "<b>Experimental:</b> Kloopy's firmware for the "
                f"{self.model.short_name} builds, but has not been tested on a real one yet. "
                "Keep Ploopy's original firmware at hand."
            )
            exp.setWordWrap(True)
            wl.addWidget(exp)
        v.addWidget(new)
        self.chk_flash = QCheckBox("Flash it after building")
        self.chk_flash.setChecked(True)
        self.chk_flash.toggled.connect(lambda _on: self._show_buttons())
        v.addWidget(self.chk_flash)
        self.chk_restore = QCheckBox(self.RESTORE)
        self.chk_restore.toggled.connect(lambda _on: self._own_settings and self._no_place_timer.start(0))
        self._can_restore = self._can_backup()
        self.chk_restore.setChecked(self._can_restore)
        self.chk_restore.setEnabled(self._can_restore)
        self.chk_restore.setToolTip(
            "Kloopy backs them up right before flashing" if self._can_restore
            else "No trackball connected, so there is nothing to back up")
        v.addWidget(self.chk_restore)
        self.lbl_no_backup = QLabel(
            "<b>No trackball is connected, so nothing can be backed up.</b> To flash it now you hold a button while "
            "plugging it in, and that resets it: its buttons, macros and settings will be lost. To keep them, plug "
            "it in normally before you go on.")
        self.lbl_no_backup.setWordWrap(True)
        self.lbl_no_backup.setVisible(not self._can_restore)
        v.addWidget(self.lbl_no_backup)
        self.lbl_no_place = QLabel()
        self.lbl_no_place.setWordWrap(True)
        self.lbl_no_place.hide()
        v.addWidget(self.lbl_no_place)
        self.lbl_how = QLabel()
        self.lbl_how.setWordWrap(True)
        self.chk_restore.toggled.connect(lambda _on: self._show_how())
        self._show_how()
        v.addWidget(self.lbl_how)
        v.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidget(body)
        return scroll

    def _show_how(self) -> None:
        """What the user has to do after Flash. Only Kloopy's firmware can restart for flashing by itself."""
        if self.telemetry is not None and self.telemetry.boot_mode != "off":
            self.lbl_how.setText(
                "Kloopy backs up the trackball right before flashing and puts back what the flash has reset. If the "
                "trackball asks you to confirm, hold one of its buttons for 2 seconds, then let go. Don't unplug it "
                "until Kloopy says it's done.")
            return
        steps = MANUAL_BOOT_STEPS.get(self.model.model_id, "Unplug it, hold its boot button and plug it back in.")
        after = ("Kloopy makes a backup first and puts your buttons and macros back afterwards."
                 if self._can_restore and self.chk_restore.isChecked() else
                 "Kloopy makes a backup first; the one you chose brings its own buttons, macros and settings."
                 if self._can_restore and self._own_settings else
                 "Kloopy makes a backup first, but you chose not to put it back." if self._can_restore else "")
        self.lbl_how.setText(
            ("<b>The firmware on this trackball can't switch to flashing by itself.</b> " if self._can_restore else "")
            + f"After you click Flash, wait until Kloopy asks for it, then do this within two minutes: {steps} "
            f"This also resets the trackball. {after} Have a second mouse or the keyboard ready.")

    _STEPS = (("build", "Build the firmware"), ("backup", "Back up your buttons, macros and settings"),
              ("wait_rp2", "Restart the trackball for flashing and copy the firmware"),
              ("wait_device", "Wait for the trackball and check its firmware"),
              ("restore", "Put your buttons, macros and settings back"))

    def _flash_page(self, basic: bool) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        self.status = heading("")
        v.addWidget(self.status)
        self.lbl_result = QLabel()
        self.lbl_result.setWordWrap(True)
        self.lbl_result.hide()
        v.addWidget(self.lbl_result)
        self._step = ""
        self._step_mark = ""
        self._step_rows: Dict[str, QLabel] = {}
        for key, _text in self._STEPS:
            self._step_rows[key] = QLabel()
            v.addWidget(self._step_rows[key])
        self.btn_log = QPushButton("Show Details")
        self.btn_log.setCheckable(True)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        mono = QFont("monospace")
        mono.setStyleHint(QFont.StyleHint.Monospace)
        self.log.setFont(mono)
        self.log.setMaximumBlockCount(5000)
        self.log.setMinimumHeight(150)
        self.btn_log.toggled.connect(self.log.setVisible)
        self.btn_log.toggled.connect(lambda on: self.btn_log.setText("Hide Details" if on else "Show Details"))
        v.addWidget(self.btn_log, alignment=Qt.AlignmentFlag.AlignLeft)
        v.addWidget(self.log, stretch=1)
        self.btn_log.setChecked(not basic)
        self.log.setVisible(not basic)
        v.addStretch(0 if not basic else 1)
        return page

    # ---- moving between them ----

    def _go(self, page: int) -> None:
        if self.is_busy():
            return  # a run stays on its page; closing asks first
        self.pages.setCurrentIndex(page)
        names = ("1. Choose", "2. Check", "3. Flash")
        self.lbl_steps.setText("  ›  ".join(
            f"<b>{n}</b>" if i == page else f"<span style='color: gray'>{n}</span>" for i, n in enumerate(names)))
        self._show_buttons()

    def _show_buttons(self) -> None:
        page, busy = self.pages.currentIndex(), self.is_busy()
        building = self.source() == BUILD
        self.btn_back.setVisible(page == PAGE_CHECK or (page == PAGE_FLASH and not busy and not self._succeeded))
        self.btn_back.setText("Back" if page == PAGE_CHECK else "Start Again")
        self.btn_cancel.setVisible(page == PAGE_FLASH and busy)
        self.btn_close.setVisible(not busy)  # Cancel is in its place then
        self.btn_close.setText("Close" if page == PAGE_FLASH else "Cancel")
        self.btn_next.setVisible(page != PAGE_FLASH)
        if page == PAGE_CHOOSE:
            self.btn_next.setText({FILE: "Choose a File…"}.get(self.source(), "Next"))
        else:
            self.btn_next.setText("Flash" if not building else
                                  "Build && Flash" if self.chk_flash.isChecked() else "Build")
        self.btn_next.setEnabled(page == PAGE_CHOOSE or self.chk_sure.isHidden() or self.chk_sure.isChecked())
        if not busy:  # Enter must not cancel a run
            (self.btn_close if page == PAGE_FLASH else self.btn_next).setDefault(True)

    def next(self) -> None:
        """The main button: from the choice to the check, from there to flashing."""
        source = self.source()
        if self.pages.currentIndex() == PAGE_CHECK:
            if source == BUILD:
                self.start()
            else:
                self._flash_checked()
        elif source == READY:
            if self._prebuilt is not None:
                self.check_file(str(self._prebuilt), note=self.variant_flash_note())
        elif source == LIBRARY:
            row = self.table.row()
            if row is not None:
                self.check_file(str(row.uf2), entry=row.entry)
        elif source == BUILD:
            self._check_build()
        else:
            self.check_file()

    RESTORE = "Put my buttons, macros and settings back after flashing"
    RESTORE_OVER_BACKUP = "Keep the buttons, macros and settings that are on the trackball now, not the backup's"

    def brings_settings(self) -> bool:
        """The firmware being flashed holds settings, buttons and macros, and the user wants those."""
        return self._own_settings and not self.chk_restore.isChecked()

    def _set_own_settings(self, on: bool) -> None:
        """Changing between a backup and other firmware starts with what is right for that kind."""
        if on != self._own_settings:
            self._own_settings = on
            self.chk_restore.setText(self.RESTORE_OVER_BACKUP if on else self.RESTORE)
            self.chk_restore.setChecked(self._can_restore and not on)

    def _show_check(self, about: str, warnings: list, unsure: bool = False, building: bool = False) -> None:
        self.lbl_new.setText(about)
        found = firmware_list.compare(self.model, self.telemetry, *self._new_build[:2], macros=self._macro_use)
        if self._own_settings:  # its own macros and layers replace what is there
            found.warnings.clear()
        warnings = [f"<b>{html.escape(w)}</b>" for w in found.warnings] + warnings
        if found.known:
            self.lbl_changes.setText("What changes\n" + "\n".join(f"  •  {c}" for c in found.changes) + self._news(found.news))
        elif self.telemetry is not None and not self._expect_stock:
            self.lbl_changes.setText("Kloopy can't compare this one with what the trackball runs now: it isn't known which "
                                     "options it was built with.")
        else:
            self.lbl_changes.setText("")
        self.lbl_changes.setVisible(bool(self.lbl_changes.text()))
        self.lbl_warn.setText("<br><br>".join(warnings))
        self.lbl_warn.setVisible(bool(warnings))
        self.chk_sure.setChecked(False)
        self.chk_sure.setVisible(unsure)
        self.chk_flash.setVisible(building)
        self.lbl_no_place.hide()
        self._no_place_again = True
        self._show_how()
        self._go(PAGE_CHECK)
        self._no_place_timer.start(0)

    def _show_no_place(self) -> None:
        """Name the settings in use that the new firmware can't store, in the words used after the flash."""
        if self.pages.currentIndex() != PAGE_CHECK or self.is_busy() or not self._can_backup():
            return
        general = "Settings that the new firmware doesn't have stay in the backup."
        recipe, built, current = self._new_build
        if self.brings_settings():
            self.lbl_no_place.hide()
            return
        try:
            kept = self._read_settings() if self._read_settings is not None else None
        except Exception as exc:  # the backup tries again, and stops the flash if it fails too
            if self._no_place_again:  # just plugged in again: it needs a moment
                self._no_place_again = False
                self._no_place_timer.start(1500)
            else:
                self._log_only(f"Could not read the settings: {exc}")
            text = general
        else:
            if kept is None:  # not Kloopy's firmware: no settings to lose
                text = ""
            elif self._expect_stock:
                text = ("Kloopy's settings have no place in this firmware. They stay in the backup."
                        if no_place_for(kept, None) else "")
            elif recipe is None:
                text = general
            else:
                gone, sure = no_place_in_build(kept, recipe.options, built, current)
                text = f"This firmware has no place for: {gone}. They stay in the backup." if gone else ""
                if not sure:
                    text = f"{text} {general}".strip()
            if kept is not None and (self._expect_stock or (
                    recipe is not None and not recipe.options.get("layer_gestures"))):
                text = f"{text} {gestures_lost(kept, 'stay in the backup', self._expect_stock)}".strip()
        self.lbl_no_place.setText(text)
        self.lbl_no_place.setVisible(bool(text))

    def _check_build(self) -> None:
        self._set_own_settings(False)
        recipe = self.current_recipe()
        method = self.cmb_method.currentData() or fm.METHOD_LOCAL
        about = (f"<b>{html.escape(recipe.name)}</b>: {html.escape(fm.describe_recipe(recipe))}"
                 f"<br><small>Built with {html.escape(fm.METHOD_LABELS[method])}.</small>")
        self._expect_stock = recipe.stock
        # GitHub builds what is on GitHub, which may be older than this Kloopy
        self._new_build = (recipe.normalized(self.model), "", method != fm.METHOD_CLOUD)
        self._show_check(about, [NOT_KLOOPY_NOTE] if recipe.stock else [], building=True)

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
        recipe = fm.Recipe(name, self.model.model_id, kind, opts)
        if isinstance(saved, fm.Recipe) and recipe.normalized().recipe_id != saved.normalized().recipe_id:
            recipe.name = f"{name} (changed)"  # not what is saved under that name
        return recipe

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
        if not (isinstance(cur, fm.Recipe) and r.name == cur.name) and not self._may_replace(r):
            return
        path = fm.save_recipe(r)
        self._recipe_note(f"Saved recipe “{r.name}” to {path}")
        self._reload_recipes(select=r.name)

    def _may_replace(self, r: "fm.Recipe") -> bool:
        """Asks when another recipe with other options has this name already."""
        same = [o for o in fm.list_recipes(r.model_id) if o.name == r.name]
        if not same or same[0].recipe_id == r.normalized().recipe_id:
            return True
        return QMessageBox.question(
            self, "Replace Recipe", f"There is already a recipe “{r.name}” with other options. Replace it?"
        ) == QMessageBox.StandardButton.Yes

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
        if not self._may_replace(r):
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
            self._recipe_note(f"Exported recipe to {path}")

    def _recipe_note(self, text: str) -> None:
        self.lbl_recipe.setText(html.escape(text))
        self.lbl_recipe.show()

    def _reset_defaults(self) -> None:
        for opt in fb.options_for(self.model):
            w = self._widgets[opt.key]
            if isinstance(w, QCheckBox):
                w.setChecked(bool(opt.default))
            else:
                w.setValue(int(opt.default))  # type: ignore[union-attr]

    # ---- flow ----

    @staticmethod
    def _news(news: List[str], most: int = 8) -> str:
        if not news:
            return ""
        more = [f"  •  and {len(news) - most} more, see the changelog"] if len(news) > most else []
        return "\n\nNew since the firmware on your trackball\n" + "\n".join([f"  •  {n}" for n in news[:most]] + more)

    def _append(self, text: str) -> None:
        self.log.moveCursor(QTextCursor.MoveOperation.End)
        self.log.insertPlainText(_ANSI_RE.sub("", text))
        self.log.moveCursor(QTextCursor.MoveOperation.End)

    def _say(self, text: str) -> None:
        self._append(("\n" if self.log.toPlainText() else "") + f"▶ {text}\n")
        self.status.setText(text)
        level = logging.WARNING if text.startswith(("✖", "⚠")) else logging.INFO
        get_logger().log(level, f"Firmware: {text}", extra={"device": self._called.log})

    def _show_kind(self) -> None:
        """The build options only count for Kloopy's own firmware."""
        self.options_box.setEnabled(self.cmb_kind.currentData() != fm.KIND_STOCK)

    def _set_step(self, key: str, mark: str = "▶") -> None:
        """key: the step that runs now (or "done"); everything before it is finished."""
        self._step, self._step_mark = key, mark
        keys = [k for k, _t in self._STEPS]
        now = keys.index(key) if key in keys else len(keys)
        flash = self._file_mode or self.chk_flash.isChecked()
        hidden = {"build"} if self._file_mode else set()
        if not flash:
            hidden |= set(keys[1:])
        if not self._can_restore:
            hidden.add("backup")
        if not (self._can_restore and self.chk_restore.isChecked()):
            hidden.add("restore")
        for i, (k, text) in enumerate(self._STEPS):
            sign = "✔" if i < now else mark if i == now else "○"
            self._step_rows[k].setText(f"{sign}  {text}")
            self._step_rows[k].setVisible(k not in hidden)

    def _start_run(self, stage: str) -> None:
        """To the last page, before anything happens."""
        self.log.clear()
        self.lbl_result.hide()
        self._succeeded = False
        self._offer_help("")
        self._go(PAGE_FLASH)
        self._stage = stage
        self._set_step(stage)
        self._show_buttons()

    def start(self) -> None:
        self._file_mode = self._unsure_recipe = False
        self._start_run("build")
        self._library_entry = None
        self._built = ""
        recipe = self.current_recipe()
        method = self.cmb_method.currentData() or fm.METHOD_LOCAL
        self._build_recipe, self._build_method = recipe, method
        self._expect_stock = recipe.stock
        self._uf2 = fm.output_uf2(self.model, recipe)
        # The cloud build gets the recipe as JSON; the installed app's bundle is read-only
        frozen_cloud = resources.FROZEN and method == fm.METHOD_CLOUD
        try:
            kdir = None if frozen_cloud else fm.prepare_build(self.model, recipe)
            cmd = fm.build_command(self.model, recipe, method)
            cwd = str(fm.method_cwd(method))
        except (OSError, ValueError) as exc:
            self._fail(f"The build couldn't start: {exc}", "")
            return
        self._build_cmd = cmd
        if kdir is not None:
            self._say(f"Wrote build options (recipe {recipe.recipe_id:08x}) to {kdir}/build_opts.*")
        self._say(f"Building {fm.describe_recipe(recipe)} with {fm.METHOD_LABELS[method]}")
        if fm.platform_note(method):
            self._say(fm.platform_note(method))
        self._proc = QProcess(self)
        self._proc.setWorkingDirectory(cwd)
        self._proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self._proc.readyReadStandardOutput.connect(
            lambda: self._append(bytes(self._proc.readAllStandardOutput()).decode(errors="replace"))
        )
        self._proc.finished.connect(self._on_build_finished)
        self._proc.errorOccurred.connect(self._on_build_error)
        self._proc.start(cmd[0], cmd[1:])

    def _on_build_error(self, error) -> None:
        if error == QProcess.ProcessError.FailedToStart and self._stage == "build":  # finished doesn't come then
            self._fail(f"The build couldn't start: {self._proc.errorString()}", "")

    def _on_build_finished(self, code: int, _status) -> None:
        if self._stage != "build":
            return
        if code != 0:
            self._fail(f"Build failed (exit {code}). See the log above.", "")
            return
        uf2 = self._uf2
        try:  # local, container and cloud builds get the same check as a chosen file
            found = fb.check_firmware_file(uf2, self.model)
            self._sha, self._want_recipe, self._built = found.sha256, found.recipe_id or 0, found.built
            want = self._build_recipe.recipe_id if self._build_recipe is not None and not self._expect_stock else None
            if want is not None and found.recipe_id not in (None, want):
                raise ValueError(
                    "it has other options than the ones chosen here. "
                    + ("Your copy of Kloopy on GitHub is probably older than this Kloopy and doesn't know one of them. "
                       "“Set Up Building…” shows how to update it." if self._build_method == fm.METHOD_CLOUD
                       else "Another build may have been running."))
            self._say(f"Build OK: {found.about}")
        except (OSError, ValueError) as exc:
            self._fail(f"The build didn't produce usable firmware: {exc}", "")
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
            self._finish("✔ Built and kept in the library. Flash it later: “Something kept on this computer”.")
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
        built = fb.prebuilt_date(self.model.model_id, self._variant.id)
        when = f" Built on {built}." if built else ""
        self.lbl_variant.setText(
            f"{text}<br><small>{self._prebuilt.name}.{when}</small>"
        )
        self.lbl_variant.setToolTip(f"{self._prebuilt}\n{origin}")
        self.cmb_variant.setToolTip(self._variant.description)

    def variant_flash_note(self) -> str:
        """What to know before flashing the chosen variant."""
        var = self._variant
        if var is None:
            return ""
        notes = []
        if var.experimental:
            notes.append(f"“{var.name}” is experimental: it may change or have bugs.")
        ready = fb.prebuilt_date(self.model.model_id, var.id)
        if ready and self._running_date and ready < self._running_date:
            notes.append("This is older than what the trackball runs now, so newer settings may be missing from it.")
        was = self._running_variant
        layout_change = var.changes_layout != (was.changes_layout if was else False)
        if layout_change:
            notes.append(
                "This changes the size of the button map, so the firmware starts with an empty one. "
                "Kloopy backs up your buttons, macros and settings first and puts them back afterwards "
                "(keep “Put my buttons, macros and settings back” ticked)."
            )
        return "\n\n".join(notes)

    def _about_file(self, found: fb.FirmwareFile, entry: Optional[fm.LibraryEntry]) -> str:
        """What a firmware file is, in a few words."""
        small = f"<br><small>{html.escape(found.about)}</small>"
        if self._variant is not None and found.path == self._prebuilt:
            built = fb.prebuilt_date(self.model.model_id, self._variant.id)
            when = f", built on {built}" if built else ""
            return f"<b>{html.escape(self._variant.name)}</b>, ready-made by Kloopy{when}.{small}"
        if entry is not None and entry.from_trackball:
            return f"<b>{html.escape(entry.summary())}</b>{small}"
        if entry is not None and entry.from_ready:
            return f"<b>{html.escape(entry.summary())}</b>{small}"
        if entry is not None and entry.from_file:
            small = f"<br><small>{html.escape(entry.summary())}</small>{small}"
        elif entry is not None:
            return f"<b>Your earlier build:</b> {html.escape(entry.summary())}{small}"
        rid = found.recipe_id
        if rid is None:
            return ("<b>Not Kloopy's firmware</b>, as far as Kloopy can tell: Ploopy's original, another "
                    f"project's, or Kloopy's from before 20 December 2026.{small}")
        var = fv.variant_for_recipe_id(self.model.model_id, rid) if rid else None
        mine = fm.find_by_recipe_id(self.model.model_id, rid) if rid else None
        if var is not None:
            what = f"with the options of “{html.escape(var.name)}”"
        elif mine is not None and mine.recipe is not None:
            what = f"with your recipe “{html.escape(mine.recipe.name)}”"
        else:
            what = f"a custom build (recipe {rid:08x})" if rid else "a custom build without a recorded recipe"
        return f"<b>Kloopy's firmware</b>, {what}.{small}"

    def check_file(self, path: Optional[str] = None, entry: Optional[fm.LibraryEntry] = None,
                   note: str = "") -> None:
        """Look into a UF2 file (ask for one without `path`) and show what it is. Nothing is
        flashed before the click on Flash."""
        if path is None:
            path = file_dialogs.open_file(
                self, "firmware", f"Firmware for the {self.model.short_name}", "UF2 firmware (*.uf2)")
            if not path:
                return
        uf2 = Path(path)
        try:
            found = fb.check_firmware_file(uf2, self.model)
            fb.verify_prebuilt(uf2)  # ready-made firmware must match its SHA256SUMS
            own_settings = flash_backup.settings_in(uf2)
            if entry is not None and entry.meta.get("uf2_sha256") not in (None, "", found.sha256):
                raise ValueError(f"The kept copy of {entry.title} has changed since it was stored, so it can't be trusted.")
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Not Usable Firmware", str(exc))
            return
        if entry is not None and entry.meta.get("reported"):
            # a backup can hold remains of older firmware, marks included: what the trackball said counts
            recipe, built = int(entry.meta.get("recipe_id") or 0), str(entry.meta.get("built_at") or "")
            found = dataclasses.replace(found, recipe_id=recipe if recipe or built else None, built=built)
        # built here, or shipped with Kloopy; a file from disk stays somebody's file when it is kept
        own = uf2 == self._prebuilt or (entry is not None and not entry.from_file)
        stock = bool(entry and entry.recipe and entry.recipe.stock)
        warnings = [html.escape(n) for n in note.split("\n\n") if n]
        backup = entry is not None and entry.from_trackball
        if own_settings:
            name = html.escape(self.model.short_name)
            warnings.append(
                f"<b>This backup brings its own settings, buttons and macros.</b> They replace what is on the "
                f"trackball now; Kloopy backs that up first. They belong to the {name} the backup was made from: another "
                f"{name} becomes a copy of it.")
        if stock or (found.recipe_id is None and (backup or not own)):
            warnings.append(NOT_KLOOPY_NOTE)
        if not own:
            if not found.fits:
                warnings.append("<b>Kloopy can't tell which trackball this file is for.</b> Firmware for a "
                                "different one won't work.")
            if not found.chip_known:
                warnings.append("The file doesn't say which chip it is for.")
            warnings.append("These checks catch mistakes; they can't show that a file is safe. Only flash files "
                            "from people you trust.")
        self._set_own_settings(own_settings)
        self._file_mode = True
        # an exported backup: what the trackball had said about its firmware stayed in the library
        self._unsure_recipe = own_settings and not (entry is not None and entry.meta.get("reported"))
        self._library_entry = entry
        self._expect_stock = stock
        self._uf2 = uf2
        self._sha = found.sha256
        self._built = found.built
        self._want_recipe = found.recipe_id or int((entry.meta.get("recipe_id") if entry else 0) or 0)
        if stock:
            self._want_recipe = 0
        self._new_build = self._known_build(found, entry)
        self._show_check(self._about_file(found, entry), warnings,
                         unsure=not own and not (found.fits and found.chip_known))

    def _known_build(self, found: fb.FirmwareFile, entry: Optional[fm.LibraryEntry]):
        """The build options of a firmware file and the day it was built, as far as they are known."""
        built = found.built
        recipe = entry.recipe if entry is not None and not entry.from_file else None
        if found.path == self._prebuilt and self._variant is not None:
            recipe = self._variant.recipe(self.model.model_id)
            built = built or fb.prebuilt_date(self.model.model_id, self._variant.id)
        elif recipe is not None:
            built = built or entry.built_at
        elif found.recipe_id:
            variant = fv.variant_for_recipe_id(self.model.model_id, found.recipe_id)
            same = None if variant else fm.find_by_recipe_id(self.model.model_id, found.recipe_id)
            recipe = variant.recipe(self.model.model_id) if variant else same.recipe if same else None
        return (recipe.normalized(self.model) if recipe is not None else None), built, False

    def _flash_checked(self) -> None:
        """Flash the file shown on the check page."""
        self._start_run("backup" if self._can_backup() else "wait_rp2")
        self._say(f"Flashing {short_file_name(self._uf2.name)}")
        self._begin_flash()

    def _backup_now(self) -> bool:
        """Keep the buttons and macros as they are now, not as they were when the window opened."""
        if not self._can_backup():
            if self._can_restore:
                self._fail("The trackball is no longer connected, so it can't be backed up. Nothing was "
                           "flashed. Plug it in normally and start again; or to flash without a backup, close "
                           "this window and open it again.")
                return False
            return True
        if not self._can_restore:  # plugged in since the window opened
            self._can_restore = True
            self.chk_restore.setEnabled(True)
            self.chk_restore.setChecked(not self._own_settings)
            self.lbl_no_backup.hide()
        self._stage = "backup"
        self._set_step("backup")
        try:
            path = self._backup() if self._backup is not None else None
        except Exception as exc:  # whatever went wrong: no backup, no flash
            self._fail(f"The trackball couldn't be backed up, so nothing was flashed: {exc}")
            return False
        if path is None:
            self._fail("Cancelled. Nothing was flashed.", "")
            return False
        self._backup_file = path
        self._append(f"  backup: {path}\n")
        return True

    def _begin_flash(self) -> None:
        self._device_gone = False
        self._mount_in, self._mount_error = 0, ""
        # One waiting there unmounted counts as one that was there before, too
        self._drive_was_there = fb.find_rp2_mount() is None and fb.rp2_block_device() is not None
        if self._drive_was_there:
            self._mount_drive()
        self._drive_ok = None
        self._several_drives = False
        self._drive_polls = 0
        self._button_used = True
        self._copy_at = 0.0
        problem = self._followed.start(self._same_model(), self._target_path(), away=self._in_bootloader_already())
        if problem:
            self._fail(f"{problem} Nothing was flashed.", "")
            return
        if not self._backup_now():
            return
        self._stage = "wait_rp2"
        self._set_step("wait_rp2")
        pre = fb.find_rp2_mount()
        if len(fb.find_rp2_mounts()) > 1:
            self._fail("More than one bootloader drive (RPI-RP2) is connected, so Kloopy can't tell which is the "
                       "trackball's. Nothing was flashed. Unplug the other devices, then start again.")
            return
        if pre is not None:
            # It may belong to another device (a second Ploopy, a Pico): never assume
            if not self._confirm_premounted(pre):
                self._fail(f"Cancelled: unplug the other device or eject {pre}, then try again.")
                return
            self._drive_ok = pre
            self._button_used = False
            self._say(f"Using the bootloader drive that was already mounted at {pre}.")
        else:
            self._request_boot()
        self._deadline = time.monotonic() + RP2_WAIT_S
        self._timer.start()

    def _mount_drive(self) -> Optional[Path]:
        """Where nothing mounts drives by itself. The first try can come too early, so try now and then."""
        self._mount_in -= 1
        if self._mount_in > 0:
            return None
        self._mount_in = 4
        if not self._mount_error:
            self._say("Bootloader drive found, mounting…")
        try:
            return fb.try_mount_rp2()
        except Exception as exc:  # udisksctl missing/timeout: keep waiting for KDE
            if str(exc) != self._mount_error:
                self._mount_error = str(exc)
                self._append(f"  mount failed: {exc}\n")
            return None

    def _drive_is_ours(self, mnt: Path) -> bool:
        """Whether to copy to the bootloader drive that appeared. It is the trackball's if the
        trackball left just before; otherwise ask, since other boards use such a drive too."""
        if len(fb.find_rp2_mounts()) > 1:
            if not self._several_drives:
                self._several_drives = True
                self._say("More than one bootloader drive (RPI-RP2) is connected. Unplug the devices that aren't "
                          "the trackball; Kloopy waits.")
            return False
        if mnt == self._drive_ok or (self._device_gone and not self._several_drives and not self._drive_was_there):
            return True
        self._drive_polls += 1
        if self._drive_polls < 4 and not self._several_drives and not self._drive_was_there:
            return False  # the system may still list the trackball that just left
        self._timer.stop()  # no polling behind the question
        ok = self._confirm_premounted(mnt)
        if self._stage != "wait_rp2":
            return False
        if not ok:
            self._fail(f"Cancelled: unplug the other device or eject {mnt}, then try again.")
            return False
        self._drive_ok = mnt
        self._deadline = time.monotonic() + RP2_WAIT_S
        self._timer.start()
        return False  # look again: the drive may have gone during the question

    def _copy_firmware(self, mnt: Path) -> bool:
        """Copy the checked file, if it is still the same one."""
        try:
            same = hashlib.sha256(self._uf2.read_bytes()).hexdigest() == self._sha
        except OSError as exc:
            self._fail(f"{self._uf2.name} can't be read any more, so nothing was flashed: {exc}. {REPLUG_NOTE}")
            return False
        if not same:
            self._fail(f"{self._uf2.name} has changed since Kloopy checked it, so nothing was flashed. {REPLUG_NOTE}")
            return False
        try:
            fb.copy_uf2(self._uf2, mnt)
        except OSError as exc:
            self._fail(f"Copying the firmware to {mnt} failed: {exc}")
            return False
        return True

    def _manual_boot_steps(self) -> str:
        steps = MANUAL_BOOT_STEPS.get(self.model.model_id, "hold its boot button while plugging it in.")
        if not self._backup_file:
            after = "There is no backup, so its buttons, macros and settings will be lost."
        elif self.brings_settings():
            after = "The firmware you chose brings its own buttons, macros and settings."
        elif self.chk_restore.isChecked():
            after = "Kloopy puts your buttons, macros and settings back afterwards."
        else:
            after = "You chose not to put your buttons, macros and settings back; they stay in the backup."
        return f"{steps} Holding the button while plugging in also resets the trackball. {after}"

    def _request_boot(self) -> None:
        result = self._ask_for_hold()
        self._button_used = result is not True
        if result == "confirm":
            return
        if result == "off":
            self._say(
                "This firmware was built without the bootloader jump. Put the trackball into "
                "bootloader mode by hand: " + self._manual_boot_steps()
            )
        elif result:
            self._say("Asked the trackball to reboot into its bootloader…")
        else:
            self._say("Put the trackball into bootloader mode: " + self._manual_boot_steps())

    def _or_by_hand(self) -> str:
        return ", or put it into bootloader mode by hand: " + self._manual_boot_steps()

    def _button_let_go(self) -> bool:
        """The drive is there: time to let go before the copy restarts the trackball."""
        if not self._button_used:
            return True
        if not self._copy_at:
            self._copy_at = time.monotonic() + LET_GO_S
            self._append("  the bootloader drive is there; copying in a moment\n")
            self._say(LET_GO)
        return time.monotonic() >= self._copy_at

    def _ask_boot_again(self) -> None:
        if self._stage == "wait_rp2":
            self._deadline = time.monotonic() + RP2_WAIT_S
            self._request_boot()

    def _confirm_premounted(self, mnt) -> bool:
        ans = QMessageBox.question(
            self,
            "Bootloader Drive Already Mounted",
            f"A bootloader drive (RPI-RP2) is already mounted at {mnt}.\n\n"
            "It may belong to another device, such as a second trackball or a Raspberry Pi Pico. "
            f"Firmware for the {self.model.short_name} can damage a different board.\n\n"
            f"Copy the firmware for {self._called.screen} to it?",
        )
        return ans == QMessageBox.StandardButton.Yes

    def _same_model(self) -> list:
        return [d for d in list_connected_ploopy_devices() if d.model.model_id == self.model.model_id]

    def _in_bootloader_already(self) -> bool:
        """The trackball isn't in the window and a drive is there: what is connected are other ones."""
        return not self._can_backup() and bool(fb.find_rp2_mounts() or fb.rp2_block_device() is not None)

    def _target_present(self) -> list:
        """The trackball being flashed, never another one of its model."""
        return self._followed.among(self._same_model())

    def _poll(self) -> None:
        if self._stage == "wait_rp2":
            if not self._target_present():
                self._device_gone = True  # in its bootloader (or unplugged)
                self._boot_confirming = False
                self.btn_ask_again.setVisible(False)
            else:
                self._device_gone = False  # back without a copy: a drive that appears now isn't its own
                self._watch_boot_confirmation()
            mnt = fb.find_rp2_mount()
            if mnt is None and fb.rp2_block_device() is not None:
                mnt = self._mount_drive()
            elif mnt is None:
                self._drive_was_there = False  # that one is gone
            if mnt is None:
                self._copy_at = 0.0
            if mnt is not None and self._drive_is_ours(mnt) and self._button_let_go():
                self._timer.stop()
                if not self._copy_firmware(mnt):
                    return
                self._say(f"Flashed {short_file_name(self._uf2.name)} to {mnt}. Waiting for the trackball… "
                          "Don't press its buttons yet.")
                self._copied_at, self._drive_seen = time.monotonic(), 0
                self._drive_left = self._back_in_bootloader = self._own_settings_lost = False
                self._start_device_wait()
            # with the drive there, the time to let go of the button counts too
            elif self._stage == "wait_rp2" and time.monotonic() > max(self._deadline, self._copy_at + 1):
                self._fail("Timed out waiting for the RPI-RP2 bootloader drive."
                           + (f" It was there, but couldn't be mounted: {self._mount_error}" if self._mount_error else ""))
        elif self._stage == "wait_device":
            now = time.monotonic()
            found = self._target_present()
            if self._watch_for_the_drive(bool(found)):
                return
            if now >= self._next_note:
                self._next_note = now + WAIT_NOTE_EVERY_S
                left = max(0, int(self._deadline - now))
                self._append(f"  still waiting for the trackball ({left} s left)…\n")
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
                    "and putting your settings back still run. If it never appears, flash the factory firmware."
                )

    def _watch_for_the_drive(self, found: bool) -> bool:
        """After the copy. True: the trackball is in flashing mode again, because the button was still held
        when the new firmware started. That lasts until the user replugs it, so there is no time limit; and
        nothing is copied again, since the firmware is on it."""
        if found:
            if self._back_in_bootloader:
                self._back_in_bootloader = False
                self._deadline = time.monotonic() + REAPPEAR_WAIT_S
                self._say("The trackball is back. Checking it…")
            return False
        if self._back_in_bootloader:
            return True
        if not (fb.find_rp2_mounts() or fb.rp2_block_device() is not None):
            self._drive_left, self._drive_seen = True, 0
            return False
        self._drive_seen += 1
        if self._drive_seen < 2:
            return False
        if not self._drive_left and time.monotonic() - self._copied_at < SAME_DRIVE_S:
            return False
        self._back_in_bootloader = self._device_gone = True
        self._own_settings_lost = self.brings_settings()
        after = (" This has reset the settings, buttons and macros that came with the backup: flash the backup again "
                 "afterwards." if self._own_settings_lost else
                 " Kloopy then puts your buttons, macros and settings back from the backup."
                 if self._can_restore and self.chk_restore.isChecked() else
                 " This has reset its settings; they are in the backup." if self._backup_file else
                 " This has reset its settings.")
        self._say("⚠ Let go of the button, unplug the trackball and plug it in again without holding a button. "
                  "The button was probably still held when the new firmware started, so it went back into flashing "
                  f"mode. The new firmware is on it.{after}")
        return True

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
        problem = ""
        if tel is None:
            if self._expect_stock:
                self._say("Trackball is back with Ploopy's stock firmware.")
            elif (self._want_recipe and not self._unsure_recipe) or not self._file_mode:
                problem = "The trackball is back, but without Kloopy's firmware, which the file has."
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
            if self._expect_stock:
                problem = "The trackball is back, but it still runs Kloopy's firmware."
            elif self._want_recipe and tel.recipe_id != self._want_recipe and self._unsure_recipe:
                self._say("Its firmware doesn't say the same as the file. A backup file can hold remains of older "
                          "firmware, so Kloopy can't check this one.")
            elif self._want_recipe and tel.recipe_id != self._want_recipe:
                has = f"{tel.recipe_id:08x}" if tel.recipe_id else "none"
                problem = ("The trackball is back, but with different firmware than the file "
                           f"(recipe {has} instead of {self._want_recipe:08x}).")
            else:
                problem = self._still_old_build(tel.build_date, tel.build_time)
        if not problem:
            self._remember_flash(tel)  # before the window reconnects and shows it
        restore = self.chk_restore.isChecked()
        result = ""
        self._set_step("restore")
        if self._after_flash is not None:
            if restore:
                self._say("Putting back what the flash has reset…")
            try:
                result = self._after_flash(restore)
                if self.brings_settings() and not self._own_settings_lost:
                    result += " The trackball has the settings, buttons and macros from the backup."
                self._say(result)
            except Exception as exc:  # report, don't leave the dialog hanging
                self._fail(f"Reconnecting after the flash failed: {exc}", MAP_GONE)
                return True
        self.lbl_result.setText(html.escape(result))
        self.lbl_result.setVisible(bool(result))
        if problem:
            self._set_step("wait_device", "⚠")
            self._finish(f"⚠ {problem} The new firmware may not have been written. Start again to retry.", FLASH_STUCK)
            return True
        self._succeeded = True
        if self._own_settings_lost:
            self._finish("⚠ The firmware is flashed, but the settings, buttons and macros that came with the backup were "
                         "reset. Flash the backup again, and let go of the button when Kloopy says so.")
        elif "NOT restored" in result:
            self._set_step("restore", "⚠")
            self._finish("⚠ The firmware is flashed, but not everything was put back.", MAP_GONE)
        else:
            self._set_step("done")
            self._finish(f"✔ Done{': ' + self._called.name + ' has its new firmware' if self._called.name else ''}. "
                         "You can close this window.")
        self.flashed.emit()
        return True

    def _remember_flash(self, tel: Optional[LiveTelemetry]) -> None:
        """After a flash that worked: note what was flashed, and keep a file from disk. The flash stays
        good when this fails, whatever the reason."""
        entry, name, file = self._library_entry, "", self._uf2.name
        if self._file_mode and entry is None and self._uf2 == self._prebuilt:
            source, name = firmware_log.READY, self._variant.name if self._variant is not None else ""
        elif entry is None and self._file_mode:
            source = firmware_log.FILE
        elif entry is not None and entry.from_file:
            source, file = firmware_log.FILE, entry.name
        elif entry is not None and entry.from_ready:
            source, file, name = firmware_log.READY, entry.name, entry.title
        else:
            source = firmware_log.LIBRARY
            recipe = entry.recipe if entry is not None else self._build_recipe
            name = recipe.name if recipe is not None else ""
            file = entry.name if entry is not None else file
        try:
            here = self._target_present()
            if len(here) == 1:
                firmware_log.record(self.model.model_id, here[0].serial, file, self._sha, source, tel, name)
            else:
                self._append("  not noted which trackball got this file: more than one is connected\n")
        except Exception as exc:
            self._log_only(f"Could not note what was flashed: {exc}")
        try:
            if source == firmware_log.FILE and entry is None:
                entry = fm.add_file_to_library(fb.check_firmware_file(self._uf2, self.model), self.model.model_id)
                self._append(f"  kept in the firmware library: {entry.name}\n")
            elif source == firmware_log.READY and entry is None:  # the next Kloopy brings other ready-made files
                entry = fm.add_file_to_library(
                    fb.check_firmware_file(self._uf2, self.model), self.model.model_id, source=fm.FROM_READY,
                    title=name.replace(" (experimental)", ""),
                    recipe=self._variant.recipe(self.model.model_id).to_json())
            if entry is not None:
                fm.mark_flashed(entry)
        except Exception as exc:
            self._log_only(f"Could not keep the file in the firmware library: {exc}")

    def _log_only(self, text: str) -> None:
        self._append(f"  {text}\n")
        get_logger().warning(f"Firmware: {text}", extra={"device": self._called.log})

    def _file_date(self) -> str:
        """The day the firmware being flashed was built ("2026-12-25"), "" when nothing says so."""
        if self._built:
            return self._built[:10]
        if self._library_entry is not None:
            return self._library_entry.built_at[:10]
        if self._variant is not None and self._prebuilt is not None and self._uf2 == self._prebuilt:
            return fb.prebuilt_date(self.model.model_id, self._variant.id)
        return ""

    def _still_old_build(self, date: str, clock: str = "") -> str:
        """The same recipe can be an older build. `date`, `clock`: what the trackball reports now. If it
        and the file both say when they were built, to the minute, that settles it. Otherwise a problem
        only when it is sure: the trackball reports the date it had before, and the file is from
        another day (a day's difference can be the time zone of the computer that built it)."""
        if self._built and date and clock:
            if f"{date} {clock}" == self._built:
                return ""
            return (f"The trackball is back, but it runs the build from {date} {clock}, "
                    f"not the one from {self._built}.")
        want = self._file_date()
        try:
            file_day = datetime.date.fromisoformat(want)
            if not date:  # firmware since then reports its date
                old = file_day > datetime.date.fromisoformat(fb.REPORTS_DATE_SINCE)
            else:
                old = (date == self._running_date
                       and abs((file_day - datetime.date.fromisoformat(date)).days) > 1)
        except ValueError:  # no date to compare
            return ""
        if not old:
            return ""
        runs = f"the build from {date}" if date else "a build that is too old to report its date"
        return f"The trackball is back, but it still runs {runs}, not the one from {want}."

    def _start_device_wait(self) -> None:
        self._stage = "wait_device"
        self._set_step("wait_device")
        self._deadline = time.monotonic() + REAPPEAR_WAIT_S
        self._next_note = time.monotonic() + WAIT_NOTE_EVERY_S
        self.btn_retry.setVisible(False)
        self.btn_ask_again.setVisible(False)
        self._timer.start()

    def _offer_help(self, topic: str) -> None:
        """The Help button on the last page, for this topic; "" hides it."""
        self._help_topic = topic
        self.btn_help.setVisible(bool(topic))

    def _stall(self, msg: str) -> None:
        """Waiting gave up, but the job isn't lost: let the user replug and continue."""
        self._timer.stop()
        self._stage = "stalled"
        self._say("⚠ " + msg)
        self._offer_help(FLASH_STUCK)
        self.btn_retry.setVisible(True)
        self.btn_retry.setDefault(True)

    def _retry_wait(self) -> None:
        self._say("Looking for the trackball again…")
        self._offer_help("")
        self._device_gone = True  # it was replugged: whatever appears now is the new firmware
        self._drive_left, self._back_in_bootloader = True, False
        self._start_device_wait()

    def _finish(self, msg: str, help_topic: str = "") -> None:
        self._stage = "done"
        self._offer_help(help_topic)
        self._timer.stop()
        self.btn_retry.setVisible(False)
        self.btn_ask_again.setVisible(False)
        self._say(msg)
        if self._step == "build":
            self._set_step("backup")
        self._show_buttons()

    def _fail(self, msg: str, help_topic: str = FLASH_STUCK) -> None:
        if self._stage == "wait_rp2" and self._device_gone and self._backup_file:
            # holding the button while plugging in may have reset it, and the next backup would hold that
            msg += (f" If its buttons or settings are gone then, import the backup {Path(self._backup_file).name} "
                    "before you flash again (Profiles page, Backups).")
        self._stage = "done"
        self._offer_help(help_topic)
        self._timer.stop()
        self.btn_retry.setVisible(False)
        self.btn_ask_again.setVisible(False)
        self._say("✖ " + msg)
        self._set_step(self._step, "✖")
        self.btn_log.setChecked(True)
        self._show_buttons()

    def cancel(self) -> None:
        if self._proc is not None and self._proc.state() != QProcess.ProcessState.NotRunning:
            fm.stop_container(self._build_cmd)
            kill_process_tree(int(self._proc.processId()))  # make -j runs as children of bash
            self._proc.kill()
            self._proc.waitForFinished(3000)
            if self._stage == "build" and self._build_method == fm.METHOD_CLOUD:
                stopped = fm.stop_cloud_build(self._build_cmd, self.log.toPlainText())
                self._fail("Cancelled. Nothing was flashed. " + (
                    "The build on GitHub was stopped too." if stopped else
                    "If the build has started on GitHub, it goes on there; it doesn't touch your trackball."), "")
                return
        if self._stage in ("wait_device", "stalled"):
            restore = self._can_restore and self.chk_restore.isChecked()
            self._fail("Cancelled. The new firmware is already on the trackball, but Kloopy didn't check it"
                       + (" or put your buttons, macros and settings back. They are kept under backups/ in the settings folder."
                          if restore else "."), MAP_GONE if restore else FLASH_STUCK)
        elif self._stage == "wait_rp2" and self._device_gone:
            self._fail(f"Cancelled. Nothing was flashed. {REPLUG_NOTE}")
        else:
            confirmed = self._boot_confirming and self._boot_last == BOOT_CONFIRMED
            self._withdraw_hold()
            self._fail("Cancelled. Nothing was flashed." + (
                f" If the trackball still starts flashing mode: {REPLUG_NOTE}" if confirmed else ""), "")

    def _on_cancel(self) -> None:
        """Before anything is written: at once. Afterwards it asks, like closing the window."""
        if self._stage in ("wait_device", "stalled"):
            self.confirm_stop()
        else:
            self.cancel()

    BUSY_STAGES = ("build", "backup", "wait_rp2", "wait_device", "stalled")

    def is_busy(self) -> bool:
        return self._stage in self.BUSY_STAGES

    def confirm_stop(self) -> bool:
        """Before closing while busy: explain what stopping now means and ask.
        True = not busy, or the user chose to stop (the run is cancelled)."""
        if not self.is_busy():
            return True
        if self._stage == "build":
            what = "The firmware is still being built. Nothing has been written to the trackball yet."
        elif self._stage == "backup":
            what = "Kloopy is backing up the trackball. Nothing has been written to the trackball yet."
        elif self._stage == "wait_rp2":
            what = (
                "Kloopy is waiting for the trackball's bootloader drive (RPI-RP2). If you stop now and "
                "the trackball is already in bootloader mode, unplug and replug it to start its "
                "current firmware again."
            )
        else:
            restore = (
                " and put your buttons, macros and settings back (the backup is kept in the settings "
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
            "from its bootloader.\n\nStop?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return False
        if self.is_busy():  # it may have finished behind the question
            self.cancel()
        return True

    def closeEvent(self, event) -> None:  # noqa: N802
        if not self.confirm_stop():
            event.ignore()
            return
        self._close_setup()
        super().closeEvent(event)

    def reject(self) -> None:
        """Esc: same question as closing, never a silent hide while the flash runs on."""
        if not self.confirm_stop():
            return
        self._close_setup()
        super().reject()
