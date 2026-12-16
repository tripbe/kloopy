"""Build & Flash dialog: build-time firmware options → QMK build → bootloader → flash → reconnect."""

from __future__ import annotations

import logging

import re
from pathlib import Path
import time
from typing import Callable, Dict, Optional

from PyQt6.QtCore import QProcess, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QFont, QTextCursor
from PyQt6.QtWidgets import (
    QMessageBox,
    QCheckBox,
    QDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QFileDialog,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from . import firmware_builder as fb
from . import platform_support
from .custom_channel import CustomChannelClient, LiveTelemetry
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
}


_children = platform_support.child_pids
kill_process_tree = platform_support.kill_process_tree


class BuildFlashDialog(QDialog):
    """Modal-less dialog driving one build (and optional flash) for a model.

    reboot_to_bootloader: asks the connected trackball to enter its bootloader; returns
    False when it can't (stock firmware, offline), in which case the user is told how.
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
    ) -> None:
        """after_flash(restore_button_map) reconnects the app and returns a result line."""
        super().__init__(parent)
        self.model = model
        self._reboot = reboot_to_bootloader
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
        self._tools_missing = fb.build_tools_missing()
        self._prebuilt = fb.prebuilt_uf2(model)

        self.setWindowTitle(f"Build && Flash Firmware — {model.short_name}")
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
        if telemetry is not None and telemetry.build_flags is not None:
            cur = fb.describe_build_flags(telemetry.build_flags, telemetry.build_layer_count or 0)
            il.addWidget(QLabel(f"<b>Currently flashed:</b> {cur}"))
        v.addWidget(info)

        box = QGroupBox("Build-time options")
        form = QFormLayout(box)
        self._widgets: Dict[str, QWidget] = {}
        opts = fb.load_options(model)
        for opt in fb.BUILD_OPTIONS:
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
        if self._prebuilt:
            origin = fb.prebuilt_origin(self._prebuilt)
            pre = QLabel(
                f"<b>Ready-made firmware:</b> {self._prebuilt.name} (default build options). "
                + (origin if origin else "")
            )
            pre.setWordWrap(True)
            pre.setToolTip(str(self._prebuilt))
            v.addWidget(pre)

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
        self.btn_flash_prebuilt.clicked.connect(
            lambda: self.flash_file(str(self._prebuilt)) if self._prebuilt else None
        )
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

    # ---- options ----

    def options(self) -> Dict[str, fb.OptionValue]:
        out: Dict[str, fb.OptionValue] = {}
        for key, w in self._widgets.items():
            out[key] = w.isChecked() if isinstance(w, QCheckBox) else w.value()  # type: ignore[union-attr]
        return fb.normalize_options(out, self.model)

    def _reset_defaults(self) -> None:
        for opt in fb.BUILD_OPTIONS:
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
        can_build = not busy and not self._tools_missing
        self.btn_start.setEnabled(can_build)
        self.btn_defaults.setEnabled(can_build)
        self.chk_flash.setEnabled(can_build)
        self.btn_flash_file.setEnabled(not busy)
        self.btn_flash_prebuilt.setEnabled(not busy and self._prebuilt is not None)
        self.chk_restore.setEnabled(not busy and self._can_restore)
        self.btn_cancel.setEnabled(busy)
        for w in self._widgets.values():
            w.setEnabled(can_build)
        if not busy:
            hires = self._widgets["hires_scroll"]
            self._widgets["hires_multiplier"].setEnabled(hires.isChecked())  # type: ignore[union-attr]

    def start(self) -> None:
        self.log.clear()
        self._file_mode = False
        self._uf2 = fb.uf2_path(self.model)
        kdir = fb.write_options(self.model, self.options())
        self._say(f"Wrote build options to {kdir}/build_opts.*")
        self._stage = "build"
        self._set_busy(True)
        cmd = fb.build_command(self.model)
        self._say("Building: " + " ".join(cmd[1:]))
        self._proc = QProcess(self)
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
        uf2 = fb.uf2_path(self.model)
        self._say(f"Build OK: {uf2}")
        if not self.chk_flash.isChecked():
            self._finish("Done. Flash it later with Flash a Firmware File…")
            return
        self._begin_flash()

    def flash_file(self, path: Optional[str] = None) -> None:
        """Flash a ready-made UF2 (no build): pick it, check it, confirm, then flash."""
        if path is None:
            path, _ = QFileDialog.getOpenFileName(
                self, f"Firmware for the {self.model.short_name}", str(Path.home()), "UF2 firmware (*.uf2)"
            )
            if not path:
                return
        uf2 = Path(path)
        try:
            desc = fb.inspect_uf2(uf2)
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
            "This replaces the trackball's firmware." + warn,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        self.log.clear()
        self._file_mode = True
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
        elif self._reboot():
            self._say("Asked the trackball to reboot into its bootloader…")
        else:
            self._say(
                "Put the trackball into bootloader mode: "
                + MANUAL_BOOT_STEPS.get(self.model.model_id, "hold its boot button while plugging it in.")
            )
        self._stage = "wait_rp2"
        self._mount_tried = False
        self._deadline = time.monotonic() + RP2_WAIT_S
        self._timer.start()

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
            if not self._file_mode:
                self._finish("Trackball is back, but it does not report the KDE custom firmware.")
                return True
            # a chosen file may well be stock firmware: still reconnect and restore
            self._say("Trackball is back with firmware that is not Kloopy's custom firmware (e.g. stock).")
        else:
            flags = (
                fb.describe_build_flags(tel.build_flags, tel.build_layer_count or 0)
                if tel.build_flags is not None
                else "build flags not reported"
            )
            self._say(f"Trackball is back: custom firmware v{tel.protocol_version} ({flags}).")
        restore = self.chk_restore.isChecked()
        if self._after_flash is not None:
            if restore:
                self._say("Restoring your button map and macros…")
            try:
                self._say(self._after_flash(restore))
            except Exception as exc:  # report, don't leave the dialog hanging
                self._fail(f"Reconnecting after the flash failed: {exc}")
                return True
        self._finish("✔ Done. You can close this window.")
        self.flashed.emit()
        return True

    def _start_device_wait(self) -> None:
        self._stage = "wait_device"
        self._deadline = time.monotonic() + REAPPEAR_WAIT_S
        self._next_note = time.monotonic() + WAIT_NOTE_EVERY_S
        self.btn_retry.setVisible(False)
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
        self._say(msg)
        self._set_busy(False)

    def _fail(self, msg: str) -> None:
        self._stage = "done"
        self._timer.stop()
        self.btn_retry.setVisible(False)
        self._say("✖ " + msg)
        self._set_busy(False)

    def cancel(self) -> None:
        if self._proc is not None and self._proc.state() != QProcess.ProcessState.NotRunning:
            kill_process_tree(int(self._proc.processId()))  # make -j runs as children of bash
            self._proc.kill()
            self._proc.waitForFinished(3000)
        self._fail("Cancelled.")

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._stage in ("build", "wait_rp2", "wait_device", "stalled"):
            self.cancel()
        super().closeEvent(event)
