"""VIA Custom Channel 0x50 protocol client and data models for Ploopy A+ custom QMK firmware."""

from __future__ import annotations

import colorsys
import copy
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, FrozenSet, List, Optional, Tuple

from . import midi_controls
from .midi_controls import KnobWheels, MidiControl, MidiControls
from .glyphs import BOTH, CCW, CW
from .keyboard_layouts import US, meant_code, stored_code
from .keycodes import (
    QK_LCTL,
    QK_LGUI,
    QK_LSFT,
    describe_keycode,
    format_keycode,
    parse_keycode,
    short_button_label,
)

PLOOPY_CUSTOM_CHANNEL = 0x50
CUSTOM_MAGIC = b"PA+"  # VAL_INFO data[3:6]; data[6] is the protocol version
SUPPORTED_PROTOCOL_VERSIONS = (1, 2)

# VAL_INFO capability bits (data[7])
CAP_WHEELS = 0x01
CAP_GESTURES = 0x02
CAP_LEDS = 0x04
CAP_HARDWARE = 0x08
CAP_EXTRAS = 0x10  # protocol v2: VAL_EXTRAS
CAP_RUNTIME = 0x20  # protocol v2: VAL_RUNTIME live switches
CAP_TAPHOLD = 0x40  # VAL_TAPHOLD: eight tap/hold slots
CAP_SYSINFO = 0x80  # VAL_SYSINFO: memory report
# VAL_INFO data[24] (second capability byte) and data[25] (bootloader confirmation state)
CAP2_BOOT_JUMP = 0x01     # the firmware accepts the bootloader request
CAP2_BOOT_CONFIRM = 0x02  # ... and waits for a 2 s hold of any trackball button
CAP2_EVENTS = 0x04        # VAL_EVENTS: gesture events on request (firmware pk_events.h)
CAP2_LAYER_GESTURES = 0x08  # experimental: gestures from 8 button-map cells per layer
CAP2_LED_FADE = 0x10      # the LED ring fades colour changes when LED_FLAG_FADE is set
LED_FLAG_FADE = 0x08      # led_flags bit 3 (0 on older firmware: instant changes)
CAP2_LED_PULSE = 0x20     # VAL_LEDS_LAYERS byte 28: the LED pulse (firmware led_pulse)
PULSE_STYLES = ("off", "breathe", "laser")  # led_pulse bits 0-1
PULSE_DRAG_SCROLL, PULSE_GESTURE, PULSE_LAYERS, PULSE_SNIPER = 0x04, 0x08, 0x10, 0x20
CAP2_SET_LAYER = 0x40     # VAL_RUNTIME can switch the layer (RT_TARGET_LAYER)
CAP2_VALID = 0x80         # byte present (older firmware leaves it 0)
# third capability byte (VAL_INFO data[26]); data[27..29] is the build date then (BCD)
CAP3_LED_EXT = 0x01       # VAL_LEDS_EXT: Sniper and Caps Lock colours, dimming, pulse speed
CAP3_LAYER_FX = 0x02      # VAL_LEDS_EXT bytes 8-15: the effect of each layer
CAP3_BALL_KEYS = 0x08     # Gestures on/off, next flick is a gesture, zoom with the ball (0x7E57-0x7E5A)
CAP3_LAYER_STEP = 0x20    # layer up/down (0x7E5C, 0x7E5D), "Gestures on/off" ends at rest, any key on the wheels
CAP3_MORE = 0x10          # VAL_MORE: build option "More settings memory"
CAP3_MODES = 0x40         # ball modes (0x7E5E-0x7E62), VAL_EXTRAS byte 23; with CAP3_MORE and gestures per layer also VAL_LONG
CAP3_VALID = 0x80
CAP4_BUTTON_ENDS_GESTURES = 0x10  # VAL_INFO byte 18, above the build options: any button can end "Gestures on / off"
CAP4_POINTER = 0x20  # VAL_EXTRAS bytes 24-25: vertical speed, averaged speed for the acceleration
CAP4_BUTTON_EVENTS = 0x40  # EVT_BUTTON
CAP4_TERMINAL = 0x80  # VAL_TERMINAL
CAP5_MIDI = 0x01  # VAL_CAPS byte 3: VAL_MIDI
CAP5_BALL_KNOBS = 0x02  # the keys from midi_controls.BALL_KNOB_FIRST on; EVT_BALL_MODE bytes 6-8
CAP5_KNOB_WHEELS = 0x04  # while the ball turns a knob, the wheels can turn two others (midi_controls.KnobWheels)
BALL_KNOB = 6  # ball mode: it turns a MIDI control
VERTICAL_MIN, VERTICAL_MAX, ACCEL_SMOOTH_MAX_MS = 25, 250, 100
CAP3_DIRS = 0x04          # ... and bytes 16-17: a colour for each way the ball rolls
LED_EXT_DIRS = 0x40       # VAL_LEDS_EXT flags: those colours are in the packet
LED_EXT_LAYER_FX = 0x20   # VAL_LEDS_EXT flags: the effects are in the packet
# "Follows the ball" by direction (up, right, down, left): 4 bits each, so 14 hues evenly round the
# wheel, white, or the layer's own colour
DIR_COLORS = ("layer", "red", "orange", "yellow", "lime", "green", "mint", "turquoise", "cyan", "sky blue",
              "blue", "indigo", "violet", "magenta", "rose", "white")
LAYER_FX = ("auto", "breathe", "laser", "steady", "rainbow", "motion")  # auto = the pulse for "other layers"
LED_EXT_SNIPER, LED_EXT_DIM, LED_EXT_CAPS, LED_EXT_SET = 0x01, 0x02, 0x04, 0x80
PULSE_SPEEDS = ("normal", "slow", "fast")  # VAL_LEDS_EXT flags, bits 3-4
BOOT_IDLE, BOOT_ARMED, BOOT_HOLDING, BOOT_CONFIRMED, BOOT_TIMED_OUT, BOOT_DISABLED = range(6)

# VAL_INFO device type (data[13], protocol v2+; v1 firmware was A+-only)
DEVICE_TYPE_APLUS = 0x01
DEVICE_TYPE_NANO2 = 0x02
DEVICE_TYPE_ADEPT = 0x03
DEVICE_TYPE_CLASSIC = 0x04
DEVICE_TYPE_THUMB = 0x05
DEVICE_TYPE_MOUSE = 0x06

# VIA command IDs for custom channels
CMD_CUSTOM_SET_VALUE = 0x07
CMD_CUSTOM_GET_VALUE = 0x08
CMD_CUSTOM_SAVE = 0x09

# Value IDs on channel 0x50
VAL_INFO = 0x01
VAL_CAPS = 0x02  # get only: [3] CAP5_*; VAL_INFO is full. Firmware before 0.9.5 rejects it
VAL_WHEEL_GLOBAL = 0x10
VAL_WHEEL_LAYER = 0x11
VAL_GESTURES = 0x20
VAL_LEDS_LAYERS = 0x30
VAL_LEDS_EXT = 0x31
VAL_HARDWARE = 0x40
VAL_EXTRAS = 0x50
VAL_MORE = 0x51  # second drag action set, pauses, gesture layers (CAP3_MORE)
VAL_LONG = 0x52  # long flicks: data[3] = layer (its eight keys), or LONG_SETTINGS (flags, limit)
VAL_MIDI = 0x53  # MIDI controls, four for each data[3], or send one (midi_controls.py, firmware pk_midi.h)
LONG_SETTINGS = 0xFF
LONG_DEFAULT, LONG_MIN, LONG_MAX = 150, 40, 1000  # sensor counts
VAL_RUNTIME = 0x60  # set only; live state, not saved
VAL_TAPHOLD = 0x70  # data[3] = slot 0..7
VAL_SYSINFO = 0x71  # get only
VAL_TERMINAL = 0x73  # get only: shortcuts to replace or hold back for a lease (firmware pk_terminal.h)
TERMINAL_MAX_LEASE_S, TERMINAL_SWAPS, TERMINAL_BLOCKS = 30, 4, 9
VAL_EVENTS = 0x72  # get only: data[3] = lease in seconds (0 = stop); reply data[3] granted, data[4] version

# Event reports the firmware sends on its own while a VAL_EVENTS lease runs (pk_events.h):
# [0] EVT_MARKER [1] channel 0x50 [2] type [3] sequence, then the payload. Every open handle
# receives them, so request/response readers must skip them (is_event_report).
EVT_MARKER = 0xEC
EVT_MAX_LEASE_S = 30
EVT_GESTURE_START = 0x01  # [4..5] threshold, [6] gesture flags, [7] layer, [8..9] long from, [10] directions with a long action
EVT_GESTURE_MOVE = 0x02   # [4..5] x, [6..7] y (int16, total since the press), [8] direction or 0xFF, [9] 1 = long
EVT_GESTURE_END = 0x03    # [4] direction or 0xFF, [5] 1 = a keycode was sent, [6] 1 = the long action
EVT_GESTURE_AUTO = 0x04   # [4] AUTO_*, [6] gesture flags, [7] active layer, [8..9] threshold; on a change and after each lease
EVT_LAYER = 0x05          # [4] active layer, [5] 1 = by turning a scroll wheel; on a change only
EVT_HELD_BACK = 0x08      # [4] place in VAL_TERMINAL's list: that shortcut wasn't sent, a terminal is in front
EVT_BUTTON = 0x07         # [4] button (matrix column), [5] layer its action is from, [6] BUTTON_*: which of its actions; never the key
BUTTON_PRESS, BUTTON_TAP, BUTTON_HOLD, BUTTON_DOUBLE_TAP, BUTTON_TAP_HOLD = range(5)
EVT_BALL_MODE = 0x06      # [4] BALL_*, [5] seconds at rest that end it (0 = never); on a change, while on after each lease
# what the ball does until it is switched off again (the keys from MODE_KEY on, in this order)
BALL_POINTER, BALL_DRAG_SCROLL, BALL_DRAG_ACTION, BALL_DRAG_ACTION_2, BALL_ZOOM, BALL_ZOOM_CMD = range(6)
MODE_IDLE_DEFAULT_S, MODE_IDLE_MAX_S, _MODE_IDLE_NEVER = 10, 120, 254
# gestures without a held button: off, until switched off, next flick; and started by the guide
# (RT_TARGET_GESTURES): learn carries the gestures out, practice only reports them
AUTO_OFF, AUTO_ON, AUTO_ONCE, AUTO_LEARN, AUTO_PRACTICE = range(5)
GESTURE_NONE = 0xFF       # moved less than the threshold

TAPHOLD_SLOTS = 8
TAPHOLD_KEY_BASE = 0x7E4F  # PKC_TH_0; slot n = TAPHOLD_KEY_BASE + n

# VAL_RUNTIME targets / actions
RT_TARGET_DRAG_SCROLL = 0x01
RT_TARGET_SNIPER = 0x02
RT_TARGET_LAYER = 0x03  # the "action" is the layer (CAP2_SET_LAYER)
RT_TARGET_GESTURES = 0x04  # the "action" is AUTO_OFF, AUTO_LEARN or AUTO_PRACTICE (CAP3_BALL_KEYS)
RT_TARGET_BALL_MODE = 0x05  # the "action" is BALL_* (CAP3_MODES)
RT_ACTION_OFF = 0x00
RT_ACTION_ON = 0x01
RT_ACTION_TOGGLE = 0x02

# Save sub-operations (data[2] on CMD_CUSTOM_SAVE)
SAVE_OP_COMMIT = 0x00
SAVE_OP_BOOTLOADER = 0xFD  # custom firmware only: deferred jump to RP2040 UF2 bootloader
SAVE_OP_RELOAD = 0xFE
SAVE_OP_RESET_DEFAULTS = 0xFF

# Wheel mode enum (matches firmware)
WHEEL_MODE_INHERIT = 0
WHEEL_MODE_VERT_SCROLL = 1
WHEEL_MODE_HORIZ_SCROLL = 2
WHEEL_MODE_VERT_ARROWS = 3
WHEEL_MODE_HORIZ_ARROWS = 4
WHEEL_MODE_VOLUME = 5
WHEEL_MODE_CUSTOM_KEYS = 6
WHEEL_MODE_DISABLED = 7

WHEEL_MODE_LABELS: Tuple[Tuple[int, str], ...] = (
    (WHEEL_MODE_INHERIT, "Inherit Base Layer"),
    (WHEEL_MODE_VERT_SCROLL, "Smooth Vertical Scroll"),
    (WHEEL_MODE_HORIZ_SCROLL, "Smooth Horizontal Scroll"),
    (WHEEL_MODE_VERT_ARROWS, "Up / Down Arrow Keys"),
    (WHEEL_MODE_HORIZ_ARROWS, "Left / Right Arrow Keys"),
    (WHEEL_MODE_VOLUME, "Volume Up / Down"),
    (WHEEL_MODE_CUSTOM_KEYS, "Custom QMK Keycodes (CW / CCW)"),
    (WHEEL_MODE_DISABLED, "Disabled"),
)

# 8 Gesture directions (firmware pk_gestures.c: 0..7 starting East, clockwise on screen)
GESTURE_DIRECTIONS: Tuple[Tuple[int, str, str], ...] = (
    (0, "E", "East (Right)"),
    (1, "SE", "South-East"),
    (2, "S", "South (Down)"),
    (3, "SW", "South-West"),
    (4, "W", "West (Left)"),
    (5, "NW", "North-West"),
    (6, "N", "North (Up)"),
    (7, "NE", "North-East"),
)

# KDE Plasma 6 friendly default gesture keycodes (0=E .. 7=NE)
DEFAULT_KDE_GESTURES: Tuple[int, ...] = (
    QK_LCTL | QK_LGUI | 0x004F,   # 0 East: Next Virtual Desktop (Ctrl+Meta+Right)
    QK_LCTL | 0x0019,             # 1 SE:   Paste (Ctrl+V)
    QK_LCTL | 0x0006,             # 2 South:Copy (Ctrl+C)
    QK_LCTL | 0x001B,             # 3 SW:   Cut (Ctrl+X)
    QK_LCTL | QK_LGUI | 0x0050,   # 4 West: Prev Virtual Desktop (Ctrl+Meta+Left)
    QK_LCTL | 0x001D,             # 5 NW:   Undo (Ctrl+Z)
    0x00AE,                       # 6 North:Play/Pause (KC_MPLY)
    QK_LCTL | QK_LSFT | 0x001D,   # 7 NE:   Redo (Ctrl+Shift+Z)
)

# The same layout for Windows 11: Ctrl+Win+Left/Right switch virtual desktops there too and
# the clipboard keys are the same; redo is Ctrl+Y in most Windows apps. App-side preset only:
# the firmware defaults (above, and PK_GESTURE_CELLS_DEFAULT) stay the KDE set.
DEFAULT_WINDOWS_GESTURES: Tuple[int, ...] = DEFAULT_KDE_GESTURES[:7] + (QK_LCTL | 0x001C,)  # 7 NE: Redo (Ctrl+Y)


def recommended_gestures(desktop: str) -> Tuple[str, Tuple[int, ...]]:
    """(name, keycodes) of the recommended gesture set for a desktop from
    platform_support.desktop(): Windows 11 on Windows, otherwise the KDE Plasma 6 set."""
    if desktop == "windows":
        return "Windows 11", DEFAULT_WINDOWS_GESTURES
    return "KDE Plasma 6", DEFAULT_KDE_GESTURES

# Default QMK 0..255 (Hue, Saturation) per layer L0..L7
DEFAULT_LAYER_HS: Tuple[Tuple[int, int], ...] = (
    (150, 230),  # L0: Nav Blue
    (85, 240),   # L1: Nav Green
    (0, 245),    # L2: Control Red
    (195, 220),  # L3: KDE Plasma Purple
    (128, 240),  # L4: Cyan
    (28, 245),   # L5: Amber
    (115, 220),  # L6: Teal
    (230, 220),  # L7: Pink
)


def qmk_hs_to_hex(hue: int, sat: int, val: int = 235) -> str:
    """Convert QMK 0..255 (H, S, V) to '#rrggbb'."""
    r, g, b = colorsys.hsv_to_rgb((hue & 0xFF) / 255.0, (sat & 0xFF) / 255.0, (val & 0xFF) / 255.0)
    return f"#{int(round(r * 255)):02x}{int(round(g * 255)):02x}{int(round(b * 255)):02x}"


def hex_to_qmk_hs(hex_color: str) -> Tuple[int, int]:
    """Convert '#rrggbb' to QMK 0..255 (Hue, Saturation)."""
    s = hex_color.lstrip("#")
    r = int(s[0:2], 16) / 255.0
    g = int(s[2:4], 16) / 255.0
    b = int(s[4:6], 16) / 255.0
    h, sat, _ = colorsys.rgb_to_hsv(r, g, b)
    return (int(round(h * 255)) & 0xFF, int(round(sat * 255)) & 0xFF)


def _color(text: Any, exact: Any) -> Tuple[int, int]:
    """A colour in a file: the exact pair, unless somebody changed the text beside it."""
    if isinstance(exact, list) and len(exact) == 2 and all(type(v) is int and 0 <= v <= 255 for v in exact) \
            and qmk_hs_to_hex(*exact) == str(text).lower():
        return exact[0], exact[1]
    return hex_to_qmk_hs(str(text))


@dataclass
class WheelLayerConfig:
    left_mode: int = WHEEL_MODE_INHERIT
    left_cw: int = 0x0000
    left_ccw: int = 0x0000
    right_mode: int = WHEEL_MODE_INHERIT
    right_cw: int = 0x0000
    right_ccw: int = 0x0000

    def to_dict(self) -> Dict[str, Any]:
        return {
            "left_mode": self.left_mode,
            "left_cw": format_keycode(self.left_cw),
            "left_ccw": format_keycode(self.left_ccw),
            "right_mode": self.right_mode,
            "right_cw": format_keycode(self.right_cw),
            "right_ccw": format_keycode(self.right_ccw),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "WheelLayerConfig":
        return cls(
            left_mode=int(d.get("left_mode", WHEEL_MODE_INHERIT)),
            left_cw=parse_keycode(str(d.get("left_cw", "KC_NO"))),
            left_ccw=parse_keycode(str(d.get("left_ccw", "KC_NO"))),
            right_mode=int(d.get("right_mode", WHEEL_MODE_INHERIT)),
            right_cw=parse_keycode(str(d.get("right_cw", "KC_NO"))),
            right_ccw=parse_keycode(str(d.get("right_ccw", "KC_NO"))),
        )


def _default_wheel_layers() -> List[WheelLayerConfig]:
    return [
        WheelLayerConfig(left_mode=WHEEL_MODE_VERT_SCROLL, right_mode=WHEEL_MODE_HORIZ_SCROLL),
        WheelLayerConfig(),
        WheelLayerConfig(left_mode=WHEEL_MODE_VOLUME, right_mode=WHEEL_MODE_VOLUME),
        *[WheelLayerConfig() for _ in range(5)],
    ]


@dataclass
class WheelSettings:
    vert_speed_div: int = 4
    horiz_speed_div: int = 2
    keycode_tick_size: int = 360
    volume_tick_size: int = 200
    deadzone: int = 128
    invert_left: bool = False
    invert_right: bool = False
    suppress_while_pressed: bool = True
    hires_mode: int = 0  # 0=Auto OS, 1=Force Hi-Res, 2=Force Stepped
    layers: List[WheelLayerConfig] = field(default_factory=_default_wheel_layers)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "vert_speed_div": self.vert_speed_div,
            "horiz_speed_div": self.horiz_speed_div,
            "keycode_tick_size": self.keycode_tick_size,
            "volume_tick_size": self.volume_tick_size,
            "deadzone": self.deadzone,
            "invert_left": self.invert_left,
            "invert_right": self.invert_right,
            "suppress_while_pressed": self.suppress_while_pressed,
            "hires_mode": self.hires_mode,
            "layers": [wl.to_dict() for wl in self.layers[:8]],
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "WheelSettings":
        raw_layers = d.get("layers") or []
        layers = [WheelLayerConfig.from_dict(x) for x in raw_layers[:8]]
        defaults = _default_wheel_layers()
        while len(layers) < 8:
            layers.append(defaults[len(layers)])
        return cls(
            vert_speed_div=max(1, min(32, int(d.get("vert_speed_div", 4)))),
            horiz_speed_div=max(1, min(32, int(d.get("horiz_speed_div", 2)))),
            keycode_tick_size=max(60, min(2000, int(d.get("keycode_tick_size", 360)))),
            volume_tick_size=max(40, min(1500, int(d.get("volume_tick_size", 200)))),
            deadzone=max(40, min(512, int(d.get("deadzone", 128)))),
            invert_left=bool(d.get("invert_left", False)),
            invert_right=bool(d.get("invert_right", False)),
            suppress_while_pressed=bool(d.get("suppress_while_pressed", True)),
            hires_mode=max(0, min(2, int(d.get("hires_mode", 0)))),
            layers=layers,
        )


@dataclass
class GestureSettings:
    enabled: bool = True
    blink_on_trigger: bool = True
    four_way_only: bool = False
    threshold: int = 40
    keycodes: List[int] = field(default_factory=lambda: list(DEFAULT_KDE_GESTURES))
    auto_off_s: int = 3  # "Gestures on / off" ends after this many seconds at rest, 0 = never (CAP3_LAYER_STEP)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "enabled": self.enabled,
            "blink_on_trigger": self.blink_on_trigger,
            "four_way_only": self.four_way_only,
            "threshold": self.threshold,
            "keycodes": [format_keycode(k) for k in self.keycodes[:8]],
            "auto_off_s": self.auto_off_s,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "GestureSettings":
        raw_kc = d.get("keycodes")
        if isinstance(raw_kc, list) and len(raw_kc) == 8:
            kcs = [parse_keycode(str(x)) for x in raw_kc]
        else:
            kcs = list(DEFAULT_KDE_GESTURES)
        return cls(
            enabled=bool(d.get("enabled", True)),
            blink_on_trigger=bool(d.get("blink_on_trigger", True)),
            four_way_only=bool(d.get("four_way_only", False)),
            threshold=max(10, min(240, int(d.get("threshold", 40)))),
            keycodes=kcs,
            auto_off_s=max(0, min(30, int(d.get("auto_off_s", 3)))),
        )


def _led_theme(fx: str, **more: Any) -> Dict[str, Any]:
    return {"enabled": True, "fade": True, "show_drag_scroll_color": True, "blink_on_change": True,
            "sniper_color": False, "caps_color": False, "pulse_style": "off", "pulse_drag_scroll": False,
            "pulse_gesture": False, "pulse_layers": False, "pulse_sniper": False, "pulse_speed": "normal",
            "idle_timeout_sec": 600, "idle_dim": True, "layer_fx": [fx] * 8, **more}


# Ready-made looks for the LED page: name, what it does, LedSettings fields. Colours and
# brightness are the user's and stay.
LED_THEMES: Tuple[Tuple[str, str, Dict[str, Any]], ...] = (
    ("Work", "Steady colours; Sniper and Caps Lock show theirs", _led_theme(
        "steady", sniper_color=True, caps_color=True, pulse_style="breathe", pulse_sniper=True)),
    ("Calm", "Slow breathing, no blinks", _led_theme(
        "breathe", blink_on_change=False, pulse_style="breathe", pulse_drag_scroll=True, pulse_speed="slow",
        idle_timeout_sec=300)),
    ("Party", "Rainbow, with flashes while scrolling, for gestures and Sniper", _led_theme(
        "rainbow", sniper_color=True, pulse_style="laser", pulse_drag_scroll=True, pulse_gesture=True,
        pulse_sniper=True, pulse_speed="fast", idle_timeout_sec=1800, idle_dim=False)),
    ("Follows the ball", "Brighter the faster you roll", _led_theme("motion")),
)


@dataclass
class LedSettings:
    enabled: bool = True
    brightness: int = 252
    blink_on_change: bool = True
    show_drag_scroll_color: bool = True
    fade: bool = True  # colour changes fade, blinks become pulses (CAP2_LED_FADE)
    # LED pulse (CAP2_LED_PULSE): style and the states it runs in
    pulse_style: str = "off"  # one of PULSE_STYLES
    pulse_drag_scroll: bool = False  # as the firmware starts; from_dict: a file without them meant True
    pulse_gesture: bool = False
    pulse_layers: bool = False  # layers other than the base layer
    pulse_sniper: bool = False
    idle_timeout_sec: int = 0  # 0 = disabled, stored on wire in 10s units
    layer_hs: List[Tuple[int, int]] = field(default_factory=lambda: list(DEFAULT_LAYER_HS))
    gesture_hs: Tuple[int, int] = (28, 250)      # Yellow
    drag_scroll_hs: Tuple[int, int] = (128, 240) # Cyan
    blink_hs: Tuple[int, int] = (230, 250)       # Magenta
    # VAL_LEDS_EXT (CAP3_LED_EXT)
    pulse_speed: str = "normal"  # one of PULSE_SPEEDS
    idle_dim: bool = False  # when unused: dim instead of off
    sniper_color: bool = False
    sniper_hs: Tuple[int, int] = (0, 0)          # White
    caps_color: bool = False
    caps_hs: Tuple[int, int] = (43, 255)         # Yellow
    layer_fx: List[str] = field(default_factory=lambda: ["auto"] * 8)  # LAYER_FX (CAP3_LAYER_FX)
    dir_colors: List[str] = field(default_factory=lambda: ["layer"] * 4)  # DIR_COLORS (CAP3_DIRS)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "enabled": self.enabled,
            "brightness": self.brightness,
            "blink_on_change": self.blink_on_change,
            "show_drag_scroll_color": self.show_drag_scroll_color,
            "fade": self.fade,
            "pulse": {
                "style": self.pulse_style,
                "drag_scroll": self.pulse_drag_scroll,
                "gesture": self.pulse_gesture,
                "layers": self.pulse_layers,
                "sniper": self.pulse_sniper,
                "speed": self.pulse_speed,
            },
            "idle_timeout_sec": self.idle_timeout_sec,
            "idle_dim": self.idle_dim,
            "sniper": {"on": self.sniper_color, "color": qmk_hs_to_hex(*self.sniper_hs)},
            "caps_lock": {"on": self.caps_color, "color": qmk_hs_to_hex(*self.caps_hs)},
            "layer_effects": list(self.layer_fx[:8]),
            "direction_colors": list(self.dir_colors[:4]),
            "layer_colors": [qmk_hs_to_hex(h, s) for h, s in self.layer_hs[:8]],
            "gesture_color": qmk_hs_to_hex(*self.gesture_hs),
            "drag_scroll_color": qmk_hs_to_hex(*self.drag_scroll_hs),
            "blink_color": qmk_hs_to_hex(*self.blink_hs),
            # the same as the trackball has them, [hue, saturation]: a colour as text comes back a step off
            "exact_colors": {"layers": [list(hs) for hs in self.layer_hs[:8]], "gesture": list(self.gesture_hs),
                             "drag_scroll": list(self.drag_scroll_hs), "blink": list(self.blink_hs),
                             "sniper": list(self.sniper_hs), "caps_lock": list(self.caps_hs)},
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "LedSettings":
        exact = d.get("exact_colors") if isinstance(d.get("exact_colors"), dict) else {}
        raw_lc = d.get("layer_colors")
        if isinstance(raw_lc, list) and len(raw_lc) == 8:
            rows = exact.get("layers")
            rows = rows if isinstance(rows, list) and len(rows) == 8 else [None] * 8
            lhs = [_color(c, row) for c, row in zip(raw_lc, rows)]
        else:
            lhs = list(DEFAULT_LAYER_HS)
        pulse = d.get("pulse") if isinstance(d.get("pulse"), dict) else {}
        style = str(pulse.get("style", "off"))
        speed = str(pulse.get("speed", "normal"))
        sniper = d.get("sniper") if isinstance(d.get("sniper"), dict) else {}
        caps = d.get("caps_lock") if isinstance(d.get("caps_lock"), dict) else {}
        fx = d.get("layer_effects")
        fx = [str(x) for x in fx][:8] if isinstance(fx, list) else []
        fx = [x if x in LAYER_FX else "auto" for x in fx] + ["auto"] * (8 - len(fx))
        dirs = d.get("direction_colors")
        dirs = [str(x) for x in dirs][:4] if isinstance(dirs, list) else []
        dirs = [x if x in DIR_COLORS else "layer" for x in dirs] + ["layer"] * (4 - len(dirs))
        return cls(
            layer_fx=fx,
            dir_colors=dirs,
            enabled=bool(d.get("enabled", True)),
            brightness=max(0, min(255, int(d.get("brightness", 252)))),
            blink_on_change=bool(d.get("blink_on_change", True)),
            show_drag_scroll_color=bool(d.get("show_drag_scroll_color", True)),
            fade=bool(d.get("fade", True)),
            pulse_style=style if style in PULSE_STYLES else "off",
            pulse_drag_scroll=bool(pulse.get("drag_scroll", True)),
            pulse_gesture=bool(pulse.get("gesture", False)),
            pulse_layers=bool(pulse.get("layers", False)),
            pulse_sniper=bool(pulse.get("sniper", True)),
            pulse_speed=speed if speed in PULSE_SPEEDS else "normal",
            idle_dim=bool(d.get("idle_dim", False)),
            sniper_color=bool(sniper.get("on", False)),
            sniper_hs=_color(sniper["color"], exact.get("sniper")) if "color" in sniper else (0, 0),
            caps_color=bool(caps.get("on", False)),
            caps_hs=_color(caps["color"], exact.get("caps_lock")) if "color" in caps else (43, 255),
            idle_timeout_sec=max(0, min(2550, int(d.get("idle_timeout_sec", 0)))),
            layer_hs=lhs,
            gesture_hs=(
                _color(d["gesture_color"], exact.get("gesture"))
                if "gesture_color" in d
                else (28, 250)
            ),
            drag_scroll_hs=(
                _color(d["drag_scroll_color"], exact.get("drag_scroll"))
                if "drag_scroll_color" in d
                else (128, 240)
            ),
            blink_hs=(
                _color(d["blink_color"], exact.get("blink"))
                if "blink_color" in d
                else (230, 250)
            ),
        )


# hues up to so many degrees
COLOR_NAMES = ((12, "red"), (45, "orange"), (70, "yellow"), (95, "lime"), (150, "green"), (174, "turquoise"),
               (195, "cyan"), (255, "blue"), (290, "violet"), (318, "magenta"), (348, "pink"), (361, "red"))


def color_name(hue: int, sat: int) -> str:
    """A ring colour in words, for screen readers."""
    if sat < 40:
        return "white"
    degrees = hue * 360 / 256
    name = next(name for end, name in COLOR_NAMES if degrees < end)
    return f"light {name}" if sat < 140 else name


def dir_color_hex(name: str) -> str:
    """How a DIR_COLORS entry looks; "" for the layer's own colour (dir_color in ploopy_kde.c)."""
    i = DIR_COLORS.index(name)
    return "" if i == 0 else qmk_hs_to_hex(0, 0) if name == "white" else qmk_hs_to_hex((i - 1) * 256 // 14, 255)


def pulse_byte(l: "LedSettings") -> int:
    """LedSettings' pulse as the firmware's led_pulse byte (VAL_LEDS_LAYERS byte 28)."""
    style = PULSE_STYLES.index(l.pulse_style) if l.pulse_style in PULSE_STYLES else 0
    return (
        style
        | (PULSE_DRAG_SCROLL if l.pulse_drag_scroll else 0)
        | (PULSE_GESTURE if l.pulse_gesture else 0)
        | (PULSE_LAYERS if l.pulse_layers else 0)
        | (PULSE_SNIPER if l.pulse_sniper else 0)
    )


@dataclass
class HardwareSettings:
    left_handed: bool = False  # the older way: layer 1 is the base layer (handedness.py)
    mirrored: bool = False  # button map and wheels are mirrored for the left hand; the firmware only keeps it
    drag_scroll_toggle: bool = True
    drag_scroll_invert_v: bool = True
    drag_scroll_invert_h: bool = False
    drag_scroll_vertical_only: bool = False
    drag_scroll_div_v: float = 0.3
    drag_scroll_div_h: float = 1.0
    active_dpi_index: int = 1
    dpi_presets: List[int] = field(default_factory=lambda: [600, 900, 1200, 1600, 2400])
    sniper_dpi: int = 300
    sensor_angle_deg: int = 0
    accel_enabled: bool = False
    accel_takeoff: float = 2.0
    accel_growth: float = 0.25
    accel_offset: float = 2.2
    accel_limit: float = 0.20

    def to_dict(self) -> Dict[str, Any]:
        return {
            "left_handed": self.left_handed,
            "mirrored": self.mirrored,
            "drag_scroll_toggle": self.drag_scroll_toggle,
            "drag_scroll_invert_v": self.drag_scroll_invert_v,
            "drag_scroll_invert_h": self.drag_scroll_invert_h,
            "drag_scroll_vertical_only": self.drag_scroll_vertical_only,
            "drag_scroll_div_v": round(self.drag_scroll_div_v, 1),
            "drag_scroll_div_h": round(self.drag_scroll_div_h, 1),
            "active_dpi_index": self.active_dpi_index,
            "dpi_presets": list(self.dpi_presets[:5]),
            "sniper_dpi": self.sniper_dpi,
            "sensor_angle_deg": self.sensor_angle_deg,
            "accel_enabled": self.accel_enabled,
            "accel_takeoff": round(self.accel_takeoff, 1),
            "accel_growth": round(self.accel_growth, 2),
            "accel_offset": round(self.accel_offset, 1),
            "accel_limit": round(self.accel_limit, 2),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "HardwareSettings":
        raw_dpi = d.get("dpi_presets")
        if isinstance(raw_dpi, list) and len(raw_dpi) == 5:
            dpis = [max(100, min(12000, int(x))) for x in raw_dpi]
        else:
            dpis = [600, 900, 1200, 1600, 2400]
        return cls(
            left_handed=bool(d.get("left_handed", False)),
            mirrored=bool(d.get("mirrored", False)),
            drag_scroll_toggle=bool(d.get("drag_scroll_toggle", True)),
            drag_scroll_invert_v=bool(d.get("drag_scroll_invert_v", True)),
            drag_scroll_invert_h=bool(d.get("drag_scroll_invert_h", False)),
            drag_scroll_vertical_only=bool(d.get("drag_scroll_vertical_only", False)),
            drag_scroll_div_v=max(0.1, min(20.0, float(d.get("drag_scroll_div_v", 0.3)))),
            drag_scroll_div_h=max(0.1, min(20.0, float(d.get("drag_scroll_div_h", 1.0)))),
            active_dpi_index=max(0, min(4, int(d.get("active_dpi_index", 1)))),
            dpi_presets=dpis,
            sniper_dpi=max(100, min(4000, int(d.get("sniper_dpi", 300)))),
            sensor_angle_deg=max(-180, min(180, int(d.get("sensor_angle_deg", 0)))),
            accel_enabled=bool(d.get("accel_enabled", False)),
            accel_takeoff=max(0.1, min(10.0, float(d.get("accel_takeoff", 2.0)))),
            accel_growth=max(0.01, min(2.50, float(d.get("accel_growth", 0.25)))),
            accel_offset=max(0.1, min(10.0, float(d.get("accel_offset", 2.2)))),
            accel_limit=max(0.01, min(1.00, float(d.get("accel_limit", 0.20)))),
        )


# Lock-key trigger modes (2 bits each in the firmware)
LOCK_TRIGGER_OFF = 0
LOCK_TRIGGER_WHEN_ON = 1
LOCK_TRIGGER_WHEN_OFF = 2
DS_LAYER_OFF = 0xFF

# QMK MOD_* bitmask values for the task switcher modifier
MOD_LCTL, MOD_LSFT, MOD_LALT, MOD_LGUI = 0x01, 0x02, 0x04, 0x08

DEFAULT_DRAG_ACTION_KEYS = [
    0x00A9,                         # up:    KC_VOLU
    0x00AA,                         # down:  KC_VOLD
    QK_LCTL | QK_LGUI | 0x0050,     # left:  Ctrl+Meta+Left  (KDE previous desktop)
    QK_LCTL | QK_LGUI | 0x004F,     # right: Ctrl+Meta+Right (KDE next desktop)
]


@dataclass
class ExtrasSettings:
    """Protocol v2 extras: drag-scroll triggers/straightening, drag actions, task switcher.

    The full-range sensor angle travels in the same packet but lives in
    HardwareSettings.sensor_angle_deg.
    """

    end_on_keypress: bool = False
    wiggle_toggle: bool = False  # shake the ball back and forth (any direction) to toggle drag scroll
    button_ends_gestures: bool = False  # any button ends "Gestures on / off" and does nothing else (CAP4)
    straighten_pct: int = 0  # 0 = off, 100 = fully one-dimensional
    caps_trigger: int = LOCK_TRIGGER_OFF
    num_trigger: int = LOCK_TRIGGER_OFF
    scroll_trigger: int = LOCK_TRIGGER_OFF
    layer_a: int = DS_LAYER_OFF  # 0..7 or DS_LAYER_OFF
    layer_b: int = DS_LAYER_OFF
    drag_action_keys: List[int] = field(default_factory=lambda: list(DEFAULT_DRAG_ACTION_KEYS))
    drag_action_step: int = 60  # sensor counts per key tap
    taskswitch_mods: int = MOD_LALT
    taskswitch_key: int = 0x002B  # KC_TAB
    taskswitch_hold_ms: int = 1000
    mode_idle_s: int = MODE_IDLE_DEFAULT_S  # a ball mode ends after this many seconds at rest, 0 = never (CAP3_MODES)
    # Pointer (CAP4_POINTER); they travel in this packet, too
    vertical_pct: int = 100  # vertical pointer speed in percent of the horizontal one, after the acceleration
    accel_smooth_ms: int = 0  # the acceleration goes by an average of the speed with this half-life, 0 = off

    def to_dict(self) -> Dict[str, Any]:
        return {
            "end_on_keypress": self.end_on_keypress,
            "wiggle_toggle": self.wiggle_toggle,
            "button_ends_gestures": self.button_ends_gestures,
            "straighten_pct": self.straighten_pct,
            "caps_trigger": self.caps_trigger,
            "num_trigger": self.num_trigger,
            "scroll_trigger": self.scroll_trigger,
            "layer_a": None if self.layer_a == DS_LAYER_OFF else self.layer_a,
            "layer_b": None if self.layer_b == DS_LAYER_OFF else self.layer_b,
            "drag_action_keys": [format_keycode(k) for k in self.drag_action_keys[:4]],
            "drag_action_step": self.drag_action_step,
            "taskswitch_mods": self.taskswitch_mods,
            "taskswitch_key": format_keycode(self.taskswitch_key),
            "taskswitch_hold_ms": self.taskswitch_hold_ms,
            "mode_idle_s": self.mode_idle_s,
            "vertical_pct": self.vertical_pct,
            "accel_smooth_ms": self.accel_smooth_ms,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ExtrasSettings":
        def trig(v: Any) -> int:
            try:
                n = int(v)
            except (TypeError, ValueError):
                return LOCK_TRIGGER_OFF
            return n if n in (0, 1, 2) else LOCK_TRIGGER_OFF

        def layer(v: Any) -> int:
            if v is None:
                return DS_LAYER_OFF
            try:
                n = int(v)
            except (TypeError, ValueError):
                return DS_LAYER_OFF
            return n if 0 <= n <= 7 else DS_LAYER_OFF

        def kc(v: Any, default: int) -> int:
            if isinstance(v, int):
                return v & 0xFFFF
            if isinstance(v, str):
                try:
                    return parse_keycode(v)
                except ValueError:
                    return default
            return default

        raw_keys = d.get("drag_action_keys")
        keys = list(DEFAULT_DRAG_ACTION_KEYS)
        if isinstance(raw_keys, list):
            for i, v in enumerate(raw_keys[:4]):
                keys[i] = kc(v, keys[i])
        return cls(
            end_on_keypress=bool(d.get("end_on_keypress", False)),
            wiggle_toggle=bool(d.get("wiggle_toggle", False)),
            button_ends_gestures=bool(d.get("button_ends_gestures", False)),
            vertical_pct=max(VERTICAL_MIN, min(VERTICAL_MAX, int(d.get("vertical_pct", 100)))),
            accel_smooth_ms=max(0, min(ACCEL_SMOOTH_MAX_MS, int(d.get("accel_smooth_ms", 0)))),
            straighten_pct=max(0, min(100, int(d.get("straighten_pct", 0)))),
            caps_trigger=trig(d.get("caps_trigger", 0)),
            num_trigger=trig(d.get("num_trigger", 0)),
            scroll_trigger=trig(d.get("scroll_trigger", 0)),
            layer_a=layer(d.get("layer_a")),
            layer_b=layer(d.get("layer_b")),
            drag_action_keys=keys,
            drag_action_step=max(5, min(255, int(d.get("drag_action_step", 60)))),
            taskswitch_mods=(int(d.get("taskswitch_mods", MOD_LALT)) & 0xFF) or MOD_LALT,
            taskswitch_key=kc(d.get("taskswitch_key"), 0x002B) & 0xFF or 0x002B,
            taskswitch_hold_ms=max(0, min(2550, int(d.get("taskswitch_hold_ms", 1000)))),
            mode_idle_s=max(0, min(MODE_IDLE_MAX_S, int(d.get("mode_idle_s", MODE_IDLE_DEFAULT_S)))),
        )


@dataclass
class TapHoldSlot:
    """One tap/hold slot (firmware/common/pk_taphold.h). Keycode 0 = no action."""

    tap: int = 0
    hold: int = 0
    double_tap: int = 0
    tap_hold: int = 0
    term_ms: int = 0  # 0 = the firmware's default tapping term
    movement: bool = False  # hold = ball moved while held (hold action starts at once)

    @property
    def empty(self) -> bool:
        return not (self.tap or self.hold or self.double_tap or self.tap_hold)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "TapHoldSlot":
        out = cls()
        for k in ("tap", "hold", "double_tap", "tap_hold", "term_ms"):
            try:
                setattr(out, k, int(d.get(k, 0)) & 0xFFFF)
            except (TypeError, ValueError):
                pass
        out.term_ms = max(0, min(2550, out.term_ms))
        out.movement = bool(d.get("movement", False))
        return out


def _default_taphold() -> List[TapHoldSlot]:
    return [TapHoldSlot() for _ in range(TAPHOLD_SLOTS)]


@dataclass
class SysInfo:
    """Memory report of the custom firmware (VAL_SYSINFO)."""

    ram_total: int
    ram_static: int  # .data + .bss
    ram_free: int  # free core memory
    irq_stack_size: int
    irq_stack_free: int  # never touched since start
    main_stack_size: int
    main_stack_free: int
    uptime_ms: int
    settings_used: int
    settings_size: int


@dataclass
class MoreSettings:
    """Build option "More settings memory" (firmware pk_more.h)."""

    dragact2_keys: List[int] = field(default_factory=lambda: [0x00BD, 0x00BE, 0x00AC, 0x00AB])  # up, down, left, right
    dragact2_step: int = 60  # sensor counts per key
    dragact_pause_ms: int = 0  # after a key of the first / second set, in steps of 10, up to 2550
    dragact2_pause_ms: int = 0
    gesture_layers: List[int] = field(default_factory=list)  # 1-7: the ball makes gestures there

    def to_dict(self) -> Dict[str, Any]:
        return {
            "dragact2_keys": [format_keycode(k) for k in self.dragact2_keys],
            "dragact2_step": self.dragact2_step,
            "dragact_pause_ms": self.dragact_pause_ms,
            "dragact2_pause_ms": self.dragact2_pause_ms,
            "gesture_layers": sorted(self.gesture_layers),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "MoreSettings":
        new = cls()
        keys = d.get("dragact2_keys")
        if isinstance(keys, list) and len(keys) == 4:
            new.dragact2_keys = [parse_keycode(str(k)) for k in keys]
        new.dragact2_step = max(5, min(255, int(d.get("dragact2_step", 60))))
        new.dragact_pause_ms = max(0, min(2550, int(d.get("dragact_pause_ms", 0))))
        new.dragact2_pause_ms = max(0, min(2550, int(d.get("dragact2_pause_ms", 0))))
        layers = d.get("gesture_layers")
        if isinstance(layers, list):
            new.gesture_layers = sorted({n for n in layers if isinstance(n, int) and 1 <= n <= 7})
        return new


@dataclass
class LongFlicks:
    """A flick that goes further does something else (firmware pk_more.h, LiveTelemetry.has_long)."""

    on: bool = False
    limit: int = LONG_DEFAULT  # sensor counts from which a flick is long
    # per layer and direction; 0 = none, a long flick does the short action
    keys: List[List[int]] = field(default_factory=lambda: [[0] * 8 for _ in range(8)])

    def to_dict(self) -> Dict[str, Any]:
        return {"on": self.on, "limit": self.limit,
                "keys": {str(i): [format_keycode(k) for k in row] for i, row in enumerate(self.keys) if any(row)}}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "LongFlicks":
        new = cls(on=bool(d.get("on", False)), limit=max(LONG_MIN, min(LONG_MAX, int(d.get("limit", LONG_DEFAULT)))))
        rows = d.get("keys")
        for i, row in (rows.items() if isinstance(rows, dict) else ()):
            if str(i) in "01234567" and len(str(i)) == 1 and isinstance(row, list) and len(row) == 8:
                new.keys[int(i)] = [0 if k == 1 else k for k in (parse_keycode(str(x)) for x in row)]
        return new


Field = Tuple[str, str]  # (part of CustomFwConfig, its field; "" = the part as a whole)
# settings that came later than their part, with the capability that says they are there
LATER_SETTINGS: Dict[Field, str] = {
    ("gestures", "auto_off_s"): "has_layer_step",
    ("extras", "mode_idle_s"): "has_modes",
    ("extras", "button_ends_gestures"): "has_button_end",
    ("extras", "vertical_pct"): "has_pointer_extras",
    ("extras", "accel_smooth_ms"): "has_pointer_extras",
    ("leds", "fade"): "has_led_fade",
    **{("leds", f): "has_led_pulse" for f in
       ("pulse_style", "pulse_drag_scroll", "pulse_gesture", "pulse_layers", "pulse_sniper")},
    **{("leds", f): "has_led_ext" for f in
       ("pulse_speed", "idle_dim", "sniper_color", "sniper_hs", "caps_color", "caps_hs")},
    ("leds", "layer_fx"): "has_layer_fx",
    ("leds", "dir_colors"): "has_dirs",
}

# where they are in a file, if not under their own name
_IN_FILE: Dict[Field, Tuple[str, ...]] = {
    **{("leds", f"pulse_{x}"): ("leds", "pulse", x) for x in
       ("style", "drag_scroll", "gesture", "layers", "sniper", "speed")},
    ("leds", "sniper_color"): ("leds", "sniper", "on"), ("leds", "sniper_hs"): ("leds", "sniper", "color"),
    ("leds", "caps_color"): ("leds", "caps_lock", "on"), ("leds", "caps_hs"): ("leds", "caps_lock", "color"),
    ("leds", "layer_fx"): ("leds", "layer_effects"), ("leds", "dir_colors"): ("leds", "direction_colors"),
}


def _place_in_file(d: Dict[str, Any], setting: Field) -> Tuple[Dict[str, Any], str]:
    """The part of the file's settings that holds this one, and its name there."""
    *parts, name = _IN_FILE.get(setting, setting)
    for p in parts:
        d = d.get(p)
        if not isinstance(d, dict):
            return {}, name
    return d, name


def _missing(d: Dict[str, Any]) -> FrozenSet[Field]:
    return frozenset(f for f in LATER_SETTINGS for place, name in [_place_in_file(d, f)] if name not in place)


@dataclass
class CustomFwConfig:
    wheels: WheelSettings = field(default_factory=WheelSettings)
    gestures: GestureSettings = field(default_factory=GestureSettings)
    leds: LedSettings = field(default_factory=LedSettings)
    hardware: HardwareSettings = field(default_factory=HardwareSettings)
    extras: ExtrasSettings = field(default_factory=ExtrasSettings)
    taphold: List[TapHoldSlot] = field(default_factory=_default_taphold)
    # None: the firmware (or the file) doesn't have them, and writing leaves them alone
    more: Optional[MoreSettings] = None
    long: Optional[LongFlicks] = None
    midi: Optional[MidiControls] = None
    # Settings that the firmware (or the file) doesn't have: their values here mean nothing. Files
    # leave them out (to_file), and importing leaves the trackball's own alone (keep_unsaid).
    unsaid: FrozenSet[Field] = field(default_factory=frozenset, compare=False)

    def to_file(self) -> Dict[str, Any]:
        d = self.to_dict()
        for setting in self.unsaid:
            place, name = _place_in_file(d, setting)
            place.pop(name, None)
        return d

    def keep_unsaid(self, here: "CustomFwConfig") -> None:
        """Take what this one doesn't say from `here`, the settings that are about to be replaced."""
        for part, name in self.unsaid:
            setattr(getattr(self, part), name, copy.deepcopy(getattr(getattr(here, part), name)))
        self.unsaid = here.unsaid

    def to_dict(self) -> Dict[str, Any]:
        return {
            "wheels": self.wheels.to_dict(),
            "gestures": self.gestures.to_dict(),
            "leds": self.leds.to_dict(),
            "hardware": self.hardware.to_dict(),
            "extras": self.extras.to_dict(),
            "taphold": [s.to_dict() for s in self.taphold],
            **({"more": self.more.to_dict()} if self.more is not None else {}),
            **({"long": self.long.to_dict()} if self.long is not None else {}),
            **({"midi": self.midi.to_dict()} if self.midi is not None else {}),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "CustomFwConfig":
        return cls(
            wheels=WheelSettings.from_dict(d.get("wheels") or {}),
            gestures=GestureSettings.from_dict(d.get("gestures") or {}),
            leds=LedSettings.from_dict(d.get("leds") or {}),
            hardware=HardwareSettings.from_dict(d.get("hardware") or {}),
            extras=ExtrasSettings.from_dict(d.get("extras") or {}),
            taphold=(
                [TapHoldSlot.from_dict(x if isinstance(x, dict) else {}) for x in (d.get("taphold") or [])]
                + _default_taphold()
            )[:TAPHOLD_SLOTS],
            more=MoreSettings.from_dict(d["more"]) if isinstance(d.get("more"), dict) else None,
            long=LongFlicks.from_dict(d["long"]) if isinstance(d.get("long"), dict) else None,
            midi=MidiControls.from_dict(d["midi"]) if isinstance(d.get("midi"), dict) else None,
            unsaid=_missing(d),
        )


@dataclass(frozen=True)
class LiveTelemetry:
    protocol_version: int
    capabilities: int
    active_layer: int
    drag_scroll_active: bool
    sniper_active: bool
    gesture_active: bool
    left_handed: bool
    active_dpi_index: int
    current_cpi: int
    device_type: int = DEVICE_TYPE_APLUS
    dpi_min: int = 100
    dpi_max: int = 12000
    # build-time options (v2, VAL_INFO data[18..19]); None when the firmware doesn't report them
    build_flags: Optional[int] = None
    build_layer_count: Optional[int] = None
    # firmware manager recipe fingerprint (VAL_INFO data[20..23]); None = unknown / older firmware
    recipe_id: Optional[int] = None
    # second capability byte (data[24], CAP2_*; None = older firmware) and the state of the
    # on-device bootloader confirmation (data[25], BOOT_*)
    caps2: Optional[int] = None
    boot_state: int = 0
    # third capability byte (data[26], CAP3_*) and the build date "2026-12-25" (data[27..29])
    caps3: Optional[int] = None
    build_date: str = ""
    build_time: str = ""  # "23:43" on the building computer's clock; "" before 0.6
    caps5: int = 0  # CAP5_*, from VAL_CAPS

    @property
    def has_layer_fx(self) -> bool:
        """Each layer can have its own LED effect."""
        return bool(self.caps3 and self.caps3 & CAP3_LAYER_FX)

    @property
    def has_dirs(self) -> bool:
        """"Follows the ball" can show a colour for each direction."""
        return bool(self.caps3 and self.caps3 & CAP3_DIRS)

    @property
    def has_more(self) -> bool:
        """Built with "More settings memory": the second Drag action set, pauses, gesture layers."""
        return bool(self.caps3 and self.caps3 & CAP3_MORE)

    @property
    def has_modes(self) -> bool:
        """Drag Scroll, Drag Action and Zoom can be switched on and off (ball modes)."""
        return bool(self.caps3 and self.caps3 & CAP3_MODES)

    @property
    def has_long(self) -> bool:
        """Long flicks can have their own action."""
        return self.has_modes and self.has_more and self.has_layer_gestures

    @property
    def has_midi(self) -> bool:
        """Built with "MIDI controls"."""
        return bool(self.caps5 & CAP5_MIDI)

    @property
    def has_ball_knobs(self) -> bool:
        """A button can let the ball turn one MIDI control, or scroll, until it is pressed again."""
        return self.has_midi and bool(self.caps5 & CAP5_BALL_KNOBS)

    @property
    def has_knob_wheels(self) -> bool:
        """While the ball turns a knob, each wheel can turn another one."""
        return self.has_ball_knobs and bool(self.caps5 & CAP5_KNOB_WHEELS)

    @property
    def has_layer_step(self) -> bool:
        """Layer up / layer down, "Gestures on / off" ends at rest, layer keys on the wheels."""
        return bool(self.caps3 and self.caps3 & CAP3_LAYER_STEP)

    @property
    def has_button_end(self) -> bool:
        """Any trackball button can end "Gestures on / off" (a setting)."""
        return bool(self.build_flags and self.build_flags & CAP4_BUTTON_ENDS_GESTURES)

    @property
    def has_pointer_extras(self) -> bool:
        """Separate vertical speed, and averaging the speed for the acceleration."""
        return bool(self.build_flags and self.build_flags & CAP4_POINTER)

    @property
    def has_button_events(self) -> bool:
        """The guide hears which button was pressed (EVT_BUTTON), so it can show a text of the user's own."""
        return bool(self.build_flags and self.build_flags & CAP4_BUTTON_EVENTS)

    @property
    def has_terminal(self) -> bool:
        """The trackball can replace or hold back shortcuts while a terminal is in front (VAL_TERMINAL)."""
        return bool(self.build_flags and self.build_flags & CAP4_TERMINAL)

    @property
    def has_ball_keys(self) -> bool:
        """Gestures on/off, next flick is a gesture, zoom with the ball."""
        return bool(self.caps3 and self.caps3 & CAP3_BALL_KEYS)

    @property
    def has_led_ext(self) -> bool:
        """Sniper and Caps Lock colours, dimming when unused, pulse speed."""
        return bool(self.caps3 and self.caps3 & CAP3_LED_EXT)

    @property
    def boot_mode(self) -> str:
        """How this firmware enters the bootloader when asked: "jump" (at once: firmware
        from before the guard), "confirm" (after a 2 s hold on the trackball) or "off"."""
        if self.caps2 is None:
            return "jump"
        if not self.caps2 & CAP2_BOOT_JUMP:
            return "off"
        return "confirm" if self.caps2 & CAP2_BOOT_CONFIRM else "jump"

    @property
    def has_events(self) -> bool:
        """The firmware sends gesture events on request (VAL_EVENTS, for the on-screen guide)."""
        return bool(self.caps2 and self.caps2 & CAP2_EVENTS)

    @property
    def has_layer_gestures(self) -> bool:
        """Experimental build: the gestures come from 8 virtual button-map cells, per layer
        (devices.with_gesture_cells), not from the Gestures tab's table."""
        return bool(self.caps2 and self.caps2 & CAP2_LAYER_GESTURES)

    @property
    def has_led_pulse(self) -> bool:
        """The firmware can pulse the LED ring (breathing / laser flash, per state)."""
        return bool(self.caps2 and self.caps2 & CAP2_LED_PULSE)

    @property
    def has_led_fade(self) -> bool:
        """The firmware can fade the LED ring (the "Fade colour changes" option)."""
        return bool(self.caps2 and self.caps2 & CAP2_LED_FADE)

    @property
    def can_set_layer(self) -> bool:
        """The app can switch the trackball to a layer."""
        return bool(self.caps2 and self.caps2 & CAP2_SET_LAYER)

    def has(self, cap: int) -> bool:
        return bool(self.capabilities & cap)


@dataclass
class GestureEvent:
    """One event report from the firmware (EVT_GESTURE_*). `direction` is 0..7 (E first,
    clockwise on screen) or GESTURE_NONE."""

    kind: int
    seq: int
    threshold: int = 0
    flags: int = 0
    x: int = 0
    y: int = 0
    direction: int = GESTURE_NONE
    sent: bool = False
    layer: int = 0  # START: the active layer (older firmware sends 0); AUTO and LAYER too
    auto: int = 0  # AUTO: the ball makes gestures without a held button (AUTO_*)
    by_wheel: bool = False  # LAYER: turning a scroll wheel changed it
    is_long: bool = False  # MOVE: it would be the long action now; END: it was
    long_from: int = 0  # START, AUTO: a flick is long from here on; 0 = no long flicks
    long_dirs: FrozenSet[int] = frozenset()  # START, AUTO: the directions with a long action now
    ball: int = 0  # BALL_MODE: BALL_*
    idle_s: int = 0  # BALL_MODE: seconds at rest that end it, 0 = never
    knob: int = 0  # BALL_MODE with BALL_KNOB: which MIDI control it turns, from 0
    sideways: bool = False  # ... by rolling left and right
    stays: bool = False  # BALL_MODE: only its own button or leaving the layer ends it, not any button
    button: int = -1  # BUTTON: the matrix column; `layer` is the one its action is from
    what: int = BUTTON_PRESS  # BUTTON: which of its actions (BUTTON_*)
    place: int = 0  # HELD_BACK: which shortcut of the list


def is_event_report(report: bytes) -> bool:
    """True for a report the firmware sent on its own (never a reply to a command)."""
    return len(report) >= 4 and report[0] == EVT_MARKER and report[1] == PLOOPY_CUSTOM_CHANNEL


def _i16_be(hi: int, lo: int) -> int:
    v = _u16_be(hi, lo)
    return v - 0x10000 if v & 0x8000 else v


def _directions(mask: int) -> FrozenSet[int]:
    return frozenset(i for i in range(8) if mask >> i & 1)


def parse_event(report: bytes) -> Optional[GestureEvent]:
    """Decode an event report; None for anything else (or an unknown event type)."""
    if not is_event_report(report) or len(report) < 32:
        return None
    kind, seq = report[2], report[3]
    if kind == EVT_GESTURE_START:
        return GestureEvent(kind, seq, threshold=_u16_be(report[4], report[5]), flags=report[6],
                            layer=report[7], long_from=_u16_be(report[8], report[9]), long_dirs=_directions(report[10]))
    if kind == EVT_GESTURE_MOVE:
        return GestureEvent(kind, seq, x=_i16_be(report[4], report[5]), y=_i16_be(report[6], report[7]),
                            direction=report[8], is_long=bool(report[9]))
    if kind == EVT_GESTURE_END:
        return GestureEvent(kind, seq, direction=report[4], sent=bool(report[5]), is_long=bool(report[6]))
    if kind == EVT_GESTURE_AUTO:
        return GestureEvent(kind, seq, auto=report[4], flags=report[6], layer=report[7],
                            threshold=_u16_be(report[8], report[9]), long_from=_u16_be(report[10], report[11]),
                            long_dirs=_directions(report[12]))
    if kind == EVT_LAYER:
        return GestureEvent(kind, seq, layer=report[4], by_wheel=bool(report[5]))
    if kind == EVT_BALL_MODE:
        return GestureEvent(kind, seq, ball=report[4], idle_s=report[5], knob=report[6], sideways=bool(report[7]), stays=bool(report[8]))
    if kind == EVT_BUTTON:
        return GestureEvent(kind, seq, button=report[4], layer=report[5], what=report[6])
    if kind == EVT_HELD_BACK:
        return GestureEvent(kind, seq, place=report[4])
    return None


def wheel_turn(cfg: CustomFwConfig, layer: int, side: str, base: int) -> Tuple[int, int, int]:
    """What turning the "left" or "right" wheel does on `layer`: mode, cw, ccw. "Same as base" is
    looked up, and the keys are 0 unless the mode uses them, so that equal turning compares equal."""
    wl = cfg.wheels.layers[layer]
    if getattr(wl, f"{side}_mode") == WHEEL_MODE_INHERIT:
        wl = cfg.wheels.layers[base]
    mode = getattr(wl, f"{side}_mode")
    keys = mode == WHEEL_MODE_CUSTOM_KEYS
    return mode, getattr(wl, f"{side}_cw") if keys else 0, getattr(wl, f"{side}_ccw") if keys else 0


def turn_inherited(cfg: Optional[CustomFwConfig], layer: int, is_right_wheel: bool) -> bool:
    """Turning the wheel is "Inherit Base Layer" there, and `layer` isn't the base layer itself."""
    if cfg is None or layer == (1 if cfg.hardware.left_handed else 0):
        return False
    wl = cfg.wheels.layers[max(0, min(7, layer))]
    return (wl.right_mode if is_right_wheel else wl.left_mode) == WHEEL_MODE_INHERIT


def describe_wheel_turn(
    cfg: Optional[CustomFwConfig],
    layer: int,
    is_right_wheel: bool,
    layer_names: Optional[Dict[int, Dict[int, str]]] = None,
) -> Tuple[str, str]:
    """Return (short_canvas_label, detailed_summary) for Left or Right wheel turning on `layer`.
    layer_names: the user's action names per layer (layer → keycode → name)."""
    if cfg is None:
        # Stock Ploopy A+ firmware behavior
        if layer == 2:
            return (f"{CW} Volume", "System Volume Up / Down (stock Control Layer)")
        is_vert = is_right_wheel if layer == 1 else (not is_right_wheel)
        if is_vert:
            return (
                f"{CW} Vert Scrl",
                "Smooth Vertical Scroll (or Up/Down Arrows if toggled in Control Layer)",
            )
        return (
            f"{CW} Horiz Scrl",
            "Smooth Horizontal Scroll (or Left/Right Arrows if toggled in Control Layer)",
        )

    w = cfg.wheels
    idx = max(0, min(7, layer))
    wl = w.layers[idx]
    raw_mode = wl.right_mode if is_right_wheel else wl.left_mode
    cw = wl.right_cw if is_right_wheel else wl.left_cw
    ccw = wl.right_ccw if is_right_wheel else wl.left_ccw

    inherited = False
    eff_mode = raw_mode
    if eff_mode == WHEEL_MODE_INHERIT:
        base_idx = 1 if cfg.hardware.left_handed else 0
        base_wl = w.layers[base_idx]
        eff_mode = base_wl.right_mode if is_right_wheel else base_wl.left_mode
        cw = base_wl.right_cw if is_right_wheel else base_wl.left_cw
        ccw = base_wl.right_ccw if is_right_wheel else base_wl.left_ccw
        inherited = idx != base_idx
    names = (layer_names or {}).get(base_idx if inherited else idx)

    inv = w.invert_right if is_right_wheel else w.invert_left
    inv_str = ", inverted" if inv else ""
    inh_str = " [inherited]" if inherited else ""

    if eff_mode == WHEEL_MODE_VERT_SCROLL:
        return (f"{BOTH} Scroll ↕", f"Smooth Vertical Scroll (divisor {w.vert_speed_div}{inv_str}){inh_str}")
    if eff_mode == WHEEL_MODE_HORIZ_SCROLL:
        return (f"{BOTH} Scroll ↔", f"Smooth Horizontal Scroll (divisor {w.horiz_speed_div}{inv_str}){inh_str}")
    if eff_mode == WHEEL_MODE_VERT_ARROWS:
        return (f"{BOTH} ↑/↓ keys", f"Up / Down Arrow Keys (tick {w.keycode_tick_size}{inv_str}){inh_str}")
    if eff_mode == WHEEL_MODE_HORIZ_ARROWS:
        return (f"{BOTH} ←/→ keys", f"Left / Right Arrow Keys (tick {w.keycode_tick_size}{inv_str}){inh_str}")
    if eff_mode == WHEEL_MODE_VOLUME:
        return (f"{CW} Vol+ {CCW} Vol−", f"System Volume Up / Down (tick {w.volume_tick_size}{inv_str}){inh_str}")
    if eff_mode == WHEEL_MODE_CUSTOM_KEYS:
        def short(kc: int) -> str:
            return short_button_label(kc, names).replace("\n", " ") if kc else "—"
        a, b = midi_controls.control_of_key(cw), midi_controls.control_of_key(ccw)
        if a is not None and b is not None and a[0] == b[0] and a[1] != b[1]:  # a knob: one name for both ways
            turn = short(min(cw, ccw)).replace(f" {midi_controls.UP_SIGN}", "")
            wheel = f"{turn} {midi_controls.UP_SIGN}{midi_controls.DOWN_SIGN}"
        else:
            wheel = f"{CW} {short(cw)} {CCW} {short(ccw)}"
        return (
            wheel,
            f"CW: {describe_keycode(cw, names)} [{format_keycode(cw)}] • "
            f"CCW: {describe_keycode(ccw, names)} [{format_keycode(ccw)}]{inv_str}{inh_str}",
        )
    if eff_mode == WHEEL_MODE_DISABLED:
        return (f"{BOTH} off", f"Wheel turning disabled{inh_str}")
    return (f"{CW} Default", f"Default wheel scroll{inh_str}")


def _u16_be(hi: int, lo: int) -> int:
    return ((hi & 0xFF) << 8) | (lo & 0xFF)


def _put_u16_be(val: int) -> Tuple[int, int]:
    v = int(val) & 0xFFFF
    return ((v >> 8) & 0xFF, v & 0xFF)


class CustomChannelClient:
    """Reads/writes CustomFwConfig over a PloopyDevice supporting VIA Custom Channel 0x50."""

    def __init__(self, xfer_fn) -> None:
        """`xfer_fn(cmd, *args) -> bytes` sends a 32-byte VIA command and returns 32-byte reply."""
        self._xfer = xfer_fn
        self._device = getattr(xfer_fn, "__self__", None)
        # Set by probe_telemetry(); VAL_EXTRAS is only read/written when the firmware has it
        self.has_extras = False
        self.has_led_ext = self.has_layer_fx = self.has_dirs = self.has_more = self.has_long = False
        self.has_taphold = False
        self.has_sysinfo = False
        self.has_midi = False
        self.has_ball_knobs = False
        self.has_knob_wheels = False
        self._caps5: Optional[int] = None  # asked for once
        self._unsaid: FrozenSet[Field] = frozenset()  # what this firmware doesn't have

    # keys are what they mean on the computer's keyboard; the trackball holds what to press (key_layouts.py)
    def _key(self, hi: int, lo: int) -> int:
        return meant_code(_u16_be(hi, lo), getattr(self._device, "key_layout", US))

    def _put_key(self, code: int) -> Tuple[int, int]:
        return _put_u16_be(stored_code(code, getattr(self._device, "key_layout", US)))

    def probe_telemetry(self, strict: bool = False) -> Optional[LiveTelemetry]:
        """None: not Kloopy's firmware, or no answer. strict: no answer, also not to a second try, raises
        HidDeviceError, for where it would be taken for Ploopy's own firmware."""
        from .hid_device import DeviceRejected, HidDeviceError

        for left in (1, 0) if strict else (0,):
            try:
                resp = self._xfer(CMD_CUSTOM_GET_VALUE, PLOOPY_CUSTOM_CHANNEL, VAL_INFO)
                break
            except DeviceRejected:
                return None
            except HidDeviceError:
                if strict and not left:
                    raise
            except Exception:
                return None
        else:
            return None
        if len(resp) < 13 or resp[0] == 0xFF or bytes(resp[3:6]) != CUSTOM_MAGIC:
            return None
        if resp[6] not in SUPPORTED_PROTOCOL_VERSIONS:
            return None
        flags = resp[9]
        extra = {}
        if resp[6] >= 2 and len(resp) >= 18:
            extra = dict(
                device_type=resp[13],
                dpi_min=_u16_be(resp[14], resp[15]),
                dpi_max=_u16_be(resp[16], resp[17]),
            )
            if len(resp) >= 20 and resp[19]:
                extra.update(build_flags=resp[18], build_layer_count=resp[19])
            if len(resp) >= 24:
                rid = (resp[20] << 24) | (resp[21] << 16) | (resp[22] << 8) | resp[23]
                if rid:
                    extra.update(recipe_id=rid)
            if len(resp) >= 26 and resp[24] & CAP2_VALID:
                extra.update(caps2=resp[24], boot_state=resp[25])
            if len(resp) >= 30 and resp[26] & CAP3_VALID:
                extra.update(caps3=resp[26], build_date=f"20{resp[27]:02x}-{resp[28]:02x}-{resp[29]:02x}")
                if len(resp) >= 32 and resp[30] & 0x80:
                    extra.update(build_time=f"{resp[30] & 0x7F:02x}:{resp[31]:02x}")
        self.has_led_ext = bool(extra.get("caps3", 0) & CAP3_LED_EXT)
        self.has_layer_fx = bool(extra.get("caps3", 0) & CAP3_LAYER_FX)
        self.has_dirs = bool(extra.get("caps3", 0) & CAP3_DIRS)
        self.has_more = bool(extra.get("caps3", 0) & CAP3_MORE)
        self.has_extras = bool(resp[7] & CAP_EXTRAS)
        self.has_taphold = bool(resp[7] & CAP_TAPHOLD)
        self.has_sysinfo = bool(resp[7] & CAP_SYSINFO)
        if self.has_more and self._caps5 is None:  # what it can say needs that memory so far
            try:
                self._caps5 = self._xfer(CMD_CUSTOM_GET_VALUE, PLOOPY_CUSTOM_CHANNEL, VAL_CAPS)[3]
            except DeviceRejected:
                self._caps5 = 0
            except HidDeviceError:
                if strict:
                    raise
        tel = LiveTelemetry(
            caps5=self._caps5 or 0,
            protocol_version=resp[6],
            capabilities=resp[7],
            active_layer=resp[8],
            drag_scroll_active=bool(flags & 0x01),
            sniper_active=bool(flags & 0x02),
            gesture_active=bool(flags & 0x04),
            left_handed=bool(flags & 0x08),
            active_dpi_index=resp[10],
            current_cpi=_u16_be(resp[11], resp[12]),
            **extra,
        )
        self.has_long = tel.has_long
        self.has_midi = tel.has_midi
        self.has_ball_knobs = tel.has_ball_knobs
        self.has_knob_wheels = tel.has_knob_wheels
        self._unsaid = frozenset(f for f, has in LATER_SETTINGS.items() if not getattr(tel, has))
        return tel

    def request_events(self, lease_s: int) -> int:
        """Ask for gesture events for `lease_s` seconds (0 stops them); returns the lease the
        firmware granted. A *get* on purpose: a custom set would end an open bootloader
        confirmation. Renew well before the lease runs out."""
        lease = max(0, min(EVT_MAX_LEASE_S, int(lease_s)))
        resp = self._xfer(CMD_CUSTOM_GET_VALUE, PLOOPY_CUSTOM_CHANNEL, VAL_EVENTS, lease)
        return resp[3]

    def protect_terminal(self, lease_s: int, swaps: List[Tuple[int, int]], blocked: List[int]) -> int:
        """Replace or hold back these shortcuts for `lease_s` seconds (0 ends it); returns the lease granted. The
        codes as stored on the trackball. A *get* for the same reason as request_events."""
        if len(swaps) > TERMINAL_SWAPS or len(blocked) > TERMINAL_BLOCKS:
            raise ValueError("too many shortcuts")
        lease = max(0, min(TERMINAL_MAX_LEASE_S, int(lease_s)))
        codes = [c for pair in swaps for c in pair] + list(blocked)
        resp = self._xfer(CMD_CUSTOM_GET_VALUE, PLOOPY_CUSTOM_CHANNEL, VAL_TERMINAL, lease, len(swaps),
                          *(b for c in codes for b in (c >> 8 & 0xFF, c & 0xFF)))
        return resp[3]

    def read_all(self) -> CustomFwConfig:
        cfg = CustomFwConfig(
            wheels=self.read_wheels(),
            gestures=self.read_gestures(),
            leds=self.read_leds(),
            hardware=self.read_hardware(),
        )
        if self.has_extras:
            cfg.extras, angle = self.read_extras()
            cfg.hardware.sensor_angle_deg = angle
        if self.has_taphold:
            cfg.taphold = [self.read_taphold(i) for i in range(TAPHOLD_SLOTS)]
        if self.has_more:
            cfg.more = self.read_more()
        if self.has_long:
            cfg.long = self.read_long()
        if self.has_midi:
            cfg.midi = self.read_midi()
        cfg.unsaid = self._unsaid
        return cfg

    def write_all(self, cfg: CustomFwConfig, save: bool = True) -> None:
        self.write_wheels(cfg.wheels)
        self.write_gestures(cfg.gestures)
        self.write_leds(cfg.leds)
        self.write_hardware(cfg.hardware)
        if self.has_extras:
            # after hardware: carries the full-range angle that VAL_HARDWARE clamps
            self.write_extras(cfg.extras, cfg.hardware.sensor_angle_deg)
        if self.has_taphold:
            for i, slot in enumerate(cfg.taphold[:TAPHOLD_SLOTS]):
                self.write_taphold(i, slot)
        if self.has_more and cfg.more is not None:
            self.write_more(cfg.more)
        if self.has_long and cfg.long is not None:
            self.write_long(cfg.long)
        if self.has_midi and cfg.midi is not None:
            self.write_midi(cfg.midi)
        if save:
            self.commit_eeprom()

    # ---- Tap/hold slots and memory report ----

    def read_taphold(self, slot: int) -> TapHoldSlot:
        r = self._xfer(CMD_CUSTOM_GET_VALUE, PLOOPY_CUSTOM_CHANNEL, VAL_TAPHOLD, slot & 0xFF)
        return TapHoldSlot(
            tap=self._key(r[4], r[5]),
            hold=self._key(r[6], r[7]),
            double_tap=self._key(r[8], r[9]),
            tap_hold=self._key(r[10], r[11]),
            term_ms=r[12] * 10,
            movement=bool(r[13] & 0x01),
        )

    def write_taphold(self, slot: int, s: TapHoldSlot) -> None:
        self._xfer(
            CMD_CUSTOM_SET_VALUE,
            PLOOPY_CUSTOM_CHANNEL,
            VAL_TAPHOLD,
            slot & 0xFF,
            *self._put_key(s.tap),
            *self._put_key(s.hold),
            *self._put_key(s.double_tap),
            *self._put_key(s.tap_hold),
            max(0, min(255, (s.term_ms + 5) // 10)),
            0x01 if s.movement else 0,
        )

    def read_sysinfo(self) -> Optional[SysInfo]:
        if not self.has_sysinfo:
            return None
        r = self._xfer(CMD_CUSTOM_GET_VALUE, PLOOPY_CUSTOM_CHANNEL, VAL_SYSINFO)
        if r[0] == 0xFF:
            return None

        def u32(i: int) -> int:
            return (r[i] << 24) | (r[i + 1] << 16) | (r[i + 2] << 8) | r[i + 3]

        return SysInfo(
            ram_total=u32(3),
            ram_static=u32(7),
            ram_free=u32(11),
            irq_stack_size=_u16_be(r[15], r[16]),
            irq_stack_free=_u16_be(r[17], r[18]),
            main_stack_size=_u16_be(r[19], r[20]),
            main_stack_free=_u16_be(r[21], r[22]),
            uptime_ms=u32(23),
            settings_used=_u16_be(r[27], r[28]),
            settings_size=_u16_be(r[29], r[30]),
        )

    def set_runtime(self, target: int, action: int) -> None:
        """Switch live state (drag scroll / sniper) without touching saved settings."""
        self._xfer(CMD_CUSTOM_SET_VALUE, PLOOPY_CUSTOM_CHANNEL, VAL_RUNTIME, target & 0xFF, action & 0xFF)

    def withdraw_boot_request(self) -> None:
        """End the wait for the 2 s hold: the firmware stops waiting at any change (via_command_kb),
        so send one that is never stored."""
        self.set_runtime(RT_TARGET_SNIPER, RT_ACTION_OFF)

    def go_to_layer(self, layer: int) -> bool:
        """Switch the trackball to `layer`. Layer 0 also ends drag scroll and sniper, the way out
        of a layer without a way back. False: this firmware can't switch layers (drag scroll and
        sniper are off anyway)."""
        tel = self.probe_telemetry()
        if tel is None:
            return False
        if layer == 0 and tel.has(CAP_RUNTIME):
            self.set_runtime(RT_TARGET_DRAG_SCROLL, RT_ACTION_OFF)
            self.set_runtime(RT_TARGET_SNIPER, RT_ACTION_OFF)
        if not tel.can_set_layer:
            return False
        self.set_runtime(RT_TARGET_LAYER, layer)
        return True

    def set_learning(self, mode: int) -> bool:
        """The ball makes gestures until AUTO_OFF, any trackball button, or 3 minutes of rest:
        AUTO_LEARN or AUTO_PRACTICE. Only while somebody holds a VAL_EVENTS lease (the gesture
        guide). False: the firmware can't (too old, no lease, or gestures are switched off)."""
        from .hid_device import DeviceRejected  # it imports this module

        tel = self.probe_telemetry()
        if tel is None or not tel.has_ball_keys:
            return False
        try:
            self.set_runtime(RT_TARGET_GESTURES, mode)
        except DeviceRejected:
            return False
        return True

    def commit_eeprom(self) -> None:
        self._xfer(CMD_CUSTOM_SAVE, PLOOPY_CUSTOM_CHANNEL, SAVE_OP_COMMIT)

    def reload_eeprom(self) -> None:
        """Back to the stored settings; what was set but not committed is gone. Not for gestures per
        layer or the button map, which VIA stores at once."""
        self._xfer(CMD_CUSTOM_SAVE, PLOOPY_CUSTOM_CHANNEL, SAVE_OP_RELOAD)

    def reset_defaults(self) -> None:
        self._xfer(CMD_CUSTOM_SAVE, PLOOPY_CUSTOM_CHANNEL, SAVE_OP_RESET_DEFAULTS)

    # ---- Wheels ----

    def read_wheels(self) -> WheelSettings:
        r = self._xfer(CMD_CUSTOM_GET_VALUE, PLOOPY_CUSTOM_CHANNEL, VAL_WHEEL_GLOBAL)
        flags = r[11]
        layers: List[WheelLayerConfig] = []
        for idx in range(8):
            lr = self._xfer(CMD_CUSTOM_GET_VALUE, PLOOPY_CUSTOM_CHANNEL, VAL_WHEEL_LAYER, idx)
            layers.append(
                WheelLayerConfig(
                    left_mode=lr[4],
                    left_cw=self._key(lr[5], lr[6]),
                    left_ccw=self._key(lr[7], lr[8]),
                    right_mode=lr[9],
                    right_cw=self._key(lr[10], lr[11]),
                    right_ccw=self._key(lr[12], lr[13]),
                )
            )
        return WheelSettings(
            vert_speed_div=max(1, r[3]),
            horiz_speed_div=max(1, r[4]),
            keycode_tick_size=_u16_be(r[5], r[6]),
            volume_tick_size=_u16_be(r[7], r[8]),
            deadzone=_u16_be(r[9], r[10]),
            invert_left=bool(flags & 0x01),
            invert_right=bool(flags & 0x02),
            suppress_while_pressed=bool(flags & 0x04),
            hires_mode=(flags >> 3) & 0x03,
            layers=layers,
        )

    def write_wheels_global(self, w: WheelSettings) -> None:
        flags = (
            (0x01 if w.invert_left else 0)
            | (0x02 if w.invert_right else 0)
            | (0x04 if w.suppress_while_pressed else 0)
            | ((w.hires_mode & 0x03) << 3)
        )
        self._xfer(
            CMD_CUSTOM_SET_VALUE,
            PLOOPY_CUSTOM_CHANNEL,
            VAL_WHEEL_GLOBAL,
            max(1, min(32, w.vert_speed_div)),
            max(1, min(32, w.horiz_speed_div)),
            *_put_u16_be(w.keycode_tick_size),
            *_put_u16_be(w.volume_tick_size),
            *_put_u16_be(w.deadzone),
            flags,
        )

    def write_wheel_layer(self, layer: int, wl: WheelLayerConfig) -> None:
        self._xfer(
            CMD_CUSTOM_SET_VALUE,
            PLOOPY_CUSTOM_CHANNEL,
            VAL_WHEEL_LAYER,
            layer & 0x07,
            wl.left_mode & 0x07,
            *self._put_key(wl.left_cw),
            *self._put_key(wl.left_ccw),
            wl.right_mode & 0x07,
            *self._put_key(wl.right_cw),
            *self._put_key(wl.right_ccw),
        )

    def write_wheels(self, w: WheelSettings) -> None:
        self.write_wheels_global(w)
        for idx, wl in enumerate(w.layers[:8]):
            self.write_wheel_layer(idx, wl)

    # ---- Gestures ----

    def read_gestures(self) -> GestureSettings:
        r = self._xfer(CMD_CUSTOM_GET_VALUE, PLOOPY_CUSTOM_CHANNEL, VAL_GESTURES)
        flags = r[3]
        kcs = [self._key(r[5 + i * 2], r[6 + i * 2]) for i in range(8)]
        return GestureSettings(
            enabled=bool(flags & 0x01),
            blink_on_trigger=bool(flags & 0x02),
            four_way_only=bool(flags & 0x04),
            threshold=r[4],
            keycodes=kcs,
            auto_off_s={0: 3, 31: 0}.get(flags >> 3, flags >> 3),  # 0 = settings from before this one
        )

    def write_gestures(self, g: GestureSettings) -> None:
        flags = (
            (0x01 if g.enabled else 0)
            | (0x02 if g.blink_on_trigger else 0)
            | (0x04 if g.four_way_only else 0)
            | (max(1, min(30, g.auto_off_s)) if g.auto_off_s else 31) << 3
        )
        kc_bytes: List[int] = []
        for kc in g.keycodes[:8]:
            kc_bytes.extend(self._put_key(kc))
        self._xfer(
            CMD_CUSTOM_SET_VALUE,
            PLOOPY_CUSTOM_CHANNEL,
            VAL_GESTURES,
            flags,
            max(10, min(240, g.threshold)),
            *kc_bytes,
        )

    # ---- LEDs ----

    def read_leds(self) -> LedSettings:
        r = self._xfer(CMD_CUSTOM_GET_VALUE, PLOOPY_CUSTOM_CHANNEL, VAL_LEDS_LAYERS)
        flags = r[4]
        lhs = [(r[6 + i * 2], r[7 + i * 2]) for i in range(8)]
        leds = LedSettings(
            brightness=r[3],
            enabled=bool(flags & 0x01),
            blink_on_change=bool(flags & 0x02),
            show_drag_scroll_color=bool(flags & 0x04),
            fade=bool(flags & LED_FLAG_FADE),
            pulse_style=PULSE_STYLES[r[28] & 0x03] if (r[28] & 0x03) < 3 else "off",
            pulse_drag_scroll=bool(r[28] & PULSE_DRAG_SCROLL),
            pulse_gesture=bool(r[28] & PULSE_GESTURE),
            pulse_layers=bool(r[28] & PULSE_LAYERS),
            pulse_sniper=bool(r[28] & PULSE_SNIPER),
            idle_timeout_sec=r[5] * 10,
            layer_hs=lhs,
            gesture_hs=(r[22], r[23]),
            drag_scroll_hs=(r[24], r[25]),
            blink_hs=(r[26], r[27]),
        )
        if self.has_led_ext:
            e = self._xfer(CMD_CUSTOM_GET_VALUE, PLOOPY_CUSTOM_CHANNEL, VAL_LEDS_EXT)
            speed = (e[3] >> 3) & 0x03
            leds.pulse_speed = PULSE_SPEEDS[speed] if speed < 3 else "normal"
            leds.idle_dim = bool(e[3] & LED_EXT_DIM)
            leds.sniper_color, leds.sniper_hs = bool(e[3] & LED_EXT_SNIPER), (e[4], e[5])
            leds.caps_color, leds.caps_hs = bool(e[3] & LED_EXT_CAPS), (e[6], e[7])
            if self.has_layer_fx:
                leds.layer_fx = [LAYER_FX[b] if b < len(LAYER_FX) else "auto" for b in e[8:16]]
            if self.has_dirs:
                leds.dir_colors = [DIR_COLORS[n] for n in (e[16] & 15, e[16] >> 4, e[17] & 15, e[17] >> 4)]
        return leds

    def write_leds(self, l: LedSettings) -> None:
        flags = (
            (0x01 if l.enabled else 0)
            | (0x02 if l.blink_on_change else 0)
            | (0x04 if l.show_drag_scroll_color else 0)
            | (LED_FLAG_FADE if l.fade else 0)
        )
        hs_bytes: List[int] = []
        for h, s in l.layer_hs[:8]:
            hs_bytes.extend([h & 0xFF, s & 0xFF])
        self._xfer(
            CMD_CUSTOM_SET_VALUE,
            PLOOPY_CUSTOM_CHANNEL,
            VAL_LEDS_LAYERS,
            max(0, min(255, l.brightness)),
            flags,
            max(0, min(255, -(-l.idle_timeout_sec // 10))),  # rounded up: 0 is never
            *hs_bytes,
            l.gesture_hs[0] & 0xFF,
            l.gesture_hs[1] & 0xFF,
            l.drag_scroll_hs[0] & 0xFF,
            l.drag_scroll_hs[1] & 0xFF,
            l.blink_hs[0] & 0xFF,
            l.blink_hs[1] & 0xFF,
            pulse_byte(l),
        )
        if self.has_led_ext:
            speed = PULSE_SPEEDS.index(l.pulse_speed) if l.pulse_speed in PULSE_SPEEDS else 0
            fx = [LAYER_FX.index(x) if x in LAYER_FX else 0 for x in l.layer_fx[:8]] if self.has_layer_fx else []
            dirs: List[int] = []
            if fx and self.has_dirs:
                up, right, down, left = (DIR_COLORS.index(x) if x in DIR_COLORS else 0 for x in l.dir_colors[:4])
                dirs = [up | right << 4, down | left << 4]
            self._xfer(
                CMD_CUSTOM_SET_VALUE,
                PLOOPY_CUSTOM_CHANNEL,
                VAL_LEDS_EXT,
                LED_EXT_SET
                | (LED_EXT_SNIPER if l.sniper_color else 0)
                | (LED_EXT_DIM if l.idle_dim else 0)
                | (LED_EXT_CAPS if l.caps_color else 0)
                | (LED_EXT_LAYER_FX if fx else 0)
                | (LED_EXT_DIRS if dirs else 0)
                | (speed << 3),
                *l.sniper_hs,
                *l.caps_hs,
                *fx,
                *dirs,
            )

    # ---- Hardware & Sensor ----

    def read_hardware(self) -> HardwareSettings:
        r = self._xfer(CMD_CUSTOM_GET_VALUE, PLOOPY_CUSTOM_CHANNEL, VAL_HARDWARE)
        flags = r[3]
        dpis = [_u16_be(r[7 + i * 2], r[8 + i * 2]) for i in range(5)]
        angle_raw = r[19]
        angle_signed = angle_raw - 256 if angle_raw >= 128 else angle_raw
        return HardwareSettings(
            left_handed=bool(flags & 0x01),
            drag_scroll_toggle=bool(flags & 0x02),
            drag_scroll_invert_v=bool(flags & 0x04),
            drag_scroll_invert_h=bool(flags & 0x08),
            drag_scroll_vertical_only=bool(flags & 0x10),
            accel_enabled=bool(flags & 0x20),
            mirrored=bool(flags & 0x40),
            drag_scroll_div_v=max(1, r[4]) / 10.0,
            drag_scroll_div_h=max(1, r[5]) / 10.0,
            active_dpi_index=min(4, r[6]),
            dpi_presets=dpis,
            sniper_dpi=_u16_be(r[17], r[18]),
            sensor_angle_deg=angle_signed,
            accel_takeoff=max(1, r[20]) / 10.0,
            accel_growth=max(1, r[21]) / 100.0,
            accel_offset=max(1, r[22]) / 10.0,
            accel_limit=max(1, r[23]) / 100.0,
        )

    def write_hardware(self, hw: HardwareSettings) -> None:
        flags = (
            (0x01 if hw.left_handed else 0)
            | (0x02 if hw.drag_scroll_toggle else 0)
            | (0x04 if hw.drag_scroll_invert_v else 0)
            | (0x08 if hw.drag_scroll_invert_h else 0)
            | (0x10 if hw.drag_scroll_vertical_only else 0)
            | (0x20 if hw.accel_enabled else 0)
            | (0x40 if hw.mirrored else 0)
        )
        dpi_bytes: List[int] = []
        for d in hw.dpi_presets[:5]:
            dpi_bytes.extend(_put_u16_be(max(100, min(12000, d))))
        angle_byte = max(-128, min(127, hw.sensor_angle_deg)) & 0xFF
        self._xfer(
            CMD_CUSTOM_SET_VALUE,
            PLOOPY_CUSTOM_CHANNEL,
            VAL_HARDWARE,
            flags,
            max(1, min(200, int(round(hw.drag_scroll_div_v * 10)))),
            max(1, min(200, int(round(hw.drag_scroll_div_h * 10)))),
            max(0, min(4, hw.active_dpi_index)),
            *dpi_bytes,
            *_put_u16_be(max(100, min(4000, hw.sniper_dpi))),
            angle_byte,
            max(1, min(100, int(round(hw.accel_takeoff * 10)))),
            max(1, min(250, int(round(hw.accel_growth * 100)))),
            max(1, min(100, int(round(hw.accel_offset * 10)))),
            max(1, min(100, int(round(hw.accel_limit * 100)))),
        )

    # ---- Extras (protocol v2) ----

    def read_more(self) -> MoreSettings:
        r = self._xfer(CMD_CUSTOM_GET_VALUE, PLOOPY_CUSTOM_CHANNEL, VAL_MORE)
        return MoreSettings(
            dragact2_keys=[self._key(r[7 + i * 2], r[8 + i * 2]) for i in range(4)],
            dragact2_step=max(5, r[3]),
            dragact_pause_ms=r[4] * 10,
            dragact2_pause_ms=r[5] * 10,
            gesture_layers=[n for n in range(1, 8) if r[6] >> n & 1],
        )

    def write_more(self, m: MoreSettings) -> None:
        keys = [b for kc in (list(m.dragact2_keys) + [0] * 4)[:4] for b in self._put_key(kc)]
        self._xfer(
            CMD_CUSTOM_SET_VALUE, PLOOPY_CUSTOM_CHANNEL, VAL_MORE,
            max(5, min(255, m.dragact2_step)),
            max(0, min(255, m.dragact_pause_ms // 10)),
            max(0, min(255, m.dragact2_pause_ms // 10)),
            sum(1 << n for n in set(m.gesture_layers) if 1 <= n <= 7),
            *keys,
        )

    def read_long(self) -> LongFlicks:
        r = self._xfer(CMD_CUSTOM_GET_VALUE, PLOOPY_CUSTOM_CHANNEL, VAL_LONG, LONG_SETTINGS)
        keys = []
        for layer in range(8):
            row = self._xfer(CMD_CUSTOM_GET_VALUE, PLOOPY_CUSTOM_CHANNEL, VAL_LONG, layer)
            keys.append([self._key(row[4 + i * 2], row[5 + i * 2]) for i in range(8)])
        return LongFlicks(on=bool(r[4] & 1), limit=_u16_be(r[5], r[6]), keys=keys)

    def write_long(self, m: LongFlicks) -> None:
        self._xfer(CMD_CUSTOM_SET_VALUE, PLOOPY_CUSTOM_CHANNEL, VAL_LONG, LONG_SETTINGS, 1 if m.on else 0,
                   *_put_u16_be(max(LONG_MIN, min(LONG_MAX, m.limit))))
        for layer, row in enumerate(m.keys[:8]):
            self._xfer(CMD_CUSTOM_SET_VALUE, PLOOPY_CUSTOM_CHANNEL, VAL_LONG, layer,
                       *(b for kc in row[:8] for b in self._put_key(0 if kc == 1 else kc)))

    def read_midi(self) -> MidiControls:
        controls = MidiControls()
        for block in range(midi_controls.CONTROLS // midi_controls.PER_PACKET):
            r = self._xfer(CMD_CUSTOM_GET_VALUE, PLOOPY_CUSTOM_CHANNEL, VAL_MIDI, block)
            controls.take_packet(block, bytes(r[4:20]))
        if self.has_knob_wheels:
            r = self._xfer(CMD_CUSTOM_GET_VALUE, PLOOPY_CUSTOM_CHANNEL, VAL_MIDI, midi_controls.WHEELS)
            controls.wheels = KnobWheels.from_bytes(bytes(r[4:4 + midi_controls.CONTROLS]))
        return controls

    def write_midi(self, m: MidiControls) -> None:
        for block in range(midi_controls.CONTROLS // midi_controls.PER_PACKET):
            self._xfer(CMD_CUSTOM_SET_VALUE, PLOOPY_CUSTOM_CHANNEL, VAL_MIDI, block, *m.packet(block))
        if self.has_knob_wheels:  # after the controls: only a knob keeps them
            self._xfer(CMD_CUSTOM_SET_VALUE, PLOOPY_CUSTOM_CHANNEL, VAL_MIDI, midi_controls.WHEELS, *m.wheels.to_bytes())

    def test_midi(self, control: MidiControl, what: int) -> None:
        """Send it once (midi_controls.TEST_UP, _DOWN or _RELEASE); it needs not be stored."""
        self._xfer(CMD_CUSTOM_SET_VALUE, PLOOPY_CUSTOM_CHANNEL, VAL_MIDI, midi_controls.TEST, *control.to_bytes(), what)

    def read_extras(self) -> Tuple[ExtrasSettings, int]:
        """Returns (extras, full-range sensor angle in degrees)."""
        r = self._xfer(CMD_CUSTOM_GET_VALUE, PLOOPY_CUSTOM_CHANNEL, VAL_EXTRAS)
        lock = r[5]
        angle = _u16_be(r[21], r[22])
        if angle >= 0x8000:
            angle -= 0x10000
        extras = ExtrasSettings(
            end_on_keypress=bool(r[3] & 0x01),
            wiggle_toggle=bool(r[3] & 0x02),
            button_ends_gestures=bool(r[3] & 0x04),
            vertical_pct=r[24] if VERTICAL_MIN <= r[24] <= VERTICAL_MAX else 100,
            accel_smooth_ms=r[25] if r[25] <= ACCEL_SMOOTH_MAX_MS else 0,
            straighten_pct=min(100, r[4]),
            caps_trigger=lock & 0x03,
            num_trigger=(lock >> 2) & 0x03,
            scroll_trigger=(lock >> 4) & 0x03,
            layer_a=r[6] if r[6] <= 7 else DS_LAYER_OFF,
            layer_b=r[7] if r[7] <= 7 else DS_LAYER_OFF,
            drag_action_keys=[self._key(r[8 + i * 2], r[9 + i * 2]) for i in range(4)],
            drag_action_step=max(5, r[16]),
            taskswitch_mods=r[17] or MOD_LALT,
            taskswitch_key=self._key(r[18], r[19]) or 0x002B,
            taskswitch_hold_ms=r[20] * 10,
            mode_idle_s=0 if r[23] == _MODE_IDLE_NEVER else r[23] or MODE_IDLE_DEFAULT_S,
        )
        return extras, max(-180, min(180, angle))

    def write_extras(self, e: ExtrasSettings, sensor_angle_deg: int) -> None:
        lock = (e.caps_trigger & 0x03) | ((e.num_trigger & 0x03) << 2) | ((e.scroll_trigger & 0x03) << 4)
        key_bytes: List[int] = []
        for kc in e.drag_action_keys[:4]:
            key_bytes.extend(self._put_key(kc))
        self._xfer(
            CMD_CUSTOM_SET_VALUE,
            PLOOPY_CUSTOM_CHANNEL,
            VAL_EXTRAS,
            (0x01 if e.end_on_keypress else 0x00) | (0x02 if e.wiggle_toggle else 0x00)
            | (0x04 if e.button_ends_gestures else 0x00),
            max(0, min(100, e.straighten_pct)),
            lock,
            e.layer_a if 0 <= e.layer_a <= 7 else DS_LAYER_OFF,
            e.layer_b if 0 <= e.layer_b <= 7 else DS_LAYER_OFF,
            *key_bytes,
            max(5, min(255, e.drag_action_step)),
            (e.taskswitch_mods & 0xFF) or MOD_LALT,
            *self._put_key(e.taskswitch_key & 0xFF),
            max(0, min(255, e.taskswitch_hold_ms // 10)),
            *_put_u16_be(max(-180, min(180, sensor_angle_deg))),
            min(MODE_IDLE_MAX_S, e.mode_idle_s) if e.mode_idle_s > 0 else _MODE_IDLE_NEVER,
            max(VERTICAL_MIN, min(VERTICAL_MAX, e.vertical_pct)),
            max(0, min(ACCEL_SMOOTH_MAX_MS, e.accel_smooth_ms)),
        )
