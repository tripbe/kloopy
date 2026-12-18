"""Supported Ploopy device definitions (A+, Adept, Nano 2; Classic, Thumb, Mouse experimental)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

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
    factory_keymap: Tuple[Tuple[int, ...], ...]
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
    (0x00D1, 0x00D4, 0x00D5, 0x7E01, 0x00D2, 0x00D3),  # L0 Base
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

NANO2_FACTORY_KEYMAP: Tuple[Tuple[int, ...], ...] = ((0x7E01,),) + tuple((0x0001,) for _ in range(7))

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
    """File name build-firmware.sh produces for this model's custom firmware."""
    kb = CUSTOM_FW_KEYBOARDS.get(model.model_id, "")
    return f"{kb.replace('/', '_')}_kde_custom.uf2" if kb else ""


def model_for_usb(vid: int, pid: int) -> Optional[DeviceModel]:
    for m in ALL_MODELS:
        if m.matches_usb(vid, pid):
            return m
    return None
