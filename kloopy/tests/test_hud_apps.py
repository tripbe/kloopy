"""A layer for the app in front (hud_apps): the rules file, what to switch to, the controller
with the simulated trackball, and the KWin script's text. No KWin, no hardware."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PyQt6.QtCore import Qt  # noqa: E402

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import hud, hud_apps  # noqa: E402
from kloopy import hud_link  # noqa: E402
from kloopy.devices import MODEL_NANO2  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402
from kloopy.hud_apps import AppLayerChoice, AppRules, rules_from_dict  # noqa: E402

from tests.test_hud import FakeCursor, app, setUpModule as _hud_setup, spin, spin_until  # noqa: E402,F401


def setUpModule():
    _hud_setup()
    from tests import test_hud
    unittest.addModuleCleanup(test_hud.tearDownModule)
    p = mock.patch.object(hud_link, "load_macro_names", lambda model_id, serial="": {})
    p.start()
    unittest.addModuleCleanup(p.stop)


class RulesTests(unittest.TestCase):
    def test_checked(self):
        r = rules_from_dict({"apps": {"VLC": 3, "org.kde.konsole": 2, "bad id!": 1, "big": 99, "neg": -1,
                                      "flag": True, "text": "2", "": 1}, "otherwise": 0})
        self.assertEqual(r.apps, {"vlc": 3, "org.kde.konsole": 2, "text": "2"})  # "2": a layer's name
        self.assertEqual(r.otherwise, 0)
        self.assertIsNone(rules_from_dict({"apps": {}, "otherwise": None}).otherwise)
        self.assertEqual(rules_from_dict({"otherwise": 99}).otherwise, 0)
        self.assertEqual(rules_from_dict([1, 2]).apps, {})

    def test_layer_names(self):
        r = rules_from_dict({"apps": {"vlc": " Media ", "x": "", "y": "a" * 65, "z": "tab\tname"},
                             "otherwise": "Pick a layer"})
        self.assertEqual(r.apps, {"vlc": "Media"})
        self.assertEqual(r.otherwise, "Pick a layer")
        names = {0: "Pick a layer", 3: "Media", 6: "media"}
        self.assertEqual(hud_apps.layer_number("MEDIA", names), 3)  # the first with that name
        self.assertIsNone(hud_apps.layer_number("Editing", names))
        self.assertEqual(hud_apps.layer_number(5, names), 5)

    def test_first_id_with_a_rule(self):
        r = AppRules(apps={"org.kde.konsole": 2, "vlc": 3})
        self.assertEqual(r.layer_for(("org.kde.konsole", "konsole")), 2)
        self.assertEqual(r.layer_for(("VLC",)), 3)
        self.assertIsNone(r.layer_for(("firefox",)))

    def test_missing_or_damaged_file_means_off(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "app_layers.json"
            self.assertEqual(hud_apps.load_rules(p).apps, {})
            p.write_text("{not json")
            self.assertEqual(hud_apps.load_rules(p).apps, {})
            p.write_text(json.dumps({"apps": {"vlc": 3}}))
            self.assertEqual(hud_apps.load_rules(p).apps, {"vlc": 3})


class ChoiceTests(unittest.TestCase):
    RULES = AppRules(apps={"vlc": 3, "org.kde.konsole": 2}, otherwise=0)

    def test_a_rule_switches(self):
        c = AppLayerChoice()
        self.assertEqual(c.target("k", self.RULES, ("vlc",), 0), 3)
        self.assertIsNone(c.target("k", self.RULES, ("vlc",), 3))  # already there

    def test_back_only_from_its_own_layer(self):
        c = AppLayerChoice()
        self.assertIsNone(c.target("k", self.RULES, ("firefox",), 1))  # the user's layer 1 stays
        c.switched("k", 3)
        self.assertEqual(c.target("k", self.RULES, ("firefox",), 3), 0)  # VLC's layer: back

    def test_a_layer_chosen_by_hand_stays_until_the_next_rule(self):
        c = AppLayerChoice()
        c.switched("k", 3)
        self.assertIsNone(c.target("k", self.RULES, ("firefox",), 1))  # changed by hand to 1: stays
        self.assertEqual(c.target("k", self.RULES, ("org.kde.konsole",), 1), 2)  # a rule: switches

    def test_otherwise_none_leaves_it(self):
        c = AppLayerChoice()
        c.switched("k", 3)
        self.assertIsNone(c.target("k", AppRules(apps={"vlc": 3}, otherwise=None), ("firefox",), 3))

    def test_by_name_on_each_trackball(self):
        rules = AppRules(apps={"vlc": "Media", "org.kde.konsole": "Editing"}, otherwise="Pick a layer")
        nano, aplus = {0: "Pick a layer", 3: "Media"}, {0: "Pick a layer", 6: "Media", 7: "Editing"}
        c = AppLayerChoice()
        self.assertEqual(c.target("n", rules, ("vlc",), 0, nano), 3)
        self.assertEqual(c.target("a", rules, ("vlc",), 0, aplus), 6)
        c.switched("n", 3)
        self.assertEqual(c.target("n", rules, ("org.kde.konsole",), 3, nano), 0)  # no Editing here: back
        self.assertEqual(c.target("a", rules, ("org.kde.konsole",), 0, aplus), 7)

    def test_per_trackball(self):
        c = AppLayerChoice()
        c.switched("a", 3)
        self.assertIsNone(c.target("b", self.RULES, ("firefox",), 3))  # b was on 3 by hand


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.dev = MockPloopyDevice(model=MODEL_NANO2, layer_gestures=True)
        self.ring = hud.GestureRing("window", 300)
        self.addCleanup(self.ring.deleteLater)

        def open_devices(known):
            if "mock" in known:
                return []
            link = hud.DeviceLink(self.dev, "mock")
            return [link] if link.start() else []

        self.ctl = hud.HudController(self.ring, FakeCursor(), hud.HudSettings(delay_ms=0),
                                     open_devices=open_devices, present_keys=lambda: {"mock"})
        self.addCleanup(self.ctl.stop)
        self.ctl.app_rules = AppRules(delay_ms=0, apps={"vlc": 3, "org.kde.konsole": 2}, otherwise=0)
        self.ctl.scan()
        self.link = self.ctl.links["mock"]

    def test_switches_and_back(self):
        layers = []
        self.ctl.layer_changed.connect(lambda link: layers.append(link.active_layer))
        self.ctl.app_in_front(("vlc",))
        self.assertEqual(self.dev.active_layer, 3)
        self.assertEqual(self.link.active_layer, 3)
        self.ctl.app_in_front(("org.kde.konsole", "konsole"))
        self.assertEqual(self.dev.active_layer, 2)
        self.ctl.app_in_front(("firefox",))
        self.assertEqual(self.dev.active_layer, 0)
        self.assertEqual(layers, [3, 2, 0])  # the tray follows

    def test_layer_by_hand_stays(self):
        self.ctl.app_in_front(("vlc",))
        self.dev.active_layer = self.link.active_layer = 1  # the user switched with a button
        self.ctl.app_in_front(("firefox",))
        self.assertEqual(self.dev.active_layer, 1)

    def test_an_ignored_program_changes_nothing(self):
        from dataclasses import replace

        self.ctl.app_in_front(("vlc",))
        self.ctl.app_in_front(("io.github.tripbe.kloopy", "Kloopy"))  # as macOS says it; ignored from the start
        self.assertEqual(self.dev.active_layer, 3)  # not back to `otherwise`
        self.ctl.app_in_front(("firefox",))
        self.assertEqual(self.dev.active_layer, 0)  # the guide still knows that it switched
        self.ctl.app_in_front(("vlc",))
        self.ctl.app_rules = replace(self.ctl.app_rules, ignore=())  # the list can be emptied
        self.ctl.app_in_front(("kloopy",))
        self.assertEqual(self.dev.active_layer, 0)
        self.ctl.app_rules = replace(self.ctl.app_rules, ignore=("vlc",))  # its own layer counts more
        self.ctl.app_in_front(("vlc",))
        self.assertEqual(self.dev.active_layer, 3)

    def test_never_during_a_gesture(self):
        self.dev.simulate_gesture([(30, 0, 0)])
        end = self.dev._events.pop()  # held: no END yet
        for ev in self.link.poll():
            self.ctl.handle(self.link, ev)
        self.ctl.app_in_front(("vlc",))
        self.assertEqual(self.dev.active_layer, 0)  # waits
        self.dev._events.append(end)
        for ev in self.link.poll():
            self.ctl.handle(self.link, ev)
        self.assertEqual(self.dev.active_layer, 3)  # once it is over

    def test_old_firmware_and_missing_layers_are_left_alone(self):
        self.dev.can_set_layer = False
        self.link.telemetry = self.link.client.probe_telemetry()
        self.ctl.app_in_front(("vlc",))
        self.assertEqual(self.dev.active_layer, 0)
        self.dev.can_set_layer = True
        self.link.telemetry = self.link.client.probe_telemetry()
        self.ctl.app_rules = AppRules(delay_ms=0, apps={"vlc": 31})
        self.ctl.app_in_front(("other",))
        self.ctl.app_in_front(("vlc",))
        self.assertEqual(self.dev.active_layer, 0)  # the Nano 2 has fewer layers

    def test_layer_by_name(self):
        self.link.layer_names = {0: "Base", 3: "Media"}
        self.ctl.app_rules = AppRules(delay_ms=0, apps={"vlc": "media"}, otherwise="Base")
        self.ctl.app_in_front(("vlc",))
        self.assertEqual(self.dev.active_layer, 3)
        self.ctl.app_in_front(("firefox",))
        self.assertEqual(self.dev.active_layer, 0)

    def test_no_rules_nothing_happens(self):
        self.ctl.app_rules = AppRules(delay_ms=0, apps={})
        self.ctl.app_in_front(("vlc",))
        self.assertEqual(self.dev.active_layer, 0)

    def test_paused_nothing_happens(self):
        self.ctl.pause(10)
        self.ctl.app_in_front(("vlc",))
        self.assertEqual(self.dev.active_layer, 0)

    def test_app_ids_are_never_logged(self):
        with self.assertLogs("kloopy.hud", level="DEBUG") as logs:
            self.ctl.app_in_front(("vlc", "secret-app-id"))
            hud.log.debug("end")
        self.assertFalse(any("vlc" in line or "secret" in line for line in logs.output))


class DelayAndMessageTests(unittest.TestCase):
    """delay_ms: a program must stay in front this long; message: the layer's name after the
    guide switched by itself, once, also when layer messages are on."""

    def setUp(self):
        ControllerTests.setUp(self)
        self.shown = []
        real = self.ctl._show_message
        self.ctl._show_message = lambda text, color, ms, link=None: (self.shown.append(text), real(text, color, ms, link))
        self.link.layer_names = {0: "Base", 2: "Terminal", 3: "Media"}

    def deliver(self):
        for ev in self.link.poll():
            self.ctl.handle(self.link, ev)

    def rules(self, **kw):
        self.ctl.app_rules = AppRules(apps={"vlc": 3, "org.kde.konsole": 2}, otherwise=0, **kw)

    def test_waits_for_the_delay(self):
        self.rules(delay_ms=60)
        self.ctl.app_in_front(("vlc",))
        self.assertEqual(self.dev.active_layer, 0)
        self.assertTrue(spin_until(lambda: self.dev.active_layer == 3, 5000))

    def test_alt_tab_past_switches_nothing(self):
        """The time is up when the test says so: a busy computer can stand still for longer than any delay."""
        self.rules(delay_ms=60_000)
        timer = self.ctl._app_delay
        with mock.patch.object(timer, "start", wraps=timer.start) as started:
            self.ctl.app_in_front(("vlc",))
            self.ctl.app_in_front(("org.kde.konsole",))
        self.assertEqual([c.args for c in started.call_args_list], [(60_000,), (60_000,)])  # each change starts it again
        self.assertEqual(self.dev.active_layer, 0)
        timer.timeout.emit()
        self.assertEqual(self.dev.active_layer, 2)  # only the newest
        self.ctl.app_in_front(("vlc",))
        self.ctl.app_in_front(("org.kde.konsole",))  # back before the time was up
        timer.timeout.emit()
        self.assertEqual(self.dev.active_layer, 2)

    def test_going_back_waits_too(self):
        """Waits for the state, not a fixed time: the first message's paint can take longer than
        the delay on a slow first font load (seen on Windows)."""
        self.rules(delay_ms=60)
        self.ctl.app_in_front(("vlc",))
        self.assertTrue(spin_until(lambda: self.dev.active_layer == 3, 5000))
        self.ctl.app_in_front(("firefox",))
        self.assertEqual(self.dev.active_layer, 3)  # not at once: the delay first
        self.assertTrue(spin_until(lambda: self.dev.active_layer == 0, 5000))

    def test_an_old_event_does_not_undo_the_switch(self):
        """Events that were waiting when the guide switched name the layer from before (seen on Windows)."""
        self.rules(delay_ms=0)
        self.dev.simulate_auto_gestures(hud.AUTO_ON)  # says layer 0, not read yet
        self.ctl.app_in_front(("vlc",))
        self.assertEqual(self.dev.active_layer, 3)
        self.deliver()
        self.assertEqual(self.link.active_layer, 3)
        self.dev.simulate_auto_gestures(0)
        self.deliver()
        self.ctl.app_in_front(("firefox",))
        self.assertEqual(self.dev.active_layer, 0)

    def test_a_layer_chosen_by_hand_still_counts(self):
        self.rules(delay_ms=0)
        self.ctl.app_in_front(("vlc",))
        self.dev._emit(hud.EVT_LAYER, bytes([3, 0]))
        self.dev.simulate_layer(5)
        self.dev.simulate_auto_gestures(hud.AUTO_ON)
        self.dev.simulate_auto_gestures(0)
        self.deliver()
        self.assertEqual(self.link.active_layer, 5)
        self.ctl.app_in_front(("firefox",))
        self.assertEqual(self.dev.active_layer, 5)

    def test_message_with_the_layers_name(self):
        self.rules(delay_ms=0)
        self.ctl.app_in_front(("vlc",))
        self.assertEqual(self.shown, ["Media"])

    def test_one_message_with_layer_messages_on(self):
        self.ctl.apply_settings(hud.HudSettings(delay_ms=0, layer_message="all"))
        self.rules(delay_ms=0)
        self.ctl.app_in_front(("vlc",))
        self.dev._emit(hud.EVT_LAYER, bytes([3, 0]))  # the firmware's layer event for that switch
        self.deliver()
        self.assertEqual(self.shown, ["Media"])
        self.dev.simulate_layer(2)  # a switch by hand still has its layer message
        self.deliver()
        self.assertEqual(self.shown, ["Media", "Terminal"])

    def test_message_off_shows_none(self):
        self.ctl.apply_settings(hud.HudSettings(delay_ms=0, layer_message="all"))
        self.rules(delay_ms=0, message=False)
        self.ctl.app_in_front(("vlc",))
        self.dev._emit(hud.EVT_LAYER, bytes([3, 0]))
        self.deliver()
        self.assertEqual(self.shown, [])
        self.assertEqual(self.dev.active_layer, 3)

    def test_no_message_when_it_failed(self):
        self.rules(delay_ms=0)
        with mock.patch.object(self.link.client, "set_runtime", side_effect=OSError("gone")):
            self.ctl.app_in_front(("vlc",))
        self.assertEqual(self.shown, [])


class AskTests(unittest.TestCase):
    """ask: "Switch to Media?" at the pointer first; Switch says yes, anything else no."""

    def setUp(self):
        self.devs = [MockPloopyDevice(model=MODEL_NANO2, layer_gestures=True) for _ in range(2)]
        self.ring = hud.GestureRing("window", 300)
        self.addCleanup(self.ring.deleteLater)

        def open_devices(known):
            out = []
            for i, dev in enumerate(self.devs):
                if f"k{i}" not in known:
                    link = hud.DeviceLink(dev, f"k{i}")
                    if link.start():
                        out.append(link)
            return out

        self.ctl = hud.HudController(self.ring, FakeCursor(), hud.HudSettings(delay_ms=0),
                                     open_devices=open_devices, present_keys=lambda: {"k0", "k1"})
        self.addCleanup(self.ctl.stop)
        self.ctl.app_rules = AppRules(apps={"vlc": "Media"}, otherwise=0, ask=True, delay_ms=0)
        self.ctl.scan()
        for link in self.ctl.links.values():
            link.layer_names = {0: "Base", 3: "Media"}
        self.addCleanup(lambda: self.ctl._prompt is not None and self.ctl._prompt.deleteLater())

    def prompt(self):
        return self.ctl._prompt

    def click(self, on_button=True):
        from PyQt6.QtCore import QPoint
        from PyQt6.QtTest import QTest
        r = self.prompt().button_rect()
        at = r.center().toPoint() if on_button else QPoint(int(r.left() - 30), int(r.center().y()))
        QTest.mouseClick(self.prompt(), Qt.MouseButton.LeftButton, pos=at)

    def layers(self):
        return [d.active_layer for d in self.devs]

    def test_asks_once_for_all_trackballs_and_switch_says_yes(self):
        self.ctl.app_in_front(("vlc",))
        self.assertEqual(self.layers(), [0, 0])
        self.assertTrue(self.prompt().asking())
        self.assertEqual(self.prompt().text, "Switch to Media?")
        self.assertEqual(set(self.ctl._app_asking), {"k0", "k1"})  # one question
        self.click()
        self.assertFalse(self.prompt().asking())
        self.assertEqual(self.layers(), [3, 3])

    def test_ignored_means_no_and_not_again_until_it_comes_anew(self):
        self.ctl.app_in_front(("vlc",))
        self.prompt().cancel()  # its time ran out
        self.assertEqual(self.layers(), [0, 0])
        self.ctl._apply_app_layers()  # the rules file changed, say: not asked again
        self.assertFalse(self.prompt().asking())
        self.ctl.app_in_front(("firefox",))
        self.ctl.app_in_front(("vlc",))  # comes to the front anew
        self.assertTrue(self.prompt().asking())

    def test_a_click_beside_the_button_is_no(self):
        self.ctl.app_in_front(("vlc",))
        self.click(on_button=False)
        self.assertFalse(self.prompt().asking())
        self.assertEqual(self.layers(), [0, 0])

    def test_another_program_takes_the_question_away(self):
        self.ctl.app_in_front(("vlc",))
        self.ctl.app_in_front(("firefox",))
        self.assertFalse(self.prompt().asking())
        self.assertEqual(self.ctl._app_asking, {})

    def test_going_back_is_not_asked(self):
        self.ctl.app_in_front(("vlc",))
        self.click()
        self.ctl.app_in_front(("firefox",))
        self.assertFalse(self.prompt().asking())
        self.assertEqual(self.layers(), [0, 0])

    def test_never_takes_the_focus(self):
        self.ctl.app_in_front(("vlc",))
        w = self.prompt()
        self.assertTrue(w.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus)
        self.assertTrue(w.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating))
        self.assertEqual(w.focusPolicy(), Qt.FocusPolicy.NoFocus)

    def test_paused_takes_it_away(self):
        self.ctl.app_in_front(("vlc",))
        self.ctl.pause(10)
        self.assertFalse(self.prompt().asking())


class FakeReader:
    """Stands in for a LinkReader: submitted commands wait until a test runs them, in its order."""

    def __init__(self):
        self.commands, self.quick = [], False

    def submit(self, command):
        self.commands.append(command)
        return len(self.commands)


class ThreadedSwitchTests(unittest.TestCase):
    """A trackball with a reader thread is switched on that thread's connection (one per
    trackball). Fast Alt+Tab: at most one switch per trackball at a time, then a new decision
    from the newest app. The commands are run here by hand, in the order a test chooses."""

    def setUp(self):
        ControllerTests.setUp(self)
        self.reader = FakeReader()
        self.ctl.readers["mock"] = self.reader  # as if a reader thread owned the device
        self.addCleanup(self.ctl.readers.pop, "mock", None)
        self.threads = self.reader.commands
        self.tokens = 0

    def run_next(self):
        command = self.threads.pop(0)
        self.tokens += 1
        token = min(t for (k, t) in self.ctl._commands if k == "mock")
        try:
            ok, text = command(self.link)
        except Exception as exc:
            ok, text = False, str(exc)
        self.ctl._on_reader_done("mock", token, ok, text)

    def test_newest_app_wins(self):
        self.ctl.app_in_front(("vlc",))
        self.ctl.app_in_front(("org.kde.konsole",))  # while VLC's switch is under way
        self.assertEqual(len(self.threads), 1)          # one at a time
        self.run_next()                                  # VLC's arrives
        self.assertEqual(len(self.threads), 1)          # then Konsole's, decided now
        self.run_next()
        self.assertEqual(self.dev.active_layer, 2)
        self.assertEqual(self.link.active_layer, 2)
        self.assertEqual(self.threads, [])

    def test_back_after_a_switch_still_under_way(self):
        self.ctl.app_in_front(("vlc",))
        self.ctl.app_in_front(("firefox",))  # no rule, while VLC's switch is under way
        self.run_next()
        self.assertEqual(self.dev.active_layer, 3)
        self.assertEqual(len(self.threads), 1)  # the guide had switched it: back
        self.run_next()
        self.assertEqual(self.dev.active_layer, 0)
        self.assertEqual(self.threads, [])

    def test_a_failed_switch_frees_the_trackball(self):
        with mock.patch.object(self.link.client, "set_runtime", side_effect=OSError("gone")):
            self.ctl.app_in_front(("vlc",))
            self.run_next()
        self.ctl.app_in_front(("org.kde.konsole",))
        self.assertEqual(len(self.threads), 1)
        self.run_next()
        self.assertEqual(self.dev.active_layer, 2)


class KWinScriptTests(unittest.TestCase):
    def test_only_ids_no_title(self):
        text = hud_apps.KWinActiveApp.script_text("org.kloopy.HudApps.p1")
        self.assertIn("windowActivated", text)
        self.assertIn("clientActivated", text)  # KWin 5
        self.assertIn("resourceClass", text)
        self.assertNotIn("caption", text)

    def test_deliver_once_per_change(self):
        got = []
        w = hud_apps.KWinActiveApp.__new__(hud_apps.KWinActiveApp)
        hud_apps.QObject.__init__(w)
        w.ids = ()
        w.changed.connect(got.append)
        w.deliver("konsole", "org.kde.konsole")
        w.deliver("konsole", "org.kde.konsole")  # the same window again
        w.deliver("vlc", "vlc")
        self.assertEqual(got, [("org.kde.konsole", "konsole"), ("vlc",)])



class MacTests(unittest.TestCase):
    def test_once_per_change(self):
        from kloopy.mac_front_app import MacActiveApp

        safari, vlc = ("com.apple.Safari", "Safari"), ("org.videolan.vlc", "VLC")
        now, got = [safari], []
        w = MacActiveApp(read=lambda: now[0])
        self.addCleanup(w.stop)
        self.assertTrue(w.ok)
        w.changed.connect(got.append)
        for now[0] in (safari, safari, None, safari, ("",), vlc):
            w.look()
        self.assertEqual(got, [safari, ("",), vlc])
        for ident in ("com.apple.safari", "safari"):  # the second is from before the bundle ids
            rules = hud_apps.AppRules({ident: 3})
            self.assertEqual([rules.layer_for(ids) for ids in got], [3, None, None])
        w.stop()
        self.assertFalse(w._timer.isActive())

    def test_without_macos_it_says_so(self):
        from kloopy import mac_front_app

        with mock.patch.object(mac_front_app, "_reader", side_effect=OSError("x")), self.assertLogs("kloopy.hud"):
            self.assertFalse(mac_front_app.MacActiveApp().ok)

    @unittest.skipUnless(hud_apps.platform_support.IS_MACOS, "asks macOS")
    def test_the_real_one(self):
        from kloopy.mac_front_app import MacActiveApp

        w = MacActiveApp()
        self.addCleanup(w.stop)
        self.assertTrue(w.ok)
        w.look()

    def test_each_system_gets_its_own(self):
        for desktop, wayland, name in (("macos", False, "MacActiveApp"), ("windows", False, "WinActiveApp"), ("kde", True, "KWinActiveApp"), ("kde", False, None),
                                       ("gnome", True, None)):
            with mock.patch.object(hud_apps.platform_support, "desktop", lambda d=desktop: d), \
                    mock.patch.object(hud_apps.platform_support, "wayland_session", lambda w=wayland: w), \
                    mock.patch.object(hud_apps, "KWinActiveApp", lambda: "KWinActiveApp"), \
                    mock.patch("kloopy.win_front_app.WinActiveApp", lambda: "WinActiveApp"), \
                    mock.patch("kloopy.mac_front_app.MacActiveApp", lambda: "MacActiveApp"):
                self.assertEqual((hud_apps.watch_app_in_front(), hud_apps.can_watch_apps()), (name, name is not None))


class SavingTests(unittest.TestCase):
    def test_what_is_saved_reads_back(self):
        import tempfile
        from pathlib import Path

        from kloopy import hud_apps as ha

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "new" / ha.APP_LAYERS_FILE
            for rules in (ha.AppRules({"vlc": "Media", "org.kde.konsole": 2}, None), ha.AppRules({}, "Büro"), ha.AppRules(),
                          ha.AppRules({"vlc": 3}, 0, ask=True, message=False, delay_ms=0, on=False)):
                ha.save_rules(rules, path)
                self.assertEqual(ha.load_rules(path), rules)
                self.assertEqual([p.name for p in path.parent.iterdir()], [ha.APP_LAYERS_FILE])
            for rules, wanted in ((ha.AppRules({"vlc": 3}), True), (ha.AppRules({"vlc": 3}, on=False), False), (ha.AppRules(), False)):
                ha.save_rules(rules, path)
                self.assertEqual(ha.switching_wanted(path), wanted)
            self.assertFalse(ha.switching_wanted(path.with_name("missing.json")))
            ha.save_rules(ha.AppRules({"../x": 1, "vlc": 99}, 0), path)
            self.assertEqual(ha.load_rules(path).apps, {})

    def test_the_ignore_list(self):
        self.assertEqual(rules_from_dict({}).ignore, ("kloopy",))  # also in files from before the list
        self.assertEqual(rules_from_dict({"ignore": "vlc"}).ignore, ("kloopy",))
        self.assertEqual(rules_from_dict({"ignore": []}).ignore, ())
        self.assertEqual(rules_from_dict({"ignore": ["KRunner", "krunner", 3, "a b", "x"]}).ignore, ("krunner", "x"))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "app_layers.json"
            hud_apps.save_rules(AppRules(apps={"vlc": 3}, ignore=("krunner",)), path)
            self.assertEqual(hud_apps.load_rules(path).ignore, ("krunner",))

    def test_ask_and_message_have_safe_defaults(self):
        from kloopy.hud_apps import rules_from_dict

        for d in ({}, {"ask": 1, "message": 0}, {"ask": "yes", "message": None}):
            r = rules_from_dict(d)
            self.assertEqual((r.ask, r.message, r.delay_ms), (False, True, 300), d)
        for value, delay in ((-5, 0), (10 ** 9, 3000), (True, 300), ("9", 300), (1.5, 300), (700, 700)):
            self.assertEqual(rules_from_dict({"delay_ms": value}).delay_ms, delay, value)

    @mock.patch.object(hud_apps, "BY_FILE", False)  # there: test_win_front_app.py
    def test_the_id_of_a_program(self):
        from kloopy.hud_apps import app_id

        self.assertEqual([app_id(t) for t in ("org.kde.konsole.desktop", " VLC ", "", "../x", "a b")],
                         ["org.kde.konsole", "vlc", None, None, None])

if __name__ == "__main__":
    unittest.main()
