"""The MIDI monitor window: what the trackball sends, by control and as a list. No real MIDI here: a fake device."""

from unittest import mock

import safe_env  # noqa: F401  before kloopy
import test_saving
from test_saving import Base
from tests_support import spin_until

from PyQt6.QtWidgets import QApplication

from kloopy import keycodes, midi_controls as mc, midi_monitor
from kloopy.hid_device import MockPloopyDevice
from kloopy.midi_input import FakeBackend, MidiListener, Unavailable
from kloopy.pages import EXPERT

NAME = "Ploopy A+ Trackball"


class MonitorBase(Base):
    KW = {"midi": True}
    CONTROLS = True

    def setUp(self):
        real = MockPloopyDevice
        patch = mock.patch.object(test_saving, "MockPloopyDevice", lambda **kw: real(**{**kw, **self.KW}))
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(keycodes.set_midi_labels, {})
        super().setUp()
        self.fake = FakeBackend(NAME)
        self.made = 0
        self.win.midi_listener = self.listener
        self.addCleanup(self.win._close_midi_monitor)
        self.win.set_ui_mode(EXPERT)
        self.win.show()
        self.win.show_page("midi")
        if self.CONTROLS and self.KW.get("midi"):
            self.panel.add_midi_set("reaper")  # Volume 1/7, Pan 1/10, Scrub 1/20, all Relative 1
        self.panel.btn_midi_monitor.click()
        self.mon = self.win.midi_monitor
        self.mon.tick()

    def listener(self):
        self.made += 1
        return MidiListener("ploopy", lambda: self.fake)

    def send(self, *messages):
        for m in messages:
            self.fake.send(bytes(m))
        self.mon.tick()

    def row(self, name):
        t = self.mon.table
        for r in range(t.rowCount()):
            if t.item(r, 0).text() == name:
                return [t.item(r, c).text() for c in range(1, t.columnCount())]
        self.fail(f"no row {name}: {[t.item(r, 0).text() for r in range(t.rowCount())]}")

    def text(self):
        return self.mon.list.toPlainText()


class WindowTests(MonitorBase):
    def test_it_is_a_window_of_its_own_and_the_menu_opens_the_same(self):
        self.assertTrue(self.mon.isVisible())
        self.assertFalse(self.mon.isModal())
        self.win.act_midi_monitor.trigger()
        self.assertIs(self.win.midi_monitor, self.mon)
        self.assertEqual(self.made, 1)
        self.assertIn(f"Listening to: {NAME}.", self.mon.lbl_state.text())

    def test_a_row_for_each_control_and_it_lights_up(self):
        self.assertEqual(self.row("Volume"), ["CC 7 · ch 1", "", "", ""])
        self.send((0xB0, 7, 1), (0xB0, 7, 1), (0xB0, 10, 127))
        self.assertEqual(self.row("Volume"), ["CC 7 · ch 1", "1", "▲ up", "2"])
        self.assertEqual(self.row("Pan"), ["CC 10 · ch 1", "127", "▼ down", "1"])
        self.assertEqual(sorted(self.mon.lit()), ["Pan", "Volume"])
        font = self.mon.table.item(0, 0).font()
        self.assertTrue(font.bold())  # not by colour alone
        with mock.patch.object(midi_monitor, "LIT_S", 0):
            self.send((0xB0, 20, 1))
        spin_until(lambda: (self.mon.tick(), not self.mon.lit())[1])
        self.assertFalse(self.mon.table.item(0, 0).font().bold())
        lines = self.text().splitlines()
        self.assertEqual(len(lines), 4)
        self.assertRegex(lines[0], r"^\d\d:\d\d:\d\d\.\d{3}  Volume  ▲ up  ·  CC 7 · ch 1 = 1$")
        self.assertIn("Pan  ▼ down", lines[2])

    def test_what_is_no_control_is_shown_too(self):
        self.send((0xB1, 40, 5), (0x93, 60, 100), (0x83, 60, 0))
        self.assertEqual(self.row("not one of the controls")[:2], ["CC 40 · ch 2", "5"])
        lines = self.text().splitlines()
        self.assertIn("–  ·  CC 40 · ch 2 = 5", lines[0])
        self.assertIn("Note 60 · ch 4 = 100", lines[1])
        self.assertIn("(released)", lines[2])

    def test_names_follow_the_page_at_once(self):
        self.send((0xB0, 7, 1))
        self.panel.show_midi_view(1)
        self.panel.show_midi_control(0)
        self.panel.midi_name.setText("Master")
        self.panel.midi_name.textEdited.emit("Master")
        self.mon.tick()
        self.assertEqual(self.row("Master")[3], "1")  # the count stays
        new = self.panel.add_midi_control(mc.NOTE)
        self.mon.tick()
        self.row(f"MIDI {new + 1}")
        self.send((0xB0, 7, 1))
        self.assertIn("Master  ▲ up", self.text().splitlines()[-1])

    def test_pause_stops_the_list_and_not_the_rows(self):
        self.send((0xB0, 7, 1))
        self.mon.btn_pause.click()
        self.assertEqual(self.mon.btn_pause.text(), "Go on")
        self.send((0xB0, 7, 1))
        self.assertEqual(len(self.text().splitlines()), 1)
        self.assertEqual(self.row("Volume")[3], "2")
        self.mon.btn_pause.click()
        self.send((0xB0, 7, 1))
        self.assertEqual(len(self.text().splitlines()), 2)

    def test_clear_and_copy(self):
        self.send((0xB0, 7, 1), (0xB1, 40, 5))
        self.mon.btn_copy.click()
        self.assertEqual(QApplication.clipboard().text(), self.text())
        self.mon.btn_clear.click()
        self.assertEqual(self.text(), "")
        self.assertEqual(self.row("Volume"), ["CC 7 · ch 1", "", "", ""])
        self.assertEqual(self.mon.table.rowCount(), 3)  # the stranger's row went

    def test_a_fast_ball_keeps_the_last_lines_only(self):
        for _ in range(3):
            self.send(*[(0xB0, 7, 1)] * 900)
        self.assertEqual(self.mon.list.blockCount(), midi_monitor.LINES)
        self.assertEqual(self.row("Volume")[3], "2700")

    def test_nothing_of_it_in_the_log(self):
        self.panel.show_midi_view(1)
        self.panel.show_midi_control(0)
        self.panel.midi_name.setText("Zither")
        self.panel.midi_name.textEdited.emit("Zither")
        self.send((0xB0, 7, 1), (0xB1, 40, 5))
        log = self.win.log_pane.view.toPlainText()
        for word in ("Zither", "CC 7", "CC 40"):
            self.assertNotIn(word, log)

    def test_closing_lets_go_of_the_input_and_opening_takes_it_again(self):
        self.mon.close()
        self.assertTrue(self.fake.closed)
        self.assertIsNone(self.mon.listener)
        self.fake.closed = False
        self.win.act_midi_monitor.trigger()
        self.assertEqual(self.made, 2)
        self.send((0xB0, 7, 1))
        self.assertEqual(len(self.text().splitlines()), 1)
        with mock.patch.object(self.win, "_may_quit", return_value=True):  # the set isn't saved: no question here
            self.win.close()
        self.assertTrue(self.fake.closed)

    def test_keep_on_top_shows_the_window_again(self):
        if not self.mon.can_keep_on_top():
            self.assertTrue(self.mon.chk_top.isHidden())
            self.assertFalse(self.mon.lbl_top.isHidden())
            return
        self.assertTrue(self.mon.lbl_top.isHidden())
        self.mon.chk_top.setChecked(True)
        self.assertTrue(self.mon.isVisible())
        self.mon.tick()
        self.assertIsNotNone(self.mon.listener)  # the flag's hide didn't let go
        self.assertEqual(self.made, 1)

    def test_no_switch_on_wayland(self):
        with mock.patch.object(midi_monitor.QGuiApplication, "platformName", return_value="wayland"):
            self.assertFalse(midi_monitor.MidiMonitorWindow.can_keep_on_top())


class WhyTests(MonitorBase):
    def test_busy_on_windows(self):
        self.fake.busy.add(NAME)
        self.mon.listener._looked = 0
        self.mon.tick()
        self.assertIn("Another program is using the trackball's MIDI input", self.mon.lbl_state.text())

    def test_unplugged_and_back(self):
        self.fake.names = []
        self.mon.listener._looked = 0
        self.mon.tick()
        self.assertIn("Waiting for one", self.mon.lbl_state.text())
        self.fake.names = [NAME]
        self.mon.listener._looked = 0
        self.mon.tick()
        self.assertIn("Listening to", self.mon.lbl_state.text())

    def test_no_trackball(self):
        self.fake.names = []
        self.win._no_trackball = True
        self.mon.listener._looked = 0
        self.mon.tick()
        self.assertEqual(self.mon.lbl_state.text(), "No trackball is connected.")
        self.win._no_trackball = False

    def test_midi_of_this_computer_cant_be_used(self):
        def broken():
            raise Unavailable("This computer has no MIDI system to listen to.")
        self.mon.close()
        self.win.midi_listener = lambda: MidiListener("ploopy", broken)
        self.win.act_midi_monitor.trigger()
        self.mon.tick()
        self.assertEqual(self.mon.lbl_state.text(), "This computer has no MIDI system to listen to.")


class NoMidiFirmwareTests(MonitorBase):
    KW = {"midi": False}

    def test_it_says_so_and_the_menu_still_opens_it(self):
        self.assertIn("firmware has no MIDI controls", self.mon.lbl_state.text())
        self.assertEqual(self.mon.table.rowCount(), 0)


class PreviewTests(MonitorBase):
    """Without a trackball nothing can arrive: what "Test" would send is shown."""

    def setUp(self):
        super().setUp()
        self.mon.close()
        self.win.midi_listener = None
        with mock.patch.object(midi_monitor, "MidiListener", side_effect=self.only_fakes):
            self.win.act_midi_monitor.trigger()
        self.mon.tick()

    def only_fakes(self, wanted, backend=None):
        self.assertIsNotNone(backend, "the real MIDI system must not be opened here")
        return MidiListener(wanted, backend)

    def test_test_shows_up(self):
        self.assertIn("only what “Test” would send is shown", self.mon.lbl_state.text())
        self.panel.test_midi_control(mc.TEST_UP, 0)
        self.panel.test_midi_control(mc.TEST_DOWN, 1)
        self.mon.tick()
        self.assertEqual(self.row("Volume")[1:], ["1", "▲ up", "1"])
        self.assertEqual(self.row("Pan")[1:], ["127", "▼ down", "1"])

    def test_a_trackball_plugged_in_while_it_is_open(self):
        """It went on listening to the preview, and nothing of the real one arrived."""
        preview, made = self.win.device, []

        def listener(wanted, backend=None):
            made.append((wanted, backend is None))
            return MidiListener(wanted, backend or (lambda: self.fake))
        with mock.patch.object(midi_monitor, "MidiListener", side_effect=listener):
            self.mon.tick()
            self.assertEqual(made, [])
            self.win.device = mock.Mock(spec=["xfer"])  # a real one is no MockPloopyDevice
            self.mon.tick()
            self.assertEqual(made, [("ploopy", True)])  # the real MIDI system
            self.send((0xB0, 7, 1))
            self.assertEqual(self.row("Volume")[1], "1")
            self.win.device = preview  # a file's preview begins: "Test" goes there
            self.mon.tick()
            self.assertEqual(made, [("ploopy", True), ("", False)])
            self.panel.test_midi_control(mc.TEST_DOWN, 0)
            self.mon.tick()
            self.assertEqual(self.row("Volume")[1], "127")


class BytesTests(MonitorBase):
    CONTROLS = False

    def test_what_test_sends_in_each_form(self):
        knob = lambda rel, step=1: mc.MidiControl(kind=mc.KNOB, channel=2, number=7, relative=rel, step=step)  # noqa: E731
        up, down = mc.TEST_UP, mc.TEST_DOWN
        self.assertEqual(midi_monitor.preview_bytes(knob(1), up), bytes((0xB1, 7, 1)))
        self.assertEqual(midi_monitor.preview_bytes(knob(1), down), bytes((0xB1, 7, 127)))
        self.assertEqual(midi_monitor.preview_bytes(knob(2, 3), up), bytes((0xB1, 7, 67)))
        self.assertEqual(midi_monitor.preview_bytes(knob(2, 3), down), bytes((0xB1, 7, 61)))
        self.assertEqual(midi_monitor.preview_bytes(knob(3), down), bytes((0xB1, 7, 65)))
        note = mc.MidiControl(kind=mc.NOTE, channel=1, number=60, strength=90)
        self.assertEqual(midi_monitor.preview_bytes(note, up), bytes((0x90, 60, 90)))
        self.assertEqual(midi_monitor.preview_bytes(note, mc.TEST_RELEASE), bytes((0x80, 60, 0)))
