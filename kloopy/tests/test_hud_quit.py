"""Kloopy can ask the running gesture guide to quit (hud.quit_running_guide)."""

import os
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QCoreApplication
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import QApplication

from kloopy import hud, platform_support
from kloopy.single_window import local_server

ROOT = str(Path(__file__).resolve().parents[1])

# a guide in its own process: holds the name, quits when asked, then says "gone"
GUIDE = """
import sys
sys.path.insert(0, sys.argv[1])
from PyQt6.QtCore import QCoreApplication
from kloopy import hud
hud.instance_name = lambda: sys.argv[2]
app = QCoreApplication([])
server = hud._single_instance(app)
server.listener.quitRequested.connect(app.quit)
app.aboutToQuit.connect(server.close)
print("ready", flush=True)
app.exec()
print("gone", flush=True)
"""


class GuideQuitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        # never the user's own guide: a name of our own (short, for macOS's socket path limit)
        self.name = f"kq{os.getpid()}-{abs(hash(self._testMethodName)) % 1000}"
        patcher = mock.patch.object(hud, "instance_name", return_value=self.name)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.path = platform_support.socket_name(self.name)

    def spin(self, ms=300):
        end = time.monotonic() + ms / 1000
        while time.monotonic() < end:
            QCoreApplication.processEvents()
            time.sleep(0.01)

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
        self.spin()
        self.assertEqual(asked, [1])

    def test_message_in_pieces(self):
        _server, asked = self.listener()
        sock = self.client(b"qu", close=False)
        self.spin(100)
        sock.write(b"it\n")
        sock.flush()
        self.spin()
        self.assertEqual(asked, [1])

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
        _server, asked = self.listener()
        silent = self.client(close=False)
        self.spin(50)
        self.client(hud.QUIT_MESSAGE)
        self.spin()
        self.assertEqual(asked, [1])
        self.spin(hud.GUIDE_CLIENT_MS + 300)  # and it is dropped after a while
        self.assertNotEqual(silent.state(), QLocalSocket.LocalSocketState.ConnectedState)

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
        proc = subprocess.Popen([sys.executable, "-c", GUIDE, ROOT, self.name],
                                stdout=subprocess.PIPE, text=True,
                                env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})
        self.addCleanup(proc.stdout.close)
        self.addCleanup(lambda: proc.poll() is None and proc.kill())
        self.assertEqual(proc.stdout.readline().strip(), "ready")
        self.assertTrue(hud.quit_running_guide(3000))
        self.assertEqual(proc.stdout.readline().strip(), "gone")
        self.assertEqual(proc.wait(5), 0)


if __name__ == "__main__":
    unittest.main()
