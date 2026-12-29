"""How fast the ball rolls, measured from the pointer in the training: for the dot on the acceleration curve and for
a first value of its Offset. In inches per second of the ball, so it doesn't depend on the DPI.

This works only while the system passes the trackball's counts on as they are (counts_per_pixel). With the trackball's
own acceleration on, its curve is turned round. What is kept of a target is [on the way, close to it].
"""

from __future__ import annotations

import math
import sys
from typing import Any, List, Optional, Sequence, Tuple

from .custom_channel import CustomFwConfig
from .explain import acceleration_factor
from .kde_mouse import KdeMouseSettings
from .training_tune import ACCEL_OFFSET, Advice, value

WINDOW_S = 0.04  # a speed is taken over this long: single pointer events come unevenly
REST_S = 0.15  # without an event for so long the ball rests
CLOSE = 0.25  # the last part of the way to a target
TARGETS = 6  # before a value is suggested
APART = 1.5  # so much faster on the way than close to a target, or acceleration has nothing to do


def counts_per_pixel(kde: Optional[KdeMouseSettings], pixel_ratio: float = 1.0) -> Optional[float]:
    """Counts of the trackball for one pixel in a window; None: can't be told, so don't measure."""
    if kde is not None:  # libinput's flat profile: 1 + the speed from -1 to 1
        return 1 / max(0.005, 1 + kde.pointer_acceleration) if kde.flat_acceleration else None
    if sys.platform == "win32":
        return pixel_ratio if _windows_is_plain() else None
    return None


def _windows_is_plain() -> bool:
    """“Enhance pointer precision” off, and the pointer speed in the middle."""
    import ctypes
    mouse, speed = (ctypes.c_int * 3)(), ctypes.c_int()
    get = ctypes.windll.user32.SystemParametersInfoW  # type: ignore[attr-defined]
    return bool(get(0x0003, 0, mouse, 0) and get(0x0070, 0, ctypes.byref(speed), 0)  # SPI_GETMOUSE, SPI_GETMOUSESPEED
                and mouse[2] == 0 and speed.value == 10)


def ball_speed(pointer: float, cfg: CustomFwConfig) -> float:
    """The ball's speed for a speed after acceleration, both in inches per second."""
    hw = cfg.hardware
    if not hw.accel_enabled or pointer <= 0:
        return max(0.0, pointer)
    curve = (hw.accel_takeoff, hw.accel_growth, hw.accel_offset, hw.accel_limit)
    low, high = pointer, pointer / max(0.01, hw.accel_limit)  # it only ever slows down, at most to the minimum factor
    for _ in range(40):
        middle = (low + high) / 2
        if middle * acceleration_factor(middle, *curve) < pointer:
            low = middle
        else:
            high = middle
    return high


class Meter:
    """Fed with the pointer's places in pixels. `cfg`: the settings that are on right now. Not while Sniper is on."""

    def __init__(self, cfg: CustomFwConfig, counts: float) -> None:
        hw = cfg.hardware
        self._cfg, self._inches = cfg, counts / max(1, hw.dpi_presets[hw.active_dpi_index % len(hw.dpi_presets)])
        self.begin()

    def begin(self) -> None:
        """A new target: the dot in the middle was clicked."""
        self._path: List[Tuple[float, float, float]] = []
        self._speeds: List[Tuple[float, float, float]] = []  # x, y, speed

    def move(self, x: float, y: float, now: float) -> float:
        """The speed now, for the dot on the curve."""
        if self._path and now - self._path[-1][0] > REST_S:
            self._path = []
        self._path.append((now, x, y))
        while len(self._path) > 2 and now - self._path[1][0] >= WINDOW_S:
            self._path.pop(0)
        took = now - self._path[0][0]
        if took < WINDOW_S / 2:
            return self._speeds[-1][2] if self._speeds else 0.0
        far = sum(math.dist(a[1:], b[1:]) for a, b in zip(self._path, self._path[1:]))
        speed = ball_speed(far * self._inches / took, self._cfg)
        self._speeds.append((x, y, speed))
        return speed

    def hit(self, x: float, y: float) -> Optional[List[float]]:
        """The target at x, y was clicked: [on the way, close to it], for the "speeds_to" list of the result."""
        speeds, self._speeds = self._speeds, []
        if not speeds:
            return None
        whole = max(math.dist((x, y), s[:2]) for s in speeds)
        near = [s[2] for s in speeds if math.dist((x, y), s[:2]) <= CLOSE * whole]
        way = [s[2] for s in speeds if math.dist((x, y), s[:2]) > CLOSE * whole]
        if len(near) < 2 or len(way) < 2:
            return None
        return [round(_part(way, 0.75), 2), round(_part(near, 0.5), 2)]


def _part(values: Sequence[float], share: float) -> float:
    """The value that this share of the others stays below."""
    return sorted(values)[min(len(values) - 1, int(share * len(values)))]


def measured(runs: Sequence[dict]) -> List[Tuple[float, float]]:
    def good(x: Any) -> bool:
        return isinstance(x, (int, float)) and not isinstance(x, bool) and 0 < x < 100
    return [(p[0], p[1]) for run in runs for p in (run["speeds_to"] if isinstance(run.get("speeds_to"), list) else ())
            if isinstance(p, list) and len(p) == 2 and all(good(x) for x in p)]


def first_offset(runs: Sequence[dict], cfg: CustomFwConfig) -> Optional[Advice]:
    """An Offset to start from: slow and precise up to the speed close to a target, faster above it.
    None: not enough targets yet. Afterwards training_tune.advice() goes on from there."""
    found = measured(runs)[-5 * TARGETS:]
    if len(found) < TARGETS:
        return None
    way, near = _part([w for w, _n in found], 0.5), _part([n for _w, n in found], 0.75)
    said = f"You roll at about {way:.1f} inches per second on the way and {near:.1f} close to a target."
    if way < APART * near:
        return Advice("stay", None, said + " That is much the same, so acceleration can't help you much.")
    offset = round(max(0.1, min(10.0, near)), 1)
    if abs(offset - value(cfg, ACCEL_OFFSET)) < 0.25:
        return Advice("stay", None, f"{said} Your offset {ACCEL_OFFSET.text(value(cfg, ACCEL_OFFSET))} fits that.")
    return Advice("try", offset, f"{said} Try the offset {ACCEL_OFFSET.text(offset)}.")
