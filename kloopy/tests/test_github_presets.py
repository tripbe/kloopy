"""Tests for github_files (fake network), preset_preview, user presets and the dialog."""

import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from kloopy import github_files as gh  # noqa: E402
from kloopy import macro_presets as mp  # noqa: E402
from kloopy import preset_preview as pp  # noqa: E402
from kloopy.devices import MODELS_BY_ID  # noqa: E402

PRESETS_FILE = mp.PRESETS_FILE.read_bytes()
SMALL_PRESETS = json.dumps({
    "schema": mp.PRESETS_SCHEMA, "title": "Tiny",
    "macros": [{"name": "Hi", "items": [["text", "hi\n"]]}],
    "taphold": [{"name": "Mid", "tap": "MS_BTN3", "hold": "KC_LCTL", "use": True}],
}).encode()
APLUS_PROFILE = json.dumps({
    "schema": "kloopy-profile-v1", "device": "aplus", "name": "Demo layout",
    "layers": [{"name": "Base", "keys": ["MS_BTN1", "MS_BTN4", "MS_BTN5", "PKC_DRAG_SCROLL",
                                         "MS_BTN2", "MS_BTN3", "PKC_TH_0", "TG(2)"]}],
    "macros": [{"name": "Sign", "steps": [{"kind": "text", "value": "Cheers, Tony!"}]}],
}).encode()


class FakeResponse(io.BytesIO):
    def __init__(self, body: bytes, headers=None):
        super().__init__(body)
        self.headers = headers or {}


def http_error(code, headers=None):
    return urllib.error.HTTPError("https://api.github.com/x", code, "err", headers or {}, None)


class SourceTests(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(gh.parse_source("tripbe/kloopy@main:presets"), gh.Source("tripbe", "kloopy", "main", "presets"))
        self.assertEqual(gh.parse_source("a/b"), gh.Source("a", "b"))
        self.assertEqual(gh.parse_source("a/b:x/y/"), gh.Source("a", "b", "", "x/y"))
        self.assertEqual(str(gh.parse_source(gh.DEFAULT_SOURCE)), gh.DEFAULT_SOURCE)
        for bad in ("", "kloopy", "a/b:../etc", "https://github.com/a/b"):
            with self.assertRaises(gh.GitHubError):
                gh.parse_source(bad)

    def test_parse_rejects_odd_names(self):
        """Security review finding 6: no '.'/'..' repo, no URL tricks in ref or path."""
        for bad in ("a/..", "a/.", "a/b@..", "a/b@-x", "a/b@main?x", "a/b@main#x", "a/b@ma..in",
                    "a/b:x?y", "a/b:x#y", "a/b:x%2e"):
            with self.assertRaises(gh.GitHubError, msg=bad):
                gh.parse_source(bad)
        self.assertEqual(gh.parse_source("a/b@feature/x").ref, "feature/x")

    def test_web_url_is_quoted(self):
        src = gh.Source("a", "b", "main", "my presets")
        self.assertEqual(src.web_url, "https://github.com/a/b/tree/main/my%20presets")


class ListingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cache = Path(self.tmp.name)
        self.src = gh.Source("o", "r", "main", "presets")
        self.listing = [
            {"type": "file", "name": "b.json", "path": "presets/b.json", "size": 10,
             "download_url": "https://raw.githubusercontent.com/o/r/main/presets/b.json"},
            {"type": "file", "name": "a.JSON", "path": "presets/a.JSON", "size": 10,
             "download_url": "https://raw.githubusercontent.com/o/r/main/presets/a.JSON"},
            {"type": "file", "name": "README.md", "path": "presets/README.md", "size": 1},
            {"type": "dir", "name": "more.json", "path": "presets/more.json"},
        ]

    def test_lists_json_files_and_caches_with_etag(self):
        seen = []

        def opener(req):
            seen.append(req)
            return FakeResponse(json.dumps(self.listing).encode(), {"ETag": '"abc"'})

        files = gh.list_json_files(self.src, subfolders=False, opener=opener, cache=self.cache)
        self.assertEqual([f.name for f in files], ["a.JSON", "b.json"])
        req = seen[0]
        self.assertEqual(req.full_url, "https://api.github.com/repos/o/r/contents/presets?ref=main")
        self.assertEqual(req.get_header("User-agent"), "kloopy")

        def not_modified(req):
            self.assertEqual(req.get_header("If-none-match"), '"abc"')
            raise http_error(304)

        self.assertEqual(len(gh.list_json_files(self.src, subfolders=False, opener=not_modified, cache=self.cache)), 2)

    def test_rate_limit(self):
        def limited(req):
            raise http_error(403, {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1767225600"})

        with self.assertRaises(gh.GitHubError) as cm:
            gh.list_json_files(self.src, subfolders=False, opener=limited, cache=self.cache)
        self.assertIn("limit", str(cm.exception))
        # with a cached listing it still answers
        gh.list_json_files(self.src, subfolders=False, opener=lambda r: FakeResponse(json.dumps(self.listing).encode()),
                           cache=self.cache)
        self.assertEqual(len(gh.list_json_files(self.src, subfolders=False, opener=limited, cache=self.cache)), 2)

    def test_not_found_and_offline(self):
        with self.assertRaises(gh.GitHubError) as cm:
            gh.list_json_files(self.src, subfolders=False, opener=lambda r: (_ for _ in ()).throw(http_error(404)), cache=self.cache)
        self.assertIn("Not found", str(cm.exception))

        def offline(req):
            raise urllib.error.URLError("no network")

        with self.assertRaises(gh.GitHubError):
            gh.list_json_files(self.src, subfolders=False, opener=offline, cache=self.cache)

    def test_subfolders_one_level(self):
        listings = {
            "presets": [
                {"type": "file", "name": "a.json", "path": "presets/a.json", "size": 1,
                 "download_url": "https://raw.githubusercontent.com/o/r/main/presets/a.json"},
                {"type": "dir", "name": "layers", "path": "presets/layers"},
                {"type": "dir", "name": "demo", "path": "presets/demo"},
            ],
            "presets/layers": [
                {"type": "file", "name": "vim.json", "path": "presets/layers/vim.json", "size": 1,
                 "download_url": "https://raw.githubusercontent.com/o/r/main/presets/layers/vim.json"},
                {"type": "dir", "name": "deeper", "path": "presets/layers/deeper"},
            ],
            "presets/demo": [
                {"type": "file", "name": "kde-aplus.json", "path": "presets/demo/kde-aplus.json", "size": 1,
                 "download_url": "https://raw.githubusercontent.com/o/r/main/presets/demo/kde-aplus.json"},
            ],
        }
        asked = []

        def opener(req):
            path = req.full_url.split("/contents/")[1].split("?")[0]
            asked.append(path)
            return FakeResponse(json.dumps(listings[path]).encode())

        files = gh.list_json_files(self.src, opener=opener, cache=self.cache)
        self.assertEqual([(f.folder, f.name) for f in files],
                         [("", "a.json"), ("demo", "kde-aplus.json"), ("layers", "vim.json")])
        self.assertEqual(asked, ["presets", "presets/demo", "presets/layers"])  # not "deeper"


class DownloadTests(unittest.TestCase):
    def test_only_github_hosts(self):
        for url in ("http://raw.githubusercontent.com/x.json", "https://evil.example/x.json",
                    "https://raw.githubusercontent.com.evil.example/x.json", "file:///etc/passwd"):
            f = gh.RemoteFile("x.json", "x.json", 1, url)
            with self.assertRaises(gh.GitHubError):
                gh.download(f, opener=lambda r: FakeResponse(b"{}"))

    def test_size_cap(self):
        f = gh.RemoteFile("x.json", "x.json", 10, "https://raw.githubusercontent.com/o/r/m/x.json")
        big = b" " * (gh.MAX_FILE_BYTES + 1)
        with self.assertRaises(gh.GitHubError):
            gh.download(f, opener=lambda r: FakeResponse(big))
        self.assertEqual(gh.download(f, opener=lambda r: FakeResponse(b"{}")), b"{}")
        with self.assertRaises(gh.GitHubError):
            gh.download(gh.RemoteFile("x.json", "x.json", gh.MAX_FILE_BYTES + 1, f.download_url))

    def test_redirects_are_not_followed(self):
        handler = gh._NoRedirect()
        req = mock.Mock(full_url="https://raw.githubusercontent.com/x")
        with self.assertRaises(urllib.error.HTTPError):
            handler.redirect_request(req, None, 302, "Found", {}, "https://evil.example/")


class PreviewTests(unittest.TestCase):
    def ctx(self, **kw):
        base = dict(model=MODELS_BY_ID["aplus"], custom_fw=True, taphold=True, macro_buffer=3600,
                    system="Windows", us_layout=False)
        base.update(kw)
        return pp.PreviewContext(**base)

    def test_presets_file(self):
        pv = pp.preview(PRESETS_FILE, "presets.json", self.ctx())
        self.assertEqual(pv.kind, pp.KIND_PRESETS)
        self.assertIn("Search selection on the web", pv.html)
        self.assertIn("Demo set", pv.html)
        # US-layout text warning, since "Hello from Kloopy!" has y and !
        self.assertTrue(any("US keyboard layout" in w for w in pv.warnings))
        self.assertFalse(any("US keyboard" in w for w in pp.preview(PRESETS_FILE, "p", self.ctx(us_layout=True)).warnings))

    def test_presets_without_taphold_firmware(self):
        pv = pp.preview(SMALL_PRESETS, "tiny.json", self.ctx(taphold=False))
        self.assertTrue(any("tap/hold" in w.lower() for w in pv.warnings))
        self.assertEqual(pv.title, "Tiny")

    def test_profile(self):
        pv = pp.preview(APLUS_PROFILE, "demo.json", self.ctx())
        self.assertEqual(pv.kind, pp.KIND_PROFILE)
        self.assertEqual(pv.profile.name, "Demo layout")
        self.assertIn("PKC_DRAG_SCROLL", pv.html)
        self.assertTrue(any("US keyboard layout" in w for w in pv.warnings))  # y and ! move on QWERTZ

    def test_profile_warnings(self):
        pv = pp.preview(APLUS_PROFILE, "demo.json", self.ctx(model=MODELS_BY_ID["nano2"]))
        self.assertTrue(any("is selected" in w for w in pv.warnings))
        pv = pp.preview(APLUS_PROFILE, "demo.json", self.ctx(custom_fw=False, taphold=False))
        self.assertTrue(any("stock firmware" in w for w in pv.warnings))
        pv = pp.preview(APLUS_PROFILE, "demo.json", self.ctx(taphold=False))
        self.assertTrue(any("tap/hold" in w for w in pv.warnings))

    def test_legacy_profile_and_via_layout(self):
        legacy = json.dumps({"schema": "ploopy-aplus-profile-v1", "name": "Old",
                             "layers": [{"name": "L0", "keys": ["MS_BTN1"] * 8}]}).encode()
        self.assertEqual(pp.preview(legacy, "old.json", self.ctx()).kind, pp.KIND_PROFILE)
        via = json.dumps({"name": "VIA", "vendorProductId": 0, "layers": [["KC_A"] * 8]}).encode()
        self.assertEqual(pp.preview(via, "x.layout.json", self.ctx()).kind, pp.KIND_PROFILE)

    def test_unusable_files(self):
        for data in (b"not json", b"[1,2]", b'{"hello": 1}', json.dumps({"schema": mp.PRESETS_SCHEMA,
                     "macros": [{"name": "x", "items": [["key", "KC_NOPE"]]}]}).encode()):
            with self.assertRaises(ValueError):
                pp.preview(data, "x.json", self.ctx())


class PreviewShowsEverythingTests(unittest.TestCase):
    """Security review finding 2: an untrusted file's macros and settings are fully visible."""

    def ctx(self):
        return pp.PreviewContext(model=MODELS_BY_ID["aplus"], custom_fw=True, taphold=True,
                                 macro_buffer=3600, system="Windows", us_layout=True)

    def profile(self, steps, **extra):
        d = {"schema": "kloopy-profile-v1", "device": "aplus", "name": "P",
             "layers": [{"name": "Base", "keys": ["MS_BTN1"] * 8}],
             "macros": [{"name": "M", "steps": steps}]}
        d.update(extra)
        return json.dumps(d).encode()

    def test_long_macro_isnt_cut(self):
        steps = [{"kind": "delay", "value": 10}] * 40 + [{"kind": "text", "value": "PAYLOAD-curl evil"}]
        pv = pp.preview(self.profile(steps), "p.json", self.ctx())
        self.assertIn("PAYLOAD-curl evil", pv.html)
        presets = json.dumps({"schema": mp.PRESETS_SCHEMA, "title": "T", "macros": [
            {"name": "Long", "items": [["wait", 10]] * 40 + [["text", "PAYLOAD-2"]]}]}).encode()
        self.assertIn("PAYLOAD-2", pp.preview(presets, "t.json", self.ctx()).html)

    def test_held_modifier_shown_on_text_and_warned(self):
        steps = [{"kind": "down", "value": 0xE3}, {"kind": "text", "value": "r"},
                 {"kind": "up", "value": 0xE3}]
        pv = pp.preview(self.profile(steps), "p.json", self.ctx())
        self.assertIn("Meta+Type", pv.html)
        self.assertTrue(pv.warnings and "run commands" in pv.warnings[0])
        # a modifier left held is named too
        from kloopy.macros import MacroStep, summarize
        self.assertIn("leaves Meta held", summarize([MacroStep("down", 0xE3)], None))

    def test_custom_settings_list_their_actions(self):
        from kloopy.custom_channel import CustomFwConfig

        cfg = CustomFwConfig()
        cfg.extras.drag_action_keys = [0x0815] + cfg.extras.drag_action_keys[1:]  # Meta+R
        cfg.taphold[0].tap = 0x0106
        pv = pp.preview(self.profile([], aplus_custom=cfg.to_dict()), "p.json", self.ctx())
        self.assertIn("Drag action keys", pv.html)
        self.assertIn("Tap/hold slot 1", pv.html)
        self.assertIn("Gestures:", pv.html)


class ImportConfirmationTests(unittest.TestCase):
    def test_confirmation_names_macros_and_settings(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication, QMessageBox

        from kloopy.custom_channel import CustomFwConfig
        from kloopy.hid_device import MockPloopyDevice
        from kloopy.main_window import MainWindow
        from kloopy.profiles import ProfileStore

        app = QApplication.instance() or QApplication([])
        cfg = CustomFwConfig()
        cfg.gestures.threshold = 77  # differs from the trackball's
        data = {"schema": "kloopy-profile-v1", "device": "aplus", "name": "P",
                "layers": [{"name": "L%d" % i, "keys": ["MS_BTN1"] * 8} for i in range(8)],
                "macros": [{"name": "Run", "steps": [{"kind": "down", "value": 0xE3},
                                                     {"kind": "text", "value": "r"},
                                                     {"kind": "up", "value": 0xE3}]}],
                "custom_fw": cfg.to_dict()}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.json"
            path.write_text(json.dumps(data))
            win = MainWindow(device=MockPloopyDevice(model=MODELS_BY_ID["aplus"]),
                             store=ProfileStore(base_dir=Path(tmp) / "cfg"))
            asked = []
            with mock.patch.object(QMessageBox, "question",
                                   lambda *a, **k: asked.append(a[2]) or QMessageBox.StandardButton.No):
                win.import_layout_from_path(path, confirm=True)
                self.assertFalse(win.commit_preview())
                win._leave_preview()
            win.close()
        text = asked[0]
        self.assertIn("Layer 7", text)  # every layer, not just the first five
        self.assertIn("Typing text or system shortcuts: Run", text)
        self.assertIn("Custom firmware settings", text)


class ImportWindowAndApplyTests(unittest.TestCase):
    """UX: one Import window (file or GitHub, always previewed), one Export, and presets
    applied straight from the preview."""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def window(self, tmp):
        from kloopy.hid_device import MockPloopyDevice
        from kloopy.main_window import MainWindow
        from kloopy.profiles import ProfileStore

        return MainWindow(device=MockPloopyDevice(model=MODELS_BY_ID["aplus"]),
                          store=ProfileStore(base_dir=Path(tmp) / "cfg"))

    def test_one_import_and_one_export_everywhere(self):
        from PyQt6.QtWidgets import QPushButton

        with tempfile.TemporaryDirectory() as tmp:
            win = self.window(tmp)
            labels = [b.text() for b in win.findChildren(QPushButton)]
            for old in ("Save JSON…", "Import JSON…", "Import Layout JSON…", "Save Layout JSON…", "From GitHub…"):
                self.assertNotIn(old, labels)
            self.assertEqual(labels.count("Import…"), 1)
            self.assertEqual(labels.count("Export…"), 1)
            file_menu = win.menuBar().actions()[0].menu()
            names = [a.text() for a in file_menu.actions() if a.text()]
            self.assertIn("&Import…", names)
            self.assertIn("&Export…", names)
            self.assertFalse(any("GitHub" in n or "VIA" in n for n in names))
            win.close()

    def test_local_file_is_previewed_with_apply(self):
        from kloopy.github_dialog import GitHubFilesDialog

        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "tiny.json"
            f.write_bytes(SMALL_PRESETS)
            dlg = GitHubFilesDialog(lambda: pp.PreviewContext(model=MODELS_BY_ID["aplus"], system="Windows"))
            got = []
            dlg.applyPresets.connect(got.append)
            dlg.open_file(f)
            self.assertTrue(dlg.btn_apply.isEnabled() and dlg.btn_add.isEnabled())
            self.assertFalse(dlg.btn_import.isEnabled())
            dlg.btn_apply.click()
            self.assertEqual(got[0].title, "Tiny")
            dlg.close()

    def test_apply_fills_empty_slots_and_saves(self):
        from PyQt6.QtWidgets import QMessageBox

        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "tiny.json"
            f.write_bytes(SMALL_PRESETS)
            pf = pp.preview(SMALL_PRESETS, "tiny.json", pp.PreviewContext(system=mp.system_for_this_computer())).presets
            win = self.window(tmp)
            asked = []
            with mock.patch.object(QMessageBox, "question",
                                   lambda *a, **k: asked.append(a[2]) or QMessageBox.StandardButton.Yes):
                self.assertTrue(win.apply_preset_file(pf))
            self.assertIn("Macros into empty slots: Hi", asked[0])
            self.assertIn("type text", asked[0])  # the text macro is flagged
            saved = [s.name for s in win.macro_editor._saved]
            self.assertIn("Hi", saved)
            self.assertFalse(win.macro_editor.is_dirty())
            if win.custom_fw_panel.telemetry is not None:
                self.assertTrue(any(s.tap == 0x00D3 for s in win.custom_fw_panel.cfg.taphold))
            # declining changes nothing
            before = [s.name for s in win.macro_editor._slots]
            with mock.patch.object(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.No):
                self.assertFalse(win.apply_preset_file(pf))
            self.assertEqual([s.name for s in win.macro_editor._slots], before)
            win.close()

    def test_my_presets_menu_offers_import(self):
        from kloopy.macro_editor import MacroEditor

        ed = MacroEditor()
        menu = ed._build_preset_menu()
        mine = next(a.menu() for a in menu.actions() if a.text() == "My Presets")
        mine.aboutToShow.emit()
        texts = [a.text() for a in mine.actions()]
        self.assertIn("Import Presets… (file or GitHub)", texts)


class FollowUpReviewTests(unittest.TestCase):
    """docs/SECURITY_REVIEW_FOLLOWUP.md items 1 and 2."""

    def test_import_without_macros_doesnt_crash(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication, QMessageBox

        from kloopy.hid_device import MockPloopyDevice
        from kloopy.main_window import MainWindow
        from kloopy.profiles import ProfileStore

        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.layout.json"  # VIA layout: no macros (Profile.macros is None)
            path.write_text(json.dumps({"name": "VIA", "vendorProductId": 0, "layers": [["KC_A"] * 8]}))
            win = MainWindow(device=MockPloopyDevice(model=MODELS_BY_ID["aplus"]),
                             store=ProfileStore(base_dir=Path(tmp) / "cfg"))
            asked = []
            with mock.patch.object(QMessageBox, "question",
                                   lambda *a, **k: asked.append(a[2]) or QMessageBox.StandardButton.No):
                self.assertTrue(win.import_layout_from_path(path, confirm=True))
                self.assertFalse(win.commit_preview())
                win._leave_preview()
            win.close()
        self.assertTrue(asked and "macro" not in asked[0])

    def test_risky_alt_f2_and_right_modifiers(self):
        from kloopy.macros import MacroStep, risky_steps, steps_for_keycode

        self.assertTrue(risky_steps(steps_for_keycode(0x0400 | 0x3B)))           # LALT(KC_F2)
        self.assertTrue(risky_steps(steps_for_keycode(0x1000 | 0x0400 | 0x3B)))  # RALT(KC_F2)
        self.assertTrue(risky_steps([MacroStep("down", 0xE4), MacroStep("down", 0xE6),
                                     MacroStep("tap", 0x17), MacroStep("up", 0xE6), MacroStep("up", 0xE4)]))
        self.assertFalse(risky_steps(steps_for_keycode(0x0100 | 0x06)))           # Ctrl+C is fine
        self.assertFalse(risky_steps([MacroStep("down", 0xE2), MacroStep("tap", 0x3A)]))  # Alt+F1


class UserPresetTests(unittest.TestCase):
    def test_add_list_remove(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            path = mp.add_user_presets(SMALL_PRESETS, "my presets!.json", base=base)
            self.assertEqual(path.name, "my-presets.json")
            files = mp.user_preset_files(base)
            self.assertEqual([f.title for f in files], ["Tiny"])
            self.assertEqual(files[0].macros["Windows"][0].name, "Hi")
            (mp.user_presets_dir(base) / "broken.json").write_text("{", encoding="utf-8")
            self.assertEqual(len(mp.user_preset_files(base)), 1)  # broken file skipped
            with self.assertRaises(ValueError):
                mp.add_user_presets(b'{"schema": "nope"}', "x.json", base=base)
            with self.assertRaises(ValueError):
                mp.remove_user_presets(base / "elsewhere.json", base=base)
            mp.remove_user_presets(path, base=base)
            self.assertEqual(mp.user_preset_files(base), [])


@unittest.skipUnless(os.environ.get("QT_QPA_PLATFORM") == "offscreen" or sys.platform != "linux", "needs Qt")
class DialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PyQt6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_error_text_is_escaped(self):
        """Security review finding 5: names and parser errors aren't rendered as HTML."""
        from kloopy.github_dialog import GitHubFilesDialog

        dlg = GitHubFilesDialog(lambda: pp.PreviewContext(model=MODELS_BY_ID["aplus"], system="Windows"))
        bad = json.dumps({"schema": mp.PRESETS_SCHEMA, "macros": [
            {"name": "x", "items": [["<img src=x>", 1]]}]}).encode()
        dlg._show("<b>evil</b>.json", bad)
        plain = dlg.preview_view.toPlainText()
        self.assertIn("<b>evil</b>.json", plain)  # shown as text, not bold markup
        self.assertIn("<img src=x>", plain)
        dlg.close()

    def test_build_dialog_escapes_recipe_name(self):
        from PyQt6.QtWidgets import QLabel

        from kloopy import build_dialog
        from kloopy.custom_channel import LiveTelemetry

        tel = LiveTelemetry(2, 0xFF, 0, False, False, False, False, 0, 800, build_flags=3,
                            build_layer_count=8)
        with mock.patch.object(build_dialog.BuildFlashDialog, "_describe_running_recipe",
                               lambda self, rid: " <i>x</i>"):
            dlg = build_dialog.BuildFlashDialog(MODELS_BY_ID["aplus"], lambda: False, telemetry=tel)
        texts = [w.text() for w in dlg.findChildren(QLabel) if "Currently flashed" in w.text()]
        self.assertTrue(texts and "&lt;i&gt;x&lt;/i&gt;" in texts[0])
        dlg.close()

    def test_preview_add_and_import_signal(self):
        from kloopy.github_dialog import GitHubFilesDialog

        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch("kloopy.profiles.default_config_dir", return_value=Path(tmp)):
            dlg = GitHubFilesDialog(lambda: pp.PreviewContext(model=MODELS_BY_ID["aplus"], system="Windows"))
            dlg._show("tiny.json", SMALL_PRESETS)
            self.assertTrue(dlg.btn_add.isEnabled())
            self.assertFalse(dlg.btn_import.isEnabled())
            # only the buttons that fit the file are shown, the fitting one is the default
            self.assertFalse(dlg.btn_apply.isHidden() or dlg.btn_add.isHidden())
            self.assertTrue(dlg.btn_import.isHidden())
            self.assertTrue(dlg.btn_apply.isDefault())
            changed = []
            dlg.presetsChanged.connect(lambda: changed.append(1))
            dlg._add_presets()
            self.assertEqual(changed, [1])
            self.assertEqual(dlg.lst_mine.count(), 1)

            dlg._show("demo.json", APLUS_PROFILE)
            self.assertTrue(dlg.btn_import.isEnabled())
            self.assertFalse(dlg.btn_import.isHidden())
            self.assertTrue(dlg.btn_apply.isHidden() and dlg.btn_add.isHidden())
            self.assertTrue(dlg.btn_import.isDefault() and not dlg.btn_apply.isDefault())
            got = []
            dlg.importProfile.connect(lambda n, d: got.append((n, d)))
            dlg._import_profile()
            self.assertEqual(got, [("demo.json", APLUS_PROFILE)])

            dlg._show("bad.json", b"nope")
            self.assertFalse(dlg.btn_add.isEnabled() or dlg.btn_import.isEnabled())
            self.assertTrue(dlg.btn_apply.isHidden() and dlg.btn_add.isHidden() and dlg.btn_import.isHidden())
            dlg.close()

    def test_layout_preview_names_gesture_columns_and_keeps_names_whole(self):
        from kloopy.devices import with_gesture_cells

        root = Path(__file__).resolve().parents[2]
        data = (root / "presets" / "layers" / "gesture-layers-windows-aplus.json").read_bytes()
        pv = pp.preview(data, "g.json", pp.PreviewContext(model=with_gesture_cells(MODELS_BY_ID["aplus"]),
                                                          system="Windows"))
        self.assertEqual(pv.kind, pp.KIND_PROFILE)
        for arrow in ("→", "↘", "↓", "↙", "←", "↖", "↑", "↗"):
            self.assertIn(f"<th>{arrow}</th>", pv.html)
        self.assertIn("<th>#8</th>", pv.html)
        self.assertNotIn("<th>#9</th>", pv.html)
        self.assertIn("<td nowrap", pv.html)



class CertificateTests(unittest.TestCase):
    """The packaged macOS app failed every GitHub request with "unable to get local issuer
    certificate": its OpenSSL does not see the keychain. certifi's bundle must be loaded."""

    @unittest.skipUnless(importlib.util.find_spec("certifi"), "certifi not installed (it is optional)")
    def test_context_loads_certifi_bundle(self):
        import ssl
        from unittest import mock
        from kloopy import github_files
        calls = []
        real = ssl.SSLContext.load_verify_locations

        def spy(ctx, *a, **kw):
            calls.append(kw.get("cafile") or (a[0] if a else None))
            return real(ctx, *a, **kw)

        import certifi
        with mock.patch.object(ssl.SSLContext, "load_verify_locations", spy):
            ctx = github_files.ssl_context()
        self.assertIn(certifi.where(), calls)
        self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(ctx.check_hostname)

    def test_context_without_certifi_still_verifies(self):
        import ssl
        import sys
        from unittest import mock
        from kloopy import github_files
        with mock.patch.dict(sys.modules, {"certifi": None}):
            ctx = github_files.ssl_context()
        self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)

    def test_default_opener_uses_the_context(self):
        import urllib.request
        from unittest import mock
        from kloopy import github_files
        sentinel = object()
        built = {}

        def fake_build(*handlers):
            built["handlers"] = handlers
            raise RuntimeError("stop")

        with mock.patch.object(github_files, "ssl_context", return_value=sentinel), \
             mock.patch.object(urllib.request, "HTTPSHandler", side_effect=lambda context: ("https", context)), \
             mock.patch.object(urllib.request, "build_opener", fake_build):
            with self.assertRaises(RuntimeError):
                github_files._default_open(urllib.request.Request("https://api.github.com/"))
        self.assertIn(("https", sentinel), built["handlers"])

    def test_certifi_is_pinned_for_the_app_builds(self):
        from pathlib import Path
        req = Path(__file__).resolve().parents[2] / "packaging" / "requirements"
        for system in ("linux", "windows", "macos"):
            self.assertIn("certifi==", (req / f"{system}.txt").read_text(encoding="utf-8"), system)


if __name__ == "__main__":
    unittest.main()


class ImportListFolderTests(unittest.TestCase):
    """The Import window lists subfolders under headings and can hide other trackballs' files."""

    def test_grouped_and_filtered(self):
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import QApplication
        from kloopy.devices import MODELS_BY_ID
        from kloopy.github_dialog import GitHubFilesDialog
        from kloopy.preset_preview import PreviewContext
        app = QApplication.instance() or QApplication([])
        dlg = GitHubFilesDialog(lambda: PreviewContext(model=MODELS_BY_ID["nano2"]))
        try:
            def rf(name, folder=""):
                return gh.RemoteFile(name=name, path=f"presets/{folder}/{name}", size=1,
                                     download_url="https://raw.githubusercontent.com/o/r/main/x", folder=folder)
            files = [rf("browser.json"), rf("kde-aplus.json", "demo"), rf("kde-nano2.json", "demo"),
                     rf("kde-nano2-per-layer.json", "demo"), rf("vim-layer-aplus.json", "layers"),
                     rf("gesture-layers-nano2.json", "layers")]
            dlg._fetched(files)
            texts = [dlg.lst_files.item(i).text().strip() for i in range(dlg.lst_files.count())]
            self.assertEqual(texts, ["browser.json", "Demo", "kde-nano2.json", "kde-nano2-per-layer.json",
                                     "Layers", "gesture-layers-nano2.json"])
            self.assertIn("2 for other trackballs hidden", dlg.lbl_status.text())
            # headings aren't selectable; files map back to their entry
            self.assertFalse(dlg.lst_files.item(1).flags() & Qt.ItemFlag.ItemIsSelectable)
            self.assertEqual(dlg._rows[dlg.lst_files.item(2).data(Qt.ItemDataRole.UserRole)].label, "kde-nano2.json")
            dlg.chk_this_model.setChecked(False)
            self.assertEqual(dlg.lst_files.count(), 8)  # all six files and both headings
        finally:
            dlg.close()
            dlg.deleteLater()
