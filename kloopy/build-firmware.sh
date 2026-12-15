#!/usr/bin/env bash
# Usage: build-firmware.sh [aplus|nano2|adept]   (default: aplus)
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd -- "$SCRIPT_DIR/.." && pwd)"
QMK_DIR="${QMK_DIR:-$REPO_DIR/qmk_firmware}"
OUT_DIR="$SCRIPT_DIR/firmware"

DEVICE="${1:-aplus}"
case "$DEVICE" in
  aplus) KEYBOARD="ploopyco/aplus/rev2_001"; KB_DIR="ploopyco/aplus";  SRC_DIR="aplus_kde" ;;
  nano2) KEYBOARD="ploopyco/nano_2/rev2_003"; KB_DIR="ploopyco/nano_2"; SRC_DIR="nano2_kde" ;;
  adept) KEYBOARD="ploopyco/madromys/rev1_001"; KB_DIR="ploopyco/madromys"; SRC_DIR="adept_kde" ;;
  *) echo "Unknown device '$DEVICE' (expected: aplus, nano2, adept)" >&2; exit 2 ;;
esac
KEYMAP_SRC="$REPO_DIR/firmware/$SRC_DIR"
KEYMAP_LINK="$QMK_DIR/keyboards/$KB_DIR/keymaps/kde_custom"
UF2_NAME="${KEYBOARD//\//_}_kde_custom.uf2"

if [[ ! -d "$QMK_DIR/keyboards/$KB_DIR" ]]; then
  echo "Error: $KB_DIR not found in QMK tree at $QMK_DIR" >&2
  echo "  git clone https://github.com/ploopyco/qmk_firmware \"$REPO_DIR/qmk_firmware\"  (or set QMK_DIR)" >&2
  exit 1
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
OPTS_HASH="$( { echo "$KEYMAP_SRC"; cat "$KEYMAP_SRC/build_opts.h" "$KEYMAP_SRC/build_opts.mk" 2>/dev/null || true; } | sha256sum | cut -d' ' -f1)"
if [[ -d "$OBJ_DIR" && "$(cat "$STAMP" 2>/dev/null)" != "$OPTS_HASH" ]]; then
  echo "Build options or keymap folder changed since the last build: rebuilding everything."
  rm -rf "$OBJ_DIR"
fi

echo "Compiling $KEYBOARD:kde_custom in $QMK_DIR ..."
make -C "$QMK_DIR" -j"$(nproc)" SKIP_GIT=yes "$KEYBOARD:kde_custom"
echo "$OPTS_HASH" > "$STAMP"

cp -f "$QMK_DIR/$UF2_NAME" "$OUT_DIR/"
ls -lh "$OUT_DIR/$UF2_NAME"
echo "Done! Flash with: $SCRIPT_DIR/flash-firmware.sh $DEVICE"
