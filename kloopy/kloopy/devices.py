"""Supported Ploopy device definitions (A+, Adept, Nano 2; Classic, Thumb, Mouse experimental)."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Dict, List, Optional, Sequence, Tuple

from . import firmware_catalog
from .keycodes import (
    APLUS_BUTTONS,
    ButtonSpec,
    DEFAULT_LAYER_NAMES,
    FACTORY_KEYMAP,
    KDE_LAYER3_PRESET,
    QK_LALT,
    QK_LCTL,
    QK_LGUI,
)

PLOOPY_VID = 0x5043


@dataclass(frozen=True)
class DeviceModel:
    model_id: str
    name: str
    short_name: str
    vid: int
    pids: Tuple[int, ...]
    cols: int
    default_layer_count: int
    buttons: Tuple[ButtonSpec, ...]
    layer_names: Tuple[str, ...]
    factory_keymap: Tuple[Tuple[int, ...], ...]  # with Kloopy's firmware
    kde_layer_index: int
    kde_trigger_col: int
    kde_layer_preset: Tuple[int, ...]
    via_vendor_product_id: int
    custom_keycode_base: int  # 0x7E40 for A+ (SAFE_RANGE), 0x7E00 for Adept (QK_KB_0)
    # Our KDE custom firmware (firmware/common) exists for this model
    supports_custom_fw: bool = False
    # Hardware facts (from keyboards/ploopyco/<board>), shown in the Build & Flash dialog
    sensor: str = ""
    sensor_dpi_range: Tuple[int, int] = (100, 12000)
    has_wheels: bool = False
    has_leds: bool = False
    # VAL_INFO device type the custom firmware reports (PK_DEVICE_* in ploopy_kde.h)
    fw_device_type: int = 0
    # lower-case words in the USB product name that identify this model
    name_keys: Tuple[str, ...] = ()
    # firmware builds, but has not been tested on real hardware
    experimental: bool = False
    # has a scroll wheel the stock board code drives (optical encoder)
    has_encoder_wheel: bool = False
    # Experimental "gestures per layer" firmware: the first of 8 virtual button-map cells,
    # one per gesture direction (E, SE, S, SW, W, NW, N, NE); -1 = none. See
    # with_gesture_cells().
    gesture_cells_col: int = -1
    # For the left hand: the button on the other side of each real button; () = no left-hand mode
    mirror_cols: Tuple[int, ...] = ()
    # Where Ploopy's own firmware has another key on layer 0: (cell, keycode)
    stock_keys: Tuple[Tuple[int, int], ...] = ()

    @property
    def real_cols(self) -> int:
        """Button-map cells that are real buttons (or wheels), without gesture cells."""
        return self.cols if self.gesture_cells_col < 0 else self.gesture_cells_col

    def is_gesture_cell(self, col: int) -> bool:
        return 0 <= self.gesture_cells_col <= col < self.gesture_cells_col + 8

    def fit_row(self, row: List[int], layer: int) -> List[int]:
        """A button-map row for this model: cut to its cells, or filled up from the factory
        row (a backup or profile from the firmware without gesture cells)."""
        out = list(row[: self.cols])
        if len(out) < self.cols:
            factory = self.factory_keymap_list(layer + 1)[layer]
            out.extend(factory[len(out):])
        return out

    def matches_usb(self, vid: int, pid: int) -> bool:
        return vid == self.vid and pid in self.pids

    def matches_name(self, name: str) -> bool:
        low = name.lower()
        if "ploopy" not in low:
            return False
        if self.model_id == "aplus":
            return "a+" in low or "aplus" in low
        if self.model_id == "adept":
            return "adept" in low or "madromys" in low
        if self.model_id == "nano2":
            return "nano 2" in low or "nano_2" in low or "nano2" in low
        return any(k in low for k in self.name_keys)

    def factory_keymap_list(self, layer_count: Optional[int] = None) -> List[List[int]]:
        n = layer_count or self.default_layer_count
        rows = [list(r) for r in self.factory_keymap[:n]]
        while len(rows) < n:
            rows.append([0x0001] * self.cols)
        return rows


# ---------------------------------------------------------------------------
# Ploopy A+ Trackball (8 buttons/wheels, VIA 8 layers, PID 0x81DB)
# ---------------------------------------------------------------------------

MODEL_APLUS = DeviceModel(
    model_id="aplus",
    name="Ploopy A+ Trackball",
    short_name="Ploopy A+",
    vid=PLOOPY_VID,
    pids=(0x81DB,),
    cols=8,
    default_layer_count=8,
    buttons=APLUS_BUTTONS,
    layer_names=DEFAULT_LAYER_NAMES,
    mirror_cols=(5, 4, 3, 2, 1, 0, 7, 6),
    factory_keymap=tuple(tuple(r) for r in FACTORY_KEYMAP),
    kde_layer_index=3,
    kde_trigger_col=2,  # Button 5 (Top Mid-Left)
    kde_layer_preset=tuple(KDE_LAYER3_PRESET),
    via_vendor_product_id=(PLOOPY_VID << 16) | 0x81DB,
    custom_keycode_base=0x7E40,
    supports_custom_fw=True,
    sensor="PMW3360",
    sensor_dpi_range=(100, 12000),
    has_wheels=True,
    has_leds=True,
    fw_device_type=0x01,
)


# ---------------------------------------------------------------------------
# Ploopy Adept Trackball / Madromys (6 buttons, VIA 8 layers, PID 0x5C47)
# Verified against qmk/qmk_firmware keyboards/ploopyco/madromys/info.json
# and keymaps/default/keymap.c:
#   LAYOUT( MS_BTN4, MS_BTN5, DRAG_SCROLL, MS_BTN2, MS_BTN1, MS_BTN3 )
# ---------------------------------------------------------------------------

ADEPT_BUTTONS: Tuple[ButtonSpec, ...] = (
    ButtonSpec(0, "Bottom Left", "Lower Left (L-Click)", 0x00D1),
    ButtonSpec(1, "Top Left", "Top Outer Left (Btn 4)", 0x00D4),
    ButtonSpec(2, "Top Mid-Left", "Top Inner Left (Btn 5)", 0x00D5),
    ButtonSpec(3, "Top Mid-Right", "Top Inner Right (Drag Scroll)", 0x7E01),
    ButtonSpec(4, "Top Right", "Top Outer Right (R-Click)", 0x00D2),
    ButtonSpec(5, "Bottom Right", "Lower Right (M-Click)", 0x00D3),
)

ADEPT_LAYER_NAMES: Tuple[str, ...] = (
    "L0: Base",
    "L1: KDE Linux",
    "L2: Custom 2",
    "L3: Custom 3",
    "L4: Custom 4",
    "L5: Custom 5",
    "L6: Custom 6",
    "L7: Custom 7",
)

ADEPT_FACTORY_KEYMAP: Tuple[Tuple[int, ...], ...] = (
    (0x00D1, 0x00D4, 0x00D5, 0x7E45, 0x00D2, 0x00D3),  # L0 Base
    (0x0001, 0x0001, 0x0001, 0x0001, 0x0001, 0x0001),
    (0x0001, 0x0001, 0x0001, 0x0001, 0x0001, 0x0001),
    (0x0001, 0x0001, 0x0001, 0x0001, 0x0001, 0x0001),
    (0x0001, 0x0001, 0x0001, 0x0001, 0x0001, 0x0001),
    (0x0001, 0x0001, 0x0001, 0x0001, 0x0001, 0x0001),
    (0x0001, 0x0001, 0x0001, 0x0001, 0x0001, 0x0001),
    (0x0001, 0x0001, 0x0001, 0x0001, 0x0001, 0x0001),
)

ADEPT_KDE_PRESET: Tuple[int, ...] = (
    QK_LGUI | 0x001A,             # col 0: Meta+W (Overview)
    QK_LCTL | QK_LGUI | 0x0050,   # col 1: Ctrl+Meta+Left (Prev Desktop)
    0x0001,                       # col 2: KC_TRNS (Btn 5 stays toggle/hold)
    QK_LCTL | QK_LGUI | 0x004F,   # col 3: Ctrl+Meta+Right (Next Desktop)
    QK_LALT | 0x003D,             # col 4: Alt+F4 (Close Window)
    QK_LALT | 0x002C,             # col 5: Alt+Space (KRunner)
)

MODEL_ADEPT = DeviceModel(
    model_id="adept",
    name="Ploopy Adept Trackball",
    short_name="Ploopy Adept",
    vid=PLOOPY_VID,
    pids=(0x5C47,),
    cols=6,
    default_layer_count=8,
    buttons=ADEPT_BUTTONS,
    layer_names=ADEPT_LAYER_NAMES,
    factory_keymap=ADEPT_FACTORY_KEYMAP,
    kde_layer_index=1,
    kde_trigger_col=2,  # Top Mid-Left (Btn 5)
    kde_layer_preset=ADEPT_KDE_PRESET,
    via_vendor_product_id=(PLOOPY_VID << 16) | 0x5C47,
    custom_keycode_base=0x7E00,
    supports_custom_fw=True,  # firmware/adept_kde
    sensor="PMW3360",
    sensor_dpi_range=(100, 12000),
    fw_device_type=0x03,
    stock_keys=((3, 0x7E01),),
)

# ---------------------------------------------------------------------------
# Ploopy Nano 2 (one optional button, PAW3222 sensor, no wheels / LEDs, PID 0x4CE5)
# Verified against keyboards/ploopyco/nano_2 (info.json, rev2_003/keyboard.json):
#   single direct pin GP17, stock keymap LAYOUT( DRAG_SCROLL ).
# The KDE custom firmware maps the button to PKC_DRAG_SCROLL_TD (0x7E4A).
# ---------------------------------------------------------------------------

NANO2_BUTTONS: Tuple[ButtonSpec, ...] = (
    ButtonSpec(0, "Button", "Single Button (Drag Scroll)", 0x7E01),
)

NANO2_LAYER_NAMES: Tuple[str, ...] = (
    "L0: Base",
    "L1: Custom 1",
    "L2: Custom 2",
    "L3: Custom 3",
    "L4: Custom 4",
    "L5: Custom 5",
    "L6: Custom 6",
    "L7: Custom 7",
)

NANO2_FACTORY_KEYMAP: Tuple[Tuple[int, ...], ...] = ((0x7E4A,),) + tuple((0x0001,) for _ in range(7))

MODEL_NANO2 = DeviceModel(
    model_id="nano2",
    name="Ploopy Nano 2 Trackball",
    short_name="Ploopy Nano 2",
    vid=PLOOPY_VID,
    pids=(0x4CE5,),
    cols=1,
    default_layer_count=8,
    buttons=NANO2_BUTTONS,
    layer_names=NANO2_LAYER_NAMES,
    factory_keymap=NANO2_FACTORY_KEYMAP,
    kde_layer_index=1,
    kde_trigger_col=0,
    kde_layer_preset=(0x0001,),
    via_vendor_product_id=(PLOOPY_VID << 16) | 0x4CE5,
    custom_keycode_base=0x7E40,
    supports_custom_fw=True,
    sensor="PAW3222",
    sensor_dpi_range=(480, 4020),
    fw_device_type=0x02,
    stock_keys=((0, 0x7E01),),
)


# ---------------------------------------------------------------------------
# Experimental: RP2040 Classic, Thumb and Mouse. The firmware builds (firmware/
# {classic,thumb,mouse}_kde); not yet tested on a real device. Button order and
# defaults from keyboards/ploopyco/<board> (keyboard.json layout + stock keymap);
# ButtonSpec.col is the matrix column, which is what VIA's keymap uses.
# ---------------------------------------------------------------------------

_BTN1, _BTN2, _BTN3, _BTN4, _BTN5 = 0x00D1, 0x00D2, 0x00D3, 0x00D4, 0x00D5
_DPI = 0x7E47  # PKC_BLINKY_DPI_CONFIG
_TRNS = 0x0001


def _layers(n: int) -> Tuple[str, ...]:
    return ("L0: Base", "L1: KDE Linux") + tuple(f"L{i}: Custom {i}" for i in range(2, n))


def _keymap(base: Tuple[int, ...]) -> Tuple[Tuple[int, ...], ...]:
    return (base,) + tuple((_TRNS,) * len(base) for _ in range(7))


CLASSIC_BUTTONS: Tuple[ButtonSpec, ...] = (
    ButtonSpec(0, "Left", "Left (L-Click)", _BTN1),
    ButtonSpec(1, "Middle", "Middle (M-Click)", _BTN3),
    ButtonSpec(2, "Right", "Right (R-Click)", _BTN2),
    ButtonSpec(3, "Back", "Lower Left (Btn 4)", _BTN4),
    ButtonSpec(4, "Forward", "Lower Right (Btn 5)", _BTN5),
)

THUMB_BUTTONS: Tuple[ButtonSpec, ...] = (
    ButtonSpec(0, "Back", "Outer Left (Btn 4)", _BTN4),
    ButtonSpec(1, "DPI", "DPI Button", _DPI),
    ButtonSpec(2, "Left", "Left (L-Click)", _BTN1),
    ButtonSpec(3, "Middle", "Middle (M-Click)", _BTN3),
    ButtonSpec(4, "Right", "Right (R-Click)", _BTN2),
    ButtonSpec(5, "Forward", "Outer Right (Btn 5)", _BTN5),
)

MOUSE_BUTTONS: Tuple[ButtonSpec, ...] = (
    ButtonSpec(0, "Left", "Left (L-Click)", _BTN1),
    ButtonSpec(1, "Middle", "Wheel Press (M-Click)", _BTN3),
    ButtonSpec(2, "Right", "Right (R-Click)", _BTN2),
    ButtonSpec(3, "Back", "Side Rear (Btn 4)", _BTN4),
    ButtonSpec(4, "Forward", "Side Front (Btn 5)", _BTN5),
    ButtonSpec(5, "Paste", "Front Right (Ctrl+V)", 0x0119),
    ButtonSpec(6, "Copy", "Front Left (Ctrl+C)", 0x0106),
    ButtonSpec(7, "DPI", "DPI Button", _DPI),
)


def _experimental(
    model_id: str, name: str, short: str, pid: int, buttons: Tuple[ButtonSpec, ...],
    fw_type: int, name_keys: Tuple[str, ...], trigger_col: int,
) -> DeviceModel:
    base = tuple(b.default_rh for b in sorted(buttons, key=lambda b: b.col))
    return DeviceModel(
        model_id=model_id,
        name=name,
        short_name=short,
        vid=PLOOPY_VID,
        pids=(pid,),
        cols=len(buttons),
        default_layer_count=8,
        buttons=buttons,
        layer_names=_layers(8),
        factory_keymap=_keymap(base),
        kde_layer_index=1,
        kde_trigger_col=trigger_col,
        kde_layer_preset=(_TRNS,) * len(buttons),
        via_vendor_product_id=(PLOOPY_VID << 16) | pid,
        custom_keycode_base=0x7E00,  # QK_KB_0: DPI_CONFIG, DRAG_SCROLL (ploopyco.h)
        supports_custom_fw=True,
        sensor="PMW3360",
        sensor_dpi_range=(100, 12000),
        fw_device_type=fw_type,
        name_keys=name_keys,
        experimental=True,
        has_encoder_wheel=True,
    )


MODEL_CLASSIC = _experimental(
    "classic", "Ploopy Classic Trackball", "Ploopy Classic", 0x5442, CLASSIC_BUTTONS, 0x04,
    ("classic",), trigger_col=4,
)
MODEL_THUMB = _experimental(
    "thumb", "Ploopy Thumb Trackball", "Ploopy Thumb", 0x5C46, THUMB_BUTTONS, 0x05,
    ("thumb",), trigger_col=5,
)
MODEL_MOUSE = _experimental(
    "mouse", "Ploopy Mouse", "Ploopy Mouse", 0x4D6F, MOUSE_BUTTONS, 0x06,
    ("ploopy mouse",), trigger_col=4,
)

ALL_MODELS: Tuple[DeviceModel, ...] = (
    MODEL_APLUS, MODEL_ADEPT, MODEL_NANO2, MODEL_CLASSIC, MODEL_THUMB, MODEL_MOUSE,
)
MODELS_BY_ID: Dict[str, DeviceModel] = {m.model_id: m for m in ALL_MODELS}


# QMK keyboard target per model that has the KDE custom firmware (keymap "kde_custom"),
# from the product catalogue firmware/targets.json
CUSTOM_FW_KEYBOARDS: Dict[str, str] = {
    tid: t.keyboard for tid, t in firmware_catalog.TARGETS.items()
}


def custom_uf2_name(model: DeviceModel) -> str:
    """File name of the user's own build of this model's firmware (build-firmware.sh)."""
    target = firmware_catalog.target_for(model.model_id)
    return target.uf2_name() if target else ""


# Gesture directions in firmware order (pk_gesture_direction: East first, clockwise on screen)
GESTURE_ARROWS: Tuple[str, ...] = ("\u2192", "\u2198", "\u2193", "\u2199", "\u2190", "\u2196", "\u2191", "\u2197")
GESTURE_DIRECTION_NAMES: Tuple[str, ...] = (
    "East", "South-East", "South", "South-West", "West", "North-West", "North", "North-East",
)
# The firmware's default gestures (ploopy_kde.c, and layer 0's gesture cells in the
# "gestures per layer" build): next desktop, paste, copy, cut, previous desktop, undo,
# play/pause, redo
DEFAULT_GESTURE_KEYCODES: Tuple[int, ...] = (
    0x094F, 0x0119, 0x0106, 0x011B, 0x0950, 0x011D, 0x00AE, 0x031D,
)
# Models whose firmware has the experimental "gestures per layer" build option
LAYER_GESTURE_MODELS: Tuple[str, ...] = ("nano2", "aplus", "adept")


KC_TRNS = 0x0001


def key_in_effect(rows: Sequence[Sequence[int]], layer: int, col: int, base: int = 0) -> Tuple[int, int]:
    """(keycode, the layer it comes from) of a press with `layer` on top: a transparent key does what the next
    layer below has that is ON, as in QMK. Kloopy knows only the top layer; the others are taken to be off, as
    layers are switched on top of layer 0. base: 1 on an A+ with the older left-hand setting, whose layer 1 is
    always on (way_out.base_layer). Below layer 0 there is nothing: 0."""
    layer = min(max(layer, 0), len(rows) - 1)
    for i in sorted({i for i in (layer, base, 0) if i <= layer}, reverse=True):
        code = rows[i][col] if col < len(rows[i]) else 0
        if code != KC_TRNS:
            return code, i
    return 0, 0


def layer_gesture_codes(cells_by_layer: Sequence[Sequence[int]], layer: int, base: int = 0) -> List[int]:
    """The 8 gesture actions with `layer` on top, from each layer's 8 gesture cells. Used by the Gestures tab
    and the on-screen guide."""
    if not cells_by_layer:
        return [0] * 8
    layer = layer if 0 <= layer < len(cells_by_layer) else 0
    return [key_in_effect(cells_by_layer, layer, d, base)[0] for d in range(8)]


def names_in_effect(rows: Sequence[Sequence[int]], layer: int,
                    names: Dict[int, Dict[int, str]], base: int = 0) -> Dict[int, str]:
    """Column → the user's layer-only name of the action there with `layer` on top: a transparent cell has
    the name from the layer its action comes from."""
    out: Dict[int, str] = {}
    if not rows or not names:
        return out
    layer = layer if 0 <= layer < len(rows) else 0
    for col in range(len(rows[layer])):
        kc, src = key_in_effect(rows, layer, col, base)
        name = names.get(src, {}).get(kc)
        if name:
            out[col] = name
    return out


def buttons_only(model: DeviceModel) -> DeviceModel:
    """The model without gesture cells, for a picture of the real buttons."""
    return MODELS_BY_ID.get(model.model_id, model) if model.gesture_cells_col >= 0 else model


def with_gesture_cells(model: DeviceModel) -> DeviceModel:
    """The model as the experimental "gestures per layer" firmware presents it: 8 virtual
    button-map cells after the real buttons, one per gesture direction. Layer 0 starts with
    the default gestures, the other layers transparent (as the firmware's keymap.c)."""
    if model.gesture_cells_col >= 0:
        return model
    first = model.cols
    cells = tuple(
        ButtonSpec(first + i, f"Gesture {GESTURE_ARROWS[i]}", f"Gesture {GESTURE_DIRECTION_NAMES[i]}",
                   DEFAULT_GESTURE_KEYCODES[i])
        for i in range(8)
    )
    factory = tuple(
        tuple(row) + (DEFAULT_GESTURE_KEYCODES if layer == 0 else (0x0001,) * 8)
        for layer, row in enumerate(model.factory_keymap)
    )
    return replace(model, cols=first + 8, buttons=model.buttons + cells, factory_keymap=factory,
                   gesture_cells_col=first)


def model_for_usb(vid: int, pid: int) -> Optional[DeviceModel]:
    for m in ALL_MODELS:
        if m.matches_usb(vid, pid):
            return m
    return None
