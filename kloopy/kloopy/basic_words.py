"""Basic mode's plain words for layers, wheels and gestures: what a layer is called in an action's name, how one
gets onto a layer and back, and what a wheel does when it turns. No key codes, layer numbers or firmware names.

Ploopy's own sheet for the A+ is the measure: every layer named by what it is for, and "Turn:" and "Press:" as two
lines under a wheel.
"""

from __future__ import annotations

from typing import List, Optional, Sequence, Tuple

from .custom_channel import (
    WHEEL_MODE_CUSTOM_KEYS, WHEEL_MODE_DISABLED, WHEEL_MODE_HORIZ_ARROWS, WHEEL_MODE_HORIZ_SCROLL, WHEEL_MODE_INHERIT,
    WHEEL_MODE_VERT_ARROWS, WHEEL_MODE_VERT_SCROLL, WHEEL_MODE_VOLUME,
)
from .keycodes import LAYER_DOWN, LAYER_UP, QK_MO, QK_TG, QK_TO, QK_TT
from .way_out import GESTURE_KEYS, TRANSPARENT, _Walk, base_layer

# the eight directions of a flick, in the firmware's order (east first, then clockwise)
FLICKS = ("right", "down-right", "down", "down-left", "left", "up-left", "up", "up-right")
# the A+'s own setting keys, as Ploopy's sheet explains them
SETTING_KEYS = {
    0x7E40: "Swap the buttons for the other hand",
    0x7E41: "Up and down wheel: scroll or arrow keys",
    0x7E42: "Sideways wheel: scroll or arrow keys",
    0x7E43: "Scroll with the ball: hold, or press once",
    0x7E46: "LED brightness",
}
SETTING_LABELS = {
    0x7E40: "Other\nhand",
    0x7E41: "↑ ↓ keys\non / off",
    0x7E42: "← → keys\non / off",
    0x7E43: "Hold or\npress",
    0x7E46: "LED\nbrightness",
    0x0000: "Nothing",
    0x7E44: "Gestures\n(hold)",
    0x7E4A: "Scroll,\n2× locks",
    0x7E00: "Pointer\nspeed",
    0x7E47: "Pointer\nspeed",
}

_layers: List[str] = []


def set_layer_names(names: Sequence[str]) -> None:
    """The layers' names as the tabs show them ("Base", "Control", "Custom 3")."""
    _layers[:] = [str(n) for n in names]


def layer_word(layer: int) -> str:
    """"Control layer", "Base layer", "layer 3"."""
    name = _layers[layer] if 0 <= layer < len(_layers) else ""
    return f"{name} layer" if name and not name.lower().endswith("layer") else name or f"layer {layer}"


def _layer_key(code: int) -> Optional[Tuple[str, int]]:
    for kind, first in (("to", QK_TO), ("hold", QK_MO), ("toggle", QK_TG), ("tap", QK_TT)):
        if first <= code < first + 0x20:
            return kind, code - first
    return None


def layer_key_name(code: int) -> Optional[str]:
    """A layer key in words; None for any other key."""
    key = _layer_key(code)
    if key is None:
        return None
    kind, layer = key
    word = layer_word(layer)
    if kind == "toggle":
        return f"{word} on / off"
    if kind == "hold":
        return f"{word} while held"
    if kind == "tap":
        return f"{word} while held, tap to keep it"
    return f"Go to the {word}"


def layer_key_label(code: int) -> Optional[str]:
    """The same for the picture: two short lines."""
    key = _layer_key(code)
    if key is None:
        return None
    kind, layer = key
    name = _layers[layer] if 0 <= layer < len(_layers) and _layers[layer] else f"Layer {layer}"
    return {"toggle": f"{name}\non / off", "hold": f"{name}\nwhile held", "tap": f"{name}\nwhile held"}.get(
        kind, f"Go to\n{name}")


def wheel_turn_words(cfg, layer: int, right: bool, name_of=None) -> str:
    """What turning a wheel of the A+ does on `layer`: "scrolls up and down". cfg None: Ploopy's firmware."""
    if cfg is None:
        if layer == 2:
            return "changes the volume"
        return "scrolls up and down" if right == (layer == 1) else "scrolls sideways"
    side = "right" if right else "left"
    wl = cfg.wheels.layers[max(0, min(7, layer))]
    if getattr(wl, f"{side}_mode") == WHEEL_MODE_INHERIT:
        wl = cfg.wheels.layers[1 if cfg.hardware.left_handed else 0]
    mode = getattr(wl, f"{side}_mode")
    fixed = {
        WHEEL_MODE_VERT_SCROLL: "scrolls up and down",
        WHEEL_MODE_HORIZ_SCROLL: "scrolls sideways",
        WHEEL_MODE_VERT_ARROWS: "presses the up and down arrow keys",
        WHEEL_MODE_HORIZ_ARROWS: "presses the left and right arrow keys",
        WHEEL_MODE_VOLUME: "changes the volume",
        WHEEL_MODE_DISABLED: "does nothing",
    }
    if mode in fixed:
        return fixed[mode]
    if mode == WHEEL_MODE_CUSTOM_KEYS:
        cw, ccw = getattr(wl, f"{side}_cw"), getattr(wl, f"{side}_ccw")
        if {cw, ccw} == {LAYER_UP, LAYER_DOWN}:
            return "goes through the layers"
        if name_of is not None:
            return f"↻ {name_of(cw)} · ↺ {name_of(ccw)}"
    return "scrolls"


def button_words(model, col: int) -> str:
    """"the left wheel", "button 3": what one presses."""
    name = model.buttons[col].name if col < len(model.buttons) else ""
    if "Wheel" in name:
        return f"the {name.split()[0].lower()} wheel"
    return "the button" if model.real_cols == 1 else f"button {col + 1}"


def _join(parts: List[str]) -> str:
    parts = list(dict.fromkeys(parts))
    for verb in ("press", "hold"):
        if {f"{verb} the left wheel", f"{verb} the right wheel"} <= set(parts):
            parts = [f"{verb} a wheel"] + [p for p in parts if not p.endswith(" wheel")]
    return parts[0] if len(parts) == 1 else ", or ".join(parts[:3])


def layer_ways(keymap: Sequence[Sequence[int]], model, cfg, layer: int) -> Tuple[str, str]:
    """(how one gets onto `layer`, how one gets back), each as the end of a sentence; "" when there is none.
    Only what one press from the base layer does: detours are left to the ways-out check."""
    base = base_layer(model, cfg)
    if layer == base or not 0 <= layer < len(keymap):
        return "", ""
    walk = _Walk(keymap, model, cfg)
    start = {base} - {0}
    into: List[str] = []
    back: List[str] = []
    held = False

    def scan(on, find):
        for col in walk.buttons:
            for code in walk.codes(on, [col]):
                find(code, f"press {button_words(model, col)}", f"hold {button_words(model, col)}")
        if walk.cells and walk.makes_gestures(on):
            for cell in walk.cells:
                for code in walk.codes(on, [cell]):
                    flick = FLICKS[cell - model.gesture_cells_col]
                    find(code, f"flick {flick}", f"flick {flick}")
        if {LAYER_UP, LAYER_DOWN} & set(walk.wheel_codes(on)):
            find(LAYER_UP, "turn a wheel", "turn a wheel")

    def find_in(code, press, hold):
        nonlocal held
        key = _layer_key(code)
        if code in (LAYER_UP, LAYER_DOWN) and layer in walk.used and layer >= walk.first:
            into.append(press)
        elif key and key[1] == layer:
            if key[0] in ("hold", "tap"):
                held = True
                into.append(hold)
            else:
                into.append(press)

    def find_back(code, press, _hold):
        key = _layer_key(code)
        if code in (LAYER_UP, LAYER_DOWN) or (key and (key == ("toggle", layer) or key[0] == "to" and key[1] != layer)):
            back.append(press)

    scan(start, find_in)
    scan(start | {layer}, find_back)
    if held and not back:
        back.append("let go")
    return _join(into), _join(back)


def layer_sentence(keymap, model, cfg, layer: int) -> str:
    """One line under the tabs: how to get onto this layer and back."""
    base = base_layer(model, cfg)
    if layer == base:
        return "The layer your trackball starts on."
    into, back = layer_ways(keymap, model, cfg, layer)
    if not into:
        return "Nothing leads to this layer yet. Give a button on the first layer “Go to a layer…”."
    return f"Get here: {into}. " + (f"Back: {back}." if back else "Nothing leads back yet.")


def hold_words(code: int) -> str:
    """What holding a button does, for the keys that start gestures: "flick the ball for a gesture"."""
    if code in GESTURE_KEYS[:2]:
        return "flick the ball for a gesture"
    return ""


def is_empty(row: Sequence[int]) -> bool:
    return all(code in (0, TRANSPARENT) for code in row)


