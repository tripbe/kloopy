# To do

Planned features that are agreed in principle but not started. Platform work
(Windows, macOS, GNOME) is tracked in [PLATFORMS.md](PLATFORMS.md#still-to-do). Ideas that are
not agreed are in [EXPERIMENTS.md](EXPERIMENTS.md).

## Release plan (2026-12-29)

- **0.8:** switch to this computer's system with one click; keyboard layout for buttons, gestures and wheels; Mac keyboard
  layouts; a thorough code review with its findings fixed before the release. All parts were
  reviewed and the findings are fixed. There is new firmware too: test it
  all on real trackballs. Also a "Copied" message in the gesture guide (built).
- **0.8.1** is skipped (decided 2026-12-30); its fixes are in 0.8.9.
- **0.8.9** (everything that was planned for 0.9): the fixes and improvements from the review of 2026-12-30 (next section);
  cleanup (duplicate code, very large files); a plugin system for desktops and systems, and messages for buttons; themes
  and icons for the gesture ring. In the firmware: separate vertical speed and a steadier speed measurement for the
  acceleration (all below).
- **0.9:** free, for one more large pre-release if it is needed.
- **1.0 beta:** a new name, if there is one, so that it is tested before 1.0. From then on bug fixes only.
- **1.0:** first stable release, the last one for Intel Macs (DECISIONS 21).
- **Later:** other projects' firmware, firmware backup on Windows, a layer chosen by the system.
- **Own project:** City Shield, Marble Run and Meteors were taken out of 0.8 (last commit with them: `89b0d0d`) and become a
  collection of their own.

## Review of firmware manager, profiles and keyboards (0.8.9, agreed 2026-12-30)

Fixes first:

- Restoring a backup is exact: macros and names added later go, and the preview shows it.
- "Save Current…" and Export never leave out macros silently.
- Export for usevia.app: say that macros and their text are in the file, and offer to leave them out.
- KDE mouse settings in a file: shown under "What changes", with a choice; off for files from others.
- Flashing from firmware that isn't Kloopy's: the right steps before Flash.
- Build recipes: never replace another one silently; a changed recipe doesn't keep the old name.
- Firmware backups: date and trackball name in the list.
- Recording a shortcut: keys such as ö or < are recorded, or Kloopy says why not.
- File preview: macro text in the macro's own keyboard layout.
- Wrong texts on the firmware pages.

Then:

- The on-screen keyboard, buttons and search show what the chosen layout types (ö, ß, @, €), with the extra key next to
  the left Shift. What is stored stays the same (DECISIONS 22).
- The layout in effect below the keyboard, with a way to change it; unknown layouts are named as such.
- Backups: which trackball, and what differs from now. Replace a profile instead of adding a new one.
- "Update…" says what is new in the firmware.
- Layer files take the Tap / Hold slots they use along.
- Mac names (Option, Cmd) everywhere on a Mac.
- Cloud builds: cope with a lost connection, and Cancel stops the build on GitHub or says that it goes on.
- Carry a profile over to another model (A+, Nano 2, Adept): choose which button becomes which, see it in the preview.

## "Copied" message in the gesture guide (built for 0.8)

Off, after a copy with a gesture (default), or after every copy, for 0.3 to 3 seconds. The guide only learns that the
clipboard changed; it never reads what was copied. KDE Plasma (Klipper's signal), X11 and Windows; GNOME on Wayland and
macOS tell nobody. Left:

- Copies made with a button or a wheel count only with "every copy": the firmware doesn't tell the guide about buttons.
  The button event planned for 0.8.9 (next section) would solve it.
- With Klipper's history switched off there is probably no signal. Not tried; also not tried on X11 and Windows.

## Themes for the gesture ring (0.8.9, agreed 2026-12-30)

- A theme is a small JSON file: a name, colours, transparency, corner radius, line width and font. Values only, no code or
  pictures, so that files from others are safe. What a file leaves out is worked out from background, text and highlight.
- Kloopy ships some; own ones can be copied, saved, imported, exported and deleted, with a live preview and a warning when
  text is hard to read.
- Today's themes and the custom colours stay exactly as they are.
- Later, not agreed: the same theme for the gesture wheel in Kloopy, animations.

## Icons in the gesture ring (0.8.9, agreed 2026-12-30)

- **Programs** (macros made with "Open a program"): the icon installed on this computer. Kloopy ships no program logos:
  they are trademarks. Linux: `Icon=` of the .desktop file and the icon theme; Windows and macOS: the program's own icon.
- **Actions:** a small set of one-colour icons that take the theme's colour (copy, paste, undo, media, volume, zoom,
  desktops, tiling, tabs). From an open set, licence checked first and named in THIRD_PARTY_NOTICES.md.
- "Names" (as today, the default), "Icons and names" or "Icons only"; an action without an icon shows its name. The middle
  shows the full name with each of them.
- An icon can be chosen by hand: a shortcut from the desktop's own settings doesn't say which program it starts.
- Demo: a "Launcher" layer in the offline preview, filled with programs found on this computer. Never in screenshots or
  logs: installed programs are personal.
- No new firmware.

## Pointer: separate vertical speed, steadier speed measurement (0.8.9, firmware, agreed 2026-12-30)

Ideas from Raw Accel's guide, no code from there.

- **Separate vertical speed:** a ratio applied to the vertical movement, after the acceleration. Its fraction is carried
  over to the next report, or slow movements would be lost.
- **Averaging the measured speed:** a moving average with a half-life, only for the speed that goes into the
  acceleration curve. The movement itself isn't smoothed, so the pointer isn't delayed.
- drashna's module measures the speed itself: find out first whether the average can be added without changing its code.
- Settings: new fields only at the end of `pk_config_t` (at most 192 bytes); the zeros of older firmware mean ratio 1 and
  no averaging. A capability bit, so that the app hides both with older firmware.
- Also: `MockPloopyDevice`, profiles, backups, import and export, Undo, "Put back", and the Acceleration exercise.
- Test on Linux and Windows with the system's own acceleration off.

## Messages for buttons in the gesture guide (0.8.9, agreed 2026-12-29)

A button can show a short text of your own in the guide when pressed, such as "Copy" or "Screenshot", the way "Copied"
is shown.

- **Firmware:** a new event "button n pressed on layer m" with its own capability bit, only while the guide runs. It
  names the button and the layer, never the key. Nothing is stored on the trackball. Mock and all three builds with it.
- **App:** "Show a message" with a text for each button, off by default. Texts are kept on the computer, per
  trackball, button and layer.
- **Guide:** shows the text for as long as "Copied" is set to. A copy made with a button can then count for "Copied" too.
- **To solve:** Tap / Hold, so that the text fits what was really sent. The text means "pressed", not "it worked": "Muted"
  would also show when the sound comes back.

## Plugins for desktops and systems (0.8.9, idea of 2026-12-29)

What differs between KDE, GNOME, Windows and macOS (shortcuts, tiling, launchers, clipboard, pointer settings) as
separate parts, instead of spread through the app. To decide first: only parts that come with Kloopy, or also other
people's. Foreign code would need a security concept; data files (as the keyboard layouts are now) would not.

- Copy and paste in terminals belongs here, not in 0.8: Ctrl+C ends the program there. Either Ctrl+Insert and
  Shift+Insert as actions (not confirmed in Konsole yet), or the guide notices a terminal in front and the trackball adds
  Shift (needs new firmware).

## Carried over to 0.8 (0.7.1 is skipped, decided 2026-12-29)

- **"Open a program…" and recording a macro**: reported on 2026-12-28 as not working (Windows; the first also on macOS).
  Tested again by the user on 2026-12-29 with 0.7.0: everything works, on the Mac too. No code was changed for it; the cause of the first
  report is not known. Perhaps the macros were never saved: the button was called "Done" until `1bea817`.
- **Windows app without Qt's OpenSSL plugin** (8 MB; done in `packaging/windows/kloopy.spec`). Left: build it, look that
  the three files are gone, then test downloads and the GitHub build from the app.

## Ball modes and long flicks: what is left (0.7)

Firmware, app, training and gesture guide are built (DECISIONS 19 and 20). Left: try both on a real trackball. So far
only the builds, the host tests and the simulated trackball.

## One click to this computer's shortcuts (0.8, agreed 2026-12-29)

For a trackball used on several computers: Kloopy sees that the setup is for another system and offers "Switch to
Windows" (or KDE, macOS). Each computer remembers what its user chose, so the questions come once only.

- **Logic (built):** `system_switch.py`, with `system_setups.json` on the computer. Nothing is written without a click.
- **Window (ui):** the offer on the main page. With open questions it opens the preview of "Convert for Another System",
  otherwise it writes at once, with the usual backup and Undo. Afterwards call `learn`, and `note_own` whenever a setup
  that is right for this computer was saved.
- `system_of` guesses. If it can't tell, there is no offer; the File menu still works.
- To try: Linux and Windows with the same trackball, there and back, tiling and a macro that opens a program.

## Keyboard layout for buttons, gestures and wheels (0.8, agreed 2026-12-28)

Shortcuts directly on a button, gesture or wheel mean US keys: "Undo (Ctrl+Z)" is Ctrl+Y on a computer with a German
keyboard. In macros this is solved (`keyboard_layouts.py`). No new firmware needed. Comes after the switch above.

- One layout for the whole trackball, kept on the computer by serial number, like the names. The trackball keeps the keys.
- Names and the picker show what the key does with that layout; the guide too, from the same file.
- Choosing a layout must not change what is stored without asking: offer to convert, with a preview, as
  "Convert for another system" does.
- Profiles and presets need to say which layout they were made for (missing = US). Tap/hold slots and Drag Action keys count too.

State 2026-12-29: the translation is in (`key_layouts.py`; `hid_device.py` and `custom_channel.py` translate when they
read and write). Profiles and backups hold what a key means, so they need no layout field, and old files read as US.
The setting and the question are in too (`key_layout_choice.py`). The guide follows a changed layout
within a few seconds. Left: try both choices, Undo and the guide with a real trackball.

## Start programs and scripts with a shortcut of your own (0.8, agreed 2026-12-29)

Works today without new code: put any free shortcut on a button, gesture or wheel and assign the same one to a program or
script in the system's settings. Tried by the user on KDE with Shift+F12. Kloopy itself never starts programs.

- No fixed "Launch" keys: the user picks the shortcut. (KDE's settings didn't take F14.)
- The tip is in the tour and the help (built). Left: try the steps on Windows and macOS.

## Guided training: learn the trackball by playing (0.7, agreed 2026-12-28)

A window of its own that leads through gestures, scrolling and the experimental settings in short exercises.
Window: ui. Rings and gesture drawing: shared with the guide.

**Nothing is stored while training.** The firmware already allows this:

- Practice mode (`AUTO_PRACTICE`) reports gestures and carries nothing out. Any trackball button ends it, so exercises with
  buttons run outside it.
- Drag Scroll, Sniper and the layer can be switched live (`VAL_RUNTIME`).
- Other custom settings work as soon as they are set and are only stored by `SAVE_OP_COMMIT`; `SAVE_OP_RELOAD` brings the
  stored ones back, and so does unplugging.
- But some trackball buttons store everything that is set at that moment: Cycle DPI, and switching how Drag Scroll works.
  So `training.py` (built, tested with the mock only) compares at the end and writes the old settings back if needed,
  also after a crash. To check on a real trackball.
- The button map is different: VIA stores each change at once. So the exercises use the user's own buttons, and never
  change the map.
- Saving from the main window meanwhile would store the trial values: block it while training runs.

**Before the start:** save a backup profile anyway (button map, macros, settings); check the firmware's capabilities, not its
version. An exercise the firmware can't do is shown locked, with the reason and a way to the firmware manager. Never flash
from here. Unsaved changes in the main window: save or discard first.

**Built:** exercises 1 to 5, with five steps at most each; Space skips a whole exercise (`training_window.py`; the running
guide keeps quiet). To try on real trackballs: practice mode and Drag Scroll in the window, how far one movement scrolls,
the size of the targets, putting acceleration back and keeping it, pausing the guide, unplugging; Windows and macOS.

Before each exercise: a moving picture and how to set it up. Results stay in `training-results.json` (`training_stats.py`),
without anything about the trackball.

Games (`training_games.py`): blind test, find your speed, maze. To try on real trackballs: is the maze too narrow, and do
the suggested speeds make sense?

**Next:** A help topic.

**Settings in the training (0.8, asked for 2026-12-29).** Sniper, Acceleration and the other exercises show the setting
they are about, let it be changed during a round and after it, ask how it felt, and suggest a value. Done:
`training_tune.py` (which settings, steps, what is kept, the suggestion), `training_tune_window.py`. To try on real trackballs. A suggestion needs three rounds with
a value and three with the own one; rounds with other DPI etc. aren't mixed. Storing stays a click of its own.

From Raw Accel's guide (ideas only, no code; agreed 2026-12-29): a live dot on the acceleration curve, and a first Offset
from the user's own speed on the way to a target and close to it. Done: `ball_speed.py`. Measured only with
KDE's flat profile, or on Windows with "Enhance pointer precision" off and the speed in the middle. To check on real
trackballs. Planned for 0.8.9, needs firmware: separate vertical speed and averaging the measured speed (section below). Not planned:
other curves.

**Exercises** (each: one sentence why, a try, a result, "Skip"):

1. Flick in the eight directions, then the directions shown in random order. Counts hits.
2. Your own gestures: "Copy": which way? From the real setup, in practice mode.
3. Scroll with the ball to a mark, then stop on it.
4. Sniper: hit small targets, with and without.
5. Pointer acceleration: the same targets with two settings, times side by side, then "Keep this one" or "Put back".
6. Short and long flicks, which can set the limit. Still to come: Drag Scroll on / off.

"Keep this one" is the only thing that stores, and it asks. Results stay on the computer. Goals and own best times, no
points for speed alone: small, relaxed movements are the aim. Always a way out: Esc, closing the window and
unplugging all put everything back.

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

## One tray icon instead of two (built for 0.7)

Left: start and quit the guide while Kloopy is open, and switch a profile from the guide's menu, on KDE, GNOME,
Windows and macOS.

## Macros: easier to make, and right on every keyboard (proposed 2026-12-28)

What was hard in 0.6: basic mode has no way to make a macro; expert mode starts at 16 empty slots instead of at the
button; "Set on selected button" doesn't save the macro; text comes out wrong on other keyboard layouts; whether it
works can only be found out by trying.

1. **Three small traps** (built): saving with "Set on selected button", a leftover modifier in an interrupted
   recording, the layout check on Windows.
2. **Keyboard layout for text** (built, `keyboard_layouts.py`): 17 layouts, one file each in `data/keyboards/`, for Linux and Windows, chosen for
   each macro. The trackball holds the keys; the layout is kept beside the macro's name. Left:
   - Check on real computers with each layout. French leaves out ~ and `, which are dead keys only on Windows.
   - Macs (built, 13 files ending in `-mac`): read from macOS itself (UCKeyTranslate). They count on macOS taking the
     trackball for a US-style (ANSI) keyboard, which swaps the key below Esc with the one beside the left Shift: the M1's
     list of keyboards says so for the A+. To try there: a macro that types `<>^°@€` with German (Mac).
   - Shortcuts in macros follow the layout too (built). Shortcuts directly on a button, gesture or wheel still mean US
     keys: planned for 0.8, see above.
   - Recording on a German or French keyboard: signs are recorded as text. Left: shortcuts with keys that have no US key
     with the same sign (ö, ß, #) are left out or recorded as another key; and trying it with real keyboards, also on
     Windows (AltGr arrives as Ctrl+Alt) and macOS.
3. to 5. **At the button** (built): "Type a text…", "Open a program…", "Several steps…", "Edit Macro…" and "Try It". Left: try
   "Try It" with a real trackball, also on Windows and macOS.
6. **A list of installed programs** (built). Left: open a program from the list with a real trackball on KDE, GNOME,
   Windows (one on the PATH, one from App Paths, one with a shortcut path, a German keyboard) and macOS. Store
   apps on Windows without a Start menu shortcut aren't in the list yet.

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

## Two trackballs of the same model: try flashing (built for 0.6)

Flashing and backups follow one trackball by its serial number (`followed.py`). Left: flash one of two with both
plugged in.

## Firmware backup on Windows (later)

- **Firmware backup** works on Linux and macOS (`picoboot.py`, `flash_backup.py`, `backup_dialog.py`). Windows needs the
  WinUSB driver (Zadig) for the bootloader's second interface, so it is left out there; expert mode only, later.
  Still to try on a Mac.

## Firmware manager: one list for all firmware (0.7, agreed 2026-12-26)

Built for 0.7: one list on the Firmware page, going back, pinning, comparing before a flash. Left:

- **Ploopy's original firmware** in the app, for going back to stock (CI builds it already; see "Other firmware").
- **Check for newer firmware** on GitHub, only on a click, as it needs the internet.

## Gesture guide: settings per trackball (built for 0.7)

Left: try it with two real trackballs, on Windows and macOS too, where it depends on the serial numbers they report.

## Layer, macro and action names per trackball (built for 0.7)

Kept by serial number in the same files (`macros.MacroNames`, `own_names.py`); a trackball without its own shows its
model's. Copying a trackball takes them along, putting the backup back restores them. Action names for all layers stay
the same for every trackball, because a shortcut does the same on this computer whichever trackball sends it.
The gesture guide reads the names of the trackball that sent the event.

## Convert a setup for another system (built for 0.7)

Left: try the converted shortcuts on Windows and macOS (the table is `ACTIONS` in `convert_system.py`), and with a real
trackball. A file with single layers can't be converted directly yet.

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
