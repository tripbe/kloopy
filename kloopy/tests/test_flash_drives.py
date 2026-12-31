"""The bootloader drive: whose is it, does it mount, and what the window says when something goes wrong."""

import os
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PyQt6.QtCore import QEventLoop, QTimer
from PyQt6.QtWidgets import QMessageBox

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import build_dialog as bd
from kloopy import firmware_builder as fb
from kloopy import firmware_manager as fm
from kloopy import flash_backup, picoboot
from kloopy import platform_support as ps
from kloopy.devices import MODEL_APLUS
from test_flash_steps import FlashCase

NO, YES = QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes


class DriveTests(FlashCase):
    def new(self, reboot="confirm", connected=True, **kw):
        dlg = bd.BuildFlashDialog(MODEL_APLUS, lambda: reboot, backup=lambda: "kept.json",
                                  after_flash=lambda r: "Reconnected.", can_backup=lambda: connected, **kw)
        self.addCleanup(dlg.deleteLater)
        dlg.check_file(str(self.file(pid=0x81DB)))
        return dlg

    def click(self, dlg):
        dlg.btn_next.click()
        dlg._timer.stop()

    def polls(self, dlg, n):
        for _ in range(n):
            dlg._poll()
        dlg._timer.stop()

    def test_an_unmounted_drive_that_was_there_before(self):
        def mount():
            self.drives = [self.drive]
            return self.drive

        for reboot, connected in ((False, False), (True, True)):
            for mounts_later in (False, True):
                self.here, self.drives, self.asked, self.answers = connected, [], 0, [NO]
                tries = [OSError("not yet")] if mounts_later else []

                def try_mount():
                    if tries:
                        raise tries.pop()
                    return mount()

                with mock.patch.object(fb, "rp2_block_device", lambda: Path("/dev/x")), \
                        mock.patch.object(fb, "try_mount_rp2", try_mount):
                    dlg = self.new(reboot, connected)
                    self.click(dlg)
                    self.here = False
                    self.polls(dlg, 8)
                self.assertEqual((self.asked, self.copied()), (1, []))
                self.assertIn("Cancelled", dlg.status.text())

    def test_a_drive_after_the_trackball_came_back(self):
        dlg = self.new("off")
        self.click(dlg)
        self.here = False
        dlg._poll()
        self.here = True  # missed the button: it runs normally again
        self.polls(dlg, 5)
        self.drives, self.answers = [self.drive], [NO]  # another board's
        self.polls(dlg, 5)
        self.assertEqual((self.asked, self.copied()), (1, []))

    def test_mounting_is_tried_again_and_the_reason_is_told(self):
        tries = []

        def refuse():
            tries.append(1)
            raise OSError("Object /org/x is not a mountable filesystem")

        with mock.patch.object(fb, "try_mount_rp2", refuse):
            dlg = self.new()
            self.click(dlg)
            self.here = False
            with mock.patch.object(fb, "rp2_block_device", lambda: Path("/dev/x")):
                self.polls(dlg, 40)
                dlg._deadline = 0
                self.polls(dlg, 1)
        self.assertEqual(len(tries), 11)
        self.assertEqual(dlg.log.toPlainText().count("mount failed"), 1)
        self.assertIn("not a mountable filesystem", dlg.status.text())
        self.assertIn("import the backup kept.json before you flash again", dlg.status.text())

    def test_udisks_says_why(self):
        with mock.patch.object(fb, "find_rp2_mount", lambda: None), \
                mock.patch.object(fb, "rp2_block_device", lambda: Path("/dev/x")), \
                mock.patch.object(fb.shutil, "which", lambda _n: "/usr/bin/udisksctl"), \
                mock.patch.object(fb.subprocess, "run",
                                  lambda *a, **k: subprocess.CompletedProcess(a, 1, "", "Not authorized")):
            with self.assertRaisesRegex(OSError, "Not authorized"):
                fb.try_mount_rp2()

    def test_a_second_drive_on_linux(self):
        mounts = ("/dev/sdb1 /run/media/u/RPI-RP2 vfat rw 0 0\n/dev/sdc1 /run/media/u/RPI-RP21 vfat rw 0 0\n"
                  "/dev/sdd1 /run/media/u/RPI-RP2-notes vfat rw 0 0\n")
        with mock.patch.object(Path, "read_text", lambda *a, **k: mounts), mock.patch.dict(os.environ, {"USER": "u"}):
            found = {p.as_posix() for p in ps._linux_candidates()}
        self.assertIn("/run/media/u/RPI-RP21", found)
        self.assertNotIn("/run/media/u/RPI-RP2-notes", found)

    def test_finished_behind_the_question(self):
        dlg = self.new()
        self.click(dlg)
        self.here, self.drives = False, [self.drive]
        dlg._poll()
        self.drives = []
        dlg._poll()

        def answer(*_a, **_k):
            self.here = True
            dlg._poll()
            return YES

        with mock.patch.object(QMessageBox, "question", answer):
            dlg.btn_cancel.click()
        self.assertIn("✔ Done", dlg.status.text())

    def test_a_build_that_cant_start(self):
        for full in (True, False):
            dlg = self.new()
            prepare = mock.Mock(side_effect=OSError(28, "No space left on device")) if full else lambda *a: None
            with mock.patch.object(fm, "prepare_build", prepare), \
                    mock.patch.object(fm, "build_command", lambda *a: ["/nonexistent/x"]):
                dlg.start()
                if not full:
                    loop = QEventLoop()
                    QTimer.singleShot(300, loop.quit)
                    loop.exec()
            self.assertFalse(dlg.is_busy())
            self.assertIn("couldn't start", dlg.status.text())

    def test_an_exported_backup_with_remains(self):
        flash = bytearray(b"\xff" * picoboot.FLASH_SIZE)
        flash[0:4096] = b"\x01" * 4096
        flash[20:38] = bytes((18, 1)) + bytes(6) + struct.pack("<HH", 0x5043, 0x81DB) + bytes(6)
        flash[90112:90120] = b"KLRI" + struct.pack("<I", 0x1234)  # of the Kloopy firmware before
        flash[-8192:-7692] = b"\x12" * 500  # settings
        path = self.tmp / "exported.uf2"
        path.write_bytes(flash_backup.to_uf2(bytes(flash)))
        self.recipe = "stock"
        dlg = self.run_to_flash(path)
        self.finish(dlg)
        self.assertIn("✔ Done", dlg.status.text())


class ContainerTests(unittest.TestCase):
    def test_it_can_be_stopped(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(fm, "container_runtime", lambda: "docker"), \
                mock.patch.object(fm, "container_cache_dir", lambda: Path(tmp) / "cache"), \
                mock.patch.object(fb, "REPO_DIR", Path(tmp)), mock.patch.object(fm.subprocess, "run") as run:
            cmd = fm.build_command(MODEL_APLUS, fm.Recipe("x", MODEL_APLUS.model_id), fm.METHOD_CONTAINER)
            fm.stop_container(cmd)
            name = cmd[cmd.index("--name") + 1]
            self.assertEqual(run.call_args.args[0], ["docker", "kill", name])
            fm.stop_container(["bash", "build-firmware.sh", "aplus"])
            self.assertEqual(run.call_count, 1)


class LibraryTests(unittest.TestCase):
    def test_a_full_disk_loses_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            found = fb.check_firmware_file(fb.prebuilt_uf2(MODEL_APLUS), MODEL_APLUS)
            entry = fm.add_file_to_library(found, "aplus", base)

            def full(path, *_a, **_k):
                open(path, "w").close()
                raise OSError(28, "No space left on device")

            with mock.patch.object(Path, "write_text", full), self.assertRaises(OSError):
                fm.mark_flashed(entry)
            self.assertEqual(len(fm.list_library("aplus", base)), 1)


if __name__ == "__main__":
    unittest.main()
