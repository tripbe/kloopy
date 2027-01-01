"""The page "Layers for programs": which layer the trackball switches to when a program comes to the front.

It only edits app_layers.json (hud_apps.py); the guide reads the file again and does the switching. Nothing is
written to the trackball. Program names and ids stay in this window: no logs, no reports.
"""

from __future__ import annotations

import json
import time
from dataclasses import replace
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from PyQt6.QtCore import QSize, Qt, QTimer
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFrame, QGridLayout, QHBoxLayout,
    QLabel, QPushButton, QScrollArea,
    QVBoxLayout, QWidget)

from . import guide_start, hud_apps, platform_support, terminal_keys
from .basic_ui import WrappedLabel, muted, short_file_name
from .hud_apps import AppRules, Layer
from .hud_settings_dialog import guide_running
from .app_icon import make_app_icon
from .icon_chooser import icon_from_image
from .installed_programs import Program
from .plain_text import QMessageBox, plain
from .program_picker import ProgramPicker
from .ring_icons import IconLoader

ICON = 22
WIDEST = 720
START_S = 5  # the background process needs a moment


class LayerChoice(QComboBox):
    """The layers of this trackball. A rule keeps its own way of saying it (a name, a number, or a layer this
    trackball doesn't have) until another one is chosen."""

    def __init__(self, layers: Sequence[Tuple[str, str]], rule: Optional[Layer], leave: bool = False) -> None:
        """layers: (the name the user gave it or "", the name shown) for each layer."""
        super().__init__()
        self.values: List[Optional[Layer]] = []
        if leave:
            self._add("Leave the layer as it is", None)
        first = len(self.values)
        given = [own.strip().casefold() for own, _shown in layers]
        for i, (own, shown) in enumerate(layers):
            # by name, so it is right on every trackball; the guide takes the first layer with that name
            by_name = own.strip() and given.index(own.strip().casefold()) == i
            self._add(f"{i} · {shown}", own.strip() if by_name else i)
        shown_names = {i: shown for i, (_own, shown) in enumerate(layers)}
        number = hud_apps.layer_number(rule, shown_names)
        self.missing = rule is not None and (number is None or number >= len(layers))
        if rule is None:
            self.setCurrentIndex(0)
        elif self.missing:
            what = f"Layer {rule}" if isinstance(rule, int) else rule
            self._add(what, rule)
            self.setItemData(self.count() - 1, "This trackball has no such layer", Qt.ItemDataRole.ToolTipRole)
            self.setCurrentIndex(self.count() - 1)
        else:
            self.values[first + number] = rule
            self.setCurrentIndex(first + number)
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(16)

    def _add(self, text: str, value: Optional[Layer]) -> None:
        self.addItem(text)
        self.values.append(value)

    @property
    def value(self) -> Optional[Layer]:
        return self.values[self.currentIndex()]


class AddProgramDialog(QDialog):
    def __init__(self, layers: Optional[Sequence[Tuple[str, str]]], parent=None, title: str = "") -> None:
        """layers None: a program that gets no layer (to ignore, or a terminal)."""
        super().__init__(parent)
        self.setWindowTitle(title or ("Add a Program" if layers is not None else "Ignore a Program"))
        v = QVBoxLayout(self)
        self.picker = ProgramPicker(launcher=False)
        v.addWidget(self.picker, stretch=1)
        self.cmb: Optional[LayerChoice] = None
        if layers is not None:
            row = QHBoxLayout()
            row.addWidget(QLabel("Layer:"))
            self.cmb = LayerChoice(layers, 0)
            self.cmb.setAccessibleName("Layer")
            row.addWidget(self.cmb, stretch=1)
            v.addLayout(row)
        self.lbl = WrappedLabel()
        self.lbl.setStyleSheet("color: gray;")
        v.addWidget(self.lbl)
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        v.addWidget(box)
        self.btn_ok = box.button(QDialogButtonBox.StandardButton.Ok)
        self.btn_ok.setText("Add")
        self.picker.changed.connect(self._check)
        self._check()
        self.resize(420, 440)
        self.picker.edit.setFocus()

    @property
    def app_id(self) -> Optional[str]:
        program = self.picker.program
        if hud_apps.BY_FILE and program is not None and not program.app_id:
            return None  # its shortcut doesn't say which file it starts (Store apps)
        return hud_apps.app_id(program.front_id if program is not None and program.front_id else self.picker.text)

    def _check(self) -> None:
        self.btn_ok.setEnabled(self.app_id is not None)
        if hud_apps.BY_FILE:
            self.lbl.setText(
                "Kloopy can't tell which file this program has. Type its name, for example vlc.exe."
                if self.picker.text and self.app_id is None else
                "Not in the list? Type the name of its file, for example vlc.exe. The Task Manager shows it: right-click "
                "the program › Go to details.")
            return
        self.lbl.setText(
            "This isn't a program in the list, and its id can't have spaces or special characters."
            if self.picker.text and self.app_id is None else
            "Not in the list? Type its id, for example com.apple.finder. The Terminal shows it with: "
            "osascript -e 'id of app \"Finder\"'" if platform_support.desktop() == "macos" else
            "Not in the list? Type its id, for example org.kde.konsole. KDE shows it in System Settings › Window "
            "Management › Window Rules › Add New… › Detect Window Properties, as the desktop file name.")


class AppLayersPage(QWidget):
    def __init__(self, win, *, running: Callable[[], bool] = guide_running,
                 start: Callable[[], None] = lambda: platform_support.start_detached(platform_support.hud_command()),
                 programs: Optional[Callable[[], Sequence[Program]]] = None,
                 status: Optional[Callable[[], Optional[str]]] = None) -> None:
        """status: how the running guide says switching is doing (hud_apps.read_status)."""
        super().__init__()
        self._win, self._running, self._start = win, running, start
        self._status = status or hud_apps.read_status
        self._starting = -float("inf")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(self.scroll)
        page = QWidget()
        sides = QHBoxLayout(page)
        inside = QWidget()
        inside.setMaximumWidth(WIDEST)
        sides.addWidget(inside, stretch=1000)
        sides.addStretch(1)
        self.scroll.setWidget(page)
        v = QVBoxLayout(inside)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(muted("A program can have its own layer, such as Media for a player. This works with or without the "
                          "gesture guide. The list is kept on this computer, and every change counts at once."))
        self.chk_on = QCheckBox("Switch the layer when one of these programs comes to the front")
        self.chk_on.setToolTip("Works with or without the gesture guide on the screen. Off keeps the list.")
        v.addWidget(self.chk_on)

        self.problem = QFrame()
        self.problem.setFrameShape(QFrame.Shape.StyledPanel)
        p = QHBoxLayout(self.problem)
        self.lbl_problem = WrappedLabel()
        p.addWidget(self.lbl_problem, stretch=1)
        self.btn_problem = QPushButton()
        self.btn_problem.clicked.connect(self._solve)
        p.addWidget(self.btn_problem)
        v.addWidget(self.problem)

        self.frame = QFrame()
        self.frame.setFrameShape(QFrame.Shape.StyledPanel)
        self._list = QVBoxLayout(self.frame)
        self._list.setContentsMargins(0, 0, 0, 0)
        v.addWidget(self.frame)
        self.btn_add = QPushButton("Add a program…")
        self.btn_add.clicked.connect(self._add)
        row = QHBoxLayout()
        row.addWidget(self.btn_add)
        row.addStretch(1)
        v.addLayout(row)

        self.other_row = QHBoxLayout()
        lbl = QLabel("All other programs:")
        self.other_row.addWidget(lbl)
        self.cmb_other: Optional[LayerChoice] = None
        self._other_label = lbl
        v.addLayout(self.other_row)
        v.addWidget(muted("Kloopy only goes back if it switched the layer itself. A layer you chose with a button "
                          "stays until the next program from the list."))
        head = QLabel("Programs to ignore")
        font = head.font()
        font.setBold(True)
        head.setFont(font)
        v.addSpacing(8)
        v.addWidget(head)
        v.addWidget(muted("The layer stays as it is while one of these is in front."))
        self.ignore_frame = QFrame()
        self.ignore_frame.setFrameShape(QFrame.Shape.StyledPanel)
        self._ignore_list = QVBoxLayout(self.ignore_frame)
        self._ignore_list.setContentsMargins(0, 0, 0, 0)
        v.addWidget(self.ignore_frame)
        self.btn_ignore = QPushButton("Add a program…")
        self.btn_ignore.setAccessibleName("Add a program to ignore")
        self.btn_ignore.clicked.connect(self._add_ignored)
        row = QHBoxLayout()
        row.addWidget(self.btn_ignore)
        row.addStretch(1)
        v.addLayout(row)
        v.addSpacing(8)
        self.spin_delay = QDoubleSpinBox()
        self.spin_delay.setDecimals(1)
        self.spin_delay.setSingleStep(0.1)
        self.spin_delay.setRange(*(ms / 1000 for ms in hud_apps.DELAY_MS))
        self.spin_delay.setSuffix(" s")
        self.spin_delay.setSpecialValueText("at once")
        self.spin_delay.setKeyboardTracking(False)  # not for every digit typed
        self.spin_delay.setToolTip("So that nothing switches when you only pass a program with Alt+Tab")
        lbl = QLabel("Switch when a program has been in front for:")
        lbl.setBuddy(self.spin_delay)
        row = QHBoxLayout()
        row.addWidget(lbl)
        row.addWidget(self.spin_delay)
        row.addStretch(1)
        v.addLayout(row)
        self.chk_ask = QCheckBox("Ask before switching to a program's layer")
        self.chk_ask.setToolTip("Going back happens without asking")
        self.chk_message = QCheckBox("Show a short message when the layer was switched")
        for w in (self.chk_ask, self.chk_message):
            v.addWidget(w)
        page, self.terminal_part = v, QWidget()  # only with firmware built with it, see show_problem
        v.addWidget(self.terminal_part)
        v = QVBoxLayout(self.terminal_part)
        v.setContentsMargins(0, 8, 0, 0)
        head = QLabel("In a terminal")
        head.setFont(font)
        v.addWidget(head)
        self.chk_safe = QCheckBox("Send safe shortcuts while a terminal is in front")
        self.chk_safe.setToolTip("Works on every layer, with or without the list above. Macros and your keyboard stay as they are.")
        v.addWidget(self.chk_safe)
        v.addWidget(muted(f"The trackball's Ctrl+C and Ctrl+V become {'Cmd+C and Cmd+V' if platform_support.desktop() == 'macos' else 'Ctrl+Shift+C and Ctrl+Shift+V'}, so that copying "
                          "doesn't stop a running program. Ctrl+X, Z, D, S and W aren't sent. Kloopy knows the usual terminals, "
                          "but not one inside an editor."))
        self.terminals_frame = QFrame()
        self.terminals_frame.setFrameShape(QFrame.Shape.StyledPanel)
        self._terminal_list = QVBoxLayout(self.terminals_frame)
        self._terminal_list.setContentsMargins(0, 0, 0, 0)
        v.addWidget(self.terminals_frame)
        self.btn_terminal = QPushButton("Add another terminal…")
        self.btn_terminal.clicked.connect(self._add_terminal)
        row = QHBoxLayout()
        row.addWidget(self.btn_terminal)
        row.addStretch(1)
        v.addLayout(row)
        v = page
        v.addSpacing(8)
        lbl = muted('To have this as soon as you log in: <a href="background">Settings › In the background</a>')
        lbl.linkActivated.connect(win._open_settings)
        v.addWidget(lbl)
        v.addStretch(1)
        self.spin_delay.valueChanged.connect(lambda s: self._save(delay_ms=round(s * 1000)))
        self.chk_on.toggled.connect(lambda on: self._save(on=on))
        self.chk_ask.toggled.connect(lambda on: self._save(ask=on))
        self.chk_message.toggled.connect(lambda on: self._save(message=on))
        self.chk_safe.toggled.connect(lambda on: self._save(safe_keys=on))
        self.icons = IconLoader(programs, self)
        self.icons.changed.connect(self._show_programs)
        self._rows: Dict[str, Tuple[QLabel, QLabel, QLabel, LayerChoice, QPushButton]] = {}
        self._ignored: Dict[str, Tuple[QLabel, QLabel, QLabel, QPushButton]] = {}
        self._terminals: Dict[str, Tuple[QLabel, QLabel, QLabel, QPushButton]] = {}
        self.rules = AppRules(apps={})
        self.refresh()
        self.icons.want(["app:"])  # starts reading the installed programs
        self._timer = QTimer(self)  # the guide may be started, paused or stopped meanwhile
        self._timer.setInterval(2000)
        self._timer.timeout.connect(self.show_problem)

    def refresh(self) -> None:
        """The page is shown again, or the trackball changed: its layers, and the file as it is now."""
        own = self._win.layer_names_store.get(self._win.model.model_id, self._win._names_of)
        self.layers = [(own.get(i, ""), name.removeprefix(f"L{i}: ")) for i, name in enumerate(self._win.layer_names)]
        self.reload()
        self.show_problem()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        self.spin_delay.interpretText()  # a number typed and not confirmed yet
        self._timer.stop()
        super().hideEvent(event)

    # -- the rules --

    def _damaged(self) -> bool:
        path = hud_apps.rules_path()
        try:
            return path.exists() and not isinstance(json.loads(path.read_text(encoding="utf-8")), dict)
        except (OSError, ValueError):
            return True

    def reload(self) -> None:
        self.rules = hud_apps.load_rules()
        inside = QWidget()
        grid = QGridLayout(inside)
        grid.setColumnStretch(1, 1)
        self._rows = {}
        for app_id, layer in self.rules.apps.items():
            icon, name, ident = QLabel(), QLabel(), QLabel()
            icon.setFixedSize(QSize(ICON, ICON))
            for lbl in (name, ident):
                lbl.setTextFormat(Qt.TextFormat.PlainText)
            ident.setStyleSheet("color: gray;")
            texts = QVBoxLayout()
            texts.setSpacing(0)
            texts.addWidget(name)
            texts.addWidget(ident)
            cmb = LayerChoice(self.layers, layer)
            note = QLabel("This trackball has no such layer")
            note.setVisible(cmb.missing)
            texts.addWidget(note)
            cmb.activated.connect(lambda _i, a=app_id, c=cmb, n=note: (self._set(a, c.value), n.setVisible(
                c.missing and c.currentIndex() == c.count() - 1)))
            btn = QPushButton("Remove")
            btn.clicked.connect(lambda _c=False, a=app_id: self._remove(a))
            r = grid.rowCount()
            grid.addWidget(icon, r, 0)
            grid.addLayout(texts, r, 1)
            grid.addWidget(cmb, r, 2)
            grid.addWidget(btn, r, 3)
            self._rows[app_id] = (icon, name, ident, cmb, btn)
        if not self._rows:
            grid.addWidget(muted("The file with your list can't be read. Your next change starts a new one."
                                 if self._damaged() else "No program has a layer yet."), 1, 0, 1, 4)
        while self._list.count():
            self._list.takeAt(0).widget().deleteLater()
        self._list.addWidget(inside)
        self._ignored = self._plain_list(self._ignore_list, self.rules.ignore, self._remove_ignored)
        self._terminals = self._plain_list(self._terminal_list, self.rules.terminals, self._remove_terminal)
        self.terminals_frame.setVisible(bool(self._terminals))
        self.btn_terminal.setEnabled(len(self.rules.terminals) < hud_apps.MAX_RULES)
        self.btn_ignore.setEnabled(len(self.rules.ignore) < hud_apps.MAX_RULES)
        if self.cmb_other is not None:
            self.other_row.removeWidget(self.cmb_other)
            self.cmb_other.deleteLater()
        self.cmb_other = LayerChoice(self.layers, self.rules.otherwise, leave=True)
        self.cmb_other.setAccessibleName("Layer for all other programs")
        self._other_label.setBuddy(self.cmb_other)
        self.cmb_other.activated.connect(lambda _i: self._save(otherwise=self.cmb_other.value))
        self.other_row.addWidget(self.cmb_other, stretch=1)
        self.btn_add.setEnabled(len(self.rules.apps) < hud_apps.MAX_RULES)
        for w, set_to, value in ((self.spin_delay, self.spin_delay.setValue, self.rules.delay_ms / 1000),
                                 (self.chk_on, self.chk_on.setChecked, self.rules.on),
                                 (self.chk_ask, self.chk_ask.setChecked, self.rules.ask),
                                 (self.chk_message, self.chk_message.setChecked, self.rules.message),
                                 (self.chk_safe, self.chk_safe.setChecked, self.rules.safe_keys)):
            w.blockSignals(True)
            set_to(value)
            w.blockSignals(False)
        self._show_programs()

    def _plain_list(self, into: QVBoxLayout, ids: Sequence[str], remove: Callable[[str], None]) -> Dict[str, tuple]:
        """Programs without a layer, each with a button that takes it off the list."""
        inside = QWidget()
        grid = QGridLayout(inside)
        grid.setColumnStretch(1, 1)
        rows = {}
        for app_id in ids:
            icon, name, ident = QLabel(), QLabel(), QLabel()
            icon.setFixedSize(QSize(ICON, ICON))
            for lbl in (name, ident):
                lbl.setTextFormat(Qt.TextFormat.PlainText)
            ident.setStyleSheet("color: gray;")
            texts = QVBoxLayout()
            texts.setSpacing(0)
            texts.addWidget(name)
            texts.addWidget(ident)
            if into is self._ignore_list and app_id in self.rules.apps:  # only from a file changed by hand
                texts.addWidget(QLabel("It has a layer of its own above, and that counts."))
            btn = QPushButton("Remove")
            btn.clicked.connect(lambda _c=False, a=app_id: remove(a))
            r = grid.rowCount()
            grid.addWidget(icon, r, 0)
            grid.addLayout(texts, r, 1)
            grid.addWidget(btn, r, 2)
            rows[app_id] = (icon, name, ident, btn)
        if not rows:
            grid.addWidget(muted("No program is ignored."), 1, 0, 1, 3)
        while into.count():
            into.takeAt(0).widget().deleteLater()
        into.addWidget(inside)
        return rows

    def _show_programs(self) -> None:
        """Names and icons, once the installed programs are read; until then (and for others) the id."""
        installed = [p for p in self.icons.installed() or () if p.app_id or not hud_apps.BY_FILE]
        known = {hud_apps.app_id(p.ident): p for p in installed if not hud_apps.BY_FILE}  # macOS: rules from before the bundle ids
        known.update({hud_apps.app_id(p.front_id): p for p in installed})
        wanted = {a: f"app:{known[a].ident}" for a in (*self._rows, *self._ignored, *self._terminals) if a in known}
        self.icons.want(wanted.values())
        for verb, app_id, (icon, name, ident, btn) in (*(("Stop ignoring", *i) for i in self._ignored.items()),
                                                       *(("Remove", *i) for i in self._terminals.items())):
            # Kloopy started from its source folder isn't among the installed programs
            title = known[app_id].name if app_id in known else "Kloopy" if app_id == "kloopy" else app_id
            name.setText(short_file_name(title, 32))
            ident.setText(short_file_name(app_id, 36))
            ident.setVisible(title.lower() != app_id)
            name.setToolTip(plain(f"{title}\n{app_id}" if title != app_id else app_id))
            btn.setAccessibleName(f"{verb} {title}")
            image = self.icons.image(wanted[app_id]) if app_id in wanted else None
            if image is None and app_id == "kloopy":
                icon.setPixmap(make_app_icon().pixmap(ICON, ICON))
            else:
                icon.setPixmap(icon_from_image(image, side=ICON).pixmap(ICON, ICON))
        for app_id, (icon, name, ident, cmb, btn) in self._rows.items():
            title = known[app_id].name if app_id in known else app_id
            name.setText(short_file_name(title, 32))
            ident.setText(short_file_name(app_id, 36))
            ident.setVisible(title != app_id)
            name.setToolTip(plain(f"{title}\n{app_id}" if title != app_id else app_id))
            cmb.setAccessibleName(f"Layer for {title}")
            btn.setAccessibleName(f"Remove {title}")
            image = self.icons.image(wanted[app_id]) if app_id in wanted else None
            icon.setPixmap(icon_from_image(image, side=ICON).pixmap(ICON, ICON))

    def _save(self, **change) -> bool:
        new = replace(hud_apps.load_rules(), **change)  # the file may have been changed by hand meanwhile
        try:
            hud_apps.save_rules(new)
        except OSError as exc:
            QMessageBox.warning(self, "Layers for Programs", f"The list couldn't be saved: {exc.strerror or 'error'}.")
            self.reload()
            return False
        self.rules = new
        self._settle()
        return True

    def _settle(self) -> None:
        """The first rule starts the background process; with none left it needn't start at login any more."""
        if not guide_start.can_switch_here():
            return
        try:
            if guide_start.switching_wanted():
                self._win._no_ring_unasked()
            if guide_start.settle(self._running, self._start):
                self._starting = time.monotonic()
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Layers for Programs", f"Starting the switching didn't work: {exc}")
        self.show_problem()

    def _set(self, app_id: str, layer: Optional[Layer]) -> None:
        if layer is not None:
            self._save(apps={**hud_apps.load_rules().apps, app_id: layer})

    def _remove(self, app_id: str) -> None:
        at = list(self._rows).index(app_id)
        if self._save(apps={a: x for a, x in hud_apps.load_rules().apps.items() if a != app_id}):
            self.reload()
            left = [row[4] for row in self._rows.values()]
            (left[min(at, len(left) - 1)] if left else self.btn_add).setFocus()

    def _add(self) -> None:
        dlg = AddProgramDialog(self.layers, self)
        try:
            if dlg.exec() and dlg.app_id is not None:
                self.add_rule(dlg.app_id, dlg.cmb.value)
        finally:
            dlg.deleteLater()

    def _title(self, app_id: str) -> str:
        row = self._rows.get(app_id) or self._ignored.get(app_id)
        return row[1].text() if row else app_id

    def _add_ignored(self) -> None:
        dlg = AddProgramDialog(None, self)
        try:
            if dlg.exec() and dlg.app_id is not None:
                self.ignore_program(dlg.app_id)
        finally:
            dlg.deleteLater()

    def ignore_program(self, app_id: str) -> None:
        """A program is never in both lists: with a layer of its own, the user says which it is to be."""
        now = hud_apps.load_rules()
        apps = dict(now.apps)
        if app_id in apps:
            answer = QMessageBox.question(
                self, "Layers for Programs",
                f"{self._title(app_id)} has a layer of its own. Take that away and ignore the program instead?")
            if answer != QMessageBox.StandardButton.Yes:
                return
            del apps[app_id]
        if self._save(apps=apps, ignore=tuple(dict.fromkeys((*now.ignore, app_id)))):
            self.reload()
            if app_id in self._ignored:
                self._ignored[app_id][3].setFocus()
                QTimer.singleShot(0, self._show_focused)

    def _remove_ignored(self, app_id: str) -> None:
        at = list(self._ignored).index(app_id)
        if self._save(ignore=tuple(a for a in hud_apps.load_rules().ignore if a != app_id)):
            self.reload()
            left = [row[3] for row in self._ignored.values()]
            (left[min(at, len(left) - 1)] if left else self.btn_ignore).setFocus()

    def _add_terminal(self) -> None:
        dlg = AddProgramDialog(None, self, "Add a Terminal")
        try:
            if dlg.exec() and dlg.app_id is not None:
                self.add_terminal(dlg.app_id)
        finally:
            dlg.deleteLater()

    def add_terminal(self, app_id: str) -> None:
        if terminal_keys.is_terminal((app_id,)):
            QMessageBox.information(self, "Layers for Programs", "Kloopy knows this terminal already.")
        elif self._save(terminals=tuple(dict.fromkeys((*hud_apps.load_rules().terminals, app_id)))):
            self.reload()
            if app_id in self._terminals:
                self._terminals[app_id][3].setFocus()
                QTimer.singleShot(0, self._show_focused)

    def _remove_terminal(self, app_id: str) -> None:
        if self._save(terminals=tuple(a for a in hud_apps.load_rules().terminals if a != app_id)):
            self.reload()
            left = [row[3] for row in self._terminals.values()]
            (left[0] if left else self.btn_terminal).setFocus()

    def add_rule(self, app_id: str, layer: Optional[Layer]) -> None:
        now = hud_apps.load_rules()
        if layer is not None and self._save(apps={**now.apps, app_id: layer},
                                            ignore=tuple(a for a in now.ignore if a != app_id)):
            self.reload()
            if app_id in self._rows:
                self._rows[app_id][3].setFocus()
                QTimer.singleShot(0, self._show_focused)

    def _show_focused(self) -> None:
        w = self.window().focusWidget()
        if w is not None and self.scroll.isAncestorOf(w):
            self.scroll.ensureWidgetVisible(w)

    # -- why it may not work --

    def show_problem(self) -> None:
        text, button = "", ""
        self.terminal_part.setVisible(self.rules.safe_keys or self._win._fw_has("has_terminal"))
        only_keys = self.rules.safe_keys and not self.rules.switches  # nothing switches layers
        if not guide_start.can_switch_here():
            text = "This works only with KDE Plasma on Wayland, macOS and Windows for now. You can fill in the list, but nothing " \
                   "switches on this computer."
        elif guide_start.switching_wanted() and not self._running() and time.monotonic() - self._starting > START_S:
            text, button = "Kloopy's background program does the switching, and it isn't running.", "Start it"
        elif self.rules.safe_keys and not self._win._no_trackball and not self._win._fw_has("has_terminal"):
            text = "Safe shortcuts in a terminal aren't in this trackball's firmware: build your own " \
                   "with that option, on the Firmware page."
        elif not self._win._no_trackball and not self._win._fw_has("can_set_layer"):
            text = "The firmware on this trackball can't switch layers from the computer. A newer one is on the " \
                   "Firmware page."
        elif guide_start.switching_wanted() and self._running():  # its last word is only true while it runs
            text = {hud_apps.STATE_ON: "Kloopy sees which program is in front." if only_keys else "Switching works.",
                    hud_apps.STATE_RETRYING: "Waiting for the desktop. Kloopy tries again every few seconds.",
                    hud_apps.STATE_OFF: "" if only_keys else "Switching is off."}.get(self._status(), "")
        self.lbl_problem.setText(text)
        self.btn_problem.setText(button)
        self.btn_problem.setVisible(bool(button))
        self.problem.setVisible(bool(text))

    def _solve(self) -> None:
        self._settle()
