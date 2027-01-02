"""Compile the bootloader guard and tap/hold firmware code for the host and run its tests
(security review finding 1). Skipped without a C compiler."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import safe_env  # noqa: F401  before kloopy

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
#define PKC_LAST 0x7E62
void pk_trigger_blink(uint8_t count);
"""


@unittest.skipIf(CC is None, "no C compiler")
class FirmwareGuardTests(unittest.TestCase):
    def test_bootguard_and_taphold(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            for name in ("pk_bootguard.c", "pk_bootguard.h", "pk_taphold.c", "pk_taphold.h", "pk_events.h", "pk_terminal.c", "pk_terminal.h"):
                shutil.copy(COMMON / name, t / name)
            shutil.copy(HERE / "firmware" / "qmk_stub.h", t / "qmk_stub.h")
            shutil.copy(HERE / "firmware" / "test_guard.c", t / "test_guard.c")
            (t / "ploopy_kde.h").write_text(STUB_PLOOPY)
            for name in ("quantum.h", "action.h", "dynamic_keymap.h"):
                (t / name).write_text('#pragma once\n#include "ploopy_kde.h"\n')
            exe = t / "test_guard"
            build = subprocess.run(
                [CC, "-std=c11", "-Wall", "-Werror", "-Wno-unused-function", "-DPK_OPT_GESTURE_EVENTS=0", "-I", str(t),
                 '-DQMK_KEYBOARD_H="ploopy_kde.h"', "-o", str(exe),
                 str(t / "test_guard.c"), str(t / "pk_bootguard.c"), str(t / "pk_taphold.c"), str(t / "pk_terminal.c")],
                capture_output=True, text=True)
            self.assertEqual(build.returncode, 0, build.stderr)
            out = subprocess.run([str(exe)], capture_output=True, text=True, timeout=60)
            self.assertEqual(out.returncode, 0, out.stdout + out.stderr)


@unittest.skipIf(CC is None, "no C compiler")
class FirmwareMoreSettingsTests(unittest.TestCase):
    """pk_more.c (build option "More settings memory") on the host."""

    def test_storage_and_protocol(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            for name in ("pk_more.c", "pk_more.h", "pk_midi.h"):
                shutil.copy(COMMON / name, t / name)
            stub = (HERE / "firmware" / "qmk_stub.h").read_text().replace(
                "#define EECONFIG_USER_DATA_SIZE 288", "#define EECONFIG_USER_DATA_SIZE 512").replace(
                "uint8_t offset", "uint32_t offset").replace("uint8_t size);", "uint32_t size);")
            (t / "qmk_stub.h").write_text(stub + "\n#define KC_BRIU 0xBD\n#define KC_BRID 0xBE\n"
                                          "#define KC_MPRV 0xAC\n#define KC_MNXT 0xAB\n")
            (t / "ploopy_kde.h").write_text('#pragma once\n#include "qmk_stub.h"\n#include "pk_more.h"\n')
            shutil.copy(HERE / "firmware" / "test_more.c", t / "test_more.c")
            exe = t / "test_more"
            build = subprocess.run(
                [CC, "-std=c11", "-Wall", "-Werror", "-DPK_OPT_MORE_SETTINGS=1", "-I", str(t),
                 '-DQMK_KEYBOARD_H="qmk_stub.h"', "-o", str(exe), str(t / "test_more.c"), str(t / "pk_more.c")],
                capture_output=True, text=True)
            self.assertEqual(build.returncode, 0, build.stderr)
            out = subprocess.run([str(exe)], capture_output=True, text=True, timeout=60)
            self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

    def test_settings_survive_the_change_of_size(self):
        # QMK's default version is the size; a mismatch reads every setting as zero
        for d in ("aplus", "nano2", "adept"):
            text = (COMMON.parent / f"{d}_kde" / "config.h").read_text(encoding="utf-8")
            self.assertIn("#define EECONFIG_USER_DATA_VERSION 288\n", text)


STUB_EVENTS = {
    "report.h": """#pragma once
#include <stdint.h>
typedef struct { uint8_t buttons; int16_t x, y; int8_t v, h; } report_mouse_t;
""",
    "quantum.h": """#pragma once
#include "qmk_stub.h"
#include "report.h"
#ifndef M_PI
#    define M_PI 3.14159265358979323846
#endif
""",
    "raw_hid.h": "#pragma once\n#include <stdint.h>\nvoid raw_hid_send(uint8_t *data, uint8_t length);\n",
    "usb_descriptor.h": "#pragma once\n#define RAW_EPSIZE 32\n",
    "ploopy_kde.h": "#pragma once\n#include <stdbool.h>\n#include <stdint.h>\n#define PLOOPY_CUSTOM_CHANNEL 0x50\nuint8_t pk_gesture_flags(void);\nuint8_t pk_gesture_layer(void);\nuint8_t pk_ball_mode(void);\nuint8_t pk_ball_mode_idle_s(void);\nuint8_t pk_ball_knob(void);\nbool pk_ball_sideways(void);\nbool pk_ball_stays(void);\n",
}


@unittest.skipIf(CC is None, "no C compiler")
class FirmwareEventsTests(unittest.TestCase):
    """pk_gestures.c + pk_events.c on the host; the app must parse what they send."""

    def test_gestures_and_events(self):
        import sys
        sys.path.insert(0, str(HERE.parent))
        from kloopy import custom_channel as cc

        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            for name in ("pk_gestures.c", "pk_gestures.h", "pk_events.c", "pk_events.h"):
                shutil.copy(COMMON / name, t / name)
            shutil.copy(HERE / "firmware" / "qmk_stub.h", t / "qmk_stub.h")
            shutil.copy(HERE / "firmware" / "test_events.c", t / "test_events.c")
            for name, text in STUB_EVENTS.items():
                (t / name).write_text(text)
            exe = t / "test_events"
            build = subprocess.run(
                [CC, "-std=c11", "-Wall", "-Werror", "-I", str(t), "-o", str(exe),
                 str(t / "test_events.c"), str(t / "pk_gestures.c"), str(t / "pk_events.c"), "-lm"],
                capture_output=True, text=True)
            self.assertEqual(build.returncode, 0, build.stderr)
            out = subprocess.run([str(exe)], capture_output=True, text=True, timeout=60)
            self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

            # gestures without a held button (Gestures on/off, Next flick is a gesture)
            shutil.copy(HERE / "firmware" / "test_auto.c", t / "test_auto.c")
            exe_auto = t / "test_auto"
            build = subprocess.run(
                [CC, "-std=c11", "-Wall", "-Werror", "-DPK_OPT_GESTURE_EVENTS=0", "-I", str(t),
                 "-o", str(exe_auto), str(t / "test_auto.c"), str(t / "pk_gestures.c"), "-lm"],
                capture_output=True, text=True)
            self.assertEqual(build.returncode, 0, build.stderr)
            auto = subprocess.run([str(exe_auto)], capture_output=True, text=True, timeout=60)
            self.assertEqual(auto.returncode, 0, auto.stdout + auto.stderr)

            # built without the option (PK_OPT_GESTURE_EVENTS 0): gestures only, no reports
            shutil.copy(HERE / "firmware" / "test_events_off.c", t / "test_events_off.c")
            exe_off = t / "test_events_off"
            build = subprocess.run(
                [CC, "-std=c11", "-Wall", "-Werror", "-DPK_OPT_GESTURE_EVENTS=0", "-I", str(t),
                 "-o", str(exe_off), str(t / "test_events_off.c"), str(t / "pk_gestures.c"),
                 str(t / "pk_events.c"), "-lm"],
                capture_output=True, text=True)
            self.assertEqual(build.returncode, 0, build.stderr)
            off = subprocess.run([str(exe_off)], capture_output=True, text=True, timeout=60)
            self.assertEqual(off.returncode, 0, off.stdout + off.stderr)

        # the shared protocol constants match the firmware
        header = (COMMON / "pk_events.h").read_text(encoding="utf-8")
        self.assertIn("#define PK_EVT_MARKER 0x%02X" % cc.EVT_MARKER, header)
        self.assertIn("#define PK_CAP2_EVENTS 0x%02X" % cc.CAP2_EVENTS, header)
        self.assertIn("#define PK_EVT_MAX_LEASE_S %d" % cc.EVT_MAX_LEASE_S, header)
        self.assertIn("VAL_EVENTS       = 0x%02X" % cc.VAL_EVENTS, (COMMON / "ploopy_kde.h").read_text(encoding="utf-8"))

        # decode the east gesture with the app's parser
        lines = out.stdout.splitlines()
        told = [cc.parse_event(bytes.fromhex(line.split()[1])) for line in
                lines[lines.index("GESTURE layer") + 1:lines.index("GESTURE auto")] if line.startswith("EVT")]
        self.assertEqual([(e.kind, e.layer, e.by_wheel) for e in told],
                         [(cc.EVT_LAYER, 5, True), (cc.EVT_LAYER, 2, False)])
        auto = [cc.parse_event(bytes.fromhex(line.split()[1]))
                for line in lines[lines.index("GESTURE auto") + 1:lines.index("GESTURE long")] if line.startswith("EVT")]
        self.assertEqual({e.threshold for e in auto}, {40})
        self.assertEqual([(e.kind, e.auto, e.layer) for e in auto],
                         [(cc.EVT_GESTURE_AUTO, a, n) for a, n in (
                             (cc.AUTO_OFF, 2), (cc.AUTO_ON, 3), (cc.AUTO_ON, 4), (cc.AUTO_ON, 4), (cc.AUTO_OFF, 4))])
        modes = [cc.parse_event(bytes.fromhex(line.split()[1])) for line in lines[lines.index("GESTURE mode") + 1:]
                 if line.startswith("EVT")]
        self.assertEqual([(e.ball, e.knob, e.sideways, e.stays) for e in modes if e.kind == cc.EVT_BALL_MODE],
                         [(1, 0, False, False)] * 2 + [(6, 15, False, True), (6, 15, True, True), (6, 2, True, True), (0, 0, False, False)])
        east = lines[lines.index("GESTURE east") + 1: lines.index("GESTURE north-west filtered")]
        events = [cc.parse_event(bytes.fromhex(line.split()[1])) for line in east]
        self.assertTrue(all(events))
        self.assertEqual(events[0].kind, cc.EVT_GESTURE_START)
        self.assertEqual(events[0].threshold, 40)
        self.assertEqual(events[0].layer, 2)  # the stub reports layer 2
        moves = [e for e in events if e.kind == cc.EVT_GESTURE_MOVE]
        self.assertTrue(moves)
        self.assertEqual(moves[-1].direction, 0)
        self.assertGreaterEqual(moves[-1].x, 40)
        self.assertEqual(events[-1].kind, cc.EVT_GESTURE_END)
        self.assertEqual((events[-1].direction, events[-1].sent), (0, True))
        seqs = [e.seq for e in events]
        self.assertEqual(seqs, list(range(seqs[0], seqs[0] + len(seqs))))


if __name__ == "__main__":
    unittest.main()
