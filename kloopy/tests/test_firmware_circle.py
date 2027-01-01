"""Compile the recognition of circles for the host and run firmware/test_circle.c. Skipped without a C compiler."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_firmware_core import CC, COMMON, HERE


@unittest.skipIf(CC is None, "no C compiler")
@unittest.skipIf(sys.platform == "win32", "MinGW has no undefined behaviour sanitizer; Linux and macOS run this")
class FirmwareCircleTests(unittest.TestCase):
    def test_circles(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp, "test_circle")
            build = subprocess.run(
                [CC, "-std=gnu11", "-Wall", "-Wextra", "-fsanitize=undefined", "-fno-sanitize-recover=undefined", "-I", str(COMMON),
                 "-o", str(exe), str(HERE / "firmware" / "test_circle.c"), str(COMMON / "pk_circle.c"), "-lm"],
                capture_output=True, text=True)
            self.assertEqual((build.returncode, build.stderr), (0, ""))
            run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=30)
            self.assertEqual((run.returncode, run.stdout.strip()), (0, "OK"), run.stdout + run.stderr)


if __name__ == "__main__":
    unittest.main()
