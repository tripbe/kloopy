"""What is still to set up for building firmware."""

import ast
import os
import shlex
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import build_setup as bs
from kloopy import cloud_build
from kloopy import firmware_manager as fm
from kloopy import resources


class NoConsoleWindowTests(unittest.TestCase):
    """The installed app on Windows has no console, so each program that Kloopy asks something opened one. It took the
    focus from "Set Up Building", which looks again when it gets the focus back: windows without end."""

    def test_every_program_that_is_asked_gets_no_window(self):
        for module in (bs, fm, cloud_build):
            calls = [n for n in ast.walk(ast.parse(Path(module.__file__).read_text(encoding="utf-8")))
                     if isinstance(n, ast.Call) and ast.unparse(n.func) == "subprocess.run"
                     and any(k.arg == "capture_output" for k in n.keywords)]  # the others write to the build log
            self.assertTrue(calls)
            for n in calls:
                self.assertIn("NO_WINDOW", " ".join(ast.unparse(k.value) for k in n.keywords if k.arg == "creationflags"),
                              f"{module.__name__}, line {n.lineno}")


class BuildSetupTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.there, self.answers = set(), {}
        for p in (mock.patch.object(bs.shutil, "which", lambda t: t if t in self.there else None),
                  mock.patch.object(bs, "_run", self.run_), mock.patch.object(bs, "system", lambda: bs.DEBIAN),
                  mock.patch.object(fm, "default_config_dir", lambda: self.dir),
                  mock.patch.object(resources, "github_repo_override", lambda: ""),
                  mock.patch.object(resources, "FROZEN", True)):
            p.start()
            self.addCleanup(p.stop)

    def run_(self, *args):
        for key, answer in self.answers.items():
            if key in " ".join(args):
                return True, answer
        return False, ""

    def done(self, method):
        return [s.done for s in bs.steps(method)]

    def test_the_installed_app_says_how_to_build_here(self):
        for here, page in ((bs.MAC, "BUILD_MACOS.md"), (bs.WINDOWS, "BUILD_WINDOWS.md"), (bs.DEBIAN, "README.md")):
            with mock.patch.object(bs, "system", lambda here=here: here):
                self.assertIn(page, bs.installed_app_note())
        with mock.patch.object(resources, "FROZEN", False):
            self.assertEqual(bs.installed_app_note(), "")

    def test_github_from_nothing_to_ready(self):
        cloud = fm.METHOD_CLOUD
        self.assertEqual(self.done(cloud), [False, None, None, None])
        self.assertEqual(bs.next_step(bs.steps(cloud)).command, "sudo apt install gh")
        self.there.add("gh")
        self.assertEqual(self.done(cloud), [True, False, None, None])
        self.answers["api user"] = "somebody"
        found = bs.steps(cloud)  # the app's own repository, where they may not write
        self.assertEqual([s.done for s in found], [True, True, False, None])
        self.assertIn("somebody/kloopy", found[2].why)
        self.answers["repos/somebody/kloopy --jq"] = "true"
        bs.save_repo("https://github.com/somebody/kloopy.git")
        self.assertEqual(fm.github_repo(), "somebody/kloopy")
        found = bs.steps(cloud)
        self.assertEqual([s.done for s in found], [True, True, True, False, False])
        self.assertEqual(found[3].link, "https://github.com/somebody/kloopy/actions")
        self.answers["actions/workflows"] = "disabled_fork"
        self.assertEqual(self.done(cloud)[3], False)
        self.answers["actions/workflows"] = "active"
        self.answers["compare/tripbe:main...main"] = "12"
        self.assertEqual(bs.next_step(bs.steps(cloud)).command, "gh repo sync somebody/kloopy")
        self.answers["compare/tripbe:main...main"] = "0"
        self.assertIsNone(bs.next_step(bs.steps(cloud)))

    def test_only_a_repository_is_kept(self):
        for bad in ("kloopy", "--evil", "a/..", "https://example.com/a/b", "a/b/c"):
            with self.assertRaises(ValueError, msg=bad):
                bs.save_repo(bad)
        fm.build_repo_file().write_text('{"repo": "--evil/x y"}')
        self.assertEqual(fm.github_repo(), resources.DEFAULT_GITHUB_REPO)
        bs.save_repo("me/kloopy")
        bs.save_repo("")
        self.assertEqual(fm.saved_repo(), "")

    def test_container_and_local(self):
        self.assertEqual(self.done(fm.METHOD_CONTAINER), [False, None])
        self.there.add("podman")
        self.assertEqual(self.done(fm.METHOD_CONTAINER), [True, False])
        self.answers["podman info"] = ""
        self.assertEqual(self.done(fm.METHOD_CONTAINER), [True, True])
        with mock.patch.dict(bs.os.environ, QMK_DIR=str(self.dir / "qmk")):
            self.there |= {"bash", "make", "git", "qmk"}
            found = bs.steps(fm.METHOD_LOCAL)
            self.assertEqual([s.done for s in found], [False, False])
            self.assertIn("arm-none-eabi-gcc", found[0].why)
            self.there.add("arm-none-eabi-gcc")
            (self.dir / "qmk/keyboards/ploopyco").mkdir(parents=True)
            (self.dir / "qmk/modules/drashna").mkdir(parents=True)
            self.assertEqual(self.done(fm.METHOD_LOCAL), [True, True])

    def test_the_command_is_safe_to_paste(self):
        tree = "/tmp/my $dir/`x`/qmk"
        with mock.patch.dict(os.environ, {"QMK_DIR": tree}):
            command = bs.steps(fm.METHOD_LOCAL)[1].command
        self.assertTrue(command.endswith(f" '{Path(tree)}'"), command)
        self.assertEqual(shlex.split(command)[2], str(Path(tree)))

    def test_the_installed_app_can_only_use_github(self):
        self.assertEqual(bs.methods(), [fm.METHOD_CLOUD])
        with mock.patch.object(resources, "FROZEN", False), mock.patch.object(bs.sys, "platform", "linux"):
            self.assertEqual(set(bs.methods()), {fm.METHOD_CLOUD, fm.METHOD_CONTAINER, fm.METHOD_LOCAL})


class SystemTests(unittest.TestCase):
    def test_distributions(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(bs.sys, "platform", "linux"):
            f = Path(tmp) / "os-release"
            for text, want in (('ID=manjaro\nID_LIKE=arch\n', bs.ARCH), ('ID=ubuntu\nID_LIKE=debian\n', bs.DEBIAN),
                               ('ID="opensuse-tumbleweed"\nID_LIKE="opensuse suse"\n', bs.SUSE), ("ID=nixos\n", bs.OTHER)):
                f.write_text(text)
                self.assertEqual(bs.system(f), want)
            self.assertEqual(bs.system(Path(tmp) / "none"), bs.OTHER)


if __name__ == "__main__":
    unittest.main()
