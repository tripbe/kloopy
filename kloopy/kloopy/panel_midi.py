"""The "MIDI controls" page of the panel: up to 16 controls for music programs, set up here and then put on
wheels, buttons and gestures like any other action (midi_controls.py, firmware option "MIDI controls").

Like the Tap / Hold slots they are a draft until "Save Controls". The names are Kloopy's own: the trackball has
no room for them, so the window keeps them for this trackball (MainWindow, midi_names.json)."""

from __future__ import annotations

import copy
from typing import Callable, Dict, List, Optional, Tuple

from PyQt6.QtCore import QSize, Qt, QTimer
from PyQt6.QtWidgets import (
    QButtonGroup, QComboBox, QFormLayout, QFrame, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMenu, QPushButton, QRadioButton, QScrollArea, QSpinBox, QStackedWidget, QVBoxLayout, QWidget,
)

from . import midi_controls
from .basic_ui import CARD_STYLE, MAIN_STYLE, WrappedLabel, heading, muted
from .custom_channel import WHEEL_MODE_CUSTOM_KEYS, describe_wheel_turn
from .dragged import drag_label
from .explain import HelpButton
from .help_window import MIDI_CONTROLS
from .midi_controls import FIXED, KNOB, NOTE, MidiControl, MidiControls
from .midi_layer_view import MidiLayerView

__all__ = ["MidiPanelMixin", "control_summary", "kind_name"]

KINDS = ((KNOB, "Knob", "up and down, like a volume knob"),
         (NOTE, "Note", "sounds while the button is held"),
         (FIXED, "Fixed value", "one value, like a switch"))
PROGRAMS = (("reaper", "REAPER"), ("ardour", "Ardour"), ("qtractor", "Qtractor"), ("lmms", "LMMS"))
LIMIT = ("The trackball only sends. It doesn't know where a fader stands in your program, so a knob nudges it "
         "from where it is. With “Position” the trackball counts itself, and the first turn can make the value jump.")
NOTE_MS = 200  # how long Test holds a note or a fixed value down
_dragging = [False]  # a control is being dragged from the page's list: as a whole, not one of its keys


def dragging_control() -> bool:
    return _dragging[0]


def kind_name(kind: str) -> str:
    return next(title for key, title, _what in KINDS if key == kind)


def control_summary(control: MidiControl) -> str:
    """"Knob · 1 / 7": what it is, its channel and number."""
    return f"{kind_name(control.kind)} · {control.channel} / {control.number}"


def _hint(text: str) -> QLabel:
    lbl = muted(text)
    lbl.setWordWrap(True)
    return lbl


def _line() -> QFrame:
    f = QFrame()
    f.setFrameShape(QFrame.Shape.HLine)
    f.setStyleSheet("color: palette(mid);")
    return f


def _spin(low: int, high: int) -> QSpinBox:
    s = QSpinBox()
    s.setRange(low, high)
    s.setMaximumWidth(90)
    return s


class ControlList(QListWidget):
    """The controls; a row can be dragged onto a wheel, a button or a gesture. index_of(row): which control."""

    def __init__(self, index_of: Callable[[int], int], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._index_of = index_of
        self.setDragEnabled(True)
        self.setDragDropMode(QListWidget.DragDropMode.DragOnly)

    def startDrag(self, _actions) -> None:  # noqa: N802
        if self.currentRow() >= 0:
            name = self.currentItem().text().split("\n")[0]
            _dragging[0] = True
            try:  # the drop is handled before this returns
                drag_label(self, name, midi_controls.FIRST_KEY + 2 * self._index_of(self.currentRow()))
            finally:
                _dragging[0] = False


class MidiPanelMixin:
    """The MIDI controls page, for CustomFirmwarePanel."""

    midi_names: Optional[Callable[[], Dict[int, str]]] = None         # the names kept for this trackball
    store_midi_names: Optional[Callable[[Dict[int, str]], None]] = None
    midi_used: Optional[Callable[[int], List[str]]] = None            # where a control is used, in words
    midi_key_for: Optional[Callable[[int], Optional[int]]] = None     # a dropped knob: the key for one direction
    midi_ball_starts: Optional[Callable[[], List[str]]] = None         # what makes the ball turn the knobs, in words
    midi_dead: Optional[Callable[[], List[str]]] = None               # what points to a control that isn't there
    _midi_rows: List[int] = []  # the control of each list row

    @property
    def _has_midi(self) -> bool:
        return bool(getattr(getattr(self, "client", None), "has_midi", False))

    def _midi(self) -> MidiControls:
        if self.cfg.midi is None:
            self.cfg.midi = MidiControls()
        return self.cfg.midi

    # ---- building ----------------------------------------------------------
    def _build_midi_tab(self) -> QWidget:
        w = QWidget()
        outer = QVBoxLayout(w)
        self.midi_stack = QStackedWidget()
        outer.addWidget(self.midi_stack)
        self.midi_stack.addWidget(self._build_midi_card())
        page = QWidget()
        self.midi_stack.addWidget(page)
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        top = QHBoxLayout()
        top.addWidget(_hint("Use the trackball as a MIDI controller for music programs. Set up to 16 controls here, then "
                            "put them on wheels, buttons and gestures like any other action."), stretch=1)
        top.addWidget(HelpButton(MIDI_CONTROLS, "MIDI controls"), alignment=Qt.AlignmentFlag.AlignTop)
        v.addLayout(top)
        switch = QHBoxLayout()
        self.midi_views = QButtonGroup(page)
        for n, (title, tip) in enumerate((("MIDI layer", "One layer where every button chooses what the ball does"),
                                          ("Controls", "The controls themselves: what each one sends"))):
            b = QPushButton(title)
            b.setCheckable(True)
            b.setToolTip(tip)
            self.midi_views.addButton(b, n)
            switch.addWidget(b)
        switch.addStretch(1)
        self.btn_midi_monitor = QPushButton("MIDI monitor…")
        self.btn_midi_monitor.setToolTip("A window that shows what the trackball sends, to keep beside your music program")
        self.btn_midi_monitor.clicked.connect(self.midiMonitorRequested.emit)
        switch.addWidget(self.btn_midi_monitor)
        v.addLayout(switch)
        self.midi_view_stack = QStackedWidget()
        self.midi_layer_view = MidiLayerView()
        layer_area = QScrollArea()
        layer_area.setWidgetResizable(True)
        layer_area.setFrameShape(QScrollArea.Shape.NoFrame)
        layer_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        layer_area.setWidget(self.midi_layer_view)
        self.midi_view_stack.addWidget(layer_area)
        controls_view = QWidget()
        self.midi_view_stack.addWidget(controls_view)
        self.midi_views.idClicked.connect(self.show_midi_view)
        self.midi_views.button(1).setChecked(True)
        self.midi_view_stack.setCurrentIndex(1)
        row = QHBoxLayout(controls_view)
        row.setContentsMargins(0, 0, 0, 0)
        left = QVBoxLayout()
        self.midi_list = ControlList(lambda r: self._midi_rows[r])
        self.midi_list.setAccessibleName("MIDI controls")
        self.midi_list.setToolTip("Drag a control onto a wheel or button in the picture")
        self.midi_list.setFixedWidth(150)
        self.midi_list.currentRowChanged.connect(self._midi_selected)
        left.addWidget(self.midi_list, stretch=1)
        self.btn_midi_add = QPushButton("Add a control…")
        menu = QMenu(self.btn_midi_add)
        for kind, title, what in KINDS:
            menu.addAction(f"{title}: {what}", lambda k=kind: self.add_midi_control(k))
        menu.addSeparator()
        for key, title in PROGRAMS:
            menu.addAction(f"A set for {title}", lambda p=key: self.add_midi_set(p))
        self.btn_midi_add.setMenu(menu)
        left.addWidget(self.btn_midi_add)
        self.lbl_midi_count = muted("")
        left.addWidget(self.lbl_midi_count)
        row.addLayout(left)
        self.midi_right = QStackedWidget()
        self.midi_right.addWidget(self._build_midi_empty())
        details = QWidget()
        dv = QVBoxLayout(details)
        dv.setContentsMargins(0, 0, 0, 0)
        dv.addWidget(self._build_midi_details())
        dv.addWidget(_hint(LIMIT))
        dv.addStretch(1)
        self.midi_right.addWidget(details)
        # only the details scroll: the list beside them and Save / Cancel below stay in view
        area = self.midi_scroll = QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QScrollArea.Shape.NoFrame)
        area.setWidget(self.midi_right)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)  # never sideways: it is as wide as
        area.setMinimumWidth(self.midi_right.minimumSizeHint().width() + 18)      # its widest row, and a scroll bar
        row.addWidget(area, stretch=1)
        v.addWidget(self.midi_view_stack, stretch=1)
        self.midi_dead_row = QWidget()
        dead = QHBoxLayout(self.midi_dead_row)
        dead.setContentsMargins(0, 0, 0, 0)
        self.lbl_midi_dead = WrappedLabel()
        dead.addWidget(self.lbl_midi_dead, stretch=1)
        self.btn_midi_clear = QPushButton("Clear them")
        self.btn_midi_clear.setToolTip("Set these to “nothing”; the controls stay as they are")
        self.btn_midi_clear.clicked.connect(self.midiClearRequested.emit)
        dead.addWidget(self.btn_midi_clear)
        self.midi_dead_row.hide()
        v.addWidget(self.midi_dead_row)
        foot = QHBoxLayout()
        note = QLabel("<b>Save Controls</b> writes the controls to the trackball, and everything else that waits to be saved.")
        note.setMinimumWidth(1)
        note.setWordWrap(True)
        foot.addWidget(note, stretch=1)
        self.btn_midi_cancel = QPushButton("Cancel")
        self.btn_midi_cancel.setToolTip("Drop the changes that aren't saved yet")
        self.btn_midi_cancel.clicked.connect(lambda: self.discard_changes(["midi"]))
        self.btn_midi_done = QPushButton("Save Controls")
        self.btn_midi_done.clicked.connect(self.midiDone.emit)
        foot.addWidget(self.btn_midi_cancel)
        foot.addWidget(self.btn_midi_done)
        v.addLayout(foot)
        self._midi_release = QTimer(self)  # Test lets a note go again, also when the page was left meanwhile
        self._midi_release.setSingleShot(True)
        self._midi_release.setInterval(NOTE_MS)
        self._midi_release.timeout.connect(self._midi_let_go)
        self._midi_held: Optional[MidiControl] = None
        return w

    midiViewChanged = None  # the window's: the layer view is to be filled

    def show_midi_view(self, view: int) -> None:
        """0: the MIDI layer, 1: the controls."""
        self.midi_views.button(view).setChecked(True)
        self.midi_view_stack.setCurrentIndex(view)
        if self.midiViewChanged is not None:
            self.midiViewChanged()

    def _build_midi_card(self) -> QWidget:
        """The firmware on the trackball has no MIDI."""
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        card = QFrame()
        card.setObjectName("card")
        card.setStyleSheet(CARD_STYLE)
        c = QVBoxLayout(card)
        c.setContentsMargins(14, 14, 14, 14)
        c.addWidget(heading("MIDI controls need another firmware", 1.1))
        c.addWidget(WrappedLabel("With it the trackball can work as a MIDI controller for music programs such as REAPER: "
                                 "the wheels as knobs, buttons as switches. The firmware on this trackball doesn't have "
                                 "it. On the Firmware page, choose the ready-made kind “MIDI controls” from the list, or "
                                 "build your own with the option “MIDI controls”."))
        self.btn_midi_firmware = QPushButton("Go to Firmware")
        self.btn_midi_firmware.setStyleSheet(MAIN_STYLE)
        self.btn_midi_firmware.clicked.connect(lambda: self.pageRequested.emit("firmware"))
        c.addWidget(self.btn_midi_firmware, alignment=Qt.AlignmentFlag.AlignLeft)
        v.addWidget(card)
        v.addStretch(1)
        return w

    def _build_midi_empty(self) -> QWidget:
        box = QGroupBox("No controls yet")
        b = QVBoxLayout(box)
        b.addWidget(heading("Three steps", 1.1))
        for n, text in enumerate((
                "<b>Add a control</b>: a knob for things that go up and down (volume, zoom, scrubbing), a note or a "
                "fixed value for things you switch (record, mute).",
                "<b>Teach your program</b>: start its “MIDI learn”, then click Test here.",
                "<b>Put it on the trackball</b>: drag it onto a wheel or button in the picture, or choose it under "
                "“MIDI controls” on the Buttons and Gestures pages."), 1):
            b.addWidget(WrappedLabel(f"{n}. {text}"))
        b.addSpacing(8)
        start = QHBoxLayout()
        self.midi_start_buttons: Dict[str, QPushButton] = {}
        for kind, title, _what in KINDS:
            btn = QPushButton(f"Add a {title.lower()}")
            btn.clicked.connect(lambda _c=False, k=kind: self.add_midi_control(k))
            start.addWidget(btn)
            self.midi_start_buttons[kind] = btn
        start.addStretch(1)
        b.addLayout(start)
        b.addWidget(QLabel("Or start with a set for:"))
        ready = QGridLayout()
        for i, (key, title) in enumerate(PROGRAMS):
            btn = QPushButton(title)
            btn.clicked.connect(lambda _c=False, p=key: self.add_midi_set(p))
            ready.addWidget(btn, i // 2, i % 2)
            self.midi_start_buttons[key] = btn
        ready.setColumnStretch(2, 1)
        b.addLayout(ready)
        b.addWidget(_hint("A set adds Volume, Pan and Scrub as knobs in the form that program reads. Qtractor's has no "
                          "Volume: it can only turn the volume up from a knob like this."))
        b.addSpacing(8)
        b.addWidget(_hint(LIMIT))
        b.addStretch(1)
        return box

    def _build_midi_details(self) -> QGroupBox:
        box = self.midi_box = QGroupBox("Control")
        v = QVBoxLayout(box)
        form = self.midi_form = QFormLayout()
        self.midi_name = QLineEdit()
        self.midi_name.setMaxLength(midi_controls.NAME_MAX)
        self.midi_name.setMaximumWidth(220)
        self.midi_name.setPlaceholderText("Volume")
        self.midi_name.textEdited.connect(self._midi_edited)
        form.addRow("Name:", self.midi_name)
        kinds = QVBoxLayout()
        kinds.setSpacing(2)
        self.midi_kind = QButtonGroup(box)
        self.midi_kind_buttons: Dict[str, QRadioButton] = {}
        for kind, title, what in KINDS:
            rb = QRadioButton(f"{title}: {what}")
            self.midi_kind.addButton(rb)
            self.midi_kind_buttons[kind] = rb
            kinds.addWidget(rb)
            rb.toggled.connect(self._midi_edited)
        form.addRow("It is a:", kinds)
        where = QHBoxLayout()
        self.midi_channel, self.midi_number = _spin(1, 16), _spin(0, 127)
        self.midi_channel.setAccessibleName("Channel")
        self.midi_number.setAccessibleName("Number")
        where.addWidget(self.midi_channel)
        where.addSpacing(12)
        lbl = QLabel("Number:")
        lbl.setBuddy(self.midi_number)
        where.addWidget(lbl)
        where.addWidget(self.midi_number)
        where.addStretch(1)
        form.addRow("Channel:", where)
        form.addRow("", _hint("Together they say which knob, key or switch it is. Your program learns them with Test."))
        # a knob
        self.midi_relative = QComboBox()
        for n in midi_controls.RELATIVE:
            self.midi_relative.addItem(f"Relative {n}", n)
        self.midi_relative.addItem("Position (0–127)", midi_controls.POSITION)
        self.midi_relative.setToolTip("How “up” and “down” are written, by the names REAPER uses. The buttons below "
                                      "set it for a program.")
        row = QHBoxLayout()
        row.addWidget(self.midi_relative)
        row.addStretch(1)
        self.midi_row_relative = self._midi_row(form, "Sent as:", row)
        grid = QGridLayout()  # four in a row would make the page too wide
        self.midi_program_buttons: Dict[str, QPushButton] = {}
        for i, (key, title) in enumerate(PROGRAMS):
            btn = QPushButton(title)
            btn.setToolTip(f"Send it in the form {title} reads")
            btn.clicked.connect(lambda _c=False, p=key: self._midi_for_program(p))
            grid.addWidget(btn, i // 2, i % 2)
            self.midi_program_buttons[key] = btn
        grid.setColumnStretch(2, 1)
        self.midi_row_program = self._midi_row(form, "Set it for:", grid)
        self.midi_step = _spin(1, midi_controls.STEP_MAX)
        self.midi_step.setToolTip("More makes one step of the wheel go further")
        row = QHBoxLayout()
        row.addWidget(self.midi_step)
        row.addWidget(_hint("per step of the wheel"), stretch=1)
        self.midi_row_step = self._midi_row(form, "Amount:", row)
        # a note
        self.midi_strength = _spin(1, 127)
        row = QHBoxLayout()
        row.addWidget(self.midi_strength)
        row.addWidget(_hint("how hard the key is struck"), stretch=1)
        self.midi_row_strength = self._midi_row(form, "Strength:", row)
        # a fixed value
        self.midi_press, self.midi_release_value = _spin(0, 127), _spin(-1, 127)
        self.midi_release_value.setSpecialValueText("nothing")
        self.midi_release_value.setAccessibleName("On release")
        row = QHBoxLayout()
        row.addWidget(self.midi_press)
        row.addSpacing(12)
        lbl = QLabel("On release:")
        lbl.setBuddy(self.midi_release_value)
        row.addWidget(lbl)
        row.addWidget(self.midi_release_value)
        row.addStretch(1)
        self.midi_row_press = self._midi_row(form, "On press:", row)
        for box_ in (self.midi_channel, self.midi_number, self.midi_step, self.midi_strength, self.midi_press,
                     self.midi_release_value):
            box_.valueChanged.connect(self._midi_edited)
        self.midi_relative.currentIndexChanged.connect(self._midi_edited)
        v.addLayout(form)
        v.addWidget(_line())
        v.addWidget(self._build_midi_turn())  # what one looks for first: above Test, in view without scrolling
        self.midi_turn_line = _line()
        v.addWidget(self.midi_turn_line)
        test = QHBoxLayout()
        test.addWidget(QLabel("<b>Test:</b>"))
        self.btn_midi_up = QPushButton()
        self.btn_midi_up.clicked.connect(lambda: self.test_midi_control(midi_controls.TEST_UP))
        self.btn_midi_down = QPushButton(f"Send {midi_controls.DOWN_SIGN} down")
        self.btn_midi_down.clicked.connect(lambda: self.test_midi_control(midi_controls.TEST_DOWN))
        test.addWidget(self.btn_midi_up)
        test.addWidget(self.btn_midi_down)
        test.addStretch(1)
        v.addLayout(test)
        v.addWidget(_hint("Start “MIDI learn” in your program, then click."))
        v.addWidget(_line())
        used = QHBoxLayout()
        self.lbl_midi_used = WrappedLabel()
        self.lbl_midi_used.setTextFormat(Qt.TextFormat.RichText)
        used.addWidget(self.lbl_midi_used, stretch=1)
        self.btn_midi_remove = QPushButton("Remove")
        self.btn_midi_remove.setToolTip("Remove this control")
        self.btn_midi_remove.clicked.connect(lambda: self.midiRemoveRequested.emit(self.midi_index()))
        used.addWidget(self.btn_midi_remove, alignment=Qt.AlignmentFlag.AlignTop)
        v.addLayout(used)
        use = QHBoxLayout()
        self.btn_midi_buttons = QPushButton("On a button…")
        self.btn_midi_buttons.setToolTip("Open the Buttons page with this control chosen")
        self.btn_midi_buttons.clicked.connect(lambda: self.midiUseRequested.emit("buttons", self.midi_index()))
        self.btn_midi_gestures = QPushButton("On a gesture…")
        self.btn_midi_gestures.setToolTip("Open the Gestures page with this control chosen")
        self.btn_midi_gestures.clicked.connect(lambda: self.midiUseRequested.emit("gestures", self.midi_index()))
        for btn in (self.btn_midi_buttons, self.btn_midi_gestures):
            use.addWidget(btn)
        use.addStretch(1)
        v.addLayout(use)
        self.lbl_midi_how = _hint("")
        v.addWidget(self.lbl_midi_how)
        return box

    def _build_midi_turn(self) -> QWidget:
        """What turns the knobs, always in view: each wheel and each way of the ball shows its knob and can
        get another one or none; below, what makes the ball turn them."""
        box = self.midi_turn_box = QWidget()
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(QLabel("<b>Turn it with:</b>"))
        form = self.midi_turn_form = QFormLayout()
        self.midi_turn: Dict[str, QComboBox] = {}
        self.midi_turn_titles: Dict[str, QLabel] = {}
        for key, tip in (("wheel:left", "Turning the left wheel, on the layer chosen above the picture"),
                         ("wheel:right", "Turning the right wheel, on the layer chosen above the picture"),
                         ("ball:up", "Rolling the ball up and down, while a button for it is held or switched on"),
                         ("ball:left", "Rolling the ball left and right, while a button for it is held or switched on")):
            cmb = QComboBox()
            cmb.setToolTip(tip)
            cmb.setMinimumContentsLength(12)
            cmb.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            cmb.activated.connect(lambda _i, k=key, c=cmb: self.midiTurnRequested.emit(k, c.currentData()))
            title = QLabel()
            title.setBuddy(cmb)
            form.addRow(title, cmb)  # as wide as the page lets it: the names are the user's
            self.midi_turn[key], self.midi_turn_titles[key] = cmb, title
        v.addLayout(form)
        ball = QHBoxLayout()
        self.lbl_midi_ball = WrappedLabel()
        ball.addWidget(self.lbl_midi_ball, stretch=1)
        self.btn_midi_ball = QPushButton("Choose a button…")
        self.btn_midi_ball.setToolTip("Open the Buttons page: “MIDI ball (while held)” and “MIDI ball on / off” are on top of "
                                      "the group “MIDI controls”")
        self.btn_midi_ball.clicked.connect(self.midiBallButtonRequested.emit)
        ball.addWidget(self.btn_midi_ball, alignment=Qt.AlignmentFlag.AlignTop)
        v.addLayout(ball)
        v.addWidget(self._build_midi_with())
        return box

    def _build_midi_with(self) -> QWidget:
        """The A+'s wheels can turn two other knobs while the ball turns this one. It is the knob's, not a button's."""
        box = self.midi_with_box = QWidget()
        v = QVBoxLayout(box)
        v.setContentsMargins(0, 6, 0, 0)
        v.addWidget(QLabel("<b>While the ball turns this knob:</b>"))
        form = QFormLayout()
        self.midi_with: Dict[str, QComboBox] = {}
        for side in ("left", "right"):
            cmb = QComboBox()
            cmb.setMinimumContentsLength(12)
            cmb.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            cmb.setToolTip(f"Another knob for the {side} wheel, for as long as the ball turns this one")
            cmb.activated.connect(lambda _i, s=side: self._midi_with_chosen(s))
            form.addRow(f"{side.capitalize()} wheel turns:", cmb)
            self.midi_with[side] = cmb
        v.addLayout(form)
        v.addWidget(_hint("This goes with the knob: every button that makes the ball turn it brings these wheels "
                          "along. When the ball's knob ends, the wheels do again what the layer says."))
        return box

    def has_knob_wheels(self) -> bool:
        return bool(self._has_midi and getattr(self.client, "has_knob_wheels", False)
                    and getattr(self, "_model_wheels", True))

    def _midi_with_chosen(self, side: str) -> None:
        here, midi = self.midi_index(), self.cfg.midi
        if midi is None or here < 0:
            return
        pair = list(midi.wheels.pairs[here])
        to = self.midi_with[side].currentData()
        pair[0 if side == "left" else 1] = None if to is None or to < 0 else to
        pairs = list(midi.wheels.pairs)
        pairs[here] = tuple(pair)
        midi.wheels = midi_controls.KnobWheels(pairs)
        self._midi_changed()

    def _show_midi_with(self) -> None:
        here, midi = self.midi_index(), self.cfg.midi
        on = self.has_knob_wheels() and midi is not None and here >= 0
        self.midi_with_box.setVisible(on)
        if not on:
            return
        chosen = midi.wheels.turns(here, midi)
        for side, now in zip(("left", "right"), chosen):
            cmb = self.midi_with[side]
            cmb.blockSignals(True)
            cmb.clear()
            cmb.addItem("what the layer says", -1)
            for i, c in enumerate(midi.slots):
                if c is not None and c.kind == KNOB and i != here:  # not the knob itself: the ball has it
                    cmb.addItem(c.name or f"MIDI {i + 1}", i)
            cmb.setCurrentIndex(max(0, cmb.findData(-1 if now is None else now)))
            cmb.blockSignals(False)

    def _midi_wheel_knob(self, side: str) -> Tuple[Optional[int], str]:
        """(the knob this wheel turns on the layer shown, what it does otherwise in a word or two)."""
        layer = max(0, min(7, getattr(self, "_current_layer", 0)))
        wl = self.cfg.wheels.layers[layer]
        knob = None
        if getattr(wl, f"{side}_mode") == WHEEL_MODE_CUSTOM_KEYS:
            knob = midi_controls.knob_of_pair(getattr(wl, f"{side}_cw"), getattr(wl, f"{side}_ccw"), self.cfg.midi)
        return knob, describe_wheel_turn(self.cfg, layer, side == "right")[0]

    def _show_midi_turn(self) -> None:
        if not self._has_midi or self.cfg.midi is None:
            return
        slots, here = self.cfg.midi.slots, self.midi_index()
        wheels = bool(getattr(self, "_model_wheels", True))
        layer = max(0, min(7, getattr(self, "_current_layer", 0)))
        up_down, sideways = midi_controls.ball_knobs(self.cfg.extras.drag_action_keys, self.cfg.midi)
        keys = (list(self.cfg.extras.drag_action_keys) + [0] * 4)[:4]
        now = {"ball:up": (up_down, "other keys" if keys[0] or keys[1] else ""),
               "ball:left": (sideways, "other keys" if keys[2] or keys[3] else "")}
        for side in ("left", "right"):
            now[f"wheel:{side}"] = self._midi_wheel_knob(side) if wheels else (None, "")
            self.midi_turn_titles[f"wheel:{side}"].setText(f"{side.capitalize()} wheel, layer {layer}:")
            self.midi_turn_form.setRowVisible(self.midi_turn_titles[f"wheel:{side}"], wheels)
        self.midi_turn_titles["ball:up"].setText(f"Ball {midi_controls.BALL_UP_DOWN}:")
        self.midi_turn_titles["ball:left"].setText(f"Ball {midi_controls.BALL_LEFT_RIGHT}:")
        for key, cmb in self.midi_turn.items():
            knob, other = now[key]
            cmb.blockSignals(True)
            cmb.clear()
            cmb.addItem("no knob" + (f" ({other})" if other and knob is None else ""), -1)
            for i, c in enumerate(slots):
                if c is not None and c.kind == KNOB:
                    cmb.addItem((c.name or f"MIDI {i + 1}") + (" (this knob)" if i == here else ""), i)
            cmb.setCurrentIndex(max(0, cmb.findData(-1 if knob is None else knob)))
            cmb.blockSignals(False)
        starts = self.midi_ball_starts() if self.midi_ball_starts is not None else []
        on_ball = up_down is not None or sideways is not None
        if not on_ball:
            text = "The ball turns a knob while a button for it is held, or after one switched it on."
        elif not starts:
            text = "<b>No button starts the ball yet.</b> Give one “MIDI ball (while held)” or “MIDI ball on / off”."
        else:
            text = "The ball turns them with: " + "; ".join(starts) + "."
            if any("on / off" in s for s in starts):
                rest = self.cfg.extras.mode_idle_s
                text += (f" Switched on, it ends by itself after {rest} s at rest (Pointer & Scrolling)." if rest
                         else " Switched on, it stays on until you switch it off.")
        self.lbl_midi_ball.setText(text)
        self.btn_midi_ball.setText("Choose a button…" if not starts else "Another button…")
        self._show_midi_with()

    @staticmethod
    def _midi_row(form: QFormLayout, label: str, layout) -> QWidget:
        """A row that can be hidden as a whole."""
        holder = QWidget()
        layout.setContentsMargins(0, 0, 0, 0)
        holder.setLayout(layout)
        form.addRow(label, holder)
        return holder

    # ---- showing -----------------------------------------------------------
    def midi_index(self) -> int:
        """The selected control's place (0 to 15), -1 for none."""
        row = self.midi_list.currentRow()
        return self._midi_rows[row] if 0 <= row < len(self._midi_rows) else -1

    def _midi_current(self) -> Optional[MidiControl]:
        index = self.midi_index()
        return self._midi().slots[index] if index >= 0 else None

    def show_midi_control(self, index: int) -> None:
        if index in self._midi_rows:
            self.midi_list.setCurrentRow(self._midi_rows.index(index))

    def refresh_midi(self) -> None:
        """The page as the settings are now: after loading them, and after every change here."""
        self.midi_stack.setCurrentIndex(1 if self._has_midi else 0)
        if not self._has_midi:
            return
        slots = self._midi().slots
        keep = self.midi_index()
        rows = [i for i, c in enumerate(slots) if c is not None]
        self.midi_list.blockSignals(True)
        if rows != self._midi_rows or self.midi_list.count() != len(rows):
            self.midi_list.clear()
            for _ in rows:
                item = QListWidgetItem()
                item.setSizeHint(QSize(10, 42))
                self.midi_list.addItem(item)
        self._midi_rows = rows
        for row, index in enumerate(rows):
            c = slots[index]
            self.midi_list.item(row).setText(f"{c.name or f'MIDI {index + 1}'}\n{control_summary(c)}")
        if rows:
            self.midi_list.setCurrentRow(rows.index(keep) if keep in rows else min(max(self.midi_list.currentRow(), 0),
                                                                                    len(rows) - 1))
        self.midi_list.blockSignals(False)
        full = len(rows) >= midi_controls.CONTROLS
        self.btn_midi_add.setEnabled(not full)
        self.lbl_midi_count.setText(f"{len(rows)} of {midi_controls.CONTROLS}" if rows else "")
        self.midi_right.setCurrentIndex(1 if rows else 0)
        self._midi_selected(self.midi_list.currentRow())
        self._show_midi_use()
        self._show_midi_state()
        self._show_midi_presets()

    def _midi_selected(self, _row: int = 0) -> None:
        c, index = self._midi_current(), self.midi_index()
        if c is None:
            return
        self._syncing_midi = True
        try:
            self.midi_box.setTitle(f"Control {index + 1}")
            if self.midi_name.text() != c.name:
                self.midi_name.setText(c.name)
            self.midi_kind_buttons[c.kind].setChecked(True)
            self.midi_channel.setValue(c.channel)
            self.midi_number.setValue(c.number)
            self.midi_relative.setCurrentIndex(max(0, self.midi_relative.findData(c.relative)))
            self.midi_step.setValue(c.step)
            self.midi_strength.setValue(c.strength)
            self.midi_press.setValue(c.press)
            self.midi_release_value.setValue(-1 if c.release is None else c.release)
        finally:
            self._syncing_midi = False
        knob = c.kind == KNOB
        for row, on in ((self.midi_row_relative, knob), (self.midi_row_program, knob), (self.midi_row_step, knob),
                        (self.midi_row_strength, c.kind == NOTE), (self.midi_row_press, c.kind == FIXED)):
            self.midi_form.setRowVisible(row, on)
        self.btn_midi_up.setText(f"Send {midi_controls.UP_SIGN} up" if knob else "Send it once")
        self.btn_midi_down.setVisible(knob)
        self.midi_turn_box.setVisible(knob)
        self.midi_turn_line.setVisible(knob)
        self._show_midi_use()

    def _show_midi_use(self) -> None:
        """Where the selected control is used, and what still points to one that isn't there."""
        dead = self.midi_dead() if self.midi_dead is not None and self._has_midi else []
        self.midi_dead_row.setVisible(bool(dead))
        if dead:
            shown = "; ".join(dead[:4]) + (f" and {len(dead) - 4} more" if len(dead) > 4 else "")
            self.lbl_midi_dead.setText(f"These do nothing, their control isn't there: {shown}.")
        c, index = self._midi_current(), self.midi_index()
        if c is None:
            return
        self._show_midi_turn()
        used = self.midi_used(index) if self.midi_used is not None else []
        self.lbl_midi_used.setText("<b>Used on:</b> " + ("; ".join(used) if used else "not used yet"))
        name = c.name or f"MIDI {index + 1}"
        self.lbl_midi_how.setText(
            "Or drag it from the list onto the picture. On the Buttons and Gestures pages the controls are in the "
            "group “MIDI controls”"
            + (f", as “{name} {midi_controls.UP_SIGN}” and “{name} {midi_controls.DOWN_SIGN}”." if c.kind == KNOB else "."))

    _midi_waiting = False  # wheels, ball or buttons wait for "Save on trackball"

    def show_midi_waiting(self, waiting: bool) -> None:
        if waiting != self._midi_waiting:
            self._midi_waiting = waiting
            self._show_midi_state()

    def _show_midi_state(self) -> None:
        dirty = "midi" in self.dirty_parts()
        save = dirty or self._midi_waiting
        self.btn_midi_done.setEnabled(save)
        self.btn_midi_done.setStyleSheet(MAIN_STYLE if save else "")
        self.btn_midi_cancel.setEnabled(dirty)

    # ---- changing ----------------------------------------------------------
    _syncing_midi = False

    _midi_told = None  # the controls as the window last heard of them
    _midi_told_names: List = []

    def _tell_midi(self) -> None:
        self._midi_told = copy.deepcopy(self.cfg.midi)
        self._midi_told_names = [c and c.name for c in (self.cfg.midi.slots if self.cfg.midi else ())]
        self.midiEdited.emit()

    def _show_midi_presets(self) -> None:
        """The controls on top of the preset lists of the drag actions."""
        controls = self.cfg.midi if self._has_midi else None
        found = [(code, midi_controls.key_label(code, controls)) for i, c in enumerate(controls.slots if controls else ())
                 for code in midi_controls.keys_of(i, c)]
        for cmb in self._dragact_combos:
            cmb.blockSignals(True)
            while cmb.count() > 1 and midi_controls.is_key(cmb.itemData(1)):
                cmb.removeItem(1)
            for n, (code, label) in enumerate(found, 1):
                cmb.insertItem(n, f"MIDI: {label}", code)
            cmb.setCurrentIndex(0)
            cmb.blockSignals(False)

    def _name_midi(self, cfg) -> None:
        """Just read from the trackball: the names Kloopy keeps for its controls."""
        names = self.midi_names() if self.midi_names is not None and cfg.midi is not None else {}
        for i, name in names.items():
            if 0 <= i < midi_controls.CONTROLS and cfg.midi.slots[i] is not None and not cfg.midi.slots[i].name:
                cfg.midi.slots[i].name = midi_controls.clean_name(name)

    def _midi_changed(self) -> None:
        self.refresh_midi()
        self._tell_midi()

    def _midi_edited(self, *_args) -> None:
        """A field of the selected control was changed by the user."""
        c = self._midi_current()
        if self._syncing_midi or c is None:
            return
        c.name = midi_controls.clean_name(self.midi_name.text())
        c.kind = next(kind for kind, rb in self.midi_kind_buttons.items() if rb.isChecked())
        c.channel, c.number = self.midi_channel.value(), self.midi_number.value()
        c.relative, c.step = self.midi_relative.currentData(), self.midi_step.value()
        c.strength, c.press = self.midi_strength.value(), self.midi_press.value()
        c.release = None if self.midi_release_value.value() < 0 else self.midi_release_value.value()
        if c.kind != KNOB:
            self._midi().wheels = self._midi().wheels.without(self.midi_index())
        self._midi_changed()

    def _midi_for_program(self, program: str) -> None:
        c = self._midi_current()
        if c is not None:
            c.relative = midi_controls.program_set(program)[0].relative
            self._midi_changed()

    def _midi_free(self) -> List[int]:
        return [i for i, c in enumerate(self._midi().slots) if c is None]

    def add_midi_control(self, kind: str, control: Optional[MidiControl] = None) -> int:
        """Into the first free place; returns it, -1 when all 16 are taken."""
        free = self._midi_free()
        if not free or not self._has_midi:
            return -1
        used = {(c.kind == NOTE, c.channel, c.number) for c in self._midi().slots if c is not None}
        new = control or MidiControl(kind, number={KNOB: 20, NOTE: 60, FIXED: 64}[kind])
        while control is None and (new.kind == NOTE, new.channel, new.number) in used and new.number < 127:
            new.number += 1  # not the same one twice: a program couldn't tell them apart
        self._midi().slots[free[0]] = new
        self.refresh_midi()
        self.show_midi_control(free[0])
        self._tell_midi()
        return free[0]

    def add_midi_set(self, program: str) -> int:
        """Volume, Pan and Scrub for this program, as far as there is room; returns how many."""
        placed = 0
        for control in midi_controls.program_set(program):
            if self.add_midi_control(control.kind, control) < 0:
                break
            placed += 1
        wanted = len(midi_controls.program_set(program))
        if placed < wanted:
            self.statusMessage.emit(f"{wanted - placed} of the set's controls didn't fit: all "
                                    f"{midi_controls.CONTROLS} places are taken.")
        return placed

    def remove_midi_control(self, index: int) -> None:
        if 0 <= index < midi_controls.CONTROLS and self._midi().slots[index] is not None:
            self._midi().slots[index] = None
            self._midi().wheels = self._midi().wheels.without(index)
            self._midi_changed()

    # ---- Test --------------------------------------------------------------
    def test_midi_control(self, what: int, index: Optional[int] = None) -> bool:
        """Send the selected control (or control `index`) once, saved or not, so that a program's MIDI learn can
        catch it."""
        c = self._midi_current() if index is None else self._midi().slots[index]
        if c is None or self.client is None or not self._has_midi:
            return False
        self._midi_let_go()  # one that is still held
        try:
            self.client.test_midi(c, what)
        except Exception as exc:
            self.statusMessage.emit(f"The test wasn't sent: {exc}")
            return False
        if c.kind == NOTE or (c.kind == FIXED and c.release is not None):
            self._midi_held = copy.copy(c)
            self._midi_release.start()
        self.statusMessage.emit("Sent. If your program didn't catch it, check that it listens to the trackball as a "
                                "MIDI device.")
        return True

    def _midi_let_go(self) -> None:
        held, self._midi_held = self._midi_held, None
        self._midi_release.stop()
        if held is None or self.client is None:
            return
        try:
            self.client.test_midi(held, midi_controls.TEST_RELEASE)
        except Exception:
            pass  # unplugged meanwhile: it is silent anyway
