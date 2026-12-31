"""Windows: one guide and one window, decided by a mutex; start at login as the Task Manager sees it. Simulated."""

import os
import sys
import types
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from tests_support import qt_app  # noqa: E402

from kloopy import hud, platform_support as ps, single_window as sw  # noqa: E402


class OneAtATimeTests(unittest.TestCase):
    def setUp(self):
        self.app = qt_app()
        self.name = f"kwn{os.getpid()}"
        p = mock.patch.object(hud, "instance_name", return_value=self.name)
        p.start()
        self.addCleanup(p.stop)

    def test_elsewhere_the_mutex_never_says_no(self):
        if ps.IS_WINDOWS:
            self.skipTest("not Windows")
        self.assertTrue(ps.windows_hold("x") and ps.windows_hold("x"))
        ps.windows_release("x")
        ps.windows_mark_running()
        ps.windows_restart_after_update("--hud")
        ps.windows_allow_foreground()

    def test_the_second_guide_goes(self):
        # started together: neither listens yet, but the other one has the mutex and listens a moment later
        with mock.patch.object(ps, "windows_hold", return_value=False), \
                mock.patch.object(hud, "guide_name_taken", side_effect=[False, False, True]):
            self.assertIsNone(hud._single_instance(self.app))

    def test_a_guide_that_is_just_ending_is_waited_for(self):
        with mock.patch.object(ps, "windows_hold", side_effect=[False, False, True]), \
                mock.patch.object(hud, "guide_name_taken", return_value=False):
            server = hud._single_instance(self.app)
        self.assertTrue(server.isListening())
        server.close()

    def test_the_second_window_tells_the_first(self):
        with mock.patch.object(sw, "windows_hold", return_value=False), \
                mock.patch.object(sw, "_tell", side_effect=[False, True]) as tell:
            self.assertIsNone(sw.claim(self.name + "-window"))
        self.assertEqual(tell.call_count, 2)

    @unittest.skipUnless(ps.IS_WINDOWS, "Windows only")
    def test_a_real_mutex_and_another_process(self):
        import subprocess

        code = ("import sys; sys.path.insert(0, sys.argv[1]); from kloopy import platform_support as p; "
                "print(p.windows_hold(sys.argv[2]))")

        def other():
            root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
            return subprocess.run([sys.executable, "-c", code, root, self.name], capture_output=True, text=True).stdout.strip()

        self.assertTrue(ps.windows_hold(self.name))
        self.assertEqual(other(), "False")
        ps.windows_release(self.name)
        self.assertEqual(other(), "True")


class TaskManagerTests(unittest.TestCase):
    def enabled(self, run, approved):
        def query(key, _name):
            value = {ps._WIN_RUN_KEY: run, ps._WIN_APPROVED_KEY: approved}[key.path]
            if value is None:
                raise FileNotFoundError
            return value, 3

        def open_key(_root, path, *_a):
            key = mock.MagicMock(path=path)
            key.__enter__.return_value = key
            return key

        winreg = types.SimpleNamespace(HKEY_CURRENT_USER=0, OpenKey=open_key, QueryValueEx=query)
        with mock.patch.dict(sys.modules, winreg=winreg), mock.patch.object(ps, "IS_WINDOWS", True):
            return ps.autostart_enabled()

    def test_autostart(self):
        self.assertFalse(self.enabled(None, None))
        self.assertTrue(self.enabled("Kloopy.exe --hud", None))
        self.assertTrue(self.enabled("Kloopy.exe --hud", b"\x02" + b"\0" * 11))
        self.assertFalse(self.enabled("Kloopy.exe --hud", b"\x03" + b"\0" * 11))


if __name__ == "__main__":
    unittest.main()
