"""The backup window: flashing mode → read everything twice → restart → keep it in the firmware library.

It only reads. The settings survive the way into flashing mode only with the 2 s hold (or the older jump):
holding a button while plugging in resets them, so that way is offered only for firmware without the hold,
said plainly. The buttons, macros and settings are backed up as before a flash, and put back after the way by
hand, or when a button that was still held at the restart has erased them (see boot_hold.py).
"""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from typing import Callable, Optional

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (QApplication, QCheckBox, QDialog, QHBoxLayout, QLabel, QProgressBar, QPushButton,
                             QVBoxLayout, QWidget)

from . import flash_backup, picoboot, platform_support, trackball_names
from .basic_ui import MAIN_STYLE, heading, muted
from .boot_hold import LET_GO_S, BootHoldMixin
from .build_pages import MANUAL_BOOT_STEPS
from .build_dialog import POLL_MS, REAPPEAR_WAIT_S, REPLUG_NOTE, RP2_WAIT_S, SAME_DRIVE_S
from .custom_channel import LiveTelemetry
from .devices import DeviceModel
from .firmware_log import reported
from .followed import Followed
from .hid_device import list_connected_ploopy_devices
from .log_pane import get_logger
from .plain_text import QMessageBox

SETTLE_POLLS = 2  # the board is on USB a moment before it answers
ACCESS_WAIT_S = 3.0  # ... and before the system has applied its permissions

READ, STOPPED, NO_ACCESS, ERROR = "read", "stopped", "access", "error"


def available() -> bool:
    """Windows would need a driver for the bootloader's second interface."""
    return not platform_support.IS_WINDOWS


class BackupDialog(BootHoldMixin, QDialog):
    """Not modal; the main window treats it like the flash window (flash_window.py).

    reboot_to_bootloader, boot_state, withdraw: as for BuildFlashDialog. before(): right before the
    trackball is asked, backs up its buttons and settings; returns the file, None = the user cancelled.
    after(restore): reconnects, puts them back if they were reset, returns a line about it.
    """

    kind = "backup"
    doing = "backed up"
    stageChanged = pyqtSignal(str)
    flashed = pyqtSignal()  # it ended with the trackball connected again, as for the flash window
    _progress = pyqtSignal(int, int)
    _read_done = pyqtSignal(str, object)

    BUSY_STAGES = ("wait_rp2", "backup", "stalled", "wait_device")

    def __init__(
        self,
        model: DeviceModel,
        reboot_to_bootloader: Callable[[], object],
        telemetry: Optional[LiveTelemetry],
        before: Callable[[], Optional[str]],
        after: Callable[[bool], str],
        boot_state: Optional[Callable[[], Optional[int]]] = None,
        withdraw: Optional[Callable[[], None]] = None,
        target_path: Optional[Callable[[], Optional[str]]] = None,
        parent: Optional[QWidget] = None,
        called: Optional[trackball_names.Called] = None,
    ) -> None:
        super().__init__(parent)
        self.model, self.telemetry = model, telemetry
        self._called = called or trackball_names.only_model(model.short_name)
        self._reboot, self._boot_state, self._withdraw = reboot_to_bootloader, boot_state, withdraw
        self._before, self._after = before, after
        self._target_path = target_path or (lambda: None)
        self._followed = Followed()
        self.by_hand = telemetry is None or telemetry.boot_mode not in ("confirm", "jump")
        self._boot_confirming, self._boot_last = False, None
        self._stage_now = "idle"
        self._saved = ""  # file with the buttons and settings
        self._was_reset = self.by_hand  # they are gone from the trackball, so they are put back
        self._gone_at = 0.0
        self._restarted_at = 0.0
        self._board_left = False  # since the restart
        self._board_seen = 0  # polls in a row
        self._back_in_bootloader = False  # after the restart: the button was still held
        self._gone = False
        self._polls = 0
        self._deadline = 0.0
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._result: Optional[flash_backup.Backup] = None
        self._no_access = False  # stalled because the board couldn't be opened; it is still in flashing mode
        self._problem = ""  # why there is no backup, told once the trackball is back
        self._timer = QTimer(self)
        self._timer.setInterval(POLL_MS)
        self._timer.timeout.connect(self._poll)
        self._progress.connect(self._show_progress)
        self._read_done.connect(self._on_read)

        self.setWindowTitle(f"Back Up — {self._called.screen}")
        v = QVBoxLayout(self)
        self.status = heading(f"Back up {self._called.screen if self._called.name else 'this ' + model.short_name}")
        self.status.setTextFormat(Qt.TextFormat.PlainText)  # it can hold the user's name for it
        self.status.setWordWrap(True)
        v.addWidget(self.status)
        self.lbl_about = QLabel(self._about())
        self.lbl_about.setWordWrap(True)
        v.addWidget(self.lbl_about)
        self.chk_firmware_only = QCheckBox("Back up only the firmware")
        self.chk_firmware_only.setVisible(self.by_hand)
        self.chk_firmware_only.toggled.connect(lambda _on: self._show_buttons())
        v.addWidget(self.chk_firmware_only)
        self.bar = QProgressBar()
        self.bar.hide()
        v.addWidget(self.bar)
        self.lbl_note = muted("")
        self.lbl_note.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_note.hide()
        v.addWidget(self.lbl_note)
        self.lbl_command = QLabel()
        self.lbl_command.setWordWrap(True)
        self.lbl_command.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_command.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.lbl_command.hide()
        v.addWidget(self.lbl_command)
        v.addStretch(1)
        row = QHBoxLayout()
        self.btn_copy = QPushButton("Copy the Command")
        self.btn_copy.clicked.connect(lambda: QApplication.clipboard().setText(self.lbl_command.text()))
        row.addWidget(self.btn_copy)
        row.addStretch(1)
        self.btn_ask_again = QPushButton("Ask the Trackball Again")
        self.btn_ask_again.setToolTip("Start another 10 s window to confirm on the trackball")
        self.btn_ask_again.clicked.connect(self._ask_boot_again)
        self.btn_retry = QPushButton()
        self.btn_retry.clicked.connect(self._retry)
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.clicked.connect(self._on_cancel)
        self.btn_close = QPushButton("Cancel")
        self.btn_close.clicked.connect(self.close)
        self.btn_start = QPushButton("Back Up")
        self.btn_start.setStyleSheet(MAIN_STYLE + "QPushButton:disabled { background: palette(mid); "
                                     "color: palette(placeholder-text); border-color: palette(mid); }")
        self.btn_start.clicked.connect(self.start)
        for b in (self.btn_ask_again, self.btn_retry, self.btn_cancel, self.btn_close, self.btn_start):
            row.addWidget(b)
        v.addLayout(row)
        self.btn_ask_again.hide()
        self._show_buttons()
        self.resize(600, 340)

    def _about(self) -> str:
        reads = ("Kloopy reads the whole memory of the trackball and keeps it as a firmware file in the library. "
                 "Nothing is changed on it.")
        if not self.by_hand:
            return (f"{reads}<br><br>The backup holds the firmware <b>and</b> the settings, buttons and macros. "
                    "Flash it later to get exactly this state back.<br><br>You confirm it on the trackball with a "
                    "2-second hold. Reading takes about 10 seconds; the trackball doesn't work meanwhile."
                    if self.telemetry.boot_mode == "confirm" else
                    f"{reads}<br><br>The backup holds the firmware <b>and</b> the settings, buttons and macros. "
                    "Flash it later to get exactly this state back.<br><br>The trackball restarts for it. Reading "
                    "takes about 10 seconds; the trackball doesn't work meanwhile.")
        return ("<b>With this firmware only the firmware itself can be backed up, not the settings.</b> It can't "
                "start flashing mode by itself: you hold a button while plugging the trackball in, and that resets its "
                "buttons, macros and settings before anything can be read.<br><br>Kloopy saves what it can read of "
                "them first and puts it back afterwards.")

    # ---- for the main window, as in BuildFlashDialog ----
    @property
    def stage(self) -> str:
        """idle | wait_rp2 | backup (reading) | stalled | wait_device | done"""
        return self._stage_now

    @property
    def _stage(self) -> str:
        return self._stage_now

    @_stage.setter
    def _stage(self, stage: str) -> None:
        changed = stage != self._stage_now
        self._stage_now = stage
        if changed:
            self.stageChanged.emit(stage)
            self._show_buttons()

    def is_busy(self) -> bool:
        return self._stage in self.BUSY_STAGES

    def finished_run(self) -> bool:
        return self._stage == "done"

    # ---- showing it ----
    def _append(self, text: str) -> None:
        get_logger().info(f"Backup: {text.strip()}", extra={"device": self._called.log})

    def _say(self, text: str) -> None:
        self.status.setText(text)
        level = logging.WARNING if text.startswith(("✖", "⚠")) else logging.INFO
        get_logger().log(level, f"Backup: {text}", extra={"device": self._called.log})

    def _note(self, text: str) -> None:
        self.lbl_note.setText(text)
        self.lbl_note.setVisible(bool(text))

    def _show_buttons(self) -> None:
        idle, busy, stalled = self._stage == "idle", self.is_busy(), self._stage == "stalled"
        for w in (self.lbl_about, self.btn_start):
            w.setVisible(idle)
        self.chk_firmware_only.setVisible(idle and self.by_hand)
        self.btn_start.setEnabled(not self.by_hand or self.chk_firmware_only.isChecked())
        self.btn_cancel.setVisible(busy)
        self.btn_close.setVisible(not busy)
        self.btn_close.setText("Cancel" if idle else "Close")
        self.bar.setVisible(self._stage == "backup")
        self.btn_retry.setVisible(stalled)
        needs_rule = stalled and self._result is None and not self._problem and bool(self.lbl_command.text())
        self.lbl_command.setVisible(needs_rule)
        self.btn_copy.setVisible(needs_rule)
        if not busy:  # Enter must not cancel a run
            (self.btn_start if idle else self.btn_close).setDefault(True)

    def _show_progress(self, done: int, total: int) -> None:
        self.bar.setRange(0, total)
        self.bar.setValue(done)

    # ---- the run ----
    def _same_model(self) -> list:
        return [d for d in list_connected_ploopy_devices() if d.model.model_id == self.model.model_id]

    def _here(self) -> list:
        """The trackball being backed up, never another one of its model."""
        return self._followed.among(self._same_model())

    def start(self) -> None:
        """Everything that can go wrong before the trackball is asked is checked first."""
        try:
            others = picoboot.find()
        except picoboot.PicobootError as exc:
            self._finish(f"✖ Reading the trackball isn't possible on this computer: {exc}. Nothing was done.")
            return
        if others:
            self._finish("✖ Another device is already in flashing mode, so Kloopy can't tell which is the trackball. "
                         "Nothing was done. Unplug the other device, then start again.")
            return
        present = self._same_model()
        problem = self._followed.start(present, self._target_path()) if present else "The trackball is no longer connected."
        if problem:
            self._finish(f"✖ {problem} Nothing was done.")
            return
        self._stage = "wait_rp2"
        try:
            saved = self._before()
        except Exception as exc:  # whatever went wrong: a held button could lose the settings
            self._finish(f"✖ The buttons and settings couldn't be saved first, so nothing was done: {exc}")
            return
        if saved is None:
            self._finish("Cancelled. Nothing was done.")
            return
        self._saved = saved
        self._gone, self._polls = False, 0
        self._deadline = time.monotonic() + RP2_WAIT_S
        if self.by_hand:
            self._say("Start flashing mode: "
                      + MANUAL_BOOT_STEPS.get(self.model.model_id, "hold its boot button while plugging it in."))
            self._note("This resets its buttons, macros and settings. Kloopy has saved them and puts them back afterwards.")
        elif not self._ask():
            return
        self._timer.start()

    def _ask(self) -> bool:
        try:
            result = self._ask_for_hold()
        except Exception as exc:
            self._append(f"asking failed: {exc}")
            result = False
        if result == "confirm":
            return True
        if result is True:
            self._say("Asked the trackball to start flashing mode…")
            return True
        self._timer.stop()
        self._finish("✖ The trackball didn't accept the request for flashing mode. Nothing was done.")
        return False

    def _ask_boot_again(self) -> None:
        if self._stage == "wait_rp2":
            self._deadline = time.monotonic() + RP2_WAIT_S
            self._ask()

    def _poll(self) -> None:
        if self._stage == "wait_rp2":
            self._poll_flashing_mode()
        elif self._stage == "wait_device":
            here = self._here()
            if self._watch_for_the_board(bool(here)):
                return
            if here and self._reconnected(final=time.monotonic() > self._deadline):
                return
            if not here and time.monotonic() > self._deadline:
                self._timer.stop()
                self.btn_retry.setText("I've Replugged It — Check Again")
                self._stage = "stalled"
                self._say("⚠ " + ("The backup is saved, but the trackball hasn't come back." if self._result else
                                  "The trackball hasn't come back.") + " Unplug it and plug it back in.")

    def _watch_for_the_board(self, here: bool) -> bool:
        """After the restart. True: it is in flashing mode again, until the user replugs it."""
        if here:
            if self._back_in_bootloader:
                self._back_in_bootloader = False
                self._deadline = time.monotonic() + REAPPEAR_WAIT_S
            return False
        if self._back_in_bootloader:
            return True
        try:
            there = bool(picoboot.find())
        except picoboot.PicobootError:
            there = False
        if not there:
            self._board_left, self._board_seen = True, 0
            return False
        self._board_seen += 1
        if self._board_seen < 2 or (not self._board_left and time.monotonic() - self._restarted_at < SAME_DRIVE_S):
            return False
        self._back_in_bootloader = self._was_reset = True
        self._say("⚠ Let go of the button, unplug the trackball and plug it in again without holding a button.")
        self._note(("The backup is saved. " if self._result else "") + "The button was probably still held when the "
                   "trackball restarted, so it went back into flashing mode and its settings were reset. Kloopy puts your "
                   "buttons, macros and settings back when it is there again.")
        return True

    def _poll_flashing_mode(self) -> None:
        try:
            boards = picoboot.find()
        except picoboot.PicobootError as exc:
            self._timer.stop()
            self._finish(f"✖ {exc}. There is no backup. {self._after_replug()}")
            return
        if self._here():
            self._watch_boot_confirmation()
        else:
            if not self._gone:
                self._gone, self._gone_at = True, time.monotonic()
            self._boot_confirming = False
            self.btn_ask_again.hide()
        if len(boards) > 1:
            self._timer.stop()
            self._finish("✖ More than one device is in flashing mode, so nothing was read. Unplug the other one. "
                         + self._after_replug())
        elif boards:
            self._polls += 1
            if self._gone and self._polls >= SETTLE_POLLS:
                self._timer.stop()
                self._read()
            elif self._polls >= 4 * SETTLE_POLLS:  # the trackball is still here: it is something else
                self._timer.stop()
                self._withdraw_hold()
                self._finish("✖ Another device is in flashing mode, not the trackball, so nothing was read. "
                             "Unplug it, then start again.")
        else:
            self._polls = 0
            if time.monotonic() > self._deadline:
                self._timer.stop()
                self._withdraw_hold()
                self._finish("✖ The trackball didn't start flashing mode. There is no backup. "
                             + (self._after_replug() if self._gone else ""))

    def _after_replug(self) -> str:
        """What the user does when Kloopy leaves the trackball as it is."""
        if self._was_reset and self._saved:
            return (f"{REPLUG_NOTE} Its buttons and settings are in the backup {Path(self._saved).name}: "
                    "import it if they are gone (Profiles page, Backups).")
        return REPLUG_NOTE if self._gone else ""

    def _read(self) -> None:
        self._stop.clear()
        self.lbl_command.setText("")
        self._show_progress(0, 1)
        self._stage = "backup"
        self._say("Reading the trackball. Let go of its button, and don't unplug it.")
        self._note("It is read twice and compared.")
        self._thread = threading.Thread(target=self._read_in_background, daemon=True)
        self._thread.start()

    def _read_in_background(self) -> None:
        """No widget is touched here: only the two signals."""
        let_go = time.monotonic() + LET_GO_S  # no restart before, however short the reading was
        board, kind, result = None, ERROR, None
        last = [-1]

        def progress(done: int, total: int) -> bool:
            percent = 100 * done // total
            if percent != last[0]:
                last[0] = percent
                self._progress.emit(done, total)
            return not self._stop.is_set()

        try:
            until = time.monotonic() + ACCESS_WAIT_S
            while board is None:
                try:
                    board = picoboot.open_only_one()
                except picoboot.NoAccess:
                    if time.monotonic() >= until or self._stop.wait(0.3):
                        raise
            board.start()
            flash = flash_backup.read_twice(board, progress)
            self._restart(board, let_go)  # it is needed again; the file can be written without it
            board = None
            kind, result = READ, flash_backup.keep(flash, self.model, reported=reported(self.telemetry),
                                                       trackball=self._called.name)
        except picoboot.NoAccess as exc:
            kind, result = NO_ACCESS, str(exc)
        except Exception as exc:
            kind, result = (STOPPED if self._stop.is_set() else ERROR), str(exc)
        finally:
            if board is not None:
                self._restart(board, let_go, after_error=kind == ERROR)
        self._read_done.emit(kind, result)

    @staticmethod
    def _restart(board, not_before: float = 0.0, after_error: bool = False) -> None:
        """Never raises: the window waits for the trackball either way, and says so if it stays away."""
        time.sleep(max(0.0, not_before - time.monotonic()))
        # after an error it may still be in the middle of a command
        for step in ((board.start,) if after_error else ()) + (board.reboot, board.close):
            try:
                step()
            except Exception as exc:
                get_logger().warning(f"Backup: restarting the trackball: {exc}")

    def _on_read(self, kind: str, result: object) -> None:
        if self._stage != "backup":
            return  # stopped by closing the window
        self._thread = None
        if kind == NO_ACCESS and not self._stop.is_set():
            self._no_access = True
            hint, command = platform_support.bootloader_access_hint()
            self.lbl_command.setText(command)
            self.btn_retry.setText("Try Again")
            self._stage = "stalled"
            self._say("⚠ This computer doesn't let Kloopy read the trackball in flashing mode.")
            self._note(hint)
            return
        if kind == NO_ACCESS:  # it was never opened, so it can't be restarted from here
            self._finish(f"Cancelled. There is no backup. {self._after_replug()}")
            return
        if kind == READ:
            self._result, self._problem = result, ""
        else:
            self._problem = ("Cancelled. There is no backup." if kind == STOPPED else
                             f"✖ The backup failed: {result}. There is no backup.")
        self._wait_for_trackball()

    def _wait_for_trackball(self) -> None:
        self._restarted_at = time.monotonic()
        self._deadline = self._restarted_at + REAPPEAR_WAIT_S
        self._board_left = self._back_in_bootloader = False
        self._board_seen = 0
        self._stage = "wait_device"
        self._say(("The backup is saved. " if self._result else "") + "Waiting for the trackball to come back…")
        self._note("")
        self._timer.start()

    def _retry(self) -> None:
        if self._stage != "stalled":
            return
        if self._no_access:  # the udev rule is there now, or the other program is closed
            self._no_access = False
            if self._here():  # replugged meanwhile: it runs its firmware again
                self._problem = "✖ The trackball left flashing mode, so there is no backup. Start again."
                self._wait_for_trackball()
            else:
                self._read()
        else:
            self._wait_for_trackball()

    def _reconnected(self, final: bool) -> bool:
        """The trackball is back. False: it can't be opened yet, look again."""
        try:
            said = self._after(self._was_reset)
        except Exception as exc:
            if not final:
                return False
            self._timer.stop()
            self._finish(f"⚠ {self._outcome()} The trackball is back, but Kloopy couldn't connect to it: {exc}")
            self._tell()
            return True
        self._timer.stop()
        lost = "NOT restored" in said
        self._finish(self._outcome() + (" Not everything was put back." if lost else ""))
        self._tell(said if self._was_reset else "")
        self.flashed.emit()
        return True

    def _outcome(self) -> str:
        if self._result is None:
            return self._problem
        of = f" of {self._called.name}" if self._called.name else ""
        return (f"✔ Backed up the firmware, settings, buttons and macros{of}." if self._result.settings else
                f"✔ Backed up the firmware only{', from ' + self._called.name if self._called.name else ''}.")

    def _tell(self, said: str = "") -> None:
        parts = []
        if self._result is not None:
            if not self._result.settings:
                parts.append("The settings, buttons and macros are not in this backup. To keep those, save a profile.")
            parts.append("Find it in the list on the Firmware page. There "
                         "you can flash it, or export it to a file.")
        self._note(" ".join(parts + ([said] if said else [])))

    def _finish(self, msg: str) -> None:
        self._timer.stop()
        self.btn_ask_again.hide()
        self._note("")
        self._stage = "done"
        self._say(msg)

    # ---- stopping ----
    def _on_cancel(self) -> None:
        if self._stage == "backup":  # goes on in _on_read, once the trackball is restarted
            self._stop.set()
            self._say("Stopping, and restarting the trackball…")
        elif self._stage in ("wait_device", "stalled") and self._was_reset:
            self.confirm_stop()
        else:
            self.cancel()

    def cancel(self) -> None:
        """Stop for good; an opened trackball is always restarted."""
        stage = self._stage
        self._timer.stop()
        if stage == "backup":
            self._stop.set()
            if self._thread is not None:
                self._thread.join(3 * picoboot.TIMEOUT_MS / 1000 + LET_GO_S + 1)
            self._finish(f"Cancelled. {self._after_replug() if self.by_hand else 'The trackball restarts.'}")
        elif stage == "wait_rp2":
            self._withdraw_hold()
            # a button that may still be held: not restarted from here
            back = self._gone and time.monotonic() - self._gone_at >= LET_GO_S and self._restart_waiting()
            self._finish("Cancelled. There is no backup. "
                         + (self._after_replug() if self.by_hand or not back else "The trackball restarts."))
        elif self._result is not None:
            self._finish(f"The backup is saved. Kloopy didn't wait for the trackball. {self._after_replug()}")
        else:
            back = stage == "stalled" and self._restart_waiting()
            self._finish("Cancelled. There is no backup. "
                         + (self._after_replug() if self.by_hand or not back else "The trackball restarts."))

    @staticmethod
    def _restart_waiting() -> bool:
        """The trackball may already be in flashing mode: start its firmware again, if that is possible."""
        try:
            board = picoboot.open_only_one()
        except Exception:
            return False
        try:
            board.start()
        except Exception as exc:
            get_logger().warning(f"Backup: {exc}")
        BackupDialog._restart(board)
        return True

    def confirm_stop(self) -> bool:
        """As in BuildFlashDialog. True = not busy, or the user chose to stop."""
        if not self.is_busy():
            return True
        if self._result is not None:
            what = "The backup is saved. Kloopy is waiting for the trackball to come back."
        else:
            what = "Kloopy is backing up the trackball. If you stop now, there is no backup."
        if self._was_reset and self._saved:
            what += (" Its buttons, macros and settings were reset on the way and are only put back at the end. If you "
                     f"stop now, import the backup {Path(self._saved).name} to get them back.")
        ans = QMessageBox.question(
            self, "Backup in Progress", what + "\n\nNothing on the trackball is written by reading it.\n\nStop?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        if ans != QMessageBox.StandardButton.Yes:
            return False
        if self.is_busy():  # it may have ended while the question was open
            self.cancel()
        return True

    def closeEvent(self, event) -> None:  # noqa: N802
        if not self.confirm_stop():
            event.ignore()
            return
        super().closeEvent(event)

    def reject(self) -> None:
        if self.confirm_stop():
            super().reject()
