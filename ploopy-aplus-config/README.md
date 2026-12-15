# Ploopy A+ Configurator (KDE / PyQt6)

Native Linux/KDE desktop configurator for the **Ploopy A+ Trackball** running stock QMK VIA firmware (zero flashing required, pure-Python `/dev/hidraw*` backend).

## Features
- **Interactive visual Ploopy A+ layout** across all 8 VIA layers (`L0`–`L7`).
- **One-click "Quick Setup: KDE Layer 3"** wizard: sets Button 5 to `TG(3)` (toggle), `MO(3)` (hold), or `TT(3)` (tap-toggle) and populates Layer 3 with KDE Plasma 6 shortcuts (with automatic backup of your current keymap).
- **KDE Plasma 6 shortcut catalog** + **interactive keyboard shortcut recorder** + **raw QMK / hex editor**.
- **Live Matrix Test**: highlights physical buttons on screen as you press them.
- **Profiles & Backups**: save/load/import/export JSON profiles in `~/.config/ploopy-aplus-config/`, with one-click switching from the KDE system tray icon.

## Run
```bash
# Launch GUI
./ploopy-aplus-config

# Read-only CLI check of current trackball keymap
./ploopy-aplus-config --check

# Save current layout to JSON (add --via-format for usevia.app .layout.json)
./ploopy-aplus-config --export-json my-layout.json

# Import a JSON layout (native or VIA .layout.json) onto the trackball
./ploopy-aplus-config --import-json my-layout.json

# Launch in offline mock mode (no hardware touched)
./ploopy-aplus-config --offline

# Install into KDE Application Launcher (~/.local/share/applications)
./install-desktop.sh
```
