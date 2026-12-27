"""Key names as usevia.app writes and reads them in .layout.json files, where they differ from
Kloopy's (QMK renamed some, e.g. KC_MS_BTN1 -> MS_BTN1, and usevia.app only knows the old ones).
Checked against the-via/app, src/utils/key-to-byte, on 2026-12-26. Codes without a name there are
written as TO(n), LT(...), CUSTOM(n) or MACRO(n)."""

from __future__ import annotations

import re
from typing import Dict

from .keycodes import QK_LAYER_MOD_MAX, QK_LAYER_MOD_MIN, QK_MACRO, QK_MACRO_MAX, format_keycode, parse_keycode

VIA_NAMES: Dict[int, str] = {
    0x0032: "KC_NUHS",
    0x0047: "KC_SLCK",
    0x0053: "KC_NLCK",
    0x0064: "KC_NUBS",
    0x0066: "KC_POWER",
    0x0067: "KC_PEQL",
    0x0074: "KC_EXECUTE",
    0x0075: "KC_HELP",
    0x0076: "KC_MENU",
    0x0077: "KC_SELECT",
    0x0078: "KC_STOP",
    0x0079: "KC_AGAIN",
    0x007A: "KC_UNDO",
    0x007B: "KC_CUT",
    0x007C: "KC_COPY",
    0x007D: "KC_PASTE",
    0x007E: "KC_FIND",
    0x0082: "KC_LCAP",
    0x0083: "KC_LNUM",
    0x0084: "KC_LSCR",
    0x0085: "KC_PCMM",
    0x0086: "KC_KP_EQUAL_AS400",
    0x0087: "KC_RO",
    0x0088: "KC_KANA",
    0x0089: "KC_JYEN",
    0x008A: "KC_HENK",
    0x008B: "KC_MHEN",
    0x008C: "KC_INT6",
    0x008D: "KC_INT7",
    0x008E: "KC_INT8",
    0x008F: "KC_INT9",
    0x0090: "KC_HAEN",
    0x0091: "KC_HANJ",
    0x0092: "KC_LANG3",
    0x0093: "KC_LANG4",
    0x0094: "KC_LANG5",
    0x0095: "KC_LANG6",
    0x0096: "KC_LANG7",
    0x0097: "KC_LANG8",
    0x0098: "KC_LANG9",
    0x0099: "KC_ERAS",
    0x009A: "KC_SYSREQ",
    0x009B: "KC_CANCEL",
    0x009C: "KC_CLR",
    0x009D: "KC_PRIOR",
    0x00A0: "KC_OUT",
    0x00A1: "KC_OPER",
    0x00A2: "KC_CLEAR_AGAIN",
    0x00A3: "KC_CRSEL",
    0x00A4: "KC_EXSEL",
    0x00B0: "KC_EJCT",
    0x00B1: "KC_MAIL",
    0x00B2: "KC_CALC",
    0x00B3: "KC_MYCM",
    0x00B4: "KC_WWW_SEARCH",
    0x00B5: "KC_WWW_HOME",
    0x00B6: "KC_WWW_BACK",
    0x00B7: "KC_WWW_FORWARD",
    0x00B8: "KC_WWW_STOP",
    0x00B9: "KC_WWW_REFRESH",
    0x00BA: "KC_WWW_FAVORITES",
    0x00BB: "KC_MFFD",
    0x00BC: "KC_MRWD",
    0x00C1: "KC_MCTL",
    0x00C2: "KC_LPAD",
    0x00CD: "KC_MS_UP",
    0x00CE: "KC_MS_DOWN",
    0x00CF: "KC_MS_LEFT",
    0x00D0: "KC_MS_RIGHT",
    0x00D1: "KC_MS_BTN1",
    0x00D2: "KC_MS_BTN2",
    0x00D3: "KC_MS_BTN3",
    0x00D4: "KC_MS_BTN4",
    0x00D5: "KC_MS_BTN5",
    0x00D6: "KC_MS_BTN6",
    0x00D7: "KC_MS_BTN7",
    0x00D8: "KC_MS_BTN8",
    0x00D9: "KC_MS_WH_UP",
    0x00DA: "KC_MS_WH_DOWN",
    0x00DB: "KC_MS_WH_LEFT",
    0x00DC: "KC_MS_WH_RIGHT",
    0x00DD: "KC_MS_ACCEL0",
    0x00DE: "KC_MS_ACCEL1",
    0x00DF: "KC_MS_ACCEL2",
}
VIA_CODES: Dict[str, int] = {name: code for code, name in VIA_NAMES.items()} | {"KC_CLEAR": 0x009C}

VIA_CUSTOM_BASE = 0x7E00  # usevia.app's CUSTOM(0), for our VIA protocol version (12 and later)
_MODS = {"CTL": 1, "SFT": 2, "ALT": 4, "GUI": 8}


def format_via(code: int) -> str:
    """A keycode the way usevia.app reads it."""
    code &= 0xFFFF
    if QK_MACRO <= code <= QK_MACRO_MAX:
        return f"MACRO({code - QK_MACRO})"
    if VIA_CUSTOM_BASE <= code <= VIA_CUSTOM_BASE + 0xFF:
        return f"CUSTOM({code - VIA_CUSTOM_BASE})"
    text, basic = format_keycode(code), code & 0xFF
    if basic in VIA_NAMES and (code <= 0x4FFF):
        text = VIA_NAMES[basic] if code <= 0xFF else text.replace(format_keycode(basic), VIA_NAMES[basic])
    # combinations it has no short name for
    return re.sub(r"^LCS\((.*)\)$", r"LCTL(LSFT(\1))", re.sub(r"^LCG\((.*)\)$", r"LCTL(LGUI(\1))", text))


def _via_mods(text: str) -> int:
    mods = 0
    for tok in text.replace(" ", "").split("|"):
        m = re.fullmatch(r"MOD_([LR])(CTL|SFT|ALT|GUI)", tok.upper())
        if not m:
            raise ValueError(f"Unknown modifier {tok!r}")
        mods |= _MODS[m[2]] | (0x10 if m[1] == "R" else 0)
    return mods


def parse_via(text: str, custom_base: int = VIA_CUSTOM_BASE) -> int:
    """A keycode as usevia.app writes it. ValueError if Kloopy doesn't know it."""
    s = text.strip()
    m = re.fullmatch(r"(CUSTOM|MACRO)\((\d+)\)", s, re.IGNORECASE)
    if m:
        n = int(m[2])
        if m[1].upper() == "MACRO":
            if n > QK_MACRO_MAX - QK_MACRO:
                raise ValueError(f"No such macro: {s}")
            return QK_MACRO + n
        if n > 0xFF:
            raise ValueError(f"No such custom key: {s}")
        return (custom_base if n < 0x40 else VIA_CUSTOM_BASE) + n
    m = re.fullmatch(r"OSM\((.+)\)", s, re.IGNORECASE)
    if m:
        return 0x52A0 | _via_mods(m[1])
    m = re.fullmatch(r"LM\(\s*(\d+)\s*,(.+)\)", s, re.IGNORECASE)
    if m and int(m[1]) < 16:
        code = QK_LAYER_MOD_MIN | (int(m[1]) << 5) | _via_mods(m[2])
        if code <= QK_LAYER_MOD_MAX:
            return code
    return parse_keycode(re.sub(r"\w+", lambda w: f"0x{VIA_CODES[w[0]]:04X}" if w[0] in VIA_CODES else w[0], s))
