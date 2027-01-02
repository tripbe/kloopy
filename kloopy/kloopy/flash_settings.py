"""Kloopy's settings across a flash: what to put back, and what the new firmware has no place for.

Starting flashing mode by holding a button while plugging in makes QMK's bootmagic declare the whole
memory empty: button map, macros and all settings. The 2-second hold on a running trackball doesn't.
Only settings that both firmwares have are compared, so what the old one never stored isn't invented.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field, fields
from typing import Dict, List, Optional, Sequence, Set, Tuple

from .custom_channel import (
    CAP_EXTRAS,
    CAP_GESTURES,
    CAP_HARDWARE,
    CAP_LEDS,
    CAP_TAPHOLD,
    CAP_WHEELS,
    CustomChannelClient,
    CustomFwConfig,
    Field,
    LATER_SETTINGS,
    LiveTelemetry,
    LongFlicks,
    MidiControls,
    MoreSettings,
)
from .devices import DeviceModel
from .keyboard_layouts import US, meant_code

_PARTS = (("wheels", CAP_WHEELS), ("gestures", CAP_GESTURES), ("leds", CAP_LEDS), ("hardware", CAP_HARDWARE),
          ("extras", CAP_EXTRAS))
# The day each of them came into the firmware, for a file that only says when it was built. One built
# on that very day may have it or not.
_SINCE = {"has_led_fade": "2026-12-21", "has_led_pulse": "2026-12-21", "has_led_ext": "2026-12-25",
          "has_layer_fx": "2026-12-25", "has_dirs": "2026-12-25", "has_layer_step": "2026-12-26", "has_modes": "2026-12-28",
          "has_button_end": "2026-12-30", "has_pointer_extras": "2026-12-30"}
_PARTS_SINCE = {"extras": "2026-12-15", "taphold": "2026-12-18", "long": "2026-12-28"}
_PART_NAMES = {"wheels": "scroll wheels", "gestures": "gestures", "leds": "LED ring", "hardware": "pointer and drag scroll",
               "extras": "extra drag scroll settings and task switcher", "taphold": "tap/hold slots",
               "more": "second drag action, pauses and gesture layers", "long": "long flicks",
               "midi": "MIDI controls"}
_KNOB_WHEELS: Field = ("midi", "wheels")
_KNOB_WHEELS_SINCE, _KNOB_WHEELS_NAME = "2027-01-02", "what the wheels turn with a MIDI knob"
_LATER_NAMES = {"has_pointer_extras": "vertical speed and averaged speed", "has_button_end": "any button ends “Gestures on / off”", "has_modes": "when drag scroll and other ball modes end by themselves", "has_layer_step": "when gestures end by themselves", "has_led_fade": "fading LED colours",
                "has_led_pulse": "LED pulse", "has_led_ext": "LED colours for Sniper and Caps Lock, dimming and pulse speed",
                "has_layer_fx": "LED effects per layer", "has_dirs": "LED colours for each direction"}


@dataclass
class KeptSettings:
    """The settings right before a flash, and what that firmware could store."""

    config: CustomFwConfig
    telemetry: LiveTelemetry
    # layers with gestures of the user's own in the button map (firmware with gestures per layer)
    gesture_layers: List[int] = field(default_factory=list)


def own_gesture_layers(model: DeviceModel, keymap: Sequence[Sequence[int]], layout: str = US) -> List[int]:
    """The layers whose gesture cells hold something else than the factory's, nothing or transparent.
    layout: the keyboard layout the keys in `keymap` were read for."""
    first = model.gesture_cells_col
    if first < 0:
        return []
    factory = model.factory_keymap_list(len(keymap))
    return [i for i, row in enumerate(keymap)
            if any(kc not in (0x0000, 0x0001, old, meant_code(old, layout)) for kc, old in zip(row[first:], factory[i][first:]))]


def carry_gestures(model: DeviceModel, keymap: Sequence[Sequence[int]],
                   config: CustomFwConfig) -> Tuple[List[List[int]], CustomFwConfig]:
    """The user's gestures, moved to where `model`'s firmware looks for them: in the settings (one set
    for all layers), or with gestures per layer in the button map, where layer 0 has the set that
    the other layers fall through to. Returns copies; unchanged if both keep them in the same place."""
    rows, config = [list(r) for r in keymap], copy.deepcopy(config)
    first, width = model.real_cols, len(rows[0]) if rows else 0
    if model.gesture_cells_col >= 0 and width == first:
        rows[0] += config.gestures.keycodes[:8]
    elif model.gesture_cells_col < 0 and width == first + 8:
        # on the lowest layer "transparent" does nothing
        config.gestures.keycodes = [0 if kc == 0x0001 else kc for kc in rows[0][first:]]
    return rows, config


def gestures_lost(kept: KeptSettings, where: str, layer_0: bool = False) -> str:
    """The sentence for firmware without gestures per layer; "" if none of the user's own are lost.
    layer_0: say so for layer 0 too (Ploopy's firmware; Kloopy's gets them, see carry_gestures)."""
    nums = [str(i) for i in kept.gesture_layers if i or layer_0]
    if not nums:
        return ""
    which = f"layer {nums[0]}" if len(nums) == 1 else f"layers {', '.join(nums[:-1])} and {nums[-1]}"
    return f"This firmware has no gestures per layer. The gestures of {which} {where}."


def stored_fields(tel: LiveTelemetry) -> Set[Field]:
    """The settings this firmware has a place for."""
    default, out = CustomFwConfig(), set()
    for part, cap in _PARTS:
        if tel.has(cap):
            out |= {(part, f.name) for f in fields(getattr(default, part))}
    if tel.has(CAP_TAPHOLD):
        out.add(("taphold", ""))
    if tel.has_more:
        out.add(("more", ""))
    if tel.has_long:
        out.add(("long", ""))
    if tel.has_midi:
        out.add(("midi", "slots"))
    if tel.has_knob_wheels:
        out.add(("midi", "wheels"))
    return {f for f in out if f not in LATER_SETTINGS or getattr(tel, LATER_SETTINGS[f])}


def changed_parts(old: Optional[CustomFwConfig], new: Optional[CustomFwConfig]) -> str:
    """The parts of the settings that differ, in words. The wheels' turning per layer is left
    out: a preview lists it with its layer."""
    if old is None or new is None:
        return ""
    a, b = old.to_dict(), new.to_dict()
    for d in (a, b):
        d["wheels"] = {k: v for k, v in d.get("wheels", {}).items() if k != "layers"}
    return ", ".join(name for part, name in _PART_NAMES.items() if a.get(part) != b.get(part))


def _get(cfg: CustomFwConfig, field: Field):
    part = getattr(cfg, field[0])
    return getattr(part, field[1]) if field[1] else part


def _names(found: Set[Field]) -> str:
    names: List[str] = []
    for f in sorted(found, key=lambda f: (list(_PART_NAMES).index(f[0]), f[1])):
        name = (_KNOB_WHEELS_NAME if f == _KNOB_WHEELS and ("midi", "slots") not in found else
                _LATER_NAMES[LATER_SETTINGS[f]] if f in LATER_SETTINGS else _PART_NAMES[f[0]])
        if name not in names:
            names.append(name)
    return ", ".join(names)


def _in_use(kept: KeptSettings) -> Set[Field]:
    default = CustomFwConfig(more=MoreSettings(), long=LongFlicks(), midi=MidiControls())
    return {f for f in stored_fields(kept.telemetry) if _get(kept.config, f) != _get(default, f)}


def no_place_in_build(kept: KeptSettings, options: Dict[str, object], built: str = "",
                      current: bool = False) -> Tuple[str, bool]:
    """Like no_place_for, before the flash: from a firmware's build options and the day it was built
    ("": unknown; current: built from this Kloopy's own source). Returns (names, whether that is all)."""
    gone, sure = set(), True
    for f in _in_use(kept):
        since = (_KNOB_WHEELS_SINCE if f == _KNOB_WHEELS else _SINCE[LATER_SETTINGS[f]] if f in LATER_SETTINGS
                 else _PARTS_SINCE.get(f[0], ""))
        if f[0] == "more":
            if not options.get("more_settings"):
                gone.add(f)
        elif f[0] == "midi" and (not options.get("midi") or f != _KNOB_WHEELS):  # an option from the day it came
            if not options.get("midi"):
                gone.add(f)
        elif f[0] == "long" and not (options.get("more_settings") and options.get("layer_gestures")):
            gone.add(f)
        elif current or not since or built[:10] > since:
            continue
        elif built and built[:10] < since:
            gone.add(f)
        else:
            sure = False
    return _names(gone), sure


def no_place_for(kept: KeptSettings, new: Optional[LiveTelemetry]) -> str:
    """The settings in use that the new firmware can't store, in words; "" if there are none."""
    return _names(_in_use(kept) - (stored_fields(new) if new is not None else set()))


def put_back(kept: KeptSettings, client: CustomChannelClient, new: LiveTelemetry) -> Tuple[bool, str]:
    """Compare, and write only if something was reset. Returns (written, what didn't stick)."""
    both = stored_fields(kept.telemetry) & stored_fields(new)
    now = client.read_all()
    if all(_get(now, f) == _get(kept.config, f) for f in both):
        return False, ""
    for part, name in both:
        value = copy.deepcopy(_get(kept.config, (part, name)))
        if name:
            setattr(getattr(now, part), name, value)
        else:
            setattr(now, part, value)
    client.write_all(now, save=True)
    after = client.read_all()
    return True, _names({f for f in both if _get(after, f) != _get(kept.config, f)})
