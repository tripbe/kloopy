"""tests/run_all.py: no test file is left out, and a failure is never reported as good."""

import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401
import run_all  # noqa: E402

GOOD = "import unittest\nclass T(unittest.TestCase):\n    def test_a(self): pass\n"


class RunAllTests(unittest.TestCase):
    def run_it(self, files):
        folder = Path(tempfile.mkdtemp()) / "tests"
        folder.mkdir()
        for name, text in files.items():
            (folder / name).write_text(text, encoding="utf-8")
        out = io.StringIO()
        with mock.patch.object(run_all, "TESTS", folder), contextlib.redirect_stdout(out):
            return run_all.main(["2"]), out.getvalue()

    def test_every_file_once(self):
        files = sorted(run_all.TESTS.glob("test_*.py"))
        for n in (1, 3, 4, len(files) + 5):
            got = [name for names in run_all.shares(files, n) for name in names]
            self.assertEqual(sorted(got), sorted(f.stem for f in files))

    def test_good(self):
        code, text = self.run_it({"test_one.py": GOOD, "test_two.py": GOOD, "test_three.py": GOOD})
        self.assertEqual(code, 0, text)
        self.assertIn("3 tests, all good", text)

    def test_bad(self):
        for why, bad in (("fails", GOOD.replace("pass", "self.fail('broken here')")), ("crashes", "import os\nos._exit(3)\n"),
                         ("quits with 0", "import os\nos._exit(0)\n"), ("can't be read", "import no_such_module\n")):
            with self.subTest(why):
                code, text = self.run_it({"test_one.py": GOOD, "test_two.py": bad})
                self.assertEqual(code, 1, text)
                self.assertIn("FAILED", text)


if __name__ == "__main__":
    unittest.main()
