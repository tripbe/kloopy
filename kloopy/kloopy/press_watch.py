"""Which trackball is meant: the one whose button is pressed. No window and no trackball in here."""

from __future__ import annotations

from typing import Any, List, Optional, Tuple

PRESSED, LET_GO, SEVERAL = "pressed", "let go", "several"


class PressWatch:
    """feed() gets the trackballs with a button held right now, several times a second. A press only counts
    after no button was held at all, and is answered once every button is let go again."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._listening = False
        self.pressed: Any = None  # and not let go yet

    def feed(self, held: List[Any]) -> Optional[Tuple[str, Any]]:
        if self.pressed is not None:
            if held:
                return None
            one = self.pressed
            self.reset()
            return LET_GO, one
        if not self._listening:
            self._listening = not held
            return None
        if len(held) > 1:
            self._listening = False
            return SEVERAL, None
        if held:
            self.pressed = held[0]
            return PRESSED, held[0]
        return None
