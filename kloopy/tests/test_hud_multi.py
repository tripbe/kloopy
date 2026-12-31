"""The gesture guide with two trackballs plugged in (mock devices): no hardware, offscreen."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import hud  # noqa: E402
from kloopy import hud_link  # noqa: E402
from kloopy import custom_channel as cc  # noqa: E402
from kloopy.custom_channel import GESTURE_NONE  # noqa: E402
from kloopy.devices import MODEL_NANO2, MODELS_BY_ID  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402
KC_A, KC_B = 0x04, 0x05  # the keys A and B
N = MODEL_NANO2.short_name

from tests.test_hud import FakeCursor, app, setUpModule as _hud_setup, spin, spin_until  # noqa: E402,F401


_REAL_MACRO_NAMES = hud_link.load_macro_names  # setUpModule replaces it for the other tests


def setUpModule():
    _hud_setup()
    from tests import test_hud
    unittest.addModuleCleanup(test_hud.tearDownModule)  # its patches are started again by the next module
    p = mock.patch.object(hud_link, "load_macro_names", lambda model_id, serial="": {})
    p.start()
    unittest.addModuleCleanup(p.stop)


class TwoTrackballsTests(unittest.TestCase):
    def setUp(self):
        # gestures per layer: their labels come from each trackball's own button map
        self.devs = {k: MockPloopyDevice(model=MODEL_NANO2, layer_gestures=True) for k in ("a", "b")}
        self.ring = hud.GestureRing("window", 300)

        def open_devices(known):
            out = []
            for key, dev in self.devs.items():
                if key in known:
                    continue
                link = hud.DeviceLink(dev, key)
                if link.start():
                    out.append(link)
            return out

        self.ctl = hud.HudController(self.ring, FakeCursor(), hud.HudSettings(delay_ms=0),
                                     open_devices=open_devices, present_keys=lambda: set(self.devs))
        self.ctl.scan()
        self.a, self.b = self.ctl.links["a"], self.ctl.links["b"]

    def tearDown(self):
        self.ctl.stop()
        self.ring.deleteLater()

    def deliver(self, link):
        for ev in link.poll():
            self.ctl.handle(link, ev)

    def test_b_starts_while_a_is_open(self):
        self.devs["a"].simulate_gesture([(10, 0, GESTURE_NONE)])
        self.devs["a"]._events.pop()  # A's END held back
        self.deliver(self.a)
        self.assertIs(self.ctl._active, self.a)
        self.devs["b"].simulate_gesture([(0, 70, 2)])
        self.devs["b"]._events.pop()
        self.deliver(self.b)
        self.assertIs(self.ctl._active, self.b)
        self.assertEqual((self.ring.vector, self.ring.hot), ((0, 70), 2))
        self.devs["a"]._emit(cc.EVT_GESTURE_END, bytes([0, 1]))  # A's end: ignored
        self.deliver(self.a)
        self.assertIs(self.ctl._active, self.b)
        self.assertEqual(self.ring.fired, GESTURE_NONE)

    def test_held_by_a_then_b_waiting_opens(self):
        self.devs["a"].simulate_auto_gestures(cc.AUTO_ON)
        self.deliver(self.a)
        self.assertIs(self.ctl._held, self.a)
        self.devs["b"].simulate_auto_gestures(cc.AUTO_ON)  # B's mode on while A holds it
        self.deliver(self.b)
        self.devs["b"].simulate_gesture([(80, 0, 0)], fired=0)  # B's gesture: no ring change
        self.deliver(self.b)
        self.assertIs(self.ctl._held, self.a)
        self.assertEqual(self.ring.fired, GESTURE_NONE)
        self.devs["b"].simulate_auto_gestures(cc.AUTO_ON)  # repeats after a lease: still nothing
        self.deliver(self.b)
        self.devs["a"].simulate_auto_gestures(cc.AUTO_OFF)  # A ends: B's turn
        self.deliver(self.a)
        self.assertIs(self.ctl._held, self.b)
        self.assertTrue(self.ring.isVisible())

    def test_unplugging_the_holder(self):
        self.devs["a"].simulate_auto_gestures(cc.AUTO_ON)
        self.deliver(self.a)
        self.ctl._drop("a", Exception("unplugged"))
        self.assertIsNone(self.ctl._held)
        self.assertTrue(spin_until(lambda: not self.ring.isVisible(), hud.FADE_MS + 2000))
        self.assertIn("b", self.ctl.links)

    def test_unplugging_the_holder_hands_over(self):
        self.devs["a"].simulate_auto_gestures(cc.AUTO_ON)
        self.deliver(self.a)
        self.devs["b"].simulate_auto_gestures(cc.AUTO_LEARN)
        self.deliver(self.b)
        self.ctl._drop("a", Exception("unplugged"))
        self.assertIs(self.ctl._held, self.b)
        self.assertEqual(self.ring.hint, hud.LEARN_HINTS[cc.AUTO_LEARN])

    def test_same_model_labels_and_layers_from_the_right_one(self):
        col = self.a.device.model.gesture_cells_col  # the mock's model with gesture cells
        self.devs["a"].set_keycode(0, col, KC_A)
        self.devs["b"].set_keycode(0, col, KC_B)
        self.devs["b"].active_layer = 2
        for link in (self.a, self.b):
            link.refresh_labels()
        self.devs["a"].simulate_gesture([(80, 0, 0)])
        self.devs["a"]._events.pop()
        self.deliver(self.a)
        self.assertEqual(self.ring.labels[0][0], "A")
        self.assertEqual(self.ring.shown_layer, 0)
        self.devs["b"].simulate_gesture([(80, 0, 0)])
        self.devs["b"]._events.pop()
        self.deliver(self.b)
        self.assertEqual(self.ring.labels[0][0], "B")
        self.assertEqual(self.ring.shown_layer, 2)
        self.assertEqual(self.b.active_layer, 2)
        self.assertEqual(self.a.active_layer, 0)

    def test_labels_tell_them_apart(self):
        self.assertEqual(hud.link_label(self.ctl.links, self.a), N + " (1)")
        self.assertEqual(hud.link_label(self.ctl.links, self.b), N + " (2)")
        self.ctl.links["b"] = None  # its firmware has no events: not counted
        self.assertEqual(hud.link_label(self.ctl.links, self.a), N)

    def tray(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        tray = hud.HudTray(self.ctl, Path(tmp.name) / "hud.json", app)
        self.addCleanup(tray.icon.hide)
        return tray

    def subs(self, tray):
        return {act.text(): entries for act, entries in tray._subs}

    def test_tray_gives_each_trackball_a_submenu(self):
        tray = self.tray()
        self.assertFalse(tray.act_learn.isVisible())  # the flat entries make way
        self.assertFalse(tray._layers_menu.menuAction().isVisible())
        subs = self.subs(tray)
        self.assertEqual(list(subs), [N + " (1)", N + " (2)"])
        self.assertIs(subs[N + " (1)"].link, self.a)
        self.assertIs(subs[N + " (2)"].link, self.b)
        # their own layers, and the entries act on their own trackball
        self.assertEqual(len(subs[N + " (2)"].layers_menu.actions()), len(self.b.keymap))
        with mock.patch.object(tray, "go_to_layer") as go:
            subs[N + " (2)"].act_layer0.trigger()
            subs[N + " (1)"].layers_menu.actions()[2].trigger()
        self.assertEqual(go.call_args_list, [mock.call(0, self.b), mock.call(2, self.a)])
        with mock.patch.object(self.ctl, "set_learning") as learn:
            subs[N + " (2)"].act_learn.trigger()
        learn.assert_called_once_with(self.b, True)

    def test_learning_ticks_per_trackball(self):
        tray = self.tray()
        subs = self.subs(tray)
        self.ctl.set_learning(self.b, True)
        self.deliver(self.b)  # the firmware's answer
        self.assertTrue(subs[N + " (2)"].act_learn.isChecked())
        self.assertFalse(subs[N + " (1)"].act_learn.isChecked())
        self.ctl.set_learning(self.a, True)
        self.deliver(self.a)  # both learning: the global state didn't change, the tick did
        self.assertTrue(subs[N + " (1)"].act_learn.isChecked())

    def test_submenus_stay_while_nothing_changes(self):
        tray = self.tray()
        before = [act for act, _e in tray._subs]
        self.ctl.layer_changed.emit(self.b)
        tray.sync(self.ctl.settings)
        self.assertEqual([act for act, _e in tray._subs], before)  # an open menu isn't closed

    def test_one_left_goes_back_to_the_flat_menu(self):
        tray = self.tray()
        self.ctl._drop("a", Exception("unplugged"))
        tray.sync(self.ctl.settings)
        self.assertEqual(tray._subs, [])
        self.assertTrue(tray.act_learn.isVisible())
        self.assertEqual(tray.act_learn.text(), "Learn gestures")
        self.assertIs(tray._single.link, self.b)

    def test_icon_and_tooltip_follow_the_one_used_last(self):
        tray = self.tray()
        self.ctl.layer_changed.emit(self.b)
        self.assertIn(f"{N} (2): L0", tray.tooltip(self.ctl.settings))
        self.assertIs(tray._followed_link(), self.b)

    def test_open_kloopy_and_switch_profile(self):
        from types import SimpleNamespace
        tray = self.tray()
        profiles = [SimpleNamespace(path=Path("/p/desk.json"), name="Desk & work", device="nano2"),
                    SimpleNamespace(path=Path("/p/a.json"), name="For the A+", device="aplus")]
        cmd = lambda name: ["kloopy", "--switch-profile", name]
        with mock.patch("kloopy.profile_library.entries", return_value=profiles), \
             mock.patch("kloopy.profiles.ProfileStore"), \
             mock.patch.object(hud.platform_support, "switch_profile_command", cmd, create=True), \
             mock.patch.object(hud.platform_support, "start_detached") as start, \
             mock.patch.object(hud.platform_support, "kloopy_command", lambda *a: ["kloopy", *a]):
            tray._menu.aboutToShow.emit()  # read when the menu opens
            acts = tray._profiles_menu.actions()
            self.assertEqual([a.text() for a in acts], ["Desk && work"])  # only the connected models
            acts[0].trigger()
            [a for a in tray._menu.actions() if a.text() == "Open Kloopy"][0].trigger()
        # Kloopy writes it, with its backup and checks; only the file name, no trackball or serial
        self.assertEqual(start.call_args_list, [mock.call(["kloopy", "--switch-profile", "desk.json"]),
                                                mock.call(["kloopy"])])

    def test_switch_profile_waits_for_a_kloopy_that_has_it(self):
        tray = self.tray()
        with mock.patch.object(hud.platform_support, "switch_profile_command", None, create=True):
            tray._menu.aboutToShow.emit()
        acts = tray._profiles_menu.actions()
        self.assertEqual(len(acts), 1)
        self.assertFalse(acts[0].isEnabled())

    def test_no_profiles(self):
        tray = self.tray()
        with mock.patch("kloopy.profile_library.entries", return_value=[]), \
             mock.patch("kloopy.profiles.ProfileStore"), \
             mock.patch.object(hud.platform_support, "switch_profile_command", lambda n: [], create=True):
            tray._menu.aboutToShow.emit()
        self.assertEqual([a.text() for a in tray._profiles_menu.actions()], ["(No saved profiles)"])


class TrackballNamesTests(unittest.TestCase):
    """The user's own names for trackballs (trackball_names.py) in the tray and the log."""

    SERIALS = {"a": "E6614103E7A1B2C3", "b": "E6614103E7D4E5F6"}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        p = mock.patch("kloopy.trackball_names.default_config_dir", lambda: self.base)
        p.start()
        self.addCleanup(p.stop)
        self.devs = {k: MockPloopyDevice(model=MODEL_NANO2, layer_gestures=True) for k in ("a", "b")}
        self.ring = hud.GestureRing("window", 300)

        def open_devices(known):
            out = []
            for key, dev in self.devs.items():
                if key not in known:
                    link = hud.DeviceLink(dev, key, self.SERIALS.get(key, ""))
                    if link.start():
                        out.append(link)
            return out

        self.ctl = hud.HudController(self.ring, FakeCursor(), hud.HudSettings(delay_ms=0),
                                     open_devices=open_devices, present_keys=lambda: set(self.devs))
        self.ctl.scan()
        self.a, self.b = self.ctl.links["a"], self.ctl.links["b"]

    def tearDown(self):
        self.ctl.stop()
        self.ring.deleteLater()

    def name(self, key, text):
        from kloopy import trackball_names
        trackball_names.put(self.SERIALS[key], text)

    def test_named_and_unnamed(self):
        self.name("b", "Desk")
        self.assertEqual(hud.link_label(self.ctl.links, self.b), "Desk")
        self.assertEqual(hud.link_label(self.ctl.links, self.a), N + " (1)")  # two of one model

    def test_tray_submenus_by_name_read_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            tray = hud.HudTray(self.ctl, Path(tmp) / "hud.json", app)
            self.addCleanup(tray.icon.hide)
            self.name("b", "Desk")  # given in Kloopy while the guide runs
            tray._menu.aboutToShow.emit()  # the menu opens
            names = [act.text() for act, _e in tray._subs]
            self.assertEqual(names, ["Desk", N + " (1)"])
            self.ctl.layer_changed.emit(self.b)
            self.assertIn("Desk: L0", tray.tooltip(self.ctl.settings))
            self.name("b", "Travel")
            tray._menu.aboutToShow.emit()
            self.assertEqual([act.text() for act, _e in tray._subs], [N + " (1)", "Travel"])

    def test_names_per_trackball(self):
        from kloopy.macros import MacroNames
        layer_store = MacroNames(self.base, "layer_names.json")
        layer_store.set("nano2", {1: "Model's name"})  # for a trackball without its own
        layer_store.set("nano2", {1: "B's own"}, self.SERIALS["b"])
        MacroNames(self.base).set("nano2", {0: "A's macro"}, self.SERIALS["a"])
        with mock.patch("kloopy.profiles.default_config_dir", lambda: self.base), \
             mock.patch.object(hud_link, "load_macro_names", _REAL_MACRO_NAMES):
            for link in (self.a, self.b):
                link.refresh_labels()
        self.assertEqual(self.a.layer_names[1], "Model's name")
        self.assertEqual(self.b.layer_names[1], "B's own")
        self.assertEqual(self.a.macro_names, {0: "A's macro"})
        self.assertEqual(self.b.macro_names, {})

    def test_no_serial_number(self):
        self.b.serial = ""
        self.assertEqual(hud.link_label(self.ctl.links, self.b), N + " (2)")
        self.assertEqual(self.b.log_name(), N.removeprefix("Ploopy "))

    def test_damaged_names_file(self):
        from kloopy import trackball_names
        (self.base / trackball_names.FILE_NAME).write_text("{not json", encoding="utf-8")
        self.assertEqual(hud.link_label(self.ctl.links, self.b), N + " (2)")
        (self.base / trackball_names.FILE_NAME).write_text('{"schema": "other", "names": 5}', encoding="utf-8")
        self.assertEqual(hud.link_label(self.ctl.links, self.b), N + " (2)")

    def test_log_never_has_the_serial_or_port(self):
        self.name("a", "Desk")
        with self.assertLogs("kloopy.hud", "INFO") as logs:
            self.ctl._drop("a", Exception("unplugged"))
            self.ctl._drop("b", Exception("unplugged"))
        text = "\n".join(logs.output)
        self.assertIn("Desk", text)
        for serial in self.SERIALS.values():
            self.assertNotIn(serial, text)
            self.assertNotIn(serial[-4:], text)
        self.assertNotIn(" a ", text)  # the key (a device path for real trackballs)


class PerTrackballSettingsTests(unittest.TestCase):
    """hud.json "trackballs": {serial: {what differs}}; the guide uses the sender's."""

    SERIALS = TrackballNamesTests.SERIALS

    def setUp(self):
        self.devs = {k: MockPloopyDevice(model=MODEL_NANO2, layer_gestures=True) for k in ("a", "b")}
        self.ring = hud.GestureRing("window", 360)
        self.cursor = FakeCursor()

        def open_devices(known):
            out = []
            for key, dev in self.devs.items():
                if key not in known:
                    link = hud.DeviceLink(dev, key, self.SERIALS[key])
                    if link.start():
                        out.append(link)
            return out

        settings = hud.HudSettings(delay_ms=5000, trackballs={
            self.SERIALS["a"]: {"delay_ms": 0, "size": 300, "action_message": True}})
        self.ctl = hud.HudController(self.ring, self.cursor, settings,
                                     open_devices=open_devices, present_keys=lambda: set(self.devs))
        self.ctl.scan()
        self.a, self.b = self.ctl.links["a"], self.ctl.links["b"]

    def tearDown(self):
        self.ctl.stop()
        self.ring.deleteLater()

    def deliver(self, link):
        for ev in link.poll():
            self.ctl.handle(link, ev)

    def start(self, key):
        self.devs[key].simulate_gesture([(80, 0, 0)], fired=0)
        self.devs[key]._events.pop()
        self.deliver(self.ctl.links[key])

    def test_reading_hud_json(self):
        a = self.SERIALS["a"]
        s = hud.HudSettings.from_dict({"trackballs": {
            a: {"size": 300, "theme": "light", "delay_ms": "x", "action_message": 1, "layer_message": "all"},
            "": {"size": 300}, "b": "not a dict", "c": {"opacity": 0.5}}})
        # only per-trackball keys with valid values; the look stays common
        self.assertEqual(s.trackballs, {a: {"size": 300, "layer_message": "all"}})
        self.assertEqual(hud.HudSettings.from_dict({}).trackballs, {})  # old files
        self.assertEqual(s.for_trackball(a).size, 300)
        self.assertEqual(s.for_trackball(a).theme, s.theme)
        self.assertIs(s.for_trackball(""), s)  # no serial number: the settings for all
        self.assertIs(s.for_trackball("unknown"), s)

    def test_saved_and_read_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "hud.json"
            hud.save_settings(self.ctl.settings, path)
            self.assertEqual(hud.load_settings(path).trackballs, self.ctl.settings.trackballs)

    def test_each_trackball_its_own_delay_and_size(self):
        self.start("a")
        spin(30)
        self.assertTrue(self.ring.isVisible())  # A: no delay
        self.assertEqual(self.ring.ring_size, 300)
        self.devs["a"]._emit(cc.EVT_GESTURE_END, bytes([0, 1]))
        self.deliver(self.a)
        self.assertTrue(spin_until(lambda: not self.ring.isVisible(), hud.FLASH_MS + hud.FADE_MS + 2000))
        self.start("b")
        spin(30)
        self.assertFalse(self.ring.isVisible())  # B: the 5 s for all
        self.assertEqual(self.ring.ring_size, 360)

    def test_guide_off_for_one_trackball(self):
        self.ctl.settings.trackballs[self.SERIALS["b"]] = {"trackball_on": False, "delay_ms": 0}
        self.start("b")
        spin(30)
        self.assertIsNone(self.ctl._active)
        self.assertFalse(self.ring.isVisible())
        self.devs["b"].simulate_auto_gestures(cc.AUTO_ON)
        self.deliver(self.b)
        self.assertFalse(self.ring.isVisible())  # no held ring either
        self.start("a")
        spin(30)
        self.assertTrue(self.ring.isVisible())  # A still has it

    def test_action_message_only_where_switched_on(self):
        self.devs["b"].simulate_gesture([(80, 0, 0)], fired=0)  # quick: ring never shown
        self.deliver(self.b)
        self.assertFalse(self.ring.isVisible())  # B: off, as for all
        self.ctl.settings.trackballs[self.SERIALS["a"]]["delay_ms"] = 5000
        self.devs["a"].simulate_gesture([(80, 0, 0)], fired=0)
        self.deliver(self.a)
        self.assertTrue(self.ring.message)  # A: its own setting

    def test_held_ring_keeps_its_trackballs_size(self):
        self.devs["a"].simulate_auto_gestures(cc.AUTO_ON)
        self.deliver(self.a)
        self.assertEqual(self.ring.ring_size, 300)
        self.ctl._use(self.b)  # another trackball's settings while it is on screen: not applied
        self.assertEqual(self.ring.ring_size, 300)

    def test_no_serial_number_uses_the_settings_for_all(self):
        self.b.serial = ""
        self.assertIs(self.ctl.settings_for(self.b), self.ctl.settings)


class KeepUnknownSettingsTests(unittest.TestCase):
    def test_save_keeps_keys_it_does_not_know(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "hud.json"
            path.write_text(json.dumps({"size": 400, "trackballs": {"X": {"size": 300}}}), encoding="utf-8")
            s = hud.load_settings(path)
            s.size = 500
            hud.save_settings(s, path)
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(data["trackballs"], {"X": {"size": 300}})  # for a later version
            self.assertEqual(data["size"], 500)
            path.write_text("damaged", encoding="utf-8")
            hud.save_settings(s, path)  # a damaged file is simply replaced
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["size"], 500)


class LeftHandBaseLayerTests(unittest.TestCase):
    """An A+ with the older left-hand setting keeps layer 1 on: transparent buttons and
    gestures take layer 1's action before layer 0's (devices.key_in_effect, base=1)."""

    def setUp(self):
        from kloopy.devices import MODEL_APLUS
        self.dev = MockPloopyDevice(model=MODEL_APLUS, layer_gestures=True)
        self.link = hud.DeviceLink(self.dev, "k")
        self.assertTrue(self.link.start())
        cells = self.dev.model.gesture_cells_col
        for layer, kc in ((0, KC_A), (1, KC_B)):
            self.dev.set_keycode(layer, 0, kc)       # button 1
            self.dev.set_keycode(layer, cells, kc)   # the first gesture cell
        for col in (0, cells):
            self.dev.set_keycode(3, col, 0x0001)     # transparent on layer 3
        self.link.refresh_labels()

    def left_handed(self, on):
        from kloopy.custom_channel import CustomFwConfig, HardwareSettings
        self.link.wheel_cfg = CustomFwConfig(hardware=HardwareSettings(left_handed=on))

    def test_left_hand_takes_layer_1_first(self):
        self.left_handed(True)
        self.assertEqual(self.link.base_layer, 1)
        self.assertEqual(self.link.buttons_for(3)[0][1], "B")
        self.assertEqual(self.link.labels_for(3)[0][0], "B")
        self.link.picture(3, 300, 200)  # draws with the same keys

    def test_without_the_setting_nothing_changes(self):
        self.left_handed(False)
        self.assertEqual(self.link.base_layer, 0)
        self.assertEqual(self.link.buttons_for(3)[0][1], "A")
        self.assertEqual(self.link.labels_for(3)[0][0], "A")
        self.link.wheel_cfg = None  # firmware without the wheel settings: as before
        self.assertEqual(self.link.base_layer, 0)

    def test_only_on_an_a_plus(self):
        link = hud.DeviceLink(MockPloopyDevice(model=MODEL_NANO2, layer_gestures=True), "n")
        from kloopy.custom_channel import CustomFwConfig, HardwareSettings
        link.wheel_cfg = CustomFwConfig(hardware=HardwareSettings(left_handed=True))
        self.assertEqual(link.base_layer, 0)


class KeyLayoutChangeTests(unittest.TestCase):
    """The keyboard layout for shortcuts changed in Kloopy (key_layouts.json) while the guide
    runs: the names follow without reconnecting."""

    SERIAL = "E6614103E7A1B2C3"

    def setUp(self):
        from kloopy.keycodes import parse_keycode
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        p = mock.patch("kloopy.profiles.default_config_dir", lambda: self.base)
        p.start()
        self.addCleanup(p.stop)
        self.dev = MockPloopyDevice(model=MODEL_NANO2, layer_gestures=True)
        self.ctrl_z = parse_keycode("LCTL(KC_Z)")
        self.dev.set_keycode(0, self.dev.model.gesture_cells_col, self.ctrl_z)  # stored with US: Ctrl+Z
        self.ring = hud.GestureRing("window", 300)

        def open_devices(known):
            if "k" in known:
                return []
            link = hud.DeviceLink(self.dev, "k", self.SERIAL)
            return [link] if link.start() else []

        self.ctl = hud.HudController(self.ring, FakeCursor(), hud.HudSettings(delay_ms=0),
                                     open_devices=open_devices, present_keys=lambda: {"k"})
        self.ctl.scan()
        self.link = self.ctl.links["k"]
        self.addCleanup(self.ctl.stop)
        self.addCleanup(self.ring.deleteLater)

    def east(self):
        return self.link.labels_for(0)[0]

    def test_names_follow_a_new_layout(self):
        from kloopy import key_layouts
        before = self.east()
        self.assertIn("Ctrl+Z", before[1])
        key_layouts.put(self.SERIAL, "de")  # Kloopy's Settings page
        self.ctl.settings_folder_changed()  # the guide's folder watcher
        self.assertEqual(self.dev.key_layout, "de")
        self.assertIn("Ctrl+Y", self.east()[1])  # the stored key, read on a German keyboard
        key_layouts.put(self.SERIAL, "us")
        self.ctl.settings_folder_changed()
        self.assertEqual(self.east(), before)

    def test_unchanged_layout_reads_nothing(self):
        with mock.patch.object(self.link, "refresh_labels") as refresh:
            self.ctl.settings_folder_changed()
        refresh.assert_not_called()
        self.assertEqual(self.link.labels_at, 0.0)  # but the next gesture reads them anyway

    def test_refresh_at_a_gesture_applies_it_too(self):
        from kloopy import key_layouts
        key_layouts.put(self.SERIAL, "de")
        self.link.refresh_labels()  # what the reader thread does at a gesture's start
        self.assertEqual(self.dev.key_layout, "de")

    def test_no_serial_number(self):
        self.link.serial = ""
        self.assertFalse(self.link.apply_key_layout())

    def test_reader_reads_again_at_the_next_renewal(self):
        from kloopy import key_layouts
        from types import SimpleNamespace
        # the reader's renewal step, without making a QThread for it
        stand_in = SimpleNamespace(link=self.link, layer=mock.Mock(), labels=mock.Mock())
        reader = SimpleNamespace(_renewal=lambda: hud.LinkReader._renewal(stand_in))
        calls = []
        with mock.patch.object(self.link, "refresh_labels", lambda: calls.append(self.dev.key_layout)), \
             mock.patch.object(self.link, "renew_lease", return_value=False):
            reader._renewal()
            self.assertEqual(calls, [])  # nothing changed: nothing read
            key_layouts.put(self.SERIAL, "de")
            reader._renewal()  # it changed: read now
            reader._renewal()  # and once more
            reader._renewal()  # then not again
        self.assertEqual(calls, ["de", "de"])

if __name__ == "__main__":
    unittest.main()


class KeySignsTests(KeyLayoutChangeTests):
    """The keys in the guide's labels carry the signs of the trackball's keyboard layout
    (keyboard_layouts.show_signs): Ö for ; on a German one. Only while its labels are made."""

    def test_german_signs_in_the_labels(self):
        from kloopy import key_layouts
        from kloopy.keycodes import key_signs_shown, parse_keycode
        col = self.dev.model.gesture_cells_col
        self.dev.set_keycode(0, col, parse_keycode("LCTL(KC_SCLN)"))
        self.link.refresh_labels()
        self.assertNotIn("Ö", self.east()[1])  # US
        key_layouts.put(self.SERIAL, "de")
        self.ctl.settings_folder_changed()
        self.link.refresh_labels()
        self.assertIn("Ö", "".join(self.east()))
        self.assertEqual(key_signs_shown(), {})  # the process setting is back to US afterwards

    def test_two_layouts_do_not_mix(self):
        from kloopy.keycodes import key_signs_shown
        self.dev.key_layout = "de"
        with self.link.key_signs():
            self.assertTrue(key_signs_shown())
        self.assertEqual(key_signs_shown(), {})
