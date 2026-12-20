"""Experimental "gestures per layer" firmware (build option layer_gestures, Nano 2): the
button map gets 8 gesture cells per layer. Mock trackball only, no hardware."""
from __future__ import annotations

import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PyQt6.QtCore import QPoint  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from kloopy import custom_channel as cc  # noqa: E402
from kloopy import hud  # noqa: E402
from kloopy.devices import (  # noqa: E402
    DEFAULT_GESTURE_KEYCODES,
    MODEL_APLUS,
    MODEL_NANO2,
    with_gesture_cells,
)
from kloopy.hid_device import MockPloopyDevice, PloopyDevice  # noqa: E402
from kloopy.keycodes import parse_keycode  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
app = QApplication.instance() or QApplication([])
TRNS, TO = 0x0001, 0x5200


class ModelTests(unittest.TestCase):
    def test_gesture_cells_model(self):
        m = with_gesture_cells(MODEL_NANO2)
        self.assertEqual((m.cols, m.real_cols, m.gesture_cells_col), (9, 1, 1))
        self.assertIs(with_gesture_cells(m), m)
        self.assertEqual(m.model_id, "nano2")
        self.assertTrue(m.is_gesture_cell(1) and m.is_gesture_cell(8))
        self.assertFalse(m.is_gesture_cell(0) or m.is_gesture_cell(9))
        self.assertEqual(len(m.buttons), 9)
        self.assertEqual(m.factory_keymap[0][1:], DEFAULT_GESTURE_KEYCODES)
        self.assertEqual(m.factory_keymap[3], (TRNS,) * 9)
        self.assertEqual(MODEL_NANO2.real_cols, 1)

    def test_defaults_match_firmware(self):
        self.assertEqual(DEFAULT_GESTURE_KEYCODES, cc.DEFAULT_KDE_GESTURES)
        src = (REPO / "firmware/nano2_kde/keymap.c").read_text()
        row = re.search(r"#\s*define PK_LAYER_0 \\\s*\{ \{ PK_NANO_BUTTON, ([^}]*) \} \}", src)
        self.assertIsNotNone(row)
        fw = tuple(parse_keycode(t.strip()) for t in row.group(1).split(", "))
        self.assertEqual(fw, DEFAULT_GESTURE_KEYCODES)
        cfg = (REPO / "firmware/nano2_kde/config.h").read_text()
        self.assertIn("#    define MATRIX_COLS 9", cfg)
        self.assertIn("#    define PK_GESTURE_CELL_COL 1", cfg)
        # switching between the plain and the wider button map resets it (pk_check_layer_count)
        self.assertIn("#    define PK_KEYMAP_SHAPE (DYNAMIC_KEYMAP_LAYER_COUNT | 0x40)",
                      (REPO / "firmware/common/ploopy_kde.c").read_text())
        hdr = (REPO / "firmware/common/ploopy_kde.h").read_text()
        self.assertIn(f"#define PK_CAP2_LAYER_GESTURES 0x{cc.CAP2_LAYER_GESTURES:02X}", hdr)

    def test_fit_row(self):
        m = with_gesture_cells(MODEL_NANO2)
        self.assertEqual(m.fit_row([0x7E4A], 0), [0x7E4A, *DEFAULT_GESTURE_KEYCODES])
        self.assertEqual(m.fit_row([TRNS], 2), [TRNS] * 9)
        self.assertEqual(MODEL_NANO2.fit_row([0x7E4A, *DEFAULT_GESTURE_KEYCODES], 0), [0x7E4A])


class DeviceTests(unittest.TestCase):
    def test_mock(self):
        dev = MockPloopyDevice(model=MODEL_NANO2, layer_gestures=True)
        self.assertEqual(dev.model.cols, 9)
        self.assertEqual(len(dev.get_keymap()[0]), 9)
        tel = cc.CustomChannelClient(dev.xfer).probe_telemetry()
        self.assertTrue(tel.has_layer_gestures)
        self.assertFalse(cc.CustomChannelClient(MockPloopyDevice(model=MODEL_NANO2).xfer)
                         .probe_telemetry().has_layer_gestures)
        # only products whose firmware has the option
        self.assertEqual(MockPloopyDevice(model=MODEL_APLUS, layer_gestures=True).model.cols, 8)

    def test_real_device_detects_cells(self):
        dev = PloopyDevice(device_path="test", model=MODEL_NANO2)
        mock = MockPloopyDevice(model=MODEL_NANO2, layer_gestures=True)
        dev._xfer = lambda *a: mock.xfer(*a)
        self.assertEqual(dev._detect_gesture_cells(MODEL_NANO2).cols, 9)
        mock.layer_gestures = False
        self.assertIs(dev._detect_gesture_cells(MODEL_NANO2), MODEL_NANO2)

        def stock(*a):  # stock VIA firmware: unhandled custom channel
            return bytes([0xFF] + [0] * 31)
        dev._xfer = stock
        self.assertIs(dev._detect_gesture_cells(MODEL_NANO2), MODEL_NANO2)

    def test_old_profile_loads_into_gesture_cells(self):
        from kloopy.profiles import Profile

        m = with_gesture_cells(MODEL_NANO2)
        data = {"device": "nano2", "layers": [{"name": "L0", "keys": ["0x7E4A"]},
                                              {"name": "L1", "keys": ["KC_TRNS"]}]}
        p = Profile.from_dict(data, expected_model=m)
        self.assertEqual(p.keymap[0], [0x7E4A, *DEFAULT_GESTURE_KEYCODES])
        self.assertEqual(p.keymap[1], [TRNS] * 9)
        # and a gesture-cell profile into the plain firmware
        data = {"device": "nano2", "layers": [{"name": "L0", "keys": ["0x7E4A"] + ["KC_NO"] * 8}]}
        self.assertEqual(Profile.from_dict(data, expected_model=MODEL_NANO2).keymap[0], [0x7E4A])


class BuildOptionTests(unittest.TestCase):
    def test_option(self):
        from kloopy import firmware_builder as fb
        from kloopy import firmware_manager as fm

        opt = fb.OPTIONS_BY_KEY["layer_gestures"]
        self.assertIs(opt.default, False)
        self.assertTrue(opt.applies_to(MODEL_NANO2))
        self.assertFalse(opt.applies_to(MODEL_APLUS))
        self.assertIn("#define PK_OPT_LAYER_GESTURES 1", fb.render_header({"layer_gestures": True}))
        base = fm.Recipe("r", "nano2", "kloopy", {})
        off = fm.Recipe("r", "nano2", "kloopy", {"layer_gestures": False})
        on = fm.Recipe("r", "nano2", "kloopy", {"layer_gestures": True})
        self.assertEqual(base.recipe_id, off.recipe_id)
        self.assertNotEqual(base.recipe_id, on.recipe_id)
        # the hardware line still counts real buttons only
        self.assertIn("1 button,", fb.hardware_summary(with_gesture_cells(MODEL_NANO2)))


class FakeCursor:
    def request(self, callback):
        callback(QPoint(400, 300))


class HudLayerTests(unittest.TestCase):
    def setUp(self):
        self.dev = MockPloopyDevice(model=MODEL_NANO2, layer_gestures=True)
        # layer 0 picks layers, layer 1 has its own gestures and North-West goes back
        self.dev.set_keycode(0, 1 + 6, TO | 1)                     # N: Switch to layer 1
        self.dev.set_keycode(1, 1 + 6, parse_keycode("C(KC_T)"))   # N on layer 1: new tab
        self.dev.set_keycode(1, 1 + 5, TO | 0)                     # NW on layer 1: back
        self._names = hud.load_layer_names
        hud.load_layer_names = lambda model_id: {1: "Browsing"}
        self._macro_names = hud.load_macro_names
        hud.load_macro_names = lambda model_id: {0: "Clone + vibe"}
        self.dev.set_keycode(1, 1 + 1, 0x7700)                     # SE on layer 1: macro 0
        self.ring = hud.GestureRing("window", 300)

        def open_devices(known):
            if "mock" in known:
                return []
            link = hud.DeviceLink(self.dev, "mock")
            return [link] if link.start() else []

        self.ctl = hud.HudController(self.ring, FakeCursor(), hud.HudSettings(delay_ms=0),
                                     open_devices=open_devices, present_keys=lambda: {"mock"})
        self.ctl.scan()

    def tearDown(self):
        hud.load_layer_names = self._names
        hud.load_macro_names = self._macro_names
        self.ctl.stop()
        self.ring.deleteLater()

    def test_labels_follow_the_layer(self):
        link = self.ctl.links["mock"]
        self.assertTrue(link.per_layer)
        self.dev.simulate_gesture([(0, -80, 6)])
        self.dev._events.pop()  # no END: the ring stays open
        self.ctl.poll()
        self.assertEqual(self.ring.labels[6], ("Browsing", "Switch layer"))
        self.assertEqual(self.ring.labels[0], ("Next Desktop", "Ctrl+Meta+Right"))
        self.assertEqual(self.ring.title, "Layer 0")

        self.dev.active_layer = 1
        self.dev.simulate_gesture([(0, -80, 6)])
        self.dev._events.pop()
        self.ctl.poll()
        self.assertEqual(self.ring.title, "Browsing")
        self.assertEqual(self.ring.labels[5], ("Layer 0", "Switch layer"))
        self.assertEqual(self.ring.labels[1], ("Clone + vibe", "Macro 0"))
        self.assertNotEqual(self.ring.labels[6][0], "Browsing")
        # transparent cells show layer 0's gesture
        self.assertEqual(self.ring.labels[0], ("Next Desktop", "Ctrl+Meta+Right"))
        self.ring.grab()

    def test_plain_firmware_has_no_title(self):
        link = hud.DeviceLink(MockPloopyDevice(model=MODEL_NANO2), "plain")
        self.assertTrue(link.start())
        self.assertFalse(link.per_layer)
        self.assertEqual(link.title_for(3), "")
        self.assertEqual(link.labels_for(3), link.labels)


class WindowTests(unittest.TestCase):
    def test_main_window_with_gesture_cells(self):
        from kloopy.main_window import MainWindow
        from kloopy.profiles import ProfileStore

        with tempfile.TemporaryDirectory() as tmp:
            dev = MockPloopyDevice(model=MODEL_NANO2, layer_gestures=True)
            win = MainWindow(device=dev, store=ProfileStore(base_dir=Path(tmp)))
            try:
                self.assertEqual(win.model.cols, 9)
                self.assertEqual(len(win.keymap[0]), 9)
                self.assertFalse(win.btn_kde_setup.isEnabled())
                panel = win.custom_fw_panel
                self.assertFalse(panel.lbl_layer_gestures.isHidden())
                self.assertFalse(panel.compass.isEnabled())
                self.assertTrue(panel.spn_gest_thresh.isEnabled())
                win.canvas.resize(420, 460)
                self.assertFalse(win.canvas.grab().isNull())
            finally:
                win.close()
                app.processEvents()


if __name__ == "__main__":
    unittest.main()


class LayerImportWidthTests(unittest.TestCase):
    """Layer files between the firmware with and without gesture cells."""

    def _file(self, keys_per_layer):
        return {"schema": "kloopy-profile-v1", "device": "nano2", "scope": "layers", "name": "t",
                "layers": [{"layer": i, "name": f"L{i}: X", "keys": k} for i, k in keys_per_layer.items()]}

    def test_file_without_cells_keeps_the_gestures(self):
        from kloopy import layer_transfer as lt
        from kloopy.profiles import Profile
        wide = with_gesture_cells(MODEL_NANO2)
        prof = Profile.from_dict(self._file({1: ["KC_BTN3"]}), expected_model=wide)
        current = [[0x0001] + [0x0004 + d for d in range(8)] for _ in range(2)]
        plan = lt.plan_import(current, [], prof, {1: 1})
        self.assertEqual(plan.keymap[1], [0x00D3] + current[1][1:])  # button only; cells kept
        self.assertTrue(any("no gesture cells" in n for n in plan.notes))

    def test_file_with_cells_into_plain_firmware(self):
        from kloopy import layer_transfer as lt
        from kloopy.profiles import Profile
        keys = ["KC_BTN3"] + ["KC_A"] * 8
        prof = Profile.from_dict(self._file({1: keys}), expected_model=MODEL_NANO2)
        plan = lt.plan_import([[0x0001], [0x0001]], [], prof, {1: 1})
        self.assertEqual(plan.keymap[1], [0x00D3])
        self.assertTrue(any("left out" in n for n in plan.notes))
        # same width: no note
        wide = with_gesture_cells(MODEL_NANO2)
        prof2 = Profile.from_dict(self._file({1: keys}), expected_model=wide)
        plan2 = lt.plan_import([[1] * 9, [1] * 9], [], prof2, {1: 1})
        self.assertEqual(plan2.keymap[1], [0x00D3] + [0x0004] * 8)
        self.assertEqual(plan2.notes, [])


class MatrixStateWidthTests(unittest.TestCase):
    def test_nine_columns_read_two_bytes(self):
        # VIA sends (cols + 7) // 8 bytes per row, most significant first: the Nano 2's button
        # (col 0) is the low bit of the second byte once the gesture cells make it 9 wide
        dev = PloopyDevice(None, with_gesture_cells(MODEL_NANO2))
        dev._xfer = lambda *a: [0x02, 0x03, 0x00, 0x00, 0x01] + [0] * 27
        self.assertEqual(dev.get_matrix_state(), [True] + [False] * 8)
        dev.model = MODEL_NANO2
        dev._xfer = lambda *a: [0x02, 0x03, 0x00, 0x01] + [0] * 28
        self.assertEqual(dev.get_matrix_state(), [True])


class GestureTapOnlyTests(unittest.TestCase):
    """A gesture taps its cell: actions that need a hold are refused there."""

    def test_problem_codes(self):
        from kloopy.keycodes import gesture_tap_problem
        for text in ("MO(1)", "LT(1, KC_A)", "TT(2)", "0x5121", "0x2104",
                     "PKC_GESTURE", "PKC_CLICK_GESTURE", "PKC_SNIPER", "PKC_TH_0"):
            self.assertIsNotNone(gesture_tap_problem(parse_keycode(text)), text)
        for text in ("TO(1)", "TG(2)", "OSL(1)", "DF(0)", "C(KC_C)", "KC_MPLY", "QK_MACRO_0",
                     "KC_BTN1", "KC_TRNS", "KC_NO", "PKC_TASK_NEXT", "PKC_SNIPER_TOGGLE"):
            self.assertIsNone(gesture_tap_problem(parse_keycode(text)), text)

    def test_picker_and_window_refuse(self):
        from kloopy.main_window import MainWindow
        from kloopy.profiles import ProfileStore
        with tempfile.TemporaryDirectory() as tmp:
            win = MainWindow(device=MockPloopyDevice(model=MODEL_NANO2, layer_gestures=True),
                             store=ProfileStore(Path(tmp)))
            try:
                win._on_button_selected(3)  # a gesture cell
                self.assertTrue(win.picker._tap_only)
                chosen = []
                win.picker.keycodeChosen.connect(chosen.append)
                win.picker._choose(parse_keycode("MO(1)"))
                self.assertEqual(chosen, [])
                before = win.keymap[0][3]
                win._write_single_keycode(0, 3, parse_keycode("MO(1)"))  # e.g. a drop
                self.assertEqual(win.keymap[0][3], before)
                win._write_single_keycode(0, 3, parse_keycode("TG(1)"))
                self.assertEqual(win.keymap[0][3], parse_keycode("TG(1)"))
                win._on_button_selected(0)  # the real button: anything goes
                self.assertFalse(win.picker._tap_only)
            finally:
                win.close()
                win.deleteLater()

    def test_import_warns(self):
        from kloopy import layer_transfer as lt
        from kloopy.profiles import Profile
        wide = with_gesture_cells(MODEL_NANO2)
        data = {"schema": "kloopy-profile-v1", "device": "nano2", "scope": "layers", "name": "t",
                "layers": [{"layer": 1, "name": "x", "keys": ["KC_BTN1", "MO(2)"] + ["KC_A"] * 7}]}
        prof = Profile.from_dict(data, expected_model=wide)
        plan = lt.plan_import([[1] * 9, [1] * 9], [], prof, {1: 1}, gesture_col=1)
        self.assertTrue(any("gesture 1" in n and "only taps" in n for n in plan.notes))
