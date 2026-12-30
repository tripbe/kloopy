"""The three pages of the firmware window: choose, check, flash. What they do is in build_dialog.py."""

from __future__ import annotations

import html
from typing import Dict, Optional

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QFormLayout, QFrame, QGroupBox, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton,
    QRadioButton, QScrollArea, QSpinBox, QStackedWidget, QVBoxLayout, QWidget,
)

from . import firmware_builder as fb, firmware_list, firmware_manager as fm, resources
from .basic_ui import heading, muted
from .custom_channel import LiveTelemetry
from .firmware_page import FirmwareTable
from .setup_dialog import BuildSetupDialog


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
PAGE_CHOOSE, PAGE_CHECK, PAGE_FLASH = range(3)
READY, FILE, LIBRARY, BUILD = "ready", "file", "library", "build"  # where the firmware comes from


class BuildPagesMixin:
    """The pages, for BuildFlashDialog."""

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
        from .panel_firmware import running_firmware_text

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
