# Platform support

Kloopy started as a KDE Plasma app on Linux. The `cross-platform` branch (merged into
`main` on 2026-12-18) made it work on other desktops and on Windows and macOS. The firmware is the same everywhere: it runs on the
trackball, so one `.uf2` file per trackball works whatever computer flashes it.

Status as of 2027-01-02 (on `main`, Kloopy 0.9.6), from the test log below. "Round" is its number there. Not every version was tried
by hand everywhere: on an Intel Mac the last one was 0.3.2 (round 13).

| | Linux, KDE Plasma | Linux, GNOME / other | Windows 11 | macOS, Intel | macOS, Apple silicon |
|---|---|---|---|---|---|
| Unit tests (CI) | ✅ | ✅ | ✅ | ✅ Intel (`macos-15-intel`) | ✅ (`macos-15`, in the macOS app build) |
| Tested on real hardware | ✅ A+, Nano 2, Adept | ⬜ not yet | ✅ A+, Nano 2, Adept | ✅ Adept and A+ (Big Sur): buttons, flashing, matrix; rounds 9, 11 and 13 | ✅ A+ (MacBook Air M1, macOS 26.7): buttons, flashing, gesture guide; rounds 14, 16, 22 and 31 |
| Find and read the trackball | ✅ `/dev/hidraw` | ✅ `/dev/hidraw` | ✅ hidapi | ✅ hidapi (Adept and A+ on Big Sur) | ✅ hidapi (A+) |
| Button map, macros, profiles, settings | ✅ | ✅ (untested) | ✅ | ✅ button map (Adept, A+) | ✅ button map, macros restored after a flash, profile import (A+) |
| Live Matrix Test, log, live watch | ✅ | ✅ (untested) | ✅ | ✅ (Adept) | ⬜ not tested yet |
| Build firmware | ✅ | ✅ | ✅ in a container, with Docker Desktop ([BUILD_WINDOWS.md](BUILD_WINDOWS.md)) | ⬜ not tested: use ready-made firmware | ✅ with QMK's own installer ([BUILD_MACOS.md](BUILD_MACOS.md)); ⬜ in a container |
| Flash firmware from the app | ✅ | ✅ (untested) | ✅ ready-made file, see notes | ✅ ready-made file with the 2 s hold; button map restored since the fixes of rounds 9 and 13 | ✅ ready-made file with the 2 s hold, button map and macros restored (A+) |
| KDE mouse settings on Pointer & Scrolling (KWin per-device settings) | ✅ | hidden | hidden | hidden | hidden |
| KDE layer Quick Setup, KDE shortcut presets (Assign → KDE Plasma) | ✅ | hidden | hidden | hidden | hidden |
| Settings folder | `~/.config/kloopy` | `~/.config/kloopy` | `%APPDATA%\kloopy` | `~/Library/Application Support/kloopy` | `~/Library/Application Support/kloopy` |
| Device access setup | udev rule | udev rule | none needed | none expected | none needed for reading and flashing |
| On-screen gesture guide (`kloopy --hud`) | ✅ layer-shell, pointer via KWin | ⬜ GNOME Wayland: no layer-shell, placement not guaranteed | ✅ always-on-top window, tested with an A+, a Nano 2 and an Adept | ✅ accessory app (no Dock icon), tested with an Adept | ✅ tested with an A+ |
| MIDI controls (firmware with MIDI) | ✅ A+: a wheel in LMMS and Qtractor | ⬜ not yet | ✅ Adept: the ball in REAPER | ⬜ not yet | ✅ A+: volume in REAPER |
| Installer / app bundle | `install-desktop.sh`, or the AppImage ([packaging/linux](../packaging/linux/README.md)) | same | ✅ `Kloopy-Setup.exe` ([packaging/windows](../packaging/windows/README.md)) | ✅ `Kloopy.app` + `.dmg` ([packaging/macos](../packaging/macos/README.md)), built and reads an Adept on Big Sur; the downloaded release app runs after right-click → Open | ✅ native `Kloopy.app` + `Kloopy-<version>-macos-arm64.dmg`, no Rosetta needed; since 0.4.0 |

## How it differs per system

Why it's built this way (Qt instead of KDE Frameworks, hidapi, one repo):
[DECISIONS.md](DECISIONS.md).

All differences live in two places, so the rest of the app is the same everywhere:

- `kloopy/kloopy/platform_support.py`: settings folder, desktop detection, finding the
  RPI-RP2 bootloader drive (`/run/media/…` on Linux, a removable drive letter on Windows,
  `/Volumes/…` on macOS), stopping a build, and OS-specific error hints.
- `kloopy/kloopy/hid_device.py`: two ways to talk to the trackball. Linux opens
  `/dev/hidraw*` directly (no dependencies); Windows and macOS use the
  [hidapi](https://pypi.org/project/hidapi/) package. `KLOOPY_HID_BACKEND=hidapi` forces
  hidapi on Linux too (it then uses hidapi's `hidraw` module, because its default libusb
  backend doesn't report the usage page).

## Running Kloopy on Windows or macOS

```bash
git clone https://github.com/tripbe/kloopy
cd kloopy
python -m pip install -r kloopy/requirements.txt   # PyQt6 and hidapi
python kloopy/bin/kloopy --check                   # read-only check of connected trackballs
python kloopy/bin/kloopy                           # the app
```

- Windows without Python: install `Kloopy-Setup-<version>.exe` (CI artifact
  `kloopy-windows-installer`, or build it with `packaging\windows\build.ps1`; see
  [packaging/windows](../packaging/windows/README.md)). The installed app flashes ready-made
  firmware and builds with GitHub Actions; local and container builds need a checkout.
- Python 3.12 or newer from python.org.
- macOS 11 (Big Sur): Qt officially supports it only up to 6.7. If the app doesn't start,
  `python -m pip install "PyQt6<6.8" "PyQt6-Qt6<6.8"`.

## Flashing without build tools

Flashing from the app asks you to confirm on the trackball (hold any button for 2 seconds);
firmware built with the "Bootloader jump" option off needs the manual steps instead.

Computers without the QMK tools or a container can't build firmware, but they can flash it. The first step of
Kloopy's firmware window offers:

- **Ready-made by Kloopy**: the file for the selected trackball in
  [`firmware/prebuilt/`](../firmware/prebuilt/README.md), built by CI with the default
  build options.
- **A firmware file (.uf2)**: any other one, e.g. the `kloopy-firmware` download of a newer CI
  run (GitHub → Actions → CI → a run → Artifacts; needs a GitHub login).

Kloopy checks the file (complete, for the RP2040, not for another Ploopy) and shows what it is before
writing. It backs up the button map and macros, gets the trackball into its bootloader
(by itself on custom firmware; on stock firmware it tells you which button to hold while
plugging in), copies the file, waits for the trackball to come back and restores the
button map and macros.

## Windows test log

Real-hardware tests on a Windows 11 laptop (Python 3.12, PyQt6 6.12, hidapi 0.16) with a
second A+ that came with stock firmware:

| Round | What | Result |
|---|---|---|
| 1 | Tests, `--check`, the app on stock firmware | ✅ after fixes: hidapi reads hung (`85d48d5`); device dropdown showed raw Windows paths (`72ad883`); stock-firmware tab ignored clicks and scrolling, KDE Mouse tab showed on Windows (`1d73f59`) |
| 2 | First flash from the app: stock → custom firmware with Flash Ready-Made Firmware | ✅ bootloader drive found on `D:`, firmware copied, A+ runs Custom KDE FW v2. Kloopy stopped waiting after 30 s while Windows set the device up again, so the check and the button-map restore didn't run; fixed in `8baaa44` (90 s wait on Windows, "I've Replugged It — Check Again") |
| 2b | Flashing and assigning buttons with `8baaa44` | ✅ reported working from the GUI; `--check` afterwards: Custom KDE FW v2, 8 layers (dialog log not captured) |
| 3 | Windows app: `build.ps1` → PyInstaller folder + Inno Setup installer, per-user silent install, start from the Start menu | ✅ `kloopy-cli.exe --check` reads the A+; the installed app connects (Custom FW), finds the bundled ready-made firmware and offers GitHub Actions as its build method (cloud build itself not run yet) |
| 4 | Mac (Intel, macOS 11 Big Sur): Kloopy from source (`pip install`, `python kloopy/bin/kloopy`) | ✅ reported working by the user on 2026-12-19 (details not captured) |
| 5 | Mac (MacBook 2014, macOS 11.7.11, 4 GB, Python 3.14 from python.org): `packaging/macos/build.sh` over SSH | ✅ tests pass; app + 37 MB disk image built in 2 min; 79 binaries, newest minimum macOS 11.0; the bundled `Kloopy --check` reads an Adept on stock VIA firmware (8 layers, button map) without asking for Input Monitoring. Window not checked yet |
| 7 | Mac (MacBook 2014, Big Sur) with an Adept: assigning buttons and flashing from the app | ✅ reported working by the user on 2026-12-19 (log not captured) |
| 6 | Linux AppImage (`packaging/linux/build-appimage.sh`, built on Manjaro, glibc 2.44) | ✅ 73 MB AppImage; `--check` reads the A+ and the Nano 2 (Custom FW v2); bundles the ready-made firmware, SHA256SUMS and the udev rule. The downloadable build comes from CI on Ubuntu 22.04 (glibc 2.35+) |
| 9 | Mac (MacBook 2014, Big Sur, app 0.2.0) with an Adept: flashing from the app, Live Matrix Test; checked over SSH from `kloopy.log` and a read-only probe | ✅ three flashes; at 10:34 the app asked for the 2 s hold on the trackball, flashed the ready-made firmware to `/Volumes/RPI-RP2`, and the Adept came back with Custom FW v2 (matrix test on, 8 layers). The matrix reads correctly (6 buttons, also through a second connection). ✖ After every flash "Reconnecting after the flash failed", so the button map and macros weren't restored: hidapi opens devices exclusively on macOS, and the main window had already reconnected. Fixed in `6d0e4ec` (exclusive mode off); tested on the Mac with two connections at once. Not in a release yet |
| 8 | Windows 11 laptop A+, main after v0.2.0: Build & Flash with the bootloader guard, then the new UI (layer tabs, wheel "Assign to: Turn", All layers table, Watch trackball log) | ✅ flash asked to hold a trackball button for 2 s, the A+ came back with Custom FW v2 and the button map was restored; per-layer wheel turns (L2: Zoom on the right wheel, Volume on the left) and button presses show in the log. Screenshot below |
| 10 | Windows 11 laptop A+, branch `gesture-hud` (2026-12-20): A+ firmware built with GitHub Actions from the branch (gesture events on), flashed from Kloopy; `kloopy --hud`; a second program polling the trackball next to `--check` | ✅ button map kept on all 8 layers; the gesture guide ring appears at the pointer on both monitors (125 % laptop, 100 % external), focus stays in the app, clicks go through (exstyle and focus checked, now a Windows-only test); with the reply matching (`363dacf`) `--check` reads Custom FW 5/5 next to the poller, before it "Stock VIA Firmware" 5/5 |
| 11 | Mac (MacBook 2014, macOS 11.7 Intel, Qt 6.7.1, app from `packaging/macos/build.sh`) with an Adept, branch `gesture-hud` (2026-12-20): firmware with gesture events flashed through the bootloader guard (2 s hold), button map restored; `Kloopy --hud` | ✅ a logger saw 16/16 gestures complete, lease renewed every 4 s; the guide is an accessory app (`lsappinfo`: UIElement, no Dock icon) and Terminal keeps the keyboard focus. Fixed on the way: macOS hid the ring while the guide was inactive (`WA_MacAlwaysShowToolWindow`), and App Nap slowed its timers (an NSProcessInfo activity). Not tested yet: Retina or a second screen, start at login (LaunchAgent) |
| 12 | Windows 11 laptop A+, variant "Gestures per layer (experimental)" (cloud build from `gesture-hud` `6039d39`, fingerprint `0x386007F9`), flashed from Kloopy with the 2 s hold (2026-12-20) | ✅ the A+ reports the variant, gesture events and gesture cells; button map 8 layers × 16 columns, layer 0's cells the defaults, the rest transparent; Kloopy's restore across the width change brought back every layer's buttons exactly; the gesture guide sees it. Not tried yet: a layer picker on the device |
| 13 | Mac (MacBook 2014, macOS 11.7 Intel) with an A+, v0.3.2 from source and the 0.3.2 DMG, issue #20 (2026-12-21/22): standard → Gestures per layer → Gestures per layer, Flash Ready-Made with the 2 s hold | ✅ every flash: the A+ back within 0.5 s and queried (custom firmware v2); the reported "could not be queried: HID write failed" did not occur. ❌ then fixed (#21): the main window reconnected to the old `DevSrvsID` path (macOS gives a new one each time), so the button-map restore never ran; with the fix the flash ends with "✔ Done" |
| 14 | Mac (MacBook Air M1, macOS 26.7 Apple silicon) with an A+ (Gestures per layer firmware), native arm64 build from the `macos-arm64` branch built on the Mac with uv's Python 3.12 (2026-12-23) | ✅ 347 tests pass; 81 binaries checked, newest minimum macOS 11.0; `Kloopy.app --check` reads the A+ natively (VIA v13, 8 layers, custom firmware v2, all 16 columns incl. the gesture cells). No "HID write failed" (issue #20) on macOS 26 either. The arm64 DMG from GitHub (the one in the 0.4.0 release) reads the A+ too. Flash Ready-Made Firmware with "Gestures per layer (experimental)" worked on the A+, connected through a USB hub: 2 s hold, back within about a second, button map restored, "✔ Done". Importing five layers from `macos-aplus-per-layer.json` and the on-screen gesture guide work ([#20](https://github.com/tripbe/kloopy/issues/20)) |
| 15 | Windows 11 PC with an Adept and later two, branch `work-0.6` (2026-12-27): app built there from several commits up to `d6b993b` | ✅ copying one Adept to the other, and Undo, with the source unchanged; refused when they run different firmware; an Adept flashed to "All features (experimental)", its gestures moved along; ten times two guides started together: one stays; a second Kloopy start brings the first window to the front; 1121 tests pass (21 skipped) and the installer builds with `d6b993b`. The installer of `bdc2ee8` didn't compile (a comment in the wrong section, fixed in `d6b993b`). With `951cb24`, Setup over 0.5.0 with Kloopy and the guide running: both closed by themselves, settings, start at sign-in and desktop icon kept; the guide comes back after an update from 0.6.0, not from 0.5.0. A Nano 2 flashed after a cancelled first attempt and replugging; a full export before and after is the same. Uninstalling with both running asks to quit them first, removes the program, shortcuts and start at sign-in, and keeps `%APPDATA%\kloopy`; a fresh install afterwards works. ⬜ Setup's own dialogs (all runs were silent), installing for all users, signing out with Kloopy open |
| 16 | Mac (MacBook Air M1, macOS 26.7), branch `work-0.6` (2026-12-27): built there from `05c45e7`, then the app from GitHub | ✅ 1078 tests pass; app and 34 MB disk image built; the bundled libusb loads. With an A+ and the disk image of `951cb24` from GitHub: buttons changed, gesture guide, firmware backup with the 2 s hold (read in 10 s, A+ back 2 s later). ⬜ flashing 0.6 firmware, copying between two |
| 17 | Linux (Manjaro, KDE Plasma) with two A+, branch `work-0.6` (2026-12-27) | ✅ firmware backup read twice and kept; copying between the two; names for both; "All features" of `d6b993b` flashed with the 2 s hold, A+ back after 1 s, button map kept; button test window. ⬜ more with both connected at the same time |
| 18 | Windows 11 PC with an Adept and a Nano 2, branch `work-0.7` (2026-12-28): app and installer built there from `6691133` | ✅ installed over 0.6.0 while Kloopy and the guide ran: settings and automatic starts kept, the guide came back by itself; connects to the Nano 2, `--check` reads both; drag and drop and the games reported working by the user (Marble Run / Meteors smooth, scrolling as before afterwards); Win+R opens a quoted Start menu `.lnk` path (put in directly, not typed by a trackball). Two tests failed only on Windows, both faults in the tests (`7cf8dc9`, `6093a16`). ❌ recording a macro and "Open a program…" reported not working (0.7.1). ⬜ speed test, training, macros with umlauts, tray icon, quitting |
| 19 | Mac (MacBook Air M1, macOS 26.7) with an A+, branch `work-0.7` (2026-12-28): built there from `6093a16`, as GitHub had no free Mac | ✅ 1517 tests pass (run module by module); 87 binaries checked, newest minimum macOS 11.0; 36 MB disk image; `Kloopy.app --check` reads the A+. ❌ Marble Run steers slowly, even on fast: Qt makes one notch of every scroll event on macOS, however far the ball went; the games now read the system's own amount (`mac_scroll.py`), confirmed by the user with `552289f`. ❌ "Open a program…" doesn't work (0.7.1). ⬜ everything else in the window |
| 20 | Windows 11 PC, branch `work-0.8.1` from source at `07aaa9a` (2026-12-30), with simulated trackballs | ✅ 1713 tests pass (25 skipped); Help → About with its links; Convert for Another System offers both keys for a Mod-Tap key, Undo takes it back. With the installed 0.8.0 and an Adept: "Copied" after a gesture and recording a macro with `( / @ #` and `ä ö ü ß` work. ❌ then fixed: converted to macOS and back, three of 45 shortcuts were different (Win+Down, Win+S, Win+Up). ⬜ switching again with the fix, Undo, flashing 0.8 firmware |
| 21 | Windows 11 PC, branch `work-0.8.9` from source at `2af080e` and `5e8f647` (2026-12-30), simulated trackballs | ✅ pages, wheel choices, German key signs; 17 Windows layout numbers match. Of 2036 tests 8, then 3 failed; two of the causes were real and are fixed (names cut in the gesture ring; a layer that didn't switch back), the others were the tests. At `b935058` all 2039 pass (27 skipped). ⬜ the new firmware settings with a trackball |
| 22 | Mac (MacBook Air M1, macOS 26.7), branch `work-0.8.9` from source at `5e8f647` (2026-12-30), simulated trackballs | ✅ all 132 test files pass after tests that expected Linux' key names were fixed; new pages, wheel choices with Cmd. Firmware for the A+, Nano 2 and Adept built with QMK's own installer, by script and by Kloopy's build code ([BUILD_MACOS.md](BUILD_MACOS.md)). An A+ was flashed in Kloopy with a file built there; button map and macros were restored. ❌ then fixed: "Layers for programs" and Esc did nothing there; with the app built from `0348719` the user reports that it works, with the A+. ⬜ the new firmware settings |
| 23 | Windows 11 PC, branch `work-0.8.9` from source (2026-12-30), Docker Desktop 4.103.0: Adept firmware with all features built from `2af080e` with "QMK container", through the app's own build code | ✅ first build 12 minutes, the next ones 3; 142848 bytes, the same as the container build on Linux; `.mk` files with CRLF or LF give the same firmware except for the build time; stopping ends the container. ❌ then explained in the app: building from a git worktree ("too many colons"). The user then did it in the window with an Adept: build in 3 minutes, Cancel, flash from the library with the 2 s hold; button map and macros restored. ❌ then fixed: in the installed 0.8.0, "Set Up Building…" opened terminal windows again and again. Checked in the built app, not installed: one check, no terminal window |
| 24 | Windows 11 PC, branch `windows-089` from source at `e3bf3bb` (2026-12-30), a simulated Adept, the guide started by `build_hud()` | ✅ 2080 tests pass (28 skipped). Layers for programs with real programs (Character Map, winver): switches, and goes back when another one comes to the front or it is closed. Esc: taken from Windows only while the ring is held open, free again after it closed and after the guide's process was ended. Both confirmed by the user with a real trackball (Kloopy connected to a Nano 2). Kloopy.exe built from `cf06206`: starts, watches the program in front, quits. ⬜ switching and Esc in the built app; a Store app; the new firmware settings with a trackball |
| 25 | Windows 11 PC, branch `windows-09` (from `work-0.9` at `b460786`, 2026-12-31), simulated trackballs | ✅ 2195 tests pass (36 skipped). Fixed on the way: the guide didn't start with "Layers for programs" on; helper programs are looked up on PATH only. Kloopy.exe, kloopy-cli.exe and the installer build with version 0.9.0.dev0; `--selftest` ends with 0 in both programs and now starts the whole guide. At `74bc44e` (2027-01-01) 2299 tests pass (37 skipped). Found by hand and fixed: a ring held open by its gesture layer kept the layer when the program was left, so the next switch to it showed no message. ✅ then by hand in Kloopy.exe with a Nano 2 and an Adept, reported by the user as good: Layers for programs with Chrome (Kloopy in front keeps the layer), a ring on each trackball, Esc and number keys in the ring, icons and own pictures on the Gestures page, small settings window, the tray's layer entries and Learn gestures. Kloopy.exe opened and closed ten times on the Gestures page without a crash. Installer run over 0.8.0, without its pages (silent): 0.9 starts from there with its gesture guide, the settings and the guide's start at login are kept |
| 26 | Linux, KDE Plasma on Wayland, branch `work-0.9` from source at `47f12e5` (2027-01-01), an A+ with its own build of 0.9 (option "Safe shortcuts in a terminal") | ✅ by hand: icons on the Gestures page, search and own pictures, small window, Esc and number keys in the ring, Layers for programs with the ignore list; in Konsole Copy leaves the program running and Cut only shows a message; slow gestures and drag scroll with the acceleration on; the 2 second hold for flashing mode at high DPI |
| 27 | Mac (MacBook Air M1), app built from `work-0.9` at `74bc44e` (2027-01-01) | ✅ 151 test files pass, the app starts and closes cleanly; by hand: icons on the Gestures page, search and own pictures, small window, Esc and number keys in the ring, closing with the Gestures page open |
| 28 | Windows 11 PC, Kloopy 0.9.0.dev0 as installed (built at `74bc44e`), an Adept and a Nano 2 flashed with the ready-made "All features" firmware from `main` (CI run 53155816102, 2027-01-01) | ✅ by hand: buttons and macros restored after the flash, pointer, drag scroll and gestures, vertical speed and averaging, a message for a button, any button ends "Gestures on / off" |
| 29 | Linux, KDE Plasma on Wayland, branch `work-0.9.5` from source (2027-01-01), an A+ with the MIDI firmware built there | ✅ by hand: a wheel turns a knob in LMMS ("Position") both ways to each end; before that, with a trial build, Qtractor ("Relative 2"), smooth pointer, scrolling, gestures, plugging in again and sleep. ⬜ a note, the MIDI ball |
| 30 | Windows 11 PC (26H2, build 26300), branch `work-0.9.5` at `42f3d6d` and `7b73dae` (2027-01-01), an Adept with the MIDI firmware built there in Docker | ✅ 2377 tests pass (38 skipped). The trackball is a MIDI device next to mouse and keyboard, no error on a PC that knew it without MIDI; rolling the ball sends the right direction; two programs at once both receive; back after plugging in again and a short sleep; REAPER tried by hand. ⬜ a note, longer sleep, back to firmware without MIDI |
| 31 | Mac (MacBook Air M1, macOS 26.7) with an A+, app built from `work-0.9.5` at `7b73dae` (2027-01-01) | ✅ all 154 test files pass (one that didn't wait long enough was fixed); flashed in Kloopy with the MIDI firmware; macOS lists it as a MIDI device and 99 steps turned by hand arrived, both directions right; in REAPER the volume, by hand. ⬜ a note |
| 32 | Mac (MacBook Air M1, macOS 26.7), branch `work-0.9.6` at `6ee4ac2` (2027-01-01), up to 568 programs, 500 of them made up with an icon each | ✅ 2382 tests pass. The icon window loads 19 icons on opening and never blocks longer than 0.07 s; in 0.9.5 it blocked for 26 s with 318 programs ([issue 45](https://github.com/tripbe/kloopy/issues/45)). ✅ Windows 11 (26300), from source at `9e0797e`, 89 programs: at most 0.08 s, in 0.9.5 11 s; 2382 tests pass. ⬜ by hand |

![Kloopy on Windows 11 with the A+: Custom Firmware tab, wheel turn on layer 2, All layers table and the trackball log](images/windows-11.png)

*Real-hardware screenshot (Windows 11, A+), unlike the offline-preview images in `screenshots/`; checked for personal data before adding.*

## Still to do

- Intel Mac: tested with an Adept (buttons, flashing with the 2 s hold, matrix) and an A+
  (flashing with the button-map restore, round 13). Still open: a Nano 2.
- Apple silicon Mac: tested with an A+ (reading, flashing with the button-map restore, profile
  import, gesture guide). Still open: macros, the Live Matrix Test, and an Adept or Nano 2.
- Shortcut presets for GNOME and macOS: the KDE Plasma category (desktops, windows,
  overview) is hidden there, and they have no category of their own yet. macOS also needs
  its own recommended gesture set (Spaces, Mission Control): the KDE set shows there today. Windows has
  Windows 11 names for its shortcuts and a Windows 11 gesture set (branch `gesture-hud`). Any
  shortcut can still be assigned via Keyboard Keys or the Shortcut… page.
- Building firmware with custom options on Windows/macOS: the firmware manager can now
  build in a QMK container (Docker Desktop / Podman) or with GitHub Actions. The
  QMK tools are also tested on Apple silicon ([BUILD_MACOS.md](BUILD_MACOS.md)). The
  container is tested on Linux and Windows ([BUILD_WINDOWS.md](BUILD_WINDOWS.md)), not yet on macOS, and the
  GitHub Actions method needs `build-recipe.yml` on
  the default branch (`main`, since 2026-12-18).
- Packaging: the macOS app (`packaging/macos/build.sh`, CI workflow "macOS app") is unsigned
  (right-click → Open on first start). The Windows installer exists but is unsigned
  (SmartScreen warns on first start), and its GitHub Actions build hasn't been run from the
  installed app yet.
- Stopping a running build is only tested on Linux.
- New in 0.7, only tested on Linux with simulated trackballs: the shortcuts a setup is converted to for Windows and
  macOS; macro text with German, UK and French keyboards; "Try It"; opening a program from the list (KDE, GNOME,
  Windows with a program on the PATH, one from App Paths and one with a shortcut path, macOS); two trackballs in the
  guide with settings of their own; the one tray icon (start and quit the guide while Kloopy is open, switch a
  profile from the guide's menu); Trackball Info with two trackballs connected (the second one is opened while the first
  stays open).
