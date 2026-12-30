"""A backup of everything on a trackball, read in flashing mode (picoboot.py): the firmware,
whatever it is, together with the settings, button map and macros it stores in the same flash.

It becomes a .uf2 file in the firmware library, so it is flashed again like any other firmware.
Flashing it brings the old settings back too, because they are part of it.
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
import struct
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional, Tuple

from . import firmware_builder as fb
from . import firmware_manager as fm
from . import picoboot
from .devices import DeviceModel

SECTOR = 4096  # what the bootloader erases before it writes the first block of it
BLOCK = 256
SETTINGS_SIZE = 8192  # QMK's wear levelling on an RP2040: the end of the flash
FAMILY_RP2040 = 0xE48BFF56


def to_uf2(flash: bytes) -> bytes:
    """Whole sectors that hold something, and the settings area even if it is empty: otherwise
    the settings of whatever ran in between would stay behind the restored firmware."""
    settings = len(flash) - SETTINGS_SIZE
    sectors = [a for a in range(0, len(flash), SECTOR)
               if a >= settings or flash[a:a + SECTOR].count(0xFF) != SECTOR]
    addresses = [a + b for a in sectors for b in range(0, SECTOR, BLOCK)]
    out = bytearray()
    for n, a in enumerate(addresses):
        out += struct.pack("<8I", 0x0A324655, 0x9E5D5157, 0x2000, picoboot.FLASH + a, BLOCK, n, len(addresses),
                           FAMILY_RP2040)
        out += flash[a:a + BLOCK].ljust(476, b"\0") + struct.pack("<I", 0x0AB16F30)
    return bytes(out)


def has_settings(flash: bytes) -> bool:
    """False: the settings are (as good as) empty, e.g. because flashing mode was started by
    holding a button while plugging in, which resets them before anything can be read."""
    return sum(b != 0xFF for b in flash[-SETTINGS_SIZE:]) > 64


def settings_in(path: Path) -> bool:
    """Whether a firmware file writes settings to the trackball: a backup, also one from another computer."""
    data, start, used = Path(path).read_bytes(), picoboot.FLASH + picoboot.FLASH_SIZE - SETTINGS_SIZE, 0
    for at in range(0, len(data) - 511, 512):
        address, size = struct.unpack_from("<II", data, at + 12)
        if start <= address < start + SETTINGS_SIZE:
            used += sum(b != 0xFF for b in data[at + 32:at + 32 + min(size, 476)])
    return used > 64


@dataclass
class Backup:
    entry: fm.LibraryEntry
    settings: bool  # it holds the trackball's settings, not only the firmware


def read_twice(board: picoboot.Picoboot, progress: Optional[Callable[[int, int], bool]] = None) -> bytes:
    """The flash, read two times: a backup with a silent error would be worse than none."""
    size = picoboot.FLASH_SIZE

    def step(offset: int):
        return None if progress is None else lambda done, _size: progress(offset + done, 2 * size)

    first = board.read_flash(size, step(0))
    if board.read_flash(size, step(size)) != first:
        raise picoboot.PicobootError("two reads differ; try another cable or USB port")
    if not first[:BLOCK].strip(b"\xff"):
        raise picoboot.PicobootError("there is no firmware on it")
    return first


def keep(flash: bytes, model: DeviceModel, base: Optional[Path] = None,
         now: Optional[_dt.datetime] = None, reported: Optional[Tuple[int, str]] = None,
         trackball: str = "") -> Backup:
    """Put what was read into the firmware library. ValueError: it is another trackball's firmware.
    trackball: the user's own name for it, never its serial number.
    reported: (recipe id, build time) from the trackball before (firmware_log.reported). The flash alone
    can't tell: flashing smaller firmware leaves the end of the one before, with its marks."""
    now = now or _dt.datetime.now()
    data = to_uf2(flash)
    name = f"backup-{model.model_id}-{now:%Y%m%d-%H%M%S}.uf2"
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / name
        path.write_bytes(data)
        found = fb.check_firmware_file(path, model)
        about = {} if reported is None else dict(recipe_id=reported[0], built_at=reported[1], reported=True)
        if trackball:
            about["trackball"] = trackball
        entry = fm.add_file_to_library(found, model.model_id, base, now, source=fm.FROM_TRACKBALL,
                                       settings=has_settings(flash), **about)
    if entry.from_trackball:  # the same again isn't stored twice, but it is this recent
        entry.meta["added_at"] = f"{now:%Y-%m-%d %H:%M}"
        if trackball:
            entry.meta["trackball"] = trackball
        fm.write_meta(entry, entry.meta)
    if hashlib.sha256(entry.uf2.read_bytes()).hexdigest() != hashlib.sha256(data).hexdigest():
        raise OSError("the backup file could not be read back")
    return Backup(entry, has_settings(flash))
