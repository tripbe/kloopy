# Ready-made firmware

Kloopy's custom firmware for the three trackballs, one folder per variant
(`firmware/variants.json`: `standard` has the default build options, the others change one or
two). The apps (Windows installer, macOS app, Linux AppImage) carry these files, so they can
flash without build tools. The same file works whatever computer flashes it: the firmware
runs on the trackball. Each variant is a firmware recipe, so the trackball reports which one
it runs.

| File (in each variant folder) | Trackball |
|---|---|
| `ploopyco_aplus_rev2_001_kde_custom.uf2` | A+ |
| `ploopyco_nano_2_rev2_003_kde_custom.uf2` | Nano 2 |
| `ploopyco_madromys_rev1_001_kde_custom.uf2` | Adept |

Refresh: download the `kloopy-firmware-variants` artifact of the CI run for the commit,
replace the variant folders and `SHA256SUMS` with it, and update the "Built by" sentence.
`python -m kloopy.firmware_variants check firmware/prebuilt` (from `kloopy/`) checks the
checksums and that every file carries its variant's fingerprint.

Built by CI run 51385323353 for commit f526053 on main (2026-12-23), in the pinned QMK
container (`ghcr.io/qmk/qmk_cli@sha256:b7d7fa8f…`, QMK and drashna modules as pinned in
`.github/scripts/fetch-qmk.sh`). Includes tap/hold slots, the memory report, the bootloader
guard (flashing from Kloopy asks you to hold a trackball button for 2 s), gesture events for
the on-screen guide, the recipe marker, on the A+ the LED ring fade and pulse, and gestures that follow the latest movement.

Flash with Kloopy: Firmware page (expert mode) → **Build & Flash Firmware…** → **Flash a
Firmware File…**, pick the file for your trackball. Kloopy backs up the button map and
macros, guides you into the bootloader (on stock firmware: hold the bootloader button
while plugging the trackball in) and restores them afterwards.

These files are a snapshot for testing on machines without build tools. To build with
your own options, use Build & Flash on a computer with the QMK tools (see the main
README), or download the `kloopy-firmware` artifact of a newer CI run.

`SHA256SUMS` lists the checksum of each file, with its variant folder
(`standard/ploopyco_…uf2`). Kloopy refuses to flash a ready-made file that doesn't match it;
refresh it together with the files (`sha256sum */*.uf2 > SHA256SUMS`).

License: each firmware file as a whole is distributed under GPL-3.0 (it contains ChibiOS/RT);
see `THIRD_PARTY_NOTICES.md` in the repository root.
