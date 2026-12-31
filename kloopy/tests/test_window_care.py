"""The main window: an edit goes where the window says, and nothing is lost or claimed that isn't so."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from tests_support import qt_app  # noqa: E402
from PyQt6.QtCore import QEvent, QPointF, Qt
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtWidgets import QMessageBox

from kloopy import canvas as canvas_module
from kloopy.devices import MODELS_BY_ID
from kloopy.hid_device import HidDeviceError, MockPloopyDevice
from kloopy.keycodes import QK_TO
from kloopy.main_window import MainWindow
from kloopy.profiles import ProfileStore
from kloopy.saving import ON_SAVE
from kloopy.way_out import stuck_layers

LEFT, NONE = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton


class CareTests(unittest.TestCase):
    def setUp(self):
        qt_app()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.said, self.asked, self.answer = [], [], QMessageBox.StandardButton.Yes

        def ask(*args, **_kw):
            self.asked.append(args[2])
            return self.answer
        for name in ("question", "warning"):
            patcher = mock.patch.object(QMessageBox, name, ask)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.dev = MockPloopyDevice(model=MODELS_BY_ID["aplus"], more_settings=True, layer_gestures=True)
        self.win = MainWindow(device=self.dev, store=ProfileStore(base_dir=Path(tmp.name)))
        self.panel = self.win.custom_fw_panel
        report = self.win._report
        self.win._report = lambda msg, *a, **k: (self.said.append(msg), report(msg, *a, **k))

        def close():
            with mock.patch.object(self.win, "_confirm_unsaved", return_value=True):
                self.win.close()
            self.win.deleteLater()
        self.addCleanup(close)

    def ticks(self):
        for _ in range(8):
            self.win._settings_tick()

    # ---- the picture ----
    def mouse(self, kind, at, button, buttons):
        c = self.win.canvas
        event = QMouseEvent(kind, at, c.mapToGlobal(at), button, buttons, Qt.KeyboardModifier.NoModifier)
        {QEvent.Type.MouseButtonPress: c.mousePressEvent, QEvent.Type.MouseButtonRelease: c.mouseReleaseEvent,
         QEvent.Type.MouseMove: c.mouseMoveEvent}[kind](event)

    def test_a_drag_from_an_empty_spot_moves_nothing(self):
        c = self.win.canvas
        self.assertIn("mouseReleaseEvent", vars(canvas_module.TrackballCanvas))
        spot, empty = QPointF(100, 100), QPointF(400, 400)
        with mock.patch.object(c, "_hit_test", lambda pos: 0 if pos == spot else None), \
                mock.patch.object(c, "_on_ball", lambda _pos: False), mock.patch.object(c, "_drag_button") as drag:
            self.mouse(QEvent.Type.MouseButtonPress, spot, LEFT, LEFT)
            self.mouse(QEvent.Type.MouseButtonRelease, spot, LEFT, NONE)
            self.assertIsNone(c._press)
            c._press = (0, spot)  # even if a release went missing
            self.mouse(QEvent.Type.MouseButtonPress, empty, LEFT, LEFT)
            self.mouse(QEvent.Type.MouseMove, QPointF(300, 300), NONE, LEFT)
            drag.assert_not_called()
            self.mouse(QEvent.Type.MouseButtonPress, spot, LEFT, LEFT)
            self.mouse(QEvent.Type.MouseMove, QPointF(300, 300), NONE, LEFT)
            drag.assert_called_once_with(0)

    # ---- layers and long flicks ----
    def test_the_panel_follows_the_layer_of_the_window(self):
        self.win.layer_combo.setCurrentIndex(5)
        self.assertEqual(self.panel._current_layer, 5)
        self.win.current_layer = 0  # as after a discarded preview
        self.win._sync_layer_combo(len(self.win.keymap))
        self.assertEqual((self.panel._current_layer, self.panel.wheel_layer_combo.currentIndex()), (0, 0))

    def test_stuck_after_a_long_flick(self):
        cfg = self.panel.client.read_all()
        cfg.gestures.enabled = True
        keymap = [list(r) for r in self.win.keymap]
        keymap[5] = [4] * len(keymap[5])
        cfg.long.keys[0][0] = QK_TO + 5
        cfg.long.on = False
        self.assertNotIn(5, stuck_layers(keymap, self.win.model, cfg))
        cfg.long.on = True
        self.assertIn(5, stuck_layers(keymap, self.win.model, cfg))

    def test_a_long_flick_isnt_doubled(self):
        self.panel.chk_long.setChecked(True)
        self.win.layer_combo.setCurrentIndex(2)
        self.panel.show_long(True)
        with mock.patch.object(self.panel, "_long_below", lambda i: 0x04 if i == 0 else 0):
            self.panel.swap_gestures(0, 1)
        self.assertEqual(self.panel.cfg.long.keys[2], [0] * 8)

    # ---- Undo and saving ----
    def test_undo_waits_for_unfinished_slots(self):
        snap = self.win._snapshot()
        self.panel.cfg.taphold[3].tap = 9
        self.panel.load_config_into_ui(self.panel.cfg)
        self.assertTrue(self.win._drafts())
        self.assertFalse(self.win._restore_snapshot(snap))
        self.assertEqual(self.panel.ui_snapshot()["taphold"], self.panel.cfg.to_dict()["taphold"])

    def test_undo_leaves_what_was_changed_elsewhere(self):
        first = self.win.keymap[0][0]
        self.win._write_single_keycode(0, 0, 0x04)
        self.dev.set_keycode(0, 1, 0x05)
        self.win.reconnect_device()
        self.win._undo()
        self.assertEqual(self.dev.get_keymap()[0][:2], [first, 0x05])

    def test_undo_after_the_trackball_was_gone(self):
        first, second = self.win.keymap[0][:2]
        self.win._write_single_keycode(0, 0, 0x04)
        with mock.patch.object(self.dev, "connect", side_effect=HidDeviceError("gone")):
            self.win.reconnect_device()
        self.win.reconnect_device()
        self.win._undo()
        self.assertEqual(self.dev.get_keymap()[0][:2], [first, second])

    def test_a_failed_undo_shows_what_is_there(self):
        light = self.panel.spn_led_bright
        before = light.value()
        light.setValue(33)
        self.ticks()
        with mock.patch.object(self.panel, "store", side_effect=HidDeviceError("cable")):
            self.win._undo()
        self.assertEqual(light.value(), 33)
        self.ticks()
        self.assertEqual(len(self.win._undo_stack), 1)
        self.win._undo()
        self.assertEqual((light.value(), self.panel.client.read_all().leds.brightness), (before, before))

    def test_saved_is_only_said_when_it_is(self):
        with mock.patch.object(self.win, "_save_taphold", return_value=False):
            self.assertFalse(self.win.save_pending(drafts=True))
        self.assertNotIn("Saved on the trackball.", self.said)
        self.assertTrue(self.win.save_pending(drafts=True))
        self.assertIn("Saved on the trackball.", self.said)

    def test_a_reset_asks_about_waiting_changes(self):
        self.win.saving_mode = ON_SAVE
        self.panel.spn_led_bright.setValue(33)
        self.answer = QMessageBox.StandardButton.Yes  # to the reset; the next question takes it for Cancel
        self.panel._reset_defaults()
        self.assertEqual(self.panel.spn_led_bright.value(), 33)
        self.assertEqual(len(self.asked), 2)

    # ---- without a trackball, without a backup ----
    def test_no_profile_without_a_trackball(self):
        path = self.win.profile_store.save_profile(self.win._full_profile("Work"))
        self.win._no_trackball = True
        with mock.patch.object(self.win, "_apply_whole_profile") as apply:
            self.win._load_and_apply_profile(path)
            apply.assert_not_called()
            self.win._no_trackball = False
            self.win._load_and_apply_profile(path)
            apply.assert_called_once()

    def test_no_reset_without_a_backup(self):
        self.win._write_single_keycode(0, 0, 0x04)
        with mock.patch.object(self.win.store, "save_full_backup", side_effect=OSError("disk full")):
            self.win._restore_factory_defaults()
        self.assertEqual(self.win.keymap[0][0], 0x04)
        self.assertTrue(any("disk full" in a for a in self.asked))


if __name__ == "__main__":
    unittest.main()
