"""The list of firmware on this computer, what may be tidied away, what to go back to, and what would change."""

import datetime as dt
import json
import os
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import safe_env  # noqa: E402,F401  before kloopy
from test_flash_steps import uf2  # noqa: E402
from tests_support import shipped  # noqa: E402
from kloopy import firmware_builder as fb, firmware_list as fl, firmware_log as log, firmware_manager as fm  # noqa: E402
from kloopy import firmware_variants as fv  # noqa: E402
from kloopy.custom_channel import CustomChannelClient  # noqa: E402
from kloopy.devices import MODEL_APLUS, MODELS_BY_ID  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402

NOW = dt.datetime(2026, 12, 28, 12, 0)
STANDARD = fv.variants_for("aplus")[0].recipe("aplus")


def telemetry(recipe_id=STANDARD.recipe_id, day="2026-12-20", clock="10:00", **kw):
    dev = MockPloopyDevice(model=MODEL_APLUS, **kw)
    dev.recipe_id, dev.build_date, dev.build_time = recipe_id, day, clock
    return CustomChannelClient(dev.xfer).probe_telemetry()


class ListCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name) / "s"
        p = mock.patch.object(fm, "default_config_dir", lambda: self.base)
        p.start()
        self.addCleanup(p.stop)
        self.files = Path(tmp.name)
        self.n = 0

    def path(self, text=b"x", name="a.uf2"):
        p = self.files / name
        p.write_bytes(uf2(pid=0x81DB, recipe=zlib.crc32(text)))
        return p

    def keep(self, i, source=fm.FROM_FILE, **more):
        self.n += 1
        found = fb.check_firmware_file(self.path(b"file %d" % i), MODEL_APLUS)
        return fm.add_file_to_library(found, "aplus", self.base, NOW + dt.timedelta(minutes=self.n), source=source, **more)

    def build(self, i, name="Mine"):
        self.n += 1
        return fm.add_to_library(self.path(b"build %d" % i), fm.Recipe(name, "aplus"), "local", self.base, "abc",
                                 NOW + dt.timedelta(minutes=self.n))

    def flash(self, sha, serial="E1", tel=None, name="", file="a.uf2"):
        self.n += 1
        return log.record("aplus", serial, file, sha, log.FILE, tel, name, self.base, NOW + dt.timedelta(minutes=self.n))

    def kept(self):
        return {e.meta["uf2_sha256"] for e in fm.list_library("aplus", self.base)}

    def rows(self, installed=None, tel=None):
        return fl.rows(MODEL_APLUS, installed, tel, self.base)


class RowTests(ListCase):
    def test_every_kind_in_its_place(self):
        self.keep(1, fm.FROM_TRACKBALL, settings=True)
        self.build(1, "Evening")
        self.keep(2)
        self.keep(3, fm.FROM_READY, title="Standard")
        found = self.rows()
        ready = len(shipped("aplus"))
        self.assertEqual([r.kind for r in found], [fl.READY] * (ready + 1) + [fl.FILE, fl.BUILD, fl.BACKUP])
        self.assertEqual([r.title for r in found[ready:]], ["Standard", "a.uf2", "Evening", "Backup, 2026-12-28 12:01"])
        self.assertEqual(found[0].entry, None)
        self.assertEqual(len({r.key for r in found}), len(found))
        self.assertIn(fl.EXPERIMENTAL, found[1].marks)

    def test_a_copy_of_what_still_ships_is_not_shown_twice(self):
        ready = fb.prebuilt_uf2(MODEL_APLUS)
        fm.add_file_to_library(fb.check_firmware_file(ready, MODEL_APLUS), "aplus", self.base, source=fm.FROM_READY)
        self.assertEqual(len(self.rows()), len(shipped("aplus")))

    def test_the_marks(self):
        old, same = telemetry(day="2026-12-01"), self.rows()[0].built
        self.assertIn(fl.NEWER, self.rows(tel=old)[0].marks)
        self.assertEqual(fl.update(self.rows(tel=old)).key, "variant:standard")
        self.assertIsNone(fl.update(self.rows()))
        day, _, clock = same.partition(" ")
        now = self.rows(tel=telemetry(day=day, clock=clock))
        self.assertEqual([fl.ON in r.marks for r in now], [True] + [False] * (len(now) - 1))
        self.assertIsNone(fl.update(now))
        future = self.rows(tel=telemetry(day="2099-01-01"))
        self.assertFalse([r for r in future if {fl.ON, fl.NEWER} & set(r.marks)])

    def test_the_flash_record_says_which_file(self):
        """Two files of one build can't be told apart by what the trackball reports."""
        a, b = self.keep(1), self.keep(2)
        tel = telemetry(0x1234)
        self.flash(b.meta["uf2_sha256"], tel=tel)
        found = self.rows(log.installed("aplus", "E1", tel, self.base), tel)
        self.assertEqual([r.entry.uf2 for r in found if fl.ON in r.marks], [b.uf2])
        self.assertNotEqual(a.uf2, b.uf2)

    def test_add_a_file(self):
        key = fl.add_file(self.path(b"new"), MODEL_APLUS, self.base)
        self.assertIn(key, [r.key for r in self.rows()])
        self.assertEqual(fl.add_file(self.path(b"new", "again.uf2"), MODEL_APLUS, self.base), key)
        self.assertEqual(fl.add_file(fb.prebuilt_uf2(MODEL_APLUS), MODEL_APLUS, self.base), "variant:standard")
        self.assertEqual(len(self.kept()), 1)
        with self.assertRaisesRegex(ValueError, "Nano 2"):
            fl.add_file(self.path(b"new"), MODELS_BY_ID["nano2"], self.base)


class TidyingTests(ListCase):
    def test_pinned_ones_stay_and_do_not_count(self):
        first = self.keep(0)
        fm.update_entry(first, pinned=True, title="Good", note="works")
        for i in range(1, fm.LIBRARY_KEEP + 3):
            self.keep(i)
        entries = fm.list_library("aplus", self.base)
        self.assertEqual(len(entries), fm.LIBRARY_KEEP + 1)
        kept, = [e for e in entries if e.pinned]
        self.assertEqual((kept.title, kept.note, kept.name), ("Good", "works", "a.uf2"))
        fm.update_entry(kept, pinned=False, title="")
        self.assertEqual((kept.title, "pinned" in json.loads(kept.meta_path.read_text())), ("a.uf2", False))

    def test_three_copies_of_ready_made(self):
        for i in range(6):
            self.keep(i, fm.FROM_READY)
        self.build(1)
        self.keep(9)
        entries = fm.list_library("aplus", self.base)
        self.assertEqual(sum(e.from_ready for e in entries), fm.READY_KEEP)
        self.assertEqual(len(entries), fm.READY_KEEP + 2)

    def test_what_a_trackball_may_go_back_to_stays(self):
        a, b, c = (self.keep(i, fm.FROM_READY).meta["uf2_sha256"] for i in range(3))
        for sha, serial in ((c, "E1"), (a, "E1"), (b, "E1"), (b, "E1"), (a, "E2")):
            self.flash(sha, serial)
        self.assertEqual(log.to_keep(self.base), {a, b})
        for i in range(10, 15):
            self.keep(i, fm.FROM_READY)
        self.assertLessEqual({a, b}, self.kept())
        self.assertNotIn(c, self.kept())

    def test_backups_always_stay(self):
        for i in range(fm.LIBRARY_KEEP + 3):
            self.keep(i, fm.FROM_TRACKBALL)
        self.assertEqual(len(self.kept()), fm.LIBRARY_KEEP + 3)


class PreviousTests(ListCase):
    def before(self, tel=None, serial="E1"):
        found = log.installed("aplus", serial, tel, self.base)
        return fl.previous(MODEL_APLUS, serial, found, self.rows(found, tel), self.base)

    def test_back_and_forth(self):
        a, b = self.keep(1), self.keep(2, title="Second")
        self.assertIsNone(self.before())
        self.flash(a.meta["uf2_sha256"])
        self.assertIsNone(self.before())  # nothing before it
        self.flash(b.meta["uf2_sha256"])
        self.flash(b.meta["uf2_sha256"])  # again: still a
        self.assertEqual(self.before().row.entry.uf2, a.uf2)
        self.flash(a.meta["uf2_sha256"])
        self.assertEqual(self.before().name, "Second")
        self.assertIsNone(self.before(serial="E2"))
        self.assertIsNone(self.before(serial=None))

    def test_flashed_elsewhere_since(self):
        a = self.keep(1)
        self.flash(a.meta["uf2_sha256"], tel=telemetry(0x1234))
        self.assertEqual(self.before(telemetry(0x9999)).row.entry.uf2, a.uf2)

    def test_the_file_is_gone(self):
        self.flash("0" * 64, name="Standard")
        self.flash("1" * 64)
        gone = self.before()
        self.assertEqual((gone.row, gone.name), (None, "Standard"))


class CompareTests(ListCase):
    def recipe(self, **options):
        return fm.Recipe("Mine", "aplus", options=options)

    def compare(self, tel, recipe, built="2026-12-28 10:00", macros=None):
        return fl.compare(MODEL_APLUS, tel, recipe, built, macros)

    def test_what_differs(self):
        found = self.compare(telemetry(), self.recipe(layer_gestures=True, nkro=True, tapping_term=300))
        self.assertEqual(found.changes, ["Double-tap window: 200 ms → 300 ms", "N-key rollover: off → on",
                                         "Gestures per layer: off → on"])
        self.assertEqual(found.warnings, [])

    def test_the_same_options(self):
        for built, says in (("2026-12-28 10:00", ", newer"), ("2026-12-01", ", older"), ("", ""),
                            ("2026-12-20", ", built on the same day"), ("2026-12-20 10:00", ", built at the same time")):
            self.assertEqual(self.compare(telemetry(), STANDARD, built).changes, ["The same build options" + says])

    def test_fewer_layers(self):
        for n, text in ((7, "Layer 7 is"), (4, "Layers 4 to 7 are")):
            self.assertIn(text, self.compare(telemetry(), self.recipe(layer_count=n)).warnings[0])

    def test_room_for_macros(self):
        """8 cells on 8 layers take 128 bytes, more settings 224."""
        for options, room in (({"layer_gestures": True}, 872), ({"layer_gestures": True, "more_settings": True}, 648),
                              ({"layer_count": 4}, 1064)):
            fits = self.compare(telemetry(), self.recipe(**options), macros=lambda r=room: (r, 1000)).warnings
            self.assertFalse([w for w in fits if "macros" in w])
            tight = self.compare(telemetry(), self.recipe(**options), macros=lambda r=room: (r + 1, 1000)).warnings
            self.assertIn(f"has room for {room}.", tight[-1])

    def test_an_unknown_recipe_on_the_trackball(self):
        """What it reports itself is compared, the rest isn't guessed."""
        found = self.compare(telemetry(0x1234), self.recipe(tapping_term=300, layer_gestures=True))
        self.assertEqual(found.changes, ["Gestures per layer: off → on"])

    def test_nothing_to_compare(self):
        stock = fm.Recipe("Ploopy", "aplus", fm.KIND_STOCK, {})
        for tel, recipe in ((None, STANDARD), (telemetry(), None), (telemetry(), stock)):
            self.assertEqual(self.compare(tel, recipe), fl.Comparison())
        self.assertFalse(fl.running_options(MODEL_APLUS, SimpleNamespace(
            recipe_id=0, build_flags=None, build_layer_count=None, caps2=None, caps3=None)))


if __name__ == "__main__":
    unittest.main()
