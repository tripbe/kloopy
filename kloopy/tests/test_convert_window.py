"""Converting a setup for another system: the window, and the lists on "What changes"."""

import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from tests_support import qt_app  # noqa: E402
from kloopy.convert_dialog import Choice, ConvertDialog, LayerInfo  # noqa: E402
from kloopy.convert_lists import CHECK, CONVERTED, UNCHANGED, ConvertedLists, Item  # noqa: E402

LAYERS = [LayerInfo(0, "Base", 8, True), LayerInfo(1, "Video", 3), LayerInfo(2, "Layer 2", 0), LayerInfo(3, "Layer 3", 0)]
KDE, WIN = "KDE / Linux", "Windows"


class DialogTests(unittest.TestCase):
    def setUp(self):
        self.app = qt_app()

    def dialog(self, layers=LAYERS, **kw):
        dlg = ConvertDialog("On the trackball now", layers, KDE, **kw)
        self.addCleanup(dlg.deleteLater)
        return dlg

    def pick(self, box, value):
        box.setCurrentIndex(box.findData(value))

    def test_nothing_is_assumed_about_the_target(self):
        dlg = self.dialog()
        self.assertEqual((dlg.cmb_from.currentData(), dlg.cmb_to.currentData()), (KDE, ""))
        self.assertFalse(dlg.btn_show.isEnabled())
        self.pick(dlg.cmb_to, KDE)
        self.assertFalse(dlg.btn_show.isEnabled())
        self.pick(dlg.cmb_to, WIN)
        dlg.btn_show.click()
        self.assertEqual(dlg.choice, Choice(KDE, WIN))

    def test_one_layer(self):
        dlg = self.dialog(layer=0)
        self.pick(dlg.cmb_to, WIN)
        self.assertEqual((dlg.cmb_layer.currentData(), dlg.cmb_into.currentData()), (0, 2))  # the first empty one
        self.assertEqual(dlg.cmb_into.findData(0), -1)
        self.assertIn("which is empty", dlg.lbl_layer.text())
        self.assertIn("Gestures are the same", dlg.lbl_layer.text())
        self.pick(dlg.cmb_into, 1)
        self.assertIn("will be replaced", dlg.lbl_layer.text())
        self.pick(dlg.cmb_layer, 1)
        self.assertEqual(dlg.cmb_into.currentData(), 2)
        self.pick(dlg.cmb_into, 1)
        self.assertFalse(dlg.btn_show.isEnabled())
        self.pick(dlg.cmb_into, 3)
        dlg.btn_show.click()
        self.assertEqual(dlg.choice, Choice(KDE, WIN, 1, 3))
        self.assertNotIn("Gestures", self.dialog(layer=0, gestures_per_layer=True).lbl_layer.text())

    def test_only_one_layer_there(self):
        dlg = self.dialog(LAYERS[:1], layer=0)
        self.assertTrue(dlg.rb_all.isChecked())
        self.assertFalse(dlg.rb_one.isEnabled())


class ListTests(unittest.TestCase):
    def setUp(self):
        self.app = qt_app()
        self.lists = ConvertedLists()
        self.addCleanup(self.lists.deleteLater)
        self.items = list(enumerate((
            Item(CONVERTED, "Gesture ↑", "Overview (Meta+W)", "Overview (Win+Tab)"),
            Item(CHECK, "Button 5", "Lock & <b>x</b>", reason="More than one match.", choices=((0x82B, "Win+Tab"), (0x42B, "Alt+Tab"))),
            Item(CHECK, "Macro 1", "Opens “dolphin”", reason="Starts a program.", program="dolphin"),
            Item(UNCHANGED, "Button 1", "Left click"))))

    def test_what_is_shown(self):
        w = self.lists
        w.show_items(self.items)
        self.assertEqual(w.lbl_count.text(), "1 converted, 2 to check, 1 unchanged.")
        self.assertIn("&lt;b&gt;x&lt;/b&gt;", w.rows[0].label.text())  # names from files are no markup
        self.assertEqual([w.bodies[s].isHidden() for s in (CHECK, CONVERTED, UNCHANGED)], [False, False, True])
        w.heads[UNCHANGED].setChecked(True)
        self.assertFalse(w.bodies[UNCHANGED].isHidden())
        self.assertTrue(w.lbl_unchanged.isHidden())
        w.show_items(self.items, expert=True)
        self.assertFalse(w.lbl_unchanged.isHidden())
        w.show_items([i for i in self.items if i[1].state != CHECK])
        self.assertTrue(w.heads[CHECK].isHidden() and w.bodies[CHECK].isHidden())

    def test_ticked_off(self):
        w, got = self.lists, []
        w.ticked.connect(lambda n, on: got.append((n, on)))
        w.show_items(self.items)
        w.rows[0].tick.setChecked(True)
        self.assertEqual(got, [(1, True)])
        w.show_items(self.items, {1})
        self.assertIn("1 to check", w.lbl_count.text())
        self.assertIn("1 of 2 left", w.heads[CHECK].text())

    def test_what_a_row_does(self):
        w, got = self.lists, []
        w.placeClicked.connect(got.append)
        w.chosen.connect(lambda n, code: got.append((n, code)))
        w.programNamed.connect(lambda n, name: got.append((n, name)))
        w.show_items(self.items)
        w.lbl_converted.linkActivated.emit("0")
        w.rows[0].buttons[1].click()
        w.rows[1].edt_program.setText("  ")
        w.rows[1].buttons[0].click()  # no name: nothing
        w.rows[1].edt_program.setText("explorer")
        w.rows[1].buttons[0].click()
        self.assertEqual(got, [0, (1, 0x42B), (2, "explorer")])

    def test_a_refresh_keeps_what_is_being_typed(self):
        w = self.lists
        w.show_items(self.items)
        field = w.rows[1].edt_program
        field.setText("expl")
        w.show_items(list(self.items))
        self.assertIs(w.rows[1].edt_program, field)
        self.assertEqual(field.text(), "expl")


if __name__ == "__main__":
    unittest.main()
