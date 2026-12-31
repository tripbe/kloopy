# Third-party notices

Kloopy's own code is licensed under GPL-2.0-or-later (see `LICENSE`). The files Kloopy
distributes also contain other people's work, listed here with their licenses. The full texts
are in `LICENSE` (GPL-2.0) and the `LICENSES/` folder.

## What this means for the distributed files

- **Firmware files** (`firmware/prebuilt/*.uf2` and those Kloopy builds): they combine QMK,
  drashna's modules and Kloopy's firmware (GPL-2.0-or-later) with ChibiOS/RT, which is
  GPL-3.0 only. Each firmware file as a whole is therefore distributed under **GPL-3.0**.
- **Apps** (Windows installer, macOS app, Linux AppImage): they bundle PyQt6, which is
  GPL-3.0, so each app as a whole is distributed under **GPL-3.0**.
- Kloopy's GPL-2.0-or-later code allows both. The complete source is this repository; the
  QMK and drashna commits the firmware is built from are pinned in
  `.github/scripts/fetch-qmk.sh`.

## Firmware

| Component | License | Source |
|---|---|---|
| QMK Firmware (Ploopy's fork, branch `ploopyco/a+`) | GPL-2.0-or-later (some files GPL-3.0-or-later) | https://github.com/ploopyco/qmk_firmware |
| ChibiOS/RT (inside QMK) | GPL-3.0 | https://www.chibios.org |
| ChibiOS/HAL, Raspberry Pi Pico SDK parts (inside QMK) | Apache-2.0 / BSD-3-Clause | via QMK |
| drashna/qmk_modules (pointer acceleration; gesture maths adapted in `pk_gestures.c`) | GPL-2.0-or-later | https://github.com/drashna/qmk_modules |
| plodah/qmk_modules (drag-scroll straightening, task switch; adapted in `firmware/common/`) | GPL-2.0 (see below) | https://github.com/plodah/qmk_modules |

**plodah/qmk_modules:** the repository ships the GPL-2.0 text without an "or later" notice.
Our adapted copies carry plodah's terms unchanged; Kloopy's own changes to them are
GPL-2.0-or-later. The drag-scroll straightening is itself adapted from Obosob's Adept keymap
(https://github.com/obosob/qmk_firmware, branch `ploopy_drag_scroll_qol`, commit `2b1d6e6`,
`keyboards/ploopyco/madromys/keymaps/obosob`; GPL-2.0-or-later).
Upstream confirmation of GPL-2.0-or-later, which the combination with
ChibiOS/RT (GPL-3.0) in the firmware files relies on, is pending.

## Apps

| Component | License | Source |
|---|---|---|
| Python (bundled interpreter) | PSF License | https://www.python.org |
| PyQt6 | GPL-3.0 | https://www.riverbankcomputing.com/software/pyqt/ |
| Qt 6 (PyQt6-Qt6, bundled as shared libraries) | LGPL-3.0 | https://www.qt.io |
| PyQt6-sip | BSD-2-Clause | https://pypi.org/project/PyQt6-sip/ |
| hidapi (cython-hidapi and the HIDAPI C library) | used under its BSD-style option (it offers GPL-3.0, BSD or the original HIDAPI license) | https://github.com/trezor/cython-hidapi |
| PyUSB (Linux and macOS apps) | BSD-3-Clause | https://github.com/pyusb/pyusb |
| libusb-package (Linux and macOS apps) | Apache-2.0 | https://github.com/pyocd/libusb-package |
| libusb (inside libusb-package, a separate shared library) | LGPL-2.1-or-later, used under LGPL-3.0 | https://libusb.info |
| importlib_resources (Linux and macOS apps) | Apache-2.0 | https://github.com/python/importlib_resources |
| certifi (Mozilla CA certificates) | MPL-2.0 | https://github.com/certifi/python-certifi |
| PyInstaller bootloader | GPL-2.0-or-later with an exception for bundled apps | https://pyinstaller.org |

Qt is used as replaceable shared libraries, as the LGPL-3.0 allows: the Linux AppImage and
the macOS app contain them as separate files, and the Windows app installs them next to
`Kloopy.exe`.

## Gesture guide themes

The shipped themes in `kloopy/kloopy/data/themes/` take colour values from these colour
schemes; no other part of them is used.

| Theme file | Colours from | License | Copyright |
|---|---|---|---|
| `nord.json` | Nord | MIT | Copyright (c) 2016-present Sven Greb <development@svengreb.de> (https://www.svengreb.de) |
| `solarized-dark.json`, `solarized-light.json` | Solarized | MIT | Copyright (c) 2011 Ethan Schoonover |
| `dracula.json` | Dracula | MIT | Copyright (c) 2023 Dracula Theme |
| `breeze-dark.json`, `breeze-light.json` | KDE Breeze colour schemes (`BreezeDark.colors`, `BreezeLight.colors`) | LGPL-2.0-or-later, used under LGPL-3.0 | Andrew Lake, Marco Martin, Nate Graham, Noah Davis, Neal Gompa, David Redondo, Thomas Duckworth (as listed in those files) |

The MIT text is in `LICENSES/MIT.txt`, the LGPL-3.0 text in `LICENSES/LGPL-3.0.txt`.
Sources: https://github.com/nordtheme/nord, https://github.com/altercation/solarized,
https://github.com/dracula/dracula-theme, https://invent.kde.org/plasma/breeze.
Breeze is the theme of the KDE community; Kloopy isn't affiliated with KDE or endorsed by it.

## Gesture guide icons

The one-colour icons in `kloopy/kloopy/data/icons/` are Tabler Icons
(https://github.com/tabler/tabler-icons), MIT, Copyright (c) 2020-2026 Paweł Kuna; the MIT
text is in `LICENSES/MIT.txt`. Only the icons used are included, as plain path data, with a
thicker line when drawn. `desktop-next`, `desktop-prev`, `desktop-up`, `desktop-down`, `tab-next` and `tab-prev` are Tabler's
`device-desktop` and `browser` with an arrow added. Programs' icons are not part of Kloopy: the
guide shows those installed on the computer it runs on.
