"""Left-hand mode of the A+: the user's own layout, mirrored. Pure functions, nothing is written here.

Every layer's buttons and both wheels change sides, so that the thumb finds the same action. Pairs
with a direction (Back and Forward, previous and next desktop) keep their left-to-right order.
Mirroring twice gives the layout back. Gestures are directions on the screen and stay.

The trackball remembers `hardware.mirrored`. The older way, still understood by the firmware, is
`hardware.left_handed`: layer 1 as the base layer. `left_layer_to_base` turns that into a mirrored
layout, after which layer 1 is a layer like any other.
"""

from __future__ import annotations

import copy
from typing import List, NamedTuple, Optional, Sequence, Tuple

from .custom_channel import (
    DEFAULT_LAYER_HS, WHEEL_MODE_DISABLED, WHEEL_MODE_HORIZ_SCROLL, WHEEL_MODE_INHERIT, WHEEL_MODE_VERT_SCROLL,
    WheelLayerConfig, WheelSettings, _default_wheel_layers,
)
from .keycodes import MIRROR_KEY, QK_TO, STOCK_LEFT_LAYER

_TRNS = 0x0001
_KC_RIGHT, _KC_LEFT = 0x4F, 0x50
_TWINS = {0x00D4: 0x00D5, 0x00D5: 0x00D4,  # Back, Forward (mouse buttons)
          0x00B6: 0x00B7, 0x00B7: 0x00B6,  # browser back, forward
          0x00AC: 0x00AB, 0x00AB: 0x00AC}  # previous, next track


class LayerDefaults(NamedTuple):
    keys: List[int]
    wheel: Optional[WheelLayerConfig]  # None: no wheels
    color: Optional[Tuple[int, int]]  # hue, saturation; None: no LEDs
    name: str  # as in the model's list, e.g. "L2: Control"


def _twin(kc: int) -> Optional[int]:
    """The same action in the other direction: Back/Forward, or Left/Right with the same modifiers."""
    if kc in _TWINS:
        return _TWINS[kc]
    if kc <= 0x1FFF and kc & 0xFF in (_KC_LEFT, _KC_RIGHT):
        return kc ^ _KC_LEFT ^ _KC_RIGHT
    return None


def can_mirror(model) -> bool:
    return bool(model.mirror_cols)


def mirror_row(model, row: Sequence[int]) -> List[int]:
    n = len(model.mirror_cols)
    real = [row[c] for c in model.mirror_cols]
    here = set(real)
    return [_twin(kc) if _twin(kc) in here else kc for kc in real] + list(row[n:])


def mirror_wheel(wl: WheelLayerConfig) -> WheelLayerConfig:
    return WheelLayerConfig(left_mode=wl.right_mode, left_cw=wl.right_cw, left_ccw=wl.right_ccw,
                            right_mode=wl.left_mode, right_cw=wl.left_cw, right_ccw=wl.left_ccw)


def mirror_wheels(ws: WheelSettings) -> None:
    ws.layers = [mirror_wheel(wl) for wl in ws.layers]
    ws.invert_left, ws.invert_right = ws.invert_right, ws.invert_left


def mirror_profile(model, profile) -> None:
    """Change the hand of a full profile, in place."""
    if not can_mirror(model):
        raise ValueError(f"{model.name} has no left-hand mode")
    profile.keymap = [mirror_row(model, row) for row in profile.keymap]
    if profile.custom_config is not None:
        mirror_wheels(profile.custom_config.wheels)
        profile.custom_config.hardware.mirrored = not profile.custom_config.hardware.mirrored


def left_layer_to_base(profile) -> None:
    """From layer 1 as the left-handed base layer to a mirrored layout, in place: layer 0 then does
    what layer 1 did, and layer 1 is empty. The other layers were used with the left hand already."""
    cfg, km = profile.custom_config, profile.keymap
    km[0] = [below if kc == _TRNS else kc for kc, below in zip(km[1], km[0])]
    km[1] = [_TRNS] * len(km[1])

    def key(kc: int) -> int:
        return QK_TO if kc == QK_TO | 1 else kc  # "Switch to layer 1" led to the base layer
    profile.keymap = [[key(kc) for kc in row] for row in km]
    base = copy.deepcopy(cfg.wheels.layers[1])
    for side in ("left", "right"):
        if getattr(base, f"{side}_mode") == WHEEL_MODE_INHERIT:  # from itself: it did nothing
            setattr(base, f"{side}_mode", WHEEL_MODE_DISABLED)
    cfg.wheels.layers[0], cfg.wheels.layers[1] = base, WheelLayerConfig()
    for wl in cfg.wheels.layers:
        for name in ("left_cw", "left_ccw", "right_cw", "right_ccw"):
            setattr(wl, name, key(getattr(wl, name)))
    cfg.gestures.keycodes = [key(kc) for kc in cfg.gestures.keycodes]
    cfg.extras.drag_action_keys = [key(kc) for kc in cfg.extras.drag_action_keys]
    if cfg.more is not None:
        cfg.more.dragact2_keys = [key(kc) for kc in cfg.more.dragact2_keys]
    for slot in cfg.taphold:
        for name in ("tap", "hold", "double_tap", "tap_hold"):
            setattr(slot, name, key(getattr(slot, name)))
    if cfg.long is not None:
        cfg.long.keys = [[key(kc) for kc in row] for row in cfg.long.keys]
        cfg.long.keys[0] = [new or below for new, below in zip(cfg.long.keys[1], cfg.long.keys[0])]
        cfg.long.keys[1] = [0] * 8
    for values in (cfg.leds.layer_hs, cfg.leds.layer_fx):
        values[0], values[1] = values[1], values[0]
    cfg.hardware.left_handed, cfg.hardware.mirrored = False, True


def is_old_left_layer(profile) -> bool:
    """Layer 1 is still the left-handed layout older firmware came with, never changed or used."""
    cfg = profile.custom_config
    if cfg is None or cfg.hardware.left_handed or len(profile.keymap) < 2:
        return False
    n, row, wl = len(STOCK_LEFT_LAYER), profile.keymap[1], cfg.wheels.layers[1]
    return (list(row[:n]) == STOCK_LEFT_LAYER and all(kc == _TRNS for kc in row[n:])
            and (wl.left_mode, wl.right_mode) in ((WHEEL_MODE_HORIZ_SCROLL, WHEEL_MODE_VERT_SCROLL),
                                                  (WHEEL_MODE_INHERIT, WHEEL_MODE_INHERIT)))


def layer_defaults(model, layer: int, left: bool, stock: bool = False, click_gesture: bool = False) -> LayerDefaults:
    """What a layer is like as the firmware ships it, for the chosen hand. stock: Ploopy's own
    firmware, where layer 1 is the left-handed base layer and layer 2 has the key for it.
    click_gesture: Kloopy's firmware for the Nano 2 built with "click, hold for gestures"."""
    keys = model.factory_keymap_list(layer + 1)[layer]
    if stock and layer == 0:
        for col, kc in model.stock_keys:
            keys[col] = kc
    elif click_gesture and layer == 0 and model.model_id == "nano2":
        keys[0] = 0x7E4E  # PKC_CLICK_GESTURE
    if stock and model.mirror_cols:
        if layer == 1:
            keys[:len(STOCK_LEFT_LAYER)] = STOCK_LEFT_LAYER
        elif layer == 2:
            keys[0] = MIRROR_KEY
    wheel = _default_wheel_layers()[layer] if model.has_wheels and layer < 8 else None
    if left and can_mirror(model):
        keys = mirror_row(model, keys)
        wheel = mirror_wheel(wheel) if wheel is not None else None
    name = model.layer_names[layer] if layer < len(model.layer_names) else f"L{layer}: Layer {layer}"
    if stock and model.mirror_cols and layer == 1:
        name = "L1: Base (Left)"
    return LayerDefaults(keys, wheel, DEFAULT_LAYER_HS[layer] if model.has_leds and layer < 8 else None, name)
