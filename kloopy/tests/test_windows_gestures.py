"""Windows: recommended Windows 11 gestures and Windows shortcut names (any host system)."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from kloopy import custom_channel as cc, keycodes  # noqa: E402
from kloopy.devices import DEFAULT_GESTURE_KEYCODES  # noqa: E402
from kloopy.keycodes import QK_LCTL, QK_LGUI, describe_keycode, parse_keycode  # noqa: E402


def as_windows():
    return mock.patch.multiple(keycodes, _IS_WINDOWS=True, _IS_MACOS=False)


def as_kde():
    return mock.patch.multiple(keycodes, _IS_WINDOWS=False, _IS_MACOS=False)


class WindowsGestureSetTests(unittest.TestCase):
    def test_windows_set_is_the_kde_layout_with_ctrl_y_redo(self):
        win, kde = cc.DEFAULT_WINDOWS_GESTURES, cc.DEFAULT_KDE_GESTURES
        self.assertEqual(len(win), 8)
        self.assertEqual(win[:7], kde[:7])
        self.assertEqual(win[7], parse_keycode("LCTL(KC_Y)"))

    def test_firmware_defaults_stay_kde(self):
        """The firmware doesn't know the OS: its default cells stay the KDE set."""
        self.assertEqual(DEFAULT_GESTURE_KEYCODES, cc.DEFAULT_KDE_GESTURES)
        self.assertEqual(cc.GestureSettings().keycodes, list(cc.DEFAULT_KDE_GESTURES))

    def test_recommended_per_desktop(self):
        self.assertEqual(cc.recommended_gestures("windows"), ("Windows 11", cc.DEFAULT_WINDOWS_GESTURES))
        for desktop in ("kde", "gnome", "other", "macos"):
            self.assertEqual(cc.recommended_gestures(desktop), ("KDE Plasma 6", cc.DEFAULT_KDE_GESTURES))

    def test_every_windows_gesture_has_a_windows_name(self):
        with as_windows():
            labels = [describe_keycode(k) for k in cc.DEFAULT_WINDOWS_GESTURES]
        self.assertEqual(labels[0], "Next Desktop (Ctrl+Win+Right)")
        self.assertEqual(labels[4], "Prev Desktop (Ctrl+Win+Left)")
        self.assertEqual(labels[7], "Redo (Ctrl+Y)")
        self.assertFalse([lb for lb in labels if "Meta" in lb])


class WindowsNameTests(unittest.TestCase):
    def test_windows_names(self):
        with as_windows():
            self.assertEqual(describe_keycode(QK_LGUI | 0x002B), "Task View (Win+Tab)")
            self.assertEqual(describe_keycode(QK_LGUI | 0x0007), "Show Desktop (Win+D)")
            self.assertEqual(describe_keycode(parse_keycode("LSG(KC_S)")), "Screenshot Region (Win+Shift+S)")
            self.assertEqual(describe_keycode(QK_LCTL | 0x0006), "Copy (Ctrl+C)")  # shared names stay
            self.assertEqual(describe_keycode(parse_keycode("LALT(KC_F4)")), "Close Window (Alt+F4)")

    def test_no_kde_only_names_on_windows(self):
        with as_windows():
            self.assertEqual(describe_keycode(QK_LGUI | 0x001A), "Win+W")  # not "KDE Overview"
            self.assertEqual(describe_keycode(QK_LCTL | 0x0042), "Ctrl+F9")  # not "Present Windows"
            self.assertEqual(describe_keycode(parse_keycode("LALT(KC_SPC)")), "Window Menu (Alt+Space)")
            for code in keycodes.WINDOWS_COMBO_NAMES:
                self.assertNotIn("Meta", describe_keycode(code))
                self.assertNotIn("KDE", describe_keycode(code))

    def test_kde_names_unchanged_elsewhere(self):
        with as_kde():
            self.assertEqual(describe_keycode(QK_LGUI | 0x001A), "KDE Overview (Meta+W)")
            self.assertEqual(describe_keycode(QK_LCTL | QK_LGUI | 0x004F), "Next Desktop (Ctrl+Meta+Right)")
            self.assertEqual(describe_keycode(QK_LGUI | 0x0018), "Meta+U")


class GesturesTabTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PyQt6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def _panel(self, desktop):
        from kloopy import platform_support
        from kloopy.custom_tabs import CustomFirmwarePanel

        with mock.patch.object(platform_support, "desktop", return_value=desktop):
            panel = CustomFirmwarePanel()
            panel.cfg.gestures.keycodes = [0] * 8
            panel._load_kde_gestures()
        return panel

    def test_button_and_loader_on_windows(self):
        panel = self._panel("windows")
        self.assertEqual(panel._btn_kde_gest.text(), "Load Recommended Windows 11 Gestures")
        self.assertEqual(panel.cfg.gestures.keycodes, list(cc.DEFAULT_WINDOWS_GESTURES))

    def test_quick_presets_per_system(self):
        def entries(desktop):
            combo = self._panel(desktop).cmb_gesture_preset
            return [combo.itemText(i) for i in range(1, combo.count())]

        win, kde = entries("windows"), entries("kde")
        self.assertIn("Task View (Win+Tab)", win)
        self.assertFalse([t for t in win if "KDE" in t or "Meta" in t])
        self.assertIn("KDE Overview (Meta+W)", kde)
        self.assertNotIn("Task View (Win+Tab)", kde)
        self.assertEqual(self._panel("windows").cmb_gesture_preset.itemText(0), "Pick a preset…")

    def test_gestures_tab_fits_a_narrow_window(self):
        """It used to need ~1250 px (long checkbox text, the preset box sized to its longest
        entry, an empty label column): wider than the pane, so it scrolled sideways."""
        for desktop in ("windows", "kde"):
            inner = self._panel(desktop).subtabs.widget(1).widget()
            self.assertLess(inner.minimumSizeHint().width(), 900, desktop)

    def test_button_and_loader_on_kde(self):
        panel = self._panel("kde")
        self.assertEqual(panel._btn_kde_gest.text(), "Load Recommended KDE Plasma 6 Gestures")
        self.assertEqual(panel.cfg.gestures.keycodes, list(cc.DEFAULT_KDE_GESTURES))


if __name__ == "__main__":
    unittest.main()


class WindowsGestureLayersExampleTests(unittest.TestCase):
    """presets/layers/gesture-layers-windows-aplus.json: a layer file for the A+ with the
    "gestures per layer" firmware, Windows 11 shortcuts."""

    PATH = Path(__file__).resolve().parents[2] / "presets" / "layers" / "gesture-layers-windows-aplus.json"

    def _load(self, model):
        from kloopy.profiles import load_layout_json

        return load_layout_json(self.PATH, expected_model=model)

    def test_loads_with_and_without_the_gesture_cells(self):
        from kloopy.devices import MODEL_APLUS, with_gesture_cells

        wide = self._load(with_gesture_cells(MODEL_APLUS))
        self.assertEqual(wide.layer_indices, [0, 4, 5, 6, 7])  # layers 1-3 stay untouched
        self.assertEqual({len(r) for r in wide.keymap}, {16})
        narrow = self._load(MODEL_APLUS)  # usual firmware: the cells are cut off
        self.assertEqual({len(r) for r in narrow.keymap}, {8})

    def test_every_gesture_is_a_valid_windows_shortcut(self):
        from kloopy.devices import MODEL_APLUS, with_gesture_cells
        from kloopy.keycodes import gesture_tap_problem

        p = self._load(with_gesture_cells(MODEL_APLUS))
        with as_windows():
            for layer, row in zip(p.layer_indices, p.keymap):
                for code in row[8:]:
                    self.assertIsNone(gesture_tap_problem(code), (layer, hex(code)))
                    name = describe_keycode(code)
                    self.assertNotIn("Meta", name, layer)
                    self.assertNotIn("KDE", name, layer)
            # layer 0 is a layer picker: one flick to every other layer (and South back to 0)
            self.assertEqual(sorted(p.keymap[0][8:]), sorted(parse_keycode(f"TO({i})") for i in range(8)))
            # every gesture layer has a way back to layer 0
            back = parse_keycode("TO(0)")
            for layer, row in zip(p.layer_indices[1:], p.keymap[1:]):
                self.assertIn(back, row[8:], layer)
