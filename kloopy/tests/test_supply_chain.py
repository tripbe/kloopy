"""Security review findings 3 and 7: pinned CI and packages, hardened scripts, checksums
for the ready-made firmware."""
import hashlib
import json
import re
import os
import shutil
import sys
import subprocess
import tempfile
import unittest
from unittest import mock
from pathlib import Path

import safe_env  # noqa: F401  before kloopy

ROOT = Path(__file__).resolve().parents[2]


class PinnedSupplyChainTests(unittest.TestCase):
    def test_actions_pinned_to_commits_and_image_to_digest(self):
        for wf in (ROOT / ".github" / "workflows").glob("*.yml"):
            text = wf.read_text(encoding="utf-8")
            for uses in re.findall(r"uses:\s*(\S+)", text):
                self.assertRegex(uses, r"@[0-9a-f]{40}$", f"{wf.name}: {uses}")
            for image in re.findall(r"container:\s*(\S+)", text):
                self.assertIn("@sha256:", image, f"{wf.name}: {image}")
        import sys
        sys.path.insert(0, str(ROOT / "kloopy"))
        from kloopy import firmware_manager as fm
        self.assertRegex(fm.CONTAINER_IMAGE, r"@sha256:[0-9a-f]{64}$")

    def test_lock_files_match_pins(self):
        req = ROOT / "packaging" / "requirements"
        pins = json.loads((req / "pins.json").read_text(encoding="utf-8"))
        for system in ("linux", "windows", "macos"):
            lock = (req / f"{system}.txt").read_text(encoding="utf-8")
            for name, version in {**pins["common"], **pins[system]}.items():
                m = re.search(rf"^{re.escape(name)}=={re.escape(version)} \\\n((?:\s+--hash=sha256:[0-9a-f]{{64}}.*\n)+)",
                              lock, re.M | re.I)
                self.assertIsNotNone(m, f"{system}: {name}=={version} missing or without hashes")
            self.assertNotIn(">=", lock)

    def test_builds_use_hash_checked_installs(self):
        for path in ("packaging/macos/build.sh", "packaging/windows/build.ps1", ".github/workflows/ci.yml",
                     "packaging/linux/build-appimage.sh"):
            text = (ROOT / path).read_text(encoding="utf-8")
            self.assertIn("--require-hashes", text, path)
            self.assertNotIn("--upgrade\", \"pip", text, path)
            self.assertNotIn("pip install --quiet --upgrade pip", text, path)
        self.assertIn("innosetup --version", (ROOT / ".github/workflows/windows-app.yml").read_text(encoding="utf-8"))
        appimage = (ROOT / "packaging/linux/build-appimage.sh").read_text(encoding="utf-8")
        self.assertRegex(appimage, r'APPIMAGETOOL_SHA256="[0-9a-f]{64}"')
        self.assertRegex(appimage, r'RUNTIME_SHA256="[0-9a-f]{64}"')
        self.assertIn("--runtime-file", appimage)  # no "continuous" runtime download
        self.assertNotIn("/continuous/", appimage)


class ScriptHardeningTests(unittest.TestCase):
    def test_desktop_entry_quotes_exec(self):
        self.assertIn('Exec="$SCRIPT_DIR/bin/kloopy"', (ROOT / "kloopy" / "install-desktop.sh").read_text(encoding="utf-8"))

    @unittest.skipIf(sys.platform == "win32" or shutil.which("bash") is None, "needs a POSIX shell")
    def test_flash_script_rejects_non_uf2(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            (t / "kloopy" / "firmware").mkdir(parents=True)
            (t / "firmware").mkdir()
            for script in ("flash-firmware.sh", "build-firmware.sh"):
                shutil.copy(ROOT / "kloopy" / script, t / "kloopy")
            shutil.copy(ROOT / "firmware" / "targets.json", t / "firmware")
            (t / "kloopy" / "firmware" / "kloopy-nano2-own.uf2").write_bytes(b"MZ" * 300)
            r = subprocess.run(["bash", str(t / "kloopy" / "flash-firmware.sh"), "nano2"],
                               capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("not UF2 firmware", r.stderr)
            # nothing is flashed without a backup unless the user says so (no terminal: no)
            (t / "kloopy" / "bin").mkdir()
            (t / "kloopy" / "bin" / "kloopy").write_text("#!/bin/sh\nexit 1\n")
            (t / "kloopy" / "bin" / "kloopy").chmod(0o755)
            (t / "kloopy" / "firmware" / "kloopy-nano2-own.uf2").write_bytes(b"UF2\n" + bytes(508))
            r = subprocess.run(["bash", str(t / "kloopy" / "flash-firmware.sh"), "nano2"], capture_output=True,
                               text=True, timeout=60, stdin=subprocess.DEVNULL,
                               env={**os.environ, "HOME": tmp, "XDG_CONFIG_HOME": str(t / "config")})
            self.assertEqual(r.returncode, 1)
            self.assertIn("NO BACKUP", r.stderr)
            self.assertIn("Nothing was flashed", r.stderr)
            # a drive that turns up although no trackball left, and one of another chip: not without asking.
            # (USER leads the script's /media/$USER/RPI-RP2 here; `sleep` is where the drive is plugged in.)
            if not Path("/media").is_dir():
                return
            (t / "kloopy" / "bin" / "kloopy").write_text("#!/bin/sh\nexit 0\n")  # there is a backup
            tools, drive = t / "tools", t / "RPI-RP2"
            tools.mkdir()
            for board, says in (("RPI-RP2", "no Ploopy trackball was seen to leave"), ("RP2350", "Timed out")):
                (tools / "sleep").write_text(
                    f"#!/bin/sh\nmkdir -p '{drive}'; printf 'Model: x\\nBoard-ID: {board}\\n' > '{drive}/INFO_UF2.TXT'\n")
                (tools / "sleep").chmod(0o755)
                shutil.rmtree(drive, ignore_errors=True)
                r = subprocess.run(["bash", str(t / "kloopy" / "flash-firmware.sh"), "nano2"], capture_output=True,
                                   text=True, timeout=60, stdin=subprocess.DEVNULL,
                                   env={**os.environ, "HOME": tmp, "XDG_CONFIG_HOME": str(t / "config"),
                                        "USER": "../" + str(t).lstrip("/"), "PATH": f"{tools}:{os.environ['PATH']}"})
                self.assertEqual(r.returncode, 1, r.stderr)
                self.assertIn(says, r.stderr)
                self.assertEqual([p.name for p in drive.iterdir()], ["INFO_UF2.TXT"])


class PrebuiltChecksumTests(unittest.TestCase):
    def setUp(self):
        import sys
        sys.path.insert(0, str(ROOT / "kloopy"))
        from kloopy import firmware_builder as fb
        self.fb = fb

    def test_shipped_files_match_sha256sums(self):
        folder = ROOT / "firmware" / "prebuilt"
        sums = (folder / "SHA256SUMS").read_text(encoding="utf-8").split("\n")
        listed = {line.split()[1]: line.split()[0] for line in sums if line.strip()}
        files = {p.relative_to(folder).as_posix() for p in folder.glob("*/*.uf2")}
        self.assertEqual(set(listed), files)
        self.assertEqual(list(folder.glob("*.uf2")), [])  # only variant folders hold firmware
        for name, digest in listed.items():
            self.assertEqual(hashlib.sha256((folder / name).read_bytes()).hexdigest(), digest, name)
            self.fb.verify_prebuilt(folder / name)

    def test_changed_or_unlisted_prebuilt_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "prebuilt"
            (folder / "standard").mkdir(parents=True)
            good = folder / "standard" / "a.uf2"
            good.write_bytes(b"x" * 512)
            (folder / "SHA256SUMS").write_text(f"{hashlib.sha256(good.read_bytes()).hexdigest()}  standard/a.uf2\n")
            self.fb.verify_prebuilt(good)
            good.write_bytes(b"y" * 512)
            with self.assertRaisesRegex(ValueError, "checksum"):
                self.fb.verify_prebuilt(good)
            other = folder / "standard" / "b.uf2"
            other.write_bytes(b"x" * 512)
            with self.assertRaisesRegex(ValueError, "not listed"):
                self.fb.verify_prebuilt(other)
            # the same file in another variant folder is a different entry
            (folder / "layer-gestures").mkdir()
            moved = folder / "layer-gestures" / "a.uf2"
            moved.write_bytes(b"x" * 512)
            with self.assertRaisesRegex(ValueError, "not listed"):
                self.fb.verify_prebuilt(moved)
            (folder / "SHA256SUMS").unlink()
            self.fb.verify_prebuilt(moved)  # someone's own folder of that name
            with mock.patch.object(self.fb, "prebuilt_dir", return_value=folder):
                with self.assertRaisesRegex(ValueError, "missing"):  # Kloopy's own
                    self.fb.verify_prebuilt(moved)
            outside = Path(tmp) / "c.uf2"
            outside.write_bytes(b"z")
            self.fb.verify_prebuilt(outside)  # not from a prebuilt folder: not checked here

    def test_links_and_dots_do_not_get_past_the_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "prebuilt"
            (folder / "standard").mkdir(parents=True)
            good, outside = folder / "standard" / "a.uf2", Path(tmp) / "a.uf2"
            for f in (good, outside):
                f.write_bytes(b"x" * 512)
            digest = hashlib.sha256(good.read_bytes()).hexdigest()
            (folder / "SHA256SUMS").write_text(f"{digest}  standard/a.uf2\n{digest}  a.uf2\n")
            self.fb.verify_prebuilt(folder / "standard" / ".." / "standard" / "a.uf2")
            (folder / "standard" / "bad.uf2").write_bytes(b"y" * 512)
            with self.assertRaisesRegex(ValueError, "not listed"):  # was not checked at all
                self.fb.verify_prebuilt(folder / "standard" / ".." / "standard" / ".." / "standard" / "bad.uf2")
            with self.assertRaisesRegex(ValueError, "outside"):  # its name alone is on the list
                self.fb.verify_prebuilt(folder / ".." / "a.uf2", root=folder)
            link = folder / "a.uf2"
            try:
                link.symlink_to(outside)
            except OSError:
                self.skipTest("no links here")  # Windows without developer mode
            with self.assertRaisesRegex(ValueError, "outside"):
                self.fb.verify_prebuilt(link)


if __name__ == "__main__":
    unittest.main()
