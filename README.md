# Kloopy: Ploopy trackballs on KDE, other Linux desktops, Windows and macOS

[![CI](https://github.com/tripbe/kloopy/actions/workflows/ci.yml/badge.svg)](https://github.com/tripbe/kloopy/actions/workflows/ci.yml)

## This project is WIP - POC for building a Ploopy Configurator, Firmware Flasher & exploring possible configs for Ploopy Trackballs. Pre-Beta Stage and relying on agentic coding.

Custom QMK firmware and **Kloopy**, a PyQt6 configurator for Ploopy trackballs: the A+,
the Nano 2 and the Adept (custom firmware + app; the app also works with stock VIA firmware).
Kloopy was first only made for KDE Plasma and also runs on GNOME and other Linux desktops, Windows and
macOS; KDE-only parts are hidden elsewhere.

## Download

**[Kloopy 0.5.0 (pre-release) →](https://github.com/tripbe/kloopy/releases/tag/v0.5.0)** Self-contained
apps (no Python needed) with the ready-made firmware inside:

| System | Download | First start |
|---|---|---|
| Windows 10/11 | [Kloopy-Setup-0.5.0.exe](https://github.com/tripbe/kloopy/releases/download/v0.5.0/Kloopy-Setup-0.5.0.exe) | unsigned: SmartScreen → "More info" → "Run anyway" |
| macOS 11+, Apple silicon (M1 and newer) | [Kloopy-0.5.0-macos-arm64.dmg](https://github.com/tripbe/kloopy/releases/download/v0.5.0/Kloopy-0.5.0-macos-arm64.dmg) | unsigned: right-click → Open the first time |
| macOS 11+, Intel | [Kloopy-0.5.0-macos-x86_64.dmg](https://github.com/tripbe/kloopy/releases/download/v0.5.0/Kloopy-0.5.0-macos-x86_64.dmg) | unsigned: right-click → Open the first time |
| Linux x86_64 (glibc 2.35+) | [Kloopy-0.5.0-x86_64.AppImage](https://github.com/tripbe/kloopy/releases/download/v0.5.0/Kloopy-0.5.0-x86_64.AppImage) | `chmod +x`, run; install the udev rule once (the app shows the command) |
| Firmware only | Standard: [A+](https://github.com/tripbe/kloopy/releases/download/v0.5.0/kloopy-aplus-standard.uf2) · [Nano 2](https://github.com/tripbe/kloopy/releases/download/v0.5.0/kloopy-nano2-standard.uf2) · [Adept](https://github.com/tripbe/kloopy/releases/download/v0.5.0/kloopy-adept-standard.uf2); more variants (gestures per layer, Nano 2 click / hold) on the release page | flash from Kloopy (Firmware page → Load a Firmware File…) |

Checksums: [SHA256SUMS](https://github.com/tripbe/kloopy/releases/download/v0.5.0/SHA256SUMS). What changed: [CHANGELOG.md](CHANGELOG.md). Older versions: [Releases page](https://github.com/tripbe/kloopy/releases). Newer, unreleased builds: the **Windows app**, **macOS app**
and **Linux app** runs under [Actions](https://github.com/tripbe/kloopy/actions) (GitHub login
needed). Or run from source, see [Setup](#setup).

![Kloopy main window](docs/screenshots/main-assign.png)

**[Tour with screenshots and credits →](docs/TOUR.md)**

> **Platform status (2026-12-19):**
> ✅ KDE Plasma: tested on A+, Nano 2 and Adept.
> ✅ Windows 11: tested on an A+, from stock firmware to flashing the custom firmware and
> assigning buttons in the app.
> ✅ macOS 11 Big Sur (Intel MacBook): tested with an Adept, assigning buttons and flashing
> the custom firmware from the app.
> ✅ Linux AppImage: runs on Manjaro and reads the A+ and Nano 2.
> 🧪 GNOME / other Linux desktops: should work, not yet tested.
> 🧪 Ploopy Classic, Thumb and Mouse (RP2040 versions): the firmware builds and the app
> supports them, but they have not been tested on a real device yet.
> Computers without the QMK build tools flash the ready-made firmware in
> `firmware/prebuilt/` from the app. **[Status, setup and test log per system →](docs/PLATFORMS.md)**

| Path | What |
|---|---|
| `firmware/common/` | Shared firmware core: settings over VIA custom channel `0x50` (protocol v2), DPI / sniper, drag scroll, rotation, acceleration, gestures, LEDs, bootloader jump |
| `firmware/aplus_kde/` | A+ keymap: magnetic scroll wheels, handedness, A+ keys |
| `firmware/nano2_kde/` | Nano 2 keymap: one button (hold = drag scroll, double-tap = lock; or, by recipe option, click + hold for mouse gestures), wiggle-to-toggle drag scroll |
| `firmware/adept_kde/` | Adept keymap: six buttons, stock base layer with the shared drag scroll key |
| `firmware/{classic,thumb,mouse}_kde/` | Experimental keymaps for the RP2040 Classic, Thumb and Mouse (stock base layer, optical wheel at full notches) |
| `firmware/targets.json` | Product catalogue: QMK keyboard, keymap folder, chip, bootloader, tested or experimental (read by the build scripts, CI and the app) |
| `firmware/prebuilt/` | Ready-made firmware variants (`firmware/variants.json`) for all three trackballs, for computers without QMK tools |
| `kloopy/` | Desktop configurator (see its README); OS differences in `platform_support.py` and `hid_device.py` |
| `packaging/windows/`, `packaging/macos/`, `packaging/linux/` | Windows installer (`build.ps1`), macOS app + disk image (`build.sh`, macOS 11+) and Linux AppImage (`build-appimage.sh`); `packaging/requirements/` pins their Python packages with hashes |
| `udev/70-ploopy.rules` | Lets the desktop user open the trackball's HID interface |
| `CHANGELOG.md` | What changed in each release |
| `docs/TOUR.md` | Screenshots of every part of the app, and credits |
| `docs/GESTURE_GUIDE.md` | The on-screen gesture guide: why, what it shows, how its background process works (with a short video) |
| `docs/PLATFORMS.md` | Linux / Windows / macOS support status, setup and test log |
| `docs/ARCHITECTURE.md` | How firmware, app and packaging fit together: layers, protocol, data flows, CI, security boundary |
| `docs/MULTI_AGENT_WORKFLOW.md` | How several coding agents work on this repo at once: one worktree each, handoffs via issues/PRs, roles, git hygiene |
| `docs/DECISIONS.md` | Design decisions: why plain Qt (not KDE Frameworks), hidapi, one repo, ready-made firmware |
| `docs/TODO.md` | Planned features not started yet |
| `docs/EXPERIMENTS.md` | Ideas that are not planned, kept for a later review |
| `.github/` | CI: tests on Linux, Windows and macOS; firmware builds; `build-recipe.yml` builds one recipe on request (firmware manager) |
| `presets/layers/kde-layer-aplus.json` | Example A+ profile with a KDE Plasma layer (import it in Kloopy → Profiles) |
| `presets/layers/windows-layer-aplus.json` | The same for Windows 11: layer 3 with Task View, virtual desktops, show desktop, search |
| `presets/layers/vim-layer-aplus.json` | A layer file: layer 4 for Vim / Neovim (Esc, save, undo/redo, search, wheels j/k and n/N); importing it changes only layer 4 |
| `presets/layers/gesture-layers-nano2.json` | Layers 0–4 for the Nano 2 with the experimental "gestures per layer" firmware: layer 0 picks Browsing, Desktops, Media or Windows by gesture, each of those has its own gestures and a gesture back to layer 0 |
| `presets/layers/gesture-layers-windows-aplus.json` | The same idea for the A+ on Windows 11 (layer file: layers 0 and 4–7, so layers 1–3 keep their buttons): layer 0 is a layer picker, one flick to any of the 7 other layers; Browsing, Desktops (Task View, new desktop), Media and Windows (snap, maximize, Snap Layouts, next monitor) have their own gestures |
| `presets/demo/` | Demo profiles for KDE Plasma, Linux (GNOME), Windows 11 and macOS, for the A+, Adept and Nano 2: an everyday profile (layers, gestures, tap/hold, macros) and a "gestures per layer" tech demo each; see its README |
| `presets/` | Macro and tap/hold presets Kloopy fetches from GitHub (browser, editing, desktop, media and meetings) |

## Requirements

**The app** needs Python 3 and PyQt6 (`pip install -r kloopy/requirements.txt`, or your
distribution's `python-pyqt6` package); on Windows and macOS also `hidapi` (installed by
the same command). That's all you need to change button maps, macros and settings, on
stock or custom firmware, and to flash the ready-made firmware.

**Building the firmware** needs a local QMK build environment:

| What | Why | Arch / Manjaro | Others |
|---|---|---|---|
| `qmk` CLI and its Python packages | QMK's make calls it to generate code | `sudo pacman -S qmk` (pulls in everything below) | `python3 -m pip install --user qmk` |
| ARM GCC: `arm-none-eabi-gcc`, `-binutils`, `-newlib` | compiles for the RP2040 | included with `qmk` | e.g. `gcc-arm-none-eabi` + `libnewlib-arm-none-eabi` on Debian/Ubuntu |
| `make`, `git` | the build | `base-devel`, `git` | `build-essential`, `git` |
| `udisks2` (`udisksctl`) | optional: mounts the RPI-RP2 drive if the desktop doesn't | usually installed | usually installed |

## Setup

```bash
# Ploopy's QMK fork, on the branch that has the A+, Nano 2 and Adept (git-ignored here).
# The default branch (master) does not have them.
git clone -b ploopyco/a+ --recurse-submodules https://github.com/ploopyco/qmk_firmware qmk_firmware

# drashna's QMK modules (pointer acceleration); the keymaps use them.
# Tested with commit ac529c8.
git clone https://github.com/drashna/qmk_modules qmk_firmware/modules/drashna

# Optional: Ploopy's factory firmware, for flash-firmware.sh --factory
git clone https://github.com/ploopyco/aplus-trackball aplus-trackball

# HID access
sudo install -m 644 udev/70-ploopy.rules /etc/udev/rules.d/
sudo udevadm control --reload && sudo udevadm trigger

# App dependencies
pip install -r kloopy/requirements.txt

# Optional: `kloopy` command in ~/.local/bin and a KDE menu entry
kloopy/install-desktop.sh
```

Windows and macOS: no udev rule and no QMK tree needed; see
[docs/PLATFORMS.md](docs/PLATFORMS.md#running-kloopy-on-windows-or-macos).

Start the app with `kloopy` (after `install-desktop.sh`) or `kloopy/bin/kloopy`.
Settings, profiles and backups live in `~/.config/kloopy/` (`%APPDATA%\kloopy` on
Windows, `~/Library/Application Support/kloopy` on macOS; an older
`~/.config/ploopy-aplus-config/` is moved there on first start).
`build-firmware.sh` checks for all of the above and says what is missing.

## Build and flash firmware

**Supported products** are listed in `firmware/targets.json` (the product catalogue):
A+, Nano 2 and Adept (tested), and the RP2040 Classic (rev1_007), Thumb (rev1_002) and
Mouse (rev1_003) (experimental: they build, but nobody has tested them on hardware yet).
The older ATmega32U4 models (Mini, Nano v1, early Classic/Thumb/Mouse) are not supported:
too little flash for the shared core, and they don't flash by UF2.

**Ready-built firmware:** every CI run builds the custom firmware for every product
with the default build options, plus Ploopy's stock firmware for the tested ones. Open a run under
[Actions](https://github.com/tripbe/kloopy/actions/workflows/ci.yml) and download the
`kloopy-firmware` artifact (needs a GitHub login). To build yourself, or with your own
build options:

```bash
kloopy/build-firmware.sh nano2           # links the keymap into qmk_firmware, builds the UF2
kloopy/flash-firmware.sh nano2           # waits for RPI-RP2, copies the UF2
kloopy/build-firmware.sh --stock nano2   # Ploopy's stock firmware (default keymap + VIA)
kloopy/flash-firmware.sh nano2 --stock   # back to stock
kloopy/flash-firmware.sh aplus --factory # A+: Ploopy's factory UF2 (needs aplus-trackball/)
```

The keymaps' source of truth is `firmware/`; the `kde_custom` keymap folders under `qmk_firmware/` are symlinks.

### Build & Flash from the app

The configurator's **Build & Flash Firmware…** button (Firmware page, in expert mode) does the whole
round trip: build-time options → QMK build → reboot into the bootloader (or tells you how,
on stock firmware) → mount RPI-RP2 via udisks if KDE didn't → copy → wait for the trackball
→ verify. Build-time options (hi-res scrolling, Live Matrix Test support, on-screen gesture
guide support, the experimental gestures per layer, layer count, double-tap window, wiggle
sensitivity, NKRO, debug console; on the Nano 2 also the button mode) are written to
`firmware/<keymap>/build_opts.{h,mk,json}` (git-ignored); everything else is set live.

The window goes in three steps: choose the firmware, check it, flash it. Besides your own build it
takes ready-made firmware (`firmware/prebuilt/`), an earlier build, or any other `.uf2` file; those
need no QMK tools. **Load a Firmware File…** on the Firmware page (in both modes) goes straight to
the file.

### Firmware manager

The same window is also the firmware manager:

- **Recipes:** a recipe is the product, the firmware (Kloopy's, or **Ploopy stock** to go
  back) and the build options. Save, delete, import and export them; they live in the
  settings folder under `recipes/`. A Kloopy build carries the recipe's fingerprint, and
  the trackball reports it, so the dialog shows which recipe it runs.
- **Build with:** *QMK on this computer* (the tools above), *QMK container* (Docker or
  Podman with QMK's official `qmk_cli` image; no QMK install, works on Windows and macOS;
  the QMK checkout is kept in the user's cache folder, about 1.4 GB), or *GitHub Actions*
  (the `build-recipe.yml` workflow in your GitHub copy of this repo builds it and Kloopy
  downloads the result; needs the GitHub CLI `gh`, logged in, and the workflow on the
  default branch). It builds in the repo your checkout's `origin` points to, so you need
  write access there: fork this repo (`gh repo fork tripbe/kloopy --clone`), enable
  workflows in your fork's Actions tab (GitHub turns them off in new forks), and start
  Kloopy from your fork.
- **Firmware Library…:** every build is kept (the newest 10 per product, plus the one
  flashed last) with its recipe, date, build method and git commit. Flash any of them
  again to go back.

**Button map and flashing:** VIA resets the button map and macros whenever the new
firmware was built on a different day than the one on the trackball. Trackball settings
(wheels, DPI, gestures, LEDs, …) are kept. The app saves the button map and macros before
flashing and puts them back afterwards; `flash-firmware.sh` saves a backup and prints the
`--import-json` command to restore it.
Set `QMK_DIR` to build against a QMK tree elsewhere.

## Live control from desktop shortcuts

With the custom firmware (v2) Kloopy can switch drag scroll and sniper live, which is
handy for a Nano 2 without a button. Bind a command to a keyboard shortcut: on KDE in
System Settings → Keyboard → Shortcuts → Add New → Command; on GNOME in Settings →
Keyboard → Custom Shortcuts; on Windows with a shortcut file's "Shortcut key" or a tool
such as AutoHotkey (run `python …\kloopy\bin\kloopy …`). For example:

```bash
kloopy --device nano2 --drag-scroll toggle
kloopy --sniper toggle          # first trackball with custom firmware
kloopy --layer 0                # stuck in a layer? back to layer 0, drag scroll and sniper off
```

`on` / `off` work too. Without `--device` the first connected trackball running the
custom firmware is used.

## Bootloader jump and security

Kloopy can switch a trackball with its custom firmware into flashing mode, but the firmware
waits for you to **hold any trackball button for 2 seconds** (ball still) before it restarts.
That way no program on the computer can replace the firmware on its own. Build & Flash
option "Bootloader jump from the app" (on by default) turns the jump off entirely; flashing
then always means holding a button while plugging the trackball in. Bootloader keys in the
button map are ignored. Details: [DECISIONS.md](docs/DECISIONS.md) #9.

## Troubleshooting

**Windows: the trackball doesn't come back after flashing**
Windows sets the trackball up again after a flash, which can take a minute when the new
firmware has different USB interfaces. Kloopy waits up to 90 s, then asks you to replug
it and click "I've Replugged It — Check Again"; the firmware check and the button-map
restore still run. Windows may also show "device removed" at the end of the copy or later
offer to "scan and fix" the RPI-RP2 drive: both are harmless, dismiss them.

**macOS 11: the app doesn't start**
Qt officially supports macOS 11 only up to 6.7:
`python -m pip install "PyQt6<6.8" "PyQt6-Qt6<6.8"`.

**"Permission denied opening /dev/hidraw…"** (Linux)
The udev rule is missing or the trackball was plugged in before it was installed. Install
`udev/70-ploopy.rules` (see Setup), then unplug and replug the trackball. Right after a
flash the message can appear briefly while udev catches up; Kloopy retries on its own.

**Build fails before compiling**
`build-firmware.sh` names the missing tool, branch, submodule or module and prints the
command that fixes it (see Requirements). A message about `keyboards/ploopyco/...` means
the QMK tree is not on Ploopy's `ploopyco/a+` branch.

**No RPI-RP2 drive appears when flashing**
Trackballs running the custom firmware reboot into the bootloader from Kloopy. On stock
firmware, or if that fails, do it by hand:

| Model | Bootloader |
|---|---|
| A+ | Unplug, hold Button #1 (lower-left, not a wheel), plug back in |
| Nano 2 | Unplug, hold its button (or bridge the two gold BOOT pads), plug back in |
| Adept | Unplug, hold the bottom-left button (left click), plug back in |

On Linux, if the drive shows up in Dolphin but is not mounted, click it, or let Kloopy
mount it (needs `udisksctl`). Windows and macOS mount it by themselves (a drive letter,
or `/Volumes/RPI-RP2`). If a bootloader drive is *already* mounted when you start, Kloopy and
`flash-firmware.sh` ask first: it may belong to another device, and firmware for the wrong
board can damage it.

**Button map or macros look reset after flashing**
VIA resets them when the new firmware was built on a different day, and the custom
firmware resets them when the number of layers changed. Kloopy puts them back if
"Restore my current button map and macros" is ticked. Otherwise import the backup that
was saved just before the flash, from the `backups` folder in Kloopy's settings folder
(`~/.config/kloopy/`, `%APPDATA%\kloopy` or `~/Library/Application Support/kloopy`;
Profiles → Import
Layout JSON, or `kloopy --import-json <file>`).

**The button test, or button presses in the log, show nothing**
The firmware was built without "Live Matrix Test support". Turn it on in Build & Flash and
reflash. Stock VIA firmware never reports buttons.

**Wiggle doesn't toggle drag scroll**
Shake the ball quickly (about 3 back-and-forths), then stop. To make it easier, lower
"Wiggle: shakes needed" or "Wiggle: minimum swing" in Build & Flash. Tick "Watch
trackball" in the log to see when drag scroll switches.

## Continuous integration

`.github/workflows/ci.yml` runs the tests on Linux, Windows and an Intel Mac, and builds
the three firmwares in QMK's `qmk_cli` container. `.github/scripts/fetch-qmk.sh` fetches
the exact Ploopy QMK and drashna module commits the firmware is tested against; it also
sets up a local QMK tree: `.github/scripts/fetch-qmk.sh qmk_firmware`. Bump the commits
there when moving to a newer QMK.

## Tests

```bash
cd kloopy && QT_QPA_PLATFORM=offscreen python -m unittest discover -s tests
```

## License

Kloopy's own code is GPL-2.0-or-later (see `LICENSE`), the same as most of QMK. The
distributed firmware files and apps contain GPL-3.0 parts (ChibiOS/RT in the firmware, PyQt6
in the apps), so each of them as a whole is distributed under GPL-3.0; the source is this
repository. The drag-scroll straightening and task-switch code in `firmware/common/` is
adapted from [plodah/qmk_modules](https://github.com/plodah/qmk_modules) and keeps plodah's
GPL-2.0 terms. All components and their licenses are listed in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md); full credits are in
[docs/TOUR.md](docs/TOUR.md#credits).

Kloopy is an independent project and is not affiliated with or endorsed by Ploopy
Corporation. "Ploopy" is used only to name the hardware it supports.

