#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
CUSTOM_UF2="$SCRIPT_DIR/firmware/ploopyco_aplus_rev2_001_kde_custom.uf2"
FACTORY_UF2="$SCRIPT_DIR/../aplus-trackball/firmwares/aplus.uf2"

TARGET_UF2="$CUSTOM_UF2"
if [[ "${1:-}" == "--factory" ]]; then
  TARGET_UF2="$FACTORY_UF2"
  echo "Mode: Factory Rollback ($TARGET_UF2)"
else
  echo "Mode: Custom KDE Firmware ($TARGET_UF2)"
fi

if [[ ! -f "$TARGET_UF2" ]]; then
  echo "Error: UF2 image not found at $TARGET_UF2" >&2
  exit 1
fi

find_rp2() {
  for candidate in \
    "/run/media/${USER}/RPI-RP2" \
    "/media/${USER}/RPI-RP2" \
    "/mnt/RPI-RP2"; do
    if [[ -d "$candidate" && -f "$candidate/INFO_UF2.TXT" ]]; then
      echo "$candidate"
      return 0
    fi
  done
  return 1
}

echo "Waiting for Ploopy A+ in RP2040 bootloader mode (RPI-RP2)..."
echo "  1. Unplug your Ploopy A+"
echo "  2. Hold Button #1 (Lower-Left / Left Click — NOT the wheel)"
echo "  3. Plug USB back in and release once RPI-RP2 mounts"

for _ in {1..60}; do
  if MNT="$(find_rp2)"; then
    echo "Found RP2040 bootloader at $MNT — copying $(basename "$TARGET_UF2") ..."
    cp "$TARGET_UF2" "$MNT/"
    sync
    echo "Flashed successfully! The Ploopy A+ will reboot automatically."
    exit 0
  fi
  sleep 1
done

echo "Timed out waiting for RPI-RP2 mount. If KDE showed 'RPI-RP2' in Dolphin, click it to mount and re-run." >&2
exit 1
