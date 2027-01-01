"""A trackball's flash as a file in the firmware library."""

import datetime as dt
import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import build_setup, firmware_log, trackball_names  # noqa: E402
from kloopy.log_pane import setup_file_logging  # noqa: E402
from kloopy.macros import MacroNames  # noqa: E402
from kloopy import firmware_builder as fb
from kloopy import firmware_manager as fm
from kloopy import flash_backup as bk
from kloopy import picoboot as pb
from kloopy.devices import MODEL_ADEPT, MODEL_APLUS
from kloopy.profiles import ProfileStore

SIZE = 64 * 1024


def blocks(uf2):
    out = {}
    for i in range(0, len(uf2), 512):
        h = struct.unpack("<8I", uf2[i:i + 32])
        out[h[3] - pb.FLASH] = uf2[i + 32:i + 32 + h[4]]
    return out


class FlashBackupTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        uf2 = fb.prebuilt_uf2(MODEL_APLUS)
        self.program = blocks(uf2.read_bytes())

    def flash(self, settings=b"\x12" * 500):
        out = bytearray(b"\xff" * pb.FLASH_SIZE)
        for a, data in self.program.items():
            out[a:a + len(data)] = data
        out[-bk.SETTINGS_SIZE:-bk.SETTINGS_SIZE + len(settings)] = settings
        return bytes(out)

    def test_flashing_the_file_gives_the_same_flash(self):
        flash = self.flash()
        now = bytearray(b"\x55" * len(flash))  # whatever is on it by then
        done = set()
        for a, data in blocks(bk.to_uf2(flash)).items():
            if a // bk.SECTOR not in done:  # as the bootloader does
                done.add(a // bk.SECTOR)
                start = a // bk.SECTOR * bk.SECTOR
                now[start:start + bk.SECTOR] = b"\xff" * bk.SECTOR
            now[a:a + len(data)] = data
        for a in range(0, len(flash), bk.SECTOR):
            used = flash[a:a + bk.SECTOR] != b"\xff" * bk.SECTOR or a >= len(flash) - bk.SETTINGS_SIZE
            self.assertEqual(now[a:a + bk.SECTOR] == flash[a:a + bk.SECTOR], used, hex(a))

    def test_kept_in_the_library_and_accepted_for_flashing(self):
        b = bk.keep(self.flash(), MODEL_APLUS, self.base, dt.datetime(2026, 12, 27, 21, 0))
        self.assertTrue(b.settings and b.entry.from_trackball and not b.entry.from_file)
        self.assertIn("settings, buttons and macros", b.entry.summary())
        found = fb.check_firmware_file(b.entry.uf2, MODEL_APLUS)
        self.assertTrue(found.fits and found.chip_known)
        self.assertEqual(found.recipe_id, fb.check_firmware_file(fb.prebuilt_uf2(MODEL_APLUS), MODEL_APLUS).recipe_id)
        with self.assertRaises(ValueError):
            bk.keep(self.flash(), MODEL_ADEPT, self.base)

    def test_the_same_again_only_gets_the_new_time(self):
        for hour in (20, 21):
            b = bk.keep(self.flash(), MODEL_APLUS, self.base, dt.datetime(2026, 12, 27, hour, 0))
        self.assertEqual([e.uf2 for e in fm.list_library("aplus", self.base)], [b.entry.uf2])
        self.assertIn("2026-12-27 21:00", fm.list_library("aplus", self.base)[0].summary())

    def test_says_when_the_settings_were_reset_before(self):
        b = bk.keep(self.flash(b"\xbf\x00\xbe\x00"), MODEL_APLUS, self.base)
        self.assertFalse(b.settings)
        self.assertIn("firmware only", b.entry.summary())

    @unittest.skipUnless(os.name == "posix", "POSIX permissions")
    def test_the_settings_folder_is_private(self):
        folder = self.base / "kloopy"
        ProfileStore(base_dir=folder)
        self.assertEqual(folder.stat().st_mode & 0o777, 0o700)

    @unittest.skipUnless(os.name == "posix", "POSIX permissions")
    def test_whoever_creates_the_settings_folder_makes_it_private(self):
        old = os.umask(0o022)
        self.addCleanup(os.umask, old)
        for i, write in enumerate((
                lambda b: trackball_names.put("S1", "Desk", b),
                lambda b: firmware_log.record("aplus", "S1", "a.uf2", "0", "file", None, base=b),
                lambda b: build_setup.save_repo("someone/kloopy", b),
                lambda b: fm.save_recipe(fm.Recipe("Mine", "aplus"), b),
                lambda b: MacroNames(b).set("aplus", {0: "x"}),
                lambda b: setup_file_logging(b))):
            folder = self.base / f"new{i}" / "kloopy"
            write(folder)
            self.assertEqual((folder.stat().st_mode & 0o777, i), (0o700, i))

    def test_never_pruned(self):
        b = bk.keep(self.flash(), MODEL_APLUS, self.base, dt.datetime(2020, 1, 1))
        for i in range(fm.LIBRARY_KEEP + 3):
            f = self.base / f"f{i}.uf2"
            data = bytearray(fb.prebuilt_uf2(MODEL_APLUS).read_bytes())
            data[32 + 300] = i  # padding: another file, same firmware
            f.write_bytes(data)
            fm.add_file_to_library(fb.check_firmware_file(f, MODEL_APLUS), "aplus", self.base,
                                   dt.datetime(2026, 1, 1, 0, i))
        left = fm.list_library("aplus", self.base)
        self.assertIn(b.entry.uf2, [e.uf2 for e in left])
        self.assertEqual(sum(e.from_file for e in left), fm.LIBRARY_KEEP)

    def test_takes_no_other_files_place(self):
        for i in range(fm.LIBRARY_KEEP):
            f = self.base / f"f{i}.uf2"
            data = bytearray(fb.prebuilt_uf2(MODEL_APLUS).read_bytes())
            data[32 + 300] = i
            f.write_bytes(data)
            fm.add_file_to_library(fb.check_firmware_file(f, MODEL_APLUS), "aplus", self.base, dt.datetime(2026, 1, 1, 0, i))
        bk.keep(self.flash(), MODEL_APLUS, self.base)
        self.assertEqual(sum(e.from_file for e in fm.list_library("aplus", self.base)), fm.LIBRARY_KEEP)

    def test_the_trackball_says_what_runs(self):
        # Ploopy's firmware over Kloopy's: the end of Kloopy's, with its marks, is still in the flash
        entry = bk.keep(self.flash(), MODEL_APLUS, self.base, reported=(0, "")).entry
        self.assertTrue(fb.check_firmware_file(entry.uf2, MODEL_APLUS).recipe_id)
        entry = fm.list_library("aplus", self.base)[0]
        self.assertEqual((entry.meta["recipe_id"], entry.built_at, entry.meta["reported"]), (0, "", True))

    def test_two_reads_must_agree(self):
        flash = self.flash()
        board = mock.Mock()
        board.read_flash.side_effect = [flash, flash]
        self.assertEqual(bk.read_twice(board), flash)
        board.read_flash.side_effect = [flash, flash[:-1] + b"\x00"]
        with self.assertRaisesRegex(pb.PicobootError, "differ"):
            bk.read_twice(board)
        board.read_flash.side_effect = [b"\xff" * pb.FLASH_SIZE] * 2
        with self.assertRaisesRegex(pb.PicobootError, "no firmware"):
            bk.read_twice(board)


if __name__ == "__main__":
    unittest.main()
