"""Pages from docs/ui/sketches.html that stand apart from the settings: no trackball (10), what
a preview changes (12), and settings side by side in a wide window (6)."""

from __future__ import annotations

import html
from typing import Callable, List, Optional, Sequence, Tuple

from PyQt6.QtCore import QTimer, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from . import platform_support
from .help_window import NOT_FOUND, open_help
from .basic_ui import WrappedLabel, basic_name, heading, muted
from .convert_lists import ConvertedLists
from .custom_channel import describe_wheel_turn
from .devices import ALL_MODELS
from .flash_settings import changed_parts
from .keycodes import QK_MACRO, QK_MO, QK_TG, QK_TO, describe_keycode, layer_of_key, user_action_name
from .layer_views import layer_short_name
from .macros import risky_steps
from .way_out import base_layer, stuck_layers

TRANSPARENT = 0x0001


# ---- no trackball ------------------------------------------------------------

class NoTrackballPage(QWidget):
    """Shown instead of the pages while no trackball can be used. It looks again by itself."""

    lookAgain = pyqtSignal()
    previewRequested = pyqtSignal(str)  # model id

    def __init__(self, find: Callable[[], Sequence], parent=None) -> None:
        super().__init__(parent)
        self._find = find
        self._seen: Tuple[str, ...] = ()
        self._tries = 0
        v = QVBoxLayout(self)
        v.addStretch(2)
        self.lbl_title = heading("", 1.6)
        self.lbl_text = QLabel()
        self.lbl_help = muted("")
        self.lbl_help.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        for lbl in (self.lbl_title, self.lbl_text, self.lbl_help):
            lbl.setWordWrap(True)
            lbl.setTextFormat(Qt.TextFormat.PlainText)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(self.lbl_title)
        v.addWidget(self.lbl_text)
        v.addSpacing(12)
        row = QHBoxLayout()
        row.addStretch(1)
        self.btn_again = QPushButton("Look again")
        self.btn_again.clicked.connect(self.lookAgain.emit)
        row.addWidget(self.btn_again)
        self.btn_try = QPushButton("Try it without a trackball")
        menu = QMenu(self.btn_try)
        for m in ALL_MODELS:
            menu.addAction(m.name, lambda i=m.model_id: self.previewRequested.emit(i))
        self.btn_try.setMenu(menu)
        row.addWidget(self.btn_try)
        self.btn_help = QPushButton("Help")
        self.btn_help.clicked.connect(lambda: open_help(NOT_FOUND, self))
        row.addWidget(self.btn_help)
        row.addStretch(1)
        v.addLayout(row)
        v.addSpacing(18)
        v.addWidget(self.lbl_help)
        v.addStretch(3)
        self._timer = QTimer(self)
        self._timer.setInterval(2000)
        self._timer.timeout.connect(self.poll)

    def start(self, name: str = "", error: str = "", seen: Sequence[str] = ()) -> None:
        """name and error: this trackball is plugged in, but could not be opened."""
        self._tries = self._tries + 1 if error and tuple(seen) == self._seen else 0
        self._seen = tuple(seen)
        if error:
            self.lbl_title.setText(f"Kloopy can't open your {name}")
            self.lbl_text.setText("It is plugged in, but it doesn't let Kloopy in.")
            self.lbl_help.setText(error)
        else:
            self.lbl_title.setText("Plug in your Ploopy trackball")
            self.lbl_text.setText("Kloopy finds it by itself.")
            self.lbl_help.setText("It's plugged in, but not found? Try another cable or USB port."
                                  + (" macOS may ask to allow Input Monitoring for Kloopy."
                                     if platform_support.IS_MACOS else ""))
        self._timer.start()

    def stop(self) -> None:
        self._timer.stop()
        self._seen, self._tries = (), 0

    def poll(self) -> None:
        if not self.window().isVisible():  # also while the Settings page is open
            return
        now = tuple(sorted(d.path for d in self._find()))
        # right after plugging in, Linux may need a moment to give access: try a few times
        if now != self._seen or (now and self._tries < 4):
            self.lookAgain.emit()


# ---- what a preview changes --------------------------------------------------

def _place(model, col: int) -> str:
    if model.is_gesture_cell(col):
        return f"Gesture {model.buttons[col].name.removeprefix('Gesture ')}"
    return f"Button {col + 1}"


def _returns(snapshot, layer: int) -> str:
    """The button on `layer` that leads straight back to the base layer, "" if there is none."""
    p = snapshot.profile
    base = base_layer(p.model, p.custom_config)
    back = {0x5200 | base, 0x5260 | layer}  # TO(base), TG(layer)
    for row in (p.keymap[layer], [a if a != TRANSPARENT else b for a, b in zip(p.keymap[layer], p.keymap[0])]):
        for col in range(p.model.real_cols):
            if row[col] in back:
                return _place(p.model, col)
    return ""


def place_name(model, place) -> str:
    kind, _layer, which = place
    return _place(model, which) if kind == "key" else f"{which.capitalize()} wheel"


class Words:
    """What places do, in plain words. old: the trackball; its names are the user's own."""

    def __init__(self, old) -> None:
        self.old = old

    @staticmethod
    def title(snap, layer: int) -> str:
        names = snap.profile.layer_names
        return layer_short_name(layer, names[layer]) if layer < len(names) else f"Layer {layer}"

    def action(self, snap, layer: int, code: int) -> str:
        own = snap.layer_action_names.get(layer)
        to = layer_of_key(code)
        name = user_action_name(code, own)
        known = name in (self.old.action_names.get(code), self.old.layer_action_names.get(layer, {}).get(code))
        if name and snap is not self.old and not known:
            return describe_keycode(code, own)  # a file may call a key anything
        if to is None or name:
            macros, i = snap.profile.macros or [], code - QK_MACRO
            if not name and 0 <= i < len(macros) and macros[i].name:
                return f"Macro “{macros[i].name}”"
            return basic_name(code, own)
        name = f"“{self.title(snap, to)}”"
        kind = code & ~0x1F
        return {QK_TO: f"go to {name}", QK_TG: f"{name} on / off", QK_MO: f"{name} while held"}.get(
            kind, basic_name(code, own))

    def does(self, snap, place) -> str:
        """place: see keep_mine.Place."""
        kind, layer, which = place
        p = snap.profile
        if kind == "turn":
            return describe_wheel_turn(p.custom_config, layer, is_right_wheel=which == "right",
                                       layer_names=snap.layer_action_names)[1]
        text, cfg = self.action(snap, layer, p.keymap[layer][which]), p.custom_config
        if cfg is not None and cfg.long is not None and layer < len(cfg.long.keys) and p.model.is_gesture_cell(which):
            long = cfg.long.keys[layer][which - p.model.gesture_cells_col]
            if long:
                text += f" (long: {self.action(snap, layer, long)})"
        return text


class Line(str):
    """A line of the list. place: it can go back to what the trackball has; ticked: it is as in the file, or
    changed by the user."""

    place: Optional[tuple] = None
    ticked = True


def _line(text: str, place, ticked: bool) -> Line:
    line = Line(text)
    line.place, line.ticked = place, ticked
    return line


def describe_changes(old, new, changes, only_notes: Sequence[str] = (), files=None,
                     choices: Sequence[tuple] = ()) -> List[Tuple[str, List[str]]]:
    """(heading, lines) for each thing a preview changes, in plain words. files: the preview as the file
    made it. choices: the places with a tick (keep_mine.choices)."""
    out: List[Tuple[str, List[str]]] = []
    model, op, np = new.profile.model, old.profile, new.profile
    words = Words(old)
    title = words.title
    for layer in sorted(changes.layers | {p[1] for p in choices}):
        fresh = layer > 0 and all(c == TRANSPARENT for c in op.keymap[layer])
        changed = [("key", layer, c) for c in changes.buttons.get(layer, ())]
        changed += [("turn", layer, s) for s in changes.wheels.get(layer, ())]
        tickable = [p for p in choices if p[1] == layer]
        lines = []
        for place in sorted({*changed, *tickable}, key=lambda p: (p[0], p[2])):
            now, was = words.does(new, place), words.does(old, place)
            where = place_name(model, place)
            if place in changed or now != was:
                text = f"{where}: {now}" + ("" if fresh else f", instead of {was}")
                lines.append(_line(text, place if place in tickable else None, True))
            else:
                theirs = words.does(files, place) if files is not None else was
                lines.append(_line(f"{where}: {was} stays" + (f", not {theirs}" if theirs != was else ""), place, False))
        out.append((f"New layer “{title(new, layer)}”" if fresh else f"Layer “{title(new, layer)}”", lines))
    macros = np.macros or []
    if changes.macros:
        lines = []
        for i in changes.macros:
            m = macros[i] if i < len(macros) else None
            name = (m.name if m else "") or f"Macro {i}"
            lines.append(f"{name}: removed" if m is None or not m.steps else
                         f"{name}: types text or uses system shortcuts, so check it first" if risky_steps(m.steps)
                         else name)
        out.append(("Macros", lines))
    if changes.settings:
        parts = changed_parts(op.custom_config, np.custom_config)
        out.append(("Settings", [parts[0].upper() + parts[1:] if parts else
                                 "Pointer, scrolling, gestures, LEDs or Tap / Hold slots"]))
    if changes.names:
        out.append(("Names", ["Names of layers or actions"]))
    if only_notes:
        out.append(("Please note", list(only_notes)))
    back = []
    stuck = stuck_layers(np.keymap, model, np.custom_config)
    base = base_layer(model, np.custom_config)
    for layer in sorted(changes.layers - {0, base}):
        name = title(new, layer)
        if layer in stuck:
            back.append(f"No way back from “{name}”: {stuck[layer]}.")
        elif _returns(new, layer):
            back.append(f"{_returns(new, layer)} on “{name}” returns to “{title(new, base)}”.")
    if back:
        out.append(("Getting back", back))
    return out


class _TickRow(QWidget):
    """A change that can be left out: ticked = as in the file, not ticked = mine stays."""

    def __init__(self, page: "ChangesPage", line: Line) -> None:
        super().__init__()
        self.place = line.place
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.tick = QCheckBox()
        self.tick.setToolTip("Take the tick off to keep what your trackball has")
        self.tick.clicked.connect(lambda on: page.keepChanged.emit(self.place, not on))
        row.addWidget(self.tick, alignment=Qt.AlignmentFlag.AlignTop)
        self.label = WrappedLabel()
        self.label.setTextFormat(Qt.TextFormat.PlainText)  # names come from files
        self.label.mouseReleaseEvent = lambda _e: self.tick.click()
        row.addWidget(self.label, stretch=1)
        self.show_line(line)

    def show_line(self, line: Line) -> None:
        self.tick.setChecked(line.ticked)
        self.tick.setAccessibleName(str(line))
        self.label.setText(str(line))


class ChangesPage(QScrollArea):
    """The list next to the picture while a preview is open."""

    keepChanged = pyqtSignal(object, bool)  # keep_mine.Place, keep mine

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.addWidget(heading("What changes"))
        v.addWidget(muted("Compared with your trackball now. Click a button in the picture to change it first."))
        self.lbl_ticks = muted("Take a tick off to keep what your trackball has there.")
        v.addWidget(self.lbl_ticks)
        self.ticks = QWidget()
        QVBoxLayout(self.ticks).setContentsMargins(0, 0, 0, 0)
        self._shape: object = None
        self.rows: List[_TickRow] = []
        self.show_ticks([])
        self.lbl = QLabel()
        self.lbl.setWordWrap(True)
        self.lbl.setTextFormat(Qt.TextFormat.RichText)
        self.lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.lists = ConvertedLists()  # instead of the text, when a setup was converted
        self.lists.hide()
        v.addWidget(self.lists)
        v.addWidget(self.ticks)
        v.addWidget(self.lbl)
        self.chk_kde = QCheckBox("Also change the mouse settings of this computer (KDE)")
        self.chk_kde.hide()
        v.addWidget(self.chk_kde)
        self.lbl_kde = muted("")
        self.lbl_kde.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_kde.hide()
        v.addWidget(self.lbl_kde)
        v.addStretch(1)
        self.setWidget(inner)

    def show_kde(self, lines: Sequence[str]) -> None:
        """The file's KDE mouse settings, where they differ from this computer's."""
        self.lbl_kde.setText("\n".join(lines))
        self.chk_kde.setVisible(bool(lines))
        self.lbl_kde.setVisible(bool(lines))

    def show_converted(self, items, ticked, also: str, expert: bool, mine: int = 0, note: str = "") -> None:
        """also: what else the preview changes, "" for nothing. mine: how many entries the user changed since."""
        self.show_ticks([])
        self.lists.show_items(items, ticked, expert, mine, note)
        self.lists.show()
        self.lbl.setText(html.escape(f"This also changes: {also}") if also else "")

    def show_ticks(self, groups: List[Tuple[str, List[str]]]) -> None:
        """The groups whose lines have a tick."""
        lines = [line for _t, group in groups for line in group]
        shape = [(t, [line.place for line in group]) for t, group in groups]
        if shape == self._shape:  # keep the rows: the one just clicked has the focus
            for row, line in zip(self.rows, lines):
                row.show_line(line)
            return
        self._shape, box = shape, self.ticks.layout()
        while box.count():
            w = box.takeAt(0).widget()
            w.hide()
            w.deleteLater()
        self.rows = []
        for title, group in groups:
            head = WrappedLabel(title)
            head.setTextFormat(Qt.TextFormat.PlainText)
            head.setStyleSheet("font-weight: bold;")
            box.addWidget(head)
            for line in group:
                self.rows.append(_TickRow(self, line))
                box.addWidget(self.rows[-1])
        self.ticks.setVisible(bool(groups))
        self.lbl_ticks.setVisible(bool(groups))

    def show_changes(self, groups: List[Tuple[str, List[str]]]) -> None:
        self.lists.hide()
        ticks = [g for g in groups if any(getattr(line, "place", None) for line in g[1])]
        self.show_ticks(ticks)
        groups = [g for g in groups if g not in ticks]
        # names come from files off the internet: never as markup
        self.lbl.setText("".join(
            f"<p style='margin-bottom:2px'><b>{html.escape(t)}</b></p><ul style='margin-top:0; margin-left:-18px'>"
            + "".join(f"<li>{html.escape(line)}</li>" for line in lines) + "</ul>"
            for t, lines in groups) or ("" if ticks else "Nothing: it is the same as your trackball."))


# ---- settings side by side ---------------------------------------------------

class Columns(QWidget):
    """Shows its widgets in as many columns as fit. plans: number of columns → for each column,
    the indexes of its widgets, top to bottom."""

    def __init__(self, widgets: Sequence[QWidget], plans: dict, parent=None) -> None:
        super().__init__(parent)
        self._widgets, self._plans, self._count = list(widgets), plans, 0
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self._cols = []
        for _ in range(max(plans)):
            holder = QWidget()
            col = QVBoxLayout(holder)
            col.setContentsMargins(0, 0, 0, 0)
            row.addWidget(holder, stretch=1)
            self._cols.append((holder, col))
        # narrower than the current columns must stay possible
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._arrange(1)

    def column_count(self) -> int:
        return self._count

    def _width_for(self, count: int) -> int:
        need = [max((self._widgets[i].minimumSizeHint().width() for i in col
                     if not self._widgets[i].isHidden()), default=0) for col in self._plans[count]]
        return max(need) * count + self.layout().spacing() * (count - 1)  # equal columns

    def minimum_width(self) -> int:
        return self._width_for(1)

    def _arrange(self, count: int) -> None:
        if count == self._count:
            return
        self._count = count
        for n, (holder, col) in enumerate(self._cols):
            while col.count():
                col.takeAt(0)
            for i in (self._plans[count][n] if n < count else ()):
                hidden = self._widgets[i].isHidden()  # changing the parent hides or shows it
                col.addWidget(self._widgets[i])
                self._widgets[i].setHidden(hidden)
            col.addStretch(1)
            holder.setVisible(n < count)

    def fit(self) -> None:
        self._arrange(next((n for n in sorted(self._plans, reverse=True) if self._width_for(n) <= self.width()), 1))
        self.setMinimumWidth(self.minimum_width())

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.fit()
