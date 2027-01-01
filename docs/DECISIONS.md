# Design decisions

Why Kloopy is built the way it is. Each entry: the decision, the reasons, and what was
ruled out. Newest last.

## 1. Plain Qt (PyQt6) for the interface, not KDE Frameworks (2026-12)

**Decision:** Kloopy's interface uses Qt through PyQt6 only. It doesn't use KDE Frameworks
(KF6) libraries such as KStatusNotifierItem, KNotifications, KGlobalAccel or KXmlGui.

**Why:**
- Qt runs natively on Linux, Windows and macOS from the same code. The window, dialogs,
  tray icon and file pickers needed no changes for the Windows port: about 90% of the app
  carried over as it was.
- On KDE Plasma, Kloopy still looks native: Qt takes the Breeze style, colours and fonts
  from Plasma without any KDE library.
- KF6 would make Kloopy depend on KDE. On Windows and macOS KF6 is only available through
  KDE's Craft build system, which is too heavy to ship with a small Python app.
- KDE's Python bindings for KF6 are built for PySide6, not PyQt6, and the two can't be
  mixed in one app. Using them would mean switching the whole app to PySide6 first.

**What KDE gets anyway:** KDE-specific features that matter are done without KF6 and
hidden on other desktops: per-device mouse settings through KWin's D-Bus interface (Qt's
own QtDBus), the KDE layer Quick Setup, and the KDE shortcut presets in the Assign pane.

**Ruled out for now:** native Plasma notifications and global shortcuts registered by
Kloopy itself (KNotifications, KGlobalAccel). If they're ever wanted: switch to PySide6,
then use them only when available, with plain Qt as the fallback. A System Settings module
(C++/QML) would be fully native but is a rewrite and Linux-only.

## 2. One repo for all systems, no forks

**Decision:** Linux, Windows and macOS share one code base. Larger porting work happens on
a branch (`cross-platform`) and is merged into `main` when it works (merged 2026-12-18).

**Why:** the firmware is identical for every system and about 90% of the app is shared.
Forks would need every fix applied three times. CI tests all three systems from the same
code, and can build per-system downloads from it.

## 3. All system differences in two modules

**Decision:** OS-specific code lives only in `kloopy/kloopy/platform_support.py` (settings
folder, desktop detection, bootloader drive, stopping a build, error hints) and
`kloopy/kloopy/hid_device.py` (how the trackball is reached). The rest of the app doesn't
check which system it runs on.

**Why:** Qt covers the interface but not these: where settings belong, how the RP2040
bootloader drive appears (`/run/media/…`, a drive letter, `/Volumes/…`), how processes are
stopped, and USB access.

## 4. Trackball access: hidraw on Linux, hidapi on Windows and macOS

**Decision:** Linux keeps opening `/dev/hidraw*` directly; Windows and macOS use the
`hidapi` package. Both carry the same 32-byte VIA packets.

**Why:** Qt has no USB/HID access. The direct Linux route needs no dependencies and was
already proven; Windows and macOS have no hidraw files, and hidapi wraps their native USB
APIs (its pip package ships the library for both). Details that matter:
- the device must be put into non-blocking mode, or hidapi's `read(n, 0)` blocks forever
  (this hung the first Windows test);
- on Linux, hidapi's default libusb backend reports no usage page, so its `hidraw` module
  is used when hidapi is forced with `KLOOPY_HID_BACKEND=hidapi`.

## 5. Firmware: built by CI, flashed by any computer

**Decision:** CI builds the firmware for every push; ready-made files for all three
trackballs are kept in `firmware/prebuilt/`. Kloopy's firmware window offers them, and any
`.uf2` file, also when the computer can't build.

**Why:** the firmware runs on the trackball, so one file works whatever computer flashes
it. Installing the QMK toolchain on Windows (QMK MSYS) or an old Mac (unsupported by
Homebrew) is the hardest part of a port; most users only need the default build.
Building with custom options stays available where the tools are installed.

## 6. KDE-only features are hidden, not shown disabled

**Decision:** off KDE Plasma, the KDE Mouse tab, the KDE layer Quick Setup and the KDE
shortcut presets are hidden. Presets for other desktops are a separate, later addition.

**Why:** KDE shortcuts do nothing, or something else, on GNOME, Windows and macOS, and a
dead tab looks broken (the first Windows test showed exactly that).

## 7. Firmware manager: a product catalogue, recipes and three ways to build (2026-12)

**Decision:** the products Kloopy builds firmware for are listed in one data file,
`firmware/targets.json`, read by the build scripts, CI and the app. A *recipe* (product +
Kloopy or stock firmware + build options) is saved as JSON; its fingerprint is compiled
into the firmware and reported in `VAL_INFO` bytes 20–23 (0 = unknown), so the app can say
which recipe a trackball runs. Builds run with local QMK, in QMK's official container
(Docker/Podman), or with GitHub Actions (`build-recipe.yml`, driven through the `gh`
CLI). Every build is kept in a firmware library for rolling back. "Back to stock" builds
Ploopy's own keymap from Ploopy's QMK source with VIA switched on.

**Why:** adding a product should be data plus a small keymap, not edits in five places.
The container and cloud methods give Windows and macOS custom builds without installing
QMK, reusing what CI already does. The fingerprint is appended to the reply, so older
apps and older firmware keep working.

**Not done:** ATmega32U4 models (too little flash, DFU instead of UF2) and the Ploopy
Trackpad (its firmware lives on a separate, experimental QMK branch, and Kloopy's
ball-based features don't apply; left for later). The Classic, Thumb and Mouse (RP2040)
are marked experimental until someone tests them on hardware.

## 8. Tap/hold: Kloopy's own slots, not QMK tap dance or Vial (2026-12)

**Decision:** eight tap/hold slots stored on the trackball (`pk_taphold.c`, behind the
settings in the EEPROM datablock), each with tap, hold, double tap and tap + hold actions, a
timing, and an optional "hold means use" mode (hold starts at once; the tap is sent only if
the hold wasn't used: ball rolled, gesture made, scroll wheel turned, another button pressed). Buttons get a slot like any other
action (`PKC_TH_0..7`). QMK's Mod-Tap (`MT`) is offered in the Assign tab as well.

**Why:** QMK's tap dance is compiled in (every change = a new build) and VIA can't edit it;
`MT`/`LT` only tap plain keys. Vial edits tap dances live, but means a different firmware
fork and protocol. Own slots reuse Kloopy's custom channel and can hold any action,
including mouse buttons and Kloopy functions. The "use" mode is the trackball-specific
part: neither tap nor hold is delayed, e.g. middle click on tap and Ctrl for Ctrl + wheel.


## 9. Bootloader jump: confirmed on the trackball, a build option, no boot keys (2026-12)

**Decision:** the app's request to enter the UF2 bootloader (`SAVE_OP_BOOTLOADER`) no longer
reboots at once. It opens a 10-second window in which the user confirms by **holding any
trackball button for 2 seconds with the ball still** (`pk_bootguard.c`); presses in the window
aren't sent to the computer, and the window times out on its own. The jump is a build option
(`PK_OPT_BOOTLOADER_JUMP`, on by default); built without it, the firmware refuses the request
and Kloopy shows the manual steps (hold a button while plugging in). Bootloader, reboot and
clear-EEPROM keycodes (`QK_BOOT`, `QK_REBOOT`, `QK_CLEAR_EEPROM`, `QK_MAKE`) are ignored when
they come from the keymap, and the Assign tab no longer offers "Bootloader".
`VAL_INFO` reports a second capability byte (data[24]: 0x80 valid, 0x01 jump, 0x02 needs the
hold) and the window's state (data[25]); firmware from before reports 0 and still jumps at once.

**Why:** any program running as the user can open the trackball's raw HID interface (on
Windows without admin rights). Without the guard it could reboot the trackball and flash a
firmware that acts as a keyboard and survives reinstalling the computer. "Any press confirms"
was rejected: programs can watch mouse clicks and time the request so a normal click confirms
it; a still 2-second hold doesn't happen in normal use. A `QK_BOOT` written into the keymap
would bypass the window (map it, wait for a click), hence ignored. The manual way needs
physical access and always works.

**Not covered:** a program can still change the button map or write a macro that types
commands; that is the access VIA configuration is built on. The guard stops the persistent
case (firmware replacement). An optional build without the jump is the strictest setting.

## 10. Gesture events for the on-screen guide; gestures are our own code (2026-12)

**Decision:** the firmware can send events over the raw HID interface on its own (gesture
started, ball moved, gesture fired/ended; `pk_events.h`), for the on-screen gesture guide
(`kloopy --hud`). Nothing is sent until a program asks with `VAL_EVENTS`, and the request
lapses unless renewed (lease of up to 30 s, the HUD renews every few seconds). The request is
a VIA *get*: every custom *set* cancels an open bootloader confirmation, and a HUD renewing
during a flash must not do that. Event reports start with `0xEC`, which no VIA reply starts
with; Kloopy skips them. Advertised by bit 0x04 of `VAL_INFO` byte 24 (`PK_CAP2_EVENTS`);
nothing is stored on the trackball, and the guide's own settings live on the computer. A build
option (`PK_OPT_GESTURE_EVENTS`, "On-screen gesture guide support", on by default) leaves the
whole thing out of the firmware, for every build method (local, container, GitHub Actions);
like the bootloader jump, it counts in a recipe's fingerprint only when turned off.
Gesture recognition moved from the drashna/pointing_device_gestures module into
`pk_gestures.c` (same maths, adapted with its copyright header), because the module keeps
the movement to itself and swallows it before our code sees it; the guide needs the live
direction.

**Why:** polling `VAL_INFO` for "gesture held" would need no firmware change but can't show the
direction, adds latency and keeps the interface busy. Sending only on request keeps the VIA
website and other tools free of unexpected reports, and a send to an interface nobody reads
can stall the firmware once for up to 100 ms, so a crashed HUD must not leave the trackball
sending. The A+ settings storage is full; the guide adds nothing there.

## 11. Gestures per layer as virtual button-map cells (experimental, 2026-12)

**Decision:** a different set of gestures per layer comes from 8 virtual cells in VIA's
button map, one per direction, after the real buttons (Nano 2: matrix 1×9, cells at columns
1–8; A+: 1×16, cells at 8–15; Adept: 1×14, cells at 6–13). Layers, transparent cells, Switch-to-Layer keys, macros and Kloopy's own keycodes then
work as gestures through QMK's normal key handling (the firmware taps the cell with
`action_exec`), the Assign pane edits them like buttons, and profiles and backups carry them.
The trackball's own settings block was full (`pk_config_t` 179/192 bytes, tap/hold area
88/96), and a separate 128-byte table would have had to grow it, which moves VIA's area
anyway; the cells cost the same 128 bytes of macro space with none of the extra code.
It is a build option (`PK_OPT_LAYER_GESTURES`, "Gestures per layer (experimental)", off by
default; Nano 2 since 2026-12-19, A+ and Adept since 2026-12-20), not a second product: the keymap's `config.h` is read after QMK's
generated `info_config.h`, so it can widen the matrix (`MATRIX_COLS`, `NO_PIN` direct pins)
without touching the QMK tree. Bit 0x08 of `VAL_INFO` byte 24 (`PK_CAP2_LAYER_GESTURES`)
tells Kloopy the button map is wider; `devices.with_gesture_cells()` gives the model with
the cells, and backups or profiles from the other firmware are fitted (cut, or filled from
the factory row). The Gestures tab's table is not used by this firmware; its threshold and
four-way settings are. Gesture start events carry the active layer, so the on-screen guide
shows that layer's set and name. Off, the firmware is byte-for-byte the usual one, and the
option counts in a recipe's fingerprint only when on.
The firmware's layer-count check (`pk_config_t.keymap_layers`) also records the width
(+0x40), so switching between the two firmwares clears the shifted button map and macros
and Kloopy restores them. VIA alone does not: it resets only when the build date changes,
and two builds on the same day share one (seen on the first flash, 2026-12-19).
QMK's `LAYOUT()` on the A+ and Adept takes the buttons in a different order than the matrix
(the 5th entry is column 0), so their keymaps use a `PK_KEYS()` macro that reorders the same
way and appends the cells; without the option it is `LAYOUT()` itself, and both builds came
out byte-identical to before. The repeated pins and order are checked against QMK's
`keyboard.json` / `info.json` by a test. A gesture taps its cell (press and release at
once), so actions that need a hold (momentary layers, Layer-Tap, Mod-Tap, Tap-Toggle,
tap/hold slots, hold-only Ploopy keys) are refused for cells in the Assign pane, on drop
and noted on import (`keycodes.gesture_tap_problem`). Kloopy draws the A+ and Adept cells in
a 3×3 panel next to (wide window) or below the device; the Nano 2 keeps them around the ball.

## 12. The user chooses how changes are saved (2026-12)

Until now buttons were written at once, firmware settings with "Apply & Save", macros with their own
button, and Undo covered only some of it. Now a setting decides for all of them: at once with Undo (the
default), or waiting for Save. Macros and tap/hold slots keep a button of their own in both ("Done", since 0.7 "Save Macros" and "Save Slots"), because a half-finished
one must not run. Settings are stored a moment after the last change, not on every slider step, to spare
the flash. Names and the computer's own mouse settings aren't on the trackball and are stored directly.

## 13. One set of pages, two modes (2026-12)

Basic mode hides the expert parts of a page or shows its own controls instead (tiles, sliders;
`basic_ui.py`). Those hold no values: they move the expert controls, so there is one value per setting,
one undo and one way to the trackball, and switching can't change anything. A hidden setting that does
something is named in a line on the page. Expert mode has everything. Kloopy asks once, at the first start
or after the update, which mode to use; without an answer it stays in expert mode and asks again.

## 14. Firmware in three steps, and what "Done" means (2026-12)

Choose, check, flash, instead of everything in one window. The check page replaces the confirmation box; the
trackball is only asked for the 2 s hold after the click on Flash, because it waits just 10 s, and a run can't
be left without a question. The backup is read from the trackball at that click, and without it nothing is
flashed. A bootloader drive that appears while the trackball is still connected may belong to another board, so
Kloopy asks; with two drives it waits. The file must still have the SHA-256 it had when checked. A run counts as
done only if the trackball reports the recipe id found in the file (unknown for stock and older files). Files are
matched to a trackball by the USB id inside the image, no longer by their name.

## 15. More settings memory as a trial option (2026-12)

`pk_config_t` has 2 free bytes left, while macros have about 3.6 KB. So the settings block can grow from 288 to
512 bytes, first as a build option (`PK_OPT_MORE_SETTINGS`), to be tried on real trackballs before it becomes
the only layout. Everything up to byte 287 stays where it is. For that, `EECONFIG_USER_DATA_VERSION` is fixed at
288: QMK's default is the size, and a changed version makes QMK read all settings as zero. The new part has its
own magic, because after the change it holds leftovers of VIA's old area. VIA only notices a changed build
date, so the firmware itself resets the button map and macros when the size changes, and Kloopy restores them.

## 16. Gestures without a held button (2026-12)

With "Gestures on / off" there is no release that ends a gesture. It fires when the ball pauses after passing the
gesture distance, or when a long roll goes on, and then ignores the ball until it has come to rest, so that rolling
back isn't a second gesture. Firing as soon as the distance is reached would be quicker, but decides the direction
earlier. The mode is never stored: after plugging in it is off. A layer can switch it on ("More settings
memory"), but never the base layer, where the pointer would be gone from the start.

It also ends after a rest, 3 seconds unless set otherwise, because a pointer that doesn't move looks broken to
someone who forgot the mode. A layer that switches the mode on has no such rest: there it belongs to the layer.

The gesture guide can start the same mode for learning, with or without carrying the actions out
(`RT_TARGET_GESTURES`). Because the pointer stands still, that must not depend on the guide: any trackball button
ends it, and so do 3 minutes without movement and a guide that no longer asks for events.

## 17. Layer up and layer down (2026-12)

Two keys (`pk_layers.h`) step through the layers, for buttons, gestures and wheels. They skip layers without any key of
their own, which would look like the base layer, and go round through the base layer instead of stopping at the last
one, so stepping on always leads back. Only one layer is on at a time, as with "Switch to". On the A+ layer 1 is
skipped only while it is the base layer for the left hand (the older setting, see 18). A layer that has nothing but its own wheel settings counts as empty.
`way_out.py` follows the same rule in the app; a test compares the two.

## 18. Left-hand mode mirrors the layout, layer 1 is a normal layer (2026-12)

Ploopy's firmware keeps layer 1 of the A+ for a fixed left-handed layout, which a setting or a key on layer 2 switches
on. That took a layer away from everybody, couldn't move, and ignored what the user had set up. Kloopy now mirrors the
user's own layout on every layer, buttons and wheels (`handedness.py`); Back/Forward and other left/right pairs keep
their order. The base layer is always 0. `HW_FLAG_MIRRORED` in the trackball's settings remembers the hand; the
firmware does nothing with it, so this works with older Kloopy firmware too.

The older `HW_FLAG_LEFT_HANDED` stays in the firmware and keeps working, so that nobody's buttons change sides after a
flash; the app offers to turn it into a mirrored layout. The key for it (`PKC_TGL_MIRROR`) still works where it is set,
but is no longer on layer 2 by default: the trackball can't mirror a layout by itself.

## 19. Ball modes: Drag Scroll, Drag Action and Zoom without holding (2026-12)

A gesture only taps its action, so it couldn't use the keys that work while held. Five keys (`PKC_MODE_*`) switch the
same things on and off, for buttons, gestures and wheels. Because the pointer stands still meanwhile, there are several
ways out: any trackball button (it only ends the mode and does nothing else), the same key again, and a rest, 10 seconds
unless changed. A change of layer alone doesn't end a mode, so that the wheels and layer keys stay usable. The ball is
ignored until it has come to rest after the flick that switched the mode on. "Gestures on" waits while a mode is on.

## 20. Long flicks: off by default, in the extra settings memory (2026-12)

A flick that goes further can have its own action. The actions are in the settings memory of the "All features"
firmware (`pk_more.h`) and not in more button-map cells: a wider button map would have touched every backup, file and
flash. The switch is off by default, and a direction without a long action does its short one, however far the ball goes.
The firmware decides what is long; the guide only draws it. The limit is measured in the training, as hands differ.

## 21. Intel Macs until 1.0 (2026-12)

Kloopy keeps an app for Intel Macs up to and including version 1.0 and drops it afterwards. Until then both Mac apps
are built and tested, and Qt stays below 6.8 so that they run on macOS 11. After 1.0: remove the Intel build and
download, move the Mac tests to Apple silicon, and decide separately about a newer Qt and a newer oldest macOS, as some
Apple silicon Macs still run macOS 11.

## 22. Keys are what they mean; the trackball's side is translated at the edge (2026-12)

A trackball stores key positions, so on a German computer "Undo (Ctrl+Z)" is stored as Ctrl+Y. In the app, in profiles
and in backups a keycode is what it means, named as on a US keyboard. Only `hid_device.py` (button map) and
`custom_channel.py` (settings) translate, by the layout chosen for that trackball (`key_layouts.json`, by serial
number). So names, the picker, presets, the guide and "Convert for Another System" need to know nothing about it, and
a profile fits a trackball with any layout. Without a chosen layout both sides are the same, as before. The trackball
isn't told the layout: VIA and other computers see the keys as stored.

## 23. Guide themes are values only: the first plugin kind (2026-12)

A theme for the gesture guide is a JSON file with a name, colours, a few numbers and a font family, nothing else: no
code, no pictures, no paths, no links, no names of other files. So themes can be shared and imported without trust:
the worst a theme can do is look bad, and the editor warns about unreadable text. Every value is checked
(`ring_themes.py`): known keys with wrong values, NaN, duplicate keys, a byte order mark, files that aren't UTF-8 or
larger than 8 KB are refused as a whole, never half applied; unknown keys are ignored so that a later format still
loads, and a higher format number is refused. A theme's name is shown as plain text and never becomes a file name
(own themes are `own-<8 hex digits>.json`). `RingTheme` stays the only place the ring's colours and shapes come from;
what a file leaves out is worked out from its three colours as before, so the built-in themes look exactly as they
did. This is meant as the pattern for later plugin kinds in 0.9: data that Kloopy checks and draws, never code it
runs.

## 24. Guide icons: no program logos, ids instead of paths (2026-12)

Programs' icons are trademarks, so Kloopy ships none: the guide shows the icon of a program installed on the computer
it runs on, read where the system keeps it (Linux: the icon theme; Windows and macOS: the system's own icon for the
program). Kloopy's own icons are a small one-colour set from Tabler Icons (MIT) that takes the theme's colour. A choice
by hand is stored as an id (`kloopy:<name>`, `app:<the program's name in the system's list>`), never as a path, so no
file someone else made can point Kloopy at a file to read, and a theme can't name icons at all. Icons are read in a
thread with size limits and kept in memory; the ring never waits for one, and a missing or damaged icon shows the name.
Which programs are installed is personal: `action_icons.json` stays out of profiles, backups and logs.

## 25. System files: the keys of a desktop or system as data (2026-12)

What differs between systems is data in `kloopy/data/systems`, one JSON file per system: the keys for the actions Kloopy
knows, and how a program is started. The second plugin kind after the guide's themes (23), with the same rule: checked
data, never code, refused as a whole if anything is wrong. A key must be a plain key with modifiers, so that a file from
someone else can't start a macro, change a layer or restart the trackball. A wrong shortcut is still possible, so
converting keeps showing every change before it is written.

## 26. Safe shortcuts in a terminal: the computer has the list, the trackball does it (2026-12)

Ctrl+C from the trackball stops the program in a terminal. Kloopy can't change a key after the trackball sent it without
reading the whole keyboard, which it never does. So the firmware replaces or holds back the shortcut, and the guide, which
knows the program in front, tells it when. The guide also sends the list, because the keys depend on the keyboard layout
(Ctrl+Z is another key on a German one) and the system, and because a longer or own list then needs no new firmware. The
list counts for 30 seconds at most and is never stored, so a guide that is gone can't leave keys that don't work. Only
shortcuts can be named, not single letters. It is a build option, off by
default and in the ready-made firmware: some use Ctrl+C on a gesture to stop a program.

## 27. MIDI controls: set up once, assigned like keys, in firmware of their own (2027-01)

A user asked for wheels that send MIDI. Instead of one more wheel mode there are 16 controls with two keys each (up, down),
so they work wherever a key does: wheels, buttons, gestures, tap / hold slots, drag actions, and nothing else in the firmware
had to learn about MIDI. The trackball only sends; it has no idea where a fader stands. Names stay on the computer.

With MIDI the trackball is another USB device. Windows keeps what it once learned about a device by its ids and version, so
these builds carry another version number, and a fault there would hit mouse and keyboard too. So it is a build option, off
by default, and one ready-made kind; the others stay as they are. The firmware tells it in `VAL_CAPS`, a new place for
capabilities: `VAL_INFO` has no free byte left.
