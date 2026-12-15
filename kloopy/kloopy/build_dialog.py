"""Build & Flash dialog: build-time firmware options → QMK build → bootloader → flash → reconnect."""

from __future__ import annotations

import logging
import os
import signal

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
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from . import firmware_builder as fb
from .custom_channel import CustomChannelClient, LiveTelemetry
from .devices import DeviceModel
from .hid_device import HidDeviceError, PloopyDevice, list_connected_ploopy_devices
from .log_pane import get_logger

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")

RP2_WAIT_S = 120  # time allowed to get the trackball into the bootloader
REAPPEAR_WAIT_S = 30  # time allowed for the trackball to come back after flashing
POLL_MS = 500

# Manual bootloader steps per model (used when the firmware can't be asked to reboot)
MANUAL_BOOT_STEPS: Dict[str, str] = {
    "aplus": "Unplug the A+, hold Button #1 (lower-left, not a wheel) and plug it back in.",
    "nano2": "Unplug the Nano 2, hold its button (or bridge the two gold BOOT vias) and plug it back in.",
    "adept": "Unplug the Adept, hold the bottom-left button (left click) and plug it back in.",
}


def _children(pid: int) -> list:
    out = []
    for stat in Path("/proc").glob("[0-9]*/stat"):
        try:
            fields = stat.read_text().rsplit(")", 1)[1].split()
        except (OSError, IndexError):
            continue
        if len(fields) > 1 and int(fields[1]) == pid:
            out.append(int(stat.parent.name))
    return out


def kill_process_tree(pid: int) -> None:
    """SIGTERM pid's descendants (deepest first), so Cancel also stops make and the compilers."""
    if pid <= 0:
        return
    todo, seen = [pid], []
    while todo:
        p = todo.pop()
        for c in _children(p):
            seen.append(c)
            todo.append(c)
    for p in reversed(seen):
        try:
            os.kill(p, signal.SIGTERM)
        except OSError:
            pass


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
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setEnabled(False)
        self.btn_cancel.clicked.connect(self.cancel)
        self.btn_close = QPushButton("Close")
        self.btn_close.clicked.connect(self.close)
        row.addWidget(self.chk_flash)
        row.addStretch(1)
        for b in (self.btn_defaults, self.btn_start, self.btn_cancel, self.btn_close):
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
        self.btn_start.setEnabled(not busy)
        self.btn_defaults.setEnabled(not busy)
        self.chk_flash.setEnabled(not busy)
        self.chk_restore.setEnabled(not busy and self._can_restore)
        self.btn_cancel.setEnabled(busy)
        for w in self._widgets.values():
            w.setEnabled(not busy)
        if not busy:
            hires = self._widgets["hires_scroll"]
            self._widgets["hires_multiplier"].setEnabled(hires.isChecked())  # type: ignore[union-attr]

    def start(self) -> None:
        self.log.clear()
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
            self._finish("Done. Flash later with: ./flash-firmware.sh " + self.model.model_id)
            return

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
                    fb.copy_uf2(fb.uf2_path(self.model), mnt)
                except OSError as exc:
                    self._fail(f"Copying the firmware to {mnt} failed: {exc}")
                    return
                self._say(f"Flashed {fb.uf2_path(self.model).name} to {mnt}. Waiting for the trackball…")
                self._stage = "wait_device"
                self._deadline = time.monotonic() + REAPPEAR_WAIT_S
                self._timer.start()
            elif time.monotonic() > self._deadline:
                self._fail("Timed out waiting for the RPI-RP2 bootloader drive.")
        elif self._stage == "wait_device":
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
                self._fail(
                    "The firmware was copied but the trackball did not come back as a VIA device. "
                    "Replug it; if it still doesn't appear, flash the factory firmware."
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
            self._finish("Trackball is back, but it does not report the KDE custom firmware.")
            return True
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

    def _finish(self, msg: str) -> None:
        self._stage = "done"
        self._timer.stop()
        self._say(msg)
        self._set_busy(False)

    def _fail(self, msg: str) -> None:
        self._stage = "done"
        self._timer.stop()
        self._say("✖ " + msg)
        self._set_busy(False)

    def cancel(self) -> None:
        if self._proc is not None and self._proc.state() != QProcess.ProcessState.NotRunning:
            kill_process_tree(int(self._proc.processId()))  # make -j runs as children of bash
            self._proc.kill()
            self._proc.waitForFinished(3000)
        self._fail("Cancelled.")

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._stage in ("build", "wait_rp2", "wait_device"):
            self.cancel()
        super().closeEvent(event)
