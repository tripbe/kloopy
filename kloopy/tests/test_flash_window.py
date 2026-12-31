"""One flash window at a time, and what the main window leaves alone while it is open."""

import copy
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from tests_support import patch_window, qt_app  # noqa: E402
from PyQt6.QtWidgets import QMessageBox  # noqa: E402

from kloopy import firmware_manager as fm  # noqa: E402
from kloopy import build_dialog as bd  # noqa: E402
from kloopy import firmware_builder as fb  # noqa: E402
from kloopy import firmware_log, firmware_manager  # noqa: E402
from kloopy import main_window as mw  # noqa: E402
from kloopy import pages  # noqa: E402
from kloopy.custom_channel import CustomChannelClient  # noqa: E402
from kloopy.devices import MODEL_ADEPT, MODEL_APLUS  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402
from kloopy.profiles import ProfileStore  # noqa: E402


def ready(variant_id):
    return SimpleNamespace(variant_id=variant_id, entry=None)


class FlashWindowTests(unittest.TestCase):
    def setUp(self):
        self.app = qt_app()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        for p in (
            mock.patch.object(firmware_log, "default_config_dir", lambda: self.tmp / "settings"),
            mock.patch.object(firmware_manager, "default_config_dir", lambda: self.tmp / "settings"),
            mock.patch.object(firmware_manager, "available_methods", return_value=[firmware_manager.METHOD_LOCAL]),
            mock.patch.object(bd.BuildFlashDialog, "_begin_flash", side_effect=AssertionError("flashed")),
        ):
            p.start()
            self.addCleanup(p.stop)
        self.dev = MockPloopyDevice(model=MODEL_APLUS)
        self.win = mw.MainWindow(device=self.dev, store=ProfileStore(base_dir=self.tmp / "store"))
        self.win.set_ui_mode(pages.EXPERT)
        self.addCleanup(self.close)

    def close(self):
        dlg = self.win._open_flash_dialog()
        if dlg is not None:
            dlg._stage = "idle"
            dlg.close()
        self.win.close()
        self.app.processEvents()

    def windows(self):
        return [w for w in self.app.topLevelWidgets() if isinstance(w, bd.BuildFlashDialog) and w.isVisible()]

    def file(self):
        return fb.prebuilt_uf2(MODEL_APLUS, "standard")

    def ways(self):
        """Every way into the flash window: name, what to do, the step and choice it leads to."""
        panel, win = self.win.custom_fw_panel, self.win
        copied = self.tmp / "mine.uf2"
        copied.write_bytes(self.file().read_bytes())
        entry = fm.add_file_to_library(fb.check_firmware_file(copied, MODEL_APLUS), "aplus")
        kept = SimpleNamespace(variant_id="", entry=entry)

        def info_dialog():
            with mock.patch.object(pages, "FirmwareInfoDialog") as dlg:
                dlg.return_value.exec.return_value = 1
                win._show_firmware_info()

        return (
            ("a variant", lambda: panel.flashRowRequested.emit(ready("layer-gestures")), (bd.PAGE_CHECK, bd.READY)),
            ("another variant", lambda: panel.flashRowRequested.emit(ready("standard")), (bd.PAGE_CHECK, bd.READY)),
            ("a dropped file", lambda: win.open_dropped_file(copied), (bd.PAGE_CHECK, bd.FILE)),
            ("something kept", lambda: panel.flashRowRequested.emit(kept), (bd.PAGE_CHECK, bd.LIBRARY)),
            ("build", lambda: panel.buildFlashRequested.emit(), (bd.PAGE_CHOOSE, bd.BUILD)),
            ("the info window", info_dialog, None),
            ("install it", lambda: win._open_build_flash_dialog(), None),
        )

    def test_each_way_uses_the_open_window(self):
        self.win._open_build_flash_dialog()
        (first,) = self.windows()
        for name, go, want in self.ways():
            with self.subTest(name):
                before = (first.pages.currentIndex(), first.source())
                with mock.patch.object(first, "raise_") as front:
                    go()
                self.assertEqual(self.windows(), [first])
                self.assertTrue(front.called)
                self.assertEqual((first.pages.currentIndex(), first.source()), want or before)
        self.win.custom_fw_panel.flashRowRequested.emit(ready("layer-gestures"))
        self.assertEqual((first._variant.id, first._uf2), ("layer-gestures", fb.prebuilt_uf2(MODEL_APLUS, "layer-gestures")))

    def test_each_way_leaves_a_running_flash_alone(self):
        self.win.custom_fw_panel.flashRowRequested.emit(ready("layer-gestures"))
        (first,) = self.windows()
        for stage in first.BUSY_STAGES:
            first._stage = stage
            before = (first.pages.currentIndex(), first.source(), first._uf2, first._variant.id)
            for name, go, _want in self.ways():
                with self.subTest(name, stage=stage), mock.patch.object(first, "raise_") as front:
                    go()
                    self.assertEqual(self.windows(), [first])
                    self.assertTrue(front.called)
                    self.assertEqual((first.pages.currentIndex(), first.source(), first._uf2, first._variant.id), before)

    def test_out_of_date_windows_are_replaced(self):
        self.win._open_build_flash_dialog()
        (first,) = self.windows()
        first._go(bd.PAGE_FLASH)
        first._stage = "done"
        self.win._open_build_flash_dialog()
        (second,) = self.windows()
        self.assertIsNot(second, first)
        self.dev.build_date = "2026-12-30"  # other firmware by now
        self.win.reconnect_device()
        self.win._open_build_flash_dialog()
        self.assertIsNot(self.windows()[0], second)
        self.assertEqual(len(self.windows()), 1)

    def test_the_main_window_waits_while_the_trackball_is_flashed(self):
        self.win._open_build_flash_dialog()
        (dlg,) = self.windows()
        root = self.win.centralWidget()
        for stage, on in (("build", True), ("backup", False), ("wait_rp2", False), ("wait_device", False),
                          ("stalled", False), ("done", True)):
            dlg._stage = stage
            self.assertEqual((root.isEnabled(), self.win.overview.isEnabled()), (on, on), stage)

    def test_what_would_write_from_a_menu_is_blocked(self):
        path = self.win.profile_store.save_profile(copy.deepcopy(self.win._full_profile("Mine")))
        self.win._open_build_flash_dialog()
        (dlg,) = self.windows()
        dlg._stage = "wait_rp2"
        with mock.patch.object(CustomChannelClient, "go_to_layer") as layer, \
                mock.patch.object(self.win, "_apply_whole_profile") as apply, \
                patch_window("GitHubFilesDialog") as imports:
            self.win._activate_layer(1)
            self.win._load_and_apply_profile(path)
            self.win._open_import_dialog()
            for m in (layer, apply, imports):
                m.assert_not_called()
            dlg._stage = "build"  # the trackball is only needed later
            self.win._activate_layer(1)
            layer.assert_called_once()

    def test_the_trackball_stays_the_chosen_one(self):
        self.win._open_build_flash_dialog()
        (dlg,) = self.windows()
        index = self.win.device_combo.currentIndex()
        for stage in ("idle", "build", "wait_rp2"):
            dlg._stage = stage
            with mock.patch.object(self.win, "refresh_device_list") as scan:
                self.win.device_combo.setCurrentIndex((index + 1) % self.win.device_combo.count())
                self.win._rescan()
            self.assertEqual((self.win.device_combo.currentIndex(), self.win.model.model_id), (index, "aplus"))
            scan.assert_not_called()
            self.assertFalse(self.win.open_preview(self.win._full_profile("x"), Path("x")))
            self.assertIsNone(self.win._preview)
        with mock.patch.object(self.win, "refresh_device_list") as scan:
            self.win._look_again()
            scan.assert_not_called()
            dlg._stage = "idle"
            self.win._look_again()  # plugged in before going on
            scan.assert_called_once()

    def test_another_trackball_is_never_backed_up_or_restarted(self):
        with patch_window("PloopyDevice", MockPloopyDevice), \
                mock.patch.object(bd, "BuildFlashDialog") as made, \
                mock.patch.object(self.win, "_reboot_for_flash", return_value="confirm") as reboot:
            self.win._open_build_flash_dialog()
            args = made.call_args[1]
            self.assertTrue(args["can_backup"]())
            self.assertEqual(args["reboot_to_bootloader"](), "confirm")
            self.win.model = MODEL_ADEPT  # found by itself, after the window was opened
            self.assertFalse(args["can_backup"]())
            self.assertFalse(args["reboot_to_bootloader"]())
            reboot.assert_called_once()
            self.win.model = MODEL_APLUS
        self.win._build_flash_dialog = None

    def test_closing_asks_while_flashing(self):
        self.win._open_build_flash_dialog()
        (dlg,) = self.windows()
        dlg._stage = "wait_device"
        with mock.patch.object(bd.QMessageBox, "question", return_value=QMessageBox.StandardButton.No) as ask:
            self.assertFalse(self.win.close())
        ask.assert_called_once()
        self.assertEqual(dlg.stage, "wait_device")


if __name__ == "__main__":
    unittest.main()
