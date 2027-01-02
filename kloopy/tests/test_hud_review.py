"""Findings HU-1 to HU-12 of the 0.8 code review of the gesture guide, one test each."""
from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PyQt6.QtCore import QPoint  # noqa: E402

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import hud, platform_support  # noqa: E402
from kloopy import hud_link  # noqa: E402
from kloopy import custom_channel as cc  # noqa: E402
from kloopy.custom_channel import LongFlicks  # noqa: E402
from kloopy.devices import MODEL_NANO2  # noqa: E402
from kloopy.hid_device import HidDeviceError, MockPloopyDevice  # noqa: E402

from tests.test_hud import FakeCursor, app, setUpModule as _hud_setup, spin, spin_until  # noqa: E402,F401


def setUpModule():
    _hud_setup()
    from tests import test_hud
    unittest.addModuleCleanup(test_hud.tearDownModule)
    p = mock.patch.object(hud_link, "load_macro_names", lambda model_id, serial="": {})
    p.start()
    unittest.addModuleCleanup(p.stop)


class _Guide:
    def make(self, settings=None, keys=("a",), **dev_kw):
        self.devs = {k: MockPloopyDevice(model=MODEL_NANO2, layer_gestures=True, **dev_kw) for k in keys}
        self.ring = hud.GestureRing("window", 360)

        def open_devices(known):
            out = []
            for key, dev in self.devs.items():
                if key not in known:
                    link = hud.DeviceLink(dev, key)
                    if link.start():
                        out.append(link)
            return out

        self.ctl = hud.HudController(self.ring, FakeCursor(), settings or hud.HudSettings(),
                                     open_devices=open_devices, present_keys=lambda: set(self.devs))
        self.ctl.scan()
        self.addCleanup(self.ctl.stop)
        self.addCleanup(self.ring.deleteLater)

    def deliver(self, key="a"):
        link = self.ctl.links[key]
        for ev in link.poll():
            self.ctl.handle(link, ev)

    def gesture(self, key="a", moves=((80, 0, 0),), fired=0, end=True):
        self.devs[key].simulate_gesture(list(moves), fired=fired)
        if not end:
            self.devs[key]._events.pop()
        self.deliver(key)


class ReviewTests(_Guide, unittest.TestCase):
    def test_hu1_two_quick_gestures_leave_no_ring(self):
        """Finding HU-1: the second gesture's start cut the first one's flash short."""
        self.make(hud.HudSettings(delay_ms=250))
        self.gesture(end=False)
        self.assertTrue(spin_until(self.ring.isVisible, 3000))  # after delay_ms; a busy Mac takes longer
        self.devs["a"]._emit(cc.EVT_GESTURE_END, bytes([0, 1]))
        self.deliver()  # flashing
        self.gesture()  # a quick second one, during the flash
        self.assertTrue(spin_until(lambda: not self.ring.isVisible(), hud.FADE_MS + 2000))

    def test_hu1_two_trackballs(self):
        self.make(hud.HudSettings(delay_ms=250), keys=("a", "b"))
        self.gesture("a", end=False)
        self.assertTrue(spin_until(self.ring.isVisible, 3000))
        self.gesture("b")  # B quick while A's ring is open: B takes over and ends
        self.devs["a"]._emit(cc.EVT_GESTURE_END, bytes([0, 1]))
        self.deliver("a")  # A's end is ignored
        self.assertTrue(spin_until(lambda: not self.ring.isVisible(), hud.FADE_MS + 2000))

    def test_hu3_one_lost_answer_isnt_no_events(self):
        """Finding HU-3: one lost reply marked the trackball as without gesture events."""
        self.make()
        dev = MockPloopyDevice(model=MODEL_NANO2, layer_gestures=True)
        real = dev.xfer
        lost = [True]

        def xfer(*a, **k):
            if lost and len(a) > 2 and a[2] == cc.VAL_INFO:
                lost.pop()
                raise HidDeviceError("no answer")
            return real(*a, **k)

        dev.xfer = xfer
        link = hud.DeviceLink(dev, "x")
        self.assertTrue(link.start())  # the second try answers

    def test_hu3_no_events_verdict_is_checked_again(self):
        self.make()
        self.ctl.links["gone"] = None  # a verdict, its trackball still there
        self.ctl._present_keys = lambda: {"a": "", "gone": "S1"}
        hud._NO_EVENTS["gone"] = ("S1", time.monotonic())
        self.ctl._forget_unplugged()
        self.assertIn("gone", self.ctl.links)
        self.ctl._present_keys = lambda: {"a": "", "gone": "S2"}  # another trackball there now
        self.ctl._forget_unplugged()
        self.assertNotIn("gone", self.ctl.links)
        self.ctl.links["gone"] = None
        hud._NO_EVENTS["gone"] = ("S2", time.monotonic() - hud.NO_EVENTS_RECHECK_S - 1)
        self.ctl._forget_unplugged()  # after a while
        self.assertNotIn("gone", self.ctl.links)

    def test_hu4_learn_line_doesnt_stay(self):
        """Finding HU-4: the learn ring's line stayed in later rings."""
        self.make(hud.HudSettings(delay_ms=0))
        self.devs["a"].simulate_auto_gestures(cc.AUTO_LEARN)
        self.deliver()
        self.assertTrue(self.ring.hint)
        self.devs["a"].simulate_auto_gestures(cc.AUTO_OFF)
        self.deliver()
        self.gesture(end=False)
        self.assertEqual(self.ring.hint, ())

    def test_hu6_layer_change_during_a_gesture(self):
        """Finding HU-6: the open ring kept the old layer's actions."""
        self.make(hud.HudSettings(delay_ms=0))
        cells = self.devs["a"].model.gesture_cells_col
        self.devs["a"].set_keycode(1, cells, 0x05)  # B on layer 1, East
        self.ctl.links["a"].refresh_labels()
        self.gesture(end=False)
        self.assertNotEqual(self.ring.labels[0][0], "B")
        self.devs["a"].simulate_layer(1)
        self.deliver()
        self.assertEqual(self.ring.labels[0][0], "B")
        self.assertEqual(self.ring.shown_layer, 1)

    def test_hu7_reload_keeps_a_held_rings_size_and_trackball_off_closes_it(self):
        """Finding HU-7."""
        self.make(hud.HudSettings(size=700))
        self.devs["a"].simulate_auto_gestures(cc.AUTO_ON)
        self.deliver()
        self.assertEqual(self.ring.ring_size, 700)
        self.ctl.apply_settings(hud.HudSettings(size=360))  # another file in the folder changed
        self.assertEqual(self.ring.ring_size, 700)
        self.ctl.apply_settings(hud.HudSettings(trackball_on=False))
        self.assertTrue(spin_until(lambda: not self.ring.isVisible(), hud.FADE_MS + 2000))

    def test_hu8_picture_panel_near_the_right_edge(self):
        """Finding HU-8: with the picture the ring missed the pointer near the edge."""
        self.make(hud.HudSettings(delay_ms=0, buttons="picture"))
        # near the edge, with room for the ring itself (its radius is 180) but not the panel
        self.ctl.cursor.pos = QPoint(self.ring.screen().geometry().right() - 200, 300)
        self.gesture(end=False)
        self.assertTrue(spin_until(self.ring.isVisible))
        self.assertTrue(self.ring.panel_left)
        centre = self.ring.x() + self.ring.ring_x() + self.ring.ring_size // 2
        self.assertLessEqual(abs(centre - self.ctl.cursor.pos.x()), 2)

    def test_hu9_old_reader_doesnt_end_the_new_lease(self):
        """Finding HU-9: a reader still on its way out (hidapi) ended the lease just asked for."""
        self.make()

        class Old:
            link = hud.DeviceLink(MockPloopyDevice(model=MODEL_NANO2), "a")

            @staticmethod
            def isFinished():  # noqa: N802 (Qt)
                return False

        self.ctl._stopping = [Old]
        self.ctl.links.pop("a")
        self.ctl.scan()  # opened again
        self.assertTrue(Old.link.keep_lease)

    def test_hu12_another_trackballs_long_flicks(self):
        """Finding HU-12: a waiting trackball's ring showed the other one's long flicks."""
        self.make(keys=("a", "b"), more_settings=True)
        m = LongFlicks(on=True, limit=100)
        m.keys[0] = [0x04] + [0] * 7
        cc.CustomChannelClient(self.devs["a"].xfer).write_long(m)
        self.ctl.links["a"].refresh_labels()
        self.devs["a"].simulate_auto_gestures(cc.AUTO_ON)
        self.deliver("a")
        self.assertTrue(self.ring.long_labels)
        self.devs["b"].simulate_auto_gestures(cc.AUTO_ON)
        self.deliver("b")
        self.devs["a"].simulate_auto_gestures(cc.AUTO_OFF)
        self.deliver("a")  # B's turn
        self.assertIs(self.ctl._held, self.ctl.links["b"])
        self.assertEqual(self.ring.long_labels, [])


class ReviewOtherTests(unittest.TestCase):
    def test_hu2_started_programs_get_the_environment_as_it_was(self):
        """Finding HU-2: Kloopy started from the guide's tray became a layer surface too."""
        with mock.patch.dict(os.environ, {"QT_QPA_PLATFORM": "wayland"}, clear=False), \
             mock.patch.object(platform_support, "_OWN_ENV", {}):
            os.environ.pop("QT_WAYLAND_SHELL_INTEGRATION", None)
            platform_support.set_own_env("QT_WAYLAND_SHELL_INTEGRATION", "layer-shell")
            platform_support.set_own_env("QT_QPA_PLATFORM", "xcb")
            self.assertEqual(os.environ["QT_WAYLAND_SHELL_INTEGRATION"], "layer-shell")  # for the guide
            with mock.patch.object(platform_support.subprocess, "Popen") as popen:
                platform_support.start_detached(["kloopy"])
            env = popen.call_args.kwargs["env"]
            self.assertNotIn("QT_WAYLAND_SHELL_INTEGRATION", env)
            self.assertEqual(env["QT_QPA_PLATFORM"], "wayland")
            os.environ.pop("QT_WAYLAND_SHELL_INTEGRATION", None)

    def test_hu2_nothing_changed_inherits(self):
        with mock.patch.object(platform_support, "_OWN_ENV", {}), \
             mock.patch.object(platform_support.subprocess, "Popen") as popen:
            platform_support.start_detached(["kloopy"])
        self.assertIsNone(popen.call_args.kwargs["env"])

    def test_hu5_settings_for_with_one_trackball_of_its_own(self):
        """Finding HU-5: with one trackball that has own values, changes had no effect on it."""
        from kloopy.hud_settings_dialog import HudSettingsDialog
        with tempfile.TemporaryDirectory() as tmp, \
             mock.patch.object(platform_support, "autostart_enabled", return_value=False), \
             mock.patch.object(platform_support, "hud_window_mode", return_value="window"):
            path = Path(tmp) / "hud.json"
            hud.save_settings(hud.HudSettings(trackballs={"SER": {"size": 300}}), path)
            d = HudSettingsDialog(settings_path=path, running=lambda: True, start=lambda: None,
                                  trackballs=lambda s: [("SER", "Desk (A+)")])
            self.assertTrue(d._form.isRowVisible(d._for_row))

    def test_hu10_kwin_script_always_unloaded(self):
        """Finding HU-10: the script stayed when it wasn't known to be loaded."""
        c = hud.KWinCursor.__new__(hud.KWinCursor)
        c.ok, c._loaded, c._script = True, False, None
        c._kwin = mock.Mock()
        for name in ("_timeout", "_bus"):
            setattr(c, name, mock.Mock())
        try:
            c.stop()
        except Exception:
            pass
        c._kwin.call.assert_any_call("unloadScript", hud.KWinCursor.PLUGIN)

    def test_hu11_infinite_numbers_load(self):
        """Finding HU-11: {"size": 1e999} crashed loading."""
        for text in ('{"size": 1e999}', '{"delay_ms": -1e999}', '{"copied_message_ms": 1e999}',
                     '{"trackballs": {"a": {"size": 1e999}}}', '{"opacity": NaN}'):
            with self.subTest(text=text), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "hud.json"
                path.write_text(text, encoding="utf-8")
                s = hud.load_settings(path)
                self.assertIsInstance(s.size, int)
                self.assertEqual(s.trackballs.get("a", {}).get("size", 360), 360)


if __name__ == "__main__":
    unittest.main()
