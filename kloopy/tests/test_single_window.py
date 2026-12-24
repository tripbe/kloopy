"""A second start of the guide's settings shows the open window."""

import os
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QWidget

from kloopy import single_window as sw

ROOT = str(Path(__file__).resolve().parents[1])


class SingleWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        # short: with macOS's long temp folder a socket path gets close to its limit (104)
        self.name = f"kt{os.getpid()}-{abs(hash(self._testMethodName)) % 1000}"

    def start(self, token="tok"):
        code = ("import sys; from PyQt6.QtCore import QCoreApplication; a = QCoreApplication([]);"
                "from kloopy.single_window import claim; sys.exit(0 if claim(sys.argv[1]) is None else 3)")
        env = {**os.environ, "PYTHONPATH": ROOT, sw.TOKEN: token}
        return subprocess.Popen([sys.executable, "-c", code, self.name], env=env)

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
        import tempfile
        Path(tempfile.gettempdir(), self.name).touch()
        first = sw.claim(self.name)
        self.assertTrue(first._server.isListening())
        first.close()


if __name__ == "__main__":
    unittest.main()
