"""Settings tried out in the training: which ones belong to an exercise, the next value to try, and what to suggest
from the rounds so far. No window in here, and nothing is written: Trial (training.py) tries and keeps settings.

Two things count: how well it went (a score, higher is better) and how it felt (Knob.feels). A round keeps both in its
result as "tried": [{"knob", "value", "score", "feel", "with"}]. "with" holds the other settings that matter: the
same scroll speed feels different at another DPI, so only rounds with the same ones are added up.
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass, replace
from typing import Any, Dict, Hashable, List, Mapping, NamedTuple, Optional, Sequence, Tuple

from .custom_channel import CustomFwConfig, LiveTelemetry
from .training import ACCELERATION, DIRECTIONS, MAZE, OWN_GESTURES, SCROLL, SNIPER

ROUNDS = 3  # with a value before its score counts
CLEARLY = 1.05  # so much better than the value now, or it isn't worth changing
SURE = 2.0  # standard errors: a smaller difference can be chance
UP, RIGHT, DOWN = 1, 0, -1  # how it felt: the value should go up, is right, should go down


@dataclass(frozen=True)
class Knob:
    key: str
    name: str
    unit: str
    steps: Tuple[float, ...]
    feels: Tuple[str, str, str]  # what to choose from after a round, for UP, RIGHT, DOWN
    others: Tuple[str, ...] = ()  # settings that change what a value feels like

    def text(self, value: float) -> str:
        return "off" if self.key == "accel_smooth_ms" and not value else f"{value:g}{self.unit}"


SNIPER_DPI = Knob("sniper_dpi", "Sniper speed", " DPI", (100, 150, 200, 250, 300, 400, 500, 600, 800, 1000),
                  ("Too slow", "Just right", "Too fast"), ("accel_enabled",))
ACCEL_LIMIT = Knob("accel_limit", "Minimum factor", "", (0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.4, 0.5, 0.7),
                   ("Slow movements too slow", "Just right", "Slow movements too fast"),
                   ("dpi", "accel_offset", "accel_growth", "accel_takeoff"))
ACCEL_OFFSET = Knob("accel_offset", "Offset", "", (0.5, 1, 1.5, 2, 2.5, 3, 4, 5, 7),
                    ("Gets fast too early", "Just right", "Gets fast too late"),
                    ("dpi", "accel_limit", "accel_growth", "accel_takeoff"))
ACCEL_GROWTH = Knob("accel_growth", "Growth rate", "", (0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.4, 0.6, 1, 1.5, 2.5),
                    ("Full speed comes too late", "Just right", "Full speed comes too early"),
                    ("dpi", "accel_limit", "accel_offset", "accel_takeoff"))
ACCEL_TAKEOFF = Knob("accel_takeoff", "Takeoff", "", (0.5, 1, 1.5, 2, 3, 4, 6, 8, 10),
                     ("Starts too gradually", "Just right", "Starts too abruptly"),
                     ("dpi", "accel_limit", "accel_offset", "accel_growth"))
ACCEL = (ACCEL_LIMIT, ACCEL_OFFSET, ACCEL_GROWTH, ACCEL_TAKEOFF)  # all of drashna's module
ACCEL_SMOOTH = Knob("accel_smooth_ms", "Averaging", " ms", (0, 5, 10, 15, 20, 30, 50, 100),
                    ("Speed changes too abruptly", "Just right", "Reacts too late"),
                    ("dpi", "accel_limit", "accel_offset", "accel_growth", "accel_takeoff"))
ACCEL_ALL = (*ACCEL, ACCEL_SMOOTH)  # with firmware that can average the speed
SCROLL_DIV = Knob("drag_scroll_div_v", "Vertical divisor", "", (0.1, 0.2, 0.3, 0.5, 0.7, 1, 1.5, 2, 3, 5, 8),
                  ("Scrolls too fast", "Just right", "Scrolls too slowly"), ("dpi",))
FLICK = Knob("threshold", "Flick distance", " counts", (15, 20, 30, 40, 50, 65, 80, 100, 130, 170, 220),
             ("Too short: fires too early", "Just right", "Too far to roll"), ("dpi",))
DPI = Knob("dpi", "Pointer speed", " DPI", (400, 600, 800, 1000, 1200, 1600, 2000, 2400, 3200),
           ("Too slow", "Just right", "Too fast"), ("accel_enabled", "sniper_dpi"))
MAZE_SNIPER = replace(SNIPER_DPI, others=("accel_enabled", "dpi"))  # only the narrow parts are done with Sniper
KNOBS: Dict[str, Tuple[Knob, ...]] = {
    SNIPER: (SNIPER_DPI,), ACCELERATION: ACCEL, SCROLL: (SCROLL_DIV,),
    DIRECTIONS: (FLICK,), OWN_GESTURES: (FLICK,), MAZE: (DPI, MAZE_SNIPER),
}


def knobs_of(exercise: str, tel: Optional[LiveTelemetry]) -> Tuple[Knob, ...]:
    """The settings of an exercise that this trackball has."""
    if exercise == ACCELERATION and tel is not None and tel.has_pointer_extras:
        return ACCEL_ALL
    return KNOBS.get(exercise, ())


def _slot(cfg: CustomFwConfig) -> int:
    return cfg.hardware.active_dpi_index % len(cfg.hardware.dpi_presets)


def _value(cfg: CustomFwConfig, key: str) -> Any:
    if key == "dpi":
        return cfg.hardware.dpi_presets[_slot(cfg)]
    return getattr(cfg.gestures if key == "threshold" else cfg.extras if key == "accel_smooth_ms" else cfg.hardware, key)


def value(cfg: CustomFwConfig, knob: Knob) -> float:
    return _value(cfg, knob.key)


def with_value(cfg: CustomFwConfig, knob: Knob, to: float) -> CustomFwConfig:
    """A copy with this one setting changed, for Trial.set() and Trial.keep()."""
    cfg = copy.deepcopy(cfg)
    if knob.key == "dpi":
        cfg.hardware.dpi_presets[_slot(cfg)] = int(to)
    elif knob.key == "threshold":
        cfg.gestures.threshold = int(to)
    elif knob.key == "accel_smooth_ms":
        cfg.extras.accel_smooth_ms = int(to)
    else:
        setattr(cfg.hardware, knob.key, int(to) if knob.key == "sniper_dpi" else float(to))
    return cfg


def steps(knob: Knob, tel: Optional[LiveTelemetry] = None) -> List[float]:
    """The values this trackball can have."""
    low, high = knob.steps[0], knob.steps[-1]
    if tel is not None and knob.key in ("dpi", "sniper_dpi"):
        high = tel.dpi_max
        if knob is DPI or tel.protocol_version < 2:  # newer firmware slows Sniper down further by itself
            low = tel.dpi_min
    return [s for s in knob.steps if low <= s <= high]


def next_value(knob: Knob, now: float, feel: int, tel: Optional[LiveTelemetry] = None) -> Optional[float]:
    """One step further the way it should go; None: it felt right, or there is nothing further."""
    if feel == UP:
        return next((s for s in steps(knob, tel) if s > now + 1e-6), None)
    if feel == DOWN:
        return next((s for s in reversed(steps(knob, tel)) if s < now - 1e-6), None)
    return None


# ---- what is kept of a round ----
def tried(cfg: CustomFwConfig, knob: Knob, score: float, feel: Optional[int]) -> dict:
    """For the "tried" list of a result. feel None: the question wasn't answered."""
    return {"knob": knob.key, "value": round(value(cfg, knob), 2), "score": round(score, 3), "feel": feel,
            "with": _others(cfg, knob)}


def _others(cfg: CustomFwConfig, knob: Knob) -> dict:
    found = {k: _value(cfg, k) for k in knob.others}
    return {k: v if isinstance(v, bool) else round(v, 2) for k, v in found.items()}


def _number(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def rounds(runs: Sequence[dict], cfg: CustomFwConfig, knob: Knob) -> List[dict]:
    """What was tried with this setting while the others were as they are now, oldest first."""
    others = _others(cfg, knob)
    found = []
    for run in runs:
        for t in run["tried"] if isinstance(run.get("tried"), list) else ():
            if (isinstance(t, dict) and t.get("knob") == knob.key and t.get("with") == others and _number(t.get("value"))
                    and _number(t.get("score")) and t["score"] >= 0 and t.get("feel") in (None, UP, RIGHT, DOWN)):
                found.append(t)
    return found


# ---- the suggestion ----
def surely_better(scores: Mapping[Hashable, Sequence[float]], a: Hashable, b: Hashable) -> bool:
    """Whether `a` is clearly better than `b`, and by more than the scores of one and the same thing scatter."""
    means = {k: sum(v) / len(v) for k, v in scores.items() if v}
    if means[a] <= 0 or means[a] < CLEARLY * means[b]:
        return False
    if means[b] <= 0:
        return True
    off = [x / means[k] - 1 for k, v in scores.items() for x in v if means.get(k)]
    free = len(off) - sum(1 for m in means.values() if m)
    scatter = math.sqrt(sum(x * x for x in off) / free) if free > 0 else 0.0
    return means[a] / means[b] - 1 >= SURE * scatter * math.sqrt(1 / len(scores[a]) + 1 / len(scores[b]))


class Advice(NamedTuple):
    kind: str  # "keep": change to value for good; "try": play a round with it; "stay"; "more": play on
    value: Optional[float]
    words: str


def advice(runs: Sequence[dict], cfg: CustomFwConfig, knob: Knob, tel: Optional[LiveTelemetry] = None) -> Advice:
    """What to do about a setting. `cfg` has the settings that are stored, not the ones being tried.

    A value is suggested for good only after ROUNDS rounds with it and with the value now, if it was clearly better
    and didn't mostly feel wrong. Until then the feel leads to the next value to try."""
    now, by_value = round(value(cfg, knob), 2), {}
    for t in rounds(runs, cfg, knob):
        by_value.setdefault(round(t["value"], 2), []).append(t)

    def mean(v: float) -> float:
        return sum(t["score"] for t in by_value[v]) / len(by_value[v])

    def feel(v: float) -> int:
        """What most of the answers for a value say; RIGHT if they don't agree."""
        said = [t["feel"] for t in by_value.get(v, ()) if t["feel"] is not None]
        return next((f for f in (UP, DOWN) if said.count(f) * 2 > len(said)), RIGHT)

    enough = [v for v, ts in by_value.items() if len(ts) >= ROUNDS]
    if now in enough:
        scores = {v: [t["score"] for t in ts] for v, ts in by_value.items()}
        better = [v for v in enough if v != now and feel(v) == RIGHT and surely_better(scores, v, now)]
        if better:
            best = max(better, key=mean)
            return Advice("keep", best, f"You do better with {knob.text(best)}. Yours is {knob.text(now)}.")
    # follow the feel from the value now until one felt right or hasn't been tried enough
    at, seen = now, set()
    while at is not None and at not in seen and feel(at) != RIGHT:
        seen.add(at)
        at = next_value(knob, at, feel(at), tel)
        at = None if at is None else round(at, 2)
        if at is not None and any(at <= v if feel(v) == UP else at >= v for v in seen):
            at = None  # past a value that felt wrong the other way: yours is in between
    if at is None or at in seen:  # nothing further, or two neighbours that both feel wrong
        return Advice("stay", None, f"Nothing suits you clearly better than {knob.text(now)}.")
    if at != now:
        left = ROUNDS - len(by_value.get(at, ()))
        if left > 0:
            return Advice("try", at, f"Try {knob.text(at)}: {left} round{'s' if left > 1 else ''} to be sure.")
        if all(t["feel"] is None for t in by_value[at]):
            return Advice("more", None, f"Say how {knob.text(at)} felt for a suggestion.")
        left = ROUNDS - len(by_value[now])
        if left > 0:
            return Advice("try", now, f"{knob.text(at)} felt right. To compare: {left} more round"
                                      f"{'s' if left > 1 else ''} with yours, {knob.text(now)}.")
        if mean(at) * CLEARLY >= mean(now):  # feels better and is about as good
            return Advice("keep", at, f"{knob.text(at)} felt right and went as well as yours, {knob.text(now)}.")
        return Advice("stay", None, f"{knob.text(at)} felt right, but you did better with yours, {knob.text(now)}.")
    left = ROUNDS - len(by_value.get(now, ()))
    if left > 0:
        return Advice("more", None, f"{left} more round{'s' if left > 1 else ''} for a suggestion.")
    return Advice("stay", None, f"{knob.text(now)} suits you.")


# ---- all the settings of an exercise together: the defaults, or whatever was tried freely ----
Values = Tuple[float, ...]  # one for each knob


def values(cfg: CustomFwConfig, knobs: Sequence[Knob]) -> Values:
    return tuple(round(value(cfg, k), 2) for k in knobs)


def with_values(cfg: CustomFwConfig, knobs: Sequence[Knob], to: Sequence[float]) -> CustomFwConfig:
    for knob, v in zip(knobs, to):
        cfg = with_value(cfg, knob, v)
    return cfg


def defaults(knobs: Sequence[Knob]) -> Values:
    """What the firmware starts with."""
    return values(CustomFwConfig(), knobs)


class SetAdvice(NamedTuple):
    kind: str  # as in Advice
    values: Optional[Values]
    words: str


def _sets(runs: Sequence[dict], cfg: CustomFwConfig, knobs: Sequence[Knob]) -> Dict[Values, List[Tuple[float, list]]]:
    """Score and answers of every round, by the values it was played with. Only rounds at the same DPI."""
    keys = {k.key for k in knobs}
    rest = {k: v for k, v in _others(cfg, knobs[0]).items() if k not in keys}
    found: Dict[Values, List[Tuple[float, list]]] = {}
    for run in runs:
        parts = {t["knob"]: t for t in (run["tried"] if isinstance(run.get("tried"), list) else ())
                 if isinstance(t, dict) and isinstance(t.get("knob"), str) and _number(t.get("value"))
                 and _number(t.get("score")) and t["score"] >= 0 and isinstance(t.get("with"), dict)}
        if ACCEL_SMOOTH in knobs:  # rounds from before there was averaging
            parts.setdefault(ACCEL_SMOOTH.key, {"value": 0})
        if not keys <= parts.keys():
            continue
        first = parts[knobs[0].key]
        if {k: v for k, v in first["with"].items() if k not in keys} == rest:
            found.setdefault(tuple(round(parts[k.key]["value"], 2) for k in knobs), []).append(
                (first["score"], [parts[k.key].get("feel") for k in knobs]))
    return found


def set_advice(runs: Sequence[dict], cfg: CustomFwConfig, knobs: Sequence[Knob]) -> SetAdvice:
    """Which values, all together, went best: the user's own, the defaults, or any others that were tried.

    As in advice(), `cfg` is what is stored, and only ROUNDS rounds with both count."""
    now, default, sets = values(cfg, knobs), defaults(knobs), _sets(runs, cfg, knobs)

    def name(v: Values) -> str:
        return ("your values" if v == now else "the defaults" if v == default else
                ", ".join(f"{k.name} {k.text(x)}" for k, x in zip(knobs, v)))

    def mean(v: Values) -> float:
        return sum(s for s, _ in sets[v]) / len(sets[v])

    def wrong(v: Values) -> bool:
        """Most answers about one of the settings say that it should be another."""
        for said in zip(*(f for _, f in sets[v])):
            said = [f for f in said if f is not None]
            if any(said.count(f) * 2 > len(said) for f in (UP, DOWN)):
                return True
        return False

    def left(v: Values) -> int:
        return max(0, ROUNDS - len(sets.get(v, ())))

    def times(n: int) -> str:
        return f"{n} more round{'s' if n > 1 else ''}"

    if left(now):
        return SetAdvice("more", now, f"To compare: {times(left(now))} with your values.")
    scores = {v: [s for s, _ in rounds_] for v, rounds_ in sets.items()}
    better = [v for v in sets if v != now and not wrong(v) and mean(v) > 0 and mean(v) >= CLEARLY * mean(now)]
    sure = [v for v in better if not left(v) and surely_better(scores, v, now)]
    if sure:
        best = max(sure, key=mean)
        return SetAdvice("keep", best, f"You do better with {name(best)}.")
    if better:
        best = max(better, key=mean)
        return SetAdvice("try", best, f"It went well with {name(best)}: {times(left(best) or 1)} to be sure.")
    if default != now and left(default):
        return SetAdvice("try", default, f"Try the defaults: {times(left(default))} to compare.")
    return SetAdvice("stay", None, "Nothing you tried went clearly better than your values.")
