"""Copy the setup of the trackball in the window to another one of the same model (trackball_copy.py).

press a button on the one to copy from → on the one to overwrite → compare → a last question → back it up →
write. Two of a model look the same in Kloopy, so only the presses decide, for both. The window switches to the
first one; the second one's open connection is kept from the press to the end. A number in a list, or a path
that now belongs to another trackball, never decides what is overwritten.
"""

from __future__ import annotations

import html
import logging
import threading
import time
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import QDialog, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout, QWidget

from . import trackball_copy as tc
from . import trackball_names
from .basic_ui import MAIN_STYLE, heading, muted
from .devices import DeviceModel
from .hid_device import DiscoveredDevice
from .log_pane import get_logger
from .plain_text import QMessageBox, plain
from .press_watch import LET_GO, PRESSED, SEVERAL, PressWatch
from .trackball_card import TrackballCard, told_apart_by

POLL_MS = 50
HINT_AFTER_S = 15

PRESS_FROM = "1. Press a button on the trackball to copy from"
PRESS_TO = "2. Now press a button on the trackball to overwrite"
IN_WINDOW = "in the window"  # that trackball, among the pressed ones


class CopyDialog(QDialog):
    """Not modal; the main window treats it like the flash window (flash_window.py).

    source(): the connected trackball in the window, or None. in_window(): what is known about it. select(found): the window switches to that one; False
    = the user kept it, because of unsaved changes. others(): the other connected ones of the model.
    open_device(found): a connected device for it; raises when it is no longer that one. before(): asks about
    unsaved changes; False = cancelled. save_backup(setup): keeps the other trackball's setup in a file.
    """

    kind = "copy"
    doing = "copied"
    telemetry = None
    stageChanged = pyqtSignal(str)
    flashed = pyqtSignal()  # never emitted: nothing is flashed
    named = pyqtSignal()  # one of the two got a name
    arrived = pyqtSignal(str, bool)  # serial number of the trackball written to; True: its backup, put back
    convertRequested = pyqtSignal(object)  # DiscoveredDevice: the one that was written to
    _written = pyqtSignal(object, object)

    def __init__(
        self,
        model: DeviceModel,
        source: Callable[[], object],
        others: Callable[[], List[DiscoveredDevice]],
        open_device: Callable[[DiscoveredDevice], object],
        in_window: Callable[[], Optional[DiscoveredDevice]],
        select: Callable[[DiscoveredDevice], bool],
        before: Callable[[], bool],
        save_backup: Callable[[tc.Setup], Path],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.model = model
        self._source, self._others, self._open = source, others, open_device
        self._in_window = in_window
        self._select, self._before, self._save_backup = select, before, save_backup
        self._stage_now = "press"
        self._watch = PressWatch()
        self._from_known = False  # by a press; it is the one in the window then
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
        self.status = heading(PRESS_FROM)
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)  # it can hold the user's name for a trackball
        v.addWidget(self.status)
        self.lbl_text = QLabel()
        self.lbl_text.setWordWrap(True)
        v.addWidget(self.lbl_text)
        cards = QHBoxLayout()
        self.card_from = TrackballCard("Copy from", model)
        self.card_to = TrackballCard("Overwrite", model, warn=True)
        for card in (self.card_from, self.card_to):
            card.named.connect(self.named)
        between = QVBoxLayout()
        arrow = heading("→", 2.0)
        arrow.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.btn_swap = QPushButton("⇄ Swap")
        self.btn_swap.setToolTip("Copy the other way round. Nothing is written yet")
        self.btn_swap.setAutoDefault(False)
        self.btn_swap.clicked.connect(self.swap)
        between.addStretch(1)
        between.addWidget(arrow)
        between.addWidget(self.btn_swap)
        between.addStretch(1)
        cards.addWidget(self.card_from, stretch=1)
        cards.addLayout(between)
        cards.addWidget(self.card_to, stretch=1)
        v.addLayout(cards, stretch=1)
        self.lbl_marks = muted("Not sure which is which? Press a button on each: it lights up in its picture. Keep the pointer "
                               "over an empty part of this window.")
        v.addWidget(self.lbl_marks)
        self.lbl_diff = QLabel()
        self.lbl_diff.setWordWrap(True)
        v.addWidget(self.lbl_diff)
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)
        v.addWidget(self.bar)
        v.addWidget(muted("Buttons, gestures, macros, Tap / Hold and settings are copied. The firmware isn't: flash that on "
                          "the Firmware page."))
        self.lbl_convert = QLabel("Is it for a computer with another system? Its shortcuts can be converted.")
        self.lbl_convert.setWordWrap(True)
        self.btn_convert = QPushButton("Convert for Another System…")
        self.btn_convert.setAutoDefault(False)
        self.btn_convert.clicked.connect(self._convert)
        v.addWidget(self.lbl_convert)
        v.addWidget(self.btn_convert, alignment=Qt.AlignmentFlag.AlignLeft)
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
        self.setMinimumSize(600, 580)  # smaller, and the pictures get cut off
        self.resize(680, 640)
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
        if self._open_others():
            self._ask_for_press("")
            self._timer.start()

    def _open_others(self) -> bool:
        """Listen to all of the model but the one in the window, which is open already."""
        self._drop_all()
        for found in self._others():
            try:
                self._open_ones.append((found, self._open(found)))
            except Exception as exc:
                self._log(f"could not open another trackball: {exc}")
        if not self._open_ones:
            self._end("✖ The other trackball can't be opened", "Connect it, wait a moment and start again.")
        return bool(self._open_ones)

    def _ask_for_press(self, note: str) -> None:
        self._watch.reset()
        self.status.setText(PRESS_TO if self._from_known else PRESS_FROM)
        text = ("Kloopy's window shows the one you just pressed: that is where the setup comes from. Everything on the next "
                "one is replaced, but Kloopy asks you first." if self._from_known else
                "This is the one with the setup you want to keep. Nothing is changed by pressing. The button also does what "
                "it always does, so keep the pointer over an empty part of this window.")
        self.lbl_text.setText((f"<b>{html.escape(note)}</b><br><br>" if note else "") + text)
        self._show_buttons()

    def _poll(self) -> None:
        source = self._source()
        if source is None:
            self._end("✖ The trackball in the window is no longer connected", "Nothing was changed.")
            return
        held: list = []
        lit = {}
        try:
            lit[IN_WINDOW] = source.get_matrix_state()
            if any(lit[IN_WINDOW]):
                held.append(IN_WINDOW)
        except Exception as exc:
            self._log(f"the trackball in the window doesn't answer: {exc}")
            self._end("✖ The trackball in the window doesn't answer", "Nothing was changed.")
            return
        for one in list(self._open_ones):
            try:
                state = one[1].get_matrix_state()
                if one is self._chosen:
                    self.card_to.show_pressed(state)
                if any(state):
                    held.append(one)
            except Exception as exc:
                self._log(f"another trackball went away: {exc}")
                self._drop(one)
        waiting_for = self._chosen or self._watch.pressed
        if not self._open_ones or (waiting_for not in (None, IN_WINDOW) and waiting_for not in self._open_ones):
            self._end("✖ The other trackball is no longer connected", "Nothing was changed.")
            return
        if self._from_known:
            self.card_from.show_pressed(lit[IN_WINDOW])
        if self.stage != "press":
            return
        event, one = self._watch.feed(held) or ("", None)
        if event == SEVERAL:
            self._ask_for_press("Buttons of more than one trackball are pressed. Press only one.")
        elif event == PRESSED:
            self.status.setText("Let go of the button")
        elif event == LET_GO and not self._from_known:
            self._copy_from(one)
        elif event == LET_GO and one is IN_WINDOW:
            self._ask_for_press("That is the one you copy from. Press a button on the other one.")
        elif event == LET_GO:
            self._chosen = one
            self._fill(self.card_to, *one)
            for other in [o for o in self._open_ones if o is not one]:
                self._drop(other)
            self._compare()
        elif self._since and time.monotonic() - self._since > HINT_AFTER_S:
            self._since = 0.0
            self._ask_for_press("Nothing happens when you press? Then its firmware may have been built without the Live "
                                "Matrix Test, and Kloopy can't tell which trackball it is. Flash ready-made firmware to it "
                                "first.")

    def _copy_from(self, one) -> None:
        """The window switches to it: so the source is always the one it shows, and the target never is."""
        self._timer.stop()  # unsaved changes may be asked about
        if one is IN_WINDOW:
            ok = self._before()
        else:
            self._drop_all()  # two connections to one trackball would get each other's answers
            ok = self._select(one[0])
            if self._source() is None:
                self._end("✖ The trackball to copy from can't be opened", "Nothing was changed.")
                return
            if not self._open_others():
                return
        if self.stage != "press":  # closed meanwhile
            return
        self._from_known = ok
        if ok:
            self._fill(self.card_from, self._in_window(), self._source())
        self._since = time.monotonic()
        self._ask_for_press("" if ok else "Nothing was chosen: Kloopy's window stays as it was.")
        self._timer.start()

    def _fill(self, card: TrackballCard, found: Optional[DiscoveredDevice], device) -> None:
        try:
            keys = list(device.get_keymap()[0])
        except Exception as exc:  # the comparison right after it says what is wrong
            self._log(f"reading the buttons failed: {exc}")
            keys = []
        card.show_trackball(found, keys)

    def swap(self) -> None:
        """The other way round. The window switches along, as it always shows the one that is copied from."""
        if self.stage != "ask" or self._chosen is None:
            return
        self._timer.stop()
        new, old = self._chosen[0], self._in_window()
        self._drop_all()
        ok = self._select(new)
        if self._source() is None or (ok and old is None):
            self._end("✖ The trackballs can't be swapped", "Nothing was changed. Start again.")
            return
        target = old if ok else new
        try:
            again = next(d for d in self._others() if (d.path, d.serial) == (target.path, target.serial))
            self._chosen = (again, self._open(again))
        except Exception as exc:
            self._end("✖ The other trackball can't be opened", f"{exc or 'It is no longer connected'}. Nothing was changed.")
            return
        self._open_ones = [self._chosen]
        self._fill(self.card_from, self._in_window(), self._source())
        self._fill(self.card_to, *self._chosen)
        self._setup = self._target = None  # nothing to compare the new comparison with
        self._timer.start()
        self._compare()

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
        # as they were read for this comparison
        self.card_from.show_keys(self._setup.keymap[0])
        self.card_to.show_keys(self._target.keymap[0])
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
        self.status.setText("3. Is this the right way round?")
        self.lbl_text.setText("The setup goes from the left one to the right one.")
        self.lbl_diff.setText("<b>This is replaced on the right one:</b>" + text)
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
            f"Copy from: {self._named(self.card_from)}\nOverwrite: {self._named(self.card_to)}\n\n"
            "The buttons, gestures, macros and settings on the second one are replaced. Kloopy backs it up first.\n\n"
            "Not sure which is which? Choose No and press a button on each: it lights up in its picture.\n\nOverwrite it?",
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

    @staticmethod
    def _named(card: TrackballCard) -> str:
        """For the screen, never for the log."""
        apart = told_apart_by(card.found) if card.found is not None else []
        side = f"on the {'right' if card.warns else 'left'}"
        if card.found is not None and trackball_names.get(card.found.serial):
            return f"{trackball_names.title(card.found)}, {side}"
        return f"the one {side}" + (f" ({', '.join(apart)})" if apart else "")

    def _write(self, setup: tc.Setup, putting_back: bool) -> None:
        self._timer.stop()  # from here on only the thread talks to it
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
        if error is None and self._chosen is not None:
            self.arrived.emit(self._chosen[0].serial, self._putting_back)
        name = trackball_names.get(self._chosen[0].serial) if self._chosen is not None else ""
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
            self.card_to.show_keys(self._old.keymap[0])
            self._end(f"✔ {name or 'The other trackball'} has its old setup again", "Everything was read again and compared.")
        else:
            self.card_to.show_keys(self._setup.keymap[0])
            self._end(f"✔ Copied to {name}" if name else "✔ Copied", f"Everything was read again and is the same. {where} Was it the wrong one? Undo puts its "
                                  "old setup back.", can_put_back=True)

    @property
    def target_serial(self) -> str:
        """Of the trackball that is overwritten; never shown or logged."""
        return self._chosen[0].serial if self._chosen is not None else ""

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

    def _convert(self) -> None:
        if self.stage == "done" and self._chosen is not None:
            self.convertRequested.emit(self._chosen[0])

    # ---- the end ----
    def _end(self, title: str, text: str, can_put_back: bool = False) -> None:
        self._timer.stop()
        self.status.setText(title)
        self.lbl_text.setText(plain(text))
        self._log(f"{title}. {text}", logging.INFO if title.startswith("✔") else logging.WARNING)
        self._can_put_back = can_put_back
        self._drop_all()
        for card in (self.card_from, self.card_to):
            card.show_pressed([])  # nobody listens any more
        self._go("done")

    def _drop_all(self) -> None:
        for one in list(self._open_ones):
            self._drop(one)

    _can_put_back = False

    def _show_buttons(self) -> None:
        stage = self.stage
        self.bar.setVisible(stage == "copying")
        self.btn_swap.setEnabled(stage == "ask")
        self.lbl_diff.setVisible(stage == "ask")
        self.lbl_marks.setVisible(stage == "ask")
        self.btn_back.setText("Undo: Put the Backup Back" if self.status.text().startswith("✔") else "Put the Backup Back")
        self.btn_copy.setVisible(stage == "ask")
        self.btn_close.setVisible(stage != "copying")
        self.btn_close.setText("Close" if stage == "done" else "Cancel")
        self.btn_back.setVisible(stage == "done" and self._can_put_back)
        same = stage == "done" and self._chosen is not None and self.status.text().startswith("✔") and not self._putting_back
        self.lbl_convert.setVisible(same)
        self.btn_convert.setVisible(same)
        # Enter never starts to overwrite
        self.btn_copy.setAutoDefault(False)
        self.btn_close.setDefault(True)

    def _log(self, text: str, level: int = logging.INFO) -> None:
        found = self.card_from.found  # like the main window's lines: the one it is about, by the user's name
        name = trackball_names.get(found.serial) if found is not None else ""
        get_logger().log(level, f"Copy: {text}", extra={"device": name or self.model.short_name.replace("Ploopy ", "")})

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
