"""Scrolling over a field must not change it (the Adept's Takeoff, 2026-12-27)."""

import inspect
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from tests_support import qt_app  # noqa: E402
from PyQt6.QtCore import QPoint, QPointF, Qt
from PyQt6.QtGui import QWheelEvent
from PyQt6.QtWidgets import (QAbstractSlider, QAbstractSpinBox, QApplication, QComboBox, QScrollBar, QSpinBox, QWidget)

from kloopy import app as kloopy_app
from kloopy import wheel_guard
from kloopy.devices import MODELS_BY_ID
from kloopy.hid_device import MockPloopyDevice
from kloopy.main_window import MainWindow
from kloopy.profiles import ProfileStore


def wheel_event(widget, steps=-1):
    at = QPointF(widget.rect().center())
    return QWheelEvent(at, QPointF(widget.mapToGlobal(at.toPoint())), QPoint(), QPoint(0, 120 * steps),
                       Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)


def wheel(widget, steps=-1):
    QApplication.sendEvent(widget, wheel_event(widget, steps))


def value(w):
    return w.currentIndex() if isinstance(w, QComboBox) else w.text() if isinstance(w, QAbstractSpinBox) else w.value()


class WheelGuardTests(unittest.TestCase):
    def setUp(self):
        self.app = qt_app()
        wheel_guard.install(self.app)
        self.addCleanup(self.remove)

    def remove(self):
        for g in self.app.findChildren(wheel_guard.WheelGuard):
            self.app.removeEventFilter(g)
            g.setParent(None)

    def changed(self, win, kinds=(QAbstractSpinBox, QComboBox, QAbstractSlider)):
        fields = [w for kind in kinds for w in win.findChildren(kind)
                  if not isinstance(w, QScrollBar) and w.isEnabled()]
        out = []
        for w in fields:
            before = value(w)
            wheel(w, -1)
            wheel(w, 1) if value(w) == before else None
            if value(w) != before:
                out.append(w)
        return len(fields), len(out)

    def window(self, model):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        win = MainWindow(device=MockPloopyDevice(model=MODELS_BY_ID[model]), store=ProfileStore(base_dir=Path(tmp.name)))
        self.addCleanup(win.deleteLater)
        return win

    def test_no_field_in_the_window_changes(self):
        for model in ("adept", "aplus", "nano2"):
            with self.subTest(model):
                count, changed = self.changed(self.window(model))
                self.assertGreater(count, 30)
                self.assertEqual(changed, 0)

    def test_without_it_they_do(self):
        self.remove()
        self.assertGreater(self.changed(self.window("adept"), (QAbstractSpinBox,))[1], 10)  # or the test above proves nothing

    def test_the_event_is_left_for_the_page(self):
        """Ignored, so that Qt offers a real one to the parent (sent ones it doesn't; tried with real
        ones under Xvfb: the page scrolls, with and without the focus). Scroll bars keep theirs."""
        guard, event = wheel_guard.WheelGuard(), wheel_event(QSpinBox())
        event.accept()
        self.assertTrue(guard.eventFilter(QSpinBox(), event))
        self.assertFalse(event.isAccepted())
        for other in (QScrollBar(), QWidget()):
            self.assertFalse(guard.eventFilter(other, event))

    def test_every_window_of_the_app_has_it(self):
        source = inspect.getsource(kloopy_app)
        self.assertEqual(source.count("QApplication(["), source.count("wheel_guard.install(app)"))

    def test_the_guides_process_has_it_too(self):
        """On Windows and macOS its tray opens the settings window in that process."""
        from kloopy import hud
        source = inspect.getsource(hud.build_hud)
        self.assertEqual((source.count("QApplication(["), source.count("wheel_guard.install(app)")), (1, 1))
        self.assertIn("aboutToQuit.connect(lambda: wheel_guard.remove(app))", source)


if __name__ == "__main__":
    unittest.main()
