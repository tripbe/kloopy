"""A wheel's "Copy to other layers" and "Same on the layers above": pressing and turning."""

import copy
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PyQt6.QtWidgets import QApplication, QDialog, QLabel, QMessageBox  # noqa: E402

from kloopy.custom_channel import (  # noqa: E402
    WHEEL_MODE_CUSTOM_KEYS as KEYS, WHEEL_MODE_HORIZ_SCROLL as HORIZ, WHEEL_MODE_INHERIT as INHERIT,
    WHEEL_MODE_VERT_SCROLL as VERT, WHEEL_MODE_VOLUME as VOLUME,
)
from kloopy.devices import MODELS_BY_ID  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402
from kloopy.keycodes import LAYER_DOWN, LAYER_UP  # noqa: E402
from kloopy.layer_views import LayerPickDialog  # noqa: E402
from kloopy.main_window import MainWindow  # noqa: E402
from kloopy.profiles import ProfileStore  # noqa: E402

COPY, ABOVE = "Copy to other layers…", "Same on the layers above (transparent)…"
T = 0x0001


class WheelLayerTests(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.shown = []

    def window(self, custom=True, turns=(), press=()):
        """turns: {layer: (mode, cw, ccw)} of the right wheel; press: {layer: code} of its press."""
        dev = MockPloopyDevice(model=MODELS_BY_ID["aplus"], simulate_custom_firmware=custom)
        km = [[0x04 + c for c in range(dev.model.cols)]] + [[T] * dev.model.cols for _ in range(7)]
        for i, code in dict(press).items():
            km[i][7] = code
        dev.set_keymap(km)
        win = MainWindow(device=dev, store=ProfileStore(base_dir=self.base))
        self.addCleanup(lambda: (win.custom_fw_panel.mark_saved(), win.close()))
        if custom:
            cfg = win.custom_fw_panel.collect_config_from_ui()
            for i, wl in enumerate(cfg.wheels.layers):
                wl.left_mode, wl.left_cw, wl.left_ccw = (VERT if i == 0 else INHERIT), 0, 0
                wl.right_mode, wl.right_cw, wl.right_ccw = dict(turns).get(i, (HORIZ if i == 0 else INHERIT, 0, 0))
            win._store_wheel_config(cfg)
            win._undo_stack.clear()
        return win

    def pick(self, win, title, layer=0, check=None, col=7):
        """Runs the menu entry; `check` = the layers to tick, else what is suggested."""
        def run(dlg):
            self.shown.append(({i: it.text(1) for i, it in dlg._items.items()}, dlg.chosen(),
                               dlg.findChildren(QLabel)[0].text()))
            if check is not None:
                dlg.check(check)
            return QDialog.DialogCode.Accepted
        win.layer_combo.setCurrentIndex(layer)
        act = next(a for a in win.build_button_menu(col).actions() if a.text() == title)
        self.assertTrue(act.isEnabled())
        with mock.patch.object(LayerPickDialog, "exec", run):
            act.trigger()

    def state(self, win):
        """As the trackball has it: presses, right turning, left turning."""
        layers = win.custom_fw_panel.client.read_wheels().layers
        return ([r[7] for r in win.device.get_keymap()],
                [(w.right_mode, w.right_cw, w.right_ccw) for w in layers],
                [(w.left_mode, w.left_cw, w.left_ccw) for w in layers])

    def test_pressing_and_turning_with_one_undo(self):
        win = self.window(turns={3: (KEYS, 0x012E, 0x012D)}, press={3: 0x10})
        before = self.state(win)
        self.pick(win, COPY, layer=3, check=[2, 5])
        rows, ticked, intro = self.shown[0]
        self.assertEqual(sorted(rows), [0, 1, 2, 4, 5, 6, 7])
        self.assertNotIn(0, ticked)  # the base layer
        self.assertIn("turning:", rows[2])
        for word in ("Pressing: M", "Turning: ", "dead zone"):
            self.assertIn(word, intro)
        press, right, left = self.state(win)
        self.assertEqual([i for i, c in enumerate(press) if c == 0x10], [2, 3, 5])
        self.assertEqual([i for i, t in enumerate(right) if t == (KEYS, 0x012E, 0x012D)], [2, 3, 5])
        self.assertEqual(left, before[2])  # the other wheel stays
        self.assertEqual(len(win._undo_stack), 1)
        win._undo()
        self.assertEqual(self.state(win), before)

    def test_only_the_turning_differs(self):
        win = self.window(turns={2: (VOLUME, 0, 0)}, press={i: 0x0B for i in range(8)})
        self.pick(win, COPY)
        self.assertEqual(sorted(self.shown[0][0]), [2])
        self.assertEqual(self.state(win)[1][2][0], HORIZ)

    def test_transparent_press_leaves_the_presses_alone(self):
        win = self.window(turns={3: (VOLUME, 0, 0)}, press={5: 0x10})
        self.pick(win, COPY, layer=3, check=[4, 5])
        self.assertIn("stays as it is", self.shown[0][2])
        press, right, _left = self.state(win)
        self.assertEqual(press, [0x0B, T, T, T, T, 0x10, T, T])
        self.assertEqual([t[0] for t in right], [HORIZ, INHERIT, INHERIT, VOLUME, VOLUME, VOLUME, INHERIT, INHERIT])

    def test_same_as_base_is_copied_but_not_onto_the_base_layer(self):
        win = self.window(turns={5: (VOLUME, 0, 0)}, press={3: 0x10, 5: 0x10})
        self.pick(win, COPY, layer=3, check=[0, 5])
        press, right, _left = self.state(win)
        self.assertEqual((press[0], right[0][0], right[5][0]), (0x10, HORIZ, INHERIT))

    def test_turning_that_may_be_the_way_back_starts_unticked(self):
        win = self.window(turns={2: (KEYS, LAYER_UP, LAYER_DOWN), 4: (KEYS, 0x5200, 0), 5: (KEYS, 0x04, 0x05)})
        self.pick(win, COPY)
        rows, ticked, _intro = self.shown[0]
        self.assertTrue({2, 4, 5} <= set(rows))
        self.assertIn(5, ticked)
        self.assertFalse({2, 4} & set(ticked))
        self.assertIn("way back", rows[2])

    def test_nothing_to_do_opens_no_window(self):
        win = self.window(press={i: 0x0B for i in range(8)})
        self.pick(win, COPY)
        self.assertEqual(self.shown, [])
        self.assertIn("the same on every layer", win.statusBar().currentMessage())

    def test_same_on_the_layers_above(self):
        win = self.window(turns={2: (VOLUME, 0, 0), 3: (VOLUME, 0, 0)}, press={3: 0x10})
        self.pick(win, ABOVE)
        self.assertEqual(sorted(self.shown[0][0]), [2, 3])
        press, right, _left = self.state(win)
        self.assertEqual((press[3], {t[0] for t in right[1:]}), (T, {INHERIT}))
        # from a layer with its own turning, "same as base" would be something else
        win = self.window(turns={2: (VOLUME, 0, 0), 4: (KEYS, 4, 5)}, press={2: 0x10, 4: 0x11})
        self.pick(win, ABOVE, layer=2)
        self.assertIn("Turning it stays as it is", self.shown[1][2])
        press, right, _left = self.state(win)
        self.assertEqual((press[4], right[4]), (T, (KEYS, 4, 5)))

    def test_unsaved_edits(self):
        win = self.window(turns={3: (VOLUME, 0, 0)}, press={3: 0x10})
        before = self.state(win)
        win.layer_combo.setCurrentIndex(3)
        with mock.patch.object(win, "pending_items", return_value=["buttons"]), \
             mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Cancel) as asked:
            win._copy_to_layers(7)
        self.assertEqual(asked.call_count, 1)
        self.assertEqual(self.state(win), before)

    def test_in_the_preview(self):
        win = self.window(turns={3: (VOLUME, 0, 0)}, press={3: 0x10})
        real, before = win.device, self.state(win)
        profile = copy.deepcopy(win._snapshot().profile)
        profile.keymap[6][0] = 0x20
        win.open_preview(profile, "Test")
        self.assertIsNotNone(win._preview)
        self.pick(win, COPY, layer=3, check=[2])
        cfg = win.custom_fw_panel.cfg
        self.assertEqual((win.keymap[2][7], cfg.wheels.layers[2].right_mode), (0x10, VOLUME))
        self.assertEqual([r[7] for r in real.get_keymap()], before[0])  # the trackball itself is untouched
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Discard):
            win.close_preview("testing")

    def test_stock_firmware_and_other_buttons(self):
        win = self.window(custom=False, press={3: 0x10})
        self.pick(win, COPY, layer=3, check=[2])
        self.assertNotIn("turning", self.shown[0][0][2])
        self.assertEqual(win.device.get_keymap()[2][7], 0x10)
        acts = {a.text(): a for a in win.build_button_menu(6).actions()}
        self.assertFalse(acts[COPY].isEnabled())  # transparent, and nothing about the turning to copy
        self.assertEqual(self.window()._wheel_side(2), "")


if __name__ == "__main__":
    unittest.main()
