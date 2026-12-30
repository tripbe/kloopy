"""Set up building firmware, one step after the other (build_setup.py knows the steps).

Kloopy only looks: the commands are shown for the user to run, never run from here. Looking starts programs
and asks GitHub, so it happens in a thread, one look at a time. The thread only fills in a _Look, which a timer
in the window reads: it never touches the window, which may be closed by then.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import List, Optional

from PyQt6.QtCore import QEvent, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices, QFontDatabase
from PyQt6.QtWidgets import (
    QApplication, QComboBox, QDialog, QFormLayout, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea,
    QToolButton, QVBoxLayout, QWidget,
)

from . import build_setup as bs
from . import firmware_manager as fm
from . import resources
from .basic_ui import MAIN_STYLE, heading, muted
from .log_pane import get_logger

POLL_MS = 50
PAUSE_S = 3.0  # after a look: coming back to the window starts no other one, in case the look itself took the focus


class _Look:
    """One look at what is there. `steps` and `failed` are set by the thread, then `ready`."""

    def __init__(self, method: str) -> None:
        self.method = method
        self.steps: List[bs.Step] = []
        self.failed = ""
        self.ready = False
        threading.Thread(target=self._run, name="build-setup", daemon=True).start()

    def _run(self) -> None:
        try:
            self.steps = bs.steps(self.method)
        except Exception as exc:  # whatever a program answers: say it instead of waiting forever
            self.failed = str(exc) or type(exc).__name__
        self.ready = True


def _text(text: str) -> QLabel:
    """Holds names from GitHub and paths, so never HTML."""
    lbl = QLabel(text)
    lbl.setTextFormat(Qt.TextFormat.PlainText)
    lbl.setWordWrap(True)
    return lbl


class _StepBox(QWidget):
    """One step: its title, and below it why and what to do, folded unless it is the next one."""

    def __init__(self, number: int, step: bs.Step, is_next: bool) -> None:
        super().__init__()
        self.step = step
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        state = "done" if step.done else "next" if is_next else "later"
        self.btn = QToolButton()
        self.btn.setText(f"{'✔' if step.done else '▶' if is_next else '○'}  {number}. {step.title}".replace("&", "&&")
                         + ("" if is_next else f"  ({state})"))
        self.btn.setAccessibleName(f"Step {number}, {state}: {step.title}")
        self.btn.setCheckable(True)
        self.btn.setAutoRaise(True)
        font = self.btn.font()
        font.setBold(is_next)
        self.btn.setFont(font)
        v.addWidget(self.btn)
        self.body = QWidget()
        self.inner = QVBoxLayout(self.body)
        self.inner.setContentsMargins(28, 0, 0, 8)
        self.inner.addWidget(_text(step.why))
        self.btn_copy: Optional[QPushButton] = None
        self.btn_link: Optional[QPushButton] = None
        if step.command and not step.done:
            cmd = _text(step.command)
            cmd.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
            cmd.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse
                                        | Qt.TextInteractionFlag.TextSelectableByKeyboard)
            self.inner.addWidget(cmd)
            self.btn_copy = QPushButton("Copy the Command")
            self.btn_copy.setToolTip("Then paste it into a terminal and run it there")
            self.btn_copy.clicked.connect(lambda: QApplication.clipboard().setText(step.command))
            self.inner.addWidget(self.btn_copy, alignment=Qt.AlignmentFlag.AlignLeft)
        if step.link and not step.done:
            self.btn_link = QPushButton("Open the Page")
            self.btn_link.setToolTip(step.link)
            self.btn_link.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(step.link)))
            self.inner.addWidget(self.btn_link, alignment=Qt.AlignmentFlag.AlignLeft)
        v.addWidget(self.body)
        self.btn.toggled.connect(self.body.setVisible)
        self.btn.setChecked(is_next)
        self.body.setVisible(is_next)


class BuildSetupDialog(QDialog):
    """Opened from the firmware window. chosen(method): everything is there, and the user wants to use it."""

    chosen = pyqtSignal(str)

    def __init__(self, parent: Optional[QWidget] = None, method: str = "") -> None:
        super().__init__(parent)
        self._look: Optional[_Look] = None
        self._again = False  # something changed during the look
        self._was_away = False
        self._looked_at = 0.0  # when the last look ended
        self._shown: Optional[tuple] = None
        self._draft: Optional[str] = None  # typed, but not saved
        self.edt_repo: Optional[QLineEdit] = None
        self.boxes: List[_StepBox] = []
        self._timer = QTimer(self)
        self._timer.setInterval(POLL_MS)
        self._timer.timeout.connect(self._poll)

        self.setWindowTitle("Set Up Building")
        v = QVBoxLayout(self)
        v.addWidget(heading("Set up building your own firmware"))
        intro = QLabel("You don't need any of this for the ready-made firmware. It is only for firmware with your own "
                       "build options.")
        intro.setWordWrap(True)
        v.addWidget(intro)
        v.addWidget(muted("Kloopy looks at what is there and shows the next step. It doesn't install or run anything: "
                          "copy each command and run it in a terminal yourself."))
        ways, first = bs.methods(), bs.recommended()
        if first not in ways:
            first = ways[0]
        self.cmb_method = QComboBox()
        for m in ways:
            self.cmb_method.addItem(fm.METHOD_LABELS[m] + ("  (suggested)" if m == first and len(ways) > 1 else ""), m)
        self.cmb_method.setCurrentIndex(self.cmb_method.findData(method if method in ways else first))
        form = QFormLayout()
        if len(ways) > 1:
            form.addRow("Build with:", self.cmb_method)
        else:
            self.cmb_method.setParent(self)
            self.cmb_method.hide()
            form.addRow("Build with:", QLabel(fm.METHOD_LABELS[ways[0]]))
        v.addLayout(form)
        note = bs.installed_app_note()
        if note:
            self.lbl_installed = QLabel(note)
            self.lbl_installed.setTextFormat(Qt.TextFormat.RichText)
            self.lbl_installed.setOpenExternalLinks(True)
            self.lbl_installed.setWordWrap(True)
            v.addWidget(self.lbl_installed)
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        v.addWidget(line)
        self.status = heading("", 1.1)
        v.addWidget(self.status)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        v.addWidget(self.scroll, stretch=1)
        row = QHBoxLayout()
        self.btn_check = QPushButton("Check Again")
        self.btn_check.setToolTip("Kloopy also checks when you come back to this window")
        self.btn_check.clicked.connect(self.check)
        self.btn_close = QPushButton("Close")
        self.btn_close.clicked.connect(self.close)
        self.btn_use = QPushButton("Build with This")
        self.btn_use.setStyleSheet(MAIN_STYLE)
        self.btn_use.clicked.connect(self._use)
        for b in (self.btn_check, self.btn_close, self.btn_use):
            b.setAutoDefault(False)  # Return in the name field saves the name
        row.addWidget(self.btn_check)
        row.addStretch(1)
        row.addWidget(self.btn_close)
        row.addWidget(self.btn_use)
        v.addLayout(row)
        self.cmb_method.currentIndexChanged.connect(self._other_method)
        self.resize(640, 560)
        self._clear()
        self.check()

    @property
    def method(self) -> str:
        return self.cmb_method.currentData()

    # ---- looking ----
    def check(self) -> None:
        if self._look is not None:
            self._again = True  # what it finds may be out of date already
            return
        self._look = _Look(self.method)
        self.btn_check.setEnabled(False)
        self.btn_check.setText("Checking…")
        if self._shown is None:
            self.status.setText("Checking what is there…")
        self._timer.start()

    def _poll(self) -> None:
        look = self._look
        if look is None or not look.ready:
            return
        self._timer.stop()
        self._look = None
        self._looked_at = time.monotonic()
        if self._again or look.method != self.method:
            self._again = False
            self.check()
            return
        self.btn_check.setEnabled(True)
        self.btn_check.setText("Check Again")
        if look.failed:
            get_logger().log(logging.WARNING, f"Looking at the build tools failed: {look.failed}")
            self._clear()
            self.status.setText("Kloopy couldn't check this. The log says why.")
            return
        self._show(look.steps)

    def _other_method(self) -> None:
        self._clear()
        self.check()

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() != QEvent.Type.ActivationChange:
            return
        if not self.isActiveWindow():
            self._was_away = True
        elif self._was_away:  # back from the terminal or the browser
            self._was_away = False
            if self._look is None and time.monotonic() - self._looked_at >= PAUSE_S:
                self.check()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._stop()
        super().closeEvent(event)

    def reject(self) -> None:
        self._stop()
        super().reject()

    def _stop(self) -> None:
        """A look that still runs ends by itself, and nobody reads it."""
        self._timer.stop()

    # ---- the steps ----
    def _ready(self, on: bool) -> None:
        self.btn_use.setEnabled(on)
        self.btn_use.setVisible(on)

    def _clear(self) -> None:
        self._shown, self.boxes, self.edt_repo = None, [], None
        self.scroll.setWidget(QWidget())
        self._ready(False)

    def _show(self, steps: List[bs.Step]) -> None:
        shown = (steps, fm.saved_repo())
        if shown == self._shown:  # keep what was unfolded, and the cursor
            return
        typing = self.edt_repo is not None and self.edt_repo.hasFocus()
        self._clear()
        self._shown = shown
        todo = bs.next_step(steps)
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 6, 0)
        for i, step in enumerate(steps, 1):
            box = _StepBox(i, step, step is todo)
            if step.asks_repo:
                self._add_repo_field(box, step)
            self.boxes.append(box)
            v.addWidget(box)
        v.addStretch(1)
        self.scroll.setWidget(page)
        self._ready(todo is None)
        if todo is None:
            self.status.setText("✔ Ready. Kloopy can build firmware this way.")
        else:
            self.status.setText(f"Next is step {steps.index(todo) + 1} of {len(steps)}")
        if typing and self.edt_repo is not None:
            self.edt_repo.setFocus()

    def _add_repo_field(self, box: _StepBox, step: bs.Step) -> None:
        saved = fm.saved_repo()
        if resources.github_repo_override():
            box.inner.addWidget(_text("KLOOPY_GITHUB_REPO is set and decides where builds run."))
            return
        if saved and step.done is False:
            box.inner.addWidget(_text(f"Saved is {saved}, but your account can't write there, it doesn't exist, or GitHub "
                                      "didn't answer."))
        edt = self.edt_repo = QLineEdit(saved or step.suggest if self._draft is None else self._draft)
        edt.setPlaceholderText("name/kloopy, or its address on GitHub")
        edt.setAccessibleName("Your copy on GitHub")
        edt.textEdited.connect(self._typed)
        edt.returnPressed.connect(lambda: self._save_repo(edt.text()))
        self.btn_save = QPushButton("Use This Copy")
        self.btn_save.setAutoDefault(False)
        self.btn_save.clicked.connect(lambda: self._save_repo(edt.text()))
        self.btn_forget = QPushButton("Forget It")
        self.btn_forget.setToolTip("Kloopy no longer remembers this name. Nothing changes on GitHub")
        self.btn_forget.setAutoDefault(False)
        self.btn_forget.setVisible(bool(saved))
        self.btn_forget.clicked.connect(lambda: self._save_repo("", forget=True))
        row = QHBoxLayout()
        row.addWidget(edt, stretch=1)
        row.addWidget(self.btn_save)
        row.addWidget(self.btn_forget)
        box.inner.addLayout(row)
        self.lbl_repo = _text("")
        self.lbl_repo.hide()
        box.inner.addWidget(self.lbl_repo)

    def _typed(self, text: str) -> None:
        self._draft = text
        self.lbl_repo.hide()

    def _save_repo(self, name: str, forget: bool = False) -> None:
        try:
            if not name.strip() and not forget:
                raise ValueError("Enter the name of your copy first.")
            bs.save_repo(name)
        except (ValueError, OSError) as exc:
            self.lbl_repo.setText(str(exc))
            self.lbl_repo.show()
            return
        self._draft = None
        self._ready(False)  # until the new one was looked at
        self.check()

    def _use(self) -> None:
        method = self.method
        self.close()
        self.chosen.emit(method)
