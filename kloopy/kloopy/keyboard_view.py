"""A clickable keyboard for the Assign pane, like usevia.app's key picker, with the signs of the layout chosen for
the trackball. A key carries what it means (DECISIONS 22), so the picture for a German computer has KC_Z beside KC_T.

Clicking a key emits its QMK keycode, combined with the modifiers switched on below the
keyboard (Ctrl + C gives LCTL(KC_C)). The key on the selected button is highlighted.
"""
from __future__ import annotations

import html
from dataclasses import dataclass, replace
from typing import Dict, List, Optional, Set, Tuple

from PyQt6.QtCore import QMimeData, QPointF, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QDrag, QFont, QFontMetricsF, QMouseEvent, QPainter, QPen
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from .dragged import KEYCODE_MIME, run_drag
from .keyboard_layouts import ISO_KEY, LAYOUTS, US, key_signs, known, meant_code
from .part_focus import PartFocus
from .keycodes import QK_LALT, QK_LCTL, QK_LGUI, QK_LSFT, describe_keycode, key_name
from .plain_text import plain

MOD_MASK = 0x1F00  # QMK's modifier bits on a basic keycode (left Ctrl/Shift/Alt/GUI, right flag)


@dataclass(frozen=True)
class Key:
    label: str
    code: int
    x: float  # key units (1u = one letter key)
    y: float
    w: float = 1.0
    h: float = 1.0


def _row(y: float, x: float, items: List[Tuple[str, int]], w: float = 1.0) -> List[Key]:
    out = []
    for label, code in items:
        out.append(Key(label, code, x, y, w))
        x += w
    return out


def gui_key_name(system: str, desktop: str = "") -> str:
    """What this computer calls the GUI key: Cmd (macOS), Win (Windows), Meta (KDE Plasma),
    Super (GNOME and other Linux desktops). The key and its keycode are the same everywhere."""
    if system == "macos":
        return "Cmd"
    if system == "windows":
        return "Win"
    return "Meta" if desktop == "kde" else "Super"


def _layout(mac: bool, gui: str = "") -> Tuple[List[Key], List[Key]]:
    """(main block with function and navigation keys, number pad)."""
    gui, alt = ("Cmd", "Opt") if mac else (gui or "Win", "Alt")
    keys: List[Key] = [Key("Esc", 0x29, 0, 0)]
    keys += _row(0, 2, [(f"F{i}", 0x3A + i - 1) for i in range(1, 5)])
    keys += _row(0, 6.5, [(f"F{i}", 0x3A + i - 1) for i in range(5, 9)])
    keys += _row(0, 11, [(f"F{i}", 0x3A + i - 1) for i in range(9, 13)])
    keys += _row(0, 15.5, [("PrtSc", 0x46), ("ScLk", 0x47), ("Pause", 0x48)])

    y = 1.5
    keys += _row(y, 0, [("`", 0x35)] + [(str((i + 1) % 10), 0x1E + i) for i in range(10)] + [("-", 0x2D), ("=", 0x2E)])
    keys.append(Key("Bksp", 0x2A, 13, y, 2))
    keys += _row(y, 15.5, [("Ins", 0x49), ("Home", 0x4A), ("PgUp", 0x4B)])

    y = 2.5
    keys.append(Key("Tab", 0x2B, 0, y, 1.5))
    keys += _row(y, 1.5, [(c, 0x04 + ord(c) - ord("A")) for c in "QWERTYUIOP"] + [("[", 0x2F), ("]", 0x30)])
    keys.append(Key("\\", 0x31, 13.5, y, 1.5))
    keys += _row(y, 15.5, [("Del", 0x4C), ("End", 0x4D), ("PgDn", 0x4E)])

    y = 3.5
    keys.append(Key("Caps", 0x39, 0, y, 1.75))
    keys += _row(y, 1.75, [(c, 0x04 + ord(c) - ord("A")) for c in "ASDFGHJKL"] + [(";", 0x33), ("'", 0x34)])
    keys.append(Key("Enter", 0x28, 12.75, y, 2.25))

    y = 4.5
    keys.append(Key("Shift", 0xE1, 0, y, 2.25))
    keys += _row(y, 2.25, [(c, 0x04 + ord(c) - ord("A")) for c in "ZXCVBNM"] + [(",", 0x36), (".", 0x37), ("/", 0x38)])
    keys.append(Key("Shift", 0xE5, 12.25, y, 2.75))
    keys.append(Key("↑", 0x52, 16.5, y))

    y = 5.5
    keys += _row(y, 0, [("Ctrl", 0xE0), (gui, 0xE3), (alt, 0xE2)], 1.25)
    keys.append(Key("Space", 0x2C, 3.75, y, 6.25))
    keys += _row(y, 10, [(alt, 0xE6), (gui, 0xE7), ("Menu", 0x65), ("Ctrl", 0xE4)], 1.25)
    keys += _row(y, 15.5, [("←", 0x50), ("↓", 0x51), ("→", 0x4F)])

    pad: List[Key] = []
    px = 19.0
    pad += _row(1.5, px, [("Num", 0x53), ("/", 0x54), ("*", 0x55), ("-", 0x56)])
    pad += _row(2.5, px, [("7", 0x5F), ("8", 0x60), ("9", 0x61)])
    pad.append(Key("+", 0x57, px + 3, 2.5, 1, 2))
    pad += _row(3.5, px, [("4", 0x5C), ("5", 0x5D), ("6", 0x5E)])
    pad += _row(4.5, px, [("1", 0x59), ("2", 0x5A), ("3", 0x5B)])
    pad.append(Key("Enter", 0x58, px + 3, 4.5, 1, 2))
    pad.append(Key("0", 0x62, px, 5.5, 2))
    pad.append(Key(".", 0x63, px + 2, 5.5))
    return keys, pad


def _for_layout(keys: List[Key], layout: str) -> List[Key]:
    """The main block (as on a US keyboard) with the keys where they are on this layout, and what is on them."""
    signs = key_signs(layout)
    if not signs:
        return keys
    # macOS takes a trackball for a US-style keyboard, where these two are the other way round (keyboard_layouts.py)
    swap = {0x35: ISO_KEY, ISO_KEY: 0x35} if LAYOUTS[layout].mac and ISO_KEY in signs else {}
    out: List[Key] = []
    for k in keys:
        if k.code == 0xE1 and ISO_KEY in signs:
            out += [replace(k, w=1.25), Key("", ISO_KEY, k.x + 1.25, k.y)]
        else:
            out.append(k)
    for i, k in enumerate(out):
        if k.code <= 0x27 or 0x2D <= k.code <= 0x38 or k.code == ISO_KEY:
            code = meant_code(swap.get(k.code, k.code), layout)
            sign = signs.get(code)
            digit = 0x1E <= code <= 0x27
            out[i] = replace(k, code=code, label=f"{sign} {k.label}" if digit and sign else sign or key_name(code))
    return out


MOD_KEYS = {QK_LCTL: 0xE0, QK_LSFT: 0xE1, QK_LALT: 0xE2, QK_LGUI: 0xE3}  # the right-hand keys: + 4


class KeyboardView(PartFocus, QWidget):
    """The drawn keyboard. keyClicked(code) carries the plain key; the page adds modifiers."""

    keyClicked = pyqtSignal(int)

    ROWS = 6.5

    def __init__(self, mac: bool = False, gui: str = "", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._us, self._pad = _layout(mac, gui)
        self._main = self._us
        self.layout_key = US
        self._numpad = False
        self._current_key: Optional[int] = None
        self._current_mods = 0
        self._hover: Optional[Key] = None
        self._press: Optional[Tuple[Key, QPointF]] = None
        self._held: Set[int] = set()
        self.draggable = True
        self.combine = lambda code: code  # the page adds its modifier switches
        self.setMouseTracking(True)
        self.init_part_focus("Keyboard")
        sp = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        sp.setHeightForWidth(True)
        self.setSizePolicy(sp)

    # ---- public ------------------------------------------------------------
    def set_layout_key(self, layout: str) -> None:
        """The keyboard layout to draw. Its signs in tooltips come from keyboard_layouts.show_signs()."""
        if known(layout) != self.layout_key:
            self.layout_key = known(layout)
            self._main = _for_layout(self._us, self.layout_key)
            self._hover = self._press = None
            self.update()

    def set_numpad(self, on: bool) -> None:
        self._numpad = on
        self.updateGeometry()
        self.update()

    def set_current(self, code: Optional[int]) -> None:
        """Highlight the key (and modifiers) of `code`, if it is a plain or modified key."""
        key, mods = None, 0
        if code is not None and 0 <= code <= 0x1FFF:
            key, mods = code & 0xFF, code & MOD_MASK
            if key == 0:
                key = None
        if (key, mods) != (self._current_key, self._current_mods):
            self._current_key, self._current_mods = key, mods
            self.update()

    def set_held(self, codes: Set[int]) -> None:
        """Modifier keys waiting for the key they go with."""
        self._held = set(codes)
        self.update()

    def keys(self) -> List[Key]:
        return self._main + (self._pad if self._numpad else [])

    # ---- geometry ----------------------------------------------------------
    def _units_wide(self) -> float:
        return 23.0 if self._numpad else 18.5

    def _unit(self) -> float:
        return max(8.0, (self.width() - 4) / self._units_wide())

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, w: int) -> int:  # noqa: N802
        return int(max(8.0, (w - 4) / self._units_wide()) * self.ROWS) + 4

    def sizeHint(self) -> QSize:  # noqa: N802
        w = int(self._units_wide() * 26) + 4
        return QSize(w, self.heightForWidth(w))

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        w = int(self._units_wide() * 14) + 4
        return QSize(w, self.heightForWidth(w))

    def _rect(self, k: Key) -> QRectF:
        u = self._unit()
        gap = max(1.0, u * 0.08)
        return QRectF(2 + k.x * u + gap / 2, 2 + k.y * u + gap / 2, k.w * u - gap, k.h * u - gap)

    def key_at(self, pos: QPointF) -> Optional[Key]:
        for k in self.keys():
            if self._rect(k).contains(pos):
                return k
        return None

    # ---- painting ----------------------------------------------------------
    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.palette()
        base = pal.base().color()
        dark = base.lightness() < 128
        face = QColor("#2f3542") if dark else QColor("#f4f6fa")
        edge = QColor("#4b5563") if dark else QColor("#b8c2d0")
        text = pal.text().color()
        accent = pal.highlight().color()
        mod_tint = QColor(accent)
        mod_tint.setAlpha(110)
        u = self._unit()
        font = QFont(self.font())
        font.setPointSizeF(max(6.0, min(11.0, u * 0.30)))
        p.setFont(font)
        fm = QFontMetricsF(font)
        mod_codes = {0xE0: QK_LCTL, 0xE1: QK_LSFT, 0xE2: QK_LALT, 0xE3: QK_LGUI}
        for k in self.keys():
            r = self._rect(k)
            fill = face
            marked = k.code in self._held if self._held else k.code == self._current_key
            if marked:
                fill = accent
            elif not self._held and self._current_mods and mod_codes.get(k.code, 0) & self._current_mods:
                fill = mod_tint
            elif self._hover is k:
                fill = face.lighter(115) if dark else face.darker(108)
            p.setPen(QPen(edge, 1.0))
            p.setBrush(fill)
            p.drawRoundedRect(r, u * 0.12, u * 0.12)
            p.setPen(pal.highlightedText().color() if marked else text)
            avail = r.width() - 3
            width = fm.horizontalAdvance(k.label)
            if width > avail:  # long names (PrtSc, Home): smaller text rather than "Ho…"
                small = QFont(font)
                small.setPointSizeF(max(4.0, font.pointSizeF() * avail / width))
                p.setFont(small)
                label = QFontMetricsF(small).elidedText(k.label, Qt.TextElideMode.ElideRight, avail)
                p.drawText(r, Qt.AlignmentFlag.AlignCenter, label)
                p.setFont(font)
            else:
                p.drawText(r, Qt.AlignmentFlag.AlignCenter, k.label)
        self.paint_focus_ring(p)
        p.end()

    # ---- keyboard use (PartFocus): a part is the key's place in keys() --------
    def parts(self) -> Dict[int, QRectF]:
        return {n: self._rect(k) for n, k in enumerate(self.keys())}

    def first_part(self) -> Optional[int]:
        return next((n for n, k in enumerate(self.keys()) if k.code == self._current_key), 0)

    def part_text(self, part: int) -> str:
        key = self.keys()[part]
        return plain(describe_keycode(key.code)) + (", held" if key.code in self._held else "")

    def choose_part(self, part: int) -> None:
        self.keyClicked.emit(self.keys()[part].code)

    # ---- mouse -------------------------------------------------------------
    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self.draggable and self._press is not None and event.buttons() & Qt.MouseButton.LeftButton:
            key, start = self._press
            if (event.position() - start).manhattanLength() >= QApplication.startDragDistance():
                self._press = None
                md = QMimeData()
                code = self.combine(key.code)
                md.setData(KEYCODE_MIME, str(code).encode("ascii"))
                md.setText(describe_keycode(code))
                drag = QDrag(self)
                drag.setMimeData(md)
                run_drag(drag)
                return
        k = self.key_at(event.position())
        if k is not self._hover:
            self._hover = k
            self.setCursor(Qt.CursorShape.PointingHandCursor if k else Qt.CursorShape.ArrowCursor)
            if k:
                QToolTip.showText(event.globalPosition().toPoint(), plain(describe_keycode(k.code)), self)
            self.update()

    def leaveEvent(self, _event) -> None:  # noqa: N802
        if self._hover is not None:
            self._hover = None
            self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            k = self.key_at(event.position())
            self._press = (k, event.position()) if k is not None else None

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        # a click (no drag) assigns the key
        if event.button() == Qt.MouseButton.LeftButton and self._press is not None:
            key, _ = self._press
            self._press = None
            if self.key_at(event.position()) is key:
                self.keyClicked.emit(key.code)


class KeyboardPage(QWidget):
    """Keyboard plus "hold with it" modifier switches; emits keycodeChosen(code).

    A modifier on the keyboard works like its switch: it stays held for the next key, so that
    Alt, F2 gives Alt+F2. "Only Alt" chooses the modifier by itself."""

    keycodeChosen = pyqtSignal(int)
    layoutRequested = pyqtSignal()  # "Change…"

    def __init__(self, mac: bool = False, gui: str = "", parent: Optional[QWidget] = None) -> None:
        """gui: the label for the GUI key (see gui_key_name); macOS always uses Cmd."""
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(4, 4, 4, 4)
        self.view = KeyboardView(mac, gui)
        self.view.keyClicked.connect(self._on_key)
        self.view.combine = self._combine
        v.addWidget(self.view)

        row = QHBoxLayout()
        row.addWidget(QLabel("Hold with it:"))
        gui, alt = ("Cmd", "Option") if mac else (gui or "Win", "Alt")
        self.mod_buttons = {}
        for title, bit in (("Ctrl", QK_LCTL), ("Shift", QK_LSFT), (alt, QK_LALT), (gui, QK_LGUI)):
            b = QPushButton(title)
            b.setCheckable(True)
            b.setToolTip(f"Switch on, then click a key: gives {title}+key")
            b.toggled.connect(lambda on, bit=bit: self._on_mod(bit, on))
            b.setMinimumWidth(b.fontMetrics().horizontalAdvance(title) + 16)  # else 80 each
            self.mod_buttons[bit] = b
            row.addWidget(b)
        self._held: Dict[int, int] = {}  # modifier bit → the key that is held for it
        self.btn_only = QPushButton()
        self.btn_only.clicked.connect(lambda: self._choose(next(iter(self._held.values()))))
        self.btn_only.hide()
        row.addWidget(self.btn_only)
        row.addStretch(1)
        self.chk_numpad = QCheckBox("Numpad")
        self.chk_numpad.toggled.connect(self.view.set_numpad)
        row.addWidget(self.chk_numpad)
        v.addLayout(row)
        hint = self.hint = QLabel("Click a key to assign it to the selected button, or drag it onto a button. "
                                  "Media, F13–F24 and more: the lists on the left or the search.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: gray;")
        v.addWidget(hint)
        self.lbl_held = QLabel()
        self.lbl_held.setWordWrap(True)
        self.lbl_held.hide()
        v.addWidget(self.lbl_held)
        self.can_change_layout = False
        self.lbl_layout = QLabel()
        self.lbl_layout.linkActivated.connect(lambda _link: self.layoutRequested.emit())
        v.addWidget(self.lbl_layout)
        v.addStretch(1)

    def show_layout(self) -> None:
        self.lbl_layout.setText(f"Layout for shortcuts: {html.escape(LAYOUTS[self.view.layout_key].name)}"
                                + (" · <a href='layout'>Change…</a>" if self.can_change_layout else ""))

    def mods(self) -> int:
        """The held modifiers as keycode bits; QMK can only mark all of them as right-hand keys."""
        right = bool(self._held) and all(code >= 0xE4 for code in self._held.values())
        return sum(self._held) | (0x1000 if right else 0)

    def _on_mod(self, bit: int, on: bool) -> None:
        if on:
            self._held.setdefault(bit, MOD_KEYS[bit])
        else:
            self._held.pop(bit, None)
        self.view.set_held(set(self._held.values()))
        names = [("Right " if code >= 0xE4 else "") + self.mod_buttons[b].text() for b, code in self._held.items()]
        self.btn_only.setVisible(len(names) == 1)
        self.hint.setVisible(not names)
        self.lbl_held.setVisible(bool(names))
        if names:
            self.btn_only.setText(f"Only {names[0]}")
            self.lbl_held.setText(f"<b>{'+'.join(names)}</b> is held: now click the key that goes with it"
                                  + (f", or “Only {names[0]}”." if len(names) == 1 else "."))

    def set_current(self, code: Optional[int]) -> None:
        self.view.set_current(code)

    def _combine(self, code: int) -> int:
        mods = self.mods()
        if mods and code < 0xE0:  # a modifier key with modifiers makes no sense; send it plain
            code |= mods
        return code

    def _on_key(self, code: int) -> None:
        bit = next((b for b, key in MOD_KEYS.items() if code in (key, key + 4)), None)
        if bit is not None and self.mod_buttons[bit].isEnabled():
            on = self._held.get(bit) != code  # the same key again lets it go
            self.mod_buttons[bit].setChecked(False)
            if on:
                self._held[bit] = code
                self.mod_buttons[bit].setChecked(True)
            return
        self._choose(self._combine(code))

    def _choose(self, code: int) -> None:
        for b in self.mod_buttons.values():
            b.setChecked(False)  # one combination per click, like the Shortcut page
        self.keycodeChosen.emit(code)
