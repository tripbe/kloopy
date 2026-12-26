"""Ready-made uses for the A+ scroll wheels: one click sets the mode and both turn directions."""
from __future__ import annotations

from dataclasses import dataclass
from typing import List

from .custom_channel import (
    WHEEL_MODE_DISABLED,
    WHEEL_MODE_CUSTOM_KEYS,
    WHEEL_MODE_HORIZ_ARROWS,
    WHEEL_MODE_HORIZ_SCROLL,
    WHEEL_MODE_INHERIT,
    WHEEL_MODE_VERT_ARROWS,
    WHEEL_MODE_VERT_SCROLL,
    WHEEL_MODE_VOLUME,
)
from .keycodes import LAYER_DOWN, LAYER_UP, QK_LCTL, QK_LGUI, QK_LSFT


@dataclass(frozen=True)
class WheelPreset:
    label: str
    mode: int
    cw: int = 0
    ccw: int = 0
    tooltip: str = ""


def wheel_presets(system: str = "linux", kde: bool = False, base_layer: bool = False,
                  layer_step: bool = False) -> List[WheelPreset]:
    """The presets for this computer. system: linux | windows | macos. Key shortcuts use Cmd on
    macOS; virtual desktops are offered on KDE (Ctrl+Meta+←/→); "Same as base layer" only on
    layers other than the base layer; "Layers" with firmware that has layer up / down."""
    cmd = QK_LGUI if system == "macos" else QK_LCTL
    mod = "Cmd" if system == "macos" else "Ctrl"
    out = [
        WheelPreset("Scroll ↕", WHEEL_MODE_VERT_SCROLL, tooltip="Smooth vertical scrolling"),
        WheelPreset("Scroll ↔", WHEEL_MODE_HORIZ_SCROLL, tooltip="Smooth horizontal scrolling"),
        WheelPreset("Volume", WHEEL_MODE_VOLUME, tooltip="System volume up / down"),
        WheelPreset("Arrows ↑↓", WHEEL_MODE_VERT_ARROWS, tooltip="Up / Down arrow keys"),
        WheelPreset("Arrows ←→", WHEEL_MODE_HORIZ_ARROWS, tooltip="Left / Right arrow keys"),
        WheelPreset("Zoom", WHEEL_MODE_CUSTOM_KEYS, cmd | 0x2E, cmd | 0x2D,
                    f"Zoom in / out ({mod}+= / {mod}+-)"),
        WheelPreset("Tabs", WHEEL_MODE_CUSTOM_KEYS, QK_LCTL | 0x2B, QK_LCTL | QK_LSFT | 0x2B,
                    "Next / previous tab (Ctrl+Tab / Ctrl+Shift+Tab)"),
    ]
    if system == "windows":
        out.append(WheelPreset("Undo / Redo", WHEEL_MODE_CUSTOM_KEYS, QK_LCTL | 0x1C, QK_LCTL | 0x1D,
                               "Redo / undo (Ctrl+Y / Ctrl+Z)"))
    else:
        out.append(WheelPreset("Undo / Redo", WHEEL_MODE_CUSTOM_KEYS, cmd | QK_LSFT | 0x1D, cmd | 0x1D,
                               f"Redo / undo ({mod}+Shift+Z / {mod}+Z)"))
    if kde:
        out.append(WheelPreset("Desktops", WHEEL_MODE_CUSTOM_KEYS, QK_LCTL | QK_LGUI | 0x4F,
                               QK_LCTL | QK_LGUI | 0x50, "Next / previous virtual desktop (Ctrl+Meta+→ / ←)"))
    out.append(WheelPreset("Brightness", WHEEL_MODE_CUSTOM_KEYS, 0x00BD, 0x00BE, "Screen brightness up / down"))
    if layer_step:
        out.append(WheelPreset("Layers", WHEEL_MODE_CUSTOM_KEYS, LAYER_UP, LAYER_DOWN,
                               "Clockwise: next layer in use; the other way: previous layer in use"))
    out.append(WheelPreset("Off", WHEEL_MODE_DISABLED, tooltip="Turning does nothing"))
    if not base_layer:
        out.append(WheelPreset("Same as base", WHEEL_MODE_INHERIT, tooltip="Use the base layer's setting"))
    return out
