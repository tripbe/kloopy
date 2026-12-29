"""Finds layers a trackball can get stuck on: a button, gesture or tap/hold slot switches the
layer on for good, and nothing reachable from there switches it off again.

It plays through the layer switching like the firmware does, so detours count (a layer that
leads to another one with a way back), as do held layers, transparent buttons that fall through
to a lower layer, the A+'s wheels, and gestures, if a gesture button works on that layer. Default-layer keys (DF)
and one-shot layers don't switch a layer for good and are left out.
"""

from __future__ import annotations

from typing import Dict, FrozenSet, Iterable, List, Optional, Sequence, Set

from .custom_channel import WHEEL_MODE_CUSTOM_KEYS, WHEEL_MODE_INHERIT
from .keycodes import (
    LAYER_DOWN, LAYER_UP,
    QK_LAYER_MOD_MAX, QK_LAYER_MOD_MIN, QK_LAYER_TAP_MAX, QK_LAYER_TAP_MIN, QK_MO, QK_TG, QK_TO, QK_TT,
    layer_of_key,
)

TRANSPARENT = 0x0001
GESTURE_KEYS = (0x7E44, 0x7E4E, 0x7E57, 0x7E58)  # PKC_GESTURE, _CLICK_GESTURE, _GESTURE_LOCK, _GESTURE_ONCE
TAPHOLD_FIRST = 0x7E4F

State = FrozenSet[int]  # the layers that are on, without layer 0, which always is


def base_layer(model, cfg) -> int:
    """The layer the trackball starts on: 1 on an A+ set up for the left hand, else 0."""
    return 1 if model.model_id == "aplus" and cfg is not None and cfg.hardware.left_handed else 0


def next_layer(now: int, first: int, count: int, used: Set[int], up: bool) -> int:
    """Where layer up / down go (firmware pk_layers.h): the base layer, as 0, and the layers from
    `first` up that have a key of their own; after the last one it goes round."""
    stops = [0] + [i for i in range(first, count) if i in used]
    if now < first:
        now = 0
    if up:
        return next((s for s in stops if s > now), 0)
    return next((s for s in reversed(stops) if s < now), 0 if now else stops[-1])


class _Walk:
    def __init__(self, keymap: Sequence[Sequence[int]], model, cfg) -> None:
        self.keymap, self.model, self.cfg = keymap, model, cfg
        self.buttons = range(model.real_cols)
        self.gesture_layers = set(getattr(getattr(cfg, "more", None), "gesture_layers", ())) - {0}
        self.base = base_layer(model, cfg)
        self.first = self.base + 1  # as pk_device_first_layer(); base is 1 only with the older left-hand setting
        self.used = {i for i, row in enumerate(keymap) if any(c not in (0, TRANSPARENT) for c in row)}
        first = model.gesture_cells_col
        self.cells: List[int] = []
        # older firmware taps its one gesture table as plain keys: layer keys do nothing there
        if first >= 0 and (cfg is None or cfg.gestures.enabled):
            step = 2 if cfg is not None and cfg.gestures.four_way_only else 1
            self.cells = list(range(first, first + 8, step))

    def codes(self, on: Iterable[int], cols: Iterable[int]) -> List[int]:
        """What these columns do while the layers `on` are on, slots spelled out."""
        order = sorted((i for i in on if 0 < i < len(self.keymap)), reverse=True) + [0]
        out: List[int] = []
        for col in cols:
            code = next((self.keymap[i][col] for i in order if self.keymap[i][col] != TRANSPARENT), 0)
            slot = code - TAPHOLD_FIRST
            if 0 <= slot < 8:
                if self.cfg is not None and slot < len(self.cfg.taphold):
                    s = self.cfg.taphold[slot]
                    # slots only run these layer keys (firmware th_action)
                    out += [c for c in (s.tap, s.hold, s.double_tap, s.tap_hold)
                            if c in GESTURE_KEYS or c in (LAYER_UP, LAYER_DOWN) or any(b <= c < b + 0x20 for b in (QK_MO, QK_TG, QK_TO))]
            else:
                out.append(code)
        return out

    def wheel_codes(self, on: Iterable[int]) -> List[int]:
        """What turning the wheels sends: the top layer's setting, or the base layer's."""
        if self.cfg is None or not self.model.has_wheels:
            return []
        layers = self.cfg.wheels.layers
        top, base = layers[max(on, default=0)], layers[self.base]
        out: List[int] = []
        for side in ("left", "right"):
            wl = base if getattr(top, f"{side}_mode") == WHEEL_MODE_INHERIT else top
            if getattr(wl, f"{side}_mode") == WHEEL_MODE_CUSTOM_KEYS:
                out += [getattr(wl, f"{side}_cw"), getattr(wl, f"{side}_ccw")]
        return out

    def makes_gestures(self, on: Iterable[int]) -> bool:
        """With a gesture button, or because the ball makes gestures on the top layer by itself."""
        return max(on, default=0) in self.gesture_layers or any(
            c in GESTURE_KEYS for c in self.codes(on, self.buttons))

    def pressable(self, on: Iterable[int]) -> List[int]:
        codes = self.codes(on, self.buttons) + self.wheel_codes(on)
        if self.cells and self.makes_gestures(on):
            codes += self.codes(on, self.cells) + self.long_codes(on)
        return codes

    def long_codes(self, on: Iterable[int]) -> List[int]:
        """The long flicks in effect (firmware pk_long_key): from the top layer down, and a short action of a layer's
        own hides the long ones below it."""
        long = getattr(self.cfg, "long", None)
        if long is None or not long.on:
            return []
        order = sorted((i for i in on if 0 < i < len(self.keymap)), reverse=True) + [0]
        out: List[int] = []
        for col in self.cells:
            for i in order:
                code = long.keys[i][col - self.model.gesture_cells_col]
                if code or self.keymap[i][col] != TRANSPARENT:
                    out += [code] if code else []
                    break
        return out

    def steps(self, state: State, held: Optional[int] = None) -> Set[State]:
        """The states one press leads to; with a layer key held, one press while it is held."""
        out: Set[State] = set()
        for code in self.pressable(state if held is None else state | {held}):
            if code in (LAYER_UP, LAYER_DOWN):
                now = max(state if held is None else state | {held}, default=0)
                to = next_layer(now, self.first, len(self.keymap), self.used, code == LAYER_UP)
                out.add(frozenset({self.base, to} - {0}))
                continue
            layer = layer_of_key(code)
            if layer is None or layer >= len(self.keymap):
                continue
            if QK_TO <= code < QK_TO + 0x20:
                new = frozenset({layer} - {0})
            elif QK_TG <= code < QK_TG + 0x20 or QK_TT <= code < QK_TT + 0x20:
                new = (state ^ {layer}) - {0}
            elif held is None and (QK_MO <= code < QK_MO + 0x20 or QK_LAYER_TAP_MIN <= code <= QK_LAYER_TAP_MAX
                                   or QK_LAYER_MOD_MIN <= code <= QK_LAYER_MOD_MAX):
                out |= self.steps(state, layer)
                new = state - {layer}  # releasing the key switches its layer off, however it came on
            else:
                continue
            out.add(new - {held} if held is not None else new)
        return out


def stuck_layers(keymap: Sequence[Sequence[int]], model, cfg=None) -> Dict[int, str]:
    """Layer → why there is no way back from it. Only layers something leads to."""
    if not keymap:
        return {}
    walk = _Walk(keymap, model, cfg)
    base = base_layer(model, cfg)
    start: State = frozenset({base} - {0})
    after: Dict[State, Set[State]] = {}
    todo = [start]
    while todo:
        state = todo.pop()
        if state not in after:
            after[state] = walk.steps(state)
            todo += after[state]
    free = {s for s in after if s <= {base}}
    while True:
        more = {s for s, nxt in after.items() if s not in free and nxt & free}
        if not more:
            break
        free |= more
    out: Dict[int, str] = {}
    for state in sorted((s for s in after if s not in free), key=sorted):
        why = "no button or gesture there leads back"
        if walk.cells and not walk.makes_gestures(state) and any(
                QK_TO <= c < QK_TO + 0x20 or QK_TG <= c < QK_TG + 0x20 for c in walk.codes(state, walk.cells)):
            why = "a gesture leads on from there, but no button there starts gestures"
        elif {LAYER_UP, LAYER_DOWN} & set(walk.wheel_codes(start)) - set(walk.wheel_codes(state)):
            why = "the wheel that changes layers does something else there"
        out.setdefault(max(state), why)
    return out


def gesture_button_on(keymap, model, cfg, layer: int) -> bool:
    """Whether gestures can be made with `layer` on."""
    walk = _Walk(keymap, model, cfg)
    return bool(walk.cells) and walk.makes_gestures({layer, base_layer(model, cfg)})


def wheels_with_layer_keys(model, cfg, layer: int) -> List[str]:
    """The wheels ("left", "right") that change layers on the base layer, but not on this one."""
    if cfg is None or not model.has_wheels:
        return []
    top, base = cfg.wheels.layers[layer], cfg.wheels.layers[base_layer(model, cfg)]
    return [s for s in ("left", "right")
            if getattr(base, f"{s}_mode") == WHEEL_MODE_CUSTOM_KEYS
            and {getattr(base, f"{s}_cw"), getattr(base, f"{s}_ccw")} & {LAYER_UP, LAYER_DOWN}
            and getattr(top, f"{s}_mode") != WHEEL_MODE_INHERIT
            and not (getattr(top, f"{s}_mode") == WHEEL_MODE_CUSTOM_KEYS
                     and {getattr(top, f"{s}_cw"), getattr(top, f"{s}_ccw")} & {LAYER_UP, LAYER_DOWN})]


def usable_gesture_cells(keymap, model, cfg) -> List[int]:
    return _Walk(keymap, model, cfg).cells
