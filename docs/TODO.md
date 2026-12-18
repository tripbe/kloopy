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

## Ploopy Trackpad (Pavonis) (later, 2026-12-18)

Not decided yet. Its firmware is on Ploopy's QMK branch `multitouch_experiment` (maXTouch
"digitizer" driver, RP2040, UF2), 1,400+ commits behind `ploopyco/a+`; the stock build
has no VIA and a placeholder USB ID. The firmware manager could build and flash it as a
product with its own QMK source (`qmk_sources` in `firmware/targets.json`); Kloopy's
ball features don't apply (Precision Touchpad mode leaves pointer and gestures to the
OS). For macOS see grumpyoldman-io/PloopyMcTrack (third party, in testing).

## Hardware tests for the experimental products

Classic (rev1_007), Thumb (rev1_002) and Mouse (rev1_003): firmware builds, app support
is in place (generic button picture). Needs someone with the device to flash it and check
button order, the scroll wheel direction and notch size, and the bootmagic key. Then set
`"status": "tested"` in `firmware/targets.json`.

## Settings in usevia.app (idea, 2026-12-18)

Not decided; kept for later. Two ways:

- **A (preferred): VIA definition files, no fork.** One JSON per trackball (v3
  `menus`) loaded via usevia.app's Design tab; works in Chrome/Edge on any system.
  VIA menu controls send one 1–2 byte value per id, while Kloopy's protocol packs whole
  groups (e.g. all gesture keycodes in `VAL_GESTURES`), so the firmware needs an added
  per-setting value id range on the same custom channel (append only; protocol v1/v2
  unchanged). Only simple controls (sliders, dropdowns, toggles, keycodes, colours);
  no compass, log, build or flash. ~2–3 h. Reference: plodah's `ploopy_viamenus`
  (`via_json/`).
- **B: fork github.com/the-via/app** (TypeScript/React, GPL-3.0) as a separate
  "Kloopy Web" with its own name and look. Days of work, a second UI to maintain,
  upstream merges; still no flashing from the browser.

Check first whether current Chrome still runs on macOS 11. If done in another session,
use its own branch and avoid editing `firmware/common/ploopy_kde.c` in parallel.
