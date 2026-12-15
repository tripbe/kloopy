# Kloopy: Ploopy trackballs for KDE

Custom QMK firmware and **Kloopy**, a native KDE/PyQt6 configurator for Ploopy trackballs:
the A+, the Nano 2 and the Adept (custom firmware + app; the app also works with stock VIA firmware).

![Kloopy main window](docs/screenshots/main-assign.png)

**[Tour with screenshots and credits →](docs/TOUR.md)**

| Path | What |
|---|---|
| `firmware/common/` | Shared firmware core: settings over VIA custom channel `0x50` (protocol v2), DPI / sniper, drag scroll, rotation, acceleration, gestures, LEDs, bootloader jump |
| `firmware/aplus_kde/` | A+ keymap: magnetic scroll wheels, handedness, A+ keys |
| `firmware/nano2_kde/` | Nano 2 keymap: one button (hold = drag scroll, double-tap = lock), wiggle-to-toggle drag scroll |
| `firmware/adept_kde/` | Adept keymap: six buttons, stock base layer with the shared drag scroll key |
| `kloopy/` | Desktop configurator (see its README) |
| `udev/70-ploopy.rules` | Lets the desktop user open the trackball's HID interface |
| `docs/TOUR.md` | Screenshots of every part of the app, and credits |
| `examples/kde-layer-aplus.json` | Example A+ profile with a KDE Plasma layer (import it in Kloopy → Profiles) |

## Setup

```bash
# Upstream sources (git-ignored here)
git clone https://github.com/ploopyco/qmk_firmware qmk_firmware
git clone https://github.com/ploopyco/aplus-trackball aplus-trackball   # factory UF2 + docs (optional)

# HID access
sudo install -m 644 udev/70-ploopy.rules /etc/udev/rules.d/
sudo udevadm control --reload && sudo udevadm trigger

# App dependencies
pip install -r kloopy/requirements.txt

# Optional: `kloopy` command in ~/.local/bin and a KDE menu entry
kloopy/install-desktop.sh
```

Start the app with `kloopy` (after `install-desktop.sh`) or `kloopy/bin/kloopy`.
Settings, profiles and backups live in `~/.config/kloopy/` (an older
`~/.config/ploopy-aplus-config/` is moved there on first start).

## Build and flash firmware

```bash
kloopy/build-firmware.sh [aplus|nano2|adept]   # links the keymap into qmk_firmware, builds the UF2
kloopy/flash-firmware.sh [aplus|nano2|adept]   # waits for RPI-RP2, copies the UF2
kloopy/flash-firmware.sh aplus --factory # roll back to stock (needs aplus-trackball/)
```

The keymaps' source of truth is `firmware/`; the `kde_custom` keymap folders under `qmk_firmware/` are symlinks.

### Build & Flash from the app

The configurator's **Build & Flash Firmware…** button (custom firmware tab) does the whole
round trip: build-time options → QMK build → reboot into the bootloader (or tells you how,
on stock firmware) → mount RPI-RP2 via udisks if KDE didn't → copy → wait for the trackball
→ verify. Build-time options (hi-res scrolling, Live Matrix Test support, layer count,
double-tap window, wiggle sensitivity, NKRO, debug console) are written to
`firmware/<keymap>/build_opts.{h,mk,json}` (git-ignored); everything else is set live.

**Button map and flashing:** VIA resets the button map and macros whenever the new
firmware was built on a different day than the one on the trackball. Trackball settings
(wheels, DPI, gestures, LEDs, …) are kept. The app saves the button map and macros before
flashing and puts them back afterwards; `flash-firmware.sh` saves a backup and prints the
`--import-json` command to restore it.
Set `QMK_DIR` to build against a QMK tree elsewhere.

## Live control from KDE shortcuts

With the custom firmware (v2) Kloopy can switch drag scroll and sniper live, which is
handy for a Nano 2 without a button. In System Settings → Keyboard → Shortcuts → Add New →
Command, bind for example:

```bash
kloopy --device nano2 --drag-scroll toggle
kloopy --sniper toggle          # first trackball with custom firmware
```

`on` / `off` work too. Without `--device` the first connected trackball running the
custom firmware is used.

## Tests

```bash
cd kloopy && QT_QPA_PLATFORM=offscreen python -m unittest discover -s tests
```

## License

GPL-2.0-or-later (see `LICENSE`), the same as QMK. The drag-scroll straightening and
task-switch code in `firmware/common/` is adapted from
[plodah/qmk_modules](https://github.com/plodah/qmk_modules) and stays under its GPL-2.0 license.
Full credits are in [docs/TOUR.md](docs/TOUR.md#credits).

Kloopy is an independent project and is not affiliated with or endorsed by Ploopy
Corporation. "Ploopy" is used only to name the hardware it supports.

