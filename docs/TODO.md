# To do

Planned features that are agreed in principle but not started. Platform work
(Windows, macOS, GNOME) is tracked in [PLATFORMS.md](PLATFORMS.md#still-to-do). Ideas that are
not agreed are in [EXPERIMENTS.md](EXPERIMENTS.md).

## Gestures per layer: from experimental to tested (started 2026-12-19)

The build option "Gestures per layer (experimental)" (DECISIONS 11) exists for the Nano 2,
A+ and Adept. Nano 2: flashed and in use since 2026-12-19 (layer switching by gesture,
a macro on a gesture cell). A+: flashed on Windows 2026-12-20 (variant recognised, cells and
restore across the width change correct). Adept: built and covered by tests, not yet
flashed. Still to do on hardware: backup and restore across the width change, all 8
directions on two layers, transparent cells falling through, the matrix test, the guide's
per-layer labels; then flash back with the option off and check the restore.

## Basic and expert mode (agreed 2026-12-24)

One app with a basic mode for casual users and an expert mode with everything, plus a consistency
check of the existing UI. The brief for the design session is [UI-BRIEF.md](UI-BRIEF.md).

## Drop a file onto the window (agreed 2026-12-25, for 0.6)

Drag a file from the desktop or file manager onto Kloopy instead of using the Import button, on
Linux, Windows and macOS (Qt's file drops, the same code on all three). A drop only opens
something; nothing is written before the usual question:

- profile, layer file or VIA layout (`.json`): the preview in the main window
- macro presets (`.json`): the import window, to apply or keep them
- firmware (`.uf2`): the check step of the firmware window, never a flash by itself
- anything else: a short message with what Kloopy can open

Rules: one local file, no folders and no web links, with the import's size limit, checked before
the file is read. "Drop to preview" shows while a file is over the window. An open preview, unsaved
changes or a running flash are handled as with the buttons: ask first, or refuse. Actions
(`dragged.py`) stay limited to drags from inside Kloopy; files are a separate path.

To test by hand: KDE and GNOME on Wayland, the AppImage, Windows (no drops when Kloopy runs as
administrator), macOS. Left for later: files dropped on the Dock or taskbar icon, and opening by
double-click.

## Layout-aware text macros (e.g. German QWERTZ)

Text steps in macros are typed as on a US keyboard layout (QMK sends key positions, not
characters). On German QWERTZ, y and z swap and most symbols move, so "Hello from
Kloopy!" comes out as "Hello from Kloopz" with a wrong last character, and the presets
"KRunner: system settings" and "Spotlight: Activity Monitor" type a z for the y. Idea:
pick the computer's layout in the Macros tab and translate text to keycodes for it when
saving. Until then, new text presets use letters without y/z only (see
`kloopy/kloopy/data/presets.json`).

## Hardware tests for the experimental products

Classic (rev1_007), Thumb (rev1_002) and Mouse (rev1_003): firmware builds, app support
is in place (generic button picture). Needs someone with the device to flash it and check
button order, the scroll wheel direction and notch size, and the bootmagic key. Then set
`"status": "tested"` in `firmware/targets.json`.

## usevia.app files: complete import (agreed 2026-12-19, extended 2026-12-25 for 0.6)

Kloopy reads and writes VIA `.layout.json` button maps, but no file has been through usevia.app
yet. A dropped VIA file (see "Drop a file onto the window") takes the same way as an imported one.

- **Macros:** read VIA's own text format, with the usual warning for macros that type text or press
  system shortcuts. Today they are left out without a message.
- **Another keyboard's file:** warn when `vendorProductId` is there but isn't the trackball's. Today a
  file with 8 keys per layer passes as an A+ layout, one with 6 as an Adept layout
  (`_infer_base_model` in `profiles.py`).
- **Say what was left out:** macros that don't fit, unknown keycodes, layers the file doesn't have
  (they become transparent). A VIA definition file (no `layers`) gets its own explanation.
- **"Add to My Profiles"** in the import window. Today it takes the preview and "Save Preview as
  Profile…".
- **Round trip:** export from Kloopy, load in usevia.app, export there, import back; fix keycode names
  if they differ (QMK renamed some, e.g. `KC_BTN1` → `MS_BTN1`). Needs a file saved in usevia.app
  from an A+ with at least one macro; keep a copy without personal macros as test data.

Layouts for the shared collection (`presets/`) are added by hand: converted to Kloopy's format,
tested, and only with their author's consent.

## Gesture guide: what's left (started 2026-12-19)

The guide is built (`kloopy --hud`, see `docs/TOUR.md` and DECISIONS 10). Still open:

- A short message on a layer change.
- KDE Wayland with mixed scaling: return the monitor's work area with the pointer (KWin) and
  place the ring by it; about 2 h.
- The hovered action's full name in the centre of the ring.
- A recommended gesture set for macOS.
- macOS: test with Stage Manager on (Kando moves its window a second time right after showing
  it, or macOS pushes it aside); the Intel test Mac (macOS 11) has no Stage Manager.

Some of these come from Kando (github.com/kando-menu/kando, MIT; reviewed 2026-12-20). Code taken
from it needs its MIT notice in the file and in THIRD_PARTY_NOTICES.md. Ideas for other Linux
desktops are in [EXPERIMENTS.md](EXPERIMENTS.md#gesture-guide-at-the-pointer-on-other-linux-desktops).

## Zoom with the ball (agreed 2026-12-26, for 0.6 or later)

Hold a button and roll the ball: Ctrl + scroll, the usual zoom shortcut. Most useful on the Adept and
the Nano 2, which have no scroll wheels. The idea is from
[gorlix/my-adept](https://github.com/gorlix/my-adept); no license was found there, so no code from it.

- A new key in the firmware, also usable as an action of a tap/hold key, so that a short press can
  stay a middle click. Needs a flash and a capability bit.
- Reuse drag scroll's speed and direction settings; vertical movement only.
- Send Ctrl alone (my-adept sends Ctrl + Shift). To check: macOS, where many apps zoom with Cmd.
- Release Ctrl whenever the key ends, also when the layer changes meanwhile.

## Preset: media playback (agreed 2026-12-26, for 0.6 or later)

A preset for the collection (`presets/`): play/pause, back and forward on the buttons of a layer, plus
a way back to layer 0. Also an idea from gorlix/my-adept. No firmware change.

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

First as a trial (agreed 2026-12-26), then for everyone. `pk_config_t` has 2 free bytes left (190 of
192). Measured on the A+ build: the settings memory is 4 KB (8 KB flash backing, mirrored in RAM). Our block
is full, but macros still have about 3.6 KB (3.5 KB with gestures per layer).

**Trial first:**

- **Build option "More settings memory (experimental)"**, on or off, for own builds. No adjustable
  size: Kloopy would have to back up and restore every size.
- **Ready-made variant "All features (experimental)"** in `firmware/variants.json`: this option plus
  gestures per layer, for the A+, Nano 2 and Adept.
- **It needs something to show:** the second drag action set or the gesture layer
  ([EXPERIMENTS.md](EXPERIMENTS.md)). Features that need no extra storage, such as "Zoom with the
  ball", go into every firmware instead.
- **Changing between the two layouts moves VIA's area.** VIA resets only when the build date changes,
  so the firmware must notice it itself: a further bit in `PK_KEYMAP_SHAPE` (as 0x40 for gestures
  per layer), which clears the button map and macros. Kloopy restores them.
- **Going back to 288 bytes** loses the settings in the new block. Say so before flashing and save
  them in the profile and the backup first.
- **The end of the trial:** if it works on real trackballs, 512 becomes the default in one release and
  the option goes away. Two layouts are not kept for good.

**Plan (option A: grow inside the 4 KB):** steps 1 and 5 depend on the option during the trial.

1. **Firmware, all three keymaps together:** `EECONFIG_USER_DATA_SIZE` 288 → 512 in
   `firmware/{aplus_kde,nano2_kde,adept_kde}/config.h`.
2. **Keep bytes 0–287 where they are:** `pk_config_t` stays at 0–191 and the tap/hold
   slots stay at 192–287, so the settings and slots survive the update.
3. **New block at 288–511** (`pk_ext.h` or similar):
   - Its own magic and version, like `pk_taphold.h`.
   - After the update these bytes hold leftovers of the old VIA area, not zeros. A wrong
     magic means the firmware writes defaults; it never trusts the bytes.
   - A `_Static_assert` that it fits in 512.
4. **Tell the app:** a capability bit (byte 24 is full since `PK_CAP2_SET_LAYER`: start a third byte at 26). New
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

Making the whole storage bigger is a separate idea: [EXPERIMENTS.md](EXPERIMENTS.md#8-kb-of-settings-storage).
