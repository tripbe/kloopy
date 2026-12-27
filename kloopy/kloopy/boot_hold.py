"""Into flashing mode with the 2 s hold on the trackball: shared by the flash and the backup window.

A button that is still held when the firmware starts again is QMK's "bootmagic": it erases all settings and
goes back into flashing mode. So the user is told to let go, and nothing restarts the trackball right away.
Firmware since 27 December 2026 restarts only after the release (it stays in BOOT_CONFIRMED until then).
"""

from __future__ import annotations

from .custom_channel import BOOT_CONFIRMED, BOOT_HOLDING, BOOT_TIMED_OUT


LET_GO = "Let go of the button now"
LET_GO_S = 3.0  # between flashing mode and what restarts the trackball


class BootHoldMixin:
    """Needs _reboot, _boot_state, _boot_confirming, _boot_last, btn_ask_again, status, _say and _append."""

    def _or_by_hand(self) -> str:
        """Another way into flashing mode, to follow "Click Ask the Trackball Again"; "" when there is none."""
        return ""

    def _ask_for_hold(self):
        """Ask the trackball; returns its answer, see BuildFlashDialog."""
        result = self._reboot()
        self._boot_confirming = result == "confirm"
        self._boot_last = None
        self.btn_ask_again.setVisible(False)
        if self._boot_confirming:
            self._say(
                "Confirm on the trackball: hold any of its buttons for 2 seconds, then let go. Don't move "
                "the ball meanwhile. You have 10 seconds. The press isn't sent as a click."
            )
        return result

    def _watch_boot_confirmation(self) -> None:
        """While the firmware waits for the hold: report it, and offer another try."""
        if not (self._boot_confirming and self._boot_state):
            return
        try:
            state = self._boot_state()
        except Exception:
            state = None
        if state is None or state == self._boot_last:
            return
        before, self._boot_last = self._boot_last, state
        if state == BOOT_HOLDING:
            self._append("  button held: keep holding…\n")
            self.status.setText("Keep holding…")
        elif state == BOOT_CONFIRMED:
            self._append("  confirmed on the trackball; it starts flashing mode\n")
            self._say(LET_GO)
        elif state == BOOT_TIMED_OUT:
            self._boot_confirming = False
            self.btn_ask_again.setVisible(True)
            self.btn_ask_again.setDefault(True)
            why = ("The button wasn't let go in time" if before == BOOT_CONFIRMED else
                   "No 2-second hold on the trackball")
            self._say(f"{why}, so it stays as it is. Click \"Ask the "
                      f"Trackball Again\"{self._or_by_hand()}")

    def _withdraw_hold(self) -> None:
        """The trackball stops waiting for the hold."""
        if self._boot_confirming and self._withdraw is not None:
            try:
                self._withdraw()
            except Exception as exc:  # it gives up by itself after 10 s
                self._append(f"  the trackball may still wait for the hold for a few seconds: {exc}\n")
        self._boot_confirming = False
