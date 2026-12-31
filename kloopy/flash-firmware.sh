#!/usr/bin/env bash
set -euo pipefail
umask 077  # the backup is the user's own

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

# the file names come from the build script, so both agree
CUSTOM_UF2="$(bash "$SCRIPT_DIR/build-firmware.sh" --print-name "$DEVICE")" || exit 2
CUSTOM_UF2="$SCRIPT_DIR/firmware/$CUSTOM_UF2"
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
  FACTORY_UF2="$SCRIPT_DIR/firmware/$(bash "$SCRIPT_DIR/build-firmware.sh" --print-name --stock "$DEVICE")"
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
    if [[ -n "$candidate" && -d "$candidate" && -f "$candidate/INFO_UF2.TXT" ]] \
       && grep -q "^Board-ID: *RPI-RP2" "$candidate/INFO_UF2.TXT"; then  # not a Pico 2 or another chip
      echo "$candidate"
      return 0
    fi
  done < <(
    printf '%s\n' "/run/media/${USER}/RPI-RP2" "/media/${USER}/RPI-RP2" "/mnt/RPI-RP2"
    # a second one is mounted as RPI-RP21
    awk '$2 ~ /\/RPI-RP2[0-9]*$/ {print $2}' /proc/mounts 2>/dev/null | sed 's/\\040/ /g'
  )
  return 1
}

count_rp2() {
  awk '$2 ~ /\/RPI-RP2[0-9]*$/' /proc/mounts 2>/dev/null | wc -l
}

BLOCK=/dev/disk/by-label/RPI-RP2
MOUNT_ERROR=""
# KDE usually auto-mounts the drive; if not, mount it via udisks (no root needed)
mount_rp2() {
  if [[ -e "$BLOCK" ]] && ! find_rp2 >/dev/null && command -v udisksctl >/dev/null; then
    MOUNT_ERROR="$(udisksctl mount --no-user-interaction -b "$BLOCK" 2>&1 >/dev/null)" || true
  fi
}

ask() {  # no terminal: no
  local answer=n
  [[ -t 0 ]] && read -r -p "$1 [y/N] " answer
  [[ "$answer" =~ ^[Yy]$ ]]
}

ploopy_count() {  # Ploopy's USB interfaces that are there now
  { grep -il '^HID_ID=.*:00005043:' /sys/class/hidraw/*/device/uevent 2>/dev/null || true; } | wc -l
}

# VIA resets the button map + macros when the new firmware was built on a different day, and holding
# a button while plugging in resets the settings too. Save everything first.
BACKUP=""
{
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
    echo "Saved its buttons, macros and settings to $BACKUP"
  else
    rm -f "$CANDIDATE"
    echo "NO BACKUP: Kloopy couldn't read the trackball (not connected, or in use by another program)." >&2
    echo "Flashing can reset its buttons, macros and settings." >&2
    if ! ask "Go on without a backup?"; then
      echo "Cancelled. Nothing was flashed." >&2
      exit 1
    fi
  fi
}

# A drive that is already mounted may belong to another device (a second Ploopy, a Pico):
# copying there would flash the wrong board. Ask first.
mount_rp2
if ! PRE_MNT="$(find_rp2)" && [[ -e "$BLOCK" ]]; then
  echo "A bootloader drive is already there, but couldn't be mounted: $MOUNT_ERROR" >&2
  echo "It may belong to another device. Unplug it and run this again." >&2
  exit 1
fi
if [[ -n "$PRE_MNT" ]]; then
  echo "A bootloader drive is already mounted at $PRE_MNT." >&2
  echo "It may belong to another device; firmware for the wrong board can damage it." >&2
  if ! ask "Copy the $DEVICE firmware to it anyway?"; then
    echo "Cancelled. Unplug the other device (or eject $PRE_MNT) and run this again." >&2
    exit 1
  fi
fi

CONNECTED="$(ploopy_count)"  # one of them has to leave before a drive can be its bootloader
echo "Waiting for $DEVICE in RP2040 bootloader mode (RPI-RP2)..."
echo "  (Already on custom firmware? Use 'Reboot into Bootloader' in the configurator instead.)"
for i in "${!BOOT_STEPS[@]}"; do
  echo "  $((i + 1)). ${BOOT_STEPS[$i]}"
done

for _ in {1..60}; do
  mount_rp2
  if MNT="$(find_rp2)"; then
    if (( $(count_rp2) > 1 )); then
      echo "More than one bootloader drive is connected, so it isn't clear which is the trackball's." >&2
      echo "Nothing was flashed. Unplug the other devices and run this again." >&2
      exit 1
    fi
    if [[ -z "$PRE_MNT" ]] && (( $(ploopy_count) >= CONNECTED )); then
      echo "A bootloader drive appeared at $MNT, but no Ploopy trackball was seen to leave." >&2
      echo "It may belong to another device; firmware for the wrong board can damage it." >&2
      if ! ask "Copy the $DEVICE firmware to it anyway?"; then
        echo "Cancelled. Nothing was flashed." >&2
        exit 1
      fi
    fi
    echo "Found RP2040 bootloader at $MNT — copying $(basename "$TARGET_UF2") ..."
    BEFORE="$(ploopy_count)"
    # it restarts as soon as it has everything, which can look like an error here
    cp "$TARGET_UF2" "$MNT/" || echo "(the copy ended with an error; checking whether the trackball comes back)" >&2
    sync || true
    BACK=0
    for _ in {1..30}; do
      sleep 1
      if [[ ! -e "$MNT/INFO_UF2.TXT" ]] && (( $(ploopy_count) > BEFORE )); then BACK=1; break; fi
    done
    if [[ "$BACK" == 1 ]]; then
      echo "Flashed. The trackball restarted and is back."
    else
      echo "The firmware was copied, but the trackball hasn't come back, so this isn't checked." >&2
      echo "Unplug it and plug it in again without holding a button." >&2
    fi
    if [[ -n "$BACKUP" ]]; then
      echo "If its buttons, macros or settings were reset, restore them with:"
      echo "  $SCRIPT_DIR/bin/kloopy --device $DEVICE --import-json \"$BACKUP\""
    fi
    exit $((1 - BACK))
  fi
  sleep 1
done
[[ -n "$MOUNT_ERROR" ]] && echo "The drive couldn't be mounted: $MOUNT_ERROR" >&2

echo "Timed out waiting for the RPI-RP2 drive. If Dolphin shows 'RPI-RP2', click it to mount and re-run." >&2
exit 1
