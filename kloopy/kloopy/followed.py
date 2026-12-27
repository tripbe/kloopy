"""Which of several trackballs of one model is being flashed or backed up, before and after its restart."""

from __future__ import annotations

from typing import List, Optional

from .hid_device import DiscoveredDevice


def _key(d: DiscoveredDevice) -> str:
    return d.serial or d.path


class Followed:
    """Known by its serial number (the RP2040's flash ID): the path can change with every restart, and can then
    belong to another trackball. Firmware without a serial number is only followed when no other one is there."""

    def __init__(self) -> None:
        self._serial = ""
        self._others: set = set()

    def start(self, present: List[DiscoveredDevice], path: Optional[str], away: bool = False) -> str:
        """present: all connected ones of the model. path: of the trackball in the window, None if it isn't
        connected. away: it is in flashing mode already. Returns why it can't be followed, in words, or ""."""
        name = present[0].model.short_name if present else ""
        mine = None if away else next((d for d in present if path and d.path == path), None)
        if path and not away and mine is None:
            return "The trackball in Kloopy's window is no longer connected."
        if mine is None and not away and len(present) > 1:
            return (f"More than one {name} is connected, and none of them is the one in Kloopy's window, so Kloopy can't "
                    "tell which one is meant. Unplug the others.")
        if mine is None and not away and present:
            mine = present[0]
        others = [d for d in present if d is not mine]
        if others and not all(d.serial for d in others + ([mine] if mine is not None else [])):
            return (f"More than one {name} is connected, and their firmware doesn't let Kloopy tell them apart after a "
                    "restart. Unplug the others.")
        self._serial = mine.serial if mine is not None else ""
        self._others = {_key(d) for d in others}
        return ""

    def among(self, present: List[DiscoveredDevice]) -> List[DiscoveredDevice]:
        """The followed one, if it is connected."""
        return [d for d in present
                if (d.serial == self._serial if self._serial and d.serial else _key(d) not in self._others)]
