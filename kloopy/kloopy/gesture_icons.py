"""The icons at the gesture wheel on the Gestures page: the one the on-screen guide shows for each direction's
action, and a click on it to choose another.

Which icon it is follows hud_link.icon_candidates, so the page and the guide agree. Choosing and storing go
through the Icon button's own path in the Assign pane (picker.py), so those two agree as well. Icon ids can
name a program or one of the user's pictures: they are never logged."""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from . import ring_icons
from .devices import key_in_effect
from .keycodes import QK_MACRO, QK_MACRO_MAX, QK_TO, can_name

KC_TRNS = 0x0001

__all__ = ["GestureIconsMixin", "can_have_icon", "candidates"]


def can_have_icon(code: int) -> bool:
    """As the Icon button: an action the user can name, a macro, a tap/hold slot or a layer key."""
    return code > KC_TRNS and (can_name(code) or ring_icons.is_slot(code))


def candidates(code: int, source_layer: int, choices: Dict[str, Dict[int, str]], model_id: str, serial: str,
               typed: str = "") -> List[str]:
    """The icon ids to try for an action, best first: the user's choice for its layer, the one for all layers,
    the program a macro opens ("typed:…"), the shipped icon of a built-in action. A layer switch has only the
    user's choice."""
    if not code or code == KC_TRNS:
        return []
    per_layer = ring_icons.layer_choices(choices, model_id, serial)
    ids = [per_layer.get(source_layer, {}).get(code, ""), choices.get("all", {}).get(code, "")]
    if not QK_TO <= code <= QK_TO | 0x1F:
        ids += [f"typed:{typed}" if typed else "", ring_icons.builtin_icon(code)]
    return [i for i in ids if i]


class GestureIconsMixin:
    """For MainWindow."""

    _wheel_icons: Optional[ring_icons.IconLoader] = None

    def _build_gesture_icons(self) -> None:
        self._wheel_icons = ring_icons.IconLoader(parent=self)
        self._wheel_icons.changed.connect(self._show_gesture_icons)
        self.custom_fw_panel.compass.iconRequested.connect(self._choose_gesture_icon)

    def _gesture_icon_source(self, direction: int) -> Tuple[int, int]:
        """(the action the gesture does here, the layer it comes from); (0, layer) for none."""
        panel, layer = self.custom_fw_panel, self.current_layer
        if panel.chk_gest_4way.isChecked() and direction & 1:
            return 0, layer
        if panel.shows_long:
            own = panel.cfg.long.keys[layer][direction]
            below = 0 if own else panel._long_below(direction)
            return (own, layer) if own else (below, 0 if below else layer)
        first = self.model.gesture_cells_col
        if first >= 0 and self.keymap:
            code, source = key_in_effect([row[first:first + 8] for row in self.keymap], layer, direction, self._base_layer())
        else:
            code, source = panel.cfg.gestures.keycodes[direction], layer
        return (0 if code == KC_TRNS else code), source

    def _typed_by_macro(self, code: int) -> str:
        """What a macro types into this system's launcher to open a program, "" for any other action."""
        if not QK_MACRO <= code <= QK_MACRO_MAX:
            return ""
        from . import platform_support
        from .convert_system import program_of

        slots = self.macro_editor.slots()
        index = code - QK_MACRO
        found = program_of(slots[index]) if index < len(slots) and slots[index].steps else None
        here = {"linux": "KDE / Linux", "windows": "Windows", "macos": "macOS"}[platform_support.os_name()]
        return found[1] if found and found[0] == here else ""

    def _gesture_icon_id(self, direction: int) -> Optional[str]:
        """The id of the icon to show, "" for an action without one, None where there is nothing to show."""
        owner = self.picker.icon_owner()
        code, source = self._gesture_icon_source(direction)
        if owner is None or not can_have_icon(code):
            return None
        base_dir, model_id, serial = owner
        loader = self._wheel_icons
        for icon_id in candidates(code, source, ring_icons.load_choices(base_dir), model_id, serial,
                                  self._typed_by_macro(code)):
            if icon_id.startswith("typed:"):
                loader.want(["app:"])  # reads the installed programs
                program = loader.program_for_typed(icon_id[len("typed:"):])
                if not program:
                    continue
                icon_id = f"app:{program}"
            if icon_id.startswith("own:"):
                if ring_icons.own_image(icon_id, base_dir, 8) is not None:
                    return icon_id
                continue
            loader.want([icon_id])
            if not loader.known(icon_id) or loader.image(icon_id) is not None:
                return icon_id  # not read yet counts: it is there in a moment
        return ""

    def _show_gesture_icons(self) -> None:
        """Every direction with an action gets its icon, or a place to add one."""
        if self._wheel_icons is None:
            return
        owner = self.picker.icon_owner()
        marks = {}
        for direction in range(8):
            icon_id = self._gesture_icon_id(direction)
            if icon_id is None:
                continue
            if icon_id.startswith("own:"):
                image = ring_icons.own_image(icon_id, owner[0])
            else:
                image = self._wheel_icons.image(icon_id) if icon_id else None
            marks[direction] = (image, icon_id.startswith("kloopy:"))
        self.custom_fw_panel.compass.set_icons(marks)

    def _choose_gesture_icon(self, direction: int) -> None:
        """A click on a direction's icon: the icon chooser for its action, as the Icon button opens it."""
        self._on_gesture_selected(self.custom_fw_panel.select_gesture(direction))
        owner = self.picker.icon_owner()
        code, source = self._gesture_icon_source(direction)
        if owner is None or not can_have_icon(code):
            return
        base_dir, model_id, serial = owner
        picker = self.picker
        picker.set_current_code(code, source)  # also for an action that comes from a layer below
        own_here = ring_icons.layer_choices(ring_icons.load_choices(base_dir), model_id, serial).get(source, {})
        if code in own_here and not ring_icons.is_slot(code) and not picker.name_only_here.isChecked():
            picker.name_only_here.setChecked(True)  # the icon it has is this layer's: that is the one to change
        picker._choose_icon()
        self._wheel_icons.forget()
        self._refresh_canvas_and_summary()
