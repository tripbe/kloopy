"""Gesture guide fixes for 0.9 (review findings 1.4-1.8, 5.8): each test fails without its fix."""
from __future__ import annotations

import json
import logging
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from kloopy import hud, hud_settings  # noqa: E402

from test_hud import FakeCursor, app, setUpModule as _hud_setup, spin, spin_until  # noqa: E402,F401


def setUpModule():
    _hud_setup()
    import test_hud
    unittest.addModuleCleanup(test_hud.tearDownModule)


class DamagedSettingsTests(unittest.TestCase):
    """1.8: a damaged hud.json means the guide is off, and a copy is kept before it is overwritten."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "hud.json"

    def test_missing_file_is_as_before(self):
        self.assertTrue(hud_settings.load_settings(self.path).enabled)

    def test_damaged_means_off(self):
        for text in ("{not json", "[1, 2]", "\\xff\\xfe", ""):
            self.path.write_text(text, encoding="utf-8")
            self.assertFalse(hud_settings.load_settings(self.path).enabled, repr(text))

    def test_a_copy_is_kept_before_the_next_save(self):
        self.path.write_text('{"enabled": true, "size": 400', encoding="utf-8")
        hud_settings.save_settings(hud.HudSettings(size=300), self.path)
        copy = self.path.with_name("hud.json.damaged")
        self.assertEqual(copy.read_text(encoding="utf-8"), '{"enabled": true, "size": 400')
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8"))["size"], 300)

    def test_a_good_file_keeps_unknown_keys_and_no_copy(self):
        self.path.write_text('{"enabled": false, "from_a_later_version": 7}', encoding="utf-8")
        hud_settings.save_settings(hud.HudSettings(enabled=False), self.path)
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8"))["from_a_later_version"], 7)
        self.assertFalse(self.path.with_name("hud.json.damaged").exists())


class AppLayerTimingTests(unittest.TestCase):
    """1.7: after the training's pause the program's layer is applied; a trackball that connects
    gets it, the others keep a layer chosen by hand."""

    def setUp(self):
        from kloopy import hud_link
        from kloopy.devices import MODEL_NANO2
        from kloopy.hid_device import MockPloopyDevice
        from kloopy.hud_apps import AppRules
        p = mock.patch.object(hud_link, "load_macro_names", lambda model_id, serial="": {})
        p.start()
        self.addCleanup(p.stop)
        self.devs = {k: MockPloopyDevice(model=MODEL_NANO2, layer_gestures=True) for k in ("a", "b")}
        self.present = {"a", "b"}
        self.ring = hud.GestureRing("window", 300)
        self.addCleanup(self.ring.deleteLater)

        def open_devices(known):
            out = []
            for key in sorted(self.present):
                if key not in known:
                    link = hud.DeviceLink(self.devs[key], key)
                    if link.start():
                        out.append(link)
            return out

        self.ctl = hud.HudController(self.ring, FakeCursor(), hud.HudSettings(delay_ms=0),
                                     open_devices=open_devices, present_keys=lambda: set(self.present))
        self.ctl.app_rules = AppRules(apps={"vlc": 3}, otherwise=0, delay_ms=0)
        self.addCleanup(self.ctl.stop)
        self.ctl.scan()

    def test_after_the_trainings_pause(self):
        self.ctl.pause(10)
        self.ctl.app_in_front(("vlc",))
        self.assertEqual(self.devs["a"].active_layer, 0)  # paused: nothing switches
        self.ctl._pause_until = 0.0
        self.ctl._pause_over()
        self.assertEqual([d.active_layer for d in self.devs.values()], [3, 3])

    def test_a_trackball_that_connects_gets_it_the_others_keep_theirs(self):
        from kloopy.devices import MODEL_NANO2
        from kloopy.hid_device import MockPloopyDevice
        self.present = {"a"}
        self.ctl.links.pop("b").stop()
        self.ctl.app_in_front(("vlc",))
        self.assertEqual(self.devs["a"].active_layer, 3)
        self.devs["a"].active_layer = self.ctl.links["a"].active_layer = 1  # chosen by hand
        self.devs["b"] = MockPloopyDevice(model=MODEL_NANO2, layer_gestures=True)
        self.present = {"a", "b"}
        self.ctl.scan()  # b plugged in
        self.assertEqual(self.devs["b"].active_layer, 3)
        self.assertEqual(self.devs["a"].active_layer, 1)


class SettingsWatcherTests(unittest.TestCase):
    """1.6: app_layers.json edited by hand, in place, is noticed (a folder doesn't tell)."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.hud_json = self.folder / "hud.json"
        self.rules = self.folder / "app_layers.json"
        self.hud_json.write_text("{}", encoding="utf-8")

    def edit_in_place(self, path, text):
        with open(path, "r+", encoding="utf-8") as f:  # same file, no rename: only the file watch sees it
            f.seek(0)
            f.write(text)
            f.truncate()

    def watcher(self):
        w = hud.SettingsWatcher([self.hud_json, self.rules])
        self.addCleanup(w.deleteLater)
        got = []
        w.changed.connect(lambda: got.append(1))
        return w, got

    def test_rules_edited_in_place(self):
        self.rules.write_text('{"apps": {}}', encoding="utf-8")
        _w, got = self.watcher()
        self.edit_in_place(self.rules, '{"apps": {"vlc": 3}}')
        self.assertTrue(spin_until(lambda: got, 3000))

    def test_rules_that_appear_later_are_watched_too(self):
        _w, got = self.watcher()
        self.rules.write_text('{"apps": {}}', encoding="utf-8")  # a new file: the folder says so
        self.assertTrue(spin_until(lambda: got, 3000))
        got.clear()
        self.edit_in_place(self.rules, '{"apps": {"vlc": 3}}')
        self.assertTrue(spin_until(lambda: got, 3000))

    def test_after_a_replace_still_watched(self):
        self.rules.write_text('{"apps": {}}', encoding="utf-8")
        _w, got = self.watcher()
        tmp = self.folder / "app_layers.tmp"
        tmp.write_text('{"apps": {"x": 1}}', encoding="utf-8")
        os.replace(tmp, self.rules)  # as Kloopy saves
        self.assertTrue(spin_until(lambda: got, 3000))
        spin(100)
        got.clear()
        self.edit_in_place(self.rules, '{"apps": {"vlc": 3}}')
        self.assertTrue(spin_until(lambda: got, 3000))


class ErrorLogTests(unittest.TestCase):
    """1.4: the guide's processes log unexpected errors (also without the debug log) and go on;
    a failed save of the guide's settings is said, and the window stays."""

    def setUp(self):
        root = logging.getLogger()
        self._level, self._handlers, self._hook = root.level, list(root.handlers), sys.excepthook
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def tearDown(self):
        sys.excepthook = self._hook
        hud._error_folder = None
        hud._errors_to_file(False)
        hud.configure_logging(False)
        root = logging.getLogger()
        for h in list(root.handlers):
            if h not in self._handlers:
                root.removeHandler(h)
        root.setLevel(self._level)

    def raise_and_hook(self):
        try:
            raise ValueError("boom in a slot")
        except ValueError:
            sys.excepthook(*sys.exc_info())

    def test_logged_to_hud_log_without_the_debug_log(self):
        with mock.patch.dict(os.environ, {"KLOOPY_DEBUG": ""}):
            hud.configure_logging(False, self.folder)
            hud.install_error_log("the gesture guide", self.folder)
            hud.log.info("not written")
            self.assertFalse((self.folder / hud.LOG_FILE).exists())  # nothing until there is an error
            self.raise_and_hook()  # returns: the process goes on
            hud._errors_to_file(False)  # close it (Windows)
        text = (self.folder / hud.LOG_FILE).read_text(encoding="utf-8")
        self.assertIn("Unexpected error in the gesture guide", text)
        self.assertIn("boom in a slot", text)
        self.assertNotIn("not written", text)

    def test_build_hud_installs_it_first(self):
        with mock.patch("kloopy.guide_start.hud_wanted", return_value=False), \
             mock.patch("kloopy.profiles.default_config_dir", lambda: self.folder):
            self.assertIsNone(hud.build_hud([]))
        self.assertIsNot(sys.excepthook, self._hook)

    def test_a_failed_save_is_said_and_the_window_stays(self):
        from kloopy import hud_settings_dialog as hsd, platform_support
        with mock.patch.object(platform_support, "autostart_enabled", return_value=False), \
             mock.patch.object(platform_support, "hud_window_mode", return_value="window"):
            d = hsd.HudSettingsDialog(settings_path=self.folder / "hud.json", running=lambda: True,
                                      start=lambda: None, trackballs=lambda s: [])
            self.addCleanup(d.deleteLater)
            d.show()
            with mock.patch.object(hsd, "save_settings", side_effect=PermissionError(13, "Permission denied")), \
                 mock.patch.object(hsd.QMessageBox, "warning") as warn:
                d.accept()
        warn.assert_called_once()
        self.assertIn("Permission denied", warn.call_args[0][2])
        self.assertTrue(d.isVisible())
        self.assertNotEqual(d.result(), hsd.QDialog.DialogCode.Accepted)


class LogTextTests(unittest.TestCase):
    """5.8 and the status line: no settings path and no line per automatic switch at the normal
    level of hud.log; with the guide off the status says what is really going on."""

    def setUp(self):
        from kloopy import hud_link
        from kloopy.devices import MODEL_NANO2
        from kloopy.hid_device import MockPloopyDevice
        from kloopy.hud_apps import AppRules
        p = mock.patch.object(hud_link, "load_macro_names", lambda model_id, serial="": {})
        p.start()
        self.addCleanup(p.stop)
        self.dev = MockPloopyDevice(model=MODEL_NANO2, layer_gestures=True)
        self.ring = hud.GestureRing("window", 300)
        self.addCleanup(self.ring.deleteLater)

        def open_devices(known, quiet=False):
            if "k" in known:
                return []
            link = hud.DeviceLink(self.dev, "k")
            link.quiet = quiet
            return [link] if link.start() else []

        self.ctl = hud.HudController(self.ring, FakeCursor(), hud.HudSettings(enabled=False, delay_ms=0),
                                     open_devices=open_devices, present_keys=lambda: {"k"})
        self.ctl.app_rules = AppRules(apps={"vlc": 3}, otherwise=0, delay_ms=0)
        self.statuses = []
        self.ctl.status.connect(self.statuses.append)
        self.addCleanup(self.ctl.stop)
        self.ctl.start()

    def test_status_with_the_guide_off(self):
        self.assertTrue(self.statuses)
        self.assertNotIn("gesture events", self.statuses[-1])
        self.assertIn("switching layers by program", self.statuses[-1])

    def test_no_line_per_switch_at_the_normal_level(self):
        with self.assertLogs("kloopy.hud", level="INFO") as logs:
            self.ctl.app_in_front(("vlc",))
            hud.log.info("end")
        self.assertEqual(self.dev.active_layer, 3)
        self.assertFalse(any("app in front" in line for line in logs.output))

    def test_started_line_without_the_path(self):
        import inspect
        src = inspect.getsource(hud.build_hud)
        self.assertNotIn('log.info("Gesture guide started (%s, settings %s)"', src)
        self.assertIn('log.debug("Settings: %s", path)', src)


def _reply(value=None, error=False):
    from PyQt6.QtDBus import QDBusMessage
    call = QDBusMessage.createMethodCall("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", "loadScript")
    return call.createErrorReply("org.freedesktop.DBus.Error.ServiceUnknown", "gone") if error \
        else call.createReply([value])


class FakeKWin:
    def __init__(self, answers):
        self.answers, self.calls = list(answers), []

    def call(self, method, *args):
        self.calls.append(method)
        if method == "loadScript":
            return self.answers.pop(0) if self.answers else _reply(1)
        return _reply(True)


class KWinComesBackTests(unittest.TestCase):
    """1.5: the program in front is known again after a KWin restart, a script KWin didn't take
    is tried again, Esc held is taken again, and Kloopy can read how it is doing."""

    def apps(self, answers):
        from PyQt6.QtCore import QObject, QTimer
        from kloopy import hud_apps
        w = hud_apps.KWinActiveApp.__new__(hud_apps.KWinActiveApp)
        QObject.__init__(w)
        w._kwin, w._script, w.ids, w.state, w.ok = FakeKWin(answers), Path("/x/hud_apps.js"), (), hud_apps.STATE_RETRYING, True
        w._retry = QTimer(w)
        w._retry.setSingleShot(True)
        w._retry.setInterval(10_000)
        w._retry.timeout.connect(w.load)
        self.addCleanup(w.deleteLater)
        return w

    def test_answers(self):
        from kloopy.hud_platform import kwin_loaded
        self.assertTrue(kwin_loaded(_reply(3)))
        self.assertFalse(kwin_loaded(_reply(-1)))  # refused, or loaded already
        self.assertFalse(kwin_loaded(_reply(error=True)))  # KWin not there
        self.assertFalse(kwin_loaded(None))

    def test_not_taken_is_tried_again(self):
        from kloopy import hud_apps
        w = self.apps([_reply(error=True), _reply(4)])
        states = []
        w.state_changed.connect(states.append)
        self.assertFalse(w.load())
        self.assertEqual(w.state, hud_apps.STATE_RETRYING)
        self.assertTrue(w._retry.isActive())
        w._retry.timeout.emit()  # the next try
        self.assertEqual(w.state, hud_apps.STATE_ON)
        self.assertFalse(w._retry.isActive())
        self.assertEqual(states, [hud_apps.STATE_ON])
        self.assertEqual(w._kwin.calls.count("start"), 1)

    def test_kwin_restart_loads_it_again(self):
        w = self.apps([_reply(1), _reply(2)])
        w.load()
        w.ids = ("vlc",)
        w._kwin_back()  # KWin's service appeared again
        self.assertEqual(w._kwin.calls.count("loadScript"), 2)
        self.assertEqual(w.ids, ())  # the program in front is told again, also if it is the same
        got = []
        w.changed.connect(got.append)
        w.deliver("vlc", "")
        self.assertEqual(got, [("vlc",)])

    def test_esc_held_is_taken_again(self):
        from PyQt6.QtCore import QObject
        from kloopy import hud_esc
        k = hud_esc.KWinEscKey.__new__(hud_esc.KWinEscKey)
        QObject.__init__(k)
        self.addCleanup(k.deleteLater)
        loads = []
        k._load = lambda: loads.append(1)
        k.held, k.digits = False, 0
        k._kwin_back()
        self.assertEqual(loads, [])  # not held: nothing to take
        k.held = True
        k._kwin_back()
        self.assertEqual(loads, [1])

    def test_status_for_kloopy(self):
        from kloopy import hud_apps
        with tempfile.TemporaryDirectory() as run, mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": run}):
            self.assertIsNone(hud_apps.read_status())
            hud_apps.write_status(hud_apps.STATE_RETRYING)
            self.assertEqual(hud_apps.read_status(), hud_apps.STATE_RETRYING)
            hud_apps.write_status(hud_apps.STATE_ON)
            self.assertEqual(hud_apps.read_status(), hud_apps.STATE_ON)


class HalfWrittenTests(unittest.TestCase):
    """A running guide and a settings file an editor writes in place: emptied first, written a
    moment later. The settings in use stay meanwhile; "damaged means off" is only for the start."""

    def setUp(self):
        from kloopy import hud_link
        from kloopy.devices import MODEL_NANO2
        from kloopy.hid_device import MockPloopyDevice
        from kloopy.hud_apps import AppRules
        p = mock.patch.object(hud_link, "load_macro_names", lambda model_id, serial="": {})
        p.start()
        self.addCleanup(p.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.hud_json = self.folder / "hud.json"
        self.rules = self.folder / "app_layers.json"
        self.hud_json.write_text('{"enabled": true, "size": 300}', encoding="utf-8")
        self.rules.write_text('{"apps": {"vlc": 3}}', encoding="utf-8")
        self.dev = MockPloopyDevice(model=MODEL_NANO2, layer_gestures=True)
        self.ring = hud.GestureRing("window", 300)
        self.addCleanup(self.ring.deleteLater)

        def open_devices(known, quiet=False):
            if "k" in known:
                return []
            link = hud.DeviceLink(self.dev, "k")
            link.quiet = quiet
            return [link] if link.start() else []

        self.ctl = hud.HudController(self.ring, FakeCursor(), hud_settings.load_settings(self.hud_json),
                                     open_devices=open_devices, present_keys=lambda: {"k"})
        self.ctl.settings_file, self.ctl.rules_path = self.hud_json, self.rules
        self.ctl.app_rules = AppRules(apps={"vlc": 3})
        self.ctl._reload_retry.setInterval(50)
        self.ctl._rules_retry.setInterval(50)
        self.quits = []
        self.ctl.quit_wanted.connect(lambda: self.quits.append(1))
        self.addCleanup(self.ctl.stop)
        self.ctl.start()
        self.watcher = hud.SettingsWatcher([self.hud_json, self.rules])
        self.addCleanup(self.watcher.deleteLater)
        self.watcher.changed.connect(self.ctl.reload_settings_file)

    def write_in_place(self, path, text):
        with open(path, "r+", encoding="utf-8") as f:
            f.seek(0)
            f.write(text)
            f.truncate()

    def test_hud_json_emptied_then_written(self):
        self.write_in_place(self.hud_json, "")  # the editor's first step
        self.assertTrue(spin_until(lambda: self.ctl._reload_retry.isActive(), 3000))
        self.assertTrue(self.ctl.settings.enabled)  # what is in use stays
        self.assertTrue(self.ctl.links)
        self.assertEqual(self.quits, [])
        self.write_in_place(self.hud_json, '{"enabled": true, "size": 420}')  # the second step
        self.assertTrue(spin_until(lambda: self.ctl.settings.size == 420, 3000))
        self.assertEqual(self.quits, [])

    def test_still_damaged_later_is_read_again_and_nothing_quits(self):
        self.write_in_place(self.hud_json, '{"enabled": tr')
        self.assertTrue(spin_until(lambda: self.ctl._reload_retry.isActive(), 3000))
        spin(200)  # several tries
        self.assertTrue(self.ctl.settings.enabled)
        self.assertEqual(self.quits, [])

    def test_rules_emptied_then_written(self):
        self.write_in_place(self.rules, "")
        self.assertTrue(spin_until(lambda: self.ctl._rules_retry.isActive(), 3000))
        self.assertEqual(self.ctl.app_rules.apps, {"vlc": 3})  # the rules in use stay
        self.write_in_place(self.rules, '{"apps": {"vlc": 3, "org.kde.konsole": 2}}')
        self.assertTrue(spin_until(lambda: self.ctl.app_rules.apps.get("org.kde.konsole") == 2, 3000))

    def test_the_start_still_says_off(self):
        self.hud_json.write_text("", encoding="utf-8")
        self.assertFalse(hud_settings.load_settings(self.hud_json).enabled)


class MacWinRobustTests(unittest.TestCase):
    """From the review of the macOS and Windows parts: a failing look is said once and doesn't
    reach Qt (before 0.9 that ended the guide; now it would fill hud.log), and Windows' reason
    is logged when Esc isn't free."""

    def test_mac_failing_look_said_once_then_slower_then_back(self):
        from kloopy import mac_front_app as mf
        state = {"fail": True}

        def read():
            if state["fail"]:
                raise OSError("NSWorkspace went away")
            return ("com.apple.safari",)
        w = mf.MacActiveApp(read=read)
        self.addCleanup(w.stop)
        got = []
        w.changed.connect(got.append)
        with self.assertLogs("kloopy.hud", level="WARNING") as logs:
            w.look()
            w.look()  # no second line
            hud.log.warning("end")
        self.assertEqual(sum("can't be read" in line for line in logs.output), 1)
        self.assertEqual(w._timer.interval(), mf.SLOW_MS)
        state["fail"] = False
        w.look()
        self.assertEqual(w._timer.interval(), mf.LOOK_MS)
        self.assertEqual(got, [("com.apple.safari",)])

    def test_windows_failing_look_said_once(self):
        from kloopy import win_front_app as wa
        from tests.test_win_front_app import FakeApi
        api = FakeApi()
        api.windows[1] = ("Qt", 200, r"C:\x\vlc.exe")
        api.front = 1
        w = wa.WinActiveApp(api)
        self.addCleanup(w.stop)
        app.processEvents()
        broken = mock.patch.object(api, "foreground", side_effect=OSError("access denied"))
        with self.assertLogs("kloopy.hud", level="WARNING") as logs, broken:
            w._look()
            w._look()
            hud.log.warning("end")
        self.assertEqual(sum("can't be read" in line for line in logs.output), 1)
        w._look()  # works again
        self.assertFalse(w._failed)

    def test_windows_esc_not_free_says_why(self):
        from kloopy import win_esc as we

        class Busy:
            last_error = 1409

            def take(self):
                return False

            def give_back(self):
                pass
        k = we.WinEscKey(Busy())
        self.addCleanup(k.stop)
        with self.assertLogs("kloopy.hud", level="INFO") as logs:
            k.grab()
        self.assertFalse(k.held)
        self.assertTrue(any("1409" in line for line in logs.output))

    @unittest.skipUnless(sys.platform == "darwin", "AppKit is macOS's")
    def test_mac_reader_with_its_pool(self):
        from kloopy import mac_front_app as mf
        read = mf._reader()
        for _ in range(3):
            read()  # each look pushes and pops an autorelease pool


class CursorShortcutTests(unittest.TestCase):
    """The pointer-position shortcut has a session name: nothing is left in KDE's shortcut
    settings; the one an older guide left there is removed once."""

    def test_session_name_in_the_script(self):
        with tempfile.TemporaryDirectory() as run, mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": run}):
            script = hud.KWinCursor._write_script("org.kloopy.Hud.p1")
            text = script.read_text(encoding="utf-8")
        self.assertIn('registerShortcut("_k_session:kloopy-hud-cursor"', text)
        self.assertTrue(hud.KWinCursor.SHORTCUT.startswith("_k_session:"))

    def test_the_old_entry_is_removed_once(self):
        from PyQt6.QtCore import QObject
        from PyQt6.QtDBus import QDBusMessage
        from kloopy import hud_platform as hp

        def reply(names):
            call = QDBusMessage.createMethodCall("org.kde.kglobalaccel", "/component/kwin",
                                                 "org.kde.kglobalaccel.Component", "shortcutNames")
            return call.createReply([names])

        for names, removed in ((["Walk Through Windows", hp.KWinCursor.OLD_SHORTCUT], True),
                               (["Walk Through Windows"], False)):
            c = hp.KWinCursor.__new__(hp.KWinCursor)
            QObject.__init__(c)
            self.addCleanup(c.deleteLater)
            c._bus = None
            c._accel = mock.Mock()
            c._accel.call.return_value = reply(names)
            with mock.patch("PyQt6.QtDBus.QDBusInterface") as iface:
                c._forget_old_shortcut()
            if removed:
                iface.return_value.call.assert_called_once_with("unregister", "kwin", hp.KWinCursor.OLD_SHORTCUT)
            else:
                iface.return_value.call.assert_not_called()


class FewerReadsTests(unittest.TestCase):
    """Labels are read again when Kloopy says it wrote to a trackball ("refresh"), not at every
    gesture (about a dozen exchanges each time); otherwise at most once a minute."""

    def setUp(self):
        from kloopy import hud_link
        from kloopy.devices import MODEL_NANO2
        from kloopy.hid_device import MockPloopyDevice
        p = mock.patch.object(hud_link, "load_macro_names", lambda model_id, serial="": {})
        p.start()
        self.addCleanup(p.stop)
        self.dev = MockPloopyDevice(model=MODEL_NANO2, layer_gestures=True)
        self.ring = hud.GestureRing("window", 300)
        self.addCleanup(self.ring.deleteLater)

        def open_devices(known):
            if "k" in known:
                return []
            link = hud.DeviceLink(self.dev, "k")
            return [link] if link.start() else []

        self.ctl = hud.HudController(self.ring, FakeCursor(), hud.HudSettings(delay_ms=0),
                                     open_devices=open_devices, present_keys=lambda: {"k"})
        self.addCleanup(self.ctl.stop)
        self.ctl.scan()
        self.link = self.ctl.links["k"]

    def test_not_at_every_gesture(self):
        from kloopy import hud_link
        self.assertGreaterEqual(hud_link.LABELS_MAX_AGE_S, 30)

    def test_kloopy_wrote_reads_again(self):
        from kloopy.keycodes import parse_keycode
        col = self.dev.model.gesture_cells_col
        self.dev.set_keycode(0, col, parse_keycode("LCTL(KC_Z)"))  # Kloopy wrote this
        self.link.labels_at = 1e12  # fresh as far as the guide knows
        self.ctl.trackballs_written()
        self.assertEqual(self.link.labels_for(0)[0][1], "Ctrl+Z")

    def test_a_reader_link_reads_at_the_next_gesture(self):
        self.ctl.readers["k"] = mock.Mock()  # as if a reader thread owned it
        self.addCleanup(self.ctl.readers.pop, "k", None)
        self.link.labels_at = 1e12
        with mock.patch.object(self.link, "refresh_labels", side_effect=AssertionError("not here")):
            self.ctl.trackballs_written()
        self.assertEqual(self.link.labels_at, 0.0)  # the reader thread reads at the next START

    def test_the_message(self):
        import threading
        from tests.tests_support import own_name
        name = own_name("kr")
        with mock.patch.object(hud, "instance_name", return_value=name):
            server = hud._single_instance(app)
            self.addCleanup(server.close)
            got = []
            server.listener.refreshRequested.connect(lambda: got.append("refresh"))
            server.listener.pauseRequested.connect(lambda: got.append("pause"))
            sent = []
            sender = threading.Thread(target=lambda: sent.append(hud.tell_guide_trackball_written()), daemon=True)
            sender.start()
            self.assertTrue(spin_until(lambda: got and sent, 5000))
            sender.join(1)
        self.assertEqual((sent, got), ([True], ["refresh"]))

    def test_no_guide_is_quick_and_quiet(self):
        import time
        with mock.patch.object(hud, "guide_name_taken", return_value=False):
            t = time.monotonic()
            self.assertFalse(hud.tell_guide_trackball_written())
            self.assertLess(time.monotonic() - t, 1.0)
        with mock.patch.object(hud, "guide_name_taken", side_effect=OSError("gone")):
            self.assertFalse(hud.tell_guide_trackball_written())


class OneConnectionTests(unittest.TestCase):
    """Commands for a trackball with a reader thread (a switch by program, Esc's gestures off,
    the tray's layer and learn entries) run in that thread, on its one connection: no second
    one (hidapi on Windows and macOS isn't made for two)."""

    def make(self, wakes: bool):
        import select
        import threading
        import time as _time
        from kloopy import hud_link
        from kloopy.devices import MODEL_NANO2
        from kloopy.hid_device import MockPloopyDevice
        p = mock.patch.object(hud_link, "load_macro_names", lambda model_id, serial="": {})
        p.start()
        self.addCleanup(p.stop)

        class Waiting(MockPloopyDevice):
            """A simulated trackball the reader thread can wait on: woken by its pipe (as hidraw),
            or not at all (as hidapi: the wait runs out)."""
            can_wake = wakes

            def wait_event(self, timeout_s, wake_fd=None):
                if wake_fd is not None:
                    select.select([wake_fd], [], [], timeout_s)
                else:
                    _time.sleep(min(timeout_s, 2.0))
                return None

        self.dev = Waiting(model=MODEL_NANO2, layer_gestures=True)
        self.ring = hud.GestureRing("window", 300)
        self.addCleanup(self.ring.deleteLater)

        def open_devices(known):
            if "k" in known:
                return []
            link = hud.DeviceLink(self.dev, "k")
            return [link] if link.start() else []

        self.ctl = hud.HudController(self.ring, FakeCursor(), hud.HudSettings(delay_ms=0),
                                     open_devices=open_devices, present_keys=lambda: {"k"})
        self.addCleanup(self.ctl.stop, True)
        self.ctl.scan()
        self.assertIn("k", self.ctl.readers)  # a reader thread owns it
        self.main = threading.get_ident()
        return self.ctl.links["k"]

    @unittest.skipIf(sys.platform == "win32", "Windows can't wait on a pipe this way, and has no hidraw")
    def test_hidraw_at_once_in_the_reader_thread(self):
        import threading
        import time as _time
        link = self.make(wakes=True)
        got = []
        t = _time.monotonic()
        self.ctl.run_on_link(link, lambda l: (True, str(threading.get_ident())), lambda ok, text: got.append((ok, text)))
        self.assertTrue(spin_until(lambda: got, 3000))
        self.assertLess(_time.monotonic() - t, 1.0)
        self.assertTrue(got[0][0], got[0][1])
        self.assertNotEqual(got[0][1], str(self.main))

    def test_hidapi_quick_while_a_command_is_likely(self):
        import time as _time
        from kloopy.hud_apps import AppRules
        self.make(wakes=False)
        self.ctl.app_rules = AppRules(apps={"vlc": 3}, otherwise=0, delay_ms=0)
        self.ctl._reader_pace()
        self.assertTrue(self.ctl.readers["k"].quick)  # switching by program is on
        spin(600)  # the long wait that started before pace changed has run out
        t = _time.monotonic()
        self.ctl.app_in_front(("vlc",))
        self.assertTrue(spin_until(lambda: self.dev.active_layer == 3, 3000))
        self.assertLess(_time.monotonic() - t, 1.0)

    def test_no_second_connection(self):
        from kloopy import hid_device, live_layer
        link = self.make(wakes=sys.platform != "win32")
        refuse = mock.patch.object(hid_device, "PloopyDevice", side_effect=AssertionError("a second connection"))
        with refuse, mock.patch.object(live_layer, "go_to_layer", side_effect=AssertionError("second")), \
             mock.patch.object(live_layer, "set_learning", side_effect=AssertionError("second")):
            results = []
            self.ctl.learning_result.connect(lambda ok, text: results.append(("learn", ok)))
            self.ctl.set_learning(link, True)  # the tray's Learn gestures
            self.assertTrue(spin_until(lambda: results, 3000))
            tray = hud.HudTray(self.ctl, Path(tempfile.mkdtemp()) / "hud.json", app)
            self.addCleanup(tray.icon.hide)
            tray.layer_result.connect(lambda ok, text: results.append(("layer", ok)))
            tray.go_to_layer(2, link)
            self.assertTrue(spin_until(lambda: len(results) == 2, 3000))
        self.assertEqual(results, [("learn", True), ("layer", True)])
        self.assertEqual(self.dev.active_layer, 2)


class TwoTrackballsHeldTests(unittest.TestCase):
    """Two trackballs: a ring held open on one (gestures without a held button) mustn't hide the
    other's gestures. Seen on Windows: Nano 2 with a gesture layer, Adept without, a switch by
    program put both on that layer; the Adept's gestures didn't show."""

    def setUp(self, cursor=None):
        from kloopy import hud_link
        from kloopy.custom_channel import AUTO_ON
        from kloopy.devices import MODEL_NANO2
        from kloopy.hid_device import MockPloopyDevice
        p = mock.patch.object(hud_link, "load_macro_names", lambda model_id, serial="": {})
        p.start()
        self.addCleanup(p.stop)
        self.AUTO_ON = AUTO_ON
        self.devs = {k: MockPloopyDevice(model=MODEL_NANO2, layer_gestures=True) for k in ("nano", "adept")}
        self.ring = hud.GestureRing("window", 300)
        self.addCleanup(self.ring.deleteLater)

        def open_devices(known):
            out = []
            for key, dev in self.devs.items():
                if key not in known:
                    link = hud.DeviceLink(dev, key)
                    if link.start():
                        out.append(link)
            return out

        self.cursor = cursor or FakeCursor()
        self.ctl = hud.HudController(self.ring, self.cursor, hud.HudSettings(delay_ms=0),
                                     open_devices=open_devices, present_keys=lambda: set(self.devs))
        self.addCleanup(self.ctl.stop)
        self.ctl.scan()

    def deliver(self, key):
        link = self.ctl.links[key]
        for ev in link.poll():
            self.ctl.handle(link, ev)

    def nano_mode_on(self):
        self.devs["nano"].simulate_auto_gestures(self.AUTO_ON)
        self.deliver("nano")

    def adept_gesture(self, end=True):
        dev = self.devs["adept"]
        dev.simulate_gesture([(20, 0, 255), (60, 0, 0)], fired=0)
        last = dev._events.pop()
        self.deliver("adept")
        spin(30)
        if end:
            dev._events.append(last)
            self.deliver("adept")

    def test_a_gesture_on_the_other_trackball_takes_the_ring(self):
        self.nano_mode_on()
        self.assertIs(self.ctl._held, self.ctl.links["nano"])
        self.adept_gesture(end=False)
        self.assertIsNone(self.ctl._held)
        self.assertIs(self.ctl._active, self.ctl.links["adept"])
        self.assertEqual(self.ring.hot, 0)  # the Adept's direction lights up
        dev = self.devs["adept"]
        dev._emit(hud.EVT_GESTURE_END, bytes([0, 1, 1]))
        self.deliver("adept")
        self.assertTrue(spin_until(lambda: self.ctl._held is self.ctl.links["nano"], 3000))  # back after the flash

    def test_a_quick_gesture_gives_it_back_at_once(self):
        self.ctl.apply_settings(hud.HudSettings(delay_ms=5000))
        self.nano_mode_on()
        self.adept_gesture()  # over before the delay: the ring never showed for it
        self.assertIs(self.ctl._held, self.ctl.links["nano"])

    def test_the_held_ring_waiting_for_its_place_doesnt_take_it_back(self):
        class Later:
            def __init__(self):
                self.waiting = []

            def request(self, callback):
                self.waiting.append(callback)
        self.ctl.cursor = later = Later()
        self.nano_mode_on()  # its ring waits for the pointer's position
        self.assertIs(self.ctl._held, self.ctl.links["nano"])
        self.devs["adept"].simulate_gesture([(20, 0, 255)], fired=0)
        self.devs["adept"]._events.pop()
        self.deliver("adept")
        for cb in list(later.waiting):  # the held ring's position arrives late, then the Adept's
            cb(None)
        spin(30)
        self.assertIs(self.ctl._active, self.ctl.links["adept"])
        self.assertIsNone(self.ctl._held)

    def test_a_mode_the_guides_switch_started_opens_when_its_ball_moves(self):
        nano = self.ctl.links["nano"]
        self.ctl._app_switched_at["nano"] = time.monotonic()  # the guide just switched it
        self.nano_mode_on()
        self.assertIsNone(self.ctl._held)  # not on a trackball that may not be in use
        self.adept_gesture()
        self.assertIsNone(self.ctl._held)  # nor after the Adept's gesture
        self.devs["nano"].simulate_gesture([(20, 0, 255)], fired=0)  # the Nano's ball moves
        self.devs["nano"]._events.pop()
        self.deliver("nano")
        self.assertIs(self.ctl._held, nano)

    def unused_mode(self):
        """The guide's switch started the Nano's mode, and its ball hasn't moved yet."""
        self.ctl._app_switched_at["nano"] = time.monotonic()
        self.nano_mode_on()
        self.assertEqual(self.ctl._auto_unused, {"nano"})

    def nano_gesture(self):
        self.devs["nano"].simulate_gesture([(20, 0, 255)], fired=0)
        self.deliver("nano")

    def test_unplugged_before_its_ball_moved(self):
        self.unused_mode()
        self.ctl._drop("nano", OSError("unplugged"))
        self.devs["nano"].simulate_auto_gestures(0)
        self.devs["nano"]._events.clear()
        self.ctl.scan()
        self.nano_gesture()
        self.assertIsNone(self.ctl._held)  # an ordinary gesture: no ring that stays

    def test_mode_ended_while_paused(self):
        self.unused_mode()
        self.ctl.pause(60)
        self.devs["nano"].simulate_auto_gestures(0)
        self.deliver("nano")
        self.ctl._pause_until = 0.0
        self.nano_gesture()
        self.assertIsNone(self.ctl._held)

    def test_stopped_before_its_ball_moved(self):
        self.unused_mode()
        self.ctl.stop()
        self.assertEqual((self.ctl._auto_unused, self.ctl._app_switched_at, self.ctl._app_msgs), (set(), {}, {}))

    def test_the_trackball_that_took_the_ring_is_unplugged(self):
        self.nano_mode_on()
        self.adept_gesture(end=False)
        self.ctl._drop("adept", OSError("unplugged"))
        self.assertIs(self.ctl._held, self.ctl.links["nano"])

    def test_one_message_for_trackballs_switched_at_once(self):
        shown = []
        real = self.ctl._show_message
        self.ctl._show_message = lambda text, color, ms, link=None: (shown.append(text), real(text, color, ms, link))
        from kloopy.hud_apps import AppRules
        self.ctl.links["nano"].layer_names = {0: "Base", 3: "Media"}
        self.ctl.links["adept"].layer_names = {0: "Base", 3: "Browsing"}
        self.ctl.app_rules = AppRules(apps={"vlc": 3}, otherwise=0, delay_ms=0)
        self.ctl.app_in_front(("vlc",))
        self.assertEqual(shown[-1], "Media · Browsing")


class GestureLayerRingTests(TwoTrackballsHeldTests):
    """Seen on Windows: Chrome -> layer 4, which makes the ball gestures on both trackballs. Once
    a ball moved there, the ring held open by that layer blocked switching by program, so the
    layer never went back. A ring only the layer holds open doesn't block; one the user opened
    still waits, and only for its own trackball."""

    def setUp(self):
        super().setUp()
        from kloopy.hud_apps import AppRules
        for link in self.ctl.links.values():
            link.gesture_layers = {4}
            link.layer_names = {0: "Base", 4: "Browsing"}
        self.ctl.app_rules = AppRules(apps={"chrome": 4}, otherwise=0, delay_ms=0)
        self.shown = []
        real = self.ctl._show_message
        self.ctl._show_message = lambda text, color, ms, link=None: (self.shown.append(text), real(text, color, ms, link))

    def layers(self):
        return [self.devs[k].active_layer for k in ("nano", "adept")]

    def test_leaving_the_program_switches_back_with_the_ring_open(self):
        from kloopy.custom_channel import AUTO_OFF
        self.ctl.app_in_front(("chrome",))
        self.assertEqual(self.layers(), [4, 4])
        self.ctl._app_switched_at.clear()
        self.devs["adept"].simulate_auto_gestures(self.AUTO_ON)  # layer 4 makes the gestures
        self.deliver("adept")
        self.assertIs(self.ctl._held, self.ctl.links["adept"])
        self.shown.clear()
        self.ctl.app_in_front(("notepad",))  # another program: back to 0, not waiting for the ring
        self.assertEqual(self.layers(), [0, 0])
        self.assertFalse(self.ctl._app_waiting)
        self.devs["adept"].simulate_auto_gestures(AUTO_OFF)  # the firmware: layer 4 left, gestures off
        self.deliver("adept")
        self.assertIsNone(self.ctl._held)
        self.assertIn("Base", self.shown)  # the switch's message, once the ring had gone

    def test_a_message_that_waited_long_is_old_news(self):
        self.ctl.app_in_front(("chrome",))
        self.layer_ring()
        self.shown.clear()
        self.ctl.app_in_front(("notepad",))
        self.ctl._after_close_until = 0.0
        self.layer_left()
        self.assertEqual(self.shown, [])
        self.assertIsNone(self.ctl._held)

    def layer_ring(self, key="adept"):
        """That trackball's ball moves on the gesture layer: its ring is held open by the layer."""
        self.ctl._app_switched_at.clear()
        self.devs[key].simulate_auto_gestures(self.AUTO_ON)
        self.deliver(key)

    def layer_left(self, key="adept"):
        from kloopy.custom_channel import AUTO_OFF
        self.devs[key].simulate_auto_gestures(AUTO_OFF)  # the firmware ends the mode with the layer
        self.deliver(key)

    def test_enter_and_leave_twice_with_and_without_a_moved_ball(self):
        for moved in (True, False, True):
            self.ctl.app_in_front(("chrome",))
            self.assertEqual(self.layers(), [4, 4], moved)
            if moved:
                self.layer_ring()
                self.assertIs(self.ctl._held, self.ctl.links["adept"])
            self.shown.clear()
            self.ctl.app_in_front(("notepad",))
            self.assertEqual(self.layers(), [0, 0], moved)
            if moved:
                self.layer_left()
            self.assertIsNone(self.ctl._held)
            self.assertIn("Base", self.shown, moved)

    def test_a_program_change_during_a_gesture_in_the_held_ring_waits_for_its_end(self):
        self.ctl.app_in_front(("chrome",))
        self.layer_ring()
        dev = self.devs["adept"]
        dev.simulate_gesture([(30, 0, 255)], fired=0)  # a flick in the held ring, still moving
        end = dev._events.pop()
        self.deliver("adept")
        self.assertIs(self.ctl._active, self.ctl.links["adept"])
        self.ctl.app_in_front(("notepad",))
        self.assertEqual(self.layers(), [0, 4])  # the Nano at once; the Adept after its flick
        dev._events.append(end)
        self.deliver("adept")
        self.assertEqual(self.layers(), [0, 0])

    def test_ask_first_with_the_layer_ring(self):
        from kloopy.hud_apps import AppRules
        self.ctl.app_rules = AppRules(apps={"chrome": 4}, otherwise=0, delay_ms=0, ask=True)
        self.ctl.app_in_front(("chrome",))
        self.assertTrue(self.ctl._prompt.asking())
        self.addCleanup(self.ctl._prompt.deleteLater)
        self.ctl._app_answer(True)
        self.assertEqual(self.layers(), [4, 4])
        self.layer_ring()
        self.ctl.app_in_front(("notepad",))  # going back isn't asked, also with the ring open
        self.assertFalse(self.ctl._prompt.asking())
        self.assertEqual(self.layers(), [0, 0])
        self.layer_left()
        self.ctl.app_in_front(("chrome",))  # the program came anew: asked again
        self.assertTrue(self.ctl._prompt.asking())

    def test_a_layer_chosen_with_a_number_key_stays(self):
        self.ctl.apply_settings(hud.HudSettings(delay_ms=0, digits_choose_layer=True))
        self.ctl.app_in_front(("chrome",))
        self.layer_ring()
        self.ctl.digit_pressed(2)  # chosen with a key in the ring held by layer 4
        self.assertEqual(self.devs["adept"].active_layer, 2)
        self.layer_left()
        self.ctl.app_in_front(("notepad",))
        self.assertEqual(self.layers(), [0, 2])  # the Nano goes back; the Adept's own choice stays

    def test_a_ring_the_user_opened_waits_but_only_for_its_trackball(self):
        self.devs["nano"].active_layer = self.ctl.links["nano"].active_layer = 1  # not a gesture layer
        self.devs["nano"].simulate_auto_gestures(self.AUTO_ON)  # Gestures on, by the user
        self.deliver("nano")
        self.assertIs(self.ctl._held, self.ctl.links["nano"])
        self.ctl.app_in_front(("chrome",))
        self.assertEqual(self.layers(), [1, 4])  # the Adept switched; the Nano waits
        self.assertTrue(self.ctl._app_waiting)
        self.ctl.close_held()  # the user ends it
        self.assertEqual(self.layers(), [4, 4])


if __name__ == "__main__":
    unittest.main()
