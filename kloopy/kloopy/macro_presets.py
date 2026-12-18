"""Ready-made macros per system (KDE / Linux, Windows, macOS), plus two test macros.

Each preset is a list of items: ("key", keycode incl. modifiers), ("text", str) or
("wait", ms). They become MacroSteps with steps_for_keycode, so shortcuts are sent as
press modifier → tap key → release modifier, exactly like a recorded macro.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Sequence, Tuple, Union

from . import platform_support
from .macros import MacroSlot, MacroStep, steps_for_keycode

# modifiers (QMK) and keys used below
CTL, SFT, ALT, GUI = 0x0100, 0x0200, 0x0400, 0x0800
A, C, L, R, S, T, V = 0x04, 0x06, 0x0F, 0x15, 0x16, 0x17, 0x19
N4, ENTER, ESC, SPACE, HOME, END, LEFT, RIGHT, F5 = 0x21, 0x28, 0x29, 0x2C, 0x4A, 0x4D, 0x50, 0x4F, 0x3E

Item = Tuple[str, Union[int, str]]


@dataclass(frozen=True)
class MacroPreset:
    name: str
    description: str
    items: Tuple[Item, ...]

    def steps(self) -> List[MacroStep]:
        out: List[MacroStep] = []
        for kind, value in self.items:
            if kind == "key":
                out += steps_for_keycode(int(value))
            elif kind == "text":
                out.append(MacroStep("text", str(value)))
            elif kind == "wait":
                out.append(MacroStep("delay", int(value)))
            else:
                raise ValueError(f"unknown preset item {kind!r}")
        return out

    def slot(self) -> MacroSlot:
        return MacroSlot(self.name, self.steps())


def _p(name: str, description: str, *items: Item) -> MacroPreset:
    return MacroPreset(name, description, tuple(items))


TEST_PRESETS: Tuple[MacroPreset, ...] = (
    _p("Test: type hello", "Types a line of text: open any text field first.",
       ("text", "Hello from Kloopy!\n")),
    _p("Test: keys and waits", "Types 1, waits half a second, 2, waits, 3: shows that delays work.",
       ("text", "1"), ("wait", 500), ("text", "2"), ("wait", 500), ("text", "3\n")),
)

# Sequences that one shortcut can't do; per system, because the shortcuts differ.
SYSTEM_PRESETS: Dict[str, Tuple[MacroPreset, ...]] = {
    "KDE / Linux": (
        _p("Select all + copy", "Ctrl+A, Ctrl+C", ("key", CTL | A), ("key", CTL | C)),
        _p("Copy page address", "Browser: focus the address bar, copy, leave it",
           ("key", CTL | L), ("key", CTL | C), ("key", ESC)),
        _p("Duplicate line", "Editors: copy the current line and paste it below",
           ("key", HOME), ("key", SFT | END), ("key", CTL | C), ("key", END), ("key", ENTER), ("key", CTL | V)),
        _p("Terminal: system monitor", "Konsole/terminal (Ctrl+Alt+T), then runs htop",
           ("key", CTL | ALT | T), ("wait", 900), ("text", "htop\n")),
        _p("KRunner: system settings", "Alt+Space, then opens System Settings",
           ("key", ALT | SPACE), ("wait", 400), ("text", "systemsettings\n")),
        _p("Hard reload page", "Browser: reload without cache (Ctrl+Shift+R)",
           ("key", CTL | SFT | R)),
    ),
    "Windows": (
        _p("Select all + copy", "Ctrl+A, Ctrl+C", ("key", CTL | A), ("key", CTL | C)),
        _p("Copy page address", "Browser: focus the address bar, copy, leave it",
           ("key", CTL | L), ("key", CTL | C), ("key", ESC)),
        _p("Duplicate line", "Editors: copy the current line and paste it below",
           ("key", HOME), ("key", SFT | END), ("key", CTL | C), ("key", END), ("key", ENTER), ("key", CTL | V)),
        _p("Run: Notepad", "Win+R, then starts Notepad",
           ("key", GUI | R), ("wait", 500), ("text", "notepad\n")),
        _p("Run: Task Manager", "Win+R, then starts the Task Manager",
           ("key", GUI | R), ("wait", 500), ("text", "taskmgr\n")),
        _p("Screenshot region", "Win+Shift+S (Snipping Tool)", ("key", GUI | SFT | S)),
    ),
    "macOS": (
        _p("Select all + copy", "Cmd+A, Cmd+C", ("key", GUI | A), ("key", GUI | C)),
        _p("Copy page address", "Browser: focus the address bar, copy, leave it",
           ("key", GUI | L), ("key", GUI | C), ("key", ESC)),
        _p("Duplicate line", "Editors: copy the current line and paste it below",
           ("key", GUI | LEFT), ("key", GUI | SFT | RIGHT), ("key", GUI | C), ("key", GUI | RIGHT),
           ("key", ENTER), ("key", GUI | V)),
        _p("Spotlight: Terminal", "Cmd+Space, then opens Terminal",
           ("key", GUI | SPACE), ("wait", 500), ("text", "Terminal\n")),
        _p("Spotlight: Activity Monitor", "Cmd+Space, then opens Activity Monitor",
           ("key", GUI | SPACE), ("wait", 500), ("text", "Activity Monitor\n")),
        _p("Screenshot region", "Cmd+Shift+4", ("key", GUI | SFT | N4)),
    ),
}


def system_for_this_computer() -> str:
    if platform_support.IS_WINDOWS:
        return "Windows"
    if platform_support.IS_MACOS:
        return "macOS"
    return "KDE / Linux"


def all_presets() -> Sequence[MacroPreset]:
    return TEST_PRESETS + tuple(p for ps in SYSTEM_PRESETS.values() for p in ps)
