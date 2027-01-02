"""QMK v13 / VIA keycode definitions, parser, formatter, and KDE Plasma 6 presets."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Dict, List, Optional, Tuple
import sys as _sys

from . import midi_controls

_IS_MACOS = _sys.platform == "darwin"
_IS_WINDOWS = _sys.platform == "win32"


# ---------------------------------------------------------------------------
# Basic QMK v13 keycodes (0x0000 - 0x00FF)
# Verified against live Ploopy A+ Trackball running VIA protocol v13 (0x000D).
# ---------------------------------------------------------------------------

BASIC_KEYCODES: Dict[int, Tuple[str, str]] = {
    0x0000: ("KC_NO", "None (Disabled)"),
    0x0001: ("KC_TRNS", "Transparent (Pass-through)"),
    # Letters
    **{0x0004 + i: (f"KC_{chr(65 + i)}", chr(65 + i)) for i in range(26)},
    # Numbers
    0x001E: ("KC_1", "1"),
    0x001F: ("KC_2", "2"),
    0x0020: ("KC_3", "3"),
    0x0021: ("KC_4", "4"),
    0x0022: ("KC_5", "5"),
    0x0023: ("KC_6", "6"),
    0x0024: ("KC_7", "7"),
    0x0025: ("KC_8", "8"),
    0x0026: ("KC_9", "9"),
    0x0027: ("KC_0", "0"),
    # Common editing & whitespace
    0x0028: ("KC_ENT", "Enter"),
    0x0029: ("KC_ESC", "Escape"),
    0x002A: ("KC_BSPC", "Backspace"),
    0x002B: ("KC_TAB", "Tab"),
    0x002C: ("KC_SPC", "Space"),
    0x002D: ("KC_MINS", "-"),
    0x002E: ("KC_EQL", "="),
    0x002F: ("KC_LBRC", "["),
    0x0030: ("KC_RBRC", "]"),
    0x0031: ("KC_BSLS", "\\"),
    0x0033: ("KC_SCLN", ";"),
    0x0034: ("KC_QUOT", "'"),
    0x0035: ("KC_GRV", "`"),
    0x0036: ("KC_COMM", ","),
    0x0037: ("KC_DOT", "."),
    0x0038: ("KC_SLSH", "/"),
    0x0064: ("KC_NUBS", "Extra key next to left Shift"),
    0x0039: ("KC_CAPS", "Caps Lock"),
    # Function keys
    **{0x003A + i: (f"KC_F{i + 1}", f"F{i + 1}") for i in range(12)},
    # Navigation
    0x0046: ("KC_PSCR", "Print Screen"),
    0x0047: ("KC_SCRL", "Scroll Lock"),
    0x0048: ("KC_PAUS", "Pause"),
    0x0049: ("KC_INS", "Insert"),
    0x004A: ("KC_HOME", "Home"),
    0x004B: ("KC_PGUP", "Page Up"),
    0x004C: ("KC_DEL", "Delete"),
    0x004D: ("KC_END", "End"),
    0x004E: ("KC_PGDN", "Page Down"),
    0x004F: ("KC_RGHT", "Right"),
    0x0050: ("KC_LEFT", "Left"),
    0x0051: ("KC_DOWN", "Down"),
    0x0052: ("KC_UP", "Up"),
    # Extended F-keys
    **{0x0068 + i: (f"KC_F{i + 13}", f"F{i + 13}") for i in range(12)},
    # Consumer / Media (QMK v12+/v13)
    0x00A5: ("KC_PWR", "System Power"),
    0x00A6: ("KC_SLEP", "System Sleep"),
    0x00A7: ("KC_WAKE", "System Wake"),
    0x00A8: ("KC_MUTE", "Mute Audio"),
    0x00A9: ("KC_VOLU", "Volume Up"),
    0x00AA: ("KC_VOLD", "Volume Down"),
    0x00AB: ("KC_MNXT", "Next Track"),
    0x00AC: ("KC_MPRV", "Prev Track"),
    0x00AD: ("KC_MSTP", "Media Stop"),
    0x00AE: ("KC_MPLY", "Play / Pause"),
    0x00AF: ("KC_MSEL", "Media Select"),
    0x00B2: ("KC_CALC", "Calculator"),
    0x00B3: ("KC_MYCM", "My Computer / Files"),
    0x00B6: ("KC_WBAK", "Browser Back"),
    0x00B7: ("KC_WFWD", "Browser Forward"),
    0x00B9: ("KC_WREF", "Browser Refresh"),
    0x00BD: ("KC_BRIU", "Brightness Up"),
    0x00BE: ("KC_BRID", "Brightness Down"),
    # Mouse keys (QMK v13, verified live on Ploopy A+)
    0x00CD: ("MS_UP", "Mouse Up"),
    0x00CE: ("MS_DOWN", "Mouse Down"),
    0x00CF: ("MS_LEFT", "Mouse Left"),
    0x00D0: ("MS_RGHT", "Mouse Right"),
    0x00D1: ("MS_BTN1", "Left Click"),
    0x00D2: ("MS_BTN2", "Right Click"),
    0x00D3: ("MS_BTN3", "Middle Click"),
    0x00D4: ("MS_BTN4", "Back (Btn 4)"),
    0x00D5: ("MS_BTN5", "Forward (Btn 5)"),
    0x00D6: ("MS_BTN6", "Mouse Btn 6"),
    0x00D7: ("MS_BTN7", "Mouse Btn 7"),
    0x00D8: ("MS_BTN8", "Mouse Btn 8"),
    0x00D9: ("MS_WHLU", "Scroll Up"),
    0x00DA: ("MS_WHLD", "Scroll Down"),
    0x00DB: ("MS_WHLL", "Scroll Left"),
    0x00DC: ("MS_WHLR", "Scroll Right"),
    # Numpad
    0x0053: ("KC_NUM", "Num Lock"),
    0x0054: ("KC_PSLS", "Numpad /"),
    0x0055: ("KC_PAST", "Numpad *"),
    0x0056: ("KC_PMNS", "Numpad -"),
    0x0057: ("KC_PPLS", "Numpad +"),
    0x0058: ("KC_PENT", "Numpad Enter"),
    **{0x0059 + i: (f"KC_P{i + 1}", f"Numpad {i + 1}") for i in range(9)},
    0x0062: ("KC_P0", "Numpad 0"),
    0x0063: ("KC_PDOT", "Numpad ."),
    0x0065: ("KC_APP", "Menu"),
    # Modifiers
    0x00E0: ("KC_LCTL", "Left Ctrl"),
    0x00E1: ("KC_LSFT", "Left Shift"),
    0x00E2: ("KC_LALT", "Left Alt"),
    0x00E3: ("KC_LGUI", "Left Meta"),
    0x00E4: ("KC_RCTL", "Right Ctrl"),
    0x00E5: ("KC_RSFT", "Right Shift"),
    0x00E6: ("KC_RALT", "Right Alt"),
    0x00E7: ("KC_RGUI", "Right Meta"),
}

# Ploopy custom keycodes:
# - Common Ploopy (Classic / Adept / Mini / Nano) via ploopyco.h: QK_KB_0 = 0x7E00
# - Ploopy A+ custom keycodes (SAFE_RANGE = 0x7E40 with VIA enabled)
PLOOPY_CUSTOM_KEYCODES: Dict[int, Tuple[str, str]] = {
    0x7E00: ("DPI_CONFIG", "Cycle DPI (stock Ploopy)"),
    0x7E01: ("DRAG_SCROLL", "Drag Scroll (stock Ploopy)"),
    0x7E40: ("PKC_TGL_MIRROR", "Mirror Base Layer"),
    0x7E41: ("PKC_TGL_VERT_SCRL", "Vert Scroll: Scroll/Arrows"),
    0x7E42: ("PKC_TGL_HORIZ_SCRL", "Horiz Scroll: Scroll/Arrows"),
    0x7E43: ("PKC_TGL_DRAG_SCRL", "Drag Scroll: Hold/Toggle"),
    0x7E44: ("PKC_GESTURE", "Mouse Gestures"),
    0x7E45: ("PKC_DRAG_SCROLL", "Drag Scroll (A+)"),
    0x7E46: ("PKC_ADJUST_LED_BRIGHTNESS", "LED Brightness"),
    0x7E47: ("PKC_BLINKY_DPI_CONFIG", "Cycle DPI (A+)"),
    0x7E48: ("PKC_SNIPER", "Sniper / Precision DPI (A+)"),
    0x7E49: ("PKC_SNIPER_TOGGLE", "Sniper DPI Toggle"),
    0x7E4A: ("PKC_DRAG_SCROLL_TD", "Drag Scroll: Hold, Double-Tap Locks"),
    0x7E4B: ("PKC_DRAG_ACTION", "Drag Action (ball sends keys)"),
    0x7E4C: ("PKC_TASK_NEXT", "Task Switch Next (Alt+Tab)"),
    0x7E4D: ("PKC_TASK_PREV", "Task Switch Previous"),
    0x7E4E: ("PKC_CLICK_GESTURE", "Click / Hold for Gestures"),
    **{0x7E4F + i: (f"PKC_TH_{i}", f"Tap/Hold Slot {i + 1}") for i in range(8)},
    0x7E57: ("PKC_GESTURE_LOCK", "Gestures On/Off (ball makes gestures)"),
    0x7E58: ("PKC_GESTURE_ONCE", "Next Flick Is a Gesture"),
    0x7E59: ("PKC_ZOOM", "Zoom with the Ball (Ctrl)"),
    0x7E5A: ("PKC_ZOOM_CMD", "Zoom with the Ball (Cmd)"),
    0x7E5B: ("PKC_DRAG_ACTION_2", "Drag Action 2 (ball sends keys)"),
    0x7E5C: ("PKC_LAYER_UP", "Layer Up (next layer in use)"),
    0x7E5D: ("PKC_LAYER_DOWN", "Layer Down (previous layer in use)"),
    0x7E5E: ("PKC_MODE_DRAG_SCROLL", "Drag Scroll On/Off"),
    0x7E5F: ("PKC_MODE_DRAG_ACTION", "Drag Action On/Off"),
    0x7E60: ("PKC_MODE_DRAG_ACTION_2", "Drag Action 2 On/Off"),
    0x7E61: ("PKC_MODE_ZOOM", "Zoom with the Ball On/Off (Ctrl)"),
    0x7E62: ("PKC_MODE_ZOOM_CMD", "Zoom with the Ball On/Off (Cmd)"),
    **{midi_controls.FIRST_KEY + 2 * i + d: (f"PKC_MIDI_{i + 1}_{w}", f"MIDI {i + 1} {sign}") for i in range(midi_controls.CONTROLS)
       for d, (w, sign) in enumerate((("UP", midi_controls.UP_SIGN), ("DOWN", midi_controls.DOWN_SIGN)))},
    **{midi_controls.ball_key(i, side): (f"PKC_BALL_{w}_{i + 1}", f"Ball {sign}: MIDI {i + 1}") for i in range(midi_controls.CONTROLS)
       for side, w, sign in ((False, "KNOB", midi_controls.BALL_UP_DOWN), (True, "SIDE", midi_controls.BALL_LEFT_RIGHT))},
    midi_controls.BALL_SCROLL: ("PKC_BALL_SCROLL", "Ball: Scroll"),
    0x7C00: ("QK_BOOT", "Bootloader"),
}

# Aliases accepted by parser
KEYCODE_ALIASES: Dict[str, int] = {
    "_______": 0x0001,
    "XXXXXXX": 0x0000,
    "KC_TRANSPARENT": 0x0001,
    "KC_ENTER": 0x0028,
    "KC_RETURN": 0x0028,
    "KC_ESCAPE": 0x0029,
    "KC_SPACE": 0x002C,
    "KC_RIGHT": 0x004F,
    "KC_PAGEUP": 0x004B,
    "KC_PAGEDOWN": 0x004E,
    "KC_DELETE": 0x004C,
    "KC_BACKSPACE": 0x002A,
    "KC_MEDIA_PLAY_PAUSE": 0x00AE,
    "KC_AUDIO_MUTE": 0x00A8,
    "KC_AUDIO_VOL_UP": 0x00A9,
    "KC_AUDIO_VOL_DOWN": 0x00AA,
    "KC_BTN1": 0x00D1,
    "KC_BTN2": 0x00D2,
    "KC_BTN3": 0x00D3,
    "KC_BTN4": 0x00D4,
    "KC_BTN5": 0x00D5,
    "KC_MS_BTN1": 0x00D1,
    "KC_MS_BTN2": 0x00D2,
    "KC_MS_BTN3": 0x00D3,
    "KC_MS_BTN4": 0x00D4,
    "KC_MS_BTN5": 0x00D5,
    "USER00": 0x7E40,
    "USER01": 0x7E41,
    "USER02": 0x7E42,
    "USER03": 0x7E43,
    "USER04": 0x7E44,
    "USER05": 0x7E45,
    "USER06": 0x7E46,
    "USER07": 0x7E47,
    "QK_KB_0": 0x7E00,
    "QK_KB_1": 0x7E01,
}

# Build reverse lookup name -> code
_NAME_TO_CODE: Dict[str, int] = {}
for _code, (_name, _label) in {**BASIC_KEYCODES, **PLOOPY_CUSTOM_KEYCODES}.items():
    _NAME_TO_CODE[_name] = _code
_NAME_TO_CODE.update(KEYCODE_ALIASES)

# Dynamic (VIA) macros: QK_MACRO_0 .. QK_MACRO_127
QK_MACRO = 0x7700
QK_MACRO_MAX = 0x777F
for _i in range(128):
    _NAME_TO_CODE[f"QK_MACRO_{_i}"] = QK_MACRO + _i
    _NAME_TO_CODE[f"MC_{_i}"] = QK_MACRO + _i

# Modifier bitmasks (QK_MODS range 0x0100..0x1FFF)
QK_LCTL = 0x0100
QK_LSFT = 0x0200
QK_LALT = 0x0400
QK_LGUI = 0x0800
QK_RMODS = 0x1000

MOD_PREFIX_MASKS: Dict[str, int] = {
    "C": QK_LCTL,
    "LCTL": QK_LCTL,
    "S": QK_LSFT,
    "LSFT": QK_LSFT,
    "A": QK_LALT,
    "LALT": QK_LALT,
    "G": QK_LGUI,
    "LGUI": QK_LGUI,
    "LCMD": QK_LGUI,
    "LWIN": QK_LGUI,
    "RCTL": QK_RMODS | QK_LCTL,
    "RSFT": QK_RMODS | QK_LSFT,
    "RALT": QK_RMODS | QK_LALT,
    "RGUI": QK_RMODS | QK_LGUI,
    "LCS": QK_LCTL | QK_LSFT,
    "LCA": QK_LCTL | QK_LALT,
    "LCG": QK_LCTL | QK_LGUI,
    "LSA": QK_LSFT | QK_LALT,
    "LSG": QK_LSFT | QK_LGUI,
    "SGUI": QK_LSFT | QK_LGUI,
    "LAG": QK_LALT | QK_LGUI,
    "RCS": QK_RMODS | QK_LCTL | QK_LSFT,
    "RCA": QK_RMODS | QK_LCTL | QK_LALT,
    "RCG": QK_RMODS | QK_LCTL | QK_LGUI,
    "MEH": QK_LCTL | QK_LSFT | QK_LALT,
    "HYPR": QK_LCTL | QK_LSFT | QK_LALT | QK_LGUI,
}

# Reverse map for clean QMK display of modifier combinations
_MASK_TO_WRAPPER: Dict[int, str] = {
    QK_LCTL: "LCTL",
    QK_LSFT: "LSFT",
    QK_LALT: "LALT",
    QK_LGUI: "LGUI",
    QK_LCTL | QK_LSFT: "LCS",
    QK_LCTL | QK_LALT: "LCA",
    QK_LCTL | QK_LGUI: "LCG",
    QK_LSFT | QK_LALT: "LSA",
    QK_LSFT | QK_LGUI: "LSG",
    QK_LALT | QK_LGUI: "LAG",
    QK_LCTL | QK_LSFT | QK_LALT: "MEH",
    QK_LCTL | QK_LSFT | QK_LALT | QK_LGUI: "HYPR",
    QK_RMODS | QK_LCTL: "RCTL",
    QK_RMODS | QK_LSFT: "RSFT",
    QK_RMODS | QK_LALT: "RALT",
    QK_RMODS | QK_LGUI: "RGUI",
}

# Layer keycode bases (QMK v13, verified TG(2) == 0x5262)
QK_MOD_TAP_MIN = 0x2000  # MT(mods, kc): tap = kc, hold = mods (5-bit mods: C S A G, bit 4 = right)
QK_MOD_TAP_MAX = 0x3FFF


def mod_words() -> Dict[str, str]:
    """What the keys Alt and Meta are called here: Option and Cmd on a Mac."""
    return {"Alt": "Option", "Meta": "Cmd"} if _IS_MACOS else {"Alt": "Alt", "Meta": "Meta"}


_MT_MOD_NAMES = ((0x01, "CTL", "Ctrl"), (0x02, "SFT", "Shift"), (0x04, "ALT", "Alt"), (0x08, "GUI", "Meta"))


def mod_tap_keycode(mods: int, tap_key: int) -> int:
    """MT(mods, kc); mods: 0x01 Ctrl, 0x02 Shift, 0x04 Alt, 0x08 GUI, | 0x10 for right-hand."""
    return QK_MOD_TAP_MIN | ((mods & 0x1F) << 8) | (tap_key & 0xFF)


def _mt_mod_text(mods: int, qmk: bool) -> str:
    side = "R" if mods & 0x10 else "L"
    if qmk:
        return "|".join(f"MOD_{side}{n}" for bit, n, _h in _MT_MOD_NAMES if mods & bit) or "0"
    names = [mod_words().get(h, h) for bit, _n, h in _MT_MOD_NAMES if mods & bit]
    return ("Right " if mods & 0x10 else "") + "+".join(names)


QK_LAYER_TAP_MIN = 0x4000
QK_LAYER_TAP_MAX = 0x4FFF
QK_TO = 0x5200
QK_MO = 0x5220
QK_DF = 0x5240
QK_TG = 0x5260
QK_OSL = 0x5280
QK_TT = 0x52C0

QK_LAYER_MOD_MIN = 0x5000  # LM(layer, mods): momentary layer with modifiers
QK_LAYER_MOD_MAX = 0x51FF

# Ploopy keycodes that act only while the button is held (or count taps / holds)
_HOLD_ONLY_PLOOPY = {
    0x7E01: "drag scroll works while held",
    0x7E44: "gestures need the button held",
    0x7E45: "drag scroll works while held (unless set to toggle)",
    0x7E48: "sniper works while held",
    0x7E4A: "it tells hold from double tap",
    0x7E4B: "drag action works while held",
    0x7E4E: "gestures need the button held",
    0x7E59: "zoom works while held",
    0x7E5A: "zoom works while held",
    0x7E5B: "drag action works while held",
}


def gesture_tap_problem(code: int) -> Optional[str]:
    """Why `code` can't be a gesture's action, or None. A gesture taps its cell (press and
    release at once), so anything that needs the button held, or tells a tap from a hold,
    would do nothing useful."""
    code &= 0xFFFF
    if QK_MOD_TAP_MIN <= code <= QK_MOD_TAP_MAX:
        return "Mod-Tap tells a tap from a hold"
    if QK_LAYER_TAP_MIN <= code <= QK_LAYER_TAP_MAX:
        return "Layer-Tap tells a tap from a hold"
    if QK_LAYER_MOD_MIN <= code <= QK_LAYER_MOD_MAX or QK_MO <= code < QK_MO + 0x20:
        return "a momentary layer is only on while held; use Switch to or Toggle"
    if QK_TT <= code < QK_TT + 0x20:
        return "Tap-Toggle tells a tap from a hold; use Toggle"
    if 0x7E4F <= code < 0x7E4F + 8:
        return "a tap/hold slot tells a tap from a hold"
    return _HOLD_ONLY_PLOOPY.get(code)


def wheel_turn_problem(code: int, any_action: bool) -> Optional[str]:
    """Why turning a wheel can't do `code`, or None. any_action: firmware with CAP3_LAYER_STEP,
    which runs more than plain keys there (firmware pk_tap_action)."""
    code &= 0xFFFF
    if code <= 0x1FFF:
        return None
    problem = gesture_tap_problem(code)
    if problem:
        return problem
    if not any_action:
        return "on the wheels it needs the firmware from Kloopy 0.6 or newer"
    if (code in (0x7E00, 0x7E01) or 0x7E40 <= code <= LAST_KLOOPY_KEY or QK_MACRO <= code < QK_MACRO + 128
            or QK_TO <= code < QK_TO + 0x20 or QK_TG <= code < QK_TG + 0x20):
        return None
    return "the firmware can't do it when a wheel turns"


LAYER_BASES: Dict[str, int] = {
    "TO": QK_TO,
    "MO": QK_MO,
    "DF": QK_DF,
    "TG": QK_TG,
    "OSL": QK_OSL,
    "TT": QK_TT,
}

# Friendly descriptions for common KDE Plasma 6 / Linux shortcuts
FRIENDLY_COMBO_NAMES: Dict[int, str] = {
    QK_LGUI | 0x001A: "KDE Overview (Meta+W)",
    QK_LCTL | QK_LGUI | 0x0050: "Prev Desktop (Ctrl+Meta+Left)",
    QK_LCTL | QK_LGUI | 0x004F: "Next Desktop (Ctrl+Meta+Right)",
    QK_LCTL | QK_LGUI | 0x0052: "Desktop Above (Ctrl+Meta+Up)",
    QK_LCTL | QK_LGUI | 0x0051: "Desktop Below (Ctrl+Meta+Down)",
    QK_LGUI | 0x0050: "Tile Left (Meta+Left)",
    QK_LGUI | 0x004F: "Tile Right (Meta+Right)",
    QK_LGUI | 0x0052: "Tile Top (Meta+Up)",
    QK_LGUI | 0x0051: "Tile Bottom (Meta+Down)",
    QK_LGUI | 0x004B: "Maximize (Meta+PgUp)",
    QK_LGUI | 0x004E: "Minimize (Meta+PgDn)",
    QK_LGUI | 0x0007: "Peek Desktop (Meta+D)",
    QK_LGUI | 0x0017: "Tile Editor (Meta+T)",
    QK_LGUI | 0x000A: "Grid View (Meta+G)",
    QK_LALT | 0x002C: "KRunner (Alt+Space)",
    QK_LALT | 0x003D: "Close Window (Alt+F4)",
    QK_LALT | 0x002B: "Switch Window (Alt+Tab)",
    QK_LALT | QK_LSFT | 0x002B: "Prev Window (Alt+Shift+Tab)",
    QK_LALT | 0x0035: "App Windows (Alt+`)",
    QK_LCTL | 0x0042: "Present Windows (Ctrl+F9)",
    QK_LCTL | 0x0043: "All Desktops Windows (Ctrl+F10)",
    QK_LCTL | 0x0006: "Copy (Ctrl+C)",
    QK_LCTL | 0x0019: "Paste (Ctrl+V)",
    QK_LCTL | 0x001B: "Cut (Ctrl+X)",
    QK_LCTL | 0x001D: "Undo (Ctrl+Z)",
    QK_LCTL | QK_LSFT | 0x001D: "Redo (Ctrl+Shift+Z)",
    QK_LCTL | 0x001C: "Redo (Ctrl+Y)",
    QK_LCTL | 0x001A: "Close Tab (Ctrl+W)",
    QK_LCTL | 0x0017: "New Tab (Ctrl+T)",
    QK_LCTL | QK_LSFT | 0x0017: "Reopen Tab (Ctrl+Shift+T)",
    QK_LCTL | 0x002B: "Next Tab (Ctrl+Tab)",
    QK_LCTL | QK_LSFT | 0x002B: "Prev Tab (Ctrl+Shift+Tab)",
    QK_LCTL | 0x002E: "Zoom In (Ctrl+=)",
    QK_LCTL | 0x002D: "Zoom Out (Ctrl+-)",
    QK_LCTL | 0x0027: "Zoom Reset (Ctrl+0)",
    QK_LCTL | QK_LALT | 0x000F: "Lock Screen (Ctrl+Alt+L)",
}


def format_keycode(code: int) -> str:
    """Return canonical QMK keycode string (e.g. 'TG(3)', 'LCG(KC_LEFT)', 'MS_BTN1')."""
    code &= 0xFFFF
    if code in BASIC_KEYCODES:
        return BASIC_KEYCODES[code][0]
    if code in PLOOPY_CUSTOM_KEYCODES:
        return PLOOPY_CUSTOM_KEYCODES[code][0]
    if QK_MACRO <= code <= QK_MACRO_MAX:
        return f"QK_MACRO_{code - QK_MACRO}"

    # Layer tap: LT(layer, kc)
    if QK_LAYER_TAP_MIN <= code <= QK_LAYER_TAP_MAX:
        layer = (code >> 8) & 0x0F
        basic = code & 0xFF
        basic_str = BASIC_KEYCODES.get(basic, (f"0x{basic:02X}", ""))[0]
        return f"LT({layer}, {basic_str})"

    # Mod tap: MT(mods, kc)
    if QK_MOD_TAP_MIN <= code <= QK_MOD_TAP_MAX:
        basic = code & 0xFF
        basic_str = BASIC_KEYCODES.get(basic, (f"0x{basic:02X}", ""))[0]
        return f"MT({_mt_mod_text((code >> 8) & 0x1F, True)}, {basic_str})"

    # Layer switch ops
    for name, base in LAYER_BASES.items():
        if base <= code < base + 32:
            return f"{name}({code - base})"

    # Modifier-wrapped basic keycode (0x0100..0x1FFF)
    if 0x0100 <= code <= 0x1FFF:
        mods = code & 0x1F00
        basic = code & 0x00FF
        basic_str = BASIC_KEYCODES.get(basic, (f"0x{basic:02X}", ""))[0]
        if mods in _MASK_TO_WRAPPER:
            return f"{_MASK_TO_WRAPPER[mods]}({basic_str})"
        # Compose nested wrappers if non-standard mod mask
        prefix = "R" if (mods & QK_RMODS) else "L"
        expr = basic_str
        for bit, fn in (
            (QK_LGUI, f"{prefix}GUI"),
            (QK_LALT, f"{prefix}ALT"),
            (QK_LSFT, f"{prefix}SFT"),
            (QK_LCTL, f"{prefix}CTL"),
        ):
            if mods & bit:
                expr = f"{fn}({expr})"
        return expr

    return f"0x{code:04X}"


def mac_shortcut(code: int, label: str) -> "Tuple[int, str] | None":
    """The macOS form of a Ctrl-based editing/browser shortcut: Cmd instead of Ctrl
    (Cmd+C for Ctrl+C). Ctrl+Tab stays (browsers use it on macOS too), Ctrl+Left/Right
    become Option+Left/Right (word jumps), and Redo Ctrl+Y has no macOS form (None)."""
    if not (code & QK_LCTL) or code & QK_RMODS:
        return code, label
    basic = code & 0xFF
    if basic == 0x2B:  # Tab: Ctrl+Tab / Ctrl+Shift+Tab switch tabs on macOS as well
        return code, label
    if code == QK_LCTL | 0x001C:  # Ctrl+Y redo: Cmd+Y is History in macOS browsers
        return None
    if basic in (0x50, 0x4F) and not code & (QK_LSFT | QK_LALT | QK_LGUI):
        return (code & ~QK_LCTL) | QK_LALT, label.replace("Ctrl+", "Option+")
    return (code & ~QK_LCTL) | QK_LGUI, label.replace("Ctrl+", "Cmd+")


def _mac_combo_names() -> Dict[int, str]:
    out: Dict[int, str] = {}
    for code, label in FRIENDLY_COMBO_NAMES.items():
        if not code & QK_LCTL or code & QK_LALT:
            continue  # KDE-only Meta/Alt names and Ctrl+Alt combos don't apply on macOS
        mac = mac_shortcut(code, label)
        if mac and mac[0] != code:
            out[mac[0]] = mac[1]
    out[QK_LCTL | 0x002B] = FRIENDLY_COMBO_NAMES[QK_LCTL | 0x002B]
    out[QK_LCTL | QK_LSFT | 0x002B] = FRIENDLY_COMBO_NAMES[QK_LCTL | QK_LSFT | 0x002B]
    return out


# On macOS buttons show Cmd shortcuts by name ("Copy (Cmd+C)"), not KDE's Meta ones
MAC_COMBO_NAMES: Dict[int, str] = _mac_combo_names()


# On Windows: the system's own names for Win shortcuts, and no KDE-only names (KRunner,
# Present Windows, Meta+W overview, …); those keys show as plain combos ("Ctrl+F9").
_KDE_ONLY_NAMES = {
    QK_LALT | 0x002C,  # KRunner
    QK_LALT | 0x0035,  # App Windows (Alt+`)
    QK_LCTL | 0x0042,  # Present Windows
    QK_LCTL | 0x0043,  # All Desktops Windows
    QK_LCTL | QK_LALT | 0x000F,  # Lock Screen (KDE); Windows locks with Win+L
}
WINDOWS_ONLY_NAMES: Dict[int, str] = {
    QK_LGUI | 0x002B: "Task View (Win+Tab)",
    QK_LCTL | QK_LGUI | 0x0050: "Prev Desktop (Ctrl+Win+Left)",
    QK_LCTL | QK_LGUI | 0x004F: "Next Desktop (Ctrl+Win+Right)",
    QK_LCTL | QK_LGUI | 0x0007: "New Desktop (Ctrl+Win+D)",
    QK_LCTL | QK_LGUI | 0x003D: "Close Desktop (Ctrl+Win+F4)",
    QK_LGUI | 0x0007: "Show Desktop (Win+D)",
    QK_LGUI | 0x0036: "Peek Desktop (Win+,)",
    QK_LGUI | 0x0050: "Snap Left (Win+Left)",
    QK_LGUI | 0x004F: "Snap Right (Win+Right)",
    QK_LGUI | 0x0052: "Maximize (Win+Up)",
    QK_LGUI | 0x0051: "Restore / Minimize (Win+Down)",
    QK_LGUI | 0x001D: "Snap Layouts (Win+Z)",
    QK_LGUI | QK_LSFT | 0x004F: "Move to Next Monitor (Win+Shift+Right)",
    QK_LGUI | QK_LSFT | 0x0050: "Move to Prev Monitor (Win+Shift+Left)",
    QK_LGUI | 0x000F: "Lock (Win+L)",
    QK_LGUI | 0x0008: "File Explorer (Win+E)",
    QK_LGUI | 0x0016: "Search (Win+S)",
    QK_LGUI | 0x0004: "Quick Settings (Win+A)",
    QK_LGUI | 0x0011: "Notifications (Win+N)",
    QK_LGUI | 0x000C: "Settings (Win+I)",
    QK_LGUI | 0x0019: "Clipboard History (Win+V)",
    QK_LGUI | QK_LSFT | 0x0016: "Screenshot Region (Win+Shift+S)",
    QK_LGUI | 0x0037: "Emoji (Win+.)",
    QK_LALT | 0x002C: "Window Menu (Alt+Space)",
}


def _windows_combo_names() -> Dict[int, str]:
    out = {
        code: label
        for code, label in FRIENDLY_COMBO_NAMES.items()
        if not code & QK_LGUI and code not in _KDE_ONLY_NAMES
    }
    out.update(WINDOWS_ONLY_NAMES)
    return out


WINDOWS_COMBO_NAMES: Dict[int, str] = _windows_combo_names()


# ---------------------------------------------------------------------------
# The user's own names for actions ("Screenshot" for Shift+Meta+S)
# ---------------------------------------------------------------------------
ACTION_NAME_MAX = 24
_action_names: Dict[int, str] = {}  # the names in use; set_action_names() replaces them all
_midi_labels: Dict[int, str] = {}  # MIDI key → "Volume ▲", by the connected trackball's controls (set_midi_labels)


def remap_layer_key(code: int, moves: Dict[int, int]) -> int:
    """The same layer key (hold, toggle, switch, one-shot, layer-tap …) for the layer's new
    number: `moves` is old → new. Any other keycode comes back unchanged."""
    if QK_LAYER_TAP_MIN <= code <= QK_LAYER_TAP_MAX:
        old = (code >> 8) & 0x0F
        return (code & ~0x0F00) | (moves.get(old, old) << 8)
    if QK_LAYER_MOD_MIN <= code <= QK_LAYER_MOD_MAX:  # LM: layer in bits 5-8, modifiers below
        old = (code >> 5) & 0x0F
        return (code & ~0x01E0) | (moves.get(old, old) << 5)
    for base in (QK_TO, QK_MO, QK_DF, QK_TG, QK_OSL, QK_TT, 0x52E0):  # 0x52E0: PDF
        if base <= code < base + 0x20:
            return base + moves.get(code - base, code - base)
    return code


def layer_of_key(code: int) -> Optional[int]:
    """The layer a layer key switches to; None for any other keycode."""
    for layer in range(16):
        if remap_layer_key(code, {layer: layer ^ 1}) != code:
            return layer
    return None


def can_name(code: int) -> bool:
    """Whether the user can name this keycode. Macros, layer keys and tap/hold slots show
    their own name or contents, which differ per trackball."""
    code &= 0xFFFF
    if code <= 0x0001 or QK_MACRO <= code <= QK_MACRO_MAX or 0x7E4F <= code <= 0x7E56 or midi_controls.is_key(code) or midi_controls.control_of_ball_key(code):
        return False
    if QK_LAYER_TAP_MIN <= code <= QK_LAYER_TAP_MAX:
        return False
    return not any(base <= code < base + 32 for base in (QK_TG, QK_MO, QK_TO, QK_DF, QK_OSL, QK_TT))


def clean_action_name(name: str) -> str:
    """One line, at most ACTION_NAME_MAX characters. Names can come from an imported file and
    are shown in rich text, so < and > become look-alikes that can't start a tag."""
    text = " ".join("".join(c if c.isprintable() else " " for c in str(name)).split())
    return text.replace("<", "‹").replace(">", "›")[:ACTION_NAME_MAX].strip()


def clean_action_names(names: Dict[int, str]) -> Dict[int, str]:
    out = {int(k): clean_action_name(v) for k, v in names.items() if 0 <= int(k) <= 0xFFFF and can_name(int(k))}
    return {k: v for k, v in out.items() if v}


def set_action_names(names: Dict[int, str]) -> None:
    """Replace all names in use ({} = none), so a removed name goes away too."""
    global _action_names
    _action_names = clean_action_names(names)


def set_midi_labels(labels: Dict[int, str]) -> None:
    """What the MIDI keys are called now ({} = "MIDI 3 ▲"): the controls have names, the keys don't."""
    global _midi_labels
    _midi_labels = dict(labels)


def midi_labels_shown() -> Dict[int, str]:
    """What set_midi_labels() set last (the gesture guide sets each trackball's while it names its keys)."""
    return dict(_midi_labels)


def action_names() -> Dict[int, str]:
    return dict(_action_names)


# ---------------------------------------------------------------------------
# What is printed on the keys of the computer's keyboard
# ---------------------------------------------------------------------------
_key_signs: Dict[int, str] = {}  # keycode → sign, where it isn't the US one; set by keyboard_layouts.show_signs()
_DIGITS = range(0x1E, 0x28)


def set_key_signs(signs: Dict[int, str]) -> None:
    global _key_signs
    _key_signs = dict(signs)


def key_signs_shown() -> Dict[int, str]:
    return dict(_key_signs)


def key_name(code: int, alone: bool = False) -> str:
    """The label of a basic keycode. alone: pressed without other keys. On a French keyboard the key 1 types "&"
    then, but a shortcut with it is still Ctrl+1."""
    label = BASIC_KEYCODES.get(code, ("", f"0x{code:02X}"))[1]
    if 0xE0 <= code <= 0xE7:
        side, name = label.split(" ")
        return f"{side} {mod_words().get(name, name)}"
    sign = _key_signs.get(code)
    if sign is None:
        return label
    if code in _DIGITS:
        return f"{sign} (key {label})" if alone else label
    return sign


def with_key_sign(label: str, code: int) -> str:
    """"Zoom In (Ctrl+=)" with the sign that is on the key: (Ctrl++) on a German keyboard."""
    basic = code & 0xFF
    if basic in _key_signs and 0x0100 <= code <= 0x1FFF:
        us = f"+{BASIC_KEYCODES[basic][1]})"
        if label.endswith(us):
            return f"{label[:-len(us)]}+{key_name(basic)})"
    return label


# In the functions below, `names` are the names for one layer only (keycode → name). They win over
# the names used everywhere: Space can be "Play / Pause" on a VLC layer and nothing elsewhere.
TRANSPARENT_LABEL = "Transparent (does what layer 0 does)"  # exactly: devices.key_in_effect
LayerNames = Optional[Dict[int, str]]


def user_action_name(code: int, names: LayerNames = None) -> str:
    """The user's name for this keycode, or ""."""
    code &= 0xFFFF
    return (names or {}).get(code) or _action_names.get(code, "")


def action_label(code: int, names: LayerNames = None) -> Tuple[str, str]:
    """(name, keys) of a keycode: ("Screenshot", "Shift+Meta+S") with the user's own name,
    ("Next Desktop", "Ctrl+Meta+Right") for a built-in one, (text, "") when there's no name."""
    text = builtin_description(code)
    name, keys = text, ""
    if text.endswith(")") and " (" in text:
        name, keys = text[:-1].split(" (", 1)
    own = user_action_name(code, names)
    return (own, keys or text) if own else (name, keys)


def describe_keycode(code: int, names: LayerNames = None) -> str:
    """Return a short human-readable label for display on buttons and lists."""
    if user_action_name(code, names):
        name, keys = action_label(code, names)
        return f"{name} ({keys})"
    return builtin_description(code)


def builtin_description(code: int) -> str:
    """describe_keycode without the user's own names."""
    code &= 0xFFFF
    combos = MAC_COMBO_NAMES if _IS_MACOS else WINDOWS_COMBO_NAMES if _IS_WINDOWS else FRIENDLY_COMBO_NAMES
    if code in combos:
        return with_key_sign(combos[code], code)
    if code in BASIC_KEYCODES:
        return key_name(code, alone=True)
    if code in _midi_labels:
        return _midi_labels[code]
    if code in PLOOPY_CUSTOM_KEYCODES:
        return PLOOPY_CUSTOM_KEYCODES[code][1]
    if QK_MACRO <= code <= QK_MACRO_MAX:
        return f"Macro {code - QK_MACRO}"

    if QK_LAYER_TAP_MIN <= code <= QK_LAYER_TAP_MAX:
        layer = (code >> 8) & 0x0F
        return f"Hold L{layer} / Tap {key_name(code & 0xFF, alone=True)}"

    if QK_MOD_TAP_MIN <= code <= QK_MOD_TAP_MAX:
        return f"Hold {_mt_mod_text((code >> 8) & 0x1F, False)} / Tap {key_name(code & 0xFF, alone=True)}"

    for name, base, verb in (
        ("TG", QK_TG, "Toggle L"),
        ("MO", QK_MO, "Hold L"),
        ("TO", QK_TO, "Switch L"),
        ("DF", QK_DF, "Default L"),
        ("OSL", QK_OSL, "One-Shot L"),
        ("TT", QK_TT, "Tap-Toggle L"),
    ):
        if base <= code < base + 32:
            return f"{verb}{code - base}"

    if 0x0100 <= code <= 0x1FFF:
        mods = code & 0x1F00
        parts: List[str] = []
        r = "R" if (mods & QK_RMODS) else ""
        if mods & QK_LCTL:
            parts.append(f"{r}Ctrl")
        if mods & QK_LSFT:
            parts.append(f"{r}Shift")
        if mods & QK_LALT:
            parts.append(f"{r}{mod_words()['Alt']}")
        if mods & QK_LGUI:
            parts.append(f"{r}{'Win' if _IS_WINDOWS else mod_words()['Meta']}")
        parts.append(key_name(code & 0xFF))
        return "+".join(parts)

    return f"0x{code:04X}"


def short_button_label(code: int, names: LayerNames = None) -> str:
    """Compact two-line-friendly label for drawing inside trackball buttons."""
    code &= 0xFFFF
    own = user_action_name(code, names)
    if own:
        return own
    if code in _midi_labels:
        return _midi_labels[code].replace(" (", "\n(")
    overrides = {
        0x0000: "None",
        0x0001: "▽",
        0x00D1: "Left\nClick",
        0x00D2: "Right\nClick",
        0x00D3: "Middle\nClick",
        0x00D4: "Back\n(Btn 4)",
        0x00D5: "Forward\n(Btn 5)",
        0x7E00: "Cycle\nDPI",
        0x7E01: "Drag\nScroll",
        0x7E40: "Mirror\nLH/RH",
        0x7E41: "Vert\nScrl/Arr",
        0x7E42: "Horiz\nScrl/Arr",
        0x7E43: "DragScrl\nHold/Tgl",
        0x7E44: "Mouse\nGestures",
        0x7E45: "Drag\nScroll",
        0x7E46: "LED\nBright",
        0x7E47: "Cycle\nDPI",
        0x7E48: "Sniper\nDPI",
        0x7E49: "Sniper\nToggle",
        0x7E4A: "Drag\n2x=Lock",
        0x7E4B: "Drag\nAction",
        0x7E4C: "Task\nNext",
        0x7E4D: "Task\nPrev",
        0x7E4E: "Click /\nGesture",
        **{0x7E4F + i: f"Tap/Hold\n{i + 1}" for i in range(8)},
        0x7E57: "Gestures\nOn/Off",
        0x7E58: "Next\nGesture",
        0x7E59: "Zoom\nBall",
        0x7E5A: "Zoom\nCmd",
        0x7E5B: "Drag\nAction 2",
        0x7E5C: "Layer\nUp",
        0x7E5D: "Layer\nDown",
        0x7E5E: "Scroll\nOn/Off",
        0x7E5F: "Action\nOn/Off",
        0x7E60: "Action 2\nOn/Off",
        0x7E61: "Zoom\nOn/Off",
        0x7E62: "Zoom Cmd\nOn/Off",
        QK_LGUI | 0x001A: "KDE\nOverview",
        QK_LCTL | QK_LGUI | 0x0050: "Prev\nDesktop",
        QK_LCTL | QK_LGUI | 0x004F: "Next\nDesktop",
        QK_LGUI | 0x0050: "Tile\nLeft",
        QK_LGUI | 0x004F: "Tile\nRight",
        QK_LGUI | 0x004B: "Maximize\nWindow",
        QK_LGUI | 0x004E: "Minimize\nWindow",
        QK_LGUI | 0x0007: "Peek\nDesktop",
        QK_LALT | 0x002C: "KRunner",
        QK_LALT | 0x003D: "Close\nWindow",
        QK_LALT | 0x002B: "Switch\nWindow",
        QK_LCTL | 0x0042: "Present\nWindows",
        QK_LCTL | 0x0043: "All\nWindows",
    }
    if code in overrides:
        return overrides[code]
    label = describe_keycode(code)
    if len(label) > 14 and " (" in label:
        label = label.split(" (", 1)[0]
    return label


_CALL_RE = re.compile(r"^([A-Za-z0-9_]+)\((.*)\)$")

_HUMAN_MOD_TOKENS: Dict[str, int] = {
    "CTRL": QK_LCTL,
    "CONTROL": QK_LCTL,
    "CTL": QK_LCTL,
    "LCTRL": QK_LCTL,
    "LCTL": QK_LCTL,
    "RCTRL": QK_RMODS | QK_LCTL,
    "RCTL": QK_RMODS | QK_LCTL,
    "SHIFT": QK_LSFT,
    "SFT": QK_LSFT,
    "LSHIFT": QK_LSFT,
    "LSFT": QK_LSFT,
    "RSHIFT": QK_RMODS | QK_LSFT,
    "RSFT": QK_RMODS | QK_LSFT,
    "ALT": QK_LALT,
    "LALT": QK_LALT,
    "RALT": QK_RMODS | QK_LALT,
    "ALTGR": QK_RMODS | QK_LALT,
    "OPTION": QK_LALT,
    "OPT": QK_LALT,
    "ROPTION": QK_RMODS | QK_LALT,
    "META": QK_LGUI,
    "SUPER": QK_LGUI,
    "WIN": QK_LGUI,
    "GUI": QK_LGUI,
    "CMD": QK_LGUI,
    "COMMAND": QK_LGUI,
    "RCMD": QK_RMODS | QK_LGUI,
    "LMETA": QK_LGUI,
    "LSUPER": QK_LGUI,
    "LWIN": QK_LGUI,
    "LGUI": QK_LGUI,
    "RMETA": QK_RMODS | QK_LGUI,
    "RSUPER": QK_RMODS | QK_LGUI,
    "RWIN": QK_RMODS | QK_LGUI,
    "RGUI": QK_RMODS | QK_LGUI,
}

_HUMAN_KEY_TOKENS: Dict[str, int] = {
    **{chr(65 + i): 0x0004 + i for i in range(26)},
    **{str(i): 0x001E + (i - 1) for i in range(1, 10)},
    "0": 0x0027,
    **{f"F{i}": 0x003A + (i - 1) for i in range(1, 13)},
    **{f"F{i}": 0x0068 + (i - 13) for i in range(13, 25)},
    "ENTER": 0x0028,
    "RETURN": 0x0028,
    "RET": 0x0028,
    "ESC": 0x0029,
    "ESCAPE": 0x0029,
    "BACKSPACE": 0x002A,
    "BSPC": 0x002A,
    "BKSP": 0x002A,
    "TAB": 0x002B,
    "SPACE": 0x002C,
    "SPC": 0x002C,
    "-": 0x002D,
    "MINUS": 0x002D,
    "=": 0x002E,
    "EQUAL": 0x002E,
    "EQUALS": 0x002E,
    "PLUS": 0x002E,
    "[": 0x002F,
    "]": 0x0030,
    "\\": 0x0031,
    ";": 0x0033,
    "'": 0x0034,
    "`": 0x0035,
    "GRAVE": 0x0035,
    "BACKTICK": 0x0035,
    "TILDE": 0x0035,
    ",": 0x0036,
    "COMMA": 0x0036,
    ".": 0x0037,
    "DOT": 0x0037,
    "PERIOD": 0x0037,
    "/": 0x0038,
    "SLASH": 0x0038,
    "PRTSC": 0x0046,
    "PRINT": 0x0046,
    "PRINTSCREEN": 0x0046,
    "INS": 0x0049,
    "INSERT": 0x0049,
    "HOME": 0x004A,
    "PGUP": 0x004B,
    "PAGEUP": 0x004B,
    "DEL": 0x004C,
    "DELETE": 0x004C,
    "END": 0x004D,
    "PGDN": 0x004E,
    "PAGEDOWN": 0x004E,
    "RIGHT": 0x004F,
    "RGHT": 0x004F,
    "LEFT": 0x0050,
    "DOWN": 0x0051,
    "UP": 0x0052,
}


def _key_token(text: str) -> Optional[int]:
    """The key called "enter", ";" or "ö". One that shows another sign now ("\\" on a British keyboard) gives way to
    the key that has the sign."""
    code = _HUMAN_KEY_TOKENS.get(text.upper())
    if code is not None and (code not in _key_signs or code in _DIGITS):
        return code
    return next((c for c, sign in _key_signs.items()
                 if c not in _DIGITS and sign.casefold() == text.casefold()), code)


def _parse_human_shortcut(text: str) -> Optional[int]:
    """Parse human shortcuts like 'meta-alt-c', 'Ctrl+Meta+Left', 'alt+space', 'ctrl+-'."""
    s = text.strip()
    if not s:
        return None

    if "+" in s:
        # Handle trailing '+' as key if someone writes 'ctrl++'
        if s.endswith("++"):
            parts = [p.strip() for p in s[:-2].split("+") if p.strip()] + ["PLUS"]
        else:
            parts = [p.strip() for p in s.split("+") if p.strip()]
    elif "-" in s and len(s) > 1:
        if s.endswith("--"):
            parts = [p.strip() for p in s[:-2].split("-") if p.strip()] + ["-"]
        else:
            parts = [p.strip() for p in s.split("-") if p.strip()]
    else:
        return None

    if len(parts) < 2:
        return None

    mod_mask = 0
    for tok in parts[:-1]:
        u = tok.upper()
        if u not in _HUMAN_MOD_TOKENS:
            return None
        mod_mask |= _HUMAN_MOD_TOKENS[u]

    key_tok = parts[-1].upper()
    basic = _key_token(parts[-1])
    if basic is None and key_tok in _NAME_TO_CODE and _NAME_TO_CODE[key_tok] <= 0xFF:
        basic = _NAME_TO_CODE[key_tok]
    if basic is None:
        return None

    return mod_mask | basic


# Curated list of basic keys for the interactive Shortcut Builder dropdown
BUILDER_KEYS: List[Tuple[str, int]] = [
    *[(chr(65 + i), 0x0004 + i) for i in range(26)],
    *[(str(i), 0x001E + (i - 1)) for i in range(1, 10)],
    ("0", 0x0027),
    ("Left", 0x0050),
    ("Right", 0x004F),
    ("Up", 0x0052),
    ("Down", 0x0051),
    ("Space", 0x002C),
    ("Tab", 0x002B),
    ("Enter", 0x0028),
    ("Escape", 0x0029),
    ("Backspace", 0x002A),
    ("Delete", 0x004C),
    ("Page Up", 0x004B),
    ("Page Down", 0x004E),
    ("Home", 0x004A),
    ("End", 0x004D),
    ("Insert", 0x0049),
    ("Print Screen", 0x0046),
    *[(f"F{i}", 0x003A + (i - 1)) for i in range(1, 13)],
    ("` (Backtick)", 0x0035),
    ("- (Minus)", 0x002D),
    ("= (Equal)", 0x002E),
    ("[", 0x002F),
    ("]", 0x0030),
    ("\\", 0x0031),
    (";", 0x0033),
    ("'", 0x0034),
    (",", 0x0036),
    (".", 0x0037),
    ("/", 0x0038),
]


def builder_keys() -> List[Tuple[str, int]]:
    """BUILDER_KEYS as they are on the computer's keyboard, with its extra key if it has one."""
    out = [(_key_signs.get(code, label) if code not in _DIGITS else label, code) for label, code in BUILDER_KEYS]
    return out + ([(_key_signs[0x64], 0x64)] if 0x64 in _key_signs else [])


_BASIC_TO_HUMAN_KEY: Dict[int, str] = {
    **{0x0004 + i: chr(65 + i) for i in range(26)},
    **{0x001E + (i - 1): str(i) for i in range(1, 10)},
    0x0027: "0",
    **{0x003A + (i - 1): f"F{i}" for i in range(1, 13)},
    **{0x0068 + (i - 13): f"F{i}" for i in range(13, 25)},
    0x0028: "Enter",
    0x0029: "Esc",
    0x002A: "Backspace",
    0x002B: "Tab",
    0x002C: "Space",
    0x002D: "Minus",
    0x002E: "Equal",
    0x002F: "[",
    0x0030: "]",
    0x0031: "\\",
    0x0033: ";",
    0x0034: "'",
    0x0035: "Grave",
    0x0036: ",",
    0x0037: ".",
    0x0038: "/",
    0x0046: "PrintScreen",
    0x0049: "Insert",
    0x004A: "Home",
    0x004B: "PgUp",
    0x004C: "Delete",
    0x004D: "End",
    0x004E: "PgDn",
    0x004F: "Right",
    0x0050: "Left",
    0x0051: "Down",
    0x0052: "Up",
}


def format_human_shortcut(code: int) -> Optional[str]:
    """If `code` is a modifier+key combo (e.g. 0x0C06), return 'Meta+Alt+C'; else None."""
    code &= 0xFFFF
    if not (0x0100 <= code <= 0x1FFF):
        return None
    basic = code & 0x00FF
    key = _key_signs.get(basic) if basic not in _DIGITS else None
    key = key or _BASIC_TO_HUMAN_KEY.get(basic)
    if key is None:
        return None
    mods = code & 0x1F00
    r = "R" if (mods & QK_RMODS) else ""
    parts: List[str] = []
    if mods & QK_LCTL:
        parts.append(f"{r}Ctrl")
    if mods & QK_LGUI:
        parts.append(f"{r}{mod_words()['Meta']}")
    if mods & QK_LALT:
        parts.append(f"{r}{mod_words()['Alt']}")
    if mods & QK_LSFT:
        parts.append(f"{r}Shift")
    if not parts:
        return None
    parts.append(key)
    return "+".join(parts)


def parse_keycode(text: str) -> int:
    """Parse a QMK expression, human shortcut (e.g. 'meta-alt-c'), or hex into a 16-bit QMK keycode."""
    s = text.strip()
    if not s:
        raise ValueError("Empty keycode")

    # Hex or decimal literal
    if s.lower().startswith("0x"):
        val = int(s, 16)
        if not (0 <= val <= 0xFFFF):
            raise ValueError(f"Keycode out of range: {s}")
        return val
    if s.isdigit():
        val = int(s, 10)
        if not (0 <= val <= 0xFFFF):
            raise ValueError(f"Keycode out of range: {s}")
        return val

    upper = s.upper()
    if upper in _NAME_TO_CODE:
        return _NAME_TO_CODE[upper]

    m = _CALL_RE.match(s)
    if m:
        fn = m.group(1).upper()
        arg = m.group(2).strip()
        if fn in LAYER_BASES:
            layer = int(arg, 0)
            if not (0 <= layer < 32):
                raise ValueError(f"Layer out of range (0-31): {layer}")
            return LAYER_BASES[fn] | layer
        if fn == "CUSTOM":
            idx = int(arg, 0)
            if not (0 <= idx < 64):
                raise ValueError(f"CUSTOM index out of range (0-63): {idx}")
            return 0x7E40 + idx
        if fn == "LT":
            parts = [p.strip() for p in arg.split(",", 1)]
            if len(parts) != 2:
                raise ValueError("LT requires 2 arguments: LT(layer, keycode)")
            layer = int(parts[0], 0)
            inner = parse_keycode(parts[1])
            if not (0 <= layer < 16) or inner > 0xFF:
                raise ValueError("LT supports layers 0-15 and basic keycodes only")
            return QK_LAYER_TAP_MIN | (layer << 8) | inner
        if fn == "MT":
            parts = [p.strip() for p in arg.split(",", 1)]
            if len(parts) != 2:
                raise ValueError("MT requires 2 arguments: MT(MOD_LCTL|MOD_LSFT, keycode)")
            mods = 0
            for tok in parts[0].replace(" ", "").split("|"):
                m2 = re.fullmatch(r"MOD_([LR])(CTL|SFT|ALT|GUI)", tok.upper())
                if not m2:
                    raise ValueError(f"Unknown modifier {tok!r} (use MOD_LCTL, MOD_RSFT, …)")
                mods |= {n: bit for bit, n, _h in _MT_MOD_NAMES}[m2.group(2)]
                if m2.group(1) == "R":
                    mods |= 0x10
            inner = parse_keycode(parts[1])
            if inner > 0xFF or not mods & 0x0F:
                raise ValueError("MT needs at least one modifier and a basic keycode")
            return mod_tap_keycode(mods, inner)
        if fn in MOD_PREFIX_MASKS:
            inner = parse_keycode(arg)
            if inner > 0x1FFF:
                raise ValueError(f"Cannot wrap non-basic keycode {arg} with {fn}")
            return MOD_PREFIX_MASKS[fn] | inner

    human = _parse_human_shortcut(s)
    if human is not None:
        return human

    key = _key_token(s)
    if key is not None:
        return key

    raise ValueError(f"Unrecognized QMK keycode or shortcut: {text!r}")


# ---------------------------------------------------------------------------
# Ploopy A+ button metadata (matrix row 0, cols 0..7)
# Verified directly from keymap.c + live EEPROM readout:
#   col 0: Lower-left  (Left Click on RH)
#   col 1: Top-left    (Back / Btn 4 on RH)
#   col 2: Top-mid-L   (Forward / Btn 5 on RH)
#   col 3: Top-mid-R   (Drag Scroll on RH)
#   col 4: Top-right   (Right Click on RH)
#   col 5: Lower-right (Middle Click / Btn 3 on RH)
#   col 6: Left wheel  (Mouse Gestures on RH)
#   col 7: Right wheel (Control Layer on RH)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ButtonSpec:
    col: int
    name: str
    position: str
    default_rh: int


APLUS_BUTTONS: Tuple[ButtonSpec, ...] = (
    ButtonSpec(0, "Lower Left", "Side Left (L-Click)", 0x00D1),
    ButtonSpec(1, "Top Left", "Top Outer Left (Btn 4)", 0x00D4),
    ButtonSpec(2, "Top Mid-Left", "Top Inner Left (Btn 5)", 0x00D5),
    ButtonSpec(3, "Top Mid-Right", "Top Inner Right (Drag Scroll)", 0x7E45),
    ButtonSpec(4, "Top Right", "Top Outer Right (R-Click)", 0x00D2),
    ButtonSpec(5, "Lower Right", "Side Right (M-Click)", 0x00D3),
    ButtonSpec(6, "Left Wheel Press", "Bottom Left Wheel", 0x7E44),
    ButtonSpec(7, "Right Wheel Press", "Bottom Right Wheel", 0x5262),
)

DEFAULT_LAYER_NAMES: Tuple[str, ...] = (
    "L0: Base",
    "L1: Custom 1",
    "L2: Control",
    "L3: KDE Linux",
    "L4: Custom 4",
    "L5: Custom 5",
    "L6: Custom 6",
    "L7: Custom 7",
)

# Stock Ploopy A+ factory keymap (8 layers x 8 cols, ordered col 0..7)
FACTORY_KEYMAP: List[List[int]] = [
    [0x00D1, 0x00D4, 0x00D5, 0x7E45, 0x00D2, 0x00D3, 0x7E44, 0x5262],  # L0
    [0x0001] * 8,
    [0x0000, 0x7E47, 0x7E46, 0x7E41, 0x7E42, 0x7E43, 0x5262, 0x5262],  # L2 Ctrl
    [0x0001] * 8,
    [0x0001] * 8,
    [0x0001] * 8,
    [0x0001] * 8,
    [0x0001] * 8,
]

# What layer 1 (the left-handed base layer) and the first key of layer 2 are in stock firmware and
# in Kloopy's before 0.6
STOCK_LEFT_LAYER: List[int] = [0x00D3, 0x00D2, 0x7E45, 0x00D4, 0x00D5, 0x00D1, 0x5262, 0x7E44]
MIRROR_KEY = 0x7E40

# Recommended Layer 3 keymap for KDE Plasma 6 (col 0..7)
# col 0 (Lower-L): KDE Overview (Meta+W)
# col 1 (Top-L):   Prev Virtual Desktop (Ctrl+Meta+Left)
# col 2 (Top-ML):  Transparent (Button 5 stays Layer 3 toggle/hold!)
# col 3 (Top-MR):  Next Virtual Desktop (Ctrl+Meta+Right)
# col 4 (Top-R):   Close Window (Alt+F4)
# col 5 (Lower-R): KRunner (Alt+Space)
# col 6 (L-Wheel): Quick Tile Left (Meta+Left)
# col 7 (R-Wheel): Quick Tile Right (Meta+Right)
KDE_LAYER3_PRESET: List[int] = [
    QK_LGUI | 0x001A,             # col 0: Meta+W (Overview)
    QK_LCTL | QK_LGUI | 0x0050,   # col 1: Ctrl+Meta+Left (Prev Desktop)
    0x0001,                       # col 2: KC_TRNS (Btn 5 stays L3 toggle/hold)
    QK_LCTL | QK_LGUI | 0x004F,   # col 3: Ctrl+Meta+Right (Next Desktop)
    QK_LALT | 0x003D,             # col 4: Alt+F4 (Close Window)
    QK_LALT | 0x002C,             # col 5: Alt+Space (KRunner)
    QK_LGUI | 0x0050,             # col 6: Meta+Left (Tile Left)
    QK_LGUI | 0x004F,             # col 7: Meta+Right (Tile Right)
]


# Categorized picker entries: list of (label, code)
PICKER_CATEGORIES: Dict[str, List[Tuple[str, int]]] = {
    "KDE Plasma 6": [
        ("KDE Overview (Meta+W)", QK_LGUI | 0x001A),
        ("Prev Virtual Desktop (Ctrl+Meta+Left)", QK_LCTL | QK_LGUI | 0x0050),
        ("Next Virtual Desktop (Ctrl+Meta+Right)", QK_LCTL | QK_LGUI | 0x004F),
        ("Desktop Above (Ctrl+Meta+Up)", QK_LCTL | QK_LGUI | 0x0052),
        ("Desktop Below (Ctrl+Meta+Down)", QK_LCTL | QK_LGUI | 0x0051),
        ("Quick Tile Left (Meta+Left)", QK_LGUI | 0x0050),
        ("Quick Tile Right (Meta+Right)", QK_LGUI | 0x004F),
        ("Quick Tile Top (Meta+Up)", QK_LGUI | 0x0052),
        ("Quick Tile Bottom (Meta+Down)", QK_LGUI | 0x0051),
        ("Maximize Window (Meta+PgUp)", QK_LGUI | 0x004B),
        ("Minimize Window (Meta+PgDn)", QK_LGUI | 0x004E),
        ("KRunner Search (Alt+Space)", QK_LALT | 0x002C),
        ("Close Window (Alt+F4)", QK_LALT | 0x003D),
        ("Switch Window (Alt+Tab)", QK_LALT | 0x002B),
        ("Prev Window (Alt+Shift+Tab)", QK_LALT | QK_LSFT | 0x002B),
        ("Current App Windows (Alt+`)", QK_LALT | 0x0035),
        ("Present Windows (Ctrl+F9)", QK_LCTL | 0x0042),
        ("All Desktops Windows (Ctrl+F10)", QK_LCTL | 0x0043),
        ("Peek at Desktop (Meta+D)", QK_LGUI | 0x0007),
        ("Tiling Editor (Meta+T)", QK_LGUI | 0x0017),
        ("Grid View (Meta+G)", QK_LGUI | 0x000A),
        ("Lock Screen (Ctrl+Alt+L)", QK_LCTL | QK_LALT | 0x000F),
    ],
    "Ploopy & Mouse": [
        ("Left Click (MS_BTN1)", 0x00D1),
        ("Right Click (MS_BTN2)", 0x00D2),
        ("Middle Click (MS_BTN3)", 0x00D3),
        ("Back (MS_BTN4)", 0x00D4),
        ("Forward (MS_BTN5)", 0x00D5),
        ("Mouse Button 6", 0x00D6),
        ("Mouse Button 7", 0x00D7),
        ("Mouse Button 8", 0x00D8),
        ("Drag Scroll (Ploopy A+)", 0x7E45),
        ("Mouse Gestures (Ploopy A+)", 0x7E44),
        ("Cycle DPI (Ploopy A+)", 0x7E47),
        ("Sniper / Precision DPI Hold (Ploopy A+ Custom)", 0x7E48),
        ("Sniper DPI Toggle (Custom FW v2)", 0x7E49),
        ("Drag Scroll: Hold, Double-Tap Locks (Custom FW v2)", 0x7E4A),
        ("Drag Action: Ball Sends Keys (Custom FW v2)", 0x7E4B),
        ("Task Switch Next / Alt+Tab (Custom FW v2)", 0x7E4C),
        ("Task Switch Previous (Custom FW v2)", 0x7E4D),
        ("Click, Hold for Gestures (Custom FW v2)", 0x7E4E),
        ("LED Brightness (Ploopy A+)", 0x7E46),
        ("Drag Scroll: Hold/Toggle (Ploopy A+)", 0x7E43),
        ("Mirror Base Layer LH/RH (Ploopy A+)", 0x7E40),
        ("Vert Scroll: Scroll/Arrows (Ploopy A+)", 0x7E41),
        ("Horiz Scroll: Scroll/Arrows (Ploopy A+)", 0x7E42),
        ("Transparent (KC_TRNS)", 0x0001),
        ("Disabled (KC_NO)", 0x0000),
    ],
    "Layers": [
        *[
            (f"Toggle Layer {i} — TG({i})", QK_TG | i)
            for i in range(8)
        ],
        *[
            (f"Hold Layer {i} — MO({i})", QK_MO | i)
            for i in range(8)
        ],
        *[
            (f"Tap-Toggle Layer {i} — TT({i})", QK_TT | i)
            for i in range(8)
        ],
        *[
            (f"One-Shot Layer {i} — OSL({i})", QK_OSL | i)
            for i in range(8)
        ],
        *[
            (f"Switch To Layer {i} — TO({i})", QK_TO | i)
            for i in range(8)
        ],
    ],
    "Editing & Browser": [
        ("Copy (Ctrl+C)", QK_LCTL | 0x0006),
        ("Paste (Ctrl+V)", QK_LCTL | 0x0019),
        ("Cut (Ctrl+X)", QK_LCTL | 0x001B),
        ("Undo (Ctrl+Z)", QK_LCTL | 0x001D),
        ("Redo (Ctrl+Shift+Z)", QK_LCTL | QK_LSFT | 0x001D),
        ("Redo (Ctrl+Y)", QK_LCTL | 0x001C),
        ("Close Tab (Ctrl+W)", QK_LCTL | 0x001A),
        ("New Tab (Ctrl+T)", QK_LCTL | 0x0017),
        ("Reopen Tab (Ctrl+Shift+T)", QK_LCTL | QK_LSFT | 0x0017),
        ("Next Tab (Ctrl+Tab)", QK_LCTL | 0x002B),
        ("Prev Tab (Ctrl+Shift+Tab)", QK_LCTL | QK_LSFT | 0x002B),
        ("Zoom In (Ctrl+=)", QK_LCTL | 0x002E),
        ("Zoom Out (Ctrl+-)", QK_LCTL | 0x002D),
        ("Zoom Reset (Ctrl+0)", QK_LCTL | 0x0027),
        ("Browser Back", 0x00B6),
        ("Browser Forward", 0x00B7),
        ("Browser Refresh", 0x00B9),
        ("Escape", 0x0029),
        ("Enter", 0x0028),
        ("Delete", 0x004C),
    ],
    "Media & System": [
        ("Play / Pause", 0x00AE),
        ("Next Track", 0x00AB),
        ("Previous Track", 0x00AC),
        ("Volume Up", 0x00A9),
        ("Volume Down", 0x00AA),
        ("Mute Audio", 0x00A8),
        ("Brightness Up", 0x00BD),
        ("Brightness Down", 0x00BE),
        ("Print Screen", 0x0046),
    ],
}


LAYER_UP, LAYER_DOWN = 0x7E5C, 0x7E5D
LAST_KLOOPY_KEY = midi_controls.BALL_SCROLL  # firmware PKC_LAST
MODE_KEYS: Tuple[Tuple[str, int], ...] = (  # firmware with CAP3_MODES (0.7): any button ends them
    ("Drag Scroll On/Off (without holding)", 0x7E5E),
    ("Drag Action On/Off (without holding)", 0x7E5F),
    ("Zoom with the Ball On/Off (Ctrl + scroll)", 0x7E61),
    ("Zoom with the Ball On/Off (Cmd + scroll, macOS)", 0x7E62),
)
LAYER_STEP_KEYS: Tuple[Tuple[str, int], ...] = (  # firmware with CAP3_LAYER_STEP (0.6)
    ("Layer up: next layer in use", LAYER_UP),
    ("Layer down: previous layer in use", LAYER_DOWN),
)

BALL_KEYS: Tuple[Tuple[str, int], ...] = (  # firmware with CAP3_BALL_KEYS (0.6)
    ("Gestures On/Off: the ball makes gestures until pressed again", 0x7E57),
    ("Next Flick Is a Gesture (press and let go, then flick)", 0x7E58),
    ("Zoom with the Ball: hold and roll (Ctrl + scroll)", 0x7E59),
    ("Zoom with the Ball: hold and roll (Cmd + scroll, macOS)", 0x7E5A),
)


def ploopy_mouse_items_for_model(
    model_id: str, has_custom_fw: bool = False, has_ball_keys: bool = False, has_more: bool = False,
    has_modes: bool = False,
) -> List[Tuple[str, int]]:
    """Return model-specific Ploopy & Mouse keycode options for the active device."""
    common_mouse: List[Tuple[str, int]] = [
        ("Left Click (MS_BTN1)", 0x00D1),
        ("Right Click (MS_BTN2)", 0x00D2),
        ("Middle Click (MS_BTN3)", 0x00D3),
        ("Back (MS_BTN4)", 0x00D4),
        ("Forward (MS_BTN5)", 0x00D5),
        ("Mouse Button 6", 0x00D6),
        ("Mouse Button 7", 0x00D7),
        ("Mouse Button 8", 0x00D8),
        ("Scroll Up (MS_WHLU)", 0x00D9),
        ("Scroll Down (MS_WHLD)", 0x00DA),
        ("Scroll Left (MS_WHLL)", 0x00DB),
        ("Scroll Right (MS_WHLR)", 0x00DC),
    ]
    if model_id == "adept" and not has_custom_fw:
        model_specific = [
            ("Drag Scroll (Adept)", 0x7E01),
            ("Cycle DPI (Adept)", 0x7E00),
        ]
    elif model_id in ("nano2", "adept"):
        if has_custom_fw:
            # KDE custom firmware: shared PKC_* codes, without the A+-only wheel/LED/mirror keys
            model_specific = [
                ("Drag Scroll: Hold, Double-Tap Locks", 0x7E4A),
                ("Drag Scroll", 0x7E45),
                ("Drag Scroll: Hold/Toggle Mode", 0x7E43),
                ("Cycle DPI", 0x7E47),
                ("Sniper / Precision DPI Hold", 0x7E48),
                ("Sniper DPI Toggle", 0x7E49),
                ("Mouse Gestures (hold)", 0x7E44),
                ("Drag Action: Ball Sends Keys", 0x7E4B),
                ("Task Switch Next / Alt+Tab", 0x7E4C),
                ("Task Switch Previous", 0x7E4D),
                ("Click, Hold for Gestures", 0x7E4E),
            ]
        else:
            model_specific = [
                ("Drag Scroll (stock Nano)", 0x7E01),
                ("Cycle DPI (stock Nano)", 0x7E00),
            ]
    else:
        model_specific = [
            ("Drag Scroll (A+)", 0x7E45),
            ("Mouse Gestures (A+)", 0x7E44),
            ("Cycle DPI (A+)", 0x7E47),
            ("LED Brightness (A+)", 0x7E46),
            ("Drag Scroll: Hold/Toggle (A+)", 0x7E43),
            ("Mirror Base Layer LH/RH (A+)", 0x7E40),
            ("Vert Wheel: Scroll/Arrows (A+)", 0x7E41),
            ("Horiz Wheel: Scroll/Arrows (A+)", 0x7E42),
        ]
        if has_custom_fw:
            # Kloopy mirrors the layout itself (left_hand.py); the key still works where it is set
            model_specific = [item for item in model_specific if item[1] != MIRROR_KEY]
            model_specific.insert(3, ("Sniper / Precision DPI Hold (Custom FW)", 0x7E48))
            model_specific[4:4] = [
                ("Sniper DPI Toggle (Custom FW v2)", 0x7E49),
                ("Drag Scroll: Hold, Double-Tap Locks (Custom FW v2)", 0x7E4A),
                ("Drag Action: Ball Sends Keys (Custom FW v2)", 0x7E4B),
                ("Task Switch Next / Alt+Tab (Custom FW v2)", 0x7E4C),
                ("Task Switch Previous (Custom FW v2)", 0x7E4D),
                ("Click, Hold for Gestures (Custom FW v2)", 0x7E4E),
            ]

    tail = [
        ("Transparent (KC_TRNS)", 0x0001),
        ("Disabled (KC_NO)", 0x0000),
    ]
    if has_custom_fw and has_ball_keys:
        model_specific += BALL_KEYS
    if has_custom_fw and has_more:
        model_specific.append(("Drag Action 2: Ball Sends Keys (second set)", 0x7E5B))
    if has_custom_fw and has_modes:
        model_specific += MODE_KEYS
        if has_more:
            model_specific.append(("Drag Action 2 On/Off (without holding)", 0x7E60))
    return common_mouse + model_specific + tail

