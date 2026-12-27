"""The backup window with a simulated bootloader, and flashing such a backup again."""

import dataclasses
import copy
import os
import struct
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_flash_steps import FlashCase  # noqa: E402
from test_picoboot import FakeUsb  # noqa: E402
from tests_support import qt_app  # noqa: E402
from PyQt6.QtWidgets import QMessageBox  # noqa: E402

from kloopy import backup_dialog as bk  # noqa: E402
from kloopy import build_dialog as bd  # noqa: E402
from kloopy import firmware_builder as fb  # noqa: E402
from kloopy import firmware_log, firmware_manager as fm  # noqa: E402
from kloopy import flash_backup, pages, platform_support  # noqa: E402
from kloopy import main_window as mw  # noqa: E402
from kloopy import picoboot as pb  # noqa: E402
from kloopy.custom_channel import BOOT_CONFIRMED, BOOT_TIMED_OUT, CustomChannelClient  # noqa: E402
from kloopy.devices import MODEL_APLUS  # noqa: E402
from kloopy.hid_device import DiscoveredDevice, MockPloopyDevice  # noqa: E402
from kloopy.profiles import ProfileStore  # noqa: E402

YES, NO = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No


def memory(settings=True, pid=0x81DB):
    """A whole flash: firmware with a USB descriptor, and the settings at the end."""
    flash = bytearray(b"\xff" * pb.FLASH_SIZE)
    flash[:4096] = bytes(i * 7 & 0x7F for i in range(4096))
    flash[20:38] = bytes((18, 1)) + bytes(6) + struct.pack("<HH", 0x5043, pid) + bytes(6)
    if settings:
        flash[-8192:-7000] = b"\x21" * 1192
    return bytes(flash)


class Usb(FakeUsb):
    """wrong: the second read of the flash differs."""
    wrong = False

    def reset(self):
        super().reset()
        self.ack, self.queue = None, b""

    def write(self, data):
        super().write(data)
        if self.wrong and self.queue and self.log.count(pb.READ) == pb.FLASH_SIZE // pb.CHUNK + 5:
            self.queue = b"\0" + self.queue[1:]


class BackupCase(unittest.TestCase):
    def setUp(self):
        self.app = qt_app()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.usb = Usb(memory(), part=4096)
        self.here, self.boards, self.access = 1, [], True
        self.others = []  # of the same model
        self.mode, self.state = "confirm", None
        self.before, self.after, self.answers, self.withdrawn = [], [], [], 0
        self.saved, self.said = "/x/pre_flash.json", "Reconnected."
        self.connects = True

        def board(_dev):
            if not self.access:
                raise pb.NoAccess("Access denied")
            return self.usb

        def question(*_a, **_k):
            return self.answers.pop(0)

        for p in (
            mock.patch.object(fm, "default_config_dir", lambda: self.tmp),
            mock.patch.object(firmware_log, "default_config_dir", lambda: self.tmp),
            mock.patch.object(bk, "list_connected_ploopy_devices",
                              lambda: [DiscoveredDevice("x", MODEL_APLUS, "A+", 0x5043, 0x81DB, "E1")] * self.here
                              + self.others),
            mock.patch.object(bk, "ACCESS_WAIT_S", 0),
            mock.patch.object(bk, "LET_GO_S", 0),
            mock.patch.object(pb, "find", lambda: list(self.boards)),
            mock.patch.object(pb, "_PyUsb", board),
            mock.patch.object(QMessageBox, "question", question),
        ):
            p.start()
            self.addCleanup(p.stop)

    def window(self, telemetry="ours"):
        def before():
            self.before.append(1)
            return self.saved

        def after(restore):
            if not self.connects:
                raise OSError("no permission yet")
            self.after.append(restore)
            return self.said

        def withdraw():
            self.withdrawn += 1

        tel = CustomChannelClient(MockPloopyDevice(model=MODEL_APLUS).xfer).probe_telemetry()
        dlg = bk.BackupDialog(MODEL_APLUS, lambda: self.mode, tel if telemetry == "ours" else None, before, after,
                              boot_state=lambda: self.state, withdraw=withdraw, target_path=lambda: "x")
        dlg._timer.setInterval(10 ** 6)  # polled by hand
        self.stages = []
        dlg.stageChanged.connect(self.stages.append)
        dlg.show()

        def close():
            dlg._stage_now = "done"
            dlg.close()
            dlg.deleteLater()
        self.addCleanup(close)
        return dlg

    def flashing_mode(self, dlg):
        self.here, self.boards = 0, [object()]
        dlg._poll()
        dlg._poll()

    def finish_reading(self, dlg):
        until = time.monotonic() + 20
        while dlg.stage == "backup" and time.monotonic() < until:
            self.app.processEvents()
        self.assertNotEqual(dlg.stage, "backup")

    def back(self, dlg):
        self.here, self.boards = 1, []
        dlg._poll()

    def run_all(self, dlg):
        dlg.start()
        self.flashing_mode(dlg)
        self.finish_reading(dlg)
        self.back(dlg)

    def library(self):
        return fm.list_library("aplus")

    def assert_restarted(self):
        self.assertEqual(self.usb.log[-1], pb.REBOOT)
        self.assertTrue(self.usb.closed)


class ReadingTests(BackupCase):
    def test_success(self):
        dlg = self.window()
        done = []
        dlg.flashed.connect(lambda: done.append(1))
        self.run_all(dlg)
        self.assertEqual(self.stages, ["wait_rp2", "backup", "wait_device", "done"])
        self.assertIn("firmware, settings, buttons and macros", dlg.status.text())
        (entry,) = self.library()
        self.assertTrue(entry.from_trackball and entry.meta["settings"])
        self.assertTrue(flash_backup.settings_in(entry.uf2))
        self.assert_restarted()
        self.assertEqual((self.before, self.after, done), ([1], [False], [1]))

    def test_firmware_only_is_said(self):
        self.usb.flash = memory(settings=False)
        dlg = self.window()
        self.run_all(dlg)
        self.assertIn("the firmware only", dlg.status.text())
        self.assertIn("not in this backup", dlg.lbl_note.text())
        self.assertFalse(flash_backup.settings_in(self.library()[0].uf2))

    def test_cancel_while_reading(self):
        dlg = self.window()
        dlg.start()
        with mock.patch.object(flash_backup, "read_twice", side_effect=lambda board, progress: self.until_stopped(progress)):
            self.flashing_mode(dlg)
            dlg.btn_cancel.click()
            self.finish_reading(dlg)
        self.assert_restarted()
        self.assertEqual(dlg.stage, "wait_device")
        self.back(dlg)
        self.assertIn("Cancelled", dlg.status.text())
        self.assertEqual((self.library(), self.after), ([], [False]))

    @staticmethod
    def until_stopped(progress):
        while progress(1, 2):
            time.sleep(0.01)
        raise pb.PicobootError("stopped")

    def test_closing_while_reading_asks_and_restarts(self):
        dlg = self.window()
        dlg.start()
        with mock.patch.object(flash_backup, "read_twice", side_effect=lambda board, progress: self.until_stopped(progress)):
            self.flashing_mode(dlg)
            self.answers = [NO]
            self.assertFalse(dlg.close())
            self.assertEqual(dlg.stage, "backup")
            self.answers = [YES]
            self.assertTrue(dlg.close())
        self.assert_restarted()
        self.app.processEvents()  # the late signal changes nothing
        self.assertEqual((dlg.stage, self.library()), ("done", []))

    def test_cancel_before_reading(self):
        dlg = self.window()
        dlg.start()
        dlg.btn_cancel.click()
        self.assertEqual((dlg.stage, self.withdrawn, self.usb.log), ("done", 1, []))
        dlg = self.window()
        self.here = 1
        dlg.start()
        self.here, self.boards = 0, [object()]
        dlg._poll()  # it is in flashing mode, not read yet
        dlg.btn_cancel.click()
        self.assert_restarted()

    def test_wrong_second_read(self):
        self.usb.wrong = True
        dlg = self.window()
        self.run_all(dlg)
        self.assertIn("two reads differ", dlg.status.text())
        self.assertIn("There is no backup", dlg.status.text())
        self.assertEqual((self.library(), self.after), ([], [False]))
        self.assert_restarted()

    def test_other_firmware_on_it_is_not_kept(self):
        self.usb.flash = memory(pid=0x5C47)
        dlg = self.window()
        self.run_all(dlg)
        self.assertIn("Adept", dlg.status.text())
        self.assertEqual(self.library(), [])
        self.assert_restarted()

    def test_no_access_shows_the_command_and_goes_on(self):
        self.access = False
        dlg = self.window()
        with mock.patch.object(platform_support, "IS_LINUX", True):
            dlg.start()
            self.flashing_mode(dlg)
            self.finish_reading(dlg)
        self.assertEqual(dlg.stage, "stalled")
        self.assertIn("70-ploopy.rules", dlg.lbl_command.text())
        self.assertTrue(dlg.lbl_command.isVisible() and dlg.btn_copy.isVisible())
        self.access = True
        dlg.btn_retry.click()
        self.finish_reading(dlg)
        self.back(dlg)
        self.assertTrue(dlg.status.text().startswith("✔"), dlg.status.text())

    def test_no_access_without_a_command(self):  # macOS: another program has it
        self.access = False
        dlg = self.window()
        with mock.patch.object(platform_support, "IS_LINUX", False):
            dlg.start()
            self.flashing_mode(dlg)
            self.finish_reading(dlg)
        self.assertEqual((dlg.stage, dlg.lbl_command.text()), ("stalled", ""))
        self.access = True
        dlg.btn_retry.click()
        self.finish_reading(dlg)
        self.back(dlg)
        self.assertTrue(dlg.status.text().startswith("✔"), dlg.status.text())

    def test_two_boards(self):
        dlg = self.window()
        self.boards = [object()]
        dlg.start()
        self.assertEqual((dlg.stage, self.before), ("done", []))
        self.boards = []
        dlg = self.window()
        dlg.start()
        self.here, self.boards = 0, [object(), object()]
        dlg._poll()
        self.assertEqual(dlg.stage, "done")
        self.assertIn("More than one", dlg.status.text())
        self.assertEqual(self.usb.log, [])

    def test_a_second_trackball_of_the_model(self):
        self.others = [DiscoveredDevice("y", MODEL_APLUS, "A+", 0x5043, 0x81DB, "E2")]
        dlg = self.window()
        dlg.start()
        self.flashing_mode(dlg)
        self.finish_reading(dlg)
        self.boards = []
        dlg._poll()  # the other one doesn't count as "back"
        self.assertEqual((dlg.stage, self.after), ("wait_device", []))
        self.back(dlg)
        self.assertTrue(dlg.status.text().startswith("✔"))
        self.others = [DiscoveredDevice("y", MODEL_APLUS, "A+", 0x5043, 0x81DB)]  # no serial number
        dlg = self.window()
        dlg.start()
        self.assertIn("Unplug the others", dlg.status.text())
        self.assertEqual((dlg.stage, self.before), ("done", [1]))

    def test_another_board_while_the_trackball_is_still_here(self):
        dlg = self.window()
        dlg.start()
        self.boards = [object()]
        for _ in range(8):
            dlg._poll()
        self.assertIn("Another device", dlg.status.text())
        self.assertEqual((dlg.stage, self.usb.log, self.withdrawn), ("done", [], 1))

    def test_the_trackball_does_not_come_back(self):
        dlg = self.window()
        dlg.start()
        self.flashing_mode(dlg)
        self.finish_reading(dlg)
        self.boards = []
        dlg._deadline = 0
        dlg._poll()
        self.assertEqual(dlg.stage, "stalled")
        self.assertIn("The backup is saved", dlg.status.text())
        self.here = 1
        dlg.btn_retry.click()
        self.connects = False  # the system hasn't applied its permissions yet
        dlg._poll()
        self.assertEqual(dlg.stage, "wait_device")
        self.connects = True
        dlg._poll()
        self.assertTrue(dlg.status.text().startswith("✔"))

    def test_a_button_held_at_the_restart(self):
        for seen_leaving in (True, False):
            self.usb, self.here, self.boards, self.after = Usb(memory(), part=4096), 1, [], []
            dlg = self.window()
            dlg.start()
            self.flashing_mode(dlg)
            self.finish_reading(dlg)
            if seen_leaving:
                self.boards = []
                dlg._poll()
                self.boards = [object()]
            else:
                dlg._poll()
                dlg._poll()
                self.assertNotIn("unplug the trackball", dlg.status.text())
                dlg._restarted_at -= bk.SAME_DRIVE_S
            dlg._poll()
            dlg._poll()
            self.assertIn("unplug the trackball", dlg.status.text())
            dlg._deadline = 0  # no time limit
            self.boards = []
            dlg._poll()
            self.assertEqual(dlg.stage, "wait_device")
            self.back(dlg)
            self.assertEqual(self.after, [True])  # it was reset, so everything is put back
            self.assertTrue(dlg.status.text().startswith("✔"))

    def test_never_restarted_right_away(self):
        """However soon the reading fails or is cancelled: the button may still be held."""
        self.usb.stop_after = 1
        with mock.patch.object(bk, "LET_GO_S", 0.4):
            dlg = self.window()
            dlg.start()
            self.flashing_mode(dlg)
            began = time.monotonic()
            self.finish_reading(dlg)
            self.assertGreaterEqual(time.monotonic() - began, 0.35)
            self.assert_restarted()
            self.usb, self.here, self.boards = Usb(memory()), 1, []
            dlg = self.window()
            dlg.start()
            self.here, self.boards = 0, [object()]
            dlg._poll()
            dlg.btn_cancel.click()
            self.assertEqual(self.usb.log, [])
            self.assertIn("Unplug the trackball", dlg.status.text())

    def test_reading_is_not_possible_here(self):
        dlg = self.window()
        with mock.patch.object(pb, "find", side_effect=pb.PicobootError("libusb-1.0.so is missing from the app")):
            dlg.start()
        self.assertIn("libusb-1.0.so is missing from the app", dlg.status.text())
        self.assertEqual((dlg.stage, self.before), ("done", []))

    def test_no_hold_never_offers_the_button(self):
        dlg = self.window()
        dlg.start()
        self.state = BOOT_TIMED_OUT
        dlg._poll()
        self.assertTrue(dlg.btn_ask_again.isVisible())
        self.assertNotIn("Unplug", dlg.status.text() + dlg.lbl_note.text())
        dlg.btn_ask_again.click()
        self.state = BOOT_CONFIRMED
        dlg._poll()
        self.assertEqual(dlg.status.text(), "Let go of the button now")

    def test_by_hand_needs_a_decision_and_puts_the_settings_back(self):
        self.usb.flash = memory(settings=False)
        self.said = "Restored your button map."
        dlg = self.window(telemetry=None)
        self.assertIn("not the settings", dlg.lbl_about.text())
        self.assertFalse(dlg.btn_start.isEnabled())
        dlg.chk_firmware_only.setChecked(True)
        with mock.patch.object(dlg, "_reboot") as asked:
            self.run_all(dlg)
            asked.assert_not_called()
        self.assertEqual((self.before, self.after), ([1], [True]))
        self.assertIn("Restored your button map", dlg.lbl_note.text())
        self.saved = None  # cancelled at the question about unsaved changes
        dlg = self.window(telemetry=None)
        dlg.start()
        self.assertEqual(dlg.stage, "done")


class LibraryTests(BackupCase):
    def test_stands_out_exports_and_asks(self):
        flash_backup.keep(memory(), MODEL_APLUS)
        dlg = bd.FirmwareLibraryDialog(MODEL_APLUS)
        self.addCleanup(dlg.deleteLater)
        self.assertTrue(dlg.list.item(0).font().bold())
        out = self.tmp / "copy"
        with mock.patch.object(bd.file_dialogs, "save_file", return_value=(str(out), "")):
            dlg.btn_export.click()
        self.assertEqual((self.tmp / "copy.uf2").read_bytes(), self.library()[0].uf2.read_bytes())
        self.answers = [NO]
        dlg.btn_delete.click()
        self.assertEqual(len(self.library()), 1)
        self.answers = [YES]
        dlg.btn_delete.click()
        self.assertEqual(self.library(), [])


class FlashBackupTests(FlashCase):
    """FlashCase: a flash with a simulated trackball and drive."""

    def flash(self, keep_present):
        self.recipe, self.here, self.drives, self.backups, self.restored = "stock", True, [], [], []
        entry = flash_backup.keep(memory(), MODEL_APLUS).entry
        dlg = bd.BuildFlashDialog(MODEL_APLUS, lambda: "confirm",
                                  backup=lambda: self.backups.append(1) or "kept.json",
                                  after_flash=lambda r: self.restored.append((r, dlg.brings_settings())) or "Reconnected.")
        self.addCleanup(dlg.deleteLater)
        dlg.check_file(str(entry.uf2), entry=entry)
        dlg.chk_restore.setChecked(keep_present)
        dlg.btn_next.click()
        dlg._timer.stop()
        self.finish(dlg)
        self.assertIn("✔ Done", dlg.status.text())
        self.assertEqual(self.backups, [1])  # always made
        return self.restored

    def test_flashing_it(self):
        self.assertEqual(self.flash(keep_present=False), [(False, True)])
        self.assertEqual(self.flash(keep_present=True), [(True, False)])

    def test_original_firmware_with_remains_of_kloopys(self):
        data = memory()  # what is in the flash looks like Kloopy's, but the trackball said it isn't
        with mock.patch.object(fb, "check_firmware_file", side_effect=lambda p, m, check=fb.check_firmware_file:
                               dataclasses.replace(check(p, m), recipe_id=0x1234, built="2026-12-26 23:43")):
            entry = flash_backup.keep(data, MODEL_APLUS, reported=(0, "")).entry
            self.recipe = "stock"
            dlg = self.dialog()
            dlg._after_flash = lambda _r: "Reconnected."
            dlg.check_file(str(entry.uf2), entry=entry)
            self.assertEqual((dlg._want_recipe, dlg._built), (0, ""))
            dlg.btn_next.click()
            dlg._timer.stop()
            self.finish(dlg)
        self.assertIn("✔ Done", dlg.status.text())

    def test_its_settings_are_erased_by_a_held_button(self):
        self.recipe = "stock"
        entry = flash_backup.keep(memory(), MODEL_APLUS).entry
        dlg = self.dialog()
        dlg._after_flash = lambda _r: "Reconnected."
        dlg.check_file(str(entry.uf2), entry=entry)
        dlg.btn_next.click()
        dlg._timer.stop()
        for self.here, drives, polls in ((False, True, 1), (False, False, 1), (False, True, 2), (True, False, 1)):
            self.drives = [self.drive] if drives else []
            for _ in range(polls):
                dlg._poll()
            if polls == 2:
                self.assertIn("flash the backup again", dlg.status.text())
        dlg._timer.stop()
        self.assertIn("Flash the backup again", dlg.status.text())
        self.assertNotIn("has the settings", dlg.lbl_result.text())

    def dialog(self):
        dlg = bd.BuildFlashDialog(MODEL_APLUS, lambda: "confirm", backup=lambda: "kept.json")
        self.addCleanup(dlg.deleteLater)
        return dlg

    def check(self, settings=True, as_file=False):
        entry = flash_backup.keep(memory(settings), MODEL_APLUS).entry
        dlg = self.dialog()
        if as_file:
            path = self.tmp / "from-elsewhere.uf2"
            path.write_bytes(entry.uf2.read_bytes())
            dlg.check_file(str(path))
        else:
            dlg.check_file(str(entry.uf2), entry=entry)
        return dlg

    def test_its_settings_are_the_default(self):
        for as_file in (False, True):
            dlg = self.check(as_file=as_file)
            self.assertTrue(dlg.brings_settings())
            self.assertIn("brings its own settings", dlg.lbl_warn.text())
            self.assertIn("copy of it", dlg.lbl_warn.text())
            dlg.chk_restore.setChecked(True)
            self.assertFalse(dlg.brings_settings())

    def test_without_settings_the_present_ones_are_put_back(self):
        dlg = self.check(settings=False)
        self.assertTrue(dlg.chk_restore.isChecked())
        self.assertEqual(dlg.chk_restore.text(), dlg.RESTORE)

    def test_other_firmware_after_it_puts_back_again(self):
        dlg = self.check()
        dlg.check_file(str(fb.prebuilt_uf2(MODEL_APLUS, "standard")))
        self.assertTrue(dlg.chk_restore.isChecked())
        self.assertEqual(dlg.chk_restore.text(), dlg.RESTORE)


class MainWindowTests(BackupCase):
    def setUp(self):
        super().setUp()
        self.win = mw.MainWindow(device=MockPloopyDevice(model=MODEL_APLUS), store=ProfileStore(base_dir=self.tmp / "s"))
        self.addCleanup(self.close)

    def close(self):
        dlg = self.win._open_flash_dialog()
        if dlg is not None:
            dlg._stage = "idle"
            dlg.close()
        self.win.close()

    def open(self):
        with mock.patch.object(mw, "PloopyDevice", MockPloopyDevice), \
                mock.patch.object(bk, "available", return_value=True):
            self.win._open_backup_dialog()
        return self.win._open_flash_dialog()

    def test_the_button(self):
        card = self.win.custom_fw_panel.backup_card
        for windows, mode, shown in ((False, pages.EXPERT, True), (False, pages.BASIC, False),
                                     (True, pages.EXPERT, False)):
            with mock.patch.object(platform_support, "IS_WINDOWS", windows):
                self.win.set_ui_mode(pages.BASIC if mode == pages.EXPERT else pages.EXPERT)
                self.win.set_ui_mode(mode)
                self.assertEqual(not card.isHidden(), shown, (windows, mode))

    def test_one_window_together_with_the_flash_window(self):
        self.win._open_build_flash_dialog()
        flash = self.win._open_flash_dialog()
        flash._stage = "wait_device"
        self.assertIs(self.open(), flash)
        flash._stage = "idle"
        dlg = self.open()
        self.assertEqual(dlg.kind, "backup")
        self.assertFalse(flash.isVisible())
        self.assertIs(self.open(), dlg)
        self.assertTrue(self.win.lbl_locked.isHidden())
        dlg._stage = "backup"
        self.assertFalse(self.win.centralWidget().isEnabled())
        self.assertFalse(self.win.lbl_locked.isHidden())
        self.assertIn("being backed up", self.win.lbl_locked.text())
        self.win.custom_fw_panel.flashVariantRequested.emit("standard")
        self.assertIs(self.win._open_flash_dialog(), dlg)
        self.answers = [NO]
        self.assertFalse(self.win.close())
        self.assertEqual(dlg.stage, "backup")
        dlg._stage = "done"
        self.assertTrue(self.win.centralWidget().isEnabled())
        self.assertTrue(self.win.lbl_locked.isHidden())
        self.win._open_build_flash_dialog()
        self.assertEqual(self.win._open_flash_dialog().kind, "flash")

    def test_what_happens_to_the_settings_after_a_flash(self):
        for brings in (True, False):
            with mock.patch.object(bd, "BuildFlashDialog") as made, \
                    mock.patch.object(self.win, "_after_flash", return_value="put back") as after:
                made.return_value.brings_settings.return_value = brings
                self.win._open_build_flash_dialog()
                said = made.call_args[1]["after_flash"](not brings)
                self.assertEqual(after.called, not brings)
                self.assertEqual(said == "put back", not brings)
            self.win._build_flash_dialog = None

    def test_the_way_by_hand_backs_up_and_restores(self):
        dlg = self.open()
        keymap = copy.deepcopy(self.win.keymap)
        path = None
        with mock.patch.object(mw, "PloopyDevice", MockPloopyDevice), \
                mock.patch.object(self.win, "_after_flash", return_value="ok") as after, \
                mock.patch.object(self.win.store, "save_full_backup", return_value=Path("pre_flash.json")) as save:
            path = dlg._before()
            dlg._after(True)
        self.assertEqual(path, "pre_flash.json")
        save.assert_called_once()
        self.assertEqual(after.call_args[0][0], keymap)


if __name__ == "__main__":
    unittest.main()
