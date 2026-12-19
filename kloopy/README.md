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
- **Presets & profiles from GitHub**: File → "Presets & profiles from GitHub…" lists the
  repo's [`presets/`](../presets/) folder (or any `owner/repo@branch:path`), previews each file
  (macro steps, tap/hold slots, button maps, storage used, warnings) and adds presets to the
  menus or imports profiles. "Preview Local File…" does the same for a file on disk.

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

# Qt options are passed through, e.g. another style
./bin/kloopy -style fusion

# Linux: install into the application menu (~/.local/share/applications)
./install-desktop.sh
```
