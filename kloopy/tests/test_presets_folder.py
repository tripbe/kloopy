"""Every file in the repo's presets/ folder must load and fit a trackball."""
import json
import unittest
from pathlib import Path

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import macro_presets as mp
from kloopy.macros import encode_macro

PRESETS_DIR = Path(__file__).resolve().parents[2] / "presets"
MACRO_BUDGET = 1024  # bytes of the ~3.6 KB macro storage one file may use per system


class PresetsFolderTests(unittest.TestCase):
    def test_every_file_loads(self):
        files = sorted(PRESETS_DIR.glob("*.json"))
        self.assertTrue(files, "presets/ has no JSON files")
        for path in files:
            with self.subTest(file=path.name):
                data = json.loads(path.read_text(encoding="utf-8"))
                if data.get("schema") != mp.PRESETS_SCHEMA:
                    continue  # profiles and VIA layouts are checked by the import
                self.assertTrue(str(data.get("title", "")).strip(), "needs a title")
                _tests, macros, taphold, _demo = mp.load_presets(path)
                self.assertTrue(any(macros.values()) or any(taphold.values()))
                for system, presets in macros.items():
                    size = sum(len(encode_macro(p.steps())) for p in presets)
                    self.assertLess(size, MACRO_BUDGET, f"{system}: {size} bytes")


if __name__ == "__main__":
    unittest.main()
