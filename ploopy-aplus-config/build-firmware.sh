#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd -- "$SCRIPT_DIR/.." && pwd)"
QMK_DIR="${QMK_DIR:-$REPO_DIR/qmk_firmware}"
KEYMAP_SRC="$REPO_DIR/firmware/kde_custom"
KEYMAP_LINK="$QMK_DIR/keyboards/ploopyco/aplus/keymaps/kde_custom"
OUT_DIR="$SCRIPT_DIR/firmware"

if [[ ! -d "$QMK_DIR/keyboards/ploopyco/aplus" ]]; then
  echo "Error: Ploopy QMK tree not found at $QMK_DIR" >&2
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
echo "Compiling ploopyco/aplus/rev2_001:kde_custom in $QMK_DIR ..."
make -C "$QMK_DIR" -j"$(nproc)" SKIP_GIT=yes ploopyco/aplus/rev2_001:kde_custom

cp -f "$QMK_DIR/ploopyco_aplus_rev2_001_kde_custom.uf2" "$OUT_DIR/"
ls -lh "$OUT_DIR/ploopyco_aplus_rev2_001_kde_custom.uf2"
echo "Done! Flash with: $SCRIPT_DIR/flash-firmware.sh"
