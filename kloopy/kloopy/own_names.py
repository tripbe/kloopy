"""The names one trackball has for its layers, macros and actions per layer, as one thing to hand on.

They are kept on this computer (macros.MacroNames), by serial number, so copying a trackball's setup to
another one takes them along here and not through the trackball.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Optional

from . import button_messages
from .macros import ACTION_NAMES_FILE, MACRO_LAYOUTS_FILE, MacroNames

LAYER_NAMES_FILE = "layer_names.json"


@dataclass(frozen=True)
class OwnNames:
    layers: Dict[int, str] = field(default_factory=dict)
    macros: Dict[int, str] = field(default_factory=dict)
    actions: Dict[int, Dict[int, str]] = field(default_factory=dict)  # layer → keycode → name
    macro_layouts: Dict[int, str] = field(default_factory=dict)  # slot → keyboard layout of its text
    messages: Dict[int, Dict[button_messages.Key, str]] = field(default_factory=dict)  # button texts for the guide


def read(model_id: str, serial: Optional[str], base: Optional[Path] = None) -> OwnNames:
    """What it shows now: its own names, or those of its model."""
    return OwnNames(MacroNames(base, LAYER_NAMES_FILE).get(model_id, serial), MacroNames(base).get(model_id, serial),
                    MacroNames(base, ACTION_NAMES_FILE).get_per_layer(model_id, serial),
                    MacroNames(base, MACRO_LAYOUTS_FILE).get(model_id, serial),
                    button_messages.load(model_id, serial, base))


def write(names: OwnNames, model_id: str, serial: Optional[str], base: Optional[Path] = None) -> None:
    """Replace its names. Without a serial number nothing happens: the model's names are everybody's."""
    if not serial:
        return
    MacroNames(base, LAYER_NAMES_FILE).set(model_id, names.layers, serial)
    MacroNames(base).set(model_id, names.macros, serial)
    MacroNames(base, MACRO_LAYOUTS_FILE).set(model_id, names.macro_layouts, serial)
    button_messages.save(names.messages, model_id, serial, base)
    actions = MacroNames(base, ACTION_NAMES_FILE)
    for layer in sorted(set(actions.get_per_layer(model_id, serial)) | set(names.actions)):
        actions.set("", names.actions.get(layer, {}), f"{serial}:{layer}")
