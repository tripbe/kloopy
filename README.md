# Ploopy A+ for KDE

Custom QMK firmware and a native KDE/PyQt6 configurator for the Ploopy A+ trackball.

| Path | What |
|---|---|
| `firmware/kde_custom/` | QMK keymap: VIA custom channel `0x50` for wheels, gestures, LEDs, DPI, drag scroll, sensor angle, acceleration |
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
ploopy-aplus-config/build-firmware.sh     # links firmware/kde_custom into qmk_firmware, builds the UF2
ploopy-aplus-config/flash-firmware.sh     # waits for RPI-RP2, copies the UF2
ploopy-aplus-config/flash-firmware.sh --factory   # roll back to stock (needs aplus-trackball/)
```

The keymap's source of truth is `firmware/kde_custom/`; the copy under `qmk_firmware/` is a symlink.
Set `QMK_DIR` to build against a QMK tree elsewhere.

## Tests

```bash
cd ploopy-aplus-config && QT_QPA_PLATFORM=offscreen python -m unittest discover -s tests
```
