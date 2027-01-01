"""Copying one trackball's setup to another."""

import unittest
from unittest import mock

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import trackball_copy as tc
from kloopy.custom_channel import CustomChannelClient, TapHoldSlot
from kloopy.devices import MODEL_ADEPT, MODEL_APLUS
from kloopy.hid_device import CMD_CUSTOM_GET_VALUE, DeviceRejected, HidDeviceError, MockPloopyDevice
from kloopy.keycodes import parse_keycode as K
from kloopy.macros import encode_buffer, steps_for_keycode


def configured(**kw):
    dev = MockPloopyDevice(model=MODEL_APLUS, **kw)
    dev.set_keycode(0, 1, K("KC_A"))
    dev.set_keycode(3, 2, K("KC_B"))
    dev.write_macro_buffer(encode_buffer([steps_for_keycode(K("KC_C"))] + [[]] * 15, 3907))
    client = CustomChannelClient(dev.xfer)
    client.probe_telemetry()
    cfg = client.read_all()
    cfg.leds.fade = not cfg.leds.fade
    cfg.taphold[1] = TapHoldSlot(tap=K("KC_D"), hold=K("KC_E"))
    if cfg.more is not None:
        cfg.more.dragact_pause_ms, cfg.more.gesture_layers = 200, [3]
    client.write_all(cfg)
    return dev


class NoAnswerTests(unittest.TestCase):
    """The trackball's settings don't answer: that isn't a trackball without settings."""

    def test_silence_stops_the_copy(self):
        source, b = tc.read_setup(configured()), MockPloopyDevice(model=MODEL_APLUS)
        before = b.get_keymap()
        real = b.xfer

        def silent(cmd, *args, **kw):
            if cmd == CMD_CUSTOM_GET_VALUE:
                raise HidDeviceError("no answer")
            return real(cmd, *args, **kw)

        with mock.patch.object(b, "xfer", silent):
            with self.assertRaises(HidDeviceError):
                tc.read_setup(b)
            with self.assertRaises(HidDeviceError):
                tc.write(source, b)
        self.assertEqual(b.get_keymap(), before)

    def test_ploopys_own_firmware_has_none(self):
        b = MockPloopyDevice(model=MODEL_APLUS)
        real = b.xfer

        def refuses(cmd, *args, **kw):
            if cmd == CMD_CUSTOM_GET_VALUE:
                raise DeviceRejected("no")
            return real(cmd, *args, **kw)

        with mock.patch.object(b, "xfer", refuses):
            self.assertIsNone(tc.read_setup(b).settings)


class TrackballCopyTests(unittest.TestCase):
    def test_everything_arrives_and_the_source_stays(self):
        a, b = configured(), MockPloopyDevice(model=MODEL_APLUS)
        source = tc.read_setup(a)
        diff = tc.compare(source, tc.read_setup(b))
        self.assertEqual((diff.problems, diff.buttons, diff.macros, diff.left_out), ([], 2, True, ""))
        self.assertTrue(diff.settings)
        self.assertEqual(tc.write(source, b), "")
        self.assertTrue(tc.compare(source, tc.read_setup(b)).same)
        self.assertTrue(tc.compare(source, tc.read_setup(a)).same)

    def test_settings_the_other_firmware_has_no_place_for(self):
        source, b = tc.read_setup(configured(more_settings=True)), MockPloopyDevice(model=MODEL_APLUS)
        self.assertIn("second drag action", tc.compare(source, tc.read_setup(b)).left_out)
        self.assertEqual(tc.write(source, b), "")  # the rest arrives
        both = MockPloopyDevice(model=MODEL_APLUS, more_settings=True)
        self.assertEqual(tc.compare(source, tc.read_setup(both)).left_out, "")
        self.assertEqual(tc.write(source, both), "")
        self.assertEqual(tc.read_setup(both).settings.config.more.gesture_layers, [3])

    def test_a_wheel_that_differs_on_one_layer_only(self):
        a, b = tc.read_setup(MockPloopyDevice(model=MODEL_APLUS)), tc.read_setup(MockPloopyDevice(model=MODEL_APLUS))
        self.assertTrue(tc.compare(a, b).same)
        a.settings.config.wheels.layers[2].left_cw = K("KC_F")
        self.assertEqual(tc.compare(a, b).settings, "scroll wheels")

    def test_macros_that_were_there_are_gone(self):
        a, b = MockPloopyDevice(model=MODEL_APLUS), configured()
        self.assertEqual(tc.write(tc.read_setup(a), b), "")
        self.assertEqual(tc.read_setup(b).macros, bytes(16))

    def test_not_between_different_trackballs_or_button_maps(self):
        a = tc.read_setup(configured())
        self.assertIn("Adept", tc.compare(a, tc.read_setup(MockPloopyDevice(model=MODEL_ADEPT))).problems[0])
        wide = tc.read_setup(MockPloopyDevice(model=MODEL_APLUS, layer_gestures=True))
        self.assertIn("same firmware", tc.compare(a, wide).problems[0])
        self.assertIn("same firmware", tc.compare(wide, a).problems[0])

    def test_too_many_macros(self):
        a, b = tc.read_setup(configured()), tc.read_setup(MockPloopyDevice(model=MODEL_APLUS))
        b.macro_space = 10
        self.assertIn("The macros need", tc.compare(a, b).problems[0])

    def test_target_with_ploopys_firmware(self):
        b = MockPloopyDevice(model=MODEL_APLUS, simulate_custom_firmware=False)
        source = tc.read_setup(configured())
        target = tc.read_setup(b)
        self.assertIsNone(target.settings)
        diff = tc.compare(source, target)
        self.assertEqual(diff.problems, [])
        self.assertIn("tap/hold slots", diff.left_out)
        self.assertEqual(tc.write(source, b), "")
        self.assertEqual(b.get_keymap(), source.keymap)

    def test_says_what_did_not_stick_or_that_it_went_away(self):
        source, b = tc.read_setup(configured()), MockPloopyDevice(model=MODEL_APLUS)
        real = b.set_keycode
        b.set_keycode = lambda layer, col, kc, row=0: None if (layer, col) == (3, 2) else real(layer, col, kc)
        b.set_keymap = lambda km: [b.set_keycode(i, c, kc) for i, r in enumerate(km) for c, kc in enumerate(r)]
        self.assertEqual(tc.write(source, b), "buttons")

        def gone(_km):
            raise HidDeviceError("gone")
        b.set_keymap = gone
        with self.assertRaises(HidDeviceError):
            tc.write(source, b)

    def test_which_one_is_pressed(self):
        b = MockPloopyDevice(model=MODEL_APLUS)
        b.get_matrix_state = lambda: [False, True, False]
        self.assertTrue(tc.pressed(b))
        b.get_matrix_state = lambda: [False] * 3
        self.assertFalse(tc.pressed(b))


if __name__ == "__main__":
    unittest.main()
