"""The numbers the firmware and the app share (ids, bits, keycodes): read from the firmware's headers by a C
compiler and compared with custom_channel.py and keycodes.py. Skipped without a C compiler."""

import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import safe_env  # noqa: F401  before kloopy
from kloopy import custom_channel as cc, keycodes, midi_controls as mc
from test_firmware_core import HEADERS

HERE = Path(__file__).resolve().parent
COMMON = HERE.parents[1] / "firmware" / "common"
CC = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
# name in the app: what it starts with there → in the firmware
PREFIXES = {"VAL_": "VAL_", "SAVE_OP_": "SAVE_OP_", "RT_": "RT_", "CAP_": "PK_CAP_", "CAP2_": "PK_CAP2_",
            "CAP3_": "PK_CAP3_", "CAP4_": "PK_CAP4_", "CAP5_": "PK_CAP5_", "DEVICE_TYPE_": "PK_DEVICE_", "EVT_": "PK_EVT_",
            "BALL_": "PK_BALL_", "AUTO_": "PK_GESTURE_AUTO_", "BUTTON_": "PK_EVT_BUTTON_", "LED_EXT_": "LED_EXT_",
            "BOOT_": "PK_BOOT_"}
# the firmware's own: times, limits and masks the app has no use for
ONLY_FIRMWARE = {"LED_EXT_SPEED_MASK", "LED_EXT_SPEED_SHIFT", "PK_BALL_IDLE_DEFAULT_S", "PK_BALL_IDLE_NEVER",
                 "PK_BOOT_HOLD_MS", "PK_BOOT_MOVE_COUNTS", "PK_BOOT_RELEASE_WAIT_MS", "PK_BOOT_WINDOW_MS",
                 "PK_EVT_MOVE_INTERVAL_MS", "PK_EVT_VERSION"}


def firmware_names() -> tuple:
    """(names of #defines, names in enums) in the shared headers."""
    text = "".join(p.read_text(encoding="utf-8") for p in sorted(COMMON.glob("*.h")))
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    enums = {n for body in re.findall(r"\benum\b[^{;]*\{(.*?)\}", text, flags=re.S)
             for n in re.findall(r"(?:^|,)\s*([A-Z]\w+)", body)}
    return set(re.findall(r"^\s*#\s*define\s+(\w+)\s+\S", text, flags=re.M)), enums


class CompilerTests(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("GITHUB_ACTIONS"), "only there it must be installed")
    def test_ci_has_one(self):
        """Without a C compiler every test of the firmware's code is skipped: that must not go unnoticed."""
        self.assertIsNotNone(CC)


@unittest.skipIf(CC is None, "no C compiler")
class ProtocolConstantsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        wanted = tuple(PREFIXES.values()) + ("PKC_", "PK_MIDI_")
        defines, enums = firmware_names()
        lines = "".join(f"    P({n});\n" if n in enums else f"#ifdef {n}\n    P({n});\n#endif\n"
                        for n in sorted(defines | enums) if n.startswith(wanted))
        with tempfile.TemporaryDirectory() as tmp:
            for name in HEADERS:
                Path(tmp, f"{name}.h").write_text('#include "core_stub.h"\n')
            Path(tmp, "p.c").write_text("#include <stdio.h>\n" + "".join(
                f'#include "{h}.h"\n' for h in ("ploopy_kde", "pk_bootguard", "pk_events", "pk_gestures", "pk_midi", "pk_more", "pk_taphold", "pk_terminal"))
                + '#define P(n) printf("%s %lld\\n", #n, (long long)(n))\nint main(void) {\n' + lines + "return 0;}\n")
            built = subprocess.run([CC, "-std=gnu11", "-w", "-I", tmp, "-I", str(HERE / "firmware"), "-I", str(COMMON),
                                    '-DQMK_KEYBOARD_H="core_stub.h"', "-o", str(Path(tmp, "p")), str(Path(tmp, "p.c"))],
                                   capture_output=True, text=True)
            if built.returncode:
                raise AssertionError(built.stderr[-3000:])
            out = subprocess.run([str(Path(tmp, "p"))], capture_output=True, text=True, timeout=20).stdout
        cls.firmware = {n: int(v) for n, v in (line.split() for line in out.splitlines())}

    def app(self) -> dict:
        return {n: v for n, v in vars(cc).items() if n.startswith(tuple(PREFIXES)) and isinstance(v, int)}

    def test_what_the_app_uses_is_the_same_in_the_firmware(self):
        app = self.app()
        self.assertGreater(len(app), 80)  # it did find them
        for name, value in app.items():
            before = max((p for p in PREFIXES if name.startswith(p)), key=len)
            with self.subTest(name):
                self.assertEqual(self.firmware.get(PREFIXES[before] + name[len(before):]), value)

    def test_what_the_firmware_has_is_known_to_the_app(self):
        app = self.app()
        for name in set(self.firmware) - ONLY_FIRMWARE:
            if not name.startswith(("PKC_", "PK_MIDI_")) and not name.endswith("_IF_BUILT"):
                with self.subTest(name):
                    self.assertTrue(any(name.startswith(there) and here + name[len(there):] in app
                                        for here, there in PREFIXES.items()), "new in the firmware?")

    def test_keycodes(self):
        keys = {n: v for n, v in self.firmware.items() if n.startswith("PKC_") and not n.endswith(("_FIRST", "_LAST"))}
        self.assertGreater(len(keys), 30)
        for name, value in keys.items():
            with self.subTest(name):
                self.assertEqual(keycodes.parse_keycode(name), value)
        self.assertEqual(self.firmware["PKC_LAST"], self.firmware["PKC_BALL_SCROLL"])
        self.assertEqual(keycodes.LAST_KLOOPY_KEY, self.firmware["PKC_LAST"])

    def test_midi_controls(self):
        fw = {n[len("PK_MIDI_"):]: v for n, v in self.firmware.items() if n.startswith("PK_MIDI_")}
        here = {"CONTROLS": mc.CONTROLS, "SIZE": mc.SIZE, "KNOB": 1, "NOTE": 2, "FIXED": 3, "REL_TWOS": 1, "REL_OFFSET": 2,
                "REL_SIGN": 3, "POSITION": mc.POSITION, "MAX_STEP": mc.STEP_MAX, "NO_RELEASE": mc.NO_RELEASE, "WHEELS": mc.WHEELS, "TEST": mc.TEST, "TEST_UP": mc.TEST_UP,
                "TEST_DOWN": mc.TEST_DOWN, "TEST_RELEASE": mc.TEST_RELEASE}
        self.assertEqual(fw, here)
        self.assertEqual([mc.MidiControl(k).to_bytes()[0] >> 4 for k in (mc.KNOB, mc.NOTE, mc.FIXED)], [1, 2, 3])
        self.assertEqual((self.firmware["PKC_MIDI_FIRST"], self.firmware["PKC_MIDI_LAST"]), (mc.FIRST_KEY, mc.LAST_KEY))
        self.assertEqual([self.firmware[f"PKC_BALL_{n}"] for n in ("KNOB_FIRST", "KNOB_LAST", "SIDE_FIRST", "SIDE_LAST", "SCROLL")],
                         [mc.BALL_KNOB_FIRST, mc.BALL_SIDE_FIRST - 1, mc.BALL_SIDE_FIRST, mc.BALL_SCROLL - 1, mc.BALL_SCROLL])


if __name__ == "__main__":
    unittest.main()
