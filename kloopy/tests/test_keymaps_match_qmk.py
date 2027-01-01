"""The gesture builds repeat QMK's pins and LAYOUT order in the keymaps: the same as in the QMK tree they are built with?
Needs that tree (qmk_firmware/, or QMK_DIR) and no Qt: CI's firmware job runs it."""

import json
import os
import re
import unittest
from pathlib import Path

import safe_env  # noqa: F401  before kloopy

REPO = Path(__file__).resolve().parents[2]
QMK = Path(os.environ.get("QMK_DIR") or REPO / "qmk_firmware")
KEYMAP_DIRS = {"nano2": "nano2_kde", "aplus": "aplus_kde", "adept": "adept_kde"}


@unittest.skipUnless(QMK.is_dir() or "QMK_DIR" in os.environ, "needs the QMK tree (qmk_firmware/)")
class KeymapsMatchQmkTests(unittest.TestCase):
    def test_pins_and_layout_order_match_qmk(self):
        targets = json.loads((REPO / "firmware/targets.json").read_text(encoding="utf-8"))["targets"]
        for model_id, folder in KEYMAP_DIRS.items():
            board = QMK / "keyboards" / targets[model_id]["keyboard"]
            pins = json.loads((board / "keyboard.json").read_text(encoding="utf-8"))["matrix_pins"]["direct"][0]
            cfg = (REPO / "firmware" / folder / "config.h").read_text(encoding="utf-8")
            ours = re.search(r"define DIRECT_PINS \\\s*\{ \{ ([^}]*) \} \}", cfg).group(1)
            ours = [p.strip() for p in ours.split(",")]
            self.assertEqual(ours[: len(pins)], pins, model_id)
            self.assertEqual(ours[len(pins):], ["NO_PIN"] * 8, model_id)
            # PK_KEYS reorders like QMK's LAYOUT: the info.json matrix column of each entry
            info = board.parent / "info.json"
            order = [int(c) for c in re.findall(r'"matrix":\s*\[\s*0\s*,\s*(\d+)\s*\]', info.read_text(encoding="utf-8"))]
            if model_id == "nano2":  # one button: no reordering, its keymap writes the row out
                self.assertIn(order, ([], [0]))
                continue
            src = (REPO / "firmware" / folder / "keymap.c").read_text(encoding="utf-8")
            m = re.search(r"#\s*define PK_KEYS\(([^)]*)\)\s*\\?\s*\{ \{ ([^}]*) \} \}", src)
            self.assertIsNotNone(m, model_id)
            params = [p.strip() for p in m.group(1).split(",") if p.strip() != "..."]
            body = [p.strip() for p in m.group(2).split(",") if p.strip() != "__VA_ARGS__"]
            self.assertEqual([body.index(p) for p in params], order, model_id)


if __name__ == "__main__":
    unittest.main()
