"""What a macro should type and what arrived: the logic behind "Try It" (no window code)."""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Optional

from . import keyboard_layouts as layouts
from .macros import MAX_DELAY_MS, MacroSlot, MacroStep

WAITING, WORKED, WRONG = "waiting", "worked", "wrong"
_KEYS = {0x28: "\n", 0x2B: "\t", 0x2C: " "}  # Enter, Tab, Space


def expected_text(slot: MacroSlot) -> Optional[str]:
    """What a stored macro types in a text field; None if it does anything else."""
    out = ""
    for step in layouts.typed_slot(slot).steps:
        if step.kind == "text":
            out += str(step.value)
        elif step.kind == "tap" and step.value in _KEYS:
            out += _KEYS[int(step.value)]
        elif step.kind != "delay":
            return None
    return out or None


def typed_with(slot: MacroSlot, layout: str) -> Optional[str]:
    """What arrives on a computer with another layout; None if that can't be told."""
    steps = layouts.to_typed(slot.steps, layout)
    return expected_text(MacroSlot("", list(slot.steps), layout)) if steps is not None else None


@dataclass
class Result:
    state: str
    text: str
    layout: str = ""  # the layout this computer seems to have instead


def compare(slot: MacroSlot, got: str, finished: bool) -> Result:
    """finished: nothing has arrived for a while."""
    want = expected_text(slot) or ""
    if got and want and got == want * (len(got) // len(want)):
        return Result(WORKED, "It works: the text arrived as you wrote it.")
    if not got or not finished:
        return Result(WAITING, "")
    if want.startswith(got):
        return Result(WRONG, "Only the beginning arrived.")
    if got == want.swapcase():
        return Result(WRONG, "Capital and small letters are the wrong way round: Caps Lock seems to be on.")
    for key, lay in layouts.LAYOUTS.items():
        if key != slot.layout and typed_with(slot, key) == got:
            missing = layouts.cannot_type(want, key)
            text = (f"This computer seems to use another keyboard layout: {lay.name} instead of "
                    f"{layouts.LAYOUTS[layouts.known(slot.layout)].name}.")
            if missing:
                return Result(WRONG, f"{text} That one has no key for: {'  '.join(missing)}")
            return Result(WRONG, text, key)
    return Result(WRONG, "Something else arrived than what you wrote. The keyboard layout may be another one, "
                         "or something was typed in between.")


def longest_wait(slot: MacroSlot) -> int:
    return max((int(s.value) for s in slot.steps if s.kind == "delay"), default=0)


def slower(slot: MacroSlot) -> MacroSlot:
    """The same macro with waits twice as long."""
    out = copy.deepcopy(slot)
    out.steps = [MacroStep("delay", min(MAX_DELAY_MS, int(s.value) * 2)) if s.kind == "delay" else s for s in out.steps]
    return out


def for_layout(slot: MacroSlot, layout: str) -> MacroSlot:
    """The same text for another layout. MacroError: it has no key for a character."""
    typed = layouts.typed_slot(slot)
    return layouts.stored_slot(MacroSlot(typed.name, typed.steps, layout))
