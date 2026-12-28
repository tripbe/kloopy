"""The button test: a window beside the main one that lights up the pressed buttons of every connected trackball
and says in words what they do, gestures too. It only reads.

The trackball in the main window is read through the main window's own connection; only the others are opened
here. Two connections to one trackball would get each other's answers, so release() lets go of them before
anything else opens one: choosing another trackball, copying, flashing, backing up.

The firmware reports gestures while somebody has asked for them, for a few seconds at a time, and then to every
open connection. The gesture guide usually asks as well. So this window never takes the request back, which
would end it for the guide, too: it lets it run out.
"""

from __future__ import annotations

import logging
import time
from typing import Callable, Dict, List, Optional, Tuple

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QDialog, QHBoxLayout, QLabel, QScrollArea, QStackedWidget, QVBoxLayout, QWidget

from . import trackball_names
from .custom_channel import (
    AUTO_LEARN,
    AUTO_OFF,
    AUTO_ON,
    AUTO_ONCE,
    AUTO_PRACTICE,
    EVT_GESTURE_AUTO,
    EVT_GESTURE_END,
    EVT_GESTURE_MOVE,
    EVT_GESTURE_START,
    CustomChannelClient,
    GestureEvent,
    LiveTelemetry,
)
from .devices import GESTURE_ARROWS
from .hid_device import DeviceRejected, DiscoveredDevice, HidDeviceError, MockPloopyDevice
from .keycodes import describe_keycode
from .log_pane import get_logger
from .hud import LEASE_S, RENEW_MS, DeviceLink
from .trackball_card import TrackballCard

SCAN_S = 2.0  # how often to look for trackballs that came or went
STATE_EVERY = 4  # ticks between two looks at the active layer
KC_TRNS = 0x0001
SIZE_KEY = "button_test_size"

PRESS = "Press a button."
PRESS_OR_GESTURE = "Press a button or make a gesture."
NO_EVENTS = "This firmware doesn't report gestures, so only buttons show up here."
MOVING = "Gesture: move the ball"
TOO_LITTLE = "No gesture: moved too little"
MODES = {
    AUTO_ON: "Gestures are switched on: moving the ball makes a gesture, without holding a button.",
    AUTO_ONCE: "The next flick of the ball is a gesture.",
    AUTO_LEARN: "Learn mode is on: moving the ball makes a gesture.",
    AUTO_PRACTICE: "Practice is on: gestures are shown, but do nothing.",
}
NOT_KLOOPY = "This isn't Kloopy's firmware. It may not report its buttons; then nothing lights up here."
NOT_BUILT_IN = "This firmware was built without the button test, so nothing lights up here. Ready-made firmware has it."
NOBODY = "No trackball is connected. Plug one in: it shows up here by itself."
PAUSED = "Paused while the firmware, backup or copy window is open."


def effective(keymap: List[List[int]], layer: int, col: int) -> Tuple[int, int]:
    """(keycode, its layer) of a press with `layer` on top; transparent keys fall through."""
    layer = min(max(layer, 0), len(keymap) - 1)
    while layer > 0 and keymap[layer][col] == KC_TRNS:
        layer -= 1
    return keymap[layer][col], layer


class _Link(DeviceLink):
    """The guide's reader. Its stop() isn't used here: see the top of this file."""

    sets_action_names = False


class _Tested:
    """One connected trackball and its card."""

    def __init__(self, found: DiscoveredDevice, device, ours: bool) -> None:
        self.found, self.device, self.ours = found, device, ours  # ours: opened, and so closed, by this window
        self.model = device.model
        self.keymap = [list(r) for r in device.get_keymap()]
        self.client = CustomChannelClient(device.xfer)
        self.tel: Optional[LiveTelemetry] = self.client.probe_telemetry()
        self.before: Optional[List[bool]] = None
        self.silent = False
        self.ticks = 0
        self._drawn: Optional[tuple] = None

        self.card = TrackballCard("", self.model)
        self.lbl_last = QLabel()
        self.lbl_last.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_last.setWordWrap(True)
        self.lbl_last.setMinimumHeight(self.lbl_last.fontMetrics().lineSpacing() * 2)
        self.lbl_last.setStyleSheet("font-weight: 600;")
        self.lbl_note = QLabel()
        self.lbl_note.setWordWrap(True)
        self.card.layout().addWidget(self.lbl_last)
        self.lbl_mode = QLabel()
        self.lbl_mode.setWordWrap(True)
        self.lbl_mode.hide()
        self.card.layout().addWidget(self.lbl_mode)
        self.card.layout().addWidget(self.lbl_note)
        self.link: Optional[_Link] = None  # with gesture events only
        self.auto = AUTO_OFF
        self._gesture_layer, self._renew_at = 0, 0.0
        if self.tel is not None and self.tel.has_events:
            link = _Link(device, found.path, found.serial)
            if link.start():
                self.link, self._renew_at = link, time.monotonic() + RENEW_MS / 1000
            else:
                device.on_event = None
        self.lbl_last.setText(PRESS if self.link is None else PRESS_OR_GESTURE)
        if self.tel is None:
            self.note(NOT_KLOOPY)
        elif self.tel.build_flags is not None and not self.tel.build_flags & 0x02:
            self.note(NOT_BUILT_IN if self.link is not None else f"{NOT_BUILT_IN}\n{NO_EVENTS}")
        else:
            self.note("" if self.link is not None else NO_EVENTS)
        self.card.show_trackball(found, self.keymap[0])
        self.draw()

    @property
    def layer(self) -> int:
        return self.tel.active_layer if self.tel is not None else 0

    def note(self, text: str) -> None:
        self.lbl_note.setText(text)
        self.lbl_note.setVisible(bool(text))

    def draw(self) -> None:
        keys = [effective(self.keymap, self.layer, c)[0] for c in range(self.model.real_cols)]
        if (self.layer, keys) != self._drawn:
            self._drawn = self.layer, keys
            self.card.picture.set_layer_state(self.layer, keys)

    def let_go(self) -> None:
        self.device.on_event = None
        if self.ours:
            self.device.close()

    # ---- gestures ----
    def read_gestures(self) -> None:
        if self.link is None:
            return
        now = time.monotonic()
        if now >= self._renew_at:
            self._renew_at = now + RENEW_MS / 1000
            self.link.client.request_events(LEASE_S)
        for ev in self.link.poll():
            self._gesture(ev)

    def _gesture(self, ev: GestureEvent) -> None:
        if ev.kind == EVT_GESTURE_AUTO:
            self.auto = ev.auto
            self.lbl_mode.setText(MODES.get(ev.auto, ""))
            self.lbl_mode.setVisible(ev.auto in MODES)
        elif ev.kind == EVT_GESTURE_START:
            self._gesture_layer = ev.layer
            self.lbl_last.setText(MOVING)
        elif ev.kind == EVT_GESTURE_MOVE:
            self.lbl_last.setText(f"Gesture {GESTURE_ARROWS[ev.direction]}" if ev.direction < 8 else MOVING)
        elif ev.kind == EVT_GESTURE_END:
            self.lbl_last.setText(self._fired(ev) if ev.direction < 8 else TOO_LITTLE)

    def _fired(self, ev: GestureEvent) -> str:
        self.link.refresh_labels()  # it may have been changed beside this window
        layer, d = self._gesture_layer, ev.direction
        action = self.link.labels_for(layer)[d][0] or "nothing assigned"
        if self.link.per_layer:
            keys = [row[self.model.gesture_cells_col:] for row in self.link.keymap]
            where = f"layer {effective(keys, layer, d)[1]}"
        else:
            where = "every layer"
        not_done = "" if ev.sent or self.auto != AUTO_PRACTICE else ", only practice"
        return f"Gesture {GESTURE_ARROWS[d]}: {action} ({where}{not_done})"

    def read(self) -> List[bool]:
        """What is pressed now; also says so. Raises when the trackball is gone."""
        if self.tel is not None and self.ticks % STATE_EVERY == 0:
            self.tel = self.client.probe_telemetry() or self.tel
        self.ticks += 1
        self.draw()
        state = [False] * self.model.cols
        if not self.silent:
            try:
                state = list(self.device.get_matrix_state())
            except DeviceRejected:
                self.silent = True
                self.note(NOT_KLOOPY)
        for col in range(self.model.real_cols):
            # held since before the first look, such as the click that opened this window: not a press
            if state[col] and self.before is not None and not self.before[col]:
                kc, layer = effective(self.keymap, self.layer, col)
                self.lbl_last.setText(f"#{col + 1} {self.model.buttons[col].name}: {describe_keycode(kc)} (layer {layer})")
                if self.tel is None:
                    self.note("")  # it does report them
        if state != self.before:
            self.card.show_pressed(state)
        self.before = state
        self.read_gestures()  # last: a gesture says more than the button that started it
        return state


class ButtonTestWindow(QDialog):
    """Not modal. The main window's timer calls tick().

    find(): all connected trackballs. in_window(): the main window's real trackball if it is connected, else
    None. belongs(found): that one is, or was, the main window's: never opened here. keymap(): what is stored
    on it, None = not known. open_device(found): a new, not yet connected device. paused(): one of the windows
    that write is open. show_pressed(state): for the picture in the main window.
    """

    def __init__(self, find: Callable[[], List[DiscoveredDevice]], in_window: Callable[[], object],
                 belongs: Callable[[DiscoveredDevice], bool], keymap: Callable[[], Optional[List[List[int]]]],
                 open_device: Callable[[DiscoveredDevice], object], paused: Callable[[], bool],
                 show_pressed: Callable[[List[bool]], None], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._find, self._in_window, self._belongs, self._keymap = find, in_window, belongs, keymap
        self._open, self._paused, self._show_pressed = open_device, paused, show_pressed
        self.tested: Dict[Tuple[str, str], _Tested] = {}
        self._scan_at = 0.0
        self._told: set = set()  # trackballs that couldn't be opened: said once
        self.setWindowTitle("Button Test")
        v = QVBoxLayout(self)
        self.lbl_empty = QLabel(NOBODY)
        self.lbl_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_empty.setWordWrap(True)
        row = QWidget()
        self._row = QHBoxLayout(row)
        self._row.setContentsMargins(0, 0, 0, 0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.scroll.setWidget(row)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.lbl_empty)
        self.stack.addWidget(self.scroll)
        v.addWidget(self.stack)
        self.setMinimumSize(300, 460)

    # ---- which ones ----
    def tick(self) -> None:
        if self._paused():
            self.release(PAUSED)
            return
        now = time.monotonic()
        if now >= self._scan_at:
            self._scan_at = now + SCAN_S
            self._scan()
        for key, one in list(self.tested.items()):
            if not one.ours:
                one.keymap = self._keymap() or one.keymap
            try:
                state = one.read()
            except (HidDeviceError, OSError) as exc:
                self._log(one.found, f"stopped, the trackball doesn't answer: {exc}")
                self._drop(key)
                continue
            if not one.ours:
                self._show_pressed(state)

    def _scan(self) -> None:
        try:
            found = self._find()
        except Exception as exc:  # enumeration trouble: keep what is there
            get_logger().info(f"Button test: looking for trackballs failed: {exc}")
            return
        main = self._in_window()
        there = {(d.path, d.serial): d for d in found}
        for key, one in list(self.tested.items()):
            if key not in there or (not one.ours and one.device is not main):
                self._drop(key)
        self._told &= set(there)
        for key, d in there.items():
            if key in self.tested:
                continue
            mine = main is not None and d.path == main.device_path
            if not mine and self._belongs(d):
                continue  # the main window picks it up again by itself
            device = None
            try:
                device = main if mine else self._connect(d)
                one = _Tested(d, device, ours=not mine)
            except Exception as exc:  # whatever is wrong with one, the others go on
                if device is not None:
                    device.on_event = None
                    if not mine:
                        device.close()
                if key not in self._told:
                    self._told.add(key)
                    self._log(d, f"can't read it: {exc}")
                continue
            self.tested[key] = one
            self._row.insertWidget(0 if mine else self._row.count(), one.card, stretch=1)
        self._show_which()

    def _connect(self, found: DiscoveredDevice):
        device = self._open(found)
        try:
            device.connect()
            if device.device_path != found.path:  # it looks elsewhere when the path is gone
                raise HidDeviceError("it is no longer where it was")
        except Exception:
            device.close()
            raise
        return device

    def _show_which(self) -> None:
        several = len(self.tested) > 1
        for one in self.tested.values():
            title = "" if not several else "Also connected" if one.ours else "In Kloopy's window"
            one.card.set_title(title)
            one.card.show_about()
            one.card.btn_name.hide()  # the pencil in the main window does that
        self.stack.setCurrentWidget(self.scroll if self.tested else self.lbl_empty)
        self.lbl_empty.setText(NOBODY)

    # ---- letting go ----
    def _drop(self, key) -> None:
        one = self.tested.pop(key)
        try:
            one.let_go()
        except Exception as exc:
            self._log(one.found, f"closing failed: {exc}")
        if not one.ours:
            self._show_pressed([])
        self._row.removeWidget(one.card)
        one.card.hide()
        one.card.deleteLater()
        self._show_which()

    def release(self, why: str = NOBODY) -> None:
        """Let go of all of them; the next tick that isn't paused looks again."""
        for key in list(self.tested):
            self._drop(key)
        self._scan_at = 0.0
        self.stack.setCurrentWidget(self.lbl_empty)
        self.lbl_empty.setText(why)

    @staticmethod
    def _log(found: DiscoveredDevice, text: str) -> None:
        get_logger().log(logging.INFO, f"Button test: {text}", extra={"device": trackball_names.called(found).log})


class ButtonTestMixin:
    """For the main window. The window is open as long as _poll_timer runs."""

    _button_test: Optional[ButtonTestWindow] = None

    def _open_button_test(self) -> None:
        dlg = self._button_test
        if dlg is not None:
            self._to_front(dlg)
            return
        dlg = self._button_test = ButtonTestWindow(
            find=self._find_trackballs, in_window=self._real_device, belongs=self._is_window_trackball,
            keymap=lambda: self._saved_keymap if self._preview is None else None,
            open_device=self._device_for, paused=self._flash_dialog_open, show_pressed=self._show_pressed, parent=self)
        size = self.profile_store.load_ui_state().get(SIZE_KEY)
        if isinstance(size, list) and len(size) == 2 and all(isinstance(n, int) and 0 < n < 10000 for n in size):
            dlg.resize(*size)
        else:
            dlg.resize(380, 520)
        dlg.finished.connect(lambda _r: self._button_test_closed())
        dlg.show()
        self._poll_timer.start()
        self._poll_matrix()

    def _button_test_closed(self) -> None:
        dlg, self._button_test = self._button_test, None
        self._poll_timer.stop()
        if dlg is not None:
            dlg.release()
            self.profile_store.update_ui_state(**{SIZE_KEY: [dlg.width(), dlg.height()]})
            dlg.deleteLater()

    def _close_button_test(self) -> None:
        if self._button_test is not None:
            self._button_test.close()

    def _release_button_test(self) -> None:
        """Before something else opens a trackball. It goes on by itself afterwards."""
        if self._button_test is not None:
            self._button_test.release()
        if self.info_page is not None:
            self.info_page.release()

    def _poll_matrix(self) -> None:
        if self._button_test is not None:
            self._button_test.tick()

    def _is_window_trackball(self, found: DiscoveredDevice) -> bool:
        """Also while it is away: opened here, it couldn't be picked up again there."""
        dev = self._preview.live.device if self._preview is not None else self.device
        if isinstance(dev, MockPloopyDevice) and not getattr(dev, "device_path", None):
            return False
        if self._serial:
            return found.serial == self._serial or found.path == dev.device_path
        return found.path == dev.device_path or (not dev.connected and found.model.model_id == dev.model.model_id)

    def _show_pressed(self, state: List[bool]) -> None:
        if self._preview is None:  # its picture shows the file then
            self.canvas.set_pressed_cols(state or [False] * self.model.cols)
