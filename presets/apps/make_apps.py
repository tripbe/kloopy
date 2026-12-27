#!/usr/bin/env python3
"""Generate the app layers in this folder from the APPS table (see README.md).

    python3 presets/apps/make_apps.py      (from the repository root)

Each app is written once: its shortcuts per system, and where they go per trackball.
Every file is a layer file built with Kloopy's own classes: importing it changes one layer.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "kloopy"))

from kloopy.custom_channel import WHEEL_MODE_CUSTOM_KEYS, WheelLayerConfig  # noqa: E402
from kloopy.devices import MODEL_ADEPT, MODEL_APLUS, MODEL_NANO2, with_gesture_cells  # noqa: E402
from kloopy.keycodes import gesture_tap_problem, parse_keycode  # noqa: E402
from kloopy.profiles import Profile  # noqa: E402

LAYER = 4  # the import window can put it on another layer
CREATED = "2026-12-24T12:00:00"
SYSTEMS = {"linux": "Linux", "windows": "Windows", "macos": "macOS"}
# The Nano 2 has one button: its actions are on the gestures (experimental "gestures per layer")
# "-gestures": buttons plus gestures, for the same build option on the A+ and Adept
MODELS = {"aplus": MODEL_APLUS, "adept": MODEL_ADEPT, "nano2": with_gesture_cells(MODEL_NANO2),
          "aplus-gestures": with_gesture_cells(MODEL_APLUS), "adept-gestures": with_gesture_cells(MODEL_ADEPT)}
FLICKS = ("→", "↘", "↓", "↙", "←", "↖", "↑", "↗")  # the gesture cells: E, clockwise to NE
KEEP = "keep"  # the button does what it does on the layer below (transparent)
BACK = "back"  # back to layer 0
SPECIAL = {KEEP: 0x0001, BACK: parse_keycode("TO(0)")}


@dataclass(frozen=True)
class Placement:
    """Actions per button (in Kloopy's order, #1 first) and, on the A+, per wheel turn.
    On the Nano 2 the button is followed by the 8 gesture directions."""

    buttons: Tuple[str, ...]
    left_wheel: Optional[Tuple[str, str]] = None  # (clockwise, counter-clockwise)
    right_wheel: Optional[Tuple[str, str]] = None


@dataclass(frozen=True)
class App:
    key: str
    title: str
    checked: Dict[str, str]  # system -> app version and where its shortcuts were read
    shortcuts: Dict[str, Dict[str, str]]  # system -> action -> shortcut, as Kloopy parses it
    placements: Dict[str, Placement]  # trackball -> placement


# E, SE, S, SW, W, NW, N, NE
VLC_FLICKS = ("Next", "Volume down", BACK, "Mute", "Previous", "Fullscreen", "Play / Pause", "Volume up")

APPS: List[App] = [
    App(
        key="vlc",
        title="VLC",
        checked={
            "linux": "VLC 3.0.23, defaults in the program's vlcrc",
            "windows": "VLC 3.0.23, Windows defaults in its source code, not tried in the program",
            "macos": "VLC 3.0.23, macOS defaults in its source code, not tried in the program",
        },
        shortcuts={
            "linux": {
                "Play / Pause": "KC_SPC",
                "Previous": "KC_P",
                "Next": "KC_N",
                "Fullscreen": "KC_F",
                "Mute": "KC_M",
                "Forward 10 s": "LALT(KC_RGHT)",
                "Back 10 s": "LALT(KC_LEFT)",
                "Volume up": "LCTL(KC_UP)",
                "Volume down": "LCTL(KC_DOWN)",
            },
            "windows": {
                "Play / Pause": "KC_SPC",
                "Previous": "KC_P",
                "Next": "KC_N",
                "Fullscreen": "KC_F",
                "Mute": "KC_M",
                "Forward 10 s": "LALT(KC_RGHT)",
                "Back 10 s": "LALT(KC_LEFT)",
                "Volume up": "LCTL(KC_UP)",
                "Volume down": "LCTL(KC_DOWN)",
            },
            "macos": {  # Command = LGUI, Option = LALT
                "Play / Pause": "KC_SPC",
                "Previous": "LGUI(KC_LEFT)",
                "Next": "LGUI(KC_RGHT)",
                "Fullscreen": "LGUI(KC_F)",
                "Mute": "LAG(KC_DOWN)",
                "Forward 10 s": "LAG(KC_RGHT)",
                "Back 10 s": "LAG(KC_LEFT)",
                "Volume up": "LGUI(KC_UP)",
                "Volume down": "LGUI(KC_DOWN)",
            },
        },
        placements={
            "aplus": Placement(
                buttons=(KEEP, "Previous", "Play / Pause", "Fullscreen", KEEP, "Next", BACK, "Mute"),
                left_wheel=("Forward 10 s", "Back 10 s"),
                right_wheel=("Volume up", "Volume down"),
            ),
            "adept": Placement(buttons=(KEEP, BACK, "Play / Pause", "Fullscreen", KEEP, "Next")),
            "nano2": Placement(buttons=(KEEP, *VLC_FLICKS)),
            # the gesture button stays (#7 on the A+, #3 on the Adept); back to layer 0 is flick ↓
            "aplus-gestures": Placement(
                buttons=(KEEP, "Previous", "Play / Pause", "Fullscreen", KEEP, "Next", KEEP, "Mute", *VLC_FLICKS),
                left_wheel=("Forward 10 s", "Back 10 s"),
                right_wheel=("Volume up", "Volume down"),
            ),
            "adept-gestures": Placement(
                buttons=(KEEP, "Previous", KEEP, "Fullscreen", KEEP, "Next", *VLC_FLICKS)),
        },
    ),
    App(
        key="kdenlive",
        title="Kdenlive",
        checked={system: "Kdenlive 26.12.0, default shortcuts in its source code, not tried in the program" for system in SYSTEMS},
        shortcuts={
            "linux": {
                "Play / Pause": "KC_SPC",
                "Previous snap": "LALT(KC_LEFT)",
                "Next snap": "LALT(KC_RGHT)",
                "Cut clip": "LSFT(KC_R)",
                "Undo": "LCTL(KC_Z)",
                "Frame forward": "KC_RGHT",
                "Frame back": "KC_LEFT",
                "Zoom in": "LCTL(KC_PPLS)",
                "Zoom out": "LCTL(KC_PMNS)",
            },
            "windows": {
                "Play / Pause": "KC_SPC",
                "Previous snap": "LALT(KC_LEFT)",
                "Next snap": "LALT(KC_RGHT)",
                "Cut clip": "LSFT(KC_R)",
                "Undo": "LCTL(KC_Z)",
                "Frame forward": "KC_RGHT",
                "Frame back": "KC_LEFT",
                "Zoom in": "LCTL(KC_PPLS)",
                "Zoom out": "LCTL(KC_PMNS)",
            },
            "macos": {
                "Play / Pause": "KC_SPC",
                "Previous snap": "LALT(KC_LEFT)",
                "Next snap": "LALT(KC_RGHT)",
                "Cut clip": "LSFT(KC_R)",
                "Undo": "LGUI(KC_Z)",
                "Frame forward": "KC_RGHT",
                "Frame back": "KC_LEFT",
                "Zoom in": "LGUI(KC_PPLS)",
                "Zoom out": "LGUI(KC_PMNS)",
            },  # Command, Option
        },
        placements={
            "aplus": Placement(
                buttons=(KEEP, "Previous snap", "Play / Pause", "Cut clip", KEEP, "Next snap", BACK, "Undo"),
                left_wheel=("Frame forward", "Frame back"),
                right_wheel=("Zoom in", "Zoom out"),
            ),
            "adept": Placement(buttons=(KEEP, BACK, "Play / Pause", "Cut clip", KEEP, "Undo")),
            "nano2": Placement(buttons=(
                KEEP, "Next snap", "Zoom out", BACK, "Undo", "Previous snap", "Cut clip", "Play / Pause", "Zoom in")),
        },
    ),
]


def build(app: App, system: str, product: str) -> Profile:
    keys = app.shortcuts[system]
    place = app.placements[product]
    model = MODELS[product]
    if len(place.buttons) != model.cols:
        raise ValueError(f"{app.key}/{product}: {len(place.buttons)} buttons, expected {model.cols}")

    def code(action: str) -> int:
        return SPECIAL[action] if action in SPECIAL else parse_keycode(keys[action])

    def label(i: int) -> str:
        return f"flick {FLICKS[i - model.real_cols]}" if model.is_gesture_cell(i) else f"#{i + 1}"

    for i, a in enumerate(place.buttons):
        if model.is_gesture_cell(i) and (problem := gesture_tap_problem(code(a))):
            raise ValueError(f"{app.key}/{product}: {a}: {problem}")
    where = [f"{label(i)} {'back to layer 0' if a == BACK else a}"
             for i, a in enumerate(place.buttons) if a != KEEP]
    used = list(place.buttons) + [a for turn in (place.left_wheel, place.right_wheel) if turn for a in turn]
    names = {code(a): a for a in used if a not in SPECIAL}
    wheels = {}
    if place.left_wheel or place.right_wheel:
        cfg = WheelLayerConfig()
        for side, turn in (("left", place.left_wheel), ("right", place.right_wheel)):
            if turn:
                setattr(cfg, f"{side}_mode", WHEEL_MODE_CUSTOM_KEYS)
                setattr(cfg, f"{side}_cw", code(turn[0]))
                setattr(cfg, f"{side}_ccw", code(turn[1]))
                where.append(f"{side} wheel {turn[0]} / {turn[1]}")
        wheels[LAYER] = cfg
    notes = (
        f"{app.title} on {SYSTEMS[system]}, for the {model.short_name} ({app.checked[system]}). "
        f"{'; '.join(where)}. The other buttons keep their layer 0 action. "
        f"A layer file: importing it changes only one layer. To get there, put \"Switch to layer\" "
        f"or \"Toggle layer\" on a base-layer button, gesture or tap/hold slot. "
        + ("The wheels need Kloopy's custom firmware. " if wheels else "")
        + ("Hold the gesture button and flick. Needs the experimental build option \"Gestures per layer\": "
           "without it the gestures are dropped on import" + ("" if BACK in place.buttons[:model.real_cols] else
           ", and with them the way back to layer 0") + ". "
           if model.gesture_cells_col >= 0 else "")
        + "Keys are sent as on a US keyboard."
    )
    return Profile(
        name=f"{app.title} ({SYSTEMS[system]}, {model.short_name}{', gestures' if product.endswith('-gestures') else ''})", keymap=[[code(a) for a in place.buttons]],
        layer_names=[f"L{LAYER}: {app.title}"], notes=notes, created_at=CREATED, device=model.model_id,
        layer_indices=[LAYER], layer_wheels=wheels, layer_action_names={LAYER: names},
        hand="right" if model.mirror_cols else "",
    )


def build_all() -> Dict[str, dict]:
    """file name -> JSON payload, for every app, system and trackball in APPS."""
    return {f"{app.key}-{system}-{product}.json": build(app, system, product).to_dict()
            for app in APPS for system in app.shortcuts for product in app.placements}


def render(payload: dict) -> str:
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


def main() -> int:
    for name, payload in build_all().items():
        (HERE / name).write_text(render(payload), encoding="utf-8")
        print(name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
