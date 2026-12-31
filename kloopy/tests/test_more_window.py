"""The settings that need the firmware with more settings memory, and the ball keys' tiles."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from tests_support import qt_app  # noqa: E402

from kloopy.custom_channel import CustomFwConfig, MoreSettings  # noqa: E402
from kloopy.devices import MODEL_APLUS, with_gesture_cells  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402
from kloopy.main_window import MainWindow  # noqa: E402
from kloopy.pages import BASIC, EXPERT  # noqa: E402
from kloopy.profiles import ProfileStore  # noqa: E402
from kloopy.way_out import gesture_button_on, stuck_layers  # noqa: E402


class WayOutTests(unittest.TestCase):
    def test_the_ball_alone_can_lead_back(self):
        model = with_gesture_cells(MODEL_APLUS)
        keymap = [[0x0001] * model.cols for _ in range(4)]
        keymap[0] = [0xD1] * model.cols
        keymap[0][0] = 0x5200 | 2  # TO(2)
        keymap[2] = [0xD1] * model.cols
        keymap[2][model.gesture_cells_col] = 0x5200  # a flick up: TO(0)
        cfg = CustomFwConfig()
        cfg.gestures.enabled = True
        cfg.more = MoreSettings()
        self.assertIn(2, stuck_layers(keymap, model, cfg))
        self.assertFalse(gesture_button_on(keymap, model, cfg, 2))
        cfg.more = MoreSettings(gesture_layers=[2])
        self.assertEqual(stuck_layers(keymap, model, cfg), {})
        self.assertTrue(gesture_button_on(keymap, model, cfg, 2))
        cfg.more = MoreSettings(gesture_layers=[3])  # another layer doesn't help
        self.assertIn(2, stuck_layers(keymap, model, cfg))


class PageTests(unittest.TestCase):
    def setUp(self):
        self.app = qt_app()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.open(True)

    def open(self, has_more):
        dev = MockPloopyDevice(model=MODEL_APLUS, more_settings=has_more)
        self.win = MainWindow(device=dev, store=ProfileStore(base_dir=self.tmp))
        self.addCleanup(self.win.deleteLater)
        self.panel = self.win.custom_fw_panel
        self.win.set_ui_mode(EXPERT)

    def on_trackball(self):
        return self.panel.client.read_all().more

    def profile(self, more):
        p = self.win._profile_to_save("x")
        p.custom_config = CustomFwConfig(more=more)
        return p

    def test_hidden_without_it_and_in_basic_mode(self):
        def hidden():
            p = self.panel
            return [w.isHidden() for w in (p.dragact2_box, p.gest_layers_box, p.spn_dragact_pause)]
        self.assertEqual(hidden(), [False] * 3)
        self.win.set_ui_mode(BASIC)
        self.assertTrue(self.panel.gest_layers_box.isHidden())
        self.open(False)
        self.assertEqual(hidden(), [True] * 3)

    def test_edits_reach_the_trackball(self):
        p = self.panel
        self.assertEqual(p.dirty_parts(), [])
        p.spn_dragact2_pause.setValue(127)  # stored in steps of 10
        p.spn_dragact_pause.setValue(300)
        p.spn_dragact2_step.setValue(90)
        p._dragact2_edits[0].setText("nonsense")  # the old key stays
        p._dragact2_edits[1].setText("KC_MUTE")
        p._gest_layer_chks[5].setChecked(True)
        self.assertEqual(p.dirty_parts(), ["more"])
        p.store(["more"])
        self.assertEqual(self.on_trackball(), MoreSettings([0x00BD, 0x00A8, 0x00AC, 0x00AB], 90, 300, 130, [5]))
        self.assertEqual(p.dirty_parts(), [])
        p._gest_layer_chks[6].setChecked(True)
        p.discard_changes()
        self.assertEqual(p._checked_gesture_layers(), [5])

    def test_profiles(self):
        mine, theirs = MoreSettings(dragact2_step=77, gesture_layers=[4]), MoreSettings(gesture_layers=[6])
        self.win._write_profile_parts(self.profile(mine))
        self.assertEqual(self.on_trackball(), mine)
        self.assertEqual(self.win._write_profile_parts(self.profile(None)), [])
        self.assertEqual(self.on_trackball(), mine)  # the file says nothing about them
        self.assertTrue(self.win.open_preview(self.profile(theirs), Path("x.json")))
        self.assertFalse(self.panel.gest_layers_box.isHidden())
        self.assertEqual(self.on_trackball(), theirs)  # the simulated one
        self.win._leave_preview()
        self.assertEqual(self.on_trackball(), mine)

    def test_profile_on_firmware_without_them(self):
        self.open(False)
        left = self.win._write_profile_parts(self.profile(MoreSettings(gesture_layers=[4])))
        self.assertIn("more settings memory", left[0])
        self.assertEqual(self.panel.dirty_parts(), [])
        self.assertEqual(self.win._write_profile_parts(self.profile(MoreSettings())), [])  # nothing lost

    def test_warns_about_a_layer_without_a_way_back(self):
        for col in range(len(self.win.keymap[4])):
            self.win.keymap[4][col] = 0xD1
        self.win.keymap[0][0] = 0x5200 | 4  # TO(4)
        self.win._refresh_canvas_and_summary()
        warn = self.panel.lbl_gest_layers_warn
        self.assertTrue(warn.isHidden())  # the usual notice above the page is enough
        self.panel._gest_layer_chks[4].setChecked(True)
        self.assertFalse(warn.isHidden())
        self.assertIn("layer 4", warn.text())
        self.win.keymap[4][1] = 0x5200  # TO(0)
        self.win._refresh_canvas_and_summary()
        self.assertTrue(warn.isHidden())

    def test_the_base_layer_keeps_its_pointer(self):
        self.panel.cfg.hardware.left_handed = True  # the older way: it starts on layer 1
        self.win._refresh_canvas_and_summary()
        self.assertFalse(self.panel._gest_layer_chks[1].isEnabled())
        self.assertTrue(self.panel._gest_layer_chks[2].isEnabled())
        self.assertNotIn(0, self.panel._gest_layer_chks)

    def test_tiles_for_the_ball_keys(self):
        self.win.set_ui_mode(BASIC)
        tiles = self.win.picker.tiles
        for on in (True, False):
            tiles.set_trackball(False, True, "aplus", ball_keys=on)
            self.assertEqual([b.isHidden() for b in tiles.ball_tiles], [not on] * 2)
        self.win._refresh_canvas_and_summary()
        self.assertEqual(tiles.ball_tiles[0].isHidden(), not self.win._fw_has("has_ball_keys"))


if __name__ == "__main__":
    unittest.main()
