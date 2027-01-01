# Ready-made firmware

Kloopy's custom firmware for the three trackballs, one folder per variant
(`firmware/variants.json`: `standard` has the default build options, the others change one or
more; `all-features` also has the bigger settings memory and is experimental, `midi` is that plus MIDI controls). The apps (Windows installer, macOS app, Linux AppImage) carry these files, so they can
flash without build tools. The same file works whatever computer flashes it: the firmware
runs on the trackball. Each variant is a firmware recipe, so the trackball reports which one
it runs.

| File (in each variant folder) | Trackball |
|---|---|
| `kloopy-aplus-<variant>.uf2` | A+ |
| `kloopy-nano2-<variant>.uf2` | Nano 2 |
| `kloopy-adept-<variant>.uf2` | Adept |

Refresh: download the `kloopy-firmware-variants` artifact of the CI run for the commit,
replace the variant folders, `SHA256SUMS` and `SOURCE` (which source it was built from) with it, and update the "Built by" sentence.
`python -m kloopy.firmware_variants check firmware/prebuilt` (from `kloopy/`) checks the
checksums and that every file carries its variant's fingerprint.

Built by CI run 53204391440 for commit b67e6c3 of `main` (2027-01-01), in the pinned QMK
container (`ghcr.io/qmk/qmk_cli@sha256:b7d7fa8f…`, QMK and drashna modules as pinned in
`.github/scripts/fetch-qmk.sh`). Includes tap/hold slots, the memory report, the bootloader
guard (flashing from Kloopy asks you to hold a trackball button for 2 s), gesture events for
the on-screen guide, the recipe marker, gestures that follow the latest movement, the
build date and time, gestures without holding a button, layer up / down keys, zoom with the ball, Drag Scroll, Drag Action and Zoom on / off, long flicks (`all-features` and `midi`), MIDI controls (`midi`), a separate vertical speed, steadier acceleration, messages for buttons, any button ending "Gestures on / off", and on the A+ the LED ring settings: fade and pulse, an effect for each layer, colours for
Sniper, Caps Lock and the ball's directions, and dimming when unused.

**Settings memory:** `all-features` and `midi` take 224 bytes from the macros for more settings and move the button
map and macros. They start empty after flashing, in both directions; Kloopy backs them up and restores them,
other flashing tools don't. Going back to another variant loses the extra settings (a saved profile keeps them).

Flash with Kloopy: Firmware page → **Add File…**, pick the file for your trackball, then **Flash…**. Kloopy backs up the button map and
macros, guides you into the bootloader (on stock firmware: hold the bootloader button
while plugging the trackball in) and restores them afterwards.

These files are a snapshot for testing on machines without build tools. To build with
your own options, build on the Firmware page (expert mode) on a computer with the QMK tools (see the main
README), or download the `kloopy-firmware` artifact of a newer CI run.

`SHA256SUMS` lists the checksum of each file, with its variant folder
(`standard/kloopy-aplus-standard.uf2`). Kloopy refuses to flash a ready-made file that doesn't match it;
refresh it together with the files (`sha256sum */*.uf2 > SHA256SUMS`).

License: each firmware file as a whole is distributed under GPL-3.0 (it contains ChibiOS/RT);
see `THIRD_PARTY_NOTICES.md` in the repository root.
