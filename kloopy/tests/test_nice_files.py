"""Tap/hold slots in layer files, where a backup is from, news of the firmware, cloud builds over a bad connection."""

import copy
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from tests_support import qt_app  # noqa: E402

from kloopy import backup_origin, cloud_build as cb, firmware_manager as fm, firmware_news as news  # noqa: E402
from kloopy import layer_transfer as lt, profile_library as lib, ring_icons, trackball_names  # noqa: E402
from kloopy.custom_channel import TapHoldSlot  # noqa: E402
from kloopy.devices import MODEL_ADEPT, MODEL_APLUS, MODELS_BY_ID  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402
from kloopy.macros import MacroSlot, MacroStep  # noqa: E402
from kloopy.main_window import MainWindow  # noqa: E402
from kloopy.profiles import Profile, ProfileStore, load_layout_json  # noqa: E402

app = qt_app()
TH = 0x7E4F
M = 0x7700
SERIAL = "0123456789ABCDEF"


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

    def window(self, name="w"):
        win = MainWindow(device=MockPloopyDevice(model=MODELS_BY_ID["aplus"]), store=ProfileStore(base_dir=self.base / name))
        self.addCleanup(app.processEvents)
        self.addCleanup(win.close)
        return win


class TapHoldInLayerFilesTests(Base):
    def file(self):
        """Layer 4 uses slot 3, whose hold runs macro 2 and whose double tap goes to layer 4."""
        win = self.window("from")
        full = win._full_profile("x")
        full.keymap = [list(r) for r in full.keymap]
        full.keymap[4][0] = TH + 2
        full.macros = [MacroSlot() for _ in range(16)]
        full.macros[2] = MacroSlot("Hi", [MacroStep("text", "hi")])
        full.custom_config = copy.deepcopy(full.custom_config)
        full.custom_config.taphold[2] = TapHoldSlot(tap=4, hold=M + 2, double_tap=0x5260 + 4, term_ms=180)
        full.custom_config.taphold[5] = TapHoldSlot(tap=9)  # not used by the layer
        part = lt.make_layer_profile(full, [4])
        self.assertEqual((list(part.layer_taphold), list(part.layer_macros)), ([2], [2]))
        path = self.base / "layer.json"
        path.write_text(json.dumps(part.to_dict()), encoding="utf-8")
        return path

    def test_into_a_free_slot(self):
        part = load_layout_json(self.file())
        mine = [TapHoldSlot(tap=5), TapHoldSlot(), *[TapHoldSlot() for _ in range(6)]]
        keymap = [[1] * 8 for _ in range(8)]
        keymap[0][0] = TH + 1  # empty, but a button points at it
        plan = lt.plan_import(keymap, [MacroSlot("mine", [MacroStep("text", "x")]), MacroSlot()], part, {4: 6},
                              current_taphold=mine)
        self.assertEqual(plan.keymap[6][0], TH + 2)
        self.assertEqual(plan.taphold, {2: TapHoldSlot(tap=4, hold=M + 1, double_tap=0x5260 + 6, term_ms=180)})
        self.assertEqual(list(plan.macros), [1])
        again = lt.plan_import(keymap, [MacroSlot(), MacroSlot("Hi", [MacroStep("text", "hi")])], part, {4: 6},
                               current_taphold=[plan.taphold[2], *mine[1:]])
        self.assertEqual((again.taphold, again.keymap[6][0]), ({}, TH))  # the same one is there already

    def test_no_room_and_no_tap_hold(self):
        part = load_layout_json(self.file())
        keymap = [[1] * 8 for _ in range(8)]
        full = lt.plan_import(keymap, [], part, {4: 4}, current_taphold=[TapHoldSlot(tap=5)] * 8)
        self.assertTrue(any("no empty slot left" in n for n in full.notes))
        none = lt.plan_import(keymap, [MacroSlot()], part, {4: 4})
        self.assertTrue(any("this firmware has none" in n for n in none.notes))
        self.assertEqual((none.macros, none.taphold), ({}, {}))

    def test_through_the_window(self):
        win = self.window("to")
        slots = copy.deepcopy(win._taphold_slots())
        free = next(i for i, s in enumerate(slots) if s.empty)
        self.assertTrue(win._apply_layer_import(load_layout_json(self.file()), {4: 5}, Path("layer.json")))
        self.assertEqual(win.keymap[5][0], TH + free)
        got = win.custom_fw_panel.client.read_all().taphold
        self.assertEqual((got[free].tap, got[free].term_ms), (4, 180))
        self.assertEqual(got[free].double_tap, 0x5260 + 5)
        self.assertEqual([s for i, s in enumerate(got) if i != free], [s for i, s in enumerate(slots) if i != free])


class BackupOriginTests(Base):
    def backup(self, store, serial, label="x"):
        return store.save_full_backup(Profile(name="n", keymap=[[4] * 8] * 8, layer_names=["x"] * 8, device="aplus"), label, serial)

    def test_the_file_doesnt_hold_the_serial_number(self):
        store = ProfileStore(base_dir=self.base)
        trackball_names.put(SERIAL, "Desk", self.base)
        path = self.backup(store, SERIAL)
        text = path.read_text(encoding="utf-8")
        self.assertNotIn(SERIAL, text)
        came = json.loads(text)[backup_origin.FIELD]
        self.assertEqual(came["name"], "Desk")
        self.assertEqual(came, backup_origin.origin(SERIAL, self.base))  # the same every time
        self.assertNotEqual(came["id"], backup_origin.origin("other", self.base)["id"])
        self.assertNotEqual(came["id"], backup_origin.origin(SERIAL, self.base / "elsewhere")["id"])
        self.assertEqual(lib.entries(store, backups=True)[0].trackball, "Desk")
        self.assertNotIn(backup_origin.FIELD, load_layout_json(path).to_dict())
        self.assertNotIn(backup_origin.FIELD, lib.copy_to_profiles(store, path, "Mine").read_text(encoding="utf-8"))

    def test_tidy_up_counts_each_trackball(self):
        store = ProfileStore(base_dir=self.base)
        for serial, n in (("a", 3), ("b", 2), (None, 2)):
            for _ in range(n):
                self.backup(store, serial)
        self.assertEqual(len(lib.old_backups(store, keep=2)), 1)


class IconTests(Base):
    def test_a_backup_brings_kloopys_icons_back(self):
        store = ProfileStore(base_dir=self.base / "old")
        ring_icons.save_choice(4, "kloopy:copy", base_dir=store.base_dir)
        ring_icons.save_choice(5, "app:secret-program", base_dir=store.base_dir)
        ring_icons.save_choice(6, "kloopy:cut", f"{SERIAL}:2", store.base_dir)
        win = self.window("from")
        path = store.save_full_backup(win._full_profile("x"), "x", SERIAL)
        text = path.read_text(encoding="utf-8")
        self.assertNotIn("secret-program", text)
        self.assertNotIn(SERIAL, text)
        got = load_layout_json(path)
        self.assertEqual(got.icons, {"all": {4: "kloopy:copy"}, "2": {6: "kloopy:cut"}})
        new = self.window("to")
        ring_icons.save_choice(4, "kloopy:paste", base_dir=new.store.base_dir)  # chosen here: stays
        self.assertTrue(new._apply_whole_profile(got, "x", "x"))
        choices = ring_icons.load_choices(new.store.base_dir)
        self.assertEqual(choices["all"], {4: "kloopy:paste"})
        self.assertEqual(ring_icons.layer_choices(choices, "aplus", new._names_of), {2: {6: "kloopy:cut"}})
        self.assertEqual(ring_icons.from_backup({"all": {"4": "app:x", "5": "../x"}, "x": {}, "99": {"4": "kloopy:a"}}), {})


class FileTests(Base):
    def test_names_in_any_language_and_a_bom(self):
        store = ProfileStore(base_dir=self.base)
        one, two = (store.save_profile(Profile(name=n, keymap=[[4] * 8] * 8, layer_names=["x"] * 8, device="aplus")) for n in ("Büro", "日本"))
        self.assertEqual((one.stem, two.stem), ("Büro", "日本"))
        self.assertLess(len(store.profile_path("ü" * 300).name.encode()), 200)
        self.assertEqual(store.profile_path("../a/b").parent, store.profiles_dir)
        two.write_bytes(b"\xef\xbb\xbf" + two.read_bytes())
        self.assertEqual(load_layout_json(two).name, "日本")
        self.assertEqual(len(lib.entries(store)), 2)


class NewsTests(unittest.TestCase):
    TEXT = """# Changelog

## 0.9.0 (not released yet)

- **Later** (firmware): no.

## 0.8.0 (2026-12-29)

- **Fixes** (firmware, all of them): x
- **An app thing.** Needs no new firmware (no firmware).

## 0.7.0 (2026-12-27)

- **Colours** (A+, new firmware): x
- **Flicks**
  (firmware): x

## 0.6.0 (2026-12-20)

- **Old** (firmware): x
"""

    def test_between_two_builds(self):
        found = news.parse(self.TEXT)
        self.assertEqual([t for _v, _d, t, _m in found], ["Fixes", "Colours", "Flicks", "Old"])
        got = lambda *a, m=MODEL_APLUS: news.between(m, *a, entries=found)  # noqa: E731
        self.assertEqual(got("2026-12-20 10:00", "2026-12-28 10:00"), ["Fixes", "Colours", "Flicks"])
        self.assertEqual(got("2026-12-20", "2026-12-26"), ["Colours", "Flicks"])
        self.assertEqual(got("2026-12-20", "2026-12-26", m=MODEL_ADEPT), ["Flicks"])
        self.assertEqual(got("2026-12-28", "2026-12-28"), [])
        self.assertEqual(got("2026-12-28", "2026-12-20"), [])  # going back
        self.assertEqual(got("", "2026-12-28"), [])

    def test_the_real_changelog(self):
        self.assertIn("Long flicks", [t for _v, _d, t, _m in news._entries()])


class CloudConnectionTests(unittest.TestCase):
    def wait(self, codes, answers):
        """codes: what "gh run watch" ends with; answers: what the run says, or an error."""
        codes, answers = iter(codes), iter(answers)

        def gh(*args):
            a = next(answers)
            if isinstance(a, str):
                raise SystemExit(a)
            return json.dumps(a)

        with mock.patch.object(cb.subprocess, "run", lambda *a, **k: mock.Mock(returncode=next(codes))), \
                mock.patch.object(cb, "_gh", gh), mock.patch.object(cb.time, "sleep"), mock.patch("builtins.print"):
            return cb.wait_for("9", "a/b")

    def test_a_dropped_connection_is_not_a_failed_build(self):
        lost = "gh run view failed: error connecting to api.github.com"
        going, good, bad = ({"status": "in_progress", "conclusion": ""}, {"status": "completed", "conclusion": "success"},
                            {"status": "completed", "conclusion": "failure"})
        self.assertTrue(self.wait([1, 0], [lost, lost, going]))
        self.assertTrue(self.wait([1], [good]))
        self.assertFalse(self.wait([1], [bad]))
        with self.assertRaises(SystemExit):
            self.wait([1], [lost] * 100)
        with self.assertRaises(SystemExit):
            self.wait([1], ["gh run view failed: HTTP 404: Not Found"])

    def test_cancel_stops_the_run(self):
        cmd = ["python", "-m", "kloopy.cloud_build", "--repo", "a/b", "--recipe", "{}"]
        with mock.patch.object(fm.subprocess, "run", return_value=mock.Mock(returncode=0)) as run:
            self.assertFalse(fm.stop_cloud_build(cmd, "Starting the cloud build in a/b …"))
            run.assert_not_called()
            self.assertTrue(fm.stop_cloud_build(cmd, "Build running: https://github.com/a/b/actions/runs/77"))
        self.assertEqual(run.call_args[0][0], ["gh", "run", "cancel", "77", "-R", "a/b"])


if __name__ == "__main__":
    unittest.main()
