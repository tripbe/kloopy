"""Converts a setup made for one system (KDE / Linux, Windows, macOS) to another one.

ACTIONS says which keys do the same thing on each system. A shortcut that isn't in it is never guessed:
between Linux and Windows a program's shortcut (Ctrl+B) stays, as programs there mostly share them;
everything else goes to "check". Nothing is written here: the result is a new profile and a list of
entries, for the preview. No window code.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field, replace
from typing import Callable, Dict, List, Optional, Sequence, Set, Tuple

from .custom_channel import MOD_LALT, MOD_LGUI, WHEEL_MODE_CUSTOM_KEYS, TapHoldSlot
from .keycodes import (
    BASIC_KEYCODES, QK_LALT, QK_LCTL, QK_LGUI, QK_LSFT, QK_MACRO, QK_MACRO_MAX, QK_MOD_TAP_MAX, QK_MOD_TAP_MIN,
    QK_RMODS, builtin_description, layer_of_key, parse_keycode, remap_layer_key)
from .macro_presets import LAUNCHERS, SYSTEMS
from .macros import MacroSlot, MacroStep, macro_title, steps_for_keycode

LINUX, WINDOWS, MACOS = SYSTEMS
CONVERTED, UNCHANGED, CHECK = "converted", "unchanged", "check"

# Why an entry has to be checked
NO_MATCH = "no match"
SEVERAL = "several matches"
OWN_SHORTCUT = "a program's own shortcut"
OTHER_THERE = "does something else there"
PROGRAM = "starts a program"
NO_SLOT = "no free slot"

TH_FIRST, TH_COUNT = 0x7E4F, 8
MODE_ZOOM, MODE_ZOOM_CMD = 0x7E61, 0x7E62
ZOOM, ZOOM_CMD, TASK_NEXT, TASK_PREV = 0x7E59, 0x7E5A, 0x7E4C, 0x7E4D
MODS = QK_LCTL | QK_LSFT | QK_LALT | QK_LGUI


@dataclass(frozen=True)
class Action:
    """The keys for one thing on each system. The first is used for converting, the others are recognised
    as well. None there: what to offer instead comes from `offer`."""

    name: str
    keys: Dict[str, Tuple[int, ...]]
    offer: Dict[str, Tuple[int, ...]] = field(default_factory=dict)
    shift: bool = False  # with Shift it selects, on every system alike
    alike: bool = False  # not quite the same everywhere: offered, never converted without asking


def _codes(text: str) -> Tuple[int, ...]:
    return tuple(parse_keycode(t) for t in text.split()) if text else ()


def _a(name: str, linux: str, windows: str, macos: str, shift: bool = False,
       alike: bool = False, **offer: str) -> Action:
    names = {"on_linux": LINUX, "on_windows": WINDOWS, "on_macos": MACOS}
    return Action(name, {LINUX: _codes(linux), WINDOWS: _codes(windows), MACOS: _codes(macos)},
                  {names[k]: _codes(v) for k, v in offer.items()}, shift, alike)


def _same_letter(name: str, key: str) -> Action:
    return _a(name, f"LCTL(KC_{key})", f"LCTL(KC_{key})", f"LGUI(KC_{key})")


ACTIONS: Tuple[Action, ...] = (
    *(_same_letter(n, k) for n, k in (
        ("Copy", "C"), ("Paste", "V"), ("Cut", "X"), ("Undo", "Z"), ("Select all", "A"), ("Save", "S"), ("Find", "F"),
        ("Print", "P"), ("Open", "O"), ("New window", "N"), ("New tab", "T"), ("Close tab", "W"), ("Address bar", "L"),
        ("Reload", "R"), ("Bold", "B"), ("Italic", "I"), ("Zoom in", "EQL"),
        ("Zoom out", "MINS"), ("Zoom reset", "0"))),
    _a("Redo", "LCS(KC_Z) LCTL(KC_Y)", "LCTL(KC_Y) LCS(KC_Z)", "LSG(KC_Z)"),
    _a("Reopen tab", "LCS(KC_T)", "LCS(KC_T)", "LSG(KC_T)"),
    _a("Hard reload", "LCS(KC_R)", "LCS(KC_R)", "LSG(KC_R)"),
    _a("Paste as plain text", "LCS(KC_V)", "LCS(KC_V)", "LGUI(LALT(LSFT(KC_V)))"),
    _a("Next tab", "LCTL(KC_TAB)", "LCTL(KC_TAB)", "LCTL(KC_TAB)"),
    _a("Previous tab", "LCS(KC_TAB)", "LCS(KC_TAB)", "LCS(KC_TAB)"),
    _a("Browser back", "LALT(KC_LEFT)", "LALT(KC_LEFT)", "LGUI(KC_LBRC)"),
    _a("Browser forward", "LALT(KC_RGHT)", "LALT(KC_RGHT)", "LGUI(KC_RBRC)"),
    _a("Word left", "LCTL(KC_LEFT)", "LCTL(KC_LEFT)", "LALT(KC_LEFT)", shift=True),
    _a("Word right", "LCTL(KC_RGHT)", "LCTL(KC_RGHT)", "LALT(KC_RGHT)", shift=True),
    _a("Start of line", "KC_HOME", "KC_HOME", "LGUI(KC_LEFT)", shift=True),
    _a("End of line", "KC_END", "KC_END", "LGUI(KC_RGHT)", shift=True),
    _a("Start of document", "LCTL(KC_HOME)", "LCTL(KC_HOME)", "LGUI(KC_UP)", shift=True),
    _a("End of document", "LCTL(KC_END)", "LCTL(KC_END)", "LGUI(KC_DOWN)", shift=True),
    _a("Delete word", "LCTL(KC_BSPC)", "LCTL(KC_BSPC)", "LALT(KC_BSPC)"),
    _a("Previous desktop", "LCG(KC_LEFT)", "LCG(KC_LEFT)", "LCTL(KC_LEFT)"),
    _a("Next desktop", "LCG(KC_RGHT)", "LCG(KC_RGHT)", "LCTL(KC_RGHT)"),
    _a("Desktop above", "LCG(KC_UP)", "", ""),
    _a("Desktop below", "LCG(KC_DOWN)", "", ""),
    _a("Overview", "LGUI(KC_W)", "LGUI(KC_TAB)", "LCTL(KC_UP)"),
    _a("Desktop grid", "LGUI(KC_G)", "", "", on_windows="LGUI(KC_TAB)", on_macos="LCTL(KC_UP)"),
    _a("All windows", "LCTL(KC_F10) LCTL(KC_F9)", "", "", on_windows="LGUI(KC_TAB) LALT(KC_TAB)",
       on_macos="LCTL(KC_UP) LCTL(KC_DOWN)"),
    _a("Windows of the program", "LALT(KC_GRV)", "", "LGUI(KC_GRV)", on_windows="LALT(KC_TAB) LGUI(KC_TAB)"),
    _a("Show desktop", "LGUI(KC_D)", "LGUI(KC_D)", "KC_F11 LGUI(KC_F3)"),
    _a("Peek at desktop", "", "LGUI(KC_COMM)", "", on_linux="LGUI(KC_D)", on_macos="KC_F11"),
    _a("Switch window", "LALT(KC_TAB)", "LALT(KC_TAB)", "LGUI(KC_TAB)"),
    _a("Previous window", "LSA(KC_TAB)", "LSA(KC_TAB)", "LSG(KC_TAB)"),
    _a("Close window", "LALT(KC_F4)", "LALT(KC_F4)", "", on_macos="LGUI(KC_W) LGUI(KC_Q)"),
    _a("Quit program", "LCTL(KC_Q)", "", "LGUI(KC_Q)", on_windows="LALT(KC_F4)"),
    _a("Full screen", "KC_F11", "KC_F11", "LCG(KC_F)"),
    _a("Window to the left half", "LGUI(KC_LEFT)", "LGUI(KC_LEFT)", ""),
    _a("Window to the right half", "LGUI(KC_RGHT)", "LGUI(KC_RGHT)", ""),
    _a("Window to the top half", "LGUI(KC_UP)", "LGUI(LALT(KC_UP))", "", alike=True),  # not on Windows 10
    _a("Window to the bottom half", "LGUI(KC_DOWN)", "LGUI(LALT(KC_DOWN))", "", alike=True),
    _a("Maximize", "LGUI(KC_PGUP)", "LGUI(KC_UP)", ""),
    # Windows first restores a maximized window and minimizes it the second time
    _a("Minimize", "LGUI(KC_PGDN)", "LGUI(KC_DOWN)", "LGUI(KC_M)", alike=True),
    _a("Window to the next screen", "LSG(KC_RGHT)", "LSG(KC_RGHT)", ""),
    _a("Window to the previous screen", "LSG(KC_LEFT)", "LSG(KC_LEFT)", ""),
    _a("Lock screen", "LGUI(KC_L) LCA(KC_L)", "LGUI(KC_L)", "LCG(KC_Q)"),
    _a("Start a program", "LALT(KC_F2) LALT(KC_SPC)", "LGUI(KC_R)", "LGUI(KC_SPC)"),
    _a("Search", "", "LGUI(KC_S)", "", on_linux="LALT(KC_SPC)", on_macos="LGUI(KC_SPC)"),
    _a("File manager", "LGUI(KC_E)", "LGUI(KC_E)", ""),
    _a("Clipboard history", "LGUI(KC_V)", "LGUI(KC_V)", ""),
    _a("Emoji", "LGUI(KC_DOT)", "LGUI(KC_DOT)", "LCG(KC_SPC)"),
    _a("Screenshot of a region", "LSG(KC_PSCR) LSG(KC_S)", "LSG(KC_S)", "LSG(KC_4)"),
    _a("Screenshot", "KC_PSCR", "KC_PSCR", "LSG(KC_3)"),
    _a("Running programs", "LGUI(KC_ESC)", "LCS(KC_ESC)", "LGUI(LALT(KC_ESC))"),
)


@dataclass(frozen=True)
class Found:
    """What becomes of one key."""

    status: str
    code: int
    name: str = ""  # what it does, if known
    reason: str = ""
    choices: Tuple[int, ...] = ()


@dataclass
class Entry:
    """One action of the setup. `kind`: button, gesture, wheel, taphold, macro or drag. `layer` is -1 for what
    all layers share. `index`: the column of a button or gesture cell, the direction of a gesture for all layers, the
    slot of a macro or Tap / Hold, or the direction of a drag action. `part`: the field, for wheels ("left_cw"), Tap /
    Hold ("double_tap") and drag actions ("drag_action_keys", "dragact2_keys")."""

    status: str
    kind: str
    layer: int
    index: int
    old: int  # keycode; 0 for a macro
    new: int
    old_text: str
    new_text: str
    part: str = ""
    name: str = ""
    reason: str = ""
    choices: Tuple[Tuple[int, str], ...] = ()  # keycode and text, for one click
    program: str = ""  # a macro that starts one


@dataclass
class Result:
    profile: object
    entries: List[Entry]

    def of(self, status: str) -> List[Entry]:
        return [e for e in self.entries if e.status == status]


# ---- one key ---------------------------------------------------------------------------------

_MOD_WORDS = {
    LINUX: ("Ctrl", "Meta", "Alt", "Shift"), WINDOWS: ("Ctrl", "Win", "Alt", "Shift"),
    MACOS: ("Control", "Cmd", "Option", "Shift")}


def key_text(code: int, system: str) -> str:
    """The keys in that system's words: "Win+Tab"."""
    mod_tap = QK_MOD_TAP_MIN <= code <= QK_MOD_TAP_MAX
    if not 0x0100 <= code <= 0x1FFF and not mod_tap:
        return builtin_description(code) if code not in range(0xE0, 0xE8) else (
            _MOD_WORDS[system][{0: 0, 1: 3, 2: 2, 3: 1}[(code - 0xE0) % 4]])
    ctrl, gui, alt, shift = _MOD_WORDS[system]
    held = [w for bit, w in ((QK_LCTL, ctrl), (QK_LGUI, gui), (QK_LALT, alt), (QK_LSFT, shift)) if code & bit]
    key = BASIC_KEYCODES.get(code & 0xFF, ("", f"0x{code & 0xFF:02X}"))[1]
    return f"Hold {'+'.join(held)} / Tap {key}" if mod_tap else "+".join(held + [key])


def _text(code: int, system: str, name: str) -> str:
    keys = key_text(code, system)
    # Kloopy's own actions ("Zoom with the Ball (Cmd)") say it themselves
    return f"{name} ({keys})" if name and code <= 0x1FFF else keys


def _swap(code: int, to: str) -> int:
    """Ctrl ↔ Cmd, the likeliest form of a program's own shortcut."""
    if to == MACOS and code & QK_LCTL and not code & QK_LGUI:
        return code & ~QK_LCTL | QK_LGUI
    if to != MACOS and code & QK_LGUI and not code & QK_LCTL:
        return code & ~QK_LGUI | QK_LCTL
    return code


def convert_key(code: int, source: str, target: str) -> Found:
    """One keycode. Layer keys, mouse buttons, media keys and Kloopy's own actions mean the same everywhere."""
    mac = MACOS in (source, target) and source != target
    if source == target:
        return Found(UNCHANGED, code)
    if code == (ZOOM if target == MACOS else ZOOM_CMD) and mac:
        return Found(CONVERTED, ZOOM_CMD if target == MACOS else ZOOM, "Zoom with the ball")
    if code == (MODE_ZOOM if target == MACOS else MODE_ZOOM_CMD) and mac:
        return Found(CONVERTED, MODE_ZOOM_CMD if target == MACOS else MODE_ZOOM, "Zoom with the ball on / off")
    if code in (TASK_NEXT, TASK_PREV) and mac:  # which key they hold is one setting for all layers
        return Found(CHECK, code, "Switch window", NO_MATCH, 
                     (parse_keycode("LGUI(KC_TAB)"),) if target == MACOS else ())
    if QK_MOD_TAP_MIN <= code <= QK_MOD_TAP_MAX:
        if not mac or not code & 0x0F00 & ~QK_LSFT:
            return Found(UNCHANGED, code)
        other = _swap(code, target)  # held for Ctrl+click it is Cmd there, but it may be meant as Ctrl
        return Found(CHECK, code, "", SEVERAL, (other, code)) if other != code else Found(CHECK, code, "", OWN_SHORTCUT)
    if code in range(0xE0, 0xE8):  # a modifier alone, for example held for Ctrl+click
        other = {0xE0: 0xE3, 0xE4: 0xE7} if target == MACOS else {0xE3: 0xE0, 0xE7: 0xE4}
        return Found(CHECK, code, "", SEVERAL, (other[code], code)) if mac and code in other else Found(UNCHANGED, code)
    if code > 0x1FFF or code <= 0x0001:
        return Found(UNCHANGED, code)

    hits = [(a, 0) for a in ACTIONS if code in a.keys[source]]
    if not hits and code & QK_LSFT:
        plain = code & ~QK_LSFT
        hits = [(a, QK_LSFT) for a in ACTIONS if a.shift and plain in a.keys[source]]
    if hits:
        name = hits[0][0].name + (", selecting" if hits[0][1] else "")
        if any(code & ~held in a.keys[target] for a, held in hits):
            return Found(UNCHANGED, code, name)
        there = tuple(dict.fromkeys(a.keys[target][0] | held for a, held in hits if a.keys[target]))
        if len(there) == 1 and not any(a.alike for a, _held in hits):
            return Found(CONVERTED, there[0], name)
        there += tuple(c for a, held in hits if not a.keys[target] for c in a.offer.get(target, ()))
        return Found(CHECK, code, name, SEVERAL if len(there) > 1 else NO_MATCH, there)
    mods = code & MODS
    if code & QK_RMODS and mods & (QK_LCTL | QK_LALT):  # AltGr and right Ctrl
        return Found(CHECK, code, "", OWN_SHORTCUT) if mac else Found(UNCHANGED, code)
    if mods & QK_LGUI and source != MACOS or mods & QK_LCTL and mods & QK_LALT:
        return Found(CHECK, code, "", NO_MATCH)  # such shortcuts belong to the system
    known = next((a.name for a in ACTIONS if code in a.keys[target]), "")
    if known:  # no shortcut to convert, but there it would do that
        return Found(CHECK, code, known, OTHER_THERE)
    if mac and mods & ~QK_LSFT:
        other = _swap(code, target)
        return Found(CHECK, code, "", OWN_SHORTCUT, (other,) if other != code else ())
    return Found(UNCHANGED, code)


# ---- macros ----------------------------------------------------------------------------------

def _shortcuts(steps: Sequence[MacroStep]) -> List[Tuple[int, int, int]]:
    """The shortcuts in a macro: (first step, step after the last, keycode). A key that is pressed and let go in
    another order, and modifiers held over text, count as -1: they can't be converted as one key."""
    left = {0xE0: QK_LCTL, 0xE1: QK_LSFT, 0xE2: QK_LALT, 0xE3: QK_LGUI}
    out, i = [], 0
    while i < len(steps):
        s = steps[i]
        if s.kind == "tap":
            out.append((i, i + 1, int(s.value)))
        elif s.kind in ("down", "up"):
            j, held = i, []
            while j < len(steps) and steps[j].kind == "down" and int(steps[j].value) in left:
                held.append(int(steps[j].value))
                j += 1
            n = len(held)
            ups = [int(x.value) for x in steps[j + 1:j + 1 + n] if x.kind == "up"]
            if n and j < len(steps) and steps[j].kind == "tap" and sorted(ups) == sorted(held):
                out.append((i, j + 1 + n, sum({left[h] for h in held}) | int(steps[j].value)))
                i = j + 1 + n
                continue
            out.append((i, i + 1, -1 if int(s.value) not in (0xE1, 0xE5) else 0))
        i += 1
    return out


def _launch(steps: Sequence[MacroStep], source: str) -> Optional[Tuple[int, str]]:
    """(step after the launcher's shortcut, the program) if a macro opens a program and does nothing else."""
    found = _shortcuts(steps)
    if not found or found[0][0] != 0 or found[0][2] not in next(
            a for a in ACTIONS if a.name == "Start a program").keys[source]:
        return None
    end = found[0][1]
    rest = [s for s in steps[end:] if s.kind != "delay"]
    if not rest or rest[0].kind != "text":
        return None
    text = str(rest[0].value)
    if len(rest) == 1 and text.endswith("\n") or len(rest) == 2 and (rest[1].kind, rest[1].value) == ("tap", 0x28):
        return (end, text.strip()) if "\n" not in text.strip() else None
    return None


def program_of(slot: MacroSlot) -> Optional[Tuple[str, str]]:
    """(system, program as typed) of a macro that opens a program. Each system's launcher has shortcuts of its
    own, so the steps say what the macro was made for, and nothing has to be kept beside them."""
    from .keyboard_layouts import typed_slot

    for system in SYSTEMS:
        started = _launch(typed_slot(slot).steps, system) or _launch(slot.steps, system)
        if started:
            return system, started[1]
    return None


def with_program(slot: MacroSlot, program: str) -> MacroSlot:
    """The same macro for a program of another name; launcher, waits and keyboard layout stay. MacroError: the
    layout has no key for a character. ValueError: no name, or the macro doesn't open a program."""
    from .keyboard_layouts import stored_slot, typed_slot

    program = program.strip()
    if not program or "\n" in program or program_of(slot) is None:
        raise ValueError("Enter the program's name.")
    typed = typed_slot(slot)
    steps = [MacroStep("text", program + ("\n" if str(s.value).endswith("\n") else "")) if s.kind == "text" else s
             for s in typed.steps]
    return stored_slot(replace(typed, steps=steps))


def convert_macro(slot: MacroSlot, source: str, target: str) -> Tuple[MacroSlot, str, str, str]:
    """(macro, status, reason, program). One that can't be converted completely stays as it was, so it
    never does half of each."""
    made_for = program_of(slot)
    if made_for and source != target:
        system, program = made_for
        if system == target:
            return slot, UNCHANGED, "", program
        started = _launch(slot.steps, system)
        if started is None:
            return slot, CHECK, PROGRAM, program
        _label, keys, wait = LAUNCHERS[target]
        rest = list(slot.steps[started[0]:])
        if rest[0].kind == "delay":
            now = int(rest[0].value)  # the usual time becomes the usual one there, also on the way back
            rest[0] = MacroStep("delay", wait if now == LAUNCHERS[system][2] else max(wait, now))
        return replace(slot, steps=steps_for_keycode(parse_keycode(keys)) + rest), CHECK, PROGRAM, program
    from .keyboard_layouts import to_stored, typed_slot

    typed = typed_slot(slot)  # the table goes by what a shortcut means, not by where its key is
    out, at, changed, reason = [], 0, False, ""
    for first, after, code in _shortcuts(typed.steps):
        found = convert_key(code, source, target) if code > 0 else None
        if code == -1 and source != target:
            reason = reason or OWN_SHORTCUT
        if found is not None and found.status == CHECK:
            reason = reason or found.reason
        if found is not None and found.status == CONVERTED:
            out += list(typed.steps[at:first]) + steps_for_keycode(found.code)
            at, changed = after, True
    if reason:
        return slot, CHECK, reason, ""
    if not changed:
        return slot, UNCHANGED, "", ""
    return replace(slot, steps=to_stored(out + list(typed.steps[at:]), typed.layout)), CONVERTED, "", ""


# ---- an entry's place in a profile ----

def value_at(profile, e: Entry) -> object:
    """The key code, or a macro's steps, at the entry's place; None: there is no such place."""
    cfg = profile.custom_config
    try:
        if e.kind == "macro":
            return copy.deepcopy(profile.macros[e.index].steps)
        if e.kind == "button" or e.kind == "gesture" and e.layer >= 0:
            return profile.keymap[e.layer][e.index]
        if e.kind == "gesture":
            return cfg.gestures.keycodes[e.index]
        if e.kind == "long":
            return cfg.long.keys[e.layer][e.index]
        if e.kind == "wheel":
            return getattr(cfg.wheels.layers[e.layer], e.part)
        if e.kind == "taphold":
            return getattr(cfg.taphold[e.index], e.part)
        return getattr(cfg.extras if e.part == "drag_action_keys" else cfg.more, e.part)[e.index]
    except (AttributeError, IndexError, TypeError):
        return None


def put_at(profile, e: Entry, value) -> None:
    """The other way round, in place. The place must be there."""
    cfg = profile.custom_config
    if e.kind == "macro":
        profile.macros[e.index] = replace(profile.macros[e.index], steps=value)
    elif e.kind == "button" or e.kind == "gesture" and e.layer >= 0:
        profile.keymap[e.layer][e.index] = value
    elif e.kind == "gesture":
        cfg.gestures.keycodes[e.index] = value
    elif e.kind == "long":
        cfg.long.keys[e.layer][e.index] = value
    elif e.kind == "wheel":
        setattr(cfg.wheels.layers[e.layer], e.part, value)
    elif e.kind == "taphold":
        cfg.taphold[e.index] = replace(cfg.taphold[e.index], **{e.part: value})
    else:
        getattr(cfg.extras if e.part == "drag_action_keys" else cfg.more, e.part)[e.index] = value


# ---- a whole setup ---------------------------------------------------------------------------

_TH_PARTS = ("tap", "hold", "double_tap", "tap_hold")
_WHEELS = (("left_mode", ("left_cw", "left_ccw")), ("right_mode", ("right_cw", "right_ccw")))


def _entry(found: Found, kind: str, layer: int, index: int, old: int, systems: Tuple[str, str],
           part: str = "") -> Entry:
    source, target = systems
    new_system = target if found.status != CHECK else source
    new_text = _text(found.code, new_system, found.name)
    if found.status == CONVERTED and old in (TASK_NEXT, TASK_PREV):  # same key, other setting
        new_text = new_text.replace("Alt+Tab", "Cmd+Tab") if target == MACOS else new_text
    return Entry(found.status, kind, layer, index, old, found.code, _text(old, source, found.name), new_text,
                 part, found.name, found.reason,
                 tuple((c, key_text(c, target)) for c in found.choices))


class _Job:
    def __init__(self, profile, source: str, target: str) -> None:
        for system in (source, target):
            if system not in SYSTEMS:
                raise ValueError(f"Unknown system: {system}")
        self.p = copy.deepcopy(profile)
        self.systems = (source, target)
        self.entries: List[Entry] = []
        self.renamed: Dict[int, int] = {}
        self.switcher = False  # the window switcher's setting was converted, so its keys are right

    def key(self, code: int, kind: str, layer: int, index: int, part: str = "") -> int:
        if code <= 1:  # nothing there, or transparent
            return code
        found = convert_key(code, *self.systems)
        if self.switcher and code in (TASK_NEXT, TASK_PREV):
            found = Found(CONVERTED, code, "Switch window")
        self.entries.append(_entry(found, kind, layer, index, code, self.systems, part))
        if found.status == CONVERTED and found.code != code:
            self.renamed[code] = found.code
        return found.code

    def row(self, layer: int, keys: Sequence[int]) -> List[int]:
        first = self.p.model.gesture_cells_col
        return [self.key(c, "gesture" if 0 <= first <= i < first + 8 else "button", layer, i)
                for i, c in enumerate(keys)]

    def wheel(self, layer: int, wheel) -> None:
        for mode, parts in _WHEELS:
            if getattr(wheel, mode) == WHEEL_MODE_CUSTOM_KEYS:
                for part in parts:
                    setattr(wheel, part, self.key(getattr(wheel, part), "wheel", layer,
                                                  0 if mode == "left_mode" else 1, part))

    def taphold(self, index: int, slot: TapHoldSlot) -> TapHoldSlot:
        return replace(slot, **{p: self.key(getattr(slot, p), "taphold", -1, index, p) for p in _TH_PARTS})

    def macro(self, index: int, slot: MacroSlot) -> MacroSlot:
        new, status, reason, program = convert_macro(slot, *self.systems)
        self.entries.append(Entry(status, "macro", -1, index, 0, 0,
                                  macro_title(index, slot, 60), macro_title(index, new, 60),
                                  name=slot.name, reason=reason, program=program))
        return new

    def names(self) -> None:
        """The user's name for a shortcut belongs to its new keys, too."""
        for names in (self.p.action_names, *self.p.layer_action_names.values()):
            for old, new in self.renamed.items():
                if old in names:
                    names.setdefault(new, names[old])


def switcher_for(mods: int, source: str, target: str) -> int:
    """The key that "Switch window" holds, on the other system."""
    if MACOS in (source, target) and source != target:
        old, new = (MOD_LALT, MOD_LGUI) if target == MACOS else (MOD_LGUI, MOD_LALT)
        return new if mods == old else mods
    return mods


def convert_setup(profile, source: str, target: str) -> Result:
    """The whole setup, as a new profile. `profile` stays as it is."""
    job = _Job(profile, source, target)
    p, cfg = job.p, job.p.custom_config
    if cfg is not None:
        mods = switcher_for(cfg.extras.taskswitch_mods, source, target)
        if mods != cfg.extras.taskswitch_mods:
            cfg.extras.taskswitch_mods, job.switcher = mods, True
    p.keymap = [job.row(i, row) for i, row in enumerate(p.keymap)]
    if cfg is not None:
        if p.model.gesture_cells_col < 0:
            cfg.gestures.keycodes = [job.key(c, "gesture", -1, i) for i, c in enumerate(cfg.gestures.keycodes)]
        if p.model.has_wheels:
            for i, wheel in enumerate(cfg.wheels.layers):
                job.wheel(i, wheel)
        cfg.taphold = [job.taphold(i, s) for i, s in enumerate(cfg.taphold)]
        cfg.extras.drag_action_keys = [job.key(c, "drag", -1, i, "drag_action_keys")
                                       for i, c in enumerate(cfg.extras.drag_action_keys)]
        if cfg.more is not None:
            cfg.more.dragact2_keys = [job.key(c, "drag", -1, i, "dragact2_keys")
                                      for i, c in enumerate(cfg.more.dragact2_keys)]
        if cfg.long is not None:
            cfg.long.keys = [[job.key(c, "long", n, i) if c else 0 for i, c in enumerate(row)]
                             for n, row in enumerate(cfg.long.keys)]
    if p.macros:
        p.macros = [job.macro(i, m) if m.steps else m for i, m in enumerate(p.macros)]
    job.names()
    return Result(p, job.entries)


def convert_layer(profile, layer: int, into: int, source: str, target: str) -> Result:
    """One layer, converted into another one. What the layers share stays as it is: a macro or Tap / Hold
    slot that would change gets a converted copy in a free slot."""
    count = len(profile.keymap)
    if layer == into or not (0 <= layer < count and 0 <= into < count):
        raise ValueError("Choose two different layers.")
    job = _Job(profile, source, target)
    p, cfg = job.p, job.p.custom_config
    keymap = [list(r) for r in p.keymap]
    keymap[into] = [0] * len(keymap[into])  # what it held is no longer used
    wheels = cfg.wheels.layers if cfg is not None and p.model.has_wheels else []
    moved: Dict[int, int] = {}  # key of a shared slot → key of its copy

    # what other layers, gestures and Tap / Hold slots run isn't free, even if it is still empty
    used = {c for row in keymap for c in row}
    for i, w in enumerate(wheels):
        if i != into:
            used |= {getattr(w, part) for _mode, parts in _WHEELS for part in parts}
    if cfg is not None:
        used |= set(cfg.gestures.keycodes) | {getattr(t, part) for t in cfg.taphold for part in _TH_PARTS}
        used |= {*cfg.extras.drag_action_keys, *(cfg.more.dragact2_keys if cfg.more is not None else ())}
        used |= {c for i, row in enumerate(cfg.long.keys if cfg.long is not None else ()) if i != into for c in row}
    busy: Set[int] = set()  # Tap / Hold slots being copied: one may name another that names it

    def shared(code: int) -> Tuple[int, bool]:
        """The key to use, and whether a copy was needed but had no room."""
        if code in moved or code in busy:
            return moved.get(code, code), False
        i = code - QK_MACRO
        if QK_MACRO <= code <= QK_MACRO_MAX and p.macros and i < len(p.macros) and p.macros[i].steps:
            new, status, _reason, _program = convert_macro(p.macros[i], source, target)
            if new.steps == p.macros[i].steps:
                if status == CHECK:
                    job.macro(i, p.macros[i])
                moved[code] = code
                return code, False
            free = next((n for n, m in enumerate(p.macros)
                         if not m.steps and not m.name and QK_MACRO + n not in used), None)
            if free is None:
                return code, True
            job.macro(i, p.macros[i])
            job.entries[-1].index = free
            p.macros[free] = replace(new, name=f"{new.name} ({target})" if new.name else "")
            moved[code] = QK_MACRO + free
            used.add(QK_MACRO + free)
            return moved[code], False
        i = code - TH_FIRST
        if cfg is not None and 0 <= i < len(cfg.taphold) and not cfg.taphold[i].empty:
            busy.add(code)
            before = len(job.entries)
            old, full = cfg.taphold[i], False
            new = job.taphold(i, old)
            for part in _TH_PARTS:
                inner, no_room = shared(getattr(new, part))
                new, full = replace(new, **{part: inner}), full or no_room
            mine = [e for e in job.entries[before:] if e.kind == "taphold"]
            if new == old:
                job.entries[before:] = [e for e in job.entries[before:] if e.status == CHECK]
                moved[code] = code
                return code, full
            free = next((n for n, s in enumerate(cfg.taphold) if s.empty and TH_FIRST + n not in used), None)
            if free is None:
                job.entries[before:] = [e for e in job.entries[before:] if e not in mine]
                return code, True
            for e in mine:
                e.index = free
            cfg.taphold[free] = new
            moved[code] = TH_FIRST + free
            used.add(TH_FIRST + free)
            return moved[code], full
        return code, False

    def place(code: int, kind: str, index: int, part: str = "") -> int:
        if layer_of_key(code) == layer:  # leads to itself
            code = remap_layer_key(code, {layer: into})
        key, full = shared(code)
        if full:
            job.entries.append(Entry(CHECK, kind, into, index, code, code, builtin_description(code),
                                     builtin_description(code), part, reason=NO_SLOT))
            return code
        if key != code:
            job.entries.append(Entry(CONVERTED, kind, into, index, code, key, builtin_description(code),
                                     builtin_description(key), part))
            return key
        return job.key(code, kind, into, index, part)

    first = p.model.gesture_cells_col
    p.keymap[into] = [place(c, "gesture" if 0 <= first <= i < first + 8 else "button", i) if c > 1 else c
                      for i, c in enumerate(p.keymap[layer])]
    if max(layer, into) < len(wheels):
        wheel = copy.deepcopy(wheels[layer])
        for mode, parts in _WHEELS:
            if getattr(wheel, mode) == WHEEL_MODE_CUSTOM_KEYS:
                for part in parts:
                    code = getattr(wheel, part)
                    if code > 1:
                        setattr(wheel, part, place(code, "wheel", 0 if mode == "left_mode" else 1, part))
        wheels[into] = wheel
    if cfg is not None and cfg.long is not None and max(layer, into) < len(cfg.long.keys):
        cfg.long.keys[into] = [place(c, "long", i) if c else 0 for i, c in enumerate(cfg.long.keys[layer])]
    names = p.layer_action_names.pop(layer, None)
    p.layer_action_names.pop(into, None)
    if names is not None:
        p.layer_action_names[layer] = names
        p.layer_action_names[into] = {job.renamed.get(c, c): n for c, n in names.items()}
    for old, new in job.renamed.items():
        if old in p.action_names:
            p.action_names.setdefault(new, p.action_names[old])
    return Result(p, job.entries)
