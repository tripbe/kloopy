"""The Firmware page: one list of all firmware, back to the one before, and what the check step says would change."""

import os
import sys
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import safe_env  # noqa: E402,F401  before kloopy
import test_flash_record as record  # noqa: E402
from tests_support import shipped  # noqa: E402
from kloopy import build_dialog as bd, firmware_builder as fb, firmware_list as fl, firmware_log as log  # noqa: E402
from kloopy import firmware_manager as fm, firmware_page as fp, firmware_variants as fv  # noqa: E402
from kloopy.devices import MODEL_APLUS, MODELS_BY_ID  # noqa: E402
from kloopy.pages import BASIC, EXPERT  # noqa: E402

YES, NO = fp.QMessageBox.StandardButton.Yes, fp.QMessageBox.StandardButton.No


class PageCase(record.FirmwarePageTests):
    def setUp(self):
        super().setUp()
        self.win = self.window()
        self.panel = self.win.custom_fw_panel
        self.card = self.panel.firmware_card
        self.win.show()

    def keep(self, name="mine.uf2", source=fm.FROM_FILE, recipe=0x77, **more):
        path = self.file(name, pid=0x81DB, recipe=recipe)
        entry = fm.add_file_to_library(fb.check_firmware_file(path, MODEL_APLUS), "aplus", source=source, **more)
        self.panel.refresh_firmware_list()
        return entry

    def texts(self):
        t = self.card.table
        return [t.topLevelItem(i).text(0) for i in range(t.topLevelItemCount())]

    def actions(self):
        self.card.menu.aboutToShow.emit()
        return {a.text(): a for a in self.card.menu.actions() if a.text()}


# its own tests run in their own module
for _name in [n for n in dir(record.FirmwarePageTests) if n.startswith("test_")]:
    setattr(PageCase, _name, None)


class ListTests(PageCase):
    def test_what_each_mode_offers(self):
        entry = self.keep()
        ready = [v.name.replace(" (experimental)", "") for v in shipped("aplus")]
        for mode in (BASIC, EXPERT):
            self.win.set_ui_mode(mode)
            self.assertEqual(self.texts(), ready + ["mine.uf2"])
            self.card.select(entry.uf2.name)
            both = {"Rename…", "Pin: Never Tidy Away", "Delete…"}
            self.assertEqual(set(self.actions()), both if mode == BASIC else both | {"Note…", "Export…", "Show in Folder"})
            self.card.select("variant:standard")
            self.assertEqual(any(a.isEnabled() for a in self.actions().values()), mode == EXPERT)
            self.assertNotIn("Delete…", self.actions())
            self.assertEqual(self.card.lbl_details.isHidden(), mode == BASIC)

    def test_the_filter(self):
        self.keep()
        self.card.cmb_filter.setCurrentIndex(self.card.cmb_filter.findData(fl.FILE))
        self.assertEqual(self.texts(), ["mine.uf2"])
        self.card.cmb_filter.setCurrentIndex(self.card.cmb_filter.findData(fl.BACKUP))
        self.assertEqual((self.texts(), self.card.btn_flash.isEnabled()), ([], False))
        self.win.set_ui_mode(BASIC)
        self.assertGreater(len(self.texts()), 2)

    def test_rename_note_pin_delete(self):
        entry = self.keep()
        self.card.select(entry.uf2.name)
        with mock.patch.object(fp.QInputDialog, "getText", return_value=("<b>Good</b>", True)):
            self.actions()["Rename…"].trigger()
        self.assertEqual((self.texts()[-1], self.card.selected_key()), ("<b>Good</b>", entry.uf2.name))
        with mock.patch.object(fp.QInputDialog, "getMultiLineText", return_value=("quiet", True)):
            self.actions()["Note…"].trigger()
        self.assertEqual(self.card.lbl_note.text(), "Note: quiet")
        self.actions()["Pin: Never Tidy Away"].trigger()
        self.assertIn(fl.PINNED, self.card.selected().marks)
        self.assertTrue(self.actions()["Pin: Never Tidy Away"].isChecked())
        for answer, left in ((NO, 1), (YES, 0)):
            with mock.patch.object(fp.QMessageBox, "question", return_value=answer) as asked:
                self.actions()["Delete…"].trigger()
            self.assertIn("You pinned it", asked.call_args[0][2])
            self.assertEqual(len(fm.list_library("aplus")), left)

    def test_deleting_and_exporting_a_backup(self):
        entry = self.keep(source=fm.FROM_TRACKBALL, settings=True)
        self.card.select(entry.uf2.name)
        out = self.tmp / "copy"
        with mock.patch.object(fp.file_dialogs, "save_file", return_value=(str(out), "")), \
                mock.patch.object(fp.QMessageBox, "information") as said:
            self.actions()["Export…"].trigger()
        self.assertIn("your macros", said.call_args[0][2])
        self.assertEqual((self.tmp / "copy.uf2").read_bytes(), entry.uf2.read_bytes())
        with mock.patch.object(fp.QMessageBox, "question", return_value=NO) as asked:
            self.actions()["Delete…"].trigger()
        self.assertIn("can't be made again", asked.call_args[0][2])

    def test_adding_a_file_flashes_nothing(self):
        path = self.file("new.uf2", pid=0x81DB, recipe=0x99)
        self.win.open_dropped_file(path)
        self.assertEqual((self.card.selected().title, self.win.page), ("new.uf2", "firmware"))
        self.assertIsNone(self.win._open_flash_dialog())
        with mock.patch.object(self.win, "_warn") as warned:
            self.win.open_dropped_file(self.file("nano.uf2", pid=MODELS_BY_ID["nano2"].pids[0], recipe=1))
            broken = self.tmp / "broken.uf2"
            broken.write_bytes(b"no")
            self.win.open_dropped_file(broken)
        self.assertEqual(warned.call_count, 2)
        self.assertIn("Nano 2", warned.call_args_list[0][0][1])
        self.assertEqual(len(fm.list_library("aplus")), 1)

    def test_flash_goes_to_the_check(self):
        entry = self.keep()
        self.card.select(entry.uf2.name)
        with mock.patch.object(bd.BuildFlashDialog, "_begin_flash", side_effect=AssertionError("flashed")):
            self.card.btn_flash.click()
            dlg = self.win._open_flash_dialog()
            self.assertEqual((dlg.pages.currentIndex(), dlg._uf2, dlg.source()), (bd.PAGE_CHECK, entry.uf2, bd.LIBRARY))
            dlg.btn_back.click()
            self.assertEqual(dlg.table.row().key, entry.uf2.name)
            dlg.btn_next.click()
            self.assertEqual(dlg.pages.currentIndex(), bd.PAGE_CHECK)
            dlg.close()

    def test_a_kept_copy_that_was_changed_is_refused(self):
        entry = self.keep()
        entry.uf2.write_bytes(self.file("evil.uf2", pid=0x81DB, recipe=0x78).read_bytes())
        with mock.patch.object(bd.QMessageBox, "warning") as warned:
            self.panel.flashRowRequested.emit(self.card._found[-1])
        self.assertIn("has changed since", warned.call_args[0][2])
        self.assertEqual(self.win._open_flash_dialog().pages.currentIndex(), bd.PAGE_CHOOSE)
        self.win._open_flash_dialog().close()

    def test_a_long_name_does_not_widen_the_window(self):
        self.win.set_ui_mode(BASIC)
        before = self.win.minimumSizeHint().width()
        self.keep("W" * 180 + ".uf2")
        self.assertLessEqual(self.win.minimumSizeHint().width(), before)


class BackTests(PageCase):
    def flashed(self, entry):
        log.record("aplus", "E1", entry.name, entry.meta["uf2_sha256"], log.FILE, self.panel.telemetry)

    def test_back_to_the_one_before(self):
        self.assertTrue(self.panel.btn_go_back.isHidden())
        old, new = self.keep("old & good.uf2"), self.keep("new.uf2", recipe=0x78)
        self.flashed(old)
        self.flashed(new)
        self.shown(self.win)
        self.assertIn("Go Back to old && good.uf2", self.panel.btn_go_back.text())
        self.assertIn(fl.ON, next(r for r in self.card._found if r.title == "new.uf2").marks)
        self.panel.btn_go_back.click()
        dlg = self.win._open_flash_dialog()
        self.assertEqual((dlg._uf2, dlg.pages.currentIndex()), (old.uf2, bd.PAGE_CHECK))
        dlg.close()
        fm.delete_from_library(old)
        self.panel.refresh_firmware_list()
        self.assertTrue(self.panel.btn_go_back.isHidden())
        self.assertIn("no longer on this computer", self.panel.lbl_no_way_back.text())
        self.assertFalse(self.panel.lbl_no_way_back.isHidden())

    def test_only_for_this_trackball(self):
        for name, recipe in (("a.uf2", 1), ("b.uf2", 2)):
            self.flashed(self.keep(name, recipe=recipe))
        for serial, there in (("E1", True), ("E2", False), (None, False)):
            self.shown(self.win, serial)
            self.assertEqual(not self.panel.btn_go_back.isHidden(), there, serial)


class CheckTests(PageCase):
    def check(self, variant_id, **kw):
        self.usb.recipe_id = fv.variants_for("aplus")[0].recipe("aplus").recipe_id
        self.win.reconnect_device()
        dlg = bd.BuildFlashDialog(MODEL_APLUS, lambda: False, telemetry=self.panel.telemetry, variant_id=variant_id, **kw)
        self.addCleanup(dlg.deleteLater)
        dlg.next()
        return dlg

    def test_says_what_changes(self):
        dlg = self.check("layer-gestures")
        self.assertIn("Gestures per layer: off → on", dlg.lbl_changes.text())
        self.assertIn("The same build options", self.check("standard").lbl_changes.text())
        self.assertNotIn("macros need", dlg.lbl_warn.text())
        self.assertIn("macros need 990 bytes", self.check("layer-gestures", macro_use=lambda: (990, 1000)).lbl_warn.text())

    def test_a_file_that_does_not_say(self):
        dlg = self.check("standard")
        dlg.check_file(str(self.file("odd.uf2", pid=0x81DB, recipe=0x4242)))
        self.assertIn("can't compare", dlg.lbl_changes.text())


if __name__ == "__main__":
    unittest.main()
