"""The user's names for their trackballs."""

import tempfile
import unittest
from pathlib import Path

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import trackball_names as tn
from kloopy.devices import MODEL_APLUS
from kloopy.hid_device import DiscoveredDevice

A, B = "0123456789ABCDEF" + "0" * 16, "0123456789AB1A2B" + "0" * 16


def found(serial, port=""):
    return DiscoveredDevice("/dev/hidraw1", MODEL_APLUS, "Ploopy A+", 0x5043, 1, serial, port)


class TrackballNameTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name) / "new"

    def test_kept_changed_and_removed(self):
        self.assertEqual(tn.get(A, self.base), "")
        self.assertEqual(tn.put(A, "  The\tblack\none ", self.base), "The black one")
        tn.put(B, "Büro", self.base)
        self.assertEqual((tn.get(A, self.base), tn.get(B, self.base)), ("The black one", "Büro"))
        tn.put(A, "", self.base)
        self.assertEqual((tn.get(A, self.base), tn.get(B, self.base)), ("", "Büro"))
        self.assertEqual(len(tn.put(A, "x" * 99, self.base)), tn.MAX_LENGTH)

    def test_not_twice_and_not_without_a_serial_number(self):
        tn.put(A, "Desk", self.base)
        tn.put(A, "desk", self.base)  # its own
        with self.assertRaisesRegex(ValueError, "already"):
            tn.put(B, "DESK", self.base)
        with self.assertRaisesRegex(ValueError, "no serial"):
            tn.put("", "Desk", self.base)
        self.assertEqual(tn.get(None, self.base), "")

    def test_a_damaged_file_is_no_problem(self):
        self.base.mkdir()
        for text in ("{", "[]", '{"schema": "kloopy-trackball-names-v1", "names": [1]}'):
            (self.base / tn.FILE_NAME).write_text(text)
            self.assertEqual(tn.get(A, self.base), "")

    def test_titles(self):
        self.assertEqual(tn.title(found(B, "3-1.1"), True, self.base), "A+")
        self.assertEqual(tn.title(found(B, "3-1.1"), False, self.base), "A+ …1A2B, USB 3-1.1")
        self.assertEqual(tn.title(found("", ""), False, self.base), "A+")
        self.assertNotEqual(found(A).short_serial, found(B).short_serial)
        tn.put(B, "Desk", self.base)
        self.assertEqual(tn.title(found(B, "3-1.1"), False, self.base), "Desk (A+)")


if __name__ == "__main__":
    unittest.main()
