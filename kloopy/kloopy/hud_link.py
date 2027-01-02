"""The gesture guide's side of a trackball: DeviceLink reads its gestures, names, layers and
icons and keeps the event lease; LinkReader is the thread that reads its events."""

from __future__ import annotations

import collections
import itertools
import logging
import os
import threading
import time
from typing import Dict, List, Optional, Tuple

from PyQt6.QtCore import QThread, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QGuiApplication, QPixmap
from PyQt6.QtWidgets import QWidget

from . import platform_support, terminal_keys
from .custom_channel import (
    CAP_LEDS,
    CAP_WHEELS,
    EVT_GESTURE_START,
    CustomChannelClient,
    GestureEvent,
    parse_event,
)
from .devices import key_in_effect, layer_gesture_codes, names_in_effect
from .keycodes import QK_MACRO, QK_TO, action_label, set_action_names
from .hud_theme import RingTheme
from .midi_controls import FIRST_KEY as FIRST_MIDI_KEY, LAST_KEY as LAST_MIDI_KEY
from .keyboard_layouts import stored_code

log = logging.getLogger("kloopy.hud")


_SIGNS_LOCK = threading.RLock()  # keycodes' key signs are one setting per process (DeviceLink.key_signs)

_TOKENS = itertools.count(1)  # one count for all readers: a late answer never fits another command
QUICK_WAIT_S = 0.2  # hidapi: the longest a command waits while one is likely (switching, Esc)
LEASE_S = 10        # requested event lease; renewed every RENEW_MS
RENEW_MS = 4000
# reader threads re-read the labels at a gesture's start when older: Kloopy says when it wrote
# (hud.tell_guide_trackball_written), so this is only for changes made by other programs
LABELS_MAX_AGE_S = 60.0


# ---------------------------------------------------------------------------
# Labels
# ---------------------------------------------------------------------------


KC_TRNS = 0x0001


def load_layer_names(model_id: str, serial: str = "") -> Dict[int, str]:
    """The layer names the user gave in Kloopy (layer_names.json): the trackball's own (by
    serial number), else its model's; {} if none."""
    from .macros import MacroNames  # late import: keeps the guide's start light

    try:
        return MacroNames(filename="layer_names.json").get(model_id, serial)
    except Exception:
        return {}


def layer_names_with_defaults(model, stored: Dict[int, str]) -> Dict[int, str]:
    """The names Kloopy's layer list shows: the user's, else the model's default.

    The defaults read "L2: Control"; the guide draws "L2" itself, so the prefix goes."""
    names = {}
    for i, full in enumerate(model.layer_names):
        names[i] = full.split(": ", 1)[1] if full.startswith(f"L{i}: ") else full
    names.update({i: n for i, n in stored.items() if n})
    return names


def load_macro_names(model_id: str, serial: str = "") -> Dict[int, str]:
    """The macro names the user gave in Kloopy (macro_names.json): the trackball's own, else
    its model's; {} if none."""
    from .macros import MacroNames

    try:
        return MacroNames().get(model_id, serial)
    except Exception:
        return {}


def apply_action_names() -> None:
    """Use the names the user gave to actions in Kloopy (action_names.json). Read again at
    every label refresh: Kloopy is another process and may have changed them."""
    from .macros import load_action_names

    set_action_names(load_action_names())


def load_action_names_per_layer(model_id: str, serial: str = "") -> Dict[int, Dict[int, str]]:
    """The names the user gave to actions on one layer only: layer → keycode → name, the
    trackball's own, else its model's."""
    from .macros import load_layer_action_names

    return load_layer_action_names(model_id, serial=serial)


def gesture_label(keycode: int, macro_names: Optional[Dict[int, str]] = None,
                  own_name: str = "") -> Tuple[str, str]:
    """("Next Desktop", "Ctrl+Meta+Right") for the ring; ("", "") for no action.
    A named macro shows its name ("Clone + vibe", "Macro 0"). own_name: the user's name for
    the action on this layer."""
    if not keycode:
        return ("", "")
    if macro_names and QK_MACRO <= keycode < QK_MACRO + 32:
        name = (macro_names.get(keycode - QK_MACRO) or "").strip()
        if name:
            return (name, f"Macro {keycode - QK_MACRO}")
    return action_label(keycode, {keycode: own_name} if own_name else None)


# ---------------------------------------------------------------------------
# Trackball link
# ---------------------------------------------------------------------------


class DeviceLink:
    """One open trackball: event lease, event reports, gesture labels."""

    sets_action_names = True  # for the whole process; Kloopy's own window has its own

    def __init__(self, device, key: str, serial: str = "") -> None:
        self.device = device
        self.key = key
        self.serial = serial  # USB serial number: finds the user's name for it; never logged
        self.keep_lease = False  # stop() leaves the event lease running (guide paused for training)
        self._canvas = None  # the trackball drawn for the panel's picture, made once
        self.midi_controls = None  # midi_controls.MidiControls, read with the labels (firmware with MIDI)
        self.midi_labels: Dict[int, str] = {}  # MIDI key -> "Volume ▲", for this trackball only
        self.midi_named = None  # the controls with the names kept on this computer
        self.drag_keys: List[int] = []  # extras.drag_action_keys, read with the MIDI controls
        # button messages (button_messages.py): the user's texts, the Tap / Hold slots their
        # buttons use, and whether any button ends "Gestures on / off" (and where not)
        self.button_messages: Dict[int, Dict[Tuple[int, int], str]] = {}
        self.taphold: Dict[int, object] = {}  # slot -> custom_channel.TapHoldSlot
        self.button_ends = False
        self.gesture_layers: set = set()  # layers where the ball makes the gestures (they stay on)
        # only for switching layers by program (the guide shows nothing): no event lease, no
        # reader thread, no labels; the active layer is read when needed
        self.quiet = False
        self.protected = False  # a terminal is in front: the trackball sends safe shortcuts
        self.client = CustomChannelClient(device.xfer)
        self.labels: List[Tuple[str, str]] = [("", "")] * 8
        self.four_way = False
        # experimental "gestures per layer" firmware: the 8 gesture cells of every layer
        self.per_layer = False
        self.cells: List[List[int]] = []
        self.layer_names: Dict[int, str] = {}
        self.macro_names: Dict[int, str] = {}
        self.action_names: Dict[int, Dict[int, str]] = {}  # the user's names per layer
        self.keymap: List[List[int]] = []  # the button map, every layer
        self.labels_at = 0.0  # time.monotonic() of the last label refresh
        self.read_again = False  # read the labels once more at the next renewal (layout change)
        self.telemetry = None  # LiveTelemetry from start()
        self.active_layer = 0  # the trackball's highest active layer (VAL_INFO), for the tray
        self.layer_colors: Dict[int, str] = {}  # "#rrggbb" per layer: the A+ LED colours, else Kloopy's
        self.wheel_cfg = None  # CustomFwConfig with wheels + hardware (A+), for the wheel rows
        self.long = None  # LongFlicks: the long flicks' actions (firmware with has_long)
        self.codes: List[int] = []  # the 8 gestures' keycodes (firmware without per-layer cells)
        self.ball_mode = 0  # BALL_* now (EVT_BALL_MODE), 0 = the pointer
        self.ball_knob, self.ball_sideways, self.ball_idle = 0, False, 0  # BALL_KNOB: which, which way; rest time
        self.ball_stays = False  # only its own button or leaving the layer ends it (a knob, "Ball: Scroll")
        self.pending: List[GestureEvent] = []
        device.on_event = self._queue  # events that arrive during our own commands

    def _queue(self, report: bytes) -> None:
        ev = parse_event(report)
        if ev is not None:
            self.pending.append(ev)

    def start(self) -> bool:
        """Check the firmware, read the labels and ask for events. False = no events."""
        # strict: no answer (twice) raises, so one lost reply isn't taken for "no events"
        tel = self.client.probe_telemetry(strict=True)
        if self.quiet:  # Kloopy's firmware is enough; the layer switch is checked when used
            if tel is None:
                return False
            self.telemetry, self.active_layer = tel, tel.active_layer
            model_id = self.device.model.model_id
            self.layer_names = layer_names_with_defaults(self.device.model,
                                                         load_layer_names(model_id, serial=self.serial))
            return True
        if tel is None or not tel.has_events:
            return False
        self.telemetry = tel
        self.active_layer = tel.active_layer
        self.per_layer = tel.has_layer_gestures and self.device.model.gesture_cells_col >= 0
        self.refresh_labels()
        return self.client.request_events(LEASE_S) > 0

    def renew(self) -> bool:
        """Polled links: the lease and the labels (a reader thread renews the lease alone and
        refreshes the labels when a gesture starts). True when the active layer changed."""
        if self.quiet:
            return self.read_layer()
        changed = self.renew_lease()
        self.refresh_labels()
        return changed

    def read_layer(self) -> bool:
        """The active layer, read now (quiet links: no events tell it). True when it changed."""
        tel = self.client.probe_telemetry()
        if tel is None or tel.active_layer == self.active_layer:
            return False
        self.active_layer = tel.active_layer
        return True

    def renew_lease(self) -> bool:
        """Renew the event lease and read the active layer (one more exchange). True when the
        layer changed since the last look (for the tray)."""
        self.client.request_events(LEASE_S)
        tel = self.client.probe_telemetry()
        if tel is None or tel.active_layer == self.active_layer:
            return False
        self.active_layer = tel.active_layer
        return True

    def protect_terminal(self, on: bool) -> bool:
        """A terminal is in front: safe shortcuts for the next LEASE_S seconds; or off again. In the thread that
        owns the device. False: this firmware can't, or didn't."""
        if self.telemetry is None or not getattr(self.telemetry, "has_terminal", False):
            return False
        if not on:
            if self.protected:
                self.client.protect_terminal(0, [], [])
            self.protected = False
            return True
        layout = getattr(self.device, "key_layout", None) or "us"
        self.protected = True  # also when the answer is lost: stop() then ends it
        return self.client.protect_terminal(
            LEASE_S, [(stored_code(a, layout), stored_code(b, layout)) for a, b in terminal_keys.swaps()],
            [stored_code(c, layout) for c in terminal_keys.BLOCKED]) > 0

    def log_name(self) -> str:
        """For the log: the user's name or the model, never the serial number or the port."""
        return trackball_name(self.serial) or _only_model(self.device.model.short_name)

    def layer_color(self, layer: int) -> str:
        """The layer's colour: the A+ LED colour set for it, else the colour Kloopy shows."""
        from .canvas import LAYER_RING_COLORS

        return self.layer_colors.get(layer) or LAYER_RING_COLORS.get(layer % 8).name()

    def apply_key_layout(self) -> bool:
        """The keyboard layout for shortcuts as Kloopy keeps it now (key_layouts.json, by
        serial number): the device translates the keys it reads with it. Called from the
        thread that owns the device, before reading labels. True when it changed."""
        if not self.serial or not hasattr(self.device, "key_layout"):
            return False
        try:
            from . import key_layouts

            layout = key_layouts.get(self.serial)
        except Exception:
            return False
        if layout == self.device.key_layout:
            return False
        self.device.key_layout = layout
        log.info("%s: keyboard layout for shortcuts changed", self.log_name())
        return True

    def key_signs(self):
        """While making this trackball's labels: name the keys as on its keyboard layout (Ö
        for ; on a German one). One setting for the process, so taken under a lock: two
        trackballs on different layouts each get their own."""
        from contextlib import contextmanager

        from .keyboard_layouts import signs_of

        from . import keycodes

        @contextmanager
        def signs():
            # the MIDI keys' names are one setting for the process too: this trackball's controls
            with _SIGNS_LOCK, signs_of(getattr(self.device, "key_layout", None) or "us"):
                before = keycodes.midi_labels_shown()
                keycodes.set_midi_labels(self.midi_labels)
                try:
                    yield
                finally:
                    keycodes.set_midi_labels(before)

        return signs()

    def refresh_labels(self) -> None:
        self.labels_at = time.monotonic()
        self.apply_key_layout()  # changed in Kloopy meanwhile: the names follow
        g = self.client.read_gestures()
        self.four_way = g.four_way_only
        model_id = self.device.model.model_id  # with the serial: this trackball's own names
        self.macro_names = load_macro_names(model_id, serial=self.serial)
        self.layer_names = layer_names_with_defaults(
            self.device.model, load_layer_names(model_id, serial=self.serial))
        if self.sets_action_names:
            apply_action_names()
        self.action_names = load_action_names_per_layer(model_id, serial=self.serial)
        self._read_icon_sources()
        self.keymap = [list(r) for r in self.device.read_keymap_buffer()]
        self.reload_button_messages()
        self._read_midi(self.telemetry)
        self._read_button_side(self.telemetry)
        if self.per_layer:
            col = self.device.model.gesture_cells_col
            self.cells = [row[col:col + 8] for row in self.keymap]
        else:
            with self.key_signs():
                self.labels = [gesture_label(k, self.macro_names) for k in g.keycodes[:8]]
        self.codes = list(g.keycodes[:8])  # the gestures' keycodes (firmware without per-layer cells)
        tel = self.telemetry
        if tel is not None and tel.has(CAP_LEDS):
            from .custom_channel import qmk_hs_to_hex

            leds = self.client.read_leds()
            self.layer_colors = {i: qmk_hs_to_hex(h, s) for i, (h, s) in enumerate(leds.layer_hs[:8])}
        if tel is not None and tel.has(CAP_WHEELS) and self.device.model.has_wheels:
            from .custom_channel import CustomFwConfig

            self.wheel_cfg = CustomFwConfig(wheels=self.client.read_wheels(),
                                            hardware=self.client.read_hardware())
        if tel is not None and getattr(tel, "has_long", False):
            try:
                self.long = self.client.read_long()
            except Exception as exc:
                log.info("%s: long flicks not read: %s", self.log_name(), exc)
                self.long = None

    def _read_midi(self, tel) -> None:
        """The MIDI controls (firmware built with "MIDI controls"): what their keys are called
        and which icon they get. Read with the labels, so only after Kloopy wrote."""
        if tel is None or not getattr(tel, "has_midi", False):
            self.midi_controls, self.midi_labels = None, {}
            return
        try:
            self.midi_controls = self.client.read_midi()
            # the drag action's keys, for "MIDI ball" while the ball sends MIDI (one more exchange)
            self.drag_keys = list(self.client.read_extras()[0].drag_action_keys) \
                if getattr(tel, "has_extras", True) else []
        except Exception as exc:
            log.info("%s: MIDI controls not read: %s", self.log_name(), exc)
            return
        self.reload_midi_names()

    def reload_midi_names(self) -> None:
        """The controls' names, from midi_names.json (no device: any thread). Never logged."""
        from . import midi_controls
        from .macros import MacroNames

        controls = self.midi_controls
        if controls is None:
            self.midi_labels = {}
            return
        try:
            names = MacroNames(filename=midi_controls.MIDI_NAMES_FILE).get(self.device.model.model_id, self.serial)
        except Exception:
            names = {}
        for c in controls.slots:  # names are only on this computer: from the file each time
            if c is not None:
                c.name = ""
        named = midi_controls.with_names(controls, names)
        self.midi_named = named  # with the names kept on this computer: the wheels' knobs in the message
        # the drag action's two keys are "MIDI ball …" while it sends MIDI, as in Kloopy's picture
        self.midi_labels = {**midi_controls.key_labels(named), **midi_controls.ball_labels(self.drag_keys, named)}

    def reload_button_messages(self) -> None:
        """The user's button texts, from the file (no device: any thread). Never logged."""
        from .button_messages import load

        try:
            self.button_messages = load(self.device.model.model_id, self.serial)
        except Exception:
            self.button_messages = {}

    def _read_button_side(self, tel) -> None:
        """What a button press does, for "Copied" and the ring's line: the Tap / Hold slots its
        buttons use, and "any button ends Gestures on / off" with the layers where it doesn't.
        Only with firmware that says which button was pressed; a few exchanges."""
        from .custom_channel import CAP_TAPHOLD, TAPHOLD_KEY_BASE

        self.taphold, self.button_ends, self.gesture_layers = {}, False, set()
        if tel is not None and getattr(tel, "has_more", False):
            # the layers where the ball makes the gestures: also for switching by program, which
            # mustn't wait for a ring that only that layer holds open
            try:
                self.gesture_layers = set(self.client.read_more().gesture_layers)
            except Exception as exc:
                log.info("%s: gesture layers not read: %s", self.log_name(), exc)
        if tel is None or not getattr(tel, "has_button_events", False):
            return
        try:
            if tel.has(CAP_TAPHOLD):
                used = {kc - TAPHOLD_KEY_BASE for row in self.keymap for kc in row
                        if TAPHOLD_KEY_BASE <= kc < TAPHOLD_KEY_BASE + 8}
                self.taphold = {n: self.client.read_taphold(n) for n in sorted(used)}
            if getattr(tel, "has_button_end", False):
                self.button_ends = self.client.read_extras()[0].button_ends_gestures
        except Exception as exc:
            log.info("%s: button settings not read: %s", self.log_name(), exc)

    def button_code(self, layer: int, button: int, what: int) -> int:
        """The keycode a button sends (EVT_BUTTON): its key, or for a Tap / Hold slot the
        action `what` names. 0 when unknown."""
        from .custom_channel import BUTTON_DOUBLE_TAP, BUTTON_HOLD, BUTTON_TAP, BUTTON_TAP_HOLD, TAPHOLD_KEY_BASE

        rows = self.keymap or []
        if not (0 <= layer < len(rows) and 0 <= button < len(rows[layer])):
            return 0
        kc = rows[layer][button]
        if TAPHOLD_KEY_BASE <= kc < TAPHOLD_KEY_BASE + 8:
            slot = self.taphold.get(kc - TAPHOLD_KEY_BASE)
            if slot is None:
                return 0
            return {BUTTON_TAP: slot.tap, BUTTON_HOLD: slot.hold, BUTTON_DOUBLE_TAP: slot.double_tap,
                    BUTTON_TAP_HOLD: slot.tap_hold}.get(what, 0)
        return kc

    @property
    def base_layer(self) -> int:
        """1 on an A+ with the older left-hand setting (its layer 1 stays on, so a transparent
        key takes layer 1's action first), else 0. From the hardware flags read with the
        wheel settings: no extra USB traffic."""
        from .way_out import base_layer

        return base_layer(self.device.model, self.wheel_cfg)

    def picture(self, layer: int, width: int, height: int, theme: Optional[RingTheme] = None):
        """The picture for the panel, its keys named as on this trackball's keyboard layout."""
        with self.key_signs():
            return self._picture(layer, width, height, theme)

    def _picture(self, layer: int, width: int, height: int, theme: Optional[RingTheme] = None):
        """The trackball as Kloopy draws it (canvas.TrackballCanvas), with `layer`'s actions
        (transparent buttons from the layer below that is on), its wheel turning and colour, in the guide's theme,
        for the panel beside the ring. A QPixmap of width x height."""
        from PyQt6.QtGui import QPalette

        from .canvas import TrackballCanvas
        from .custom_channel import describe_wheel_turn

        from .devices import MODELS_BY_ID

        # the real buttons only: the gesture cells of the gestures-per-layer firmware are on
        # the ring already, so the picture leaves them out (the plain model draws no cells)
        model = MODELS_BY_ID.get(self.device.model.model_id, self.device.model)
        c = self._canvas
        if c is None or c._model is not model:
            c = TrackballCanvas(model=model)
            c.set_model(model)
            c.setAutoFillBackground(False)
            self._canvas = c
        pal = c.palette()
        pal.setColor(QPalette.ColorRole.Window, theme.back if theme else QColor("#1b1d22"))
        pal.setColor(QPalette.ColorRole.Highlight, theme.accent if theme else QColor("#38bdf8"))
        c.setPalette(pal)
        c.setMinimumSize(0, 0)
        rows = [r[:model.cols] for r in self.keymap] or [[KC_TRNS] * model.cols]
        base = self.base_layer
        keys = [key_in_effect(rows, layer, i, base)[0] for i in range(model.cols)]
        c.set_layer_state(layer, keys)
        c.set_button_names(names_in_effect(rows, layer, self.action_names, base))
        c._selected_col = -1  # nothing selected in the guide's picture
        c.set_label_overrides({QK_MACRO + i: f"M{i}\n{n}" for i, n in self.macro_names.items() if n})
        c.set_custom_ring_colors({i: QColor(self.layer_color(i)) for i in range(8)})
        if self.wheel_cfg is not None:
            c.set_wheel_turn_labels(*(
                describe_wheel_turn(self.wheel_cfg, layer, is_right_wheel=right,
                                    layer_names=self.action_names)[0] for right in (False, True)))
        c.resize(max(1, width), max(1, height))
        # drawn onto a transparent pixmap without the widget's background (grab() would paint
        # the window colour as a square behind the trackball)
        from PyQt6.QtCore import QPoint as _QPoint
        from PyQt6.QtGui import QRegion

        dpr = QGuiApplication.primaryScreen().devicePixelRatio() if QGuiApplication.primaryScreen() else 1.0
        pm = QPixmap(int(c.width() * dpr), int(c.height() * dpr))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.GlobalColor.transparent)
        c.render(pm, _QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
        return pm

    def wheel_rows(self, layer: int) -> List[Tuple[str, str, str]]:
        """The A+ wheels' turning on `layer`, as panel rows (as in Kloopy's picture)."""
        if self.wheel_cfg is None:
            return []
        from .custom_channel import describe_wheel_turn

        rows = []
        for right, name in ((False, "Left wheel (turn)"), (True, "Right wheel (turn)")):
            short, _detail = describe_wheel_turn(self.wheel_cfg, layer, is_right_wheel=right,
                                                 layer_names=self.action_names)
            rows.append((name, short, ""))
        return rows

    def buttons_for(self, layer: int) -> List[Tuple[str, str, str]]:
        """(button, action, keys) for each real button with `layer` on top, for the panel
        beside the ring. A transparent button shows the action of the layer below that is on
        (layer 0, or 1 on an A+ with the older left-hand setting), as for the gestures."""
        model = self.device.model
        rows = self.keymap or []
        base = self.base_layer
        names = names_in_effect(rows, layer, self.action_names, base) if rows else {}
        out = []
        with self.key_signs():
            for c in range(model.real_cols):
                kc = key_in_effect(rows, layer, c, base)[0] if rows else 0
                if QK_TO <= kc <= QK_TO | 0x1F:
                    action, keys = self.layer_title(kc & 0x1F), "Switch layer"
                else:
                    action, keys = gesture_label(0 if kc == KC_TRNS else kc, self.macro_names, names.get(c, ""))
                out.append((f"#{c + 1} {model.buttons[c].name}", action, keys))
            return out + self.wheel_rows(layer)

    def layer_title(self, layer: int) -> str:
        return self.layer_names.get(layer) or f"Layer {layer}"

    def long_code(self, layer: int, direction: int) -> int:
        """The long flick's action with `layer` on top, as the firmware looks it up: from the
        top layer down (with the left-hand base layer), a layer with its own short gesture
        hides long ones below it, a transparent one lets the next one through. 0 = none."""
        return self.long_source(layer, direction)[0]

    def long_source(self, layer: int, direction: int) -> Tuple[int, int]:
        """(the long flick's action, the layer it comes from), as long_code finds it; (0, layer)
        for none."""
        if self.long is None or not self.cells:
            return 0, layer
        top = min(max(layer, 0), len(self.cells) - 1)
        for n in sorted({i for i in (top, self.base_layer, 0) if i <= top}, reverse=True):
            code = self.long.keys[n][direction] if n < len(self.long.keys) else 0
            if code:
                return code, n
            if direction < len(self.cells[n]) and self.cells[n][direction] != KC_TRNS:
                return 0, layer
        return 0, layer

    def action_code(self, layer: int, direction: int, is_long: bool = False) -> int:
        """The keycode a gesture sends with `layer` on top: its long or short action."""
        if not 0 <= direction < 8:
            return 0
        if is_long:
            return self.long_code(layer, direction)
        if self.per_layer and self.cells:
            return layer_gesture_codes(self.cells, layer, self.base_layer)[direction]
        return self.codes[direction] if direction < len(self.codes) else 0

    def long_labels_for(self, layer: int, dirs) -> List[Tuple[str, str]]:
        """The outer band's labels: for the directions the firmware says have a long action
        now (START/AUTO long_dirs); ("", "") for the others."""
        out = []
        with self.key_signs():
            for d in range(8):
                kc = self.long_code(layer, d) if d in dirs else 0
                if QK_TO <= kc <= QK_TO | 0x1F:
                    out.append((self.layer_title(kc & 0x1F), "Switch layer"))
                else:
                    out.append(gesture_label(kc, self.macro_names) if kc else ("", ""))
        return out

    def labels_for(self, layer: int) -> List[Tuple[str, str]]:
        """The ring's labels while `layer` is the active one. Per-layer cells that are
        transparent show the action from the layer below that is on (devices.key_in_effect)."""
        if not self.per_layer or not self.cells:
            return self.labels
        out = []
        base = self.base_layer
        names = names_in_effect(self.cells, layer, self.action_names, base)
        with self.key_signs():
            for d, kc in enumerate(layer_gesture_codes(self.cells, layer, base)):
                if QK_TO <= kc <= QK_TO | 0x1F:  # Switch to Layer n: show the layer's name
                    out.append((self.layer_title(kc & 0x1F), "Switch layer"))
                else:
                    out.append(gesture_label(0 if kc == KC_TRNS else kc, self.macro_names, names.get(d, "")))
        return out

    want_icons = False  # the guide shows icons: read which programs the macros open
    macro_programs: Dict[int, str] = {}   # macro → what it types into the launcher
    icon_choices: Dict[str, Dict[int, str]] = {}

    def _read_icon_sources(self) -> None:
        """The user's icon choices, and (only when icons are shown) which program each macro opens,
        from the macros on the trackball. Never logged: it would name programs."""
        from . import ring_icons

        self.icon_choices = ring_icons.load_choices()
        self.macro_programs = {}
        info = getattr(self.device, "info", None)
        count = getattr(info, "macro_count", 0) if info is not None else 0
        if not self.want_icons or not count:
            return
        try:
            from .convert_system import program_of
            from .keyboard_layouts import known
            from .macros import MACRO_LAYOUTS_FILE, MacroNames, MacroSlot, decode_buffer

            here = {"linux": "KDE / Linux", "windows": "Windows", "macos": "macOS"}[platform_support.os_name()]
            layouts = MacroNames(filename=MACRO_LAYOUTS_FILE).get(self.device.model.model_id, self.serial)
            for i, steps in enumerate(decode_buffer(self.device.read_macros_raw(count), count)):
                found = program_of(MacroSlot("", steps, known(layouts.get(i)))) if steps else None
                if found and found[0] == here:
                    self.macro_programs[i] = found[1]
        except Exception:
            self.macro_programs = {}

    def icon_candidates(self, layer: int, pairs: Optional[List[Tuple[int, int]]] = None) -> List[List[str]]:
        """Per direction the icons to try, best first: the user's choice (this layer's, then
        for all layers), the program a macro opens ("typed:…", resolved by the loader), the
        built-in action's icon. A layer switch has only the user's choice (else its name).
        pairs: (keycode, the layer it comes from) per direction; default the short flicks."""
        from . import ring_icons

        model_id = self.device.model.model_id
        per_layer = ring_icons.layer_choices(self.icon_choices, model_id, self.serial)
        everywhere = self.icon_choices.get("all", {})
        if pairs is not None:
            pass
        elif self.per_layer and self.cells:
            pairs = [key_in_effect(self.cells, layer, d, self.base_layer) for d in range(8)]
        else:
            pairs = [(kc, layer) for kc in (list(self.codes) + [0] * 8)[:8]]
        out = []
        for kc, src in pairs:
            kc = 0 if kc == KC_TRNS else kc
            if not kc:
                out.append([])
                continue
            ids = [per_layer.get(src, {}).get(kc, ""), everywhere.get(kc, "")]
            if QK_TO <= kc <= QK_TO | 0x1F:
                out.append([i for i in ids if i])
                continue
            if QK_MACRO <= kc < QK_MACRO + 32 and self.macro_programs.get(kc - QK_MACRO):
                ids.append("typed:" + self.macro_programs[kc - QK_MACRO])
            if FIRST_MIDI_KEY <= kc <= LAST_MIDI_KEY:  # by the control's kind: knob, note, switch
                from .midi_controls import key_icon

                ids.append(key_icon(kc, self.midi_controls))
            else:
                ids.append(ring_icons.builtin_icon(kc))
            out.append([i for i in ids if i])
        return out

    def long_icon_candidates(self, layer: int, dirs) -> List[List[str]]:
        """The same for the outer band: the long flicks the firmware says there are now."""
        return self.icon_candidates(layer, [self.long_source(layer, d) if d in dirs else (0, layer)
                                            for d in range(8)])

    def title_for(self, layer: int) -> str:
        """Shown in the middle of the ring: the active layer, when gestures are per layer."""
        return self.layer_title(layer) if self.per_layer else ""

    def poll(self, limit: int = 64) -> List[GestureEvent]:
        events, self.pending = self.pending, []
        for _ in range(limit):
            r = self.device.read_event()
            if r is None:
                break
            ev = parse_event(r)
            if ev is not None:
                events.append(ev)
        return events

    def stop(self) -> None:
        try:
            self.protect_terminal(False)
        except Exception:
            pass  # it ends by itself
        try:
            if not self.keep_lease and not self.quiet:  # another program (Kloopy's training) may be using it
                self.client.request_events(0)
        except Exception:
            pass
        try:
            self.device.close()
        except Exception:
            pass


class LinkReader(QThread):
    """Owns one trackball's device from the moment it starts: waits for its event reports
    (blocking, no polling), renews the event lease every RENEW_MS and refreshes the labels,
    all in this thread; the GUI thread never touches the device again. Events and a lost
    device go to the controller as queued signals. Idle it wakes only to renew (hidraw), or
    every HIDAPI_WAIT_MAX_S with hidapi, which can't be interrupted."""

    event = pyqtSignal(str, object)  # link key, GestureEvent
    lost = pyqtSignal(str, str)      # link key, reason
    labels = pyqtSignal(str)         # link key: its labels were just read again
    layer = pyqtSignal(str)          # link key: its active layer changed (seen at a renewal)
    done = pyqtSignal(int, bool, str)  # submit(): (token, ok, text), in the controller's thread

    def __init__(self, link: "DeviceLink") -> None:
        super().__init__()
        self.link = link
        self._stop = False
        self._wake_r = self._wake_w = None
        if getattr(link.device, "can_wake", False):
            self._wake_r, self._wake_w = os.pipe()
            os.set_blocking(self._wake_r, False)
        # commands for this trackball (a layer switch, gestures off) run here, on the one
        # connection this thread owns, instead of over a second one (hidapi on Windows and macOS
        # isn't made for two)
        self._commands: "collections.deque" = collections.deque()
        self.quick = False  # a command is likely soon: hidapi waits in short steps (it can't be woken)

    def submit(self, command) -> int:
        """Run command(link) -> (ok, text) in this thread; `done` tells the result. Returns its
        token. hidraw: at once (the thread is woken); hidapi: within the current wait (short
        while `quick`)."""
        token = next(_TOKENS)
        self._commands.append((token, command))
        self._wake()
        return token

    def _wake(self) -> None:
        if self._wake_w is not None:
            try:
                os.write(self._wake_w, b"x")
            except OSError:
                pass

    def _run_commands(self) -> None:
        if self._wake_r is not None:  # the wake-up is read, or the next wait would end at once
            try:
                while os.read(self._wake_r, 64):
                    pass
            except (BlockingIOError, OSError):
                pass
        while self._commands:
            token, command = self._commands.popleft()
            try:
                ok, text = command(self.link)
            except Exception as exc:
                ok, text = False, str(exc) or type(exc).__name__
            self.done.emit(token, bool(ok), text)

    def request_stop(self) -> None:
        self._stop = True
        self._wake()

    def _renewal(self) -> None:
        """Every RENEW_MS, in this thread: renew the lease (events arriving meanwhile land in
        link.pending), and if the keyboard layout changed in Kloopy, read the labels now and
        once more at the next renewal (Kloopy writes the keys just after the layout)."""
        link = self.link
        if link.renew_lease():
            self.layer.emit(link.key)
        changed = link.apply_key_layout()
        if changed or link.read_again:
            link.read_again = changed
            link.refresh_labels()
            self.labels.emit(link.key)

    def _emit_pending(self) -> None:
        events, self.link.pending = self.link.pending, []
        now = time.monotonic()
        for ev in events:
            self.event.emit(self.link.key, (ev, now))

    def run(self) -> None:
        link, dev = self.link, self.link.device
        next_renew = time.monotonic() + RENEW_MS / 1000
        try:
            while not self._stop:
                wait = max(0.0, next_renew - time.monotonic())
                if self.quick and self._wake_r is None:
                    wait = min(wait, QUICK_WAIT_S)
                r = dev.wait_event(wait, self._wake_r)
                if self._stop:
                    break
                self._run_commands()
                ev = parse_event(r) if r else None
                if ev is not None:
                    self.event.emit(link.key, (ev, time.monotonic()))
                    if ev.kind == EVT_GESTURE_START and time.monotonic() - link.labels_at > LABELS_MAX_AGE_S:
                        # labels (button map, gestures, names) only matter while a gesture is
                        # shown: read them now instead of every renewal (a whole button map
                        # every 4 s woke the thread ~14 times). After START has gone out, so
                        # the gesture isn't held up; the ring shows after its delay and takes
                        # the fresh labels then (labels signal). Moves arriving meanwhile wait
                        # in link.pending and follow right after.
                        link.refresh_labels()
                        self.labels.emit(link.key)
                if time.monotonic() >= next_renew:
                    self._renewal()
                    next_renew = time.monotonic() + RENEW_MS / 1000
                self._emit_pending()
        except Exception as exc:
            if not self._stop:
                self.lost.emit(link.key, str(exc) or type(exc).__name__)
                return
        finally:
            for fd in (self._wake_r, self._wake_w):
                if fd is not None:
                    try:
                        os.close(fd)
                    except OSError:
                        pass
        link.stop()  # asked to stop: release the lease and close, from the owning thread


def _open_real_devices(known: Dict[str, Optional[DeviceLink]], quiet: bool = False) -> List[DeviceLink]:
    """Open connected trackballs that aren't linked yet (known: path -> link, or None for
    one whose firmware has no events). quiet: only for switching layers by program (no events)."""
    from .hid_device import HidDeviceError, PloopyDevice, list_connected_ploopy_devices

    links = []
    try:
        found = list_connected_ploopy_devices()
    except Exception as exc:  # no HID backend etc.
        log.warning("Can't list trackballs: %s", exc)
        return links
    for d in found:
        if d.path in known or not d.model.supports_custom_fw:
            continue
        dev = PloopyDevice(d.path, d.model)
        try:
            dev.connect()
            link = DeviceLink(dev, d.path, getattr(d, "serial", "") or "")
            link.quiet = quiet
            if link.start():
                log.info("Gesture guide: %s", link.log_name())
                links.append(link)
            else:
                log.info("%s: %s", link.log_name(), "no answer from Kloopy's firmware" if quiet
                         else "firmware without gesture events")
                known[d.path] = None  # don't ask again for a while, or until it is replugged
                _NO_EVENTS[d.path] = (getattr(d, "serial", "") or "", time.monotonic())
                dev.close()
        except (HidDeviceError, OSError) as exc:
            log.info("%s: %s", _only_model(d.model.short_name), exc)
            dev.close()
    return links


def icon_entries(link: "DeviceLink", layer: int, loader, candidates: Optional[List[List[str]]] = None) -> list:
    """The ring's icons for `layer` of `link`: per direction the first candidate with an image
    ((image, tint) or None for its name); the others are asked for, so they come later.
    candidates: other than the short flicks' (the outer band's)."""
    entries, wanted = [], []
    for ids in link.icon_candidates(layer) if candidates is None else candidates:
        resolved = []
        for icon_id in ids:
            if icon_id.startswith("typed:"):
                ident = loader.program_for_typed(icon_id[len("typed:"):])
                icon_id = f"app:{ident}" if ident else ""
            if icon_id:
                resolved.append(icon_id)
        wanted += resolved
        image_id = next((i for i in resolved if loader.image(i) is not None), None)
        entries.append((loader.image(image_id), image_id.startswith("kloopy:")) if image_id else None)
    loader.want(wanted)
    return entries


def trackball_name(serial: str) -> str:
    """The user's own name for the trackball (trackball_names.py), read each time: Kloopy may
    have changed it while the guide runs. "" for none, no serial or a damaged file."""
    if not serial:
        return ""
    try:
        from . import trackball_names

        return trackball_names.get(serial)
    except Exception:
        return ""


def _only_model(short_name: str) -> str:
    from . import trackball_names

    return trackball_names.only_model(short_name).log


def link_label(links: Dict[str, Optional["DeviceLink"]], link: "DeviceLink") -> str:
    """The user's name for the trackball ("Desk"), else its short name; with two of the same
    model a number too ("Nano 2 (2)"), by their order on the computer (the device path),
    never the serial number."""
    own = trackball_name(getattr(link, "serial", ""))
    if own:
        return own
    name = link.device.model.short_name
    same = sorted(k for k, v in links.items()
                  if v is not None and v.device.model.model_id == link.device.model.model_id)
    return f"{name} ({same.index(link.key) + 1})" if len(same) > 1 and link.key in same else name


NO_EVENTS_RECHECK_S = 30  # a "no gesture events" verdict is checked again after this long (one request)
_NO_EVENTS: Dict[str, Tuple[str, float]] = {}  # path -> (serial, when) of such a verdict
