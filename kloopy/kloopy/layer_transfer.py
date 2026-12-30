"""Layer files: export some layers, import some layers (with their wheels and macros).

A layer file is a Kloopy profile with ``"scope": "layers"``: only the chosen layers, each with
its original number and name, the A+ wheel turning of those layers (``"wheels"``) and the
macros and tap/hold slots those layers use (``"layer_macros"``, ``"layer_taphold"``, with their original slot numbers). Any profile or
VIA layout can be a source too: its wheel settings, macros and tap/hold slots are used when it has them.

Importing writes only the chosen layers. Macros and tap/hold slots go into free (empty) slots, or into
a slot that already holds the same, and the buttons are pointed at the new slot numbers.
"""
from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field, replace
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from .custom_channel import WHEEL_MODE_CUSTOM_KEYS, TapHoldSlot, WheelLayerConfig
from .handedness import can_mirror
from .keycodes import QK_MACRO, QK_MACRO_MAX, describe_keycode, gesture_tap_problem, remap_layer_key
from .macros import MacroSlot

LAYER_SCOPE = "layers"
TAPHOLD_MIN, TAPHOLD_MAX = 0x7E4F, 0x7E4F + 7  # tap/hold slot keycodes
_ACTIONS = ("tap", "hold", "double_tap", "tap_hold")


@dataclass
class FileLayer:
    index: int
    name: str
    keys: List[int]
    wheel: Optional[WheelLayerConfig] = None
    cols: Optional[int] = None  # cells the file really had, when not the model's count
    long: Optional[List[int]] = None  # its long flicks; None: the file doesn't say


def _macro_slot(kc: int) -> Optional[int]:
    return kc - QK_MACRO if QK_MACRO <= kc <= QK_MACRO_MAX else None


def _taphold_slot(kc: int) -> Optional[int]:
    return kc - TAPHOLD_MIN if TAPHOLD_MIN <= kc <= TAPHOLD_MAX else None


def file_layers(profile) -> List[FileLayer]:
    """The layers a profile (full or layer file) carries, with their wheel turning."""
    indices = profile.layer_indices if profile.layer_indices is not None else list(range(len(profile.keymap)))
    out = []
    for pos, idx in enumerate(indices):
        wheel = profile.layer_wheels.get(idx)
        if wheel is None and profile.custom_config is not None and idx < len(profile.custom_config.wheels.layers):
            wheel = profile.custom_config.wheels.layers[idx]
        name = profile.layer_names[pos] if pos < len(profile.layer_names) else f"Layer {idx}"
        long, cfg = profile.layer_long.get(idx), profile.custom_config
        if long is None and cfg is not None and cfg.long is not None and idx < len(cfg.long.keys):
            long = cfg.long.keys[idx]
        out.append(FileLayer(idx, name, list(profile.keymap[pos]), copy.deepcopy(wheel),
                             getattr(profile, "layer_cols", {}).get(idx), None if long is None else list(long)))
    return out


def layer_is_left(profile, layer: int) -> Optional[bool]:
    """Is this layer laid out for the left hand? None: the file doesn't say."""
    cfg = profile.custom_config
    if cfg is None:
        return {"left": True, "right": False}.get(profile.hand)
    if cfg.hardware.left_handed:  # the older way: only layer 0 was for the right hand
        return layer != 0
    return cfg.hardware.mirrored


def file_macros(profile) -> Dict[int, MacroSlot]:
    """Macro steps the file carries, by their slot number in the file."""
    if profile.layer_macros:
        return dict(profile.layer_macros)
    return {i: m for i, m in enumerate(profile.macros or []) if m.steps}


def file_taphold(profile) -> Dict[int, TapHoldSlot]:
    """The filled tap/hold slots the file carries, by their number in the file."""
    if profile.layer_taphold:
        return dict(profile.layer_taphold)
    cfg = profile.custom_config
    return {i: s for i, s in enumerate(cfg.taphold) if not s.empty} if cfg is not None else {}


def wheel_keys(wheel: Optional[WheelLayerConfig]) -> List[int]:
    """The keys its turning sends."""
    if wheel is None:
        return []
    return [getattr(wheel, f"{side}_{way}") for side in ("left", "right") for way in ("cw", "ccw")
            if getattr(wheel, f"{side}_mode") == WHEEL_MODE_CUSTOM_KEYS]


def _codes(layer: FileLayer) -> List[int]:
    return [*layer.keys, *wheel_keys(layer.wheel), *(layer.long or ())]


def used_taphold(layers: Sequence[FileLayer]) -> List[int]:
    return sorted({s for layer in layers for s in map(_taphold_slot, _codes(layer)) if s is not None})


def used_macros(layers: Sequence[FileLayer], taphold: Optional[Dict[int, TapHoldSlot]] = None) -> List[int]:
    """taphold: the file's slots; the macros in the ones the layers use count too."""
    codes = [kc for layer in layers for kc in _codes(layer)]
    codes += [getattr(taphold[i], n) for i in used_taphold(layers) if taphold and i in taphold for n in _ACTIONS]
    return sorted({s for s in map(_macro_slot, codes) if s is not None})


def make_layer_profile(full, indices: Sequence[int]):
    """A layer file with `indices` from the full profile `full` (the current trackball)."""
    from .profiles import Profile

    indices = sorted(set(i for i in indices if 0 <= i < len(full.keymap)))
    every = {layer.index: layer for layer in file_layers(full)}
    layers = [every[i] for i in indices]
    wheels: Dict[int, WheelLayerConfig] = {}
    if full.custom_config is not None:
        for i in indices:
            if i < len(full.custom_config.wheels.layers):
                wheels[i] = copy.deepcopy(full.custom_config.wheels.layers[i])
    slots = file_taphold(full)
    slots = {i: copy.deepcopy(slots[i]) for i in used_taphold(layers) if i in slots}
    macros = {s: copy.deepcopy(full.macros[s]) for s in used_macros(layers, slots)
              if full.macros and s < len(full.macros) and full.macros[s].steps}
    hands = {layer_is_left(full, i) for i in indices} if can_mirror(full.model) else set()
    return Profile(
        hand={True: "left", False: "right"}.get(hands.pop(), "") if len(hands) == 1 else "",
        name=full.name, keymap=[l.keys for l in layers], layer_names=[l.name for l in layers],
        device=full.device, notes=full.notes, layer_indices=indices, layer_wheels=wheels, layer_macros=macros,
        layer_taphold=slots,
        layer_long={l.index: l.long for l in layers if l.long is not None},
        action_names=dict(full.action_names),  # to_dict() writes only the ones these layers use
        layer_action_names={i: dict(full.layer_action_names[i]) for i in indices if i in full.layer_action_names},
    )


def keep_layers(profile, chosen: Sequence[int]):
    """A layer file with only the `chosen` ones of its layers, and the macros they use."""
    pos = [i for i, idx in enumerate(profile.layer_indices) if idx in chosen]
    layers = [file_layers(profile)[i] for i in pos]
    used, slots = used_macros(layers, profile.layer_taphold), used_taphold(layers)
    return replace(
        profile, keymap=[profile.keymap[i] for i in pos], layer_names=[l.name for l in layers],
        layer_indices=[l.index for l in layers],
        layer_wheels={i: w for i, w in profile.layer_wheels.items() if i in chosen},
        layer_macros={s: m for s, m in profile.layer_macros.items() if s in used},
        layer_taphold={s: t for s, t in profile.layer_taphold.items() if s in slots},
        layer_long={i: row for i, row in profile.layer_long.items() if i in chosen},
        layer_cols={i: n for i, n in profile.layer_cols.items() if i in chosen},
        layer_action_names={i: n for i, n in profile.layer_action_names.items() if i in chosen},
    )


@dataclass
class ImportPlan:
    keymap: List[List[int]]
    names: Dict[int, str] = field(default_factory=dict)  # target layer → name from the file
    wheels: Dict[int, WheelLayerConfig] = field(default_factory=dict)  # target layer → turning
    long: Dict[int, List[int]] = field(default_factory=dict)  # target layer → long flicks
    macros: Dict[int, MacroSlot] = field(default_factory=dict)  # target slot → new macro
    macro_moves: Dict[int, int] = field(default_factory=dict)  # file slot → target slot
    taphold: Dict[int, TapHoldSlot] = field(default_factory=dict)  # target slot → new tap/hold slot
    taphold_moves: Dict[int, int] = field(default_factory=dict)  # file slot → target slot
    action_names: Dict[int, str] = field(default_factory=dict)  # the file's names the layers use
    # target layer → its new layer-only names; the layer is replaced, so its old ones go
    layer_action_names: Dict[int, Dict[int, str]] = field(default_factory=dict)
    notes: List[str] = field(default_factory=list)


def plan_import(
    current_keymap: Sequence[Sequence[int]],
    current_macros: Sequence[MacroSlot],
    profile,
    mapping: Dict[int, int],
    gesture_col: int = -1,
    busy: Iterable[int] = (),
    current_taphold: Optional[Sequence[TapHoldSlot]] = None,
) -> ImportPlan:
    """What importing `mapping` (file layer → target layer) changes. Nothing is written here.
    busy: macro slots that something runs, so that no macro is put there even if they are empty.
    current_taphold: the trackball's tap/hold slots, None if its firmware has none."""
    layers = {l.index: l for l in file_layers(profile)}
    keymap = [list(r) for r in current_keymap]
    plan = ImportPlan(keymap=keymap)
    chosen = [layers[s] for s in mapping if s in layers]
    carried, tapholds = file_macros(profile), file_taphold(profile)

    # macros: reuse a slot with the same steps, else the first empty one
    slots = list(current_macros)
    taken = set(busy) | {_macro_slot(kc) for i, row in enumerate(current_keymap) if i not in mapping.values() for kc in row}
    for src in used_macros(chosen, tapholds if current_taphold is not None else None):
        macro = carried.get(src)
        if macro is None:
            plan.notes.append(f"Macro {src} isn't in the file: whatever runs it keeps pointing at your macro {src}.")
            continue
        same = next((i for i, m in enumerate(slots) if m.steps and m.steps == macro.steps), None)
        if same is not None:
            plan.macro_moves[src] = same
            continue
        free = next((i for i, m in enumerate(slots) if not m.steps and not m.name and i not in taken), None)
        if free is None:
            plan.notes.append(f"Macro {src} ({macro.name or 'unnamed'}) doesn't fit: no empty macro slot left.")
            continue
        taken.add(free)
        plan.macro_moves[src] = free
        plan.macros[free] = copy.deepcopy(macro)

    moves = {s: d for s, d in mapping.items() if s != d}

    def moved(kc: int) -> int:
        s = _macro_slot(kc)
        return remap_layer_key(QK_MACRO + plan.macro_moves[s] if s in plan.macro_moves else kc, moves)

    # tap/hold slots: the same way
    here = list(current_taphold or ())
    taken = {_taphold_slot(kc) for i, row in enumerate(current_keymap) if i not in mapping.values() for kc in row}
    for src in used_taphold(chosen):
        slot = copy.deepcopy(tapholds.get(src))
        if slot is None:
            plan.notes.append(f"Tap/hold slot {src + 1} isn't in the file: whatever uses it runs what your slot holds.")
            continue
        if current_taphold is None:
            plan.notes.append(f"Tap/hold slot {src + 1} was left out: this firmware has none.")
            continue
        for n in _ACTIONS:
            setattr(slot, n, moved(getattr(slot, n)))
        spot = next((i for i, s in enumerate(here) if s == slot), None)
        if spot is None:
            spot = next((i for i, s in enumerate(here) if s.empty and i not in taken), None)
            if spot is None:
                plan.notes.append(f"Tap/hold slot {src + 1} doesn't fit: no empty slot left. Whatever uses it runs what "
                                  "your slot holds.")
                continue
            here[spot] = plan.taphold[spot] = slot
        taken.add(spot)
        plan.taphold_moves[src] = spot

    for src, dst in mapping.items():
        layer = layers.get(src)
        if layer is None or not (0 <= dst < len(keymap)):
            continue
        width = len(keymap[dst])
        if layer.cols is not None and layer.cols < width:
            # a file from the firmware without gesture cells: keep this layer's own cells
            width = layer.cols
            plan.notes.append("The file has no gesture cells; your gestures on the layers it fills stay as they are.")
        elif layer.cols is not None and layer.cols > width:
            plan.notes.append("The file's gesture cells are left out: this firmware has none.")
        def fitted(kc: int) -> int:
            s = _taphold_slot(kc)
            return TAPHOLD_MIN + plan.taphold_moves[s] if s in plan.taphold_moves else moved(kc)

        row = []
        for col, kc in enumerate(layer.keys[:width]):
            problem = gesture_tap_problem(kc) if 0 <= gesture_col <= col < gesture_col + 8 else None
            if problem:
                plan.notes.append(f"Layer {dst}, gesture {col - gesture_col + 1}: {describe_keycode(kc)} does nothing "
                                  f"there, a gesture only taps ({problem}).")
            row.append(fitted(kc))
        keymap[dst] = row + keymap[dst][len(row):]
        plan.layer_action_names[dst] = {
            remap_layer_key(kc, moves): n for kc, n in profile.layer_action_names.get(src, {}).items()}
        plan.names[dst] = re.sub(r"^L\d+:\s*", "", layer.name)  # the target has its own number
        if layer.wheel is not None:
            plan.wheels[dst] = wheel = copy.deepcopy(layer.wheel)
            for side in ("left", "right"):
                sends = getattr(wheel, f"{side}_mode") == WHEEL_MODE_CUSTOM_KEYS
                for name in (f"{side}_cw", f"{side}_ccw"):
                    kc = getattr(wheel, name)
                    setattr(wheel, name, fitted(kc) if sends else remap_layer_key(kc, moves))
        if layer.long is not None:
            plan.long[dst] = [fitted(kc) if kc else 0 for kc in layer.long]
    used = {kc for layer in chosen for kc in (*layer.keys, *(layer.long or ()))}
    for w in (layer.wheel for layer in chosen):
        if w is not None:
            used |= {w.left_cw, w.left_ccw, w.right_cw, w.right_ccw}
    plan.action_names = {kc: n for kc, n in profile.action_names.items() if kc in used}
    plan.notes = list(dict.fromkeys(plan.notes))
    return plan


def remap_wheel(wheel: WheelLayerConfig, moves: Dict[int, int]) -> WheelLayerConfig:
    out = copy.deepcopy(wheel)
    for name in ("left_cw", "left_ccw", "right_cw", "right_ccw"):
        setattr(out, name, remap_layer_key(getattr(out, name), moves))
    return out


def swap_layers(profile, a: int, b: int) -> None:
    """Exchange two layers of a full profile, in place, with everything that belongs to them
    (buttons, gestures, wheel turning, LED colour and effect, names) and everything that points at them
    (layer keys on any layer, wheel, gesture, drag action or tap/hold slot; drag scroll layers)."""
    moves = {a: b, b: a}

    def swapped(rows):
        rows = list(rows)
        if max(a, b) < len(rows):
            rows[a], rows[b] = rows[b], rows[a]
        return rows

    profile.keymap = swapped([remap_layer_key(kc, moves) for kc in row] for row in profile.keymap)
    cfg = profile.custom_config
    if cfg is None:
        return
    cfg.wheels.layers = swapped(remap_wheel(w, moves) for w in cfg.wheels.layers)
    cfg.leds.layer_hs = swapped(cfg.leds.layer_hs)
    cfg.leds.layer_fx = swapped(cfg.leds.layer_fx)
    if cfg.more is not None:  # where the ball makes gestures
        cfg.more.gesture_layers = sorted(moves.get(i, i) for i in cfg.more.gesture_layers)
    if cfg.long is not None:
        cfg.long.keys = swapped([remap_layer_key(kc, moves) if kc else 0 for kc in row] for row in cfg.long.keys)
    cfg.gestures.keycodes = [remap_layer_key(kc, moves) for kc in cfg.gestures.keycodes]
    cfg.extras.drag_action_keys = [remap_layer_key(kc, moves) for kc in cfg.extras.drag_action_keys]
    cfg.extras.layer_a = moves.get(cfg.extras.layer_a, cfg.extras.layer_a)
    cfg.extras.layer_b = moves.get(cfg.extras.layer_b, cfg.extras.layer_b)
    for slot in cfg.taphold:
        for name in ("tap", "hold", "double_tap", "tap_hold"):
            setattr(slot, name, remap_layer_key(getattr(slot, name), moves))


def layer_summary(layer: FileLayer, label) -> str:
    """One line for the pick dialog: the non-transparent buttons."""
    used = [label(k) for k in layer.keys if k != 0x0001]
    return ", ".join(used) if used else "(all transparent)"


def default_target_names(names: Sequence[str]) -> List[Tuple[int, str]]:
    return list(enumerate(names))
