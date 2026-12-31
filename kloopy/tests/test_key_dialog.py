"""Choosing a macro's keys by clicking."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from tests_support import qt_app  # noqa: E402
from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402

from kloopy import key_dialog as kd, macro_editor as me  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402
from kloopy.macros import MacroStep, macro_key_problem, steps_for_keycode, encode_macro  # noqa: E402
from kloopy.main_window import MainWindow  # noqa: E402
from kloopy.profiles import ProfileStore  # noqa: E402

CTRL_C = [("down", 0xE0), ("tap", 0x06), ("up", 0xE0)]


class Base(unittest.TestCase):
    def setUp(self):
        self.app = qt_app()
        kd.RECENT.clear()

    def dialog(self, **kw):
        dlg = kd.KeyDialog(**kw)
        self.addCleanup(dlg.deleteLater)
        dlg.got = []
        dlg.keyChosen.connect(dlg.got.append)
        dlg.show()
        self.app.processEvents()
        return dlg

    def type(self, dlg, text):
        dlg.picker.search.setText(text)
        QTest.keyClick(dlg.picker.search, Qt.Key.Key_Return)


class DialogTests(Base):
    def test_offers_only_what_a_macro_can_hold(self):
        for single in (False, True):
            codes = [a.code for a in self.dialog(single=single).picker.catalog()]
            self.assertGreater(len(codes), 100)
            for code in codes:
                encode_macro(steps_for_keycode(code))
                self.assertTrue(code <= 0xFF or not single)
        titles = []
        tree = self.dialog().picker.tree
        for i in range(tree.topLevelItemCount()):
            titles.append(tree.topLevelItem(i).text(0))
        self.assertFalse({"Layers", "Tap / Hold", "Macros", "Special", "Mod-Tap…", "Shortcut…"} & set(titles), titles)
        for code in (0x0000, 0x0001, 0x5203, 0x7700, 0x7E40, 0x2204, 0x0800):
            self.assertTrue(macro_key_problem(code), hex(code))

    def test_typed_names(self):
        dlg = self.dialog()
        for text in ("ctrl+c", "KC_VOLU", "MS_BTN1", "a", "5", "enter"):
            self.type(dlg, text)
        self.assertEqual(dlg.got, [0x0106, 0xA9, 0xD1, 0x04, 0x22, 0x28])
        self.assertTrue(dlg.isVisible())  # stays open for more
        self.assertIn("Ctrl+C", dlg.lbl_added.text())
        self.type(dlg, "")  # Enter in the empty field adds nothing
        self.type(dlg, "TG(3)")
        self.assertEqual(len(dlg.got), 6)
        self.assertFalse(dlg.picker.hint.isHidden())
        self.assertIn("can't be used in a macro", dlg.picker.hint.text())

    def test_a_click_counts_once(self):
        """Also where one click opens things (KDE): Qt sends a click and an activation then."""
        dlg = self.dialog()
        dlg.picker.search.setText("volume")
        lst = dlg.picker.list
        item = lst.item(0)
        code = item.data(Qt.ItemDataRole.UserRole)
        with mock.patch.object(lst.style(), "styleHint", return_value=1, create=True):
            QTest.mouseClick(lst.viewport(), Qt.MouseButton.LeftButton, pos=lst.visualItemRect(item).center())
            lst.itemActivated.emit(item)
        self.assertEqual(dlg.got, [code])
        dlg.picker.search.setText("volume")
        lst.setCurrentRow(0)
        QTest.keyClick(lst, Qt.Key.Key_Return)
        self.assertEqual(dlg.got, [code, code])

    def test_keyboard_with_modifier(self):
        dlg = self.dialog()
        self.assertIs(dlg.picker.stack.currentWidget(), dlg.picker.keyboard)
        dlg.picker.keyboard.mod_buttons[0x0100].click()
        dlg.picker.keyboard.view.keyClicked.emit(0x06)
        self.assertEqual(dlg.got, [0x0106])

    def click(self, dlg, code):
        view = dlg.picker.keyboard.view
        key = next(k for k in view.keys() if k.code == code)
        QTest.mouseClick(view, Qt.MouseButton.LeftButton, pos=view._rect(key).center().toPoint())

    def test_modifiers_on_the_keyboard_wait_for_the_key(self):
        dlg = self.dialog()
        page = dlg.picker.keyboard
        self.click(dlg, 0xE2)  # Alt
        self.assertEqual(dlg.got, [])
        self.assertTrue(page.mod_buttons[0x0400].isChecked())
        self.assertRegex(page.lbl_held.text(), "<b>(Alt|Option)</b>")  # its name on a Mac
        self.click(dlg, 0x3B)  # F2
        self.assertEqual(dlg.got, [0x043B])
        self.assertEqual((page.mods(), page.lbl_held.isHidden(), page.btn_only.isHidden()), (0, True, True))
        self.click(dlg, 0xE0)
        self.click(dlg, 0xE1)
        self.click(dlg, 0x17)  # Ctrl+Shift+T
        self.click(dlg, 0xE2)
        self.click(dlg, 0xE2)  # let go again
        self.click(dlg, 0x3B)
        self.click(dlg, 0xE6)
        self.click(dlg, 0x08)  # right Alt (AltGr) + E
        self.click(dlg, 0xE6)
        self.assertEqual(page.btn_only.text(), f"Only Right {page.mod_buttons[0x0400].text()}")
        page.btn_only.click()
        self.assertEqual(dlg.got, [0x043B, 0x0317, 0x3B, 0x1408, 0xE6])

    def test_a_modifier_for_a_press_step(self):
        dlg = self.dialog(current=0xE0, single=True)
        self.click(dlg, 0xE2)
        self.assertEqual(dlg.chosen, 0xE2)

    def test_changing_a_key(self):
        dlg = self.dialog(current=0x04)
        self.type(dlg, "b")
        self.assertEqual((dlg.chosen, dlg.isVisible()), (0x05, False))
        dlg = self.dialog(current=0xE0, single=True)
        self.assertFalse(any(b.isEnabled() for b in dlg.picker.keyboard.mod_buttons.values()))
        self.type(dlg, "ctrl+c")
        self.assertIsNone(dlg.chosen)
        self.assertIn("one key only", dlg.picker.hint.text())
        dlg.btn_close.click()
        self.assertIsNone(dlg.chosen)


class PageTests(Base):
    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.win = MainWindow(device=MockPloopyDevice(), store=ProfileStore(base_dir=Path(tmp.name)))
        self.ed = self.win.macro_editor
        self.addCleanup(lambda: (self.ed.revert(), self.win.close()))

    def answer(self, *texts):
        """Stands in for the user in the dialog: types each text and presses Enter."""
        test = self

        def run(dlg):
            dlg.show()
            for t in texts:
                test.type(dlg, t)
            dlg.close()
        return mock.patch.object(me.KeyDialog, "exec", run)

    def slot(self):
        return [(s.kind, s.value) for s in self.ed.slots()[0].steps]

    def test_add_several(self):
        before = self.win.picker.recent_codes()
        with self.answer("ctrl+c", "enter"):
            self.ed.btn_add_key.click()
        self.assertEqual(self.slot(), CTRL_C + [("tap", 0x28)])
        self.assertEqual(self.win.picker.recent_codes(), before)  # the Buttons page's own list
        self.assertEqual(kd.RECENT, [0x28, 0x0106])

    def test_edit(self):
        self.ed.append_steps([MacroStep("down", 0xE1), MacroStep("tap", 0x04), MacroStep("up", 0xE1)])
        self.ed.step_list.setCurrentRow(1)
        with self.answer("ctrl+c"):
            self.ed.btn_edit.click()
        self.assertEqual(self.slot(), [("down", 0xE1), *CTRL_C, ("up", 0xE1)])
        self.ed.step_list.setCurrentRow(0)
        with self.answer("ctrl+c", "KC_LALT"):  # the shortcut is refused
            self.ed.btn_edit.click()
        self.assertEqual(self.slot()[0], ("down", 0xE2))
        with self.answer():
            self.ed.btn_edit.click()  # cancelled
        self.assertEqual(self.slot()[0], ("down", 0xE2))


if __name__ == "__main__":
    unittest.main()
