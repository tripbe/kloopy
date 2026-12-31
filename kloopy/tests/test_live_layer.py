"""Switching the trackball's layer from the computer."""

import io
import os
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from tests_support import qt_app  # noqa: E402
from PyQt6.QtWidgets import QMenu

from kloopy import app, hud, live_layer
from kloopy.custom_channel import RT_ACTION_ON, RT_TARGET_DRAG_SCROLL, CustomChannelClient
from kloopy.devices import MODELS_BY_ID
from kloopy.hid_device import MockPloopyDevice
from kloopy.main_window import MainWindow
from kloopy.profiles import ProfileStore

APLUS = MODELS_BY_ID["aplus"]


class LiveLayerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = qt_app()

    def setUp(self):
        self.dev = MockPloopyDevice(model=APLUS)
        self.client = CustomChannelClient(self.dev.xfer)
        self.stuck()

    def stuck(self):
        self.dev.active_layer = 5
        self.client.set_runtime(RT_TARGET_DRAG_SCROLL, RT_ACTION_ON)

    def state(self):
        tel = self.client.probe_telemetry()
        return tel.active_layer, tel.drag_scroll_active

    def plugged_in(self):
        found = SimpleNamespace(path="/dev/x", model=APLUS)
        return (mock.patch.object(live_layer, "list_connected_ploopy_devices", return_value=[found]),
                mock.patch.object(live_layer, "PloopyDevice", return_value=self.dev))

    def test_out_of_a_layer_without_a_way_back(self):
        self.assertTrue(self.client.go_to_layer(0))
        self.assertEqual(self.state(), (0, False))
        self.client.set_runtime(RT_TARGET_DRAG_SCROLL, RT_ACTION_ON)
        self.assertTrue(self.client.go_to_layer(3))  # another layer leaves drag scroll alone
        self.assertEqual(self.state(), (3, True))

    def test_older_firmware_ends_drag_scroll_and_says_how(self):
        self.dev.can_set_layer = False
        self.assertFalse(self.client.go_to_layer(0))
        self.assertEqual(self.state(), (5, False))
        self.assertIn("plug it in again", live_layer.result_text(False, "A+", 0))

    def test_command_line(self):
        a, b = self.plugged_in()
        out, err = io.StringIO(), io.StringIO()
        with a, b, redirect_stdout(out), redirect_stderr(err):
            self.assertEqual(app.main(["--layer", "0"]), 0)
            self.assertEqual(self.state(), (0, False))
            self.assertEqual(app.main(["--layer", "9"]), 1)
            self.assertEqual(app.main(["--layer", "0", "--device", "nano2"]), 1)
        self.assertIn("layer 0", out.getvalue())
        self.assertIn("layers 0 to 7", err.getvalue())
        self.assertIn("No connected trackball", err.getvalue())

    def test_kloopys_tray_and_layer_tabs_also_in_a_preview(self):
        with tempfile.TemporaryDirectory() as tmp:
            win = MainWindow(device=self.dev, store=ProfileStore(base_dir=Path(tmp)))
            tray = win.tray_icon = mock.Mock()
            win._set_layer_name(4, "VLC")
            menu = tray.setContextMenu.call_args[0][0]
            acts = {a.text(): a for a in menu.actions()}
            layers = next(m for m in menu.findChildren(QMenu) if m.title() == "Go to layer")
            self.assertIn("4 · VLC", [a.text() for a in layers.actions()])
            acts["Back to layer 0 (drag scroll off)"].trigger()
            self.assertEqual(self.state(), (0, False))
            next(a for a in win.layer_bar.build_menu(4).actions() if a.text().startswith("Switch the")).trigger()
            self.assertEqual(self.state()[0], 4)
            root = Path(__file__).resolve().parents[2]
            win.import_layout_from_path(root / "presets/layers/vim-layer-aplus.json", confirm=True)
            win._activate_layer(2)  # the real one, not the simulated copy
            self.assertEqual(self.state()[0], 2)
            win._leave_preview()
            win.custom_fw_panel.mark_saved()
            win.tray_icon = None
            win.close()

    def test_guides_tray(self):
        link = hud.DeviceLink(self.dev, "k")
        self.assertTrue(link.start())

        class Ctl(hud.QObject):
            settings_applied = hud.pyqtSignal(object)
            status = hud.pyqtSignal(str)
            layer_changed = hud.pyqtSignal(object)
            learning_changed = hud.pyqtSignal(bool)
            learning_result = hud.pyqtSignal(bool, str)
            learning = False
            settings = hud.HudSettings()
            links = {"k": link, "other": None}
            live_count = 1

        with tempfile.TemporaryDirectory() as tmp:
            tray = hud.HudTray(Ctl(), Path(tmp) / "hud.json", self.app)
            acts = tray._layers_menu.actions()
            self.assertEqual(len(acts), 8)
            a, b = self.plugged_in()
            with a, b:
                acts[2].trigger()
                end = time.monotonic() + 3
                while self.dev.active_layer != 2 and time.monotonic() < end:
                    time.sleep(0.01)
                self.assertEqual(self.state()[0], 2)
                next(x for x in tray._menu.actions() if x.text().startswith("Back to")).trigger()
                while self.state() != (0, False) and time.monotonic() < end:
                    time.sleep(0.01)
            self.assertEqual(self.state(), (0, False))
            tray.deleteLater()


if __name__ == "__main__":
    unittest.main()
