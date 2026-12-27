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

## Drop a file onto the window (built for 0.6)

The code is in `file_drop.py`. To test by hand: KDE and GNOME on Wayland, the AppImage, Windows (no
drops when Kloopy runs as administrator), macOS. Left for later: files dropped on the Dock or taskbar
icon, and opening by double-click.

## One tray icon instead of two (agreed 2026-12-26, after 0.6)

Kloopy and the gesture guide each have an icon with almost the same menu. The guide's stays, because it is the
part that runs all the time.

- The guide's menu also gets "Open Kloopy" and "Switch Profile". Switching writes to the trackball, so it needs
  the same backup and checks as in Kloopy.
- Kloopy shows its own icon only when the guide isn't running or its icon is hidden, or when "Keep running in the
  system tray when closed" is on.
- The help text names both icons; change it too.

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

## usevia.app files: check with the real app (built for 0.6)

Macros, key names, and the list of what was left out are done, checked against usevia.app's source code.
Still open: export from Kloopy, load in usevia.app, export there, import back. Needs a file saved in
usevia.app from an A+ with at least one macro; keep a copy without personal macros as test data.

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

## New ball keys: tests on real trackballs (built for 0.6)

Gestures on/off, next flick is a gesture, zoom with the ball. The logic has tests on the computer; still open:

- Do pauses separate flicks reliably, and is the roll-back after a flick ignored? The times are at the top of
  `firmware/common/pk_gestures.c`.
- macOS: zoom with Cmd in the usual apps.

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

## Flashing with two trackballs of the same model plugged in

After copying, the window waits for the trackball to disappear (`_target_present()`), which never happens while the
second one is there, so it reports a failure although the flash worked (read in the code, not tried). Compare the
serial numbers before and after instead. It touches the flashing safety checks: test with two real trackballs.

## Firmware backup and build tools setup (0.6, agreed 2026-12-27)

- **Back up what is on the trackball**: in flashing mode, read the whole flash with Raspberry Pi's `picotool`
  (`picotool save -a`) into the firmware library, with date and trackball. It also works for firmware Kloopy doesn't
  know, such as Ploopy's original. The file should also hold settings, button map and macros, so restoring it
  puts the old ones back; the window has to say so. First step: read an A+ twice and compare, before any window work.
  Linux needs a udev rule for the bootloader (2e8a:0003). On Windows picotool's README asks for the WinUSB driver
  (Zadig), so expert mode only there at first.
- **Set up the build tools**: Kloopy says today what is missing for each build method; guide through it instead.

## Firmware manager: one list for all firmware (0.7, agreed 2026-12-26)

0.6 records what was flashed to each trackball (`firmware_log.py`) and keeps files from disk in the library
(`firmware_manager.add_file_to_library`). Next, on the Firmware page instead of the small library window:

- **One list**: ready-made variants, own builds and files from disk, with name, date, source, and marks for
  "installed" and "newer available". Flash, rename or add a note, show in folder, export, delete.
  "Add file…" and dropping a `.uf2` keep a copy without flashing; "Build new…" opens the recipe and build steps.
- **Go back to the previous firmware** in one click, from the flash record.
- **Pin** an entry: the library keeps the last 10 builds and 10 files and deletes older ones without asking.
- **Compare** with what is installed before flashing: options that differ, and whether macros or layers would no
  longer fit. Today that is only said after the flash.

After that:

- **Ploopy's original firmware** in the app, for going back to stock (CI builds it already; see "Other firmware").
- **Check for newer firmware** on GitHub, only on a click, as it needs the internet.

## Copy one trackball to another (0.7, agreed 2026-12-27)

"Copy to another trackball…" for two of the same model that are plugged in. By hand it works today: export all
layers, choose the other trackball, import.

- Copies buttons, gestures, macros, Tap / Hold and all settings, not the firmware. If the target's firmware has no
  place for something, say so before writing, and offer to flash the same firmware first.
- Preview and differences first, then a full backup of the target, write, read back and compare.
- Make sure it is the right one: ask for a button press on the target instead of relying on a number in a list.
- Same model only at first. Names are kept per model, so there is nothing to copy.

## macOS: two trackballs of the same model after a flash (agreed 2026-12-22)

macOS gives a trackball a new hidapi path (`DevSrvsID:<RegistryEntryID>`) every time it
reconnects; the ID is assigned when the device's registry entry is attached (xnu
`IORegistryEntry.h`), so this holds for every macOS version. Since 0.3.3
`PloopyDevice.connect()` follows a vanished path to the one trackball of the same model
(`hid_device._moved_device`, issue #20). With two of the same model it doesn't guess, so the
reconnect after a flash still fails there.

- `DiscoveredDevice.serial` has the USB serial number since 0.6 (an RP2040 reports its unique flash ID, e.g.
  `E66130F0C720372B…`); remember it on connect.
- `_moved_device`: match the serial first, then fall back to "the only one of that model".
- Test with fake enumerations: two A+s, the path of one changes.

## More room for settings: end the trial (built for 0.6 as an option)

The build option "More settings memory (experimental)" and the variant "All features (experimental)" grow
the settings block from 288 to 512 bytes; the layout is in [DECISIONS.md](DECISIONS.md). Left to do:

1. **Test on hardware:** flash the A+, Nano 2 and Adept from the standard firmware and back. Settings and
   tap/hold slots must stay, the button map and macros must come back from the restore, and the new part
   must start from its defaults.
2. **Macros that no longer fit** (224 bytes less): warn before flashing. Today the restore says afterwards that they
   were not restored, and the backup has them.
3. **If it works,** 512 becomes the default in one release and the option goes away. Two layouts are not
   kept for good.

Making the whole storage bigger is a separate idea: [EXPERIMENTS.md](EXPERIMENTS.md#8-kb-of-settings-storage).
