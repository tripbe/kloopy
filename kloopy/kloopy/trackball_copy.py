"""Copy one trackball's setup to another of the same model: buttons, gestures, macros, Tap / Hold
and all settings, but not the firmware (that is flashed). No window in here.

The order for the caller: read_setup() of both, compare(), make sure it is the right trackball
(pressed()), save a backup of the target, then write(). write() checks by reading everything again.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional

from .custom_channel import CustomChannelClient
from .devices import DeviceModel
from .flash_settings import KeptSettings, changed_parts, no_place_for, put_back


@dataclass
class Setup:
    model: DeviceModel
    keymap: List[List[int]]
    macros: bytes  # the used part of the macro storage, each macro ending in a zero byte
    macro_count: int
    macro_space: int
    settings: Optional[KeptSettings] = None  # None: not Kloopy's firmware


@dataclass
class Comparison:
    """What copying would do. With `problems` nothing may be written."""

    problems: List[str] = field(default_factory=list)
    buttons: int = 0  # that differ, gestures included
    macros: bool = False
    settings: str = ""  # the parts that differ, in words
    left_out: str = ""  # settings in use that the target's firmware can't store

    @property
    def same(self) -> bool:
        return not (self.buttons or self.macros or self.settings)


def read_setup(device) -> Setup:
    """Everything that can be copied, read from a connected trackball. Raises HidDeviceError without an answer:
    a trackball that says nothing isn't one without settings."""
    info = device.info
    client = CustomChannelClient(device.xfer)
    tel = client.probe_telemetry(strict=True)
    raw = device.read_macros_raw(info.macro_count) if info.macro_count else b""
    used = b"".join(m + b"\0" for m in (raw.split(b"\0") + [b""] * info.macro_count)[:info.macro_count])
    return Setup(device.model, [list(r) for r in device.get_keymap()], used, info.macro_count, info.macro_buffer_size,
                 KeptSettings(client.read_all(), tel) if tel is not None else None)


def compare(source: Setup, target: Setup) -> Comparison:
    out = Comparison()
    if source.model.model_id != target.model.model_id:
        out.problems.append(f"The other trackball is a {target.model.short_name}, not a {source.model.short_name}.")
        return out
    if [len(r) for r in source.keymap] != [len(r) for r in target.keymap]:
        out.problems.append("Their firmware has a different number of layers or gestures. "
                            "Flash the same firmware to both first.")
    if source.macro_count != target.macro_count or len(source.macros) > target.macro_space:
        out.problems.append(f"The macros need {len(source.macros)} bytes; the other trackball has {target.macro_space}."
                            if source.macro_count == target.macro_count else
                            "Their firmware has a different number of macros. Flash the same firmware to both first.")
    if out.problems:
        return out
    out.buttons = sum(a != b for ra, rb in zip(source.keymap, target.keymap) for a, b in zip(ra, rb))
    out.macros = source.macros != target.macros
    if source.settings is not None:
        out.left_out = no_place_for(source.settings, target.settings.telemetry if target.settings else None)
        if target.settings is not None:
            old, new = target.settings.config, source.settings.config
            out.settings = changed_parts(old, new)
            if old.wheels != new.wheels and "scroll wheels" not in out.settings:  # only per layer
                out.settings = ", ".join(filter(None, ["scroll wheels", out.settings]))
    return out


def pressed(device) -> bool:
    """Whether a button of this trackball is held down right now."""
    return any(device.get_matrix_state())


def write(source: Setup, device) -> str:
    """Put the setup on the trackball. Returns what didn't stick, in words; "" if everything did.
    Raises HidDeviceError when the trackball goes away: it may then hold a part of both setups."""
    wrong = []
    client = CustomChannelClient(device.xfer)
    # before anything is written: the client learns here what this firmware can store
    tel = client.probe_telemetry(strict=True) if source.settings is not None else None
    device.set_keymap(source.keymap)
    if source.macros:
        device.write_macro_buffer(source.macros)
    if tel is not None:
        _written, lost = put_back(source.settings, client, tel)
        if lost:
            wrong.append(lost)
    if [list(r) for r in device.get_keymap()] != source.keymap:
        wrong.insert(0, "buttons")
    return ", ".join(wrong)
