"""Showing everything anew: once for a change, never inside itself, and without making parts that are there again."""

import copy
import unittest
from unittest import mock

import safe_env  # noqa: F401  before kloopy
from test_saving import Base

from kloopy.build_dialog import BuildFlashDialog
from kloopy.custom_channel import TapHoldSlot
from kloopy.custom_tabs import CustomFirmwarePanel
from kloopy.main_window import MainWindow
from kloopy.pages import BASIC, EXPERT


class RefreshTests(Base):
    def test_asked_for_from_inside_it_runs_afterwards(self):
        win, depth, deepest, runs = self.win, [0], [0], []
        real = win._refresh_everything

        def everything():
            depth[0] += 1
            deepest[0] = max(deepest[0], depth[0])
            runs.append(1)
            if len(runs) == 1:
                win._refresh_canvas_and_summary()  # as a name being typed does
            real()
            depth[0] -= 1

        with mock.patch.object(win, "_refresh_everything", everything):
            win._refresh_canvas_and_summary()
        self.assertEqual((deepest[0], len(runs)), (1, 2))
        self.assertFalse(win._refreshing)

    def test_an_error_leaves_it_usable(self):
        with mock.patch.object(self.win, "_refresh_everything", side_effect=ValueError):
            with self.assertRaises(ValueError):
                self.win._refresh_canvas_and_summary()
        before = self.win.refreshes
        self.win._refresh_canvas_and_summary()
        self.assertEqual(self.win.refreshes, before + 1)

    def test_once_for_another_mode_or_page(self):
        win = self.win
        win.show()
        win.set_ui_mode(EXPERT)
        for mode in (BASIC, EXPERT, BASIC):
            before = win.refreshes
            win.set_ui_mode(mode)
            self.assertEqual(win.refreshes, before + 1, mode)
        for page in ("gestures", "pointer", "buttons", "leds", "buttons"):
            before = win.refreshes
            with mock.patch.object(win, "_refresh_basic", wraps=win._refresh_basic) as basic, \
                    mock.patch.object(win, "_update_expert_note", wraps=win._update_expert_note) as note:
                win.show_page(page)
            self.assertLessEqual(win.refreshes, before + 1, page)
            self.assertEqual((basic.call_count, note.call_count), (1, 1), page)

    def test_the_action_list_is_only_made_again_for_other_slots(self):
        panel, picker = self.panel, self.win.picker
        with mock.patch.object(picker, "set_context", wraps=picker.set_context) as made:
            panel.load_config_into_ui(copy.deepcopy(panel.cfg))
            cfg = copy.deepcopy(panel.cfg)
            cfg.hardware.sniper_dpi += 50
            panel.load_config_into_ui(cfg)
            made.assert_not_called()
            cfg = copy.deepcopy(panel.cfg)
            cfg.taphold[1] = TapHoldSlot(tap=4, hold=5)
            panel.load_config_into_ui(cfg)
            made.assert_called_once()
            panel.load_config_into_ui(copy.deepcopy(panel.cfg))
            made.assert_called_once()
            panel.show_taphold_slot(1)
            panel._th_set("tap", 6)  # the user's own change
            self.assertEqual(made.call_count, 2)
            cfg = copy.deepcopy(panel.cfg)
            cfg.taphold[1] = TapHoldSlot(tap=4, hold=5)  # and back, as Undo does
            panel.load_config_into_ui(cfg)
            self.assertEqual(made.call_count, 3)

    def test_the_wheel_preset_buttons_stay(self):
        win = self.win
        win.show()
        win._on_button_selected(6)
        volume = win._wheel_preset_buttons["Volume"]
        volume.click()
        win._settle_settings()
        win._refresh_canvas_and_summary()
        self.assertIs(win._wheel_preset_buttons["Volume"], volume)
        self.assertTrue(volume.isChecked())
        self.assertIs(volume.parent(), win._wheel_preset_buttons["Zoom"].parent())
        win._on_button_selected(7)
        self.assertIs(win._wheel_preset_buttons["Volume"], volume)
        self.assertFalse(volume.isChecked())  # the other wheel


class OneNameTests(unittest.TestCase):
    """The parts a window is put together from share one object: a name in two of them would silently replace
    the other. The window itself may replace a part's method; that is how a part leaves something open."""

    def test_no_name_is_in_two_parts(self):
        for window in (MainWindow, CustomFirmwarePanel, BuildFlashDialog):
            parts = [c for c in window.__mro__[1:] if c.__module__.startswith("kloopy.")]
            seen = {}
            for part in parts:
                for name, value in vars(part).items():
                    if name.startswith("__"):
                        continue
                    other = seen.setdefault(name, part)
                    with self.subTest(window=window.__name__, name=name):
                        self.assertIs(other, part, f"{name} is in {other.__name__} and {part.__name__}")


if __name__ == "__main__":
    unittest.main()
