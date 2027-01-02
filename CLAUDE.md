# Kloopy

Custom QMK firmware for Ploopy trackballs (A+, Nano 2, Adept; Classic, Thumb and Mouse
experimental) and Kloopy, the PyQt6 app that configures them over VIA raw HID (made for KDE
Plasma; also other Linux desktops, Windows and macOS). See README.md for setup and requirements.

## Layout

- `firmware/common/`: shared firmware core (`ploopy_kde.c/.h`), plus code adapted from
  plodah (`dragscroll_straighten`, `task_switch`) and drashna (`pk_gestures`), GPL-2.0: keep
  their headers.
- `firmware/{aplus_kde,nano2_kde,adept_kde}/`: per-device keymaps (device hooks
  `pk_device_*`, layers, config). `build-firmware.sh` symlinks each into the QMK tree as
  keymap `kde_custom`; edit them here, never under `qmk_firmware/`.
- `kloopy/kloopy/`: the app. `hid_device.py` (VIA + mock device), `custom_channel.py`
  (custom firmware protocol), `macros.py`, `picker.py` (Assign pane), `macro_editor.py`,
  `build_dialog.py` + `firmware_builder.py` (Build & Flash), `log_pane.py`,
  `main_window.py`, `pages.py` (page list, basic and expert mode), `basic_ui.py` (basic mode's parts), `overview_page.py` + `basic_words.py` (its first page, plain words), `tour.py` (the tour window), `hints.py`, `guard_rails.py` (asks before the only left click goes), `try_field.py`, `midi_monitor.py` + `midi_input.py` (what arrives over MIDI: ALSA, CoreMIDI, WinMM through ctypes), `more_pages.py` (no trackball, what a preview changes, columns), `hud.py` (on-screen gesture guide, `kloopy --hud`).
- `qmk_firmware/`, `aplus-trackball/`, `ploopy_viamenus/` are third-party clones,
  git-ignored. QMK must be Ploopy's fork on branch `ploopyco/a+` (master lacks these
  boards), with drashna/qmk_modules cloned into `qmk_firmware/modules/drashna`.

## Commands

```bash
cd kloopy && python tests/run_all.py                                          # all tests, 4 processes
cd kloopy && QT_QPA_PLATFORM=offscreen python -m unittest discover -s tests   # the same, one after another
for d in aplus nano2 adept; do kloopy/build-firmware.sh $d; done              # firmware
kloopy/bin/kloopy --offline --device nano2                                    # app, no hardware
kloopy/bin/kloopy --check                                                     # read-only, real devices
QT_QPA_PLATFORM=offscreen python3 docs/make_screenshots.py                    # docs images
```

A firmware change is done only when all three builds pass. CI
(`.github/workflows/ci.yml`) runs the tests on Linux, Windows and an Intel Mac and builds the
firmware from the QMK/drashna commits pinned in `.github/scripts/fetch-qmk.sh`. Platform
differences (settings folder, bootloader drive, process kill, HID backend) belong in
`platform_support.py` and `hid_device.py`, not scattered through the app. An app change needs the tests
to pass; GUI tests use `MockPloopyDevice`, which must keep matching the firmware protocol.

## Firmware manager

`firmware/targets.json` is the product catalogue (QMK keyboard, keymap folder, status);
build-firmware.sh, flash-firmware.sh, CI and `firmware_catalog.py` read it. Adding a
product: an entry there, a keymap folder under `firmware/` (copy the Adept's), a
`PK_DEVICE_*` id, a `DeviceModel` in `devices.py`, and the product in CI's firmware job.
Recipes, the firmware library and the build methods (local, container, GitHub Actions)
are in `firmware_manager.py` and `cloud_build.py`; `build-recipe.yml` must stay on the
default branch for the cloud method. Firmware file names come from one place: `file_prefix` in `targets.json` and
`FirmwareTarget.uf2_name` (scripts: `build-firmware.sh --print-name`; a test compares them).
Experimental products stay `"status":
"experimental"` until tested on hardware.

## Do not break

- **Settings stored on the trackballs** (EEPROM user datablock, `EECONFIG_USER_DATA_SIZE`
  288 in every keymap's config.h, 512 with `PK_OPT_MORE_SETTINGS`): bytes 0–191 `pk_config_t` (`ploopy_kde.h`), 192–287 the
  tap/hold slots (`pk_taphold.h`, own magic), 288–511 `pk_more_t` (`pk_more.h`, own magic, only with that option).
  `EECONFIG_USER_DATA_VERSION` stays 288, or QMK drops all settings. Never move either or shrink the block; growing
  it moves VIA's area, which VIA then resets like a firmware date change. In `pk_config_t`
  never reorder, resize or remove fields. Only append, keep the
  `_Static_assert` on the size, and give new fields a safe meaning for the zero bytes old
  firmware leaves behind (see `ext2_version` and `keymap_layers`). `PK_CONFIG_MAGIC`'s
  value must never change, or every trackball loses its settings.
- **Custom VIA channel protocol**: the `"PA+"` magic and protocol version in `VAL_INFO`
  (bytes 20–23 = recipe fingerprint, 0 = none; capability bits 0x40 tap/hold `VAL_TAPHOLD`,
  0x80 memory report `VAL_SYSINFO`; byte 24 second capabilities 0x80 valid / 0x01 bootloader
  jump / 0x02 needs the 2 s hold / 0x04 gesture events / 0x08 gestures per layer (wider
  button map) / 0x10 LED fade (`led_flags` bit 3) / 0x20 LED pulse
  (`led_pulse`, `VAL_LEDS_LAYERS` byte 28) / 0x40 layer switch (`RT_TARGET_LAYER`), byte 25 its state, see `pk_bootguard.h` and DECISIONS 9–11;
  byte 26 third capabilities 0x80 valid / 0x01 `VAL_LEDS_EXT` / 0x08 ball keys / 0x10 `VAL_MORE` / 0x20 layer up/down keys and the gesture rest
  (`gesture_flags` bits 3–7: seconds, 0 = 3, 31 = never) / 0x40 ball modes (with 0x10 and gestures per layer also
  long flicks `VAL_LONG`), bytes 27–29 build date in BCD, 30–31 build time (hour | 0x80, minute)),
  byte 18 bit 0x80 = `VAL_TERMINAL` (0x73); `VAL_INFO` is full, so newer ones are in `VAL_CAPS` (0x02; older firmware
  rejects it): byte 3 bit 0x01 = MIDI controls `VAL_MIDI` (0x53, `pk_midi.h`, keys 0x7E63–0x7E82), 0x02 = the ball turns one of them (keys 0x7E83–0x7EA3, `PK_EVT_BALL_MODE` bytes 6–8), 0x04 = the wheels turn others meanwhile (`VAL_MIDI` block 4, stored in a knob's unused bits),
  value ids and byte offsets are shared by firmware and `custom_channel.py`; change both
  sides together and keep the app working with protocol v1 firmware.
- **VIA resets the button map and macros** when the firmware's build *date* changes; the
  firmware also resets them when the layer count changes. Anything that flashes must back
  up the button map and macros first and offer to restore them.
- **Bootloader guard**: never let the app or the keymap reboot into the bootloader without the
  on-device hold (`pk_bootguard.c`); `QK_BOOT` & co. from the keymap stay ignored.
- **Flashing safety**: never copy a UF2 to an RPI-RP2 drive that may belong to another
  board without asking; only report success after the trackball left and came back.
- **Old user data still loads**: profiles with schema `ploopy-aplus-profile-v1` /
  key `aplus_custom`, and the settings folder `~/.config/ploopy-aplus-config` (moved to
  `~/.config/kloopy` on first start).
- Build options live in git-ignored `firmware/*/build_opts.{h,mk,json}`, written by the
  Build & Flash dialog; `build-firmware.sh` rebuilds from scratch when they change.

## Platforms

An overview of how the parts fit together is in `docs/ARCHITECTURE.md`; keep it in step when
modules, the protocol or the packaging change. Design decisions (plain Qt/PyQt6, no KDE Frameworks; hidapi; one repo) are recorded in
`docs/DECISIONS.md`; add an entry there for decisions of that kind. Agreed but
unstarted features are listed in `docs/TODO.md`; ideas that are not going in for now, with what we
found out about them, in `docs/EXPERIMENTS.md`.

Support for GNOME/other desktops, Windows and macOS (merged from the `cross-platform`
branch on 2026-12-18): keep `docs/PLATFORMS.md` (status table, test log, to-do) up to date when that changes.
The installed apps (`packaging/windows/`, `packaging/macos/`, `packaging/linux/` AppImage, PyInstaller) find their bundled files through `kloopy/resources.py`; the macOS app must keep running on macOS 11, so `packaging/macos/build.sh` pins Qt below 6.8 and checks every binary.
`firmware/prebuilt/<variant>/*.uf2` are CI builds of the variants in `firmware/variants.json`
(artifact `kloopy-firmware-variants`, checked by `python -m kloopy.firmware_variants check`);
refresh them (and the "Built by" line in its README, and the one `SHA256SUMS` above the
variant folders) when the firmware changes. Python packages for
CI and the app builds are pinned with hashes in `packaging/requirements/` (edit `pins.json`, run
`lock.py`); GitHub Actions are pinned to commit SHAs and the QMK image to a digest.

## Conventions

- Before writing to a real trackball (keymap, macros, settings, flashing), ask the user;
  reading (`--check`, telemetry) is fine.
- Screenshots come from the offline preview (`docs/make_screenshots.py`), so they never
  show personal data or real paths. Exception: `docs/images/` holds a few real-hardware
  screenshots for the test logs in `docs/PLATFORMS.md`, each checked for personal data first.
- Commits in this repo use the GitHub address `6697512+tripbe@users.noreply.github.com`
  (set in the repo's git config). Public repo: github.com/tripbe/kloopy. Ask before pushing.

## Releases

Every release gets a `CHANGELOG.md` entry (newest first: version, date, what changed in plain
words, "(firmware)" where the trackball needs a flash) in the version PR, before the release is
published; the GitHub release notes go into more detail. When the firmware changed, refresh
`firmware/prebuilt/` from the main run's `kloopy-firmware-variants` artifact first.
