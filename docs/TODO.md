# To do

Planned features that are agreed in principle but not started. Platform work
(Windows, macOS, GNOME) is tracked in [PLATFORMS.md](PLATFORMS.md#still-to-do).

## Gestures per layer: from experimental to tested (started 2026-12-19)

The build option "Gestures per layer (experimental)" (DECISIONS 11) exists for the Nano 2,
A+ and Adept. Nano 2: flashed and in use since 2026-12-19 (layer switching by gesture,
a macro on a gesture cell). A+: flashed on Windows 2026-12-20 (variant recognised, cells and
restore across the width change correct). Adept: built and covered by tests, not yet
flashed. Still to do on hardware: backup and restore across the width change, all 8
directions on two layers, transparent cells falling through, the matrix test, the guide's
per-layer labels; then flash back with the option off and check the restore.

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

## VIA file round trip (later, agreed 2026-12-19)

Kloopy reads and writes VIA `.layout.json` button maps, but no file has been through
usevia.app yet. Test: export a VIA file from Kloopy, load it in usevia.app, export it there,
import it back; fix keycode names if they differ (QMK renamed some, e.g. `KC_BTN1` →
`MS_BTN1`). Also open: reading VIA's macros (its own text format), which Kloopy ignores today.

## Gesture / layer overlay (HUD): what's left (started 2026-12-19)

Ideas from Kando (github.com/kando-menu/kando, MIT; reviewed 2026-12-20; code taken from it
needs its MIT notice in the file and in THIRD_PARTY_NOTICES.md):

- KWin: return the monitor's work area with the pointer and place the ring by it (mixed
  scaling on KDE; about 2 h).
- The ring: the hovered action's full name in the centre, a circle for the flick distance,
  a "reduce motion" switch (no fade); about 3-4 h.
- GNOME Wayland: an optional GNOME Shell extension of our own (D-Bus pointer position, as
  Kando's `GetWMInfo` with its scaling fix) and a window covering the monitor; 1-2 days,
  extension APIs change between GNOME versions.
- Sway / Hyprland / niri: pointer from a briefly mapped all-edges layer-shell surface (first
  enter event), or `hyprctl -j cursorpos` on Hyprland.
- macOS: test with Stage Manager on (Kando moves its window a second time right after
  showing it, or macOS pushes it aside); the test Mac (macOS 11) has no Stage Manager.

Built on branch `gesture-hud`: firmware gesture events, `kloopy --hud` (KDE Wayland with
layer-shell and the pointer via KWin, X11; Windows 11 tested end to end on 2026-12-20).
Settings in Kloopy (View → On-screen Gesture Guide…: on/off, start at login, delay, size,
placement, opacity) done 2026-12-20. Still open: a toast on layer change, GNOME Wayland (no layer-shell: "plain" mode, placement not
guaranteed), a recommended gesture set for macOS (the guide itself works there since
2026-12-20). The original plan follows. Goal: while a
gesture button is held (e.g. the Nano 2's "Click / Hold for Gestures"), or after a layer
change, show an on-screen overlay with the available gestures or button actions, the
current direction, and on release what was triggered. Helps when the config is not
remembered.

- **Firmware:** push small events on the custom VIA channel (QMK `raw_hid_send`) instead of
  the app polling: gesture start (layer), direction change, release (action), layer change.
  A new message type only: no change to the stored settings (`pk_config_t`) or existing value
  ids; old apps must ignore it. Advertise it with a capability bit. All three builds (A+,
  Nano 2, Adept) and a protocol test in `custom_channel.py` / `MockPloopyDevice`.
- **Program:** in this repo (shares `custom_channel.py`, `devices.py`, keycode labels, macro
  and layer names, gesture settings; see DECISIONS "one repo"), e.g. `kloopy-hud` or
  `kloopy --hud` without a window, started at login. Read-only: never writes to the trackball.
  On Linux it can share the hidraw device with an open Kloopy.
- **Overlay on KDE Wayland:** normal windows can't stay on top or appear at the pointer.
  First step: layer-shell (KDE's LayerShellQt) overlay, centred or in a corner. Later: at the
  pointer via a small KWin script that supplies the cursor position. X11 is easy either way.
- **Rough effort (agentic):** firmware events 1–2 h; program with overlay ~half a day;
  testing on the real KDE desktop by the user.

## Other firmware: a curated list with downloads (after 0.3.0, agreed 2026-12-20)

Offer other projects' Ploopy firmware in Build & Flash ("Other firmware", filtered to the
connected product), next to Kloopy's own variants. Planned for after 0.3.0, when Build &
Flash gets the variant choice anyway; about half a day with tests.

- **List:** `firmware/community.json` in the repo (name, author, repo, products, license,
  type VIA / Vial / custom, one-line description, whether it has release downloads). Bundled
  with the apps; an "Update list" button fetches the current file from this repo's main
  branch with `github_files` (certifi, no redirects, size limits), so a new entry needs no
  app release. Curated only: no free-text repo field.
- **Downloads on demand** from each project's latest GitHub release (version and date shown);
  Kloopy never mirrors the files. Entries without releases only get "Open project page".
- **Safety:** only files from entries listed for the connected product, and a confirmation;
  the existing guard for a bootloader drive of another board stays; a note "built by
  <author>, not checked by Kloopy". After flashing, Kloopy's own features (gestures, guide,
  bootloader jump from the app) are gone, and returning needs the button held while
  plugging in. The button-map restore is offered only for VIA firmware with the same layout.
- **Ploopy's stock firmware** (CI already builds it for restoring) as the "back to factory"
  entry.
- **Candidates (2026-12-20):** with UF2 releases: plodah/ploopy_viamenus (VIA menus, several
  products, GPL-2.0); hakonamatata177/ploopy-nano2-firmware (Nano 2, no license: link only,
  with a note). Source only: thehonker/ploopy-aplus-firmware (A+, no license),
  deathau/ploopy-vial (Vial, GPL-2.0), bleys43/ploopy-adept-vial-qmk-firmware (Adept, Vial,
  GPL-2.0), erikhoggard/adept-combo-scroll (Adept, MIT), michielz/ploopy_adept_mouse_flick
  (Adept, no license), slaufer/qmk_firmware_ploopy_adept_accel (Adept, acceleration).

## macOS: two trackballs of the same model after a flash (agreed 2026-12-22)

macOS gives a trackball a new hidapi path (`DevSrvsID:<RegistryEntryID>`) every time it
reconnects; the ID is assigned when the device's registry entry is attached (xnu
`IORegistryEntry.h`), so this holds for every macOS version. Since 0.3.3
`PloopyDevice.connect()` follows a vanished path to the one trackball of the same model
(`hid_device._moved_device`, issue #20). With two of the same model it doesn't guess, so the
reconnect after a flash still fails there.

- Record the USB serial number in `DiscoveredDevice` (hidapi's enumerate has it; an RP2040
  reports its unique flash ID, e.g. `E66130F0C720372B…`) and remember it on connect.
- `_moved_device`: match the serial first, then fall back to "the only one of that model".
- Test with fake enumerations: two A+s, the path of one changes.

## More room for settings: grow the user block 288 → 512 bytes (planned 2026-12-23, not started)

On hold: do it when the 21 free bytes at the end of `pk_config_t` run out. Measured on
the A+ build: the settings memory is 4 KB (8 KB flash backing, mirrored in RAM). Our block
is full, but macros still have about 3.6 KB (3.5 KB with gestures per layer).

**Plan (option A: grow inside the 4 KB):**

1. **Firmware, all three keymaps together:** `EECONFIG_USER_DATA_SIZE` 288 → 512 in
   `firmware/{aplus_kde,nano2_kde,adept_kde}/config.h`.
2. **Keep bytes 0–287 where they are:** `pk_config_t` stays at 0–191 and the tap/hold
   slots stay at 192–287, so the settings and slots survive the update.
3. **New block at 288–511** (`pk_ext.h` or similar):
   - Its own magic and version, like `pk_taphold.h`.
   - After the update these bytes hold leftovers of the old VIA area, not zeros. A wrong
     magic means the firmware writes defaults; it never trusts the bytes.
   - A `_Static_assert` that it fits in 512.
4. **Tell the app:** a capability bit (byte 24 has room, see `pk_bootguard.h`). New
   settings go into new value ids in `custom_channel.py`. Firmware without the bit keeps
   working as before.
5. **The one-time reset:** VIA's area moves, so VIA resets the button map and macros
   once at the flash. Build & Flash already backs them up and offers the restore. Its
   message should say why this time ("settings storage grew").
6. **Macros shrink by 224 bytes.** Before the restore, warn if the backed-up macros no
   longer fit (`macro_buffer_size` from the device).
7. **Docs:** in CLAUDE.md "Do not break", ARCHITECTURE.md (user datablock 288) and
   DECISIONS.md: a new entry with the layout and why it's 512.
8. **Tests:** a mock device with the new size; restore when the macros are too big; the
   app against old firmware (288, no bit).
9. **Hardware check:** flash A+, Nano 2 and Adept from 0.3.x. Settings and tap/hold slots
   are kept, the button map and macros come back from the restore, and the new block
   starts from defaults.

**Later, only if macros get tight (option B):** make the whole storage 8 KB
(`WEAR_LEVELING_BACKING_SIZE` 16384). Costs 4 KB RAM and 8 KB flash. The storage moves in
flash, so everything resets, our settings included. Kloopy must first back up and restore
the custom settings when flashing. If both are needed, do A and B in one release (one
reset, not two).

## Your own names for actions: later ideas

Kloopy and the gesture guide have them (2026-12-24, see `docs/TOUR.md`). A name can
count everywhere or on one layer. If it is missed: names for wheels that scroll.

## Profiles and import: one clear flow (planned 2026-12-24, not started)

Today: a Profiles tab with file names only; an Import window (Browse / My Presets) with a raw list
of GitHub files; after "Import Layout…" a second window for the layers. Export is a third place.

**Bugs, to fix first (reproduced with the simulated A+ and `demo/kde-aplus.json`)**

- Importing all layers of a profile leaves its macros out, although the window counts them. Buttons,
  gestures or slots that use them then do nothing, or run another macro.
- The layer names of an imported or applied whole profile aren't kept: import shows them until the
  next start, "Apply to Trackball" doesn't use them, and the gesture guide never sees them.
- "Apply to Trackball" in the Profiles tab overwrites everything without asking or a preview.
- The backup made before an import or apply lacks the custom firmware settings (and on import the
  macros), and Undo restores only the button map. So gestures, wheels, slots, LEDs and
  macros that were overwritten are gone. Save a full profile as the backup, and let "Undo" after an
  import or apply bring all of it back.

**Step 1: one function to write a profile.** `import_layout_from_path`, `_load_and_apply_profile`
and the layer import share one path: full backup → confirm → write button map, macros, settings,
layer names, action names → report what was written and what wasn't.

**Step 2: Profiles tab.** A list with name, trackball, date and contents ("8 layers · 2 macros ·
settings"), newest first, only this trackball's by default. Preview of the selected one (the
Import window's preview). Buttons: Save current… / Apply… / More (rename, duplicate, export, notes,
delete to trash). Second view **Backups**: when and why each was made ("before importing VLC"),
Restore…, and tidying up (keep the newest 30 per trackball; ask before the first clean-up).

**Step 3: Import window.** One window instead of two:

```
 Source: [ Kloopy collection v ]  [Open file…]        [search…]  System [Linux v]  [x] this trackball
 +-------------------------+----------------------------------------------+
 | Apps                    |  VLC · Linux · A+           (picture of the  |
 |   VLC                   |  Play / Pause, Fullscreen…   layer)          |
 |   Kdenlive              |                                              |
 | Whole profiles          |  Take: [x] 4 · VLC   into  [ 5 · Custom 5 v ]|
 |   KDE everyday          |  Get there with: [ Toggle on button 8 v ]    |
 | Macros & tap/hold       |  Replaces: layer 5 (3 buttons in use)        |
 +-------------------------+----------------------------------------------+
                                               [Cancel]  [Import to layer 5]
```

- Loads by itself when opened (needs the network; the last list is kept for offline use). "Kloopy collection" = `tripbe/kloopy@main:presets`;
  another repo is behind "Other GitHub folder…".
- Titles instead of file names, grouped by kind, filtered by system and trackball. That needs a
  small `presets/index.json` (title, kind, app, system, trackball per file), generated and
  tested; folders without one keep the plain list.
- Layers are chosen in the same window. An app layer goes to the first empty layer by default,
  and each chosen layer can get its own target, not only when a single one is ticked.
- **"Get there with"**: puts the switch to the new layer on a button, gesture or tap/hold slot.
  Without it an imported app layer can't be reached.
- The preview draws the layer on the trackball picture, with the action names.
- "My Presets" becomes a source in the same list.

**Step 4: Export** from the Profiles tab and File menu with the same layer list; the VIA format
moves to an "other formats" choice.

Order: step 1 alone (bug fixes), then 3 (the app layers need it most), then 2 and 4.
