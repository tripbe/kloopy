"""Trackball Info: every connected trackball, only read, and nothing private in copied text."""

import os
import sys
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import safe_env  # noqa: E402,F401  before kloopy
import test_button_test as tb  # noqa: E402
from kloopy import custom_channel as cc, firmware_log, pages, trackball_info as ti, trackball_names  # noqa: E402
from kloopy.devices import ALL_MODELS, MODEL_ADEPT, MODEL_APLUS  # noqa: E402
from kloopy.hid_device import CMD_CUSTOM_GET_VALUE, HidDeviceError, MockPloopyDevice  # noqa: E402
from PyQt6.QtWidgets import QApplication, QProgressBar  # noqa: E402

ONLY_READS = {CMD_CUSTOM_GET_VALUE}


def value(parts, label):
    return next((r.value for s in parts for r in s.rows if r.label == label), None)


class ReadTests(unittest.TestCase):
    def test_every_model_and_firmware(self):
        for model in ALL_MODELS:
            for kloopy in (True, False):
                dev = MockPloopyDevice(model=model, simulate_custom_firmware=kloopy)
                got = ti.read(dev)
                parts = ti.sections(model, None, got)
                self.assertEqual(got.error, "")
                has = kloopy and model.supports_custom_fw
                self.assertEqual(got.firmware, ti.KLOOPY if has else ti.OTHER, model.model_id)
                self.assertEqual("experimental" in value(parts, "Support in Kloopy"), model.experimental)
                self.assertEqual(value(parts, "Features") is not None, has)
                self.assertEqual(value(parts, "Active layer") is not None, has)
                self.assertEqual(value(parts, "RAM and stacks"), None if has else ti.NOT_REPORTED)
                self.assertIn("LED fade" if has and model.has_leds else "", value(parts, "Features") or "")

    def test_it_only_asks(self):
        dev, sent = MockPloopyDevice(), []
        real = dev.xfer
        with mock.patch.object(dev, "xfer", lambda cmd, *a: sent.append((cmd, a[1])) or real(cmd, *a)):
            ti.read(dev)
        self.assertEqual({c for c, _v in sent}, ONLY_READS)
        self.assertNotIn(cc.VAL_EVENTS, {v for _c, v in sent})  # the gesture guide's

    def test_silence_is_not_other_firmware(self):
        dev = MockPloopyDevice()
        with mock.patch.object(dev, "xfer", side_effect=HidDeviceError("Timed out")):
            got = ti.read(dev)
        self.assertTrue(got.error)
        self.assertEqual(value(ti.sections(MODEL_APLUS, None, got), "Firmware"), "could not be read")

    def test_firmware_from_the_future(self):
        dev = MockPloopyDevice()
        real = dev.xfer

        def newer(cmd, *a):
            out = bytearray(real(cmd, *a))
            out[6] = 99
            return bytes(out)
        with mock.patch.object(dev, "xfer", newer):
            got = ti.read(dev)
        self.assertEqual(got.firmware, ti.TOO_NEW)

    def test_older_firmware(self):
        dev = MockPloopyDevice()
        dev.build_date = ""
        parts = ti.sections(MODEL_APLUS, None, ti.read(dev))
        self.assertEqual(value(parts, "Built on"), ti.NOT_REPORTED)
        self.assertNotIn("layer up / down", value(parts, "Features"))

    def test_macros(self):
        dev = MockPloopyDevice()
        dev.write_macro_buffer(b"abc\0\0de\0")
        used, size, slots, count = ti.macro_usage(dev)
        self.assertEqual((used, size, slots, count), (3 + 2 + 16, 3907, 2, 16))

    def test_running_for(self):
        self.assertEqual([ti.running_for(n) for n in (5000, 3_725_000, 90_000_000)],
                         ["less than a minute", "1 h 2 min", "1 d 1 h 0 min"])


class WindowTests(tb.ButtonTestCase):
    def info(self):
        self.assertTrue(self.win.show_page("memory"))
        self.app.processEvents()
        dlg = self.win.info_page
        self.assertTrue(dlg._timer.isActive())
        dlg._timer.setInterval(10 ** 6)  # the tests look when they want to
        self.wait(dlg)
        return dlg

    def wait(self, dlg):
        end = time.time() + 10
        while dlg._jobs and time.time() < end:
            self.app.processEvents()
            time.sleep(0.005)
        self.assertFalse(dlg._jobs)

    def plug(self, model=MODEL_ADEPT, **kw):
        self.other = self.balls["b"] = tb.Ball("b", model, **kw)
        self.other.connected = False
        self.list = [self.found("a"), self.found("b")]

    def test_one_through_the_open_connection(self):
        opened, dlg = self.main.opened, self.info()
        self.assertEqual(self.main.opened, opened)
        self.assertTrue(dlg.list.isHidden())
        self.assertEqual(value(dlg._parts, "Model"), MODEL_APLUS.name)
        self.assertEqual(value(dlg._parts, "Active layer"), "0")
        self.assertIn("of 16 macros", value(dlg._parts, "Macros"))
        self.win.show_page("buttons")  # nothing is read behind another page
        self.app.processEvents()
        self.assertFalse(dlg._timer.isActive())

    def test_basic_mode_and_refreshing(self):
        dlg = self.info()

        def bars():
            return [w.accessibleName() for w in dlg._values if isinstance(w, QProgressBar)]
        self.assertEqual(bars(), ["Macros", "Settings", "RAM, always in use", "Main stack, at most", "Interrupt stack, at most"])
        self.win.set_ui_mode(pages.BASIC)
        self.assertEqual(self.win.page, "memory")
        self.assertEqual(bars(), ["Macros", "Settings"])
        self.assertIn("Main stack", dlg.text())  # a report has it all
        widgets = list(dlg._values)
        self.main.active_layer = 2
        dlg._tick()
        self.assertEqual(value(dlg._parts, "Active layer"), "0")
        dlg.chk_auto.setChecked(True)
        dlg._tick()
        self.assertEqual(value(dlg._parts, "Active layer"), "2")
        self.main.active_layer = 3
        dlg.btn_read.click()
        self.assertIn("3", [w.text() for w in dlg._values if not isinstance(w, QProgressBar)])
        self.assertEqual(widgets, dlg._values)  # only the text changed

    def test_it_goes_along_with_the_window(self):
        self.plug(MODEL_APLUS)
        dlg = self.info()
        dlg.list.setCurrentIndex(1)
        dlg.look()
        self.assertEqual(dlg.list.currentIndex(), 1)  # one's own choice stays
        self.assertIs(self.win.device, self.main)
        self.win.device, self.win._serial = self.other, "E660SERIALb"
        self.other.connected = True
        dlg.list.setCurrentIndex(0)
        dlg.look()
        self.assertEqual(dlg.list.currentIndex(), 1)

    def test_two_of_a_model_one_with_stock_firmware(self):
        self.plug(MODEL_APLUS, simulate_custom_firmware=False)
        dlg = self.info()
        self.assertEqual((self.other.opened, self.other.connected, self.other.writes), (1, False, []))
        titles = [dlg.list.itemText(i) for i in range(2)]
        self.assertNotEqual(*titles)
        self.assertEqual(value(dlg._parts, "Firmware"), "Kloopy's")
        dlg.list.setCurrentIndex(1)
        self.assertIn("not Kloopy's", value(dlg._parts, "Firmware"))
        trackball_names.put("E660SERIALb", "Travel")
        dlg.look()
        self.assertEqual(dlg.list.itemText(1), "Travel (A+)")
        self.assertEqual(dlg.list.currentIndex(), 1)
        self.assertEqual(self.other.opened, 1)  # a new name is no reason to read it again

    def test_plugged_in_and_out_while_open(self):
        dlg = self.info()
        self.plug()
        dlg.look()
        self.wait(dlg)
        dlg.list.setCurrentIndex(1)
        self.assertEqual(value(dlg._parts, "Model"), MODEL_ADEPT.name)
        self.list = self.list[:1]
        dlg.look()
        self.assertEqual(value(dlg._parts, "Model"), MODEL_APLUS.name)
        self.list = []
        dlg.look()
        self.assertIn("No trackball", dlg.note.text())
        self.assertFalse(dlg.btn_copy.isEnabled())

    def test_the_windows_own_is_away(self):
        dlg = self.info()
        self.main.connected = False
        opened = self.main.opened
        dlg.refresh()
        self.assertIn("isn't connected", dlg.note.text())
        self.assertEqual(self.main.opened, opened)  # not opened behind the main window's back
        self.main.connected = True
        dlg.look()
        self.assertEqual((dlg.note.text(), value(dlg._parts, "Active layer")), ("", "0"))

    def test_one_does_not_answer(self):
        self.plug()
        self.other.gone = True
        dlg = self.info()
        self.assertEqual(value(dlg._parts, "Firmware"), "Kloopy's")
        dlg.list.setCurrentIndex(1)
        self.assertIn("didn't answer", dlg.note.text())
        self.assertEqual(value(dlg._parts, "Model"), MODEL_ADEPT.name)  # what is known without it
        self.other.gone = False
        dlg.btn_read.click()
        self.wait(dlg)
        self.assertEqual(dlg.note.text(), "")

    def test_a_slow_one_keeps_nobody_waiting(self):
        self.plug()
        go = threading.Event()
        self.addCleanup(go.set)
        real = self.other.connect
        self.other.connect = lambda: go.wait(10) and real()
        self.win.show_page("memory")
        dlg = self.win.info_page
        self.assertEqual(value(dlg._parts, "Active layer"), "0")
        dlg.list.setCurrentIndex(1)
        self.assertEqual(dlg.note.text(), "Reading…")
        job = next(iter(dlg._jobs.values()))
        self.win.show_page("buttons")  # leaving doesn't wait for it, and it lets go of the trackball
        go.set()
        job._thread.join(10)
        self.assertEqual((job.result, job.failed, self.other.connected), (None, "", False))

    def test_not_while_something_else_writes(self):
        self.plug()
        dlg = self.info()
        with mock.patch.object(dlg, "_paused", return_value=True):
            dlg.look()
            self.assertIn("Waiting", dlg.note.text())
            self.assertFalse(dlg.btn_read.isEnabled())
            self.assertEqual(self.other.opened, 1)
        dlg.look()
        self.wait(dlg)
        self.assertEqual(self.other.opened, 2)  # it may have other firmware now

    def test_copied_text_is_not_private(self):
        trackball_names.put("E660SERIALa", "Bureau")
        tel = cc.CustomChannelClient(self.main.xfer).probe_telemetry()
        firmware_log.record("aplus", "E660SERIALa", "/secret/mine.uf2", "0" * 64, firmware_log.FILE, tel)
        dlg = self.info()
        shown = "\n".join(r.value for s in dlg._parts for r in s.rows)
        short = self.found("a").short_serial
        for private in ("Bureau", "mine.uf2", short):
            self.assertIn(private, shown)
        self.assertNotIn("E660SERIALa", shown)
        dlg.btn_copy.click()
        text = QApplication.clipboard().text()
        for private in ("Bureau", "mine.uf2", short, "E660", "secret", "/dev", str(self.tmp)):
            self.assertNotIn(private, text)
        self.assertIn("Model: " + MODEL_APLUS.name, text)
        self.assertIn("a file of one's own", text)

    def test_quitting_ends_it(self):
        dlg = self.info()
        self.win.close()
        self.assertFalse(dlg._timer.isActive())


class OfflineTests(unittest.TestCase):
    def test_the_simulated_one(self):
        import tempfile
        from pathlib import Path
        from kloopy.main_window import MainWindow
        from kloopy.profiles import ProfileStore
        from tests_support import qt_app

        qt_app()
        with tempfile.TemporaryDirectory() as tmp:
            win = MainWindow(device=MockPloopyDevice(model=MODEL_ADEPT), store=ProfileStore(base_dir=Path(tmp)))
            dlg = win.info_page
            dlg.read_again()
            self.assertIn("offline preview", dlg.list.itemText(0))
            self.assertEqual([s.title for s in dlg._parts], ["Memory", "Trackball", "Firmware", "When it was read"])
            win.close()




if __name__ == "__main__":
    unittest.main()
