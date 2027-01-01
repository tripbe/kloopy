"""Unified "Assign" pane: every action a button can get, in one searchable tree.

The catalogue (build_catalog) is plain data so it can be tested without Qt.
KeyPickerWidget shows it as category tree + action list, with a search field
that covers every category, a Recent list, a small form for layer keys and
room for extra pages (the shortcut builder lives on one).
"""

from __future__ import annotations

import html
import json
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QInputDialog,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QDialog,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .dragged import KEYCODE_MIME
from .plain_text import plain
from . import midi_controls, platform_support, ring_icons
from .midi_controls import MidiControls
from .platform_support import make_private
from .keyboard_layouts import LAYOUTS, US, cannot_type, code_of_sign
from .keyboard_view import KeyboardPage, gui_key_name
from .devices import DeviceModel
from .keycodes import (
    TRANSPARENT_LABEL,
    ACTION_NAME_MAX,
    action_names,
    builder_keys,
    builtin_description,
    key_name,
    mod_words,
    with_key_sign,
    can_name,
    clean_action_name,
    LAYER_STEP_KEYS,
    gesture_tap_problem,
    wheel_turn_problem,
    user_action_name,
    mac_shortcut,
    BASIC_KEYCODES,
    PICKER_CATEGORIES,
    QK_LAYER_TAP_MIN,
    QK_MACRO,
    QK_MACRO_MAX,
    QK_DF,
    QK_MO,
    QK_OSL,
    QK_TG,
    QK_TO,
    QK_TT,
    describe_keycode,
    mod_tap_keycode,
    format_human_shortcut,
    key_signs_shown,
    format_keycode,
    parse_keycode,
    ploopy_mouse_items_for_model,
)
from .basic_ui import ActionTiles, heading, muted
from .message_row import MessageBox

QK_LALT = 0x0400
QK_LCTL = 0x0100
QK_LSFT = 0x0200
QK_LGUI = 0x0800

LAYERS_CATEGORY = "Layers"
MY_NAMES_CATEGORY = "My names"
MIDI_CATEGORY = "MIDI controls"
NAME_LAYER_ROLE = Qt.ItemDataRole.UserRole + 1  # list item: the one layer its name counts on
MACRO_TEXT_ROLE = Qt.ItemDataRole.UserRole + 2  # list item: not a keycode, but a new macro that types this
RECENT_LIMIT = 12


@dataclass(frozen=True)
class KeyAction:
    label: str
    code: int
    path: Tuple[str, ...]  # (category, subcategory)
    keywords: str = ""
    layer: Optional[int] = None  # "My names": the one layer the name counts on

    def haystack(self) -> str:
        human = format_human_shortcut(self.code) or ""
        return " ".join(
            (
                self.label,
                " ".join(self.path),
                format_keycode(self.code),
                human,
                f"0x{self.code:04x}",
                self.keywords,
            )
        ).lower()


def _from_old(category: str, labels: Dict[str, Sequence[str]]) -> List[KeyAction]:
    """Sort the entries of an old PICKER_CATEGORIES list into subcategories by label."""
    by_label = {label: code for label, code in PICKER_CATEGORIES[category]}
    out: List[KeyAction] = []
    for sub, names in labels.items():
        for name in names:
            out.append(KeyAction(name, by_label[name], (category, sub)))
    return out


def _kde_actions() -> List[KeyAction]:
    cat = "KDE Plasma"
    old = {label: code for label, code in PICKER_CATEGORIES["KDE Plasma 6"]}

    def a(sub: str, label: str, code: Optional[int] = None, kw: str = "") -> KeyAction:
        return KeyAction(label, old[label] if code is None else code, (cat, sub), kw)

    return [
        a("Desktops", "Prev Virtual Desktop (Ctrl+Meta+Left)", kw="workspace"),
        a("Desktops", "Next Virtual Desktop (Ctrl+Meta+Right)", kw="workspace"),
        a("Desktops", "Desktop Above (Ctrl+Meta+Up)", kw="workspace"),
        a("Desktops", "Desktop Below (Ctrl+Meta+Down)", kw="workspace"),
        a("Windows", "Switch Window (Alt+Tab)", kw="task switcher"),
        a("Windows", "Prev Window (Alt+Shift+Tab)", kw="task switcher"),
        a("Windows", "Current App Windows (Alt+`)"),
        a("Windows", "Quick Tile Left (Meta+Left)", kw="snap"),
        a("Windows", "Quick Tile Right (Meta+Right)", kw="snap"),
        a("Windows", "Quick Tile Top (Meta+Up)", kw="snap"),
        a("Windows", "Quick Tile Bottom (Meta+Down)", kw="snap"),
        a("Windows", "Maximize Window (Meta+PgUp)"),
        a("Windows", "Minimize Window (Meta+PgDn)"),
        a("Windows", "Close Window (Alt+F4)", kw="quit exit"),
        a("Overview & Effects", "KDE Overview (Meta+W)", kw="expose"),
        a("Overview & Effects", "Grid View (Meta+G)"),
        a("Overview & Effects", "Present Windows (Ctrl+F9)", kw="expose"),
        a("Overview & Effects", "All Desktops Windows (Ctrl+F10)", kw="expose"),
        a("Overview & Effects", "Peek at Desktop (Meta+D)", kw="show desktop"),
        a("Overview & Effects", "Tiling Editor (Meta+T)"),
        a("Apps & System", "KRunner Search (Alt+Space)", kw="launcher run"),
        a("Apps & System", "Clipboard History (Meta+V)", QK_LGUI | 0x0019, "klipper"),
        a("Apps & System", "Emoji Selector (Meta+.)", QK_LGUI | 0x0037),
        a("Apps & System", "File Manager (Meta+E)", QK_LGUI | 0x0008, "dolphin"),
        a("Apps & System", "Screenshot Region (Meta+Shift+Print)", QK_LGUI | QK_LSFT | 0x0046, "spectacle"),
        a("Apps & System", "System Monitor (Ctrl+Esc)", QK_LCTL | 0x0029, "task manager"),
        a("Apps & System", "Lock Screen (Ctrl+Alt+L)"),
    ]


def _editing_actions() -> List[KeyAction]:
    cat = "Editing"
    redo = ("Redo (Ctrl+Shift+Z)", "Redo (Ctrl+Y)")  # the usual one first
    if platform_support.IS_WINDOWS:
        redo = redo[::-1]
    items = _from_old(
        "Editing & Browser",
        {
            "Clipboard": ("Copy (Ctrl+C)", "Paste (Ctrl+V)", "Cut (Ctrl+X)"),
            "Undo & Redo": ("Undo (Ctrl+Z)", *redo),
            "Keys": ("Escape", "Enter", "Delete"),
        },
    )
    items = [KeyAction(i.label, i.code, (cat, i.path[1])) for i in items]
    items[3:3] = [
        KeyAction("Select All (Ctrl+A)", QK_LCTL | 0x0004, (cat, "Clipboard")),
        # Ctrl+C there ends the running program
        KeyAction("Copy in a terminal (Ctrl+Shift+C)", QK_LCTL | QK_LSFT | 0x0006, (cat, "Clipboard"), "console konsole"),
        KeyAction("Paste in a terminal (Ctrl+Shift+V)", QK_LCTL | QK_LSFT | 0x0019, (cat, "Clipboard"), "console konsole"),
    ]
    items += [
        KeyAction("Save (Ctrl+S)", QK_LCTL | 0x0016, (cat, "Common")),
        KeyAction("Find (Ctrl+F)", QK_LCTL | 0x0009, (cat, "Common"), "search"),
        KeyAction("Backspace", 0x002A, (cat, "Keys")),
        KeyAction("Tab", 0x002B, (cat, "Keys")),
        KeyAction("Word Left (Ctrl+Left)", QK_LCTL | 0x0050, (cat, "Navigation")),
        KeyAction("Word Right (Ctrl+Right)", QK_LCTL | 0x004F, (cat, "Navigation")),
        KeyAction("Home", 0x004A, (cat, "Navigation")),
        KeyAction("End", 0x004D, (cat, "Navigation")),
        KeyAction("Page Up", 0x004B, (cat, "Navigation")),
        KeyAction("Page Down", 0x004E, (cat, "Navigation")),
    ]
    return items


def _browsing_actions() -> List[KeyAction]:
    cat = "Browsing"
    items = _from_old(
        "Editing & Browser",
        {
            "Tabs": (
                "New Tab (Ctrl+T)",
                "Close Tab (Ctrl+W)",
                "Reopen Tab (Ctrl+Shift+T)",
                "Next Tab (Ctrl+Tab)",
                "Prev Tab (Ctrl+Shift+Tab)",
            ),
            "Page": ("Browser Back", "Browser Forward", "Browser Refresh"),
            "Zoom": ("Zoom In (Ctrl+=)", "Zoom Out (Ctrl+-)", "Zoom Reset (Ctrl+0)"),
        },
    )
    items = [KeyAction(i.label, i.code, (cat, i.path[1])) for i in items]
    items += [
        KeyAction("Back (Alt+Left)", QK_LALT | 0x0050, (cat, "Page"), "history"),
        KeyAction("Forward (Alt+Right)", QK_LALT | 0x004F, (cat, "Page"), "history"),
        KeyAction("Address Bar (Ctrl+L)", QK_LCTL | 0x000F, (cat, "Page"), "url location"),
        KeyAction("Reload (F5)", 0x003E, (cat, "Page"), "refresh"),
    ]
    return items


def _media_actions() -> List[KeyAction]:
    cat = "Media & System"
    items = _from_old(
        "Media & System",
        {
            "Playback": ("Play / Pause", "Next Track", "Previous Track"),
            "Volume": ("Volume Up", "Volume Down", "Mute Audio"),
            "System": ("Brightness Up", "Brightness Down", "Print Screen"),
        },
    )
    items.insert(3, KeyAction("Stop", 0x00AD, (cat, "Playback")))
    items += [
        KeyAction("Calculator", 0x00B2, (cat, "System")),
        KeyAction("Sleep", 0x00A6, (cat, "System"), "suspend"),
    ]
    return items


def _mouse_actions(model: DeviceModel, has_custom_fw: bool, has_ball_keys: bool = False,
                   has_more: bool = False, has_modes: bool = False) -> List[KeyAction]:
    out: List[KeyAction] = []
    for label, code in ploopy_mouse_items_for_model(model.model_id, has_custom_fw, has_ball_keys, has_more, has_modes):
        if code in (0x0000, 0x0001):
            continue  # listed under Special
        if 0x00D1 <= code <= 0x00D8:
            sub = "Buttons"
        elif 0x00D9 <= code <= 0x00DC:
            sub = "Scroll"
        else:
            sub = "Ploopy Features"
        out.append(KeyAction(label, code, ("Mouse", sub), "click"))
    return out


def _layer_actions(layer_names: Sequence[str], layer_step: bool = False) -> List[KeyAction]:
    """Searchable layer entries; browsing them uses the Layers form instead."""
    out = [KeyAction(label, code, (LAYERS_CATEGORY, "Up / down"), "cycle next previous")
           for label, code in (LAYER_STEP_KEYS if layer_step else ())]
    for verb, fn, base in LAYER_KINDS_SIMPLE:
        for i, name in enumerate(layer_names):
            out.append(KeyAction(f"{verb} {name} — {fn}({i})", base | i, (LAYERS_CATEGORY, verb), "layer"))
    return out


KEYBOARD_CATEGORY = "Keyboard Keys"


def _keyboard_actions() -> List[KeyAction]:
    cat = KEYBOARD_CATEGORY

    def sub_for(code: int) -> Optional[str]:
        if 0x04 <= code <= 0x1D:
            return "Letters"
        if 0x1E <= code <= 0x27:
            return "Digits"
        if 0x3A <= code <= 0x45 or 0x68 <= code <= 0x73:
            return "Function Keys"
        if code in (0x28, 0x29, 0x2A, 0x2B, 0x2C, 0x49, 0x4C, 0x65):
            return "Editing"
        if 0x4A <= code <= 0x52 or code in (0x46, 0x48):
            return "Navigation"
        if 0x2D <= code <= 0x38 or code == 0x64 and code in key_signs_shown():
            return "Symbols"
        if 0x53 <= code <= 0x63:
            return "Numpad"
        if 0xE0 <= code <= 0xE7:
            return "Modifiers"
        if code in (0x39, 0x47):
            return "Locks"
        return None

    out: List[KeyAction] = []
    for code in sorted(BASIC_KEYCODES):
        sub = sub_for(code)
        if sub:
            out.append(KeyAction(key_name(code, alone=True), code, (cat, sub), "key"))
    return out


def _for_system(items: List[KeyAction], mac: bool) -> List[KeyAction]:
    """Editing and browser shortcuts as the system expects them: on macOS Cmd instead of
    Ctrl, browser history on Cmd+[ / Cmd+], reload on Cmd+R."""
    if not mac:
        return items
    replace = {
        "Back (Alt+Left)": KeyAction("Back (Cmd+[)", QK_LGUI | 0x002F, ("Browsing", "Page"), "history"),
        "Forward (Alt+Right)": KeyAction("Forward (Cmd+])", QK_LGUI | 0x0030, ("Browsing", "Page"), "history"),
        "Reload (F5)": KeyAction("Reload (Cmd+R)", QK_LGUI | 0x0015, ("Browsing", "Page"), "refresh"),
    }
    out: List[KeyAction] = []
    for item in items:
        if item.label in replace:
            out.append(replace[item.label])
            continue
        mac_form = mac_shortcut(item.code, item.label)
        if mac_form is None:
            continue
        out.append(KeyAction(mac_form[1], mac_form[0], item.path, item.keywords))
    return out


def build_catalog(
    model: DeviceModel,
    has_custom_fw: bool,
    layer_names: Sequence[str],
    macro_count: int = 0,
    macro_names: Optional[Dict[int, str]] = None,
    include_kde: Optional[bool] = None,
    taphold_names: Optional[Dict[int, str]] = None,
    mac: Optional[bool] = None,
    layer_action_names: Optional[Dict[int, Dict[int, str]]] = None,
    has_ball_keys: bool = False,
    has_more: bool = False,
    has_modes: bool = False,
    has_layer_step: bool = False,
    midi: Optional[MidiControls] = None,
    midi_ball: Optional[str] = None,
) -> List[KeyAction]:
    """Every action the Assign pane offers for this device, in display order.

    The KDE Plasma category (desktops, windows, overview: KDE shortcuts) is only offered on
    KDE; include_kde=None decides by the running desktop."""
    macro_names = macro_names or {}
    if include_kde is None:
        include_kde = platform_support.desktop() == "kde"
    if mac is None:
        mac = platform_support.IS_MACOS
    macros = [
        KeyAction(
            f"Macro {i}: {macro_names[i]}" if macro_names.get(i) else f"Macro {i}",
            QK_MACRO + i,
            ("Macros", ""),
            "macro",
        )
        for i in range(macro_count)
    ]
    taphold: List[KeyAction] = []
    if has_custom_fw:
        names = taphold_names or {}
        taphold = [
            KeyAction(
                f"Slot {i + 1}: {names[i]}" if names.get(i) else f"Slot {i + 1} (empty: set it up in Custom Firmware → Tap / Hold)",
                0x7E4F + i,
                ("Tap / Hold", ""),
                "tap dance hold double tap slot",
            )
            for i in range(8)
        ]
    controls = [
        KeyAction(midi_controls.key_label(code, midi), code, (MIDI_CATEGORY, ""), "midi knob note controller cc music")
        for i, c in enumerate(midi.slots if midi is not None and has_custom_fw else ())
        for code in midi_controls.keys_of(i, c)
    ]
    if midi_ball is not None and any(c is not None and c.kind == midi_controls.KNOB for c in (midi.slots if midi else ())):
        # the drag action under the name one looks for: with it, rolling the ball turns knobs
        does = midi_ball if midi_ball else "set up on the MIDI controls page"
        words = "midi ball roll knob drag action trackball"
        ball = [KeyAction(f"{midi_controls.BALL_HELD_NAME}: {does}", midi_controls.BALL_HELD, (MIDI_CATEGORY, ""), words)]
        if has_modes:
            ball.append(KeyAction(f"{midi_controls.BALL_TOGGLE_NAME}: {does}", midi_controls.BALL_TOGGLE,
                                  (MIDI_CATEGORY, ""), words + " toggle switch"))
        controls = ball + controls
    special = [
        KeyAction(TRANSPARENT_LABEL, 0x0001, ("Special", ""), "trns pass through use the layer below"),
        KeyAction("Disabled (does nothing)", 0x0000, ("Special", ""), "none no"),
    ]
    mine = [KeyAction(name, code, (MY_NAMES_CATEGORY, ""), builtin_description(code))
            for code, name in sorted(action_names().items(), key=lambda kv: kv[1].lower())]
    mine += [KeyAction(name, code, (MY_NAMES_CATEGORY, f"Only on layer {layer}"), builtin_description(code), layer)
             for layer, names in sorted((layer_action_names or {}).items())
             for code, name in sorted(names.items(), key=lambda kv: kv[1].lower())]
    found = (
        mine
        + (_kde_actions() if include_kde else [])
        + _mouse_actions(model, has_custom_fw, has_ball_keys, has_more, has_modes)
        + _for_system(_editing_actions() + _browsing_actions(), mac)
        + _media_actions()
        + _layer_actions(layer_names, has_custom_fw and has_layer_step)
        + taphold
        + controls
        + macros
        + _keyboard_actions()
        + special
    )
    return [replace(a, label=with_key_sign(a.label, a.code)) for a in found]


def search_catalog(catalog: Sequence[KeyAction], text: str) -> List[KeyAction]:
    """Entries containing every word of text (case-insensitive), without duplicates."""
    words = text.lower().split()
    seen = set()
    out: List[KeyAction] = []
    for act in catalog:
        if (act.label, act.code) in seen:
            continue
        hay = act.haystack()
        if all(w in hay for w in words):
            seen.add((act.label, act.code))
            out.append(act)
    return out


# (verb, QMK function, base) for the simple layer keys; LT is handled separately
LAYER_KINDS_SIMPLE: Tuple[Tuple[str, str, int], ...] = (
    ("Hold", "MO", QK_MO),
    ("Toggle", "TG", QK_TG),
    ("Switch To", "TO", QK_TO),
    ("One-Shot", "OSL", QK_OSL),
    ("Tap-Toggle", "TT", QK_TT),
    ("Set Default", "DF", QK_DF),
)

LAYER_FORM_KINDS: Tuple[Tuple[str, str, str], ...] = (
    ("MO", "Hold: layer is active while the button is held", "Hold"),
    ("TG", "Toggle: press to turn the layer on, press again to turn it off", "Toggle"),
    ("TO", "Switch to: make this the only active layer", "Switch To"),
    ("OSL", "One-shot: the next button press uses the layer", "One-Shot"),
    ("TT", "Tap-toggle: hold for momentary, tap 5 times to toggle", "Tap-Toggle"),
    ("DF", "Set default: change the base layer (until unplugged)", "Set Default"),
    ("LT", "Hold for layer, tap for a key", "Layer-Tap"),
)


def layer_keycode(kind: str, layer: int, tap_key: int = 0x0004) -> int:
    if kind == "LT":
        return QK_LAYER_TAP_MIN | ((layer & 0x0F) << 8) | (tap_key & 0xFF)
    base = {fn: b for _v, fn, b in LAYER_KINDS_SIMPLE}[kind]
    return base | layer


def fill_keys(combo: QComboBox) -> None:
    """The keys to choose from, named as on the computer's keyboard. What was chosen stays."""
    now = combo.currentData()
    combo.blockSignals(True)
    combo.clear()
    for label, code in builder_keys():
        combo.addItem(label, code)
    combo.setCurrentIndex(max(0, combo.findData(now)))
    combo.blockSignals(False)


class _LayerForm(QWidget):
    keycodeChosen = pyqtSignal(int)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        v = QVBoxLayout(self)
        form = QFormLayout()
        self._expert = True
        self.cmb_kind = QComboBox()
        for fn, text, _verb in LAYER_FORM_KINDS:
            self.cmb_kind.addItem(text, fn)
        self.cmb_layer = QComboBox()
        self.cmb_tap = QComboBox()
        fill_keys(self.cmb_tap)
        for c in (self.cmb_kind, self.cmb_layer):  # long names must not widen the window
            c.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            c.setMinimumContentsLength(16)
        form.addRow("Action:", self.cmb_kind)
        self.lbl_layer = QLabel("Layer:")
        form.addRow(self.lbl_layer, self.cmb_layer)
        self.lbl_tap = QLabel("Tap key:")
        form.addRow(self.lbl_tap, self.cmb_tap)
        v.addLayout(form)
        self.preview = QLabel()
        self.preview.setWordWrap(True)
        v.addWidget(self.preview)
        self.btn_apply = QPushButton("Assign to Selected Button")
        self.btn_apply.clicked.connect(lambda: self.keycodeChosen.emit(self.keycode()))
        v.addWidget(self.btn_apply)
        v.addStretch(1)
        for c in (self.cmb_kind, self.cmb_layer, self.cmb_tap):
            c.currentIndexChanged.connect(self._update)
        self._update()

    def set_layer_step(self, on: bool) -> None:
        """Offer layer up / layer down, which need no layer number."""
        first = len(LAYER_FORM_KINDS)
        if on == (self.cmb_kind.count() > first):
            return
        if on:
            for label, code in LAYER_STEP_KEYS:
                self.cmb_kind.addItem(label, code)
            return
        while self.cmb_kind.count() > first:
            self.cmb_kind.removeItem(first)

    def set_layer_names(self, names: Sequence[str]) -> None:
        cur = self.cmb_layer.currentIndex()
        self.cmb_layer.blockSignals(True)
        self.cmb_layer.clear()
        for i, name in enumerate(names):
            self.cmb_layer.addItem(name, i)
        self.cmb_layer.setCurrentIndex(min(max(cur, 1 if len(names) > 1 else 0), len(names) - 1))
        self.cmb_layer.blockSignals(False)
        self._update()

    def keycode(self) -> int:
        kind = self.cmb_kind.currentData()
        if isinstance(kind, int):  # layer up / down
            return kind
        return layer_keycode(
            str(self.cmb_kind.currentData()),
            int(self.cmb_layer.currentData() or 0),
            int(self.cmb_tap.currentData() or 0x0004),
        )

    def _update(self) -> None:
        is_lt = self.cmb_kind.currentData() == "LT"
        self.cmb_tap.setVisible(is_lt)
        self.lbl_tap.setVisible(is_lt)
        for w in (self.lbl_layer, self.cmb_layer):
            w.setVisible(not isinstance(self.cmb_kind.currentData(), int))
        kc = self.keycode()
        self.preview.setText(f"Result: <b>{html.escape(describe_keycode(kc))}</b>"
                             + (f" &nbsp; [{format_keycode(kc)}]" if self._expert else ""))

    def set_expert(self, on: bool) -> None:
        """Basic mode: only the three common kinds of layer key."""
        self._expert = on
        view = self.cmb_kind.view()
        for i in range(len(LAYER_FORM_KINDS)):
            hide = not on and self.cmb_kind.itemData(i) not in ("MO", "TG", "TO")
            view.setRowHidden(i, hide)
            if hide and i == self.cmb_kind.currentIndex():
                self.cmb_kind.setCurrentIndex(self.cmb_kind.findData("TG"))
        self._update()


class _ModTapForm(QWidget):
    """MT(mods, kc): tap the button for a key, hold it for modifiers (QMK, works on any
    firmware with VIA). The tap can only be a plain key; for mouse buttons or Kloopy
    functions use a tap/hold slot (custom firmware)."""

    keycodeChosen = pyqtSignal(int)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        v = QVBoxLayout(self)
        intro = QLabel(
            "<b>Mod-Tap:</b> tap the button for a key, hold it to act as modifier keys "
            "(e.g. hold = Ctrl while you click or scroll). The tap can only be a keyboard key; "
            "for mouse buttons or Kloopy functions use a Tap / Hold slot."
        )
        intro.setWordWrap(True)
        v.addWidget(intro)
        form = QFormLayout()
        mods_row = QHBoxLayout()
        self.chk_mods = []
        for bit, label in ((0x01, "Ctrl"), (0x02, "Shift"), (0x04, mod_words()["Alt"]), (0x08, mod_words()["Meta"])):
            c = QCheckBox(label)
            c.setProperty("bit", bit)
            c.toggled.connect(self._update)
            mods_row.addWidget(c)
            self.chk_mods.append(c)
        self.chk_right = QCheckBox("right-hand keys")
        self.chk_right.toggled.connect(self._update)
        mods_row.addStretch(1)
        form.addRow("Hold:", mods_row)
        form.addRow("", self.chk_right)
        self.cmb_tap = QComboBox()
        fill_keys(self.cmb_tap)
        self.cmb_tap.currentIndexChanged.connect(self._update)
        form.addRow("Tap:", self.cmb_tap)
        v.addLayout(form)
        self.preview = QLabel()
        self.preview.setWordWrap(True)
        v.addWidget(self.preview)
        self.btn_apply = QPushButton("Assign to Selected Button")
        self.btn_apply.clicked.connect(lambda: self.keycodeChosen.emit(self.keycode()))
        v.addWidget(self.btn_apply)
        v.addStretch(1)
        self.chk_mods[0].setChecked(True)
        self._update()

    def mods(self) -> int:
        m = sum(int(c.property("bit")) for c in self.chk_mods if c.isChecked())
        return m | (0x10 if self.chk_right.isChecked() else 0)

    def keycode(self) -> int:
        return mod_tap_keycode(self.mods(), int(self.cmb_tap.currentData() or 0x0004))

    def _update(self) -> None:
        ok = bool(self.mods() & 0x0F)
        self.btn_apply.setEnabled(ok)
        if ok:
            kc = self.keycode()
            self.preview.setText(f"Result: <b>{html.escape(describe_keycode(kc))}</b> &nbsp; [{format_keycode(kc)}]")
        else:
            self.preview.setText("Choose at least one modifier.")


class _ActionList(QListWidget):
    """The action list; items can be dragged onto a button in the trackball picture."""

    enterPressed = pyqtSignal(QListWidgetItem)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setDragEnabled(True)
        self.setDragDropMode(QListWidget.DragDropMode.DragOnly)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.currentItem() is not None:
            self.enterPressed.emit(self.currentItem())
            return
        super().keyPressEvent(event)

    def mimeData(self, items):  # noqa: N802
        md = super().mimeData(items)
        codes = [it.data(Qt.ItemDataRole.UserRole) for it in items]
        codes = [c for c in codes if c is not None]
        if md is not None and codes:
            md.setData(KEYCODE_MIME, str(int(codes[0])).encode("ascii"))
        return md


class KeyPickerWidget(QWidget):
    """Category tree + action list + search; emits keycodeChosen(code)."""

    keycodeChosen = pyqtSignal(int)
    macroRequested = pyqtSignal(str)  # a new macro for the selection: macro_start.TEXT, PROGRAM or STEPS
    macroTextRequested = pyqtSignal(str)  # a new macro that types this
    macroEditRequested = pyqtSignal()
    macroTryRequested = pyqtSignal()
    layoutRequested = pyqtSignal()  # the user wants another keyboard layout
    iconStored = pyqtSignal(int)  # keycode: the user chose its icon, or went back to the automatic one
    nameChanged = pyqtSignal(int, str, int)  # keycode, the user's name ("" = remove), layer (-1 = all)

    def __init__(self, recent_path: Optional[Path] = None, parent: Optional[QWidget] = None,
                 naming: bool = False, only: Optional[Callable[[int], Optional[str]]] = None,
                 only_hint: str = "") -> None:
        """naming: offer the Name field and the list's right-click menu (nameChanged).
        only: for other uses than a button; says why a keycode doesn't fit there, None = it does.
        What doesn't fit is not offered. only_hint: what a click does then."""
        super().__init__(parent)
        self._naming = naming
        self._name_code: Optional[int] = None  # the keycode the Name field is for
        self._name_layer = 0  # and the layer it is on
        self._layer_names: Dict[int, Dict[int, str]] = {}  # names for one layer only
        self._recent_path = recent_path
        self._recent: List[int] = self._load_recent()
        self._catalog: List[KeyAction] = []
        self._pages: List[Tuple[str, QWidget]] = []
        self._current_key: Tuple = ("recent",)
        self._only, self._only_hint = only, only_hint
        self._tap_only = False  # a gesture cell is selected
        self._wheel_turn = False  # turning a wheel is selected
        self._layer_step = False  # the firmware has layer up / down, and runs any action on the wheels
        self._expert = True

        v = QVBoxLayout(self)
        v.setContentsMargins(4, 4, 4, 4)
        self._browsing = False  # basic mode: the shortcut or layer page is open
        self._selection: object = None
        self.lbl_title, self.lbl_note = heading(""), muted("")
        v.addWidget(self.lbl_title)
        v.addWidget(self.lbl_note)
        self.search = QLineEdit()
        self._search_hint = "Search all actions… (name, shortcut like ctrl+c, QMK name or hex)"
        self.search.setPlaceholderText(self._search_hint)
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._refresh_list)
        self.search.returnPressed.connect(self._apply_first_match)
        row = QHBoxLayout()
        row.addWidget(self.search, stretch=1)
        self.btn_new_macro = QPushButton("New Macro")
        self.btn_new_macro.setToolTip("Make a macro for what is selected: a text, a program or several steps")
        new = QMenu(self.btn_new_macro)
        for kind, text in (("text", "Type a text…"), ("program", "Open a program…"), ("steps", "Several steps…")):
            new.addAction(text, lambda k=kind: self.macroRequested.emit(k))
        self.btn_new_macro.setMenu(new)
        row.addWidget(self.btn_new_macro)
        v.addLayout(row)
        self.macro_row = QWidget()
        row = QHBoxLayout(self.macro_row)
        row.setContentsMargins(0, 0, 0, 0)
        self.btn_edit_macro = QPushButton("Edit Macro…")
        self.btn_edit_macro.clicked.connect(self.macroEditRequested.emit)
        self.btn_try_macro = QPushButton("Try It…")
        self.btn_try_macro.clicked.connect(self.macroTryRequested.emit)
        for b in (self.btn_edit_macro, self.btn_try_macro):
            row.addWidget(b)
        row.addStretch(1)
        v.addWidget(self.macro_row)
        self._macros = False
        self.macro_row.hide()
        self.btn_back = QPushButton("← Back")
        self.btn_back.clicked.connect(self.go_home)
        v.addWidget(self.btn_back, alignment=Qt.AlignmentFlag.AlignLeft)
        self.tiles = ActionTiles()
        self.tiles.chosen.connect(self._choose)
        self.tiles.layerRequested.connect(lambda: self._browse("layers"))
        self.tiles.shortcutRequested.connect(self._browse_shortcut)
        self.tiles.macroRequested.connect(self.macroRequested.emit)
        v.addWidget(self.tiles, stretch=1)

        split = self.split = QSplitter(Qt.Orientation.Horizontal)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setMinimumWidth(130)
        self.tree.currentItemChanged.connect(self._on_tree_changed)
        split.addWidget(self.tree)

        self.stack = QStackedWidget()
        self.list = _ActionList()
        self.list.itemClicked.connect(self._on_item_activated)
        # not itemActivated: where one click opens things, it comes with the click, and a key
        # would be added to a macro twice
        self.list.enterPressed.connect(self._on_item_activated)
        self.stack.addWidget(self.list)  # index 0
        self.layer_form = _LayerForm()
        self.layer_form.keycodeChosen.connect(self._choose)
        self.stack.addWidget(self.layer_form)  # index 1
        system = "macos" if platform_support.IS_MACOS else ("windows" if platform_support.IS_WINDOWS else "linux")
        self.keyboard = KeyboardPage(
            mac=platform_support.IS_MACOS, gui=gui_key_name(system, platform_support.desktop())
        )
        self.keyboard.keycodeChosen.connect(self._choose)
        self.keyboard.layoutRequested.connect(self.layoutRequested.emit)
        self.keyboard.can_change_layout = naming  # the main window's; elsewhere it is only said
        self.keyboard.show_layout()
        self.stack.addWidget(self.keyboard)  # index 2
        split.addWidget(self.stack)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([170, 380])
        v.addWidget(split, stretch=1)

        self.hint = QLabel()
        self.hint.setWordWrap(True)
        self.hint.setStyleSheet("color: gray;")
        v.addWidget(self.hint)

        self.name_row = QWidget()
        nh = QHBoxLayout(self.name_row)
        nh.setContentsMargins(0, 0, 0, 0)
        self.name_label = QLabel()
        nh.addWidget(self.name_label)
        self.name_edit = QLineEdit()
        self.name_edit.setMaxLength(ACTION_NAME_MAX)
        self.name_edit.setClearButtonEnabled(True)
        self.name_edit.setToolTip(
            "Your own name for this action, e.g. Screenshot. It shows wherever the action is assigned: "
            "buttons, gestures, wheels, every layer and trackball, or only on this layer. "
            "Empty = the built-in name.\n"
            "Stored in Kloopy, not on the trackball."
        )
        self.name_edit.editingFinished.connect(self._commit_name)
        nh.addWidget(self.name_edit, stretch=1)
        self.name_only_here = QCheckBox()
        self.name_only_here.setToolTip(
            "On: the name counts only on this layer of this trackball, e.g. Space = Play / Pause on a "
            "VLC layer. Off: it counts everywhere."
        )
        # no focus: ticking it after typing must not save the name for the other choice first
        self.name_only_here.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.name_only_here.toggled.connect(self._on_only_here)
        nh.addWidget(self.name_only_here)
        # the icon in the gesture guide (icon_chooser); only where the window says whose it is
        self.icon_owner = None  # () -> (settings folder, model id, serial or ""), or None: asked each time
        self.macro_name = None  # (macro number) -> its name; the window that can rename macros sets it
        self.btn_icon = QPushButton("Icon…")
        self.btn_icon.setToolTip("The icon for this action in the on-screen gesture guide (stored in Kloopy)")
        self.btn_icon.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # like the checkbox: no name saved by leaving the field
        self.btn_icon.clicked.connect(self._choose_icon)
        self.btn_icon.hide()
        nh.addWidget(self.btn_icon)
        self.name_row.hide()
        self.name_box = QWidget()  # hidden in basic mode, whatever the row shows
        nb = QVBoxLayout(self.name_box)
        nb.setContentsMargins(0, 0, 0, 0)
        nb.addWidget(self.name_row)
        v.addWidget(self.name_box)
        self.message_box = MessageBox()  # the main window shows it for buttons
        v.addWidget(self.message_box)
        if naming:
            self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            self.list.customContextMenuRequested.connect(self._show_name_menu)

        self.modtap_form = _ModTapForm()
        self.modtap_form.keycodeChosen.connect(self._choose)
        if only is None:
            self.add_page("Mod-Tap…", self.modtap_form)
        else:
            self.modtap_form.setParent(None)
            self.list.setDragEnabled(False)  # no picture to drag to
            self.keyboard.view.draggable = False
            self.keyboard.hint.setText(f"{only_hint} Media keys, mouse buttons, F13–F24 and more: the lists on "
                                       "the left or the search.")
            if only(QK_LCTL | 0x04):
                for b in self.keyboard.mod_buttons.values():
                    b.setEnabled(False)

    # ---- public API -------------------------------------------------------
    def set_layout_key(self, layout: str) -> None:
        """The keyboard layout to show, with its signs already in use (keyboard_layouts.show_signs)."""
        self.keyboard.view.set_layout_key(layout)
        self.keyboard.show_layout()
        for form in (self.layer_form, self.modtap_form):
            fill_keys(form.cmb_tap)
            form._update()

    def set_expert(self, on: bool) -> None:
        """Basic mode: tiles with the common actions, and the search, instead of the tree;
        no key codes, no Mod-Tap page."""
        if on != self._expert:
            self._expert = on
            self._browsing = False
            self.layer_form.set_expert(on)
            self.search.setPlaceholderText(self._search_hint if on else "Search, for example “copy” or “volume”")
            self._rebuild_tree()

    def set_macro_buttons(self, there: bool, current: bool, can_try: bool) -> None:
        """there: macros can be made. current: the selection runs one."""
        self._macros = there
        self.macro_row.setVisible(current)
        self.btn_try_macro.setVisible(can_try)
        self.btn_new_macro.setVisible(there and self._expert)

    def set_selection(self, key: object, title: str, note: str) -> None:
        """Basic mode's heading. `key`: what is selected; a new selection shows the tiles again."""
        self.lbl_title.setText(title)
        self.lbl_note.setText(note)
        if key != self._selection:
            self._selection = key
            self.tiles.home()
            self.go_home()

    def go_home(self) -> None:
        """Basic mode: back to the tiles."""
        self._browsing = False
        if not self._expert:
            self.search.clear()
        self._update_layout()

    def _browse(self, *key) -> None:
        self._browsing = self.select(*key)
        self._refresh_list()

    def _update_layout(self) -> None:
        basic, text = not self._expert, bool(self.search.text().strip())
        home = basic and not text and not self._browsing
        self.tiles.setVisible(home)
        self.split.setVisible(not home)
        self.tree.setVisible(not basic)
        for w in (self.lbl_title, self.lbl_note):
            w.setVisible(basic)
        self.btn_back.setVisible(basic and not home)
        self.btn_new_macro.setVisible(self._macros and not basic)
        self.name_box.setVisible(not basic)
        if home:
            self.hint.hide()

    def set_context(
        self,
        model: DeviceModel,
        has_custom_fw: bool,
        layer_names: Sequence[str],
        macro_count: int = 0,
        macro_names: Optional[Dict[int, str]] = None,
        taphold_names: Optional[Dict[int, str]] = None,
        layer_action_names: Optional[Dict[int, Dict[int, str]]] = None,
        has_ball_keys: bool = False,
        has_more: bool = False,
    has_modes: bool = False,
        has_layer_step: bool = False,
        midi: Optional[MidiControls] = None,
        midi_ball: Optional[str] = None,
    ) -> None:
        self._layer_names = layer_action_names or {}
        self._catalog = build_catalog(
            model, has_custom_fw, layer_names, macro_count, macro_names, taphold_names=taphold_names,
            layer_action_names=self._layer_names, has_ball_keys=has_ball_keys, has_more=has_more,
            has_modes=has_modes,
            has_layer_step=has_layer_step, midi=midi, midi_ball=midi_ball,
        )
        if self._only is not None:
            self._catalog = [a for a in self._catalog if self._only(a.code) is None]
        self._layer_step = has_custom_fw and has_layer_step
        self.layer_form.set_layer_step(self._layer_step)
        self.layer_form.set_layer_names(layer_names)
        self.tiles.set_layer_step(self._layer_step)
        self._rebuild_tree()

    def add_page(self, title: str, widget: QWidget) -> None:
        """Add a free-form page (e.g. the shortcut builder) as a tree entry."""
        self.stack.addWidget(widget)
        self._pages.append((title, widget))
        self._rebuild_tree()

    def set_current_code(self, code: Optional[int], layer: int = 0) -> None:
        """The selected button's keycode: highlighted on the keyboard page, and what the
        Name field names."""
        self.keyboard.set_current(code)
        if not self._naming:
            return
        same = (code, layer) == (self._name_code, self._name_layer)
        if same and self.name_edit.isModified():
            return  # a refresh while the user is typing a name
        old, typed = self._name_code, self.name_edit.text() if self.name_edit.isModified() else None
        old_scope = self._name_scope()
        self._name_code, self._name_layer = code, layer
        self.name_edit.setModified(False)
        nameable, slot = code is not None and self._can_name(code), code is not None and ring_icons.is_slot(code)
        self.name_row.setVisible(nameable or (slot and self._icons_for() is not None))
        self.name_edit.setVisible(nameable)
        self.name_only_here.setVisible(nameable and not slot)  # a macro has one name, and one icon on each trackball
        if code is not None:
            keys = builtin_description(code)
            keys = keys if len(keys) <= 40 else keys[:39] + "…"
            self.name_label.setText(f"Name for {keys}:" if nameable else f"{keys}:")
            if not same or self._own_name(code, layer):
                self.name_only_here.blockSignals(True)
                self.name_only_here.setChecked(bool(self._own_name(code, layer)))
                self.name_only_here.blockSignals(False)
            self.name_only_here.setText(f"only on layer {layer}")
            self._fill_name()
            self._show_icon()
        if typed is not None and old is not None:  # another button was clicked before Enter
            self._emit_name(old, typed, old_scope)

    # ---- the user's own names ---------------------------------------------
    @staticmethod
    def _is_macro(code: int) -> bool:
        return QK_MACRO <= code <= QK_MACRO_MAX

    def _can_name(self, code: int) -> bool:
        return self.macro_name is not None if self._is_macro(code) else can_name(code)

    def _own_name(self, code: int, layer: int) -> str:
        """The stored name for one layer, or with layer -1 the one for everywhere."""
        if self._is_macro(code):
            return self.macro_name(code - QK_MACRO) if self.macro_name is not None and layer < 0 else ""
        return user_action_name(code) if layer < 0 else self._layer_names.get(layer, {}).get(code, "")

    def _only_here(self) -> bool:
        return self.name_only_here.isChecked() and not ring_icons.is_slot(self._name_code or 0)

    def _name_scope(self) -> int:
        return self._name_layer if self._only_here() else -1

    def _fill_name(self) -> None:
        code, here = self._name_code, self._only_here()
        self.name_edit.setText(self._own_name(code, self._name_scope()))
        everywhere = user_action_name(code)
        self.name_edit.setPlaceholderText(
            "the macro's name, as on the Macros page" if self._is_macro(code) else f"empty: {everywhere}" if here and everywhere
            else ("your own name on this layer" if here else "your own name (shown everywhere)"))

    def _on_only_here(self, _on: bool) -> None:
        if self._name_code is not None and not self.name_edit.isModified():
            self._fill_name()  # else keep what was typed; Enter saves it for the new choice
        self._show_icon()

    # ---- the icon in the gesture guide --------------------------------------
    def _icons_for(self):
        return self.icon_owner() if self.icon_owner is not None else None

    def _current_icon(self) -> str:
        """The icon id the action has now: the user's (as the guide finds it), else automatic ("")."""
        if self._icons_for() is None or self._name_code is None:
            return ""
        base_dir, model_id, serial = self._icons_for()
        choices = ring_icons.load_choices(base_dir)
        if self._only_here() or ring_icons.is_slot(self._name_code):
            per_layer = ring_icons.layer_choices(choices, model_id, serial)
            return per_layer.get(self._name_layer, {}).get(self._name_code, "")
        return choices.get("all", {}).get(self._name_code, "")

    def _show_icon(self) -> None:
        from .icon_chooser import icon_from_image

        show = self._icons_for() is not None and self._name_code is not None and (
            can_name(self._name_code) or ring_icons.is_slot(self._name_code))
        self.btn_icon.setVisible(show)
        if not show:
            return
        icon_id = self._current_icon() or ring_icons.builtin_icon(self._name_code)
        own = ring_icons.own_image(icon_id, self.icon_owner()[0], 48) if icon_id.startswith("own:") else None
        image = ring_icons.shipped_image(icon_id[len("kloopy:"):], 48) if icon_id.startswith("kloopy:") else own
        # a program's icon isn't read here (that takes the program list): its name says enough
        self.btn_icon.setIcon(icon_from_image(image, None if own else self.palette().buttonText().color(), 20))
        self.btn_icon.setText("Icon…" if not icon_id.startswith("app:") else "Icon: program…")

    _program_icons: Optional[ring_icons.IconLoader] = None

    def _choose_icon(self) -> None:
        from .icon_chooser import IconChooser

        if self._icons_for() is None or self._name_code is None:
            return
        code = self._name_code
        if self._program_icons is None:  # kept: the next time the icons are there at once
            self._program_icons = ring_icons.IconLoader(parent=self)
        dlg = IconChooser(builtin_description(code), self._current_icon(), self.icon_owner()[0],
                          loader=self._program_icons, parent=self)
        answer = dlg.exec()
        dlg.deleteLater()
        if answer != QDialog.DialogCode.Accepted:
            self._show_icon()  # its picture may have been deleted there
            return
        self.save_icon(code, dlg.chosen_id)

    def save_icon(self, code: int, icon_id: str) -> None:
        """Store the icon for `code` where the checkbox says (this layer or everywhere)."""
        base_dir, model_id, serial = self.icon_owner()
        if ring_icons.is_slot(code):
            scope = ring_icons.slot_scope(model_id, serial)
        elif self.name_only_here.isChecked():
            scope = ring_icons.scope_for(model_id, self._name_layer, serial, base_dir)
        else:
            scope = "all"
        ring_icons.save_choice(code, icon_id, scope, base_dir)
        self._show_icon()
        self.iconStored.emit(code)

    def _emit_name(self, code: int, text: str, layer: int = -1) -> None:
        name = clean_action_name(text)
        if self._can_name(code) and name != self._own_name(code, layer):
            self.nameChanged.emit(code, name, layer)

    def _commit_name(self) -> None:
        if self._name_code is None or not self.name_edit.isModified():
            return
        self.name_edit.setModified(False)
        self._emit_name(self._name_code, self.name_edit.text(), self._name_scope())

    def build_name_menu(self, code: int, layer: int = -1) -> Optional[QMenu]:
        """Right-click on an action in the list: name, rename or remove the name. layer: for
        an entry of "My names" that counts on one layer only."""
        if not self._can_name(code):
            return None
        menu = QMenu(self)
        own = self._own_name(code, layer)
        menu.addAction("Rename…" if own else "Name this action…", lambda: self._ask_name(code, layer))
        if own:
            menu.addAction("Remove name", lambda: self._emit_name(code, "", layer))
        return menu

    def _show_name_menu(self, pos) -> None:
        item = self.list.itemAt(pos)
        code = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        layer = item.data(NAME_LAYER_ROLE) if item is not None else None
        menu = self.build_name_menu(int(code), -1 if layer is None else int(layer)) if code is not None else None
        if menu is not None:
            menu.exec(self.list.viewport().mapToGlobal(pos))
            menu.deleteLater()

    def _ask_name(self, code: int, layer: int = -1) -> None:
        name, ok = QInputDialog.getText(
            self, "Name this action",
            f"Your name for {builtin_description(code)}, shown "
            + ("everywhere it is used" if layer < 0 else f"only on layer {layer}") + " (empty = no name of your own):",
            text=self._own_name(code, layer),
        )
        if ok:
            self._emit_name(code, name, layer)

    def note_recent(self, code: int) -> None:
        code &= 0xFFFF
        self._recent = [code] + [c for c in self._recent if c != code]
        self._recent = self._recent[:RECENT_LIMIT]
        self._save_recent()
        if self._current_key == ("recent",) and not self.search.text().strip():
            self._refresh_list()

    def set_recent(self, codes: Sequence[int]) -> None:
        self._recent = [c for c in codes if self._only is None or self._only(c) is None]
        if self._current_key == ("recent",):
            self._refresh_list()

    def catalog(self) -> List[KeyAction]:
        return list(self._catalog)

    def recent_codes(self) -> List[int]:
        return list(self._recent)

    def shown_codes(self) -> List[int]:
        return [
            int(self.list.item(i).data(Qt.ItemDataRole.UserRole))
            for i in range(self.list.count())
            if self.list.item(i).data(Qt.ItemDataRole.UserRole) is not None
        ]

    def select(self, *key: str) -> bool:
        """Select a tree entry, e.g. select('list', 'Mouse') or select('layers')."""
        it = self._find_tree_item(tuple(key))
        if it is not None:
            self.tree.setCurrentItem(it)
            return True
        return False

    def _browse_shortcut(self) -> None:
        self._browse("page", next((i for i, (t, _w) in enumerate(self._pages) if t.startswith("Shortcut")), 0))

    # ---- tree -------------------------------------------------------------
    def _rebuild_tree(self) -> None:
        cur = self._current_key
        self.tree.blockSignals(True)
        self.tree.clear()

        def add(parent, text: str, key: Tuple) -> QTreeWidgetItem:
            it = QTreeWidgetItem([text])
            it.setData(0, Qt.ItemDataRole.UserRole, key)
            if parent is None:
                self.tree.addTopLevelItem(it)
            else:
                parent.addChild(it)
            return it

        add(None, "★ Recent", ("recent",))
        cats: Dict[str, List[str]] = {}
        for act in self._catalog:
            subs = cats.setdefault(act.path[0], [])
            if act.path[1] and act.path[1] not in subs:
                subs.append(act.path[1])
        for cat, subs in cats.items():
            if cat == LAYERS_CATEGORY:
                add(None, "Layers", ("layers",))
                continue
            top = add(None, cat, ("list", cat))
            if cat == KEYBOARD_CATEGORY:
                add(top, "⌨ Keyboard", ("keyboard",))
            for sub in subs:
                add(top, sub, ("list", cat, sub))
        for idx, (title, w) in enumerate(self._pages):
            if not self._expert and w is getattr(self, "modtap_form", None):
                continue
            add(None, title, ("page", idx))
        self.tree.blockSignals(False)

        target = self._find_tree_item(cur) or self.tree.topLevelItem(0)
        self.tree.setCurrentItem(target)
        self._on_tree_changed(target, None)

    def _find_tree_item(self, key: Tuple) -> Optional[QTreeWidgetItem]:
        stack = [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
        while stack:
            it = stack.pop(0)
            if tuple(it.data(0, Qt.ItemDataRole.UserRole)) == key:
                return it
            stack.extend(it.child(i) for i in range(it.childCount()))
        return None

    def _on_tree_changed(self, item: Optional[QTreeWidgetItem], _prev) -> None:
        if item is None:
            return
        self._current_key = tuple(item.data(0, Qt.ItemDataRole.UserRole))
        if self.search.text():
            self.search.blockSignals(True)
            self.search.clear()
            self.search.blockSignals(False)
        self._refresh_list()

    # ---- list -------------------------------------------------------------
    def _refresh_list(self) -> None:
        self._update_layout()
        text = self.search.text().strip()
        key = self._current_key
        if not text and (key[0] == "keyboard" or key == ("list", KEYBOARD_CATEGORY)):
            self.stack.setCurrentWidget(self.keyboard)
            self.hint.hide()
            return
        if not text and key[0] == "layers":
            self.stack.setCurrentIndex(1)
            self.hint.hide()
            return
        if not text and key[0] == "page":
            self.stack.setCurrentWidget(self._pages[key[1]][1])
            self.hint.hide()
            return
        self.stack.setCurrentIndex(0)
        self.hint.setText(self._only_hint if self._only is not None else
                          "Click an action for the selected direction, or drag it onto the wheel. Greyed-out "
                          "actions need a hold, and a gesture only taps." if self._tap_only else
                          "Click an action for this turning direction. Greyed-out actions don't work with a "
                          "wheel." if self._wheel_turn else
                          "Click an action to assign it to the selected button, or drag it onto a button.")
        self.hint.setVisible(self.tiles.isHidden())
        self.list.clear()

        if text:
            matches = search_catalog(self._catalog, text)
            # an action with your own name is listed once, under that name
            mine = {a.code for a in matches if a.path[0] == MY_NAMES_CATEGORY and a.layer is None}
            matches = [a for a in matches if a.code not in mine or a.path[0] == MY_NAMES_CATEGORY]
            typed = self._typed_code(text)
            if self._is_sign(text):  # the key with "<" on it, before names that contain one
                matches.sort(key=lambda a: a.code != typed)
            for act in matches:
                self._add_item(act.label, act.code, " › ".join(p for p in act.path if p), act.layer)
            code = typed
            if code is None and self._is_sign(text):
                self._offer_sign_macro(text)
            if code is not None and all(a.code != code for a in matches):
                problem = self._only(code) if self._only is not None else None
                if problem:
                    self._add_note(problem)
                else:
                    self._add_item(f"Use “{text}”: {describe_keycode(code)}", code, "typed keycode")
            if self.list.count() == 0:
                self._add_note("No matching action. Try the Shortcut… page for key combinations."
                               if self._only is None else
                               "Nothing found. You can also type a shortcut such as ctrl+shift+t.")
            return

        if key[0] == "recent":
            if not self._recent:
                self._add_note("Actions you assign will appear here." if self._only is None else
                               "Keys you choose will appear here.")
            by_code = {}
            for act in self._catalog:
                if act.layer is None:
                    by_code.setdefault(act.code, act.label)
            for code in self._recent:
                self._add_item(by_code.get(code, describe_keycode(code)), code, "")
            return

        for act in self._catalog:
            if act.path[0] == key[1] and (len(key) < 3 or act.path[1] == key[2]):
                self._add_item(act.label, act.code, act.path[1] if len(key) < 3 else "", act.layer)

    def _add_item(self, label: str, code: int, where: str, layer: Optional[int] = None) -> None:
        own = user_action_name(code) if layer is None else ""
        if own and own not in label:
            label = f"{own} · {label}"
        text = f"{label}   [{format_keycode(code)}]" if self._expert else label
        if where:
            text += f"   · {where}"
        it = QListWidgetItem(text)
        it.setData(Qt.ItemDataRole.UserRole, code)
        it.setData(NAME_LAYER_ROLE, layer)
        human = format_human_shortcut(code)
        tip = f"{describe_keycode(code)}\nQMK: {format_keycode(code)}  (0x{code:04X})"
        if human:
            tip += f"\nShortcut: {human}"
        problem = self._misfit(code)
        if problem:
            it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEnabled & ~Qt.ItemFlag.ItemIsDragEnabled)
            tip += f"\nNot for {'turning a wheel' if self._wheel_turn else 'gestures'}: {problem}."
        it.setToolTip(plain(tip))
        self.list.addItem(it)

    def _is_sign(self, text: str) -> bool:
        """One sign to look up on the computer's keyboard. With US, everything stays as typed."""
        return self.keyboard.view.layout_key != US and len(text) == 1 and not (text.isascii() and text.isalnum())

    def _offer_sign_macro(self, sign: str) -> None:
        name = LAYOUTS[self.keyboard.view.layout_key].name
        if cannot_type(sign, self.keyboard.view.layout_key):
            return
        if self._only is not None or not self._macros:
            self._add_note(f"“{sign}” is on no key of its own with the layout {name}.")
            return
        it = QListWidgetItem(f"Type “{sign}” with a macro…")
        it.setData(MACRO_TEXT_ROLE, sign)
        it.setToolTip(plain(f"With the layout {name}, “{sign}” needs {'Option' if platform_support.IS_MACOS else 'AltGr'}. "
                            "A macro can press that too."))
        self.list.addItem(it)

    def _add_note(self, text: str) -> None:
        it = QListWidgetItem(text)
        it.setFlags(Qt.ItemFlag.NoItemFlags)
        self.list.addItem(it)

    def _on_item_activated(self, item: QListWidgetItem) -> None:
        code = item.data(Qt.ItemDataRole.UserRole)
        if code is not None:
            self._choose(int(code))
        elif item.data(MACRO_TEXT_ROLE):
            self.macroTextRequested.emit(item.data(MACRO_TEXT_ROLE))

    def _typed_code(self, text: str) -> Optional[int]:
        """The keycode the search text names, as in ctrl+c, KC_VOLU or 0x0106."""
        if self._only is not None and len(text) == 1 and text.isdigit():
            text = f"KC_{text}"  # the key 5, not the keycode 5 (which is B)
        if self._is_sign(text):
            return code_of_sign(text, self.keyboard.view.layout_key)
        try:
            return parse_keycode(text)
        except ValueError:
            return None

    def _apply_first_match(self) -> None:
        text = self.search.text().strip()
        if not text:
            return  # the list may hold what an earlier search left
        if self._only is not None:  # "a" is the key A, not the first action with an a in it
            code = self._typed_code(text)
            if code is not None:
                self._choose(code)
                return
        for i in range(self.list.count()):
            item = self.list.item(i)
            code = item.data(Qt.ItemDataRole.UserRole)
            if code is not None and item.flags() & Qt.ItemFlag.ItemIsEnabled:
                self._choose(int(code))
                return
        if self.list.count() and self.list.item(0).data(MACRO_TEXT_ROLE):
            self._on_item_activated(self.list.item(0))

    def set_tap_only(self, on: bool, wheel_turn: bool = False) -> None:
        """A gesture cell or a wheel's turning direction is selected: actions that need a hold, or
        that the firmware can't do there, are greyed out and refused."""
        if (on, wheel_turn) == (self._tap_only, self._wheel_turn):
            return
        self._tap_only, self._wheel_turn = on, wheel_turn
        self._refresh_list()

    def _misfit(self, code: int) -> Optional[str]:
        if self._wheel_turn:
            return wheel_turn_problem(code, self._layer_step)
        return gesture_tap_problem(code) if self._tap_only else None

    def _choose(self, code: int) -> None:
        problem = self._misfit(code)
        if problem:
            self.hint.setText(
                f"{describe_keycode(code)} doesn't work when a wheel turns: {problem}." if self._wheel_turn else
                f"A gesture only taps its action: {describe_keycode(code)} won't work there ({problem}).")
            self.hint.show()
            return
        problem = self._only(code) if self._only is not None else None
        if problem:
            self.hint.setText(problem)
            self.hint.show()
            return
        self.keycodeChosen.emit(code)
        if not self._expert:
            self.go_home()

    # ---- recent persistence ----------------------------------------------
    def _load_recent(self) -> List[int]:
        if not self._recent_path or not self._recent_path.exists():
            return []
        try:
            data = json.loads(self._recent_path.read_text())
            return [int(c) & 0xFFFF for c in data][:RECENT_LIMIT]
        except (ValueError, TypeError, OSError):
            return []

    def _save_recent(self) -> None:
        if not self._recent_path:
            return
        try:
            make_private(self._recent_path.parent)
            self._recent_path.write_text(json.dumps(self._recent))
        except OSError:
            pass
