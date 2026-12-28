"""Layer files: export some layers, import some layers (with their wheels and macros).

A layer file is a Kloopy profile with ``"scope": "layers"``: only the chosen layers, each with
its original number and name, the A+ wheel turning of those layers (``"wheels"``) and the
macros those layers use (``"layer_macros"``, with their original slot numbers). Any profile or
VIA layout can be a source too: its wheel settings and macros are used when it has them.

Importing writes only the chosen layers. Macros go into free (empty) slots, or into a slot that
already holds the same steps, and the buttons are pointed at the new slot numbers.
"""
from __future__ import annotations

import copy
import re
from dataclasses import dataclass, field, replace
from typing import Dict, List, Optional, Sequence, Tuple

from .custom_channel import WheelLayerConfig
from .handedness import can_mirror
from .keycodes import QK_MACRO, QK_MACRO_MAX, describe_keycode, gesture_tap_problem, remap_layer_key
from .macros import MacroSlot

LAYER_SCOPE = "layers"
TAPHOLD_MIN, TAPHOLD_MAX = 0x7E4F, 0x7E4F + 7  # tap/hold slot keycodes (settings not carried)


@dataclass
class FileLayer:
    index: int
    name: str
    keys: List[int]
    wheel: Optional[WheelLayerConfig] = None
    cols: Optional[int] = None  # cells the file really had, when not the model's count


def _macro_slot(kc: int) -> Optional[int]:
    return kc - QK_MACRO if QK_MACRO <= kc <= QK_MACRO_MAX else None


def file_layers(profile) -> List[FileLayer]:
    """The layers a profile (full or layer file) carries, with their wheel turning."""
    indices = profile.layer_indices if profile.layer_indices is not None else list(range(len(profile.keymap)))
    out = []
    for pos, idx in enumerate(indices):
        wheel = profile.layer_wheels.get(idx)
        if wheel is None and profile.custom_config is not None and idx < len(profile.custom_config.wheels.layers):
            wheel = profile.custom_config.wheels.layers[idx]
        name = profile.layer_names[pos] if pos < len(profile.layer_names) else f"Layer {idx}"
        out.append(FileLayer(idx, name, list(profile.keymap[pos]), copy.deepcopy(wheel),
                             getattr(profile, "layer_cols", {}).get(idx)))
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


def used_macros(layers: Sequence[FileLayer]) -> List[int]:
    return sorted({s for layer in layers for s in map(_macro_slot, layer.keys) if s is not None})


def make_layer_profile(full, indices: Sequence[int]):
    """A layer file with `indices` from the full profile `full` (the current trackball)."""
    from .profiles import Profile

    indices = sorted(set(i for i in indices if 0 <= i < len(full.keymap)))
    layers = [FileLayer(i, full.layer_names[i] if i < len(full.layer_names) else f"Layer {i}",
                        list(full.keymap[i])) for i in indices]
    wheels: Dict[int, WheelLayerConfig] = {}
    if full.custom_config is not None:
        for i in indices:
            if i < len(full.custom_config.wheels.layers):
                wheels[i] = copy.deepcopy(full.custom_config.wheels.layers[i])
    macros = {s: copy.deepcopy(full.macros[s]) for s in used_macros(layers)
              if full.macros and s < len(full.macros) and full.macros[s].steps}
    hands = {layer_is_left(full, i) for i in indices} if can_mirror(full.model) else set()
    return Profile(
        hand={True: "left", False: "right"}.get(hands.pop(), "") if len(hands) == 1 else "",
        name=full.name, keymap=[l.keys for l in layers], layer_names=[l.name for l in layers],
        device=full.device, notes=full.notes, layer_indices=indices, layer_wheels=wheels, layer_macros=macros,
        action_names=dict(full.action_names),  # to_dict() writes only the ones these layers use
        layer_action_names={i: dict(full.layer_action_names[i]) for i in indices if i in full.layer_action_names},
    )


def keep_layers(profile, chosen: Sequence[int]):
    """A layer file with only the `chosen` ones of its layers, and the macros they use."""
    pos = [i for i, idx in enumerate(profile.layer_indices) if idx in chosen]
    layers = [file_layers(profile)[i] for i in pos]
    used = used_macros(layers)
    return replace(
        profile, keymap=[profile.keymap[i] for i in pos], layer_names=[l.name for l in layers],
        layer_indices=[l.index for l in layers],
        layer_wheels={i: w for i, w in profile.layer_wheels.items() if i in chosen},
        layer_macros={s: m for s, m in profile.layer_macros.items() if s in used},
        layer_cols={i: n for i, n in profile.layer_cols.items() if i in chosen},
        layer_action_names={i: n for i, n in profile.layer_action_names.items() if i in chosen},
    )


@dataclass
class ImportPlan:
    keymap: List[List[int]]
    names: Dict[int, str] = field(default_factory=dict)  # target layer → name from the file
    wheels: Dict[int, WheelLayerConfig] = field(default_factory=dict)  # target layer → turning
    macros: Dict[int, MacroSlot] = field(default_factory=dict)  # target slot → new macro
    macro_moves: Dict[int, int] = field(default_factory=dict)  # file slot → target slot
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
) -> ImportPlan:
    """What importing `mapping` (file layer → target layer) changes. Nothing is written here."""
    layers = {l.index: l for l in file_layers(profile)}
    keymap = [list(r) for r in current_keymap]
    plan = ImportPlan(keymap=keymap)
    chosen = [layers[s] for s in mapping if s in layers]
    carried = file_macros(profile)

    # macros: reuse a slot with the same steps, else the first empty one
    slots = list(current_macros)
    taken = set()
    for src in used_macros(chosen):
        macro = carried.get(src)
        if macro is None:
            plan.notes.append(f"Macro {src} isn't in the file: the button keeps pointing at your macro {src}.")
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
        row = []
        for col, kc in enumerate(layer.keys[:width]):
            problem = gesture_tap_problem(kc) if 0 <= gesture_col <= col < gesture_col + 8 else None
            if problem:
                plan.notes.append(f"Layer {dst}, gesture {col - gesture_col + 1}: {describe_keycode(kc)} does nothing "
                                  f"there, a gesture only taps ({problem}).")
            s = _macro_slot(kc)
            if s is not None and s in plan.macro_moves:
                kc = QK_MACRO + plan.macro_moves[s]
            if TAPHOLD_MIN <= kc <= TAPHOLD_MAX:
                plan.notes.append(f"Layer {dst} uses tap/hold slot {kc - TAPHOLD_MIN + 1}; its settings aren't in "
                                  "layer files, so it runs whatever your slot holds.")
            row.append(remap_layer_key(kc, moves))  # e.g. "Toggle layer 4" inside layer 4
        keymap[dst] = row + keymap[dst][len(row):]
        plan.layer_action_names[dst] = {
            remap_layer_key(kc, moves): n for kc, n in profile.layer_action_names.get(src, {}).items()}
        plan.names[dst] = re.sub(r"^L\d+:\s*", "", layer.name)  # the target has its own number
        if layer.wheel is not None:
            plan.wheels[dst] = remap_wheel(layer.wheel, moves)
    used = {kc for layer in chosen for kc in layer.keys}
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
