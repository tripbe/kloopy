"""Qt key events -> QMK basic keycodes (US layout), shared by the shortcut and macro recorders."""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import Qt

# Qt.Key -> QMK basic keycode (0x00..0xFF) for interactive shortcut capture
QT_KEY_TO_QMK = {
    **{getattr(Qt.Key, f"Key_{chr(65 + i)}"): 0x0004 + i for i in range(26)},
    Qt.Key.Key_1: 0x001E,
    Qt.Key.Key_2: 0x001F,
    Qt.Key.Key_3: 0x0020,
    Qt.Key.Key_4: 0x0021,
    Qt.Key.Key_5: 0x0022,
    Qt.Key.Key_6: 0x0023,
    Qt.Key.Key_7: 0x0024,
    Qt.Key.Key_8: 0x0025,
    Qt.Key.Key_9: 0x0026,
    Qt.Key.Key_0: 0x0027,
    Qt.Key.Key_Return: 0x0028,
    Qt.Key.Key_Enter: 0x0028,
    Qt.Key.Key_Escape: 0x0029,
    Qt.Key.Key_Backspace: 0x002A,
    Qt.Key.Key_Tab: 0x002B,
    Qt.Key.Key_Backtab: 0x002B,
    Qt.Key.Key_Space: 0x002C,
    Qt.Key.Key_Minus: 0x002D,
    Qt.Key.Key_Equal: 0x002E,
    Qt.Key.Key_BracketLeft: 0x002F,
    Qt.Key.Key_BracketRight: 0x0030,
    Qt.Key.Key_Backslash: 0x0031,
    Qt.Key.Key_Semicolon: 0x0033,
    Qt.Key.Key_Apostrophe: 0x0034,
    Qt.Key.Key_QuoteLeft: 0x0035,
    Qt.Key.Key_Comma: 0x0036,
    Qt.Key.Key_Period: 0x0037,
    Qt.Key.Key_Slash: 0x0038,
    **{getattr(Qt.Key, f"Key_F{i}"): 0x003A + (i - 1) for i in range(1, 13)},
    Qt.Key.Key_Print: 0x0046,
    Qt.Key.Key_Insert: 0x0049,
    Qt.Key.Key_Home: 0x004A,
    Qt.Key.Key_PageUp: 0x004B,
    Qt.Key.Key_Delete: 0x004C,
    Qt.Key.Key_End: 0x004D,
    Qt.Key.Key_PageDown: 0x004E,
    Qt.Key.Key_Right: 0x004F,
    Qt.Key.Key_Left: 0x0050,
    Qt.Key.Key_Down: 0x0051,
    Qt.Key.Key_Up: 0x0052,
}

QT_KEY_TO_QMK.update(
    {
        **{getattr(Qt.Key, f"Key_F{i}"): 0x0068 + (i - 13) for i in range(13, 25)},
        Qt.Key.Key_CapsLock: 0x0039,
        Qt.Key.Key_ScrollLock: 0x0047,
        Qt.Key.Key_Pause: 0x0048,
        Qt.Key.Key_NumLock: 0x0053,
        Qt.Key.Key_Menu: 0x0065,
        Qt.Key.Key_MediaPlay: 0x00AE,
        Qt.Key.Key_MediaTogglePlayPause: 0x00AE,
        Qt.Key.Key_MediaNext: 0x00AB,
        Qt.Key.Key_MediaPrevious: 0x00AC,
        Qt.Key.Key_MediaStop: 0x00AD,
        Qt.Key.Key_VolumeUp: 0x00A9,
        Qt.Key.Key_VolumeDown: 0x00AA,
        Qt.Key.Key_VolumeMute: 0x00A8,
    }
)

# Modifier keys pressed on their own (used by the macro recorder)
QT_MODIFIER_TO_QMK = {
    Qt.Key.Key_Control: 0x00E0,
    Qt.Key.Key_Shift: 0x00E1,
    Qt.Key.Key_Alt: 0x00E2,
    Qt.Key.Key_Meta: 0x00E3,
    Qt.Key.Key_Super_L: 0x00E3,
    Qt.Key.Key_Super_R: 0x00E7,
    Qt.Key.Key_AltGr: 0x00E6,
}

# Shifted symbols arrive as their own Qt keys; map them to the unshifted key
_SHIFTED = {
    Qt.Key.Key_Exclam: 0x001E, Qt.Key.Key_At: 0x001F, Qt.Key.Key_NumberSign: 0x0020,
    Qt.Key.Key_Dollar: 0x0021, Qt.Key.Key_Percent: 0x0022, Qt.Key.Key_AsciiCircum: 0x0023,
    Qt.Key.Key_Ampersand: 0x0024, Qt.Key.Key_Asterisk: 0x0025, Qt.Key.Key_ParenLeft: 0x0026,
    Qt.Key.Key_ParenRight: 0x0027, Qt.Key.Key_Underscore: 0x002D, Qt.Key.Key_Plus: 0x002E,
    Qt.Key.Key_BraceLeft: 0x002F, Qt.Key.Key_BraceRight: 0x0030, Qt.Key.Key_Bar: 0x0031,
    Qt.Key.Key_Colon: 0x0033, Qt.Key.Key_QuoteDbl: 0x0034, Qt.Key.Key_AsciiTilde: 0x0035,
    Qt.Key.Key_Less: 0x0036, Qt.Key.Key_Greater: 0x0037, Qt.Key.Key_Question: 0x0038,
}


def qmk_for_qt_key(key: int, mac: bool = False) -> Optional[int]:
    """Basic QMK keycode for a Qt key (modifiers included), or None if unknown. mac: Qt calls the
    Cmd key Control there, and the Control key Meta."""
    if mac and key in (Qt.Key.Key_Control, Qt.Key.Key_Meta):
        return 0x00E3 if key == Qt.Key.Key_Control else 0x00E0
    if key in QT_MODIFIER_TO_QMK:
        return QT_MODIFIER_TO_QMK[key]
    if key in QT_KEY_TO_QMK:
        return QT_KEY_TO_QMK[key]
    return _SHIFTED.get(key)


def shortcut_key(key: int, layout: str) -> Optional[int]:
    """The key of a recorded shortcut, by its US name (DECISIONS 22), on a computer with this keyboard layout. Qt
    reports the sign, so Ctrl+Shift+1 comes as "!" and the key right of L as "Ö" on a German keyboard. None: no key
    has this sign on its own or with Shift."""
    key = int(key)
    if not 0x20 < key < 0x10000 or 0x41 <= key <= 0x5A:  # keys without a sign, and letters: they are what they mean
        return QT_KEY_TO_QMK.get(key)
    from .keyboard_layouts import key_of_sign  # late import: it needs the layout files

    sign = chr(key)
    found = key_of_sign(sign, layout)
    if found is None:
        found = key_of_sign(sign.lower(), layout)
    return QT_KEY_TO_QMK.get(key) if found is None and sign.isdigit() else found
