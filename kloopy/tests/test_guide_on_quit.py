"""What happens to the gesture guide when Kloopy quits. The real guide is never asked or stopped."""

import os
import subprocess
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
from PyQt6.QtCore import QTimer  # noqa: E402
from PyQt6.QtGui import QCloseEvent  # noqa: E402
from PyQt6.QtWidgets import QApplication, QLabel, QMessageBox  # noqa: E402

from kloopy import guide_on_quit as gq, platform_support  # noqa: E402
from kloopy.devices import MODEL_APLUS  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402
from kloopy.main_window import MainWindow  # noqa: E402
from kloopy.profiles import ProfileStore  # noqa: E402
from kloopy.settings_page import SettingsPage  # noqa: E402

KEEP, STOP, CANCEL = "Keep it running", "Quit it too", "Cancel"


class GuideOnQuitTests(unittest.TestCase):
    def setUp(self):
        self.app = qt_app()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = ProfileStore(base_dir=Path(tmp.name))
        self.running = self.patch("kloopy.hud_settings_dialog.guide_running", return_value=True)
        self.stop = self.patch("kloopy.hud.quit_running_guide", return_value=True)
        self.login = self.patch("kloopy.platform_support.autostart_enabled", return_value=False)
        self.ending = self.patch("kloopy.platform_support.session_ending", return_value=False)
        self.patch("kloopy.platform_support.has_screen", return_value=True)
        self.told = self.patch("kloopy.guide_on_quit.QMessageBox.information")
        self.app_quit = self.patch("kloopy.main_window.QApplication.quit")
        self.new_window()

    def patch(self, name, **kw):
        p = mock.patch(name, **kw)
        self.addCleanup(p.stop)
        return p.start()

    def new_window(self):
        self.win = MainWindow(device=MockPloopyDevice(model=MODEL_APLUS), store=self.store)
        self.win._close_to_tray = False
        self.addCleanup(self.win.deleteLater)
        self.device_close = mock.Mock(wraps=self.win.device.close)
        self.win.device.close = self.device_close

    def leave(self, answer=None, remember=False, how="quit"):
        """Quit, answering the question; returns how often it was asked."""
        asked = []

        def reply():
            box = QApplication.activeModalWidget()
            if not isinstance(box, QMessageBox):
                return
            asked.append(box)
            self.device_close.assert_not_called()
            box.checkBox().setChecked(remember)
            if answer == "Esc":
                box.reject()
            else:
                next(b for b in box.buttons() if b.text().replace("&", "") == answer).click()

        timer = QTimer()
        timer.timeout.connect(reply)
        timer.start(10)
        if how == "quit":
            self.win._quit_app()
            self.left = self.app_quit.called
        else:
            event = QCloseEvent()
            self.win.closeEvent(event)
            self.left = event.isAccepted()
        timer.stop()
        return len(asked)

    def stored(self):
        return self.store.load_ui_state().get(gq.UI_KEY)

    def test_each_answer(self):
        for how in ("quit", "close"):
            for answer, left, stopped in ((CANCEL, False, 0), ("Esc", False, 0), (KEEP, True, 0), (STOP, True, 1)):
                with self.subTest(how=how, answer=answer):
                    self.new_window()
                    self.stop.reset_mock()
                    self.app_quit.reset_mock()
                    self.assertEqual(self.leave(answer, how=how), 1)
                    self.assertEqual((self.left, self.stop.call_count), (left, stopped))
                    self.assertEqual(self.device_close.called, left)
                    self.assertIsNone(self.stored())
        self.told.assert_not_called()

    def test_remembered_but_never_cancel(self):
        self.leave(CANCEL, remember=True)
        self.assertIsNone(self.stored())
        self.leave(STOP, remember=True)
        self.assertEqual(self.stored(), gq.QUIT)
        self.new_window()
        self.assertEqual(self.leave(), 0)
        self.assertEqual(self.stop.call_count, 2)

    def test_asked_once_when_qt_closes_the_window_again(self):
        self.assertEqual(self.leave(KEEP), 1)
        self.assertEqual(self.leave(how="close"), 0)

    def test_no_question(self):
        for name, setup in (("no guide", lambda: setattr(self.running, "return_value", False)),
                            ("logout, told by the system", lambda: setattr(self.ending, "return_value", True)),
                            ("logout, told by Qt", lambda: self.win._on_session_end()),
                            ("keeps running", lambda: self.win.set_guide_on_quit(gq.KEEP))):
            with self.subTest(name):
                self.new_window()
                self.running.return_value, self.ending.return_value = True, False
                setup()
                self.assertEqual(self.leave(), 0)
                self.assertTrue(self.left)
                self.stop.assert_not_called()

    def test_ask_also_asks_when_the_guide_starts_at_login(self):
        self.login.return_value = True
        self.assertEqual(self.leave(KEEP), 1)
        self.stop.assert_not_called()

    def test_quits_too_counts_with_start_at_login_but_not_at_logout(self):
        self.login.return_value = True
        self.win.set_guide_on_quit(gq.QUIT)
        self.assertEqual(self.leave(), 0)
        self.stop.assert_called_once()
        self.new_window()
        self.ending.return_value = True
        self.leave()
        self.stop.assert_called_once()

    def test_closing_to_the_tray_asks_nothing(self):
        self.win._close_to_tray = True
        self.win.tray_icon = mock.Mock()
        self.assertEqual(self.leave(how="close"), 0)
        self.assertFalse(self.left)
        self.assertNotIn("KDE", self.win.tray_icon.showMessage.call_args.args[1])
        self.win.tray_icon = None

    def test_unsaved_changes_come_first(self):
        with mock.patch.object(self.win, "_confirm_unsaved", return_value=False):
            self.assertEqual(self.leave(), 0)
        self.assertFalse(self.left)

    def test_a_guide_that_stays_is_mentioned(self):
        self.stop.return_value = False
        self.leave(STOP)
        self.assertTrue(self.left)
        self.assertIn("own icon", self.told.call_args.args[2])

    def test_setting(self):
        dlg = SettingsPage(self.win)
        self.addCleanup(dlg.deleteLater)
        self.assertEqual(dlg.cmb_guide.currentText(), "Ask")
        dlg.show()
        self.app.processEvents()
        for note in dlg.findChildren(QLabel):
            if note.wordWrap():  # nothing is cut off
                self.assertGreaterEqual(note.height(), note.heightForWidth(note.width()), note.text())
        dlg.cmb_guide.setCurrentIndex(2)
        dlg.cmb_guide.activated.emit(2)
        self.assertEqual((self.win.guide_on_quit, self.stored()), (gq.QUIT, gq.QUIT))
        self.store.update_ui_state(**{gq.UI_KEY: "whatever"})
        self.assertEqual(self.win.guide_on_quit, gq.ASK)


class ProcessEndsTests(unittest.TestCase):
    """With a real event loop: the window is hidden before the guide is stopped, and Kloopy still ends."""

    CODE = """
import sys, tempfile
from pathlib import Path
from unittest import mock
from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication
from kloopy import guide_on_quit as gq
from kloopy.devices import MODEL_APLUS
from kloopy.hid_device import MockPloopyDevice
from kloopy.main_window import MainWindow
from kloopy.profiles import ProfileStore
app = QApplication([])
store = ProfileStore(base_dir=Path(tempfile.mkdtemp()))
store.update_ui_state(guide_on_quit="quit")
win = MainWindow(device=MockPloopyDevice(model=MODEL_APLUS), store=store)
win._close_to_tray = False
win.show()
shown = []
def stop():
    shown.append(win.isVisible())
    return sys.argv[2] == "stopped"
def ok():
    box = QApplication.activeModalWidget()
    if box is not None:
        shown.append("told")
        box.accept()
t = QTimer(); t.timeout.connect(ok); t.start(20)
with mock.patch("kloopy.hud_settings_dialog.guide_running", return_value=True), \\
        mock.patch("kloopy.hud.quit_running_guide", stop), \\
        mock.patch("kloopy.platform_support.session_ending", return_value=False), \\
        mock.patch("kloopy.platform_support.has_screen", return_value=True):
    QTimer.singleShot(100, win.close if sys.argv[1] == "close" else win._quit_app)
    app.exec()
print(shown)
"""

    def test_it_ends(self):
        env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1]), "QT_QPA_PLATFORM": "offscreen"}
        runs = [(how, state, seen, subprocess.Popen([sys.executable, "-c", self.CODE, how, state], env=env, text=True,
                                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE))
                for how in ("close", "quit") for state, seen in (("stopped", "[False]"), ("stays", "[False, 'told']"))]
        for how, state, seen, p in runs:  # all at once
            self.addCleanup(p.kill)
            with self.subTest(how=how, state=state):
                out, err = p.communicate(timeout=60)
                self.assertEqual((out.strip(), p.returncode), (seen, 0), err[-800:])


class SessionEndingTests(unittest.TestCase):
    def ask(self, running, answer=False):
        bus = mock.MagicMock()
        bus.interface().isServiceRegistered = lambda name: mock.Mock(value=lambda: name in running)
        bus.call.return_value.arguments.return_value = [answer]
        with mock.patch.multiple(platform_support, IS_WINDOWS=False, IS_MACOS=False, desktop=lambda: "kde"), \
                mock.patch("PyQt6.QtDBus.QDBusConnection.sessionBus", return_value=bus):
            return platform_support.session_ending(), bus.call.called

    @unittest.skipUnless(sys.platform.startswith("linux"), "Plasma")
    def test_plasma(self):
        self.assertEqual(self.ask(()), (False, False))  # asking would start the service
        self.assertEqual(self.ask(("org.kde.Shutdown",)), (True, False))
        self.assertEqual(self.ask(("org.kde.ksmserver",)), (False, True))
        self.assertEqual(self.ask(("org.kde.ksmserver",), True), (True, True))


if __name__ == "__main__":
    unittest.main()
