"""Basic mode asks before a change that is hard to get out of: the only left click replaced, or a layer's last
way back. Expert mode shows such things afterwards (the note about stuck layers); here it is said before.
"""

from __future__ import annotations

from typing import List

from . import basic_words
from .plain_text import QMessageBox
from .way_out import stuck_layers

BASIC = "basic"
LEFT_CLICK = 0x00D1


class GuardRailsMixin:
    """MainWindow's part."""

    def _guard_problems(self, layer: int, col: int, code: int) -> List[str]:
        """What putting `code` on this button would break, in words; nothing when it is fine."""
        if self.model.is_gesture_cell(col) or self.keymap[layer][col] == code:
            return []
        model, cfg, base = self.model, self._layer_key_cfg(), self._base_layer()
        after = [list(row) for row in self.keymap]
        after[layer][col] = code
        out = []

        def clicks(rows) -> int:
            return sum(1 for c in range(model.real_cols) if rows[base][c] == LEFT_CLICK)

        if layer == base and clicks(self.keymap) == 1 and clicks(after) == 0:
            out.append("This is your only left click. Without one you can't click with this trackball, also not "
                       "in Kloopy to put it back.")
        new = set(stuck_layers(after, model, cfg)) - set(stuck_layers(self.keymap, model, cfg))
        for stuck in sorted(new):
            out.append(f"It is the only way back from the {basic_words.layer_word(stuck)}. Once there, you would "
                       "stay there until the trackball is unplugged.")
        return out

    def _guard_allows(self, layer: int, col: int, code: int) -> bool:
        """Basic mode: ask first. True: go on."""
        if self.ui_mode != BASIC:
            return True
        problems = self._guard_problems(layer, col, code)
        if not problems:
            return True
        answer = QMessageBox.question(
            self, "Replace it?", "\n\n".join(problems) + "\n\nReplace it anyway?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            self._report("Not changed.")
            return False
        return True
