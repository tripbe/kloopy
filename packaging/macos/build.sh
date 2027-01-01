#!/usr/bin/env bash
# Builds the macOS app: Kloopy.app (PyInstaller) and Kloopy-<version>-macos-<arch>.dmg
# (x86_64 on an Intel Mac, arm64 on Apple silicon: the build is for the Mac it runs on).
#
# Run in a Kloopy checkout on a Mac (Intel or Apple silicon builds for that processor):
#     packaging/macos/build.sh [--python /path/to/python3] [--skip-tests] [--no-dmg]
# Steps: a clean virtual environment in packaging/macos/build/venv with PyQt6 < 6.8 (the
# last Qt that supports macOS 11 Big Sur), hidapi and PyInstaller; the tests (offscreen);
# the icon; PyInstaller; a check that nothing in the app needs a newer macOS than
# KLOOPY_MIN_MACOS (default 11.0); a smoke test (--help); then the disk image.
# Output: packaging/macos/build/dist/Kloopy.app and packaging/macos/build/*.dmg.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
BUILD="$HERE/build"
VENV="$BUILD/venv"
PY_BASE=""
SKIP_TESTS=0
MAKE_DMG=1
export KLOOPY_MIN_MACOS="${KLOOPY_MIN_MACOS:-11.0}"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --python) PY_BASE="$2"; shift 2 ;;
    --skip-tests) SKIP_TESTS=1; shift ;;
    --no-dmg) MAKE_DMG=0; shift ;;
    -h|--help) sed -n '2,12p' "$0"; exit 0 ;;
    *) echo "Unknown option: $1" >&2; exit 2 ;;
  esac
done

step() { printf '\033[36m==> %s\033[0m\n' "$*"; }

[[ "$(uname -s)" == "Darwin" ]] || { echo "Error: build.sh runs on macOS only." >&2; exit 1; }

if [[ -z "$PY_BASE" ]]; then
  for c in python3.12 python3.13 python3.11 python3; do
    if command -v "$c" >/dev/null; then PY_BASE="$(command -v "$c")"; break; fi
  done
fi
[[ -n "$PY_BASE" ]] || { echo "Error: no python3 found; install Python 3.12 from python.org." >&2; exit 1; }

VERSION="$(sed -n 's/^__version__ *= *"\([^"]*\)".*/\1/p' "$REPO/kloopy/kloopy/__init__.py")"
ARCH="$(uname -m)"
export KLOOPY_VERSION="$VERSION"
step "Kloopy $VERSION for macOS $KLOOPY_MIN_MACOS+ ($ARCH), Python: $PY_BASE"

if [[ ! -x "$VENV/bin/python" ]]; then
  step "Creating the build environment"
  mkdir -p "$BUILD"
  "$PY_BASE" -m venv "$VENV"
fi
PY="$VENV/bin/python"

step "Installing PyQt6 6.7 (last Qt for macOS 11), hidapi and PyInstaller"
# exact versions with hashes (packaging/requirements/pins.json; Qt < 6.8 for macOS 11)
"$PY" -m pip install --quiet --require-hashes -r "$REPO/packaging/requirements/macos.txt"

if [[ $SKIP_TESTS -eq 0 ]]; then
  step "Running the tests"
  (cd "$REPO/kloopy" && QT_QPA_PLATFORM=offscreen "$PY" -m unittest discover -s tests)
fi

step "Rendering the icon"
"$PY" "$HERE/make_icns.py" "$BUILD/Kloopy.icns"
export KLOOPY_ICON="$BUILD/Kloopy.icns"

step "Building Kloopy.app"
rm -rf "$BUILD/dist" "$BUILD/work"
"$PY" -m PyInstaller --noconfirm --clean --distpath "$BUILD/dist" --workpath "$BUILD/work" \
  "$HERE/kloopy.spec"
APP="$BUILD/dist/Kloopy.app"
[[ -d "$APP" ]] || { echo "Error: PyInstaller did not produce $APP" >&2; exit 1; }

step "Checking the minimum macOS of every binary (must be <= $KLOOPY_MIN_MACOS)"
"$PY" "$HERE/check_min_macos.py" "$APP" "$KLOOPY_MIN_MACOS"

step "Smoke test"
QT_QPA_PLATFORM=offscreen "$APP/Contents/MacOS/Kloopy" --help >/dev/null
"$APP/Contents/MacOS/Kloopy" --selftest  # window, gesture guide and data, simulated trackball
echo "Kloopy.app starts."
for f in firmware/targets.json firmware/variants.json firmware/prebuilt/SHA256SUMS; do
  # PyInstaller puts the data under Contents/Resources (links in Frameworks): find it anywhere
  [[ -n "$(find "$APP/Contents" -path "*/$f" -print -quit)" ]] || { echo "Error: $f is missing from Kloopy.app" >&2; exit 1; }
done
echo "Kloopy.app carries the firmware data (targets, variants, SHA256SUMS)."
PREBUILT="$(dirname "$(find "$APP/Contents" -path "*/firmware/prebuilt/SHA256SUMS" -print -quit)")"
(cd "$PREBUILT" && shasum -a 256 -c SHA256SUMS >/dev/null) || { echo "Error: ready-made firmware doesn't match SHA256SUMS" >&2; exit 1; }
[[ "$(find -L "$PREBUILT" -name '*.uf2' | wc -l)" -eq "$(grep -c . "$PREBUILT/SHA256SUMS")" ]] || { echo "Error: ready-made firmware missing from SHA256SUMS" >&2; exit 1; }

if [[ $MAKE_DMG -eq 1 ]]; then
  step "Making the disk image"
  STAGE="$BUILD/dmg"
  DMG="$BUILD/Kloopy-$VERSION-macos-$ARCH.dmg"
  rm -rf "$STAGE" "$DMG"
  mkdir -p "$STAGE"
  cp -R "$APP" "$STAGE/"
  ln -s /Applications "$STAGE/Applications"
  hdiutil create -quiet -volname "Kloopy $VERSION" -srcfolder "$STAGE" -ov -format UDZO "$DMG"
  rm -rf "$STAGE"
  echo "Disk image: $DMG"
fi
echo "App: $APP"
