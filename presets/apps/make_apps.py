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
from kloopy.devices import MODEL_ADEPT, MODEL_APLUS, MODEL_NANO2  # noqa: E402
from kloopy.keycodes import parse_keycode  # noqa: E402
from kloopy.profiles import Profile  # noqa: E402

LAYER = 4  # the import window can put it on another layer
CREATED = "2026-12-24T12:00:00"
SYSTEMS = {"linux": "Linux", "windows": "Windows", "macos": "macOS"}
MODELS = {"aplus": MODEL_APLUS, "adept": MODEL_ADEPT, "nano2": MODEL_NANO2}
KEEP = "keep"  # the button does what it does on the layer below (transparent)
BACK = "back"  # back to layer 0
SPECIAL = {KEEP: 0x0001, BACK: parse_keycode("TO(0)")}


@dataclass(frozen=True)
class Placement:
    """Actions per button (in Kloopy's order, #1 first) and, on the A+, per wheel turn."""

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


APPS: List[App] = [
    App(
        key="vlc",
        title="VLC",
        checked={
            "linux": "VLC 3.0.23, defaults in vlcrc",
            "windows": "VLC 3.0.23, Windows defaults in src/libvlc-module.c",
            "macos": "VLC 3.0.23, macOS defaults in src/libvlc-module.c",
        },
        shortcuts={
            "linux": {
                "play / pause": "KC_SPC",
                "previous": "KC_P",
                "next": "KC_N",
                "fullscreen": "KC_F",
                "mute": "KC_M",
                "10 s forward": "LALT(KC_RGHT)",
                "10 s back": "LALT(KC_LEFT)",
                "volume up": "LCTL(KC_UP)",
                "volume down": "LCTL(KC_DOWN)",
            },
            "windows": {
                "play / pause": "KC_SPC",
                "previous": "KC_P",
                "next": "KC_N",
                "fullscreen": "KC_F",
                "mute": "KC_M",
                "10 s forward": "LALT(KC_RGHT)",
                "10 s back": "LALT(KC_LEFT)",
                "volume up": "LCTL(KC_UP)",
                "volume down": "LCTL(KC_DOWN)",
            },
            "macos": {  # Command = LGUI, Option = LALT
                "play / pause": "KC_SPC",
                "previous": "LGUI(KC_LEFT)",
                "next": "LGUI(KC_RGHT)",
                "fullscreen": "LGUI(KC_F)",
                "mute": "LAG(KC_DOWN)",
                "10 s forward": "LAG(KC_RGHT)",
                "10 s back": "LAG(KC_LEFT)",
                "volume up": "LGUI(KC_UP)",
                "volume down": "LGUI(KC_DOWN)",
            },
        },
        placements={
            "aplus": Placement(
                buttons=(KEEP, "previous", "play / pause", "fullscreen", KEEP, "next", BACK, "mute"),
                left_wheel=("10 s forward", "10 s back"),
                right_wheel=("volume up", "volume down"),
            ),
        },
    ),
    App(
        key="kdenlive",
        title="Kdenlive",
        checked={system: "Kdenlive 26.12.0, default shortcuts in its source code" for system in SYSTEMS},
        shortcuts={
            "linux": {
                "play / pause": "KC_SPC",
                "previous snap": "LALT(KC_LEFT)",
                "next snap": "LALT(KC_RGHT)",
                "cut clip": "LSFT(KC_R)",
                "undo": "LCTL(KC_Z)",
                "frame forward": "KC_RGHT",
                "frame back": "KC_LEFT",
                "zoom in": "LCTL(KC_PPLS)",
                "zoom out": "LCTL(KC_PMNS)",
            },
            "windows": {
                "play / pause": "KC_SPC",
                "previous snap": "LALT(KC_LEFT)",
                "next snap": "LALT(KC_RGHT)",
                "cut clip": "LSFT(KC_R)",
                "undo": "LCTL(KC_Z)",
                "frame forward": "KC_RGHT",
                "frame back": "KC_LEFT",
                "zoom in": "LCTL(KC_PPLS)",
                "zoom out": "LCTL(KC_PMNS)",
            },
            "macos": {
                "play / pause": "KC_SPC",
                "previous snap": "LALT(KC_LEFT)",
                "next snap": "LALT(KC_RGHT)",
                "cut clip": "LSFT(KC_R)",
                "undo": "LGUI(KC_Z)",
                "frame forward": "KC_RGHT",
                "frame back": "KC_LEFT",
                "zoom in": "LGUI(KC_PPLS)",
                "zoom out": "LGUI(KC_PMNS)",
            },  # Command, Option
        },
        placements={
            "aplus": Placement(
                buttons=(KEEP, "previous snap", "play / pause", "cut clip", KEEP, "next snap", BACK, "undo"),
                left_wheel=("frame forward", "frame back"),
                right_wheel=("zoom in", "zoom out"),
            ),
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

    where = [f"#{i + 1} {'back to layer 0' if a == BACK else a}"
             for i, a in enumerate(place.buttons) if a != KEEP]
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
        + "Keys are sent as on a US keyboard."
    )
    return Profile(
        name=f"{app.title} ({SYSTEMS[system]}, {model.short_name})", keymap=[[code(a) for a in place.buttons]],
        layer_names=[f"L{LAYER}: {app.title}"], notes=notes, created_at=CREATED, device=model.model_id,
        layer_indices=[LAYER], layer_wheels=wheels,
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
