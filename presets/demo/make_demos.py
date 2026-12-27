#!/usr/bin/env python3
"""Generate the demo profiles in this folder: one set per system and product.

    python3 presets/demo/make_demos.py      (from the repository root)

For each system (KDE Plasma, Linux / GNOME, Windows 11, macOS) and product (A+, Adept, Nano 2):
- <system>-<product>.json: a full profile for the Standard firmware (everyday use): layers,
  the gesture table, tap/hold slots and macros.
- <system>-<product>-per-layer.json: a layer file for the "Gestures per layer"
  (experimental) firmware (tech demo): layer 0 is a layer picker, and layers 4-7 each have
  their own gestures.
Everything is built with Kloopy's own classes, so the files always match the app.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "kloopy"))

from kloopy.custom_channel import (  # noqa: E402
    WHEEL_MODE_CUSTOM_KEYS,
    WHEEL_MODE_VOLUME,
    CustomFwConfig,
    TapHoldSlot,
    WheelLayerConfig,
)
from kloopy.devices import MODEL_ADEPT, MODEL_APLUS, MODEL_NANO2, with_gesture_cells  # noqa: E402
from kloopy.keycodes import format_keycode, gesture_tap_problem, parse_keycode  # noqa: E402
from kloopy.macros import MacroSlot, MacroStep  # noqa: E402
from kloopy.profiles import Profile  # noqa: E402

LAYERS = 8
TH = [0x7E4F + i for i in range(8)]  # tap/hold slot keycodes
CREATED = "2026-12-20T12:00:00"


def kc(text: str) -> int:
    code = parse_keycode(text)
    if code == 0 and text not in ("KC_NO", "XXXXXXX"):
        raise ValueError(f"unknown keycode {text!r}")
    return code


@dataclass(frozen=True)
class System:
    key: str
    title: str
    sc: Dict[str, str]  # action -> keycode text
    note: str


COMMON_PC = {
    "copy": "LCTL(KC_C)", "paste": "LCTL(KC_V)", "cut": "LCTL(KC_X)", "undo": "LCTL(KC_Z)",
    "select_all": "LCTL(KC_A)", "new_tab": "LCTL(KC_T)", "close_tab": "LCTL(KC_W)",
    "reopen_tab": "LCTL(LSFT(KC_T))", "next_tab": "LCTL(KC_TAB)", "prev_tab": "LCTL(LSFT(KC_TAB))",
    "back": "LALT(KC_LEFT)", "forward": "LALT(KC_RGHT)", "reload": "KC_F5",
    "address": "LCTL(KC_L)", "find": "LCTL(KC_F)", "save": "LCTL(KC_S)",
}
MEDIA = {"play": "KC_MPLY", "next": "KC_MNXT", "prev": "KC_MPRV", "mute": "KC_MUTE",
         "vol_up": "KC_VOLU", "vol_down": "KC_VOLD"}

SYSTEMS = [
    System("kde", "KDE Plasma 6", {
        **COMMON_PC, **MEDIA, "redo": "LCTL(LSFT(KC_Z))",
        "desk_left": "LCTL(LGUI(KC_LEFT))", "desk_right": "LCTL(LGUI(KC_RGHT))",
        "overview": "LGUI(KC_W)", "show_desktop": "LGUI(KC_D)", "screenshot": "LGUI(LSFT(KC_S))",
        "launcher": "LALT(KC_SPC)", "clipboard": "LGUI(KC_V)", "lock": "LGUI(KC_L)",
        "win_max": "LGUI(KC_PGUP)", "win_min": "LGUI(KC_PGDN)",
        "win_left": "LGUI(KC_LEFT)", "win_right": "LGUI(KC_RGHT)", "files": "LGUI(KC_E)",
        "paste_plain": "LCTL(LSFT(KC_V))",
    }, "KDE Plasma 6 default shortcuts (Meta = the Windows key)."),
    System("linux", "Linux (GNOME)", {
        **COMMON_PC, **MEDIA, "redo": "LCTL(LSFT(KC_Z))",
        "desk_left": "LGUI(KC_PGUP)", "desk_right": "LGUI(KC_PGDN)",
        "overview": "KC_LGUI", "show_desktop": "LGUI(KC_H)", "screenshot": "KC_PSCR",
        "launcher": "LGUI(KC_A)", "clipboard": "LGUI(KC_V)", "lock": "LGUI(KC_L)",
        "win_max": "LGUI(KC_UP)", "win_min": "LGUI(KC_DOWN)",
        "win_left": "LGUI(KC_LEFT)", "win_right": "LGUI(KC_RGHT)", "files": "LGUI(KC_E)",
        "paste_plain": "LCTL(LSFT(KC_V))",
    }, "GNOME default shortcuts (Super = the Windows key; Super+H hides the window, "
       "Super+V shows the notification list)."),
    System("windows", "Windows 11", {
        **COMMON_PC, **MEDIA, "redo": "LCTL(KC_Y)",
        "desk_left": "LCTL(LGUI(KC_LEFT))", "desk_right": "LCTL(LGUI(KC_RGHT))",
        "overview": "LGUI(KC_TAB)", "show_desktop": "LGUI(KC_D)", "screenshot": "LGUI(LSFT(KC_S))",
        "launcher": "LGUI(KC_S)", "clipboard": "LGUI(KC_V)", "lock": "LGUI(KC_L)",
        "win_max": "LGUI(KC_UP)", "win_min": "LGUI(KC_DOWN)",
        "win_left": "LGUI(KC_LEFT)", "win_right": "LGUI(KC_RGHT)", "files": "LGUI(KC_E)",
        "paste_plain": "LCTL(LSFT(KC_V))",
    }, "Windows 11 default shortcuts. Redo is Ctrl+Y."),
    System("macos", "macOS", {
        **MEDIA,
        "copy": "LGUI(KC_C)", "paste": "LGUI(KC_V)", "cut": "LGUI(KC_X)", "undo": "LGUI(KC_Z)",
        "redo": "LGUI(LSFT(KC_Z))", "select_all": "LGUI(KC_A)", "new_tab": "LGUI(KC_T)",
        "close_tab": "LGUI(KC_W)", "reopen_tab": "LGUI(LSFT(KC_T))", "next_tab": "LCTL(KC_TAB)",
        "prev_tab": "LCTL(LSFT(KC_TAB))", "back": "LGUI(KC_LBRC)", "forward": "LGUI(KC_RBRC)",
        "reload": "LGUI(KC_R)", "address": "LGUI(KC_L)", "find": "LGUI(KC_F)", "save": "LGUI(KC_S)",
        "desk_left": "LCTL(KC_LEFT)", "desk_right": "LCTL(KC_RGHT)",
        "overview": "LCTL(KC_UP)", "show_desktop": "KC_F11", "screenshot": "LGUI(LSFT(KC_4))",
        "launcher": "LGUI(KC_SPC)", "clipboard": "LGUI(LSFT(KC_V))", "lock": "LCTL(LGUI(KC_Q))",
        "win_max": "LCTL(LGUI(KC_F))", "win_min": "LGUI(KC_M)",
        "win_left": "LCTL(KC_DOWN)", "win_right": "LGUI(KC_GRV)", "files": "LGUI(LALT(KC_SPC))",
        "paste_plain": "LGUI(LALT(LSFT(KC_V)))",
    }, "macOS default shortcuts (Cmd = the Windows key position on a PC keyboard; Mission "
       "Control Ctrl+↑, App windows Ctrl+↓, next window of the app Cmd+`, Show Desktop F11 "
       "may need Fn)."),
]

LAYOUT_NOTE = ("Letters follow the US key positions: on a German or Austrian (QWERTZ) layout "
               "Z and Y are swapped, so Undo and Redo trade places; AZERTY moves more.")


def everyday_gestures(s: Dict[str, str]) -> List[int]:
    """The gesture table (E, SE, S, SW, W, NW, N, NE) of the Standard firmware."""
    return [kc(s["desk_right"]), kc(s["close_tab"]), kc(s["show_desktop"]), "QK_MACRO_1",
            kc(s["desk_left"]), kc(s["reopen_tab"]), kc(s["overview"]), kc(s["new_tab"])]


_MOD_KEYS = [(0x01, 0xE0), (0x02, 0xE1), (0x04, 0xE2), (0x08, 0xE3)]  # Ctrl Shift Alt GUI


def combo_steps(text: str) -> List[MacroStep]:
    """A shortcut as macro steps: modifiers down, the key, modifiers up (macros take
    plain keys only)."""
    code = kc(text)
    mods, key = (code >> 8) & 0x1F, code & 0xFF
    if not mods:
        return [MacroStep("tap", code)]
    right = 0x04 if mods & 0x10 else 0  # right-hand modifiers: KC_RCTL = 0xE4 ...
    held = [k + right for bit, k in _MOD_KEYS if mods & bit]
    return ([MacroStep("down", k) for k in held] + [MacroStep("tap", key)]
            + [MacroStep("up", k) for k in reversed(held)])


def macros(s: Dict[str, str]) -> List[MacroSlot]:
    return [
        MacroSlot("Select all + copy", combo_steps(s["select_all"]) + combo_steps(s["copy"])),
        MacroSlot("Copy page address",
                  combo_steps(s["address"]) + combo_steps(s["copy"]) + combo_steps("KC_ESC")),
    ]


def taphold(product: str) -> List[TapHoldSlot]:
    slots = [TapHoldSlot() for _ in range(8)]
    # 1: middle click, hold = Ctrl (Ctrl+click opens links in a new tab, Ctrl+wheel zooms)
    slots[0] = TapHoldSlot(tap=kc("MS_BTN3"), hold=kc("KC_LCTL"))
    # 2: layer switch: tap Editing, double tap Media, tap then hold back to base
    slots[1] = TapHoldSlot(tap=kc("TG(1)"), double_tap=kc("TG(2)"), tap_hold=kc("TO(0)"))
    # 3: back on tap, Shift while held (Shift+click selects a range)
    slots[2] = TapHoldSlot(tap=kc("MS_BTN4"), hold=kc("KC_LSFT"))
    return slots


def _resolve(row):
    return [x if isinstance(x, int) else kc(x) for x in row]


def everyday_layers(product: str, s: Dict[str, str]):
    T = "KC_TRNS"
    if product == "aplus":
        # Lower Left, Top Left, Top Mid-Left, Top Mid-Right, Top Right, Lower Right,
        # Left Wheel Press, Right Wheel Press
        layers = [
            ("Base", ["MS_BTN1", TH[2], "MS_BTN5", "PKC_DRAG_SCROLL", "MS_BTN2", TH[0],
                      "PKC_GESTURE", TH[1]]),
            ("Editing", [T, s["copy"], s["paste"], s["cut"], s["undo"], s["redo"], T, T]),
            ("Media", [T, s["prev"], s["play"], s["next"], s["mute"], s["screenshot"], T, T]),
        ]
    elif product == "adept":
        # Bottom Left, Top Left, Top Mid-Left, Top Mid-Right, Top Right, Bottom Right
        layers = [
            ("Base", ["MS_BTN1", TH[2], "PKC_GESTURE", TH[1], "MS_BTN2", TH[0]]),
            ("Editing", [T, s["copy"], T, T, s["paste"], s["undo"]]),
            ("Media", [T, s["prev"], T, T, s["next"], s["play"]]),
        ]
    else:  # nano2: one button, click and hold for gestures
        layers = [("Base", ["PKC_CLICK_GESTURE"])]
    names = [n for n, _ in layers] + [f"Custom {i}" for i in range(len(layers), LAYERS)]
    cols = len(layers[0][1])
    keymap = [_resolve(r) for _, r in layers] + [[kc(T)] * cols for _ in range(len(layers), LAYERS)]
    return keymap, [f"L{i}: {n}" for i, n in enumerate(names)]


def everyday(system: System, product: str, model) -> Profile:
    s = system.sc
    keymap, names = everyday_layers(product, s)
    cfg = CustomFwConfig()
    cfg.gestures.keycodes = _resolve(everyday_gestures(s))
    if product != "nano2":
        cfg.taphold = taphold(product)
    if product == "aplus":
        # Media layer: left wheel = volume, right wheel = next / previous track;
        # Editing layer: right wheel = redo / undo
        cfg.wheels.layers[2] = WheelLayerConfig(left_mode=WHEEL_MODE_VOLUME,
                                                right_mode=WHEEL_MODE_CUSTOM_KEYS,
                                                right_cw=kc(s["next"]), right_ccw=kc(s["prev"]))
        cfg.wheels.layers[1] = WheelLayerConfig(right_mode=WHEEL_MODE_CUSTOM_KEYS,
                                                right_cw=kc(s["redo"]), right_ccw=kc(s["undo"]))
    th_where = {"aplus": "Top Left = tap/hold 3, Lower Right = tap/hold 1, Right Wheel Press = "
                         "tap/hold 2", "adept": "Top Left = tap/hold 3, Top Mid-Right = tap/hold "
                         "2, Bottom Right = tap/hold 1", "nano2": "not used"}[product]
    gesture_btn = {"aplus": "Left Wheel Press", "adept": "Top Mid-Left (button 3)",
                   "nano2": "the button (click = left click, hold = gestures)"}[product]
    notes = (
        f"{system.title}, everyday set for the {model.short_name} with the Standard firmware. "
        f"{system.note} Gestures: hold {gesture_btn} and flick: → next desktop, ← previous "
        f"desktop, ↑ overview, ↓ show desktop, ↗ new tab, ↖ reopen closed tab, ↘ close tab, "
        f"↙ copy page address (macro 2). "
        + ("Layers: 0 Base, 1 Editing (copy, paste, cut, undo, redo), 2 Media; switch with "
           "tap/hold slot 2: tap = Editing on/off, double tap = Media on/off, tap then hold = "
           "back to Base. " if product != "nano2" else "")
        + ("Tap/hold slots: 1 = middle click, hold for Ctrl (Ctrl+click, Ctrl+wheel zoom); "
           "2 = layer switch; 3 = Back, hold for Shift (Shift+click). "
           f"Where: {th_where}. " if product != "nano2" else "")
        + ("A+ wheels: Editing right wheel = undo/redo, Media left wheel = volume, right "
           "wheel = previous/next track. " if product == "aplus" else "")
        + "Macros: 1 select all + copy, 2 copy page address. Importing replaces the whole "
          "button map, gestures, tap/hold slots, macros and wheel/LED/DPI settings (a backup "
          f"is made first). {LAYOUT_NOTE}"
    )
    return Profile(name=f"Demo: {system.title} everyday ({model.short_name})", keymap=keymap,
                   layer_names=names, notes=notes, created_at=CREATED, device=model.model_id,
                   custom_config=cfg, macros=macros(s))


def picker_cells(product: str) -> List[str]:
    # E, SE, S, SW, W, NW, N, NE on layer 0: pick a layer
    return ["TO(5)", "TO(7)", "TO(0)", "KC_NO", "TO(6)", "TO(2)", "TO(4)", "TO(1)"]


def per_layer(system: System, product: str, base_model) -> Profile:
    s = system.sc
    model = with_gesture_cells(base_model)
    real = model.real_cols
    T = "KC_TRNS"
    # layer 0 buttons without tap/hold slots (layer files don't carry the slots' settings)
    base = {"aplus": ["MS_BTN1", "MS_BTN4", "MS_BTN5", "PKC_DRAG_SCROLL", "MS_BTN2", "MS_BTN3",
                      "PKC_GESTURE", "TG(1)"],
            "adept": ["MS_BTN1", "MS_BTN4", "PKC_GESTURE", "PKC_DRAG_SCROLL", "MS_BTN2",
                      "MS_BTN3"],
            "nano2": ["PKC_CLICK_GESTURE"]}[product]
    sets = {
        # E, SE, S, SW, W, NW, N, NE
        4: ("Browsing", [s["forward"], s["reload"], "TO(0)", s["close_tab"], s["back"],
                         s["prev_tab"], s["new_tab"], s["next_tab"]]),
        5: ("Desktops", [s["desk_right"], s["win_min"], "TO(0)", s["show_desktop"],
                         s["desk_left"], s["launcher"], s["overview"], s["win_max"]]),
        6: ("Media", [s["next"], s["vol_down"], "TO(0)", s["mute"], s["prev"], s["screenshot"],
                      s["play"], s["vol_up"]]),
        7: ("Editing", [s["redo"], s["paste"], "TO(0)", s["cut"], s["undo"], s["select_all"],
                        s["copy"], "QK_MACRO_0"]),
    }
    rows, names, idx = [], [], []
    rows.append(_resolve(base) + _resolve(picker_cells(product)))
    names.append("L0: Pick a layer")
    idx.append(0)
    for layer, (title, cells) in sets.items():
        codes = _resolve(cells)
        for c in codes:
            problem = gesture_tap_problem(c)
            if problem:
                raise ValueError(f"{system.key}/{product} layer {layer}: {problem}")
        rows.append([kc(T)] * real + codes)
        names.append(f"L{layer}: {title}")
        idx.append(layer)
    gesture_btn = {"aplus": "Left Wheel Press", "adept": "Top Mid-Left (button 3)",
                   "nano2": "the button"}[product]
    notes = (
        f"{system.title}, tech demo for the {base_model.short_name} with the experimental build "
        f"option \"Gestures per layer\". {system.note} A layer file: importing it writes only "
        f"layers 0 and 4-7, and layer 0 includes its buttons: they are set to the usual "
        f"defaults (clicks, back, forward, drag scroll, gesture button), so untick layer 0 "
        f"in the import window to keep your own "
        f"(the picker then needs the gesture cells set by hand). Layer 0 is a layer picker: hold {gesture_btn} and flick: ↑ "
        f"Browsing (4), → Desktops (5), ← Media (6), ↘ Editing (7), ↗ layer 1, ↖ layer 2. On "
        f"layers 4-7 each direction has its own action, and ↓ goes back to layer 0. The "
        f"buttons keep their layer 0 functions there (transparent). The on-screen gesture "
        f"guide (kloopy --hud) shows each layer's set and name. {LAYOUT_NOTE}"
    )
    p = Profile(name=f"Demo: {system.title} gestures per layer ({base_model.short_name})",
                keymap=rows, layer_names=names, notes=notes, created_at=CREATED,
                device=model.model_id, layer_indices=idx, hand="right" if model.mirror_cols else "")
    p.layer_macros = {0: macros(s)[0]}
    return p, model


PRODUCTS = [("aplus", MODEL_APLUS), ("adept", MODEL_ADEPT), ("nano2", MODEL_NANO2)]


def build_all() -> Dict[str, dict]:
    """file name -> JSON payload, for every system and product."""
    out: Dict[str, dict] = {}
    for system in SYSTEMS:
        for key, model in PRODUCTS:
            out[f"{system.key}-{key}.json"] = everyday(system, key, model).to_dict()
            prof2, wide = per_layer(system, key, model)
            payload = prof2.to_dict()
            # to_dict cuts rows to the model's width; write the gesture cells too
            payload["columns"] = [b.name for b in wide.buttons]
            for entry, row in zip(payload["layers"], prof2.keymap):
                entry["keys"] = [format_keycode(c) for c in row]
                entry["hex"] = [f"0x{c:04X}" for c in row]
            out[f"{system.key}-{key}-per-layer.json"] = payload
    return out


def render(payload: dict) -> str:
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


def main() -> int:
    for name, payload in build_all().items():
        (HERE / name).write_text(render(payload), encoding="utf-8")
        print(name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
