"""Tests for kloopy.resources: a source checkout vs. the frozen (installed) Windows app."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import firmware_builder as fb  # noqa: E402
from kloopy import firmware_manager as fm  # noqa: E402
from kloopy import platform_support, resources  # noqa: E402
from kloopy.devices import MODEL_APLUS  # noqa: E402


class CheckoutLayoutTests(unittest.TestCase):
    def test_checkout_paths_are_the_repo(self):
        self.assertFalse(resources.FROZEN)
        repo = Path(__file__).resolve().parents[2]
        self.assertEqual(resources.REPO_DIR, repo)
        self.assertEqual(fb.REPO_DIR, repo)
        self.assertEqual(fb.UF2_DIR, repo / "kloopy" / "firmware")
        self.assertTrue((resources.FIRMWARE_DIR / "targets.json").is_file())
        self.assertEqual(resources.cli_command(), [sys.executable])

    def test_prebuilt_firmware_found(self):
        uf2 = fb.prebuilt_uf2(MODEL_APLUS)
        self.assertIsNotNone(uf2)
        self.assertEqual(uf2.parent, resources.FIRMWARE_DIR / "prebuilt" / "standard")


class FrozenAppTests(unittest.TestCase):
    """The installed app: no checkout, so only the cloud build; output in the cache folder."""

    def setUp(self):
        p = mock.patch.object(resources, "FROZEN", True)
        p.start()
        self.addCleanup(p.stop)

    def test_local_and_container_unavailable(self):
        self.assertIn("source checkout", fb.build_tools_missing())
        self.assertIn("source checkout", fm.method_missing(fm.METHOD_CONTAINER))

    def test_github_repo_default_and_override(self):
        with mock.patch.dict(os.environ, {"KLOOPY_GITHUB_REPO": ""}):
            self.assertEqual(fm.github_repo(), resources.DEFAULT_GITHUB_REPO)
        with mock.patch.dict(os.environ, {"KLOOPY_GITHUB_REPO": "someone/fork"}):
            self.assertEqual(fm.github_repo(), "someone/fork")

    def test_cloud_build_runs_the_cli_executable(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "Kloopy.exe"
            cli = Path(tmp) / "kloopy-cli.exe"
            exe.write_bytes(b"")
            cli.write_bytes(b"")
            recipe = fm.Recipe(name="test", model_id="aplus", options=fb.default_options(MODEL_APLUS))
            with mock.patch.object(sys, "executable", str(exe)):
                cmd = fm.build_command(MODEL_APLUS, recipe, fm.METHOD_CLOUD)
        self.assertEqual(cmd[:2], [str(cli), "--cloud-build"])
        self.assertIn("--repo", cmd)

    def test_output_and_cwd_in_cache_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(platform_support, "cache_base_dir", return_value=Path(tmp)):
                out = resources.output_firmware_dir()
                self.assertEqual(out, Path(tmp) / "kloopy" / "firmware")
                self.assertEqual(fm.method_cwd(fm.METHOD_CLOUD), out)
                self.assertTrue(out.is_dir())


class AppEntryTests(unittest.TestCase):
    def test_cloud_build_dispatch(self):
        from kloopy import app

        with mock.patch("kloopy.cloud_build.main", return_value=7) as cloud_main:
            self.assertEqual(app.main(["--cloud-build", "--repo", "a/b"]), 7)
        cloud_main.assert_called_once_with(["--repo", "a/b"])

    @unittest.skipUnless(sys.platform == "win32", "Windows install folders")
    def test_add_tool_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "GitHub CLI").mkdir()
            env = {"ProgramFiles": tmp, "ProgramW6432": "", "LOCALAPPDATA": "", "PATH": r"C:\Windows"}
            with mock.patch.dict(os.environ, env):
                resources.add_tool_paths()
                parts = os.environ["PATH"].split(os.pathsep)
                self.assertIn(str(Path(tmp) / "GitHub CLI"), parts)
                resources.add_tool_paths()  # no duplicates
                self.assertEqual(os.environ["PATH"].split(os.pathsep).count(str(Path(tmp) / "GitHub CLI")), 1)


    def test_add_tool_paths_macos(self):
        """An app started from Finder gets a minimal PATH; Homebrew's folders are added once."""
        from kloopy import platform_support

        real_is_dir = Path.is_dir
        brew = Path("/usr/local/bin")
        with mock.patch.object(platform_support, "IS_WINDOWS", False), \
                mock.patch.object(platform_support, "IS_MACOS", True), \
                mock.patch.object(Path, "is_dir", lambda p: p == brew), \
                mock.patch.dict(os.environ, {"PATH": "/usr/bin:/bin"}):
            resources.add_tool_paths()
            resources.add_tool_paths()
            parts = os.environ["PATH"].split(os.pathsep)
            self.assertEqual(parts.count(str(brew)), 1)
            self.assertNotIn("/opt/homebrew/bin", parts)
        self.assertIs(Path.is_dir, real_is_dir)

    def test_qmks_own_folders_are_found(self):
        """QMK's installer keeps its compiler where only the qmk command looks (docs/BUILD_MACOS.md)."""
        from kloopy import platform_support

        for mac, folder in ((True, "Library/Application Support/qmk/bin"), (False, ".local/share/qmk/bin")):
            with self.subTest(mac=mac), tempfile.TemporaryDirectory() as tmp:
                (Path(tmp) / folder).mkdir(parents=True)
                with mock.patch.multiple(platform_support, IS_WINDOWS=False, IS_MACOS=mac), \
                        mock.patch.object(Path, "home", lambda tmp=tmp: Path(tmp)), \
                        mock.patch.dict(os.environ, {"PATH": "/usr/bin", "XDG_DATA_HOME": ""}):
                    resources.add_tool_paths()
                    resources.add_tool_paths()
                    parts = os.environ["PATH"].split(os.pathsep)
                    self.assertEqual((parts[0], parts.count(str(Path(tmp) / folder))), ("/usr/bin", 1))


if __name__ == "__main__":
    unittest.main()


class PackagedDataTests(unittest.TestCase):
    """Every installed app (PyInstaller spec) carries the firmware data files the app reads
    from resources.FIRMWARE_DIR; without variants.json the ready-made firmware is hidden."""

    def test_every_spec_bundles_the_firmware_data_files(self):
        repo = Path(__file__).resolve().parents[2]
        specs = sorted((repo / "packaging").glob("*/kloopy.spec"))
        self.assertGreaterEqual(len(specs), 3)
        for spec in specs:
            text = spec.read_text(encoding="utf-8")
            for name in ("targets.json", "variants.json"):
                with self.subTest(spec=spec.parent.name, file=name):
                    self.assertIn(f'(str(REPO / "firmware" / "{name}"), "firmware")', text)
