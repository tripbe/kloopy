"""The gesture guide's settings (hud.json in Kloopy's settings folder): HudSettings, reading and writing it."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
import json
import os
import re
from pathlib import Path
from typing import Dict, Optional

from . import ring_themes
from .platform_support import make_private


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
ICON_MODES = ("names", "both", "icons")  # what a box shows: the name, an icon and the name, the icon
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
