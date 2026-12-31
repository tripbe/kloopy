"""The gesture guide's settings (hud.json in Kloopy's settings folder): HudSettings, reading and writing it."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
import json
import re
from pathlib import Path
from typing import Dict, Optional

from . import ring_themes
from .platform_support import make_private, write_file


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
    esc_closes: bool = True        # Esc closes a ring held open (gestures without a held button): KDE, macOS
    digits_choose_layer: bool = False  # number keys 0-7 choose the layer while a ring is held open
    held_faint: bool = False       # a ring held open turns faint while the ball rests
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
        """The settings in hud.json: each value that is valid, the default for the others."""
        s = cls()
        for key in _BOOLS:
            if isinstance(d.get(key), bool):
                setattr(s, key, d[key])
        for key, allowed in _CHOICES.items():
            if d.get(key) in allowed:
                setattr(s, key, d[key])
        # a theme file: "theme_file" next to "theme": "dark", which a Kloopy without theme
        # files reads (and keeps); if that one chose another theme since, its choice counts
        own = d.get("theme_file")
        if isinstance(own, str) and ring_themes.theme_path(own) is not None and d.get("theme") == THEME_FILE_FALLBACK:
            s.theme = ring_themes.THEME_KEY_PREFIX + own
        for key in ("color_back", "color_text", "color_accent"):
            if isinstance(d.get(key), str) and re.fullmatch(r"#[0-9a-fA-F]{6}", d[key]):
                setattr(s, key, d[key])
        for group in _NUMBERS:  # a group is read together: a bad value stops the rest of it
            try:
                for key, (kind, low, high) in group.items():
                    setattr(s, key, max(low, min(high, kind(d.get(key, getattr(s, key))))))
            except (TypeError, ValueError, OverflowError):  # 1e999 in the file is infinity
                pass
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


# what from_dict accepts: on/off values, choices, and numbers with their range
_BOOLS = ("enabled", "show_icon", "debug", "layer_border", "show_keys", "tray_layer", "learn_carry_out",
          "action_message", "trackball_on", "esc_closes",
          "held_faint", "digits_choose_layer")
_CHOICES = {"buttons": ("off", "gestures", "picture"), "style": STYLES, "centre_name": CENTRE_NAMES,
            "long_band": LONG_BANDS, "icons": ICON_MODES, "theme": THEMES, "offset": RING_OFFSETS,
            "copied_message": COPIED_MESSAGES, "layer_message": LAYER_MESSAGES, "position": ("pointer", "center")}
_NUMBERS = ({"text_size": (int, 80, 150)},
            {"delay_ms": (int, 0, 2000), "size": (int, 200, 800), "opacity": (float, 0.3, 1.0)},
            {"action_message_ms": (int, 300, 3000)}, {"layer_message_ms": (int, 300, 3000)},
            {"copied_message_ms": (int, 300, 3000)})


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


DAMAGED_SUFFIX = ".damaged"  # hud.json.damaged: a copy of a file that couldn't be read, kept before it is overwritten


def _read_raw(path: Path):
    """(the file's settings, damaged): ({}, False) when there is none."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}, False
    except (OSError, ValueError):
        return None, True
    return (data, False) if isinstance(data, dict) else (None, True)


def read_settings(path: Optional[Path] = None) -> Optional[HudSettings]:
    """For a running guide: the settings, or None while the file can't be read (an editor
    may have emptied it and not written it yet). No file: the defaults."""
    data, damaged = _read_raw(path or settings_path())
    return None if damaged else HudSettings.from_dict(data)


def load_settings(path: Optional[Path] = None) -> HudSettings:
    """The guide's settings. No file: the defaults (the guide on). A file that can't be read:
    the guide off, so a damaged file never switches it on (the rest at their defaults)."""
    path = path or settings_path()
    data, damaged = _read_raw(path)
    if damaged:
        return HudSettings(enabled=False)
    return HudSettings.from_dict(data)


def save_settings(settings: HudSettings, path: Optional[Path] = None) -> None:
    path = path or settings_path()
    make_private(path.parent)
    data = asdict(settings)
    theme = str(data.get("theme", ""))
    if theme.startswith(ring_themes.THEME_KEY_PREFIX):  # see from_dict
        data["theme"], data["theme_file"] = THEME_FILE_FALLBACK, theme[len(ring_themes.THEME_KEY_PREFIX):]
    else:
        data["theme_file"] = ""
    old, damaged = _read_raw(path)
    if damaged:  # keep what was there, once, before it is overwritten
        try:
            import shutil

            shutil.copyfile(path, path.with_name(path.name + DAMAGED_SUFFIX))
        except OSError:
            pass
    elif old:  # keys this version doesn't know (a later one's) stay as they were
        data = {**{k: v for k, v in old.items() if k not in data}, **data}
    write_file(path, json.dumps(data, indent=2) + "\n")
