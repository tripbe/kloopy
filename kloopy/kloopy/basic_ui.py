"""Basic mode's own parts, as drawn in docs/ui/sketches.html.

The controls here hold no values of their own: they move the expert controls (custom_tabs.py and the
KDE mouse settings), so a setting has one value, one undo step and one way to the trackball.
"""

from __future__ import annotations

import math
import re
from typing import Callable, List, Optional, Sequence, Tuple

from PyQt6.QtCore import QMimeData, QPointF, QRectF, QSize, Qt, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices, QDrag, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QAbstractButton,
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from .dragged import KEYCODE_MIME, run_drag
from . import basic_words, platform_support
from .keycodes import (
    LAYER_DOWN, LAYER_UP, QK_MACRO, QK_MACRO_MAX, describe_keycode, gesture_tap_problem, layer_of_key,
    short_button_label, user_action_name, wheel_turn_problem,
)

SCROLL_KEYS = {0x7E01, 0x7E45}
BASIC_NAMES = {
    0x0000: "Nothing",
    0x0001: "Same as on layer 0",
    0x00D1: "Left click",
    0x00D2: "Right click",
    0x00D3: "Middle click",
    0x00D4: "Back",
    0x00D5: "Forward",
    0x7E00: "Change the pointer speed",
    0x7E01: "Scroll with the ball",
    0x7E44: "Gestures",
    0x7E45: "Scroll with the ball",
    0x7E47: "Change the pointer speed",
    0x7E48: "Sniper",
    0x7E49: "Sniper on / off",
    0x7E4A: "Scroll with the ball, double tap locks",
    0x7E4E: "Click, and gestures while held",
    0x7E57: "Gestures on / off",
    0x7E58: "Next flick is a gesture",
    0x7E59: "Zoom with the ball",
    0x7E5A: "Zoom with the ball (Cmd)",
    0x7E5E: "Scroll with the ball on / off",
    0x7E5F: "Drag action on / off",
    0x7E60: "Second drag action on / off",
    0x7E61: "Zoom with the ball on / off",
    0x7E62: "Zoom with the ball on / off (Cmd)",
    LAYER_UP: "Layer up",
    LAYER_DOWN: "Layer down",
}


def basic_name(code: int, names=None) -> str:
    """An action in plain words: no key codes, button numbers or firmware names."""
    own = user_action_name(code, names)
    if own:
        return own
    if code in BASIC_NAMES:
        return BASIC_NAMES[code]
    if code in basic_words.SETTING_KEYS:
        return basic_words.SETTING_KEYS[code]
    layer = basic_words.layer_key_name(code)
    if layer:
        return layer
    return re.sub(r" \((Btn \d+|stock Ploopy|A\+)\)", "", describe_keycode(code, names))


def basic_button_label(code: int) -> str:
    """The same for the picture, where there is little room."""
    if code in basic_words.SETTING_LABELS:
        return basic_words.SETTING_LABELS[code]
    if 0x5200 <= code <= 0x52FF and layer_of_key(code) is not None:
        return basic_words.layer_key_label(code) or f"Layer {layer_of_key(code)}"
    return re.sub(r"\n\(Btn \d+\)", "", short_button_label(code))


def everyday_actions() -> Tuple[Tuple[str, int], ...]:
    cmd = 0x0800 if platform_support.IS_MACOS else 0x0100
    return (("Copy", cmd | 0x06), ("Paste", cmd | 0x19), ("Undo", cmd | 0x1D),
            ("Play / Pause", 0x00AE), ("Mute", 0x00A8), ("Close tab", cmd | 0x1A))


# --- small parts -------------------------------------------------------------------------------

TILE_STYLE = """
QPushButton { text-align: left; padding: 8px 10px; border: 1px solid palette(mid); border-radius: 4px;
              background: palette(base); color: palette(text); }
QPushButton:hover, QPushButton:focus { border-color: palette(highlight); }
QPushButton:checked { border: 2px solid palette(highlight); padding: 7px 9px; font-weight: 600; }
QPushButton:disabled { color: palette(mid); }
"""
CARD_STYLE = "#card { border: 1px solid palette(mid); border-radius: 6px; background: palette(alternate-base); }"
MAIN_STYLE = ("QPushButton { background: palette(highlight); color: palette(highlighted-text); font-weight: 600; "
              "border: 1px solid palette(highlight); border-radius: 4px; padding: 6px 13px; }"
              "QPushButton:focus { border-color: palette(text); }"
              "QPushButton:disabled { background: palette(button); color: gray; border-color: gray; }")


def heading(text: str, size: float = 1.2) -> QLabel:
    lbl = QLabel(text)
    f = lbl.font()
    f.setBold(True)
    f.setPointSizeF(f.pointSizeF() * size)
    lbl.setFont(f)
    lbl.setWordWrap(True)
    return lbl


class WrappedLabel(QLabel):
    """Wrapped text that reserves the height it needs at its width. A layout's smallest size doesn't
    count wrapped lines, so in a low window other things would cover them."""

    def __init__(self, text: str = "") -> None:
        super().__init__(text)
        self.setWordWrap(True)

    def setText(self, text: str) -> None:  # noqa: N802
        super().setText(text)
        self._reserve()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._reserve()

    def _reserve(self) -> None:
        if self.width() > 0:  # 0: hidden in a splitter
            self.setMinimumHeight(0)  # Qt would count it in, and the label could only grow
            self.setMinimumHeight(max(0, self.heightForWidth(self.width())))


def short_file_name(name: str, most: int = 40) -> str:
    """A label can't break a long name, so it would widen the window: the middle is left out."""
    return name if len(name) <= most else f"{name[:most - 16]}…{name[-15:]}"


def muted(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setWordWrap(True)
    lbl.setStyleSheet("color: gray;")
    return lbl


class ModeToggle(QAbstractButton):
    """One switch between basic and expert mode: Basic ( o) Expert. On = expert."""

    def __init__(self, choose: Callable[[bool], object], parent=None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setAccessibleName("Expert mode")
        self.setToolTip("Basic: what most people need, in plain words.\n"
                        "Expert: every setting, key codes, macros and firmware.")
        self.clicked.connect(lambda on: choose(on))

    def _widths(self) -> Tuple[int, int, int]:
        f = self.font()
        f.setBold(True)
        from PyQt6.QtGui import QFontMetrics

        fm = QFontMetrics(f)
        return fm.horizontalAdvance("Basic"), fm.horizontalAdvance("Expert"), fm.height()

    def sizeHint(self) -> QSize:  # noqa: N802
        a, b, h = self._widths()
        return QSize(a + b + 2 * h + 28, h + 12)

    def paintEvent(self, _event) -> None:  # noqa: N802
        a, _b, h = self._widths()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal, on = self.palette(), self.isChecked()
        track = QRectF(a + 14, (self.height() - h) / 2, 2 * h, h)
        for text, rect, active in (
            ("Basic", QRectF(4, 0, a + 2, self.height()), not on),
            ("Expert", QRectF(track.right() + 10, 0, self.width() - track.right() - 10, self.height()), on),
        ):
            f = self.font()
            f.setBold(active)
            p.setFont(f)
            p.setPen(pal.windowText().color() if active else pal.placeholderText().color())
            p.drawText(rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(pal.highlight() if on else pal.mid())
        p.drawRoundedRect(track, h / 2, h / 2)
        p.setBrush(pal.base())
        x = track.right() - h + 2 if on else track.left() + 2
        p.drawEllipse(QRectF(x, track.top() + 2, h - 4, h - 4))
        if self.hasFocus():
            p.setPen(pal.highlight().color())
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 4, 4)
        p.end()


class LockCard(QFrame):
    """What a page could do with Kloopy's firmware, and the way to it."""

    moreRequested = pyqtSignal()

    def __init__(self, title: str, text: str, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        self.setStyleSheet(CARD_STYLE)
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 14, 14, 14)
        v.addWidget(heading(title, 1.1))
        lbl = QLabel(text)
        lbl.setWordWrap(True)
        v.addWidget(lbl)
        self.btn_more = QPushButton("See what Kloopy's firmware adds…")
        self.btn_more.setStyleSheet(MAIN_STYLE)
        self.btn_more.clicked.connect(self.moreRequested.emit)
        v.addWidget(self.btn_more, alignment=Qt.AlignmentFlag.AlignLeft)


# --- Buttons: what a button does ---------------------------------------------------------------

def desktop_actions() -> Tuple[Tuple[str, int], ...]:
    """What gestures are mostly used for, with this system's shortcuts."""
    system = platform_support.desktop()
    prev, nxt, overview, show = {
        "windows": (0x0950, 0x094F, 0x082B, 0x0807),  # Ctrl+Win+Left/Right, Win+Tab, Win+D
        "macos": (0x0150, 0x014F, 0x0152, 0x0044),  # Ctrl+Left/Right/Up, F11
        "gnome": (0x0C50, 0x0C4F, 0x00E3, 0x0807),  # Super+Alt+Left/Right, Super, Super+D
    }.get(system, (0x0950, 0x094F, 0x081A, 0x0807))  # KDE: Ctrl+Meta+Left/Right, Meta+W, Meta+D
    return (("Previous desktop", prev), ("Next desktop", nxt), ("Overview", overview),
            ("Show desktop", show), ("Back", 0xD4), ("Forward", 0xD5))


LAYER_STEP_TIP = "Goes to the next or previous layer that has actions of its own, and round again"


class ActionTile(QPushButton):
    """An action: click it, or drag it onto a button or a gesture."""

    def __init__(self, text: str, code: int) -> None:
        super().__init__(text)
        self.setCheckable(True)
        self.setProperty("code", code)
        self._press: Optional[QPointF] = None

    def drag_data(self) -> QMimeData:
        md = QMimeData()
        md.setData(KEYCODE_MIME, str(int(self.property("code"))).encode("ascii"))
        return md

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self._press = event.position() if event.button() == Qt.MouseButton.LeftButton else None
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if (self._press is not None and event.buttons() & Qt.MouseButton.LeftButton
                and (event.position() - self._press).manhattanLength() >= QApplication.startDragDistance()):
            start, self._press = self._press, None
            self.setDown(False)  # dragged, not clicked
            drag = QDrag(self)
            drag.setMimeData(self.drag_data())
            drag.setPixmap(self.grab())
            drag.setHotSpot(start.toPoint())
            run_drag(drag)
            return
        super().mouseMoveEvent(event)


class ActionTiles(QWidget):
    """Common actions as tiles. The one that is set now is framed."""

    chosen = pyqtSignal(int)
    shortcutRequested = pyqtSignal()
    layerRequested = pyqtSignal()
    macroRequested = pyqtSignal(str)  # macro_start.TEXT, PROGRAM or STEPS
    macroEditRequested = pyqtSignal()

    def __init__(self, parent=None, gestures: bool = False) -> None:
        """gestures: the tiles next to the gesture wheel, for what a flick can do."""
        super().__init__(parent)
        self.setStyleSheet(TILE_STYLE)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        self._code: Optional[int] = None
        self._tap_only = False
        self._wheel_turn = False
        self._layer_step = False
        self._more = False  # one-button trackball: "Something else…" was chosen
        self._one_button = False
        self.tiles: List[Tuple[QPushButton, int]] = []

        self.one = QWidget()
        ov = QVBoxLayout(self.one)
        ov.setContentsMargins(0, 0, 0, 0)
        for text, code in (
            ("Scroll", 0x7E45),
            ("Scroll, and lock with a double tap\nHold it to scroll; tap twice to keep scrolling without holding.", 0x7E4A),
            ("Click, and gestures while held\nTap to click; hold and flick the ball for a gesture.", 0x7E4E),
        ):
            ov.addWidget(self._tile(text, code))
        self.btn_else = QPushButton("Something else…\nAny action from the list.")
        self.btn_else.clicked.connect(self._something_else)
        ov.addWidget(self.btn_else)
        v.addWidget(self.one)

        self.common = QWidget()
        cv = QVBoxLayout(self.common)
        cv.setContentsMargins(0, 0, 0, 0)
        self.btn_scroll = self._tile("Scroll with the ball", 0x7E45)
        zoom = 0x7E5A if platform_support.IS_MACOS else 0x7E59
        self.ball_tiles = [self._tile("Zoom with the ball", zoom), self._tile(BASIC_NAMES[0x7E57], 0x7E57)]
        mouse = ([self._tile(BASIC_NAMES[c], c) for c in (0xD1, 0xD2, 0xD3, 0xD4, 0xD5)] + [self.btn_scroll]
                 + self.ball_tiles)
        self.btn_shortcut = QPushButton("A keyboard shortcut…")
        self.btn_shortcut.clicked.connect(self.shortcutRequested.emit)
        self.btn_layer = QPushButton("Go to a layer…")
        self.btn_layer.clicked.connect(self.layerRequested.emit)
        first = ("Mouse", mouse)
        more = [self.btn_shortcut, self.btn_layer]
        if gestures:
            self.btn_layer.hide()
            more = [self.btn_shortcut]
            self.btn_shortcut.setText("Another action…")
            for b in mouse:
                b.hide()
            self.tiles.clear()
            first = ("Desktop", [self._tile(t, c) for t, c in desktop_actions()])
        self.step_tiles = [self._tile(BASIC_NAMES[c], c) for c in (LAYER_UP, LAYER_DOWN)]
        more.append(self._tile("Nothing", 0))
        self.macro_tiles: List[QPushButton] = []
        for kind, text in (("text", "Type a text…"), ("program", "Open a program…"), ("steps", "Several steps…")):
            b = QPushButton(text)
            b.clicked.connect(lambda _c=False, k=kind: self.macroRequested.emit(k))
            self.macro_tiles.append(b)
        self.btn_edit_macro = QPushButton("Edit Macro…")
        self.btn_edit_macro.clicked.connect(self.macroEditRequested.emit)
        self._macros = False
        while len(more) % 3:
            more.append(None)  # layer up / down in a row of their own: older firmware lacks them
        more += self.macro_tiles
        self._gestures = gestures
        for title, buttons in (
            first,
            ("Everyday", [self._tile(t, c) for t, c in everyday_actions()]),
            ("More", more + self.step_tiles + ([self.btn_edit_macro] if gestures else [])),  # elsewhere above the tiles
        ):
            cv.addWidget(heading(title, 1.0))
            grid = QGridLayout()
            for i, b in enumerate(buttons):
                if b is not None:
                    grid.addWidget(b, i // 3, i % 3)
                grid.setColumnStretch(i % 3, 1)
            cv.addLayout(grid)
        self.set_layer_step(False)
        v.addWidget(self.common)
        v.addStretch(1)
        self._show_part()

    def _tile(self, text: str, code: int) -> QPushButton:
        b = ActionTile(text, code)
        b.clicked.connect(lambda _c=False, btn=b: self._clicked(btn))
        self.tiles.append((b, code))
        return b

    def _clicked(self, btn: QPushButton) -> None:
        code = int(btn.property("code"))
        self._mark()  # the frame follows what is really set
        if btn.isChecked():
            return  # it is set already
        self.chosen.emit(code)

    def _something_else(self) -> None:
        self._more = True
        self._show_part()

    def _show_part(self) -> None:
        self.one.setVisible(self._one_button and not self._more)
        self.common.setVisible(not self.one.isVisibleTo(self))

    def set_trackball(self, one_button: bool, custom_fw: bool, model_id: str, scroll_toggles: bool = False,
                      ball_keys: bool = False) -> None:
        for b in self.ball_tiles:
            b.setVisible(ball_keys)
        self.tiles[0][0].setText("Scroll\n" + (
            "Press it and roll the ball to scroll; press it again to stop." if scroll_toggles
            else "Hold it and roll the ball to scroll."))
        self._one_button = one_button and custom_fw
        # stock firmware of the Nano 2, Adept and others has its own code for it
        self.btn_scroll.setProperty("code", 0x7E45 if custom_fw or model_id == "aplus" else 0x7E01)
        self._show_part()
        self._mark()

    def set_layer_step(self, on: bool) -> None:
        """Firmware with layer up / layer down, which also runs any action on the wheels."""
        self._layer_step = on
        for b in self.step_tiles:
            b.setVisible(on)
        self._mark()

    def set_macros(self, on: bool) -> None:
        """The trackball has room for macros."""
        self._macros = on
        for b in self.macro_tiles:
            b.setVisible(on)
        self._mark()

    def home(self) -> None:
        self._more = False
        self._show_part()

    def set_current(self, code: Optional[int], tap_only: bool, wheel_turn: bool = False) -> None:
        self._code, self._tap_only, self._wheel_turn = code, tap_only, wheel_turn
        self._mark()

    def _mark(self) -> None:
        if self._gestures:
            self.btn_edit_macro.setVisible(self._macros and QK_MACRO <= (self._code or 0) <= QK_MACRO_MAX)
        for b, _c in self.tiles:
            code = int(b.property("code"))
            b.setChecked(code == self._code or {code, self._code} == SCROLL_KEYS)  # two codes, one action
            problem = (wheel_turn_problem(code, self._layer_step) if self._wheel_turn else
                       gesture_tap_problem(code) if self._tap_only else None)
            b.setEnabled(problem is None)
            b.setToolTip(f"Not for {'turning a wheel' if self._wheel_turn else 'gestures'}: {problem}" if problem else
                         LAYER_STEP_TIP if b in self.step_tiles else "")


# --- Pointer & Scrolling -----------------------------------------------------------------------

def row_label(label: QLabel, help_button: Optional[QWidget] = None) -> QWidget:
    """The left column of basic mode's rows, with a "?" after the text if there is one."""
    w = QWidget()
    w.setMinimumWidth(150)
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.addWidget(label)
    if help_button is not None:
        h.addWidget(help_button)
    h.addStretch(1)
    return w


class SpeedRow(QWidget):
    """A label and a slider from slow to fast. `get` and `put` work with positions 0…100."""

    def __init__(self, text: str, get: Callable[[], float], put: Callable[[float], None], tip: str = "",
                 help_button: Optional[QWidget] = None) -> None:
        super().__init__()
        self._get, self._put = get, put
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 3, 0, 3)
        lbl = QLabel(text)
        h.addWidget(row_label(lbl, help_button))
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 100)
        self.slider.setPageStep(10)
        self.slider.setAccessibleName(text)
        self.slider.setToolTip(tip or "Left: slower, right: faster")
        self.slider.valueChanged.connect(lambda v: self._put(v))
        h.addWidget(self.slider, stretch=1)

    def refresh(self) -> None:
        """Show the value without writing it back (rounding would change it)."""
        if self.slider.isSliderDown():
            return
        self.slider.blockSignals(True)
        self.slider.setValue(round(max(0.0, min(100.0, self._get()))))
        self.slider.blockSignals(False)


def log_position(value: float, slow: float, fast: float) -> float:
    return 100 * math.log(value / slow) / math.log(fast / slow)


def log_value(position: float, slow: float, fast: float) -> float:
    return slow * (fast / slow) ** (position / 100)


class BasicPointerPage(QWidget):
    """Sliders and a few switches, in place of the expert page's numbers."""

    MAX_DPI = 4000  # the slider's end; expert mode goes further

    def __init__(self, win) -> None:
        super().__init__()
        self._win = win
        p = self._panel = win.custom_fw_panel
        self._mirrors: List[Tuple[QWidget, QWidget]] = []
        self._ratios = {}
        outer = QHBoxLayout(self)  # the settings, and beside them a field to feel them in
        outer.setContentsMargins(6, 4, 10, 4)
        outer.setSpacing(18)
        v = QVBoxLayout()
        outer.addLayout(v, stretch=3)
        from .try_field import TryField  # it uses this module's labels
        self.try_field = TryField()
        outer.addWidget(self.try_field, stretch=2)
        v.addWidget(heading("Pointer && Scrolling".replace("&&", "&")))

        self.on_trackball = QWidget()
        t = QVBoxLayout(self.on_trackball)
        t.setContentsMargins(0, 6, 0, 0)
        t.addWidget(heading("On the trackball", 1.05))
        t.addWidget(muted("Kept in the trackball, so it is the same on every computer."))
        self.pointer = SpeedRow("Pointer speed", self._get_dpi, self._put_dpi)
        self.sniper = SpeedRow("Sniper", self._get_sniper, self._put_sniper,
                               "Pointer speed while you hold the Sniper button, for precise work", p.sniper_help())
        self.ball = SpeedRow("Ball scroll speed", self._get_ball, self._put_ball)
        self.wheels = SpeedRow("Wheel speed", self._get_wheels, self._put_wheels)
        self.rows = [self.pointer, self.sniper, self.ball, self.wheels]
        for row in self.rows:
            t.addWidget(row)
        self.chk_accel = self._mirror("Pointer acceleration: slow movements get more precise", p.chk_accel_en)
        accel = QHBoxLayout()
        accel.addWidget(self.chk_accel)
        self.btn_accel_help = p.acceleration_help()
        accel.addWidget(self.btn_accel_help)
        accel.addStretch(1)
        t.addLayout(accel)
        t.addWidget(muted("Well worth trying, and you may not need Sniper any more. Use only one acceleration: "
                          "switch off your system's own. Made by drashna, burkfers and Wimads."))
        self.btn_flat = QPushButton("Switch off KDE's acceleration for this trackball")
        self.btn_flat.clicked.connect(p.flatProfileRequested.emit)
        t.addWidget(self.btn_flat, alignment=Qt.AlignmentFlag.AlignLeft)
        mode = QHBoxLayout()
        mode.addWidget(row_label(QLabel("Scroll with the ball"), p.drag_scroll_help()))
        self.cmb_ball = QComboBox()
        self.cmb_ball.setAccessibleName("Scroll with the ball")
        self.cmb_ball.addItems(["while the button is held", "press once to start, again to stop"])
        self.cmb_ball.activated.connect(p.cmb_drag_mode.setCurrentIndex)
        mode.addWidget(self.cmb_ball)
        mode.addStretch(1)
        t.addLayout(mode)
        self.chk_ball = self._mirror("Reverse the ball's scroll direction", p.chk_drag_inv_v)
        self.chk_left_wheel = self._mirror("Reverse the left wheel", p.chk_inv_left)
        self.chk_right_wheel = self._mirror("Reverse the right wheel", p.chk_inv_right)
        self.chk_lefty = QCheckBox("I use the trackball with my left hand")
        self._mirrors.append((self.chk_lefty, p.chk_hw_lefty))
        self.chk_lefty.clicked.connect(self._on_lefty_clicked)
        for c in (self.chk_ball, self.chk_left_wheel, self.chk_right_wheel, self.chk_lefty):
            t.addWidget(c)
        v.addWidget(self.on_trackball)

        self.on_computer = QWidget()
        c = QVBoxLayout(self.on_computer)
        c.setContentsMargins(0, 10, 0, 0)
        desktop = platform_support.desktop()
        self._kde = win._kde_mouse_supported
        c.addWidget(heading("On this computer (KDE Plasma)" if self._kde else "On this computer", 1.05))
        if self._kde:
            c.addWidget(muted("Only for this trackball. Goes with this computer, not with the trackball."))
            for text, src in (("Pointer speed", win.sld_ptr_accel), ("Scroll speed", win.sld_scroll_factor)):
                lo, hi = src.minimum(), src.maximum()
                row = SpeedRow(text, lambda s=src, a=lo, b=hi: 100 * (s.value() - a) / (b - a),
                               lambda x, s=src, a=lo, b=hi: s.setValue(round(a + x * (b - a) / 100)))
                self.rows.append(row)
                c.addWidget(row)
            c.addWidget(self._mirror("Reverse the scroll direction", win.chk_natural_scroll))
        else:
            c.addWidget(QLabel("Change the pointer speed in the system settings."))
            url = {"windows": "ms-settings:mousetouchpad",
                   "macos": "x-apple.systempreferences:com.apple.Mouse-Settings.extension"}.get(desktop)
            if url:
                btn = QPushButton("Open the system settings")
                btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(url)))
                c.addWidget(btn, alignment=Qt.AlignmentFlag.AlignLeft)
        v.addWidget(self.on_computer)

        self.lock = LockCard("On the trackball", "With Kloopy's firmware the trackball keeps its own pointer speed, "
                             "scroll speed and Sniper, on every computer.")
        v.addWidget(self.lock)
        v.addStretch(1)

    def _mirror(self, text: str, source: QCheckBox) -> QCheckBox:
        box = QCheckBox(text)
        box.clicked.connect(source.setChecked)
        self._mirrors.append((box, source))
        return box

    def _on_lefty_clicked(self) -> None:
        self.chk_lefty.setChecked(self._panel.chk_hw_lefty.isChecked())  # until it is done
        self._panel.handRequested.emit()

    # positions ↔ the expert controls
    def _dpi_spin(self):
        return self._panel._dpi_spins[max(0, self._panel.cmb_active_dpi.currentIndex())]

    def _get_dpi(self) -> float:
        s = self._dpi_spin()
        return log_position(s.value(), s.minimum(), self.MAX_DPI)

    def _put_dpi(self, x: float) -> None:
        s = self._dpi_spin()
        s.setValue(int(round(log_value(x, s.minimum(), self.MAX_DPI) / 50) * 50))

    def _get_sniper(self) -> float:
        s = self._panel.spn_sniper_dpi
        return log_position(s.value(), s.minimum(), s.maximum())

    def _put_sniper(self, x: float) -> None:
        s = self._panel.spn_sniper_dpi
        s.setValue(int(round(log_value(x, s.minimum(), s.maximum()) / 50) * 50))

    def _keep_ratio(self, name: str, main, other) -> float:
        """Sideways follows the main direction in the proportion it had before the slider moved."""
        last, ratio = self._ratios.get(name, (None, 1.0))
        if last != (main.value(), other.value()):
            ratio = other.value() / main.value()
        return ratio

    def _get_ball(self) -> float:
        return log_position(self._panel.spn_drag_v.value(), 20.0, 0.1)

    def _put_ball(self, x: float) -> None:
        main, other = self._panel.spn_drag_v, self._panel.spn_drag_h
        ratio = self._keep_ratio("ball", main, other)
        main.setValue(log_value(x, 20.0, 0.1))
        other.setValue(main.value() * ratio)
        self._ratios["ball"] = ((main.value(), other.value()), ratio)

    def _get_wheels(self) -> float:
        return log_position(self._panel.spn_vert_div.value(), 32, 1)

    def _put_wheels(self, x: float) -> None:
        main, other = self._panel.spn_vert_div, self._panel.spn_horiz_div
        ratio = self._keep_ratio("wheels", main, other)
        main.setValue(round(log_value(x, 32, 1)))
        other.setValue(max(1, round(main.value() * ratio)))
        self._ratios["wheels"] = ((main.value(), other.value()), ratio)

    def refresh(self) -> None:
        custom, supported = self._win._has_custom_fw, self._win.model.supports_custom_fw
        self.on_trackball.setVisible(custom)
        self.lock.setVisible(supported and not custom)
        self.try_field.set_waiting(custom and self._win._holding())
        self.try_field.set_trackball(self._win.model.has_wheels, custom and self.chk_accel.isVisibleTo(self))
        has_wheels = self._panel.section_on("wheels")
        for w in (self.wheels, self.chk_left_wheel, self.chk_right_wheel):
            w.setVisible(has_wheels)
        self.chk_lefty.setVisible(not self._panel.chk_hw_lefty.isHidden())
        if custom:
            for row in (self.pointer, self.sniper, self.ball, self.wheels):
                row.refresh()
            self.cmb_ball.setCurrentIndex(self._panel.cmb_drag_mode.currentIndex())
        for row in self.rows[4:]:
            row.refresh()
        for box, source in self._mirrors:
            box.setChecked(source.isChecked())
        if self._kde:
            self.on_computer.setEnabled(self._win.kde_mouse.available)
        self.btn_flat.setVisible(self.chk_accel.isChecked() and self._panel._os_flat is False)


# --- windows -----------------------------------------------------------------------------------

def _bullets(title: str, items: Sequence[str], tag: str = "ul") -> QLabel:
    lbl = QLabel(f"<b>{title}</b><{tag}>" + "".join(f"<li>{i}</li>" for i in items) + f"</{tag}>")
    lbl.setWordWrap(True)
    lbl.setAlignment(Qt.AlignmentFlag.AlignTop)
    return lbl


class FirmwareInfoDialog(QDialog):
    """What Kloopy's firmware adds and what installing it means, before Build & Flash."""

    def __init__(self, model, parent=None, expert: bool = True) -> None:
        super().__init__(parent)
        self.setWindowTitle("Kloopy's firmware")
        v = QVBoxLayout(self)
        v.setContentsMargins(24, 20, 24, 18)
        v.addWidget(heading(f"Kloopy's firmware for your {model.short_name}", 1.4))
        intro = QLabel("Firmware is the program inside the trackball. Yours runs the one Ploopy ships. "
                       "You can swap it for Kloopy's.")
        intro.setWordWrap(True)
        v.addWidget(intro)
        if model.experimental:
            warn = QLabel(f"<b>Kloopy's firmware hasn't been tested on a real {model.short_name} yet.</b>")
            warn.setWordWrap(True)
            v.addWidget(warn)
        gains = ["Your own action for each of the eight gestures"]
        if model.has_wheels:
            gains.append("What each wheel does, on every layer")
        gains.append("Pointer speed, Sniper and scroll speed kept on the trackball")
        if model.has_leds:
            gains.append("Your own LED colours")
        cols = QHBoxLayout()
        left, right = QVBoxLayout(), QVBoxLayout()
        left.addWidget(_bullets("What you gain", gains))
        left.addWidget(_bullets("What stays", ["Your buttons and macros: backed up first, then put back"]))
        left.addWidget(_bullets("What to know", [
            "The trackball can't be used while it is being changed",
            "Don't unplug it until Kloopy says it's done",
            "Kloopy's firmware is not made by Ploopy"]))
        left.addStretch(1)
        right.addWidget(_bullets("What happens", [
            "Kloopy saves a backup.",
            "You start the trackball's update mode. The next window shows how.",
            "Kloopy copies the firmware and waits for the trackball to come back.",
            "Kloopy puts your buttons and macros back."], "ol"))
        right.addWidget(_bullets("Going back", [
            "Ploopy's own firmware can be installed again the same way. Kloopy doesn't bring that file along yet: "
            "you get it from Ploopy."]))
        right.addStretch(1)
        cols.addLayout(left, stretch=1)
        cols.addLayout(right, stretch=1)
        v.addLayout(cols, stretch=1)
        row = QHBoxLayout()
        row.addStretch(1)
        no = QPushButton("Not now")
        no.clicked.connect(self.reject)
        self.btn_install = QPushButton("Install Kloopy's firmware…")
        self.btn_install.setStyleSheet(MAIN_STYLE)
        self.btn_install.clicked.connect(self.accept)
        row.addWidget(no)
        row.addWidget(self.btn_install)
        if model.experimental and not expert:
            self.btn_install.hide()
            warn.setText(warn.text() + " So it can only be installed in expert mode.")
        v.addLayout(row)
        self.resize(820, 460)


class ModeQuestionDialog(QDialog):
    """First start, and once after the update: how would you like to use Kloopy?"""

    def __init__(self, picture: QPixmap, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Kloopy")
        self.expert: Optional[bool] = None
        v = QVBoxLayout(self)
        v.setContentsMargins(24, 20, 24, 24)
        for lbl in (heading("How would you like to use Kloopy?", 1.5),
                    muted("You can switch at any time at the top right. Your trackball isn't changed.")):
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            v.addWidget(lbl)
        cards = QHBoxLayout()
        cards.setSpacing(18)
        pic = QLabel()
        pic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pic.setPixmap(picture.scaledToHeight(190, Qt.TransformationMode.SmoothTransformation))
        sample = QLabel("Buttons<br>Gestures<br>Pointer &amp; Scrolling<br>Profiles<br><b>Macros<br>Tap / Hold<br>"
                        "Trackball</b><br><br><code>MS_BTN5 &nbsp; LCTL(KC_C)</code><br>Takeoff 2.00 · Growth 0.25")
        for picture_label, title, text, button, expert in (
            (pic, "Basic", "Choose what buttons, wheels and gestures do, and how fast the pointer moves. "
                            "In plain words.", "Use basic", False),
            (sample, "Expert", "The same pages with every setting: macros, tap / hold, key codes, tuning values "
                               "and your own firmware builds.", "Use expert", True),
        ):
            card = QFrame()
            card.setObjectName("card")
            card.setStyleSheet(CARD_STYLE)
            c = QVBoxLayout(card)
            c.setContentsMargins(18, 18, 18, 18)
            picture_label.setMinimumHeight(190)
            c.addWidget(picture_label)
            c.addWidget(heading(title, 1.1))
            t = QLabel(text)
            t.setWordWrap(True)
            c.addWidget(t, stretch=1)
            b = QPushButton(button)
            if not expert:
                b.setStyleSheet(MAIN_STYLE)
                self.btn_basic = b
            else:
                self.btn_expert = b
            b.clicked.connect(lambda _c=False, e=expert: self._choose(e))
            c.addWidget(b, alignment=Qt.AlignmentFlag.AlignLeft)
            cards.addWidget(card, stretch=1)
        v.addLayout(cards)
        self.resize(820, 420)

    def _choose(self, expert: bool) -> None:
        self.expert = expert
        self.accept()
