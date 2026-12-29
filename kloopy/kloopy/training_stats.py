"""Results of the training, kept on this computer only (training-results.json in the settings folder): how often
it was right, how long it took, what still goes wrong. No serial number and nothing about the trackball in there.

A run is {"day", "right", "of", "seconds", "missed"} for exercises with tasks, and {"day", "pair"} for the ones that
compare two settings: pair = {name: [seconds for a target, targets, missed]}, with 0 targets for one that wasn't
played again. Skipped exercises aren't kept.
Short and long flicks also keep "flicks": [[a long one was asked for, how far it went]] and "dpi" (long_flicks.py).
Games: {"what", "chose"} for the blind test, {"speeds": [[DPI, score]]} for Find your speed.
"""

from __future__ import annotations

import json
import os
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import training
from .platform_support import make_private

FILE_NAME = "training-results.json"
SCHEMA = "kloopy-training-results-v1"
KEPT = 100  # runs of each exercise
RECENT = 5  # runs that say what still goes wrong


def _path(base: Optional[Path]) -> Path:
    return (base or training.default_config_dir()) / FILE_NAME


def _good(run: Any) -> bool:
    def number(x: Any) -> bool:
        return isinstance(x, (int, float)) and not isinstance(x, bool) and x >= 0
    if not isinstance(run, dict):
        return False
    pair = run.get("pair")
    if pair is not None:
        return isinstance(pair, dict) and len(pair) == 2 and all(
            isinstance(v, list) and len(v) == 3 and all(number(x) for x in v) for v in pair.values()) and any(
            v[1] for v in pair.values())
    if "chose" in run:
        return isinstance(run["chose"], str) and isinstance(run.get("what"), str)
    speeds = run.get("speeds")
    if speeds is not None:
        return isinstance(speeds, list) and all(
            isinstance(v, list) and len(v) == 2 and all(number(x) for x in v) for v in speeds)
    missed = run.get("missed", [])
    return (all(number(run.get(k)) for k in ("right", "of", "seconds")) and run["of"] > 0
            and isinstance(missed, list) and all(isinstance(m, str) for m in missed))


def load(base: Optional[Path] = None) -> Dict[str, List[dict]]:
    """Exercise → its runs, oldest first."""
    try:
        raw = json.loads(_path(base).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    runs = raw.get("exercises") if isinstance(raw, dict) and raw.get("schema") == SCHEMA else None
    if not isinstance(runs, dict):
        return {}
    return {e: [r for r in runs[e] if _good(r)] for e in training.EXERCISES if isinstance(runs.get(e), list)}


def set_aside(path: Path, schema: str) -> None:
    """Before writing: a file that can't be read, or is from a newer Kloopy, is kept under another name."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and raw.get("schema") == schema:
            return
    except FileNotFoundError:
        return
    except ValueError:
        pass
    os.replace(path, path.with_suffix(".unreadable"))


def add(exercise: str, run: dict, base: Optional[Path] = None) -> None:
    """OSError if it can't be written: not worth stopping for."""
    everything, path = load(base), _path(base)
    set_aside(path, SCHEMA)
    everything[exercise] = (everything.get(exercise, []) + [{"day": date.today().isoformat(), **run}])[-KEPT:]
    make_private(path.parent)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"schema": SCHEMA, "exercises": everything}, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def clear(base: Optional[Path] = None) -> None:
    _path(base).unlink(missing_ok=True)


def speed_scores(runs: List[dict], accel: bool = False) -> Dict[int, List[float]]:
    """DPI → its scores, from the rounds with pointer acceleration on or off as given (older ones don't say)."""
    found: Dict[int, List[float]] = {}
    for run in runs:
        if run.get("accel", accel) != accel:
            continue
        for dpi, score in run.get("speeds", []):
            found.setdefault(int(dpi), []).append(float(score))
    return found


def weak(runs: List[dict]) -> List[str]:
    """What went wrong in the last runs, most often first."""
    return [name for name, _n in Counter(m for r in runs[-RECENT:] for m in r.get("missed", [])).most_common()]


def seconds(run: dict) -> float:
    """For the trend: with two settings, the second one (Sniper)."""
    return list(run["pair"].values())[1][0] if "pair" in run else run["seconds"]


def summary(runs: List[dict]) -> str:
    """The last run against the ones before it."""
    if not runs:
        return ""
    if "speeds" in runs[-1]:
        return ""  # the game says it
    if "chose" in runs[-1]:
        what = runs[-1]["what"]
        chosen = Counter(r["chose"] or "no difference" for r in runs if r.get("what") == what)
        return "So far: " + ", ".join(f"{name} {n}×" for name, n in chosen.most_common(4))
    count = f"{len(runs)} round{'s' if len(runs) > 1 else ''}"
    if "pair" in runs[-1]:
        names = list(runs[-1]["pair"])
        same = [r["pair"] for r in runs if "pair" in r and set(r["pair"]) == set(names)]
        if len(same) < 2:
            return ""
        parts = []
        for name in names:
            shots = sum(p[name][1] for p in same)
            if not shots:
                continue
            mean = sum(p[name][0] * p[name][1] for p in same) / shots
            missed = sum(p[name][2] for p in same)
            parts.append(f"{name} {mean:.1f} s, {missed} missed")
        return f"All {count}: " + "; ".join(parts)

    def rank(r: dict) -> tuple:  # being right comes before being quick
        return r["right"] / r["of"], -r["seconds"]
    if len(runs) < 2:
        return "First round"
    before = max(runs[:-1], key=rank)
    if rank(runs[-1]) > rank(before):
        return f"★ Your best of {count}"
    return f"Best of {count}: {before['right']} of {before['of']}, {before['seconds']:.1f} s"
