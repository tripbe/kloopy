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

## Macros: easier to make, and right on every keyboard (proposed 2026-12-28)

What is hard today: basic mode has no way to make a macro; expert mode starts at 16 empty slots instead of at the
button; "Set on selected button" doesn't save the macro; text comes out wrong on other keyboard layouts; whether it
works can only be found out by trying.

1. **Three small traps.** "Set on selected button" saves the macro too. A recording that another window interrupts
   (Win+R, Alt+Tab) keeps the modifier, so the macro would press Win or Alt alone: drop modifiers that nothing
   followed. `detect_us_layout()` compares the language, not the keyboard layout, and so can take a German keyboard for a US one.
2. **Keyboard layout for text.** Text is stored as US key positions: with a German layout 31 of the 95 printable
   characters come out wrong (y/z, most symbols). Kloopy translates when saving, for a layout the user picks; the
   computer's is suggested, never switched silently. Start with US, UK, German, French.
   - The firmware stays as it is. A character without AltGr still needs 1 byte: store the US character that is on
     that key. AltGr characters (@ { [ on German) are right Alt down, tap, up: 9 bytes.
   - The trackball then no longer holds the text itself. Keep the layout's name with the macro names, translate back to show the text,
     and say so when the computer's layout is another one.
   - Dead keys: key, then Space. Accented letters without a key of their own: named before saving, not guessed.
   - Recording stores the character, not the key, so Ctrl+Z recorded on a German keyboard becomes Ctrl+Y. Use the same
     table there, or the physical key (`nativeScanCode`).
3. **Start at the button or gesture**, in both modes, under "More": "Type a text…" and "Open a program…", one small
   window each. Kloopy takes the first empty slot, names the macro, writes the macro first and then the button, as one
   Undo step. All slots full: show the unused ones and ask. Comes after 2, or basic mode offers something that types
   wrong characters.
4. **"Several steps…" and "Edit…" at the button**: today's editor for this one macro, without the slot list. If it is
   used elsewhere: "Also on button 5. Change both?" The Macros page stays in expert mode, with "used by".
5. **"Try it"** after saving: a text field and "Now press button 3". Kloopy compares what arrives with what was meant,
   and so notices a wrong layout. For programs it can only ask, with "Wait longer" as an answer.
6. **A list of installed programs** to pick from. On Windows Win+R stays the way; Store apps through
   `shell:AppsFolder` (to be tested), the Start menu's search only as a second choice.

Both windows say that macros are readable on the trackball and in backups: no passwords.
**Not planned:** a command that runs macros from the computer (any program could make the trackball type), recording
outside Kloopy's window (a key logger), Alt codes, loops and conditions, more than 16 slots.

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

## Firmware backup on Windows (later)

- **Firmware backup** works on Linux and macOS (`picoboot.py`, `flash_backup.py`, `backup_dialog.py`). Windows needs the
  WinUSB driver (Zadig) for the bootloader's second interface, so it is left out there; expert mode only, later.
  Still to try on a Mac.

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

## Gesture guide: settings per trackball (0.7, agreed 2026-12-27)

- **Per trackball:** guide on/off, delay, ring size, position and offset, button panel, action and layer messages, Learn
  mode running the actions. **The same for all:** colours, style, text size, tray, autostart, pause.
- `hud.json` keeps today's keys as the default and gets `"trackballs": {serial: {only what differs}}`. No serial number or
  no entry: the default. Whatever rewrites `hud.json` must keep that key.
- One ring window; it takes the settings of the trackball that sent the event, and keeps them while it is open.
- The settings window gets "Settings for:" only when two trackballs are known, with a way back to the default.

## Gesture guide: every trackball in the tray menu (0.7, agreed 2026-12-28)

- With two trackballs the menu's "Go to layer", "Back to layer 0" and "Learn gestures" are only for the one whose layer
  changed last. The other one seems to be missing.
- With more than one connected, give each its own submenu, by name, with its layers and these entries. With one, the
  menu stays as it is. The icon goes on showing the layer of the one used last.

## Layer, macro and action names per trackball (built for 0.7)

Kept by serial number in the same files (`macros.MacroNames`, `own_names.py`); a trackball without its own shows its
model's. Copying a trackball takes them along, putting the backup back restores them. Action names for all layers stay
the same for every trackball, because a shortcut does the same on this computer whichever trackball sends it.
Left: the gesture guide has to read the names of the trackball that sent the event.

## Convert a setup for another system (0.7, agreed 2026-12-27)

"Convert for another system…": from and to, each KDE / Linux, Windows or macOS. The user picks both; Kloopy only suggests,
since the same keys mean different things (Ctrl+Left: previous desktop on macOS, a word to the left on Windows).

- **What:** the whole setup, or one layer into another (one trackball on two computers: a layer per system). Buttons,
  gestures, scroll wheels, Tap / Hold, simple macros. Also as a step when copying one trackball to another.
- **How:** one table of actions with their keys per system (copy, switch desktop, overview, lock, …), used in every
  direction. Start from what is there: `mac_shortcut` and the names in `keycodes.py`, `basic_ui.py`'s desktop keys,
  the starters in `macro_presets.py`. That table could then feed those places too.
- **Left alone:** mouse buttons, scrolling, media keys, layers, Kloopy's own actions (but Zoom with the Ball has a Cmd form).
- **Never guessed:** no match, or more than one, stays as it is and is listed under "please check", as are shortcuts of
  single programs and macros that start a program (its name often differs). Shortcuts the user changed in their
  system can't be known; the window says so.
- The result opens in the normal preview, sorted into converted, unchanged and please check. Nothing is written before.
- Tests: there and back gives the same setup for every action in the table that has one key per system.

## Two trackballs of the same model: check on macOS

`PloopyDevice.connect()` finds the same trackball again by its USB serial number since 0.6, also when macOS gives
it a new path. To check on a Mac with two of the same model: flash one of them, and unplug and replug one.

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
