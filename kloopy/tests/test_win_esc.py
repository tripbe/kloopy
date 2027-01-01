"""Esc closes the ring held open, on Windows: taken only while it is needed."""

import ctypes
import os
import sys
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from tests_support import qt_app  # noqa: E402

from kloopy import win_esc as we  # noqa: E402


class FakeKeys:
    def __init__(self, free=True):
        self.free, self.calls = free, []

    def take(self):
        self.calls.append("take")
        return self.free

    def give_back(self):
        self.calls.append("give back")


class Base(unittest.TestCase):
    def key(self, keys):
        self.app = qt_app()
        k = we.WinEscKey(keys)
        self.addCleanup(k.stop)
        self.pressed = []
        k.pressed.connect(lambda: self.pressed.append(k.held))
        return k


class EscTests(Base):
    def test_only_between_grab_and_release(self):
        keys = FakeKeys()
        k = self.key(keys)
        self.assertEqual((k.ok, k.held, keys.calls), (True, False, []))
        k.grab()
        k.grab()
        self.assertTrue(k.held)
        k.release()
        k.release()
        self.assertEqual((k.held, keys.calls), (False, ["take", "give back"]))

    def test_pressed_comes_through_the_event_loop(self):
        k = self.key(FakeKeys())
        k.pressed.connect(k.release)
        k.grab()
        k._told()
        self.assertEqual(self.pressed, [])  # not from inside Qt's filter
        self.app.processEvents()
        self.assertEqual((self.pressed, k.held), ([True], False))
        k._told()  # one that was still on its way
        self.app.processEvents()
        self.assertEqual(len(self.pressed), 1)

    def test_nothing_after_release(self):
        k = self.key(FakeKeys())
        k.grab()
        k._told()
        k.release()
        self.app.processEvents()
        self.assertEqual(self.pressed, [])

    def test_another_program_has_it(self):
        keys = FakeKeys(free=False)
        k = self.key(keys)
        k.grab()
        self.assertFalse(k.held)  # the ring doesn't offer Esc then
        k.release()
        self.assertEqual(keys.calls, ["take"])

    def test_stop_gives_it_back(self):
        keys = FakeKeys()
        k = self.key(keys)
        k.grab()
        k.stop()
        k.stop()
        k.grab()
        self.assertEqual((k.held, k.ok, keys.calls), (False, False, ["take", "give back"]))


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class RealTests(Base):
    """Windows' own calls. No key is pressed: the message for it is put into this thread's queue."""

    def test_the_message_arrives(self):
        user = ctypes.WinDLL("user32")
        k = self.key(None)
        k.grab()
        if not k.held:
            self.skipTest("another program has Esc")
        other = we.WindowsKeys()
        self.assertFalse(other.take())  # it is really taken
        user.PostThreadMessageW(ctypes.WinDLL("kernel32").GetCurrentThreadId(), we.WM_HOTKEY, we.HOTKEY_ID, 0)
        end = time.monotonic() + 3
        while not self.pressed and time.monotonic() < end:
            self.app.processEvents()
        self.assertEqual(self.pressed, [True])
        k.release()
        self.assertTrue(other.take())  # and free again
        other.give_back()


if __name__ == "__main__":
    unittest.main()
