"""The tests' own safety net (safe_env.py): on in every file, and it holds."""

import ast
import os
import unittest
from pathlib import Path
from unittest import mock

import safe_env  # noqa: F401  before kloopy
from kloopy import hid_device, platform_support
from kloopy.profiles import default_config_dir

HERE = Path(__file__).resolve().parent


def first_imports(tree: ast.Module):
    """The modules a file loads when it is loaded, in order: (name, line)."""
    for node in tree.body:
        for n in ast.walk(node) if not isinstance(node, (ast.FunctionDef, ast.ClassDef)) else ():
            if isinstance(n, ast.Import):
                yield from ((a.name.split(".")[0], n.lineno) for a in n.names)
            elif isinstance(n, ast.ImportFrom) and not n.level:
                yield (n.module or "").split(".")[0], n.lineno


class SafeEnvTests(unittest.TestCase):
    def test_every_file_loads_it_before_kloopy(self):
        for path in sorted(HERE.glob("test*.py")):
            text = path.read_text(encoding="utf-8")
            tree = ast.parse(text)
            uses = any((isinstance(n, ast.ImportFrom) and (n.module or "").split(".")[0] == "kloopy")
                       or (isinstance(n, ast.Import) and any(a.name.split(".")[0] == "kloopy" for a in n.names))
                       for n in ast.walk(tree))
            if not uses:
                continue
            with self.subTest(path.name):
                order = [name for name, _line in first_imports(tree)]
                self.assertIn("safe_env", order)
                before = order[:order.index("safe_env")]
                self.assertFalse([n for n in before if n in ("kloopy", "tests_support") or n.startswith("test_")])

    def test_the_settings_folder_is_not_the_users(self):
        home = Path(safe_env.HOME).resolve()
        self.assertTrue(default_config_dir().resolve().is_relative_to(home))
        self.assertTrue(platform_support.config_base_dir().resolve().is_relative_to(home))
        self.assertTrue(Path.home().resolve().is_relative_to(home))

    def test_no_trackball_is_found_or_opened(self):
        self.assertEqual(hid_device.list_connected_ploopy_devices(), [])
        for backend in ("hidraw", "hidapi"):
            with mock.patch.dict(os.environ, {"KLOOPY_HID_BACKEND": backend}):
                self.assertEqual(hid_device.list_connected_ploopy_devices(), [])
                with self.assertRaises(hid_device.HidDeviceError):
                    hid_device._open_transport("/dev/hidraw0")


if __name__ == "__main__":
    unittest.main()
