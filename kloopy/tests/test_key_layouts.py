"""Buttons, gestures and wheels on a computer with another keyboard than a US one (key_layouts.py)."""

import copy
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import key_layouts, keyboard_layouts as kl, keycodes  # noqa: E402
from kloopy.custom_channel import CustomChannelClient, CustomFwConfig, LongFlicks, MoreSettings, TapHoldSlot  # noqa: E402
from kloopy.devices import MODEL_APLUS  # noqa: E402
from kloopy.flash_settings import own_gesture_layers  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402
from kloopy.keycodes import describe_keycode  # noqa: E402
from kloopy.profiles import Profile  # noqa: E402

UNDO, REDO = 0x011D, 0x011C  # Ctrl+Z, Ctrl+Y on a US keyboard


class CodeTests(unittest.TestCase):
    def test_german(self):
        self.assertEqual(kl.stored_code(UNDO, "de"), REDO)
        self.assertEqual(kl.meant_code(REDO, "de"), UNDO)
        self.assertEqual(kl.stored_code(0x0106, "de"), 0x0106)  # Ctrl+C is where it was
        self.assertEqual(kl.stored_code(0x212D - 0x10, "de"), 0x211C)  # Mod-Tap, tap Z
        self.assertEqual(kl.stored_code(0x431D, "de"), 0x431C)  # Layer-Tap

    def test_every_key_can_be_read_back_with_every_layout(self):
        for key in kl.LAYOUTS:
            codes = [*range(0x100), *range(0x100, 0x5000, 7), 0x5221, 0x7703, 0x7E44, 0x7E1D, 0xFFFF]
            with self.subTest(key):
                self.assertEqual([kl.meant_code(kl.stored_code(c, key), key) for c in codes], codes)
                same = [c for c in codes if c >= 0x5000 or c < 4 or 0xD0 <= c < 0x100]
                self.assertEqual([kl.stored_code(c, key) for c in same], same)
                if key == kl.US:
                    self.assertEqual([kl.stored_code(c, key) for c in codes], codes)


class DeviceTests(unittest.TestCase):
    def setUp(self):
        self.dev = MockPloopyDevice(MODEL_APLUS, more_settings=True, layer_gestures=True)
        self.client = CustomChannelClient(self.dev.xfer)
        self.client.probe_telemetry()

    def raw(self, read):
        """What the trackball holds."""
        was, self.dev.key_layout = self.dev.key_layout, kl.US
        try:
            return read()
        finally:
            self.dev.key_layout = was

    def test_button_map(self):
        self.dev.key_layout = "de"
        self.dev.set_keycode(0, 2, UNDO)
        self.assertEqual(self.dev.get_keycode(0, 2), UNDO)
        self.assertEqual(self.dev.read_keymap_buffer()[0][2], UNDO)
        self.assertEqual(self.raw(self.dev.get_keymap)[0][2], REDO)
        self.dev.key_layout = kl.US
        with mock.patch.object(keycodes, "_IS_MACOS", False):  # a Mac has another shortcut for Redo
            self.assertEqual(describe_keycode(self.dev.get_keycode(0, 2)), "Redo (Ctrl+Y)")

    def test_every_setting_with_keys(self):
        self.dev.key_layout = "de"
        cfg = CustomFwConfig()
        cfg.gestures.keycodes = [UNDO] * 8
        cfg.wheels.layers[1].left_cw = cfg.wheels.layers[1].left_ccw = UNDO
        cfg.wheels.layers[1].right_cw = cfg.wheels.layers[1].right_ccw = UNDO
        cfg.taphold[0] = TapHoldSlot(tap=UNDO, hold=UNDO, double_tap=UNDO, tap_hold=UNDO)
        cfg.extras.drag_action_keys = [UNDO] * 4
        cfg.more = MoreSettings(dragact2_keys=[UNDO] * 4)
        cfg.long = LongFlicks(on=True, keys=[[UNDO] * 8 for _ in range(8)])
        self.client.write_all(cfg, save=True)

        def values(c):
            w, t = c.wheels.layers[1], c.taphold[0]
            return [*c.gestures.keycodes, w.left_cw, w.left_ccw, w.right_cw, w.right_ccw, t.tap, t.hold, t.double_tap,
                    t.tap_hold, *c.extras.drag_action_keys, *c.more.dragact2_keys, *(k for r in c.long.keys for k in r)]

        self.assertEqual(set(values(self.client.read_all())), {UNDO})
        got = self.raw(self.client.read_all)
        self.assertEqual(set(values(got)), {REDO})
        back = self.client.read_all()
        for part in ("leds", "hardware"):  # numbers stay numbers
            self.assertEqual(getattr(got, part), getattr(back, part))
        self.assertEqual(got.wheels.deadzone, back.wheels.deadzone)
        self.assertEqual(got.extras.taskswitch_key, cfg.extras.taskswitch_key)

    def test_factory_gestures_arent_the_users(self):
        dev = MockPloopyDevice(MODEL_APLUS, layer_gestures=True)
        for key in kl.LAYOUTS:
            dev.key_layout = key
            self.assertEqual(own_gesture_layers(dev.model, dev.get_keymap(), key), [])


class ChoiceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

    def test_kept_by_trackball(self):
        self.assertEqual(key_layouts.get("A", self.base), kl.US)
        key_layouts.put("A", "de", self.base)
        self.assertEqual((key_layouts.get("A", self.base), key_layouts.get("B", self.base)), ("de", kl.US))
        key_layouts.put("A", kl.US, self.base)
        self.assertEqual(key_layouts.get("A", self.base), kl.US)
        self.assertEqual(key_layouts.chosen("A", self.base), kl.US)  # not the same as never chosen
        self.assertIsNone(key_layouts.chosen("B", self.base))
        with self.assertRaises(ValueError):
            key_layouts.put("", "de", self.base)
        for text in ("[]", "nonsense", '{"A": 5}', '{"A": "klingon"}'):
            (self.base / key_layouts.FILE).write_text(text)
            self.assertEqual(key_layouts.get("A", self.base), kl.US)

    def test_what_changes(self):
        keymap = copy.deepcopy(MODEL_APLUS.factory_keymap_list())
        keymap[0][2], keymap[0][3] = UNDO, 0x0106
        cfg = CustomFwConfig()
        cfg.gestures.keycodes = [UNDO] + [0] * 7
        p = Profile(name="x", keymap=keymap, layer_names=[""] * len(keymap), custom_config=cfg)
        found = key_layouts.changes(p, kl.US, "de")
        self.assertIn(("button", 0, 2, UNDO), [(e.kind, e.layer, e.index, e.old) for e in found])
        self.assertIn(("gesture", 0), [(e.kind, e.index) for e in found])
        self.assertNotIn(0x0106, [e.old for e in found])
        self.assertEqual(key_layouts.changes(p, "de", "de"), [])
        self.assertEqual(key_layouts.reads_as(UNDO, kl.US, "de"), REDO)


if __name__ == "__main__":
    unittest.main()
