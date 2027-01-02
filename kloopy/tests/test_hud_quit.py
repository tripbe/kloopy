"""Kloopy can ask the running gesture guide to quit (hud.quit_running_guide)."""

import os
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from tests_support import own_name, qt_app, spin_until  # noqa: E402
from PyQt6.QtCore import QCoreApplication
from PyQt6.QtNetwork import QLocalServer, QLocalSocket

from kloopy import hud, platform_support
from kloopy.single_window import local_server

ROOT = str(Path(__file__).resolve().parents[1])

# a guide in its own process: holds the name, quits when asked, then says "gone"
GUIDE = """
import sys
sys.path.insert(0, sys.argv[1])
from PyQt6.QtCore import QCoreApplication, QTimer
from kloopy import hud
hud.instance_name = lambda: sys.argv[2]
app = QCoreApplication([])
server = hud._single_instance(app)
server.listener.quitRequested.connect(lambda: QTimer.singleShot(int(sys.argv[3]), app.quit))
app.aboutToQuit.connect(server.close)
print("ready" if server.isListening() else server.errorString(), flush=True)
app.exec()
print("gone", flush=True)
"""


class GuideQuitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = qt_app()

    def setUp(self):
        # never the user's own guide: a name of our own (short, for macOS's socket path limit)
        self.name = own_name("kq")
        patcher = mock.patch.object(hud, "instance_name", return_value=self.name)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.path = platform_support.socket_name(self.name)

    def spin(self, ms=300):
        end = time.monotonic() + ms / 1000
        while time.monotonic() < end:
            QCoreApplication.processEvents()
            time.sleep(0.01)

    def asked_once(self, asked):
        self.assertTrue(spin_until(lambda: asked))
        self.spin(50)
        self.assertEqual(asked, [1])

    def listener(self):
        server = hud._single_instance(self.app)
        self.addCleanup(server.close)
        asked = []
        server.listener.quitRequested.connect(lambda: asked.append(1))
        return server, asked

    def client(self, data=b"", close=True):
        sock = QLocalSocket()
        sock.connectToServer(self.path)
        self.assertTrue(sock.waitForConnected(500))
        if data:
            sock.write(data)
            sock.flush()
        if close:
            sock.disconnectFromServer()
        self.addCleanup(sock.abort)
        return sock

    def test_quit_message_asks_to_quit(self):
        _server, asked = self.listener()
        self.client(hud.QUIT_MESSAGE)
        self.asked_once(asked)

    def test_message_in_pieces(self):
        _server, asked = self.listener()
        sock = self.client(b"qu", close=False)
        self.spin(100)
        sock.write(b"it\n")
        sock.flush()
        self.asked_once(asked)

    def test_connecting_without_a_message_does_nothing(self):
        # what guide_running() and a second guide starting do
        _server, asked = self.listener()
        for _ in range(3):
            self.client()
        self.spin()
        self.assertEqual(asked, [])

    def test_second_guide_does_not_quit_the_first(self):
        server, asked = self.listener()
        self.assertIsNone(hud._single_instance(self.app))
        self.spin()
        self.assertEqual(asked, [])
        self.assertTrue(server.isListening())

    def test_unknown_or_overlong_text_is_ignored(self):
        _server, asked = self.listener()
        for data in (b"stop\n", b"QUIT\n", b"quit", b"quit\nquit\n", b"quitx", b"x" * 100000, b"\xff\x00"):
            self.client(data)
        self.spin(500)
        self.assertEqual(asked, [])

    def test_a_silent_client_blocks_nothing(self):
        limit = mock.patch.object(hud, "GUIDE_CLIENT_MS", 500)
        limit.start()
        self.addCleanup(limit.stop)
        _server, asked = self.listener()
        silent = self.client(close=False)
        self.spin(50)
        self.client(hud.QUIT_MESSAGE)
        self.asked_once(asked)
        # and it is dropped after a while
        self.assertTrue(spin_until(lambda: silent.state() != QLocalSocket.LocalSocketState.ConnectedState,
                                   hud.GUIDE_CLIENT_MS + 5000))

    def test_too_many_clients_are_dropped(self):
        _server, asked = self.listener()
        socks = [self.client(close=False) for _ in range(hud.MAX_GUIDE_CLIENTS + 4)]

        def held():
            return [s for s in socks if s.state() == QLocalSocket.LocalSocketState.ConnectedState]

        # until the guide has taken them all and dropped the extra ones (slow under load)
        end = time.monotonic() + 5
        while len(held()) > hud.MAX_GUIDE_CLIENTS and time.monotonic() < end:
            self.spin(50)
        self.spin(100)  # nothing more is dropped after that
        self.assertEqual(len(held()), hud.MAX_GUIDE_CLIENTS)
        for s in socks:
            s.abort()
        self.spin(200)
        self.client(hud.QUIT_MESSAGE)  # once they are gone, Kloopy gets through again
        end = time.monotonic() + 5
        while not asked and time.monotonic() < end:
            self.spin(50)
        self.assertEqual(asked, [1])

    def test_no_guide_is_true(self):
        self.assertTrue(hud.quit_running_guide(300))

    def test_old_guide_gives_false_in_time(self):
        # a guide from 0.5.0 holds the name but doesn't answer
        QLocalServer.removeServer(self.path)
        old = local_server()
        self.assertTrue(old.listen(self.path))
        self.addCleanup(old.close)
        t = time.monotonic()
        self.assertFalse(hud.quit_running_guide(600))
        self.assertLess(time.monotonic() - t, 1.5)
        self.assertTrue(old.isListening())

    def test_running_guide_quits(self):
        self.guide(0)
        self.assertTrue(hud.quit_running_guide(3000))
        self.gone()

    def test_a_guide_that_takes_long_to_end(self):
        self.guide(1500)
        self.assertTrue(hud.quit_running_guide(1000))  # taken in time; ending may take longer
        self.gone()

    def test_a_guide_that_took_the_request_but_stays(self):
        self.guide(60_000)
        with self.assertLogs("kloopy.hud", "INFO") as log:
            self.assertFalse(hud.quit_running_guide(1000, 300))
        self.assertIn("still there", log.output[-1])

    def test_connecting_is_tried_again(self):
        self.guide(0)
        real, tries = QLocalSocket.waitForConnected, []

        def flaky(sock, ms):
            tries.append(ms)
            return len(tries) > 2 and real(sock, ms)

        with mock.patch.object(hud, "guide_name_taken", side_effect=[True, True, True, False]), \
                mock.patch.object(QLocalSocket, "waitForConnected", flaky):
            self.assertTrue(hud.quit_running_guide(3000))
        self.gone()

    def test_never_getting_through_is_logged(self):
        with mock.patch.object(hud, "guide_name_taken", return_value=True), \
                self.assertLogs("kloopy.hud", "INFO") as log:
            self.assertFalse(hud.quit_running_guide(300))
        self.assertIn("can't be asked", log.output[-1])

    def gone(self):
        try:
            self.assertEqual(self.proc.wait(20), 0)
        except subprocess.TimeoutExpired:
            self.fail("the guide didn't end")
        self.assertEqual(self.proc.stdout.readline().strip(), "gone")

    def guide(self, ms_to_end):
        self.proc = proc = subprocess.Popen([sys.executable, "-c", GUIDE, ROOT, self.name, str(ms_to_end)],
                                stdout=subprocess.PIPE, text=True,
                                env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})
        self.addCleanup(proc.stdout.close)
        self.addCleanup(proc.wait, 5)
        self.addCleanup(lambda: proc.poll() is None and proc.kill())  # before the wait
        self.assertEqual(proc.stdout.readline().strip(), "ready")


class RealGuideGuardTests(unittest.TestCase):
    """No test may reach the user's own guide: under unittest the name is the run's own."""

    def test_own_name_in_tests(self):
        if not hud._running_unittest():
            self.skipTest("only under python -m unittest")
        name = hud.instance_name()  # not patched here
        self.assertNotEqual(name, hud._real_instance_name())
        self.assertIn(str(os.getpid()), name)

    def test_real_name_outside_tests(self):
        with mock.patch.object(hud, "_running_unittest", return_value=False):
            self.assertEqual(hud.instance_name(), hud._real_instance_name())
            self.assertTrue(hud.instance_name().startswith("kloopy-hud-"))


class WindowsPipeTests(unittest.TestCase):
    """On Windows the guide is found from the pipe listing, without connecting."""

    def test_listing_decides_without_connecting(self):
        name = "kloopy-hud-test"
        with mock.patch.object(platform_support, "IS_WINDOWS", True), \
             mock.patch.object(platform_support, "socket_name", lambda n: n), \
             mock.patch.object(hud, "instance_name", lambda: name), \
             mock.patch.object(QLocalSocket, "connectToServer", side_effect=AssertionError("connected")):
            with mock.patch("os.listdir", return_value=["other", "Kloopy-HUD-Test"]) as ls:
                self.assertTrue(hud.guide_name_taken())  # an old guide that never answers counts
                self.assertEqual(ls.call_args[0][0], "\\\\.\\pipe\\")
            with mock.patch("os.listdir", return_value=["other"]):
                self.assertFalse(hud.guide_name_taken())
                self.assertTrue(hud.quit_running_guide(300))  # none runs: no connection either

    def test_listing_unreadable_falls_back(self):
        with mock.patch.object(platform_support, "IS_WINDOWS", True), \
             mock.patch("os.listdir", side_effect=OSError):
            self.assertIsNone(platform_support.windows_pipe_exists("x"))
        with mock.patch.object(platform_support, "IS_WINDOWS", False):
            self.assertIsNone(platform_support.windows_pipe_exists("x"))  # not Windows


if __name__ == "__main__":
    unittest.main()
