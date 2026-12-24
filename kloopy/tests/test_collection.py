"""The Kloopy collection and the import window's list."""

import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication

from kloopy import collection as c
from kloopy import github_dialog as gd
from kloopy import github_files as gh
from kloopy.devices import MODELS_BY_ID, with_gesture_cells
from kloopy.preset_preview import PreviewContext
from kloopy.profiles import ProfileStore, load_layout_json

APLUS = MODELS_BY_ID["aplus"]
PRESETS = Path(__file__).resolve().parents[2] / "presets"


def paths(model, system, **kw):
    return {(g, x.label): x for g, rows in c.choices(c.bundled(), model, system, **kw).items() for x in rows}


class CollectionTests(unittest.TestCase):
    def test_index_is_up_to_date(self):
        self.assertEqual(c.INDEX.read_text(encoding="utf-8"), c.build(PRESETS),
                         "run: python -m kloopy.collection build")

    def test_picks_the_file_for_system_trackball_and_firmware(self):
        vlc = (c.APPS, "VLC")
        self.assertEqual(paths(APLUS, c.LINUX)[vlc].item.path, "apps/vlc-linux-aplus.json")
        self.assertEqual(paths(with_gesture_cells(APLUS), c.WINDOWS)[vlc].item.path,
                         "apps/vlc-windows-aplus-gestures.json")
        self.assertEqual(paths(with_gesture_cells(APLUS), c.LINUX)[(c.APPS, "Kdenlive")].item.path,
                         "apps/kdenlive-linux-aplus.json")  # no gesture version: the other one
        nano = paths(MODELS_BY_ID["nano2"], c.MACOS)[vlc]
        self.assertEqual((nano.item.path, nano.needs_gestures), ("apps/vlc-macos-nano2.json", True))
        self.assertFalse(paths(with_gesture_cells(MODELS_BY_ID["nano2"]), c.MACOS)[vlc].needs_gestures)

    def test_every_app_file_can_be_reached(self):
        seen = {x.item.path for m in MODELS_BY_ID.values() for model in (m, with_gesture_cells(m))
                for s in c.SYSTEMS for x in paths(model, s).values()}
        self.assertEqual({i.path for i in c.bundled()} - seen, set())

    def test_search_and_all_systems(self):
        self.assertEqual({k[1] for k in paths(APLUS, None, search="vlc")},
                         {"VLC · Linux", "VLC · Windows", "VLC · macOS"})
        self.assertIn((c.APPS, "VLC · Ploopy Adept"), paths(APLUS, c.LINUX, this_device=False))

    def test_bad_entries_are_left_out(self):
        good = {"path": "apps/a.json", "title": "A", "group": c.APPS}
        bad = [{**good, "path": p} for p in ("../x.json", "/etc/x.json", "a/b/c.json", "https://x/y.json", 5)]
        text = json.dumps({"schema": c.SCHEMA, "files": [good, None, *bad, {**good, "title": 1}]})
        self.assertEqual([i.path for i in c.parse(text)], ["apps/a.json"])
        with self.assertRaises(ValueError):
            c.parse("[]")

    def test_installed_app_downloads_from_the_repo(self):
        urls = []

        def opener(req):
            urls.append(req.full_url)
            raise OSError("offline")

        item = next(i for i in c.bundled() if i.path == "apps/vlc-linux-aplus.json")
        with mock.patch.object(c, "local_root", return_value=None):
            with self.assertRaises(gh.GitHubError):
                c.load(item, opener)
        with self.assertRaises(gh.GitHubError):
            c.newest(opener)
        self.assertEqual(urls, [
            "https://raw.githubusercontent.com/tripbe/kloopy/main/presets/apps/vlc-linux-aplus.json",
            "https://raw.githubusercontent.com/tripbe/kloopy/main/kloopy/kloopy/data/collection.json"])


class ImportListTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = ProfileStore(base_dir=Path(tmp.name))
        self.dlg = gd.GitHubFilesDialog(lambda: PreviewContext(model=APLUS, system=c.LINUX), store=self.store)
        self.addCleanup(self.dlg.close)

    def labels(self):
        lst = self.dlg.lst_files
        return [lst.item(i).text().strip() for i in range(lst.count())]

    def show(self, key):
        self.dlg.cmb_source.setCurrentIndex(self.dlg.cmb_source.findData(key))

    def pick(self, label):
        row = self.labels().index(label)
        self.dlg.lst_files.setCurrentRow(row)
        end = time.monotonic() + 5
        while self.dlg._current is None and time.monotonic() < end:
            self.app.processEvents()
            time.sleep(0.005)
        return self.dlg.lst_files.item(row)

    def test_opens_with_the_collection_and_an_app_goes_to_the_preview(self):
        self.assertEqual(self.labels()[:3], ["Apps", "Kdenlive", "VLC"])
        self.assertTrue(self.dlg.github_row.isHidden())
        got = []
        self.dlg.importProfile.connect(lambda n, d: got.append(n))
        item = self.pick("VLC")
        self.assertIn("VLC", self.dlg._current.title)
        self.dlg.lst_files.itemActivated.emit(item)
        self.assertEqual(got, ["vlc-linux-aplus.json"])

    def test_own_profiles_and_backups(self):
        prof = load_layout_json(PRESETS / "demo" / "kde-aplus.json", expected_model=APLUS)
        self.store.save_profile(prof)
        self.store.save_full_backup(prof, "pre_import_vlc")
        self.show(gd.MY_PROFILES)
        self.assertEqual(self.labels(), [prof.name])
        self.show(gd.BACKUPS)
        self.assertEqual(len(self.labels()), 1)
        self.assertRegex(self.labels()[0], r"^\d{4}-\d\d-\d\d \d\d:\d\d · before importing vlc$")
        self.pick(self.labels()[0])
        self.assertTrue(self.dlg.btn_import.isEnabled())

    def test_a_late_download_is_ignored(self):
        self.dlg._rows[0].load = lambda: (time.sleep(0.15), ("old.json", b"{}"))[1]
        self.dlg.lst_files.setCurrentRow(1)
        self.pick("VLC")
        end = time.monotonic() + 0.4
        while time.monotonic() < end:
            self.app.processEvents()
            time.sleep(0.01)
        self.assertEqual(self.dlg._current_name, "vlc-linux-aplus.json")

    def test_newer_list_from_github_and_offline(self):
        self.dlg._newer_collection(gh.GitHubError("no network"))
        self.assertIn("came with Kloopy", self.dlg.lbl_status.text())
        self.assertIn("VLC", self.labels())
        self.dlg._newer_collection([c.Item("apps/new.json", "New app", c.APPS)])
        self.assertEqual(self.labels(), ["Apps", "New app"])

    def test_headings_cannot_be_picked(self):
        self.assertFalse(self.dlg.lst_files.item(0).flags() & Qt.ItemFlag.ItemIsSelectable)


if __name__ == "__main__":
    unittest.main()
