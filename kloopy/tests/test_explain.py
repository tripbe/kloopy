"""The "?" beside a setting: its small window, the curve and the Help window's topics about settings."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from tests_support import qt_app  # noqa: E402
from PyQt6.QtCore import QPoint, Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QAbstractButton, QLabel, QWidget  # noqa: E402

from kloopy import help_window as hw  # noqa: E402
from kloopy.devices import MODEL_APLUS  # noqa: E402
from kloopy.explain import HelpButton, acceleration_factor, explanation  # noqa: E402
from kloopy.help_window import ACCELERATION  # noqa: E402
from kloopy.explain_pictures import (  # noqa: E402
    AccelerationPicture, BlindPicture, DragScrollPicture, GesturePicture, LongFlickPicture, MazePicture, Movie, SniperPicture,
    SpeedPicture)  # noqa: E402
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
        self.app = qt_app()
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
        self.assertEqual({b.topic for b in buttons}, set(topics) - {""})  # and no topic without a "?"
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
        shown = [b for b in self.win.findChildren(HelpButton) if b.isVisible()]
        self.assertEqual([b.topic for b in shown], ["sniper", ACCELERATION, "drag-scroll"])
        b = shown[1]
        self.assertFalse(self.expert.isVisible())
        b.click()
        self.assertEqual(explanation().topic, ACCELERATION)

    def test_where_they_are(self):
        want = {"buttons": ["layers"], "gestures": ["gestures"], "taphold": ["layers", "tap-hold"],
                "leds": ["layers", "led-ring"],
                "pointer": sorted(["sniper", "drag-scroll", "drag-scroll", ACCELERATION, "wheel-turning",
                                   "wheel-resolution", "drag-action", "task-switcher"])}
        for page, topics in want.items():
            self.open(page, EXPERT)
            shown = [b for b in self.win.findChildren(HelpButton) if b.isVisible()]
            self.assertEqual(sorted(b.topic for b in shown), topics, page)
            for b in shown:
                b.click()
                self.assertEqual(explanation().topic, b.topic)
                self.assertGreater(len(explanation().view.toPlainText()), 200)
                self.assertFalse(explanation().grab().isNull())
                if explanation().picture is None:
                    self.app.processEvents()
                    most = min(670, self.win.screen().availableGeometry().height() - 40)
                    if explanation().height() < most:  # the highest it gets; then it scrolls
                        self.assertEqual(explanation().view.verticalScrollBar().maximum(), 0, b.topic)

    def test_names_in_bold_are_on_screen_and_in_its_order(self):
        self.open("pointer", EXPERT)
        self.panel.btn_wheel_adv.setChecked(True)
        text = {t.id: t.text for t in hw.load_topics(hw.SETTINGS_FILE)}
        for topic, names in (
            ("drag-scroll", ("Scroll divisor", "Invert", "Vertical only", "Straightening", "End drag scroll")),
            (ACCELERATION, ("Takeoff", "Growth rate", "Offset", "Minimum factor")),
            ("drag-action", ("Roll up", "Step size")),
            ("task-switcher", ("Modifier", "Hold after release")),
            ("gestures", ("Gestures on", "Four directions only", "Blink the LED ring", "Flick distance",
                          "“Gestures on / off” ends after")),
            ("led-ring", ("Brightness", "Own colour while", "Blink to confirm a change",
                          "Soft colour changes and blinks", "Pulse", "Off when unused")),
        ):
            self.open({"gestures": "gestures", "led-ring": "leds"}.get(topic, "pointer"), EXPERT)
            places = []
            for name in names:
                self.assertIn(f"- **{name.replace('“', chr(34)).replace('”', chr(34))}", text[topic])
                box = [w for w in self.win.findChildren((QLabel, QAbstractButton))
                       if w.text().startswith(name) and w.isVisible()]
                self.assertTrue(box, name)
                places.append((text[topic].index(f"- **{name.replace('“', chr(34)).replace('”', chr(34))}"),
                               min(w.mapTo(self.win, QPoint()).y() for w in box)))
            self.assertEqual(places, sorted(places), topic)

    def test_the_buttons_do_not_widen_the_columns(self):
        """Else the page falls back to one column sooner. Two columns, each at most a "?" wider."""
        self.open("pointer", EXPERT)
        columns, buttons = self.win.pointer_columns, self.win.pointer_columns.findChildren(HelpButton)

        def needed():
            for box in columns.findChildren(QWidget):
                if box.layout() is not None:
                    box.layout().activate()
            return columns._width_for(2)

        with_them = needed()
        for b in buttons:
            b.hide()
        self.assertLessEqual(with_them - needed(), 2 * (buttons[0].width() + 6))

    def test_moving_pictures(self):
        for picture in (DragScrollPicture, GesturePicture, SniperPicture, AccelerationPicture, LongFlickPicture,
                        BlindPicture, SpeedPicture, MazePicture):
            m = Movie(picture())
            self.addCleanup(m.deleteLater)
            still = m.picture.t
            m.show()
            self.assertTrue(m.playing)
            QTest.qWait(150)
            self.assertNotEqual(m.picture.t, still)
            m.hide()
            self.assertFalse(m.playing)
            m.show()  # only once by itself
            self.assertFalse(m.playing)
            self.assertEqual((m.picture.t, m.btn_play.text()), (still, "Play Again"))
            m.picture.SECONDS = 0.1
            m.btn_play.click()
            self.assertTrue(m.playing)
            QTest.qWait(250)
            self.assertFalse(m.playing)  # ends by itself
            for i in range(50):
                m.show_at(i / 50)
                self.assertTrue(m.caption.text())
                m.picture.grab()

    def test_animations_switched_off(self):
        with mock.patch.object(Movie, "animations_off", return_value=True):
            m = Movie(GesturePicture())
            self.addCleanup(m.deleteLater)
            m.show()
            self.assertFalse(m.playing)
            self.assertEqual(m.btn_play.text(), "Play")  # animations off
            m.btn_play.click()  # on request it still plays
            self.assertTrue(m.playing)
            m.hide()

    def test_the_drawings_say_what_happens(self):
        p = DragScrollPicture()
        p.t = 0.2
        moved, page = p.pointer, p.scrolled
        self.assertEqual((p.held, page), (False, 0))
        p.t = 0.6
        self.assertTrue(p.held and p.scrolled > 50)
        p.t = 0.3
        self.assertEqual(p.pointer, moved.__class__(277, 97))
        g = GesturePicture()
        self.assertEqual(g.lit, 0)
        g.t = 0.7
        self.assertEqual(g.lit, 3)
        g.t = 0.95
        self.assertEqual((g.held, g.lit), (False, None))

    def test_closing_the_window_stops_the_timer(self):
        self.open("pointer", EXPERT)
        next(b for b in self.win.findChildren(HelpButton) if b.topic == "drag-scroll" and b.isVisible()).click()
        m = explanation().picture
        self.assertTrue(m.playing)
        explanation().close()
        self.assertFalse(m.playing)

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
