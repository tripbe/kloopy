"""kloopy --selftest: ok for a working build, an error and the step for a broken one, and nothing outside its
own temporary folder is touched."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy

ROOT = Path(__file__).resolve().parent.parent


def run(code_before: str = "") -> subprocess.CompletedProcess:
    code = f"import sys\n{code_before}\nfrom kloopy import app\nsys.exit(app.main(['--selftest']))\n"
    with tempfile.TemporaryDirectory() as home:
        env = {**os.environ, "PYTHONPATH": str(ROOT), "HOME": home, "XDG_CONFIG_HOME": home, "APPDATA": home}
        env.pop("QT_QPA_PLATFORM", None)  # it sets offscreen itself
        done = subprocess.run([sys.executable, "-c", code], env=env, cwd=home, timeout=170,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
        done.left = sorted(p.name for p in Path(home).iterdir())  # what it left in the home it was given
    return done


class SelfTestTests(unittest.TestCase):
    def test_ok(self):
        done = run()
        self.assertEqual(done.returncode, 0, done.stdout[-3000:])
        self.assertIn("Kloopy self-test: ok", done.stdout)
        self.assertEqual(done.left, [])  # its own temporary folder, not this one

    def test_a_broken_build_fails_and_says_where(self):
        done = run("from kloopy import ring_icons\nring_icons.shipped_image = lambda *a, **k: None")
        self.assertEqual(done.returncode, 1, done.stdout[-3000:])
        self.assertIn("failed in step 'data'", done.stdout)
        self.assertIn("icons are missing", done.stdout)

    def test_a_guide_that_cant_start_fails(self):
        """0.9 on Windows, before its release: every part worked, but not the start of the guide."""
        done = run("from kloopy import platform_support\ndef broken(): raise AttributeError('getuid')\n"
                   "platform_support.private_run_dir = broken")
        self.assertEqual(done.returncode, 1, done.stdout[-3000:])
        self.assertIn("failed in step 'guide's start'", done.stdout)

    def test_without_a_console(self):
        """Kloopy.exe on Windows: nowhere to write, only the exit code."""
        self.assertEqual(run("sys.stdout = sys.stderr = None").returncode, 0)
        self.assertEqual(run("sys.stdout = sys.stderr = None\nfrom kloopy import ring_icons\n"
                             "ring_icons.shipped_image = lambda *a, **k: None").returncode, 1)

    def test_hidden_from_help(self):
        done = subprocess.run([sys.executable, "-c", "from kloopy import app; app.main(['--help'])"],
                              env={**os.environ, "PYTHONPATH": str(ROOT)}, timeout=60,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.assertNotIn("selftest", done.stdout)


if __name__ == "__main__":
    unittest.main()
