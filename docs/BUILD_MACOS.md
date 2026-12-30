# Building the firmware on a Mac

You only need this to build firmware with your own options. To **flash** Kloopy's ready-made firmware, the installed app is
enough: choose it on the Firmware page, or open a `.uf2` file there.

Tested on 2026-12-30 on a MacBook Air with M1 and macOS 26, for the A+, the Nano 2 and the Adept. Not tested on Intel
Macs: Homebrew has no ready-made packages for them any more, so the installation can take very long there.

You need about 4 GB on the disk, an account that may administer the Mac, and about 10 minutes, mostly for downloads.

## 1. Homebrew

QMK's installer needs [Homebrew](https://brew.sh). In the Terminal:

```bash
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
```

It asks for your password (nothing shows while you type) and may install Apple's command line tools, which bring `git`,
`make` and `python3`. At the end it shows commands under "Next steps": run them, then close the Terminal and open it again.

## 2. QMK and the compiler

This is [QMK's own installer](https://docs.qmk.fm/newbs_getting_started). It took a bit over 2 minutes.

```bash
curl -fsSL https://install.qmk.fm | sh
```

It puts the `qmk` command and `uv` into `~/.local/bin`, and the compiler (1.8 GB) into
`~/Library/Application Support/qmk`. Kloopy finds both there; you don't have to change your `PATH`.

## 3. Kloopy and QMK's source

```bash
git clone https://github.com/tripbe/kloopy.git
cd kloopy
bash .github/scripts/fetch-qmk.sh qmk_firmware
```

The last command downloads Ploopy's version of QMK and drashna's modules, in the versions Kloopy is tested with (1.3 GB,
about a minute here; longer with a slow connection).

## 4. Build

**In Kloopy**, with all options to choose from. The installed app can't build on the Mac itself, so start Kloopy from the
folder you just downloaded:

```bash
~/.local/bin/uv venv --python 3.12 .venv
~/.local/bin/uv pip install --python .venv -r kloopy/requirements.txt
.venv/bin/python kloopy/bin/kloopy
```

Quit the installed Kloopy first. Then, in expert mode: Firmware page, **Build New…**, "Build your own, or Ploopy's
original firmware", and next to "Build with" *QMK on this computer*. Kloopy
saves your button map, macros and settings before it flashes. On macOS 11, see
[PLATFORMS.md](PLATFORMS.md) for the Qt version it needs.

**Or in the Terminal**, with the options chosen last in Kloopy, or the usual ones:

```bash
kloopy/build-firmware.sh adept    # or aplus, nano2
```

The file is in `kloopy/firmware/`, for example `kloopy-adept-own.uf2`. To flash it, use **Add File…** on
Kloopy's Firmware page, select it in the list and choose **Flash…**. A build takes 10 to 25 seconds on an M1.

## If something is missing

- **"Missing: qmk" or "Missing: arm-none-eabi-gcc":** step 2 didn't finish. Run it again and read its last lines.
- **"Please install 'brew' to continue":** the Terminal doesn't know Homebrew yet. Run its "Next steps", then open a new
  Terminal window.
- **"Could not determine the latest … release":** GitHub limits how often it may be asked. Wait an hour and try again.

## Updating and removing

- **Update:** `git pull` in the `kloopy` folder, then the `fetch-qmk.sh` command from step 3 again.
- **Remove:** delete the `kloopy` folder and `~/Library/Application Support/qmk`, and run `~/.local/bin/uv tool uninstall qmk`.

## Without installing QMK

- **On GitHub (GitHub Actions):** this also works in the installed app, but **you need your own copy (fork) of Kloopy on
  GitHub**. Only the maintainers can start builds in `tripbe/kloopy`. You also need a free GitHub account and the GitHub
  CLI (`brew install gh`, then `gh auth login`).
- **In a container** (Docker Desktop or Podman), from Kloopy's source: not tested on a Mac yet.

**Set Up Building…** in the firmware window shows the steps for each way, one at a time.
