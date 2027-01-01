"""The firmware window's guards: the backup, the bootloader drive, the file, and what counts as done.
All with a simulated trackball and folders instead of drives."""

import dataclasses
import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from tests_support import patch_window, qt_app  # noqa: E402
from PyQt6.QtCore import QProcess  # noqa: E402
from PyQt6.QtWidgets import QMessageBox  # noqa: E402

from kloopy import build_dialog as bd  # noqa: E402
from kloopy import firmware_builder as fb  # noqa: E402
from kloopy import firmware_log, firmware_manager  # noqa: E402
from kloopy.custom_channel import (  # noqa: E402
    CMD_CUSTOM_SAVE, PLOOPY_CUSTOM_CHANNEL, SAVE_OP_BOOTLOADER, CustomChannelClient)
from kloopy.devices import MODEL_ADEPT, MODEL_APLUS  # noqa: E402
from kloopy.firmware_variants import BUILD_MARKER  # noqa: E402
from kloopy.hid_device import DiscoveredDevice, MockPloopyDevice  # noqa: E402

RP2040 = 0xE48BFF56


def uf2(pid=None, recipe=None, blocks=3, total=None, families=(RP2040,), base=0x10000000, skip=None, vid=0x5043,
        built=""):
    """A made-up firmware file: blocks of 256 bytes with a USB descriptor and a recipe marker."""
    image = bytearray(256 * blocks)
    if pid is not None:
        image[20:38] = bytes((18, 1)) + bytes(6) + struct.pack("<HH", vid, pid) + bytes(6)
    if recipe is not None:
        image[64:72] = b"KLRI" + struct.pack("<I", recipe)
    if built:  # "2026-12-26 23:43"
        text = BUILD_MARKER + built.replace(" ", "-").encode() + b":07"
        image[128:128 + len(text)] = text
    out = b""
    for i in range(blocks):
        fam = families[i % len(families)]
        number = 0 if i == skip else i
        head = struct.pack("<8I", 0x0A324655, 0x9E5D5157, 0x2000 if fam else 0, base + 256 * i, 256, number,
                           total or blocks, fam or 0)
        out += head + bytes(image[256 * i:256 * i + 256]).ljust(476, b"\0") + struct.pack("<I", 0x0AB16F30)
    return out


class Base(unittest.TestCase):
    def setUp(self):
        self.app = qt_app()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.drive = self.tmp / "RPI-RP2"
        self.drive.mkdir()
        self.settings = self.tmp / "settings"
        for module in (firmware_log, firmware_manager):  # never the real settings folder
            p = mock.patch.object(module, "default_config_dir", lambda: self.settings)
            p.start()
            self.addCleanup(p.stop)

    def file(self, name="mine.uf2", **kw):
        p = self.tmp / name
        p.write_bytes(uf2(**kw))
        return p


class FirmwareFileTests(Base):
    def check(self, model=MODEL_APLUS, **kw):
        return fb.check_firmware_file(self.file(**kw), model)

    def test_reads_the_trackball_and_the_recipe_from_the_file(self):
        got = self.check(pid=0x81DB, recipe=0xFB962E9B)
        self.assertEqual((got.fits, got.chip_known, got.recipe_id), (True, True, 0xFB962E9B))
        got = self.check(vid=0x1234, pid=0x5C47)  # another maker's id, or a chance match
        self.assertEqual((got.fits, got.recipe_id), (False, None))
        self.assertFalse(self.check(families=(None,)).chip_known)

    def test_refuses_what_cannot_be_right(self):
        for words, kw in (
            ("for the Ploopy Adept", dict(pid=0x5C47)),
            ("another Ploopy trackball", dict(pid=0x0001)),
            ("another chip", dict(families=(0x68ED2B88,))),
            ("mixes firmware", dict(families=(RP2040, 0x68ED2B88))),
            ("mixes firmware", dict(families=(RP2040, None))),
            ("should have 9", dict(total=9)),
            ("blocks are missing", dict(skip=2)),
            ("flash memory", dict(base=0x20000000)),
            ("flash memory", dict(base=0x10001000)),
        ):
            with self.subTest(words, **kw), self.assertRaisesRegex(ValueError, words):
                self.check(**kw)

    def test_shipped_files_fit_only_their_trackball(self):
        n = 0
        for p in sorted(fb.prebuilt_dir().glob("*/*aplus*.uf2")):
            n += 1
            self.assertTrue(fb.check_firmware_file(p, MODEL_APLUS).fits)
            with self.assertRaises(ValueError):
                fb.check_firmware_file(p, MODEL_ADEPT)
        self.assertTrue(n)


class FlashCase(Base):
    """One run, driven by hand: `here` is whether the trackball is on USB, `drives` what is mounted."""

    def setUp(self):
        super().setUp()
        self.here, self.drives, self.answers, self.asked = True, [], [], 0
        self.built = ("2026-12-25", "")  # the date and time it reports then
        self.recipe = None  # what the trackball reports when it is back; "stock": not Kloopy's
        self.backups, self.restored = [], []

        def question(*_a, **_k):
            self.asked += 1
            return self.answers.pop(0)

        self.dev = dev = mock.Mock(model=MODEL_APLUS, path="x", serial="E1")
        probe = CustomChannelClient.probe_telemetry

        def telemetry(client, strict=False):
            tel = probe(client)
            return None if self.recipe == "stock" else dataclasses.replace(tel, recipe_id=self.recipe)

        for p in (
            mock.patch.object(bd, "list_connected_ploopy_devices", lambda: [dev] if self.here else []),
            mock.patch.object(bd, "PloopyDevice", self.returned),
            mock.patch.object(bd, "LET_GO_S", 0),
            mock.patch.object(CustomChannelClient, "probe_telemetry", telemetry),
            mock.patch.object(fb, "find_rp2_mounts", lambda: list(self.drives)),
            mock.patch.object(fb, "find_rp2_mount", lambda: next(iter(self.drives), None)),
            mock.patch.object(fb, "rp2_block_device", lambda: None),
            mock.patch.object(QMessageBox, "question", question),
        ):
            p.start()
            self.addCleanup(p.stop)

    def returned(self, **kw):
        dev = MockPloopyDevice(model=kw["model"])
        dev.build_date, dev.build_time = self.built
        return dev

    def run_to_flash(self, path, backup=None, **kw):
        dlg = bd.BuildFlashDialog(MODEL_APLUS, lambda: "confirm",
                                  backup=backup or (lambda: self.backups.append(1) or "kept.json"),
                                  after_flash=lambda r: self.restored.append(r) or "Reconnected.", **kw)
        self.addCleanup(dlg.deleteLater)
        self.done = []
        dlg.flashed.connect(lambda: self.done.append(1))
        dlg.check_file(str(path))
        self.assertEqual(self.backups, [])  # not before the click on Flash
        dlg.btn_next.click()
        dlg._timer.stop()
        return dlg

    def finish(self, dlg):
        """The trackball leaves, its drive appears, the file is copied, the trackball is back."""
        self.here, self.drives = False, [self.drive]
        dlg._poll()
        self.assertEqual(dlg._stage, "wait_device", dlg.log.toPlainText())
        self.drives = []
        dlg._poll()
        self.here = True
        dlg._poll()
        dlg._timer.stop()

    def copied(self):
        return sorted(p.name for p in self.drive.iterdir())


class FlashGuardTests(FlashCase):
    def test_a_good_run(self):
        self.recipe = 0x1234
        dlg = self.run_to_flash(self.file(pid=0x81DB, recipe=0x1234))
        self.assertIn("hold any of its buttons for 2 seconds", dlg.status.text())
        self.assertTrue(dlg.is_busy() and dlg.btn_back.isHidden())
        dlg._go(bd.PAGE_CHOOSE)
        self.assertEqual(dlg.pages.currentIndex(), bd.PAGE_FLASH)  # a run stays on its page
        self.finish(dlg)
        self.assertEqual((self.done, self.restored, self.backups, self.asked), ([1], [True], [1], 0))
        self.assertIn("✔ Done", dlg.status.text())
        self.assertTrue(dlg.btn_back.isHidden())

    def test_cancel(self):
        withdrawn = []
        for gone, words in ((False, "Nothing was flashed"), (True, "Unplug the trackball")):
            self.here, self.drives, self.backups = True, [], []
            dlg = self.run_to_flash(self.file(pid=0x81DB), withdraw=lambda: withdrawn.append(1))
            self.assertFalse(dlg.btn_cancel.isHidden())
            self.assertTrue(dlg.btn_close.isHidden())
            self.here = not gone
            dlg._poll()
            dlg.btn_cancel.click()
            self.assertIn(words, dlg.status.text())
            self.assertFalse(dlg.is_busy() or dlg._timer.isActive())
            self.assertTrue(dlg.btn_cancel.isHidden())
            self.assertFalse(dlg.btn_close.isHidden() or dlg.btn_back.isHidden())
            self.drives = [self.drive]
            self.assertEqual(self.copied(), [])
        self.assertEqual(withdrawn, [1])  # only while the trackball still waited
        # once the firmware is copied, it asks first
        self.here, self.drives, self.backups = True, [], []
        dlg = self.run_to_flash(self.file(pid=0x81DB))
        self.here, self.drives = False, [self.drive]
        dlg._poll()
        dlg._timer.stop()
        self.answers = [QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes]
        dlg.btn_cancel.click()
        self.assertEqual(dlg._stage, "wait_device")
        dlg.btn_cancel.click()
        self.assertIn("already on the trackball", dlg.status.text())

    def test_the_trackball_stops_waiting(self):
        from kloopy.custom_channel import (
            BOOT_ARMED, BOOT_TIMED_OUT, CMD_CUSTOM_SAVE, PLOOPY_CUSTOM_CHANNEL, SAVE_OP_BOOTLOADER)

        dev = MockPloopyDevice(model=MODEL_APLUS)
        dev.connect()
        dev.boot_auto_confirm = False
        dev.xfer(CMD_CUSTOM_SAVE, PLOOPY_CUSTOM_CHANNEL, SAVE_OP_BOOTLOADER)
        self.assertEqual(dev.boot_state, BOOT_ARMED)
        CustomChannelClient(dev.xfer).withdraw_boot_request()
        self.assertEqual(dev.boot_state, BOOT_TIMED_OUT)

    def test_no_backup_no_flash(self):
        def broken():
            raise OSError("disk full")

        for backup, words in ((broken, "disk full"), (lambda: None, "Cancelled")):
            dlg = self.run_to_flash(self.file(pid=0x81DB), backup=backup)
            self.assertIn(words, dlg.status.text())
            self.assertFalse(dlg.is_busy())
        # it was there when the window opened, but no longer
        there = [True]
        dlg = bd.BuildFlashDialog(MODEL_APLUS, lambda: self.fail("asked"), backup=lambda: "x",
                                  can_backup=lambda: there[0])
        self.addCleanup(dlg.deleteLater)
        dlg.check_file(str(self.file(pid=0x81DB)))
        there[0] = False
        dlg.btn_next.click()
        self.assertIn("no longer connected", dlg.status.text())

    def test_asks_about_a_drive_that_appears_while_the_trackball_is_still_there(self):
        for answer, files in ((QMessageBox.StandardButton.No, []), (QMessageBox.StandardButton.Yes, ["mine.uf2"])):
            self.asked, self.drives, self.answers, self.backups = 0, [], [answer], []
            dlg = self.run_to_flash(self.file(pid=0x81DB))
            self.drives = [self.drive]
            for _ in range(6):
                dlg._poll()
                if not dlg.is_busy() or dlg._stage == "wait_device":
                    break
            dlg._timer.stop()
            self.assertEqual((self.asked, self.copied()), (1, files))
            dlg.cancel()

    def test_two_drives_get_nothing(self):
        other = self.tmp / "other"
        other.mkdir()
        dlg = self.run_to_flash(self.file(pid=0x81DB))
        self.here, self.drives = False, [other, self.drive]
        dlg._poll()
        dlg._poll()
        self.assertIn("More than one", dlg.status.text())
        self.assertEqual((dlg._stage, self.copied(), list(other.iterdir())), ("wait_rp2", [], []))
        self.drives, self.answers = [self.drive], [QMessageBox.StandardButton.Yes]
        dlg._poll()  # asks which one is left
        dlg._poll()
        dlg._timer.stop()
        self.assertEqual((self.asked, self.copied()), (1, ["mine.uf2"]))
        dlg.cancel()
        # both there from the start: not even asked
        self.here, self.drives, self.backups = True, [other, self.drive], []
        dlg = self.run_to_flash(self.file("two.uf2", pid=0x81DB))
        self.assertIn("More than one", dlg.status.text())
        self.assertNotIn("two.uf2", self.copied())

    def test_not_done_unless_the_files_firmware_is_back(self):
        for back, words in (("stock", "without Kloopy"), (0x9999, "different firmware"), (None, "different firmware")):
            self.recipe, self.here, self.drives, self.backups, self.restored = back, True, [], [], []
            dlg = self.run_to_flash(self.file(pid=0x81DB, recipe=0x1234))
            self.finish(dlg)
            self.assertIn(words, dlg.status.text())
            self.assertNotIn("✔ Done", dlg.log.toPlainText())
            self.assertEqual((self.done, self.restored), ([], [True]))  # the buttons are still put back
            self.assertFalse(dlg.btn_back.isHidden())
        # a file that doesn't say what it is can't be compared
        self.recipe, self.here, self.drives, self.backups = "stock", True, [], []
        dlg = self.run_to_flash(self.file(pid=0x81DB))
        self.finish(dlg)
        self.assertEqual(self.done, [1])

    def test_a_file_that_changed_after_the_check_is_not_copied(self):
        path = self.file(pid=0x81DB)
        dlg = self.run_to_flash(path)
        path.write_bytes(uf2(pid=0x81DB, recipe=5))
        self.here, self.drives = False, [self.drive]
        dlg._poll()
        self.assertIn("has changed", dlg.status.text())
        self.assertEqual(self.copied(), [])

    def test_check_page_says_what_the_file_is(self):
        dlg = bd.BuildFlashDialog(MODEL_APLUS, lambda: self.fail("asked"), backup=lambda: "x", basic=True)
        self.addCleanup(dlg.deleteLater)
        dlg.check_file(str(self.file(pid=0x81DB, recipe=0xABCD)))
        self.assertIn("Kloopy's firmware", dlg.lbl_new.text())
        self.assertTrue(dlg.btn_next.isEnabled())
        dlg.check_file(str(self.file()))
        self.assertIn("Not Kloopy's firmware", dlg.lbl_new.text())
        self.assertIn("can't tell which trackball", dlg.lbl_warn.text())
        self.assertFalse(dlg.btn_next.isEnabled())
        dlg.chk_sure.setChecked(True)
        self.assertTrue(dlg.btn_next.isEnabled())
        dlg._go(bd.PAGE_CHOOSE)
        with mock.patch.object(QMessageBox, "warning") as warn:
            dlg.check_file(str(self.file(pid=0x5C47)))
        self.assertIn("Adept", warn.call_args[0][2])
        self.assertEqual(dlg.pages.currentIndex(), bd.PAGE_CHOOSE)


class HeldButtonTests(FlashCase):
    """A button that is still held when firmware starts resets everything and starts flashing mode again."""

    def poll(self, dlg, times=1):
        for _ in range(times):
            dlg._poll()

    def run_with(self, **mock_settings):
        """The trackball's side played by the mock: its answers come through the real protocol."""
        dev = MockPloopyDevice(model=MODEL_APLUS)
        for k, v in mock_settings.items():
            setattr(dev, k, v)
        client = CustomChannelClient(dev.xfer)

        def state():
            tel = client.probe_telemetry()
            return tel.boot_state if tel else None

        def ask():
            dev.xfer(CMD_CUSTOM_SAVE, PLOOPY_CUSTOM_CHANNEL, SAVE_OP_BOOTLOADER)
            return "confirm"

        dlg = self.run_to_flash(self.file(pid=0x81DB), boot_state=state)
        dlg._reboot = ask
        dlg._request_boot()
        return dev, dlg

    def test_says_let_go_until_it_restarts(self):
        dev, dlg = self.run_with(boot_held_polls=4)
        self.assertIn("then let go", dlg.status.text())
        self.poll(dlg, 3)
        for _ in range(3):  # the new firmware waits for the release
            self.assertEqual(dlg.status.text(), "Let go of the button now")
            self.poll(dlg)
        self.poll(dlg, 2)
        self.assertFalse(dev.connected)
        self.finish(dlg)
        self.assertIn("✔ Done", dlg.status.text())

    def test_never_let_go(self):
        dev, dlg = self.run_with(boot_held_polls=2, boot_let_go=False)
        self.poll(dlg, 6)
        self.assertTrue(dev.connected)
        self.assertIn("wasn't let go in time", dlg.status.text())
        self.assertFalse(dlg.btn_ask_again.isHidden())
        self.assertEqual(self.copied(), [])

    def test_waits_before_the_copy(self):
        """Older firmware restarts while the button is down; so does plugging in with the button held."""
        for asked, waits in (("confirm", True), (False, True), ("off", True), (True, False)):
            self.here, self.drives, self.backups = True, [], []
            for p in self.drive.iterdir():
                p.unlink()
            with mock.patch.object(bd, "LET_GO_S", 3), mock.patch.object(bd.time, "monotonic", lambda: self.now):
                self.now = 1000.0
                dlg = self.run_to_flash(self.file(pid=0x81DB))
                dlg._reboot = lambda: asked
                dlg._request_boot()
                self.here, self.drives = False, [self.drive]
                self.poll(dlg)
                if waits:
                    self.assertEqual((dlg.status.text(), self.copied()), ("Let go of the button now", []), asked)
                    self.now += 2.5
                    self.poll(dlg)
                    self.assertEqual(self.copied(), [])
                    self.now += 1
                    self.poll(dlg)
                self.assertEqual((dlg._stage, self.copied()), ("wait_device", ["mine.uf2"]), asked)
                dlg._timer.stop()
                dlg.cancel()

    def test_the_drive_comes_at_the_last_moment(self):
        with mock.patch.object(bd, "LET_GO_S", 3), mock.patch.object(bd.time, "monotonic", lambda: self.now):
            self.now = 1000.0
            dlg = self.run_to_flash(self.file(pid=0x81DB))
            dlg._reboot = lambda: False
            dlg._request_boot()
            self.now = dlg._deadline - 1
            self.here, self.drives = False, [self.drive]
            for _ in range(8):
                self.poll(dlg)
                self.now += 0.5
            self.assertEqual((dlg._stage, self.copied()), ("wait_device", ["mine.uf2"]))
            dlg._timer.stop()
            dlg.cancel()

    def back_in_flashing_mode(self, seen_leaving=True, restore=True):
        self.here, self.drives, self.backups, self.restored = True, [], [], []
        dlg = self.run_to_flash(self.file(pid=0x81DB))
        dlg.chk_restore.setChecked(restore)
        self.here, self.drives = False, [self.drive]
        self.poll(dlg)
        self.assertEqual(dlg._stage, "wait_device")
        (self.drive / "mine.uf2").unlink()  # the drive is new and empty
        if seen_leaving:
            self.drives = []
            self.poll(dlg)
            self.drives = [self.drive]
        else:
            self.poll(dlg, 3)
            self.assertNotIn("Let go", dlg.status.text())  # may still be the drive before its restart
            dlg._copied_at -= bd.SAME_DRIVE_S
        self.poll(dlg, 2)
        self.assertIn("Let go of the button, unplug", dlg.status.text())
        return dlg

    def test_the_drive_is_back_after_the_copy(self):
        for seen_leaving in (True, False):
            dlg = self.back_in_flashing_mode(seen_leaving)
            self.assertIn("puts your buttons, macros and settings back", dlg.status.text())
            dlg._deadline = 0  # no time limit
            self.poll(dlg, 5)
            self.drives = []  # unplugged
            self.poll(dlg, 5)
            self.assertEqual((dlg._stage, self.copied()), ("wait_device", []))  # and no second copy
            self.here = True
            with mock.patch.object(MockPloopyDevice, "connect", side_effect=bd.HidDeviceError("not yet")):
                self.poll(dlg)  # the time to come back counts from here
            self.assertEqual(dlg._stage, "wait_device")
            self.poll(dlg)
            dlg._timer.stop()
            self.assertEqual(self.restored, [True])
            self.assertIn("✔ Done", dlg.status.text())

    def test_the_drive_is_back_and_nothing_is_wanted_back(self):
        dlg = self.back_in_flashing_mode(restore=False)
        self.assertIn("they are in the backup", dlg.status.text())
        dlg._timer.stop()
        dlg.cancel()

    def test_everything_is_put_back_on_an_empty_trackball(self):
        from kloopy import main_window as mw
        from kloopy.profiles import ProfileStore

        dev = MockPloopyDevice(model=MODEL_APLUS)
        client = CustomChannelClient(dev.xfer)
        win = mw.MainWindow(device=dev, store=ProfileStore(base_dir=self.tmp / "store"))
        self.addCleanup(win.close)
        dev.set_keycode(0, 0, 0x0005)
        cfg = client.read_all()
        cfg.leds.brightness, cfg.hardware.sniper_dpi = 77, 300
        client.write_all(cfg, save=True)
        win.reconnect_device()
        with patch_window("PloopyDevice", MockPloopyDevice), \
                mock.patch.object(bd, "BuildFlashDialog") as made:
            made.return_value.brings_settings.return_value = False
            win._open_build_flash_dialog()
            args = made.call_args[1]
            args["backup"]()
            before = client.read_all()
            dev._keymap = MODEL_APLUS.factory_keymap_list()  # bootmagic
            dev._ext_buf.clear()
            dev._init_mock_custom_channel()
            self.assertNotEqual(client.read_all(), before)
            said = args["after_flash"](True)
        win._build_flash_dialog = None
        self.assertNotIn("NOT", said)
        self.assertEqual(client.read_all(), before)
        self.assertEqual(dev.get_keymap()[0][0], 0x0005)


class CancelBuildTests(Base):
    """However the build's process ends after Cancel, it was cancelled: not failed, and never finished."""

    def cancelled(self, method, ends_well, cancel=lambda dlg: dlg.cancel()):
        flag = self.tmp / f"end-{method}-{ends_well}"
        dlg = bd.BuildFlashDialog(MODEL_APLUS, lambda: None, backup=lambda: "x", can_backup=lambda: True)
        self.addCleanup(dlg.deleteLater)
        program = (f"import os, sys, time\nwhile not os.path.exists({str(flag)!r}): time.sleep(0.01)\n"
                   f"sys.exit({0 if ends_well else 137})")

        def stop(_cmd):  # the container is stopped, and with it the command that shows its output
            flag.touch()
            dlg._proc.waitForFinished(5000)

        fm = firmware_manager
        with mock.patch.object(dlg.cmb_method, "currentData", lambda *_: method), \
                mock.patch.object(fm, "prepare_build", lambda *_: None), \
                mock.patch.object(fm, "build_command", lambda *_: [sys.executable, "-c", program]), \
                mock.patch.object(fm, "method_cwd", lambda _m: self.tmp), \
                mock.patch.object(fm, "stop_container", stop), \
                mock.patch.object(fm, "stop_cloud_build", return_value=True) as cloud:
            dlg.start()
            self.assertTrue(dlg._proc.waitForStarted(5000))
            cancel(dlg)
            self.app.processEvents()
        log = dlg.log.toPlainText()
        self.assertEqual(dlg._stage, "done")
        self.assertIn("Cancelled. Nothing was flashed.", log)
        self.assertNotIn("Build failed", log)
        self.assertNotIn("Build OK", log)
        self.assertEqual(dlg._proc.state(), QProcess.ProcessState.NotRunning)
        self.assertIs(dlg._proc.parent(), dlg)  # it goes with the window
        return cloud.called

    def test_only_says_cancelled(self):
        for ends_well in (False, True):
            with self.subTest(ends_well=ends_well):
                self.assertFalse(self.cancelled(firmware_manager.METHOD_CONTAINER, ends_well))

    def test_twice_also_when_the_process_wont_end(self):
        def twice(dlg):
            dlg.cancel()
            dlg.cancel()
            with mock.patch.object(dlg._proc, "state", lambda: QProcess.ProcessState.Running):
                dlg.cancel()

        self.cancelled(firmware_manager.METHOD_CONTAINER, False, twice)

    def test_closing_the_window_cancels_too(self):
        def close(dlg):
            dlg.show()
            with mock.patch.object(bd.QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
                self.assertFalse(dlg.close())
            self.assertEqual(dlg._stage, "build")  # it goes on
            with mock.patch.object(bd.QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
                self.assertTrue(dlg.close())

        self.cancelled(firmware_manager.METHOD_CONTAINER, False, close)

    def test_the_build_on_github_is_stopped_too(self):
        self.assertTrue(self.cancelled(firmware_manager.METHOD_CLOUD, False))


class TwoOfOneModelTests(FlashCase):
    """The other trackball stays connected all the time, and is never opened."""

    def setUp(self):
        super().setUp()
        self.connected, self.opened = {"x": "E1", "y": "E2"}, []

        def present():
            return [DiscoveredDevice(p, MODEL_APLUS, "A+", 0x5043, 0x81DB, s) for p, s in self.connected.items()]

        def opened(device_path=None, **kw):
            self.opened.append(device_path)
            return self.returned(**kw)

        for p in (mock.patch.object(bd, "list_connected_ploopy_devices", present),
                  mock.patch.object(bd, "PloopyDevice", opened)):
            p.start()
            self.addCleanup(p.stop)
        self.recipe = 0x1234
        self.path = "x"

    def run_it(self, **kw):
        return self.run_to_flash(self.file(pid=0x81DB, recipe=0x1234), target_path=lambda: self.path, **kw)

    def test_the_flashed_one_returns_elsewhere(self):
        # the other one now has the path that the flashed one had; its firmware may also have no serial number
        for back in ("E1", ""):
            self.connected, self.drives, self.opened, self.backups, self.restored = (
                {"x": "E1", "y": "E2"}, [], [], [], [])
            dlg = self.run_it()
            self.connected, self.drives = {"y": "E2"}, [self.drive]
            dlg._poll()
            self.assertEqual((dlg._stage, self.asked), ("wait_device", 0))  # it left, so the drive is its own
            self.drives = []
            for _ in range(3):
                dlg._poll()
            self.assertEqual(self.opened, [])
            self.connected = {"x": "E2", "z": back}
            dlg._poll()
            dlg._timer.stop()
            self.assertEqual((self.opened, self.restored, self.done), (["z"], [True], [1]))

    def test_refused_when_they_cannot_be_told_apart(self):
        for self.connected in ({"x": "", "y": "E2"}, {"x": "E1", "y": ""}, {"x": "", "y": ""}):
            self.backups = []
            dlg = self.run_it()
            self.assertIn("Unplug the others", dlg.status.text())
            self.assertEqual((dlg.is_busy(), self.backups), (False, []))
        self.path, self.connected, self.backups = None, {"x": "E1", "y": "E2"}, []  # neither is in the window
        self.assertIn("which one is meant", self.run_it().status.text())
        self.path, self.connected = "x", {"y": "E2"}  # it has just been unplugged
        self.assertIn("no longer connected", self.run_it().status.text())

    def test_already_in_flashing_mode(self):
        """The one that is connected is another one then."""
        self.path, self.connected, self.drives = None, {"y": "E2"}, [self.drive]
        self.answers = [QMessageBox.StandardButton.Yes]
        dlg = self.run_it(can_backup=lambda: False)
        dlg._poll()
        self.drives = []
        dlg._poll()
        self.assertEqual((dlg._stage, self.opened), ("wait_device", []))
        self.connected["z"] = "E1"
        dlg._poll()
        dlg._timer.stop()
        self.assertEqual((self.opened, self.done), (["z"], [1]))

    def test_only_another_one_comes(self):
        self.connected = {"x": "E1"}
        dlg = self.run_it()
        self.connected, self.drives = {}, [self.drive]
        dlg._poll()
        self.drives, self.connected = [], {"x": "E2"}  # plugged in meanwhile
        dlg._poll()
        self.assertEqual((dlg._stage, self.opened), ("wait_device", []))
        dlg._timer.stop()
        dlg._deadline = 0
        dlg._poll()
        self.assertEqual(dlg._stage, "stalled")


class OlderFirmwareTests(Base):
    def test_says_when_the_ready_made_file_is_older(self):
        dev = MockPloopyDevice(model=MODEL_APLUS)
        dev.connect()
        tel = CustomChannelClient(dev.xfer).probe_telemetry()
        for date, older in (("2099-01-01", True), ("2020-01-01", False)):
            dlg = bd.BuildFlashDialog(MODEL_APLUS, lambda: False, telemetry=dataclasses.replace(tel, build_date=date))
            self.addCleanup(dlg.deleteLater)
            dlg.next()
            self.assertEqual("older than" in dlg.lbl_warn.text(), older)


class StillTheOldBuildTests(Base):
    def test_only_when_it_is_sure(self):
        dlg = bd.BuildFlashDialog(MODEL_APLUS, lambda: False)
        self.addCleanup(dlg.deleteLater)
        for file, before, now, old in (
            ("2026-12-27", "2026-12-25", "2026-12-25", True),
            ("2026-12-27", "2026-12-25", "2026-12-27", False),
            ("2026-12-27", "2026-12-25", "2026-12-24", False),  # it changed, whatever the README says
            ("2026-12-26", "2026-12-25", "2026-12-25", False),  # may be the time zone
            ("2026-12-25", "2026-12-25", "2026-12-25", False),  # the same one again
            ("2026-12-27 10:00"[:10], "", "", True),  # the new one would report its date
            ("2026-12-20", "", "", False),
            ("", "2026-12-25", "2026-12-25", False),
        ):
            dlg._running_date = before
            with mock.patch.object(dlg, "_file_date", return_value=file):
                self.assertEqual(bool(dlg._still_old_build(now)), old, (file, before, now))

    def test_knows_the_date_of_what_it_flashes(self):
        dlg = bd.BuildFlashDialog(MODEL_APLUS, lambda: False)
        self.addCleanup(dlg.deleteLater)
        dlg.check_file(str(self.file(pid=0x81DB)))
        self.assertEqual(dlg._file_date(), "")
        dlg.check_file(str(dlg._prebuilt))
        self.assertEqual(dlg._file_date(), fb.prebuilt_date("aplus", dlg._variant.id))
        self.assertRegex(dlg._file_date(), r"^20\d\d-\d\d-\d\d$")
        dlg._built = ""  # firmware from before 0.6 doesn't carry its date
        dlg._library_entry = mock.Mock(built_at="2026-12-20 11:30")
        self.assertEqual(dlg._file_date(), "2026-12-20")


class BackupFromTheTrackballTests(Base):
    def test_the_backup_is_taken_at_the_flash(self):
        from kloopy import main_window as mw
        from kloopy.profiles import ProfileStore

        dev = MockPloopyDevice(model=MODEL_APLUS)
        win = mw.MainWindow(device=dev, store=ProfileStore(base_dir=self.tmp / "store"))
        self.addCleanup(win.close)
        with patch_window("PloopyDevice", MockPloopyDevice), \
                mock.patch.object(bd, "BuildFlashDialog") as made:
            made.return_value.brings_settings.return_value = False
            win._open_build_flash_dialog()
            args = made.call_args[1]
            self.assertTrue(args["can_backup"]())
            kept = set((self.tmp / "store").rglob("*pre_flash*"))
            self.assertEqual(kept, set())  # opening the window keeps nothing yet
            dev.set_keycode(0, 0, 0x0005)  # changed while the window is open
            self.assertTrue(Path(args["backup"]()).is_file())
            with mock.patch.object(win, "_after_flash", return_value="ok") as after:
                args["after_flash"](True)
            self.assertEqual(after.call_args[0][0][0][0], 0x0005)
            with mock.patch.object(win, "_confirm_unsaved", return_value=False):
                self.assertIsNone(args["backup"]())


if __name__ == "__main__":
    unittest.main()
