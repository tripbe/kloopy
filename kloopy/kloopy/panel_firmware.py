"""The Firmware page of the panel: what runs on the trackball, the files, the bootloader button."""

from __future__ import annotations

import datetime
import html
from typing import Optional, Tuple

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QGroupBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from . import firmware_list, firmware_log
from .basic_ui import heading, MAIN_STYLE, muted, short_file_name
from .custom_channel import LiveTelemetry
from .devices import MODELS_BY_ID
from .plain_text import plain


def running_firmware_text(model_id: str, recipe_id: Optional[int], build_date: str = "",
                          build_time: str = "") -> str:
    """What the trackball runs, from the recipe fingerprint it reports: a ready-made
    variant by name, a custom build, or unknown (firmware too old to record one)."""
    from . import firmware_builder, firmware_manager
    from .firmware_variants import variant_for_recipe_id

    built = f" Built on {f'{build_date} {build_time}'.strip()}." if build_date else ""
    if not recipe_id:
        return f"<b>Unknown build</b>: this firmware does not record its build options.{built}"
    v = variant_for_recipe_id(model_id, recipe_id) if model_id else None
    if v is None:
        entry = firmware_manager.find_by_recipe_id(model_id, recipe_id) if model_id else None
        name = entry.recipe.name if entry is not None and entry.recipe is not None else ""
        named = f" “{html.escape(name)}”" if name else ""
        if entry is not None and (entry.from_file or entry.from_trackball):  # somebody else's, as far as Kloopy knows
            return f"<b>A custom build</b> (recipe {recipe_id:08x}).{built}"
        if not built and entry is not None and entry.built_at:
            built = f" Built on {html.escape(entry.built_at)}."  # from this computer's library
        return f"<b>Your own build{named}</b> (custom build, recipe {recipe_id:08x}).{built}"
    tag = "" if "experimental" in v.name or not v.experimental else " (experimental)"
    text = f"<b>{html.escape(v.name)}</b>{tag}, a ready-made variant.{built}"
    ready = firmware_builder.prebuilt_date(model_id, v.id)
    # firmware from before the build date was reported is older than any file made since
    if ready and ready > (build_date or firmware_builder.REPORTS_DATE_SINCE):
        text += f"<br><b>Kloopy has a newer one</b>, built on {ready}."
    elif not build_date:
        text += " It is too old to say when it was built."
    return text


def flashed_when(when: str, today: Optional[datetime.date] = None) -> str:
    """"2026-12-26 23:50" as "today at 23:50", "yesterday at 23:50" or "on 2026-12-26 at 23:50"."""
    day, _, clock = when.partition(" ")
    today = today or datetime.date.today()
    named = {today.isoformat(): "today", (today - datetime.timedelta(days=1)).isoformat(): "yesterday"}
    return named.get(day, f"on {day}") + (f" at {clock}" if clock else "")


def flashed_text(found: firmware_log.Installed, expert: bool = False,
                 today: Optional[datetime.date] = None) -> Tuple[str, str]:
    """(text, tooltip) about what Kloopy flashed last, both plain text; ("", "") when it never did."""
    last = found.flashed
    if last is None or found.status == firmware_log.UNKNOWN:
        return "", ""
    when = flashed_when(last.when, today)
    if found.status == firmware_log.OTHER:
        return (f"Kloopy last flashed this trackball {when}. "
                "Flashed with another program or on another computer since then."), ""
    what = short_file_name(last.file)
    if last.name and last.source != firmware_log.FILE:
        what = f"“{short_file_name(last.name)}”" + (f" ({what})" if expert else "")
    start = "Flashed" if found.status == firmware_log.SURE else "Last flashed by Kloopy"
    return f"{start} {when} from {what}.", last.file


class FirmwarePanelMixin:
    """The Firmware page, for CustomFirmwarePanel."""

    def _build_running_card(self) -> QWidget:
        box = QGroupBox("On the trackball now")
        v = QVBoxLayout(box)
        self.fw_banner = heading("Looking for the firmware…", 1.1)
        self.fw_banner.setWordWrap(True)
        v.addWidget(self.fw_banner)
        self.lbl_running = QLabel("")
        self.lbl_running.setWordWrap(True)
        v.addWidget(self.lbl_running)
        self.lbl_flashed = QLabel("")  # which file it was flashed from, if Kloopy here did it
        self.lbl_flashed.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_flashed.setWordWrap(True)
        self._installed = firmware_log.Installed(firmware_log.UNKNOWN)
        v.addWidget(self.lbl_flashed)
        self.lbl_fw_details = muted("")  # expert mode: build options, protocol, fingerprint
        v.addWidget(self.lbl_fw_details)
        self.lbl_no_way_back = QLabel()
        self.lbl_no_way_back.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_no_way_back.setWordWrap(True)
        self.lbl_no_way_back.hide()
        v.addWidget(self.lbl_no_way_back)
        self._update_row = self._back_row = None
        row = QHBoxLayout()
        self.btn_update = QPushButton("Update…")
        self.btn_update.setStyleSheet(MAIN_STYLE)
        self.btn_update.clicked.connect(lambda: self.flashRowRequested.emit(self._update_row))
        self.btn_go_back = QPushButton()
        self.btn_go_back.setToolTip("Shows what would change first. Nothing is flashed before you confirm")
        self.btn_go_back.clicked.connect(lambda: self.flashRowRequested.emit(self._back_row))
        for b in (self.btn_update, self.btn_go_back):
            b.hide()
            row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        self.btn_fw_info = QPushButton("See what Kloopy's firmware adds…")
        self.btn_fw_info.clicked.connect(self.firmwareInfoRequested.emit)
        v.addWidget(self.btn_fw_info, alignment=Qt.AlignmentFlag.AlignLeft)
        return box

    def _build_backup_card(self) -> QWidget:
        box = QGroupBox("Back up the trackball")
        v = QVBoxLayout(box)
        v.addWidget(muted("Keep everything on the trackball as one firmware file: the firmware, whatever it is, with the "
                          "settings, buttons and macros. Flash it later to get exactly this state back."))
        self.btn_backup = QPushButton("Back up this trackball…")
        self.btn_backup.clicked.connect(self.backupRequested.emit)
        v.addWidget(self.btn_backup, alignment=Qt.AlignmentFlag.AlignLeft)
        return box

    def _build_bootloader_button(self) -> QPushButton:
        self.btn_bootloader = QPushButton("Enter Bootloader to Flash…")
        self.btn_bootloader.setToolTip(
            "Reboot the trackball into RP2040 UF2 bootloader mode to flash a firmware by hand"
        )
        self.btn_bootloader.clicked.connect(self.bootloaderRequested.emit)
        return self.btn_bootloader

    def refresh_firmware_list(self) -> None:
        """After connecting, and when the files on this computer have changed."""
        model = MODELS_BY_ID.get(self._fw_model_id)
        found = self.firmware_card.load(model, self._installed, self.telemetry)
        self._update_row = firmware_list.update(found)
        self.btn_update.setVisible(self._update_row is not None)
        before = None if model is None else firmware_list.previous(model, self._fw_serial, self._installed, found)
        self._back_row = before.row if before is not None else None
        self.btn_go_back.setVisible(self._back_row is not None)
        self.lbl_no_way_back.setVisible(before is not None and before.row is None)
        if before is not None:
            name = short_file_name(before.name)
            built = before.row.built if before.row is not None else ""
            self.btn_go_back.setText((f"Go Back to {name}" + (f", Built {built}" if built else "") + "…").replace("&", "&&"))
            self.lbl_no_way_back.setText(f"Before that it ran {name}. That file is no longer on this computer.")

    def _show_running_firmware(self, model_id: str, tel: LiveTelemetry) -> None:
        from . import firmware_builder

        self._set_running_text(running_firmware_text(model_id, tel.recipe_id, tel.build_date, tel.build_time))
        self.refresh_firmware_list()
        details = [f"Protocol v{tel.protocol_version}"]
        if tel.build_flags is not None:
            details.append(firmware_builder.describe_build_flags(tel.build_flags, tel.build_layer_count or 0))
        if tel.recipe_id:
            details.append(f"recipe {tel.recipe_id:08x}")
        details.append({"jump": "bootloader: at once", "confirm": "bootloader: after a 2 s hold on the trackball",
                        "off": "bootloader: only by hand"}[tel.boot_mode])
        self.lbl_fw_details.setText(" · ".join(details))
        self.lbl_fw_details.setVisible(self._expert)

    def _show_flashed(self) -> None:
        text, tip = flashed_text(self._installed, self._expert)
        self.lbl_flashed.setText(text)
        self.lbl_flashed.setToolTip(plain(tip) if tip else "")
        self.lbl_flashed.setVisible(bool(text))

    def _set_running_text(self, text: Optional[str]) -> None:
        """The line under the firmware's name; hidden when there is nothing to say."""
        self.lbl_running.setText(text or "")
        self.lbl_running.setVisible(bool(text))
        self.lbl_fw_details.setText("")
        self.lbl_fw_details.hide()
