"""Kloopy ends without a crash: only a real start and a real quit show that."""

import os
import site
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

MAIN = """
import sys
from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication
from kloopy import app
run = QApplication.exec
def short(*_):
    QTimer.singleShot(300, QApplication.quit)
    return run()
QApplication.exec = staticmethod(short)
code = app.main(["--offline", "--device", "nano2"])
print("ended", flush=True)
sys.exit(code)
"""

SETTINGS = """
import sys
from PyQt6.QtCore import QTimer
from kloopy import app, hud_settings_dialog
run = hud_settings_dialog.HudSettingsDialog.exec
def short(self):
    QTimer.singleShot(300, self.reject)
    return run(self)
hud_settings_dialog.HudSettingsDialog.exec = short
code = app.run_hud_settings([])
print("ended", flush=True)
sys.exit(code)
"""


class CleanExitTests(unittest.TestCase):
    def _run(self, code: str) -> None:
        with tempfile.TemporaryDirectory() as home:
            config = Path(home) / "kloopy"
            config.mkdir()
            (config / "ui_state.json").write_text('{"mode": "expert"}')  # no question at the first start
            run_dir = Path(home) / "run"
            run_dir.mkdir(mode=0o700)
            env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONPATH": str(ROOT),
                   "HOME": home, "PYTHONUSERBASE": site.getuserbase(), "XDG_CONFIG_HOME": home,
                   "APPDATA": home, "XDG_RUNTIME_DIR": str(run_dir)}
            done = subprocess.run([sys.executable, "-c", code], env=env, cwd=home, timeout=50,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
        self.assertIn("ended", done.stdout)
        self.assertEqual(done.returncode, 0, done.stdout[-2000:])

    def test_the_main_window(self):
        self._run(MAIN)

    def test_the_guides_settings(self):
        self._run(SETTINGS)


if __name__ == "__main__":
    unittest.main()
