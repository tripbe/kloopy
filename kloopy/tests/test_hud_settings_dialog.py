"""The guide's settings dialog and the start-at-login helpers (no real autostart touched)."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tests_support import qt_app  # noqa: E402

from kloopy import hud, platform_support  # noqa: E402


class HudSettingsDialogTests(unittest.TestCase):
    def setUp(self):
        self.app = qt_app()
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "hud.json"
        patches = [
            mock.patch.object(platform_support, "autostart_enabled", return_value=False),
            mock.patch.object(platform_support, "set_autostart"),
            mock.patch.object(platform_support, "hud_window_mode", return_value="window"),
        ]
        self.mocks = [p.start() for p in patches]
        for p in patches:
            self.addCleanup(p.stop)
        self.addCleanup(self.tmp.cleanup)

    def _dialog(self, running=False):
        from kloopy.hud_settings_dialog import HudSettingsDialog

        self.started = []
        return HudSettingsDialog(settings_path=self.path, running=lambda: running,
                                 start=lambda: self.started.append(True))

    def test_saves_settings_and_starts_guide(self):
        d = self._dialog(running=False)
        d.spin_delay.setValue(400)
        d.sld_size.setValue(500)
        d.cmb_position.setCurrentIndex(d.cmb_position.findData("center"))
        d.sld_opacity.setValue(70)
        d.accept()
        s = hud.load_settings(self.path)
        self.assertEqual((s.enabled, s.delay_ms, s.size, s.position), (True, 400, 500, "center"))
        self.assertAlmostEqual(s.opacity, 0.7)
        self.assertEqual(self.started, [True])

    def test_learn_carry_out_saved(self):
        d = self._dialog(running=True)
        self.assertTrue(d.chk_learn_carry.isChecked())  # default on
        d.chk_learn_carry.setChecked(False)
        d.accept()
        self.assertFalse(hud.load_settings(self.path).learn_carry_out)

    def test_action_message_saved(self):
        d = self._dialog(running=True)
        self.assertFalse(d.chk_message.isChecked())  # default off
        self.assertFalse(d.spin_message.isEnabled())
        d.chk_message.setChecked(True)
        self.assertTrue(d.spin_message.isEnabled())
        d.spin_message.setValue(1200)
        d.accept()
        s = hud.load_settings(self.path)
        self.assertEqual((s.action_message, s.action_message_ms), (True, 1200))

    def test_layer_message_saved(self):
        d = self._dialog(running=True)
        self.assertEqual(d.cmb_layer_message.currentData(), "wheel")  # default
        d.cmb_layer_message.setCurrentIndex(d.cmb_layer_message.findData("off"))
        self.assertFalse(d.spin_layer_message.isEnabled())
        d.cmb_layer_message.setCurrentIndex(d.cmb_layer_message.findData("all"))
        self.assertTrue(d.spin_layer_message.isEnabled())
        d.spin_layer_message.setValue(1500)
        d.accept()
        s = hud.load_settings(self.path)
        self.assertEqual((s.layer_message, s.layer_message_ms), ("all", 1500))

    def test_theme_preview_and_own_colours(self):
        from PyQt6.QtGui import QColor
        d = self._dialog(running=True)
        self.assertTrue(d.color_row.isHidden())
        d.cmb_theme.setCurrentIndex(d.cmb_theme.findData("custom"))
        self.assertFalse(d.color_row.isHidden())
        d.cmb_style.setCurrentIndex(d.cmb_style.findData("pie"))
        with mock.patch("kloopy.hud_settings_dialog.QColorDialog.getColor", return_value=QColor("#123456")):
            d.color_buttons["color_accent"].click()
        self.assertEqual((d.preview.ring.style, d.preview.ring.theme().accent.name()), ("pie", "#123456"))
        self.assertFalse(d.preview.ring.isVisible())
        d.preview.grab()
        with mock.patch("kloopy.hud_settings_dialog.QColorDialog.getColor", return_value=QColor()):
            d.color_buttons["color_back"].click()  # cancelled
        d.accept()
        s = hud.load_settings(self.path)
        self.assertEqual((s.theme, s.style, s.color_accent, s.color_back),
                         ("custom", "pie", "#123456", hud.HudSettings.color_back))

    def test_running_guide_is_not_started_twice_and_off_does_not_start(self):
        d = self._dialog(running=True)
        d.accept()
        self.assertEqual(self.started, [])
        d = self._dialog(running=False)
        d.chk_enabled.setChecked(False)
        d.accept()
        self.assertEqual(self.started, [])
        self.assertFalse(hud.load_settings(self.path).enabled)

    def test_autostart_follows_checkbox(self):
        d = self._dialog()
        d.chk_autostart.setChecked(True)
        d.accept()
        platform_support.set_autostart.assert_called_once_with(True)

    def test_pointer_placement_disabled_without_layer_shell(self):
        hud.save_settings(hud.HudSettings(position="pointer"), self.path)
        platform_support.hud_window_mode.return_value = "plain"
        d = self._dialog()
        self.assertEqual(d.cmb_position.currentData(), "center")
        self.assertFalse(d.cmb_position.model().item(0).isEnabled())

    def test_opacity_is_clamped_when_loaded(self):
        self.path.write_text('{"opacity": 5}', encoding="utf-8")
        self.assertEqual(hud.load_settings(self.path).opacity, 1.0)
        self.path.write_text('{"opacity": 0.01}', encoding="utf-8")
        self.assertEqual(hud.load_settings(self.path).opacity, 0.3)


class AutostartTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    @unittest.skipUnless(hasattr(os, "statvfs"), "not on Windows")
    def test_macos_not_from_the_disk_image(self):
        app = "/Volumes/Kloopy 0.6.0/Kloopy.app/Contents/MacOS/Kloopy"
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(platform_support, "IS_WINDOWS", False), \
                mock.patch.object(platform_support, "IS_MACOS", True), \
                mock.patch.object(platform_support, "autostart_path", return_value=Path(tmp) / "a" / "k.plist"):
            with mock.patch.object(os, "statvfs", return_value=mock.Mock(f_flag=os.ST_RDONLY)):
                with self.assertRaisesRegex(ValueError, "Applications folder"):
                    platform_support.set_autostart(True, [app, "--hud"])
                platform_support.set_autostart(False, [app, "--hud"])  # switching it off always works
                platform_support.set_autostart(True, ["/usr/bin/python3", "kloopy", "--hud"])  # from source
            with mock.patch.object(os, "statvfs", return_value=mock.Mock(f_flag=0)):
                platform_support.set_autostart(True, [app, "--hud"])  # an app on an external disk
            self.assertTrue(platform_support.autostart_enabled())

    def test_linux_desktop_entry(self):
        with mock.patch.object(platform_support, "IS_WINDOWS", False), \
             mock.patch.object(platform_support, "IS_MACOS", False), \
             mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": self.tmp.name}):
            platform_support.set_autostart(True, ["/opt/My Apps/Kloopy.AppImage", "--hud"])
            path = platform_support.autostart_path()
            self.assertEqual(path, Path(self.tmp.name) / "autostart" / "kloopy-hud.desktop")
            text = path.read_text(encoding="utf-8")
            self.assertIn('Exec="/opt/My Apps/Kloopy.AppImage" --hud', text)
            self.assertTrue(platform_support.autostart_enabled())
            platform_support.set_autostart(False)
            self.assertFalse(platform_support.autostart_enabled())

    def test_exec_line_quoting(self):
        """Read back as the Desktop Entry Specification says: unescape, split, %% is a %."""
        import re
        import shlex
        cmd = ["/a/50% off/$HOME `x` \"q\" \\b/K.AppImage", "--hud", "it's", "a;b"]
        line = platform_support.desktop_exec(cmd)
        # shlex, unlike a desktop, keeps the backslash of \$ and \` inside double quotes
        args = [re.sub(r"\\([$`])", r"\1", a) for a in shlex.split(line.replace("\\\\", "\\"))]
        self.assertEqual([a.replace("%%", "%") for a in args], cmd)
        with self.assertRaises(ValueError):
            platform_support.desktop_exec(["/a\nExec=evil"])

    def test_macos_launch_agent(self):
        with mock.patch.object(platform_support, "IS_WINDOWS", False), \
             mock.patch.object(platform_support, "IS_MACOS", True), \
             mock.patch.object(platform_support, "_mac_app_not_installed", return_value=False), \
             mock.patch.object(Path, "home", return_value=Path(self.tmp.name)):
            platform_support.set_autostart(True, ["/Applications/Kloopy.app/Contents/MacOS/Kloopy", "--hud"])
            path = platform_support.autostart_path()
            self.assertEqual(path.parent, Path(self.tmp.name) / "Library" / "LaunchAgents")
            text = path.read_text(encoding="utf-8")
            self.assertIn("<string>--hud</string>", text)
            self.assertIn("<key>RunAtLoad</key>", text)

    def test_hud_command_prefers_appimage(self):
        image = os.path.join(self.tmp.name, "Kloopy.AppImage")
        Path(image).touch()
        with mock.patch.dict(os.environ, {"APPIMAGE": image}), mock.patch.object(platform_support, "IS_LINUX", True):
            with mock.patch.object(sys, "frozen", True, create=True):
                self.assertEqual(platform_support.hud_command(), [image, "--hud"])
                os.environ["APPIMAGE"] = image + ".gone"
                self.assertEqual(platform_support.hud_command(), [sys.executable, "--hud"])
            os.environ["APPIMAGE"] = image  # another program's: Kloopy itself runs from source
            self.assertNotIn(image, platform_support.hud_command())
        env = {k: v for k, v in os.environ.items() if k != "APPIMAGE"}
        with mock.patch.dict(os.environ, env, clear=True):
            cmd = platform_support.hud_command()
            self.assertEqual(cmd[-1], "--hud")
            self.assertTrue(cmd[1].endswith(os.path.join("bin", "kloopy")))



class MacBackgroundAppTests(unittest.TestCase):
    def test_noop_outside_macos(self):
        with mock.patch.object(platform_support, "IS_MACOS", False):
            self.assertFalse(platform_support.macos_background_app())

    def test_guide_asks_for_background_mode(self):
        src = (Path(__file__).resolve().parents[1] / "kloopy" / "hud.py").read_text(encoding="utf-8")
        self.assertIn("platform_support.macos_background_app()", src)


if __name__ == "__main__":
    unittest.main()
