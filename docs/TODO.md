# To do

Planned features that are agreed in principle but not started. Platform work
(Windows, macOS, GNOME) is tracked in [PLATFORMS.md](PLATFORMS.md#still-to-do).

## Layout-aware text macros (e.g. German QWERTZ)

Text steps in macros are typed as on a US keyboard layout (QMK sends key positions, not
characters). On German QWERTZ, y and z swap and most symbols move, so "Hello from
Kloopy!" comes out as "Hello from Kloopz" with a wrong last character, and the presets
"KRunner: system settings" and "Spotlight: Activity Monitor" type a z for the y. Idea:
pick the computer's layout in the Macros tab and translate text to keycodes for it when
saving. Until then, new text presets use letters without y/z only (see
`kloopy/kloopy/data/presets.json`).

## Nano 2: hold-still-to-drag for "Click / Hold for Gestures" (optional)

The button itself is done (2026-12-18): keycode `PKC_CLICK_GESTURE` (0x7E4E), and the Nano 2
recipe option "Button: click, hold for gestures" makes it the default. Not done: holding the
button still for ~0.5 s could turn into a held left button, so drag and drop works again.
Tested on a Nano 2 on 2026-12-18: click and gestures work.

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

## Interface, later steps (agreed 2026-12-19)

Steps A–C (ball click for the LED colour, macro names, tooltips, keyboard page, scroll wheels)
are done on the `ui-improvements` branch. Kept for later:

- **D. "All layers" overview:** a table with one row per button and one column per layer;
  clicking a cell selects that button and layer. **Layer bar:** layer tabs coloured with the
  LED colour, names you can edit, right-click "Copy layer to…" / "Clear layer".
- **E. Drag and drop** from the Assign pane onto a button in the picture, and a marker for
  changes not saved yet. (Undo for button assignments exists already.)

