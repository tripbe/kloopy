import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import button_messages as bm, own_names  # noqa: E402
from kloopy.custom_channel import BUTTON_HOLD, BUTTON_TAP  # noqa: E402


class ButtonMessageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

    def test_store(self):
        self.assertEqual(bm.load("aplus", "S1", self.base), {})
        bm.set_text("Copy", 0, 2, 0, "aplus", "S1", self.base)
        bm.set_text("  Paste\n now ", 3, 1, BUTTON_HOLD, "aplus", "S1", self.base)
        bm.set_text("x" * 99, 3, 1, BUTTON_TAP, "aplus", "S1", self.base)
        got = bm.load("aplus", "S1", self.base)
        self.assertEqual(bm.text_for(got, 0, 2), "Copy")
        self.assertEqual(bm.text_for(got, 3, 1, BUTTON_HOLD), "Paste now")
        self.assertEqual(len(bm.text_for(got, 3, 1, BUTTON_TAP)), bm.MAX_CHARS)
        self.assertEqual(bm.text_for(got, 3, 1), "")
        self.assertEqual(bm.text_for(got, 7, 1), "")
        self.assertEqual(bm.load("aplus", "S2", self.base), {})  # only this trackball
        bm.set_text("", 0, 2, 0, "aplus", "S1", self.base)
        self.assertNotIn(0, bm.load("aplus", "S1", self.base))

    def test_swapped_layers(self):
        self.assertEqual(bm.swapped({1: {(0, 0): "a"}, 2: {(0, 0): "b"}, 5: {(1, 0): "c"}}, 1, 2),
                         {2: {(0, 0): "a"}, 1: {(0, 0): "b"}, 5: {(1, 0): "c"}})

    def test_broken_file(self):
        (self.base / bm.BUTTON_MESSAGES_FILE).write_text('{"S1:0": {"7": "no such action", "x": "y", "0": 5}, "S1:q": 3}')
        self.assertEqual(bm.load("aplus", "S1", self.base), {})
        (self.base / bm.BUTTON_MESSAGES_FILE).write_text("nonsense")
        self.assertEqual(bm.load("aplus", "S1", self.base), {})

    def test_goes_to_another_trackball_with_the_names(self):
        bm.set_text("Copy", 0, 2, 0, "aplus", "S1", self.base)
        bm.set_text("Old", 4, 1, 0, "aplus", "S2", self.base)
        own_names.write(own_names.read("aplus", "S1", self.base), "aplus", "S2", self.base)
        self.assertEqual(bm.load("aplus", "S2", self.base), {0: {(2, 0): "Copy"}})


if __name__ == "__main__":
    unittest.main()
