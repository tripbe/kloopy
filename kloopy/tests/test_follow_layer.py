"""The window goes to the layer that is on, on the trackball (follow_layer.py)."""

import copy
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from tests_support import qt_app  # noqa: E402
from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialog, QLineEdit, QMenu, QMessageBox  # noqa: E402

from kloopy import dragged, follow_layer  # noqa: E402
from kloopy.custom_channel import CMD_CUSTOM_GET_VALUE  # noqa: E402
from kloopy.devices import MODELS_BY_ID  # noqa: E402
from kloopy.hid_device import HidDeviceError, MockPloopyDevice, PloopyDevice  # noqa: E402
from kloopy.main_window import MainWindow  # noqa: E402
from kloopy.pages import BASIC, EXPERT  # noqa: E402
from kloopy.profiles import ProfileStore  # noqa: E402
from kloopy.saving import ON_SAVE  # noqa: E402


class FollowLayerTests(unittest.TestCase):
    def setUp(self):
        self.app = qt_app()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = ProfileStore(base_dir=Path(tmp.name))
        self.now = 1000.0
        clock = mock.patch.object(follow_layer.time, "monotonic", lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)

    def window(self, follow=True, custom=True, model="aplus"):
        self.store.update_ui_state(follow_layer=follow)
        self.dev = MockPloopyDevice(model=MODELS_BY_ID[model], simulate_custom_firmware=custom)
        win = MainWindow(device=self.dev, store=self.store)
        win._follow_timer.stop()  # the tests tick by hand
        self.addCleanup(lambda: (win.custom_fw_panel.mark_saved(), win.close()))
        win.show()
        self.app.processEvents()
        self.tick(win, 3)
        return win

    def tick(self, win, n=1, step=0.15):
        for _ in range(n):
            self.now += step
            win._follow_tick()

    def turn_to(self, win, layer, ticks=4):
        self.dev.active_layer = layer
        self.tick(win, ticks)

    # ---- settings changed on the trackball ----
    def test_settings_changed_with_the_trackballs_buttons(self):
        for follow in (True, False):
            win = self.window(follow=follow)
            panel, client = win.custom_fw_panel, win.custom_fw_panel.client
            hw = client.read_hardware()
            hw.active_dpi_index = step = (hw.active_dpi_index + 2) % 5
            client.write_hardware(hw)
            self.tick(win)
            self.assertEqual(panel.cmb_active_dpi.currentIndex(), step)
            self.assertFalse(panel.is_dirty())
            hw.drag_scroll_toggle = not hw.drag_scroll_toggle  # not in the quick reading
            client.write_hardware(hw)
            with mock.patch.object(win, "isActiveWindow", lambda: False):
                self.tick(win, 25)
            self.assertNotEqual(panel.cmb_drag_mode.currentIndex() == 1, hw.drag_scroll_toggle)
            with mock.patch.object(win, "isActiveWindow", lambda: True):  # back in Kloopy
                self.tick(win)
            self.assertEqual(panel.cmb_drag_mode.currentIndex() == 1, hw.drag_scroll_toggle)
            with mock.patch.object(win, "isActiveWindow", lambda: True), \
                    mock.patch.object(panel, "refresh_own_changes") as look:
                self.tick(win, 50)
                look.assert_not_called()
            # not over something that isn't saved yet
            panel.spn_sniper_dpi.setValue(350)
            hw.active_dpi_index = 0
            client.write_hardware(hw)
            self.tick(win, 25)
            self.assertEqual((panel.spn_sniper_dpi.value(), panel.cmb_active_dpi.currentIndex()), (350, step))
            panel.store(["hardware"])
            self.assertEqual((panel.spn_sniper_dpi.value(), panel.cmb_active_dpi.currentIndex()), (350, 0))

    # ---- the switch --------------------------------------------------------
    def test_off_by_default_and_remembered(self):
        win = MainWindow(device=MockPloopyDevice(), store=self.store)
        self.addCleanup(win.close)
        self.assertFalse(win.chk_follow.isChecked())
        win.chk_follow.setChecked(True)
        again = MainWindow(device=MockPloopyDevice(), store=self.store)
        self.addCleanup(again.close)
        self.assertTrue(again.chk_follow.isChecked())

    def test_off_only_marks(self):
        win = self.window(follow=False)
        self.turn_to(win, 3)
        self.assertEqual((win.current_layer, win.layer_bar._active), (0, 3))
        win.chk_follow.setChecked(True)  # goes there at once
        self.assertEqual(win.current_layer, 3)

    def test_follows_and_never_writes(self):
        win = self.window()
        before = self.dev.get_keymap()
        with mock.patch.object(self.dev, "xfer", wraps=self.dev.xfer) as xfer:
            win.custom_fw_panel.client._xfer = xfer
            self.turn_to(win, 2)
            self.assertEqual({c.args[0] for c in xfer.call_args_list}, {CMD_CUSTOM_GET_VALUE})
        self.assertEqual((win.current_layer, win.layer_bar.currentIndex()), (2, 2))
        self.assertEqual(self.dev.get_keymap(), before)
        self.assertEqual(win._undo_stack, [])

    def test_the_timer_does_it(self):
        win = MainWindow(device=MockPloopyDevice(), store=self.store)
        self.addCleanup(win.close)
        self.assertTrue(win._follow_timer.isActive())

    def test_a_clicked_tab_stays(self):
        win = self.window()
        self.turn_to(win, 2)
        win.layer_bar.setCurrentIndex(5)
        self.tick(win, 20)
        self.assertEqual(win.current_layer, 5)
        self.turn_to(win, 3)
        self.assertEqual(win.current_layer, 3)

    def test_short_hold_and_fast_wheel(self):
        win = self.window()
        win.layer_bar.setCurrentIndex(5)
        seen = []
        win.layer_combo.currentIndexChanged.connect(seen.append)
        self.turn_to(win, 2, ticks=1)
        self.turn_to(win, 0)  # held for a moment only
        self.assertEqual(seen, [])
        for layer in (1, 2, 3, 4):
            self.turn_to(win, layer, ticks=1)
        self.tick(win, 4)
        self.assertEqual(seen, [4])

    # ---- not while the user is busy ----------------------------------------
    def test_waits_while_busy(self):
        win = self.window()
        app = "kloopy.follow_layer.QApplication."
        dialog, menu = QDialog(win), QMenu(win)
        cases = {
            "dialog": mock.patch(app + "activeModalWidget", return_value=dialog),
            "menu": mock.patch(app + "activePopupWidget", return_value=menu),
            "mouse": mock.patch(app + "mouseButtons", return_value=Qt.MouseButton.LeftButton),
            "drag": mock.patch.object(dragged, "_dragging", True),
            "shortcut": mock.patch("kloopy.follow_layer.QWidget.keyboardGrabber", return_value=win),
            "macro": mock.patch.object(win.macro_editor.recorder, "isChecked", return_value=True),
        }
        for name, busy in cases.items():
            with self.subTest(name):
                self.turn_to(win, 0)
                seen = []
                win.layer_combo.currentIndexChanged.connect(seen.append)
                with busy:
                    self.turn_to(win, 1)
                    self.turn_to(win, 4)
                    self.assertEqual((win.current_layer, win.layer_bar._active), (0, 4))
                self.tick(win)
                self.assertEqual(seen, [4])  # not through layer 1
                win.layer_combo.currentIndexChanged.disconnect(seen.append)

    def test_a_drag_says_so(self):
        drag = mock.Mock()
        drag.exec.side_effect = lambda *_a: self.assertTrue(dragged.dragging())
        dragged.run_drag(drag)
        drag.exec.assert_called_once()
        self.assertFalse(dragged.dragging())

    def test_waits_while_typing(self):
        win = self.window()
        edit = QLineEdit(win)
        with mock.patch("kloopy.follow_layer.QApplication.focusWidget", return_value=edit):
            self.turn_to(win, 1)
            self.assertEqual(win.current_layer, 1)  # an empty field is no work in progress
            edit.setText("zoo")
            self.turn_to(win, 2)
            edit.setText("zoom")
            self.tick(win, 60)
            self.assertEqual(win.current_layer, 1)
            self.tick(win, 10)  # left alone for ten seconds
            self.assertEqual(win.current_layer, 2)

    def test_flash_window(self):
        win = self.window()
        win._build_flash_dialog = mock.Mock(isVisible=lambda: True, is_busy=lambda: False)
        with mock.patch.object(win.custom_fw_panel.client, "probe_telemetry") as probe:
            self.turn_to(win, 3)
        probe.assert_not_called()
        win._build_flash_dialog = None
        self.tick(win, 4)
        self.assertEqual(win.current_layer, 3)

    def test_unsaved_edits_survive(self):
        win = self.window()
        win.set_saving_mode(ON_SAVE)
        win._write_single_keycode(0, 0, 0x10)
        cfg = win.custom_fw_panel.collect_config_from_ui()
        cfg.wheels.invert_left = not cfg.wheels.invert_left
        win._store_wheel_config(cfg)
        waiting = win.pending_items()
        self.assertEqual(len(waiting), 2)
        self.turn_to(win, 3)
        self.assertEqual((win.current_layer, win.pending_items()), (3, waiting))
        self.assertEqual(win.keymap[0][0], 0x10)
        self.assertNotEqual(self.dev.get_keymap()[0][0], 0x10)
        win.discard_pending()

    def test_preview(self):
        win = self.window()
        profile = copy.deepcopy(win._snapshot().profile)
        profile.keymap[6][0] = 0x20
        win.open_preview(profile, Path("Test"))
        layer = win.current_layer
        self.turn_to(win, 3)
        self.assertEqual((win.current_layer, win.layer_bar._active), (layer, None))
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Discard):
            win.close_preview("testing")
        self.tick(win, 4)
        self.assertEqual(win.current_layer, 3)

    # ---- when it reads -----------------------------------------------------
    def test_not_while_hidden_or_minimised(self):
        win = self.window()
        for hide, back in ((win.hide, win.show), (win.showMinimized, win.showNormal)):
            self.turn_to(win, 0)
            hide()
            with mock.patch.object(win.custom_fw_panel.client, "probe_telemetry") as probe:
                self.turn_to(win, 3)
            probe.assert_not_called()
            back()
            self.tick(win, 4)
            self.assertEqual(win.current_layer, 3)

    def test_uses_the_watch_reading(self):
        win = self.window()
        win.log_pane.chk_watch.setChecked(True)
        self.dev.active_layer = 4
        win._watch_ticks = 0
        win._watch_tick()
        with mock.patch.object(win.custom_fw_panel.client, "probe_telemetry") as probe:
            self.tick(win, 4)
        probe.assert_not_called()
        self.assertEqual(win.current_layer, 4)
        win.log_pane.chk_watch.setChecked(False)

    def test_button_test_goes_on(self):
        win = self.window()
        win.btn_live_test.click()
        self.turn_to(win, 2)
        self.assertTrue(win._poll_timer.isActive())
        self.assertEqual(win.current_layer, 2)
        win._close_button_test()
        self.assertFalse(win._poll_timer.isActive())

    def test_no_answer(self):
        win = self.window()
        with mock.patch.object(win.custom_fw_panel.client, "probe_telemetry", return_value=None) as probe:
            self.tick(win, 20)  # three seconds
            self.assertEqual(probe.call_count, 1)
        self.now += 5
        self.turn_to(win, 2)
        self.assertEqual(win.current_layer, 2)

    def test_unplugged(self):
        """Noticed by the reading: an edit must still say that it wasn't stored."""
        win = self.window()
        win.device = PloopyDevice(model=win.model)  # never connected
        with mock.patch.object(win, "_warn") as warn:
            win._write_single_keycode(0, 0, 0x10)
            self.assertFalse(win._write_full_keymap(win.keymap))
        self.assertEqual(warn.call_count, 2)
        win.device = self.dev

        def unplug(*_a):
            self.dev.connected = False
            raise HidDeviceError("gone")
        with mock.patch.object(win.custom_fw_panel.client, "_xfer", unplug):
            self.tick(win)
        self.assertIn("is gone", win.statusBar().currentMessage())

    def test_stock_firmware(self):
        win = self.window(custom=False)
        self.turn_to(win, 3)
        self.assertEqual((win.current_layer, win.layer_bar._active), (0, None))
        self.assertFalse(win.chk_follow.isEnabled())
        self.assertIn("firmware", win.chk_follow.toolTip())

    def test_shown_with_the_tabs_and_unused_layers(self):
        win = self.window()
        for mode in (EXPERT, BASIC):
            win.set_ui_mode(mode)
            win.show_page("buttons")
            self.assertEqual(win.chk_follow.isVisible(), win.layer_bar.isVisible())
            win.show_page("firmware")
            self.assertFalse(win.chk_follow.isVisible())
        win.show_page("buttons")
        empty = max(win._unused_layers())
        self.turn_to(win, empty)
        self.assertEqual(win.layer_bar.currentIndex(), empty)
        self.assertTrue(win.layer_bar.isTabVisible(empty))


if __name__ == "__main__":
    unittest.main()
