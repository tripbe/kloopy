#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
# Usage: flash-firmware.sh [DEVICE] [--factory|--stock]   (default: aplus)
#   DEVICE: a target in firmware/targets.json (aplus, nano2, adept, classic, thumb, mouse)
#   --stock: flash Ploopy's stock firmware built with build-firmware.sh --stock
#   --factory: A+ only, the factory UF2 bundled in aplus-trackball/
REPO_DIR="$(cd -- "$SCRIPT_DIR/.." && pwd)"
DEVICE="aplus"
FACTORY=0
STOCK=0
for arg in "$@"; do
  case "$arg" in
    --factory) FACTORY=1 ;;
    --stock) STOCK=1 ;;
    -*) echo "Unknown argument '$arg'" >&2; exit 2 ;;
    *) DEVICE="$arg" ;;
  esac
done

if ! KEYBOARD="$(python3 - "$REPO_DIR/firmware/targets.json" "$DEVICE" <<'PY'
import json, sys
targets = json.load(open(sys.argv[1]))["targets"]
t = targets.get(sys.argv[2])
if t is None:
    sys.stderr.write("Unknown device '%s' (expected one of: %s)\n" % (sys.argv[2], ", ".join(targets)))
    sys.exit(2)
print(t["keyboard"] + " " + t.get("stock_keymap", "default"))
PY
)"; then
  exit 2
fi
STOCK_KEYMAP="${KEYBOARD#* }"
KEYBOARD="${KEYBOARD% *}"
CUSTOM_UF2="$SCRIPT_DIR/firmware/${KEYBOARD//\//_}_kde_custom.uf2"
FACTORY_UF2=""
case "$DEVICE" in
  aplus)
    FACTORY_UF2="$SCRIPT_DIR/../aplus-trackball/firmwares/aplus.uf2"
    BOOT_STEPS=("Unplug your Ploopy A+"
                "Hold Button #1 (Lower-Left / Left Click — NOT the wheel)"
                "Plug USB back in and release once RPI-RP2 mounts") ;;
  nano2)
    BOOT_STEPS=("Unplug your Ploopy Nano 2"
                "Hold its button (or bridge the two gold BOOT vias with tweezers)"
                "Plug USB back in and release once RPI-RP2 mounts") ;;
  adept)
    BOOT_STEPS=("Unplug your Ploopy Adept"
                "Hold the bottom-left button (left click)"
                "Plug USB back in and release once RPI-RP2 mounts") ;;
  *)
    BOOT_STEPS=("Unplug the device"
                "Hold its bootmagic button (matrix 0,3; see the app's Build & Flash dialog)"
                "Plug USB back in and release once RPI-RP2 mounts") ;;
esac
if [[ "$STOCK" == 1 ]]; then
  FACTORY=1
  FACTORY_UF2="$SCRIPT_DIR/firmware/${KEYBOARD//\//_}_${STOCK_KEYMAP}.uf2"
fi

TARGET_UF2="$CUSTOM_UF2"
if [[ "$FACTORY" == 1 ]]; then
  if [[ -z "$FACTORY_UF2" ]]; then
    echo "No bundled factory UF2 for $DEVICE; build the stock firmware and use --stock:" >&2
    echo "  kloopy/build-firmware.sh --stock $DEVICE && kloopy/flash-firmware.sh $DEVICE --stock" >&2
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

# Basic UF2 check (the app does a full one): 512-byte blocks starting with "UF2\n"
if [[ "$(head -c 4 "$TARGET_UF2" | od -An -tx1 | tr -d ' \n')" != "5546320a" ]] \
   || (( $(wc -c < "$TARGET_UF2") % 512 != 0 )); then
  echo "Error: $TARGET_UF2 is not UF2 firmware." >&2
  exit 1
fi

find_rp2() {
  local candidate
  # /proc/mounts escapes spaces as \040; read line by line so paths with spaces survive
  while IFS= read -r candidate; do
    if [[ -n "$candidate" && -d "$candidate" && -f "$candidate/INFO_UF2.TXT" ]]; then
      echo "$candidate"
      return 0
    fi
  done < <(
    printf '%s\n' "/run/media/${USER}/RPI-RP2" "/media/${USER}/RPI-RP2" "/mnt/RPI-RP2"
    awk '$2 ~ /\/RPI-RP2$/ {print $2}' /proc/mounts 2>/dev/null | sed 's/\\040/ /g'
  )
  return 1
}

# VIA resets the button map + macros when the new firmware was built on a different day.
# Save the current button map and macros first (if the trackball is connected and answers).
BACKUP=""
if [[ "$FACTORY" == 0 ]]; then
  CONFIG_BASE="${XDG_CONFIG_HOME:-$HOME/.config}"
  # settings folder from before the rename to Kloopy: move it once, like the app does
  if [[ ! -e "$CONFIG_BASE/kloopy" && -d "$CONFIG_BASE/ploopy-aplus-config" ]]; then
    mv "$CONFIG_BASE/ploopy-aplus-config" "$CONFIG_BASE/kloopy"
  fi
  BACKUP_DIR="$CONFIG_BASE/kloopy/backups"
  mkdir -p "$BACKUP_DIR"
  CANDIDATE="$BACKUP_DIR/pre_flash_${DEVICE}_$(date +%Y%m%d_%H%M%S).json"
  if "$SCRIPT_DIR/bin/kloopy" --device "$DEVICE" --export-json "$CANDIDATE" >/dev/null 2>&1; then
    BACKUP="$CANDIDATE"
    echo "Saved current button map to $BACKUP"
  fi
fi

# A drive that is already mounted may belong to another device (a second Ploopy, a Pico):
# copying there would flash the wrong board. Ask first.
if PRE_MNT="$(find_rp2)"; then
  echo "A bootloader drive is already mounted at $PRE_MNT." >&2
  echo "It may belong to another device; firmware for the wrong board can damage it." >&2
  if [[ -t 0 ]]; then
    read -r -p "Copy the $DEVICE firmware to it anyway? [y/N] " ANSWER
  else
    ANSWER=n
  fi
  if [[ ! "$ANSWER" =~ ^[Yy]$ ]]; then
    echo "Cancelled. Unplug the other device (or eject $PRE_MNT) and run this again." >&2
    exit 1
  fi
fi

echo "Waiting for $DEVICE in RP2040 bootloader mode (RPI-RP2)..."
echo "  (Already on custom firmware? Use 'Reboot into Bootloader' in the configurator instead.)"
for i in "${!BOOT_STEPS[@]}"; do
  echo "  $((i + 1)). ${BOOT_STEPS[$i]}"
done

MOUNT_TRIED=0
for _ in {1..60}; do
  # KDE usually auto-mounts the drive; if not, mount it via udisks (no root needed)
  if [[ "$MOUNT_TRIED" == 0 && -e /dev/disk/by-label/RPI-RP2 ]] && ! find_rp2 >/dev/null && command -v udisksctl >/dev/null; then
    MOUNT_TRIED=1
    udisksctl mount --no-user-interaction -b /dev/disk/by-label/RPI-RP2 >/dev/null 2>&1 || true
  fi
  if MNT="$(find_rp2)"; then
    echo "Found RP2040 bootloader at $MNT — copying $(basename "$TARGET_UF2") ..."
    cp "$TARGET_UF2" "$MNT/"
    sync
    echo "Flashed successfully! The trackball will reboot automatically."
    if [[ -n "$BACKUP" ]]; then
      echo "If the button map was reset, restore it with:"
      echo "  $SCRIPT_DIR/bin/kloopy --device $DEVICE --import-json \"$BACKUP\""
    fi
    exit 0
  fi
  sleep 1
done

echo "Timed out waiting for the RPI-RP2 drive. If Dolphin shows 'RPI-RP2', click it to mount and re-run." >&2
exit 1
