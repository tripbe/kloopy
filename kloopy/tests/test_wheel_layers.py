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

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from tests_support import qt_app  # noqa: E402
from PyQt6.QtWidgets import QDialog, QLabel, QMessageBox  # noqa: E402

from kloopy.custom_channel import (  # noqa: E402
    WHEEL_MODE_CUSTOM_KEYS as KEYS, WHEEL_MODE_HORIZ_SCROLL as HORIZ, WHEEL_MODE_INHERIT as INHERIT,
    WHEEL_MODE_VERT_SCROLL as VERT, WHEEL_MODE_VOLUME as VOLUME, wheel_turn,
)
from kloopy.devices import MODELS_BY_ID  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402
from kloopy.keycodes import LAYER_DOWN, LAYER_UP  # noqa: E402
from kloopy.layer_views import LayerPickDialog  # noqa: E402
from kloopy.main_window import MainWindow  # noqa: E402
from kloopy.pages import BASIC, EXPERT  # noqa: E402
from kloopy.profiles import ProfileStore  # noqa: E402

COPY, ABOVE = "Copy to other layers…", "Same on the layers above (transparent)…"
T = 0x0001


class WheelLayerTests(unittest.TestCase):
    def setUp(self):
        self.app = qt_app()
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
        win.open_preview(profile, Path("Test"))
        self.assertIsNotNone(win._preview)
        self.pick(win, COPY, layer=3, check=[2])
        cfg = win.custom_fw_panel.cfg
        self.assertEqual((win.keymap[2][7], cfg.wheels.layers[2].right_mode), (0x10, VOLUME))
        self.assertEqual([r[7] for r in real.get_keymap()], before[0])  # the trackball itself is untouched
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Discard):
            win.close_preview("testing")

    # ---- swapping, and copying the turning alone ---------------------------
    def wheels(self, win, layers):
        """layers: {layer: (left turning, right turning)}"""
        cfg = win.custom_fw_panel.collect_config_from_ui()
        for i, (left, right) in layers.items():
            wl = cfg.wheels.layers[i]
            wl.left_mode, wl.left_cw, wl.left_ccw = left
            wl.right_mode, wl.right_cw, wl.right_ccw = right
        win._store_wheel_config(cfg)
        win._undo_stack.clear()

    def does(self, win, layer):
        cfg = win.custom_fw_panel.collect_config_from_ui()
        base = 1 if cfg.hardware.left_handed else 0
        return tuple(wheel_turn(cfg, layer, s, base) for s in ("left", "right"))

    def entry(self, win, col, start, layer=0):
        win.layer_combo.setCurrentIndex(layer)
        return next(a for a in win.build_button_menu(col).actions() if a.text().startswith(start))

    def swap(self, win, layer, col=7, other="#7 "):
        acts = self.entry(win, col, "Swap with", layer).menu().actions()
        act = next(a for a in acts if a.text().startswith(other))
        act.trigger()
        return act.text()

    def test_swap_the_wheels(self):
        zoom = (KEYS, 0x012E, 0x012D)
        win = self.window(press={3: 0x10})
        self.wheels(win, {3: ((VOLUME, 0, 0), zoom)})
        before = self.state(win)
        self.assertIn("pressing and turning", self.swap(win, 3))
        self.assertEqual(self.does(win, 3), (zoom, (VOLUME, 0, 0)))
        self.assertEqual(win.device.get_keymap()[3][6:8], [0x10, T])
        self.assertEqual([t for i, t in enumerate(self.state(win)[1]) if i != 3],
                         [t for i, t in enumerate(before[1]) if i != 3])
        self.assertEqual(len(win._undo_stack), 1)
        win._undo()
        self.assertEqual(self.state(win), before)

    def test_swap_with_same_as_base(self):
        same = (INHERIT, 0, 0)
        win = self.window()  # the base layer: left vertical, right horizontal
        self.wheels(win, {2: (same, same), 3: (same, (VOLUME, 0, 0))})
        for layer in (2, 3):
            left, right = self.does(win, layer)
            self.swap(win, layer)
            self.assertEqual(self.does(win, layer), (right, left))
        # with the same turning on both wheels of the base layer, "same as base" can stay
        win = self.window(press={2: 0x10})
        self.wheels(win, {0: ((VERT, 0, 0), (VERT, 0, 0)), 2: (same, (VOLUME, 0, 0))})
        self.swap(win, 2)
        self.assertEqual((self.state(win)[2][2][0], self.state(win)[1][2][0]), (VOLUME, INHERIT))

    def test_swap_on_the_base_layer(self):
        for lefty in (False, True):
            with self.subTest(left_handed=lefty):
                win = self.window(press={1: 0x10})
                base = int(lefty)
                self.wheels(win, {0: ((VERT, 0, 0), (HORIZ, 0, 0)), 1: ((VOLUME, 0, 0), (HORIZ, 0, 0)),
                                  4: ((VOLUME, 0, 0), (VOLUME, 0, 0))})
                cfg = win.custom_fw_panel.collect_config_from_ui()
                cfg.hardware.left_handed = lefty
                win._store_wheel_config(cfg)
                left, right = self.does(win, base)
                self.swap(win, base)
                self.assertEqual(self.does(win, base), (right, left))
                wl = win.custom_fw_panel.cfg.wheels.layers[base]
                self.assertNotIn(INHERIT, (wl.left_mode, wl.right_mode))
                self.assertEqual(self.does(win, 2), (right, left))  # follows
                said = win.statusBar().currentMessage()
                self.assertIn("on layers 2, 3, 5, 6, 7 too", said)

    def test_invert_stays_and_is_mentioned(self):
        win = self.window()
        cfg = win.custom_fw_panel.collect_config_from_ui()
        cfg.wheels.invert_left = True
        win._store_wheel_config(cfg)
        self.swap(win, 0)
        w = win.custom_fw_panel.client.read_wheels()
        self.assertEqual((w.invert_left, w.invert_right), (True, False))
        self.assertIn("Invert", win.statusBar().currentMessage())

    def test_swap_a_wheel_with_a_button(self):
        win = self.window()
        before = self.state(win)
        self.assertNotIn("turning", self.swap(win, 0, other="#1 "))
        self.assertEqual(win.device.get_keymap()[0][0], 0x0B)
        self.assertEqual(self.state(win)[1:], before[1:])

    def test_swap_asks_about_unsaved_edits(self):
        win = self.window()
        before = self.state(win)
        with mock.patch.object(win, "pending_items", return_value=["buttons"]), \
             mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Cancel) as asked:
            self.swap(win, 0)
        self.assertEqual((asked.call_count, self.state(win)), (1, before))

    def test_copy_and_paste_turning(self):
        for mode in (EXPERT, BASIC):
            with self.subTest(mode=mode):
                win = self.window(turns={3: (KEYS, 0x012E, 0x012D)})
                win.set_ui_mode(mode)
                before = self.state(win)
                self.assertFalse(self.entry(win, 7, "Paste turning").isEnabled())
                self.entry(win, 7, "Copy turning", 3).trigger()
                paste = self.entry(win, 6, "Paste turning", 5)
                self.assertRegex(paste.text(), r"Zoom|Ctrl\+=")  # it doesn't zoom on a Mac
                paste.trigger()
                press, right, left = self.state(win)
                self.assertEqual(left[5], (KEYS, 0x012E, 0x012D))
                self.assertEqual((press, right), before[:2])
                win._undo()
                self.assertEqual([t[0] for t in self.state(win)[2]], [t[0] for t in before[2]])
                # "same as base" is copied as what it does: the other wheel's base turning differs
                self.entry(win, 6, "Copy turning", 2).trigger()
                self.entry(win, 7, "Paste turning", 2).trigger()
                self.assertEqual(self.does(win, 2)[1], (VERT, 0, 0))

    def test_paste_says_when_it_was_not_saved(self):
        win = self.window(turns={3: (VOLUME, 0, 0)})
        self.entry(win, 7, "Copy turning", 3).trigger()
        with mock.patch.object(win.custom_fw_panel, "store", side_effect=OSError("gone")):
            self.entry(win, 7, "Paste turning", 4).trigger()
            self.assertIn("Not saved", win.statusBar().currentMessage())

    def test_paste_turning_onto_older_firmware(self):
        win = self.window(turns={0: (KEYS, LAYER_UP, LAYER_DOWN)})
        self.entry(win, 7, "Copy turning").trigger()
        self.assertTrue(self.entry(win, 6, "Paste turning").isEnabled())
        with mock.patch.object(win, "_fw_has", return_value=False):
            self.assertFalse(self.entry(win, 6, "Paste turning").isEnabled())

    def test_swap_and_paste_in_the_preview(self):
        win = self.window(turns={3: (VOLUME, 0, 0)}, press={3: 0x10})
        real = win.device
        profile = copy.deepcopy(win._snapshot().profile)
        profile.keymap[6][0] = 0x20
        win.open_preview(profile, Path("Test"))
        before = real.get_keymap()
        self.swap(win, 3)
        self.assertEqual(win.keymap[3][6:8], [0x10, T])
        self.assertEqual(self.does(win, 3), ((VOLUME, 0, 0), (VERT, 0, 0)))
        self.entry(win, 6, "Copy turning", 3).trigger()
        self.entry(win, 7, "Paste turning", 4).trigger()
        self.assertEqual(self.does(win, 4)[1], (VOLUME, 0, 0))
        self.assertEqual(real.get_keymap(), before)
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Discard):
            win.close_preview("testing")
        self.assertEqual(self.does(win, 3)[1], (VOLUME, 0, 0))

    def test_no_turning_entries_without_the_firmware(self):
        win = self.window(custom=False)
        texts = [a.text() for a in win.build_button_menu(7).actions()]
        self.assertFalse([t for t in texts if "turning" in t])
        self.assertNotIn("turning", self.swap(win, 0))
        self.assertEqual(win.device.get_keymap()[0][6:8], [0x0B, 0x0A])
        self.assertFalse([a for a in self.window().build_button_menu(2).actions() if "turning" in a.text()])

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
