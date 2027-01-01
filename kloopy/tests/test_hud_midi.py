"""MIDI controls in the gesture guide: their names in the ring, for each trackball its own, a renamed control
shown without a restart, default icons by kind, and nothing in the log."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from kloopy import custom_channel as cc  # noqa: E402
from kloopy import hud, hud_link, keycodes, midi_controls as mc  # noqa: E402
from kloopy.devices import MODEL_NANO2  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402
from kloopy.macros import MacroNames  # noqa: E402

from tests.test_hud import FakeCursor, app, setUpModule as _hud_setup  # noqa: E402,F401

SERIALS = {"a": "E6614103E7A1B2C3", "b": "E6614103E7A1B2C4"}


def setUpModule():
    _hud_setup()
    from tests import test_hud
    unittest.addModuleCleanup(test_hud.tearDownModule)
    p = mock.patch.object(hud_link, "load_macro_names", lambda model_id, serial="": {})
    p.start()
    unittest.addModuleCleanup(p.stop)


class MidiTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        p = mock.patch("kloopy.profiles.default_config_dir", lambda: self.base)
        p.start()
        self.addCleanup(p.stop)
        self.devs = {}
        for key in ("a", "b"):
            dev = MockPloopyDevice(model=MODEL_NANO2, layer_gestures=True, midi=True)
            controls = mc.MidiControls()
            controls.slots[0] = mc.MidiControl(mc.KNOB, 1, 7)
            controls.slots[1] = mc.MidiControl(mc.NOTE, 1, 60)
            cc.CustomChannelClient(dev.xfer).write_midi(controls)
            col = dev.model.gesture_cells_col
            dev.set_keycode(0, col + 0, mc.FIRST_KEY)      # East: control 1 up
            dev.set_keycode(0, col + 4, mc.FIRST_KEY + 1)  # West: control 1 down
            dev.set_keycode(0, col + 2, mc.FIRST_KEY + 2)  # South: control 2 (a note)
            self.devs[key] = dev
        self.names("a", {0: "Volume", 1: "Kick"})
        self.names("b", {0: "Pan"})
        self.ring = hud.GestureRing("window", 300)
        self.addCleanup(self.ring.deleteLater)

        def open_devices(known):
            out = []
            for key, dev in self.devs.items():
                if key not in known:
                    link = hud.DeviceLink(dev, key, SERIALS[key])
                    if link.start():
                        out.append(link)
            return out

        self.ctl = hud.HudController(self.ring, FakeCursor(), hud.HudSettings(delay_ms=0, icons="both"),
                                     open_devices=open_devices, present_keys=lambda: set(self.devs))
        self.addCleanup(self.ctl.stop)
        self.ctl.scan()

    def names(self, key, names):
        MacroNames(self.base, mc.MIDI_NAMES_FILE).set(MODEL_NANO2.model_id, names, SERIALS[key])

    def labels(self, key):
        return [name for name, _keys in self.ctl.links[key].labels_for(0)]

    def test_the_controls_names_in_the_ring(self):
        a = self.labels("a")
        self.assertEqual((a[0], a[4], a[2]), ("Volume ▲", "Volume ▼", "Kick"))

    def test_each_trackball_its_own(self):
        self.assertEqual(self.labels("b")[0], "Pan ▲")
        self.assertEqual(self.labels("b")[2], "MIDI 2")  # no name there
        self.assertEqual(self.labels("a")[0], "Volume ▲")
        self.assertEqual(keycodes.midi_labels_shown(), {})  # the process setting is back afterwards

    def test_a_new_name_without_a_restart(self):
        self.names("a", {0: "Master", 1: "Kick"})
        with mock.patch.object(self.ctl.links["a"].client, "read_midi", side_effect=AssertionError("no device")):
            self.ctl.settings_folder_changed()  # the guide's folder watcher
        self.assertEqual(self.labels("a")[0], "Master ▲")

    def test_the_ball_keys_while_the_ball_sends_midi(self):
        dev = self.devs["a"]
        client = cc.CustomChannelClient(dev.xfer)
        extras, angle = client.read_extras()
        col = dev.model.gesture_cells_col
        dev.set_keycode(0, col + 6, mc.BALL_HELD)  # North: the drag action (held)
        self.ctl.links["a"].refresh_labels()
        self.assertEqual(self.labels("a")[6], "Drag Action")  # the ball doesn't send MIDI yet
        extras.drag_action_keys = [mc.FIRST_KEY, 0, 0, 0]  # now it turns "Volume"
        client.write_extras(extras, angle)
        self.ctl.trackballs_written()  # Kloopy said it wrote
        name, keys = self.ctl.links["a"].labels_for(0)[6]
        self.assertEqual(f"{name} ({keys})", mc.BALL_HELD_NAME)  # "MIDI ball", and "while held" under it

    def test_icons_by_kind(self):
        c = self.ctl.links["a"].icon_candidates(0)
        self.assertEqual((c[0][-1], c[4][-1], c[2][-1]), ("kloopy:plus", "kloopy:minus", "kloopy:music"))

    def test_without_midi_nothing_is_read(self):
        dev = MockPloopyDevice(model=MODEL_NANO2, layer_gestures=True)
        link = hud.DeviceLink(dev, "c")
        with mock.patch.object(link.client, "read_midi", side_effect=AssertionError("read")):
            self.assertTrue(link.start())
        self.assertEqual(link.midi_labels, {})

    def test_names_never_logged(self):
        self.names("a", {0: "Very private name"})
        with self.assertLogs("kloopy.hud", level="DEBUG") as logs:
            self.ctl.settings_folder_changed()
            self.ctl.links["a"].refresh_labels()
            hud.log.debug("end")
        self.assertFalse(any("private" in line for line in logs.output))


class LabelsTests(unittest.TestCase):
    def test_key_labels_moved_and_the_window_still_has_them(self):
        from kloopy import midi_window
        controls = mc.MidiControls()
        controls.slots[2] = mc.MidiControl(mc.NOTE, 1, 60, name="Snare")
        labels = mc.key_labels(controls)
        self.assertEqual(labels[mc.FIRST_KEY + 4], "Snare")
        self.assertTrue(labels[mc.FIRST_KEY + 5].endswith(mc.NOTHING))  # a note's second key does nothing
        self.assertIs(midi_window.key_labels, mc.key_labels)


if __name__ == "__main__":
    unittest.main()
