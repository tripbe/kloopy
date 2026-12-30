"""On-screen gesture guide (``kloopy --hud``).

While the gesture button is held, a ring with the eight (or four) gesture actions appears at
the pointer; the direction the gesture would fire lights up as the ball rolls, and the one
that fired flashes before the ring fades. It runs on its own, without Kloopy's window: it
opens every connected trackball whose firmware sends gesture events (VAL_EVENTS, firmware
pk_events.h), renews the request every few seconds and reads the gesture actions from the
trackball, so the labels follow what Kloopy writes.

Where the window can go depends on the desktop (platform_support.hud_window_mode): on KDE
Wayland it is a layer-shell surface (on top, never takes the keyboard focus; a normal window
would steal it and the gesture's shortcut would go to the guide) and KWin tells it where the
pointer is; on X11, Windows and macOS a frameless always-on-top window at QCursor.pos().
Settings (hud.json in Kloopy's settings folder) are read again when the file changes.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
import json
import logging
import functools
import math
import os
import re
import threading
import time
from pathlib import Path
import tempfile
import sys
from typing import Callable, Dict, List, Optional, Tuple

from PyQt6.QtCore import (
    QEasingCurve,
    QFileSystemWatcher,
    QMargins,
    QObject,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSize,
    QThread,
    QTimer,
    QVariantAnimation,
    Qt,
    pyqtSignal,
    pyqtSlot,
)
from PyQt6.QtGui import QAction, QColor, QCursor, QFont, QFontMetricsF, QGuiApplication, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QWidget

from . import platform_support, ring_themes
from .platform_support import make_private
from .custom_channel import (
    CAP_LEDS,
    CAP_WHEELS,
    AUTO_LEARN,
    AUTO_OFF,
    AUTO_PRACTICE,
    EVT_GESTURE_AUTO,
    EVT_GESTURE_END,
    EVT_GESTURE_MOVE,
    EVT_GESTURE_START,
    EVT_BALL_MODE,
    EVT_LAYER,
    GESTURE_NONE,
    CustomChannelClient,
    GestureEvent,
    parse_event,
)
from .devices import GESTURE_ARROWS, key_in_effect, layer_gesture_codes, names_in_effect
from .keycodes import QK_MACRO, QK_TO, action_label, set_action_names

log = logging.getLogger("kloopy.hud")
_SIGNS_LOCK = threading.RLock()  # keycodes' key signs are one setting per process (DeviceLink.key_signs)

LEASE_S = 10        # requested event lease; renewed every RENEW_MS
RENEW_MS = 4000
LABELS_MAX_AGE_S = 2.0  # reader threads re-read the labels at a gesture's start when older
NOTHING_FOUND_MS = 6000  # after start: one notice when no trackball sends gesture events
POLL_MS = 8         # event polling (non-blocking reads) during a gesture
IDLE_POLL_MS = 50   # ... and while waiting for one (8 ms all the time cost ~4.5 % of a laptop core)
SCAN_MS = 5000      # look for (re)connected trackballs
FLASH_MS = 450      # the fired direction stays lit this long
FADE_MS = 160
PAUSE_S = 10         # a "pause" from Kloopy's training keeps the guide quiet this long
BALL_MODE_NAMES = {1: "Drag Scroll", 2: "Drag action", 3: "Drag action 2", 4: "Zoom", 5: "Zoom"}
BALL_MODE_MARKS = {1: "S", 2: "D", 3: "D", 4: "Z", 5: "Z"}  # on the tray icon
BALL_MESSAGE_MS = 1600   # "Drag Scroll on: any button ends it"
HELD_IDLE_MS = 2000  # a ring held open turns faint after this long without movement
HELD_FAINT = 0.25    # ... to this share of its opacity
LEARN_HINTS = {      # the line in a ring held open for learning (the pointer stands still)
    AUTO_LEARN: ("Learning: press any trackball button to stop",),
    AUTO_PRACTICE: ("Learning: press any trackball button to stop", "Practice: nothing is carried out"),
}
SETTINGS_FILE = "hud.json"


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------


RING_OFFSETS = ("center", "above", "below", "left", "right")
STYLES = ("disc", "pie", "labels", "minimal")
THEMES = ("dark", "desktop", "light", "contrast", "layer", "custom")
THEME_FILE_FALLBACK = "dark"  # shown for a theme file that is gone or damaged


LAYER_MESSAGES = ("off", "wheel", "all")
# the action's full name in the middle of the ring: never (the layer stays), once the gesture
# would fire, or already (fainter) while the ball rolls towards a direction
CENTRE_NAMES = ("off", "fires", "towards")
LONG_BANDS = ("always", "near")  # the long flicks' ring: always, or a field once the short flick is reached
NEAR_FADE_MS = 120
ICON_MODES = ("names", "both", "icons")  # what a box shows: the name, an icon and the name, the icon
TOWARDS_FROM = 0.25      # of the flick distance: below it nothing is announced (no flicker)
TOWARDS_HYSTERESIS = 6.0  # degrees past a slice's border before the announced one changes
TOWARDS_FAINT = 0.7      # opacity of what is only announced (0.5 was too weak on light themes)
COPIED_MESSAGES = ("off", "trackball", "all")  # "Copied": never, after a copy with the trackball, after every copy


# what a trackball can have its own value for (hud.json "trackballs": {serial: {key: value}});
# everything else (the look, the tray, pausing, the log) is the same for all trackballs
PER_TRACKBALL_KEYS = ("trackball_on", "delay_ms", "size", "position", "offset", "buttons",
                      "action_message", "action_message_ms", "layer_message", "layer_message_ms",
                      "learn_carry_out")


@dataclass
class HudSettings:
    enabled: bool = True
    delay_ms: int = 250        # hold this long before the ring appears (quick gestures: none)
    size: int = 360            # ring diameter in logical pixels
    position: str = "pointer"  # "pointer" or "center"
    opacity: float = 1.0       # 0.3–1.0, the ring at full fade-in
    show_icon: bool = True     # tray / menu-bar icon (Pause, Settings, Quit) where there's a tray
    buttons: str = "off"       # panel beside the ring: "off", "gestures" (a list) or "picture"
    debug: bool = False        # write hud.log in Kloopy's settings folder (otherwise warnings only)
    style: str = "disc"        # "disc" (behind the labels), "pie" (slices), "labels" (only) or "minimal"
    centre_name: str = "towards"  # the action's name in the middle: CENTRE_NAMES
    long_band: str = "always"  # LONG_BANDS: when the long flicks' ring shows
    icons: str = "names"       # ICON_MODES; an action without an icon shows its name
    layer_border: bool = True  # the ring's edge in the layer's colour (A+ LED colour, else Kloopy's)
    show_keys: bool = True     # the shortcut keys under each action's name
    text_size: int = 100       # labels' text size in percent (80-150)
    offset: str = "center"     # the ring relative to the pointer: center/above/below/left/right
    tray_layer: bool = True    # the tray icon shows the active layer ("L1" in its colour)
    theme: str = "dark"        # one of THEMES
    color_back: str = "#16181c"    # the three colours of the theme "custom"
    color_text: str = "#ebebf0"
    color_accent: str = "#3daee9"
    learn_carry_out: bool = True   # "Learn gestures" carries the actions out (else only shows them)
    action_message: bool = False   # after a quick gesture (ring not shown): "→ Next Desktop" briefly
    action_message_ms: int = 800   # ... for this long (300-3000)
    layer_message: str = "wheel"   # the new layer's name briefly: "off", "wheel" (a wheel switched) or "all"
    layer_message_ms: int = 800    # ... for this long (300-3000)
    copied_message: str = "trackball"  # "Copied" after the clipboard changed: COPIED_MESSAGES
    copied_message_ms: int = 800   # ... for this long (300-3000)
    trackball_on: bool = True      # per trackball only: the guide for this trackball (off: ignored)
    trackballs: Dict[str, Dict[str, object]] = field(default_factory=dict)  # serial → what differs

    @classmethod
    def from_dict(cls, d: dict) -> "HudSettings":
        s = cls()
        if isinstance(d.get("enabled"), bool):
            s.enabled = d["enabled"]
        if isinstance(d.get("show_icon"), bool):
            s.show_icon = d["show_icon"]
        if d.get("buttons") in ("off", "gestures", "picture"):
            s.buttons = d["buttons"]
        if isinstance(d.get("debug"), bool):
            s.debug = d["debug"]
        for key in ("layer_border", "show_keys", "tray_layer", "learn_carry_out", "action_message",
                    "trackball_on"):
            if isinstance(d.get(key), bool):
                setattr(s, key, d[key])
        if d.get("style") in STYLES:
            s.style = d["style"]
        if d.get("centre_name") in CENTRE_NAMES:
            s.centre_name = d["centre_name"]
        if d.get("long_band") in LONG_BANDS:
            s.long_band = d["long_band"]
        if d.get("icons") in ICON_MODES:
            s.icons = d["icons"]
        if d.get("theme") in THEMES:
            s.theme = d["theme"]
        # a theme file: "theme_file" next to "theme": "dark", which a Kloopy without theme
        # files reads (and keeps); if that one chose another theme since, its choice counts
        own = d.get("theme_file")
        if isinstance(own, str) and ring_themes.theme_path(own) is not None and d.get("theme") == THEME_FILE_FALLBACK:
            s.theme = ring_themes.THEME_KEY_PREFIX + own
        for key in ("color_back", "color_text", "color_accent"):
            if isinstance(d.get(key), str) and re.fullmatch(r"#[0-9a-fA-F]{6}", d[key]):
                setattr(s, key, d[key])
        if d.get("offset") in RING_OFFSETS:
            s.offset = d["offset"]
        try:
            s.text_size = max(80, min(150, int(d.get("text_size", s.text_size))))
        except (TypeError, ValueError, OverflowError):  # 1e999 in the file is infinity
            pass
        try:
            s.delay_ms = max(0, min(2000, int(d.get("delay_ms", s.delay_ms))))
            s.size = max(200, min(800, int(d.get("size", s.size))))
            s.opacity = max(0.3, min(1.0, float(d.get("opacity", s.opacity))))
        except (TypeError, ValueError, OverflowError):  # 1e999 in the file is infinity
            pass
        try:
            s.action_message_ms = max(300, min(3000, int(d.get("action_message_ms", s.action_message_ms))))
        except (TypeError, ValueError, OverflowError):  # 1e999 in the file is infinity
            pass
        try:
            s.layer_message_ms = max(300, min(3000, int(d.get("layer_message_ms", s.layer_message_ms))))
        except (TypeError, ValueError, OverflowError):  # 1e999 in the file is infinity
            pass
        try:
            s.copied_message_ms = max(300, min(3000, int(d.get("copied_message_ms", s.copied_message_ms))))
        except (TypeError, ValueError, OverflowError):  # 1e999 in the file is infinity
            pass
        if d.get("copied_message") in COPIED_MESSAGES:
            s.copied_message = d["copied_message"]
        if d.get("layer_message") in LAYER_MESSAGES:
            s.layer_message = d["layer_message"]
        if d.get("position") in ("pointer", "center"):
            s.position = d["position"]
        if isinstance(d.get("trackballs"), dict):
            s.trackballs = {serial: own for serial, raw in d["trackballs"].items()
                            if isinstance(serial, str) and serial and isinstance(raw, dict)
                            and (own := _valid_own(raw))}
        return s

    def for_trackball(self, serial: str) -> "HudSettings":
        """The settings for one trackball: these, with what it has of its own on top. Without
        a serial number, or with nothing of its own, these."""
        own = self.trackballs.get(serial) if serial else None
        return replace(self, **own) if own else self


def _valid_own(raw: dict) -> Dict[str, object]:
    """A trackball's own values from hud.json: only per-trackball keys, each valid as it is
    (an invalid or out-of-range one is left out, so the value for all counts)."""
    own = {}
    for key in PER_TRACKBALL_KEYS:
        if key in raw:
            value = getattr(HudSettings.from_dict({key: raw[key]}), key)
            if value == raw[key] and type(value) is type(raw[key]):
                own[key] = value
    return own


def settings_path() -> Path:
    from .profiles import default_config_dir

    return default_config_dir() / SETTINGS_FILE


def load_settings(path: Optional[Path] = None) -> HudSettings:
    path = path or settings_path()
    try:
        return HudSettings.from_dict(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError, AttributeError):
        return HudSettings()


def save_settings(settings: HudSettings, path: Optional[Path] = None) -> None:
    path = path or settings_path()
    make_private(path.parent)
    data = asdict(settings)
    theme = str(data.get("theme", ""))
    if theme.startswith(ring_themes.THEME_KEY_PREFIX):  # see from_dict
        data["theme"], data["theme_file"] = THEME_FILE_FALLBACK, theme[len(ring_themes.THEME_KEY_PREFIX):]
    else:
        data["theme_file"] = ""
    try:  # keys this version doesn't know (a later one's) stay as they were
        old = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(old, dict):
            data = {**{k: v for k, v in old.items() if k not in data}, **data}
    except (OSError, ValueError):
        pass
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


# ---------------------------------------------------------------------------
# Theme
# ---------------------------------------------------------------------------


def _mix(a: QColor, b: QColor, share: float) -> QColor:
    """Colour a with `share` (0-1) of b in it."""
    return QColor(*(round(x + (y - x) * share) for x, y in zip(a.getRgb()[:3], b.getRgb()[:3])))


def _luminance(c: QColor) -> float:
    def linear(v: float) -> float:
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    return 0.2126 * linear(c.redF()) + 0.7152 * linear(c.greenF()) + 0.0722 * linear(c.blueF())


def contrast(a: QColor, b: QColor) -> float:
    """The contrast ratio of two colours, 1 (none) to 21 (black on white)."""
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


@dataclass(frozen=True)
class RingTheme:
    """The guide's colours; everything it draws is made from these."""

    back: QColor
    text: QColor
    accent: QColor
    alpha: int = 205                # how solid the disc and the panels are
    edge: Optional[QColor] = None   # a line around everything (high contrast)
    # what a theme file may set besides; None: worked out from the three as always
    box: Optional[QColor] = None       # the boxes and slices
    box_alpha: Optional[int] = None    # ... how solid (0-255)
    line: Optional[QColor] = None      # the ball's line and dot
    lit_text: Optional[QColor] = None  # the text on the lit box or slice
    corner: Optional[float] = None     # the boxes' corner radius, share of their height
    line_width: Optional[float] = None  # the ball's line
    edge_width: Optional[float] = None  # every edge line; 0: none
    font: str = ""                     # a font family; "" or not installed: the system's

    def box_fill(self, default: QColor) -> QColor:
        """The fill of a box or slice that isn't lit: the theme's box colour, else `default`;
        "Boxes solid" also without a box colour (then in the background colour)."""
        if self.box is None:
            if self.box_alpha is None:
                return default
            c = QColor(self.back)
        else:
            c = QColor(self.box)
        c.setAlpha(255 if self.box_alpha is None else self.box_alpha)
        return c

    def pen(self, color: Optional[QColor], width: float) -> QPen:
        """An edge line in `color`, the theme's edge width instead of `width` if it has one;
        no line without a colour or with width 0."""
        if self.edge_width is not None:
            width = self.edge_width
        if color is None or width <= 0:
            return QPen(Qt.PenStyle.NoPen)
        return QPen(color, width)

    def edge_pen(self, fallback: Optional[QColor], width: float) -> QPen:
        """The edge line: the theme's edge colour, else `fallback` (None: no line)."""
        return self.pen(self.edge or fallback, width)

    def rounded(self, height: float, share: float) -> float:
        """A box's corner radius: the theme's share of its height, else `share`."""
        return height * (share if self.corner is None else self.corner)

    @property
    def line_color(self) -> QColor:
        return self.line if self.line is not None else self.accent

    PANEL_FLOOR = 205  # what sits on the desktop itself: as solid as "dark" at least

    def fill(self, more: int = 0) -> QColor:
        """The background colour for boxes, slices and the long ring. On a see-through disc they
        have the desktop behind them, so they are as solid as the panel ("Boxes solid" can make
        them lighter, down to 30 %)."""
        c = QColor(self.back)
        c.setAlpha(min(255, (self.PANEL_FLOOR if self.see_through else self.alpha) + more))
        return c

    def disc_fill(self, more: int = 0) -> QColor:
        """The disc itself and the pie's middle: exactly as solid as the theme says (0: none)."""
        c = QColor(self.back)
        c.setAlpha(0 if self.alpha <= 0 else min(255, self.alpha + more))
        return c

    def panel_fill(self, more: int = 0) -> QColor:
        """The button panel and messages, which have no disc behind them."""
        c = QColor(self.back)
        c.setAlpha(min(255, max(self.alpha, self.PANEL_FLOOR) + more))
        return c

    @property
    def see_through(self) -> bool:
        """The disc is under half solid: boxes on it need a fill of their own."""
        return self.alpha < 128

    def faded(self, alpha: int) -> QColor:
        c = QColor(self.text)
        c.setAlpha(alpha)
        return c

    @property
    def soft(self) -> QColor:
        return _mix(self.text, self.back, 0.15)

    @property
    def faint(self) -> QColor:
        return _mix(self.text, self.back, 0.4)

    @property
    def on_accent(self) -> QColor:
        if self.lit_text is not None:
            return self.lit_text
        return QColor("black") if _luminance(self.accent) > 0.42 else QColor("white")

    def readable(self, color: QColor) -> QColor:
        """A layer's colour as text on this background: nearer to the text colour if too close."""
        c = QColor(color)
        for _ in range(8):
            if contrast(c, self.back) >= 2.2:
                break
            c = _mix(c, self.text, 0.2)
        return c


@functools.lru_cache(maxsize=64)
def font_installed(family: str) -> bool:
    """Whether a font family is installed (else the system's font is used)."""
    from PyQt6.QtGui import QFontDatabase

    wanted = family.strip().casefold()
    return any(f.casefold() == wanted for f in QFontDatabase.families())


def ring_theme(settings: "HudSettings", palette, layer_color: Optional[QColor] = None) -> RingTheme:
    """The colours for the chosen theme. palette: the desktop's (its highlight colour, and
    whether it is light or dark)."""
    accent = palette.highlight().color()
    dark = RingTheme(QColor(22, 24, 28), QColor(235, 235, 240), accent)
    light = RingTheme(QColor(250, 251, 253), QColor(27, 31, 38), accent, alpha=228)
    if settings.theme == "light":
        return light
    if settings.theme == "desktop":
        return dark if palette.window().color().lightness() < 128 else light
    if settings.theme == "contrast":
        return RingTheme(QColor("black"), QColor("white"), QColor("#ffd400"), alpha=255, edge=QColor("white"))
    if settings.theme == "layer" and layer_color is not None:
        return replace(dark, accent=layer_color)
    if settings.theme == "custom":
        return RingTheme(QColor(settings.color_back), QColor(settings.color_text),
                         QColor(settings.color_accent), alpha=228)
    if settings.theme.startswith(ring_themes.THEME_KEY_PREFIX):
        theme = ring_themes.load(settings.theme[len(ring_themes.THEME_KEY_PREFIX):])
        if theme is not None:
            return theme_from_file(theme)
    return dark


def theme_from_file(theme: "ring_themes.ThemeFile") -> RingTheme:
    """A theme file's RingTheme: what the file leaves out is worked out from back, text and
    accent as for the built-in themes."""
    c, n = theme.colors, theme.numbers

    def color(key: str) -> Optional[QColor]:
        return QColor(c[key]) if key in c else None

    def share(key: str) -> Optional[int]:
        return round(n[key] * 2.55) if key in n else None

    return RingTheme(
        QColor(c["back"]), QColor(c["text"]), QColor(c["accent"]),
        alpha=share("back_alpha") if "back_alpha" in n else 228,
        edge=color("edge"), box=color("box"), box_alpha=share("box_alpha"),
        line=color("line"), lit_text=color("lit_text"),
        corner=n["corner"] / 100 if "corner" in n else None,
        line_width=n.get("line_width"), edge_width=n.get("edge_width"), font=theme.font)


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
        changed = self.renew_lease()
        self.refresh_labels()
        return changed

    def renew_lease(self) -> bool:
        """Renew the event lease and read the active layer (one more exchange). True when the
        layer changed since the last look (for the tray)."""
        self.client.request_events(LEASE_S)
        tel = self.client.probe_telemetry()
        if tel is None or tel.active_layer == self.active_layer:
            return False
        self.active_layer = tel.active_layer
        return True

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

        @contextmanager
        def signs():
            with _SIGNS_LOCK, signs_of(getattr(self.device, "key_layout", None) or "us"):
                yield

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

        from .canvas import LAYER_RING_COLORS, TrackballCanvas
        from .custom_channel import describe_wheel_turn

        from .devices import MODELS_BY_ID

        # the real buttons only: the gesture cells of the gestures-per-layer firmware are on
        # the ring already, so the picture leaves them out (the plain model draws no cells)
        model = MODELS_BY_ID.get(self.device.model.model_id, self.device.model)
        c = getattr(self, "_canvas", None)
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
        from PyQt6.QtGui import QPixmap, QRegion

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
            if not self.keep_lease:  # another program (Kloopy's training) may be using it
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

    def __init__(self, link: "DeviceLink") -> None:
        super().__init__()
        self.link = link
        self._stop = False
        self._wake_r = self._wake_w = None
        if getattr(link.device, "can_wake", False):
            self._wake_r, self._wake_w = os.pipe()

    def request_stop(self) -> None:
        self._stop = True
        if self._wake_w is not None:
            try:
                os.write(self._wake_w, b"x")
            except OSError:
                pass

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
                r = dev.wait_event(max(0.0, next_renew - time.monotonic()), self._wake_r)
                if self._stop:
                    break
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


def _open_real_devices(known: Dict[str, Optional[DeviceLink]]) -> List[DeviceLink]:
    """Open connected trackballs that aren't linked yet (known: path -> link, or None for
    one whose firmware has no events)."""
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
            if link.start():
                log.info("Gesture guide: %s", link.log_name())
                links.append(link)
            else:
                log.info("%s: firmware without gesture events", link.log_name())
                known[d.path] = None  # don't ask again for a while, or until it is replugged
                _NO_EVENTS[d.path] = (getattr(d, "serial", "") or "", time.monotonic())
                dev.close()
        except (HidDeviceError, OSError) as exc:
            log.info("%s: %s", _only_model(d.model.short_name), exc)
            dev.close()
    return links


# ---------------------------------------------------------------------------
# Pointer position
# ---------------------------------------------------------------------------


class QtCursor:
    """X11, Windows, macOS: Qt knows where the pointer is."""

    def request(self, callback: Callable[[Optional[QPoint]], None]) -> None:
        callback(QCursor.pos())


class _CursorReceiver(QObject):
    """The D-Bus object the KWin script calls."""

    def __init__(self, owner: "KWinCursor") -> None:
        super().__init__(owner)
        self._owner = owner

    @pyqtSlot(int, int)
    def cursor(self, x: int, y: int) -> None:
        self._owner.deliver(QPoint(x, y))


class KWinCursor(QObject):
    """KDE Wayland: Qt can't see the pointer outside its own windows. A small KWin script,
    loaded once when the guide starts and kept until it quits, registers a global shortcut
    (no key) whose action sends workspace.cursorPos to this process over D-Bus. Each gesture
    triggers that shortcut through kglobalaccel: no script is loaded or unloaded per gesture
    (Kando saw rare desktop crashes from that pattern). If an answer doesn't come (KWin
    restarted), the script is loaded again for the next request."""

    PLUGIN = "kloopy-hud-cursor"
    SHORTCUT = "Kloopy gesture guide: pointer position"

    def __init__(self) -> None:
        super().__init__()
        from PyQt6.QtDBus import QDBusConnection, QDBusInterface

        self._callback: Optional[Callable[[Optional[QPoint]], None]] = None
        self._bus = QDBusConnection.sessionBus()
        self.service = f"org.kloopy.Hud.p{os.getpid()}"
        self._receiver = _CursorReceiver(self)
        self.ok = self._bus.registerService(self.service) and self._bus.registerObject(
            "/cursor", "org.kloopy.Hud", self._receiver, QDBusConnection.RegisterOption.ExportAllSlots
        )
        self._kwin = QDBusInterface("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", self._bus)
        self._accel = QDBusInterface("org.kde.kglobalaccel", "/component/kwin",
                                     "org.kde.kglobalaccel.Component", self._bus)
        self._script: Optional[Path] = None
        try:
            self._script = self._write_script(self.service)
        except OSError as exc:  # the guide then asks Qt, which knows less
            log.warning("The script for the pointer position can't be written: %s", exc)
            self.ok = False
        self._loaded = False
        self.map_point: Optional[Callable[[QPoint], QPoint]] = None  # xwayland: into Qt's coordinates
        self._timeout = QTimer(self)
        self._timeout.setSingleShot(True)
        self._timeout.setInterval(300)
        self._timeout.timeout.connect(self._no_answer)
        if self.ok:
            self._load()

    @classmethod
    def _write_script(cls, service: str) -> Path:
        """KWin runs this file, so nobody else may change it or choose where it is written."""
        folder = platform_support.private_run_dir()
        script = folder / "hud_cursor.js"
        fd, tmp = tempfile.mkstemp(dir=folder, prefix="hud_cursor-")  # a new file, 0600
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(f'registerShortcut("{cls.SHORTCUT}", "{cls.SHORTCUT}", "", function () {{\n'
                        f'    callDBus("{service}", "/cursor", "org.kloopy.Hud", "cursor", '
                        "workspace.cursorPos.x, workspace.cursorPos.y);\n});\n")
            os.replace(tmp, script)  # a link in its place is replaced, not followed
        except OSError:
            Path(tmp).unlink(missing_ok=True)
            raise
        return script

    def _load(self) -> None:
        self._kwin.call("unloadScript", self.PLUGIN)  # one left behind by a guide that crashed
        self._kwin.call("loadScript", str(self._script), self.PLUGIN)
        self._kwin.call("start")
        self._loaded = True

    def request(self, callback: Callable[[Optional[QPoint]], None]) -> None:
        if not self.ok:
            callback(None)
            return
        if not self._loaded:
            self._load()
        self._callback = callback
        self._accel.call("invokeShortcut", self.SHORTCUT)
        self._timeout.start()

    def _no_answer(self) -> None:
        self._loaded = False  # KWin restarted, or the script is gone: load it again next time
        self.deliver(None)

    def deliver(self, pos: Optional[QPoint]) -> None:
        self._timeout.stop()
        if pos is not None and getattr(self, "map_point", None) is not None:
            pos = self.map_point(pos)
        cb, self._callback = self._callback, None
        if cb is not None:
            cb(pos)

    def stop(self) -> None:
        """The guide quits: take the script out of KWin."""
        if self.ok:  # also when it isn't known to be loaded (a call that timed out)
            self._kwin.call("unloadScript", self.PLUGIN)
            self._loaded = False
        if self._script is not None:
            try:
                self._script.unlink(missing_ok=True)
            except OSError as exc:
                log.debug("Removing %s: %s", self._script, exc)


def kwin_to_xwayland(pos: QPoint, scale: float, screens=None) -> QPoint:
    """A KWin (logical) position as Qt sees it under XWayland. X11 coordinates are KWin's
    times `scale` (the XWayland scale); Qt's xcb screens keep their X11 position but show a
    size divided by their device pixel ratio, so the point is mapped onto the screen whose
    X11 area holds it. Without this the ring lands on the wrong screen (seen with a 1.6x
    laptop next to a 1x monitor)."""
    nx, ny = pos.x() * scale, pos.y() * scale
    for s in (screens if screens is not None else QGuiApplication.screens()):
        g, dpr = s.geometry(), s.devicePixelRatio()
        if g.x() <= nx < g.x() + g.width() * dpr and g.y() <= ny < g.y() + g.height() * dpr:
            return QPoint(round(g.x() + (nx - g.x()) / dpr), round(g.y() + (ny - g.y()) / dpr))
    return QPoint(round(nx), round(ny))


# ---------------------------------------------------------------------------
# Layer shell (KDE Wayland)
# ---------------------------------------------------------------------------


def make_layer_surface(widget: QWidget) -> Optional[QObject]:
    """Turn the widget's (not yet shown) window into an overlay layer-shell surface that
    never takes keyboard focus. Needs QT_WAYLAND_SHELL_INTEGRATION=layer-shell set before
    the QApplication was made. Returns LayerShellQt::Window (as QObject) or None."""
    import ctypes

    from PyQt6 import sip

    try:
        lib = ctypes.CDLL(platform_support.LAYER_SHELL_LIB)
        get = lib._ZN12LayerShellQt6Window3getEP7QWindow  # LayerShellQt::Window::get(QWindow*)
    except (OSError, AttributeError) as exc:
        log.warning("layer-shell unavailable: %s", exc)
        return None
    get.restype = ctypes.c_void_p
    get.argtypes = [ctypes.c_void_p]
    widget.winId()
    ptr = get(sip.unwrapinstance(widget.windowHandle()))
    if not ptr:
        return None
    lw = sip.wrapinstance(ptr, QObject)
    lw.setProperty("layer", 3)                  # LayerOverlay: above full-screen windows
    lw.setProperty("keyboardInteractivity", 0)  # never focused
    lw.setProperty("scope", "kloopy-hud")
    lw.setProperty("exclusionZone", -1)
    lw.setProperty("activateOnShow", False)
    lw.setProperty("anchors", 1 | 4)            # top + left: margins are the position
    lw.setProperty("margins", QMargins(0, 0, 0, 0))  # the first QMargins set doesn't take
    lw.setProperty("margins", QMargins(0, 0, 0, 0))
    return lw


# ---------------------------------------------------------------------------
# The ring
# ---------------------------------------------------------------------------


def _wrap_lines(text: str, fm: QFontMetricsF, width: float) -> List[str]:
    """text on lines no wider than `width`: broken between words, inside a word only when
    the word alone is wider."""
    lines: List[str] = []
    line = ""
    for word in text.split():
        joined = f"{line} {word}" if line else word
        if fm.horizontalAdvance(joined) <= width:
            line = joined
            continue
        if line:
            lines.append(line)
        while len(word) > 1 and fm.horizontalAdvance(word) > width:
            cut = len(word) - 1
            while cut > 1 and fm.horizontalAdvance(word[:cut]) > width:
                cut -= 1
            lines.append(word[:cut])
            word = word[cut:]
        line = word
    if line:
        lines.append(line)
    return lines


def firmware_direction(x: float, y: float) -> int:
    """The slice the firmware picks for a movement (pk_gesture_direction, without its
    threshold): 8 x 45 degrees, East first, clockwise on screen; the angle cut to whole
    degrees towards zero as C's (int16_t) cast does."""
    degrees = int(math.degrees(math.atan2(y, x)))  # int() cuts towards zero, like C
    return ((degrees + 360 + 22) % 360) // 45 % 8


def towards_direction(x: float, y: float, threshold: int, previous: int = GESTURE_NONE,
                      four_way: bool = False) -> int:
    """The direction the ball is rolling towards before the gesture would fire: none below
    TOWARDS_FROM of the threshold; the previous one is kept until the ball is
    TOWARDS_HYSTERESIS degrees past the border, so it doesn't flicker there. With the 4-way
    lock the diagonals send nothing in the firmware, so they announce nothing."""
    if math.hypot(x, y) < TOWARDS_FROM * max(1, threshold):
        return GESTURE_NONE
    d = firmware_direction(x, y)
    if 0 <= previous < 8 and d != previous:
        off = abs((math.degrees(math.atan2(y, x)) - 45 * previous + 180) % 360 - 180)
        if off <= 22.5 + TOWARDS_HYSTERESIS:
            d = previous
    if four_way and d % 2:
        return GESTURE_NONE
    return d


class GestureRing(QWidget):
    """Transparent, click-through ring with the gesture actions. Mode "embedded" (with a
    parent): an ordinary child widget for another window (Kloopy's training), that follows
    the size its layout gives it, centred, and never fades, hides or moves itself."""

    def __init__(self, mode: str, size: int = 360, parent: Optional[QWidget] = None) -> None:
        if mode == "embedded":
            super().__init__(parent)
        else:
            flags = (
                Qt.WindowType.FramelessWindowHint
                | Qt.WindowType.WindowStaysOnTopHint
                | Qt.WindowType.Tool
                | Qt.WindowType.WindowTransparentForInput
                | Qt.WindowType.WindowDoesNotAcceptFocus
            )
            super().__init__(None, flags)
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
            # macOS hides tool windows while their app is inactive, and the guide never is active
            self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)
            self.setWindowTitle("Kloopy gesture guide")
        self.mode = mode
        self.embedded = mode == "embedded"
        self.target = GESTURE_NONE  # set_target: the direction asked for (training)
        # long flicks: an outer band for the directions that have a long action now
        self.long_labels: List[Tuple[str, str]] = []  # per direction, ("", "") = none; [] = no band
        self.long_icons: list = []  # per direction None or (QImage, tint), as `icons`
        self.hot_long = False    # the ball is past where long begins (MOVE is_long)
        self.fired_long = False  # the flash is the long action (END is_long)
        self.labels: List[Tuple[str, str]] = [("", "")] * 8
        self.four_way = False
        self.title = ""  # the active layer, when gestures are per layer
        self.shown_layer: Optional[int] = None  # shown in the middle ("L1" in its colour)
        self.layer_name = ""              # the name given in Kloopy, under it
        self.vector = (0, 0)
        self.threshold = 40
        self.hot = GESTURE_NONE      # direction it would fire now
        self.fired = GESTURE_NONE    # direction that fired (flash)
        self.toward = GESTURE_NONE   # direction the ball rolls towards, not far enough yet
        self.message = ""            # show_message: only this text in a pill, no ring
        self.hint: Tuple[str, ...] = ()  # set_hint: lines under the centre (learn mode)
        self.opacity = 0.0
        self.max_opacity = 1.0  # HudSettings.opacity
        self._fade = QVariantAnimation(self)
        self._fade.setDuration(FADE_MS)
        self._fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._fade.valueChanged.connect(self._set_opacity)
        self._fade.finished.connect(self._fade_done)
        # "Only when you get close": the one long field shown, and how far it has faded in
        self._near_dir = GESTURE_NONE
        self._near_alpha = 0.0
        self._near_fade = QVariantAnimation(self)
        self._near_fade.setDuration(NEAR_FADE_MS)
        self._near_fade.setStartValue(0.0)
        self._near_fade.setEndValue(1.0)
        self._near_fade.valueChanged.connect(self._set_near_alpha)
        self.layer = make_layer_surface(self) if mode == "layer-shell" else None
        self.buttons: List[Tuple[str, str, str]] = []  # the button panel beside the ring
        self.picture = None  # or a QPixmap of the trackball (panel as a picture)
        self.buttons_title = ""
        self.panel_left = False  # the panel goes left of the ring near the screen's right edge
        self.ring_size = size
        # the look (HudSettings, through apply_look)
        self.style = "disc"
        self.look = HudSettings()
        self.layer_color: Optional[QColor] = None   # for the theme "layer"
        self.border_color: Optional[QColor] = None  # the layer's colour, when shown as the edge
        self.show_keys = True
        self.text_scale = 1.0
        self.offset = "center"
        self.set_ring_size(size)
        if self.embedded:
            self.opacity = 1.0
            self.setMinimumSize(120, 120)

    # -- state --

    def set_ring_size(self, size: int) -> None:
        if self.embedded:  # the layout decides (resizeEvent)
            self.ring_size = max(1, min(self.width(), self.height())) if self.isVisible() else size
            self.update()
            return
        self.ring_size = size
        self.resize(size + self.panel_width(), size)

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt)
        return QSize(self.ring_size, self.ring_size) if self.embedded else super().sizeHint()

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt)
        if self.embedded:
            self.ring_size = max(1, min(self.width(), self.height()))
        super().resizeEvent(event)

    def set_target(self, direction: int) -> None:
        """The direction asked for (GESTURE_NONE: none): a thick dashed outline around its
        part of the ring, without fill, so it can't be taken for where the ball points (hot,
        fired), also without colour; both show when they meet. Kept by begin() and rest()."""
        if direction != self.target:
            self.target = direction
            self.update()

    def panel_width(self) -> int:
        if self.picture is not None:
            return int(self.ring_size * 0.9)
        return int(self.ring_size * 0.62) if self.buttons else 0

    def ring_x(self) -> int:
        """Where the ring starts in the window (the panel may be on its left)."""
        return self.panel_width() if self.panel_left else 0

    def set_buttons(self, buttons: List[Tuple[str, str, str]], title: str = "", picture=None) -> None:
        """The panel beside the ring: a list of (button, action, keys), or, with `picture`
        (a function (width, height) -> QPixmap), a picture of the trackball."""
        self.buttons, self.buttons_title = list(buttons), title
        self.picture = None
        if picture is not None:
            self.picture = True  # panel_width() now gives the picture's width
            w = self.panel_width() - 24
            self.picture = picture(w, int(self.ring_size * 0.86))
        self.set_ring_size(self.ring_size)
        self.update()

    def apply_look(self, settings: "HudSettings") -> None:
        ring_themes.forget()  # a theme file may have changed with the settings
        self.look = settings
        self.max_opacity = settings.opacity
        self.style = settings.style
        self.show_keys = settings.show_keys
        self.text_scale = settings.text_size / 100
        self.offset = settings.offset
        if not self.isVisible() or self.embedded:  # a ring on screen keeps its size until it closes
            self.set_ring_size(settings.size)
        self.update()

    def theme(self) -> RingTheme:
        return ring_theme(self.look, self.palette(), self.layer_color)

    def _font(self) -> QFont:
        """The widget's font, in the theme's family when it has one that is installed."""
        f = QFont(self.font())
        family = self.theme().font
        if family and font_installed(family):
            f.setFamily(family)
        return f

    def set_layer(self, layer: Optional[int], name: str = "", color: Optional[str] = None) -> None:
        """The active layer for the middle of the ring: "L1", and the name under it. color: the
        layer's, for the theme that takes it."""
        self.shown_layer, self.layer_name = layer, name
        self.layer_color = QColor(color) if color else None
        self.update()

    def set_layer_color(self, color: Optional[str]) -> None:
        """The layer's colour for the ring's edge, or None for no coloured edge."""
        self.border_color = QColor(color) if color else None
        self.update()

    def set_labels(self, labels: List[Tuple[str, str]], four_way: bool, title: str = "") -> None:
        self.labels, self.four_way, self.title = list(labels), four_way, title
        self.update()

    def set_icons(self, icons) -> None:
        """Per direction None or (QImage, tint): tint for a one-colour icon that takes the
        theme's text colour (lit: the lit text's); a program's own icon keeps its colours."""
        self.icons = list(icons)
        self._icon_cache = {}
        self.update()

    def set_long_icons(self, icons) -> None:
        """The outer band's icons per direction, as set_icons."""
        self.long_icons = list(icons)
        self.update()

    def _long_icon_at(self, d: int):
        if self.look.icons == "names" or d >= len(self.long_icons):
            return None
        return self.long_icons[d]

    def _icon_at(self, d: int):
        """The icon to draw for direction d, None for its name (as always with "Names")."""
        if self.look.icons == "names" or d >= len(getattr(self, "icons", ())):
            return None
        return self.icons[d]

    def _draw_icon(self, p: QPainter, rect: QRectF, entry, color: QColor) -> None:
        """An icon in `rect` (square), drawn from a pixmap made once per size and colour."""
        image, tint = entry
        side = max(1, int(round(min(rect.width(), rect.height()))))
        ratio = max(1.0, self.devicePixelRatioF())
        key = (image.cacheKey(), side, color.rgba() if tint else 0, ratio)
        cache = getattr(self, "_icon_cache", None)
        if cache is None:
            cache = self._icon_cache = {}
        pm = cache.get(key)
        if pm is None:
            px = max(1, int(round(side * ratio)))
            pm = QPixmap.fromImage(image.scaled(px, px, Qt.AspectRatioMode.KeepAspectRatio,
                                                Qt.TransformationMode.SmoothTransformation))
            pm.setDevicePixelRatio(ratio)
            if tint and not pm.isNull():
                tinted = QPixmap(pm.size())
                tinted.setDevicePixelRatio(pm.devicePixelRatio())
                tinted.fill(Qt.GlobalColor.transparent)
                q = QPainter(tinted)
                q.drawPixmap(0, 0, pm)
                q.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
                q.fillRect(tinted.rect(), color)
                q.end()
                pm = tinted
            if len(cache) > 256:
                cache.clear()
            cache[key] = pm
        p.drawPixmap(QRectF(rect.center().x() - side / 2, rect.center().y() - side / 2, side, side), pm,
                     QRectF(pm.rect()))

    def begin(self, threshold: int) -> None:
        self.vector, self.threshold = (0, 0), max(1, threshold)
        self.hot = self.fired = self.toward = GESTURE_NONE
        self.hot_long = self.fired_long = False
        self._update_near()
        self.update()

    def move_to(self, x: int, y: int, direction: int, is_long: bool = False) -> None:
        self.vector, self.hot, self.hot_long = (x, y), direction, is_long
        self.toward = direction if direction != GESTURE_NONE else towards_direction(
            x, y, self.threshold, self.toward, self.four_way)
        self._update_near()
        self.update()

    def flash(self, direction: int, is_long: bool = False) -> None:
        self.fired, self.hot = direction, direction
        self.fired_long = self.hot_long = is_long
        self._update_near()
        self.update()

    def set_long(self, labels: List[Tuple[str, str]]) -> None:
        """The long flicks' actions per direction for the outer band; [] or all empty: none
        (the ring as before)."""
        labels = list(labels) if any(n for n, _k in labels) else []
        if labels != self.long_labels:
            self.long_labels = labels
            self._update_near()
            self.update()

    def _long_always(self) -> bool:
        """The whole long ring shows: the setting says so, or the ring teaches (the training's
        rings are embedded; learn mode has its line in the middle)."""
        return self.look.long_band != "near" or self.embedded or bool(getattr(self, "hint", ()))

    def _update_near(self) -> None:
        """"Only when you get close": the field of the lit direction, once the ball has gone far
        enough for the short flick and that direction has a long action; faded in quickly, gone
        at once when the ball comes back or turns."""
        d = self.fired if self.fired != GESTURE_NONE else self.hot
        if d == GESTURE_NONE or d >= len(self.long_labels) or not self.long_labels[d][0] \
                or d not in self.directions():
            d = GESTURE_NONE
        if d == self._near_dir:
            return
        self._near_dir = d
        self._near_fade.stop()
        self._near_alpha = 0.0
        if d != GESTURE_NONE:
            if self.isVisible() and not self.embedded:
                self._near_fade.start()
            else:  # nothing on screen to fade: a picture or a test shows it at once
                self._near_alpha = 1.0

    def _set_near_alpha(self, value) -> None:
        self._near_alpha = float(value)
        self.update()

    LONG_SCALE = 0.76  # with long flicks, the ring of short ones takes this share of the size

    def show_message(self, text: str, center: Optional[QPoint]) -> None:
        """Only `text` in a small pill where the ring would be (after a quick gesture, or a
        layer change). A message already showing is replaced in place: no move, no flicker."""
        if self.isVisible():  # a message, or a ring fading out: replaced where it is
            self.message = text
            self._fade.stop()
            self.opacity = 1.0
            self.update()
            return
        self.message = text
        self.show_at(center)

    def showing_ring(self) -> bool:
        """The ring itself is on screen (open, flashing or fading), not just a message."""
        return self.isVisible() and not getattr(self, "message", "")

    def clear_message(self) -> None:
        """Gone at once (a new gesture replaces it)."""
        if self.embedded:
            self.message = ""
            self.update()
            return
        if getattr(self, "message", ""):
            self.message = ""
            self._fade.stop()
            self.opacity = 0.0
            self.hide()

    def set_hint(self, lines: Tuple[str, ...] = ()) -> None:
        """Short lines inside the ring, under its centre ("Learning: …"); () for none."""
        lines = tuple(lines)
        if lines != getattr(self, "hint", ()):
            self.hint = lines
            self.update()

    def rest(self) -> None:
        """Back to rest between gestures, for a ring that stays open: no path, nothing lit."""
        self.vector, self.hot, self.fired = (0, 0), GESTURE_NONE, GESTURE_NONE
        self.hot_long = self.fired_long = False
        self.update()

    def dim(self, level: float) -> None:
        """Fade to `level` and stay visible (a ring held open that isn't in use)."""
        if not self.isVisible() or self.embedded:
            return
        self._fade.stop()
        self._fade.setStartValue(self.opacity)
        self._fade.setEndValue(level)
        self._fade.start()

    def undim(self) -> None:
        """Full strength again at once."""
        if self.isVisible() and self.opacity < 1.0:
            self._fade.stop()
            self.opacity = 1.0
            self.update()

    # -- showing --

    def show_at(self, center: Optional[QPoint]) -> None:
        if self.embedded:  # its window places it
            self.show()
            self.update()
            return
        screen = QGuiApplication.screenAt(center) if center is not None else None
        screen = screen or QGuiApplication.primaryScreen()
        geo = screen.geometry() if screen else QRect(0, 0, 1920, 1080)
        if center is None or not geo.contains(center):
            center = geo.center()
        w, h = self.width(), self.height()
        size = self.ring_size
        gap = size // 2 + 24  # "above" etc.: the ring's edge clears the pointer
        dx, dy = {"above": (0, -gap), "below": (0, gap), "left": (-gap, 0), "right": (gap, 0)}.get(
            self.offset, (0, 0))
        center = QPoint(center.x() + dx, center.y() + dy)
        # the ring is centred on that point; the panel goes right of it, or left near the edge
        self.panel_left = self.panel_width() > 0 and center.x() + size // 2 + self.panel_width() > geo.right()
        x = max(geo.left(), min(geo.right() - w, center.x() - size // 2 - self.ring_x()))
        y = max(geo.top(), min(geo.bottom() - h, center.y() - h // 2))
        if self.layer is not None:
            self.layer.setProperty("screen", screen)
            self.layer.setProperty("margins", QMargins(x - geo.x(), y - geo.y(), 0, 0))
        elif self.mode in ("window", "xwayland"):
            self.move(x, y)
        self._fade.stop()
        self.opacity = 1.0
        self.show()
        self.update()

    def fade_out(self) -> None:
        if not self.isVisible() or self.embedded:
            return
        self._fade.stop()
        self._fade.setStartValue(self.opacity)
        self._fade.setEndValue(0.0)
        self._fade.start()

    def _set_opacity(self, v) -> None:
        self.opacity = float(v)
        self.update()

    def _fade_done(self) -> None:
        if self.opacity <= 0.01:
            self.hide()
            self.message = ""

    # -- painting --

    def directions(self) -> List[int]:
        return [0, 2, 4, 6] if self.four_way else list(range(8))

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt)
        if self.opacity <= 0.0:
            return
        started = time.perf_counter()
        try:
            if getattr(self, "message", ""):
                self._paint_message(self._painter())
                return
            if self.long_labels:  # the short ones move in, the long ones get the outer band
                self._paint(self._painter(), ring=False)
                self._paint(self._inner_painter(), panel=False)
                self._paint_long(self._painter())
            else:
                self._paint(self._painter())
            if getattr(self, "hint", ()):
                self._paint_hint(self._painter())
            if 0 <= self.target < 8:
                self._paint_target(self._inner_painter() if self.long_labels else self._painter())
        finally:
            took = time.perf_counter() - started
            self.paints = getattr(self, "paints", 0) + 1
            self.paint_max = max(getattr(self, "paint_max", 0.0), took)

    def _painter(self) -> QPainter:
        """A painter for one layer of the picture; embedded, the ring sits in the middle."""
        p = QPainter(self)
        if self.embedded:
            p.translate((self.width() - self.ring_size) / 2, (self.height() - self.ring_size) / 2)
        return p

    def _paint_target(self, p: QPainter) -> None:
        """The direction asked for: a thick dashed outline of its part of the ring, no fill."""
        t = self.theme()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setOpacity(self.opacity * self.max_opacity)
        size = self.ring_size
        radius = size / 2 - 2
        c = QPointF(self.ring_x() + size / 2, size / 2)
        half = (45.0 if self.four_way else 22.5) - 2.0
        mid = -45.0 * self.target  # E first, clockwise on screen; Qt counts anticlockwise
        width = max(3.0, size / 70)
        outer = radius - width / 2
        inner = radius * 0.5
        ro = QRectF(c.x() - outer, c.y() - outer, 2 * outer, 2 * outer)
        ri = QRectF(c.x() - inner, c.y() - inner, 2 * inner, 2 * inner)
        path = QPainterPath()
        path.arcMoveTo(ro, mid - half)
        path.arcTo(ro, mid - half, 2 * half)
        path.arcTo(ri, mid + half, -2 * half)
        path.closeSubpath()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(t.back, width + 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                      Qt.PenJoinStyle.RoundJoin))
        p.drawPath(path)  # a halo, so the dashes read on any fill
        p.setPen(QPen(t.text, width, Qt.PenStyle.DashLine, Qt.PenCapStyle.RoundCap,
                      Qt.PenJoinStyle.RoundJoin))
        p.drawPath(path)
        p.end()

    def _inner_painter(self) -> QPainter:
        """A painter that draws the ring of short flicks smaller, inside the long ones' band."""
        p = self._painter()
        c = QPointF(self.ring_x() + self.ring_size / 2, self.ring_size / 2)
        p.translate(c)
        p.scale(self.LONG_SCALE, self.LONG_SCALE)
        p.translate(-c)
        return p

    def _paint_long(self, p: QPainter) -> None:
        """The outer band: one field per direction with a long action, its name in it, lit
        while the ball is past where long begins (the band's inner edge, drawn dashed)."""
        t = self.theme()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setOpacity(self.opacity * self.max_opacity)
        size = self.ring_size
        radius = size / 2 - 2
        c = QPointF(self.ring_x() + size / 2, size / 2)
        inner = radius * self.LONG_SCALE + 3
        dirs = self.directions()
        sweep = 360 / len(dirs) - 4
        outer_rect = QRectF(c.x() - radius, c.y() - radius, radius * 2, radius * 2)
        inner_rect = QRectF(c.x() - inner, c.y() - inner, inner * 2, inner * 2)
        near = not self._long_always()
        if near and (self._near_dir == GESTURE_NONE or self._near_alpha <= 0):
            p.end()  # nothing yet; the short flicks' ring keeps its size and place
            return
        p.setPen(QPen(t.faded(120), max(1.5, size / 220), Qt.PenStyle.DashLine))
        p.setBrush(Qt.BrushStyle.NoBrush)
        line_r = inner - 2
        if near:  # only the piece at the field: how much further to go
            p.setOpacity(self.opacity * self.max_opacity * self._near_alpha)
            line_rect = QRectF(c.x() - line_r, c.y() - line_r, line_r * 2, line_r * 2)
            arc = QPainterPath()
            arc.arcMoveTo(line_rect, -45 * self._near_dir - sweep / 2)
            arc.arcTo(line_rect, -45 * self._near_dir - sweep / 2, sweep)
            p.drawPath(arc)
        else:
            p.drawEllipse(c, line_r, line_r)  # where long begins
        font = self._font()
        font.setPointSizeF(max(7.0, size / 46) * min(self.text_scale, 1.2))
        font.setBold(True)
        fm = QFontMetricsF(font)
        p.setFont(font)
        for d in dirs:
            name = self.long_labels[d][0] if d < len(self.long_labels) else ""
            if not name or near and d != self._near_dir:
                continue
            start = -45 * d - sweep / 2
            path = QPainterPath()
            path.arcMoveTo(inner_rect, start)
            path.arcTo(outer_rect, start, sweep)
            path.arcTo(inner_rect, start + sweep, -sweep)
            path.closeSubpath()
            fired = d == self.fired and self.fired_long
            lit = fired or (d == self.hot and self.hot_long)
            p.setPen(t.edge_pen(t.faded(70), max(1.2, size / 300)))
            p.setBrush((t.accent.lighter(115) if fired else t.accent) if lit else t.box_fill(t.fill(10)))
            p.drawPath(path)
            angle = math.radians(45 * d)
            mid = (radius + inner) / 2
            pt = c + QPointF(math.cos(angle), math.sin(angle)) * mid
            # along the band, upright: at the sides it reads downwards (E) or upwards (W)
            width = math.radians(sweep) * mid * 0.92
            turn = (45 * d + 90) % 360
            if 90 < turn < 270:
                turn = (turn + 180) % 360
            color = t.on_accent if lit else t.text
            icon = self._long_icon_at(d)
            if icon is not None:  # upright, in the band; with "Icons and names" before the name
                side = min((radius - inner) * 0.72, width * 0.8)
                text = "" if self.look.icons == "icons" else fm.elidedText(
                    name, Qt.TextElideMode.ElideRight, max(0.0, width - side - 4))
                text_w = fm.horizontalAdvance(text) if text else 0.0
                total = side + (4 + text_w if text else 0.0)
                along = math.radians(turn)
                at = pt + QPointF(math.cos(along), math.sin(along)) * (-total / 2 + side / 2)
                self._draw_icon(p, QRectF(at.x() - side / 2, at.y() - side / 2, side, side), icon, color)
                if text:
                    p.save()
                    p.translate(pt)
                    p.rotate(turn)
                    p.setPen(color)
                    p.drawText(QRectF(-total / 2 + side + 4, -fm.height() / 2, text_w + 1, fm.height()),
                               int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), text)
                    p.restore()
                continue
            text = fm.elidedText(name, Qt.TextElideMode.ElideRight, width)
            p.save()
            p.translate(pt)
            p.rotate(turn)
            p.setPen(color)
            p.drawText(QRectF(-width / 2, -fm.height() / 2, width, fm.height()),
                       int(Qt.AlignmentFlag.AlignCenter), text)
            p.restore()
        p.end()

    def _paint(self, p: QPainter, panel: bool = True, ring: bool = True) -> None:
        t = self.theme()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setOpacity(self.opacity * self.max_opacity)
        accent = t.accent
        size = self.ring_size
        c = QPointF(self.ring_x() + size / 2, size / 2)
        radius = size / 2 - 2
        if not panel:
            pass
        elif self.picture is not None:
            self._paint_picture(p, size, t)
        elif self.buttons:
            self._paint_buttons(p, size, t)
        if not ring:
            p.end()
            return

        if self.style == "minimal":
            self._paint_minimal(p, c, size, t)
            p.end()
            return
        if self.style == "pie":
            self._paint_pie(p, c, size, radius, t)
            p.end()
            return
        if self.style == "disc":
            p.setPen(t.edge_pen(None, 2) if self.border_color is None else QPen(Qt.PenStyle.NoPen))
            p.setBrush(t.disc_fill())
            p.drawEllipse(c, radius, radius)
        if self.border_color is not None and self.style == "disc":  # the layer's colour as the edge
            width = max(3.0, size / 80)
            p.setPen(QPen(self.border_color, width))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(c, radius - width / 2, radius - width / 2)

        # threshold circle and the ball's path so far
        scale = (radius * 0.30) / self.threshold
        if self.style == "disc":  # "labels only": no circles at all
            p.setPen(QPen(t.faded(50), 1.5, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(c, self.threshold * scale, self.threshold * scale)
        full_name, faint = self._centre_name()
        if self.shown_layer is None and self.title and not full_name:
            title_font = self._font()
            title_font.setPointSizeF(max(7.0, size / 44))
            p.setFont(title_font)
            p.setPen(t.soft)
            p.drawText(QRectF(c.x() - radius * 0.4, c.y() + radius * 0.34, radius * 0.8, radius * 0.16),
                       Qt.AlignmentFlag.AlignCenter, self.title)
        self._paint_ball_path(p, c, scale, radius * 0.42, t)
        # in the middle, over the line: the highlighted action's full name, else the layer
        centre_name = None
        if full_name:  # the area the eight boxes leave free, above a learn line if there is one
            bottom = c.y() + (radius * 0.30 if getattr(self, "hint", ()) else size * 0.17)
            top = c.y() - size * 0.17
            centre_name = QRectF(c.x() - size * 0.18, top, size * 0.36, bottom - top)
        elif self.shown_layer is not None:
            self._paint_layer_badge(p, c, size, radius, t)

        name_font = self._font()
        name_font.setPointSizeF(max(8.0, size / 36) * self.text_scale)
        name_font.setBold(True)
        keys_font = self._font()
        keys_font.setPointSizeF(max(7.0, size / 48) * self.text_scale)
        # the boxes keep their place and size (bigger ones would overlap): larger text is
        # shortened with "…" where it doesn't fit; for more room, make the ring bigger
        box_w, box_h = size * 0.30, size * 0.105
        name_fm, keys_fm = QFontMetricsF(name_font), QFontMetricsF(keys_font)
        for d in self.directions():
            name, keys = self.labels[d] if d < len(self.labels) else ("", "")
            angle = math.radians(45 * d)  # 0 = east, clockwise on screen
            pt = c + QPointF(math.cos(angle), math.sin(angle)) * (radius * 0.70)
            box = QRectF(pt.x() - box_w / 2, pt.y() - box_h / 2, box_w, box_h)
            icon = self._icon_at(d)
            if icon is not None and self.look.icons == "icons":  # a square for the icon alone
                side = box_h * 1.3
                box = QRectF(pt.x() - side / 2, pt.y() - side / 2, side, side)
            if d == self.fired:
                fill, text = accent.lighter(115), t.on_accent
            elif d == self.hot:
                fill, text = accent, t.on_accent
            elif self.style == "labels":  # no disc behind: each label carries its own dark box
                fill = t.box_fill(t.fill(10))
                text = t.text if name else t.faint
            else:
                # a tint over the disc; on a see-through disc a fill of their own, as "Labels only"
                fill = t.box_fill(t.fill(10) if t.see_through else t.faded(28))
                text = t.text if name else t.faint
            line = (self.border_color or t.edge) if self.style == "labels" else None
            edge = t.pen(line, max(1.5, size / 180))
            p.setPen(edge)  # "labels only": the layer colour goes on the boxes' edges
            p.setBrush(fill)
            corner = t.rounded(box_h, 1 / 3)
            p.drawRoundedRect(box, corner, corner)
            if icon is not None and self.look.icons == "icons":
                self._draw_icon(p, box.adjusted(box_h * 0.2, box_h * 0.2, -box_h * 0.2, -box_h * 0.2), icon, text)
                continue
            if icon is not None:  # "Icons and names": the icon above, the name under it at full width
                side = box_h * 0.44
                self._draw_icon(p, QRectF(box.center().x() - side / 2, box.top() + box_h * 0.08, side, side),
                                icon, text)
                p.setPen(text)
                p.setFont(name_font)
                p.drawText(box.adjusted(4, side + box_h * 0.06, -4, -1), Qt.AlignmentFlag.AlignCenter,
                           name_fm.elidedText(name or "—", Qt.TextElideMode.ElideRight, box.width() - 8))
                continue
            name = name_fm.elidedText(name, Qt.TextElideMode.ElideRight, box.width() - 8) if name else name
            keys = keys_fm.elidedText(keys, Qt.TextElideMode.ElideRight, box.width() - 8) if keys else keys
            p.setPen(text)
            if keys and self.show_keys:
                p.setFont(name_font)
                p.drawText(box.adjusted(4, 2, -4, -box_h * 0.42), Qt.AlignmentFlag.AlignCenter, name)
                p.setFont(keys_font)
                p.drawText(box.adjusted(4, box_h * 0.52, -4, -2), Qt.AlignmentFlag.AlignCenter, keys)
            else:
                p.setFont(name_font)
                p.drawText(box.adjusted(4, 2, -4, -2), Qt.AlignmentFlag.AlignCenter, name or "—")
        if centre_name is not None:
            self._paint_centre_name(p, centre_name, full_name, size, t, faint=faint)
        p.end()

    def _paint_ball_path(self, p: QPainter, c: QPointF, scale: float, max_len: float, t: RingTheme) -> None:
        """How far the ball has moved, as a line with a dot at its end."""
        vx, vy = self.vector
        length = math.hypot(vx, vy)
        if length * scale > max_len:
            vx, vy = vx / length * max_len / scale, vy / length * max_len / scale
        tip = c + QPointF(vx * scale, vy * scale)
        width = 3.0 if t.line_width is None else t.line_width
        p.setPen(QPen(t.line_color, width))
        p.drawLine(c, tip)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(t.line_color)
        dot = 5 + (width - 3) / 2
        p.drawEllipse(tip, dot, dot)

    def _paint_pie(self, p: QPainter, c: QPointF, size: int, radius: float, t: RingTheme) -> None:
        """"Pie slices": the wheel of Kloopy's Gestures page. The ball's path fills the middle; it
        reaches a slice where the gesture would trigger."""
        inner = radius * 0.34
        dirs = self.directions()
        sweep = 360 / len(dirs) - 4  # the desktop shows through the gaps
        outer_rect = QRectF(c.x() - radius, c.y() - radius, radius * 2, radius * 2)
        inner_rect = QRectF(c.x() - inner, c.y() - inner, inner * 2, inner * 2)
        line = t.edge_pen(t.faded(70), max(1.2, size / 300))
        for d in dirs:
            start = -45 * d - sweep / 2  # Qt counts counter-clockwise
            path = QPainterPath()
            path.arcMoveTo(inner_rect, start)
            path.arcTo(outer_rect, start, sweep)
            path.arcTo(inner_rect, start + sweep, -sweep)
            path.closeSubpath()
            name, keys = self.labels[d] if d < len(self.labels) else ("", "")
            lit = d in (self.fired, self.hot)
            p.setPen(line)
            p.setBrush((t.accent.lighter(115) if d == self.fired else t.accent) if lit else t.box_fill(t.fill(20)))
            p.drawPath(path)
            angle = math.radians(45 * d)
            pt = c + QPointF(math.cos(angle), math.sin(angle)) * (radius * 0.69)
            # a slice is wider across the page than along it only at the sides
            w = size * (0.29 if d in (0, 4) else 0.36 if self.four_way else 0.23)
            box = QRectF(pt.x() - w / 2, pt.y() - size * 0.09, w, size * 0.18)
            color = t.on_accent if lit else t.text if name else t.faint
            icon = self._icon_at(d)
            if icon is not None and self.look.icons == "icons":
                side = size * 0.11
                self._draw_icon(p, QRectF(pt.x() - side / 2, pt.y() - side / 2, side, side), icon, color)
                continue
            if icon is not None:  # "Icons and names": the icon above, the name under it
                side = size * 0.07
                self._draw_icon(p, QRectF(pt.x() - side / 2, pt.y() - size * 0.085, side, side), icon, color)
                box = QRectF(pt.x() - w / 2, pt.y() - size * 0.01, w, size * 0.10)
                self._paint_slice_text(p, box, name or "—", "", size, color)
                continue
            self._paint_slice_text(p, box, name or "—", keys if self.show_keys else "", size, color)
        width = max(3.0, size / 90)
        p.setPen(QPen(self.border_color or t.edge or t.faded(110), width))
        p.setBrush(t.disc_fill(20))
        p.drawEllipse(c, inner - width - 2, inner - width - 2)
        self._paint_ball_path(p, c, inner / self.threshold, inner + radius * 0.06, t)
        full_name, faint = self._centre_name()
        if full_name:  # a box whose corners stay inside the circle in the middle
            hole = inner - width * 1.5 - 2
            box = QRectF(c.x() - hole * 0.83, c.y() - hole * 0.55, hole * 1.66, hole * 1.1)
            self._paint_centre_name(p, box, full_name, size, t, faint=faint)
        elif self.shown_layer is not None:
            self._paint_layer_badge(p, c, size, radius * 0.8, t)

    def _paint_slice_text(self, p: QPainter, box: QRectF, name: str, keys: str, size: int, color: QColor) -> None:
        """An action's name on up to two lines, the shortcut under it."""
        font = self._font()
        font.setPointSizeF(max(8.0, size / 38) * self.text_scale)
        font.setBold(True)
        small = self._font()
        small.setPointSizeF(max(7.0, size / 52) * self.text_scale)
        fm, sfm = QFontMetricsF(font), QFontMetricsF(small)
        lines, words = [name], name.split()
        if fm.horizontalAdvance(name) > box.width() and len(words) > 1:
            cut = min(range(1, len(words)), key=lambda i: max(
                fm.horizontalAdvance(" ".join(words[:i])), fm.horizontalAdvance(" ".join(words[i:]))))
            lines = [" ".join(words[:cut]), " ".join(words[cut:])]
        y = box.center().y() - (fm.height() * len(lines) + (sfm.height() if keys else 0)) / 2
        p.setPen(color)
        for text, f, m in [(x, font, fm) for x in lines] + ([(keys, small, sfm)] if keys else []):
            p.setFont(f)
            p.drawText(QRectF(box.left(), y, box.width(), m.height()), Qt.AlignmentFlag.AlignCenter,
                       m.elidedText(text, Qt.TextElideMode.ElideRight, box.width()))
            y += m.height()

    def _highlighted(self) -> Tuple[int, bool]:
        """The direction that is lit (the flash first) and whether it is the long one."""
        if self.fired != GESTURE_NONE:
            return self.fired, self.fired_long
        return self.hot, self.hot_long

    def _highlighted_name(self) -> str:
        """The lit action's full name, "" when none is lit or it has no action. The long
        action's while the long one is lit."""
        d, is_long = self._highlighted()
        if d == GESTURE_NONE or d not in self.directions():
            return ""
        if is_long and d < len(self.long_labels) and self.long_labels[d][0]:
            return self.long_labels[d][0]
        return self.labels[d][0] if d < len(self.labels) else ""

    def _toward_shown(self) -> int:
        """The direction announced before the threshold ("towards"), GESTURE_NONE if none:
        only while nothing is lit, and only a direction with an action."""
        if self.look.centre_name != "towards" or self._highlighted()[0] != GESTURE_NONE:
            return GESTURE_NONE
        d = self.toward
        if d == GESTURE_NONE or d not in self.directions() or d >= len(self.labels) or not self.labels[d][0]:
            return GESTURE_NONE
        return d

    def _centre_name(self) -> Tuple[str, bool]:
        """What goes in the middle instead of the layer: (name, faint); ("", False) for the
        layer. "Minimal" shows the name itself, big, so there it is always the layer's turn."""
        if self.style == "minimal" or self.look.centre_name == "off":
            return "", False
        name = self._highlighted_name()
        if name:
            return name, False
        d = self._toward_shown()
        return (self.labels[d][0], True) if d != GESTURE_NONE else ("", False)

    def _fit_centre_name(self, name: str, width: float, height: float, size: int
                         ) -> Tuple[QFont, List[str]]:
        """The font and lines for `name` in width x height: smaller letters for a long name,
        and "…" only when it doesn't fit even then."""
        font = self._font()
        font.setBold(True)
        points = max(9.0, size / 30) * self.text_scale
        smallest = min(points, 7.0)
        while True:
            font.setPointSizeF(points)
            fm = QFontMetricsF(font)
            lines = _wrap_lines(name, fm, width)
            room = max(1, int(height // fm.height()))
            if len(lines) <= room:
                return font, lines
            if points <= smallest:
                rest = " ".join(lines[room - 1:])
                return font, lines[:room - 1] + [fm.elidedText(rest, Qt.TextElideMode.ElideRight, width)]
            points = max(smallest, points - 0.5)

    def _paint_centre_name(self, p: QPainter, box: QRectF, name: str, size: int, t: RingTheme,
                           faint: bool = False) -> None:
        """The highlighted action's full name in the middle of the ring, where the layer
        otherwise is; the layer moves to a small line above it. faint: only announced (the
        ball rolls towards it), the name drawn fainter."""
        outline = max(2.5, size / 130)
        inside = box.adjusted(outline, outline, -outline, -outline)
        tag = self.title
        if self.shown_layer is not None:
            tag = f"L{self.shown_layer}" + (f" · {self.layer_name}" if self.layer_name else "")
        small = self._font()
        small.setPointSizeF(max(7.0, size / 52) * min(self.text_scale, 1.1))
        sfm = QFontMetricsF(small)
        tag_h = sfm.height() if tag and inside.height() >= sfm.height() * 2 else 0.0
        font, lines = self._fit_centre_name(name, inside.width(), inside.height() - tag_h, size)
        fm = QFontMetricsF(font)
        rows = [(line, font, fm, t.text, faint) for line in lines]
        if tag_h:
            rows.insert(0, (sfm.elidedText(tag, Qt.TextElideMode.ElideRight, inside.width()),
                            small, sfm, self._layer_text_color(t), False))
        y = inside.center().y() - (tag_h + fm.height() * len(lines)) / 2
        full = p.opacity()
        for text, f, m, color, dim in rows:
            p.setOpacity(full * TOWARDS_FAINT if dim else full)
            path = QPainterPath()
            path.addText(box.center().x() - m.horizontalAdvance(text) / 2, y + m.ascent(), f, text)
            p.setPen(QPen(t.back, outline, Qt.PenStyle.SolidLine,
                          Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)  # outlined: readable where the direction line crosses it
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(color)
            p.drawPath(path)
            y += m.height()
        p.setOpacity(full)

    def _layer_text_color(self, t: RingTheme) -> QColor:
        """"L3" and its name in the layer's colour, also without the coloured edge
        (layer_border is about the edge; this says which layer is active)."""
        color = self.border_color if self.border_color is not None else self.layer_color
        return t.readable(color) if color is not None else t.soft

    def _paint_message(self, p: QPainter) -> None:
        t = self.theme()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setOpacity(self.opacity * self.max_opacity)
        size = self.ring_size
        c = QPointF(self.ring_x() + size / 2, size / 2)
        font = self._font()
        font.setPointSizeF(max(10.0, size / 26) * self.text_scale)
        font.setBold(True)
        fm = QFontMetricsF(font)
        text = fm.elidedText(self.message, Qt.TextElideMode.ElideRight, size * 0.95)
        w, h = fm.horizontalAdvance(text) + fm.height() * 1.4, fm.height() * 1.8
        box = QRectF(c.x() - w / 2, c.y() - h / 2, w, h)
        # without a layer colour a thin outline, so a light pill shows on a light window too
        p.setPen(QPen(self.border_color, max(2.0, size / 120)) if self.border_color is not None
                 else QPen(t.edge or t.faded(90), 1.5))
        p.setBrush(t.panel_fill())
        p.drawRoundedRect(box, h / 2, h / 2)
        p.setPen(t.text)
        p.setFont(font)
        p.drawText(box, int(Qt.AlignmentFlag.AlignCenter), text)
        p.end()

    def _paint_hint(self, p: QPainter) -> None:
        t = self.theme()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setOpacity(self.opacity * self.max_opacity)
        size = self.ring_size
        radius = size / 2 - 2
        c = QPointF(self.ring_x() + size / 2, size / 2)
        font = self._font()
        font.setPointSizeF(max(7.0, size / 46) * min(self.text_scale, 1.2))
        fm = QFontMetricsF(font)
        y = c.y() + radius * 0.34
        for line in self.hint:
            text = fm.elidedText(line, Qt.TextElideMode.ElideRight, radius * 1.25)
            path = QPainterPath()
            path.addText(c.x() - fm.horizontalAdvance(text) / 2, y + fm.ascent(), font, text)
            p.setPen(QPen(t.back, max(2.5, size / 130), Qt.PenStyle.SolidLine,
                          Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)  # outlined, like the layer name: readable on anything
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(t.accent)
            p.drawPath(path)
            y += fm.height()
        p.end()

    def _paint_layer_badge(self, p: QPainter, c: QPointF, size: int, radius: float, t: RingTheme) -> None:
        scale = min(self.text_scale, 1.1) if self.style == "pie" else self.text_scale  # stays in the middle
        font = self._font()
        font.setPointSizeF(max(9.0, size / 15) * scale)
        font.setBold(True)
        fm = QFontMetricsF(font)
        h = fm.height()
        text = f"L{self.shown_layer}"
        # an outline keeps it readable where the direction line crosses it
        path = QPainterPath()
        path.addText(c.x() - fm.horizontalAdvance(text) / 2, c.y() + fm.ascent() / 2 - fm.descent() / 2, font, text)
        p.setPen(QPen(t.back, max(3.0, size / 90), Qt.PenStyle.SolidLine,
                      Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self._layer_text_color(t))
        p.drawPath(path)
        if self.layer_name:
            small = self._font()
            small.setPointSizeF(max(7.0, size / 44) * scale)
            sfm = QFontMetricsF(small)
            name = sfm.elidedText(self.layer_name, Qt.TextElideMode.ElideRight, radius * 0.64)
            npath = QPainterPath()
            npath.addText(c.x() - sfm.horizontalAdvance(name) / 2, c.y() + h / 2 + sfm.ascent(), small, name)
            p.setPen(QPen(t.back, max(2.5, size / 130), Qt.PenStyle.SolidLine,
                          Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(npath)  # outlined: readable without a disc behind it
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(t.soft)
            p.drawPath(npath)

    def _paint_minimal(self, p: QPainter, c: QPointF, size: int, t: RingTheme) -> None:
        """"Minimal": only what the gesture would do now, big, where the ring would be; nothing
        before the ball has moved past the flick distance."""
        d, is_long = self._highlighted()
        faint = False
        if d == GESTURE_NONE:  # "towards": the box already, fainter, not lit
            d, is_long, faint = self._toward_shown(), False, True
        if d == GESTURE_NONE or d >= len(self.labels) or d not in self.directions():
            return
        if faint:
            p.setOpacity(p.opacity() * TOWARDS_FAINT)
        name, keys = self.labels[d]
        icon = self._icon_at(d)
        if is_long and d < len(self.long_labels) and self.long_labels[d][0]:
            name, keys = self.long_labels[d]
            icon = None  # the icon is the short flick's action
        only_icon = icon is not None and self.look.icons == "icons"
        text = GESTURE_ARROWS[d] if only_icon else f"{GESTURE_ARROWS[d]}  {name or '—'}"
        font = self._font()
        font.setPointSizeF(max(10.0, size / 22) * self.text_scale)
        font.setBold(True)
        keys_font = self._font()
        keys_font.setPointSizeF(max(8.0, size / 36) * self.text_scale)
        fm, kfm = QFontMetricsF(font), QFontMetricsF(keys_font)
        show_keys = bool(keys) and self.show_keys and not only_icon
        icon_side = fm.height() * (1.6 if only_icon else 1.1) if icon is not None else 0.0
        gap = fm.height() * 0.35 if icon is not None else 0.0
        w = min(size - 8.0, max(fm.horizontalAdvance(text) + icon_side + gap,
                                kfm.horizontalAdvance(keys) if show_keys else 0) + 36)
        h = max(fm.height(), icon_side) + (kfm.height() if show_keys else 0) + 20
        box = QRectF(c.x() - w / 2, c.y() - h / 2, w, h)
        fill = t.accent.lighter(115) if d == self.fired else t.box_fill(t.fill(20))
        line = self.border_color or t.edge
        edge = t.pen(line, max(2.0, size / 120))
        p.setPen(edge)
        p.setBrush(fill)
        corner = t.rounded(h, 1 / 3)
        p.drawRoundedRect(box, corner, corner)
        if self.shown_layer is not None:  # a small tag with the layer above the label
            tag_font = self._font()
            tag_font.setPointSizeF(max(7.0, size / 40) * self.text_scale)
            tag_font.setBold(True)
            p.setFont(tag_font)
            p.setPen(self._layer_text_color(t))
            tag = f"L{self.shown_layer}" + (f" · {self.layer_name}" if self.layer_name else "")
            tfm = QFontMetricsF(tag_font)
            p.drawText(QRectF(box.left(), box.top() - tfm.height() - 4, box.width(), tfm.height()),
                       Qt.AlignmentFlag.AlignCenter, tfm.elidedText(tag, Qt.TextElideMode.ElideRight, box.width()))
        text_color = t.on_accent if d == self.fired else t.text
        p.setPen(text_color)
        p.setFont(font)
        top = box.adjusted(10, 8, -10, -(kfm.height() + 8) if show_keys else -8)
        if icon is not None:  # the arrow, the icon, the name: centred together
            shown = fm.elidedText(text, Qt.TextElideMode.ElideRight, w - 20 - icon_side - gap)
            arrow = GESTURE_ARROWS[d]
            arrow_w = fm.horizontalAdvance(arrow + ("  " if not only_icon else " "))
            rest = shown[len(arrow):].lstrip() if shown.startswith(arrow) else shown
            total = arrow_w + icon_side + (gap + fm.horizontalAdvance(rest) if rest else 0)
            x = top.center().x() - total / 2
            p.drawText(QRectF(x, top.top(), arrow_w, top.height()),
                       int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), arrow)
            x += arrow_w
            self._draw_icon(p, QRectF(x, top.center().y() - icon_side / 2, icon_side, icon_side), icon, text_color)
            if rest:
                p.drawText(QRectF(x + icon_side + gap, top.top(), top.right() - x - icon_side - gap, top.height()),
                           int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), rest)
        else:
            p.drawText(top, Qt.AlignmentFlag.AlignCenter, fm.elidedText(text, Qt.TextElideMode.ElideRight, w - 20))
        if show_keys:
            p.setFont(keys_font)
            p.setPen(text_color if d == self.fired else t.soft)
            p.drawText(QRectF(box.left() + 10, box.bottom() - kfm.height() - 8, w - 20, kfm.height()),
                       Qt.AlignmentFlag.AlignCenter, kfm.elidedText(keys, Qt.TextElideMode.ElideRight, w - 20))

    def _paint_picture(self, p: QPainter, size: int, t: RingTheme) -> None:
        """The trackball's picture beside the ring, on the same panel as the list."""
        pw = self.panel_width()
        x0 = 0 if self.panel_left else size
        panel = QRectF(x0 + 6, 4, pw - 12, size - 8)
        p.setPen(t.edge_pen(None, 2))
        p.setBrush(t.panel_fill(10))
        p.drawRoundedRect(panel, 14, 14)
        if self.buttons_title:
            head = self._font()
            head.setPointSizeF(max(7.0, size / 46) * self.text_scale)
            head.setBold(True)
            p.setFont(head)
            p.setPen(t.soft)
            p.drawText(QRectF(panel.left() + 12, panel.top() + 2, panel.width() - 24, size * 0.07),
                       Qt.AlignmentFlag.AlignVCenter, self.buttons_title)
        pm = self.picture
        top = panel.top() + size * 0.07
        p.drawPixmap(int(panel.left() + (panel.width() - pm.width() / pm.devicePixelRatio()) / 2),
                     int(top), pm)

    def _paint_buttons(self, p: QPainter, size: int, t: RingTheme) -> None:
        """The layer's button actions in a panel beside the ring."""
        pw = self.panel_width()
        x0 = 0 if self.panel_left else size
        n = len(self.buttons)
        row_h = min(size * 0.11, (size * 0.86) / max(1, n + 1))
        height = row_h * (n + 1) + 12
        top = (size - height) / 2
        panel = QRectF(x0 + 6, top, pw - 12, height)
        p.setPen(t.edge_pen(None, 2))
        p.setBrush(t.panel_fill())
        p.drawRoundedRect(panel, 14, 14)
        head = self._font()
        head.setPointSizeF(max(7.0, size / 46) * self.text_scale)
        head.setBold(True)
        small = self._font()
        small.setPointSizeF(max(6.5, size / 52) * self.text_scale)
        bold = self._font()
        bold.setPointSizeF(max(7.0, size / 44) * self.text_scale)
        bold.setBold(True)
        inner = panel.adjusted(12, 6, -12, -6)
        p.setFont(head)
        p.setPen(t.soft)
        p.drawText(QRectF(inner.left(), inner.top(), inner.width(), row_h), Qt.AlignmentFlag.AlignVCenter,
                   f"Buttons · {self.buttons_title}" if self.buttons_title else "Buttons")
        name_w = inner.width() * 0.42
        for i, (button, action, keys) in enumerate(self.buttons):
            y = inner.top() + row_h * (i + 1)
            p.setFont(small)
            p.setPen(_mix(t.text, t.back, 0.3))
            fm = QFontMetricsF(small)
            p.drawText(QRectF(inner.left(), y, name_w - 6, row_h), Qt.AlignmentFlag.AlignVCenter,
                       fm.elidedText(button, Qt.TextElideMode.ElideRight, name_w - 6))
            p.setFont(bold)
            p.setPen(t.text if action else t.faint)
            text = action or "—"
            if keys and keys != "Switch layer" and self.show_keys:
                text = f"{text} ({keys})" if action else keys
            fm = QFontMetricsF(bold)
            w = inner.width() - name_w
            p.drawText(QRectF(inner.left() + name_w, y, w, row_h), Qt.AlignmentFlag.AlignVCenter,
                       fm.elidedText(text, Qt.TextElideMode.ElideRight, w))


# ---------------------------------------------------------------------------
# Controller
# ---------------------------------------------------------------------------


class HudTray(QObject):
    """The guide's tray / menu-bar icon: show or pause the guide, its settings, quit. Hidden
    with show_icon off, and absent where the desktop has no tray (e.g. GNOME without an
    extension); the settings dialog in Kloopy still works there."""

    layer_result = pyqtSignal(bool, str)

    def __init__(self, ctl: "HudController", path: Path, app: QApplication, mode: str = "window") -> None:
        super().__init__(app)
        self._mode = mode
        from .app_icon import make_guide_icon

        self._ctl, self._path, self._dialog = ctl, path, None
        self._icon_on = make_guide_icon()
        self._icon_paused = QIcon(self._icon_on.pixmap(64, 64, QIcon.Mode.Disabled))
        self.icon = QSystemTrayIcon(self._icon_on, self)
        menu = QMenu()
        self.act_show = menu.addAction("Show the gesture guide")
        self.act_show.setCheckable(True)
        self.act_show.toggled.connect(self._toggle_shown)
        menu.addAction("Settings…").triggered.connect(self.open_settings)
        menu.addSeparator()
        # one icon for both: Kloopy's entries too; everything that writes stays in Kloopy
        menu.addAction("Open Kloopy").triggered.connect(self.open_kloopy)
        self._profiles_menu = QMenu("Switch Profile", menu)
        menu.addMenu(self._profiles_menu)
        menu.addSeparator()
        self._end_of_trackballs = menu.addSeparator()
        # one trackball: its entries right in the menu; several: a submenu each (_fill_trackballs)
        self._single = _TrackballEntries(self, menu, self._end_of_trackballs)
        self.act_learn, self.act_layer0 = self._single.act_learn, self._single.act_layer0
        self._layers_menu = self._single.layers_menu
        self._subs: List[Tuple[QAction, "_TrackballEntries"]] = []
        self._subs_key: Optional[tuple] = None
        ctl.learning_changed.connect(self._learning_changed)
        ctl.learning_result.connect(self._learning_result)
        self.layer_result.connect(self._layer_switched)
        menu.addAction("Quit the gesture guide").triggered.connect(app.quit)
        self._menu = menu  # keep it alive
        # names given in Kloopy meanwhile: read again whenever the menu opens
        menu.aboutToShow.connect(lambda: self.sync(self._ctl.settings))
        menu.aboutToShow.connect(self._fill_profiles)  # read when the menu opens: they change
        self.icon.setContextMenu(menu)
        self.icon.activated.connect(self._activated)
        self._layer_link: Optional[DeviceLink] = None  # the trackball whose layer the icon shows
        ctl.settings_applied.connect(self.sync)
        ctl.status.connect(lambda _text: self.sync(self._ctl.settings))
        ctl.layer_changed.connect(self._layer_changed)
        self.sync(ctl.settings)
        # "why does nothing happen": say so once if no trackball sends gesture events
        _timer(self, NOTHING_FOUND_MS, self._nothing_found, single=True).start()

    def sync(self, settings: HudSettings) -> None:
        self.act_show.blockSignals(True)
        self.act_show.setChecked(settings.enabled)
        self.act_show.blockSignals(False)
        self.icon.setToolTip(self.tooltip(settings))
        self.icon.setIcon(self._current_icon(settings))
        self._fill_trackballs()
        self.icon.setVisible(settings.show_icon)

    def _layer_changed(self, link: "DeviceLink") -> None:
        self._layer_link = link
        self.sync(self._ctl.settings)

    def _menu_link(self) -> Optional["DeviceLink"]:
        """The trackball the layer entries are for: the one used last, else the first."""
        links = getattr(self._ctl, "links", {}).values()
        return self._followed_link() or next((v for v in links if v is not None), None)

    def open_kloopy(self) -> None:
        """Kloopy's window; a running Kloopy comes to the front."""
        platform_support.start_detached(platform_support.kloopy_command())

    def _profile_entries(self) -> list:
        """Saved profiles (not backups), only for the models connected, or all when none is."""
        from . import profile_library
        from .profiles import ProfileStore

        try:
            entries = profile_library.entries(ProfileStore())
        except Exception as exc:
            log.warning("Can't read the profiles: %s", exc)
            return []
        models = {l.device.model.model_id for l in self._live_links()}
        return [e for e in entries if not models or e.device in models]

    def _fill_profiles(self) -> None:
        """"Switch Profile": Kloopy writes it (backup, checks, Undo, and which trackball when
        several fit); the guide only asks it to, with the profile's file name."""
        command = getattr(platform_support, "switch_profile_command", None)
        entries = self._profile_entries() if command is not None else []
        self._profiles_menu.clear()
        for e in entries:
            self._profiles_menu.addAction(e.name.replace("&", "&&")).triggered.connect(
                lambda _c=False, name=e.path.name: platform_support.start_detached(
                    platform_support.switch_profile_command(name)))
        if not entries:
            act = self._profiles_menu.addAction("(No saved profiles)" if command is not None
                                                else "(Needs a newer Kloopy)")
            act.setEnabled(False)

    def _live_links(self) -> List["DeviceLink"]:
        links = getattr(self._ctl, "links", {})
        live = [v for v in links.values() if v is not None]
        return sorted(live, key=lambda l: (link_label(links, l).casefold(), l.key))

    def _fill_trackballs(self) -> None:
        """One trackball (or none): its entries in the menu itself, as before. Several: a
        submenu each, by name, with the same entries; rebuilt only when the trackballs or
        their names change (rebuilding would close an open menu)."""
        links = getattr(self._ctl, "links", {})
        live = self._live_links()
        several = len(live) > 1
        for act in (self.act_learn, self.act_layer0, self._layers_menu.menuAction()):
            act.setVisible(not several)
        if not several:
            self._drop_subs()
            self._single.fill(live[0] if live else None)
            return
        key = tuple((l.key, link_label(links, l)) for l in live)
        if key != self._subs_key:
            self._drop_subs()
            self._subs_key = key
            for link in live:
                sub = QMenu(link_label(links, link).replace("&", "&&"), self._menu)
                entries = _TrackballEntries(self, sub, None)
                self._subs.append((self._menu.insertMenu(self._end_of_trackballs, sub), entries))
                entries.sub = sub
        for (_act, entries), link in zip(self._subs, live):
            entries.fill(link)

    def _drop_subs(self) -> None:
        for act, entries in self._subs:
            self._menu.removeAction(act)
            entries.sub.deleteLater()
        self._subs, self._subs_key = [], None

    def _entries(self) -> List["_TrackballEntries"]:
        return [self._single] + [e for _a, e in self._subs]

    def go_to_layer(self, layer: int, link: Optional["DeviceLink"] = None) -> None:
        """In the background, over an own connection: the reader thread owns the link's."""
        from . import live_layer

        link = link or self._menu_link()
        path = getattr(link.device, "device_path", None) if link is not None else None

        def work():
            try:
                res = live_layer.go_to_layer(layer, path=path)
            except Exception as exc:
                res = (False, str(exc))
            self.layer_result.emit(*res)

        threading.Thread(target=work, daemon=True).start()

    def _learn_clicked(self, link: Optional["DeviceLink"], checked: bool) -> None:
        """The tick follows the firmware's events, not the click: it ends the mode itself too."""
        self._learning_changed()
        self._ctl.set_learning(link or self._menu_link(), checked)

    def _learning_changed(self, _on: bool = False) -> None:
        for entries in self._entries():
            entries.tick()

    def _learning_result(self, ok: bool, text: str) -> None:
        if not ok:
            self.icon.showMessage("Kloopy gesture guide", text, QSystemTrayIcon.MessageIcon.Warning, 10000)

    def _layer_switched(self, ok: bool, text: str) -> None:
        if not ok:
            self.icon.showMessage("Kloopy gesture guide", text, QSystemTrayIcon.MessageIcon.Warning, 10000)

    def _followed_link(self) -> Optional["DeviceLink"]:
        link = self._layer_link
        return link if link is not None and self._ctl.links.get(link.key) is link else None

    def _current_icon(self, settings: HudSettings) -> QIcon:
        icon = self._base_icon(settings)
        if not settings.enabled:
            return icon
        mode = next((v.ball_mode for v in getattr(self._ctl, "links", {}).values()
                     if v is not None and getattr(v, "ball_mode", 0)), 0)
        if not mode:
            return icon
        key = (id(icon), mode)
        if getattr(self, "_mode_icon_key", None) != key:
            self._mode_icon_key, self._mode_icon = key, _with_mark(icon, BALL_MODE_MARKS.get(mode, "•"))
        return self._mode_icon

    def _base_icon(self, settings: HudSettings) -> QIcon:
        if not settings.enabled:
            return self._icon_paused
        link = self._followed_link()
        if settings.tray_layer and link is not None:
            from .app_icon import make_layer_icon

            layer = link.active_layer
            key = (layer, link.layer_color(layer))
            if getattr(self, "_layer_icon_key", None) != key:
                self._layer_icon_key, self._layer_icon = key, make_layer_icon(*key)
            return self._layer_icon
        return self._icon_on

    def tooltip(self, settings: HudSettings) -> str:
        if not settings.enabled:
            return "Kloopy gesture guide (paused)"
        n = getattr(self._ctl, "live_count", None)
        if n is None:
            return "Kloopy gesture guide"
        if n == 0:
            return ("Kloopy gesture guide: no trackball with gesture events "
                    "(firmware without the guide option?)")
        text = f"Kloopy gesture guide: {n} trackball{'s' if n != 1 else ''} with gesture events"
        links = getattr(self._ctl, "links", {})
        for other in (v for v in links.values() if v is not None and getattr(v, "ball_mode", 0)):
            text += (f"\n{link_label(links, other)}: {BALL_MODE_NAMES.get(other.ball_mode, 'Ball mode')} on"
                     " (any button ends it)")
        link = self._followed_link()
        if link is not None:
            layer = link.active_layer
            text += f"\n{link_label(self._ctl.links, link)}: L{layer} · {link.layer_title(layer)}"
        return text

    def _nothing_found(self) -> None:
        if (self._ctl.settings.enabled and self.icon.isVisible()
                and getattr(self._ctl, "live_count", 1) == 0):
            self.icon.showMessage(
                "Kloopy gesture guide",
                "No trackball with gesture events found. The guide needs Kloopy firmware with "
                "“On-screen gesture guide support” (on by default since 0.3.0).",
                QSystemTrayIcon.MessageIcon.Information, 8000)

    def _toggle_shown(self, on: bool) -> None:
        s = load_settings(self._path)
        s.enabled = on
        save_settings(s, self._path)  # the file watcher applies it (and Kloopy's dialog sees it)
        self._ctl.apply_settings(s)

    def _activated(self, reason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.open_settings()

    def _forget_dialog(self, *_args) -> None:
        self._dialog = None

    def open_settings(self) -> None:
        """Kloopy's guide settings. Usually in this process: no second program (on Windows a
        source checkout would open a console for it), and the file watcher applies the
        result. In layer-shell mode every window of this process becomes a layer-shell
        surface (QT_WAYLAND_SHELL_INTEGRATION is set for the whole process), so the dialog
        would come up unplaced, full screen on some monitor (reported on KDE): there it
        opens as `kloopy --hud-settings`, a normal window in a process of its own."""
        if self._mode == "layer-shell":
            platform_support.start_detached(platform_support.hud_settings_command())
            return
        from .hud_settings_dialog import HudSettingsDialog

        if self._dialog is not None and self._dialog.isVisible():
            self._dialog.raise_()
            self._dialog.activateWindow()
            return
        self._dialog = HudSettingsDialog(settings_path=self._path, running=lambda: True,
                                         start=lambda: None)
        self._dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        # Qt deletes it on close: forget it then, or the next open touches a deleted object
        # (an exception in a Qt slot aborts the guide; seen on Windows)
        self._dialog.destroyed.connect(self._forget_dialog)
        self._dialog.show()
        self._dialog.raise_()
        self._dialog.activateWindow()


def _with_mark(icon: QIcon, letter: str) -> QIcon:
    """The tray icon with a small round mark in a corner: a ball mode is on."""
    pm = icon.pixmap(64, 64)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    box = QRectF(34, 34, 29, 29)
    p.setPen(QPen(QColor("#111111"), 3))
    p.setBrush(QColor("#ffd166"))
    p.drawEllipse(box)
    font = QFont()
    font.setBold(True)
    font.setPixelSize(20)
    p.setFont(font)
    p.setPen(QColor("#111111"))
    p.drawText(box, int(Qt.AlignmentFlag.AlignCenter), letter)
    p.end()
    return QIcon(pm)


class _TrackballEntries:
    """One trackball's entries in the tray menu: Learn gestures, Back to layer 0, Go to layer.
    Put into `menu` before `before` (None: at the end)."""

    def __init__(self, tray: "HudTray", menu: QMenu, before: Optional[QAction]) -> None:
        self.tray, self.link, self.shown = tray, None, None
        self.sub: Optional[QMenu] = None
        self.act_learn = QAction("Learn gestures", menu)
        self.act_learn.setCheckable(True)
        self.act_learn.triggered.connect(lambda checked: tray._learn_clicked(self.link, checked))
        self.act_layer0 = QAction("Back to layer 0 (drag scroll off)", menu)
        self.act_layer0.triggered.connect(lambda: tray.go_to_layer(0, self.link))
        self.layers_menu = QMenu("Go to layer", menu)
        for act in (self.act_learn, self.act_layer0):
            menu.insertAction(before, act) if before is not None else menu.addAction(act)
        if before is not None:
            menu.insertMenu(before, self.layers_menu)
        else:
            menu.addMenu(self.layers_menu)

    def fill(self, link: Optional["DeviceLink"]) -> None:
        self.link = link
        shown = [f"{i} · {link.layer_title(i)}".replace("&", "&&") for i in range(len(link.keymap))] if link else []
        if shown != self.shown:  # only then: rebuilding would close an open menu
            self.shown = shown
            self.layers_menu.clear()
            for i, text in enumerate(shown):
                self.layers_menu.addAction(text).triggered.connect(
                    lambda _c=False, i=i: self.tray.go_to_layer(i, self.link))
            self.layers_menu.setEnabled(bool(shown))
        self.tick()

    def tick(self) -> None:
        is_learning = getattr(self.tray._ctl, "is_learning", None)
        on = self.link is not None and is_learning is not None and is_learning(self.link)
        self.act_learn.blockSignals(True)
        self.act_learn.setChecked(on)
        self.act_learn.blockSignals(False)


def _timer(parent: QObject, ms: int, slot, single: bool = False) -> QTimer:
    t = QTimer(parent)
    t.setInterval(ms)
    t.setSingleShot(single)
    t.timeout.connect(slot)
    return t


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


class HudController(QObject):
    """Links trackballs, turns their gesture events into the ring's behaviour."""

    status = pyqtSignal(str)
    settings_applied = pyqtSignal(object)  # HudSettings, for the tray icon
    layer_changed = pyqtSignal(object)     # DeviceLink whose active layer changed (tray)
    learning_changed = pyqtSignal(bool)    # some trackball is in learn mode (AUTO_LEARN/PRACTICE)
    learning_result = pyqtSignal(bool, str)  # set_learning: (ok, message for the tray)

    def __init__(
        self,
        ring: GestureRing,
        cursor,
        settings: Optional[HudSettings] = None,
        open_devices: Callable[[Dict[str, Optional[DeviceLink]]], List[DeviceLink]] = _open_real_devices,
        present_keys: Optional[Callable[[], set]] = None,
    ) -> None:
        super().__init__()
        self.ring = ring
        self.cursor = cursor
        self.settings = settings or HudSettings()
        self._open_devices = open_devices
        self._present_keys = present_keys
        self.links: Dict[str, Optional[DeviceLink]] = {}
        self._active: Optional[DeviceLink] = None  # the trackball whose gesture is open
        self._pos: Optional[QPoint] = None
        self._pos_ready = False
        self._delay_done = False
        self._shown = False

        self.readers: Dict[str, LinkReader] = {}  # links whose device a reader thread owns
        self._poll = _timer(self, IDLE_POLL_MS, self.poll)
        self._renew = _timer(self, RENEW_MS, self.renew)
        self._scan = _timer(self, SCAN_MS, self.scan)
        self._delay = _timer(self, self.settings.delay_ms, self._delay_elapsed, single=True)
        self._flash = _timer(self, FLASH_MS, self._flash_done, single=True)
        # a ring held open (gestures without a held button): from open_held to close_held
        self._held: Optional[DeviceLink] = None
        self._held_layer = 0
        self._auto_seen: Dict[str, tuple] = {}  # last EVT_GESTURE_AUTO per trackball (repeats)
        self._auto_mode: Dict[str, int] = {}    # its AUTO_* now
        self._idle = _timer(self, HELD_IDLE_MS, self._held_idle, single=True)
        # Kloopy's training asks for quiet ("pause", renewed every few seconds)
        self._pause_until = 0.0
        self._unpause = _timer(self, PAUSE_S * 1000, self._pause_over, single=True)
        self._message = _timer(self, self.settings.action_message_ms, self.ring.fade_out, single=True)
        self.icons = None          # ring_icons.IconLoader, made when icons are switched on
        self._icon_target = None   # (link, layer) the ring's icons are for

    def start(self) -> None:
        if not self.settings.enabled:  # paused: no trackball opened, no events asked for
            return
        self._running = True
        self.scan()
        self._scan.start()

    def stop(self, wait: bool = False) -> None:
        """Release every trackball. Reader threads close their device themselves (within
        HIDAPI_WAIT_MAX_S on hidapi); with `wait` (quitting) this waits for them."""
        self._running = False
        for t in (self._poll, self._renew, self._scan, self._delay, self._flash, self._idle, self._message):
            t.stop()
        self._held = self._active = None
        self._auto_seen.clear()
        self._set_auto_mode(None, AUTO_OFF)
        readers, self.readers = self.readers, {}
        for reader in readers.values():
            reader.request_stop()
        for key, link in self.links.items():
            if link is not None and key not in readers:
                link.stop()
        self.links.clear()
        if wait:  # quitting: every thread must be done before Python tears down
            for reader in list(readers.values()) + getattr(self, "_stopping", []):
                reader.wait(3000)
            self._stopping = []
        else:
            # keep them alive until they finish (they close their device themselves)
            self._stopping = [r for r in getattr(self, "_stopping", []) if not r.isFinished()]
            self._stopping += list(readers.values())
        self.ring.hide()

    def apply_settings(self, settings: HudSettings) -> None:
        self.settings = settings
        self.ring.apply_look(settings)
        for link in self.links.values():
            if link is not None:
                link.want_icons = settings.icons != "names"
        if self.icons is not None:
            self.icons.forget()  # the user may have chosen other icons meanwhile
        self._apply_icons()
        if not settings.enabled:
            self._cancel()
        else:
            shown = self._held or self._active
            if shown is not None and not self.settings_for(shown).trackball_on:
                self._cancel()  # the guide was switched off for the trackball whose ring is up
        # paused: release the trackballs, so they stop sending events; resumed: open them again
        if settings.enabled and not getattr(self, "_running", False):
            self.start()
        elif not settings.enabled and getattr(self, "_running", False):
            self.stop()
        self.settings_applied.emit(settings)

    # -- devices --

    def scan(self) -> None:
        for link in self._open_devices(self.links):
            self.links[link.key] = link
            link.want_icons = self.settings.icons != "names"
            link.keep_lease = self.paused
            for old in getattr(self, "_stopping", []):
                if old.link.key == link.key:
                    # a reader of the same trackball still on its way out (hidapi can't be
                    # woken): its release would end the lease just asked for
                    old.link.keep_lease = True
            self.layer_changed.emit(link)  # the tray shows its layer from the start
            if hasattr(link.device, "wait_event"):  # a real device: its own reader thread
                reader = LinkReader(link)
                reader.event.connect(self._on_reader_event)
                reader.lost.connect(self._on_reader_lost)
                reader.labels.connect(self._on_reader_labels)
                reader.layer.connect(self._on_reader_layer)
                self.readers[link.key] = reader
                reader.start()
        polled = any(v is not None and k not in self.readers for k, v in self.links.items())
        for t in (self._poll, self._renew):  # only links without a reader thread are polled
            if polled and not t.isActive():
                t.start()
            elif not polled:
                t.stop()
        self._forget_unplugged()
        live = sum(1 for v in self.links.values() if v is not None)
        self.live_count = live
        text = f"{live} trackball(s) with gesture events"
        if text != getattr(self, "_last_status", None):  # scans repeat every few seconds
            self._last_status = text
            self.status.emit(text)

    def _on_reader_event(self, key: str, payload) -> None:
        ev, read_at = payload if isinstance(payload, tuple) else (payload, None)
        link = self.links.get(key)
        if link is None:
            return
        if read_at is not None and link is self._active:
            # how long the event waited between the reader and here (a backlog shows here)
            self._stats["delay"] = max(self._stats.get("delay", 0.0), time.monotonic() - read_at)
        self.handle(link, ev)

    def settings_for(self, link: Optional[DeviceLink]) -> HudSettings:
        """The settings for this trackball (its own values on top of those for all)."""
        return self.settings.for_trackball(getattr(link, "serial", "") or "") if link else self.settings

    def _use(self, link: DeviceLink) -> HudSettings:
        """Before the ring shows for `link`: its size and placement (never while it is on
        screen: a held ring keeps its trackball's until it closes)."""
        eff = self.settings_for(link)
        if not self.ring.isVisible():
            if self.ring.ring_size != eff.size:
                self.ring.set_ring_size(eff.size)
            self.ring.offset = eff.offset
        return eff

    def _set_panel(self, link: DeviceLink, layer: int) -> None:
        """The panel beside the ring, as the settings want it: off, a list, or a picture."""
        mode = self.settings_for(link).buttons
        if mode == "picture":
            self.ring.set_buttons([], link.layer_title(layer),
                                  picture=lambda w, h: link.picture(layer, w, h, self.ring.theme()))
        else:
            self.ring.set_buttons(link.buttons_for(layer) if mode == "gestures" else [],
                                  link.layer_title(layer))

    def _on_reader_layer(self, key: str) -> None:
        link = self.links.get(key)
        if link is not None:
            self.layer_changed.emit(link)

    def _on_reader_labels(self, key: str) -> None:
        """Fresh labels for the trackball whose gesture is open: show them."""
        link = self.links.get(key)
        if link is None or (link is not self._active and link is not self._held):
            return
        self._show_layer(link, getattr(self, "_active_layer", 0))
        said = getattr(self, "_long_said", None)
        if said is not None and said[0] is link:  # the outer band too: it was made from the old ones
            self._set_long(*said)

    def _set_long(self, link: DeviceLink, layer: int, ev: GestureEvent) -> None:
        """The outer band from START/AUTO: the firmware says from where a flick is long and
        which directions have a long action now; older firmware says 0 (no band)."""
        self._long_said = (link, layer, ev)
        if ev.long_from and ev.long_dirs and link.long is not None:
            self.ring.set_long(link.long_labels_for(layer, ev.long_dirs))
        else:
            self.ring.set_long([])
        if self.settings.icons != "names" and self.icons is None and self.ring.long_labels:
            self._apply_icons()  # makes the loader, then the band's icons
        else:
            self._apply_long_icons()

    def _on_ball_mode(self, link: DeviceLink, ev: GestureEvent) -> None:
        """The ball scrolls, drags or zooms instead of moving the pointer (BALL_*), or is the
        pointer again (0). A short message when one goes on, and the tray icon's mark. It is
        sent again after each lease while on: the same mode changes nothing."""
        if ev.ball == link.ball_mode:
            return
        link.ball_mode = ev.ball
        self.layer_changed.emit(link)  # the tray icon and its tooltip
        if not ev.ball or self.paused or not self.settings.enabled:
            return
        if not self.settings_for(link).trackball_on or self._ring_busy():
            return
        name = BALL_MODE_NAMES.get(ev.ball, "Ball mode")
        rest = f", or {ev.idle_s} s at rest" if ev.idle_s else ""
        self._show_message(f"{name} on: any button ends it{rest}", None, BALL_MESSAGE_MS, link)

    def _show_layer(self, link: DeviceLink, layer: int) -> None:
        """The ring's labels, colour, name and panel for `layer` of `link`."""
        self._active_layer = layer
        self.ring.set_labels(link.labels_for(layer), link.four_way, link.title_for(layer))
        self.ring.set_layer_color(link.layer_color(layer) if self.settings.layer_border else None)
        self.ring.set_layer(layer, link.layer_names.get(layer, ""), link.layer_color(layer))
        self._set_panel(link, layer)
        self._icon_target = (link, layer)
        self._apply_icons()

    def _apply_icons(self, *_args) -> None:
        """The ring's icons for the link and layer it shows: the first of each direction's
        candidates that has an image; the others load meanwhile, and the name shows until then."""
        target = self._icon_target
        if self.settings.icons == "names" or target is None:
            self.ring.set_icons([])
            self.ring.set_long_icons([])
            return
        if self.icons is None:
            from .ring_icons import IconLoader

            self.icons = IconLoader(parent=self)
            self.icons.changed.connect(self._apply_icons)
        link, layer = target
        entries = icon_entries(link, layer, self.icons)
        if entries != getattr(self.ring, "icons", None):
            self.ring.set_icons(entries)
        self._apply_long_icons()

    def _apply_long_icons(self) -> None:
        """The outer band's icons, for the long flicks the firmware named at the start."""
        said = getattr(self, "_long_said", None)
        if self.settings.icons == "names" or self.icons is None or said is None or not self.ring.long_labels:
            self.ring.set_long_icons([])
            return
        link, layer, ev = said
        entries = icon_entries(link, layer, self.icons, link.long_icon_candidates(layer, ev.long_dirs))
        if entries != self.ring.long_icons:
            self.ring.set_long_icons(entries)

    def _on_reader_lost(self, key: str, reason: str) -> None:
        reader = self.readers.pop(key, None)
        if reader is not None:
            # it emitted "lost" on its way out: let it finish before the last reference
            # goes, or Qt aborts the process ("QThread: Destroyed while thread is still
            # running"; showed up as a rare crash in the tests, would hit on unplugging)
            reader.wait(3000)
        self._drop(key, Exception(reason))

    def _forget_unplugged(self) -> None:
        """Forget "no events" verdicts for unplugged trackballs, for another trackball at the
        same port, and after NO_EVENTS_RECHECK_S, so a reflashed or swapped one is tried again."""
        try:
            present = self._present_keys() if self._present_keys else _present_paths()
        except Exception:
            return
        now = time.monotonic()
        for key in [k for k, v in self.links.items() if v is None]:
            serial, since = _NO_EVENTS.get(key, ("", now))
            other = isinstance(present, dict) and key in present and present[key] != serial
            if key not in present or other or now - since > NO_EVENTS_RECHECK_S:
                del self.links[key]
                _NO_EVENTS.pop(key, None)

    def _drop(self, key: str, exc: Exception) -> None:
        link = self.links.pop(key, None)
        log.info("Trackball %s gone: %s", link.log_name() if link is not None else "", exc)
        self._auto_seen.pop(key, None)
        if self._auto_mode.pop(key, AUTO_OFF) in LEARN_HINTS:
            self.learning_changed.emit(self.learning)
        if link is not None:
            try:
                link.device.close()
            except Exception:
                pass
            if link is self._active or link is self._held:
                was_held = link is self._held
                self._cancel()
                if was_held:
                    self._open_waiting_held()

    def settings_folder_changed(self) -> None:
        """Something in Kloopy's settings folder changed, such as the keyboard layout for
        shortcuts: the next gesture reads the labels again, whatever their age. Kloopy writes
        the layout first and the keys right after, so a read in between could pair old keys
        with the new layout; reading at the gesture (and again at the one after, as the age
        check allows) catches up. A trackball without a reader thread is read here at once,
        as this thread owns it."""
        for key, link in list(self.links.items()):
            if link is None:
                continue
            link.labels_at = 0.0
            if key not in self.readers and link.apply_key_layout():
                try:
                    link.refresh_labels()
                except Exception as exc:
                    self._drop(key, exc)
                    continue
                self._on_reader_labels(key)

    def renew(self) -> None:
        for key, link in list(self.links.items()):
            if link is None or key in self.readers:
                continue
            try:
                if link.renew():
                    self.layer_changed.emit(link)
            except Exception as exc:
                self._drop(key, exc)

    def poll(self) -> None:
        for key, link in list(self.links.items()):
            if link is None or key in self.readers:
                continue
            try:
                events = link.poll()
            except Exception as exc:
                self._drop(key, exc)
                continue
            for ev in events:
                self.handle(link, ev)

    # -- gestures --

    @property
    def paused(self) -> bool:
        """Kloopy's training runs: show nothing (see pause)."""
        return time.monotonic() < getattr(self, "_pause_until", 0.0)

    def pause(self, seconds: float = PAUSE_S) -> None:
        """Show nothing for `seconds`: no ring, no messages, no learn ring. The event lease
        keeps running (Kloopy's training uses it too; the guide won't end it, not even when it
        quits meanwhile) and the trackball's modes stay as they are. Sent again every few
        seconds; when that stops, the guide is back by itself."""
        first = not self.paused
        self._pause_until = time.monotonic() + seconds
        self._unpause.start(int(seconds * 1000))
        for link in self.links.values():
            if link is not None:
                link.keep_lease = True
        if first:
            log.info("Paused for Kloopy's training")
            for t in (self._delay, self._flash, self._message, self._idle):
                t.stop()
            self._held = self._active = None
            self._pending_message = None
            self.ring.clear_message()
            self.ring.hide()

    def _pause_over(self) -> None:
        if self.paused:  # renewed meanwhile
            self._unpause.start(max(1, int((self._pause_until - time.monotonic()) * 1000)))
            return
        for link in self.links.values():
            if link is not None:
                link.keep_lease = False
        log.info("Training over: the gesture guide shows again")

    def handle(self, link: DeviceLink, ev: GestureEvent) -> None:
        if ev.kind == EVT_BALL_MODE:
            self._on_ball_mode(link, ev)
            return
        if ev.kind == EVT_LAYER:  # before everything: it may come during any gesture
            self._on_layer_event(link, ev)
            return
        if ev.kind == EVT_GESTURE_AUTO:
            self._on_auto(link, ev)
            return
        if ev.kind == EVT_GESTURE_END:
            self._note_copy(link, ev)
        if self.paused:
            return  # the training shows the gestures
        if self._held is not None:
            if link is self._held:
                self._held_event(link, ev)
            return  # while one trackball holds the ring open, the others wait
        if ev.kind == EVT_GESTURE_START:
            self._begin(link, ev)
        elif link is not self._active:
            return
        elif ev.kind == EVT_GESTURE_MOVE:
            self._stats["moves"] = self._stats.get("moves", 0) + 1
            self.ring.move_to(ev.x, ev.y, ev.direction, ev.is_long)
        elif ev.kind == EVT_GESTURE_END:
            self._end(ev)

    def _begin(self, link: DeviceLink, ev: GestureEvent) -> None:
        eff = self.settings_for(link)
        if not self.settings.enabled or not eff.trackball_on:
            return
        self._message.stop()
        self._pending_message = None
        self.ring.clear_message()  # a new gesture replaces the message at once
        self.ring.set_hint(())  # a learn ring's line doesn't belong to this one
        self._flash.stop()
        self._active = link
        self._active_layer = ev.layer
        self._stats = {}
        self.ring.paint_max = 0.0
        self.ring.paints = 0
        if ev.layer != link.active_layer:  # a gesture tells the layer too: no need to wait
            link.active_layer = ev.layer
            self.layer_changed.emit(link)
        self._began_at = time.monotonic()
        self._poll.setInterval(POLL_MS)  # follow the ball closely until the gesture ends
        self._show_layer(link, ev.layer)
        self._set_long(link, ev.layer, ev)
        self.ring.begin(ev.threshold)
        self._shown = self._pos_ready = self._delay_done = False
        self._pos = None
        eff = self._use(link)
        self._delay.start(eff.delay_ms)
        if eff.position == "pointer":
            self.cursor.request(self._got_pos)
        else:
            self._got_pos(None)

    def _got_pos(self, pos: Optional[QPoint]) -> None:
        if self._active is None:
            return
        self._pos, self._pos_ready = pos, True
        self._maybe_show()

    def _delay_elapsed(self) -> None:
        self._delay_done = True
        self._maybe_show()

    def _maybe_show(self) -> None:
        if self._active is not None and self._pos_ready and self._delay_done and not self._shown:
            self._shown = True
            self.ring.show_at(self._pos)

    def _end(self, ev: GestureEvent) -> None:
        self._delay.stop()
        link, was_active = self._active, self._active is not None
        self._active = None
        self._poll.setInterval(IDLE_POLL_MS)
        if was_active:
            self._log_gesture(ev)
        if not self._shown:  # quick gesture: the ring never appeared
            if link is not None:
                self._show_action_message(link, ev)
            if self.ring.showing_ring():
                # the ring of the gesture before (its flash was cut short by this one's start)
                self.ring.fade_out()
            return
        if ev.direction != GESTURE_NONE and ev.direction < 8:
            self.ring.flash(ev.direction, ev.is_long)
            self._flash.start()
        else:
            self.ring.fade_out()

    def _log_gesture(self, ev: GestureEvent) -> None:
        """One line per gesture in the guide's log, so a ring that didn't appear can be
        explained afterwards (it ended before the delay, no pointer position yet, …)."""
        ms = round((time.monotonic() - getattr(self, "_began_at", time.monotonic())) * 1000)
        fired = f"direction {ev.direction}" if ev.direction != GESTURE_NONE and ev.direction < 8 else "no direction"
        if self._shown:
            why = "ring shown"
        elif not self._delay_done:
            why = f"ring not shown (ended before the {self.settings.delay_ms} ms delay)"
        elif not self._pos_ready:
            why = "ring not shown (no pointer position yet)"
        else:
            why = "ring not shown"
        st = getattr(self, "_stats", {})
        log.info("Gesture of %d ms, %s: %s; %d moves, longest wait %.0f ms, %d redraws, longest %.1f ms",
                 ms, fired, why, st.get("moves", 0), st.get("delay", 0.0) * 1000,
                 getattr(self.ring, "paints", 0), getattr(self.ring, "paint_max", 0.0) * 1000)

    def _on_layer_event(self, link: DeviceLink, ev: GestureEvent) -> None:
        """The trackball's layer changed (firmware with EVT_LAYER): the tray at once, the
        open ring's labels, and the layer's name briefly if the settings want it."""
        if ev.layer != link.active_layer:
            link.active_layer = ev.layer
            self.layer_changed.emit(link)
        if self._held is link and ev.layer != self._held_layer:
            self._held_layer = ev.layer
            self._show_layer(link, ev.layer)
        elif self._active is link and ev.layer != getattr(self, "_active_layer", 0):
            # changed during a gesture (a layer key held meanwhile): the open ring follows
            self._show_layer(link, ev.layer)
            said = getattr(self, "_long_said", None)
            if said is not None and said[0] is link:
                # the firmware told the long directions for the old layer: take every
                # direction that has a long action on the new one
                self._set_long(link, ev.layer, replace(said[2], long_dirs=frozenset(range(8))))
        if self.paused:
            return  # the tray follows the layer; nothing shows
        eff = self.settings_for(link)
        mode = eff.layer_message
        if mode == "off" or (mode == "wheel" and not ev.by_wheel) or not self.settings.enabled \
                or not eff.trackball_on:
            return
        if self._ring_busy():
            if self._flash.isActive() and self._held is None and self._active is None:
                # a flash finishing (e.g. the gesture that left a layer with ball gestures):
                # the message follows it instead of being lost
                self._pending_message = (link.layer_title(ev.layer), link.layer_color(ev.layer),
                                         eff.layer_message_ms, link)
            return  # a ring open, held or on its way wins: no message over it
        # always in its colour: `layer_border` is about the ring's edge, this is about the layer
        self._show_message(link.layer_title(ev.layer), link.layer_color(ev.layer), eff.layer_message_ms, link)

    def _show_message(self, text: str, color: Optional[str], ms: int, link: Optional[DeviceLink] = None) -> None:
        """One message at a time: the newer replaces it in place and its time restarts.
        Shown where the ring would be: at the pointer (asked for if not shown yet) or centred."""
        self._pending_message = None

        def show(pos: Optional[QPoint]) -> None:
            if self._ring_busy():
                return  # something started while the pointer was asked for
            self.ring.set_layer_color(color)
            self.ring.show_message(text, pos)
            self._message.start(ms)

        if self.ring.isVisible():
            show(None)  # in place: no position needed
            return
        eff = self._use(link) if link is not None else self.settings
        if eff.position != "pointer":
            show(None)  # centred
        else:
            self.cursor.request(show)

    def _ring_busy(self) -> bool:
        """The ring is in use: held open, a gesture on its way, or a fired direction still
        lit. A ring that is only fading out isn't: a message replaces it at once."""
        return self._held is not None or self._active is not None or self._flash.isActive()

    # -- "Copied" --

    def attach_clipboard(self, watcher) -> None:
        """A ClipboardWatcher: its `changed` says the clipboard changed (never what it holds)."""
        self._clipboard = watcher
        watcher.changed.connect(self._clipboard_changed)

    def _note_copy(self, link: DeviceLink, ev: GestureEvent) -> None:
        """A gesture that sent Copy: a clipboard change in the next moment is the trackball's."""
        if not (ev.sent and 0 <= ev.direction < 8):
            return
        code = link.action_code(link.active_layer, ev.direction, ev.is_long)
        if is_copy_code(code):
            self._copy_from = (link, time.monotonic() + COPY_WINDOW_S)

    def _clipboard_changed(self) -> None:
        """The clipboard really changed (a Ctrl+C in a terminal that copies nothing doesn't
        count): "Copied", as the settings want it. One message: it replaces an action message
        in place; never over a ring in use, never during the training's pause."""
        mode = self.settings.copied_message
        link, until = getattr(self, "_copy_from", (None, 0.0))
        self._copy_from = (None, 0.0)
        ours = link is not None and time.monotonic() < until and self.links.get(link.key) is link
        if mode == "off" or (mode == "trackball" and not ours):
            return
        if not self.settings.enabled or self.paused or self._ring_busy():
            return
        if ours and not self.settings_for(link).trackball_on:
            return
        self._show_message("Copied", None, self.settings.copied_message_ms, link if ours else None)

    def _show_action_message(self, link: DeviceLink, ev: GestureEvent) -> None:
        """"→ Next Desktop" for a moment, when the settings want it and the gesture sent
        something; the same labels and names as the ring."""
        eff = self.settings_for(link)
        if not (eff.action_message and ev.sent and 0 <= ev.direction < 8):
            return
        layer = getattr(self, "_active_layer", 0)
        labels = link.long_labels_for(layer, {ev.direction}) if ev.is_long else link.labels_for(layer)
        name = labels[ev.direction][0] if ev.direction < len(labels) else ""
        if not name:
            return
        color = link.layer_color(self._active_layer) if self.settings.layer_border else None
        self.ring.set_layer_color(color)
        self.ring.show_message(f"{GESTURE_ARROWS[ev.direction]} {name}", self._pos if self._pos_ready else None)
        self._message.start(eff.action_message_ms)

    def _cancel(self) -> None:
        self._message.stop()
        self._pending_message = None
        self.ring.clear_message()
        self._delay.stop()
        self._idle.stop()
        self._active = self._held = None
        self._poll.setInterval(IDLE_POLL_MS)
        self.ring.fade_out()

    def _flash_done(self) -> None:
        """The fired direction has been lit long enough: back to rest in a ring held open,
        else (and after close_held during the flash) fade out."""
        if self._held is not None:
            self.ring.rest()
        elif getattr(self, "_pending_message", None):
            self._show_message(*self._pending_message)  # replaces the ring where it is
        else:
            self.ring.fade_out()

    # -- the ring held open --
    # open_held/close_held don't care what holds the ring open: today the firmware's
    # gestures without a held button (EVT_GESTURE_AUTO); a practice mode could reuse them.

    def _on_auto(self, link: DeviceLink, ev: GestureEvent) -> None:
        """The firmware's gestures without a held button: on (until off, or for one flick),
        off, or the layer while on. It repeats after every lease: same content, nothing to do."""
        seen = (ev.auto, ev.layer, ev.flags)
        if self._auto_seen.get(link.key) == seen:
            return
        self._auto_seen[link.key] = seen
        self._set_auto_mode(link.key, ev.auto)
        if ev.layer != link.active_layer:
            link.active_layer = ev.layer
            self.layer_changed.emit(link)
        if self.paused:
            # a mode started meanwhile (the training's practice) is seen, but opens no ring,
            # not even after the pause: its repeats are the same, so they are skipped too
            return
        if ev.auto == AUTO_OFF:
            if self._held is link:
                self.close_held()
                self._open_waiting_held()
        elif self._held is link:
            if ev.layer != self._held_layer:
                self._held_layer = ev.layer
                self._show_layer(link, ev.layer)
            self._set_long(link, ev.layer, ev)
            self.ring.set_hint(LEARN_HINTS.get(ev.auto, ()))
        elif self._held is None:
            self.open_held(link, ev.layer, ev.threshold)
            self._set_long(link, ev.layer, ev)
            self.ring.set_hint(LEARN_HINTS.get(ev.auto, ()))

    # -- learn mode (the tray's "Learn gestures") --

    @property
    def learning(self) -> bool:
        return any(m in LEARN_HINTS for m in self._auto_mode.values())

    def is_learning(self, link: DeviceLink) -> bool:
        return self._auto_mode.get(link.key, AUTO_OFF) in LEARN_HINTS

    def _set_auto_mode(self, key: Optional[str], mode: int) -> None:
        """Remember a trackball's mode; learning_changed whenever one starts or stops learning
        (with several trackballs each has its own tick in the tray)."""
        before = {k for k, m in self._auto_mode.items() if m in LEARN_HINTS}
        if key is None:
            self._auto_mode.clear()
        else:
            self._auto_mode[key] = mode
        if {k for k, m in self._auto_mode.items() if m in LEARN_HINTS} != before:
            self.learning_changed.emit(self.learning)

    def set_learning(self, link: Optional[DeviceLink], on: bool) -> None:
        """Ask `link` to start (AUTO_LEARN, or AUTO_PRACTICE when the actions aren't to be
        carried out) or end learning. The answer comes as learning_result; the mode itself
        as EVT_GESTURE_AUTO, since the firmware also ends it on its own. A trackball with a
        reader thread gets an own short connection (the thread owns the link's), like
        live_layer.go_to_layer; it works while the guide's event lease runs."""
        if link is None or self.links.get(link.key) is not link:
            self.learning_result.emit(False, "No trackball with gesture events found.")
            return
        mode = AUTO_OFF if not on else (AUTO_LEARN if self.settings_for(link).learn_carry_out else AUTO_PRACTICE)
        name = link.device.model.short_name
        if link.key not in self.readers:
            try:
                ok = link.client.set_learning(mode)
            except Exception as exc:
                self.learning_result.emit(False, f"{name}: {exc}")
                return
            self.learning_result.emit(ok, learning_text(ok, name, on))
            return
        from . import live_layer

        path = getattr(link.device, "device_path", None)

        def work():
            try:
                res = live_layer.set_learning(mode, path=path)
            except Exception as exc:
                res = (False, f"{name}: {exc}")
            self.learning_result.emit(*res)

        threading.Thread(target=work, daemon=True).start()

    def _open_waiting_held(self) -> None:
        """Another trackball's mode stayed on while one held the ring (it waited): its turn now.
        Its repeats were already seen, so they won't open it by themselves."""
        for key, mode in self._auto_mode.items():
            other = self.links.get(key)
            if mode != AUTO_OFF and other is not None and other is not self._held:
                self.open_held(other, other.active_layer)
                self.ring.set_hint(LEARN_HINTS.get(mode, ()))
                return

    def open_held(self, link: DeviceLink, layer: int, threshold: int = 0) -> None:
        """Show the ring now (no delay) and keep it open until close_held. `threshold`: the
        flick distance for the circle; 0 keeps the last one known."""
        if not self.settings.enabled or not self.settings_for(link).trackball_on:
            return
        self._delay.stop()
        self._flash.stop()
        self._message.stop()
        self._pending_message = None
        self.ring.clear_message()
        self._held, self._held_layer, self._active = link, layer, None
        self.ring.set_hint(())   # the callers set the learn line again where it belongs
        self.ring.set_long([])   # another trackball's long flicks aren't this one's
        self._show_layer(link, layer)
        self.ring.begin(threshold or self.ring.threshold)
        self._shown = False
        eff = self._use(link)
        if eff.position == "pointer":  # the pointer stands still in this mode
            self.cursor.request(self._held_pos)
        else:
            self._held_pos(None)
        self._idle.start()

    def _held_pos(self, pos: Optional[QPoint]) -> None:
        if self._held is None or self._shown:
            return
        self._shown = True
        self.ring.show_at(pos)

    def close_held(self) -> None:
        """Fade the ring held open; a flash still running finishes first."""
        self._held = self._active = None
        self._idle.stop()
        self._poll.setInterval(IDLE_POLL_MS)
        if not self._flash.isActive():
            self.ring.fade_out()

    def _held_event(self, link: DeviceLink, ev: GestureEvent) -> None:
        """A gesture inside the ring held open: light it up, flash, back to rest. The ring
        stays where it is; no delay, no fade-out between gestures."""
        self._idle.start()
        self.ring.undim()
        if ev.kind == EVT_GESTURE_START:
            self._flash.stop()
            self._active = link
            self._stats = {}
            self._began_at = time.monotonic()
            self._poll.setInterval(POLL_MS)
            if ev.layer != self._held_layer:
                self._held_layer = ev.layer
                if ev.layer != link.active_layer:
                    link.active_layer = ev.layer
                    self.layer_changed.emit(link)
                self._show_layer(link, ev.layer)
            self._set_long(link, ev.layer, ev)
            self.ring.begin(ev.threshold)
        elif ev.kind == EVT_GESTURE_MOVE:
            self._stats["moves"] = self._stats.get("moves", 0) + 1
            self.ring.move_to(ev.x, ev.y, ev.direction, ev.is_long)
        elif ev.kind == EVT_GESTURE_END:
            was_active, self._active = self._active is not None, None
            self._poll.setInterval(IDLE_POLL_MS)
            if was_active:
                self._log_gesture(ev)
            if ev.direction != GESTURE_NONE and ev.direction < 8:
                self.ring.flash(ev.direction, ev.is_long)
                self._flash.start()
            else:
                self.ring.rest()

    def _held_idle(self) -> None:
        """No movement for a while: faint, so it doesn't hide what's under it."""
        if self._held is not None and not self._flash.isActive():
            self.ring.dim(HELD_FAINT)


def learning_text(ok: bool, name: str, on: bool) -> str:
    if ok:
        return f"{name}: learning {'started' if on else 'ended'}"
    if not on:
        return f"{name}: learning could not be ended; press any trackball button."
    return (f"{name} can't start learning: its firmware is older than this guide (flash the current "
            "one in Kloopy's Build & Flash), or its gestures are switched off.")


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


COPY_WINDOW_S = 1.5  # a clipboard change this soon after a Copy gesture is the trackball's


def is_copy_code(code: int) -> bool:
    """Ctrl+C, Cmd+C, Ctrl+Insert or the Copy key."""
    from .keycodes import parse_keycode

    if not code:
        return False
    if code == 0x007C:  # the Copy key (HID usage 0x7C, QMK KC_COPY)
        return True
    for name in ("LCTL(KC_C)", "RCTL(KC_C)", "LGUI(KC_C)", "RGUI(KC_C)", "LCTL(KC_INS)"):
        try:
            if code == parse_keycode(name):
                return True
        except Exception:
            continue
    return False


class ClipboardWatcher(QObject):
    """Says when the clipboard changed, never what it holds. KDE Plasma: Klipper's D-Bus
    signal clipboardHistoryUpdated (it also comes when the same text is copied again, and
    twice for a new text: collapsed here). X11 and Windows: QClipboard.dataChanged, which
    reports the change without reading anything. Elsewhere (GNOME on Wayland, macOS) nothing
    reports it without tricks: `ok` is False and the settings window says so."""

    changed = pyqtSignal()
    COLLAPSE_MS = 250

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self.ok, self.how = False, ""
        self._collapse = QTimer(self)
        self._collapse.setSingleShot(True)
        self._collapse.setInterval(self.COLLAPSE_MS)
        self._collapse.timeout.connect(self.changed)
        how = clipboard_source()
        if how == "klipper":
            from PyQt6.QtDBus import QDBusConnection

            bus = QDBusConnection.sessionBus()
            self.ok = bus.connect("org.kde.klipper", "/klipper", "org.kde.klipper.klipper",
                                  "clipboardHistoryUpdated", self._signal)
        elif how == "qt":
            QGuiApplication.clipboard().dataChanged.connect(self._signal)
            self.ok = True
        self.how = how if self.ok else ""

    @pyqtSlot()
    def _signal(self) -> None:
        if not self._collapse.isActive():
            self._collapse.start()


def clipboard_source() -> str:
    """How the guide can learn that the clipboard changed here: "klipper", "qt" or ""."""
    if platform_support.desktop() == "kde" and _klipper_running():
        return "klipper"
    if platform_support.IS_WINDOWS:
        return "qt"
    wayland = os.environ.get("XDG_SESSION_TYPE") == "wayland" or bool(os.environ.get("WAYLAND_DISPLAY"))
    if platform_support.IS_LINUX and not wayland:
        return "qt"  # X11: the clipboard owner changing is reported to everyone
    return ""


def _klipper_running() -> bool:
    try:
        from PyQt6.QtDBus import QDBusConnection

        iface = QDBusConnection.sessionBus().interface()
        reply = iface.isServiceRegistered("org.kde.klipper") if iface is not None else None
        return bool(reply.value()) if reply is not None else False
    except Exception:
        return False


def copied_message_note() -> str:
    """For the settings window: "" when "Copied" works here, else why it doesn't."""
    if clipboard_source():
        return ""
    if platform_support.desktop() == "kde":
        return "Needs KDE's clipboard (Klipper) running."
    return "This system doesn't tell other programs when something is copied."


NO_EVENTS_RECHECK_S = 30  # a "no gesture events" verdict is checked again after this long (one request)
_NO_EVENTS: Dict[str, Tuple[str, float]] = {}  # path -> (serial, when) of such a verdict


def _present_paths() -> Dict[str, str]:
    """The connected trackballs: path -> serial number ("" for none)."""
    from .hid_device import list_connected_ploopy_devices

    return {d.path: getattr(d, "serial", "") or "" for d in list_connected_ploopy_devices()}


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def instance_name() -> str:
    """The guide's single-instance name. Under `python -m unittest` each test run gets its own
    harmless one, so that no test reaches (or uses up) the user's own guide, also through code
    that can't let an exception out (a window's closeEvent)."""
    if _running_unittest():
        return f"kloopy-hud-test-{os.getpid()}"
    return _real_instance_name()


def _real_instance_name() -> str:
    user = os.getuid() if hasattr(os, "getuid") else os.environ.get("USERNAME", "user")
    return f"kloopy-hud-{user}"


def _running_unittest() -> bool:
    main = sys.modules.get("__main__")
    spec = getattr(main, "__spec__", None)
    return getattr(spec, "name", "") == "unittest.__main__"


def guide_name_taken(timeout_ms: int = 200) -> bool:
    """A guide holds the single-instance name. On Windows read from the pipe listing, which
    never blocks and also counts a guide that doesn't answer (0.5.0's never accepts, so after
    some connections nobody gets through and it looked like none ran). Elsewhere a short
    connection: refused at once when no guide listens, and the guide accepts every one."""
    name = platform_support.socket_name(instance_name())
    exists = platform_support.windows_pipe_exists(name)
    if exists is not None:
        return exists
    from PyQt6.QtNetwork import QLocalSocket

    sock = QLocalSocket()
    sock.connectToServer(name)
    ok = sock.waitForConnected(timeout_ms)
    if ok:
        sock.disconnectFromServer()
    sock.abort()
    return ok


QUIT_MESSAGE = b"quit\n"
PAUSE_MESSAGE = b"pause\n"  # Kloopy's training: keep quiet for PAUSE_S, sent again every few seconds
_MESSAGES = (QUIT_MESSAGE, PAUSE_MESSAGE)
_MAX_MESSAGE = max(len(m) for m in _MESSAGES)
MAX_GUIDE_CLIENTS = 8      # connections at once; more are dropped
GUIDE_CLIENT_MS = 2000     # a client that says nothing useful is dropped after this


class GuideListener(QObject):
    """Answers on the guide's single-instance name. Connecting and disconnecting (another
    guide starting, Kloopy's guide_running) does nothing; the exact message "quit\n" asks the
    guide to quit, as its tray entry does. Anything else, or more than that, is dropped. Never
    waits on a client: it reads what has arrived and drops a silent one after a while."""

    quitRequested = pyqtSignal()
    pauseRequested = pyqtSignal()  # "pause\n": show nothing for PAUSE_S (Kloopy's training)

    def __init__(self, server) -> None:
        super().__init__(server)
        self._server = server
        self._clients: Dict[object, bytearray] = {}
        server.newConnection.connect(self._accept)

    def _accept(self) -> None:
        while (sock := self._server.nextPendingConnection()) is not None:
            if len(self._clients) >= MAX_GUIDE_CLIENTS:
                sock.abort()
                sock.deleteLater()
                continue
            sock.setReadBufferSize(_MAX_MESSAGE + 1)
            self._clients[sock] = bytearray()
            sock.readyRead.connect(lambda s=sock: self._read(s))
            sock.disconnected.connect(lambda s=sock: self._drop(s))
            QTimer.singleShot(GUIDE_CLIENT_MS, lambda s=sock: self._drop(s))
            if sock.bytesAvailable():
                self._read(sock)

    def _read(self, sock) -> None:
        buf = self._clients.get(sock)
        if buf is None:
            return
        buf += bytes(sock.read(_MAX_MESSAGE + 1 - len(buf)))
        if bytes(buf) == QUIT_MESSAGE:
            log.info("Asked to quit by Kloopy")
            self._drop(sock)
            self.quitRequested.emit()
        elif bytes(buf) == PAUSE_MESSAGE:
            self._drop(sock)
            self.pauseRequested.emit()
        elif not any(m.startswith(bytes(buf)) for m in _MESSAGES):
            self._drop(sock)  # not a message, or too long

    def _drop(self, sock) -> None:
        if self._clients.pop(sock, None) is None:
            return
        try:
            sock.abort()
            sock.deleteLater()
        except RuntimeError:  # already deleted with the server
            pass


def _single_instance(app: QApplication) -> Optional[QObject]:
    """One guide per user: returns the server that holds the name, or None if another
    guide already runs. Its `listener` (GuideListener) says when Kloopy asks it to quit."""
    from PyQt6.QtNetwork import QLocalServer

    from .single_window import local_server

    name = platform_support.socket_name(instance_name())
    if guide_name_taken():  # also an older guide, which doesn't hold the mutex
        return None
    end = time.monotonic() + 5
    while not platform_support.windows_hold(name + "-guide"):
        # another one is just starting (then it listens in a moment) or just ending
        if guide_name_taken() or time.monotonic() > end:
            return None
        time.sleep(0.1)
    server = local_server(app)
    for _attempt in range(2):
        # listen first, ask later: of two starts at the same time only one can get the name
        if server.listen(name):
            break
        if guide_name_taken():
            return None
        QLocalServer.removeServer(name)  # left behind by a crash
    server.listener = GuideListener(server)
    return server


def pause_guide(timeout_ms: int = 200) -> bool:
    """Ask the running guide to show nothing for PAUSE_S seconds (Kloopy's training, which
    sends it again every few seconds; the guide comes back by itself when that stops). Its
    event lease and the trackball's modes stay as they are. True when it was sent; never
    raises, and waits at most about `timeout_ms` a few times. An older guide drops it."""
    try:
        from PyQt6.QtNetwork import QLocalSocket

        if not guide_name_taken(timeout_ms):
            return False
        sock = QLocalSocket()
        sock.connectToServer(platform_support.socket_name(instance_name()))
        if not sock.waitForConnected(timeout_ms):
            return False
        sock.write(PAUSE_MESSAGE)
        ok = sock.waitForBytesWritten(timeout_ms)
        sock.disconnectFromServer()
        sock.abort()
        return bool(ok)
    except Exception as exc:  # never let a guide that went away stop the training
        log.info("Couldn't ask the gesture guide to pause: %s", exc)
        return False


def quit_running_guide(timeout_ms: int = 1500, leaving_ms: int = 8000) -> bool:
    """Ask the running guide to quit, for Kloopy quitting too; waits until it has gone.
    True when no guide runs any more, False when it is still there: it has `timeout_ms` to take the
    request (a guide older than this command ignores it), and then `leaving_ms` to end, which can take
    seconds on Windows. Only this run ends: hud.json and the start at login stay as they are. Never
    kills a process."""
    from PyQt6.QtNetwork import QLocalSocket

    name = platform_support.socket_name(instance_name())
    deadline = time.monotonic() + timeout_ms / 1000

    def left_ms(most: int) -> int:
        return max(1, min(most, int((deadline - time.monotonic()) * 1000)))

    while True:
        if not guide_name_taken(left_ms(200)):
            return True  # none runs
        sock = QLocalSocket()
        sock.connectToServer(name)
        if sock.waitForConnected(left_ms(500)):
            break
        why = sock.errorString()
        sock.abort()
        if time.monotonic() >= deadline:
            log.info("The running gesture guide can't be asked to quit: %s", why)
            return False
        time.sleep(0.1)
    sock.write(QUIT_MESSAGE)
    sock.waitForBytesWritten(200)
    if sock.state() != QLocalSocket.LocalSocketState.UnconnectedState:
        sock.waitForDisconnected(left_ms(timeout_ms))
    # the guide drops us first, then releases the trackballs, then the name
    accepted = sock.state() == QLocalSocket.LocalSocketState.UnconnectedState
    sock.abort()
    if accepted:
        deadline = time.monotonic() + leaving_ms / 1000
    while guide_name_taken(100):
        if time.monotonic() >= deadline:
            log.info("The running gesture guide %s", "was asked to quit but is still there" if accepted
                     else "did not take the request to quit (older than this Kloopy?)")
            return False
        time.sleep(0.1)
    return True


def _wake_python_on_signals(app: QApplication) -> None:
    """Python runs signal handlers only when it gets control; while Qt's event loop waits,
    a signal arriving (Ctrl+C, SIGTERM at logout) would wait too. A no-op timer every 250 ms
    fixed that but woke the guide four times a second. Instead the signal writes a byte to a
    socket that Qt watches, which gives Python control exactly then."""
    import signal
    import socket

    from PyQt6.QtCore import QSocketNotifier

    try:
        rsock, wsock = socket.socketpair()
        for s in (rsock, wsock):
            s.setblocking(False)
        signal.set_wakeup_fd(wsock.fileno())
    except (OSError, ValueError, AttributeError):
        _timer(app, 250, lambda: None).start()  # the old way, where the above isn't possible
        return

    def drain(_fd=None) -> None:
        try:
            rsock.recv(64)
        except OSError:
            pass

    notifier = QSocketNotifier(rsock.fileno(), QSocketNotifier.Type.Read, app)
    notifier.activated.connect(drain)
    app._kloopy_signal_wake = (rsock, wsock, notifier)  # keep them alive


LOG_FILE = "hud.log"
_log_file_handler: Optional[logging.Handler] = None


def configure_logging(debug: bool, folder: Optional[Path] = None) -> Optional[Path]:
    """The guide is quiet by default: warnings only, to stderr (an installed, windowed guide
    has none, so it says nothing). In debug mode (the settings' "debug log", or
    KLOOPY_DEBUG=1) it logs everything, the per-gesture lines included, to hud.log in
    Kloopy's settings folder (512 KB, two older copies kept). Returns the log file, or None."""
    global _log_file_handler
    import logging.handlers

    debug = debug or os.environ.get("KLOOPY_DEBUG", "").strip() not in ("", "0")
    root = logging.getLogger()
    if not getattr(configure_logging, "_stderr", None):
        h = logging.StreamHandler()
        h.setFormatter(logging.Formatter("%(asctime)s %(name)s: %(message)s"))
        root.addHandler(h)
        configure_logging._stderr = h
    configure_logging._stderr.setLevel(logging.INFO if debug else logging.WARNING)
    if debug and _log_file_handler is None:
        if folder is None:
            from .profiles import default_config_dir

            folder = default_config_dir()
        make_private(folder)
        _log_file_handler = logging.handlers.RotatingFileHandler(
            folder / LOG_FILE, maxBytes=512 * 1024, backupCount=2, encoding="utf-8")
        _log_file_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        root.addHandler(_log_file_handler)
    elif not debug and _log_file_handler is not None:
        root.removeHandler(_log_file_handler)
        _log_file_handler.close()
        _log_file_handler = None
    root.setLevel(logging.DEBUG if debug else logging.WARNING)
    return Path(_log_file_handler.baseFilename) if _log_file_handler is not None else None


def build_hud(qt_args: List[str]) -> Optional[QApplication]:
    """Set up the guide; returns the application to run, or None when one already runs."""
    mode = platform_support.hud_window_mode()
    if mode == "layer-shell":
        platform_support.set_own_env("QT_WAYLAND_SHELL_INTEGRATION", "layer-shell")  # before the QApplication
    elif mode == "xwayland":
        platform_support.set_own_env("QT_QPA_PLATFORM", "xcb")  # an X11 window: on top, unfocused, placeable
    app = QApplication([sys.argv[0], *qt_args])
    app.setApplicationName("kloopy-hud")
    app.setDesktopFileName("kloopy")
    app.setQuitOnLastWindowClosed(False)
    platform_support.macos_background_app()  # no Dock icon, never takes focus
    server = _single_instance(app)
    if server is None:
        print("The Kloopy gesture guide is already running.", file=sys.stderr)
        return None

    path = settings_path()
    settings = load_settings(path)
    configure_logging(settings.debug, path.parent)
    cursor = QtCursor()
    if mode in ("layer-shell", "xwayland") and platform_support.desktop() == "kde":
        kwin = KWinCursor()
        if mode == "xwayland":  # KWin's logical position → Qt's xcb coordinates
            scale = platform_support.xwayland_scale()
            kwin.map_point = lambda p: kwin_to_xwayland(p, scale)
        cursor = kwin if kwin.ok else cursor
    ring = GestureRing(mode, settings.size)
    ring.apply_look(settings)
    ctl = HudController(ring, cursor, settings)
    ctl.status.connect(lambda s: log.info("%s", s))
    log.info("Gesture guide started (%s, settings %s)", mode, path)

    watcher = QFileSystemWatcher(app)

    def watch() -> None:
        watched = watcher.files() + watcher.directories()
        for p in (str(path), str(path.parent)):
            if Path(p).exists() and p not in watched:
                watcher.addPath(p)

    def reload(_=None) -> None:
        new = load_settings(path)
        configure_logging(new.debug, path.parent)  # switching the debug log on/off takes effect now
        ctl.apply_settings(new)
        ctl.settings_folder_changed()  # e.g. the keyboard layout for shortcuts (key_layouts.json)
        watch()

    watcher.fileChanged.connect(reload)
    watcher.directoryChanged.connect(reload)
    watch()

    import signal

    signal.signal(signal.SIGINT, lambda *a: app.quit())
    signal.signal(signal.SIGTERM, lambda *a: app.quit())
    _wake_python_on_signals(app)

    tray = HudTray(ctl, path, app, mode) if QSystemTrayIcon.isSystemTrayAvailable() else None
    app.aboutToQuit.connect(lambda: ctl.stop(wait=True))
    if isinstance(cursor, KWinCursor):
        app.aboutToQuit.connect(cursor.stop)
    if tray is not None:
        app.aboutToQuit.connect(tray.icon.hide)
    # Kloopy's "quit" works like the tray's Quit; the name goes last, so once it is free
    # the trackballs are released and the event lease has ended
    server.listener.quitRequested.connect(app.quit)
    server.listener.pauseRequested.connect(ctl.pause)
    clipboard = ClipboardWatcher(app)
    if clipboard.ok:
        ctl.attach_clipboard(clipboard)  # "Copied" (it never reads what was copied)
    app.aboutToQuit.connect(server.close)
    app._kloopy_hud = (ctl, ring, cursor, watcher, server, tray)  # keep them alive
    ctl.start()
    return app
