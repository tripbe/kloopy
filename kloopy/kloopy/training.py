"""The trackball's side of the guided training: what its firmware can do, trying settings without
storing them, and putting everything back. No window in here.

Settings count as soon as they are set and are stored only by a commit. But some trackball buttons
store too, everything that is set at that moment (Cycle DPI, switching how Drag Scroll works). So
Trial.end() doesn't trust the firmware's reload alone: it reads the settings again and, if they
aren't the ones from before, writes those back. While a trial runs they are also kept in a file, for
the case that Kloopy or the trackball is gone before the end (unfinished()).

The button map and macros are stored at once by VIA, so training never changes them.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

from .custom_channel import (
    AUTO_OFF,
    CAP_RUNTIME,
    RT_ACTION_OFF,
    RT_TARGET_DRAG_SCROLL,
    RT_TARGET_GESTURES,
    RT_TARGET_LAYER,
    RT_TARGET_SNIPER,
    CustomChannelClient,
    CustomFwConfig,
    LiveTelemetry,
)
from .hid_device import HidDeviceError
from .platform_support import make_private
from .profiles import default_config_dir

DIRECTIONS, OWN_GESTURES, SCROLL, SNIPER, ACCELERATION = "directions", "own", "scroll", "sniper", "acceleration"
LONG = "long"  # short and long flicks: an experiment, measured here (long_flicks.py)
BLIND, SPEED, MAZE = GAMES = ("blind", "speed", "maze")  # training_games.py
EXERCISES = (DIRECTIONS, OWN_GESTURES, SCROLL, SNIPER, ACCELERATION, LONG, *GAMES)
MIN_GESTURES = 3  # fewer of one's own: nothing to practise

NO_KLOOPY = "Needs Kloopy's firmware on the trackball."
NEWER = "Needs newer firmware on the trackball."
GESTURES_OFF = "Gestures are switched off on the Gestures page."
FEW_GESTURES = "Set at least three gestures first."

FILE_NAME = "training-settings.json"
SCHEMA = "kloopy-training-settings-v1"


def locked(tel: Optional[LiveTelemetry], cfg: Optional[CustomFwConfig], own_gestures: int = 8) -> Dict[str, str]:
    """Why each exercise can't be done, "" if it can. By what the firmware reports, not its version."""
    if tel is None or cfg is None:
        return {e: NO_KLOOPY for e in EXERCISES}
    gestures = NEWER if not (tel.has_events and tel.has_ball_keys) else "" if cfg.gestures.enabled else GESTURES_OFF
    live = "" if tel.has(CAP_RUNTIME) else NEWER
    return {DIRECTIONS: gestures, OWN_GESTURES: gestures or (FEW_GESTURES if own_gestures < MIN_GESTURES else ""),
            SCROLL: live, SNIPER: live, ACCELERATION: "", LONG: gestures, BLIND: "", SPEED: "",
            MAZE: ""}


# Actions that start what an exercise is about, and what they are called in the list of actions
STARTS = {
    DIRECTIONS: (0x7E44, 0x7E4E, 0x7E57, 0x7E58),
    OWN_GESTURES: (0x7E44, 0x7E4E, 0x7E57, 0x7E58),
    SCROLL: (0x7E45, 0x7E01, 0x7E4A),
    SNIPER: (0x7E48, 0x7E49),
}
TAP_HOLD_1 = 0x7E4F


def buttons_for(exercise: str, keymap: List[List[int]], buttons: int, cfg: CustomFwConfig) -> List[str]:
    """The user's own buttons that do this, such as "button 4" or "button 2 on layer 1"."""
    codes = set(STARTS.get(exercise, ()))
    for i, slot in enumerate(cfg.taphold):
        if codes & {slot.tap, slot.hold, slot.double_tap, slot.tap_hold}:
            codes.add(TAP_HOLD_1 + i)
    return [f"button {col + 1}" + (f" on layer {layer}" if layer else "")
            for layer, row in enumerate(keymap) for col, code in enumerate(row[:buttons]) if code in codes]


def live_off(client: CustomChannelClient, layer: Optional[int] = None) -> None:
    """End practice mode, Drag Scroll and Sniper; with `layer`, go back to it. The way out of
    every exercise, also when no settings were tried."""
    tel = client.probe_telemetry(strict=True)  # a lost answer must not pass for "nothing to switch off"
    if tel is None or not tel.has(CAP_RUNTIME):
        return
    if tel.has_ball_keys:
        client.set_runtime(RT_TARGET_GESTURES, AUTO_OFF)
    client.set_runtime(RT_TARGET_DRAG_SCROLL, RT_ACTION_OFF)
    client.set_runtime(RT_TARGET_SNIPER, RT_ACTION_OFF)
    if layer is not None and tel.can_set_layer and tel.active_layer != layer:
        client.set_runtime(RT_TARGET_LAYER, layer)


def owner(serial: Optional[str], model_id: str) -> str:
    """What the kept settings are filed under. A trackball that tells no serial number goes by its model: before
    anything is put back, unfinished() looks at what it really has."""
    return serial or f"model:{model_id}"


class Trial:
    """Settings tried on one trackball. serial: its serial number, or owner() without one. Settle unsaved changes first: starting brings back what
    is stored. The device errors of the connection pass through; the file then stays for later."""

    def __init__(self, client: CustomChannelClient, serial: Optional[str], base: Optional[Path] = None) -> None:
        self.client, self.serial, self.base = client, serial, base
        client.probe_telemetry(strict=True)  # finds out which settings this firmware has
        client.reload_eeprom()
        self.before = client.read_all()
        self._tried: List[dict] = []
        _keep(serial, self.before, base)

    def set(self, cfg: CustomFwConfig) -> None:
        """Try settings: they count now and aren't stored. Start from a deep copy of `before`."""
        tried = cfg.to_file()
        if tried not in self._tried:  # all of them: a button on the trackball can store any, at any time
            self._tried.append(tried)
        _keep(self.serial, self.before, self.base, self._tried)
        self.client.write_all(cfg, save=False)

    def keep(self, cfg: CustomFwConfig) -> None:
        """Store settings, only when the user said so. end() then leaves them."""
        self.client.write_all(cfg, save=True)
        self.before = self.client.read_all()
        self._tried = []
        _keep(self.serial, self.before, self.base)

    def end(self) -> bool:
        """Everything as before. False: it isn't, so tell the user about the backup."""
        ok = put_back(self.client, self.before)
        if ok:
            forget(self.serial, self.base)
        return ok


def all_back(trial: Optional[Trial], client: CustomChannelClient, layer: Optional[int], there: Callable[[], bool]) -> bool:
    """The way out: live modes off and the settings as before. One lost answer isn't an unplugged trackball, so it is
    tried again while the trackball is `there`. False: the settings aren't back. Raises if it doesn't answer."""
    for left in (1, 0):
        try:
            live_off(client, layer)
            return trial is None or trial.end()
        except (HidDeviceError, OSError):
            if not left or not there():
                raise
    return False


def put_back(client: CustomChannelClient, before: CustomFwConfig) -> bool:
    """The settings from before, written only if something else is stored. True: checked by reading."""
    client.probe_telemetry(strict=True)
    client.reload_eeprom()
    if client.read_all() == before:
        return True
    client.write_all(before, save=True)
    client.reload_eeprom()
    return client.read_all() == before


# -- trials that never came to their end --


def _path(base: Optional[Path]) -> Path:
    return (base or default_config_dir()) / FILE_NAME


def _load(base: Optional[Path]) -> Dict[str, dict]:
    try:
        raw = json.loads(_path(base).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    kept = raw.get("trackballs") if isinstance(raw, dict) and raw.get("schema") == SCHEMA else None
    return {k: v for k, v in kept.items() if isinstance(v, dict)} if isinstance(kept, dict) else {}


def _store(kept: Dict[str, dict], base: Optional[Path]) -> None:
    path = _path(base)
    if not kept:
        path.unlink(missing_ok=True)
        return
    make_private(path.parent)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"schema": SCHEMA, "trackballs": kept}, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _keep(serial: Optional[str], cfg: CustomFwConfig, base: Optional[Path], tried: Sequence[dict] = ()) -> None:
    if serial:
        _store({**_load(base), serial: {**cfg.to_file(), "tried": list(tried)}}, base)


def _same(a: Any, b: Any) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) < 0.006  # the trackball keeps at most two decimals
    return a == b


def _without(now: Any, before: Any, tried: Sequence[Any]) -> Any:
    """`now` with the values from before wherever it still has one that was only tried."""
    if isinstance(now, dict) and isinstance(before, dict):
        return {k: _without(v, before[k], [t[k] for t in tried if isinstance(t, dict) and k in t]) if k in before else v
                for k, v in now.items()}
    if isinstance(now, list) and isinstance(before, list) and len(now) == len(before):
        fit = [t for t in tried if isinstance(t, list) and len(t) == len(now)]
        return [_without(v, before[i], [t[i] for t in fit]) for i, v in enumerate(now)]
    return before if not _same(now, before) and any(_same(now, t) for t in tried) else now


def forget(serial: Optional[str], base: Optional[Path] = None) -> None:
    kept = _load(base)
    if serial and kept.pop(serial, None) is not None:
        _store(kept, base)


def any_cut_off(base: Optional[Path] = None) -> bool:
    return _path(base).exists()


def cut_off(serial: Optional[str], base: Optional[Path] = None) -> bool:
    """Whether settings are kept for this trackball. Doesn't ask it."""
    return bool(serial) and serial in _load(base)


def unfinished(client: CustomChannelClient, serial: Optional[str],
               base: Optional[Path] = None) -> Optional[CustomFwConfig]:
    """When a trackball connects after a training that was cut off: its settings without the ones that were only
    tried. What was changed since then stays. Ask the user, then put_back() and forget(). None: nothing to do."""
    raw = _load(base).get(serial or "")
    if raw is None:
        return None
    try:
        before = CustomFwConfig.from_dict(raw)
        tried = [CustomFwConfig.from_dict(t) for t in raw["tried"]] if isinstance(raw.get("tried"), list) else None
    except (TypeError, ValueError, KeyError, AttributeError):
        forget(serial, base)
        return None
    client.probe_telemetry(strict=True)
    now = client.read_all()
    for cfg in (before, *(tried or ())):
        cfg.keep_unsaid(now)
    if tried is not None:  # else from an older Kloopy, which didn't note them
        before = CustomFwConfig.from_dict(_without(now.to_dict(), before.to_dict(), [t.to_dict() for t in tried]))
        before.keep_unsaid(now)
    if now == before:
        forget(serial, base)
        return None
    return before


__all__: List[str] = ["EXERCISES", "Trial", "any_cut_off", "buttons_for", "cut_off", "forget", "live_off", "locked", "owner", "put_back", "unfinished"]
