# Kloopy (KDE / PyQt6)

Kloopy is a native KDE desktop configurator for **Ploopy trackballs**: the A+, the Nano 2 and the
Adept. It works with stock QMK VIA firmware and, for more features, with the custom firmware in
`../firmware/` (pure-Python `/dev/hidraw*` backend, no VIA web app needed).

## Features
- **Visual button map** for every layer, with Live Matrix Test (buttons light up as you press them).
- **Assign pane**: one searchable tree of every action (KDE Plasma 6 shortcuts, mouse and Ploopy
  keys, editing, browsing, media, layers, macros, plain keys), a Recent list and a shortcut builder.
- **Macros**: edit, record and save the trackball's 16 macro slots; assign them to buttons.
- **Custom firmware settings** (A+, Nano 2, Adept): DPI and sniper, drag scroll (straightening,
  lock-key triggers, wiggle), gestures, acceleration, task switcher, A+ wheels and LEDs, and
  **Build & Flash** with build-time options.
- **KDE integration**: per-device libinput settings, Quick Setup for a KDE layer, tray icon,
  command-line controls for KDE shortcuts (`kloopy --drag-scroll toggle`).
- **Profiles & Backups**: JSON profiles (button map, macros, settings) in `~/.config/kloopy/`,
  automatic backups before every change that overwrites the map.

## Run
```bash
# Launch GUI
./bin/kloopy

# Read-only CLI check of current trackball keymap
./bin/kloopy --check

# Save current layout to JSON (add --via-format for usevia.app .layout.json)
./bin/kloopy --export-json my-layout.json

# Import a JSON layout (native or VIA .layout.json) onto the trackball
./bin/kloopy --import-json my-layout.json

# Launch in offline mock mode (no hardware touched)
./bin/kloopy --offline

# Install into KDE Application Launcher (~/.local/share/applications)
./install-desktop.sh
```
