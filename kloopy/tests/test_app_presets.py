"""The app layers in presets/apps: up to date with their generator, loadable, safe to import."""

import importlib.util
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "kloopy"))

import safe_env  # noqa: E402,F401  before kloopy
from kloopy.keycodes import parse_keycode  # noqa: E402
from kloopy.profiles import load_layout_json  # noqa: E402

APPS = ROOT / "presets" / "apps"


def _generator():
    spec = importlib.util.spec_from_file_location("make_apps", APPS / "make_apps.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["make_apps"] = mod
    spec.loader.exec_module(mod)
    return mod


class AppPresetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.gen = _generator()
        cls.built = cls.gen.build_all()

    def model(self, name):
        """The model the file is for, from its name: <app>-<system>-<product>.json."""
        return self.gen.MODELS[name[:-len(".json")].split("-", 2)[2]]

    def test_gesture_files_keep_a_gesture_button(self):
        for name, payload in self.built.items():
            if name.endswith("-gestures.json"):
                button = 6 if payload["device"] == "aplus" else 2
                self.assertEqual(self.model(name).real_cols, len(payload["layers"][0]["keys"]) - 8, name)
                self.assertEqual(payload["layers"][0]["keys"][button], "KC_TRNS", name)

    def test_files_match_generator(self):
        self.assertEqual({p.name for p in APPS.glob("*.json")}, set(self.built), "run presets/apps/make_apps.py")
        for name, payload in self.built.items():
            on_disk = json.loads((APPS / name).read_text(encoding="utf-8"))
            self.assertEqual(on_disk, json.loads(self.gen.render(payload)), name)

    def test_every_file_is_one_layer_with_a_way_back(self):
        for name, payload in self.built.items():
            profile = load_layout_json(APPS / name, expected_model=self.model(name))
            self.assertEqual(profile.layer_indices, [self.gen.LAYER], name)
            self.assertIn(parse_keycode("TO(0)"), profile.keymap[0], f"{name}: no way back to layer 0")

    def test_every_named_key_is_in_the_file(self):
        for name, payload in self.built.items():
            profile = load_layout_json(APPS / name, expected_model=self.model(name))
            names = profile.layer_action_names[self.gen.LAYER]
            self.assertEqual(profile.layer_names_in_use(self.gen.LAYER, profile.keymap[0]), names, name)
            self.assertTrue(all(n[0].isupper() and len(n) <= 24 for n in names.values()), name)
            self.assertNotIn("action_names", payload, f"{name}: top-level names count on every layer")

    def test_every_system_says_where_its_shortcuts_come_from(self):
        for app in self.gen.APPS:
            self.assertEqual(set(app.shortcuts), set(app.checked), app.key)
            actions = [set(keys) for keys in app.shortcuts.values()]
            self.assertTrue(all(a == actions[0] for a in actions), f"{app.key}: systems differ in their actions")


if __name__ == "__main__":
    unittest.main()
