"""One click to the shortcuts of this computer's system, for a trackball that is used on several computers.

"Convert for Another System" (convert_system.py) asks about every shortcut without a clear match. Here each
computer remembers what its user chose, so that is asked once only. Kept in system_setups.json on this computer,
for each trackball:

- own: what each place of the setup had when it was last right for this computer
- pairs: what a place had when it came from another computer, and what the user made of it here

So switching back gives exactly what was there before, also where converting there and back would not. A place that
was changed meanwhile on the other computer is converted as usual. The trackball itself isn't asked which system
its setup is for, and nothing is written here to it: the result is a profile. No window code.
"""

from __future__ import annotations

import json
import os
from collections import Counter
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import convert_system as cs
from .macros import MacroError, MacroStep, make_private

FILE = "system_setups.json"
MOST_PAIRS = 8  # per place


def place_key(e: cs.Entry) -> str:
    return f"{e.kind}:{e.layer}:{e.index}:{e.part}"


def _plain(value: Any) -> Any:
    """As it is kept in the file."""
    return [s.to_dict() for s in value] if isinstance(value, list) else value


@dataclass
class Memory:
    """What this computer knows about one trackball."""

    own: Dict[str, Any] = field(default_factory=dict)  # place → value
    pairs: Dict[str, List[List[Any]]] = field(default_factory=dict)  # place → [there, here], the newest last

    def here(self, place: str, there: Any) -> Any:
        return next((mine for other, mine in reversed(self.pairs.get(place, [])) if other == there), None)


# ---- which system a setup is for ----

_ALONE = range(0xE0, 0xE8)  # a modifier by itself: the overview on GNOME, but every system has a use for the key


def _votes(profile, systems: Tuple[str, ...]) -> Counter:
    """How many of its shortcuts say each system. Only those count that mean the same thing on every one of `systems`
    that has them, or that exist on one of them only."""
    votes: Counter = Counter()
    for e in cs.convert_setup(profile, cs.LINUX, cs.LINUX).entries:
        if e.kind == "macro":
            started = cs.program_of(profile.macros[e.index])
            if started:
                votes.update(s for s in systems if cs.same_launcher(started[0], s))
            continue
        if e.old in _ALONE:
            continue
        has = {system: a.name for a in cs.ACTIONS for system in systems if e.old in a.keys[system]}
        if has and len(has) < len(systems) and len(set(has.values())) == 1:
            votes.update(has.keys())
    return votes


def likely_systems(profile) -> List[str]:
    """The system most of its shortcuts belong to, several if they are split evenly, none if they say nothing.

    KDE and GNOME have much in common and use a few keys for different things (Meta+Page Up), so each is compared with
    the other systems on its own: GNOME can't make a setup for KDE, Windows or macOS look unclear. If both come out on
    top, the one that knows more of the shortcuts is it."""
    votes = _votes(profile, tuple(s for s in cs.SYSTEMS if s != cs.GNOME))
    votes[cs.GNOME] = _votes(profile, tuple(s for s in cs.SYSTEMS if s != cs.LINUX))[cs.GNOME]
    best = [s for s in cs.SYSTEMS if votes[s] and votes[s] == max(votes.values())]
    if cs.LINUX in best and cs.GNOME in best:
        old = [e.old for e in cs.convert_setup(profile, cs.LINUX, cs.LINUX).entries if e.kind != "macro"
               and e.old not in _ALONE]
        knows = {s: sum(any(code in a.keys[s] for a in cs.ACTIONS) for code in old) for s in (cs.LINUX, cs.GNOME)}
        if knows[cs.LINUX] != knows[cs.GNOME]:
            best.remove(min(knows, key=lambda s: knows[s]))
    return best


def system_of(profile, here: Optional[str] = None) -> Optional[str]:
    """The one likely system; None if there is none or `here` is one of several. Split between systems that aren't
    `here`: one of those, as it is for another one in any case."""
    best = likely_systems(profile)
    if len(best) == 1 or best and here is not None and here not in best:
        return best[0]
    return None


def places_of(profile) -> Dict[str, Any]:
    return {place_key(e): _plain(cs.value_at(profile, e)) for e in cs.convert_setup(profile, cs.LINUX, cs.LINUX).entries}


def is_own(profile, memory: Memory) -> bool:
    """The setup is the one this computer had last, or differs only where it has nothing remembered."""
    places = places_of(profile)
    return bool(memory.own) and all(places.get(k, v) == v for k, v in memory.own.items())


# ---- switching ----

def _fits(entry: cs.Entry, there: Any, own: Any, profile, source: str, target: str) -> bool:
    """Whether `own`, from this computer, is the same thing as `there`: then it is simply put back."""
    if own is None:
        return False
    if own == there:  # nobody changed it: also a shortcut without a clear match, which was left as it is
        return True
    if entry.kind == "macro":
        slot = profile.macros[entry.index]
        try:
            mine = replace(slot, steps=[MacroStep.from_dict(d) for d in own])
        except (MacroError, AttributeError, TypeError, ValueError):
            return False
        one, two = cs.program_of(slot), cs.program_of(mine)
        if one and two:
            return one[1] == two[1]
        there_from_mine, status, _reason, _program = cs.convert_macro(mine, target, source)
        return status != cs.CHECK and _plain(there_from_mine.steps) == there
    found = cs.convert_key(own, target, source)
    return found.code == there and found.status != cs.CHECK or there in found.choices


SWITCHER = "switcher"  # in Memory, like a place: the key "Switch window" holds


def _switcher(profile) -> Optional[int]:
    cfg = profile.custom_config
    return None if cfg is None else cfg.extras.taskswitch_mods


def _in_steps(value: Any) -> Any:
    return [MacroStep.from_dict(d) for d in value] if isinstance(value, list) else value


def switch_setup(profile, source: str, target: str, memory: Memory) -> cs.Result:
    """Like convert_setup, but what this computer remembers comes first. Entries that are still "check" have
    never been answered here: with any of them, show the preview; without, it can go straight to the trackball."""
    res = cs.convert_setup(profile, source, target)
    there, own = _switcher(profile), memory.own.get(SWITCHER)
    if there is not None:
        mine = memory.here(SWITCHER, there)
        if mine is None and isinstance(own, int) and cs.switcher_for(own, target, source) == there:
            mine = own
        if isinstance(mine, int):
            res.profile.custom_config.extras.taskswitch_mods = mine
    for i, e in enumerate(res.entries):
        there = _plain(cs.value_at(profile, e))
        place = place_key(e)
        mine = memory.here(place, there)
        if mine is None and _fits(e, there, memory.own.get(place), profile, source, target):
            mine = memory.own[place]
        if mine is None:
            continue
        try:
            value = _in_steps(mine)
            cs.put_at(res.profile, e, value)
        except (MacroError, AttributeError, TypeError, ValueError):
            continue
        status = cs.UNCHANGED if mine == there else cs.CONVERTED
        if e.kind == "macro":
            text = cs.macro_title(e.index, res.profile.macros[e.index], 60)
            res.entries[i] = replace(e, status=status, new_text=text, reason="", choices=())
            continue
        res.entries[i] = replace(e, status=status, new=value, new_text=cs.key_text(value, target), reason="", choices=())
        if e.old != value:
            for names in (res.profile.action_names, *res.profile.layer_action_names.values()):
                if e.old in names:
                    names.setdefault(value, names[e.old])
    return res


def learn(memory: Memory, before, after, entries: List[cs.Entry]) -> None:
    """After the user put a switched setup on the trackball: what they chose for each place."""
    for e in entries:
        there, here = (_plain(cs.value_at(p, e)) for p in (before, after))
        if there is None or here is None:
            continue
        place = place_key(e)
        kept = [p for p in memory.pairs.get(place, []) if p[0] != there]
        memory.pairs[place] = (kept + [[there, here]])[-MOST_PAIRS:]
    there, here = _switcher(before), _switcher(after)
    if there is not None and here is not None:
        kept = [p for p in memory.pairs.get(SWITCHER, []) if p[0] != there]
        memory.pairs[SWITCHER] = (kept + [[there, here]])[-MOST_PAIRS:]
    note_own(memory, after)


def note_own(memory: Memory, profile) -> None:
    """The setup on the trackball is right for this computer."""
    memory.own = places_of(profile)
    if _switcher(profile) is not None:
        memory.own[SWITCHER] = _switcher(profile)


# ---- the file ----

class SystemSetups:
    """system_setups.json: one Memory per trackball, by its serial number, or by model if it has none."""

    def __init__(self, base_dir: Path) -> None:
        self.path = base_dir / FILE

    def _load(self) -> Dict[str, Any]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def get(self, model_id: str, serial: str = "") -> Memory:
        raw = self._load().get(serial or model_id)
        own, pairs = (raw.get(k) if isinstance(raw, dict) else None for k in ("own", "pairs"))
        return Memory(own if isinstance(own, dict) else {},
                      {k: [p for p in v if isinstance(p, list) and len(p) == 2] for k, v in pairs.items()
                       if isinstance(v, list)} if isinstance(pairs, dict) else {})

    def set(self, model_id: str, memory: Memory, serial: str = "") -> bool:
        data = self._load()
        data[serial or model_id] = {"own": memory.own, "pairs": memory.pairs}
        part = self.path.with_suffix(".tmp")
        try:
            make_private(self.path.parent)
            part.write_text(json.dumps(data, ensure_ascii=False) + "\n", encoding="utf-8")
            os.replace(part, self.path)
        except OSError:
            return False
        return True


__all__ = ["Memory", "SystemSetups", "is_own", "learn", "likely_systems", "note_own", "places_of", "switch_setup", "system_of"]
