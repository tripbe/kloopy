# Kloopy for Linux: AppImage

`build-appimage.sh` turns a Kloopy checkout into `Kloopy-<version>-x86_64.AppImage`: one file
that runs without installing Python or Qt. It contains the ready-made firmware
(`firmware/prebuilt/`, checked against `SHA256SUMS` before flashing) and the udev rule.

## Use it

```bash
chmod +x Kloopy-*-x86_64.AppImage
./Kloopy-*-x86_64.AppImage            # the app
./Kloopy-*-x86_64.AppImage --check    # read-only check of connected trackballs
```

Download it from a GitHub Actions run of the workflow **Linux app** (artifact
`kloopy-linux-appimage`). That build is made on Ubuntu 22.04 and runs on distributions with
glibc 2.35 or newer; an AppImage built on your own machine needs at least your glibc.

**Once per computer:** the trackball's HID interface needs the udev rule. If Kloopy reports
"Permission denied", it shows the command that installs the rule shipped inside the
AppImage (`sudo install -m 644 …/udev/70-ploopy.rules /etc/udev/rules.d/…`); then replug
the trackball. On some systems AppImages also need FUSE 2 (`libfuse2`); without it, run it
with `--appimage-extract-and-run`.

## What it can do

Like the Windows and macOS apps:
- configure the trackball
- flash the ready-made firmware or any `.uf2` file
- build custom firmware with GitHub Actions (needs the GitHub CLI `gh`)

Local and container builds need a source checkout. Firmware it builds or downloads goes to
`~/.cache/kloopy/firmware`; settings stay in `~/.config/kloopy`.

## Build it

```bash
packaging/linux/build-appimage.sh      # options: --python <path>, --skip-tests
```

The script installs hash-checked packages (`packaging/requirements/linux.txt`), runs the
tests, builds with PyInstaller and wraps the folder with appimagetool 1.9.1 and the AppImage
runtime 20251108, both downloaded once and checked against pinned SHA-256 sums.
Output: `packaging/linux/build/Kloopy-<version>-x86_64.AppImage`.
