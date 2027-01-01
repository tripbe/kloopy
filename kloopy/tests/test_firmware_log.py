"""What was flashed (firmware_log.py), files kept in the library, and the build time in firmware files."""

import datetime as dt
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import firmware_builder as fb, firmware_log as log, firmware_manager as fm  # noqa: E402
from kloopy.custom_channel import CustomChannelClient  # noqa: E402
from kloopy.devices import MODEL_APLUS  # noqa: E402
from kloopy.firmware_variants import uf2_built  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402

NOW = dt.datetime(2026, 12, 26, 23, 50)


def tel(recipe_id=0x11, date="2026-12-26", time="23:43"):
    return SimpleNamespace(recipe_id=recipe_id, build_date=date, build_time=time)


def uf2(payload: bytes) -> bytes:
    payload += bytes(-len(payload) % 256)
    n = len(payload) // 256
    return b"".join(
        struct.pack("<8I", 0x0A324655, 0x9E5D5157, 0x2000, 0x10000000 + i * 256, 256, i, n, 0xE48BFF56)
        + payload[i * 256:(i + 1) * 256].ljust(476, b"\0") + struct.pack("<I", 0x0AB16F30) for i in range(n))


class Folder(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)


class LogTests(Folder):
    def flash(self, t, serial="E1", file="/home/x/my.uf2"):
        return log.record("aplus", serial, file, "ab", log.FILE, t, base=self.base, now=NOW)

    def status(self, t, serial="E1"):
        return log.installed("aplus", serial, t, self.base).status

    def test_the_very_build(self):
        self.assertEqual(self.status(tel()), log.UNKNOWN)
        self.flash(tel())
        found = log.installed("aplus", "E1", tel(), self.base)
        self.assertEqual((found.status, found.flashed.file, found.flashed.when), (log.SURE, "my.uf2", "2026-12-26 23:50"))
        self.assertNotIn("/home/x", (self.base / log.FILE_NAME).read_text())

    def test_something_else_since(self):
        self.flash(tel())
        for t in (tel(time="22:41"), tel(recipe_id=0x12), tel(date="2026-12-27"), None):
            self.assertEqual(self.status(t), log.OTHER, t)

    def test_firmware_that_says_less(self):
        self.flash(tel(time=""))
        self.assertEqual(self.status(tel(time="")), log.LIKELY)
        self.flash(None)  # Ploopy's own
        self.assertEqual(self.status(None), log.LIKELY)
        self.assertEqual(self.status(tel()), log.OTHER)

    def test_each_trackball_has_its_own(self):
        self.flash(tel(), "E1", "one.uf2")
        self.flash(tel(), "", "two.uf2")
        self.assertEqual(self.status(tel(), "E2"), log.UNKNOWN)
        self.assertEqual([f.file for f in log.history("aplus", "", self.base)], ["two.uf2"])

    def test_history_is_limited_and_survives_a_broken_file(self):
        for i in range(log.KEEP + 3):
            self.flash(tel(), file=f"{i}.uf2")
        names = [f.file for f in log.history("aplus", "E1", self.base)]
        self.assertEqual((len(names), names[0]), (log.KEEP, f"{log.KEEP + 2}.uf2"))
        (self.base / log.FILE_NAME).write_text("{broken")
        self.assertEqual(self.status(tel()), log.UNKNOWN)
        self.flash(tel())
        self.assertEqual(self.status(tel()), log.SURE)


class BuildTimeTests(Folder):
    def test_in_the_file(self):
        self.assertEqual(uf2_built(uf2(b"x" * 250 + b"KLBD2026-12-26-23:43:10\0")), "2026-12-26 23:43")  # across blocks
        self.assertEqual(uf2_built(uf2(b"KLBD but no date")), "")

    def test_reported(self):
        dev = MockPloopyDevice(model=MODEL_APLUS, simulate_custom_firmware=True)
        dev.build_date = "2026-12-26"
        t = CustomChannelClient(dev.xfer).probe_telemetry()
        self.assertEqual((t.build_date, t.build_time), ("2026-12-26", ""))
        for time in ("23:43", "00:00"):
            dev.build_time = time
            self.assertEqual(CustomChannelClient(dev.xfer).probe_telemetry().build_time, time)


class KeptFilesTests(Folder):
    def add(self, name, text, now=NOW):
        path = self.base / name
        path.write_bytes(uf2(text))
        return fm.add_file_to_library(fb.check_firmware_file(path, MODEL_APLUS), "aplus", self.base, now)

    def test_keeps_a_copy_once(self):
        e = self.add("nice.uf2", b"KLBD2026-12-01-10:00:00")
        (self.base / "nice.uf2").unlink()
        self.assertTrue(e.uf2.is_file())
        self.assertEqual((e.name, e.built_at, e.from_file, e.recipe), ("nice.uf2", "2026-12-01 10:00", True, None))
        self.assertIn("nice.uf2", e.summary())
        self.assertEqual(self.add("again.uf2", b"KLBD2026-12-01-10:00:00").uf2, e.uf2)
        self.assertEqual(len(fm.list_library("aplus", self.base)), 1)

    def test_a_changed_file_is_refused(self):
        path = self.base / "a.uf2"
        path.write_bytes(uf2(b"one"))
        found = fb.check_firmware_file(path, MODEL_APLUS)
        path.write_bytes(uf2(b"two"))
        with self.assertRaises(ValueError):
            fm.add_file_to_library(found, "aplus", self.base)

    def test_files_do_not_push_out_own_builds(self):
        built = self.base / "built.uf2"
        built.write_bytes(uf2(b"mine"))
        fm.add_to_library(built, fm.Recipe("Mine", "aplus"), "local", self.base, "abc", NOW - dt.timedelta(days=9))
        for i in range(fm.LIBRARY_KEEP + 2):
            self.add(f"{i}.uf2", b"file %d" % i, NOW + dt.timedelta(minutes=i))
        entries = fm.list_library("aplus", self.base)
        self.assertEqual(sum(e.from_file for e in entries), fm.LIBRARY_KEEP)
        self.assertEqual([e.recipe.name for e in entries if not e.from_file], ["Mine"])


if __name__ == "__main__":
    unittest.main()
