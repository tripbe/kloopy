"""Copy the setup of the trackball in the window to another one of the same model (trackball_copy.py).

press a button on the other one → compare → a last question → back it up → write. The other trackball is only
ever the one whose button was pressed: its open connection is kept from the press to the end, so a number in a
list, or a path that now belongs to another trackball, never decides what is overwritten.
"""

from __future__ import annotations

import html
import logging
import threading
import time
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from PyQt6.QtCore import QTimer, pyqtSignal
from PyQt6.QtWidgets import QDialog, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout, QWidget

from . import trackball_copy as tc
from .basic_ui import MAIN_STYLE, heading, muted
from .devices import DeviceModel
from .hid_device import DiscoveredDevice
from .log_pane import get_logger
from .plain_text import QMessageBox

POLL_MS = 50
HINT_AFTER_S = 15

PRESS = "Press any button on the trackball that should be overwritten"


class CopyDialog(QDialog):
    """Not modal; the main window treats it like the flash window (flash_window.py).

    source(): the connected trackball in the window, or None. others(): the other connected ones of the model.
    open_device(found): a connected device for it; raises when it is no longer that one. before(): asks about
    unsaved changes; False = cancelled. save_backup(setup): keeps the other trackball's setup in a file.
    """

    kind = "copy"
    doing = "copied"
    telemetry = None
    stageChanged = pyqtSignal(str)
    flashed = pyqtSignal()  # never emitted: nothing is flashed
    _written = pyqtSignal(object, object)

    def __init__(
        self,
        model: DeviceModel,
        source: Callable[[], object],
        others: Callable[[], List[DiscoveredDevice]],
        open_device: Callable[[DiscoveredDevice], object],
        before: Callable[[], bool],
        save_backup: Callable[[tc.Setup], Path],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.model = model
        self._source, self._others, self._open = source, others, open_device
        self._before, self._save_backup = before, save_backup
        self._stage_now = "press"
        self._listening = False  # once every button was let go
        self._chosen: Optional[Tuple[DiscoveredDevice, object]] = None
        self._open_ones: List[Tuple[DiscoveredDevice, object]] = []
        self._setup: Optional[tc.Setup] = None  # what is copied, as it was compared
        self._target: Optional[tc.Setup] = None  # the other one, as it was compared
        self._changed = False  # one of them, since it was shown
        self._old: Optional[tc.Setup] = None  # what was on the other trackball before the first write
        self._backup: Optional[Path] = None
        self._putting_back = False
        self._thread: Optional[threading.Thread] = None
        self._since = time.monotonic()
        self._timer = QTimer(self)
        self._timer.setInterval(POLL_MS)
        self._timer.timeout.connect(self._poll)
        self._written.connect(self._on_written)

        self.setWindowTitle(f"Copy to Another Trackball — {model.short_name}")
        v = QVBoxLayout(self)
        self.status = heading(PRESS)
        self.status.setWordWrap(True)
        v.addWidget(self.status)
        self.lbl_text = QLabel()
        self.lbl_text.setWordWrap(True)
        v.addWidget(self.lbl_text)
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)
        v.addWidget(self.bar)
        v.addWidget(muted("Buttons, gestures, macros, Tap / Hold and settings are copied. The firmware isn't: flash that on "
                          "the Firmware page."))
        v.addStretch(1)
        row = QHBoxLayout()
        row.addStretch(1)
        self.btn_back = QPushButton("Put the Backup Back")
        self.btn_back.clicked.connect(self.put_back)
        self.btn_close = QPushButton("Cancel")
        self.btn_close.clicked.connect(self.close)
        self.btn_copy = QPushButton("Copy…")
        self.btn_copy.setStyleSheet(MAIN_STYLE)
        self.btn_copy.clicked.connect(self.copy)
        for b in (self.btn_back, self.btn_close, self.btn_copy):
            row.addWidget(b)
        v.addLayout(row)
        self.resize(560, 300)
        self._show_buttons()

    # ---- for the main window, as in BuildFlashDialog ----
    @property
    def stage(self) -> str:
        """press | ask | copying | done"""
        return self._stage_now

    def _go(self, stage: str) -> None:
        self._stage_now = stage
        self.stageChanged.emit(stage)
        self._show_buttons()

    def is_busy(self) -> bool:
        return self.stage == "copying"

    def finished_run(self) -> bool:
        return self.stage == "done"

    def confirm_stop(self) -> bool:
        """Writing takes a few seconds and can't be stopped halfway without leaving a mix of both setups."""
        if not self.is_busy():
            return True
        QMessageBox.information(self, "Copying", "Kloopy is writing to the other trackball. Please wait until it is "
                                                 "done; it takes a few seconds.")
        return not self.is_busy()

    # ---- which one ----
    def start(self) -> None:
        for found in self._others():
            try:
                self._open_ones.append((found, self._open(found)))
            except Exception as exc:
                self._log(f"could not open another trackball: {exc}")
        if not self._open_ones:
            self._end("✖ The other trackball can't be opened", "Connect it, wait a moment and start again.")
            return
        self._ask_for_press("")
        self._timer.start()

    def _ask_for_press(self, note: str) -> None:
        self.status.setText(PRESS)
        self.lbl_text.setText((f"<b>{html.escape(note)}</b><br><br>" if note else "")
                              + "Nothing is changed by this. The button also does what it always does, so keep the "
                                "pointer over an empty part of this window.")

    def _poll(self) -> None:
        source = self._source()
        if source is None:
            self._end("✖ The trackball in the window is no longer connected", "Nothing was changed.")
            return
        try:
            on_source = tc.pressed(source)
        except Exception as exc:
            self._log(f"the trackball in the window doesn't answer: {exc}")
            self._end("✖ The trackball in the window doesn't answer", "Nothing was changed.")
            return
        held = []
        for one in list(self._open_ones):
            try:
                if tc.pressed(one[1]):
                    held.append(one)
            except Exception as exc:
                self._log(f"another trackball went away: {exc}")
                self._drop(one)
        if not self._open_ones or (self._chosen is not None and self._chosen not in self._open_ones):
            self._end("✖ The other trackball is no longer connected", "Nothing was changed.")
        elif self._chosen is not None:
            if on_source or held:
                return  # only once all of them are let go
            self._timer.stop()
            for one in [o for o in self._open_ones if o is not self._chosen]:
                self._drop(one)
            self._compare()
        elif not self._listening:
            self._listening = not (on_source or held)
        elif on_source:
            self._listening = False
            self._ask_for_press("That is the trackball in the window, which is copied from. Press a button on the other one.")
        elif len(held) > 1:
            self._listening = False
            self._ask_for_press("Buttons of more than one trackball are pressed. Press only the one to overwrite.")
        elif held:
            self._chosen = held[0]
            self.status.setText("Let go of the button")
        elif self._since and time.monotonic() - self._since > HINT_AFTER_S:
            self._since = 0.0
            self._ask_for_press("Nothing happens when you press? Then its firmware may have been built without the Live "
                                "Matrix Test, and Kloopy can't tell which trackball it is. Flash ready-made firmware to it "
                                "first.")

    def _drop(self, one: Tuple[DiscoveredDevice, object]) -> None:
        self._open_ones.remove(one)
        try:
            one[1].close()
        except Exception as exc:
            self._log(f"closing failed: {exc}")

    # ---- what it would do ----
    def _compare(self) -> None:
        shown = self._setup, self._target
        try:
            self._setup, self._target = tc.read_setup(self._source()), tc.read_setup(self._chosen[1])
            diff = tc.compare(self._setup, self._target)
            changed = shown[0] is not None and not all(
                tc.compare(a, b).same for a, b in zip(shown, (self._setup, self._target)))
        except Exception as exc:
            self._end("✖ The trackballs couldn't be compared", f"{exc}. Nothing was changed.")
            return
        if diff.problems:
            self._end("✖ This can't be copied", " ".join(diff.problems) + " Nothing was changed. To flash, choose the other "
                      "trackball in the window and use “Flash it…” on the Firmware page.")
            return
        left = f"The other firmware has no place for: {diff.left_out}. That isn't copied." if diff.left_out else ""
        if diff.same:
            self._end("✔ Both trackballs already have the same setup", left or "There is nothing to copy.")
            return
        lines = []
        if diff.buttons:
            lines.append(f"{diff.buttons} button{'' if diff.buttons == 1 else 's'} or gestures, on all layers together")
        if diff.macros:
            lines.append("Macros")
        if diff.settings:
            lines.append(f"Settings: {diff.settings}")
        text = "<ul>" + "".join(f"<li>{html.escape(x)}</li>" for x in lines) + "</ul>"
        if left:
            text += f"<p>{html.escape(left)}</p>"
        if changed:
            text = "<p><b>A trackball was changed in the meantime. This is what differs now.</b></p>" + text
        self.status.setText("This is different on the other trackball")
        self.lbl_text.setText(text)
        self._changed = changed
        self._go("ask")

    # ---- writing ----
    def copy(self) -> None:
        if self.stage != "ask" or not self._before():
            return
        self._compare()
        if self.stage != "ask" or self._changed:  # the user hasn't seen this yet
            return
        ans = QMessageBox.question(
            self, "Overwrite the Other Trackball",
            f"Everything on the {self.model.short_name} whose button you pressed is replaced: its buttons, gestures, macros "
            "and settings. Kloopy backs them up first.\n\nReplace them?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        if ans != QMessageBox.StandardButton.Yes or self.stage != "ask":
            return
        try:
            old = tc.read_setup(self._chosen[1])
            self._backup = self._save_backup(old)
        except Exception as exc:  # no backup, no copy
            self._end("✖ The other trackball couldn't be backed up", f"{exc}. Nothing was changed.")
            return
        self._old = old
        self._log(f"backup of the other trackball: {self._backup.name}")
        self._write(self._setup, putting_back=False)

    def _write(self, setup: tc.Setup, putting_back: bool) -> None:
        self._putting_back = putting_back
        self.status.setText("Putting the backup back…" if putting_back else "Copying…")
        self.lbl_text.setText("Don't unplug the other trackball.")
        self._go("copying")
        device = self._chosen[1]

        def work() -> None:
            try:
                lost = tc.write(setup, device)
                if tc.read_setup(device).macros != setup.macros:  # write() reads the rest again
                    lost = ", ".join(filter(None, [lost, "macros"]))
                result = lost, None
            except Exception as exc:
                result = "", exc
            self._written.emit(*result)

        self._thread = threading.Thread(target=work, daemon=True)
        self._thread.start()

    def _on_written(self, lost: str, error: Optional[Exception]) -> None:
        self._thread = None
        where = f"Its old setup is in the backup {self._backup.name} (Profiles page, Backups)."
        if error is not None:
            self._log(f"writing failed: {error}", logging.WARNING)
            self._end("✖ The other trackball may now hold a mix of both setups",
                      f"It stopped answering while Kloopy was writing. {where} Plug it in again, then click “Put the Backup "
                      "Back”.", can_put_back=True)
        elif lost:
            self._end("⚠ Not everything arrived", f"Different after reading it again: {lost}. {where}",
                      can_put_back=not self._putting_back)
        elif self._putting_back:
            self._end("✔ The other trackball has its old setup again", "Everything was read again and compared.")
        else:
            self._end("✔ Copied", f"Everything was read again and is the same. {where}")

    def put_back(self) -> None:
        """The backup, onto the trackball it is from: found again by its serial number after a replug."""
        if self._old is None or self._chosen is None or self.is_busy():
            return
        was = self._chosen[0]
        self._drop_all()
        here = self._others()
        same = [d for d in here if was.serial and d.serial == was.serial] or (
            here if len(here) == 1 and not (was.serial and here[0].serial) else [])
        try:
            if not same:
                raise LookupError("it is not connected")
            self._chosen = (same[0], self._open(same[0]))
            self._open_ones = [self._chosen]
        except Exception as exc:
            self._end("✖ The other trackball isn't there yet", f"Plug it in, wait a moment and try again ({exc}).",
                      can_put_back=True)
            return
        self._write(self._old, putting_back=True)

    # ---- the end ----
    def _end(self, title: str, text: str, can_put_back: bool = False) -> None:
        self._timer.stop()
        self.status.setText(title)
        self.lbl_text.setText(html.escape(text))
        self._log(f"{title}. {text}", logging.INFO if title.startswith("✔") else logging.WARNING)
        self._can_put_back = can_put_back
        self._drop_all()
        self._go("done")

    def _drop_all(self) -> None:
        for one in list(self._open_ones):
            self._drop(one)

    _can_put_back = False

    def _show_buttons(self) -> None:
        stage = self.stage
        self.bar.setVisible(stage == "copying")
        self.btn_copy.setVisible(stage == "ask")
        self.btn_close.setVisible(stage != "copying")
        self.btn_close.setText("Close" if stage == "done" else "Cancel")
        self.btn_back.setVisible(stage == "done" and self._can_put_back)
        # Enter never starts to overwrite
        self.btn_copy.setAutoDefault(False)
        self.btn_close.setDefault(True)

    def _log(self, text: str, level: int = logging.INFO) -> None:
        get_logger().log(level, f"Copy: {text}", extra={"device": self.model.short_name.replace("Ploopy ", "")})

    def closeEvent(self, event) -> None:  # noqa: N802
        if not self.confirm_stop():
            event.ignore()
            return
        self._timer.stop()
        self._drop_all()
        super().closeEvent(event)

    def reject(self) -> None:
        if self.confirm_stop():
            self._timer.stop()
            self._drop_all()
            super().reject()
