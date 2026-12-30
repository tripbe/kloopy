"""Pages from docs/ui/sketches.html that stand apart from the settings: no trackball (10), what
a preview changes (12), and settings side by side in a wide window (6)."""

from __future__ import annotations

import html
from typing import Callable, List, Sequence, Tuple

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
from .basic_ui import basic_name, heading, muted
from .convert_lists import ConvertedLists
from .custom_channel import describe_wheel_turn
from .devices import ALL_MODELS
from .flash_settings import changed_parts
from .keycodes import QK_MO, QK_TG, QK_TO, describe_keycode, layer_of_key, user_action_name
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
    return f"Gesture {model.buttons[col].name}" if model.is_gesture_cell(col) else f"Button {col + 1}"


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


def describe_changes(old, new, changes, only_notes: Sequence[str] = ()) -> List[Tuple[str, List[str]]]:
    """(heading, lines) for each thing a preview changes, in plain words."""
    out: List[Tuple[str, List[str]]] = []
    model, op, np = new.profile.model, old.profile, new.profile

    def title(snap, layer: int) -> str:
        names = snap.profile.layer_names
        return layer_short_name(layer, names[layer]) if layer < len(names) else f"Layer {layer}"

    def known(layer: int, code: int, name: str) -> bool:
        return name in (old.action_names.get(code), old.layer_action_names.get(layer, {}).get(code))

    def action(snap, layer: int, code: int) -> str:
        own = snap.layer_action_names.get(layer)
        to = layer_of_key(code)
        name = user_action_name(code, own)
        if name and snap is new and not known(layer, code, name):
            return describe_keycode(code, own)  # a file may call a key anything
        if to is None or name:
            return basic_name(code, own)
        name = f"“{title(snap, to)}”"
        kind = code & ~0x1F
        return {QK_TO: f"go to {name}", QK_TG: f"{name} on / off", QK_MO: f"{name} while held"}.get(
            kind, basic_name(code, own))

    for layer in sorted(changes.layers):
        fresh = layer > 0 and all(c == TRANSPARENT for c in op.keymap[layer])
        lines = []
        for col in sorted(changes.buttons.get(layer, ())):
            now = action(new, layer, np.keymap[layer][col])
            was = action(old, layer, op.keymap[layer][col])
            lines.append(f"{_place(model, col)}: {now}" + ("" if fresh else f", instead of {was}"))
        for side in sorted(changes.wheels.get(layer, ())):
            turn = describe_wheel_turn(np.custom_config, layer, is_right_wheel=side == "right",
                                       layer_names=new.layer_action_names)[1]
            lines.append(f"{side.capitalize()} wheel: {turn}")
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


class ChangesPage(QScrollArea):
    """The list next to the picture while a preview is open."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.Shape.NoFrame)
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.addWidget(heading("What changes"))
        v.addWidget(muted("Compared with your trackball now. Click a button in the picture to change it first."))
        self.lbl = QLabel()
        self.lbl.setWordWrap(True)
        self.lbl.setTextFormat(Qt.TextFormat.RichText)
        self.lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.lists = ConvertedLists()  # instead of the text, when a setup was converted
        self.lists.hide()
        v.addWidget(self.lists)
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
        self.lists.show_items(items, ticked, expert, mine, note)
        self.lists.show()
        self.lbl.setText(html.escape(f"This also changes: {also}") if also else "")

    def show_changes(self, groups: List[Tuple[str, List[str]]]) -> None:
        self.lists.hide()
        # names come from files off the internet: never as markup
        self.lbl.setText("".join(
            f"<p style='margin-bottom:2px'><b>{html.escape(t)}</b></p><ul style='margin-top:0; margin-left:-18px'>"
            + "".join(f"<li>{html.escape(line)}</li>" for line in lines) + "</ul>"
            for t, lines in groups) or "Nothing: it is the same as your trackball.")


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
