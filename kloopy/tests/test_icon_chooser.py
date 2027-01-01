"""The Icon… button next to the action name in the Assign pane, and the icon chooser, in the offline
preview. Programs are made up."""
from __future__ import annotations

import os
import sys
import time
import unittest
from unittest import mock
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import safe_env  # noqa: E402,F401  before kloopy
from PyQt6.QtGui import QColor, QImage  # noqa: E402
from kloopy import ring_icons as ri  # noqa: E402
from kloopy.installed_programs import Program  # noqa: E402
from kloopy.devices import MODEL_NANO2  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402
from kloopy.keycodes import parse_keycode  # noqa: E402

from tests.test_hud import app, setUpModule as _hud_setup, spin, spin_until  # noqa: E402,F401
from tests.test_ring_icons import FAKE, _Home  # noqa: E402


def setUpModule():
    _hud_setup()
    from tests import test_hud
    unittest.addModuleCleanup(test_hud.tearDownModule)


class AssignPaneTests(_Home, unittest.TestCase):
    """The offline preview: the Icon… button next to the name field, and the chooser."""

    def test_button_and_chooser(self):
        from kloopy.icon_chooser import IconChooser
        from kloopy.main_window import MainWindow
        from kloopy.profiles import ProfileStore
        store = ProfileStore(base_dir=self.home / "kloopy")
        w = MainWindow(device=MockPloopyDevice(model=MODEL_NANO2), store=store)
        self.addCleanup(w.deleteLater)
        picker = w.picker
        picker.set_current_code(parse_keycode("LCTL(KC_C)"), 0)
        self.assertFalse(picker.btn_icon.isHidden())
        loader = ri.IconLoader(programs=lambda: FAKE)
        dlg = IconChooser("Copy", "", store.base_dir, loader=loader)
        self.addCleanup(dlg.deleteLater)
        self.assertFalse(dlg.lbl_off.isHidden())  # the guide shows names: says where icons are switched on
        self.assertTrue(spin_until(lambda: dlg.list_programs.count() == len(FAKE), 5000))
        dlg.choose("app:fakebrowser.desktop")
        self.assertEqual(dlg.chosen_id, "app:fakebrowser.desktop")
        picker.save_icon(parse_keycode("LCTL(KC_C)"), dlg.chosen_id)
        self.assertEqual(ri.load_choices(store.base_dir), {"all": {parse_keycode("LCTL(KC_C)"): "app:fakebrowser.desktop"}})
        self.assertEqual(picker.btn_icon.text(), "Icon: program…")
        picker.name_only_here.setChecked(True)
        picker.save_icon(parse_keycode("LCTL(KC_C)"), "kloopy:cut")
        self.assertIn("nano2:0", ri.load_choices(store.base_dir))

    def test_macros_and_tap_hold_slots(self):
        from kloopy.keycodes import QK_MACRO
        from kloopy.macros import MacroSlot, MacroStep
        from kloopy.main_window import MainWindow
        from kloopy.profiles import ProfileStore
        store = ProfileStore(base_dir=self.home / "kloopy")
        w = MainWindow(device=MockPloopyDevice(model=MODEL_NANO2), store=store)
        self.addCleanup(w.deleteLater)
        text = [MacroStep("text", "hi")]
        w._write_macros([MacroSlot("One", text), MacroSlot("Two", text)])
        w.macro_editor.select_slot(0)
        w.macro_editor.append_steps(text)  # not saved
        picker, code = w.picker, QK_MACRO + 1
        picker.set_current_code(code, 3)
        self.assertEqual((picker.name_edit.text(), picker.name_edit.isHidden()), ("Two", False))
        self.assertTrue(picker.name_only_here.isHidden())
        picker.name_edit.setText("Mail")
        picker.name_edit.setModified(True)
        picker._commit_name()
        self.assertEqual(w.macro_editor.names(), {0: "One", 1: "Mail"})
        self.assertEqual(w.macro_names_store.get("nano2", w._names_of)[1], "Mail")
        self.assertTrue(w.macro_editor.is_dirty())  # the unsaved step is still there, and still unsaved
        self.assertEqual(len(w.macro_editor.saved_slots()[0].steps), 1)
        picker.set_current_code(code, 3)  # the window went back to its selected button
        self.assertEqual(picker.name_edit.text(), "Mail")
        # its icon: on every layer of this trackball, on no other one
        self.assertFalse(picker.btn_icon.isHidden())
        picker.save_icon(code, "kloopy:copy")
        choices = ri.load_choices(store.base_dir)
        self.assertNotIn("all", choices)
        self.assertEqual(picker._current_icon(), "kloopy:copy")
        for layer in (0, 7):
            self.assertEqual(ri.layer_choices(choices, "nano2", w._names_of)[layer], {code: "kloopy:copy"})
        self.assertEqual(ri.layer_choices(choices, "aplus", "other"), {})
        self.assertEqual(ri.from_backup(ri.for_backup("nano2", w._names_of, store.base_dir)), {"slots": {code: "kloopy:copy"}})
        # tap/hold slots and layer keys have an icon but no name here; a transparent button has neither
        for other in (0x7E4F, 0x5205, 0x5261):
            picker.set_current_code(other, 0)
            self.assertEqual((picker.name_row.isHidden(), picker.name_edit.isHidden(), picker.btn_icon.isHidden()),
                             (False, True, False))
        picker.save_icon(0x5205, "kloopy:cut")
        self.assertEqual(ri.layer_choices(ri.load_choices(store.base_dir), "nano2", w._names_of)[3][0x5205], "kloopy:cut")
        self.assertIn("from the next gesture", w._in_the_ring())
        with mock.patch.object(w, "pending_items", return_value=["x"]):
            self.assertIn("Save on trackball", w._in_the_ring())
        picker.save_icon(0x5205, "")
        picker.set_current_code(1, 0)
        self.assertTrue(picker.name_row.isHidden())
        # a removed macro takes its icon along
        w._write_macros([MacroSlot("One", text)])
        self.assertEqual(ri.load_choices(store.base_dir), {})

    def test_search(self):
        from PyQt6.QtCore import Qt
        from PyQt6.QtTest import QTest
        from kloopy import icon_chooser as ic
        loader = ri.IconLoader(programs=lambda: FAKE)
        dlg = ic.IconChooser("Copy", "", self.home, loader=loader)
        self.addCleanup(dlg.deleteLater)
        self.assertTrue(spin_until(lambda: dlg.list_programs.count() > 0, 5000))
        dlg.show()

        def shown():
            lst = dlg.list_kloopy
            return [lst.item(i).text() for i in range(lst.count()) if not lst.isRowHidden(i)]
        everything = shown()
        self.assertEqual(everything[:3], ["Automatic", "up", "down"])
        dlg.ed_search.setText("volume down")
        self.assertEqual(shown(), ["volume down"])
        QTest.keyClick(dlg.ed_search, Qt.Key.Key_Return)  # takes what was found; the window stays
        self.assertEqual((dlg.isVisible(), dlg.chosen_id), (True, "kloopy:volume-down"))
        dlg.ed_search.setText("no such icon")
        self.assertEqual((shown(), dlg.list_programs.count()), ([], 0))
        self.assertIn("none found", dlg.lbl_kloopy.text())
        QTest.keyClick(dlg.ed_search, Qt.Key.Key_Return)
        self.assertEqual((dlg.isVisible(), dlg.chosen_id), (True, "kloopy:volume-down"))
        dlg.ed_search.clear()
        self.assertEqual(shown(), everything)
        QTest.keyClick(dlg.ed_search, Qt.Key.Key_Return)  # nothing typed: as OK
        self.assertEqual(dlg.result(), ic.QDialog.DialogCode.Accepted)

    def test_a_picture_of_ones_own(self):
        from PyQt6.QtWidgets import QMessageBox
        from kloopy import icon_chooser as ic
        from kloopy.main_window import MainWindow
        from kloopy.profiles import ProfileStore
        store = ProfileStore(base_dir=self.home / "kloopy")
        w = MainWindow(device=MockPloopyDevice(model=MODEL_NANO2), store=store)
        self.addCleanup(w.deleteLater)
        code = parse_keycode("LCTL(KC_C)")
        w.picker.set_current_code(code, 0)
        dlg = ic.IconChooser("Copy", "", store.base_dir, loader=ri.IconLoader(programs=lambda: FAKE))
        self.addCleanup(dlg.deleteLater)
        self.assertTrue(dlg.list_own.isHidden() and dlg.btn_delete.isHidden())
        bad, good = self.home / "bad.png", self.home / "good.png"
        bad.write_text("no picture")
        image = QImage(300, 200, QImage.Format.Format_ARGB32)
        image.fill(QColor("#ff0000"))
        image.save(str(good))
        with mock.patch.object(ic.QFileDialog, "getOpenFileName", return_value=(str(bad), "")), \
                mock.patch.object(ic.QMessageBox, "warning") as warned:
            dlg.btn_add.click()
        self.assertIn("PNG, JPEG", warned.call_args.args[2])
        with mock.patch.object(ic.QFileDialog, "getOpenFileName", return_value=(str(good), "")):
            dlg.btn_add.click()
        good.unlink()  # not needed any more
        self.assertTrue(dlg.chosen_id.startswith("own:"))
        self.assertTrue(dlg.btn_delete.isEnabled())
        w.picker.save_icon(code, dlg.chosen_id)
        self.assertEqual(w.picker._current_icon(), dlg.chosen_id)
        self.assertFalse(w.picker.btn_icon.icon().isNull())
        self.assertEqual(w.picker.btn_icon.icon().pixmap(20, 20).toImage().pixelColor(10, 10).name(), "#ff0000")  # not tinted
        self.assertEqual(ri.for_backup("nano2", "", store.base_dir), {})  # stays on this computer
        with mock.patch.object(ic.QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes) as asked:
            dlg.btn_delete.click()
        self.assertIn("1 place;", asked.call_args.args[2])
        self.assertEqual((dlg.chosen_id, ri.load_choices(store.base_dir), ri.own_ids(store.base_dir)), ("", {}, []))


class ManyProgramsTests(_Home, unittest.TestCase):
    """Issue 45: with many programs the window froze on macOS and Windows, which read program icons on the main
    thread: each was queued again and again, and all were read in one go."""
    COUNT = 400

    def setUp(self):
        super().setUp()
        self.loads, self.cost = [], 0.0
        self.programs = [Program(f"Program {i:03d}", f"p{i}", f"p{i}", f"/made/up/{i}") for i in range(self.COUNT)]
        for name, value in (("IS_LINUX", False), ("program_icon", self.icon)):
            patch = mock.patch.object(ri.platform_support, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def icon(self, ref, size):
        self.loads.append(ref)
        time.sleep(self.cost)
        image = QImage(size, size, QImage.Format.Format_ARGB32)
        image.fill(QColor("red"))
        return image

    def loader(self):
        """Done before the test ends: what it still reads would count in the next one."""
        loader = ri.IconLoader(programs=lambda: list(self.programs))
        self.addCleanup(self.quiet, loader)
        return loader

    def open(self, loader):
        from kloopy.icon_chooser import IconChooser
        dlg = IconChooser("Copy", "", self.home, loader=loader)
        self.addCleanup(dlg.deleteLater)
        self.addCleanup(dlg.hide)
        dlg.show()
        self.assertTrue(spin_until(lambda: dlg.list_programs.count() == self.COUNT, 5000))
        return dlg

    def shown(self, dlg, row):
        return spin_until(lambda: not dlg.list_programs.item(row).icon().pixmap(24).toImage().pixelColor(12, 12).alpha() == 0,
                          5000)

    def quiet(self, loader):
        self.assertTrue(spin_until(lambda: not loader._pending, 5000))
        spin(80)
        self.assertTrue(spin_until(lambda: not loader._pending, 5000))

    def test_only_what_is_in_view_and_each_once(self):
        loader = self.loader()
        dlg = self.open(loader)
        self.assertTrue(self.shown(dlg, 0))
        self.quiet(loader)
        self.assertEqual(len(self.loads), len(set(self.loads)))
        self.assertLess(len(self.loads), 60)
        self.assertNotIn("/made/up/399", self.loads)
        dlg.list_programs.scrollToBottom()
        self.assertTrue(self.shown(dlg, 399))
        dlg.ed_search.setText("program 2")
        self.assertTrue(self.shown(dlg, 0))
        self.quiet(loader)
        self.assertEqual(len(self.loads), len(set(self.loads)))
        before = len(self.loads)
        dlg.hide()
        again = self.open(loader)  # the same loader: there at once
        self.assertTrue(self.shown(again, 0))
        self.quiet(loader)
        self.assertEqual(len(self.loads), before)

    def test_icons_come_while_scrolling(self):
        loader = self.loader()
        dlg = self.open(loader)
        bar = dlg.list_programs.verticalScrollBar()
        end = time.monotonic() + 5
        while len(self.loads) < 60 and time.monotonic() < end:  # never a pause
            bar.setValue((bar.value() + 1) % bar.maximum())
            app.processEvents()
            time.sleep(0.002)
        self.assertGreaterEqual(len(self.loads), 60)

    def test_asked_again_while_waiting(self):
        loader = self.loader()
        ids = [f"app:{p.ident}" for p in self.programs]
        loader.changed.connect(lambda: loader.want(ids))  # as the window did after every icon
        loader.want(ids)
        self.assertTrue(spin_until(lambda: all(loader.known(i) for i in ids), 8000))
        self.quiet(loader)
        self.assertEqual(len(self.loads), self.COUNT)

    def test_slow_icons_leave_room_for_the_window(self):
        self.cost = 0.004
        loader = self.loader()
        loader.want(f"app:{p.ident}" for p in self.programs[:100])  # 0.4 s in one go
        self.assertTrue(spin_until(lambda: bool(self.loads), 5000))
        most, seen = 0, len(self.loads)
        while loader._pending:
            app.processEvents()
            most, seen = max(most, len(self.loads) - seen), len(self.loads)
        self.assertEqual(len(self.loads), 100)
        self.assertLessEqual(most, 10)  # a few at a time, then the window's turn

    def test_a_new_program_shows_the_next_time(self):
        loader = self.loader()
        self.open(loader).hide()
        self.programs.append(Program("Aaa new", "new", "new", "/made/up/new"))
        self.COUNT += 1
        self.assertEqual(self.open(loader).list_programs.item(0).text(), "Aaa new")


if __name__ == "__main__":
    unittest.main()
