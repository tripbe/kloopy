#!/usr/bin/env bash
# Usage: build-firmware.sh [--print-name] [--stock] [DEVICE]   (default: aplus)
#   DEVICE: a target in firmware/targets.json (aplus, nano2, adept, classic, thumb, mouse)
#   --stock: build Ploopy's own firmware (the board's stock keymap, with VIA) instead
#            of Kloopy's, e.g. to go back to stock.
#   --print-name: only print the file name of that build (flash-firmware.sh asks for it)
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd -- "$SCRIPT_DIR/.." && pwd)"
QMK_DIR="${QMK_DIR:-$REPO_DIR/qmk_firmware}"
OUT_DIR="$SCRIPT_DIR/firmware"

PRINT=0
if [[ "${1:-}" == "--print-name" ]]; then PRINT=1; shift; fi
STOCK=0
if [[ "${1:-}" == "--stock" ]]; then STOCK=1; shift; fi
DEVICE="${1:-aplus}"
TARGETS="$REPO_DIR/firmware/targets.json"
# KEYBOARD KB_DIR SRC_DIR STOCK_KEYMAP PREFIX from the product catalogue
if ! read -r KEYBOARD KB_DIR SRC_DIR STOCK_KEYMAP PREFIX < <(python3 - "$TARGETS" "$DEVICE" <<'PY'
import json, sys
data = json.load(open(sys.argv[1]))
targets = data["targets"]
t = targets.get(sys.argv[2])
if t is None:
    sys.stderr.write("Unknown device '%s' (expected one of: %s)\n" % (sys.argv[2], ", ".join(targets)))
    sys.exit(2)
print(t["keyboard"], t["kb_dir"], t["keymap_src"], t.get("stock_keymap", "default"), data["file_prefix"])
PY
); then
  exit 2
fi
KEYMAP_SRC="$REPO_DIR/firmware/$SRC_DIR"
KEYMAP_LINK="$QMK_DIR/keyboards/$KB_DIR/keymaps/kde_custom"
# QMK's name for the result, and ours (firmware_catalog.py uf2_name; a test compares them)
QMK_UF2="${KEYBOARD//\//_}_kde_custom.uf2"
UF2_NAME="$PREFIX-$DEVICE-own.uf2"
if [[ "$STOCK" == 1 ]]; then
  QMK_UF2="${KEYBOARD//\//_}_${STOCK_KEYMAP}.uf2"
  UF2_NAME="stock-$DEVICE.uf2"
fi
if [[ "$PRINT" == 1 ]]; then echo "$UF2_NAME"; exit 0; fi

# macOS has no nproc, and before version 15 no sha256sum
JOBS="$(getconf _NPROCESSORS_ONLN 2>/dev/null || echo 2)"
sha256() { if command -v sha256sum >/dev/null 2>&1; then sha256sum; else shasum -a 256; fi; }

# QMK's installer (install.qmk.fm) keeps its compiler in a folder of its own, which only the qmk command
# knows, and qmk itself in ~/.local/bin. After what is installed otherwise, so nothing changes there.
for dir in "$HOME/.local/bin" "$HOME/Library/Application Support/qmk/bin" "${XDG_DATA_HOME:-$HOME/.local/share}/qmk/bin"; do
  if [[ -d "$dir" ]]; then PATH="$PATH:$dir"; fi
done
export PATH

# --- prerequisites: say exactly what is missing (see README "Requirements") ---
MISSING=0
need_cmd() {
  if ! command -v "$1" >/dev/null 2>&1; then
    echo "Missing: $1 — $2" >&2
    MISSING=1
  fi
}
need_cmd make "install make (Arch: base-devel; Debian/Ubuntu: build-essential)"
need_cmd qmk "install the QMK CLI (Arch: sudo pacman -S qmk; macOS: docs/BUILD_MACOS.md; others: python3 -m pip install --user qmk)"
need_cmd arm-none-eabi-gcc "install the ARM toolchain (Arch: comes with the qmk package; Debian/Ubuntu: gcc-arm-none-eabi libnewlib-arm-none-eabi; macOS: docs/BUILD_MACOS.md)"
if [[ ! -d "$QMK_DIR" ]]; then
  echo "Missing: QMK tree at $QMK_DIR — git clone -b ploopyco/a+ --recurse-submodules https://github.com/ploopyco/qmk_firmware \"$QMK_DIR\"  (or set QMK_DIR)" >&2
  MISSING=1
else
  if [[ ! -d "$QMK_DIR/keyboards/$KB_DIR" ]]; then
    echo "Missing: keyboards/$KB_DIR in $QMK_DIR — use Ploopy's ploopyco/a+ branch: git -C \"$QMK_DIR\" checkout ploopyco/a+" >&2
    MISSING=1
  fi
  if [[ -z "$(ls -A "$QMK_DIR/lib/chibios" 2>/dev/null)" ]]; then
    echo "Missing: QMK submodules — git -C \"$QMK_DIR\" submodule update --init --recursive" >&2
    MISSING=1
  fi
  if [[ ! -d "$QMK_DIR/modules/drashna/pointing_device_accel" ]]; then
    echo "Missing: drashna's QMK modules — git clone https://github.com/drashna/qmk_modules \"$QMK_DIR/modules/drashna\"" >&2
    MISSING=1
  fi
fi
if [[ "$MISSING" != 0 ]]; then
  echo "Cannot build until the items above are installed (README: Requirements / Setup)." >&2
  exit 1
fi

if [[ "$STOCK" == 1 ]]; then
  # Ploopy's stock keymap, with VIA switched on as in Ploopy's shipped firmware
  # (a command-line variable overrides the keymap's rules.mk).
  mkdir -p "$OUT_DIR"
  echo "Compiling stock $KEYBOARD:$STOCK_KEYMAP (with VIA) in $QMK_DIR ..."
  make -C "$QMK_DIR" -j"$JOBS" SKIP_GIT=yes VIA_ENABLE=yes "$KEYBOARD:$STOCK_KEYMAP"
  cp -f "$QMK_DIR/$QMK_UF2" "$OUT_DIR/$UF2_NAME"
  ls -lh "$OUT_DIR/$UF2_NAME"
  echo "Done! Stock firmware: $OUT_DIR/$UF2_NAME"
  exit 0
fi

# The keymap lives in this repo; link it into the QMK tree.
if [[ -L "$KEYMAP_LINK" ]]; then
  ln -sfn "$KEYMAP_SRC" "$KEYMAP_LINK"
elif [[ -e "$KEYMAP_LINK" ]]; then
  echo "Error: $KEYMAP_LINK exists and is not a symlink. Move it aside; the source of truth is $KEYMAP_SRC" >&2
  exit 1
else
  ln -s "$KEYMAP_SRC" "$KEYMAP_LINK"
fi

mkdir -p "$OUT_DIR"

# make only rebuilds files whose recorded dependencies changed. The build options
# (build_opts.h / .mk) are not reliably among them: build_opts.h may not have existed
# at the last build, and .mk options change compiler flags. When they change, start
# from a clean object directory so every file sees the new options.
OBJ_DIR="$QMK_DIR/.build/obj_${KEYBOARD//\//_}_kde_custom"
STAMP="$OBJ_DIR/.pk_build_opts.sha256"
# The keymap folder's location is part of the stamp: dependency files record full
# paths, so a moved or renamed folder also needs a clean build.
OPTS_HASH="$( { echo "$KEYMAP_SRC"; cat "$KEYMAP_SRC/build_opts.h" "$KEYMAP_SRC/build_opts.mk" 2>/dev/null || true; } | sha256 | cut -d' ' -f1)"
if [[ -d "$OBJ_DIR" && "$(cat "$STAMP" 2>/dev/null)" != "$OPTS_HASH" ]]; then
  echo "Build options or keymap folder changed since the last build: rebuilding everything."
  rm -rf "$OBJ_DIR"
fi

echo "Compiling $KEYBOARD:kde_custom in $QMK_DIR ..."
make -C "$QMK_DIR" -j"$JOBS" SKIP_GIT=yes "$KEYBOARD:kde_custom"
echo "$OPTS_HASH" > "$STAMP"

cp -f "$QMK_DIR/$QMK_UF2" "$OUT_DIR/$UF2_NAME"
ls -lh "$OUT_DIR/$UF2_NAME"
echo "Done! Flash with: $SCRIPT_DIR/flash-firmware.sh $DEVICE"
