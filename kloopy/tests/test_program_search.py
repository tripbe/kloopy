"""Helper programs started by name come from PATH, on Windows too, whatever the current folder holds."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import safe_env  # noqa: F401  before kloopy
from kloopy import platform_support

NAME = "kloopy-stand-in"  # on no PATH, so it can only be found in the current folder
SWITCH = "NoDefaultCurrentDirectoryInExePath"
MODULES = ("platform_support", "build_dialog", "build_setup", "cloud_build", "firmware_builder", "firmware_manager",
           "firmware_variants")  # those that start programs

LOOK = """
import importlib, shutil, subprocess, sys
if sys.argv[1]:
    importlib.import_module("kloopy." + sys.argv[1])
from PyQt6.QtCore import QProcess
name, found = sys.argv[2], []
try:
    subprocess.run([name], stdout=subprocess.DEVNULL, stdin=subprocess.DEVNULL, timeout=30)
    found.append("subprocess")
except FileNotFoundError:
    pass
p = QProcess()
p.start(name, [])
if p.waitForStarted(30000):
    p.waitForFinished(30000)
    found.append("QProcess")
if sys.version_info >= (3, 12) and shutil.which(name):
    found.append("which")
print("found by:", *found)
"""


@unittest.skipUnless(platform_support.IS_WINDOWS, "Windows' way to look for programs")
class ProgramSearchTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        # a harmless program of Windows' own, under another name
        shutil.copy(Path(os.environ["SystemRoot"]) / "System32" / "whoami.exe", self.folder / f"{NAME}.exe")

    def look(self, module: str) -> str:
        env = {k: v for k, v in os.environ.items() if k.upper() != SWITCH.upper()}  # as when a user starts Kloopy
        env["PYTHONPATH"] = str(Path(platform_support.__file__).resolve().parent.parent)
        done = subprocess.run([sys.executable, "-c", LOOK, module, NAME], cwd=self.folder, env=env,
                              capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def test_without_kloopy_the_current_folder_counts(self):
        """Else the test below would prove nothing."""
        self.assertIn("subprocess QProcess", self.look(""))

    def test_no_module_takes_programs_from_the_current_folder(self):
        for module in MODULES:
            with self.subTest(module):
                self.assertEqual(self.look(module), "found by:")

    def test_the_list_of_modules_is_complete(self):
        package = Path(platform_support.__file__).resolve().parent
        starts = {p.stem for p in package.glob("*.py")
                  if any(w in p.read_text(encoding="utf-8") for w in ("import subprocess", "QProcess"))}
        self.assertEqual(starts, set(MODULES))


if __name__ == "__main__":
    unittest.main()
