# Architecture overview

How Kloopy fits together: the firmware on the trackball, the desktop app, and the
build/packaging pipeline. Design rationale is in [DECISIONS.md](DECISIONS.md); invariants
that must not break are in [CLAUDE.md](../CLAUDE.md#do-not-break).

## The three parts

```
┌─────────────────────────────────────────────────────────────────┐
│                        ONE REPO (tripbe/kloopy)                  │
│                                                                  │
│  ┌──────────────┐   ┌──────────────┐   ┌──────────────────┐    │
│  │  firmware/   │   │   kloopy/    │   │   packaging/     │    │
│  │  QMK C code  │   │  PyQt6 app   │   │  installers      │    │
│  │  (on device) │   │  (on host)   │   │  (CI + scripts)  │    │
│  └──────┬───────┘   └──────┬───────┘   └────────┬─────────┘    │
│         │                  │                     │              │
│         │   VIA raw HID    │                     │              │
│         │   32-byte pkts   │                     │              │
│         │◄────────────────►│                     │              │
│         │  channel 0x00    │                     │              │
│         │  (standard VIA)  │                     │              │
│         │  channel 0x50    │                     │              │
│         │  (Kloopy custom) │                     │              │
│         │                  │                     │              │
│         ▼                  ▼                     ▼              │
│   RP2040 trackball   Linux / Windows /     .exe / .app /        │
│   (A+, Nano 2,       macOS desktop         AppImage             │
│    Adept, …)                                     │              │
│                                                  ▼              │
│                                          CI builds & tests      │
│                                          (.github/workflows)    │
└─────────────────────────────────────────────────────────────────┘
```

| Part | Runs on | Language | Purpose |
|---|---|---|---|
| `firmware/` | RP2040 trackball | C (QMK) | Button map, macros, sensor, wheels, LEDs, gestures, settings storage |
| `kloopy/` | Linux / Windows / macOS | Python + PyQt6 | Configure the trackball over USB HID; build & flash firmware |
| `packaging/` | CI + developer machines | PowerShell / Bash / Python | Turn a checkout into installable apps (no Python needed) |
| `.github/` | GitHub Actions | YAML | Test on 3 OSes, build firmware, build installers, cloud firmware builds |

## Firmware architecture

### Layered structure

```
┌─────────────────────────────────────────┐
│  Device keymap (firmware/<device>_kde/)  │  ← keymaps[], config.h, device hooks
│  • A+ (aplus_kde): magnetic wheels       │
│  • Nano 2 (nano2_kde): one button        │
│  • Adept (adept_kde): six buttons        │
│  • Classic/Thumb/Mouse: experimental     │
├─────────────────────────────────────────┤
│  Shared core (firmware/common/)          │  ← device-independent logic
│  • ploopy_kde.c/.h: settings, buttons   │
│  • pk_via.c: VIA channel; pk_leds.c     │
│  • pk_pointer.c: vertical speed, accel. │
│    DPI/sniper, drag scroll, gestures,    │
│    LEDs, rotation, acceleration          │
│  • pk_gestures.c: mouse gestures         │
│    (adapted from drashna's module)       │
│  • pk_events.c: gesture events (HUD)     │
│  • pk_taphold.c: 8 tap/hold slots        │
│  • pk_bootguard.c: bootloader confirm    │
│  • pk_sysinfo.c: memory/uptime report    │
│  • dragscroll_straighten.c (plodah)      │
│  • task_switch.c (plodah)                │
├─────────────────────────────────────────┤
│  QMK + drashna modules                   │  ← third-party (pinned commits)
│  • Ploopy QMK fork (branch ploopyco/a+)  │
│  • pointing_device_accel                 │
└─────────────────────────────────────────┘
```

**Device hooks.** Each keymap implements `pk_device_*` functions (weak no-op defaults in
the core): `pk_device_set_defaults`, `pk_device_apply_runtime`, `pk_device_post_init`,
`pk_device_process_record`, `pk_device_pointing_task`, `pk_device_led_layer`. Capabilities
are set per device in `config.h` (`PK_DEVICE_TYPE`, `PK_HAS_WHEELS`, `PK_DPI_MIN/MAX`).

**Product catalogue.** `firmware/targets.json` is the single source of truth for which
products exist: QMK keyboard path, keymap folder, chip, bootloader, tested/experimental
status. Read by `build-firmware.sh`, CI, and the app (`firmware_catalog.py`).

**Ready-made variants.** `firmware/variants.json` lists named build-option sets ("standard",
"layer-gestures", "nano-click-gestures", …) that CI builds into `firmware/prebuilt/<id>/`.
Each variant is a recipe, so the firmware carries its fingerprint and `VAL_INFO` bytes 20–23
report which variant a trackball runs.

### Settings storage (EEPROM)

```
EEPROM user datablock (EECONFIG_USER_DATA_SIZE = 288 bytes, or 512 with "More settings memory")
├── bytes 0–191:   pk_config_t (ploopy_kde.h)     ← magic, wheels, gestures, LEDs,
│                                             DPI, drag scroll, extras (v2)
├── bytes 192–287: tap/hold slots (pk_taphold.h)  ← own magic "PTH1", 8-byte header +
│                                             8 slots × 10 bytes (88 bytes used).
│                                             In the header, as pk_config_t is full: byte
│                                             197 vertical speed, 198 averaged speed
├── bytes 288–511: pk_more_t (pk_more.h)          ← only with PK_OPT_MORE_SETTINGS; own magic
│                                             "PKM1", 16 bytes used, the rest zero
└── (VIA's area follows; changing the size moves it, and the firmware resets it:
     bit 0x20 of PK_KEYMAP_SHAPE)
```

**Invariants:** never reorder/resize/remove `pk_config_t` fields (only append, with a safe
zero-default); `PK_CONFIG_MAGIC` never changes; the `_Static_assert` on size must hold.

### Custom VIA channel 0x50

Standard VIA (channel 0x00) handles the button map and macros. Kloopy's custom channel
(0x50, magic `"PA+"`) carries everything else:

| Value ID | Name | Direction | Contents |
|---|---|---|---|
| 0x01 | `VAL_INFO` | get | Protocol version, capabilities (data[7]), device type, DPI range, build flags, recipe fingerprint (20–23), second capability byte (24: bootloader jump / hold needed) and guard state (25) |
| 0x02 | `VAL_CAPS` | get only | More capability bytes from data[3] on, as `VAL_INFO` is full: [3] bit 0x01 MIDI controls, 0x02 the ball turns one of them (the keys 0x7E83–0x7EA3). Firmware before 0.9.5 rejects it, which means none |
| 0x10 | `VAL_WHEEL_GLOBAL` | get/set | Wheel speed, tick size, deadzone, flags |
| 0x11 | `VAL_WHEEL_LAYER` | get/set | Per-layer wheel modes and custom keycodes |
| 0x20 | `VAL_GESTURES` | get/set | Gesture enable, threshold, 8 direction keycodes |
| 0x30 | `VAL_LEDS_LAYERS` | get/set | LED brightness, flags, per-layer/gesture/drag colours |
| 0x31 | `VAL_LEDS_EXT` | get/set | A+: Sniper and Caps Lock colours, dimming, pulse speed (bit 0x01 of `VAL_INFO` byte 26); bytes 8-15 the effect of each layer (bit 0x02), 16-17 the colour for each direction of the ball (bit 0x04) |
| 0x40 | `VAL_HARDWARE` | get/set | Handedness (flag 0x40: Kloopy mirrored the layout, only remembered; 0x01: the older layer 1 way), drag scroll tuning, DPI presets, sniper, rotation, acceleration |
| 0x50 | `VAL_EXTRAS` | get/set | Protocol v2: drag-scroll triggers, drag actions, task switch, 360° rotation |
| 0x51 | `VAL_MORE` | get/set | "More settings memory" builds: second Drag Action set, pauses, gesture layers (`pk_more.h`) |
| 0x52 | `VAL_LONG` | get/set | Long flicks: data[3] = layer → its eight keys (0 = none), 0xFF → on/off and from how many counts. Needs "more settings memory" and gestures per layer |
| 0x53 | `VAL_MIDI` | get/set | MIDI controls (`pk_midi.h`): data[3] = 0–3 → four controls of 4 bytes in [4..19]; set only, 0xFE → send the control in [4..7] once, stored or not ([8] = 0 up, 1 down, 2 release). data[3] = 4 → [4..19] what the wheels turn while the ball turns each control, left << 4 \| right, both XOR its own number, 0 = what the layer says (bit 0x04 of `VAL_CAPS` byte 3, A+ only). Bit 0x01 of `VAL_CAPS` byte 3. Build option `PK_OPT_MIDI`, off by default |
| 0x60 | `VAL_RUNTIME` | set only | Live switches (not saved): drag scroll on/off/toggle, sniper on/off/toggle; target 3 switches to layer data[4] like `TO(n)`, keeping the left-handed base layer (bit 0x40 of byte 24); target 5 switches a ball mode (data[4], 0 = pointer) |
| 0x70 | `VAL_TAPHOLD` | get/set | Eight tap/hold slots (tap, hold, double-tap, tap+hold, timing, "use" mode) |
| 0x71 | `VAL_SYSINFO` | get only | RAM usage, stack peaks, uptime, settings storage |
| 0x72 | `VAL_EVENTS` | get only | Ask for gesture events for a lease (data[3] seconds, 0 = stop); capability bit 0x04 of byte 24 |
| 0x73 | `VAL_TERMINAL` | get only | Shortcuts to replace (data[4] pairs from data[5]) or hold back (the rest) for a lease (data[3] seconds, 0 = off), while a terminal is in front (`pk_terminal.h`); bit 0x80 of byte 18. In RAM only. Build option `PK_OPT_TERMINAL`, off by default and in the ready-made firmware |

**Events.** While a program holds a `VAL_EVENTS` lease, the firmware sends gesture events
on its own (`pk_events.h`): 32-byte reports starting `0xEC 0x50 <type> <seq>`, types gesture
start, move (total x/y and the direction it would fire) and end (direction, keycode sent).
Every open handle receives every report, events and other programs' replies alike (hidraw,
and hidapi on Windows and macOS), so `PloopyDevice._xfer` takes only the reply that echoes
its own request (`reply_verdict`: command byte plus the leading argument bytes the firmware
leaves untouched) and hands event reports to `on_event`. Kloopy, the gesture guide and
`--check` can then share one trackball. Build option `PK_OPT_GESTURE_EVENTS` (on by default) leaves events out.
Gesture start carries the active layer (byte 7). Type 0x05 tells a change of the active layer, and
whether turning a scroll wheel did it, so the guide can show it. Type 0x07 tells which button started an
action (column, layer, and whether it was the tap, hold, double tap or tap-then-hold action), never which key; the texts
for it are kept by `button_messages.py`. Type 0x08 tells that a shortcut was held back because of `VAL_TERMINAL` (its
place in the list). Type 0x06 tells a ball mode and after how many
seconds at rest it ends; it is also sent after each request while a mode is on. For long flicks, start carries from how
many counts a flick is long (bytes 8-9, 0 = off) and which directions have a long action (byte 10), move and end whether
it is long now (bytes 9 and 6). The gesture guide gives each trackball a
reader thread that owns its device: it blocks in `PloopyDevice.wait_event` until a report
comes, renews the lease every 4 s and reads the labels when a gesture starts, so the guide
costs almost nothing while waiting (measurements in [hud-performance.md](hud-performance.md)).

**Gestures per layer (experimental).** Build option `PK_OPT_LAYER_GESTURES` (Nano 2, A+,
Adept): the button map gets 8 virtual gesture cells per layer after the real buttons; the
firmware taps the cell of the direction that fired. Bit 0x08 of byte 24; Kloopy then uses
`devices.with_gesture_cells(model)` (wider button map; the canvas draws the cells around the
Nano 2's ball, or in a 3×3 panel beside or below the A+ and Adept) and the guide shows the
active layer's cells. See DECISIONS 11.

Commands: `CMD_CUSTOM_SET_VALUE` (0x07), `CMD_CUSTOM_GET_VALUE` (0x08),
`CMD_CUSTOM_SAVE` (0x09, with sub-ops: commit, bootloader, reload, reset defaults).

`VAL_INFO` byte 26 is a third capability byte (0x80 valid, 0x01 `VAL_LEDS_EXT`, 0x08 the ball keys:
gestures on/off, next flick, zoom; 0x10 `VAL_MORE`, the settings of `pk_more.h`; 0x20 layer up / down,
`VAL_GESTURES` flags bits 3-7 = the rest after which gestures on/off ends, any key on the wheels; 0x40 ball modes: the keys 0x7E5E-0x7E62, `VAL_EXTRAS`
byte 23 = seconds at rest that end one, `VAL_INFO` byte 9 bits 4-6 = the mode that is on); when it is valid,
bytes 27–29 are the build date (year, month, day, BCD, as VIA's own check reads it), bytes 30–31 the build
time (hour with bit 0x80 set, minute; 0 before 0.6). The firmware file has the same after the marker `KLBD`,
so `firmware_log.py` can tell whether the trackball still runs the file Kloopy flashed.

Byte 26 is full. Newer capabilities are in byte 18, above the build options (bits 0-3), and zero on older firmware:
0x10 any trackball button can end "Gestures on / off" (`VAL_EXTRAS` byte 3 bit 0x04, `ds2_flags`; off by default). The
button that ends it does nothing else. Layers where the ball makes gestures are left out, as their buttons have to work.
0x20 separate vertical speed and averaged speed (`VAL_EXTRAS` bytes 24-25: percent 25-250, half-life 0-100 ms; a 0 in
byte 24 leaves both alone, for apps that don't know them). 0x40 `EVT_BUTTON`. 0x80 `VAL_TERMINAL`. With that all of
`VAL_INFO` is taken: the next capability needs a value of its own.

**Protocol versioning.** v1 (A+ only) and v2 (all devices) are both supported by the app.
Capability bits in `VAL_INFO` tell the app what the firmware supports; unknown/newer
firmware is handled gracefully.

### Bootloader guard (`pk_bootguard.c`)

```
App sends SAVE_OP_BOOTLOADER
   │  (built with PK_OPT_BOOTLOADER_JUMP 0: PK_BOOT_DISABLED, nothing happens)
   ▼
PK_BOOT_ARMED ── 10 s, no press ─────────────────────────────► PK_BOOT_TIMED_OUT
   │  ▲                                                          (trackball works on;
   │  │ released early, ball moved,                               the app can ask again)
   │  │ or the button isn't physically down
   ▼  │
PK_BOOT_HOLDING ── window + hold time over, or a VIA write ──► PK_BOOT_TIMED_OUT
   │
   │ held 2 s with the ball still
   ▼
PK_BOOT_CONFIRMED ── every button let go for 100 ms ──► reset_keyboard() ──► UF2 bootloader
                  └─ still held after 10 s, or keymap/macros/slots written ──► PK_BOOT_TIMED_OUT
```

The app polls the state in `VAL_INFO` data[25] and shows "keep holding…", or offers "Ask
the Trackball Again" after a timeout. Firmware from before the guard reports no second
capability byte and still jumps at once.

- Synthetic key events (from tap/hold slots) are ignored — only physical matrix state counts.
- An overall deadline prevents the state getting stuck.
- Ball motion during the hold cancels back to `PK_BOOT_ARMED` (re-press required).
- Any VIA write to the keymap, macros or custom settings (incl. tap/hold slots) while the
  window is open ends it (`via_command_kb` → `pk_bootguard_cancel`).
- A slot's tapping term can't be set below 50 ms.
- `QK_BOOT`/`QK_REBOOT`/`QK_CLEAR_EEPROM` from the keymap are always ignored.
- Build option `PK_OPT_BOOTLOADER_JUMP` (on by default) can disable the jump entirely.

## App architecture

### Module map (`kloopy/kloopy/`)

```
┌──────────────────────────────────────────────────────────────────┐
│                        main_window.py                             │
│  • Top-level window: device selector, pages, Import/Export, log  │
│  • Its other parts are mixins in files of their own (below)      │
├──────────────────────────────────────────────────────────────────┤
│  Pages (pages.py: page list, modes; basic_ui.py,               │
│  overview_page.py, basic_words.py, hints.py, guard_rails.py:   │
│  basic mode;                                                   │
│  tour.py: the tour window)                                     │
│  ├── shortcut_builder.py The "Shortcut…" page, KDE layer wizard   │
│  ├── wheel_box.py       What a selected wheel does (A+)          │
│  ├── button_menu.py     Right-click menu: copy, paste, swap      │
│  ├── layer_actions.py   Layer tabs: name, copy, move, clear      │
│  ├── profile_window.py  Profiles, layer files, import, export    │
│  ├── trackball_tools.py Opens flash, backup and copy windows     │
│  ├── kde_mouse_page.py  KDE's own settings for the trackball     │
│  ├── canvas.py          Button picture (select; ball = LED col.) │
│  ├── picker.py          Assign pane (searchable action tree)     │
│  ├── part_focus.py      Tab, arrows and Enter in the drawn ones  │
│  ├── keyboard_view.py   Clickable US keyboard in the Assign pane │
│  ├── wheel_presets.py   One-click uses for the A+ wheels         │
│  ├── glyphs.py          Rotation arrows / icons per system       │
│  ├── layer_views.py     Layer tabs, "All layers", layer chooser  │
│  ├── layer_transfer.py  Layer files: export / import some layers │
│  ├── model_transfer.py  A profile for another model: which       │
│  │                      button becomes which                     │
│  ├── carry_dialog.py    The window that asks for it              │
│  ├── way_out.py         Finds layers without a way back          │
│  ├── live_layer.py      Switch the trackball to a layer (trays,  │
│  │                      --layer N), over its own connection     │
│  ├── preview_mode.py    A file shown in the window before writing│
│  ├── follow_layer.py    The window follows the active layer      │
│  ├── guide_start.py     Is the background process needed? Start it│
│  ├── guide_news.py      Tells the guide when something was stored │
│  ├── guide_offer.py     The question before the guide's first start│
│  ├── app_layers_page.py Rules: which program gets which layer      │
│  ├── guide_on_quit.py   The guide when Kloopy quits: keep or quit│
│  ├── handedness.py      Left hand: mirrored layout; defaults     │
│  ├── explain.py         The "?" beside a setting, its window     │
│  ├── fitting.py         Small windows: "More" menu, scrolling    │
│  ├── explain_pictures.py  Its drawings and animations            │
│  ├── help_window.py     Help window (data/help), report text     │
│  ├── reconnect.py       Same trackball back: keep the edits      │
│  ├── saving.py          At once or on Save; undo                 │
│  ├── settings_page.py  Kloopy's own settings                     │
│  ├── profile_library.py Saved profiles and backups: list, rename, │
│  │                      copy, notes, which backups are old       │
│  ├── backup_origin.py   Which trackball a backup is from         │
│  ├── profiles_tab.py    The Profiles page                        │
│  ├── single_window.py   A second start shows the open window     │
│  ├── tray_icons.py      When Kloopy shows its own icon           │
│  ├── plain_text.py      Names from files shown as plain text     │
│  ├── dragged.py         Actions dragged inside Kloopy            │
│  ├── file_drop.py       Files dropped onto the window            │
│  ├── file_dialogs.py    Open/save windows, last folder remembered│
│  ├── collection.py      presets/ by title; picks the fitting file│
│  ├── macro_editor.py    Macro slot editor (steps, reorder)       │
│  ├── macro_recorder.py  Typed keys → macro steps                 │
│  ├── key_dialog.py      The picker, for the keys of a macro      │
│  ├── custom_tabs.py     Custom firmware settings: load, change,  │
│  │                      save; the pages are the panel_*.py:      │
│  ├── panel_wheels.py    Scroll wheels                            │
│  ├── panel_gestures.py  Gestures, long flicks                    │
│  ├── gesture_compass.py Its wheel of eight directions            │
│  ├── panel_leds.py      LED ring                                 │
│  ├── panel_hardware.py  Pointer, sniper, drag scroll             │
│  ├── panel_taphold.py   Tap / hold                               │
│  ├── panel_midi.py      MIDI controls (midi_controls.py: the     │
│  │                      model; midi_window.py: names, uses;    │
│  │                      midi_layer_*.py: the MIDI layer view)  │
│  ├── midi_monitor.py    What arrives over MIDI, as a window      │
│  │                      (midi_input.py: listens, each system)   │
│  ├── panel_firmware.py  What runs on the trackball, files        │
│  ├── build_dialog.py    Build & Flash: check, backup, flash      │
│  ├── build_pages.py     Its three pages                          │
│  ├── build_recipes.py   Its build options and recipes            │
│  ├── github_dialog.py   Import window: collection, my profiles,  │
│  │                      backups, GitHub folder                   │
│  ├── log_pane.py        Log + live watch (button presses, modes) │
│  ├── hud.py             On-screen gesture guide (kloopy --hud):  │
│  │                      own process, the controller, single      │
│  │                      instance, logging; imports the rest back │
│  ├── hud_settings.py    Guide settings: HudSettings, hud.json    │
│  ├── hud_theme.py       RingTheme: colours, lines, font          │
│  ├── hud_link.py        A trackball: DeviceLink, reader thread,  │
│  │                      labels, icons to try, event lease        │
│  ├── hud_ring.py        GestureRing: the ring, long band, panel  │
│  ├── hud_platform.py    Pointer (Qt, KWin script), layer-shell   │
│  ├── hud_tray.py        The guide's tray icon and menu           │
│  ├── hud_clipboard.py   "Copied": which gestures copy, watcher   │
│  ├── hud_preview.py     The ring as it will look (settings)      │
│  ├── hud_apps.py        A layer for the app in front: KWin       │
│  │                      script, app_layers.json rules            │
│  ├── mac_front_app.py   The app in front on macOS                │
│  ├── win_front_app.py   The app in front on Windows              │
│  ├── mac_esc.py         Esc closes the held ring: macOS hot key  │
│  ├── win_esc.py         Esc closes the held ring: Windows hot key│
│  ├── hud_ask.py         "Switch to Media?" before an app layer   │
│  ├── hud_esc.py         Esc closes the held ring: KWin script,   │
│  │                      session shortcut, watchdog               │
│  ├── hud_settings_dialog.py  Guide settings (hud.json, autostart)│
│  ├── ring_themes.py     Guide theme files: values only, checked; │
│  │                      shipped in data/themes, own in themes/   │
│  ├── theme_editor.py    "Edit a Copy" of a theme, readability    │
│  ├── ring_icons.py      Guide icons: Kloopy's set, the user's     │
│  │                      choices (ids), icon theme, loader thread │
│  ├── icon_chooser.py    "Icon…" in the Assign pane               │
│  └── about_dialog.py    Help → About: version, credits, licences │
├──────────────────────────────────────────────────────────────────┤
│  Device communication                                            │
│  ├── hid_device.py      VIA raw HID: hidraw (Linux) / hidapi     │
│  │                      (Win/macOS); MockPloopyDevice for tests  │
│  ├── custom_channel.py  Channel 0x50 protocol client + models    │
│  ├── devices.py         DeviceModel, USB ID → model mapping      │
│  └── keycodes.py        QMK keycode parse/format/describe        │
├──────────────────────────────────────────────────────────────────┤
│  Firmware build & flash                                          │
│  ├── firmware_catalog.py  Reads firmware/targets.json            │
│  ├── firmware_manager.py  Recipes, library, build methods        │
│  ├── firmware_list.py   All firmware here, go back, compare      │
│  ├── firmware_page.py   The Firmware page's list                 │
│  ├── firmware_log.py    What was flashed to which trackball      │
│  ├── firmware_news.py   New firmware features (CHANGELOG)        │
│  ├── backup_dialog.py   The window for a firmware backup         │
│  ├── boot_hold.py       The 2 s hold, and letting go again       │
│  ├── build_setup.py     Steps to set up each way of building     │
│  ├── setup_dialog.py    The window for these steps               │
│  ├── flash_backup.py    What is on the trackball, as a .uf2 file │
│  ├── flash_settings.py  Settings a flash reset: put them back    │
│  ├── flash_window.py    One flash window; the main window waits  │
│  ├── followed.py        Which of two alike is being flashed      │
│  ├── picoboot.py        Reads the flash in flashing mode         │
│  ├── copy_dialog.py     The window for copying to another one    │
│  ├── press_watch.py     Which trackball a button is pressed on   │
│  ├── button_test.py     Shows presses and gestures as they come  │
│  ├── trackball_card.py  A trackball's picture, name and port     │
│  ├── name_dialog.py     Gives a trackball a name                 │
│  ├── trackball_copy.py  One trackball's setup to another         │
│  ├── training.py        Trying settings, putting them back      │
│  ├── training_window.py The training's window and exercises     │
│  ├── training_stats.py  Its results, on this computer           │
│  ├── training_tune.py  Settings to try, what to suggest        │
│  ├── training_tune_window.py Changing them in the training  │
│  ├── training_accel.py  After a round: all acceleration values  │
│  ├── training_tune_row.py Value and answer buttons for both     │
│  ├── ball_speed.py      The ball's speed, from the pointer      │
│  ├── long_flicks.py     Short and long flicks, an experiment    │
│  ├── training_games.py  Blind test, find your speed, maze       │
│  ├── training_targets.py Targets to click on                    │
│  ├── trackball_names.py The user's names for their trackballs    │
│  ├── own_names.py       Layer, macro, action names of one        │
│  ├── wheel_guard.py     Scrolling a page changes no field on it  │
│  ├── firmware_builder.py  Local QMK build, build_opts generation │
│  ├── firmware_variants.py Ready-made variants (variants.json):    │
│  │                      prebuilt/<id>/ + per-folder SHA256SUMS  │
│  └── cloud_build.py       GitHub Actions builds (via gh); the    │
│                             container method is in firmware_manager│
├──────────────────────────────────────────────────────────────────┤
│  Data & profiles                                                 │
│  ├── profiles.py        Profile save/load (JSON), backups        │
│  ├── macros.py          Macro step model, summarize, risky_steps │
│  ├── keyboard_layouts.py Text for other keyboards (data/), and   │
│  │                      the signs shown on keys: show_signs()   │
│  ├── key_layouts.py    Keyboard of a trackball's shortcuts       │
│  ├── key_layout_choice.py Choosing it, and the question          │
│  ├── system_switch.py  One click to this system's shortcuts      │
│  ├── system_offer.py   The line that offers it                   │
│  ├── macro_start.py     Macros made at the button                │
│  ├── macro_dialogs.py   Windows for one macro, Try It            │
│  ├── macro_try.py       What arrived against what was meant      │
│  ├── installed_programs.py Programs, and what to type            │
│  ├── program_picker.py  Field with the program list              │
│  ├── trackball_info.py  What a trackball reports, in words       │
│  ├── speed_test.py      How fast the firmware answers            │
│  ├── trackball_info_page.py Page: Trackball Info                 │
│  ├── convert_system.py  Setup for another system                 │
│  ├── convert_start.py   Conversion in the preview                │
│  ├── convert_dialog.py  Window: what to convert                  │
│  ├── convert_lists.py   Lists: check, converted, same            │
│  ├── via_names.py       Key names as usevia.app writes them      │
│  ├── system_files.py    Keys per system, from data/systems       │
│  ├── macro_presets.py   Built-in + user presets                  │
│  ├── preset_preview.py  Preview HTML + warnings for imports      │
│  ├── github_files.py    Fetch files from GitHub (allowlist, caps)│
│  ├── resources.py       Bundled files: the PyInstaller bundle in │
│  │                      a packaged app, else the source tree     │
│  ├── app.py             Entry point, command line (--check, …)   │
│  ├── selftest.py        --selftest (hidden): window, guide, data │
│  │                      offscreen, simulated trackball, 0 or 1   │
│  └── qt_keys.py         Qt key events → QMK keycodes (recording) │
├──────────────────────────────────────────────────────────────────┤
│  UI helpers                                                      │
│  ├── app_icon.py         The trackball icon, drawn (no image file)│
│  └── qt_util.py          submenu(): QMenu wrappers that avoid a  │
│                            PyQt stale-wrapper crash              │
├──────────────────────────────────────────────────────────────────┤
│  Platform abstraction (OS differences live here and in           │
│  hid_device.py; a few UI modules only ask "is this macOS/KDE?")  │
│  ├── platform_support.py  Settings/cache dirs, desktop detect,   │
│  │                        RP2 drive finding, process kill, hints,│
│  │                        how the gesture guide's window works   │
│  └── kde_mouse.py         KWin D-Bus per-device mouse settings   │
│                           (KDE only, hidden elsewhere)           │
└──────────────────────────────────────────────────────────────────┘
```

### HID transport

```
┌─────────────┐     ┌──────────────┐     ┌──────────────┐
│   Linux     │     │   Windows    │     │    macOS     │
│ /dev/hidraw │     │   hidapi     │     │   hidapi     │
│ (pure Python)│     │  (pip pkg)   │     │  (pip pkg)   │
└──────┬──────┘     └──────┬───────┘     └──────┬───────┘
       │                   │                    │
       └───────────────────┼────────────────────┘
                           │
                   32-byte VIA packets
                           │
                  ┌────────▼────────┐
                  │  RP2040 trackball│
                  │  channel 0x00:  │
                  │  standard VIA   │
                  │  channel 0x50:  │
                  │  Kloopy custom  │
                  └─────────────────┘
```

`KLOOPY_HID_BACKEND=hidapi` forces hidapi on Linux (uses its `hidraw` module, since the
default libusb backend doesn't report the usage page). `MockPloopyDevice` in
`hid_device.py` simulates the firmware protocol for tests and the offline preview.

### Data flow: reading the button map

```
User opens app ──► hid_device.py enumerates /dev/hidraw* (or hidapi)
                       │
                       ▼
                  Sends VIA GET_LAYER_COUNT, GET_LAYER_SIZE, etc. (channel 0x00)
                       │
                       ▼
                  Firmware replies with dynamic keymap bytes
                       │
                       ▼
                  keycodes.py parses bytes → QMK keycode expressions
                       │
                       ▼
                  canvas.py renders the button picture
                       │
                       ▼
                  Sends VAL_INFO (channel 0x50) to detect custom firmware
                       │
                       ▼
                  custom_tabs.py shows/hides its sections, pages.py the pages
```

### Saving (`saving.py`, `settings_page.py`)

`saving_mode` (in `ui_state.json`) is `at_once` or `on_save`. Both use the same paths:

- **Button map:** `_write_single_keycode` / `_write_full_keymap` write, or only change `self.keymap`
  while `_holding()`; `_saved_keymap` is what the trackball has.
- **Settings:** `_settings_tick` (every 0.5 s) waits until the edited fields are left alone, then
  `_settle_settings` makes one undo step and, at once, calls `CustomFirmwarePanel.store(parts)`.
  Only changed parts are written, so a DPI step chosen on the trackball isn't set back by another setting.
- A commit stores everything the firmware holds at that moment, so LED changes that are only shown step
  aside for it (`_commit`).
- **Macros and tap/hold slots** are drafts until "Save Macros" / "Save Slots", in both modes.
- **Imports, layer moves, profile switches and resets** ask, settle what waits first
  (`_confirm_unsaved`), and write when confirmed.
- The undo stack holds button maps, snapshots (imports) and functions (settings, macros).
- A preview works on its copy at once, in either mode.

### Pages that stand apart (`more_pages.py`)

`NoTrackballPage` takes the place of all pages while no trackball can be used, and looks for one every 2 s while the
window is visible. The offline model underneath is only a stand-in and isn't remembered. `ChangesPage` lists what a
preview changes (`describe_changes`). `Columns` puts the parts of Pointer & Scrolling side by side when they fit.

### Preview mode (`preview_mode.py`)

A profile or layer file is shown in the normal main window before it is on the trackball.

- **The window runs on a copy.** `self.device` becomes a `MockPloopyDevice` filled from a
  `TrackballSnapshot` of the real one plus the file; the profile store and name stores point to a
  temporary folder. The real device, stores and undo history wait in `_Live` and are put back on
  leaving. So nothing done in a preview reaches the trackball or the stored names, and editing
  works as usual.
- **Layer files** are laid over the copy, on the layers the user picks; **whole profiles** replace it.
- **"Put on trackball…"** compares both snapshots, reads the trackball again (it warns if it changed
  meanwhile), asks once, makes a full backup and writes only what differs. Undo is one step. If the
  trackball is gone, the preview stays open or is saved to the backups folder.
- **Off during a preview** (`_blocked_in_preview`): Find trackballs, switching the trackball, moving a layer,
  the button test, the bootloader and Build & Flash.
- The mock must keep matching the firmware: whether it has custom firmware and gesture cells is
  copied from the real trackball.

### Data flow: flashing firmware

```
User chooses firmware ─────► build_dialog.py (1. choose, 2. check, 3. flash)
                                  │
                    ┌─────────────┼─────────────┐
                    ▼             ▼             ▼
              Local QMK      Container      GitHub Actions
              (firmware_     (firmware_     (cloud_build.py
               builder.py)    manager.py)     → build-recipe.yml)
                    │             │             │
                    └─────────────┼─────────────┘
                                  ▼
                          .uf2 file produced
                                  │
                                  ▼
                    check_firmware_file(): complete, for the RP2040, not for
                    another Ploopy (USB id in the image), recipe id, SHA-256;
                    ready-made files also match their variant folder's SHA256SUMS
                                  │
                                  ▼
                    Click on Flash: back up button map + macros from the
                    trackball (profiles.py); no backup, no flash
                                  │
                                  ▼
                    SAVE_OP_BOOTLOADER → bootguard window
                    (stock firmware or jump switched off: manual
                     steps, hold a button while plugging in)
                                  │
                                  ▼
                    User holds button 2 s → UF2 bootloader
                                  │
                                  ▼
                    platform_support.find_rp2_mounts(): asks if the trackball
                    never left, waits while there is more than one
                                  │
                                  ▼
                    Copy .uf2 to RPI-RP2 drive, if its SHA-256 is unchanged
                                  │
                                  ▼
                    Wait for trackball to re-enumerate
                                  │
                                  ▼
                    Restore button map + macros; "Done" only if the trackball
                    reports the recipe id that the file has
```

## Build & packaging architecture

### CI pipeline (`.github/workflows/`)

```
Push to main ──┬──► ci.yml ──────► Tests on Linux, Windows, macOS (Intel)
               │                   Firmware builds (QMK container, pinned digest)
               │                   Upload kloopy-firmware and kloopy-firmware-variants artifacts
               │
               ├──► windows-app.yml ─► PyInstaller + Inno Setup → Kloopy-Setup.exe
               │
               ├──► macos-app.yml ───► PyInstaller + dmg → Kloopy.app + .dmg
               │
               ├──► linux-app.yml ───► PyInstaller + appimagetool → .AppImage
               │
               └──► build-recipe.yml ─► On-demand firmware build (firmware manager
                                        cloud method; driven by gh CLI from the app)
```

**Supply chain pinning** (post-security-review): GitHub Actions pinned to commit SHAs,
QMK container image pinned by digest, Python packages pinned with hashes in
`packaging/requirements/` (`pins.json` → `lock.py`).

### Packaging outputs

| Platform | Script | Output | Notes |
|---|---|---|---|
| Windows | `packaging/windows/build.ps1` | `Kloopy-Setup-<ver>.exe` | Per-user install, no admin; unsigned (SmartScreen warns) |
| macOS | `packaging/macos/build.sh` | `Kloopy.app` + `.dmg` | macOS 11+; Qt pinned <6.8; unsigned (quarantine on first run) |
| Linux | `packaging/linux/build-appimage.sh` | `Kloopy-<ver>-x86_64.AppImage` | glibc 2.35+ (CI) or build machine's glibc; bundles udev rule |

Packaged apps find their bundled files (prebuilt firmware, udev rule, presets) through
`kloopy/resources.py`, which checks the PyInstaller bundle dir first, then the source tree.

### Firmware build methods

| Method | Where | Requirements |
|---|---|---|
| Local QMK | Developer machine | QMK CLI, ARM GCC, Ploopy QMK fork on `ploopyco/a+` branch, drashna modules |
| Container | Any OS with Docker/Podman | QMK's official `qmk_cli` image (pinned by digest); QMK checkout in user cache (~1.4 GB) |
| GitHub Actions | Any OS with `gh` CLI | `build-recipe.yml` on the default branch of the user's fork; `gh auth login` |
| Ready-made | Any OS (from the app) | Nothing — `firmware/prebuilt/<variant-id>/` files (`firmware/variants.json`), each folder verified against its `SHA256SUMS` |

## Security boundaries

```
┌─────────────────────────────────────────────────────────────┐
│  Host computer                                              │
│  ┌─────────────────┐    ┌──────────────────┐                │
│  │  Kloopy app     │    │  Malicious process│                │
│  │  (trusted)      │    │  (any user process│                │
│  │                 │    │   can open HID)   │                │
│  └────────┬────────┘    └────────┬─────────┘                │
│           │                      │                          │
│           │  VIA + custom channel │                          │
│           │◄────────────────────►│                          │
└───────────┼──────────────────────┼──────────────────────────┘
            │                      │
            ▼                      ▼
┌─────────────────────────────────────────────────────────────┐
│  RP2040 trackball                                           │
│  ┌──────────────────────────────────────────────────────┐   │
│  │  Bootloader guard (pk_bootguard.c)                    │   │
│  │  • Ignores synthetic key events                       │   │
│  │  • Requires physical 2 s button hold                  │   │
│  │  • Overall deadline, motion cancel, VIA-write cancel  │   │
│  │  • QK_BOOT from keymap always ignored                 │   │
│  └──────────────────────────────────────────────────────┘   │
│                          │                                   │
│                          ▼ (only after physical confirm)     │
│                   UF2 bootloader ──► flash new firmware      │
└─────────────────────────────────────────────────────────────┘
```

The guard stops **persistent** firmware replacement. It does not stop a malicious process
from changing the button map or writing macros (that is the access VIA configuration is
built on). See [DECISIONS.md](DECISIONS.md) #9 and [SECURITY_REVIEW.md](SECURITY_REVIEW.md).

## Key invariants (do not break)

1. **EEPROM layout**: `pk_config_t` (bytes 0–191) and tap/hold slots (bytes 192–287) must
   not move, shrink, or reorder. Only append with safe zero-defaults.
2. **Custom channel protocol**: magic `"PA+"`, value IDs, byte offsets shared between
   firmware and `custom_channel.py`. Change both sides together; keep v1 firmware working.
3. **VIA reset behaviour**: firmware build date or layer count change resets button map and
   macros. Anything that flashes must back up first and offer restore.
4. **Bootloader guard**: never reboot into the bootloader without the on-device hold.
5. **Flashing safety**: never copy a UF2 to an RPI-RP2 drive that may belong to another
   board without asking; only report success after the trackball leaves and returns.
6. **Old user data**: profiles with schema `ploopy-aplus-profile-v1` and the old settings
   folder `~/.config/ploopy-aplus-config` must still load.

## Further reading

- [DECISIONS.md](DECISIONS.md) — why each architectural choice was made
- [CLAUDE.md](../CLAUDE.md) — repo layout, commands, conventions for contributors
- [PLATFORMS.md](PLATFORMS.md) — per-OS support status and differences
- [SECURITY_REVIEW.md](SECURITY_REVIEW.md) — threat model and remediations
- [TOUR.md](TOUR.md) — visual walkthrough of the app
- [TODO.md](TODO.md) — planned features
- [UI-BRIEF.md](UI-BRIEF.md) — goal and rules for basic and expert mode
- [EXPERIMENTS.md](EXPERIMENTS.md) — ideas for a later review, not planned
