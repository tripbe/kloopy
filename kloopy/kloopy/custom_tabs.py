"""PyQt6 UI tabs for Ploopy VIA Custom Channel 0x50: Wheels, Gestures, LEDs, Hardware, Extras."""

from __future__ import annotations

import copy
import datetime
import html
import math
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Set, Tuple

from PyQt6.QtCore import QPoint, QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QFont, QFontMetricsF, QIcon, QMouseEvent, QPainter, QPainterPath, QPen, QPixmap, qGray
from PyQt6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .plain_text import QMessageBox, plain
from .pages import set_row_visible
from .basic_ui import MAIN_STYLE, ActionTiles, heading, muted, short_file_name
from .canvas import INHERITED, _blend, faded
from .devices import MODELS_BY_ID
from .firmware_page import FirmwareCard
from .explain import AccelerationCurve, HelpButton, add_to_title, label_with_help
from .explain_pictures import DragScrollPicture, GesturePicture, Movie, SniperPicture
from .help_window import (
    ACCELERATION, DRAG_ACTION, DRAG_SCROLL, GESTURES, LED_RING, SNIPER, TAP_HOLD, TASK_SWITCHER, WHEEL_RESOLUTION,
    WHEEL_TURNING,
)
from .handedness import can_mirror, mirror_wheel, mirror_wheels
from .dragged import ActionList, drag_label, dropped_cell, dropped_code, far_enough
from .custom_channel import (
    LED_THEMES,
    CustomFwConfig,
    CAP_GESTURES,
    CAP_HARDWARE,
    CAP_LEDS,
    CAP_EXTRAS,
    CAP_WHEELS,
    CAP_TAPHOLD,
    CustomChannelClient,
    TAPHOLD_SLOTS,
    TapHoldSlot,
    DS_LAYER_OFF,
    MOD_LALT,
    MOD_LCTL,
    MOD_LGUI,
    MOD_LSFT,
    LiveTelemetry,
    DEFAULT_KDE_GESTURES,
    GESTURE_DIRECTIONS,
    recommended_gestures,
    GestureSettings,
    HardwareSettings,
    DIR_COLORS,
    LedSettings,
    LONG_MAX,
    LONG_MIN,
    LongFlicks,
    MODE_IDLE_MAX_S,
    MoreSettings,
    color_name,
    dir_color_hex,
    WHEEL_MODE_CUSTOM_KEYS,
    WHEEL_MODE_LABELS,
    WheelLayerConfig,
    WheelSettings,
    hex_to_qmk_hs,
    qmk_hs_to_hex,
)
from . import firmware_list, firmware_log, macro_presets, platform_support
from .layer_views import layer_short_name
from .reconnect import overlay
from .keycodes import (
    PICKER_CATEGORIES,
    action_label,
    describe_keycode,
    gesture_tap_problem,
    wheel_turn_problem,
    format_keycode,
    mod_words,
    parse_keycode,
    short_button_label,
    with_key_sign,
)

_PRESET_KEYS = [a for cat in ("KDE Plasma 6", "Editing & Browser", "Media & System") for a in PICKER_CATEGORIES[cat]]


def running_firmware_text(model_id: str, recipe_id: Optional[int], build_date: str = "",
                          build_time: str = "") -> str:
    """What the trackball runs, from the recipe fingerprint it reports: a ready-made
    variant by name, a custom build, or unknown (firmware too old to record one)."""
    from . import firmware_builder, firmware_manager
    from .firmware_variants import variant_for_recipe_id

    built = f" Built on {f'{build_date} {build_time}'.strip()}." if build_date else ""
    if not recipe_id:
        return f"<b>Unknown build</b>: this firmware does not record its build options.{built}"
    v = variant_for_recipe_id(model_id, recipe_id) if model_id else None
    if v is None:
        entry = firmware_manager.find_by_recipe_id(model_id, recipe_id) if model_id else None
        name = entry.recipe.name if entry is not None and entry.recipe is not None else ""
        named = f" “{html.escape(name)}”" if name else ""
        if entry is not None and (entry.from_file or entry.from_trackball):  # somebody else's, as far as Kloopy knows
            return f"<b>A custom build</b> (recipe {recipe_id:08x}).{built}"
        if not built and entry is not None and entry.built_at:
            built = f" Built on {html.escape(entry.built_at)}."  # from this computer's library
        return f"<b>Your own build{named}</b> (custom build, recipe {recipe_id:08x}).{built}"
    tag = "" if "experimental" in v.name or not v.experimental else " (experimental)"
    text = f"<b>{html.escape(v.name)}</b>{tag}, a ready-made variant.{built}"
    ready = firmware_builder.prebuilt_date(model_id, v.id)
    # firmware from before the build date was reported is older than any file made since
    if ready and ready > (build_date or firmware_builder.REPORTS_DATE_SINCE):
        text += f"<br><b>Kloopy has a newer one</b>, built on {ready}."
    elif not build_date:
        text += " It is too old to say when it was built."
    return text


def flashed_when(when: str, today: Optional[datetime.date] = None) -> str:
    """"2026-12-26 23:50" as "today at 23:50", "yesterday at 23:50" or "on 2026-12-26 at 23:50"."""
    day, _, clock = when.partition(" ")
    today = today or datetime.date.today()
    named = {today.isoformat(): "today", (today - datetime.timedelta(days=1)).isoformat(): "yesterday"}
    return named.get(day, f"on {day}") + (f" at {clock}" if clock else "")


def flashed_text(found: firmware_log.Installed, expert: bool = False,
                 today: Optional[datetime.date] = None) -> Tuple[str, str]:
    """(text, tooltip) about what Kloopy flashed last, both plain text; ("", "") when it never did."""
    last = found.flashed
    if last is None or found.status == firmware_log.UNKNOWN:
        return "", ""
    when = flashed_when(last.when, today)
    if found.status == firmware_log.OTHER:
        return (f"Kloopy last flashed this trackball {when}. "
                "Flashed with another program or on another computer since then."), ""
    what = short_file_name(last.file)
    if last.name and last.source != firmware_log.FILE:
        what = f"“{short_file_name(last.name)}”" + (f" ({what})" if expert else "")
    start = "Flashed" if found.status == firmware_log.SURE else "Last flashed by Kloopy"
    return f"{start} {when} from {what}.", last.file


LAYER_FX_LABELS = (("As above", "auto"), ("Breathing", "breathe"), ("Flash", "laser"),
                   ("Rainbow", "rainbow"), ("Follows the ball", "motion"), ("Steady", "steady"))


OWN_CHANGES = ("wheels", "gestures", "leds", "hardware", "extras")  # settings the trackball's buttons can change


class GestureCompassWidget(QWidget):
    """Interactive 8-sector compass diagram for editing mouse gestures."""

    directionSelected = pyqtSignal(int)
    actionDropped = pyqtSignal(int, int)  # direction, keycode
    swapped = pyqtSignal(int, int)  # a direction dragged onto another one
    refused = pyqtSignal(str)  # why the action being dragged can't be a gesture
    menuRequested = pyqtSignal(int, QPoint)  # direction, where on the screen

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(270, 270)
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self._drop_on: Optional[int] = None
        self._press: Optional[Tuple[int, QPointF]] = None
        self._marked = True
        self._keycodes: List[int] = list(DEFAULT_KDE_GESTURES)
        self._names: Dict[int, str] = {}
        self._four_way: bool = False
        self._selected: int = 0  # 0=East .. 7=NE
        self._hovered: Optional[int] = None
        self._sector_paths: Dict[int, QPainterPath] = {}
        self._changed: frozenset = frozenset()
        self._check: frozenset = frozenset()
        self._inherited: frozenset = frozenset()

    def set_marked(self, on: bool) -> None:
        """Whether its selected direction is what an action goes to now."""
        if on != self._marked:
            self._marked = on
            self.update()

    def set_check(self, directions) -> None:
        """Directions to look at after converting a setup."""
        if frozenset(directions) != self._check:
            self._check = frozenset(directions)
            self.update()

    def set_changed(self, directions) -> None:
        """Directions a preview changes: with an orange dashed line, as the buttons in the picture."""
        if frozenset(directions) != self._changed:
            self._changed = frozenset(directions)
            self.update()

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        """Right-click, or the menu key for the selected direction."""
        by_mouse = event.reason() == event.Reason.Mouse
        idx = self._sector_at(QPointF(event.pos())) if by_mouse else self._selected
        if idx not in self._sector_paths:
            return
        self._selected = idx
        self.update()
        self.directionSelected.emit(idx)
        pos = event.pos() if by_mouse else self._sector_paths[idx].boundingRect().center().toPoint()
        self.menuRequested.emit(idx, self.mapToGlobal(pos))

    def _sector_at(self, pos: QPointF) -> Optional[int]:
        return next((i for i, path in self._sector_paths.items() if path.contains(pos)), None)

    def set_state(self, keycodes: List[int], four_way: bool, selected: Optional[int] = None,
                  names: Optional[Dict[int, str]] = None, inherited: Iterable[int] = ()) -> None:
        """names: the user's action name per direction, where the layer has its own. inherited: directions that
        are transparent on this layer, so the action comes from below: drawn greyed out."""
        self._inherited = frozenset(inherited)
        self._keycodes = list(keycodes[:8])
        self._names = dict(names or {})
        self._four_way = four_way
        if selected is not None:
            self._selected = selected
        if self._four_way and (self._selected & 1):
            self._selected = 0
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pal = self.palette()
        is_dark = pal.window().color().lightness() < 128
        accent = pal.highlight().color()

        size = min(self.width(), self.height()) - 16
        cx, cy = self.width() / 2.0, self.height() / 2.0
        r_outer = size / 2.0
        r_inner = r_outer * 0.34
        outer_rect = QRectF(cx - r_outer, cy - r_outer, r_outer * 2, r_outer * 2)
        inner_rect = QRectF(cx - r_inner, cy - r_inner, r_inner * 2, r_inner * 2)

        self._sector_paths.clear()
        # Direction idx 0=E (0° screen -> 0° Qt), 1=SE (-45° Qt / 315°), 2=S (270°), ..., 6=N (90°), 7=NE (45°)
        for idx, short_dir, _full in GESTURE_DIRECTIONS:
            disabled_diag = self._four_way and (idx & 1)
            qt_center_deg = (-idx * 45) % 360
            start_deg = qt_center_deg - 20.5
            sweep_deg = 41.0

            rad_s = math.radians(start_deg)
            rad_e = math.radians(start_deg + sweep_deg)
            path = QPainterPath()
            path.moveTo(cx + r_inner * math.cos(rad_s), cy - r_inner * math.sin(rad_s))
            path.arcTo(outer_rect, start_deg, sweep_deg)
            path.arcTo(inner_rect, start_deg + sweep_deg, -sweep_deg)
            path.closeSubpath()
            if not disabled_diag:
                self._sector_paths[idx] = path

            if disabled_diag:
                fill = QColor("#1e2228") if is_dark else QColor("#e2e8f0")
                fill.setAlpha(90)
                border = QColor("#333942") if is_dark else QColor("#cbd5e1")
                txt_c = QColor("#64748b")
            elif idx == self._drop_on or (idx == self._selected and self._marked and self._drop_on is None):
                fill = QColor(accent)
                fill.setAlpha(170 if idx == self._drop_on else 100)
                border = accent
                txt_c = QColor("#f8fafc") if is_dark else QColor("#0f172a")
            elif idx == self._hovered:
                fill = QColor("#3a404d") if is_dark else QColor("#f1f5f9")
                border = QColor("#94a3b8")
                txt_c = QColor("#f8fafc") if is_dark else QColor("#0f172a")
            else:
                fill = QColor("#2c313c") if is_dark else QColor("#f8fafc")
                border = QColor("#4b5363") if is_dark else QColor("#94a3b8")
                txt_c = QColor("#e2e8f0") if is_dark else QColor("#1e293b")

            p.setPen(QPen(border, 2.2 if idx == self._selected and self._marked else 1.2))
            p.setBrush(QBrush(fill))
            p.drawPath(path)
            if idx in self._changed:
                p.setPen(QPen(QColor("#f59e0b"), 2.5, Qt.PenStyle.DashLine))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPath(path)

            # Label at mid-radius
            rm = (r_inner + r_outer) * 0.52
            rad_m = math.radians(qt_center_deg)
            lx = cx + rm * math.cos(rad_m)
            ly = cy - rm * math.sin(rad_m)
            kc = self._keycodes[idx]
            desc = "Off" if disabled_diag else self._names.get(idx) or action_label(kc)[0]
            if len(desc) > 12:
                desc = desc[:11] + "…"

            if idx in self._check:
                short_dir += " ?"
            below = idx in self._inherited and not disabled_diag
            if below:
                short_dir += f" {INHERITED}"
                txt_c = faded(txt_c, _blend(pal.window().color(), fill, fill.alphaF()))
            # Text box scales with the wheel; the font shrinks until both
            # lines fit, so labels never get clipped at any widget size.
            box_w = r_outer * 0.54
            box_h = r_outer * 0.40
            box = QRectF(lx - box_w / 2, ly - box_h / 2, box_w, box_h)
            f = QFont(self.font())
            f.setBold(not below)
            f = self._fit_font(f, f"{short_dir}\n{desc}", box, r_outer * 0.068)
            # At the minimum size a long name may still be too wide: elide it.
            desc = QFontMetricsF(f).elidedText(desc, Qt.TextElideMode.ElideRight, box.width())
            p.setFont(f)
            p.setPen(txt_c)
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, f"{short_dir}\n{desc}")

        # Center yellow gesture ring cue
        p.setPen(QPen(QColor("#facc15"), 3.5))
        p.setBrush(QBrush(QColor("#23262c") if is_dark else QColor("#334155")))
        p.drawEllipse(QPointF(cx, cy), r_inner - 5, r_inner - 5)
        p.setPen(QColor("#fef08a"))
        f_c = QFont(self.font())
        f_c.setBold(True)
        text_rect = inner_rect.adjusted(r_inner * 0.3, r_inner * 0.3, -r_inner * 0.3, -r_inner * 0.3)
        p.setFont(self._fit_font(f_c, "Flick\nBall", text_rect, r_outer * 0.075))
        p.drawText(text_rect, Qt.AlignmentFlag.AlignCenter, "Flick\nBall")
        p.end()

    @staticmethod
    def _fit_font(font: QFont, text: str, box: QRectF, preferred_pt: float) -> QFont:
        """Largest point size <= preferred_pt at which every line fits in box."""
        f = QFont(font)
        size = max(6.0, preferred_pt)
        lines = text.split("\n")
        while True:
            f.setPointSizeF(size)
            fm = QFontMetricsF(f)
            width = max(fm.horizontalAdvance(line) for line in lines)
            height = fm.lineSpacing() * len(lines)
            if (width <= box.width() and height <= box.height()) or size <= 6.0:
                return f
            size = max(6.0, size - 0.5)

    # ---- an action dragged onto a direction, or one direction onto another ----
    def _drop_target(self, event) -> Optional[int]:
        cell, code = dropped_cell(event, self), dropped_code(event)
        if cell is not None:
            hit = self._sector_at(event.position())
            return None if hit == cell else hit
        if code is None or gesture_tap_problem(code):
            return None
        return self._sector_at(event.position())

    def _set_drop_on(self, idx: Optional[int]) -> None:
        if idx != self._drop_on:
            self._drop_on = idx
            self.update()

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        code = dropped_code(event)
        if code is not None or dropped_cell(event, self) is not None:
            event.acceptProposedAction()
        problem = gesture_tap_problem(code) if code is not None else None
        if problem:
            self.refused.emit(f"A gesture only taps its action: {describe_keycode(code)} won't work ({problem}).")

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        self._set_drop_on(self._drop_target(event))
        if self._drop_on is None:
            event.ignore()
        else:
            event.acceptProposedAction()

    def dragLeaveEvent(self, _event) -> None:  # noqa: N802
        self._set_drop_on(None)

    def dropEvent(self, event) -> None:  # noqa: N802
        hit, cell, code = self._drop_target(event), dropped_cell(event, self), dropped_code(event)
        self._set_drop_on(None)
        if hit is None:
            event.ignore()
            return
        event.acceptProposedAction()
        if cell is not None:
            self.swapped.emit(cell, hit)
            return
        self._selected = hit
        self.update()
        self.actionDropped.emit(hit, code)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self._press = None
        super().mouseReleaseEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._press is not None and event.buttons() & Qt.MouseButton.LeftButton:
            idx, start = self._press
            if far_enough(start, event.position()):
                self._press = None
                code = self._keycodes[idx]
                text = self._names.get(idx) or action_label(code)[0]
                drag_label(self, f"{GESTURE_DIRECTIONS[idx][1]} {text}", code if code > 0x0001 else None, idx)
            return
        hit = self._sector_at(event.position())
        if hit != self._hovered:
            self._hovered = hit
            self.setCursor(
                Qt.CursorShape.PointingHandCursor if hit is not None else Qt.CursorShape.ArrowCursor
            )
            self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            hit = self._sector_at(event.position())
            if hit is not None:
                self._press = (hit, event.position())
                self._selected = hit
                self.update()
                self.directionSelected.emit(hit)


# The four tap/hold actions: field, label, press pattern drawn as a small timeline
TAPHOLD_ROWS = (
    ("tap", "Tap", "_-_"),
    ("hold", "Hold", "_----"),
    ("double_tap", "Double tap", "_-_-_"),
    ("tap_hold", "Tap + hold", "_-_---"),
)


class PressPatternWidget(QWidget):
    """A press pattern as a small step curve ("_-_" = up, down, up)."""

    def __init__(self, pattern: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._pattern = pattern
        self.setFixedSize(16 * len(pattern) + 4, 20)
        self.setToolTip("Press pattern: high = button held down")

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(QPen(self.palette().text().color(), 1.6))
        high, low = 4.0, float(self.height() - 4)
        x, prev = 2.0, None
        for ch in self._pattern:
            y = high if ch == "-" else low
            if prev is not None and prev != y:
                p.drawLine(QPointF(x, prev), QPointF(x, y))
            p.drawLine(QPointF(x, y), QPointF(x + 16, y))
            x += 16
            prev = y
        p.end()


def press_patterns() -> QWidget:
    """The four ways to press, for the "?" window."""
    w = QWidget()
    g = QGridLayout(w)
    g.setContentsMargins(4, 4, 4, 4)
    g.setHorizontalSpacing(14)
    for i, (_key, label, pattern) in enumerate(TAPHOLD_ROWS):
        g.addWidget(QLabel(label), i // 2, 3 * (i % 2))
        g.addWidget(PressPatternWidget(pattern), i // 2, 3 * (i % 2) + 1)
        g.setColumnStretch(3 * (i % 2) + 2, 1)
    g.addWidget(muted("High: the button is down."), 2, 0, 1, 6)
    return w


# One-click starting points for a slot, for this computer's system (data/presets.json)
TAPHOLD_PRESETS = tuple((p.name, p.slot()) for p in macro_presets.taphold_presets())
TAPHOLD_PRESET_TIPS = tuple(p.description for p in macro_presets.taphold_presets())


def taphold_summary(slot: TapHoldSlot) -> str:
    """One line, e.g. "Middle Click · hold Mouse Gestures · 2× Copy"."""
    if slot.empty:
        return ""
    parts = [describe_keycode(slot.tap) if slot.tap else "—"]
    if slot.hold:
        parts.append(("hold (at once) " if slot.movement else "hold ") + describe_keycode(slot.hold))
    if slot.double_tap:
        parts.append("2× " + describe_keycode(slot.double_tap))
    if slot.tap_hold:
        parts.append("tap+hold " + describe_keycode(slot.tap_hold))
    return " · ".join(parts)


def taphold_button_label(index: int, slot: TapHoldSlot) -> str:
    """Two short lines for the button picture: the tap action, then hold (or double tap).
    Narrow buttons have no room for more; the full summary is in the Assign list."""
    if slot.empty:
        return f"⏱{index + 1}\n(empty)"

    def short(kc: int) -> str:
        return short_button_label(kc).replace("\n", " ")

    first = f"⏱{index + 1} " + (short(slot.tap) if slot.tap else "—")
    if slot.hold:
        second = ("↯ " if slot.movement else "hold ") + short(slot.hold)
    elif slot.double_tap:
        second = "2× " + short(slot.double_tap)
    elif slot.tap_hold:
        second = "tap+hold " + short(slot.tap_hold)
    else:
        return first
    return f"{first}\n{second}"


class CustomFirmwarePanel(QWidget):
    """Live editor for the KDE custom QMK firmware (Channel 0x50) on A+, Nano 2 and Adept."""

    ledColorsChanged = pyqtSignal(dict)  # Dict[int, QColor] for TrackballCanvas
    handRequested = pyqtSignal()  # change between left and right hand (left_hand.py)
    rereadWanted = pyqtSignal()  # what is on the trackball isn't known any more: connect again
    settingsReset = pyqtSignal(dict)  # everything set to defaults; carries the old settings
    tapHoldDone = pyqtSignal()  # write the tap/hold slots
    configEdited = pyqtSignal()
    shows_preview = staticmethod(lambda: False)  # set by the window: nothing goes to the trackball
    statusMessage = pyqtSignal(str)
    bootloaderRequested = pyqtSignal()
    gestureSelected = pyqtSignal(int)  # a direction of the wheel clicked
    gestureMenuRequested = pyqtSignal(int, QPoint)  # right-click on a direction
    gestureCellAssigned = pyqtSignal(int, int)  # direction, keycode: per-layer firmware
    gestureCellsSwapped = pyqtSignal(int, int)  # two directions: per-layer firmware
    buildFlashRequested = pyqtSignal()
    trainingRequested = pyqtSignal()
    addFileRequested = pyqtSignal()
    backupRequested = pyqtSignal()
    flashRowRequested = pyqtSignal(object)  # firmware_list.Row
    firmwareInfoRequested = pyqtSignal()
    pageRequested = pyqtSignal(str)
    tapHoldEdited = pyqtSignal()  # slot contents changed (not yet saved)
    assignTabRequested = pyqtSignal()  # "← Back to Buttons" on the Tap / Hold page
    flatProfileRequested = pyqtSignal()  # switch KDE's own pointer acceleration off
    importPresetsRequested = pyqtSignal()  # "Import Presets…" in the Tap / Hold preset list

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._preset_combos: List[QComboBox] = []
        self.client: Optional[CustomChannelClient] = None
        self.telemetry: Optional[LiveTelemetry] = None
        self.cfg: CustomFwConfig = CustomFwConfig()
        self._saved_snapshot: Optional[Dict] = None  # what is stored on the trackball, part by part
        self._own_seen: Optional[Dict] = None  # for refresh_own_changes()
        self.undo_base: Optional[Dict] = None  # the settings before the edits that have no undo step yet
        self._syncing: bool = False
        self._current_layer: int = 0
        self._selected_gesture_dir: int = 0
        self._layer_color_btns: List[QPushButton] = []
        # set by the main window: opens the Assign list in a dialog, returns a keycode or None
        self.pick_keycode: Optional[Callable[[str], Optional[int]]] = None
        self.before_reset: Optional[Callable[[], bool]] = None  # asks about waiting changes; False: stop

        self._build_ui()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(4, 4, 4, 4)

        outer.addWidget(heading("Firmware", 1.2))
        outer.addWidget(muted("The program inside the trackball."))
        outer.addWidget(self._build_running_card())
        self._fw_model_id, self._fw_serial = "", None
        self.firmware_card = FirmwareCard()
        self.firmware_card.flashRequested.connect(self.flashRowRequested.emit)
        self.firmware_card.addRequested.connect(self.addFileRequested.emit)
        self.firmware_card.buildRequested.connect(self.buildFlashRequested.emit)
        self.firmware_card.changed.connect(self.refresh_firmware_list)
        outer.addWidget(self.firmware_card)
        self.backup_card = self._build_backup_card()
        outer.addWidget(self.backup_card)

        # The settings by subject. The main window puts them on its pages (pages.py); this
        # panel itself is the Firmware page.
        self.sections: Dict[str, QWidget] = {
            "wheels": self._build_wheels_tab(),
            "gestures": self._build_gestures_tab(),
            "leds": self._build_leds_tab(),
            "hardware": self._build_hardware_tab(),
            "extras": self._build_extras_tab(),
            "taphold": self._build_taphold_tab(),
        }
        self._gestures_below: Dict[int, int] = {}
        self._sections_on: Dict[str, bool] = {key: True for key in self.sections}
        self._expert = True
        self._model_wheels = self._model_leds = True
        self._per_layer = False
        self._layer_titles: List[str] = []
        self._hidden_layers: Set[int] = set()
        outer.addStretch(1)

        # Save / Reset footer
        footer = QHBoxLayout()
        self.btn_reset_custom = QPushButton("Reset settings to defaults…")
        self.btn_reset_custom.clicked.connect(self._reset_defaults)
        footer.addWidget(self.btn_reset_custom)
        footer.addWidget(self._build_bootloader_button())
        footer.addStretch(1)
        outer.addLayout(footer)

    def _build_running_card(self) -> QWidget:
        box = QGroupBox("On the trackball now")
        v = QVBoxLayout(box)
        self.fw_banner = heading("Looking for the firmware…", 1.1)
        self.fw_banner.setWordWrap(True)
        v.addWidget(self.fw_banner)
        self.lbl_running = QLabel("")
        self.lbl_running.setWordWrap(True)
        v.addWidget(self.lbl_running)
        self.lbl_flashed = QLabel("")  # which file it was flashed from, if Kloopy here did it
        self.lbl_flashed.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_flashed.setWordWrap(True)
        self._installed = firmware_log.Installed(firmware_log.UNKNOWN)
        v.addWidget(self.lbl_flashed)
        self.lbl_fw_details = muted("")  # expert mode: build options, protocol, fingerprint
        v.addWidget(self.lbl_fw_details)
        self.lbl_no_way_back = QLabel()
        self.lbl_no_way_back.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_no_way_back.setWordWrap(True)
        self.lbl_no_way_back.hide()
        v.addWidget(self.lbl_no_way_back)
        self._update_row = self._back_row = None
        row = QHBoxLayout()
        self.btn_update = QPushButton("Update…")
        self.btn_update.setStyleSheet(MAIN_STYLE)
        self.btn_update.clicked.connect(lambda: self.flashRowRequested.emit(self._update_row))
        self.btn_go_back = QPushButton()
        self.btn_go_back.setToolTip("Shows what would change first. Nothing is flashed before you confirm")
        self.btn_go_back.clicked.connect(lambda: self.flashRowRequested.emit(self._back_row))
        for b in (self.btn_update, self.btn_go_back):
            b.hide()
            row.addWidget(b)
        row.addStretch(1)
        v.addLayout(row)
        self.btn_fw_info = QPushButton("See what Kloopy's firmware adds…")
        self.btn_fw_info.clicked.connect(self.firmwareInfoRequested.emit)
        v.addWidget(self.btn_fw_info, alignment=Qt.AlignmentFlag.AlignLeft)
        return box

    def _build_backup_card(self) -> QWidget:
        box = QGroupBox("Back up the trackball")
        v = QVBoxLayout(box)
        v.addWidget(muted("Keep everything on the trackball as one firmware file: the firmware, whatever it is, with the "
                          "settings, buttons and macros. Flash it later to get exactly this state back."))
        self.btn_backup = QPushButton("Back up this trackball…")
        self.btn_backup.clicked.connect(self.backupRequested.emit)
        v.addWidget(self.btn_backup, alignment=Qt.AlignmentFlag.AlignLeft)
        return box

    def _build_bootloader_button(self) -> QPushButton:
        self.btn_bootloader = QPushButton("Enter Bootloader to Flash…")
        self.btn_bootloader.setToolTip(
            "Reboot the trackball into RP2040 UF2 bootloader mode to flash a firmware by hand"
        )
        self.btn_bootloader.clicked.connect(self.bootloaderRequested.emit)
        return self.btn_bootloader

    def refresh_firmware_list(self) -> None:
        """After connecting, and when the files on this computer have changed."""
        model = MODELS_BY_ID.get(self._fw_model_id)
        found = self.firmware_card.load(model, self._installed, self.telemetry)
        self._update_row = firmware_list.update(found)
        self.btn_update.setVisible(self._update_row is not None)
        before = None if model is None else firmware_list.previous(model, self._fw_serial, self._installed, found)
        self._back_row = before.row if before is not None else None
        self.btn_go_back.setVisible(self._back_row is not None)
        self.lbl_no_way_back.setVisible(before is not None and before.row is None)
        if before is not None:
            name = short_file_name(before.name)
            built = before.row.built if before.row is not None else ""
            self.btn_go_back.setText((f"Go Back to {name}" + (f", Built {built}" if built else "") + "…").replace("&", "&&"))
            self.lbl_no_way_back.setText(f"Before that it ran {name}. That file is no longer on this computer.")

    # ---- 1. Scroll Wheels Tab ----

    def _build_wheels_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)

        layer_box = self.wheel_layer_box = QGroupBox("Turning the wheels, layer by layer")
        add_to_title(layer_box, self.wheel_turning_help())
        lf = QFormLayout(layer_box)

        self.wheel_layer_combo = QComboBox()
        for i in range(8):
            self.wheel_layer_combo.addItem(f"Layer {i}")
        self.wheel_layer_combo.currentIndexChanged.connect(self._on_wheel_layer_switched)
        lf.addRow("Layer:", self.wheel_layer_combo)

        self.cmb_left_wheel_mode = QComboBox()
        self.cmb_right_wheel_mode = QComboBox()
        for code, lbl in WHEEL_MODE_LABELS:
            self.cmb_left_wheel_mode.addItem(lbl, code)
            self.cmb_right_wheel_mode.addItem(lbl, code)
        self.cmb_left_wheel_mode.currentIndexChanged.connect(self._on_wheel_layer_edited)
        self.cmb_right_wheel_mode.currentIndexChanged.connect(self._on_wheel_layer_edited)

        self.edt_left_cw = QLineEdit()
        self.edt_left_ccw = QLineEdit()
        self.edt_right_cw = QLineEdit()
        self.edt_right_ccw = QLineEdit()
        for edt in (self.edt_left_cw, self.edt_left_ccw, self.edt_right_cw, self.edt_right_ccw):
            edt.setPlaceholderText("e.g. ctrl+meta+right or LCG(KC_RGHT)")
            edt.editingFinished.connect(self._on_wheel_layer_edited)

        lf.addRow("#7 Left Wheel Mode:", self.cmb_left_wheel_mode)
        lf.addRow("  Left Turn CW Key:", self._with_preset_picker(self.edt_left_cw))
        lf.addRow("  Left Turn CCW Key:", self._with_preset_picker(self.edt_left_ccw))
        lf.addRow("#8 Right Wheel Mode:", self.cmb_right_wheel_mode)
        lf.addRow("  Right Turn CW Key:", self._with_preset_picker(self.edt_right_cw))
        lf.addRow("  Right Turn CCW Key:", self._with_preset_picker(self.edt_right_ccw))
        v.addWidget(layer_box)

        glob_box = QGroupBox("Scroll wheels")
        gf = QFormLayout(glob_box)
        self.spn_vert_div = QSpinBox()
        self.spn_vert_div.setRange(1, 32)
        self.spn_vert_div.setToolTip("Scroll divisor: 1 is the fastest (default 4)")
        self.spn_horiz_div = QSpinBox()
        self.spn_horiz_div.setRange(1, 32)
        self.spn_horiz_div.setToolTip("Scroll divisor: 1 is the fastest (default 2)")
        self.spn_key_tick = QSpinBox()
        self.spn_key_tick.setRange(60, 2000)
        self.spn_key_tick.setSingleStep(20)
        self.spn_vol_tick = QSpinBox()
        self.spn_vol_tick.setRange(40, 1500)
        self.spn_vol_tick.setSingleStep(20)
        self.spn_deadzone = QSpinBox()
        self.spn_deadzone.setRange(40, 512)
        self.spn_deadzone.setSingleStep(8)

        self.cmb_hires = QComboBox()
        self.cmb_hires.addItems(["Auto (Hi-Res on Linux/Windows)", "Force Hi-Res Smooth", "Hi-Res Off (one notch per tick)"])
        self.chk_inv_left = QCheckBox("Invert Left Wheel direction")
        self.chk_inv_right = QCheckBox("Invert Right Wheel direction")
        self.chk_suppress_press = QCheckBox("Suppress wheel scroll while wheel button is pressed")

        # Speed sliders: slow … fast, kept in step with the divisor next to them
        self.sld_vert_speed = self._speed_slider(self.spn_vert_div)
        self.sld_horiz_speed = self._speed_slider(self.spn_horiz_div)
        gf.addRow("Vertical scroll speed:", self._slider_row(self.sld_vert_speed, self.spn_vert_div))
        gf.addRow("Horizontal scroll speed:", self._slider_row(self.sld_horiz_speed, self.spn_horiz_div))
        gf.addRow(label_with_help("Scroll resolution:", HelpButton(WHEEL_RESOLUTION, "Scroll resolution"),
                                  self.cmb_hires), self.cmb_hires)

        self.btn_wheel_adv = QPushButton("Advanced ▸")
        self.btn_wheel_adv.setCheckable(True)
        self.btn_wheel_adv.setFlat(True)
        gf.addRow("", self.btn_wheel_adv)
        self.wheel_adv_box = QGroupBox("Advanced")
        af = QFormLayout(self.wheel_adv_box)
        af.addRow("Arrow / Custom keycode tick size:", self.spn_key_tick)
        af.addRow("Volume tick size:", self.spn_vol_tick)
        af.addRow("Resting deadzone:", self.spn_deadzone)
        self.wheel_adv_box.setVisible(False)
        self.btn_wheel_adv.toggled.connect(
            lambda on: (self.wheel_adv_box.setVisible(on),
                        self.btn_wheel_adv.setText("Advanced ▾" if on else "Advanced ▸"))
        )
        gf.addRow("", self.chk_inv_left)
        gf.addRow("", self.chk_inv_right)
        gf.addRow("", self.chk_suppress_press)
        v.addWidget(glob_box)
        v.addWidget(self.wheel_adv_box)
        v.addStretch(1)
        return w

    @staticmethod
    def _speed_slider(spin: QSpinBox) -> QSlider:
        """Slider from slow (left) to fast (right) for a divisor spin box (1 = fastest)."""
        sld = QSlider(Qt.Orientation.Horizontal)
        lo, hi = spin.minimum(), spin.maximum()
        sld.setRange(lo, hi)
        sld.setValue(hi + lo - spin.value())
        sld.setToolTip("Left: slower, right: faster")
        sld.valueChanged.connect(lambda v: spin.setValue(hi + lo - v))
        spin.valueChanged.connect(
            lambda d: (sld.blockSignals(True), sld.setValue(hi + lo - d), sld.blockSignals(False))
        )
        return sld

    @staticmethod
    def _slider_row(sld: QSlider, spin: QSpinBox) -> QWidget:
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(QLabel("slow"))
        h.addWidget(sld, stretch=1)
        h.addWidget(QLabel("fast"))
        h.addWidget(spin)  # the exact divisor (expert mode)
        return row

    def _with_preset_picker(self, line_edit: QLineEdit, on_pick=None) -> QWidget:
        row_w = QWidget()
        h = QHBoxLayout(row_w)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(line_edit, stretch=1)
        cmb = QComboBox()
        cmb.addItem("Preset…", None)
        for label, code in _PRESET_KEYS:
            cmb.addItem(with_key_sign(label, code), code)
        self._preset_combos.append(cmb)
        cmb.currentIndexChanged.connect(
            lambda idx, c=cmb, e=line_edit: self._pick_preset_into(c, e, idx, on_pick)
        )
        h.addWidget(cmb)
        return row_w

    def show_key_signs(self) -> None:
        """Another keyboard layout: the same shortcuts with other signs."""
        for cmb in self._preset_combos:
            for i, (label, code) in enumerate(_PRESET_KEYS, 1):  # 0 is "Preset…"
                cmb.setItemText(i, with_key_sign(label, code))

    def _pick_preset_into(self, combo: QComboBox, edit: QLineEdit, idx: int, on_pick=None) -> None:
        code = combo.itemData(idx)
        if code is not None:
            edit.setText(format_keycode(int(code)))
            combo.setCurrentIndex(0)
            (on_pick or self._on_wheel_layer_edited)()

    # ---- 2. Mouse Gestures Tab ----

    def _build_gestures_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)

        # per-layer firmware: whose gestures the compass shows
        self.lbl_gest_layer = QLabel()
        self.lbl_gest_layer.setWordWrap(True)
        self.lbl_gest_layer.setVisible(False)
        v.addWidget(self.lbl_gest_layer)

        top = QHBoxLayout()
        self.compass = GestureCompassWidget()
        self.compass.directionSelected.connect(self._on_gesture_dir_selected)
        self.compass.actionDropped.connect(self._on_gesture_dropped)
        self.compass.menuRequested.connect(self.gestureMenuRequested.emit)
        # the same wheel once more, beside the picture on other pages (pages.py); who shows it connects the rest
        self.side_compass = GestureCompassWidget()
        self.side_compass.setMinimumSize(210, 118)
        self.side_compass.menuRequested.connect(self.gestureMenuRequested.emit)
        for wheel in (self.compass, self.side_compass):
            wheel.swapped.connect(self.swap_gestures)
            wheel.refused.connect(self.statusMessage.emit)
        self._gest_left = QVBoxLayout()  # expert mode: the options are under the wheel
        self._gest_left.addWidget(self._build_long_switch())
        self._gest_left.addWidget(self.compass, stretch=1)
        top.addLayout(self._gest_left, stretch=1)

        self.gest_right = QWidget()
        right = self._gest_side = QVBoxLayout(self.gest_right)
        right.setContentsMargins(0, 0, 0, 0)
        self.lbl_gest_title, self.lbl_gest_how = heading("Gestures"), muted("")
        right.addWidget(self.lbl_gest_title)
        right.addWidget(self.lbl_gest_how)
        self.lbl_gest_pick = heading("", 1.05)
        self.lbl_gest_pick.setTextFormat(Qt.TextFormat.PlainText)
        right.addWidget(self.lbl_gest_pick)
        self.gest_tiles = ActionTiles(gestures=True)
        self.gest_tiles.chosen.connect(lambda code: self.set_gesture(self._selected_gesture_dir, code))
        self.gest_tiles.shortcutRequested.connect(self._pick_gesture_action)
        right.addWidget(self.gest_tiles)
        self.gest_picker_slot = QVBoxLayout()  # expert mode: the full list of actions (pages.py)
        right.addLayout(self.gest_picker_slot, stretch=1)

        self.gest_options = QWidget()
        opts = QVBoxLayout(self.gest_options)
        opts.setContentsMargins(0, 0, 0, 0)
        opt_box = QGroupBox("How gestures work")
        add_to_title(opt_box, HelpButton(GESTURES, "How gestures work", lambda: Movie(GesturePicture())))
        of = QFormLayout(opt_box)
        self.chk_gest_enabled = QCheckBox("Gestures on")
        self.chk_gest_4way = QCheckBox("Four directions only")
        self.chk_gest_4way.setToolTip("Only the four main directions: prevents diagonal mis-flicks")
        self.chk_gest_blink = QCheckBox("Blink the LED ring when a gesture is made")
        self.spn_gest_thresh = QSpinBox()
        self.spn_gest_thresh.setRange(10, 240)
        self.spn_gest_thresh.setSuffix(" counts")

        for chk in (self.chk_gest_enabled, self.chk_gest_4way, self.chk_gest_blink):
            chk.toggled.connect(self._on_gesture_opts_changed)
        self.spn_gest_off = QSpinBox()
        self.spn_gest_off.setRange(0, 30)
        self.spn_gest_off.setSpecialValueText("never")
        self.spn_gest_off.setSuffix(" s without movement")
        self.spn_gest_off.setToolTip("“Gestures on / off” switches itself off when the ball rests this long.\n"
                                     "Layers where the ball always makes gestures don't use it.")
        for spn in (self.spn_gest_thresh, self.spn_gest_off):
            spn.valueChanged.connect(self._on_gesture_opts_changed)

        # full-width rows: an empty label column next to them made the tab wider than needed
        of.addRow(self.chk_gest_enabled)
        of.addRow(self.chk_gest_4way)
        of.addRow(self.chk_gest_blink)
        of.addRow("Flick distance:", self.spn_gest_thresh)
        of.addRow("“Gestures on / off” ends after:", self.spn_gest_off)
        opts.addWidget(opt_box)
        opts.addWidget(self._build_long_box())

        # the set for this computer's desktop (Windows 11 or KDE Plasma 6); app-side only
        gest_name, _ = recommended_gestures(platform_support.desktop())
        btn_kde_gest = QPushButton(f"Load Recommended {gest_name} Gestures")
        btn_kde_gest.clicked.connect(self._load_kde_gestures)
        opts.addWidget(btn_kde_gest)
        self._btn_kde_gest = btn_kde_gest
        self.chk_guide = QCheckBox("Show the gestures on the screen")
        self.chk_guide.setToolTip("The gesture guide: they appear at the pointer while the gesture button is held")
        opts.addWidget(self.chk_guide)
        self.btn_training = QPushButton("Training…")
        self.btn_training.setToolTip("Short exercises: the directions, your own gestures, and scrolling with the ball")
        self.btn_training.clicked.connect(self.trainingRequested.emit)
        line = QHBoxLayout()
        line.addWidget(self.btn_training)
        line.addStretch()
        opts.addLayout(line)
        opts.addWidget(self._build_gesture_layers_box())
        right.addWidget(self.gest_options)
        right.addStretch(0)

        top.addWidget(self.gest_right, stretch=1)
        v.addLayout(top)
        return w

    def _build_long_switch(self) -> QWidget:
        """Which actions the wheel shows: those of short or of long flicks."""
        self.long_switch = QWidget()
        h = QHBoxLayout(self.long_switch)
        h.setContentsMargins(0, 0, 0, 0)
        self._long_group = QButtonGroup(self)
        for i, (text, tip) in enumerate((("Short flicks", "What the gestures do as usual"),
                                         ("Long flicks", "What they do when the ball goes further"))):
            b = QPushButton(text)
            b.setCheckable(True)
            b.setToolTip(tip)
            self._long_group.addButton(b, i)
            h.addWidget(b)
        h.addStretch()
        self._long_group.button(0).setChecked(True)
        self._long_group.idClicked.connect(self._on_long_shown)
        self.long_switch.hide()
        return self.long_switch

    def _build_long_box(self) -> QWidget:
        """Firmware with long flicks only (LongFlicks)."""
        self.long_box = QGroupBox("Long flicks")
        f = QFormLayout(self.long_box)
        self.chk_long = QCheckBox("A long flick can do something else")
        self.chk_long.setToolTip("Off: a flick does the same, however far the ball goes. Your long actions are kept.")
        self.chk_long.toggled.connect(self._on_long_changed)
        self.spn_long = QSpinBox()
        self.spn_long.setRange(LONG_MIN, LONG_MAX)
        self.spn_long.setSingleStep(10)
        self.spn_long.setSuffix(" counts")
        self.spn_long.setToolTip("How far the ball has to go. “Short and long” in the training finds your value.\n"
                                 "It depends on the pointer speed (DPI), like the flick distance.")
        self.spn_long.valueChanged.connect(self._on_long_changed)
        f.addRow(self.chk_long)
        f.addRow("Long from:", self.spn_long)
        self.lbl_long = muted("Choose “Long flicks” above the wheel, then an action for a direction. A direction without "
                              "a long action does its short one.")
        f.addRow(self.lbl_long)
        return self.long_box

    @property
    def _has_long(self) -> bool:
        return bool(getattr(getattr(self, "client", None), "has_long", False)) and self.cfg.long is not None

    @property
    def shows_long(self) -> bool:
        """The wheel shows the long flicks' actions, and choosing one changes those."""
        return self._has_long and self.cfg.long.on and self._long_group.checkedId() == 1

    def _long_below(self, idx: int) -> int:
        """Layer 0's long action, which the firmware takes where this layer's direction is transparent; else 0."""
        return self.cfg.long.keys[0][idx] if self._current_layer and self._gestures_below.get(idx) == 0 else 0

    def _show_long(self) -> None:
        self.long_box.setVisible(self._has_long)
        self.long_switch.setVisible(self._has_long and self.cfg.long.on)
        self.spn_long.setEnabled(self.chk_long.isChecked())

    def _on_long_changed(self) -> None:
        if self._syncing or not self._has_long:
            return
        self.cfg.long.on, self.cfg.long.limit = self.chk_long.isChecked(), self.spn_long.value()
        if not self.cfg.long.on:
            self._long_group.button(0).setChecked(True)
        self._show_long()
        self._refresh_compass()
        self.configEdited.emit()

    def _on_long_shown(self) -> None:
        self._refresh_compass()
        self.gestureSelected.emit(self._selected_gesture_dir)  # the list marks the action that is set

    def _build_gesture_layers_box(self) -> QWidget:
        """Layers on which the ball makes gestures by itself (firmware with more settings memory)."""
        self.gest_layers_box = QGroupBox("Ball makes gestures on these layers")
        v = QVBoxLayout(self.gest_layers_box)
        v.addWidget(muted("No gesture button needed: while such a layer is the top one, flicks of the ball are "
                          "gestures and the pointer stays where it is. They don't end at rest."))
        grid = QGridLayout()
        self._gest_layer_chks: Dict[int, QCheckBox] = {}
        for i in range(1, 8):
            chk = self._gest_layer_chks[i] = QCheckBox(f"Layer {i}")
            chk.toggled.connect(self._on_gesture_layer_toggled)
            grid.addWidget(chk, (i - 1) // 2, (i - 1) % 2)
        v.addLayout(grid)
        self.lbl_gest_layers_warn = QLabel()
        self.lbl_gest_layers_warn.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_gest_layers_warn.setWordWrap(True)
        self.lbl_gest_layers_warn.hide()
        v.addWidget(self.lbl_gest_layers_warn)
        return self.gest_layers_box

    def _on_gesture_layer_toggled(self) -> None:
        if self._syncing or not self._has_more:
            return
        self.cfg.more.gesture_layers = self._checked_gesture_layers()
        self.configEdited.emit()  # what a layer can do has changed: is there still a way back?

    def _checked_gesture_layers(self) -> List[int]:
        return [i for i, chk in self._gest_layer_chks.items() if chk.isChecked()]

    def show_gesture_layers(self, names: List[str], stuck: Dict[int, str], base: int) -> None:
        """Names for the check boxes, and a warning for the layers you couldn't leave."""
        warn = []
        for i, chk in self._gest_layer_chks.items():
            chk.setVisible(i < len(names))
            if i >= len(names):
                continue
            chk.setText(f"{i} · {layer_short_name(i, names[i])}".replace("&", "&&"))
            # the base layer of a left-handed A+: the pointer would never move
            chk.setEnabled(i != base or chk.isChecked())
            chk.setToolTip("The trackball starts on this layer, so the pointer would not move at all."
                           if i == base else "")
            if chk.isChecked() and i == base:
                warn.append(f"⚠ The trackball starts on layer {i}: the pointer doesn't move there.")
            elif chk.isChecked() and i in stuck:
                warn.append(f"⚠ You can get stuck on layer {i}: {stuck[i]}.")
        self.lbl_gest_layers_warn.setText("\n".join(warn))
        self.lbl_gest_layers_warn.setVisible(bool(warn))

    # ---- 3. LED Ring Tab ----

    def _build_leds_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)

        gen = QGroupBox("Ring")
        add_to_title(gen, HelpButton(LED_RING, "LED ring"))
        gf = QFormLayout(gen)
        self.chk_led_enabled = QCheckBox("LED ring on")
        self.chk_led_enabled.toggled.connect(self._on_led_live_change)

        b_row = QHBoxLayout()
        self.sld_led_bright = QSlider(Qt.Orientation.Horizontal)
        self.sld_led_bright.setRange(0, 255)
        self.spn_led_bright = QSpinBox()
        self.spn_led_bright.setRange(0, 255)
        self.sld_led_bright.valueChanged.connect(self.spn_led_bright.setValue)
        self.spn_led_bright.valueChanged.connect(self.sld_led_bright.setValue)
        self.spn_led_bright.valueChanged.connect(self._on_led_live_change)
        b_row.addWidget(self.sld_led_bright, stretch=1)
        b_row.addWidget(self.spn_led_bright)

        self.chk_led_drag = QCheckBox("Own colour while drag scroll is on")
        self.chk_led_blink = QCheckBox("Blink to confirm a change")
        self.chk_led_blink.setToolTip(
            "The ring blinks when a button changes the pointer speed (one blink for each step),\n"
            "Sniper, drag scroll or a wheel. Gestures have their own switch on the Gestures page.")
        for chk in (self.chk_led_blink, self.chk_led_drag):
            chk.toggled.connect(self._update_led_deps)
        self.chk_led_sniper = QCheckBox("Own colour while Sniper is on")
        self.chk_led_caps = QCheckBox("Own colour while Caps Lock is on")
        self.chk_led_caps.setToolTip("Shows the keyboard's Caps Lock, as this computer reports it to the trackball.")
        self.chk_led_fade = QCheckBox("Soft colour changes and blinks")
        self.chk_led_fade.setToolTip(
            "The ring fades between layer, gesture and drag-scroll colours instead of\n"
            "jumping, and fades in and out when it blinks. Needs firmware from Kloopy 0.3.3 on."
        )
        self.spn_led_idle = QSpinBox()
        self.spn_led_idle.setRange(0, 2550)
        self.spn_led_idle.setSingleStep(30)
        self.spn_led_idle.setSuffix(" sec (0 = never sleep)")
        self.chk_led_dim = QCheckBox("Dim instead of off")
        self.chk_led_dim.setToolTip("The ring stays on, much darker, so you still see which layer you are on.")
        self.cmb_led_idle = QComboBox()  # basic mode; the value is spn_led_idle's
        self.cmb_led_idle.activated.connect(
            lambda _i: self.spn_led_idle.setValue(self.cmb_led_idle.currentData()))
        self.spn_led_idle.valueChanged.connect(self._show_led_idle)
        self.spn_led_idle.setToolTip("In steps of 10 seconds")
        self.spn_led_idle.editingFinished.connect(
            lambda: self.spn_led_idle.setValue(-(-self.spn_led_idle.value() // 10) * 10))
        self._show_led_idle()
        self.led_idle_box = QWidget()
        ih = QHBoxLayout(self.led_idle_box)
        ih.setContentsMargins(0, 0, 0, 0)
        ih.addWidget(self.spn_led_idle)
        ih.addWidget(self.cmb_led_idle)
        ih.addWidget(self.chk_led_dim)
        ih.addStretch(1)

        self.cmb_led_theme = QComboBox()
        self.cmb_led_theme.addItem("Choose…")
        for name, what, _fields in LED_THEMES:
            self.cmb_led_theme.addItem(f"{name}: {what[0].lower()}{what[1:]}", name)
        self.cmb_led_theme.setToolTip("Sets everything on this page in one go, except the colours and the brightness.")
        self.cmb_led_theme.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_led_theme.setMinimumContentsLength(18)
        self.cmb_led_theme.activated.connect(self._apply_led_theme)
        gf.addRow("Theme:", self.cmb_led_theme)
        gf.addRow("", self.chk_led_enabled)
        gf.addRow("Brightness:", b_row)
        gf.addRow("", self.chk_led_drag)
        gf.addRow("", self.chk_led_sniper)
        gf.addRow("", self.chk_led_caps)
        gf.addRow("", self.chk_led_blink)
        gf.addRow("", self.chk_led_fade)
        self.cmb_led_pulse = QComboBox()
        for label, style in (("Off", "off"), ("Breathing: slowly brighter and darker", "breathe"),
                             ("Flash: a bright flash that fades", "laser")):
            self.cmb_led_pulse.addItem(label, style)
        self.cmb_pulse_speed = QComboBox()
        for label, speed in (("Normal speed", "normal"), ("Slow", "slow"), ("Fast", "fast")):
            self.cmb_pulse_speed.addItem(label, speed)
        self.cmb_pulse_speed.setAccessibleName("Pulse speed")
        self.chk_pulse_drag = QCheckBox("Drag scroll")
        self.chk_pulse_gesture = QCheckBox("Gestures")
        self.chk_pulse_layers = QCheckBox("Other layers")
        self.chk_pulse_sniper = QCheckBox("Sniper")
        self._pulse_checks = (self.chk_pulse_drag, self.chk_pulse_gesture,
                              self.chk_pulse_layers, self.chk_pulse_sniper)
        self.pulse_box = QWidget()
        pv = QVBoxLayout(self.pulse_box)
        pv.setContentsMargins(0, 0, 0, 0)
        srow = QHBoxLayout()
        srow.addWidget(self.cmb_led_pulse, stretch=1)
        srow.addWidget(self.cmb_pulse_speed)
        pv.addLayout(srow)
        prow = QHBoxLayout()
        prow.addWidget(QLabel("While:"))
        for chk in self._pulse_checks:
            prow.addWidget(chk)
        prow.addStretch(1)
        pv.addLayout(prow)
        self.pulse_box.setToolTip("The ring pulses in its current colour while one of the ticked states is on.")
        self.cmb_led_pulse.currentIndexChanged.connect(self._on_pulse_style_changed)
        self.lbl_led_pulse = QLabel("Pulse:")
        gf.addRow(self.lbl_led_pulse, self.pulse_box)
        self._on_pulse_style_changed()
        gf.addRow("Off when unused:", self.led_idle_box)
        v.addWidget(gen)

        col_box = QGroupBox("Colours (click one to change it) and each layer's effect")
        grid = QGridLayout(col_box)
        self._color_grid = grid
        self._layer_color_btns.clear()
        self._layer_fx_cmbs: List[QComboBox] = []
        for i in range(8):
            btn = QPushButton(f"Layer {i}")
            btn.clicked.connect(lambda _c=False, idx=i: self._pick_layer_color(idx))
            self._layer_color_btns.append(btn)
            grid.addWidget(btn, 2 * (i // 4), i % 4)
            cmb = QComboBox()
            for label, fx in LAYER_FX_LABELS:
                cmb.addItem(label, fx)
            cmb.setToolTip("What the ring does while this layer is on.\n"
                           "“As above”: it pulses only if “Other layers” is ticked above.\n"
                           "“Follows the ball”: brighter the faster you roll.")
            cmb.currentIndexChanged.connect(self._update_led_deps)
            self._layer_fx_cmbs.append(cmb)
            grid.addWidget(cmb, 2 * (i // 4) + 1, i % 4)

        self.btn_col_drag = QPushButton("Drag Scroll Active")
        self.btn_col_drag.clicked.connect(lambda: self._pick_state_color("drag"))
        self.btn_col_gest = QPushButton("Gesture Active")
        self.btn_col_gest.clicked.connect(lambda: self._pick_state_color("gesture"))
        self.btn_col_blink = QPushButton("Confirm Blink")
        self.btn_col_blink.clicked.connect(lambda: self._pick_state_color("blink"))
        self.btn_col_sniper = QPushButton("Sniper")
        self.btn_col_sniper.clicked.connect(lambda: self._pick_state_color("sniper"))
        self.btn_col_caps = QPushButton("Caps Lock")
        self.btn_col_caps.clicked.connect(lambda: self._pick_state_color("caps lock"))
        for n, btn in enumerate((self.btn_col_drag, self.btn_col_gest, self.btn_col_blink,
                                 self.btn_col_sniper, self.btn_col_caps)):
            grid.addWidget(btn, 5 + n // 4, n % 4)
        for col in range(4):
            grid.setColumnStretch(col, 1)
        self.fx_all_box = QWidget()
        arow = QHBoxLayout(self.fx_all_box)
        arow.setContentsMargins(0, 0, 0, 0)
        self.cmb_fx_all = QComboBox()
        self.cmb_fx_all.addItem("Choose…", None)
        for label, fx in LAYER_FX_LABELS:
            self.cmb_fx_all.addItem(label, fx)
        self.cmb_fx_all.setAccessibleName("Effect on every layer")
        self.cmb_fx_all.activated.connect(self._set_every_layer_fx)
        arow.addWidget(QLabel("Effect on every layer:"))
        arow.addWidget(self.cmb_fx_all)
        arow.addStretch(1)
        grid.addWidget(self.fx_all_box, 4, 0, 1, 4)
        # "Follows the ball" with a colour for each way; shown while a layer uses it
        self.dir_box = QWidget()
        dv = QVBoxLayout(self.dir_box)
        dv.setContentsMargins(0, 8, 0, 0)
        dv.addWidget(QLabel("Follows the ball: colour for each direction"))
        drow = QGridLayout()
        self._dir_cmbs: List[QComboBox] = []
        for n, way in enumerate(("Up", "Right", "Down", "Left")):
            cmb = QComboBox()
            for name in DIR_COLORS:
                hx = dir_color_hex(name)
                if hx:
                    pix = QPixmap(14, 14)
                    pix.fill(QColor(hx))
                    cmb.addItem(QIcon(pix), name.capitalize(), name)
                else:
                    cmb.addItem("Layer's colour", name)
            cmb.setAccessibleName(f"Colour when rolling {way.lower()}")
            self._dir_cmbs.append(cmb)
            drow.addWidget(QLabel(way), 0, n)
            drow.addWidget(cmb, 1, n)
            drow.setColumnStretch(n, 1)
        dv.addLayout(drow)
        dv.addWidget(muted("Diagonals mix two colours. At rest the ring shows the layer's colour."))
        grid.addWidget(self.dir_box, 7, 0, 1, 4)
        v.addWidget(col_box)
        self.lbl_led_update = QLabel(
            "Some LED settings, such as a colour for each direction of the ball, need newer firmware "
            "than the trackball has: see the <a href='firmware'>Firmware</a> page.")
        self.lbl_led_update.setWordWrap(True)
        self.lbl_led_update.linkActivated.connect(self.pageRequested.emit)
        v.addWidget(self.lbl_led_update)
        v.addStretch(1)
        return w

    # ---- 4. Sensor & Hardware Tab ----

    def _build_hardware_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)

        dpi_box = QGroupBox("Pointer, on the trackball")
        df = QFormLayout(dpi_box)
        presets_row = QHBoxLayout()
        self._dpi_spins: List[QSpinBox] = []
        for i in range(5):
            sp = QSpinBox()
            sp.setRange(100, 12000)
            sp.setAccessibleName(f"DPI step {i + 1}")
            sp.setSingleStep(100)
            self._dpi_spins.append(sp)
            presets_row.addWidget(sp)
        self._dpi_form, self._dpi_row = df, presets_row
        df.addRow("DPI steps:", presets_row)

        self.cmb_active_dpi = QComboBox()
        for i in range(5):
            self.cmb_active_dpi.addItem("")
            self._dpi_spins[i].valueChanged.connect(self._show_dpi_steps)
        self._show_dpi_steps()
        self.spn_sniper_dpi = QSpinBox()
        self.spn_sniper_dpi.setRange(100, 4000)
        self.spn_sniper_dpi.setSingleStep(50)
        self.spn_sensor_angle = QSpinBox()
        self.spn_sensor_angle.setRange(-60, 60)
        self.spn_sensor_angle.setSuffix("°")
        self.chk_hw_lefty = QCheckBox("Left-handed")
        self.chk_hw_lefty.setToolTip("Mirrors the buttons and wheels on every layer")
        self.chk_hw_lefty.clicked.connect(self._on_lefty_clicked)

        df.addRow("Speed:", self.cmb_active_dpi)
        df.addRow(label_with_help("Sniper DPI:", self.sniper_help(), self.spn_sniper_dpi),
                  self.spn_sniper_dpi)
        df.addRow("Sensor rotation angle:", self.spn_sensor_angle)
        df.addRow("", self.chk_hw_lefty)
        v.addWidget(dpi_box)

        ds_box = QGroupBox("Drag scroll")
        add_to_title(ds_box, self.drag_scroll_help())
        dsf = QFormLayout(ds_box)
        self.cmb_drag_mode = QComboBox()
        self.cmb_drag_mode.addItems(["Hold to Drag Scroll (Shift-style)", "Toggle Drag Scroll (Caps-Lock style)"])
        self.spn_drag_v = QDoubleSpinBox()
        self.spn_drag_v.setRange(0.1, 20.0)
        self.spn_drag_v.setSingleStep(0.1)
        self.spn_drag_v.setDecimals(1)
        self.spn_drag_h = QDoubleSpinBox()
        self.spn_drag_h.setRange(0.1, 20.0)
        self.spn_drag_h.setSingleStep(0.1)
        self.spn_drag_h.setDecimals(1)
        self.chk_drag_inv_v = QCheckBox("Invert vertical drag scroll")
        self.chk_drag_inv_h = QCheckBox("Invert horizontal drag scroll")
        self.chk_drag_v_only = QCheckBox("Vertical only (no sideways drift)")

        dsf.addRow("The button works as:", self.cmb_drag_mode)
        dsf.addRow("Scroll divisor (lower = faster):", self.spn_drag_v)
        dsf.addRow("Sideways divisor (lower = faster):", self.spn_drag_h)
        dsf.addRow("", self.chk_drag_inv_v)
        dsf.addRow("", self.chk_drag_inv_h)
        dsf.addRow("", self.chk_drag_v_only)
        v.addWidget(ds_box)

        acc_box = QGroupBox("Pointer acceleration, on the trackball")
        self.accel_box = acc_box
        add_to_title(acc_box, self.acceleration_help())
        af = QFormLayout(acc_box)
        intro = QLabel(
            "Slow movements get slower and more precise, fast ones keep the full DPI. By "
            "<a href='https://github.com/drashna/qmk_modules/tree/main/pointing_device_accel'>drashna, "
            "burkfers and Wimads</a>.")
        intro.setWordWrap(True)
        intro.setOpenExternalLinks(True)
        af.addRow(intro)
        self.chk_accel_en = QCheckBox("Acceleration on")
        self.chk_accel_en.toggled.connect(lambda _on: self._show_accel_hint())
        self.lbl_accel_os = QLabel()
        self.lbl_accel_os.setWordWrap(True)
        self.btn_accel_flat = QPushButton("Set KDE to Flat")
        self.btn_accel_flat.clicked.connect(self.flatProfileRequested.emit)
        self.accel_os_row = QWidget()
        osr = QHBoxLayout(self.accel_os_row)
        osr.setContentsMargins(0, 0, 0, 0)
        osr.addWidget(self.lbl_accel_os, stretch=1)
        osr.addWidget(self.btn_accel_flat)
        self._os_flat: Optional[bool] = None
        self.spn_acc_takeoff = QDoubleSpinBox()
        self.spn_acc_takeoff.setRange(0.1, 10.0)
        self.spn_acc_takeoff.setSingleStep(0.1)
        self.spn_acc_growth = QDoubleSpinBox()
        self.spn_acc_growth.setRange(0.01, 2.50)
        self.spn_acc_growth.setSingleStep(0.05)
        self.spn_acc_offset = QDoubleSpinBox()
        self.spn_acc_offset.setRange(0.1, 10.0)
        self.spn_acc_offset.setSingleStep(0.1)
        self.spn_acc_limit = QDoubleSpinBox()
        self.spn_acc_limit.setRange(0.01, 1.00)
        self.spn_acc_limit.setSingleStep(0.05)

        for spin, tip in (
            (self.spn_acc_takeoff, "Higher: the change from slow to fast is more abrupt"),
            (self.spn_acc_growth, "Higher: full speed is reached sooner"),
            (self.spn_acc_offset, "Higher: it stays slow and precise for longer"),
            (self.spn_acc_limit, "Speed of the slowest movements as a part of the DPI: 0.20 at 1000 DPI acts "
                                 "like 200 DPI.\nA good start: DPI a little higher than usual, and this factor "
                                 "where your Sniper DPI would be."),
        ):
            spin.setToolTip(tip)
        af.addRow(self.chk_accel_en)
        af.addRow(self.accel_os_row)
        af.addRow("Takeoff:", self.spn_acc_takeoff)
        af.addRow("Growth rate:", self.spn_acc_growth)
        af.addRow("Offset:", self.spn_acc_offset)
        af.addRow("Minimum factor:", self.spn_acc_limit)
        v.addWidget(acc_box)
        v.addStretch(1)
        self._show_accel_hint()
        return w

    def acceleration_help(self) -> HelpButton:
        """A "?" for pointer acceleration, with the curve of the values here."""
        return HelpButton(ACCELERATION, "Pointer acceleration", lambda: AccelerationCurve(self))

    @staticmethod
    def sniper_help() -> HelpButton:
        return HelpButton(SNIPER, "Sniper", lambda: Movie(SniperPicture()))

    @staticmethod
    def drag_scroll_help() -> HelpButton:
        return HelpButton(DRAG_SCROLL, "Drag scroll", lambda: Movie(DragScrollPicture()))

    @staticmethod
    def wheel_turning_help() -> HelpButton:
        return HelpButton(WHEEL_TURNING, "Turning the wheels")

    def _show_dpi_steps(self, _value: int = 0) -> None:
        for i, sp in enumerate(self._dpi_spins):
            self.cmb_active_dpi.setItemText(i, f"{sp.value()} DPI (step {i + 1} of 5)")

    def set_os_acceleration(self, flat: Optional[bool]) -> None:
        """Whether KDE's own acceleration is off for this trackball; None: Kloopy can't tell."""
        self._os_flat = flat
        self._show_accel_hint()

    def _show_accel_hint(self) -> None:
        """Two accelerations on top of each other feel wrong: say how to switch off the other."""
        self.accel_os_row.setVisible(self.chk_accel_en.isChecked() and self._os_flat is not True)
        self.btn_accel_flat.setVisible(self._os_flat is False)
        self.lbl_accel_os.setText(
            "KDE accelerates the pointer too (Adaptive). Use only one of them." if self._os_flat is False
            else "Switch off your system's own pointer acceleration, so only one of them works "
                 "(Windows: “Enhance pointer precision”; macOS: “Pointer acceleration”).")

    # ---- 5. Drag Scroll & Keys Tab (protocol v2 extras) ----

    _LOCK_TRIGGER_LABELS = ("Off", "Drag scroll while lit", "Drag scroll while unlit")
    _TASKSWITCH_MODS = (
        ("{Alt} ({Alt}+Tab)", MOD_LALT),
        ("{Meta} ({Meta}+Tab)", MOD_LGUI),
        ("Ctrl (Ctrl+Tab)", MOD_LCTL),
        ("{Alt}+Shift", MOD_LALT | MOD_LSFT),
    )

    def _build_extras_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)

        trig_box = QGroupBox("Drag scroll: more, and starting by itself")
        add_to_title(trig_box, self.drag_scroll_help())
        tf = QFormLayout(trig_box)
        straighten_row = QWidget()
        sh = QHBoxLayout(straighten_row)
        sh.setContentsMargins(0, 0, 0, 0)
        self.sld_straighten = QSlider(Qt.Orientation.Horizontal)
        self.sld_straighten.setRange(0, 100)
        self.spn_straighten = QSpinBox()
        self.spn_straighten.setRange(0, 100)
        self.spn_straighten.setSuffix(" %")
        self.spn_straighten.setSpecialValueText("Off")
        self.sld_straighten.valueChanged.connect(self.spn_straighten.setValue)
        self.spn_straighten.valueChanged.connect(self.sld_straighten.setValue)
        sh.addWidget(self.sld_straighten, stretch=1)
        sh.addWidget(self.spn_straighten)
        straighten_row.setToolTip(
            "Ignore the lesser scroll direction while the other clearly dominates. "
            "75 % drops sideways scroll that is under 75 % of the vertical scroll; 100 % is fully one-dimensional."
        )
        self.chk_ds_end_on_key = QCheckBox("End drag scroll when any other button is pressed")
        self.chk_ds_wiggle = QCheckBox("Wiggle the ball to turn drag scroll on or off")
        self.chk_ds_wiggle.setToolTip("Roll it back and forth quickly about 3 times, in any direction, then stop")
        self.cmb_ds_caps = QComboBox()
        self.cmb_ds_num = QComboBox()
        self.cmb_ds_scroll = QComboBox()
        for cmb in (self.cmb_ds_caps, self.cmb_ds_num, self.cmb_ds_scroll):
            cmb.addItems(self._LOCK_TRIGGER_LABELS)
        self.cmb_ds_layer_a = QComboBox()
        self.cmb_ds_layer_b = QComboBox()
        for cmb in (self.cmb_ds_layer_a, self.cmb_ds_layer_b):
            cmb.addItem("Off", DS_LAYER_OFF)
            for i in range(8):
                cmb.addItem(f"Layer {i}", i)

        self.spn_mode_idle = QSpinBox()
        self.spn_mode_idle.setRange(0, MODE_IDLE_MAX_S)
        self.spn_mode_idle.setSpecialValueText("never")
        self.spn_mode_idle.setSuffix(" s without movement")
        self.spn_mode_idle.setToolTip("For “Drag Scroll On/Off”, “Drag Action On/Off” and “Zoom On/Off”. Any button of the\n"
                                      "trackball ends them too; it does nothing else then.")
        tf.addRow("Straightening:", straighten_row)
        tf.addRow("", self.chk_ds_end_on_key)
        tf.addRow("", self.chk_ds_wiggle)
        tf.addRow("“… On/Off” ends after:", self.spn_mode_idle)
        tf.addRow("Caps Lock:", self.cmb_ds_caps)
        tf.addRow("Num Lock:", self.cmb_ds_num)
        tf.addRow("Scroll Lock:", self.cmb_ds_scroll)
        tf.addRow("While layer is active:", self.cmb_ds_layer_a)
        tf.addRow("…or while layer is active:", self.cmb_ds_layer_b)
        v.addWidget(trig_box)

        da_box = QGroupBox("Drag action: roll the ball to send keys")
        add_to_title(da_box, HelpButton(DRAG_ACTION, "Drag action"))
        daf = QFormLayout(da_box)
        self._dragact_edits, self.spn_dragact_step, self.spn_dragact_pause = self._drag_action_rows(daf)
        v.addWidget(da_box)
        # firmware with more settings memory only (MoreSettings)
        self.dragact2_box = QGroupBox("Second drag action: another button, other keys")
        add_to_title(self.dragact2_box, HelpButton(DRAG_ACTION, "Second drag action"))
        self._dragact2_edits, self.spn_dragact2_step, self.spn_dragact2_pause = self._drag_action_rows(
            QFormLayout(self.dragact2_box))
        v.addWidget(self.dragact2_box)

        ts_box = QGroupBox("Task Switcher (PKC_TASK_NEXT / PKC_TASK_PREV)")
        add_to_title(ts_box, HelpButton(TASK_SWITCHER, "Task switcher"))
        tsf = QFormLayout(ts_box)
        self.cmb_ts_mods = QComboBox()
        for label, mods in ((t.format(**mod_words()), m) for t, m in self._TASKSWITCH_MODS):
            self.cmb_ts_mods.addItem(label, mods)
        self.edt_ts_key = QLineEdit()
        self.edt_ts_key.setToolTip("Basic key tapped while the modifier is held (default KC_TAB)")
        self.spn_ts_hold = QSpinBox()
        self.spn_ts_hold.setRange(0, 2550)
        self.spn_ts_hold.setSingleStep(100)
        self.spn_ts_hold.setSuffix(" ms")
        self.spn_ts_hold.setToolTip("How long the modifier stays held after release, so repeated presses keep stepping")
        tsf.addRow("Modifier:", self.cmb_ts_mods)
        tsf.addRow("Key:", self.edt_ts_key)
        tsf.addRow("Hold after release:", self.spn_ts_hold)
        v.addWidget(ts_box)

        v.addStretch(1)
        return w

    def _drag_action_rows(self, form: QFormLayout) -> Tuple[List[QLineEdit], QSpinBox, QSpinBox]:
        """The four keys, the step and the pause of one drag action."""
        edits: List[QLineEdit] = []
        for label in ("Roll up:", "Roll down:", "Roll left:", "Roll right:"):
            edt = QLineEdit()
            edits.append(edt)
            form.addRow(label, self._with_preset_picker(edt, on_pick=lambda: None))
        step = QSpinBox()
        step.setRange(5, 255)
        step.setSuffix(" counts per key")
        step.setToolTip("Ball movement (sensor counts) per key tap. Higher = more rolling per tap.")
        form.addRow("Step size:", step)
        pause = QSpinBox()
        pause.setRange(0, 2550)
        pause.setSingleStep(10)
        pause.setSuffix(" ms")
        pause.setSpecialValueText("None")
        pause.setToolTip("After a key, the ball sends nothing for this long, so that one long roll doesn't "
                         "skip several desktops. About 300 ms suits switching desktops; none suits volume.")
        form.addRow("Pause after a key:", pause)
        return edits, step, pause

    # ---- Tap / Hold ----

    def _build_taphold_tab(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.addWidget(label_with_help("Eight slots, each with up to four actions for one button.",
                                    HelpButton(TAP_HOLD, "Tap / Hold", press_patterns)))
        row = QHBoxLayout()
        self.th_list = ActionList(0x7E4F)
        self.th_list.setToolTip("Drag a slot onto a button in the picture")
        self.th_list.setMaximumWidth(330)
        for i in range(TAPHOLD_SLOTS):
            self.th_list.addItem(f"Slot {i + 1}")
        self.th_list.currentRowChanged.connect(self._th_slot_selected)
        row.addWidget(self.th_list)
        box = QGroupBox("Slot")
        self.th_box = box
        g = QGridLayout(box)
        self.th_action_btns: Dict[str, QPushButton] = {}
        for r, (key, label, pattern) in enumerate(TAPHOLD_ROWS):
            g.addWidget(QLabel(label), r, 0)
            g.addWidget(PressPatternWidget(pattern), r, 1)
            btn = QPushButton("— none —")
            btn.setToolTip(f"Choose the {label.lower()} action")
            btn.clicked.connect(lambda _c=False, k=key: self._th_pick(k))
            g.addWidget(btn, r, 2)
            clr = QPushButton("Clear")
            clr.clicked.connect(lambda _c=False, k=key: self._th_set(k, 0))
            g.addWidget(clr, r, 3)
            self.th_action_btns[key] = btn
        self.th_rb_time = QRadioButton("time (held longer than the timing)")
        self.th_rb_move = QRadioButton("use: roll, scroll or another button (hold starts at once)")
        self.th_rb_time.setChecked(True)
        self.th_rb_move.toggled.connect(self._th_options_changed)
        dec = QVBoxLayout()
        dec.addWidget(self.th_rb_time)
        dec.addWidget(self.th_rb_move)
        g.addWidget(QLabel("Hold means"), len(TAPHOLD_ROWS), 0, 1, 2)
        g.addLayout(dec, len(TAPHOLD_ROWS), 2, 1, 2)
        self.th_term = QSpinBox()
        self.th_term.setRange(0, 2550)
        self.th_term.setSingleStep(10)
        self.th_term.setSuffix(" ms")
        self.th_term.setSpecialValueText("Default (build option)")
        self.th_term.setToolTip("How long a press may last to count as a tap, and how long to wait for a second tap")
        self.th_term.valueChanged.connect(self._th_options_changed)
        g.addWidget(QLabel("Timing"), len(TAPHOLD_ROWS) + 1, 0, 1, 2)
        g.addWidget(self.th_term, len(TAPHOLD_ROWS) + 1, 2, 1, 2)
        self.th_preset = QComboBox()
        self._th_preset_entries: list = []  # per combo row: None, ("slot", TapHoldSlot) or ("fill", presets)
        self.refresh_taphold_presets()
        self.th_preset.activated.connect(self._th_apply_preset)
        g.addWidget(self.th_preset, len(TAPHOLD_ROWS) + 2, 0, 1, 3)
        clear_all = QPushButton("Clear slot")
        clear_all.clicked.connect(self._th_clear_slot)
        g.addWidget(clear_all, len(TAPHOLD_ROWS) + 2, 3)
        g.setColumnStretch(2, 1)
        row.addWidget(box, stretch=1)
        v.addLayout(row)
        note_row = QHBoxLayout()
        note = QLabel("The slots are written to the trackball with <b>Save Slots</b>.")
        note_row.addWidget(note, stretch=1)
        self.btn_th_cancel = QPushButton("Cancel")
        self.btn_th_cancel.setToolTip("Drop the changes that aren't saved yet")
        self.btn_th_cancel.clicked.connect(lambda: self.discard_changes(["taphold"]))
        self.btn_th_done = QPushButton("Save Slots")
        self.btn_th_done.clicked.connect(self.tapHoldDone.emit)
        note_row.addWidget(self.btn_th_cancel)
        note_row.addWidget(self.btn_th_done)
        back = QPushButton("← Back to Buttons")
        back.setToolTip("Give the selected button another action")
        back.clicked.connect(self.assignTabRequested.emit)
        note_row.addWidget(back)
        v.addLayout(note_row)
        v.addStretch(1)
        self.th_list.setCurrentRow(0)
        return w

    def show_taphold_slot(self, slot: int) -> None:
        if 0 <= slot < self.th_list.count():
            self.th_list.setCurrentRow(slot)

    def _th_current(self) -> TapHoldSlot:
        return self.cfg.taphold[max(0, self.th_list.currentRow())]

    def _th_refresh_list(self) -> None:
        for i, slot in enumerate(self.cfg.taphold[:TAPHOLD_SLOTS]):
            text = taphold_summary(slot)
            self.th_list.item(i).setText(f"Slot {i + 1}: {text}" if text else f"Slot {i + 1}: (empty)")

    def _th_slot_selected(self, row: int) -> None:
        if row < 0 or row >= len(self.cfg.taphold):
            return
        slot = self.cfg.taphold[row]
        self.th_box.setTitle(f"Slot {row + 1}")
        self._syncing = True
        for key, btn in self.th_action_btns.items():
            kc = getattr(slot, key)
            btn.setText(f"{describe_keycode(kc)}  [{format_keycode(kc)}]" if kc else "— none —")
        (self.th_rb_move if slot.movement else self.th_rb_time).setChecked(True)
        self.th_term.setValue(slot.term_ms)
        self._syncing = False

    def _th_changed(self) -> None:
        self._th_refresh_list()
        self._show_taphold_state()
        self._th_slot_selected(self.th_list.currentRow())
        self.tapHoldEdited.emit()

    def _th_set(self, key: str, kc: int) -> None:
        setattr(self._th_current(), key, kc & 0xFFFF)
        self._th_changed()

    def _th_pick(self, key: str) -> None:
        if self.pick_keycode is None:
            return
        label = dict((k, lbl) for k, lbl, _p in TAPHOLD_ROWS)[key]
        kc = self.pick_keycode(f"Slot {self.th_list.currentRow() + 1}: {label} action")
        if kc is None:
            return
        if 0x7E4F <= kc <= 0x7E4F + TAPHOLD_SLOTS - 1:
            QMessageBox.information(self, "Not Possible", "A tap/hold slot can't contain another slot.")
            return
        self._th_set(key, kc)

    def _th_options_changed(self) -> None:
        if self._syncing:
            return
        slot = self._th_current()
        slot.movement = self.th_rb_move.isChecked()
        slot.term_ms = self.th_term.value()
        self._th_refresh_list()
        self._show_taphold_state()
        self.tapHoldEdited.emit()

    def refresh_taphold_presets(self) -> None:
        """(Re)build the preset list: built-in presets, the demo set, then files the user
        added (My Presets, settings folder), all for this computer's system, and a way to
        import more."""
        combo, entries = self.th_preset, []
        combo.clear()

        def add(text: str, entry, tip: str = "") -> None:
            combo.addItem(text)
            entries.append(entry)
            if tip:
                combo.setItemData(combo.count() - 1, plain(tip), Qt.ItemDataRole.ToolTipRole)

        def separator() -> None:
            combo.insertSeparator(combo.count())
            entries.append(None)

        add("Start from a preset…", None)
        for (name, slot), tip in zip(TAPHOLD_PRESETS, TAPHOLD_PRESET_TIPS):
            add(name, ("slot", slot), tip)
        demo = macro_presets.demo_set()
        if demo is not None:
            separator()
            add("Fill the empty slots with the demo set", ("fill", demo.taphold),
                "Eight slots that show every feature; pairs with the Macros tab's demo set "
                "(one slot holds macro 0)")
        here = macro_presets.system_for_this_computer()
        for f in macro_presets.user_preset_files():
            presets = f.taphold.get(here, ())
            if not presets:
                continue
            separator()
            for p in presets:
                add(f"My Presets · {f.title}: {p.name}", ("slot", p.slot()), p.description)
            if len(presets) > 1:
                add(f"My Presets · {f.title}: fill the empty slots", ("fill", presets))
        separator()
        add("Import Presets… (file or GitHub)", ("import", None),
            "Opens the Import window: preview a presets file, then apply it or add it to My Presets")
        self._th_preset_entries = entries

    def _th_apply_preset(self, index: int) -> None:
        entry = self._th_preset_entries[index] if 0 <= index < len(self._th_preset_entries) else None
        self.th_preset.setCurrentIndex(0)
        if entry is None:
            return
        kind, payload = entry
        if kind == "import":
            self.importPresetsRequested.emit()
            return
        if kind == "fill":
            self.fill_empty_taphold_slots(payload)
            return
        self.cfg.taphold[max(0, self.th_list.currentRow())] = TapHoldSlot(**payload.to_dict())
        self._th_changed()

    def fill_empty_taphold_slots(self, presets=None) -> int:
        """Put presets (default: this computer's demo set) into the empty slots, in order."""
        if presets is None:
            demo = macro_presets.demo_set()
            presets = demo.taphold if demo else ()
        queue = list(presets)
        placed = 0
        for i, slot in enumerate(self.cfg.taphold):
            if not queue:
                break
            if slot.empty:
                self.cfg.taphold[i] = queue.pop(0).slot()
                placed += 1
        msg = f"Placed {placed} tap/hold presets in empty slots. Click Save Slots to use them."
        if queue:
            msg += f" {len(queue)} did not fit (no empty slot left)."
        self.statusMessage.emit(msg)
        if placed:
            self._th_changed()
        return placed

    def _th_clear_slot(self) -> None:
        self.cfg.taphold[max(0, self.th_list.currentRow())] = TapHoldSlot()
        self._th_changed()

    def _load_extras_into_ui(self, e) -> None:
        self.sld_straighten.setValue(e.straighten_pct)
        self.chk_ds_end_on_key.setChecked(e.end_on_keypress)
        self.chk_ds_wiggle.setChecked(e.wiggle_toggle)
        self.cmb_ds_caps.setCurrentIndex(e.caps_trigger)
        self.cmb_ds_num.setCurrentIndex(e.num_trigger)
        self.cmb_ds_scroll.setCurrentIndex(e.scroll_trigger)
        for cmb, layer in ((self.cmb_ds_layer_a, e.layer_a), (self.cmb_ds_layer_b, e.layer_b)):
            idx = cmb.findData(layer)
            cmb.setCurrentIndex(idx if idx >= 0 else 0)
        for edt, kc in zip(self._dragact_edits, e.drag_action_keys):
            edt.setText(format_keycode(kc))
        self.spn_dragact_step.setValue(e.drag_action_step)
        self.spn_mode_idle.setValue(e.mode_idle_s)
        if self._has_long:
            self.chk_long.setChecked(self.cfg.long.on)
            self.spn_long.setValue(self.cfg.long.limit)
        self._show_long()
        if self._has_more:
            m = self.cfg.more
            for edt, kc in zip(self._dragact2_edits, m.dragact2_keys):
                edt.setText(format_keycode(kc))
            self.spn_dragact2_step.setValue(m.dragact2_step)
            self.spn_dragact_pause.setValue(m.dragact_pause_ms)
            self.spn_dragact2_pause.setValue(m.dragact2_pause_ms)
            for i, chk in self._gest_layer_chks.items():
                chk.setChecked(i in m.gesture_layers)
        idx = self.cmb_ts_mods.findData(e.taskswitch_mods)
        if idx < 0:
            self.cmb_ts_mods.addItem(f"Custom mods 0x{e.taskswitch_mods:02X}", e.taskswitch_mods)
            idx = self.cmb_ts_mods.count() - 1
        self.cmb_ts_mods.setCurrentIndex(idx)
        self.edt_ts_key.setText(format_keycode(e.taskswitch_key))
        self.spn_ts_hold.setValue(e.taskswitch_hold_ms)

    def _collect_extras_from_ui(self) -> None:
        e = self.cfg.extras
        e.straighten_pct = self.sld_straighten.value()
        e.end_on_keypress = self.chk_ds_end_on_key.isChecked()
        e.wiggle_toggle = self.chk_ds_wiggle.isChecked()
        e.caps_trigger = self.cmb_ds_caps.currentIndex()
        e.num_trigger = self.cmb_ds_num.currentIndex()
        e.scroll_trigger = self.cmb_ds_scroll.currentIndex()
        e.layer_a = int(self.cmb_ds_layer_a.currentData())
        e.layer_b = int(self.cmb_ds_layer_b.currentData())
        e.drag_action_keys = self._keys_from(self._dragact_edits, e.drag_action_keys)
        e.drag_action_step = self.spn_dragact_step.value()
        if self.telemetry is not None and self.telemetry.has_modes:  # else keep the value
            e.mode_idle_s = self.spn_mode_idle.value()
        if self._has_more:  # else keep the values
            m = self.cfg.more
            m.dragact2_keys = self._keys_from(self._dragact2_edits, m.dragact2_keys)
            m.dragact2_step = self.spn_dragact2_step.value()
            m.dragact_pause_ms = round(self.spn_dragact_pause.value(), -1)  # stored in steps of 10
            m.dragact2_pause_ms = round(self.spn_dragact2_pause.value(), -1)
            m.gesture_layers = self._checked_gesture_layers()
        e.taskswitch_mods = int(self.cmb_ts_mods.currentData())
        try:
            e.taskswitch_key = (parse_keycode(self.edt_ts_key.text()) & 0xFF) or 0x002B
        except ValueError:
            pass
        e.taskswitch_hold_ms = self.spn_ts_hold.value()

    @staticmethod
    def _keys_from(edits: List[QLineEdit], old: List[int]) -> List[int]:
        keys = list(old)
        for i, edt in enumerate(edits):
            try:
                keys[i] = parse_keycode(edt.text())
            except ValueError:
                pass  # keep the previous value for an unparsable entry
        return keys

    # ------------------------------------------------------------------
    # Binding & Live Sync
    # ------------------------------------------------------------------

    def attach_client(
        self,
        client: Optional[CustomChannelClient],
        is_supported: bool,
        is_offline: bool,
        uf2_name: str = "",
        model_id: str = "",
        serial: Optional[str] = None,
    ) -> bool:
        """Probe custom firmware channel 0x50 and populate UI. Returns True if supported.

        is_supported: the selected model has a KDE custom firmware (DeviceModel.supports_custom_fw).
        serial: the trackball's, "" if it has none; None: a preview, so nothing was ever flashed to it.
        """
        self.client = None
        self.telemetry = None
        self._own_seen = None
        self._has_leds = False
        self._sections_on = {key: True for key in self.sections}  # stock firmware reports none
        self._per_layer = False
        self.chk_hw_lefty.hide()
        self._set_running_text(None)
        self._installed = firmware_log.Installed(firmware_log.UNKNOWN)
        self._show_flashed()
        self._fw_model_id, self._fw_serial = model_id if is_supported else "", serial
        self.refresh_firmware_list()
        self.btn_fw_info.setVisible(is_supported)
        self.lbl_led_update.hide()
        if not is_supported:
            self.fw_banner.setText("No Kloopy firmware exists for this model; its settings are unavailable.")
            self._set_controls_enabled(False)
            self.btn_bootloader.setEnabled(False)
            self.btn_backup.setEnabled(False)
            return False

        self.btn_bootloader.setEnabled(not is_offline)
        self.btn_backup.setEnabled(not is_offline and client is not None)
        telemetry = client.probe_telemetry(strict=True) if client is not None else None
        if client is not None and serial is not None:
            self._installed = firmware_log.installed(model_id, serial, telemetry)
            self._show_flashed()
            self.refresh_firmware_list()
        if telemetry is None:
            if client is None:
                self.fw_banner.setText("No trackball is connected.")
            else:
                self.fw_banner.setText("Firmware that isn't Kloopy's, for example Ploopy's original")
                self._set_running_text("Buttons and layers work. Choosing gestures, scrolling and the settings kept "
                                       "on the trackball need Kloopy's firmware.")
            self._set_controls_enabled(False)
            return False

        self.client = client
        self.telemetry = telemetry
        self.chk_hw_lefty.setVisible(model_id in MODELS_BY_ID and can_mirror(MODELS_BY_ID[model_id]))
        self._has_leds = telemetry.has(CAP_LEDS)
        self._apply_capabilities(telemetry)
        self.cfg = client.read_all()
        self.fw_banner.setText("Kloopy's firmware" + (" (offline preview)" if is_offline else ""))
        self.btn_fw_info.hide()
        if not is_offline or telemetry.recipe_id:
            self._show_running_firmware(model_id, telemetry)
        self._set_controls_enabled(True)
        self.load_config_into_ui(self.cfg)
        self.mark_saved()
        return True

    def _show_running_firmware(self, model_id: str, tel: LiveTelemetry) -> None:
        from . import firmware_builder

        self._set_running_text(running_firmware_text(model_id, tel.recipe_id, tel.build_date, tel.build_time))
        self.refresh_firmware_list()
        details = [f"Protocol v{tel.protocol_version}"]
        if tel.build_flags is not None:
            details.append(firmware_builder.describe_build_flags(tel.build_flags, tel.build_layer_count or 0))
        if tel.recipe_id:
            details.append(f"recipe {tel.recipe_id:08x}")
        details.append({"jump": "bootloader: at once", "confirm": "bootloader: after a 2 s hold on the trackball",
                        "off": "bootloader: only by hand"}[tel.boot_mode])
        self.lbl_fw_details.setText(" · ".join(details))
        self.lbl_fw_details.setVisible(self._expert)

    def _show_flashed(self) -> None:
        text, tip = flashed_text(self._installed, self._expert)
        self.lbl_flashed.setText(text)
        self.lbl_flashed.setToolTip(plain(tip) if tip else "")
        self.lbl_flashed.setVisible(bool(text))

    def _set_running_text(self, text: Optional[str]) -> None:
        """The line under the firmware's name; hidden when there is nothing to say."""
        self.lbl_running.setText(text or "")
        self.lbl_running.setVisible(bool(text))
        self.lbl_fw_details.setText("")
        self.lbl_fw_details.hide()

    # ---- what is stored on the trackball (saving.py decides when) ----
    def ui_snapshot(self) -> Dict:
        """The settings as shown, part by part."""
        return copy.deepcopy(self.collect_config_from_ui().to_dict())

    def mark_saved(self, part: Optional[str] = None) -> None:
        """What is on the trackball now: everything, or one part ("wheels", "leds") after a
        partial save."""
        if self.client is None:
            self._saved_snapshot = None
            self.undo_base = None
        elif part is None or self._saved_snapshot is None:
            self._saved_snapshot = self.ui_snapshot()
            self.undo_base = copy.deepcopy(self._saved_snapshot)
        else:
            self._saved_snapshot[part] = self.ui_snapshot()[part]
            self.undo_base[part] = copy.deepcopy(self._saved_snapshot[part])
        self._show_taphold_state()

    def saved_part(self, part: str):
        return copy.deepcopy(self._saved_snapshot[part])

    def saved_snapshot(self) -> Dict:
        """What is stored on the trackball, as far as known here, part by part."""
        return copy.deepcopy(self._saved_snapshot)

    def dirty_parts(self) -> List[str]:
        """The parts that differ from the trackball."""
        if self.client is None or self._saved_snapshot is None:
            return []
        now = self.ui_snapshot()
        return [p for p in now if now[p] != self._saved_snapshot.get(p)]

    @property
    def _has_more(self) -> bool:
        """The firmware has the bigger settings memory (build option, experimental)."""
        return bool(getattr(getattr(self, "client", None), "has_more", False))

    def is_dirty(self) -> bool:
        return bool(self.dirty_parts())

    def _commit(self, parts: List[str]) -> None:
        """Store `parts`, already written to the trackball. A commit stores all its current
        settings, also LED changes only shown so far: those step aside for it."""
        saved = (self._saved_snapshot or {}).get("leds")
        live = self.collect_config_from_ui().leds
        aside = saved is not None and "leds" not in parts and live.to_dict() != saved
        if aside:
            self.client.write_leds(LedSettings.from_dict(saved))
        try:
            self.client.commit_eeprom()
        finally:
            if aside:
                self.client.write_leds(live)
        for part in parts:
            self.mark_saved(part)
        self._own_seen = None  # what we wrote is no change made on the trackball

    def commit_wheels(self) -> None:
        """Store wheel settings already written to the trackball."""
        self._commit(["wheels"])

    def refresh_own_changes(self) -> bool:
        """Show what was changed with the trackball's own buttons since the last look. True: something was.
        Not while something here waits to be saved: store() puts both together."""
        if self.client is None or self._saved_snapshot is None or self.dirty_parts():
            return False
        client, now = self.client, CustomFwConfig()
        now.wheels, now.leds, now.hardware = client.read_wheels(), client.read_leds(), client.read_hardware()
        if client.has_extras:
            now.extras, now.hardware.sensor_angle_deg = client.read_extras()
        got = now.to_dict()
        theirs = {p: got[p] for p in ("wheels", "leds", "hardware", "extras")}
        before, self._own_seen = self._own_seen, theirs
        if before == theirs:
            return False
        shown = self.ui_snapshot()
        self.load_config_into_ui(CustomFwConfig.from_dict({**self.ui_snapshot(), **theirs}))
        self.mark_saved()
        if self.ui_snapshot() == shown:
            return False
        self.configEdited.emit()
        return True

    def _take_over_own_changes(self, parts: List[str]) -> None:
        """The trackball's buttons change settings too (DPI step, drag scroll on and off, brightness):
        show those in these parts, which are about to be written, unless they were changed here as well."""
        if self._saved_snapshot is None:
            return
        client, now = self.client, CustomFwConfig()
        if "wheels" in parts:
            now.wheels = client.read_wheels()
        if "gestures" in parts:
            now.gestures = client.read_gestures()
        if "leds" in parts:
            now.leds = client.read_leds()
        if "hardware" in parts or "extras" in parts:
            now.hardware = client.read_hardware()
            if client.has_extras:
                now.extras, now.hardware.sensor_angle_deg = client.read_extras()
        theirs, mine = now.to_dict(), self.ui_snapshot()
        merged = {p: overlay(self._saved_snapshot[p], mine[p], theirs[p]) for p in parts if p in OWN_CHANGES}
        if any(merged[p] != mine[p] for p in merged):
            self.load_config_into_ui(CustomFwConfig.from_dict({**mine, **merged}))

    def store(self, parts: List[str]) -> None:
        """Write and store only these parts as shown; the others stay as they are."""
        if self.client is None or not parts:
            return
        parts = list(parts)
        self._take_over_own_changes(parts)
        cfg, client = self.collect_config_from_ui(), self.client
        if "wheels" in parts:
            client.write_wheels(cfg.wheels)
        if "gestures" in parts:
            client.write_gestures(cfg.gestures)
        if "leds" in parts:
            client.write_leds(cfg.leds)
        if "hardware" in parts:
            client.write_hardware(cfg.hardware)
        if client.has_extras and ("hardware" in parts or "extras" in parts):
            # carries the full-range angle that the hardware value clamps
            client.write_extras(cfg.extras, cfg.hardware.sensor_angle_deg)
        if "more" in parts and client.has_more:
            client.write_more(cfg.more)
        if "long" in parts and client.has_long:
            client.write_long(cfg.long)
        if "taphold" in parts and client.has_taphold:
            for i, slot in enumerate(cfg.taphold[:TAPHOLD_SLOTS]):
                client.write_taphold(i, slot)
        self._commit(parts)

    def show_config(self, cfg: CustomFwConfig) -> None:
        """Show `cfg` here, and its LEDs on the ring; nothing is stored."""
        self.load_config_into_ui(cfg)
        if self._has_leds:
            try:
                self.client.write_leds(self.cfg.leds)
            except Exception:
                pass  # unplugged: it starts with the saved settings anyway
        self.configEdited.emit()

    def discard_changes(self, parts: Optional[List[str]] = None) -> None:
        """Back to what is stored: everything, or only these parts."""
        if self.client is None or self._saved_snapshot is None:
            return
        parts = [p for p in self.dirty_parts() if parts is None or p in parts]
        if not parts:
            return
        old = {p: self.saved_part(p) for p in parts}
        self.show_config(CustomFwConfig.from_dict({**self.ui_snapshot(), **old}))
        for p in parts:
            self.undo_base[p] = copy.deepcopy(old[p])
        self._show_taphold_state()

    def _show_taphold_state(self) -> None:
        dirty = "taphold" in self.dirty_parts()
        self.btn_th_done.setEnabled(dirty)
        self.btn_th_done.setStyleSheet(MAIN_STYLE if dirty else "")
        self.btn_th_cancel.setEnabled(dirty)

    def _on_pulse_style_changed(self, *_args) -> None:
        on = (self.cmb_led_pulse.currentData() or "off") != "off"
        for chk in self._pulse_checks:
            chk.setEnabled(on)
        self._update_led_deps()

    def _update_led_deps(self, *_args) -> None:
        """Two switches do nothing without another one (pk_refresh_leds, pk_trigger_blink)."""
        if not hasattr(self, "cmb_led_pulse"):
            return
        pulse = (self.cmb_led_pulse.currentData() or "off") != "off"
        own = any(c.currentData() in ("breathe", "laser", "rainbow") for c in getattr(self, "_layer_fx_cmbs", ()))
        self.cmb_pulse_speed.setEnabled(pulse or own)
        self.chk_pulse_drag.setEnabled(pulse and self.chk_led_drag.isChecked())
        self.chk_pulse_drag.setToolTip("" if self.chk_led_drag.isChecked() else
                                       "Needs the ring's own colour while scrolling.")
        if hasattr(self, "dir_box"):
            follows = any(c.currentData() == "motion" for c in self._layer_fx_cmbs)
            self.dir_box.setVisible(follows and getattr(self, "_dirs_ok", True))
        self.chk_gest_blink.setEnabled(self.chk_led_blink.isChecked())
        self.chk_gest_blink.setToolTip("" if self.chk_led_blink.isChecked() else
                                       "Needs “Blink to confirm a change” on the LED ring page.")

    def _apply_led_theme(self, _index: int) -> None:
        """Through the controls, like edits by hand: saved and undone the same way."""
        fields = next((f for n, _w, f in LED_THEMES if n == self.cmb_led_theme.currentData()), None)
        self.cmb_led_theme.setCurrentIndex(0)
        if fields is None:
            return
        for chk, key in ((self.chk_led_enabled, "enabled"), (self.chk_led_fade, "fade"),
                         (self.chk_led_drag, "show_drag_scroll_color"), (self.chk_led_blink, "blink_on_change"),
                         (self.chk_led_sniper, "sniper_color"), (self.chk_led_caps, "caps_color"),
                         (self.chk_pulse_drag, "pulse_drag_scroll"), (self.chk_pulse_gesture, "pulse_gesture"),
                         (self.chk_pulse_layers, "pulse_layers"), (self.chk_pulse_sniper, "pulse_sniper"),
                         (self.chk_led_dim, "idle_dim")):
            chk.setChecked(fields[key])
        self.spn_led_idle.setValue(fields["idle_timeout_sec"])
        for cmb, value in [(self.cmb_led_pulse, fields["pulse_style"]), (self.cmb_pulse_speed, fields["pulse_speed"]),
                           *zip(self._layer_fx_cmbs, fields["layer_fx"])]:
            cmb.setCurrentIndex(cmb.findData(value))

    def _set_every_layer_fx(self, _index: int) -> None:
        fx = self.cmb_fx_all.currentData()
        if fx is not None:
            for cmb in self._layer_fx_cmbs:
                cmb.setCurrentIndex(cmb.findData(fx))
        self.cmb_fx_all.setCurrentIndex(0)

    def _show_led_idle(self, *_args) -> None:
        """Basic mode's list, plus the value in use if it isn't one of the usual ones."""
        now = self.spn_led_idle.value()
        items = {0: "Never", 60: "After 1 minute", 300: "After 5 minutes",
                 600: "After 10 minutes", 1800: "After 30 minutes"}
        items.setdefault(now, f"After {now} seconds")
        self.cmb_led_idle.clear()
        for sec, label in sorted(items.items()):
            self.cmb_led_idle.addItem(label, sec)
        self.chk_led_dim.setEnabled(now > 0)
        self.cmb_led_idle.setCurrentIndex(self.cmb_led_idle.findData(now))

    def _apply_capabilities(self, telemetry: LiveTelemetry) -> None:
        """Show only the settings the firmware reports (protocol v2 feature flags)."""
        self._per_layer = telemetry.has_layer_gestures
        self._sections_on = {key: telemetry.has(cap) for key, cap in (
            ("wheels", CAP_WHEELS), ("gestures", CAP_GESTURES), ("leds", CAP_LEDS), ("hardware", CAP_HARDWARE),
            ("extras", CAP_EXTRAS), ("taphold", CAP_TAPHOLD))}
        self.set_expert(self._expert)
        per_layer = telemetry.has_layer_gestures
        self._per_layer = per_layer
        self.lbl_gest_layer.setVisible(per_layer)
        # the compass shows the current layer's cells (set_layer_gestures); clicking a
        # direction selects that cell for the Assign pane. The global table isn't used.
        self._btn_kde_gest.setEnabled(not per_layer)
        self._refresh_compass()
        # v1 firmware stores the angle as int8 and the UI historically offered ±60°
        limit = 180 if telemetry.has(CAP_EXTRAS) else 60
        self.spn_sensor_angle.setRange(-limit, limit)
        for sp in self._dpi_spins:
            sp.setRange(telemetry.dpi_min, telemetry.dpi_max)
        # v2 firmware scales below the sensor minimum in software, so sniper can always go to 100
        sniper_min = 100 if telemetry.protocol_version >= 2 else telemetry.dpi_min
        self.spn_sniper_dpi.setRange(sniper_min, min(4000, telemetry.dpi_max))

    def _set_controls_enabled(self, enabled: bool) -> None:
        # Disable only the settings: the pages and their scroll areas stay usable, so the
        # settings can be browsed on stock firmware too.
        for section in self.sections.values():
            section.setEnabled(enabled)
        self.btn_reset_custom.setEnabled(enabled)

    def set_model(self, model) -> None:
        """The parts this trackball has. On stock firmware nothing reports them."""
        self._model_wheels, self._model_leds = model.has_wheels, model.has_leds

    def section_on(self, key: str) -> bool:
        """Whether this trackball has these settings."""
        return self._sections_on[key] and {"wheels": self._model_wheels, "leds": self._model_leds}.get(key, True)

    def set_expert(self, on: bool) -> None:
        """Basic mode hides the finer settings; their values stay as they are."""
        self._expert = on
        self.firmware_card.set_expert(on)
        self.backup_card.setVisible(on and not platform_support.IS_WINDOWS)  # see backup_dialog.available
        self.btn_bootloader.setVisible(on)
        self.btn_reset_custom.setVisible(on)
        self.lbl_fw_details.setVisible(on and bool(self.lbl_fw_details.text()))
        self._show_flashed()
        for key in ("wheels", "hardware", "extras"):  # basic mode: basic_ui.BasicPointerPage
            self.sections[key].setVisible(self.section_on(key) and on)
        tel = self.telemetry
        self._btn_kde_gest.setVisible(not self._per_layer)
        self.gest_tiles.setVisible(not on)  # expert mode has the full list there
        if on:
            self._gest_left.addWidget(self.gest_options)
        else:
            self._gest_side.insertWidget(self._gest_side.count() - 1, self.gest_options)
        self.lbl_gest_title.setVisible(not on)
        self.lbl_gest_how.setText("Hold the gesture button and flick the ball. " + (
            "Each layer has its own gestures. " if self._per_layer else "")
            + "Drag an action onto a direction, or click the direction and then the action.")
        self.chk_guide.setVisible(tel is not None and tel.has_events)
        self.gest_layers_box.setVisible(on and self._has_more)
        self.dragact2_box.setVisible(self._has_more)
        set_row_visible(self.spn_dragact_pause, self._has_more)
        set_row_visible(self.spn_mode_idle, tel is not None and tel.has_modes)
        self._show_long()
        for w in (self.chk_gest_4way, self.spn_gest_thresh):
            set_row_visible(w, on)
        step = tel is not None and tel.has_layer_step
        set_row_visible(self.spn_gest_off, step)
        self.gest_tiles.set_layer_step(step)
        # the LED page is the same in both modes, apart from numbers and a few words
        set_row_visible(self.chk_gest_blink, self._model_leds)
        set_row_visible(self.chk_led_fade, tel is None or tel.has_led_fade)
        set_row_visible(self.pulse_box, tel is None or tel.has_led_pulse)
        ext = tel is None or tel.has_led_ext
        for w in (self.chk_led_sniper, self.chk_led_caps):
            set_row_visible(w, ext)
        for w in (self.chk_led_dim, self.btn_col_sniper, self.btn_col_caps):
            w.setVisible(ext)
        self.cmb_pulse_speed.setVisible(ext)
        self._layer_fx_ok = tel is None or tel.has_layer_fx
        self._dirs_ok = tel is None or tel.has_dirs
        self.fx_all_box.setVisible(self._layer_fx_ok)
        set_row_visible(self.cmb_led_theme, self._layer_fx_ok)
        self.lbl_led_update.setVisible(not self._dirs_ok and self._has_leds)
        self._update_led_deps()
        self.spn_led_bright.setVisible(on)
        self.spn_led_idle.setVisible(on)
        self.cmb_led_idle.setVisible(not on)
        scroll = "drag scroll is on" if on else "you scroll with the ball"
        self.chk_led_drag.setText(f"Own colour while {scroll}")
        self.chk_pulse_drag.setText("Drag scroll" if on else "Scrolling")
        self._refresh_swatch_titles()

    def set_layer_titles(self, titles: List[str], hidden: Set[int]) -> None:
        """The colours by the layers' names; in basic mode only for the layers in use."""
        if (titles, hidden) != (self._layer_titles, self._hidden_layers):
            self._layer_titles, self._hidden_layers = list(titles), set(hidden)
            self._refresh_swatch_titles()

    def _refresh_swatch_titles(self) -> None:
        for i, btn in enumerate(self._layer_color_btns):
            self._style_swatch(btn, self._swatch_title(i), self.cfg.leds.layer_hs[i])
            btn.setVisible(self._expert or i not in self._hidden_layers)
            self._layer_fx_cmbs[i].setVisible(not btn.isHidden() and getattr(self, "_layer_fx_ok", True))
            self._layer_fx_cmbs[i].setAccessibleName(f"Effect of {self._swatch_title(i)}")
        shown = [i for i, b in enumerate(self._layer_color_btns) if not b.isHidden()]
        for n, i in enumerate(shown):  # no gaps for the layers left out
            self._color_grid.addWidget(self._layer_color_btns[i], 2 * (n // 4), n % 4)
            self._color_grid.addWidget(self._layer_fx_cmbs[i], 2 * (n // 4) + 1, n % 4)
        self._style_state_swatches()

    def _swatch_title(self, i: int) -> str:
        """The layer's name, in expert mode with its number, like its tab."""
        if i >= len(self._layer_titles):
            return f"Layer {i}"
        name = self._layer_titles[i]
        if self._expert and name != f"Layer {i}":
            name = f"L{i}: {name}"
        if len(name) > 22:  # a long one would widen the page
            name = name[:21].rstrip() + "…"
        return name.replace("&", "&&")

    def sync_selected_layer(self, layer: int) -> None:
        if 0 <= layer < 8:
            self._current_layer = layer
            self.wheel_layer_combo.setCurrentIndex(layer)

    def load_config_into_ui(self, cfg: CustomFwConfig) -> None:
        self._syncing = True
        try:
            if not self._has_more:
                cfg.more = None  # no place for them on the trackball
            elif cfg.more is None:  # a file that says nothing about them
                cfg.more = copy.deepcopy(self.cfg.more) or MoreSettings()
            if not getattr(getattr(self, "client", None), "has_long", False):
                cfg.long = None
            elif cfg.long is None:
                cfg.long = copy.deepcopy(self.cfg.long) or LongFlicks()
            cfg.keep_unsaid(self.cfg)
            self.cfg = cfg
            # Wheels global
            w = cfg.wheels
            self.spn_vert_div.setValue(w.vert_speed_div)
            self.spn_horiz_div.setValue(w.horiz_speed_div)
            self.spn_key_tick.setValue(w.keycode_tick_size)
            self.spn_vol_tick.setValue(w.volume_tick_size)
            self.spn_deadzone.setValue(w.deadzone)
            self.cmb_hires.setCurrentIndex(w.hires_mode)
            self.chk_inv_left.setChecked(w.invert_left)
            self.chk_inv_right.setChecked(w.invert_right)
            self.chk_suppress_press.setChecked(w.suppress_while_pressed)
            self._populate_wheel_layer_fields(self.wheel_layer_combo.currentIndex())

            # Gestures
            g = cfg.gestures
            self.chk_gest_enabled.setChecked(g.enabled)
            self.chk_gest_4way.setChecked(g.four_way_only)
            self.chk_gest_blink.setChecked(g.blink_on_trigger)
            self.spn_gest_thresh.setValue(g.threshold)
            self.spn_gest_off.setValue(g.auto_off_s)
            self._refresh_compass()

            # LEDs
            l = cfg.leds
            self.chk_led_enabled.setChecked(l.enabled)
            self.spn_led_bright.setValue(l.brightness)
            self.chk_led_drag.setChecked(l.show_drag_scroll_color)
            self.chk_led_blink.setChecked(l.blink_on_change)
            self.chk_led_fade.setChecked(l.fade)
            idx = self.cmb_led_pulse.findData(l.pulse_style)
            self.cmb_led_pulse.setCurrentIndex(max(0, idx))
            self.chk_pulse_drag.setChecked(l.pulse_drag_scroll)
            self.chk_pulse_gesture.setChecked(l.pulse_gesture)
            self.chk_pulse_layers.setChecked(l.pulse_layers)
            self.chk_pulse_sniper.setChecked(l.pulse_sniper)
            self.spn_led_idle.setValue(l.idle_timeout_sec)
            self.chk_led_dim.setChecked(l.idle_dim)
            self.chk_led_sniper.setChecked(l.sniper_color)
            self.chk_led_caps.setChecked(l.caps_color)
            self.cmb_pulse_speed.setCurrentIndex(max(0, self.cmb_pulse_speed.findData(l.pulse_speed)))
            for cmb, fx in zip(self._layer_fx_cmbs, l.layer_fx):
                cmb.setCurrentIndex(max(0, cmb.findData(fx)))
            for cmb, name in zip(self._dir_cmbs, l.dir_colors):
                cmb.setCurrentIndex(max(0, cmb.findData(name)))
            self._refresh_color_swatches()

            # Hardware
            hw = cfg.hardware
            for i, sp in enumerate(self._dpi_spins):
                sp.setValue(hw.dpi_presets[i])
            self.cmb_active_dpi.setCurrentIndex(hw.active_dpi_index)
            self.spn_sniper_dpi.setValue(hw.sniper_dpi)
            self.spn_sensor_angle.setValue(hw.sensor_angle_deg)
            self.chk_hw_lefty.setChecked(hw.left_handed or hw.mirrored)
            self.cmb_drag_mode.setCurrentIndex(1 if hw.drag_scroll_toggle else 0)
            self.spn_drag_v.setValue(hw.drag_scroll_div_v)
            self.spn_drag_h.setValue(hw.drag_scroll_div_h)
            self.chk_drag_inv_v.setChecked(hw.drag_scroll_invert_v)
            self.chk_drag_inv_h.setChecked(hw.drag_scroll_invert_h)
            self.chk_drag_v_only.setChecked(hw.drag_scroll_vertical_only)
            self.chk_accel_en.setChecked(hw.accel_enabled)
            self.spn_acc_takeoff.setValue(hw.accel_takeoff)
            self.spn_acc_growth.setValue(hw.accel_growth)
            self.spn_acc_offset.setValue(hw.accel_offset)
            self.spn_acc_limit.setValue(hw.accel_limit)

            self._load_extras_into_ui(cfg.extras)
        finally:
            self._syncing = False
        self._th_refresh_list()
        self._th_slot_selected(max(0, self.th_list.currentRow()))
        self.tapHoldEdited.emit()

    def collect_config_from_ui(self) -> CustomFwConfig:
        self._save_current_wheel_layer_fields()
        self.cfg.wheels.vert_speed_div = self.spn_vert_div.value()
        self.cfg.wheels.horiz_speed_div = self.spn_horiz_div.value()
        self.cfg.wheels.keycode_tick_size = self.spn_key_tick.value()
        self.cfg.wheels.volume_tick_size = self.spn_vol_tick.value()
        self.cfg.wheels.deadzone = self.spn_deadzone.value()
        self.cfg.wheels.hires_mode = self.cmb_hires.currentIndex()
        self.cfg.wheels.invert_left = self.chk_inv_left.isChecked()
        self.cfg.wheels.invert_right = self.chk_inv_right.isChecked()
        self.cfg.wheels.suppress_while_pressed = self.chk_suppress_press.isChecked()

        self.cfg.gestures.enabled = self.chk_gest_enabled.isChecked()
        self.cfg.gestures.four_way_only = self.chk_gest_4way.isChecked()
        self.cfg.gestures.blink_on_trigger = self.chk_gest_blink.isChecked()
        self.cfg.gestures.threshold = self.spn_gest_thresh.value()
        if self.telemetry is not None and self.telemetry.has_layer_step:  # else keep the value
            self.cfg.gestures.auto_off_s = self.spn_gest_off.value()

        self.cfg.leds.enabled = self.chk_led_enabled.isChecked()
        self.cfg.leds.brightness = self.spn_led_bright.value()
        self.cfg.leds.show_drag_scroll_color = self.chk_led_drag.isChecked()
        self.cfg.leds.blink_on_change = self.chk_led_blink.isChecked()
        tel = self.telemetry
        if tel is not None and tel.has_led_fade:  # else keep its bit
            self.cfg.leds.fade = self.chk_led_fade.isChecked()
        if tel is not None and tel.has_led_pulse:  # else keep its value
            self.cfg.leds.pulse_style = self.cmb_led_pulse.currentData() or "off"
            self.cfg.leds.pulse_drag_scroll = self.chk_pulse_drag.isChecked()
            self.cfg.leds.pulse_gesture = self.chk_pulse_gesture.isChecked()
            self.cfg.leds.pulse_layers = self.chk_pulse_layers.isChecked()
            self.cfg.leds.pulse_sniper = self.chk_pulse_sniper.isChecked()
        self.cfg.leds.idle_timeout_sec = -(-self.spn_led_idle.value() // 10) * 10  # as it is stored
        if tel is not None and tel.has_led_ext:  # else keep the values
            self.cfg.leds.idle_dim = self.chk_led_dim.isChecked()
            self.cfg.leds.sniper_color = self.chk_led_sniper.isChecked()
            self.cfg.leds.caps_color = self.chk_led_caps.isChecked()
            self.cfg.leds.pulse_speed = self.cmb_pulse_speed.currentData() or "normal"
        if tel is not None and tel.has_layer_fx:
            self.cfg.leds.layer_fx = [c.currentData() or "auto" for c in self._layer_fx_cmbs]
        if tel is not None and tel.has_dirs:
            self.cfg.leds.dir_colors = [c.currentData() or "layer" for c in self._dir_cmbs]

        hw = self.cfg.hardware
        hw.dpi_presets = [sp.value() for sp in self._dpi_spins]
        hw.active_dpi_index = self.cmb_active_dpi.currentIndex()
        hw.sniper_dpi = self.spn_sniper_dpi.value()
        hw.sensor_angle_deg = self.spn_sensor_angle.value()
        hw.drag_scroll_toggle = self.cmb_drag_mode.currentIndex() == 1
        hw.drag_scroll_div_v = self.spn_drag_v.value()
        hw.drag_scroll_div_h = self.spn_drag_h.value()
        hw.drag_scroll_invert_v = self.chk_drag_inv_v.isChecked()
        hw.drag_scroll_invert_h = self.chk_drag_inv_h.isChecked()
        hw.drag_scroll_vertical_only = self.chk_drag_v_only.isChecked()
        hw.accel_enabled = self.chk_accel_en.isChecked()
        hw.accel_takeoff = self.spn_acc_takeoff.value()
        hw.accel_growth = self.spn_acc_growth.value()
        hw.accel_offset = self.spn_acc_offset.value()
        hw.accel_limit = self.spn_acc_limit.value()

        self._collect_extras_from_ui()
        return self.cfg

    # ---- Wheel Layer Helpers ----

    def _populate_wheel_layer_fields(self, idx: int) -> None:
        if not (0 <= idx < 8):
            return
        was = self._syncing
        self._syncing = True
        try:
            wl = self.cfg.wheels.layers[idx]
            self.cmb_left_wheel_mode.setCurrentIndex(wl.left_mode)
            self.edt_left_cw.setText(format_keycode(wl.left_cw))
            self.edt_left_ccw.setText(format_keycode(wl.left_ccw))
            self.cmb_right_wheel_mode.setCurrentIndex(wl.right_mode)
            self.edt_right_cw.setText(format_keycode(wl.right_cw))
            self.edt_right_ccw.setText(format_keycode(wl.right_ccw))
            self._update_wheel_custom_key_enables()
        finally:
            self._syncing = was

    def _update_wheel_custom_key_enables(self) -> None:
        l_custom = self.cmb_left_wheel_mode.currentData() == WHEEL_MODE_CUSTOM_KEYS
        r_custom = self.cmb_right_wheel_mode.currentData() == WHEEL_MODE_CUSTOM_KEYS
        self.edt_left_cw.parentWidget().setEnabled(l_custom)
        self.edt_left_ccw.parentWidget().setEnabled(l_custom)
        self.edt_right_cw.parentWidget().setEnabled(r_custom)
        self.edt_right_ccw.parentWidget().setEnabled(r_custom)

    def _save_current_wheel_layer_fields(self, tell: bool = False) -> None:
        idx = self.wheel_layer_combo.currentIndex()
        if not (0 <= idx < 8):
            return
        wl = self.cfg.wheels.layers[idx]
        wl.left_mode = int(self.cmb_left_wheel_mode.currentData() or 0)
        wl.right_mode = int(self.cmb_right_wheel_mode.currentData() or 0)
        for attr, edt in (
            ("left_cw", self.edt_left_cw),
            ("left_ccw", self.edt_left_ccw),
            ("right_cw", self.edt_right_cw),
            ("right_ccw", self.edt_right_ccw),
        ):
            self.take_wheel_key(wl, attr, edt.text(), tell)

    def take_wheel_key(self, wl, attr: str, text: str, tell: bool = False) -> None:
        """A typed keycode for a wheel; what can't be read or doesn't work there changes nothing."""
        try:
            code = parse_keycode(text)
        except ValueError:
            return
        tel = self.telemetry
        problem = wheel_turn_problem(code, tel is not None and tel.has_layer_step)
        if problem is None:
            setattr(wl, attr, code)
        elif tell and code != getattr(wl, attr):
            QMessageBox.information(self, "Not Possible",
                                    f"{describe_keycode(code)} doesn't work when a wheel turns: {problem}.")

    def _on_wheel_layer_switched(self, idx: int) -> None:
        if self._syncing:
            return
        self._populate_wheel_layer_fields(idx)

    def _on_wheel_layer_edited(self) -> None:
        if self._syncing:
            return
        self._update_wheel_custom_key_enables()
        self._save_current_wheel_layer_fields(tell=True)
        self._populate_wheel_layer_fields(self.wheel_layer_combo.currentIndex())  # what was refused goes
        self.configEdited.emit()

    # ---- Gesture Helpers ----

    def set_layer_gestures(self, layer: int, codes: List[int], title: str,
                           names: Optional[Dict[int, str]] = None, trigger: str = "",
                           inherited: Optional[Dict[int, int]] = None) -> None:
        """inherited: direction → the layer a transparent one takes its action from.
        Per-layer firmware: the 8 gesture actions in effect on `layer` (transparent cells
        already resolved), shown in the compass instead of the unused global table."""
        self._layer_codes = list(codes[:8])
        self._layer_gesture_names = dict(names or {})
        self._gestures_below = dict(inherited or {})
        self.lbl_gest_layer.setText(f"<b>Gestures on layer {layer}</b>" + (f" · {html.escape(title)}" if title else "")
                                    + (f"<br>{html.escape(trigger)}." if trigger else ""))
        self._refresh_compass()

    def _compass_codes(self) -> List[int]:
        if self.shows_long:
            return self.cfg.long.keys[self._current_layer]
        if getattr(self, "_per_layer", False) and getattr(self, "_layer_codes", None):
            return self._layer_codes
        return self.cfg.gestures.keycodes

    def _refresh_compass(self) -> None:
        if self.shows_long:
            own = self._compass_codes()
            codes = [code or self._long_below(i) for i, code in enumerate(own)]
            for wheel in (self.compass, self.side_compass):
                wheel.set_state(codes, self.chk_gest_4way.isChecked(), self._selected_gesture_dir,
                                {i: "as short" for i, code in enumerate(codes) if not code},
                                [i for i, code in enumerate(own) if not code])
            self._show_gesture_choice()
            return
        for wheel in (self.compass, self.side_compass):
            wheel.set_state(self._compass_codes(), self.chk_gest_4way.isChecked(), self._selected_gesture_dir,
                            getattr(self, "_layer_gesture_names", {}) if getattr(self, "_per_layer", False) else {},
                            self._gestures_below if self._per_layer else ())

        self._show_gesture_choice()

    def _show_gesture_choice(self) -> None:
        """The selected direction above the tiles, and its action framed."""
        idx = self._selected_gesture_dir
        if self.chk_gest_4way.isChecked() and idx & 1:
            idx = self._selected_gesture_dir = 0  # as the wheel does
        code = self._compass_codes()[idx]
        if self.shows_long:
            self.lbl_gest_pick.setText(f"{GESTURE_DIRECTIONS[idx][2]}, long: "
                                       + (action_label(code)[0] if code else
                                          f"{action_label(self._long_below(idx))[0]} (from layer 0)" if self._long_below(idx)
                                          else "does the same as a short one"))
            self.gest_tiles.set_current(code, True)
            return
        names = getattr(self, "_layer_gesture_names", {}) if self._per_layer else {}
        self.lbl_gest_pick.setText(f"{GESTURE_DIRECTIONS[idx][2]}: {names.get(idx) or action_label(code)[0]}"
                                   + (f" (transparent: from layer {self._gestures_below[idx]})"
                                      if self._per_layer and idx in self._gestures_below else ""))
        self.gest_tiles.set_current(code, True)

    def set_gesture(self, idx: int, code: int) -> None:
        """Give a direction an action: from the tiles, the list or a drop on the wheel."""
        problem = gesture_tap_problem(code)
        if problem:
            self.statusMessage.emit(f"A gesture only taps its action: {describe_keycode(code)} won't work ({problem}).")
            return
        if self.shows_long:
            problem = wheel_turn_problem(code, True)  # sent the same way
            if problem:
                self.statusMessage.emit(f"{describe_keycode(code)} won't work for a long flick ({problem}).")
                return
            self._selected_gesture_dir = idx
            self.cfg.long.keys[self._current_layer][idx] = 0 if code == 0x0001 else code
            self._refresh_compass()
            self.configEdited.emit()
            return
        self._selected_gesture_dir = idx
        if self._per_layer:
            self.gestureCellAssigned.emit(idx, code)
            return
        self.cfg.gestures.keycodes[idx] = code
        self._refresh_compass()

    def swap_gestures(self, a: int, b: int) -> None:
        """One direction was dragged onto another."""
        self._selected_gesture_dir = b
        if self._per_layer and not self.shows_long:
            self.gestureCellsSwapped.emit(a, b)
            return
        if self.shows_long:
            keys = self.cfg.long.keys[self._current_layer]
            does = {i: keys[i] or self._long_below(i) for i in (a, b)}
            if any(not does[other] and self._long_below(i) for i, other in ((a, b), (b, a))):
                self._refresh_compass()
                self.statusMessage.emit("Not swapped: one of them has no long flick here, and layer 0's would take its place.")
                return
            for i, other in ((a, b), (b, a)):
                keys[i] = 0 if does[other] == self._long_below(i) else does[other]
        else:
            keys = self.cfg.gestures.keycodes
            keys[a], keys[b] = keys[b], keys[a]
        self._refresh_compass()
        self.configEdited.emit()
        self.statusMessage.emit(f"Swapped the {'long ' if self.shows_long else ''}gestures "
                                f"{GESTURE_DIRECTIONS[a][2]} and {GESTURE_DIRECTIONS[b][2]}.")

    def show_long(self, on: bool) -> None:
        """What the wheels show, chosen beside the picture."""
        self._long_group.button(1 if on else 0).setChecked(True)
        self._refresh_compass()

    def _on_gesture_dropped(self, idx: int, code: int) -> None:
        self.set_gesture(idx, code)

    def _pick_gesture_action(self) -> None:
        if self.pick_keycode is None:
            return
        idx = self._selected_gesture_dir
        code = self.pick_keycode(f"Gesture {GESTURE_DIRECTIONS[idx][2]}: action")
        if code is not None:
            self.set_gesture(idx, code)

    def _on_gesture_dir_selected(self, idx: int) -> None:
        self._selected_gesture_dir = idx
        self._show_gesture_choice()
        self.gestureSelected.emit(self._selected_gesture_dir)

    def select_gesture(self, idx: int) -> int:
        """Select a direction from outside; returns the one selected (four directions only: no diagonals)."""
        self._selected_gesture_dir = idx
        self._refresh_compass()
        return self._selected_gesture_dir

    @property
    def selected_gesture(self) -> int:
        return self._selected_gesture_dir

    def gesture_code(self) -> int:
        """The action of the selected direction."""
        return self._compass_codes()[self._selected_gesture_dir]

    def refresh_action_names(self) -> None:
        """The user renamed an action: show it on the gesture wheel and the tap/hold slots."""
        self._th_refresh_list()
        self._th_slot_selected(self.th_list.currentRow())
        # only what shows names: walking all children also met Qt's internal ones, which can be
        # deleted meanwhile (a rare crash)
        self.compass.update()
        self.side_compass.update()

    def _on_gesture_opts_changed(self) -> None:
        if self._syncing:
            return
        self._refresh_compass()

    def _load_kde_gestures(self) -> None:
        """Load the recommended set for this computer (name kept: tests and callers use it)."""
        name, keycodes = recommended_gestures(platform_support.desktop())
        self.cfg.gestures.keycodes = list(keycodes)
        self._refresh_compass()
        self.statusMessage.emit(f"Loaded {name} gesture defaults.")

    # ---- LED Helpers ----

    def _refresh_color_swatches(self) -> None:
        canvas_colors: Dict[int, QColor] = {}
        for i, btn in enumerate(self._layer_color_btns):
            hs = self.cfg.leds.layer_hs[i]
            canvas_colors[i] = QColor(qmk_hs_to_hex(*hs))
            self._style_swatch(btn, self._swatch_title(i), hs)
        self._style_state_swatches()
        # devices without LEDs keep the canvas's default layer colours
        self.ledColorsChanged.emit(canvas_colors if getattr(self, "_has_leds", False) else {})

    def _style_state_swatches(self) -> None:
        self._style_swatch(self.btn_col_drag, "Drag Scroll" if self._expert else "Scrolling",
                           self.cfg.leds.drag_scroll_hs)
        self._style_swatch(self.btn_col_gest, "Gesture", self.cfg.leds.gesture_hs)
        self._style_swatch(self.btn_col_blink, "Blink", self.cfg.leds.blink_hs)
        self._style_swatch(self.btn_col_sniper, "Sniper", self.cfg.leds.sniper_hs)
        self._style_swatch(self.btn_col_caps, "Caps Lock", self.cfg.leds.caps_hs)

    def _style_swatch(self, btn: QPushButton, title: str, hs: Tuple[int, int]) -> None:
        hx = qmk_hs_to_hex(*hs)
        c = QColor(hx)
        fg = "#0f172a" if qGray(c.rgb()) > 150 else "#f8fafc"
        btn.setText(title)
        btn.setAccessibleName(f"{title.replace('&&', '&')}, {color_name(*hs)}")
        btn.setStyleSheet(
            f"background-color: {hx}; color: {fg}; font-weight: bold; padding: 6px; border-radius: 5px; "
            "border: 1px solid palette(mid);"
        )

    def _pick_layer_color(self, layer_idx: int) -> None:
        cur = QColor(qmk_hs_to_hex(*self.cfg.leds.layer_hs[layer_idx]))
        chosen = QColorDialog.getColor(cur, self, f"Pick Layer {layer_idx} LED colour")
        if not chosen.isValid():
            return
        self.cfg.leds.layer_hs[layer_idx] = hex_to_qmk_hs(chosen.name())
        self._refresh_color_swatches()
        self._on_led_live_change()

    def edit_layer_color(self, layer_idx: int, parent: Optional[QWidget] = None) -> bool:
        """Colour window for one layer's LED ring, opened from a click on the ball. The colour
        shows on the trackball while choosing (RAM only); Cancel restores it. True: chosen."""
        if self.client is None or not (0 <= layer_idx < len(self.cfg.leds.layer_hs)):
            return False
        old = tuple(self.cfg.leds.layer_hs[layer_idx])
        dlg = QColorDialog(QColor(qmk_hs_to_hex(*old)), parent or self)
        dlg.setWindowTitle(f"Layer {layer_idx} LED colour")

        def preview(c: QColor) -> None:
            if c.isValid():
                self.cfg.leds.layer_hs[layer_idx] = hex_to_qmk_hs(c.name())
                self._refresh_color_swatches()
                self._on_led_live_change()

        dlg.currentColorChanged.connect(preview)
        accepted = dlg.exec() == QColorDialog.DialogCode.Accepted
        if accepted and dlg.selectedColor().isValid():
            preview(dlg.selectedColor())
            return True
        self.cfg.leds.layer_hs[layer_idx] = old
        self._refresh_color_swatches()
        self._on_led_live_change()
        return False

    def _pick_state_color(self, which: str) -> None:
        attr = {"drag": "drag_scroll_hs", "gesture": "gesture_hs", "blink": "blink_hs",
                "sniper": "sniper_hs", "caps lock": "caps_hs"}[which]
        cur = QColor(qmk_hs_to_hex(*getattr(self.cfg.leds, attr)))
        chosen = QColorDialog.getColor(cur, self, f"Pick {which.title()} LED colour")
        if not chosen.isValid():
            return
        setattr(self.cfg.leds, attr, hex_to_qmk_hs(chosen.name()))
        self._refresh_color_swatches()
        self._on_led_live_change()

    def _on_led_live_change(self) -> None:
        """Preview LED changes immediately in RAM without wearing out flash."""
        if self._syncing or self.client is None:
            return
        self.cfg.leds.enabled = self.chk_led_enabled.isChecked()
        self.cfg.leds.brightness = self.spn_led_bright.value()
        try:
            self.client.write_leds(self.cfg.leds)
        except Exception:
            pass

    # ---- Device Commit / Reset ----

    def _on_lefty_clicked(self) -> None:
        """The box shows the hand; the layout has to change for it, not only this setting."""
        hw = self.cfg.hardware
        self.chk_hw_lefty.setChecked(hw.left_handed or hw.mirrored)
        self.handRequested.emit()

    def push_to_device_and_save(self) -> bool:
        if self.client is None:
            return False
        cfg = self.collect_config_from_ui()
        try:
            self.client.write_all(cfg, save=True)
            self.mark_saved()
            self.configEdited.emit()
            self.statusMessage.emit("Showing the settings." if self.shows_preview() else
                                    "Saved the settings on the trackball.")
            return True
        except Exception as exc:
            QMessageBox.warning(self, "Custom Channel Write Error", str(exc))
            return False

    def _reset_defaults(self) -> None:
        if self.client is None:
            return
        ans = QMessageBox.question(
            self,
            "Reset settings to defaults",
            "Reset the scroll wheels, gestures, LED ring, DPI, drag scroll and tap/hold slots to defaults?"
            + (" It stays set up for the left hand." if self.chk_hw_lefty.isChecked() else ""),
        )
        if ans != QMessageBox.StandardButton.Yes or self.before_reset is not None and not self.before_reset():
            return
        old, hw = copy.deepcopy(self._saved_snapshot), self.cfg.hardware
        try:
            self.client.reset_defaults()
        except Exception as exc:
            QMessageBox.warning(self, "Reset Failed", str(exc))
            return
        try:
            self.cfg = self.client.read_all()
            if hw.mirrored or hw.left_handed:  # the button map stays, so the hand and its wheels do too
                self.cfg.hardware.mirrored, self.cfg.hardware.left_handed = hw.mirrored, hw.left_handed
                if hw.mirrored:
                    mirror_wheels(self.cfg.wheels)
                else:
                    self.cfg.wheels.layers[1] = mirror_wheel(self.cfg.wheels.layers[0])
                self.client.write_all(self.cfg, save=True)
            self.load_config_into_ui(self.cfg)
            self.mark_saved()
            self.settingsReset.emit(old)
            self.statusMessage.emit("Reset the settings to defaults.")
        except Exception as exc:
            QMessageBox.warning(self, "Settings reset", "The settings are reset, but the trackball didn't answer "
                                f"afterwards. Kloopy reads them again.\n{exc}")
            self.rereadWanted.emit()
            if self.client is not None and old:
                self.settingsReset.emit(old)
