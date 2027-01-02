"""Listening to MIDI: messages, which control sent them, and devices that come and go."""

import ctypes as C
import unittest
from unittest import mock

import safe_env  # noqa: F401  before kloopy
from kloopy import midi_input as mi
from kloopy.midi_controls import FIXED, KNOB, NOTE, MidiControl, MidiControls

APLUS = "Ploopy A+ Trackball"


class MessageTests(unittest.TestCase):
    def test_split(self):
        for data, parts in (
            ("b01441", ["b01441"]), ("b01441b0143f", ["b01441", "b0143f"]), ("b01441143f", ["b01441", "b0143f"]),  # running status
            ("c005", ["c005"]), ("b014f841", ["f8"]), ("f8b01441", ["f8", "b01441"]), ("f07e0102f7b01441", ["b01441"]),
            ("f07e01", []), ("1441", []), ("b014", []), ("", []), ("f20102", ["f20102"]), ("f6", ["f6"]), ("f2", []), ("80", []),
        ):
            with self.subTest(data):
                self.assertEqual([p.hex() for p in mi.split(bytes.fromhex(data))], parts)

    def test_any_bytes_come_to_an_end(self):
        import random
        rnd = random.Random(1)
        for _ in range(3000):
            data = bytes(rnd.choice((rnd.randrange(256), 0xB0, 0xF0, 0xF7)) for _ in range(rnd.randrange(12)))
            for e in mi.events((0.0, "", data)):
                self.assertTrue(0 <= e.channel <= 16 and 0 <= e.number < 128 and 0 <= e.value < 128, data.hex())

    def test_events(self):
        got = mi.events((5.0, APLUS, bytes.fromhex("bf1441903c64903c00803c40c005f8")))
        self.assertEqual([(e.kind, e.channel, e.number, e.value) for e in got],
                         [(mi.CC, 16, 20, 65), (mi.NOTE_ON, 1, 60, 100), (mi.NOTE_OFF, 1, 60, 0), (mi.NOTE_OFF, 1, 60, 64),
                          (mi.OTHER, 1, 0, 0), (mi.OTHER, 0, 0, 0)])
        self.assertEqual((got[0].at, got[0].source), (5.0, APLUS))


def event(data):
    return mi.events((0.0, APLUS, bytes.fromhex(data)))[0]


class ControlTests(unittest.TestCase):
    def test_which_control(self):
        m = MidiControls()
        m.slots[0], m.slots[3] = MidiControl(KNOB, number=20), MidiControl(NOTE, number=20)
        m.slots[4], m.slots[5] = MidiControl(FIXED, number=64, press=5, release=None), MidiControl(FIXED, number=64, press=9, release=1)
        m.slots[6] = MidiControl(KNOB, channel=2, number=20)
        for data, index in (("b01401", 0), ("b11401", 6), ("901464", 3), ("801400", 3), ("b04005", 4), ("b04009", 5), ("b04001", 5),
                            ("b04077", None), ("b01501", None), ("c001", None)):
            with self.subTest(data):
                self.assertEqual(mi.control_of(event(data), m), index)
        self.assertIsNone(mi.control_of(event("b01401"), None))

    def test_direction(self):
        for form, up, down in ((1, 1, 127), (1, 63, 65), (2, 65, 63), (2, 127, 1), (3, 1, 65), (3, 63, 127)):
            c = MidiControl(KNOB, number=20, relative=form)
            with self.subTest(form=form, up=up):
                self.assertEqual([mi.direction(event(f"b014{v:02x}"), c) for v in (up, down)], [1, -1])
        position = MidiControl(KNOB, number=20, relative=4)
        self.assertEqual([mi.direction(event("b01440"), position, b) for b in (None, 63, 65, 64)], [0, 1, -1, 0])
        self.assertEqual(mi.direction(event("b01441"), None), 0)
        self.assertEqual(mi.direction(event("901441"), MidiControl(NOTE, number=20)), 0)

    def test_as_the_firmware_sends_it(self):
        """The same numbers as in tests/firmware/test_core.c."""
        for c, up, down in ((MidiControl(KNOB, number=20, step=1, relative=1), 1, 127), (MidiControl(KNOB, number=20, step=3, relative=2), 67, 61),
                            (MidiControl(KNOB, number=20, step=63, relative=3), 63, 127), (MidiControl(KNOB, number=20, step=63, relative=1), 63, 65)):
            self.assertEqual([mi.direction(event(f"b014{v:02x}"), c) for v in (up, down)], [1, -1])


class ListenerTests(unittest.TestCase):
    def setUp(self):
        self.clock = 100.0
        p = mock.patch.object(mi.time, "monotonic", lambda: self.clock)
        p.start()
        self.addCleanup(p.stop)

    def listener(self, *names, wanted="ploopy"):
        fake = mi.FakeBackend(*names)
        new = mi.MidiListener(wanted, lambda: fake)
        new.start()
        return new, fake

    def later(self, listener):
        self.clock += mi.LOOK_EVERY_S
        return listener.poll()

    def test_only_the_trackball(self):
        here, fake = self.listener("Piano", APLUS)
        self.assertEqual((here.state, here.sources), (mi.LISTENING, [APLUS]))
        fake.send(b"\x90\x01\x01", "Piano")
        fake.send(b"\xb0\x14\x41", APLUS)
        self.assertEqual([e.kind for e in here.poll()], [mi.CC])
        self.assertEqual(here.poll(), [])
        everything, _fake = self.listener("Piano", APLUS, wanted="")
        self.assertEqual(everything.sources, ["Piano", APLUS])

    def test_comes_and_goes(self):
        here, fake = self.listener()
        self.assertEqual(here.state, mi.WAITING)
        fake.names = [APLUS]
        here.poll()
        self.assertEqual(here.state, mi.WAITING)  # looks once a second
        self.later(here)
        self.assertEqual(here.state, mi.LISTENING)
        fake.names = []
        self.later(here)
        self.assertEqual((here.state, here.sources), (mi.WAITING, []))

    def test_in_use_by_another_program(self):
        here, fake = self.listener(APLUS, "Ploopy Adept Trackball")
        fake.busy = {APLUS}
        self.later(here)
        self.assertEqual(here.state, mi.LISTENING)  # one is enough
        fake.busy = set(fake.names)
        self.later(here)
        self.assertEqual(here.state, mi.BUSY)
        fake.busy = set()
        self.later(here)
        self.assertEqual(here.state, mi.LISTENING)

    def test_no_midi_on_this_computer(self):
        def broken():
            raise mi.Unavailable("It is missing.")
        here = mi.MidiListener(backend=broken)
        here.start()
        self.assertEqual((here.state, here.reason, here.poll()), (mi.UNAVAILABLE, "It is missing.", []))
        here.stop()

    def test_stop_lets_go(self):
        here, fake = self.listener(APLUS)
        here.stop()
        here.stop()
        self.assertTrue(fake.closed)
        self.assertEqual((here.poll(), here.sources), ([], []))


class SystemTests(unittest.TestCase):
    def test_this_computer(self):
        """Opens the real thing, if there is one (a build machine may have none), and listens to nothing."""
        here = mi.MidiListener("no device has this name")
        here.start()
        self.addCleanup(here.stop)
        self.assertIn(here.state, (mi.WAITING, mi.UNAVAILABLE))
        self.assertEqual(here.poll(), [])
        self.assertTrue(here.state == mi.WAITING or here.reason.endswith("."))
        again = mi.MidiListener("no device has this name")  # a second one beside it
        again.start()
        self.assertEqual(again.state, here.state)
        again.stop()

    def test_macos_packets(self):
        def packet(data):
            return bytes(8) + len(data).to_bytes(2, "little") + data
        one, two = bytes.fromhex("b01401"), bytes.fromhex("b0147fb01501")
        for aligned in (False, True):
            raw = (2).to_bytes(4, "little") + packet(one) + bytes(3 if aligned else 0) + packet(two)
            store = C.create_string_buffer(raw + bytes(8), len(raw) + 16)
            with self.subTest(aligned=aligned):
                start = C.addressof(store)
                self.assertEqual(start % 4, 0)
                self.assertEqual(mi.CoreMidiBackend.packets(start, aligned), [one, two])


if __name__ == "__main__":
    unittest.main()
