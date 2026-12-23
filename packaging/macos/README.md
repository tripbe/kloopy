# Kloopy for macOS: app and disk image

`build.sh` turns a Kloopy checkout into **Kloopy.app** and a disk image
`Kloopy-<version>-macos-<arch>.dmg`. The app runs on **macOS 11 Big Sur and newer**: the
script installs Qt below 6.8 (the last Qt that supports Big Sur) and checks every binary in
the bundle against that minimum.

## Build on your Mac

Needs Python 3.10 or newer, ideally 3.12 from python.org (supports macOS 10.13+), and the
Xcode command-line tools for `git` (macOS offers them on first use).

```bash
git clone https://github.com/tripbe/kloopy
cd kloopy
packaging/macos/build.sh            # options: --python <path>, --skip-tests, --no-dmg
```

No admin rights for python.org's installer? [uv](https://docs.astral.sh/uv/) puts a Python
into your home folder: `curl -LsSf https://astral.sh/uv/install.sh | sh`, then
`~/.local/bin/uv python install 3.12` and
`packaging/macos/build.sh --python "$(~/.local/bin/uv python find 3.12)"` (tested on an M1
with macOS 26: the binary check passes for macOS 11). Apple's own `python3` (3.9) is too old.

It takes a few minutes the first time, since it creates its own environment in
`packaging/macos/build/venv`. Output:

- `packaging/macos/build/dist/Kloopy.app`
- `packaging/macos/build/Kloopy-<version>-macos-x86_64.dmg` (`arm64` on Apple silicon)

Open the disk image and drag Kloopy to Applications. The build is for the Mac it's made on.
An Intel build also runs on Apple silicon through Rosetta, but Apple is phasing Rosetta out
after macOS 27, so Apple silicon Macs should use the arm64 build.

## Download instead

Every push to `main` builds both disk images on GitHub (workflow **macOS app**): download
`kloopy-macos-dmg` (Intel) or `kloopy-macos-arm64-dmg` (Apple silicon) from the run's page.

## First start: the app isn't signed

The app has no Apple Developer signature, so macOS blocks a **downloaded** copy at first
("can't be opened" or "unidentified developer"). Either:

- In Finder, right-click (Ctrl-click) Kloopy → **Open** → **Open**. Once is enough.
- Or in Terminal: `xattr -dr com.apple.quarantine /Applications/Kloopy.app`

A copy you built yourself isn't affected.

## Permissions

If Kloopy finds no trackball, allow it under System Preferences → Security & Privacy →
Privacy → **Input Monitoring** and start it again. macOS asks once per app, so the installed
Kloopy.app needs this even if Terminal already had it.

## What the app can do

The same as the Windows app:
- configure the trackball
- flash the bundled ready-made firmware (A+, Nano 2, Adept) or any `.uf2` file
- build custom firmware with GitHub Actions (needs the GitHub CLI `gh`, e.g. from Homebrew)

Local and container builds need a source checkout. Built and downloaded firmware goes to
`~/Library/Caches/kloopy/firmware`, and settings stay in
`~/Library/Application Support/kloopy`.

The command line is inside the app:

```bash
/Applications/Kloopy.app/Contents/MacOS/Kloopy --check
```
