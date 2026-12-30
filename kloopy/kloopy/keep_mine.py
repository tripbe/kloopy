"""In a preview: single buttons, gestures and wheels go back to what the trackball has, or to the file's again.

No list of kept places is needed. Three snapshots say it all: the trackball (mine), the preview right after the
file was loaded (the file's), and the preview now.
"""

from __future__ import annotations

import copy
from dataclasses import replace
from typing import Iterable, List, Optional, Set, Tuple

from .keycodes import QK_MACRO, QK_MACRO_MAX
from .layer_transfer import TAPHOLD_MAX, TAPHOLD_MIN
from .more_pages import Words, place_name
from .plain_text import QMessageBox

TRANSPARENT = 0x0001
Place = Tuple[str, int, object]  # ("key", layer, column) or ("turn", layer, "left" / "right")
_ACTIONS = ("tap", "hold", "double_tap", "tap_hold")
_TURN = ("mode", "cw", "ccw")


class CantKeep(Exception):
    """A macro or tap/hold slot it runs now holds something else that other places need."""


def _long_row(snap, layer: int, col: int):
    """(row, direction) of the long flick that belongs to a gesture, None if there is none."""
    p = snap.profile
    cfg = p.custom_config
    if cfg is None or cfg.long is None or layer >= len(cfg.long.keys) or not p.model.is_gesture_cell(col):
        return None
    return cfg.long.keys[layer], col - p.model.gesture_cells_col


def value(snap, place: Place) -> Tuple[int, ...]:
    """(key, long flick) or (mode, cw, ccw)."""
    kind, layer, which = place
    if kind == "key":
        long = _long_row(snap, layer, which)
        return snap.profile.keymap[layer][which], long[0][long[1]] if long else 0
    wheel = snap.profile.custom_config.wheels.layers[layer]
    return tuple(getattr(wheel, f"{which}_{a}") for a in _TURN)


def _put(snap, place: Place, val: Tuple[int, ...]) -> None:
    kind, layer, which = place
    if kind == "key":
        snap.profile.keymap[layer][which] = val[0]
        long = _long_row(snap, layer, which)
        if long:
            long[0][long[1]] = val[1]
        return
    for a, v in zip(_TURN, val):
        setattr(snap.profile.custom_config.wheels.layers[layer], f"{which}_{a}", v)


def _codes(snap, place: Place) -> Tuple[int, ...]:
    val = value(snap, place)
    return val if place[0] == "key" else val[1:]


def _places(snap, layers: Optional[Iterable[int]] = None) -> List[Place]:
    p = snap.profile
    wheels = p.custom_config.wheels.layers if p.custom_config is not None and p.model.has_wheels else ()
    out: List[Place] = []
    for layer in range(len(p.keymap)) if layers is None else layers:
        out += [("key", layer, col) for col in range(len(p.keymap[layer]))]
        out += [("turn", layer, side) for side in ("left", "right") if layer < len(wheels)]
    return out


def is_fresh(snap, layer: int) -> bool:
    """An empty layer: there is nothing of the user's to keep."""
    return layer > 0 and all(c == TRANSPARENT for c in snap.profile.keymap[layer])


def choices(mine, files, now) -> List[Place]:
    """The places where the file or the preview differs from the trackball."""
    same_shape = {len(s.profile.keymap) for s in (mine, files, now)}
    if len(same_shape) != 1 or len({s.profile.custom_config is None for s in (mine, files, now)}) != 1:
        return []
    return [p for p in _places(now) if not is_fresh(mine, p[1])
            and not value(mine, p) == value(files, p) == value(now, p)]


# ---- macros, tap/hold slots and names that come along ---------------------------

def _slots(codes: Iterable[int], first: int, last: int) -> Set[int]:
    return {c - first for c in codes if first <= c <= last}


def _other_codes(snap) -> List[int]:
    """Keys that belong to no place: the drag actions and such, and the gestures where they aren't per layer."""
    cfg = snap.profile.custom_config
    if cfg is None:
        return []
    return [*cfg.extras.drag_action_keys, cfg.extras.taskswitch_key,
            *(cfg.more.dragact2_keys if cfg.more is not None else ()),
            *(cfg.gestures.keycodes if snap.profile.model.gesture_cells_col < 0 else ())]


def _all_codes(snap, without: Iterable[Place] = ()) -> List[int]:
    skip = set(without)
    return [c for p in _places(snap) if p not in skip for c in _codes(snap, p)] + _other_codes(snap)


def _in_slots(snap, skip: Set[int] = frozenset()) -> List[int]:
    cfg = snap.profile.custom_config
    return [getattr(s, a) for i, s in enumerate(cfg.taphold if cfg is not None else ()) if i not in skip for a in _ACTIONS]


def _bring(new: list, src: list, wanted: Set[int], needed: Set[int], what: str, number: int) -> None:
    for i in sorted(wanted):
        if i < len(new) and i < len(src) and new[i] != src[i]:
            if i in needed:
                raise CantKeep(f"it runs {what} {i + number}, which holds something else for other buttons now")
            new[i] = copy.deepcopy(src[i])


def _tidy(new: list, mine: list, files: list, used: Set[int], used_by_file: Set[int]) -> None:
    """What the file brought only for places that no longer have it goes, and comes back with them."""
    for i in range(min(len(new), len(mine), len(files))):
        if i not in used and new[i] in (mine[i], files[i]):
            new[i] = copy.deepcopy(mine[i] if i in used_by_file else files[i])


def _name(new, mine, files, layer: int, code: int, to_mine: bool) -> None:
    """A key has one name on a layer. Where a button of the user's has it too, theirs counts."""
    here = [p for p in _places(new, [layer]) if code in _codes(new, p)]
    m, f = (s.layer_action_names.get(layer, {}) for s in (mine, files))
    own = any(value(new, p) == value(mine, p) for p in here) and (code in m or code in mine.action_names)
    if own or (not here and to_mine):
        name = m.get(code)
    elif not here or code in f:
        name = f.get(code)
    else:
        return
    names = new.layer_action_names.setdefault(layer, {})
    if name is None:
        names.pop(code, None)
    else:
        names[code] = name
    if not names:
        del new.layer_action_names[layer]


def moved(now, mine, files, places: List[Place], to_mine: bool):
    """A copy of `now` in which these places are as on the trackball, or as in the file. Raises CantKeep."""
    src, new = mine if to_mine else files, copy.deepcopy(now)
    touched = {(p[1], c) for p in places for c in _codes(now, p)}
    for p in places:
        _put(new, p, value(src, p))
    codes = [c for p in places for c in _codes(src, p)]
    wanted: Set[int] = set()
    if new.profile.custom_config is not None:
        held, theirs = new.profile.custom_config.taphold, src.profile.custom_config.taphold
        wanted = _slots(codes, TAPHOLD_MIN, TAPHOLD_MAX)
        _bring(held, theirs, wanted, _slots(_all_codes(new, places), TAPHOLD_MIN, TAPHOLD_MAX), "tap/hold slot", 1)
        _tidy(held, mine.profile.custom_config.taphold, files.profile.custom_config.taphold,
              _slots(_all_codes(new), TAPHOLD_MIN, TAPHOLD_MAX), _slots(_all_codes(files), TAPHOLD_MIN, TAPHOLD_MAX))
        codes += [getattr(theirs[i], a) for i in wanted if i < len(theirs) for a in _ACTIONS]
    if None not in (new.profile.macros, src.profile.macros, mine.profile.macros, files.profile.macros):
        def runs(codes: Iterable[int]) -> Set[int]:
            return _slots(codes, QK_MACRO, QK_MACRO_MAX)
        _bring(new.profile.macros, src.profile.macros, runs(codes),
               runs(_all_codes(new, places) + _in_slots(new, wanted)), "macro", 0)
        _tidy(new.profile.macros, mine.profile.macros, files.profile.macros,
              runs(_all_codes(new) + _in_slots(new)), runs(_all_codes(files) + _in_slots(files)))
    for layer, code in touched | {(p[1], c) for p in places for c in _codes(src, p)}:
        _name(new, mine, files, layer, code, to_mine)
    return new


class KeepMineMixin:
    """For MainWindow: the entries in the right-click menu, and the ticks on the "What changes" page."""

    def _keep_choices(self, now) -> List[Place]:
        st = self._preview
        if st is None or st.baseline is None or st.filled is None or st.conversion is not None:
            return []  # a converted setup has a list of its own
        return choices(st.baseline, st.filled, now)

    def _use_side(self, place: Place, to_mine: bool) -> bool:
        """One place as on the trackball, or as in the file; one Undo step."""
        st = self._preview
        self._flush_preview_edits()
        now = self._snapshot()
        if place not in self._keep_choices(now):
            return False
        kind, layer, which = place
        if to_mine and kind == "key" and (layer, which) == (0, st.reach) \
                and st.reach_old == value(st.baseline, place)[0] and self._is_reach(which):
            self._preview_set_reach(None)  # it was only the way to the new layer
            self._update_preview_bar()
            return True
        where = place_name(self.model, place)
        try:
            new = moved(now, st.baseline, st.filled, [place], to_mine)
        except CantKeep as exc:
            QMessageBox.information(self, "Not Possible for This Button", f"{where} stays as it is, because {exc}.")
            self._refresh_canvas_and_summary()
            return False
        self._push_undo(now)
        if (0, st.reach) == (layer, which) and kind == "key":
            st.reach = None
        if not self._write_full_keymap(new.profile.keymap, record_undo=False, status_msg="Changing the preview…"):
            return False
        a, b = now.profile, new.profile
        self._write_profile_parts(replace(
            b, kde_mouse=None, macros=b.macros if a.macros != b.macros else None,
            custom_config=b.custom_config if a.custom_config != b.custom_config else None))
        self._store_names(new)
        self._update_preview_bar()
        self._refresh_canvas_and_summary()
        self._report(f"{where}: {'yours is kept' if to_mine else 'as in the file'}.", 5000)
        return True

    def _add_keep_actions(self, m, col: int) -> None:
        st = self._preview
        if st is None:
            return
        now = self._snapshot()
        words, some, layer = Words(st.baseline), False, self.current_layer
        side = {6: "left", 7: "right"}.get(col, "") if self.model.has_wheels else ""
        for place in self._keep_choices(now):
            if place not in (("key", layer, col), ("turn", layer, side)):
                continue
            here, mine, files = (value(s, place) for s in (now, st.baseline, st.filled))
            turn = " turning" if place[0] == "turn" else ""
            for show, text, snap, to_mine in (
                    (here != mine, f"Keep {'my turning' if turn else 'mine'}", st.baseline, True),
                    (mine != files != here, f"Use the file's{turn}", st.filled, False)):
                if show:
                    label = f"{text}: {words.does(snap, place)}".replace("&", "&&")
                    m.addAction(label, lambda p=place, t=to_mine: self._use_side(p, t))
                    some = True
        if some:
            m.addSeparator()
