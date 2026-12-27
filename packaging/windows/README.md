# Kloopy for Windows: app and installer

`build.ps1` turns a Kloopy checkout into a Windows app that needs no Python:

- `build\dist\Kloopy\`: `Kloopy.exe` (the window) and `kloopy-cli.exe` (the command line:
  `--check`, `--drag-scroll toggle` for shortcuts, `--export-json`, …), about 90 MB.
- `build\installer\Kloopy-Setup-<version>.exe`: installer, about 25 MB. Installs for the
  current user without admin rights (or for all users), with a Start-menu entry, an
  optional desktop icon and an optional "start in the tray when I sign in".

## Build

On Windows 10/11 (x64), from the repo root:

```powershell
powershell -ExecutionPolicy Bypass -File packaging\windows\build.ps1 -InstallTools
```

`-InstallTools` installs Python 3.12 and Inno Setup 6 with winget if they are missing
(only needed once). The script then makes its own virtual environment in `build\venv`,
runs the tests, renders the icon, runs PyInstaller, checks the result
(`kloopy-cli.exe --help`, bundled firmware present) and builds the installer.
Options: `-SkipTests`, `-SkipInstaller`, `-Python <path>`.

CI builds the same on every push to `main` (`.github/workflows/windows-app.yml`); the
installer is the run's `kloopy-windows-installer` artifact.

## What the installed app can do

Everything the app does from source, except building firmware locally: the bundle has no
QMK tree and no build scripts. Build & Flash offers:

- **Flash Ready-Made Firmware**: the files from `firmware/prebuilt/`, bundled read-only.
- **Choose File…**: any other `.uf2`.
- **Build with GitHub Actions**: needs the GitHub CLI (`winget install GitHub.cli`,
  then `gh auth login`). Builds in `tripbe/kloopy`; set `KLOOPY_GITHUB_REPO=owner/name`
  to use your own fork (it needs the `build-recipe.yml` workflow on its default branch).

Settings, profiles, recipes, backups and the firmware library are in `%APPDATA%\kloopy`
as before and are kept on uninstall; built or downloaded firmware goes to
`%LOCALAPPDATA%\kloopy\firmware`, which the uninstaller deletes. Kloopy's own builds are also in
the firmware library, so a copy stays; save files you put there yourself. How the app finds its
files: `kloopy/kloopy/resources.py`.

Unattended: `Kloopy-Setup-<version>.exe /SILENT /CURRENTUSER`. Without `/CURRENTUSER` a first install
asks for whom to install. The uninstaller with `/VERYSILENT /SUPPRESSMSGBOXES` stops with exit code 1
and removes nothing while Kloopy or its gesture guide is running.

## Not done

- Code signing: Windows SmartScreen warns about an unknown publisher on first start.
- No automatic updates; install a newer `Kloopy-Setup` over the old one.
