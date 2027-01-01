"""Kloopy tells the gesture guide when it wrote to a trackball, and the guide's commands end when one is gone."""

import os
import sys
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from tests_support import qt_app  # noqa: E402
from kloopy import guide_news, hid_device as hd  # noqa: E402
from kloopy.custom_channel import (  # noqa: E402
    PLOOPY_CUSTOM_CHANNEL as CH, RT_TARGET_LAYER, SAVE_OP_BOOTLOADER, SAVE_OP_COMMIT, VAL_GESTURES, VAL_RUNTIME, CustomChannelClient)
from kloopy.devices import MODEL_NANO2  # noqa: E402
from test_hud import spin, spin_until  # noqa: E402
import test_hud_09  # noqa: E402


class Echo:
    """Answers every command, as a trackball that takes it."""

    can_wake = False

    def drain(self):
        pass

    def write(self, payload):
        self.last = bytes(payload[1:])
        return len(payload)

    def read(self, _timeout, _wake=None):
        return self.last

    def close(self):
        pass


class NewsTests(unittest.TestCase):
    def setUp(self):
        self.app = qt_app()
        self.told = []
        self.news = guide_news.GuideNews(tell=lambda: self.told.append(threading.get_ident()))
        self.addCleanup(self.news.close)
        self.dev = hd.PloopyDevice("/dev/none", MODEL_NANO2)
        self.dev._t = Echo()

    def test_once_after_many_writes_from_any_thread(self):
        def save():
            for col in range(3):
                self.dev.set_keycode(0, col, 4)

        t = threading.Thread(target=save)
        t.start()
        t.join()
        self.dev.xfer(hd.CMD_MACRO_SET_BUFFER, 0, 0, 1, 0)
        self.assertEqual(self.told, [])  # not in the middle of saving
        self.assertTrue(spin_until(lambda: self.told, 3000))
        spin(guide_news.AFTER_MS + 100)
        self.assertEqual(self.told, [threading.get_ident()])

    def test_reading_and_live_switches_are_no_news(self):
        self.dev.get_keycode(0, 0)
        CustomChannelClient(self.dev.xfer).set_runtime(RT_TARGET_LAYER, 2)
        spin(guide_news.AFTER_MS + 100)
        self.assertEqual(self.told, [])

    def test_which_commands_store(self):
        for cmd, args, want in ((hd.CMD_CUSTOM_SET_VALUE, (CH, VAL_GESTURES), True), (hd.CMD_CUSTOM_SET_VALUE, (CH, VAL_RUNTIME), False),
                                (hd.CMD_CUSTOM_GET_VALUE, (CH, VAL_GESTURES), False), (hd.CMD_CUSTOM_SAVE, (CH, SAVE_OP_COMMIT), True),
                                (hd.CMD_CUSTOM_SAVE, (CH, SAVE_OP_BOOTLOADER), False), (hd.CMD_DYNAMIC_KEYMAP_RESET, (), True)):
            self.assertEqual(hd.is_write(cmd, args), want, (cmd, args))

    def test_quitting_right_after_saving_still_tells(self):
        self.dev.set_keycode(0, 0, 4)
        spin(20)
        self.news.close()
        self.assertEqual(len(self.told), 1)
        self.dev.set_keycode(0, 0, 5)  # nobody listens any more
        self.assertEqual(len(self.told), 1)


@unittest.skipIf(sys.platform == "win32", "waits on a pipe")
class CommandsEndTests(unittest.TestCase):
    """A command the reader thread never got to: the guide must not wait for its answer for ever."""

    make = test_hud_09.OneConnectionTests.make

    def test_unplugged(self):
        link, got = self.make(wakes=False), []
        self.ctl.run_on_link(link, lambda l: time.sleep(0.3) or (True, "late"), lambda *a: got.append((*a, threading.get_ident())))
        self.ctl._app_busy.add("k")
        self.ctl._drop("k", OSError("unplugged"))
        self.assertEqual(got, [(False, "the trackball is gone", self.main)])
        self.assertEqual((self.ctl._commands, self.ctl._app_busy), ({}, set()))
        spin(100)
        self.assertEqual(len(got), 1)

    def test_paused(self):
        link, got = self.make(wakes=False), []
        self.ctl._esc_busy = True
        self.ctl._app_busy.add("k")
        self.ctl.run_on_link(link, lambda l: (True, ""), lambda *a: got.append(a))
        self.ctl.stop(wait=True)
        spin(50)
        self.assertEqual((got, self.ctl._commands, self.ctl._app_busy, self.ctl._esc_busy), ([], {}, set(), False))

    def test_a_late_answer_never_fits_another_command(self):
        from kloopy.hud_link import LinkReader

        link = self.make(wakes=False)
        one, two = LinkReader(link), LinkReader(link)
        self.assertNotEqual(one.submit(lambda l: (True, "")), two.submit(lambda l: (True, "")))


if __name__ == "__main__":
    unittest.main()
