#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
# Usage: flash-firmware.sh [aplus|nano2] [--factory]   (default: aplus)
DEVICE="aplus"
FACTORY=0
for arg in "$@"; do
  case "$arg" in
    aplus|nano2) DEVICE="$arg" ;;
    --factory) FACTORY=1 ;;
    *) echo "Unknown argument '$arg'" >&2; exit 2 ;;
  esac
done

case "$DEVICE" in
  aplus)
    CUSTOM_UF2="$SCRIPT_DIR/firmware/ploopyco_aplus_rev2_001_kde_custom.uf2"
    FACTORY_UF2="$SCRIPT_DIR/../aplus-trackball/firmwares/aplus.uf2"
    BOOT_STEPS=("Unplug your Ploopy A+"
                "Hold Button #1 (Lower-Left / Left Click — NOT the wheel)"
                "Plug USB back in and release once RPI-RP2 mounts") ;;
  nano2)
    CUSTOM_UF2="$SCRIPT_DIR/firmware/ploopyco_nano_2_rev2_003_kde_custom.uf2"
    FACTORY_UF2=""
    BOOT_STEPS=("Unplug your Ploopy Nano 2"
                "Hold its button (or bridge the two gold BOOT vias with tweezers)"
                "Plug USB back in and release once RPI-RP2 mounts") ;;
esac

TARGET_UF2="$CUSTOM_UF2"
if [[ "$FACTORY" == 1 ]]; then
  if [[ -z "$FACTORY_UF2" ]]; then
    echo "No bundled factory UF2 for $DEVICE; build ploopyco/nano_2/rev2_003:via from qmk_firmware instead." >&2
    exit 1
  fi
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

echo "Waiting for $DEVICE in RP2040 bootloader mode (RPI-RP2)..."
echo "  (Already on custom firmware? Use 'Reboot into Bootloader' in the configurator instead.)"
for i in "${!BOOT_STEPS[@]}"; do
  echo "  $((i + 1)). ${BOOT_STEPS[$i]}"
done

for _ in {1..60}; do
  if MNT="$(find_rp2)"; then
    echo "Found RP2040 bootloader at $MNT — copying $(basename "$TARGET_UF2") ..."
    cp "$TARGET_UF2" "$MNT/"
    sync
    echo "Flashed successfully! The trackball will reboot automatically."
    exit 0
  fi
  sleep 1
done

echo "Timed out waiting for RPI-RP2 mount. If KDE showed 'RPI-RP2' in Dolphin, click it to mount and re-run." >&2
exit 1
