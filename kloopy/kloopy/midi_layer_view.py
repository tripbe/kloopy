"""The "MIDI layer" view of the MIDI controls page: on one layer every button chooses what the ball does. Press
"Ball ↕: Volume" and the ball turns Volume, press it again and the pointer is back (firmware with
CAP5_BALL_KNOBS; midi_controls.ball_key).

The view shows the layer of the tabs above the picture, one row for each button: what it does there, what that
sends, and Test. It only shows and asks: MidiLayerMixin (midi_layer_window.py) reads and writes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QFrame, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QMenu, QPushButton, QSizePolicy, QVBoxLayout,
    QWidget,
)

from . import midi_controls
from .basic_ui import CARD_STYLE, WrappedLabel, heading
from .midi_controls import FIXED, KNOB, NOTE, MidiControls

TRANSPARENT = 0x0001
UP_DOWN, LEFT_RIGHT = "↕ up / down", "↔ left / right"
HOW = ("On this layer a button chooses what the ball does. Press “Ball ↕: Volume” and the ball turns Volume; press "
       "it again and the pointer is back. Hold it and roll, and it ends when you let go.")
OLD_FIRMWARE = ("“Ball: Volume” needs newer firmware. This trackball's firmware has MIDI controls, but a button can't "
                "yet make the ball turn one. Update it on the Firmware page. Until then, “Two knobs with the ball” "
                "under Controls is the way.")


@dataclass
class Row:
    col: int  # the button's column in the button map (a gesture's cell for a flick)
    title: str  # "1  Lower Left", "Flick up"
    code: int
    other: str = ""  # what it does in words, when it is nothing this view offers
    below: str = ""  # what the layer below does there, for a button that takes its action from it


@dataclass
class LayerState:
    layer_name: str = ""
    is_base: bool = False
    ball_knobs: bool = True  # the firmware has the keys
    knob_wheels: bool = False  # and the wheels can turn other knobs while the ball turns one
    wheel_knobs: Sequence[Tuple[int, str, str]] = ()  # the layer's ball knobs: (index, name, "Gain, Attack" or "")
    rows: List[Row] = field(default_factory=list)
    flicks: bool = False  # the rows are a Nano 2's flicks
    flicks_work: bool = True  # a button starts gestures on this layer
    controls: Optional[MidiControls] = None
    leave_code: int = 0
    ways_out: str = ""
    stuck: bool = False
    getting_there: str = ""
    guide_known: bool = False  # the firmware reports what the ball does
    guide_on: bool = False
    can_suggest: bool = True


def sent_words(control) -> str:
    """"Knob · 1 / 7"."""
    kind = {KNOB: "Knob", NOTE: "Note", FIXED: "Value"}[control.kind]
    return f"{kind} · {control.channel} / {control.number}"


class MidiLayerView(QWidget):
    keyChosen = pyqtSignal(int, int)  # column, key code
    newControlRequested = pyqtSignal(int, str)  # column, KNOB / NOTE / FIXED
    otherRequested = pyqtSignal(int)  # column: choose any action on the Buttons page
    testRequested = pyqtSignal(int)  # the control, from 0
    wheelsRequested = pyqtSignal(int)  # a knob, to choose what the wheels turn while the ball turns it
    suggestRequested = pyqtSignal()
    pageRequested = pyqtSignal(str)
    guideToggled = pyqtSignal(bool)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self.old_card = QFrame()
        self.old_card.setObjectName("card")
        self.old_card.setStyleSheet(CARD_STYLE)
        c = QHBoxLayout(self.old_card)
        c.addWidget(WrappedLabel(OLD_FIRMWARE), stretch=1)
        self.btn_firmware = QPushButton("Go to Firmware")
        self.btn_firmware.clicked.connect(lambda: self.pageRequested.emit("firmware"))
        c.addWidget(self.btn_firmware, alignment=Qt.AlignmentFlag.AlignTop)
        v.addWidget(self.old_card)
        head = QHBoxLayout()
        self.title = heading("", 1.05)
        head.addWidget(self.title)
        self.btn_suggest = QPushButton("Suggest…")
        self.btn_suggest.setToolTip("Fill this layer: the knobs on the first buttons, scrolling, and a button that leaves it")
        self.btn_suggest.clicked.connect(self.suggestRequested.emit)
        head.addWidget(self.btn_suggest)
        head.addStretch(1)
        v.addLayout(head)
        self.lbl_how = WrappedLabel(HOW)
        self.lbl_how.setStyleSheet("color: gray;")
        v.addWidget(self.lbl_how)
        self.lbl_base = WrappedLabel("This is the layer your trackball starts on. A MIDI layer is better another one: "
                                     "choose a layer above the picture, or click “Suggest…” there.")
        v.addWidget(self.lbl_base)
        self.box = QGroupBox()
        self.grid = QGridLayout(self.box)
        self.grid.setColumnStretch(1, 1)
        v.addWidget(self.box)
        self.lbl_flicks = WrappedLabel("")
        v.addWidget(self.lbl_flicks)
        self.wheels_row = QWidget()  # what the wheels turn while the ball turns a knob: it is the knob's
        w = QVBoxLayout(self.wheels_row)
        w.setContentsMargins(0, 0, 0, 0)
        self.lbl_wheels = WrappedLabel("")
        self.lbl_wheels.setTextFormat(Qt.TextFormat.PlainText)
        w.addWidget(self.lbl_wheels)
        self._wheel_links = QHBoxLayout()
        w.addLayout(self._wheel_links)
        self.wheel_buttons: List[QPushButton] = []
        v.addWidget(self.wheels_row)
        self.lbl_out = WrappedLabel()
        self.lbl_out.setTextFormat(Qt.TextFormat.RichText)
        v.addWidget(self.lbl_out)
        there = QHBoxLayout()
        self.lbl_there = WrappedLabel()
        self.lbl_there.setTextFormat(Qt.TextFormat.RichText)
        there.addWidget(self.lbl_there, stretch=1)
        self.btn_apps = QPushButton("Layers for programs")
        self.btn_apps.setToolTip("Switch to this layer while your music program is in front")
        self.btn_apps.clicked.connect(lambda: self.pageRequested.emit("apps"))
        there.addWidget(self.btn_apps)
        v.addLayout(there)
        self.chk_guide = QCheckBox("Show on the screen which knob the ball turns (the gesture guide)")
        self.chk_guide.clicked.connect(self.guideToggled.emit)
        v.addWidget(self.chk_guide)
        v.addStretch(1)
        self.choices: List[QComboBox] = []
        self.directions: List[Optional[QComboBox]] = []
        self.tests: List[Optional[QPushButton]] = []
        self._state = LayerState()

    # ---- one row -----------------------------------------------------------
    def _entries(self, row: Row, s: LayerState) -> List[Tuple[str, Tuple]]:
        """What a row's list offers: (text, what it stands for). A heading has ("",)."""
        slots = s.controls.slots if s.controls is not None else []
        out: List[Tuple[str, Tuple]] = [
            (f"As the layer below: {row.below}" if row.below else "As the layer below", ("key", TRANSPARENT)),
            ("Nothing", ("key", 0))]
        if s.ball_knobs:
            out.append(("The ball turns", ("",)))
            out += [(f"Ball: {c.name or f'MIDI {i + 1}'}", ("ball", i)) for i, c in enumerate(slots)
                    if c is not None and c.kind == KNOB]
            out.append(("New knob…", ("new", KNOB)))
            out.append(("The ball", ("",)))
            out.append(("Ball: Scroll", ("key", midi_controls.BALL_SCROLL)))
        out.append(("A press sends", ("",)))
        out += [(f"Press: {c.name or f'MIDI {i + 1}'}", ("key", midi_controls.FIRST_KEY + 2 * i))
                for i, c in enumerate(slots) if c is not None and c.kind != KNOB]
        out += [("New note…", ("new", NOTE)), ("New fixed value…", ("new", FIXED))]
        out.append(("Layer", ("",)))
        out.append(("Leave this layer", ("key", s.leave_code)))
        out.append(("Other", ("",)))
        if row.other:
            out.append((row.other, ("keep",)))
        out.append(("Any other action…", ("other",)))
        return out

    @staticmethod
    def _now(row: Row, s: LayerState) -> Tuple:
        ball = midi_controls.control_of_ball_key(row.code)
        if ball is not None and s.ball_knobs:
            return ("ball", ball[0])
        return ("keep",) if row.other else ("key", row.code)

    def _add_row(self, n: int, row: Row, s: LayerState) -> None:
        label = QLabel(row.title)
        self.grid.addWidget(label, n, 0)
        combo = QComboBox()
        combo.setMinimumContentsLength(9)
        combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        combo.setAccessibleName(f"{row.title}: what it does on this layer")
        for text, data in self._entries(row, s):
            combo.addItem(text, data)
            if data == ("",):  # a heading: not to be chosen
                item = combo.model().item(combo.count() - 1)
                item.setEnabled(False)
                font = item.font()
                font.setBold(True)
                item.setFont(font)
        now = self._now(row, s)
        at = next((i for i in range(combo.count()) if combo.itemData(i) == now), -1)
        if at < 0:  # a ball key without its knob, a key of a control that is gone
            combo.addItem(midi_controls.key_labels(s.controls).get(row.code, "?"), ("keep",))
            at = combo.count() - 1
        combo.setCurrentIndex(at)
        combo.activated.connect(lambda i, c=combo, r=row: self._chosen(r, c, i))
        label.setBuddy(combo)
        self.grid.addWidget(combo, n, 1)
        self.choices.append(combo)
        ball = midi_controls.control_of_ball_key(row.code)
        index = ball[0] if ball is not None else (midi_controls.control_of_key(row.code) or (None,))[0]
        control = s.controls.slots[index] if index is not None and s.controls is not None else None
        direction = None
        if ball is not None and s.ball_knobs:
            direction = QComboBox()
            direction.addItems([UP_DOWN, LEFT_RIGHT])
            direction.setCurrentIndex(1 if ball[1] else 0)
            direction.setAccessibleName(f"{row.title}: which way the ball is rolled")
            direction.setToolTip("Rolling the other way does nothing")
            direction.activated.connect(
                lambda way, r=row, i=ball[0]: self.keyChosen.emit(r.col, midi_controls.ball_key(i, way == 1)))
            self.grid.addWidget(direction, n, 2)
        self.directions.append(direction)
        test = None
        if control is not None:
            test = QPushButton("Test")
            test.setToolTip(f"{sent_words(control)}. Send it once, for your program's “MIDI learn”")
            test.clicked.connect(lambda _on=False, i=index: self.testRequested.emit(i))
            self.grid.addWidget(test, n, 3)
        self.tests.append(test)

    def _chosen(self, row: Row, combo: QComboBox, i: int) -> None:
        data = combo.itemData(i)
        if data[0] == "key":
            self.keyChosen.emit(row.col, data[1])
        elif data[0] == "ball":
            c = self._state.controls.slots[data[1]]
            before = midi_controls.control_of_ball_key(row.code)
            sideways = before[1] if before is not None else (c.name or "").strip().lower() in ("pan", "balance")
            self.keyChosen.emit(row.col, midi_controls.ball_key(data[1], sideways))
        elif data[0] == "new":
            self.newControlRequested.emit(row.col, data[1])
        elif data[0] == "other":
            self.otherRequested.emit(row.col)

    # ---- the whole view ----------------------------------------------------
    def show_state(self, s: LayerState) -> None:
        self._state = s
        self.old_card.setVisible(not s.ball_knobs)
        self.title.setText(f"MIDI layer: {s.layer_name}")
        self.btn_suggest.setVisible(s.ball_knobs)
        self.btn_suggest.setEnabled(s.can_suggest)
        self.lbl_how.setVisible(s.ball_knobs)
        self.lbl_base.setVisible(s.is_base)
        while self.grid.count():
            old = self.grid.takeAt(0).widget()
            if old is not None:
                old.setParent(None)
                old.deleteLater()
        self.choices, self.directions, self.tests = [], [], []
        self.box.setTitle("What each flick does" if s.flicks else "What each button does")
        for n, row in enumerate(s.rows):
            self._add_row(n, row, s)
        self.box.setVisible(bool(s.rows) and not s.is_base)
        self.lbl_flicks.setVisible(s.flicks and not s.is_base)
        for old in self.wheel_buttons:
            self._wheel_links.removeWidget(old)
            old.setParent(None)
            old.deleteLater()
        while self._wheel_links.count():
            self._wheel_links.takeAt(0)
        self.wheel_buttons = []
        self.wheels_row.setVisible(bool(s.knob_wheels and s.wheel_knobs and not s.is_base))
        chosen = [f"{name}: {words}" for _i, name, words in s.wheel_knobs if words]
        self.lbl_wheels.setText(
            "While the ball turns a knob, each wheel can turn another one. "
            + ("Now: " + "; ".join(chosen) + ". " if chosen else "")
            + "It is chosen for the knob, so every button with that knob has the same:")
        menu = None
        if len(s.wheel_knobs) > 2:  # side by side they would make the page wider than the window
            b = QPushButton("Wheels for a knob")
            menu = QMenu(b)
            b.setMenu(menu)
            self._wheel_links.addWidget(b)
            self.wheel_buttons.append(b)
        for index, name, words in s.wheel_knobs:
            if menu is not None:
                menu.addAction(f"{name}…".replace("&", "&&"), lambda _on=False, i=index: self.wheelsRequested.emit(i))
                continue
            b = QPushButton(f"Wheels for {name}…".replace("&", "&&"))
            b.setAccessibleName(f"Wheels for {name}" + (f", now {words}" if words else ""))
            b.clicked.connect(lambda _on=False, i=index: self.wheelsRequested.emit(i))
            self._wheel_links.addWidget(b)
            self.wheel_buttons.append(b)
        self._wheel_links.addStretch(1)
        self.lbl_flicks.setText(
            "Hold the button and flick to choose what the ball does. The same flick again gives the pointer back."
            if s.flicks_work else
            "⚠ No button starts gestures on this layer, so the flicks do nothing yet. “Suggest…” makes the button "
            "the gesture button here.")
        self.lbl_out.setText(("⚠ " if s.stuck else "") + f"<b>Ways out:</b> {s.ways_out}")
        self.lbl_out.setVisible(bool(s.ways_out) and not s.is_base)
        self.lbl_there.setText(f"<b>Getting there:</b> {s.getting_there}")
        self.lbl_there.setVisible(bool(s.getting_there) and not s.is_base)
        self.btn_apps.setVisible(not s.is_base)
        self.chk_guide.setVisible(s.guide_known and s.ball_knobs)
        self.chk_guide.setChecked(s.guide_on)


def suggestion(cols: Sequence[int], controls: MidiControls, leave: int) -> List[Tuple[int, int]]:
    """(column, key) for a whole layer: the knobs on the first buttons (Pan left and right), then scrolling, the
    notes and values, and the last plain button leaves the layer."""
    cols = list(cols)
    if not cols:
        return []
    out: List[Tuple[int, int]] = []
    last = cols.pop(min(5, len(cols) - 1)) if len(cols) > 1 else None  # on an A+ and an Adept: the lower right one
    knobs = [i for i, c in enumerate(controls.slots) if c is not None and c.kind == KNOB]
    presses = [i for i, c in enumerate(controls.slots) if c is not None and c.kind != KNOB]
    room = max(0, len(cols) - 1 - min(len(presses), 1))  # keep a button for scrolling, and one for a switch
    for i in knobs[:room]:
        side = (controls.slots[i].name or "").strip().lower() in ("pan", "balance")
        out.append((cols.pop(0), midi_controls.ball_key(i, side)))
    if cols:
        out.append((cols.pop(0), midi_controls.BALL_SCROLL))
    for i in presses[:len(cols)]:
        out.append((cols.pop(0), midi_controls.FIRST_KEY + 2 * i))
    if last is not None:
        out.append((last, leave))
    return out
