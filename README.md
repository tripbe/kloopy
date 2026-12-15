# Ploopy trackballs for KDE

Custom QMK firmware and a native KDE/PyQt6 configurator for Ploopy trackballs:
the A+ (full support) and the Nano 2 (firmware builds; app support in progress).

| Path | What |
|---|---|
| `firmware/common/` | Shared firmware core: settings over VIA custom channel `0x50` (protocol v2), DPI / sniper, drag scroll, rotation, acceleration, gestures, LEDs, bootloader jump |
| `firmware/kde_custom/` | A+ keymap: magnetic scroll wheels, handedness, A+ keys |
| `firmware/nano2_kde/` | Nano 2 keymap (single button, no wheels / LEDs) |
| `ploopy-aplus-config/` | Desktop configurator (see its README) |
| `udev/70-ploopy.rules` | Lets the desktop user open the trackball's HID interface |
| `kde-ploopy-aplus-layout.json` | Saved KDE layout profile |

## Setup

```bash
# Upstream sources (git-ignored here)
git clone https://github.com/ploopyco/qmk_firmware qmk_firmware
git clone https://github.com/ploopyco/aplus-trackball aplus-trackball   # factory UF2 + docs (optional)

# HID access
sudo install -m 644 udev/70-ploopy.rules /etc/udev/rules.d/
sudo udevadm control --reload && sudo udevadm trigger

# App dependencies
pip install -r ploopy-aplus-config/requirements.txt
```

## Build and flash firmware

```bash
ploopy-aplus-config/build-firmware.sh [aplus|nano2]   # links the keymap into qmk_firmware, builds the UF2
ploopy-aplus-config/flash-firmware.sh [aplus|nano2]   # waits for RPI-RP2, copies the UF2
ploopy-aplus-config/flash-firmware.sh aplus --factory # roll back to stock (needs aplus-trackball/)
```

The keymaps' source of truth is `firmware/`; the `kde_custom` keymap folders under `qmk_firmware/` are symlinks.
Set `QMK_DIR` to build against a QMK tree elsewhere.

## Tests

```bash
cd ploopy-aplus-config && QT_QPA_PLATFORM=offscreen python -m unittest discover -s tests
```
