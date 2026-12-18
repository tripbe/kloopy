# To do

Planned features that are agreed in principle but not started. Platform work
(Windows, macOS, GNOME) is tracked in [PLATFORMS.md](PLATFORMS.md#still-to-do).

## Nano 2: "Click / Hold for Gestures" button (planned 2026-12-17)

One button that clicks and does mouse gestures:

- Press and release without moving the ball: left click (sent on release, however
  long it was held).
- Press, flick the ball past the gesture threshold, release: the gesture for that
  direction, no click.

How:

- Firmware: new custom keycode after `PKC_TASK_PREV` (0x7E4E) in
  `firmware/common/ploopy_kde.{c,h}`. Press calls `pointing_device_gestures_start()`;
  release calls `pointing_device_gestures_end()` and arms a pending click. The drashna
  module decides on its next pointing task: if it calls
  `pointing_device_gestures_trigger()`, clear the pending click; if not (movement
  below threshold), tap `MS_BTN1` shortly after (deferred exec, ~20 ms). Respect
  `gesture_flags` bit 0: with gestures off it is a plain click.
- Make it the Nano 2 default in `firmware/nano2_kde/keymap.c` (replaces
  `PKC_DRAG_SCROLL_TD`).
- App: add 0x7E4E to `keycodes.py` (name, short label, picker entries) and to the
  custom keycode list in `tests/test_configurator.py`; add a test.
- No change to `pk_config_t` or the custom protocol; works on all three devices.

Trade-offs to state in the docs:

- No click-and-drag with this button (holding starts a gesture).
- Drag scroll loses its button on the Nano; the wiggle gesture still toggles it.
- The click comes on release, not on press.

Optional later: holding still for ~0.5 s turns into a held left button so drag and
drop works again.
