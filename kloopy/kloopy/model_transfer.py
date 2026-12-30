"""Carry a profile over to another trackball model, e.g. from the A+ to the Adept.

The user says which button becomes which; `suggest` starts with the ones that do the same job. Everything else follows:
gestures (all models have the same eight directions), macros, tap/hold slots, long flicks, names and settings come
along. What belongs to the hardware stays as it is on the trackball: scroll wheels, LEDs, the sensor's angle and the hand
it is set up for. Pure functions, nothing is written here; the result opens as a preview like any other file.
"""

from __future__ import annotations

import copy
from dataclasses import replace
from typing import Dict, List, Optional, Sequence, Tuple

from .custom_channel import CustomFwConfig
from .devices import GESTURE_ARROWS, DeviceModel, buttons_only
from .handedness import can_mirror, left_layer_to_base, mirror_profile
from .keycodes import describe_keycode
from .layer_views import layer_short_name

_TRNS = 0x0001
_KEEP = ("wheels", "leds")  # parts of the settings that stay the trackball's own
_KEEP_HARDWARE = ("left_handed", "mirrored", "sensor_angle_deg")
_KLOOPY = {0x7E00: 0x7E47, 0x7E01: 0x7E45}  # Ploopy's DPI and drag scroll keys → Kloopy's, which every model knows
_APLUS_ONLY = {0x7E40, 0x7E41, 0x7E42, 0x7E43, 0x7E46}  # hand, wheel modes, LED brightness

Mapping = Dict[int, Optional[int]]  # the trackball's button → the file's, None: stays as it is


def _job(code: int) -> int:
    code = _KLOOPY.get(code, code)
    return 0x7E45 if code == 0x7E4A else code  # both are drag scroll


def suggest(source: DeviceModel, target: DeviceModel) -> Mapping:
    """For each button of `target` the one of `source` that does the same job as they come from the factory."""
    jobs = {}
    for b in source.buttons[:source.real_cols]:
        jobs.setdefault(_job(b.default_rh), b.col)
    return {b.col: jobs.get(_job(b.default_rh)) for b in target.buttons[:target.real_cols]}


def left_over(profile, mapping: Mapping) -> List[int]:
    """The file's buttons that do something on some layer, but go nowhere."""
    used = set(mapping.values())
    return [c for c in range(profile.model.real_cols)
            if c not in used and any(c < len(row) and row[c] not in (0, _TRNS) for row in profile.keymap)]


def right_handed(profile):
    """A copy laid out for the right hand, so that the buttons' places mean the same on both sides."""
    out, model = copy.deepcopy(profile), profile.model
    if not can_mirror(model):
        return out
    if out.layer_indices is not None:
        if out.hand == "left":
            from .handedness import mirror_row

            out.keymap = [mirror_row(model, row) for row in out.keymap]
            out.hand = "right"
        return out
    hw = out.custom_config.hardware if out.custom_config is not None else None
    if hw is not None and hw.left_handed:
        left_layer_to_base(out)
    if hw is not None and hw.mirrored:
        mirror_profile(model, out)
    return out


def _settings(theirs: Optional[CustomFwConfig], mine: Optional[CustomFwConfig],
              target: DeviceModel, notes: List[str]) -> Optional[CustomFwConfig]:
    if theirs is None:
        return copy.deepcopy(mine)
    out = copy.deepcopy(theirs)
    here = mine if mine is not None else CustomFwConfig()
    for part in _KEEP:
        setattr(out, part, copy.deepcopy(getattr(here, part)))
    for name in _KEEP_HARDWARE:
        setattr(out.hardware, name, copy.deepcopy(getattr(here.hardware, name)))
    kept = {("hardware", n) for n in _KEEP_HARDWARE}
    out.unsaid = frozenset({f for f in theirs.unsaid if f[0] not in _KEEP and f not in kept}
                           | {f for f in here.unsaid if f[0] in _KEEP or f in kept})
    low, high = target.sensor_dpi_range
    hw = out.hardware
    speeds = [*hw.dpi_presets, hw.sniper_dpi]
    hw.dpi_presets = [max(low, min(high, d)) for d in hw.dpi_presets]
    hw.sniper_dpi = max(low, min(high, hw.sniper_dpi))
    if speeds != [*hw.dpi_presets, hw.sniper_dpi]:
        notes.append(f"The {target.short_name}'s sensor goes from {low} to {high} DPI, so some pointer speeds were changed.")
    return out


def carry_over(profile, mapping: Mapping, now) -> object:
    """`profile` as a profile for the trackball that `now` was read from. What had to be left out is in import_notes.
    ValueError: this trackball uses the older left-hand setting."""
    target: DeviceModel = now.model
    source = profile.model
    if now.custom_config is not None and now.custom_config.hardware.left_handed:
        raise ValueError("This trackball uses the older left-hand setting. Choose the left hand again on the "
                         "Pointer & Scrolling page first; that changes it to the new way.")
    lefty = can_mirror(target) and now.custom_config is not None and now.custom_config.hardware.mirrored
    src, mine = right_handed(profile), right_handed(now)
    notes = list(profile.import_notes)
    whole = profile.layer_indices is None
    indices = list(range(len(src.keymap))) if whole else list(profile.layer_indices)
    n_src, n_dst = source.real_cols, target.real_cols
    theirs, here = source.gesture_cells_col >= 0, target.gesture_cells_col >= 0
    cfg = _settings(src.custom_config, mine.custom_config, target, notes) if whole else None

    def key(code: int) -> int:
        return _KLOOPY.get(code, code) if now.custom_config is not None or target.model_id == "aplus" else code

    keymap, dropped, cols = [], [], {}
    for pos, layer in enumerate(indices):
        row = src.keymap[pos]
        own = mine.keymap[layer] if whole and layer < len(mine.keymap) else [_TRNS] * target.cols
        new = [own[c] if mapping.get(c) is None else key(row[mapping[c]]) for c in range(n_dst)]
        flicks = [key(kc) for kc in row[n_src:n_src + 8]] if theirs and len(row) >= n_src + 8 else None
        if flicks is None and whole and layer == 0 and src.custom_config is not None:
            flicks = list(src.custom_config.gestures.keycodes[:8])
        if here:
            new += flicks if flicks is not None else own[n_dst:n_dst + 8]
            if flicks is None and not whole:
                cols[layer] = n_dst  # says that the gestures there stay as they are
        elif flicks is not None and layer == 0 and cfg is not None and profile.custom_config is not None:
            cfg.gestures.keycodes = [0 if kc == _TRNS else kc for kc in flicks]
        elif flicks is not None and any(kc not in (0, _TRNS) for kc in flicks):
            dropped.append(layer)
        keymap.append(new)
    if dropped:
        notes.append(f"The gestures of layer{'s' if len(dropped) > 1 else ''} {', '.join(map(str, dropped))} were left out: "
                     "they need firmware with gestures per layer.")
    names = {b.col: b.name for b in source.buttons}
    lost = left_over(src, mapping)
    if lost:
        notes.append(f"Buttons without a place here: {', '.join(names.get(c, str(c + 1)) for c in lost)}.")
    if source.has_wheels and not target.has_wheels:
        notes.append(f"What turning the wheels does was left out: the {target.short_name} has none.")
    if target.model_id != "aplus":
        dead = sorted({kc for row in keymap for kc in row if kc in _APLUS_ONLY})
        if dead:
            notes.append("These do nothing here: " + ", ".join(describe_keycode(kc) for kc in dead) + ".")

    def layer_name(pos: int, layer: int) -> str:
        name = src.layer_names[pos] if pos < len(src.layer_names) else ""
        default = source.layer_names[layer] if layer < len(source.layer_names) else ""
        if not name or layer_short_name(layer, name) == layer_short_name(layer, default):
            return target.layer_names[layer] if layer < len(target.layer_names) else f"L{layer}: Layer {layer}"
        return name

    out = replace(
        src, keymap=keymap, layer_names=[layer_name(p, i) for p, i in enumerate(indices)], device=target.model_id,
        custom_config=cfg, kde_mouse=None, layer_wheels={}, layer_cols=cols, complete=False, import_notes=notes,
        hand="right" if not whole and can_mirror(target) else "")
    if whole and lefty:
        mirror_profile(target, out)
    return out


def summary(profile, col: int, label) -> str:
    """What the file's button does, for the list to choose from: on layer 0, else on the first layer where it does something."""
    for layer, row in enumerate(profile.keymap):
        if col < len(row) and row[col] not in (0, _TRNS):
            number = layer if profile.layer_indices is None else profile.layer_indices[layer]
            return label(row[col]) + (f" (layer {number})" if number else "")
    return "nothing"


def button_names(model: DeviceModel) -> List[Tuple[int, str]]:
    return [(b.col, b.name) for b in buttons_only(model).buttons]
