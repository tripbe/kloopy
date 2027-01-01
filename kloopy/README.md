# Kloopy (PyQt6)

Kloopy is a desktop configurator for **Ploopy trackballs**: the A+, the Nano 2 and the Adept.
It works with stock QMK VIA firmware and, for more features, with the custom firmware in
`../firmware/`; no VIA web app needed. Made for KDE Plasma; also runs on other Linux desktops,
Windows and macOS (status: [../docs/PLATFORMS.md](../docs/PLATFORMS.md)).

## Features
- **Visual button map** for every layer, with Live Matrix Test (buttons light up as you press them).
- **Assign pane**: one searchable tree of every action (mouse and Ploopy keys, editing, browsing,
  media, layers, tap/hold slots, macros, plain keys; KDE Plasma shortcuts on KDE), a Recent
  list, a shortcut builder and Mod-Tap (tap = key, hold = modifiers).
- **Macros**: edit, record and save the trackball's 16 macro slots; assign them to buttons.
- **Custom firmware settings** (A+, Nano 2, Adept): DPI and sniper, drag scroll (straightening,
  lock-key triggers, wiggle), gestures, acceleration, task switcher, A+ wheels and LEDs.
- **Tap / Hold slots** (custom firmware): eight slots with tap, hold, double tap and tap + hold
  actions (any action: mouse buttons, keys, macros, layers, gestures, drag scroll …), timing per
  slot, or "hold means use" (hold starts at once; the tap is sent only if the hold wasn't
  used: ball rolled, wheel turned, another button pressed), e.g. middle click / hold Ctrl. Buttons with
  a slot show it in the picture (⏱n).
- **Device monitor** (custom firmware): RAM in use, stack peaks, settings storage and uptime of
  the trackball.
- **Build & Flash**: build with build-time options, or flash the ready-made firmware / any
  `.uf2` on computers without QMK tools; the button map and macros are backed up and restored.
- **Log pane** with a live watch of button presses, modes, layer and DPI.
- **KDE integration** (KDE only): per-device libinput settings, Quick Setup for a KDE layer,
  KDE shortcut presets. Everywhere: tray icon and command-line controls for desktop shortcuts
  (`kloopy --drag-scroll toggle`).
- **Profiles & Backups**: JSON profiles (button map, macros, settings) in Kloopy's settings
  folder (`~/.config/kloopy/`, `%APPDATA%\kloopy`, `~/Library/Application Support/kloopy`),
  automatic backups before every change that overwrites the map.
- **Import… / Export…** (top bar and File menu, Ctrl+O / Ctrl+S): Import opens one window for
  a file on disk ("Open File…") or a GitHub folder (by default the repo's
  [`presets/`](../presets/), or any `owner/repo@branch:path`). Every file is previewed first:
  every macro step, tap/hold slots, button maps, the actions in custom firmware settings,
  storage used and warnings (e.g. macros that type text or press system shortcuts). Presets
  can be applied straight away ("Apply to Trackball…": fills the empty macro and tap/hold
  slots, asks first) or kept under "My Presets" in the preset menus; layouts are imported
  through the normal import, which asks first. Export saves the current layout as Kloopy
  JSON or a VIA `.layout.json` (pick the type in the save dialog).

## How it talks to the trackball
Linux opens `/dev/hidraw*` directly (pure Python; needs the udev rule from `../udev/`).
Windows and macOS use the `hidapi` package (`pip install -r requirements.txt`).
`KLOOPY_HID_BACKEND=hidapi` forces hidapi on Linux too. OS differences live in
`kloopy/platform_support.py` and `kloopy/hid_device.py`.

## Run
```bash
# Launch GUI (Windows: python bin\kloopy)
./bin/kloopy

# Read-only CLI check of current trackball keymap
./bin/kloopy --check

# Save current layout to JSON (add --via-format for usevia.app .layout.json)
./bin/kloopy --export-json my-layout.json

# Import a JSON layout (native or VIA .layout.json) onto the trackball
./bin/kloopy --import-json my-layout.json

# Launch in offline mock mode (no hardware touched)
./bin/kloopy --offline

# Offline previews: gestures-per-layer firmware, MIDI controls
./bin/kloopy --offline --device nano2 --layer-gestures
./bin/kloopy --offline --midi

# Switch the trackball to layer N and exit; 0 also ends drag scroll and sniper (bind it to a shortcut
# to leave a layer)
./bin/kloopy --layer 0

# Live drag scroll / sniper from a desktop shortcut (custom firmware v2)
./bin/kloopy --drag-scroll toggle
./bin/kloopy --sniper toggle

# Put a saved profile on the trackball, after a backup; opens Kloopy's window. Only the name of a
# file in the profiles folder, no path (for other files: --import-json)
./bin/kloopy --switch-profile my-profile.json

# Run the on-screen gesture guide (own process; see ../docs/GESTURE_GUIDE.md)
./bin/kloopy --hud

# Open only the gesture guide's settings window
./bin/kloopy --hud-settings

# Start minimized in the system tray (macOS: menu bar)
./bin/kloopy --tray

# Qt options are passed through, e.g. another style
./bin/kloopy -style fusion

# Linux: install into the application menu (~/.local/share/applications)
./install-desktop.sh
```
