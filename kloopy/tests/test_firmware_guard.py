"""Compile the bootloader guard and tap/hold firmware code for the host and run its tests
(security review finding 1). Skipped without a C compiler."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
COMMON = HERE.parents[1] / "firmware" / "common"
CC = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")

STUB_PLOOPY = """#pragma once
#include "qmk_stub.h"
#define DPI_CONFIG 0x7E00
#define DRAG_SCROLL 0x7E01
#define PKC_DRAG_SCROLL 0x7E45
#define PKC_TH_0 0x7E4F
#define PKC_TH_7 0x7E56
void pk_trigger_blink(uint8_t count);
"""


@unittest.skipIf(CC is None, "no C compiler")
class FirmwareGuardTests(unittest.TestCase):
    def test_bootguard_and_taphold(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            for name in ("pk_bootguard.c", "pk_bootguard.h", "pk_taphold.c", "pk_taphold.h"):
                shutil.copy(COMMON / name, t / name)
            shutil.copy(HERE / "firmware" / "qmk_stub.h", t / "qmk_stub.h")
            shutil.copy(HERE / "firmware" / "test_guard.c", t / "test_guard.c")
            (t / "ploopy_kde.h").write_text(STUB_PLOOPY)
            for name in ("quantum.h", "action.h", "dynamic_keymap.h"):
                (t / name).write_text('#pragma once\n#include "ploopy_kde.h"\n')
            exe = t / "test_guard"
            build = subprocess.run(
                [CC, "-std=c11", "-Wall", "-Werror", "-Wno-unused-function", "-I", str(t),
                 '-DQMK_KEYBOARD_H="ploopy_kde.h"', "-o", str(exe),
                 str(t / "test_guard.c"), str(t / "pk_bootguard.c"), str(t / "pk_taphold.c")],
                capture_output=True, text=True)
            self.assertEqual(build.returncode, 0, build.stderr)
            out = subprocess.run([str(exe)], capture_output=True, text=True, timeout=60)
            self.assertEqual(out.returncode, 0, out.stdout + out.stderr)


if __name__ == "__main__":
    unittest.main()
