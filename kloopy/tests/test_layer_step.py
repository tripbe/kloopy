"""Layer up / layer down (0x7E5C, 0x7E5D) and the rest after which "Gestures on / off" ends."""

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import safe_env  # noqa: E402,F401  before kloopy
from kloopy.custom_channel import CustomChannelClient, GestureSettings
from kloopy.custom_channel import CustomFwConfig  # noqa: E402
from kloopy.devices import MODEL_ADEPT, MODEL_APLUS
from kloopy.hid_device import MockPloopyDevice
from kloopy.keycodes import LAYER_DOWN, LAYER_UP, format_keycode, gesture_tap_problem, parse_keycode
from kloopy.way_out import next_layer, stuck_layers

HERE = Path(__file__).resolve().parent
CC = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")


class LayerStepTests(unittest.TestCase):
    @unittest.skipIf(CC is None, "no C compiler")
    def test_app_and_firmware_agree(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "test_layers"
            subprocess.run([CC, "-std=c11", "-Wall", "-Werror", "-I", str(HERE.parents[1] / "firmware" / "common"),
                            "-o", str(exe), str(HERE / "firmware" / "test_layers.c")], check=True)
            for first in (1, 2):
                out = subprocess.run([str(exe), str(first), "8"], capture_output=True, text=True, check=True).stdout
                rows = [tuple(map(int, line.split())) for line in out.splitlines()]
                self.assertEqual(len(rows), 256 * 8)
                for used, now, up, down in rows:
                    layers = {i for i in range(8) if used >> i & 1}
                    self.assertEqual((next_layer(now, first, 8, layers, True), next_layer(now, first, 8, layers, False)),
                                     (up, down), (first, used, now))

    def test_order(self):
        self.assertEqual([next_layer(n, 2, 8, {1, 2, 5}, True) for n in (0, 1, 2, 5)], [2, 2, 5, 0])
        self.assertEqual([next_layer(n, 1, 8, {1, 2, 5}, False) for n in (0, 1, 2, 5)], [5, 0, 1, 2])
        self.assertEqual(next_layer(0, 1, 8, set(), True), 0)

    def _keymap(self, model, **cells):
        rows = [[4] * model.real_cols] + [[1] * model.real_cols for _ in range(7)]
        for name, code in cells.items():
            layer, col = map(int, name[1:].split("_"))
            rows[layer][col] = code
        return rows

    def test_way_back(self):
        """The key works through empty buttons, so stepping on always comes round; covered, it doesn't."""
        km = self._keymap(MODEL_ADEPT, L0_0=LAYER_UP, L3_2=5, L5_2=6)
        self.assertEqual(stuck_layers(km, MODEL_ADEPT), {})
        km = self._keymap(MODEL_ADEPT, L0_0=LAYER_UP, L3_0=5)
        self.assertEqual(set(stuck_layers(km, MODEL_ADEPT)), {3})

    def test_layer_1_is_a_stop_unless_it_is_the_base(self):
        cfg = CustomFwConfig()
        km = self._keymap(MODEL_APLUS, L0_0=LAYER_UP, L1_0=5)  # layer 1 covers the key
        self.assertEqual(set(stuck_layers(km, MODEL_APLUS, cfg)), {1})
        cfg.hardware.left_handed = True  # the older way for the left hand
        self.assertNotIn(1, stuck_layers(km, MODEL_APLUS, cfg))

    def test_names(self):
        for code in (LAYER_UP, LAYER_DOWN):
            self.assertEqual(parse_keycode(format_keycode(code)), code)
            self.assertIsNone(gesture_tap_problem(code))


class GestureRestTests(unittest.TestCase):
    def test_round_trip(self):
        client = CustomChannelClient(MockPloopyDevice(model=MODEL_APLUS).xfer)
        self.assertTrue(client.probe_telemetry().has_layer_step)
        self.assertEqual(client.read_gestures().auto_off_s, 3)
        for seconds in (0, 1, 3, 30):
            for four in (False, True):
                g = GestureSettings(auto_off_s=seconds, four_way_only=four)
                client.write_gestures(g)
                self.assertEqual(client.read_gestures(), g)
                self.assertEqual(GestureSettings.from_dict(g.to_dict()), g)

    def test_older_files(self):
        self.assertEqual(GestureSettings.from_dict({}).auto_off_s, 3)
        self.assertEqual(GestureSettings.from_dict({"auto_off_s": 99}).auto_off_s, 30)


if __name__ == "__main__":
    unittest.main()
