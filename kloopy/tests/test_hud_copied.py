"""The guide's "Copied" message: after the clipboard really changed, never its content."""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PyQt6.QtCore import QObject, pyqtSignal  # noqa: E402

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import hud, platform_support  # noqa: E402
from kloopy import hud_clipboard, hud_link  # noqa: E402
from kloopy import custom_channel as cc  # noqa: E402
from kloopy.custom_channel import GESTURE_NONE  # noqa: E402
from kloopy.devices import MODEL_NANO2  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402
from kloopy.keycodes import parse_keycode  # noqa: E402

from tests.test_hud import FakeCursor, app, setUpModule as _hud_setup, spin, spin_until  # noqa: E402,F401

CTRL_C = parse_keycode("LCTL(KC_C)")


def setUpModule():
    _hud_setup()
    from tests import test_hud
    unittest.addModuleCleanup(test_hud.tearDownModule)
    p = mock.patch.object(hud_link, "load_macro_names", lambda model_id, serial="": {})
    p.start()
    unittest.addModuleCleanup(p.stop)


class FakeClipboard(QObject):
    changed = pyqtSignal()


class CopiedTests(unittest.TestCase):
    def setUp(self):
        self.dev = MockPloopyDevice(model=MODEL_NANO2, layer_gestures=True)
        self.dev.set_keycode(0, self.dev.model.gesture_cells_col, CTRL_C)  # East = Copy
        self.ring = hud.GestureRing("window", 300)

        def open_devices(known):
            if "k" in known:
                return []
            link = hud.DeviceLink(self.dev, "k")
            return [link] if link.start() else []

        self.ctl = hud.HudController(self.ring, FakeCursor(), hud.HudSettings(delay_ms=5000),
                                     open_devices=open_devices, present_keys=lambda: {"k"})
        self.ctl.scan()
        self.link = self.ctl.links["k"]
        self.clip = FakeClipboard()
        self.ctl.attach_clipboard(self.clip)
        self.addCleanup(self.ctl.stop)
        self.addCleanup(self.ring.deleteLater)

    def deliver(self):
        for ev in self.link.poll():
            self.ctl.handle(self.link, ev)

    def copy_gesture(self):
        self.dev.simulate_gesture([(80, 0, 0)], fired=0)  # quick: the ring never shows
        self.deliver()

    def test_after_a_copy_with_the_trackball(self):
        self.copy_gesture()
        self.assertEqual(self.ring.message, "")  # Ctrl+C alone isn't a copy yet
        self.clip.changed.emit()
        self.assertEqual(self.ring.message, "Copied")
        self.ring.grab()
        self.assertTrue(spin_until(lambda: not self.ring.isVisible(), 800 + hud.FADE_MS + 2000))

    def test_ctrl_c_that_copies_nothing_shows_nothing(self):
        self.copy_gesture()
        spin(50)
        self.assertEqual(self.ring.message, "")
        self.assertFalse(self.ring.isVisible())

    def test_other_copies_only_with_all(self):
        self.clip.changed.emit()  # a copy with the keyboard
        self.assertEqual(self.ring.message, "")
        self.ctl.settings.copied_message = "all"
        self.clip.changed.emit()
        self.assertEqual(self.ring.message, "Copied")

    def test_too_late_isnt_the_trackballs(self):
        with mock.patch.object(hud, "COPY_WINDOW_S", 0.0):
            self.copy_gesture()
        self.clip.changed.emit()
        self.assertEqual(self.ring.message, "")

    def test_off(self):
        self.ctl.settings.copied_message = "off"
        self.copy_gesture()
        self.clip.changed.emit()
        self.assertEqual(self.ring.message, "")

    def test_one_message_with_the_action_message(self):
        self.ctl.settings.action_message = True
        with mock.patch.object(self.ring, "show_at", wraps=self.ring.show_at) as show:
            self.copy_gesture()
            self.assertTrue(self.ring.message.startswith("→ "))  # "→ Copy"
            self.clip.changed.emit()
            self.assertEqual(self.ring.message, "Copied")  # replaced where it was
            self.assertEqual(show.call_count, 1)

    def test_not_over_an_open_ring_or_while_paused(self):
        self.dev.simulate_auto_gestures(cc.AUTO_ON)
        self.deliver()
        self.copy_gesture()
        self.clip.changed.emit()
        self.assertEqual(self.ring.message, "")
        self.dev.simulate_auto_gestures(cc.AUTO_OFF)
        self.deliver()
        self.ctl.pause()
        self.ctl.settings.copied_message = "all"
        self.clip.changed.emit()
        self.assertEqual(self.ring.message, "")

    def test_a_gesture_without_copy_doesnt_count(self):
        self.dev.simulate_gesture([(60, 60, 1)], fired=1)  # South-East: Paste
        self.deliver()
        self.clip.changed.emit()
        self.assertEqual(self.ring.message, "")

    def test_light_and_dark(self):
        self.ctl.settings.copied_message = "all"
        with tempfile.TemporaryDirectory() as tmp:
            for theme in ("light", "dark"):
                self.ring.apply_look(hud.HudSettings(theme=theme))
                self.clip.changed.emit()
                self.ring.grab().save(str(Path(tmp) / f"copied-{theme}.png"))
                if os.environ.get("KLOOPY_SHOT_DIR"):
                    self.ring.grab().save(os.path.join(os.environ["KLOOPY_SHOT_DIR"], f"copied-{theme}.png"))
                self.ring.clear_message()


class CopiedSettingsTests(unittest.TestCase):
    def test_defaults_and_broken_files(self):
        s = hud.HudSettings.from_dict({})
        self.assertEqual((s.copied_message, s.copied_message_ms), ("trackball", 800))
        s = hud.HudSettings.from_dict({"copied_message": 3, "copied_message_ms": "x"})
        self.assertEqual((s.copied_message, s.copied_message_ms), ("trackball", 800))
        s = hud.HudSettings.from_dict({"copied_message": "all", "copied_message_ms": 99999})
        self.assertEqual((s.copied_message, s.copied_message_ms), ("all", 3000))

    def test_copy_codes(self):
        for name in ("LCTL(KC_C)", "LGUI(KC_C)", "LCTL(KC_INS)"):
            self.assertTrue(hud.is_copy_code(parse_keycode(name)), name)
        self.assertTrue(hud.is_copy_code(0x007C))  # the Copy key
        for name in ("LCTL(KC_V)", "KC_C", "LCTL(KC_X)"):
            self.assertFalse(hud.is_copy_code(parse_keycode(name)), name)
        self.assertFalse(hud.is_copy_code(0))


class ClipboardWatcherTests(unittest.TestCase):
    def test_signals_close_together_count_once(self):
        with mock.patch.object(hud_clipboard, "clipboard_source", return_value=""):
            w = hud.ClipboardWatcher()
        self.assertFalse(w.ok)
        got = []
        w.changed.connect(lambda: got.append(1))
        w._signal()
        w._signal()  # Klipper sends two for a new text
        self.assertTrue(spin_until(lambda: got, 2000))
        spin(hud.ClipboardWatcher.COLLAPSE_MS + 50)
        self.assertEqual(got, [1])

    def test_where_it_works(self):
        def src(desktop="other", klipper=False, win=False, linux=True, wayland=False):
            env = {"XDG_SESSION_TYPE": "wayland" if wayland else "x11"}
            if not wayland:
                env["WAYLAND_DISPLAY"] = ""
            with mock.patch.object(platform_support, "desktop", return_value=desktop), \
                 mock.patch.object(hud_clipboard, "_klipper_running", return_value=klipper), \
                 mock.patch.object(platform_support, "IS_WINDOWS", win), \
                 mock.patch.object(platform_support, "IS_LINUX", linux), \
                 mock.patch.dict(os.environ, env):
                return hud.clipboard_source(), hud.copied_message_note()
        self.assertEqual(src("kde", klipper=True, wayland=True), ("klipper", ""))
        self.assertEqual(src("kde", klipper=False, wayland=True)[0], "")
        self.assertIn("Klipper", src("kde", klipper=False, wayland=True)[1])
        self.assertEqual(src(win=True, linux=False)[0], "qt")
        self.assertEqual(src()[0], "qt")  # X11
        self.assertEqual(src("gnome", wayland=True)[0], "")
        self.assertEqual(src(linux=False)[0], "")  # macOS


class CopiedDialogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "hud.json"
        for p in (mock.patch.object(platform_support, "autostart_enabled", return_value=False),
                  mock.patch.object(platform_support, "hud_window_mode", return_value="window")):
            p.start()
            self.addCleanup(p.stop)

    def dialog(self, note):
        from kloopy.hud_settings_dialog import HudSettingsDialog
        with mock.patch.object(hud, "copied_message_note", return_value=note):
            return HudSettingsDialog(settings_path=self.path, running=lambda: True, start=lambda: None,
                                     trackballs=lambda s: [])

    def test_saved_where_it_works(self):
        d = self.dialog("")
        self.assertEqual(d.cmb_copied.currentData(), "trackball")
        d.cmb_copied.setCurrentIndex(d.cmb_copied.findData("all"))
        d.spin_copied.setValue(1200)
        d.accept()
        s = hud.load_settings(self.path)
        self.assertEqual((s.copied_message, s.copied_message_ms), ("all", 1200))

    def test_says_why_where_it_doesnt(self):
        hud.save_settings(hud.HudSettings(copied_message="all"), self.path)
        d = self.dialog("This system doesn't tell other programs when something is copied.")
        self.assertFalse(d.cmb_copied.isEnabled())
        self.assertTrue(d._form.isRowVisible(d.lbl_copied_note))
        d.accept()
        self.assertEqual(hud.load_settings(self.path).copied_message, "all")  # kept for another computer


if __name__ == "__main__":
    unittest.main()
