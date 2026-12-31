"""The speed test: only asks, tells rest from rolling, keeps results without a serial number."""

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import safe_env  # noqa: E402,F401  before kloopy
import test_button_test as tb  # noqa: E402
from kloopy import speed_test as st, speed_window as sw  # noqa: E402
from kloopy.hid_device import CMD_CUSTOM_GET_VALUE, CMD_GET_PROTOCOL_VERSION, MockPloopyDevice  # noqa: E402
from PyQt6 import sip  # noqa: E402
from PyQt6.QtCore import QPoint  # noqa: E402


def result(firmware="A", rest=1.0, roll=2.0, slow=3.0, model="aplus"):
    return {"model": model, "firmware": firmware, "rest": [rest, 2.0, 2.0], "roll": [roll, slow, 5.0]}


class LogicTests(unittest.TestCase):
    def test_numbers(self):
        self.assertIsNone(st.numbers([1.0] * (st.LEAST - 1)))
        self.assertEqual(st.numbers([1.0] * 980 + [4.0] * 19 + [9.0]), [1.0, 4.0, 9.0])

    def test_rolling_is_shortly_after_a_movement(self):
        self.assertEqual(st.rolling([(0.9, 1), (1.01, 2), (1.05, 3), (1.2, 4), (2.0, 5)], [1.0, 2.0]), [2, 3, 5])

    def test_words(self):
        self.assertIn("nothing that can be measured", st.verdict(result(roll=1.2)))
        self.assertIn("1.0 ms longer", st.verdict(result()))
        self.assertIn("late enough", st.verdict(result(slow=9.0)))
        self.assertIn("No clear difference", st.compare(result(), result("B", roll=2.3)))
        self.assertIn("1.0 ms slower than “B”", st.compare(result(roll=3.0), result("B")))
        self.assertIn("faster", st.compare(result(roll=1.0), result("B")))

    def test_kept(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            self.assertEqual(st.load(base), [])
            for i in range(st.KEPT + 3):
                st.add(result(str(i)), base)
            self.assertEqual((len(st.load(base)), st.load(base)[-1]["firmware"]), (st.KEPT, str(st.KEPT + 2)))
            (base / st.FILE_NAME).write_text('{"schema": "%s", "tests": [1, {"rest": [1]}]}' % st.SCHEMA)
            self.assertEqual(st.load(base), [])
            st.clear(base)

    def test_it_only_asks_and_ends(self):
        dev, sent = MockPloopyDevice(), set()
        real = dev.xfer
        with mock.patch.object(dev, "xfer", lambda cmd, *a: sent.add(cmd) or real(cmd, *a)):
            a = st.Asker(lambda: dev, None)
            end = time.monotonic() + 5
            while len(a.samples) < 5 and time.monotonic() < end:
                time.sleep(0.01)
            a.stop()
            while a.running and time.monotonic() < end:
                time.sleep(0.01)
        self.assertFalse(a.running)
        self.assertGreaterEqual(len(a.samples), 5)
        self.assertEqual(sent, {CMD_CUSTOM_GET_VALUE, CMD_GET_PROTOCOL_VERSION})
        self.assertIn("built", st.firmware_name("aplus", a.reading))
        self.assertIn("Ploopy's own", st.firmware_name("aplus", None))


class FakeAsker:
    def __init__(self, _open, _path):
        self.samples, self.failed, self.reading, self.stopped = [], None, None, False

    def stop(self):
        self.stopped = True


class WindowTests(tb.ButtonTestCase):
    def setUp(self):
        super().setUp()
        self.patch(mock.patch.object(st, "default_config_dir", lambda: self.tmp))
        self.patch(mock.patch.object(st, "Asker", FakeAsker))
        self.at = QPoint(0, 0)
        self.patch(mock.patch.object(sw.QCursor, "pos", lambda: QPoint(self.at)))
        self.win.show_page("memory")
        page = self.win.info_page
        page.look()
        page._speed_test()
        self.dlg = page.speed
        self.addCleanup(lambda: sip.isdeleted(self.dlg) or self.dlg.reject())  # a modal window would disturb later tests
        self.dlg._timer.setInterval(10 ** 6)  # the tests tick

    def run_for(self, seconds, roll, ms):
        for _ in range(int(seconds / 0.02)):
            self.now += 0.02
            self.at += QPoint(1 if roll else 0, 0)
            self.dlg.asker.samples += [(self.now, ms)] * 4
            self.dlg.tick()

    def test_a_whole_test(self):
        st.add(result("Old one", roll=5.0))
        self.dlg.btn_go.click()
        asker = self.dlg.asker
        self.run_for(2, True, 9.0)  # not at rest yet: starts again
        self.run_for(5.1, False, 1.0)
        self.assertEqual(self.dlg.part, sw.ROLL)
        self.run_for(3, False, 1.0)  # not rolling: doesn't count
        self.assertEqual(self.dlg.part, sw.ROLL)
        self.run_for(8.1, True, 2.0)
        self.assertEqual((self.dlg.part, asker.stopped), (sw.END, True))
        got = st.load()[-1]
        self.assertEqual((got["rest"][0], got["roll"][0], got["model"]), (1.0, 2.0, "aplus"))
        self.assertIn("3.0 ms faster than “Old one”", self.dlg.lbl_text.text())
        self.assertEqual((self.dlg.table.rowCount(), self.dlg.table.item(0, 3).text()), (2, "2.0 ms"))
        self.assertNotIn("E660", (self.tmp / st.FILE_NAME).read_text())

    def test_it_gives_up(self):
        self.dlg.btn_go.click()
        self.run_for(5.1, False, 1.0)
        self.run_for(sw.GIVE_UP_S + 1, False, 1.0)
        self.assertIn("Not enough movement", self.dlg.lbl_do.text())
        self.dlg.btn_go.click()
        self.dlg.asker.failed = "HidDeviceError"
        self.dlg.tick()
        self.assertIn("didn't answer", self.dlg.lbl_do.text())
        self.assertTrue(self.dlg.btn_go.isEnabled())
        self.assertEqual(st.load(), [])

    def test_closing_stops_it(self):
        self.dlg.btn_go.click()
        asker = self.dlg.asker
        self.dlg.reject()
        self.assertTrue(asker.stopped)


if __name__ == "__main__":
    unittest.main()
