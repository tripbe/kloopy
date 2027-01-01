"""Compile the whole firmware core for the host and run firmware/test_core.c. Skipped without a C compiler."""

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
COMMON = HERE.parents[1] / "firmware" / "common"
CC = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
SOURCES = ("ploopy_kde", "pk_bootguard", "pk_events", "pk_gestures", "pk_leds", "pk_midi", "pk_more", "pk_pointer", "pk_taphold", "pk_terminal", "pk_via",
           "pk_wiggle", "dragscroll_straighten", "task_switch")
HEADERS = ("action", "dynamic_keymap", "pointing_device_accel", "qmk_midi", "quantum", "raw_hid", "report", "usb_descriptor",
           "version", "via")


@unittest.skipIf(CC is None, "no C compiler")
@unittest.skipIf(sys.platform == "win32", "MinGW has no undefined behaviour sanitizer; Linux and macOS run this")
class FirmwareCoreTests(unittest.TestCase):
    def test_core(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in HEADERS:
                Path(tmp, f"{name}.h").write_text('#include "core_stub.h"\n')
            for terminal, midi in ((1, 1), (0, 0), (0, 1)):  # the build options
                with self.subTest(terminal=terminal, midi=midi):
                    exe = Path(tmp, "test_core")
                    build = subprocess.run(
                        [CC, f"-DPK_OPT_TERMINAL={terminal}", f"-DPK_OPT_MIDI={midi}", "-std=gnu11", "-Wall", "-Wno-unused", "-Wno-format-extra-args", "-fsanitize=undefined",
                         "-fno-sanitize-recover=undefined", "-I", tmp, "-I", str(HERE / "firmware"), "-I", str(COMMON),
                         '-DQMK_KEYBOARD_H="core_stub.h"', "-o", str(exe), str(HERE / "firmware" / "test_core.c"),
                         *(str(COMMON / f"{s}.c") for s in SOURCES), "-lm"], capture_output=True, text=True)
                    self.assertEqual(build.returncode, 0, build.stderr[-4000:])
                    run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=50)
                    self.assertEqual((run.returncode, run.stdout.strip()), (0, "OK"), run.stdout + run.stderr)


if __name__ == "__main__":
    unittest.main()
