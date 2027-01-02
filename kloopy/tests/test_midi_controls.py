"""MIDI controls: the 4 bytes of each, files, the simulated trackball, and their keys."""

import unittest
from unittest import mock

import safe_env  # noqa: F401  before kloopy
from kloopy import custom_channel, firmware_builder as fb, firmware_manager as fm, keycodes, midi_controls as mc
from kloopy.custom_channel import BALL_KNOB, EVT_MARKER, CustomChannelClient, CustomFwConfig, parse_event
from kloopy.devices import MODEL_ADEPT, MODEL_APLUS, MODEL_NANO2
from kloopy.hid_device import DeviceRejected, MockPloopyDevice
from kloopy.midi_controls import FIXED, KNOB, NOTE, MidiControl, MidiControls


def device(**kw):
    dev = MockPloopyDevice(model=kw.pop("model", MODEL_ADEPT), **kw)
    dev.connect()
    client = CustomChannelClient(dev.xfer)
    return dev, client, client.probe_telemetry()


class BytesTests(unittest.TestCase):
    def test_as_the_firmware_stores_them(self):
        for control, raw in (
            (MidiControl(KNOB, 1, 20, step=1, relative=1), "10140101"),
            (MidiControl(KNOB, 16, 127, step=63, relative=3), "1f7f3f03"),
            (MidiControl(KNOB, 1, 7, step=2, relative=mc.POSITION), "10070204"),
            (MidiControl(NOTE, 10, 36, strength=100), "29246400"),
            (MidiControl(FIXED, 1, 64, press=127, release=0), "30407f00"),
            (MidiControl(FIXED, 1, 65, press=5, release=None), "30410580"),
        ):
            with self.subTest(raw):
                self.assertEqual(control.to_bytes().hex(), raw)
                self.assertEqual(MidiControl.from_bytes(bytes.fromhex(raw)), control)

    def test_nothing_known_is_empty(self):
        for raw in ("00000000", "ffffffff", "40010101", "10800101", "10010001", "10014001", "10010105", "20010000", "20010101",
                    "30018000", "30010081"):
            with self.subTest(raw):
                self.assertIsNone(MidiControl.from_bytes(bytes.fromhex(raw)))

    def test_out_of_range_is_brought_back(self):
        c = MidiControl(KNOB, 99, 500, step=0, relative=7)
        self.assertEqual(c.to_bytes().hex(), "1f7f0102")
        self.assertIsNotNone(MidiControl.from_bytes(c.to_bytes()))


class FileTests(unittest.TestCase):
    def test_round_trip(self):
        m = MidiControls()
        m.slots[0] = MidiControl(KNOB, 1, 7, name="Volume")
        m.slots[15] = MidiControl(FIXED, 2, 64, release=None, name="Record")
        back = MidiControls.from_dict(m.to_dict())
        self.assertEqual(back, m)
        self.assertEqual([c.name for c in back.slots if c], ["Volume", "Record"])

    def test_edited_by_hand(self):
        for bad in (None, 5, [], {"1": 5, "2": {"type": "fader"}, "17": {"type": KNOB}, "x": 1}):
            self.assertEqual(MidiControls.from_dict(bad), MidiControls())
        c = MidiControl.from_dict({"type": KNOB, "channel": "x", "number": 1e999, "step": -5, "relative": None, "name": "a\nb" + "c" * 99})
        self.assertEqual((c.channel, c.number, c.step, c.relative), (1, 0, 1, 2))
        self.assertEqual(c.name, "a b" + "c" * 13)
        self.assertEqual(MidiControl.from_dict({"type": NOTE, "name": 5}).name, "")

    def test_a_file_without_them_says_nothing(self):
        self.assertNotIn("midi", CustomFwConfig().to_dict())
        self.assertIsNone(CustomFwConfig.from_dict({}).midi)
        self.assertEqual(CustomFwConfig.from_dict({"midi": {}}).midi, MidiControls())


class TrackballTests(unittest.TestCase):
    def test_write_and_read(self):
        dev, client, tel = device(midi=True)
        self.assertTrue(tel.has_midi and tel.has_more)
        cfg = client.read_all()
        self.assertEqual(cfg.midi, MidiControls())
        cfg.midi.slots[5] = MidiControl(KNOB, 3, 21, step=2, relative=3, name="Pan")
        cfg.midi.slots[14] = MidiControl(NOTE, 10, 36)
        client.write_all(cfg)
        again = client.read_all().midi
        self.assertEqual(again, cfg.midi)
        self.assertEqual(again.slots[5].name, "")  # not stored there
        again.keep_names(cfg.midi)
        self.assertEqual(again.slots[5].name, "Pan")
        changed = MidiControls([MidiControl(NOTE)] * 16)
        changed.keep_names(cfg.midi)
        self.assertEqual(changed.slots[5].name, "")  # another control

    def test_send_one(self):
        dev, client, _tel = device(midi=True, model=MODEL_NANO2)
        client.test_midi(MidiControl(KNOB, 1, 21), mc.TEST_DOWN)
        client.test_midi(MidiControl(NOTE, 1, 60), mc.TEST_RELEASE)
        self.assertEqual([m.hex() for m in dev.midi_sent], ["1015010201", "203c640002"])
        with self.assertRaises(DeviceRejected):
            client.test_midi(MidiControl(NOTE, 1, 60), mc.TEST_DOWN)
        self.assertEqual(client.read_midi(), MidiControls())

    def test_firmware_without(self):
        for kw, caps in ((dict(more_settings=True), True), (dict(more_settings=True), False), ({}, True)):
            with self.subTest(kw=kw, caps=caps):
                dev = MockPloopyDevice(model=MODEL_ADEPT, **kw)
                dev.caps_supported = caps
                dev.connect()
                client = CustomChannelClient(dev.xfer)
                self.assertFalse(client.probe_telemetry(strict=True).has_midi)
                cfg = client.read_all()
                self.assertIsNone(cfg.midi)
                cfg.midi = MidiControls()
                client.write_all(cfg)  # leaves them out
                with self.assertRaises(DeviceRejected):
                    client.test_midi(MidiControl(), mc.TEST_UP)

    def test_capabilities_are_asked_for_once(self):
        dev = MockPloopyDevice(model=MODEL_ADEPT, midi=True)
        dev.connect()
        asked = []
        real = dev.xfer
        client = CustomChannelClient(lambda *a: (asked.append(a), real(*a))[1])
        for _ in range(3):
            self.assertTrue(client.probe_telemetry().has_midi)
        self.assertEqual(sum(a[2] == 2 for a in asked), 1)


class KeyTests(unittest.TestCase):
    def test_names(self):
        up = mc.FIRST_KEY + 4
        self.assertEqual(keycodes.format_keycode(up + 1), "PKC_MIDI_3_DOWN")
        self.assertEqual(keycodes.parse_keycode("PKC_MIDI_16_DOWN"), mc.LAST_KEY)
        self.assertEqual(keycodes.describe_keycode(up), "MIDI 3 ▲")
        self.assertFalse(keycodes.can_name(up))
        self.assertIsNone(keycodes.wheel_turn_problem(up, any_action=True))
        self.assertIsNone(keycodes.gesture_tap_problem(up))

    def test_a_controls_own_name(self):
        m = MidiControls()
        m.slots[0], m.slots[1], m.slots[2] = MidiControl(KNOB, name="Volume"), MidiControl(NOTE, name="Kick"), MidiControl(KNOB)
        labels = [mc.key_label(mc.FIRST_KEY + i, m) for i in (0, 1, 2, 4, 6)]
        self.assertEqual(labels, ["Volume ▲", "Volume ▼", "Kick", "MIDI 3 ▲", "MIDI 4 ▲"])
        self.assertEqual(mc.keys_of(0, m.slots[0]), [mc.FIRST_KEY, mc.FIRST_KEY + 1])
        self.assertEqual(mc.keys_of(1, m.slots[1]), [mc.FIRST_KEY + 2])
        self.assertEqual(mc.keys_of(3, None), [])

    def test_sets_for_programs(self):
        self.assertEqual([c.name for c in mc.program_set("reaper")], ["Volume", "Pan", "Scrub"])
        self.assertEqual([(c.name, c.relative) for c in mc.program_set("qtractor")], [("Pan", 2), ("Scrub", 2)])
        self.assertEqual([(c.name, c.relative) for c in mc.program_set("lmms")], [("Volume", 4), ("Pan", 4)])


class BuildOptionTests(unittest.TestCase):
    def test_off_by_default_and_brings_its_memory(self):
        self.assertIs(fb.OPTIONS_BY_KEY["midi"].default, False)
        opts = fb.normalize_options({"midi": True, "more_settings": False}, MODEL_ADEPT)
        self.assertTrue(opts["midi"] and opts["more_settings"])
        self.assertIn("#define PK_OPT_MIDI 1", fb.render_header(opts))
        self.assertIn("MIDI_ENABLE = yes", fb.render_makefile(opts))

    def test_other_firmware_keeps_its_fingerprint(self):
        ids = [fm.Recipe("r", "adept", "kloopy", o).recipe_id for o in ({}, {"midi": False}, {"midi": True})]
        self.assertEqual(ids[0], ids[1])
        self.assertNotEqual(ids[0], ids[2])


class KnobWheelTests(unittest.TestCase):
    """While the ball turns a knob, the wheels turn two others (CAP5_KNOB_WHEELS)."""

    def three(self):
        m = MidiControls()
        m.slots[0], m.slots[4], m.slots[15] = (MidiControl(KNOB, number=n, name=name) for n, name in ((7, "Volume"), (20, "Gain"), (21, "Attack")))
        m.slots[5] = MidiControl(NOTE, number=60)
        m.wheels.pairs[0], m.wheels.pairs[15] = (4, 15), (None, 0)
        return m

    def test_bytes(self):
        w = self.three().wheels
        self.assertEqual(w.to_bytes().hex(), "4f" + "00" * 14 + "0f")  # XOR its own number
        self.assertEqual(mc.KnobWheels().to_bytes(), bytes(16))
        for raw in (bytes(range(16)), bytes(range(240, 256)), bytes(16), w.to_bytes()):
            self.assertEqual(mc.KnobWheels.from_bytes(raw).to_bytes(), raw)
            for n, pair in enumerate(mc.KnobWheels.from_bytes(raw).pairs):
                self.assertNotIn(n, pair)

    def test_files(self):
        m = self.three()
        d = m.to_dict()
        self.assertEqual(d["wheels"], {"1": {"left": 5, "right": 16}, "16": {"right": 1}})
        self.assertEqual(MidiControls.from_dict(d), m)
        self.assertNotIn("wheels", MidiControls().to_dict())
        for bad in (None, 5, [], {"1": 3}, {"1": {"left": 1}}, {"1": {"left": 17, "right": 0}}, {"1": {"left": "5", "right": True}}, {"99": {"left": 2}}):
            with self.subTest(bad):
                self.assertEqual(MidiControls.from_dict({"wheels": bad}).wheels, mc.KnobWheels())

    def test_what_they_turn(self):
        m = self.three()
        self.assertEqual((m.wheels.turns(0, m), m.wheels.turns(15, m), m.wheels.turns(4, m)), ((4, 15), (None, 0), (None, None)))
        m.wheels.pairs[0] = (5, 9)  # a note, an empty one
        self.assertEqual(m.wheels.turns(0, m), (None, None))
        self.assertEqual((m.wheels.turns(5, m), m.wheels.turns(99, m), m.wheels.turns(0, None)), ((None, None),) * 3)
        self.assertEqual(self.three().wheels.without(15).pairs[0], (4, None))
        self.assertEqual(self.three().wheels.without(15).pairs[15], (None, None))

    def test_written_and_read(self):
        dev, client, tel = device(model=MODEL_APLUS, midi=True)
        self.assertTrue(tel.has_knob_wheels)
        m = self.three()
        client.write_midi(m)
        self.assertEqual(client.read_midi().wheels, m.wheels)
        m.slots[15] = None  # an empty place has none
        client.write_midi(m)
        self.assertEqual(client.read_midi().wheels.pairs[15], (None, None))

    def test_firmware_without(self):
        for kw in (dict(model=MODEL_ADEPT), dict(model=MODEL_NANO2), dict(model=MODEL_APLUS, knob_wheels=False),
                   dict(model=MODEL_APLUS, ball_knobs=False)):
            with self.subTest(kw):
                _dev, client, tel = device(midi=True, **kw)
                self.assertFalse(tel.has_knob_wheels or client.has_knob_wheels)
                client.write_midi(self.three())
                self.assertEqual(client.read_midi().wheels, mc.KnobWheels())
                self.assertEqual(client.read_midi().slots[0], self.three().slots[0])


class BallKnobTests(unittest.TestCase):
    """A button lets the ball turn one control (CAP5_BALL_KNOBS)."""

    def test_keys(self):
        for index, sideways, name, text in ((0, False, "PKC_BALL_KNOB_1", "Ball ↕: MIDI 1"), (15, False, "PKC_BALL_KNOB_16", "Ball ↕: MIDI 16"),
                                            (0, True, "PKC_BALL_SIDE_1", "Ball ↔: MIDI 1"), (15, True, "PKC_BALL_SIDE_16", "Ball ↔: MIDI 16")):
            code = mc.ball_key(index, sideways)
            with self.subTest(name):
                self.assertEqual((keycodes.format_keycode(code), keycodes.describe_keycode(code)), (name, text))
                self.assertEqual(keycodes.parse_keycode(name), code)
                self.assertEqual(mc.control_of_ball_key(code), (index, sideways))
                self.assertFalse(mc.is_key(code))
                self.assertFalse(keycodes.can_name(code))
        self.assertEqual(keycodes.describe_keycode(mc.BALL_SCROLL), "Ball: Scroll")
        for code in (mc.LAST_KEY, mc.BALL_SCROLL):
            self.assertIsNone(mc.control_of_ball_key(code))

    def test_named_after_the_control(self):
        m = MidiControls()
        m.slots[0], m.slots[1], m.slots[2] = MidiControl(KNOB, name="Volume"), MidiControl(NOTE, name="Kick"), MidiControl(KNOB, name="Pan")
        labels = mc.key_labels(m)
        self.assertEqual([labels[mc.ball_key(*k)] for k in ((0,), (2, True), (1,), (3,))],
                         ["Ball ↕: Volume", "Ball ↔: Pan", "Ball ↕: Kick (does nothing)", "Ball ↕: MIDI 4 (does nothing)"])

    def test_offered_only_by_firmware_that_has_it(self):
        for kw, expected in (({"midi": True}, (True, True)), ({"midi": True, "ball_knobs": False}, (True, False)), ({}, (False, False))):
            with self.subTest(kw):
                _dev, client, tel = device(**kw)
                self.assertEqual((tel.has_midi, tel.has_ball_knobs), expected)

    def test_the_trackball_tells_which_knob(self):
        dev, _client, _tel = device(midi=True)
        said = []
        with mock.patch.object(dev, "_emit", lambda kind, payload: said.append(
                parse_event((bytes([EVT_MARKER, 0, kind, 0]) + payload).ljust(32, b"\0")))):
            with mock.patch.object(custom_channel, "PLOOPY_CUSTOM_CHANNEL", 0):
                dev.simulate_ball_knob(0)
                dev.simulate_ball_knob(0)  # no news
                dev.simulate_ball_knob(2, sideways=True)
                dev.simulate_ball_scroll()
                dev.simulate_ball_mode(0)
                dev.simulate_ball_mode(custom_channel.BALL_DRAG_SCROLL)  # the older one
        scroll = custom_channel.BALL_DRAG_SCROLL
        self.assertEqual([(e.ball, e.knob, e.sideways, e.idle_s, e.stays) for e in said],
                         [(BALL_KNOB, 0, False, 0, True), (BALL_KNOB, 2, True, 0, True), (scroll, 0, False, 0, True),
                          (0, 0, False, 10, False), (scroll, 0, False, 10, False)])


if __name__ == "__main__":
    unittest.main()
