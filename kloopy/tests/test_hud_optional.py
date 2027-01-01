"""The guide is optional: the background process runs for the guide, for switching layers by
program, for both, or quits. The tray's Pause is in memory only. Simulated trackballs, offscreen."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PyQt6.QtWidgets import QApplication  # noqa: E402

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import hud, hud_link  # noqa: E402
from kloopy.devices import MODEL_NANO2  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402
from kloopy.hud_apps import AppRules  # noqa: E402

from tests.test_hud import FakeCursor, app, setUpModule as _hud_setup  # noqa: E402,F401

RULES = AppRules(apps={"vlc": 3}, otherwise=0, delay_ms=0)


def setUpModule():
    _hud_setup()
    from tests import test_hud
    unittest.addModuleCleanup(test_hud.tearDownModule)
    p = mock.patch.object(hud_link, "load_macro_names", lambda model_id, serial="": {})
    p.start()
    unittest.addModuleCleanup(p.stop)


class _Base:
    def make(self, settings, rules=RULES):
        self.dev = MockPloopyDevice(model=MODEL_NANO2, layer_gestures=True)
        self.opened = []
        self.ring = hud.GestureRing("window", 300)
        self.addCleanup(self.ring.deleteLater)

        def open_devices(known, quiet=False):
            if "mock" in known:
                return []
            link = hud.DeviceLink(self.dev, "mock")
            link.quiet = quiet
            self.opened.append(quiet)
            return [link] if link.start() else []

        self.ctl = hud.HudController(self.ring, FakeCursor(), settings, open_devices=open_devices,
                                     present_keys=lambda: {"mock"})
        self.ctl.app_rules = rules
        self.quits = []
        self.ctl.quit_wanted.connect(lambda: self.quits.append(1))
        self.addCleanup(self.ctl.stop)
        self.ctl.start()

    def deliver(self):
        link = self.ctl.links.get("mock")
        for ev in (link.poll() if link is not None else []):
            self.ctl.handle(link, ev)


class SwitchingOnlyTests(_Base, unittest.TestCase):
    def setUp(self):
        self.make(hud.HudSettings(enabled=False, delay_ms=0))

    def test_runs_quietly_for_the_switching(self):
        self.assertEqual(self.opened, [True])
        link = self.ctl.links["mock"]
        self.assertTrue(link.quiet)
        self.assertFalse(self.dev.events_active())  # no event lease asked for
        self.assertFalse(self.ctl._poll.isActive())  # nothing to poll
        self.ctl.app_in_front(("vlc",))
        self.assertEqual(self.dev.active_layer, 3)

    def test_no_ring_but_the_switch_message(self):
        shown = []
        real = self.ctl._show_message
        self.ctl._show_message = lambda text, color, ms, link=None: (shown.append(text), real(text, color, ms, link))
        self.ctl.links["mock"].layer_names = {0: "Base", 3: "Media"}
        self.ctl.app_in_front(("vlc",))
        self.assertEqual(shown, ["Media"])  # the message belongs to the switching
        self.dev.simulate_gesture([(30, 0, 0)])  # a quiet link gets no events anyway
        self.deliver()
        self.assertFalse(self.ring.showing_ring())

    def test_a_layer_by_hand_is_read_before_deciding(self):
        self.ctl.app_in_front(("vlc",))
        self.dev.active_layer = 1  # a button, no event tells it
        self.ctl.app_in_front(("firefox",))
        self.assertEqual(self.dev.active_layer, 1)  # stays: chosen by hand

    def test_switching_off_too_quits(self):
        self.ctl.app_rules = AppRules(apps={"vlc": 3}, on=False)
        self.ctl.settings_folder_changed()  # the rules file isn't read here (no rules_path): apply directly
        self.ctl._update_running()
        self.assertEqual(self.ctl.links, {})
        self.assertEqual(self.quits, [1])

    def test_guide_on_again_reopens_with_events(self):
        self.ctl.apply_settings(hud.HudSettings(enabled=True, delay_ms=0))
        self.assertEqual(self.opened, [True, False])
        self.assertFalse(self.ctl.links["mock"].quiet)
        self.assertTrue(self.dev.events_active())

    def test_where_the_program_in_front_cant_be_seen(self):
        self.ctl.can_watch_apps = False
        self.assertFalse(self.ctl.wanted)
        self.ctl._update_running()
        self.assertEqual(self.quits, [1])


WHOLE_GUIDE = """
import functools, sys, time
from unittest import mock
from kloopy import hud, hud_apps, mac_front_app, platform_support
from kloopy.devices import MODEL_NANO2
from kloopy.hid_device import MockPloopyDevice

platform_support.desktop = lambda: "macos"
platform_support.wayland_session = lambda: False
platform_support.macos_background_app = lambda: False
hud._single_instance = lambda app: mock.Mock()
hud.QSystemTrayIcon.isSystemTrayAvailable = staticmethod(lambda: False)
front = [("com.apple.Safari", "Safari")]
mac_front_app._reader = lambda: lambda: front[0]
dev = MockPloopyDevice(model=MODEL_NANO2, layer_gestures=True)

def open_devices(known, quiet=False):
    link = hud.DeviceLink(dev, "mock")
    link.quiet = quiet
    return [link] if "mock" not in known and link.start() else []

hud.HudController = functools.partial(hud.HudController, open_devices=open_devices, present_keys=lambda: {"mock"})
app = hud.build_hud([])

def layer_becomes(n):
    end = time.monotonic() + 10
    while dev.active_layer != n and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)
    return dev.active_layer

seen = [layer_becomes(3)]
front[0] = ("com.apple.finder", "Finder")
seen.append(layer_becomes(0))
app._kloopy_hud[0].stop(wait=True)
print("LAYERS", *seen, flush=True)
import os
os._exit(0)
"""


WHOLE_GUIDE_WINDOWS = WHOLE_GUIDE
for old, new in (("mac_front_app, platform_support", "platform_support, win_esc, win_front_app"), ('lambda: "macos"', 'lambda: "windows"'),
                 ('front = [("com.apple.Safari", "Safari")]\nmac_front_app._reader = lambda: lambda: front[0]\n', """
class Api:  # window 1: VLC, 2: a program without a rule
    def hook(self, told): Api.told = staticmethod(told); return 1
    def unhook(self, handle): pass
    def foreground(self): return front[0]
    def window_class(self, window): return "Window"
    def pid(self, window): return -window
    def file(self, pid): return {-1: "C:\\\\x\\\\vlc.exe", -2: "C:\\\\x\\\\other.exe"}[pid]
front = [1]
win_front_app.WindowsApi = Api
class Keys:  # Esc: Windows' own calls exist only there
    def take(self): return True
    def give_back(self): pass
win_esc.WindowsKeys = Keys
"""), ('front[0] = ("com.apple.finder", "Finder")', "front[0] = 2; Api.told()")):
    assert old in WHOLE_GUIDE_WINDOWS
    WHOLE_GUIDE_WINDOWS = WHOLE_GUIDE_WINDOWS.replace(old, new)


class WholeGuideTests(unittest.TestCase):
    def test_macos_from_the_start_of_the_guide_to_the_trackball(self):
        self.whole(WHOLE_GUIDE, "com.apple.safari")

    def test_windows_from_the_start_of_the_guide_to_the_trackball(self):
        self.whole(WHOLE_GUIDE_WINDOWS, "vlc")

    def whole(self, program, app_id):
        """build_hud() itself, as the app starts it: it once allowed only KDE, though all the parts worked."""
        for guide in (True, False):
            with self.subTest(guide=guide), tempfile.TemporaryDirectory() as tmp:
                env = {**os.environ, "HOME": tmp, "XDG_CONFIG_HOME": tmp, "APPDATA": tmp, "QT_QPA_PLATFORM": "offscreen",
                       "PYTHONPATH": str(Path(__file__).resolve().parents[1])}
                folder = subprocess.run(
                    [sys.executable, "-c", "from kloopy import hud_apps; p = hud_apps.rules_path(); "
                     "p.parent.mkdir(parents=True, exist_ok=True); print(p.parent)"],
                    env=env, capture_output=True, text=True, timeout=60, check=True).stdout.strip()
                self.assertTrue(Path(folder).resolve().is_relative_to(Path(tmp).resolve()))
                (Path(folder) / "app_layers.json").write_text(json.dumps(
                    {"apps": {app_id: 3}, "otherwise": 0, "on": True, "delay_ms": 0}), encoding="utf-8")
                (Path(folder) / "hud.json").write_text(json.dumps({"enabled": guide}), encoding="utf-8")
                r = subprocess.run([sys.executable, "-c", program], env=env, capture_output=True, text=True, timeout=60)
                self.assertIn("LAYERS 3 0", r.stdout, r.stderr[-1500:])


class GuideOffTests(_Base, unittest.TestCase):
    def test_off_without_switching_quits_after_releasing(self):
        self.make(hud.HudSettings(delay_ms=0), rules=AppRules(apps={}))
        self.assertTrue(self.dev.events_active())
        self.ctl.apply_settings(hud.HudSettings(enabled=False))
        self.assertEqual(self.ctl.links, {})
        self.assertFalse(self.dev.events_active())  # released first
        self.assertEqual(self.quits, [1])

    def test_off_with_switching_keeps_running_quietly(self):
        self.make(hud.HudSettings(delay_ms=0))
        self.ctl.apply_settings(hud.HudSettings(enabled=False, delay_ms=0))
        self.assertEqual(self.quits, [])
        self.assertTrue(self.ctl.links["mock"].quiet)
        self.assertFalse(self.dev.events_active())


class PauseTests(_Base, unittest.TestCase):
    def setUp(self):
        self.make(hud.HudSettings(delay_ms=0))

    def test_pause_is_in_memory_and_stops_everything(self):
        self.ctl.set_suspended(True)
        self.assertEqual(self.ctl.links, {})
        self.ctl.app_in_front(("vlc",))
        self.assertEqual(self.dev.active_layer, 0)  # no switching while paused
        self.assertEqual(self.quits, [])            # the process stays, so it can resume
        self.ctl.set_suspended(False)
        self.assertTrue(self.ctl.links)

    def test_training_pause_still_works(self):
        self.ctl.pause(10)
        self.assertTrue(self.ctl.paused)
        self.assertTrue(self.ctl.links)  # the training's pause keeps the trackballs (and lease)


class TrayTests(_Base, unittest.TestCase):
    def tray(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        tray = hud.HudTray(self.ctl, Path(tmp.name) / "hud.json", QApplication.instance())
        self.addCleanup(tray.icon.hide)
        return tray

    def test_texts_when_only_switching(self):
        self.make(hud.HudSettings(enabled=False, delay_ms=0))
        tray = self.tray()
        self.assertEqual(tray.act_show.text(), "Pause switching layers by program")
        self.assertEqual(tray.act_quit.text(), "Quit switching layers by program")
        self.assertFalse(tray.act_learn.isVisible())
        tip = tray.tooltip(self.ctl.settings)
        self.assertIn("switching layers by program", tip)
        self.assertNotIn("gesture events", tip)
        tray.act_show.setChecked(True)
        self.assertIn("(paused)", tray.icon.toolTip())

    def test_texts_with_the_guide(self):
        self.make(hud.HudSettings(delay_ms=0))
        tray = self.tray()
        self.assertEqual(tray.act_show.text(), "Pause the gesture guide")
        self.assertEqual(tray.act_quit.text(), "Quit the gesture guide")


class DialogTests(unittest.TestCase):
    def test_off_and_no_rules_beside_it_starts_nothing(self):
        from kloopy import hud_settings_dialog as hsd, platform_support
        with tempfile.TemporaryDirectory() as tmp, \
             mock.patch.object(platform_support, "autostart_enabled", return_value=False), \
             mock.patch.object(platform_support, "hud_window_mode", return_value="window"):
            path = Path(tmp) / "hud.json"
            started = []
            d = hsd.HudSettingsDialog(settings_path=path, running=lambda: False, start=lambda: started.append(1),
                                      trackballs=lambda s: [])
            d.chk_enabled.setChecked(False)
            d.accept()
            self.assertEqual(started, [])
            (Path(tmp) / "app_layers.json").write_text('{"apps": {"vlc": 3}}')
            d = hsd.HudSettingsDialog(settings_path=path, running=lambda: False, start=lambda: started.append(1),
                                      trackballs=lambda s: [])
            d.accept()
            self.assertEqual(started, [1])  # switching wants the process


class ClipboardTests(unittest.TestCase):
    def test_stop(self):
        from kloopy import hud_clipboard
        with mock.patch.object(hud_clipboard, "clipboard_source", return_value="qt"):
            w = hud_clipboard.ClipboardWatcher()
        self.assertTrue(w.ok)
        w.stop()
        self.assertFalse(w.ok)
        got = []
        w.changed.connect(lambda: got.append(1))
        QApplication.clipboard().dataChanged.emit()
        self.assertEqual(got, [])


if __name__ == "__main__":
    unittest.main()
