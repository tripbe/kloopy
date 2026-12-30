"""On-screen gesture guide (kloopy/hud.py) with the mock trackball: no hardware, offscreen."""
from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tests_support import qt_app  # noqa: E402
from PyQt6.QtCore import QPoint  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from kloopy import hud, hud_settings, platform_support  # noqa: E402
from kloopy import hud_link  # noqa: E402
from kloopy import custom_channel as cc  # noqa: E402
from kloopy.custom_channel import GESTURE_NONE  # noqa: E402
from kloopy.devices import MODEL_NANO2  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402

app = qt_app()
from unittest import mock  # noqa: E402

from kloopy import keycodes  # noqa: E402


# The labels asserted below are the KDE names; Windows and macOS show their own (keycodes.py)
_kde_names = [mock.patch.object(keycodes, "_IS_WINDOWS", False), mock.patch.object(keycodes, "_IS_MACOS", False)]


def tearDownModule():
    for p in _kde_names:
        p.stop()


def spin(ms: int) -> None:
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)


def spin_until(cond, ms: int) -> bool:
    """Process events until cond() is true or ms have passed (slow CI machines)."""
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.005)
    return cond()


def setUpModule():
    """KDE's names on every system, and never the user's own action names: the guide reads
    them from the settings folder."""
    for p in _kde_names:
        p.start()
    patch = mock.patch("kloopy.macros.load_action_names", lambda base_dir=None: {})
    patch.start()
    unittest.addModuleCleanup(patch.stop)
    patch = mock.patch("kloopy.macros.load_layer_action_names", lambda model_id, base_dir=None, serial="": {})
    patch.start()
    unittest.addModuleCleanup(patch.stop)


class FakeCursor:
    def __init__(self, pos=QPoint(400, 300)):
        self.pos = pos
        self.requests = 0

    def request(self, callback):
        self.requests += 1
        callback(self.pos)


class HudTests(unittest.TestCase):
    def setUp(self):
        self.dev = MockPloopyDevice(model=MODEL_NANO2)
        self._macro_names = hud_link.load_macro_names
        hud_link.load_macro_names = lambda model_id, serial="": {}  # never the user's own names
        self.ring = hud.GestureRing("window", 300)
        self.cursor = FakeCursor()

        def open_devices(known):
            if "mock" in known:
                return []
            link = hud.DeviceLink(self.dev, "mock")
            if link.start():
                return [link]
            known["mock"] = None
            return []

        self.ctl = hud.HudController(self.ring, self.cursor, hud.HudSettings(delay_ms=0),
                                     open_devices=open_devices, present_keys=lambda: {"mock"})
        self.ctl.scan()

    def tearDown(self):
        hud_link.load_macro_names = self._macro_names
        self.ctl.stop()
        self.ring.deleteLater()

    def test_long_gesture_shows_highlights_and_fades(self):
        self.assertIn("mock", self.ctl.links)
        self.assertEqual(self.ctl.links["mock"].labels[0], ("Next Desktop", "Ctrl+Meta+Right"))
        self.dev.simulate_gesture([(10, 0, GESTURE_NONE), (80, 5, 0)], fired=0)
        # deliver only start + moves first: END is held back to look at the open ring
        events = self.ctl.links["mock"].poll()
        for ev in events[:-1]:
            self.ctl.handle(self.ctl.links["mock"], ev)
        spin(30)
        self.assertTrue(self.ring.isVisible())
        self.assertEqual(self.ring.hot, 0)
        self.assertEqual(self.ring.vector, (80, 5))
        self.assertEqual(self.cursor.requests, 1)
        self.ring.grab()  # paints without errors
        self.ctl.handle(self.ctl.links["mock"], events[-1])
        self.assertEqual(self.ring.fired, 0)
        # the fade takes FLASH_MS + FADE_MS; allow a slow machine a few seconds more
        self.assertTrue(spin_until(lambda: not self.ring.isVisible(), hud.FLASH_MS + hud.FADE_MS + 3000))

    def test_polls_slowly_while_idle(self):
        self.assertEqual(self.ctl._poll.interval(), hud.IDLE_POLL_MS)
        self.dev.simulate_gesture([(60, 0, 0)])
        ends = [e for e in self.dev._events if e[2] == cc.EVT_GESTURE_END]
        for e in ends:
            self.dev._events.remove(e)
        self.ctl.poll()
        self.assertEqual(self.ctl._poll.interval(), hud.POLL_MS)  # during the gesture
        self.dev._events.extend(ends)
        self.ctl.poll()
        self.assertEqual(self.ctl._poll.interval(), hud.IDLE_POLL_MS)

    def test_status_only_when_it_changes(self):
        seen = []
        self.ctl.status.connect(seen.append)
        self.ctl.scan()
        self.ctl.scan()
        self.assertEqual(seen, [])  # setUp's scan already said "1 trackball(s)"
        self.ctl.links.clear()
        self.ctl.links["mock"] = None
        self.ctl.scan()
        self.assertEqual(seen, ["0 trackball(s) with gesture events"])

    def test_quick_gesture_never_shows(self):
        self.ctl.apply_settings(hud.HudSettings(delay_ms=500))
        self.dev.simulate_gesture([(80, 0, 0)], fired=0)
        self.ctl.poll()
        spin(600)
        self.assertFalse(self.ring.isVisible())

    def test_disabled_shows_nothing(self):
        self.ctl.apply_settings(hud.HudSettings(enabled=False, delay_ms=0))
        self.dev.simulate_gesture([(80, 0, 0)])  # no END yet
        self.dev._events.pop()
        self.ctl.poll()
        spin(30)
        self.assertFalse(self.ring.isVisible())

    def test_short_press_fades_without_flash(self):
        self.dev.simulate_gesture([(3, 0, GESTURE_NONE)], fired=GESTURE_NONE)
        self.ctl.poll()
        spin(30)
        self.assertEqual(self.ring.fired, GESTURE_NONE)

    def test_four_way_shows_four_directions(self):
        from kloopy.custom_channel import CustomChannelClient

        client = CustomChannelClient(self.dev.xfer)
        g = client.read_gestures()
        g.four_way_only = True
        client.write_gestures(g)
        link = self.ctl.links["mock"]
        link.refresh_labels()
        self.assertTrue(link.four_way)
        self.dev.simulate_gesture([(80, 0, 0)])
        self.dev._events.pop()  # no END: the ring stays open
        self.ctl.poll()
        self.assertEqual(self.ring.directions(), [0, 2, 4, 6])

    def test_firmware_without_events_is_skipped(self):
        dev = MockPloopyDevice(model=MODEL_NANO2)
        dev.events_supported = False
        self.assertFalse(hud.DeviceLink(dev, "old").start())

    def test_lost_trackball_is_dropped(self):
        link = self.ctl.links["mock"]

        def broken():
            raise OSError("gone")

        link.device.read_event = broken
        self.ctl.poll()
        self.assertNotIn("mock", self.ctl.links)


class HudSettingsTests(unittest.TestCase):
    def test_roundtrip_and_limits(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "hud.json"
            self.assertEqual(hud.load_settings(path), hud.HudSettings())  # missing file
            hud.save_settings(hud.HudSettings(enabled=False, delay_ms=400, size=500, position="center"), path)
            s = hud.load_settings(path)
            self.assertEqual((s.enabled, s.delay_ms, s.size, s.position), (False, 400, 500, "center"))
            path.write_text('{"delay_ms": 99999, "size": 5, "position": "moon", "enabled": "yes"}')
            s = hud.load_settings(path)
            self.assertEqual((s.enabled, s.delay_ms, s.size, s.position), (True, 2000, 200, "pointer"))
            path.write_text("not json")
            self.assertEqual(hud.load_settings(path), hud.HudSettings())

    def test_labels(self):
        self.assertEqual(hud.gesture_label(0), ("", ""))
        self.assertEqual(hud.gesture_label(0x00AE), ("Play / Pause", ""))
        self.assertEqual(hud.gesture_label(0x0106), ("Copy", "Ctrl+C"))
        names = {0: "Clone + vibe", 1: "  "}
        self.assertEqual(hud.gesture_label(0x7700, names), ("Clone + vibe", "Macro 0"))
        self.assertEqual(hud.gesture_label(0x7701, names), ("Macro 1", ""))  # blank name
        self.assertEqual(hud.gesture_label(0x7700), ("Macro 0", ""))

    def test_window_mode_offscreen(self):
        self.assertEqual(platform_support.hud_window_mode(), "window")


if __name__ == "__main__":
    unittest.main()


class HudTrayAndPanelTests(unittest.TestCase):
    def setUp(self):
        from unittest import mock
        self.patch = mock.patch.multiple(keycodes, _IS_WINDOWS=False, _IS_MACOS=False)
        self.patch.start()
        self.dev = MockPloopyDevice(model=MODEL_NANO2)
        self._macro_names = hud_link.load_macro_names
        hud_link.load_macro_names = lambda model_id, serial="": {}
        self.ring = hud.GestureRing("window", 300)

        def open_devices(known):
            if "mock" in known:
                return []
            link = hud.DeviceLink(self.dev, "mock")
            return [link] if link.start() else []

        self.opened = 0
        orig = open_devices

        def counting(known):
            self.opened += 1
            return orig(known)

        self.ctl = hud.HudController(self.ring, FakeCursor(), hud.HudSettings(delay_ms=0, buttons="gestures", size=300),
                                     open_devices=counting, present_keys=lambda: {"mock"})
        self.ctl.start()

    def tearDown(self):
        hud_link.load_macro_names = self._macro_names
        self.ctl.stop()
        self.ring.deleteLater()
        self.patch.stop()

    def test_settings_roundtrip(self):
        s = hud.HudSettings.from_dict({"show_icon": False, "buttons": "gestures"})
        self.assertEqual((s.show_icon, s.buttons), (False, "gestures"))
        bad = hud.HudSettings.from_dict({"show_icon": "yes", "buttons": "always"})
        self.assertEqual((bad.show_icon, bad.buttons), (True, "off"))

    def test_button_panel_while_a_gesture_is_held(self):
        self.dev.simulate_gesture([(60, 0, 0)])
        self.dev._events = [e for e in self.dev._events if e[2] != cc.EVT_GESTURE_END]
        self.ctl.poll()
        self.assertEqual(len(self.ring.buttons), 1)  # the Nano 2's one button
        button, action, _keys = self.ring.buttons[0]
        self.assertTrue(button.startswith("#1 "))
        self.assertTrue(action)
        self.assertEqual(self.ring.width(), self.ring.ring_size + self.ring.panel_width())
        self.ring.grab()  # paints the panel
        # near the right edge of the screen the panel goes left of the ring
        geo = self.ring.screen().geometry()
        self.ring.show_at(geo.topRight() + QPoint(-10, 200))
        self.assertTrue(self.ring.panel_left)
        self.ring.show_at(geo.center())
        self.assertFalse(self.ring.panel_left)

    def test_panel_off(self):
        s = hud.HudSettings(delay_ms=0, buttons="off")
        self.ctl.apply_settings(s)
        self.dev.simulate_gesture([(60, 0, 0)])
        self.ctl.poll()
        self.assertEqual(self.ring.buttons, [])
        self.assertEqual(self.ring.width(), self.ring.height())

    def test_pause_releases_the_trackball(self):
        self.assertTrue(self.ctl.links)
        self.ctl.apply_settings(hud.HudSettings(enabled=False))
        self.assertEqual(self.ctl.links, {})          # closed: no lease, no events
        self.assertFalse(self.ctl._renew.isActive())
        before = self.opened
        self.ctl.apply_settings(hud.HudSettings(enabled=True))
        self.assertGreater(self.opened, before)        # opened again
        self.assertTrue(self.ctl._renew.isActive())

    def test_tray(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "hud.json"
            tray = hud.HudTray(self.ctl, path, QApplication.instance())
            self.assertFalse(tray.act_show.isChecked())
            self.assertEqual(tray.act_show.text(), "Pause the gesture guide")
            tray.act_show.setChecked(True)                 # Pause from the menu: in memory only
            self.assertFalse(path.exists())                # nothing saved: the guide doesn't quit
            self.assertTrue(self.ctl.suspended)
            self.assertEqual(self.ctl.links, {})
            self.assertIn("paused", tray.icon.toolTip())
            self.assertEqual(tray.icon.icon().cacheKey(), tray._icon_paused.cacheKey())  # greyed
            tray.act_show.setChecked(False)
            self.assertFalse(self.ctl.suspended)
            self.assertTrue(self.ctl.links)
            self.assertIn("1 trackball with gesture events", tray.icon.toolTip())
            self.ctl.live_count = 0
            self.assertIn("no trackball", tray.tooltip(self.ctl.settings))
            self.ctl.apply_settings(hud.HudSettings(show_icon=False))
            self.assertFalse(tray.icon.isVisible())
            tray.open_settings()
            self.assertTrue(tray._dialog.isVisible())
            tray._dialog.close()
            from PyQt6.QtCore import QCoreApplication, QEvent
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)  # deleted now
            self.assertIsNone(tray._dialog)
            tray.open_settings()  # a second time: crashed the guide before (deleted object)
            self.assertTrue(tray._dialog.isVisible())
            tray._dialog.close()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


class GuideModeAndStartTests(unittest.TestCase):
    def test_window_mode_choice(self):
        from unittest import mock
        ps = platform_support
        with mock.patch.object(ps, "wayland_session", lambda: True), \
             mock.patch.dict(os.environ, {"DISPLAY": ":0"}):
            with mock.patch.object(ps, "layer_shell_available", lambda: True):
                self.assertEqual(ps.hud_window_mode(), "layer-shell")
            with mock.patch.object(ps, "layer_shell_available", lambda: False):
                with mock.patch.object(ps, "desktop", lambda: "kde"):
                    self.assertEqual(ps.hud_window_mode(), "xwayland")  # e.g. the AppImage
                with mock.patch.object(ps, "desktop", lambda: "gnome"):
                    self.assertEqual(ps.hud_window_mode(), "plain")
        with mock.patch.object(ps, "wayland_session", lambda: True), \
             mock.patch.object(ps, "layer_shell_available", lambda: False), \
             mock.patch.object(ps, "desktop", lambda: "kde"), \
             mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(ps.hud_window_mode(), "plain")  # no XWayland
        with mock.patch.object(ps, "wayland_session", lambda: False):
            self.assertEqual(ps.hud_window_mode(), "window")

    def test_xwayland_ring_is_placed_like_a_window(self):
        ring = hud.GestureRing("xwayland", 300)
        try:
            ring.show_at(QPoint(500, 400))
            self.assertIsNone(ring.layer)
            self.assertEqual(ring.pos(), QPoint(350, 250))
        finally:
            ring.deleteLater()

    def test_kloopy_starts_the_guide_once(self):
        from unittest import mock
        from kloopy import hud_settings_dialog
        from kloopy.main_window import MainWindow
        from kloopy.profiles import ProfileStore
        started = []
        with tempfile.TemporaryDirectory() as tmp, \
             mock.patch.object(platform_support, "start_detached", started.append), \
             mock.patch.object(platform_support, "hud_command", lambda: ["kloopy", "--hud"]), \
             mock.patch.object(hud, "settings_path", lambda: Path(tmp) / "hud.json"), \
             mock.patch.object(hud_settings, "settings_path", lambda: Path(tmp) / "hud.json"):
            win = MainWindow(device=MockPloopyDevice(model=MODEL_NANO2), store=ProfileStore(Path(tmp)))
            win.set_guide_on_quit("keep")  # closing it must not ask here
            try:
                self.assertEqual(started, [])  # offline preview: never
                with mock.patch.object(hud, "load_settings", lambda *a: hud.HudSettings()), \
                     mock.patch.object(hud_settings_dialog, "guide_running", lambda: False), \
                     mock.patch.object(platform_support, "has_screen", lambda: False):
                    win._maybe_start_guide()  # tests, screenshots: an invisible guide would block the real one
                self.assertEqual(started, [])
                win._guide_start_tried = False
                screen = mock.patch.object(platform_support, "has_screen", lambda: True)
                screen.start()
                self.addCleanup(screen.stop)
                with mock.patch.object(hud, "load_settings", lambda *a: hud.HudSettings()), \
                     mock.patch.object(hud_settings_dialog, "guide_running", lambda: False):
                    win._maybe_start_guide()
                    win._maybe_start_guide()  # once per session
                self.assertEqual(started, [["kloopy", "--hud"]])
                self.assertTrue((Path(tmp) / "hud.json").exists())  # the choice is on record
                win._guide_start_tried = False
                with mock.patch.object(hud, "load_settings", lambda *a: hud.HudSettings(enabled=False)), \
                     mock.patch.object(hud_settings_dialog, "guide_running", lambda: False):
                    win._maybe_start_guide()  # switched off
                win._guide_start_tried = False
                with mock.patch.object(hud, "load_settings", lambda *a: hud.HudSettings()), \
                     mock.patch.object(hud_settings_dialog, "guide_running", lambda: True):
                    win._maybe_start_guide()  # already running
                self.assertEqual(len(started), 1)
            finally:
                win.close()
                win.deleteLater()


class KWinCursorTests(unittest.TestCase):
    """The KWin script is loaded once and kept; each gesture only triggers its shortcut."""

    class FakeIface:
        def __init__(self):
            self.calls = []

        def call(self, *args):
            self.calls.append(args)

    def _cursor(self):
        from PyQt6.QtCore import QObject, QTimer
        c = hud.KWinCursor.__new__(hud.KWinCursor)
        QObject.__init__(c)
        c.ok, c._loaded, c._callback = True, False, None
        c._kwin, c._accel = self.FakeIface(), self.FakeIface()
        c._script = None
        c._timeout = QTimer(c)
        c._timeout.setSingleShot(True)
        c._timeout.timeout.connect(c._no_answer)
        return c

    @unittest.skipUnless(os.name == "posix", "KDE")
    def test_the_script_is_private_and_removed(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": tmp}):
            folder, victim = Path(tmp) / "kloopy", Path(tmp) / "victim"
            folder.mkdir()
            victim.write_text("mine")
            (folder / "hud_cursor.js").symlink_to(victim)
            c = self._cursor()
            c._script = hud.KWinCursor._write_script("org.kloopy.Hud.p1")
            self.assertEqual(c._script, folder / "hud_cursor.js")
            self.assertFalse(c._script.is_symlink())
            self.assertEqual((folder.stat().st_mode & 0o777, c._script.stat().st_mode & 0o777), (0o700, 0o600))
            self.assertIn('callDBus("org.kloopy.Hud.p1"', c._script.read_text())
            self.assertEqual(victim.read_text(), "mine")
            c.stop()
            self.assertEqual(list(folder.iterdir()), [])

    def test_no_load_per_gesture(self):
        c = self._cursor()
        got = []
        for _ in range(3):
            c.request(got.append)
            c.deliver(QPoint(1, 2))
        loads = [a for a in c._kwin.calls if a[0] == "loadScript"]
        self.assertEqual(len(loads), 1)                       # once, not per gesture
        self.assertFalse(any(a[0] == "unloadScript" for a in c._kwin.calls[1:]))
        self.assertEqual([a[0] for a in c._accel.calls], ["invokeShortcut"] * 3)
        self.assertEqual(got, [QPoint(1, 2)] * 3)

    def test_reload_after_no_answer_and_unload_on_stop(self):
        c = self._cursor()
        got = []
        c.request(got.append)
        c._no_answer()                                         # e.g. KWin restarted
        self.assertEqual(got, [None])
        c.request(got.append)
        self.assertEqual(len([a for a in c._kwin.calls if a[0] == "loadScript"]), 2)
        c.deliver(QPoint(3, 4))
        c.stop()
        self.assertEqual(c._kwin.calls[-1], ("unloadScript", hud.KWinCursor.PLUGIN))
        self.assertFalse(c._loaded)


class XWaylandMappingTests(unittest.TestCase):
    def test_kwin_position_onto_xcb_screens(self):
        from PyQt6.QtCore import QRect

        class S:
            def __init__(self, rect, dpr):
                self.r, self.d = rect, dpr

            def geometry(self):
                return self.r

            def devicePixelRatio(self):
                return self.d

        # measured on KDE: XWayland scale 1.6; a 3440x1440 monitor at 0,0, the 1.6x laptop right of it
        screens = [S(QRect(0, 0, 3453, 1446), 1.59375), S(QRect(5504, 0, 1807, 1129), 1.59375)]
        on_monitor = hud.kwin_to_xwayland(QPoint(1720, 720), 1.6, screens)
        self.assertTrue(screens[0].geometry().contains(on_monitor))
        on_laptop = hud.kwin_to_xwayland(QPoint(4340, 562), 1.6, screens)
        self.assertTrue(screens[1].geometry().contains(on_laptop))
        # "scaled by the system": scale 1 and dpr 1 change nothing
        self.assertEqual(hud.kwin_to_xwayland(QPoint(10, 20), 1.0, [S(QRect(0, 0, 100, 100), 1.0)]), QPoint(10, 20))


class ReaderThreadTests(unittest.TestCase):
    """Real trackballs: a reader thread owns the device and waits for events (no polling)."""

    class WaitingMock(MockPloopyDevice):
        can_wake = False

        def wait_event(self, timeout_s, wake_fd=None):
            end = time.monotonic() + min(timeout_s, 0.05)
            while time.monotonic() < end:
                r = self.read_event()
                if r is not None:
                    return r
                time.sleep(0.005)
            return None

    def _wait_for(self, cond, ms=3000):
        from PyQt6.QtTest import QTest
        end = time.monotonic() + ms / 1000
        while not cond() and time.monotonic() < end:
            QTest.qWait(20)
        return cond()

    def test_events_arrive_through_the_thread_and_stop_releases(self):
        from unittest import mock
        dev = self.WaitingMock(model=MODEL_NANO2)
        ring = hud.GestureRing("window", 300)
        hud_load = hud_link.load_macro_names
        hud_link.load_macro_names = lambda model_id, serial="": {}

        def open_devices(known):
            if "mock" in known:
                return []
            link = hud.DeviceLink(dev, "mock")
            return [link] if link.start() else []

        ctl = hud.HudController(ring, FakeCursor(), hud.HudSettings(delay_ms=0),
                                open_devices=open_devices, present_keys=lambda: {"mock"})
        try:
            with mock.patch.object(hud_link, "RENEW_MS", 200):
                ctl.start()
                self.assertIn("mock", ctl.readers)
                self.assertFalse(ctl._poll.isActive())    # nothing polls
                self.assertFalse(ctl._renew.isActive())
                got = []
                orig = ctl.handle
                # each renewal is answered with the mode, too
                ctl.handle = lambda link, ev: (ev.kind != cc.EVT_GESTURE_AUTO and got.append(ev.kind), orig(link, ev))
                dev.simulate_gesture([(60, 0, 0)])
                self.assertTrue(self._wait_for(lambda: len(got) == 3), "the events reached the controller")
                self.assertEqual(got, [cc.EVT_GESTURE_START, cc.EVT_GESTURE_MOVE, cc.EVT_GESTURE_END])
                lease_before = dev._events_until
                self.assertTrue(self._wait_for(lambda: dev._events_until > lease_before))  # renewed in the thread
                # renewing doesn't re-read the button map; a gesture start does (when stale)
                reads = []
                orig_read = dev.read_keymap_buffer
                dev.read_keymap_buffer = lambda: (reads.append(1), orig_read())[1]
                renewed = dev._events_until
                self.assertTrue(self._wait_for(lambda: dev._events_until > renewed))
                self.assertEqual(reads, [])
                ctl.readers["mock"].link.labels_at = 0.0  # stale
                dev.simulate_gesture([(60, 0, 0)])
                self.assertTrue(self._wait_for(lambda: reads == [1]))
            reader = ctl.readers["mock"]
            ctl.stop(wait=True)
            self.assertTrue(reader.isFinished())
            self.assertEqual(dev._events_until, 0.0)          # lease released from the owning thread
        finally:
            hud_link.load_macro_names = hud_load
            ring.deleteLater()

    def test_lost_device_is_dropped(self):
        dev = self.WaitingMock(model=MODEL_NANO2)
        ring = hud.GestureRing("window", 300)

        def open_devices(known):
            if "mock" in known:
                return []
            link = hud.DeviceLink(dev, "mock")
            return [link] if link.start() else []

        ctl = hud.HudController(ring, FakeCursor(), hud.HudSettings(delay_ms=0),
                                open_devices=open_devices, present_keys=lambda: {"mock"})
        try:
            ctl.start()

            def boom(*a, **k):
                raise OSError("unplugged")
            dev.wait_event = boom
            self.assertTrue(self._wait_for(lambda: "mock" not in ctl.links))
            self.assertNotIn("mock", ctl.readers)
        finally:
            ctl.stop(wait=True)
            ring.deleteLater()

    @unittest.skipIf(sys.platform == "win32", "hidraw is Linux only; select() on Windows takes sockets, not pipes")
    def test_hidraw_wait_can_be_woken(self):
        import os as _os
        import select
        r, w = _os.pipe()
        a, b = _os.pipe()  # stands in for the hidraw fd
        try:
            t = hid_transport_like(a)
            start = time.monotonic()
            _os.write(w, b"x")
            self.assertIsNone(t.read(5.0, r))              # woken at once, no report
            self.assertLess(time.monotonic() - start, 1.0)
        finally:
            for fd in (r, w, a, b):
                _os.close(fd)


def hid_transport_like(fd):
    from kloopy.hid_device import _HidrawTransport
    t = _HidrawTransport.__new__(_HidrawTransport)
    t._fd = fd
    return t


class GestureLogTests(unittest.TestCase):
    def test_one_line_per_gesture_with_the_reason(self):
        dev = MockPloopyDevice(model=MODEL_NANO2)
        ring = hud.GestureRing("window", 300)

        def open_devices(known):
            if "mock" in known:
                return []
            link = hud.DeviceLink(dev, "mock")
            return [link] if link.start() else []

        ctl = hud.HudController(ring, FakeCursor(), hud.HudSettings(delay_ms=250),
                                open_devices=open_devices, present_keys=lambda: {"mock"})
        ctl.start()
        try:
            with self.assertLogs("kloopy.hud", level="INFO") as logs:
                dev.simulate_gesture([(60, 0, 0)])
                ctl.poll()  # START, MOVE and END together: quicker than the delay
            line = [m for m in logs.output if "Gesture of" in m][-1]
            self.assertIn("ring not shown (ended before the 250 ms delay)", line)
        finally:
            ctl.stop()
            ring.deleteLater()


class SettingsWindowProcessTests(unittest.TestCase):
    """In layer-shell mode the tray opens the settings as a process of their own, or the
    dialog would become an unplaced layer-shell surface too (full screen on KDE)."""

    def test_layer_shell_opens_a_separate_process(self):
        from unittest import mock
        ring = hud.GestureRing("window", 300)
        ctl = hud.HudController(ring, FakeCursor(), hud.HudSettings(), open_devices=lambda k: [],
                                present_keys=lambda: set())
        started = []
        try:
            with tempfile.TemporaryDirectory() as tmp, \
                 mock.patch.object(platform_support, "start_detached", started.append), \
                 mock.patch.object(platform_support, "hud_settings_command", lambda: ["kloopy", "--hud-settings"]):
                tray = hud.HudTray(ctl, Path(tmp) / "hud.json", QApplication.instance(), "layer-shell")
                tray.open_settings()
                self.assertEqual(started, [["kloopy", "--hud-settings"]])
                self.assertIsNone(tray._dialog)                  # nothing opened in this process
                other = hud.HudTray(ctl, Path(tmp) / "hud.json", QApplication.instance(), "window")
                other.open_settings()
                self.assertEqual(len(started), 1)                # elsewhere: in this process
                self.assertTrue(other._dialog.isVisible())
                other._dialog.close()
        finally:
            ring.deleteLater()

    def test_commands(self):
        self.assertEqual(platform_support.hud_command()[-1], "--hud")
        self.assertEqual(platform_support.hud_settings_command()[-1], "--hud-settings")
        self.assertEqual(platform_support.hud_settings_command()[:-1], platform_support.hud_command()[:-1])


class SettingsProcessEnvTests(unittest.TestCase):
    def test_settings_process_drops_the_layer_shell_setting(self):
        """The guide's child inherits QT_WAYLAND_SHELL_INTEGRATION=layer-shell; the settings
        process must clear it before its QApplication, or it is a layer surface again."""
        from unittest import mock
        from kloopy import app as kapp
        seen = {}

        class FakeDialog:
            def __init__(self, *a, **k):
                seen["env"] = os.environ.get("QT_WAYLAND_SHELL_INTEGRATION")

            def exec(self):
                return 0

        with mock.patch.dict(os.environ, {"QT_WAYLAND_SHELL_INTEGRATION": "layer-shell"}), \
             mock.patch("kloopy.hud_settings_dialog.HudSettingsDialog", FakeDialog), \
             mock.patch("PyQt6.QtWidgets.QApplication", lambda *a: mock.MagicMock()), \
             mock.patch("kloopy.hud.instance_name", lambda: f"kloopy-test-{os.getpid()}"):
            self.assertEqual(kapp.run_hud_settings([]), 0)
        self.assertIsNone(seen["env"])


class GuideLoggingTests(unittest.TestCase):
    """Quiet by default; a debug log file only in debug mode."""

    def setUp(self):
        import logging
        root = logging.getLogger()
        self._level, self._handlers = root.level, list(root.handlers)

    def tearDown(self):
        import logging
        hud.configure_logging(False)
        root = logging.getLogger()
        for h in list(root.handlers):
            if h not in self._handlers:
                root.removeHandler(h)
        root.setLevel(self._level)

    def test_debug_log_file_only_in_debug_mode(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"KLOOPY_DEBUG": ""}):
            folder = Path(tmp)
            self.assertIsNone(hud.configure_logging(False, folder))
            hud.log.info("not written")
            self.assertFalse((folder / hud.LOG_FILE).exists())
            path = hud.configure_logging(True, folder)
            self.assertEqual(path, folder / hud.LOG_FILE)
            hud.log.info("Gesture of 120 ms, direction 2: ring shown")
            hud.configure_logging(False, folder)              # switched off: the file is closed
            hud.log.info("after switching off")
            text = (folder / hud.LOG_FILE).read_text(encoding="utf-8")
            self.assertIn("ring shown", text)
            self.assertNotIn("after switching off", text)
            with mock.patch.dict(os.environ, {"KLOOPY_DEBUG": "1"}):
                self.assertIsNotNone(hud.configure_logging(False, folder))  # the variable forces it
            hud.configure_logging(False, folder)  # close hud.log: Windows can't delete an open file

    def test_setting_roundtrip(self):
        self.assertTrue(hud.HudSettings.from_dict({"debug": True}).debug)
        self.assertFalse(hud.HudSettings.from_dict({"debug": "yes"}).debug)


class GuideLookTests(unittest.TestCase):
    """Ring styles, the layer colour, wheel rows and the layer on the tray icon."""

    def setUp(self):
        from unittest import mock
        self.patches = [mock.patch.object(hud_link, "load_macro_names", lambda m, serial="": {}),
                        mock.patch.object(hud_link, "load_layer_names", lambda m, serial="": {1: "Browsing"})]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def test_settings(self):
        s = hud.HudSettings.from_dict({"style": "labels", "offset": "above", "text_size": 300,
                                       "show_keys": False, "layer_border": False, "tray_layer": False})
        self.assertEqual((s.style, s.offset, s.text_size, s.show_keys, s.layer_border, s.tray_layer),
                         ("labels", "above", 150, False, False, False))
        bad = hud.HudSettings.from_dict({"style": "fancy", "offset": "up", "text_size": "big"})
        self.assertEqual((bad.style, bad.offset, bad.text_size), ("disc", "center", 100))

    def test_offset_moves_the_ring_off_the_pointer(self):
        ring = hud.GestureRing("window", 300)
        try:
            ring.apply_look(hud.HudSettings(size=300, offset="center"))
            ring.show_at(QPoint(700, 500))
            centred = ring.pos()
            ring.apply_look(hud.HudSettings(size=300, offset="above"))
            ring.show_at(QPoint(700, 500))
            self.assertEqual(ring.pos().x(), centred.x())
            self.assertLess(ring.pos().y(), centred.y())
            self.assertLessEqual(ring.pos().y() + 300, 500)  # the ring clears the pointer
        finally:
            ring.deleteLater()

    def test_layer_colour_and_wheel_rows_on_the_aplus(self):
        from kloopy.devices import MODELS_BY_ID
        dev = MockPloopyDevice(model=MODELS_BY_ID["aplus"], simulate_custom_firmware=True)
        link = hud.DeviceLink(dev, "a")
        self.assertTrue(link.start())
        self.assertTrue(link.layer_color(0).startswith("#"))   # from its LED settings
        rows = link.buttons_for(0)
        self.assertEqual([r[0] for r in rows[-2:]], ["Left wheel (turn)", "Right wheel (turn)"])
        nano = hud.DeviceLink(MockPloopyDevice(model=MODEL_NANO2), "n")
        self.assertTrue(nano.start())
        self.assertEqual(nano.wheel_rows(0), [])                 # no wheels
        from kloopy.canvas import LAYER_RING_COLORS
        self.assertEqual(nano.layer_color(1), LAYER_RING_COLORS[1].name())  # no LEDs: Kloopy's

    def test_renewal_notices_a_layer_switch_and_the_tray_shows_it(self):
        dev = MockPloopyDevice(model=MODEL_NANO2)
        ring = hud.GestureRing("window", 300)

        def open_devices(known):
            if "mock" in known:
                return []
            link = hud.DeviceLink(dev, "mock")
            return [link] if link.start() else []

        ctl = hud.HudController(ring, FakeCursor(), hud.HudSettings(), open_devices=open_devices,
                                present_keys=lambda: {"mock"})
        seen = []
        ctl.layer_changed.connect(lambda link: seen.append(link.active_layer))
        try:
            with tempfile.TemporaryDirectory() as tmp:
                tray = hud.HudTray(ctl, Path(tmp) / "hud.json", QApplication.instance())
                ctl.start()
                self.assertEqual(seen, [0])                     # announced on start
                self.assertIn("L0", tray.icon.toolTip())
                dev.active_layer = 1
                ctl.renew()
                self.assertEqual(seen, [0, 1])
                self.assertIn("L1 · Browsing", tray.icon.toolTip())
                ctl.renew()
                self.assertEqual(seen, [0, 1])                  # no change, no signal
                ctl.apply_settings(hud.HudSettings(tray_layer=False))
                self.assertEqual(tray.icon.icon().cacheKey(), tray._icon_on.cacheKey())
        finally:
            ctl.stop()
            ring.deleteLater()


class GuidePictureAndMinimalTests(unittest.TestCase):
    def setUp(self):
        from unittest import mock
        self.patches = [mock.patch.object(hud_link, "load_macro_names", lambda m, serial="": {}),
                        mock.patch.object(hud_link, "load_layer_names", lambda m, serial="": {})]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def test_picture_of_the_trackball_beside_the_ring(self):
        from kloopy.devices import MODELS_BY_ID
        for model_id in ("aplus", "nano2", "adept"):
            dev = MockPloopyDevice(model=MODELS_BY_ID[model_id], simulate_custom_firmware=True)
            link = hud.DeviceLink(dev, model_id)
            self.assertTrue(link.start())
            pm = link.picture(0, 300, 320)
            self.assertFalse(pm.isNull())
            self.assertEqual((round(pm.width() / pm.devicePixelRatio()), round(pm.height() / pm.devicePixelRatio())),
                             (300, 320))
            ring = hud.GestureRing("window", 360)
            try:
                ring.set_buttons([], "L0", picture=lambda w, h: link.picture(0, w, h))
                self.assertEqual(ring.width(), 360 + ring.panel_width())
                self.assertGreater(ring.panel_width(), int(360 * 0.62))  # wider than the list
                ring.grab()
                ring.set_buttons([], "")  # back to no panel
                self.assertIsNone(ring.picture)
                self.assertEqual(ring.width(), 360)
            finally:
                ring.deleteLater()

    def test_controller_panel_modes(self):
        dev = MockPloopyDevice(model=MODEL_NANO2)
        ring = hud.GestureRing("window", 300)

        def open_devices(known):
            if "mock" in known:
                return []
            link = hud.DeviceLink(dev, "mock")
            return [link] if link.start() else []

        ctl = hud.HudController(ring, FakeCursor(), hud.HudSettings(delay_ms=0, buttons="picture"),
                                open_devices=open_devices, present_keys=lambda: {"mock"})
        ctl.start()
        try:
            dev.simulate_gesture([(60, 0, 0)])
            dev._events = [e for e in dev._events if e[2] != cc.EVT_GESTURE_END]
            ctl.poll()
            self.assertIsNotNone(ring.picture)
        finally:
            ctl.stop()
            ring.deleteLater()

    def test_minimal_shows_only_the_hot_direction(self):
        self.assertEqual(hud.HudSettings.from_dict({"style": "minimal"}).style, "minimal")
        ring = hud.GestureRing("window", 300)
        try:
            ring.apply_look(hud.HudSettings(style="minimal"))
            ring.set_labels([("Next", "Ctrl+Right")] + [("", "")] * 7, False)
            ring.begin(40)
            ring.show_at(QPoint(400, 300))
            empty = ring.grab().toImage()
            ring.move_to(60, 0, 0)
            shown = ring.grab().toImage()
            self.assertNotEqual(empty, shown)       # something appears once a direction is hot
            ring.flash(0)
            ring.grab()
        finally:
            ring.deleteLater()


class GuideLayerBadgeTests(unittest.TestCase):
    def test_layer_in_the_middle_and_picture_without_gesture_cells(self):
        from unittest import mock
        with mock.patch.object(hud_link, "load_macro_names", lambda m, serial="": {}), \
             mock.patch.object(hud_link, "load_layer_names", lambda m, serial="": {1: "Browsing"}):
            dev = MockPloopyDevice(model=MODEL_NANO2, layer_gestures=True)
            link = hud.DeviceLink(dev, "n")
            self.assertTrue(link.start())
            self.assertGreaterEqual(dev.model.gesture_cells_col, 0)
            link.picture(1, 300, 320)
            self.assertLess(link._canvas._model.gesture_cells_col, 0)  # real buttons only
            ring = hud.GestureRing("window", 300)
            try:
                for style in hud.STYLES:
                    ring.apply_look(hud.HudSettings(style=style))
                    ring.set_labels(link.labels_for(1), False)
                    ring.set_layer(1, "Browsing")
                    ring.begin(40)
                    ring.move_to(60, 0, 0)
                    ring.show_at(QPoint(400, 300))
                    ring.grab()
                self.assertEqual((ring.shown_layer, ring.layer_name), (1, "Browsing"))
                self.assertIsNone(ring.layer)  # the layer-shell surface slot stays untouched
            finally:
                ring.deleteLater()


class GuideCentreNameTests(unittest.TestCase):
    """The highlighted action's full name in the middle of the ring."""

    LONG = "Move the window to the next desktop and follow it there " * 4

    def _ring(self, style="disc", size=360, text_size=100, name="Next Desktop"):
        ring = hud.GestureRing("window", size)
        self.addCleanup(ring.deleteLater)
        ring.apply_look(hud.HudSettings(style=style, size=size, text_size=text_size))
        ring.set_labels([(name, "Ctrl+Right"), ("", "")] + [("Other", "")] * 6, False)
        ring.set_layer(1, "Browsing")
        ring.begin(40)
        ring.opacity = 1.0
        return ring

    def _image(self, ring):
        from PyQt6.QtGui import QImage, QPainter
        img = QImage(ring.ring_size, ring.ring_size, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(0)
        ring._paint(QPainter(img))
        return img

    def _spy(self, ring):
        drawn = []
        ring._paint_centre_name = lambda p, box, name, size, t, faint=False: drawn.append(name)
        return drawn

    def test_only_while_a_direction_with_an_action_is_highlighted(self):
        for style in ("disc", "labels", "pie"):
            ring = self._ring(style)
            drawn = self._spy(ring)
            badges = []
            real_badge = ring._paint_layer_badge
            ring._paint_layer_badge = lambda *a: (badges.append(1), real_badge(*a))
            self._image(ring)
            ring.move_to(60, 60, 1)  # a direction without an action
            self._image(ring)
            self.assertEqual(drawn, [], style)
            self.assertEqual(len(badges), 2, style)  # the layer in the middle until then
            ring.move_to(60, 0, 0)
            self._image(ring)
            ring.flash(0)
            self._image(ring)
            self.assertEqual(drawn, ["Next Desktop"] * 2, style)
            self.assertEqual(len(badges), 2, style)  # never both in the middle

    def test_long_flick_shows_the_long_action(self):
        for style in ("disc", "labels", "pie"):
            ring = self._ring(style)
            ring.set_long([("Close Window", "Alt+F4")] + [("", "")] * 7)
            drawn = self._spy(ring)
            ring.move_to(60, 0, 0)
            self._image(ring)
            ring.move_to(160, 0, 0, is_long=True)
            self._image(ring)
            ring.flash(0, is_long=True)
            self._image(ring)
            ring.begin(40)
            ring.flash(0)
            self._image(ring)
            self.assertEqual(drawn, ["Next Desktop", "Close Window", "Close Window", "Next Desktop"], style)

    def test_long_flick_without_a_long_action_keeps_the_short_name(self):
        ring = self._ring()
        ring.set_long([("", "")] * 7 + [("Close Window", "")])
        drawn = self._spy(ring)
        ring.move_to(160, 0, 0, is_long=True)
        self._image(ring)
        self.assertEqual(drawn, ["Next Desktop"])

    def test_minimal_shows_the_name_once_and_the_long_one_when_long(self):
        ring = self._ring("minimal")
        drawn = self._spy(ring)
        ring.set_long([("Close Window", "Alt+F4")] + [("", "")] * 7)
        ring.move_to(160, 0, 0, is_long=True)
        long_lit = self._image(ring)
        ring.move_to(60, 0, 0)
        short_lit = self._image(ring)
        self.assertEqual(drawn, [])  # "minimal" is the name already: nothing extra in the middle
        same = self._ring("minimal", name="Close Window")
        same.set_labels([("Close Window", "Alt+F4"), ("", "")] + [("Other", "")] * 6, False)
        same.move_to(60, 0, 0)
        self.assertEqual(long_lit, self._image(same))
        self.assertNotEqual(long_lit, short_lit)

    def test_training_never_gives_the_answer_away(self):
        ring = self._ring()
        ring.set_labels([("", "")] * 8, False)  # the way asked for, not shown yet
        ring.set_target(2)
        drawn = self._spy(ring)
        ring.move_to(0, 60, 2)
        self._image(ring)
        self.assertEqual(drawn, [])

    def test_above_a_learn_line(self):
        ring = self._ring()
        ring.set_hint(("Learning: hold still",))
        boxes = []
        ring._paint_centre_name = lambda p, box, *a, **kw: boxes.append(box)
        ring.move_to(60, 0, 0)
        self._image(ring)
        radius = ring.ring_size / 2 - 2
        self.assertLessEqual(boxes[0].bottom(), ring.ring_size / 2 + radius * 0.34)  # where the line starts

    def test_long_names_stay_in_the_middle(self):
        for style in ("disc", "labels", "pie"):
            for size, text_size in ((240, 150), (360, 100), (600, 150)):
                for name in (self.LONG, "Supercalifragilisticexpialidocious" * 3):
                    ring = self._ring(style, size, text_size, name)
                    ring.move_to(60, 0, 0)
                    boxes = []
                    real = ring._paint_centre_name

                    def spy(p, box, *args, **kw):
                        boxes.append(box)
                        real(p, box, *args, **kw)

                    ring._paint_centre_name = spy
                    with_name = self._image(ring)
                    ring._paint_centre_name = lambda *args, **kw: None
                    without = self._image(ring)
                    area = boxes[0].adjusted(-1, -1, 1, 1).toAlignedRect()
                    changed = [(x, y) for x in range(size) for y in range(size)
                               if with_name.pixel(x, y) != without.pixel(x, y)]
                    self.assertTrue(changed, (style, size))
                    self.assertTrue(all(area.contains(x, y) for x, y in changed), (style, size, name[:5]))

    def test_fitting(self):
        from PyQt6.QtGui import QFontMetricsF
        ring = self._ring()
        font, lines = ring._fit_centre_name("Next Desktop", 200, 100, 360)
        self.assertEqual(" ".join(lines), "Next Desktop")
        small, more = ring._fit_centre_name("Move the window to the next desktop", 120, 100, 360)
        self.assertEqual(" ".join(more), "Move the window to the next desktop")  # nothing cut off
        self.assertLessEqual(small.pointSizeF(), font.pointSizeF())
        tiny, cut = ring._fit_centre_name(self.LONG, 100, 60, 360)
        self.assertTrue(cut[-1].endswith("…"))
        fm = QFontMetricsF(tiny)
        self.assertLessEqual(fm.height() * len(cut), 60)
        for line in cut:
            self.assertLessEqual(fm.horizontalAdvance(line), 100)


class GuideThemeTests(unittest.TestCase):
    def test_settings(self):
        s = hud.HudSettings.from_dict({"theme": "custom", "style": "pie", "color_back": "#102030",
                                       "color_text": "red", "color_accent": 5})
        self.assertEqual((s.theme, s.style, s.color_back), ("custom", "pie", "#102030"))
        self.assertEqual((s.color_text, s.color_accent), (hud.HudSettings.color_text, hud.HudSettings.color_accent))
        self.assertEqual(hud.HudSettings.from_dict({"theme": "pink"}).theme, "dark")

    def test_colours(self):
        from PyQt6.QtGui import QColor, QPalette
        qt_app()
        light, dark = QPalette(QColor("#eeeeee")), QPalette(QColor("#222222"))

        def theme(name, pal=light, layer=None):
            return hud.ring_theme(hud.HudSettings(theme=name), pal, layer)

        self.assertEqual(theme("desktop", light), theme("light", light))
        self.assertEqual(theme("desktop", dark), theme("dark", dark))
        red = QColor("#ff0000")
        self.assertEqual(theme("layer", layer=red).accent, red)
        self.assertEqual(theme("layer"), theme("dark"))  # no layer known
        self.assertEqual(theme("contrast").on_accent, QColor("black"))  # on yellow
        for name in hud.THEMES:
            t = theme(name)
            self.assertGreater(hud.contrast(t.text, t.back), 7, name)
            for c in ("#ffff00", "#0000ff", "#ffffff", "#000000"):
                self.assertGreater(hud.contrast(t.readable(QColor(c)), t.back), 2.1, (name, c))

    def _slice_colour(self, direction, four_way=False, **look):
        """The colour near the outer edge of a slice while the ball moves right."""
        import math
        from PyQt6.QtGui import QPainter, QPixmap
        ring = hud.GestureRing("window", 300)
        self.addCleanup(ring.deleteLater)
        ring.set_labels([("", "")] * 8, four_way)
        ring.set_layer(2, "Control", "#ff0000")
        ring.apply_look(hud.HudSettings(style="pie", size=300, **look))
        ring.begin(40)
        ring.move_to(60, 0, 0)
        ring.opacity = 1.0
        pm = QPixmap(300, 300)
        pm.fill()
        ring._paint(QPainter(pm))
        a = math.radians(direction * 45)
        return pm.toImage().pixelColor(int(150 + 138 * math.cos(a)), int(150 + 138 * math.sin(a))).name()

    def test_pie_slices(self):
        self.assertEqual(self._slice_colour(0, theme="layer"), "#ff0000")      # flicked towards
        self.assertEqual(self._slice_colour(2, theme="contrast"), "#000000")
        self.assertEqual(self._slice_colour(0.5, theme="contrast"), "#ffffff")  # the gap: what is behind
        self.assertEqual(self._slice_colour(1, True, theme="contrast"), "#ffffff")  # four wide slices


class LayerNameDefaultTests(unittest.TestCase):
    """Layers the user didn't name show the default name Kloopy's layer list shows."""

    def test_defaults_fill_the_gaps(self):
        from kloopy.devices import MODELS_BY_ID
        names = hud.layer_names_with_defaults(MODELS_BY_ID["aplus"], {4: "Browsing", 5: ""})
        self.assertEqual(names[1], "Custom 1")
        self.assertEqual(names[2], "Control")
        self.assertEqual(names[4], "Browsing")
        self.assertEqual(names[5], "Custom 5")
        self.assertEqual(len(names), 8)
