"""A second start of the guide's settings shows the open window."""

import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from tests_support import own_name, qt_app  # noqa: E402
from PyQt6.QtWidgets import QWidget

from kloopy import platform_support, single_window as sw
from kloopy.platform_support import socket_name

ROOT = str(Path(__file__).resolve().parents[1])


class SingleWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = qt_app()

    def setUp(self):
        # short: with macOS's long temp folder a socket path gets close to its limit (104)
        self.name = own_name("kt")

    def start(self, token="tok", profile=""):
        code = ("import sys; from PyQt6.QtCore import QCoreApplication; a = QCoreApplication([]);"
                "from kloopy.single_window import claim; sys.exit(0 if claim(*sys.argv[1:]) is None else 3)")
        env = {**os.environ, "PYTHONPATH": ROOT, sw.TOKEN: token}
        return subprocess.Popen([sys.executable, "-c", code, self.name, profile], env=env)

    def wait(self, *procs):
        end = time.monotonic() + 20
        while any(p.poll() is None for p in procs) and time.monotonic() < end:
            self.app.processEvents()
            time.sleep(0.01)
        self.app.processEvents()
        return [p.poll() for p in procs]

    def test_second_start_hands_over_and_ends(self):
        first = sw.claim(self.name)
        self.assertIsNotNone(first)
        asked = []
        first.showRequested.connect(asked.append)
        self.assertEqual(self.wait(self.start("abc"), self.start("def")), [0, 0])
        self.assertEqual(sorted(asked), ["abc", "def"])
        first.close()
        self.assertEqual(self.wait(self.start()), [3])  # closed: the next start opens again

    def test_a_profile_is_handed_over(self):
        first = sw.claim(self.name)
        self.addCleanup(first.close)
        asked = []
        first.showRequested.connect(asked.append)
        first.profileRequested.connect(asked.append)
        self.assertEqual(self.wait(self.start("abc", "Büro & Co.json")), [0])
        self.app.processEvents()
        self.assertEqual(asked, ["abc", "Büro & Co.json"])

    def test_what_a_message_may_be(self):
        for raw, want in (
            (b"abc", ("abc", "")), (b"-", ("", "")), (b"-\nprofile a.json\n", ("", "a.json")),
            (b"abc\nprofile a.json", ("abc", "")), (b"abc\nquit\n", ("abc", "")), (b"-\nprofile ../a.json\n", ("", "")),
            (b"-\nprofile C:\\a.json\n", ("", "")), (b"-\nprofile a\nb\n", ("", "")), (b"-\nprofile \xff\n", ("", "")),
            (b"-\nprofile " + b"a" * 5000 + b"\n", ("", "")),
        ):
            self.assertEqual(sw.clean_message(raw), want, raw[:40])

    def test_minimized_window_comes_back(self):
        w = QWidget()
        w.showMinimized()
        with mock.patch.dict(os.environ):
            sw.bring_to_front(w, "abc")
            self.assertEqual(os.environ[sw.TOKEN], "abc")
        self.assertTrue(w.isVisible())
        self.assertFalse(w.isMinimized())
        w.close()

    @unittest.skipIf(sys.platform == "win32", "Windows leaves no socket file behind")
    def test_after_a_crash(self):
        Path(socket_name(self.name)).touch()
        first = sw.claim(self.name)
        self.assertTrue(first._server.isListening())
        first.close()

    @unittest.skipIf(sys.platform == "win32", "Windows has named pipes, no socket files")
    def test_socket_is_in_a_private_folder(self):
        first = sw.claim(self.name)
        self.addCleanup(first.close)
        folder = Path(first._server.fullServerName()).parent
        self.assertEqual(folder.stat().st_mode & 0o777, 0o700)
        self.assertEqual(folder.stat().st_uid, os.getuid())
        self.assertIsNone(sw.claim(self.name))  # a second one never replaces the first

    @unittest.skipIf(sys.platform == "win32", "Windows has named pipes, no socket files")
    def test_private_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "kloopy").mkdir(mode=0o755)
            with mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": tmp}):
                self.assertEqual(platform_support.private_run_dir().stat().st_mode & 0o777, 0o700)
                (Path(tmp) / "kloopy").rmdir()
                (Path(tmp) / "elsewhere").mkdir()
                (Path(tmp) / "kloopy").symlink_to(Path(tmp) / "elsewhere")
                with self.assertRaises(PermissionError):
                    platform_support.private_run_dir()
            with mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": "", "XDG_CACHE_HOME": tmp}), \
                 mock.patch.object(platform_support, "IS_MACOS", False):
                self.assertEqual(platform_support.private_run_dir(), Path(tmp, "kloopy", "run"))

    @unittest.skipUnless(sys.platform == "win32", "Windows")
    def test_private_folder_on_windows(self):
        """The guide writes its status there, and Kloopy reads it."""
        from kloopy import hud_apps
        with tempfile.TemporaryDirectory() as tmp, \
             mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": "", "LOCALAPPDATA": tmp}):
            self.assertEqual(platform_support.private_run_dir(), Path(tmp, "kloopy", "run"))
            self.assertIsNone(hud_apps.read_status())
            hud_apps.write_status(hud_apps.STATE_ON)
            self.assertEqual(hud_apps.read_status(), hud_apps.STATE_ON)

    def test_only_one_guide(self):
        from kloopy import hud
        with mock.patch.object(hud, "instance_name", return_value=self.name):
            first = hud._single_instance(self.app)
            self.addCleanup(first.close)
            self.assertTrue(first.isListening())
            self.assertIsNone(hud._single_instance(self.app))

    def test_two_guides_starting_together(self):
        """Neither saw the other when it asked; the later one must not take the name away."""
        from kloopy import hud
        with mock.patch.object(hud, "instance_name", return_value=self.name), \
             mock.patch.object(platform_support, "windows_hold", return_value=True):
            first = hud._single_instance(self.app)
            self.addCleanup(first.close)
            real, asked = hud.guide_name_taken, []
            with mock.patch.object(hud, "guide_name_taken",
                                   side_effect=lambda *a: bool(asked) and real(*a) or asked.append(1) or False):
                if os.name == "posix":  # Windows: the mutex decides
                    self.assertIsNone(hud._single_instance(self.app))
            self.assertTrue(first.isListening() and real())

    def test_only_a_token_is_taken(self):
        self.assertEqual(sw.clean_token(b"kwin-12_ab/3"), "kwin-12_ab/3")
        for bad in (b"", b"-", b"a b", b"a\nb", b"\xff", b"x" * (sw.MAX_TOKEN + 1)):
            self.assertEqual(sw.clean_token(bad), "")

    def test_a_flood_is_cut_off(self):
        first = sw.claim(self.name)
        self.addCleanup(first.close)
        asked = []
        first.showRequested.connect(asked.append)
        self.assertEqual(self.wait(self.start("x" * 100000)), [0])
        self.assertEqual(asked, [""])


if __name__ == "__main__":
    unittest.main()
