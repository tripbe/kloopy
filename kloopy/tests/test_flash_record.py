"""What the windows say about the firmware file that was flashed, and the files from disk that are kept."""

import datetime as dt
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QMessageBox  # noqa: E402

import test_flash_steps as steps  # noqa: E402
from kloopy import build_dialog as bd  # noqa: E402
from kloopy import custom_tabs, firmware_builder as fb, firmware_log as log, firmware_manager as fm  # noqa: E402
from kloopy import firmware_variants as fv  # noqa: E402
from kloopy.custom_tabs import flashed_text, running_firmware_text  # noqa: E402
from kloopy.devices import MODEL_APLUS  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402
from kloopy.main_window import MainWindow  # noqa: E402
from kloopy.pages import BASIC, EXPERT  # noqa: E402
from kloopy.profiles import ProfileStore  # noqa: E402

BUILT = "2026-12-26 23:43"
TODAY = dt.date(2026, 12, 26)


class AfterTheFlashTests(steps.FlashCase):
    def flash(self, path, dlg=None, recipe=0x1234, built=BUILT):
        self.recipe, self.here, self.drives, self.backups = recipe, True, [], []
        self.built = tuple(built.split(" ")) if " " in built else (built, "")
        if dlg is None:
            dlg = self.run_to_flash(path)
        self.finish(dlg)
        return dlg

    def mine(self, name="mine.uf2", **kw):
        return self.file(name, **{"pid": 0x81DB, "recipe": 0x1234, "built": BUILT, **kw})

    def test_a_file_from_disk_is_noted_and_kept(self):
        path = self.mine()
        dlg = bd.BuildFlashDialog(MODEL_APLUS, lambda: False)
        self.addCleanup(dlg.deleteLater)
        dlg.check_file(str(path))
        self.assertEqual(fm.list_library("aplus"), [])  # looking at it keeps nothing
        dlg = self.flash(path)
        last, = log.history("aplus", "E1")
        self.assertEqual((last.file, last.source, last.name, last.recipe_id, last.built),
                         ("mine.uf2", log.FILE, "", 0x1234, BUILT))
        self.assertEqual(last.sha256, dlg._sha)
        entry, = fm.list_library("aplus")
        self.assertTrue(entry.from_file and len(entry.flashed_at) == 1)
        self.assertNotIn("E1", dlg.log.toPlainText())
        self.flash(path)  # again: noted twice, kept once
        self.assertEqual((len(log.history("aplus", "E1")), len(fm.list_library("aplus"))), (2, 1))
        self.assertEqual(len(fm.list_library("aplus")[0].flashed_at), 2)

    def test_ready_made_and_own_builds_have_names(self):
        ready = fb.prebuilt_uf2(MODEL_APLUS)
        rid = fv.variants_for("aplus")[0].recipe("aplus").recipe_id
        dlg = self.flash(ready, recipe=rid, built=fb.check_firmware_file(ready, MODEL_APLUS).built or "2099-01-01")
        last = log.history("aplus", "E1")[0]
        self.assertEqual((last.file, last.source, last.name), (ready.name, log.READY, dlg._variant.name))
        self.assertEqual(fm.list_library("aplus"), [])
        recipe = fm.Recipe("Evening", "aplus", fm.KIND_KLOOPY, {})
        entry = fm.add_to_library(self.mine("built.uf2", recipe=recipe.recipe_id), recipe, "local", commit="x")
        dlg = bd.BuildFlashDialog(MODEL_APLUS, lambda: "confirm", backup=lambda: "kept", after_flash=lambda r: "")
        self.addCleanup(dlg.deleteLater)
        self.here, self.drives = True, []
        dlg.check_file(str(entry.uf2), entry=entry)
        self.assertNotIn("people you trust", dlg.lbl_warn.text())
        dlg.btn_next.click()
        dlg._timer.stop()
        self.flash(None, dlg, recipe=recipe.recipe_id)
        last = log.history("aplus", "E1")[0]
        self.assertEqual((last.file, last.source, last.name), ("built.uf2", log.LIBRARY, "Evening"))
        self.assertEqual(len(fm.list_library("aplus")[0].flashed_at), 1)

    def test_a_failed_flash_leaves_no_trace(self):
        for recipe, built in (("stock", BUILT), (0x9999, BUILT), (0x1234, "2026-12-26 23:42")):
            dlg = self.flash(self.mine(), recipe=recipe, built=built)
            self.assertIn("⚠", dlg.status.text())
            self.assertEqual(self.done, [])
        self.assertIn("23:42, not the one from 2026-12-26 23:43", dlg.log.toPlainText())
        self.assertEqual((log.history("aplus", "E1"), fm.list_library("aplus")), ([], []))

    def test_stock_firmware(self):
        self.flash(self.file("ploopy.uf2", pid=0x81DB), recipe="stock")
        self.assertEqual(self.done, [1])
        self.assertEqual(log.installed("aplus", "E1", None).status, log.LIKELY)
        self.assertEqual(log.history("aplus", "E1")[0].file, "ploopy.uf2")

    def test_two_trackballs(self):
        self.flash(self.mine())
        self.dev.serial = "E2"
        self.flash(self.mine("other.uf2", blocks=4))
        self.assertEqual([log.history("aplus", s)[0].file for s in ("E1", "E2")], ["mine.uf2", "other.uf2"])

    def test_not_noted_when_it_could_be_either(self):
        dlg = bd.BuildFlashDialog(MODEL_APLUS, lambda: False)
        self.addCleanup(dlg.deleteLater)
        dlg.check_file(str(self.mine()))
        with mock.patch.object(bd, "list_connected_ploopy_devices", lambda: [self.dev, self.dev]):
            dlg._remember_flash(None)
        self.assertEqual(log.history("aplus", "E1"), [])
        self.assertIn("more than one is connected", dlg.log.toPlainText())

    def test_an_unwritable_settings_folder(self):
        self.settings.write_text("in the way")  # a file where the folder should be
        dlg = self.flash(self.mine())
        self.assertEqual(self.done, [1])
        self.assertIn("✔ Done", dlg.status.text())
        self.assertIn("Could not note what was flashed", dlg.log.toPlainText())
        self.assertIn("Could not keep the file", dlg.log.toPlainText())

    def test_noted_even_if_reconnecting_fails(self):
        dlg = self.run_to_flash(self.mine())
        dlg._after_flash = mock.Mock(side_effect=OSError("gone"))
        self.flash(None, dlg)
        self.assertIn("Reconnecting", dlg.status.text())
        self.assertEqual(len(log.history("aplus", "E1")), 1)

    def test_a_kept_file_still_gets_the_warnings(self):
        for kw, unsure in (({}, False), ({"pid": None, "recipe": None}, True)):
            path = self.mine(**kw)
            entry = fm.add_file_to_library(fb.check_firmware_file(path, MODEL_APLUS), "aplus")
            path.unlink()
            dlg = bd.BuildFlashDialog(MODEL_APLUS, lambda: False)
            self.addCleanup(dlg.deleteLater)
            dlg.check_file(str(entry.uf2), entry=entry)
            self.assertIn("people you trust", dlg.lbl_warn.text())
            self.assertEqual("can't tell which trackball" in dlg.lbl_warn.text(), unsure)
            self.assertEqual("isn't Kloopy's" in dlg.lbl_warn.text(), unsure)
            self.assertEqual((dlg.chk_sure.isHidden(), dlg.btn_next.isEnabled()), (not unsure, not unsure))
            self.assertNotIn("Your earlier build", dlg.lbl_new.text())
            self.assertIn("mine.uf2 — a file from disk", dlg.lbl_new.text())
            shutil.rmtree(self.settings)

    def test_the_library_window(self):
        lib = bd.FirmwareLibraryDialog(MODEL_APLUS)
        self.addCleanup(lib.deleteLater)
        self.assertEqual(lib.list.item(0).text(), "Nothing kept yet.")
        self.assertFalse(lib.btn_flash.isEnabled())
        fm.add_file_to_library(fb.check_firmware_file(self.mine(), MODEL_APLUS), "aplus")
        lib._reload()
        self.assertIn("mine.uf2 — a file from disk, built 2026-12-26 23:43", lib.list.item(0).text())
        lib._flash()
        self.assertTrue(lib.chosen.from_file)
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            lib._delete()
        self.assertEqual(fm.list_library("aplus"), [])

    def test_the_build_time_settles_it(self):
        dlg = bd.BuildFlashDialog(MODEL_APLUS, lambda: False)
        self.addCleanup(dlg.deleteLater)
        dlg._running_date = "2026-12-26"
        for built, now, problem in (
            (BUILT, ("2026-12-26", "23:43"), False), (BUILT, ("2026-12-26", "23:44"), True),
            (BUILT, ("2026-12-27", "23:43"), True), (BUILT, ("2026-12-26", ""), False),  # as before then
            ("", ("2026-12-26", "23:44"), False),
        ):
            dlg._built = built
            self.assertEqual(bool(dlg._still_old_build(*now)), problem, (built, now))


class TextTests(steps.Base):
    def test_when(self):
        for when, text in (("2026-12-26 23:50", "today at 23:50"), ("2026-12-25 08:00", "yesterday at 08:00"),
                           ("2026-12-01 08:00", "on 2026-12-01 at 08:00")):
            self.assertEqual(custom_tabs.flashed_when(when, TODAY), text)

    def test_what(self):
        def text(status, source=log.FILE, name="", expert=False, file="a.uf2"):
            return flashed_text(log.Installed(status, log.Flashed(file, "", source, "2026-12-26 23:50", name)),
                                expert, TODAY)
        self.assertEqual(text(log.SURE), ("Flashed today at 23:50 from a.uf2.", "a.uf2"))
        self.assertEqual(text(log.SURE, log.READY, "All"), ("Flashed today at 23:50 from “All”.", "a.uf2"))
        self.assertEqual(text(log.SURE, log.READY, "All", True)[0], "Flashed today at 23:50 from “All” (a.uf2).")
        self.assertEqual(text(log.LIKELY)[0], "Last flashed by Kloopy today at 23:50 from a.uf2.")
        other, tip = text(log.OTHER)
        self.assertIn("another program or on another computer since then", other)
        self.assertNotIn("a.uf2", other + tip)
        self.assertEqual(flashed_text(log.Installed(log.UNKNOWN)), ("", ""))

    def test_the_build_time(self):
        for rid in (0, 0x1234, fv.variants_for("aplus")[0].recipe("aplus").recipe_id):
            self.assertIn("uilt on 2026-12-26 23:43.", running_firmware_text("aplus", rid, "2026-12-26", "23:43"))
            self.assertIn("uilt on 2026-12-26.", running_firmware_text("aplus", rid, "2026-12-26"))

    def test_a_file_from_disk_is_not_your_own_build(self):
        found = fb.check_firmware_file(self.file(pid=0x81DB, recipe=0x1234, built=BUILT), MODEL_APLUS)
        fm.add_file_to_library(found, "aplus")
        text = running_firmware_text("aplus", 0x1234)
        self.assertIn("A custom build", text)
        self.assertNotIn("Your own", text)
        self.assertNotIn("Built on", text)  # firmware like the file's would report its date

    def test_the_check_page_shows_the_time(self):
        tel = SimpleNamespace(recipe_id=0x1234, build_date="2026-12-26", build_time="23:43", build_flags=None)
        dlg = bd.BuildFlashDialog(MODEL_APLUS, lambda: False, telemetry=tel)
        self.addCleanup(dlg.deleteLater)
        self.assertIn("2026-12-26 23:43", dlg.lbl_now.text())


class FirmwarePageTests(steps.Base):
    def window(self, custom=True, serial="E1", model=MODEL_APLUS):
        self.usb = MockPloopyDevice(model=model, simulate_custom_firmware=custom)
        self.usb.build_date, self.usb.build_time = "2026-12-26", "23:43"
        self.usb.recipe_id = 0x1234
        self.serial = serial
        for p in (mock.patch("kloopy.main_window.list_connected_ploopy_devices", lambda: []),
                  mock.patch.object(MainWindow, "_look_up_serial", lambda _w: self.serial)):
            p.start()
            self.addCleanup(p.stop)
        win = MainWindow(device=self.usb, store=ProfileStore(self.settings))
        self.addCleanup(lambda: (win.custom_fw_panel.mark_saved(), win.close()))
        return win

    def note(self, win, serial="E1", file="a.uf2", source=log.FILE, name=""):
        log.record("aplus", serial, file, "", source, win.custom_fw_panel.telemetry, name)

    def shown(self, win, serial="E1"):
        self.serial = serial
        win.reconnect_device()
        lbl = win.custom_fw_panel.lbl_flashed
        self.assertEqual(lbl.isHidden(), not lbl.text())
        return lbl.text()

    def test_each_trackball_has_its_own(self):
        win = self.window()
        self.assertEqual(self.shown(win), "")
        self.note(win)
        self.note(win, "E2", "b.uf2")
        self.assertRegex(self.shown(win), r"^Flashed (today|yesterday) at \d\d:\d\d from a\.uf2\.$")
        self.assertIn("b.uf2", self.shown(win, "E2"))
        self.assertEqual(self.shown(win, "E3"), "")
        self.assertEqual(self.shown(win, None), "")  # a preview
        self.usb.build_time = "23:44"
        self.assertIn("another program", self.shown(win))
        self.assertIn("2026-12-26 23:44", win.custom_fw_panel.lbl_running.text())

    def test_modes(self):
        win = self.window()
        self.note(win, source=log.READY, name="Everything")
        self.shown(win)
        panel = win.custom_fw_panel
        win.set_ui_mode(BASIC)
        self.assertNotIn("a.uf2", panel.lbl_flashed.text())
        self.assertIn("a.uf2", panel.lbl_flashed.toolTip())
        win.set_ui_mode(EXPERT)
        self.assertIn("“Everything” (a.uf2)", panel.lbl_flashed.text())

    def test_stock_firmware(self):
        win = self.window(custom=False)
        self.note(win, file="ploopy.uf2")
        self.assertIn("Last flashed by Kloopy", self.shown(win))

    def test_long_and_odd_names(self):
        win = self.window()
        win.show()
        self.shown(win)
        before = win.minimumSizeHint().width()
        self.note(win, file="<b>" + "W" * 200 + ".uf2")
        text = self.shown(win)
        self.assertIn("<b>", text)
        self.assertIn(".uf2", text)
        self.assertLess(len(text), 100)
        after = win.minimumSizeHint().width()
        self.assertLessEqual(after, before)
        self.assertIn("&lt;b&gt;", win.custom_fw_panel.lbl_flashed.toolTip())


class SerialTests(unittest.TestCase):
    def test_looked_up_by_path(self):
        found = [SimpleNamespace(path="a", serial="E1"), SimpleNamespace(path="b", serial="")]
        for path, serial in (("a", "E1"), ("b", ""), ("c", None), (None, None)):
            win = SimpleNamespace(device=SimpleNamespace(device_path=path), _find_trackballs=lambda: found)
            self.assertEqual(MainWindow._look_up_serial(win), serial)
        win.device = MockPloopyDevice(model=MODEL_APLUS)
        self.assertIsNone(MainWindow._look_up_serial(win))


if __name__ == "__main__":
    unittest.main()
