"""The "?" beside a setting: its small window, the curve and the Help window's topics about settings."""

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QPoint, Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from kloopy import explain, help_window as hw  # noqa: E402
from kloopy.devices import MODEL_APLUS  # noqa: E402
from kloopy.explain import ACCELERATION, HelpButton, acceleration_factor, explanation  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402
from kloopy.main_window import MainWindow  # noqa: E402
from kloopy.pages import BASIC, EXPERT  # noqa: E402
from kloopy.profiles import ProfileStore  # noqa: E402

DEFAULTS = (2.0, 0.25, 2.2, 0.20)


class FactorTests(unittest.TestCase):
    def test_defaults(self):
        for speed, factor in zip((0, 1, 2, 3, 5, 8, 12, 20), (0.20, 0.21, 0.25, 0.36, 0.60, 0.81, 0.93, 0.99)):
            self.assertAlmostEqual(acceleration_factor(speed, *DEFAULTS), factor, delta=0.0051)

    def test_every_allowed_value(self):
        for takeoff in (0.1, 2, 10, 100):
            for growth in (0.01, 2.5):
                for offset in (0.1, 10):
                    for minimum in (0.01, 1):
                        last = 0.0
                        for speed in (0, 1, 5, 20, 1000):
                            f = acceleration_factor(speed, takeoff, growth, offset, minimum)
                            self.assertTrue(last <= f <= 1 and f >= minimum - 1e-9, (takeoff, growth, speed, f))
                            last = f


class ExplainTests(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.win = MainWindow(device=MockPloopyDevice(model=MODEL_APLUS, simulate_custom_firmware=True),
                              store=ProfileStore(base_dir=Path(tmp.name)))
        self.panel = self.win.custom_fw_panel
        self.addCleanup(self.drop)
        self.win.show()
        self.expert = self.panel.accel_box.findChild(HelpButton)
        self.open("pointer", EXPERT)

    def drop(self):
        if explanation() is not None:
            explanation().close()
        if hw._window is not None and not hw.sip.isdeleted(hw._window):
            hw._window.setParent(None)
            hw._window.close()
        hw._window = None
        self.panel.mark_saved()
        self.win.close()

    def open(self, page, mode):
        self.win.set_ui_mode(mode)
        self.win.show_page(page)
        self.app.processEvents()

    def test_every_button_has_a_topic(self):
        topics = {t.id: t for t in hw.load_topics(hw.SETTINGS_FILE)}
        buttons = self.win.findChildren(HelpButton)
        self.assertEqual(len(buttons), 2)
        for b in buttons:
            self.assertTrue(topics[b.topic].text.strip())
            self.assertRegex(b.accessibleName(), "^Help: .")
            self.assertTrue(b.toolTip())

    def test_open_try_and_close(self):
        self.expert.click()
        w = explanation()
        self.assertFalse(w.isModal())
        self.assertIn("When it helps", w.view.toPlainText())
        before = w.picture.plot.grab().toImage()
        said = w.picture.plot.accessibleDescription()
        self.panel.spn_acc_offset.setValue(6)  # not saved
        self.assertNotEqual(w.picture.plot.grab().toImage(), before)
        self.assertNotEqual(w.picture.plot.accessibleDescription(), said)
        self.panel.chk_accel_en.setChecked(True)
        self.assertIn("With your values", w.picture.note.text())
        self.panel.chk_accel_en.setChecked(False)
        self.assertIn("is off", w.picture.note.text())
        self.expert.click()
        self.assertIsNone(explanation())
        self.app.processEvents()
        self.panel.spn_acc_offset.setValue(5)  # the closed window's curve must not matter
        self.expert.click()
        QTest.keyClick(explanation(), Qt.Key.Key_Escape)
        self.assertIsNone(explanation())

    def test_keyboard(self):
        for key in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            QTest.keyClick(self.expert, key)
            self.assertIsNotNone(explanation())
            explanation().close()
        self.assertTrue(self.expert.focusPolicy() & Qt.FocusPolicy.TabFocus)
        after = self.expert.nextInFocusChain()
        while not after.focusPolicy() & Qt.FocusPolicy.TabFocus:
            after = after.nextInFocusChain()
        self.assertTrue(self.panel.accel_box.isAncestorOf(after))

    def test_basic_mode(self):
        self.open("pointer", BASIC)
        b = next(b for b in self.win.findChildren(HelpButton) if b is not self.expert)
        self.assertTrue(b.isVisible())
        self.assertFalse(self.expert.isVisible())
        b.click()
        self.assertEqual(explanation().topic, ACCELERATION)

    def test_beside_the_title(self):
        box = self.panel.accel_box
        width = box.fontMetrics().horizontalAdvance(box.title())
        for w in (box.width(), box.width() + 60):
            box.resize(w, box.height())
            self.assertGreaterEqual(self.expert.x(), width)
            self.assertLess(self.expert.x(), width + 60)
            self.assertFalse(self.expert.geometry().intersects(
                self.panel.chk_accel_en.geometry().translated(self.panel.chk_accel_en.parentWidget().mapTo(box, QPoint()))))

    def test_more_help(self):
        self.expert.click()
        explanation().btn_more.click()
        w = hw._window
        self.assertEqual((w.windowTitle(), w.list.currentItem().text()), ("Help", "Pointer acceleration"))
        self.assertIs(w.parentWidget(), self.win)  # stays when the small window closes

    def test_help_window_groups(self):
        w = hw.HelpWindow()
        self.addCleanup(w.deleteLater)
        heads = [w.list.item(i) for i, t in w._rows() if t is None]
        self.assertEqual([h.text() for h in heads], ["When something doesn't work", "What the settings are for"])
        self.assertFalse(heads[0].flags() & Qt.ItemFlag.ItemIsSelectable)
        w.search.setText("takeoff")
        self.assertEqual([h.isHidden() for h in heads], [True, False])
        self.assertEqual(w.list.currentItem().text(), "Pointer acceleration")
        w.show_topic("")
        self.assertIn("Pointer acceleration", w.view.toPlainText())
        self.assertNotIn("Overview", [t.title for t in w.topics[1:]])

    def test_a_missing_text(self):
        topic, self.expert.topic = self.expert.topic, "gone"
        self.expert.click()
        self.assertIn("missing", explanation().view.toPlainText())
        self.expert.topic = topic


if __name__ == "__main__":
    unittest.main()
