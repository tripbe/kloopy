"""The demo profiles in presets/demo: up to date with their generator, loadable, and the
shortcuts fit each system."""

import importlib.util
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "kloopy"))

import safe_env  # noqa: E402,F401  before kloopy
from kloopy.devices import MODELS_BY_ID, with_gesture_cells  # noqa: E402
from kloopy.keycodes import gesture_tap_problem, parse_keycode  # noqa: E402
from kloopy.profiles import load_layout_json  # noqa: E402

DEMO = ROOT / "presets" / "demo"


def _generator():
    spec = importlib.util.spec_from_file_location("make_demos", DEMO / "make_demos.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["make_demos"] = mod
    spec.loader.exec_module(mod)
    return mod


class DemoProfileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.gen = _generator()
        cls.built = cls.gen.build_all()

    def test_files_match_generator(self):
        names = {p.name for p in DEMO.glob("*.json")}
        self.assertEqual(names, set(self.built), "run presets/demo/make_demos.py")
        for name, payload in self.built.items():
            on_disk = json.loads((DEMO / name).read_text(encoding="utf-8"))
            self.assertEqual(on_disk, json.loads(self.gen.render(payload)), name)

    def test_every_file_loads(self):
        for name, payload in self.built.items():
            model = MODELS_BY_ID[payload["device"]]
            if name.endswith("-per-layer.json"):
                model = with_gesture_cells(model)
            p = load_layout_json(DEMO / name, expected_model=model)
            self.assertTrue(p.keymap, name)
            if name.endswith("-per-layer.json"):
                self.assertEqual(p.layer_indices, [0, 4, 5, 6, 7])
                cells = model.gesture_cells_col
                for row in p.keymap:
                    self.assertEqual(len(row), model.cols, name)
                    for code in row[cells:cells + 8]:
                        self.assertIsNone(gesture_tap_problem(code), f"{name}: {code:#06x}")

    def test_shortcuts_fit_each_system(self):
        cmd_c, ctrl_c = parse_keycode("LGUI(KC_C)"), parse_keycode("LCTL(KC_C)")
        for name, payload in self.built.items():
            if "-per-layer" in name or "nano2" in name:
                continue
            keys = {k for layer in payload["layers"] for k in layer["keys"]}
            if name.startswith("macos-"):
                self.assertIn("LGUI(KC_C)", keys, name)
                self.assertNotIn("LCTL(KC_C)", keys, name)
            else:
                self.assertIn("LCTL(KC_C)", keys, name)
            if name.startswith("windows-"):  # redo on Windows is Ctrl+Y
                self.assertNotIn("LCTL(LSFT(KC_Z))", keys, name)
                if "aplus" in name:
                    self.assertIn("LCTL(KC_Y)", keys, name)
        self.assertNotEqual(cmd_c, ctrl_c)

    def test_no_risky_gestures(self):
        """No lock screen or close window on a flick: an accidental one would hurt."""
        risky = {"LGUI(KC_L)", "LALT(KC_F4)", "LCTL(LGUI(KC_Q))"}
        for name, payload in self.built.items():
            gestures = payload.get("custom_fw", {}).get("gestures", {}).get("keycodes", [])
            cells = []
            if name.endswith("-per-layer.json"):
                cols = len(MODELS_BY_ID[payload["device"]].buttons)
                cells = [k for layer in payload["layers"] for k in layer["keys"][cols:]]
            self.assertFalse(risky & set(gestures + cells), name)


if __name__ == "__main__":
    unittest.main()
