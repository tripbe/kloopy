#!/usr/bin/env bash
# Builds the Linux app: Kloopy-<version>-x86_64.AppImage (PyInstaller folder in an AppImage).
#
#     packaging/linux/build-appimage.sh [--python /path/to/python3] [--skip-tests]
# Steps: a clean virtual environment in packaging/linux/build/venv with the hash-checked
# packages from packaging/requirements/linux.txt; the tests (offscreen); the icon;
# PyInstaller; an AppDir; appimagetool (pinned version, SHA-256 checked); a smoke test.
# Build on an old distribution (CI uses Ubuntu 22.04): the AppImage needs at least the
# glibc it was built with.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
BUILD="$HERE/build"
VENV="$BUILD/venv"
PY_BASE=""
SKIP_TESTS=0
APPIMAGETOOL_URL="https://github.com/AppImage/appimagetool/releases/download/1.9.1/appimagetool-x86_64.AppImage"
APPIMAGETOOL_SHA256="ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0"
# the AppImage runtime, pinned too (appimagetool would otherwise download "continuous")
RUNTIME_URL="https://github.com/AppImage/type2-runtime/releases/download/20251108/runtime-x86_64"
RUNTIME_SHA256="2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --python) PY_BASE="$2"; shift 2 ;;
    --skip-tests) SKIP_TESTS=1; shift ;;
    -h|--help) sed -n '2,10p' "$0"; exit 0 ;;
    *) echo "Unknown option: $1" >&2; exit 2 ;;
  esac
done

step() { printf '\033[36m==> %s\033[0m\n' "$*"; }
[[ "$(uname -s)" == "Linux" && "$(uname -m)" == "x86_64" ]] || { echo "Error: needs Linux x86_64." >&2; exit 1; }

if [[ -z "$PY_BASE" ]]; then
  for c in python3.12 python3.13 python3.11 python3; do
    if command -v "$c" >/dev/null; then PY_BASE="$(command -v "$c")"; break; fi
  done
fi
[[ -n "$PY_BASE" ]] || { echo "Error: no python3 found." >&2; exit 1; }
VERSION="$(sed -n 's/^__version__ *= *"\([^"]*\)".*/\1/p' "$REPO/kloopy/kloopy/__init__.py")"
step "Kloopy $VERSION AppImage, Python: $PY_BASE, glibc $(ldd --version | head -1 | awk '{print $NF}')"

if [[ ! -x "$VENV/bin/python" ]]; then
  step "Creating the build environment"
  mkdir -p "$BUILD"
  "$PY_BASE" -m venv "$VENV"
fi
PY="$VENV/bin/python"
step "Installing PyQt6, PyInstaller (exact versions, hash-checked)"
"$PY" -m pip install --quiet --require-hashes -r "$REPO/packaging/requirements/linux.txt"

if [[ $SKIP_TESTS -eq 0 ]]; then
  step "Running the tests"
  (cd "$REPO/kloopy" && QT_QPA_PLATFORM=offscreen "$PY" -m unittest discover -s tests)
fi

step "Building the app folder"
rm -rf "$BUILD/dist" "$BUILD/work" "$BUILD/AppDir"
"$PY" -m PyInstaller --noconfirm --clean --distpath "$BUILD/dist" --workpath "$BUILD/work" "$HERE/kloopy.spec"

step "Assembling the AppDir"
APPDIR="$BUILD/AppDir"
mkdir -p "$APPDIR/usr/lib"
cp -a "$BUILD/dist/Kloopy" "$APPDIR/usr/lib/kloopy"
QT_QPA_PLATFORM=offscreen "$PY" -c "
import sys; sys.path.insert(0, '$REPO/packaging/windows')
from PyQt6.QtGui import QGuiApplication
app = QGuiApplication(sys.argv[:1])
from make_icon import render
assert render(256).save('$APPDIR/kloopy.png', 'PNG')
"
ln -sf kloopy.png "$APPDIR/.DirIcon"
cat > "$APPDIR/kloopy.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=Kloopy
GenericName=Ploopy Trackball Configurator
Comment=Configure Ploopy trackballs: buttons, macros, tap/hold, profiles and custom firmware
Exec=kloopy
Icon=kloopy
Terminal=false
Categories=Settings;HardwareSettings;Qt;
Keywords=kloopy;ploopy;trackball;qmk;via;mouse;macro;
DESK
cat > "$APPDIR/AppRun" <<'RUN'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/usr/lib/kloopy/Kloopy" "$@"
RUN
chmod +x "$APPDIR/AppRun"

# fetch <url> <sha256> <file>: download once, always verify
fetch() {
  if [[ ! -f "$3" ]] || ! echo "$2  $3" | sha256sum -c --quiet - 2>/dev/null; then
    mkdir -p "$(dirname "$3")"
    curl -fsSL -o "$3.part" "$1"
    echo "$2  $3.part" | sha256sum -c --quiet - || { echo "Error: checksum mismatch for $1" >&2; rm -f "$3.part"; exit 1; }
    mv "$3.part" "$3"
  fi
}
step "Getting appimagetool 1.9.1 and the AppImage runtime 20251108 (SHA-256 checked)"
TOOL="$BUILD/tools/appimagetool-1.9.1-x86_64.AppImage"
RUNTIME="$BUILD/tools/runtime-20251108-x86_64"
fetch "$APPIMAGETOOL_URL" "$APPIMAGETOOL_SHA256" "$TOOL"
fetch "$RUNTIME_URL" "$RUNTIME_SHA256" "$RUNTIME"
chmod +x "$TOOL"

step "Making the AppImage"
OUT="$BUILD/Kloopy-$VERSION-x86_64.AppImage"
rm -f "$OUT"
# extract-and-run: works without FUSE (containers, CI)
APPIMAGE_EXTRACT_AND_RUN=1 ARCH=x86_64 "$TOOL" --no-appstream --runtime-file "$RUNTIME" "$APPDIR" "$OUT" >/dev/null
chmod +x "$OUT"

step "Smoke test"
QT_QPA_PLATFORM=offscreen APPIMAGE_EXTRACT_AND_RUN=1 "$OUT" --help >/dev/null
APPIMAGE_EXTRACT_AND_RUN=1 "$OUT" --selftest  # window, gesture guide and data, simulated trackball
for f in targets.json variants.json prebuilt/SHA256SUMS; do
  [[ -f "$BUILD/dist/Kloopy/_internal/firmware/$f" ]] || { echo "Error: firmware/$f is missing from the AppImage" >&2; exit 1; }
done
PREBUILT="$BUILD/dist/Kloopy/_internal/firmware/prebuilt"
(cd "$PREBUILT" && sha256sum -c --quiet SHA256SUMS) || { echo "Error: ready-made firmware doesn't match SHA256SUMS" >&2; exit 1; }
[[ "$(find "$PREBUILT" -name '*.uf2' | wc -l)" -eq "$(grep -c . "$PREBUILT/SHA256SUMS")" ]] || { echo "Error: ready-made firmware missing from SHA256SUMS" >&2; exit 1; }
echo "AppImage: $OUT ($(du -h "$OUT" | cut -f1))"
