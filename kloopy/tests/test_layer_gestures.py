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

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from tests_support import qt_app  # noqa: E402
from PyQt6.QtCore import QPoint  # noqa: E402

from kloopy import custom_channel as cc  # noqa: E402
from kloopy import hud  # noqa: E402
from kloopy import hud_link  # noqa: E402
from kloopy.devices import (  # noqa: E402
    DEFAULT_GESTURE_KEYCODES,
    MODELS_BY_ID,
    MODEL_APLUS,
    MODEL_NANO2,
    with_gesture_cells,
)
from kloopy.hid_device import MockPloopyDevice, PloopyDevice  # noqa: E402
from kloopy.keycodes import parse_keycode  # noqa: E402
from unittest import mock  # noqa: E402

from kloopy import keycodes  # noqa: E402


# The labels asserted below are the KDE names; Windows and macOS show their own (keycodes.py)
_kde_names = [mock.patch.object(keycodes, "_IS_WINDOWS", False), mock.patch.object(keycodes, "_IS_MACOS", False)]


def tearDownModule():
    for p in _kde_names:
        p.stop()

REPO = Path(__file__).resolve().parents[2]
app = qt_app()
TRNS, TO = 0x0001, 0x5200


def setUpModule():
    """KDE's names on every system, and never the user's own action names: the guide reads
    them from the settings folder."""
    for p in _kde_names:
        p.start()
    patch = mock.patch("kloopy.macros.load_action_names", lambda base_dir=None: {})
    patch.start()
    unittest.addModuleCleanup(patch.stop)
    patch = mock.patch("kloopy.macros.load_layer_action_names", lambda model_id, base_dir=None, serial="": {})
    patch.start()
    unittest.addModuleCleanup(patch.stop)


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
        hdr = (REPO / "firmware/common/ploopy_kde.h").read_text(encoding="utf-8")
        row = re.search(r"#\s*define PK_GESTURE_CELLS_DEFAULT (.*)", hdr)
        self.assertIsNotNone(row)
        fw = tuple(parse_keycode(t.strip()) for t in row.group(1).split(", "))
        self.assertEqual(fw, DEFAULT_GESTURE_KEYCODES)
        src = (REPO / "firmware/nano2_kde/keymap.c").read_text(encoding="utf-8")
        self.assertIn("{ { PK_NANO_BUTTON, PK_GESTURE_CELLS_DEFAULT } }", src)
        cfg = (REPO / "firmware/nano2_kde/config.h").read_text(encoding="utf-8")
        self.assertIn("#    define MATRIX_COLS 9", cfg)
        self.assertIn("#    define PK_GESTURE_CELL_COL 1", cfg)
        # switching between the plain and the wider button map resets it (pk_check_layer_count)
        self.assertIn("(DYNAMIC_KEYMAP_LAYER_COUNT | (PK_OPT_LAYER_GESTURES ? 0x40 : 0) | (PK_OPT_MORE_SETTINGS ? 0x20 : 0))",
                      (REPO / "firmware/common/pk_core.h").read_text(encoding="utf-8"))
        hdr = (REPO / "firmware/common/ploopy_kde.h").read_text(encoding="utf-8")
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
        self.assertEqual(MockPloopyDevice(model=MODEL_APLUS, layer_gestures=True).model.cols, 16)
        classic = MODELS_BY_ID["classic"]
        self.assertEqual(MockPloopyDevice(model=classic, layer_gestures=True).model.cols, classic.cols)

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
        for m in (MODEL_NANO2, MODEL_APLUS, MODELS_BY_ID["adept"]):
            self.assertTrue(opt.applies_to(m))
        self.assertFalse(opt.applies_to(MODELS_BY_ID["classic"]))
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
        self._names = hud_link.load_layer_names
        hud_link.load_layer_names = lambda model_id, serial="": {1: "Browsing"}
        self._macro_names = hud_link.load_macro_names
        hud_link.load_macro_names = lambda model_id, serial="": {0: "Clone + vibe"}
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
        hud_link.load_layer_names = self._names
        hud_link.load_macro_names = self._macro_names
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
        self.assertEqual(self.ring.title, "Base")  # the default name, as in Kloopy's layer list

        self.dev.active_layer = 1
        self.dev.simulate_gesture([(0, -80, 6)])
        self.dev._events.pop()
        self.ctl.poll()
        self.assertEqual(self.ring.title, "Browsing")
        self.assertEqual(self.ring.labels[5], ("Base", "Switch layer"))
        self.assertEqual(self.ring.labels[1], ("Clone + vibe", "Macro 0"))
        self.assertNotEqual(self.ring.labels[6][0], "Browsing")
        # transparent cells show layer 0's gesture
        self.assertEqual(self.ring.labels[0], ("Next Desktop", "Ctrl+Meta+Right"))
        self.ring.grab()

    def test_your_own_action_names(self):
        from kloopy import keycodes

        self.addCleanup(keycodes.set_action_names, {})
        link = self.ctl.links["mock"]
        code = parse_keycode("C(KC_T)")
        named = mock.patch("kloopy.macros.load_action_names", lambda base_dir=None: {code: "Tab (new)"})
        with named:
            link.refresh_labels()
            name, keys = link.labels_for(1)[6]
            self.assertEqual(name, "Tab (new)")  # a bracket in the name isn't cut
            self.assertIn("Ctrl+T", keys)
            self.dev.set_keycode(1, 0, code)
            link.refresh_labels()
            self.assertEqual(link.buttons_for(1)[0][1], "Tab (new)")
        link.refresh_labels()  # the name was removed in Kloopy
        self.assertNotEqual(link.labels_for(1)[6][0], "Tab (new)")

    def test_names_for_one_layer(self):
        link = self.ctl.links["mock"]
        code = parse_keycode("C(KC_T)")
        self.dev.set_keycode(0, 0, code)
        self.dev.set_keycode(1, 0, 1)  # transparent: layer 0's button
        names = {0: {code: "Base name"}, 1: {code: "Tab here"}}
        with mock.patch("kloopy.macros.load_layer_action_names", lambda model_id, base_dir=None, serial="": names):
            link.refresh_labels()
        self.assertEqual(link.labels_for(1)[6][0], "Tab here")
        self.assertEqual(link.buttons_for(0)[0][1], "Base name")
        self.assertEqual(link.buttons_for(1)[0][1], "Base name")
        self.assertFalse(link.picture(1, 200, 200).isNull())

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
                self.assertEqual(win.canvas._model.cols, 1)  # the picture: the real button only
                self.assertTrue(panel.compass.isEnabled())  # it shows the layer's cells and selects them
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


QMK = REPO / "qmk_firmware/keyboards/ploopyco"
KEYMAP_DIRS = {"nano2": "nano2_kde", "aplus": "aplus_kde", "adept": "adept_kde"}


class FirmwareShapeTests(unittest.TestCase):
    """The gesture builds repeat QMK's pins and LAYOUT order in the keymaps: keep them in step."""

    def test_cells_follow_the_real_buttons(self):
        for model_id, folder in KEYMAP_DIRS.items():
            model = MODELS_BY_ID[model_id]
            cfg = (REPO / "firmware" / folder / "config.h").read_text(encoding="utf-8")
            self.assertIn(f"#    define PK_GESTURE_CELL_COL {model.cols}", cfg, model_id)
            self.assertIn(f"#    define MATRIX_COLS {model.cols + 8}", cfg, model_id)
            self.assertEqual(with_gesture_cells(model).gesture_cells_col, model.cols)

    @unittest.skipUnless(QMK.is_dir(), "needs the QMK tree (qmk_firmware/)")
    def test_pins_and_layout_order_match_qmk(self):
        import json
        targets = json.loads((REPO / "firmware/targets.json").read_text(encoding="utf-8"))["targets"]
        for model_id, folder in KEYMAP_DIRS.items():
            board = REPO / "qmk_firmware/keyboards" / targets[model_id]["keyboard"]
            pins = json.loads((board / "keyboard.json").read_text(encoding="utf-8"))["matrix_pins"]["direct"][0]
            cfg = (REPO / "firmware" / folder / "config.h").read_text(encoding="utf-8")
            ours = re.search(r"define DIRECT_PINS \\\s*\{ \{ ([^}]*) \} \}", cfg).group(1)
            ours = [p.strip() for p in ours.split(",")]
            self.assertEqual(ours[: len(pins)], pins, model_id)
            self.assertEqual(ours[len(pins):], ["NO_PIN"] * 8, model_id)
            # PK_KEYS reorders like QMK's LAYOUT: the info.json matrix column of each entry
            info = board.parent / "info.json"
            order = [int(c) for c in re.findall(r'"matrix":\s*\[\s*0\s*,\s*(\d+)\s*\]', info.read_text(encoding="utf-8"))]
            if model_id == "nano2":  # one button: no reordering, its keymap writes the row out
                self.assertIn(order, ([], [0]))
                continue
            src = (REPO / "firmware" / folder / "keymap.c").read_text(encoding="utf-8")
            m = re.search(r"#\s*define PK_KEYS\(([^)]*)\)\s*\\?\s*\{ \{ ([^}]*) \} \}", src)
            self.assertIsNotNone(m, model_id)
            params = [p.strip() for p in m.group(1).split(",") if p.strip() != "..."]
            body = [p.strip() for p in m.group(2).split(",") if p.strip() != "__VA_ARGS__"]
            self.assertEqual([body.index(p) for p in params], order, model_id)


class GesturePanelTests(unittest.TestCase):
    """A+ / Adept: the gesture cells sit in a 3x3 panel beside or below the device."""

    def _canvas(self, model_id, w, h):
        from kloopy.canvas import TrackballCanvas
        m = with_gesture_cells(MODELS_BY_ID[model_id])
        c = TrackballCanvas(model=m)
        c.set_model(m)
        c.set_layer_state(0, list(m.factory_keymap[0]))
        c.resize(w, h)
        c.grab()  # paints: builds the shapes
        return c, m

    def test_panel_layout_and_hits(self):
        for model_id in ("aplus", "adept"):
            for size, mode in (((1000, 480), "right"), ((420, 900), "below")):
                c, m = self._canvas(model_id, *size)
                self.assertEqual(c._panel_mode(), mode)
                for i in range(8):
                    col = m.gesture_cells_col + i
                    centre = c._hit_shapes[col].boundingRect().center()
                    self.assertEqual(c._hit_test(centre), col, (model_id, mode, i))
                # every real button is still drawn and hit where it was
                self.assertTrue(all(col in c._hit_shapes for col in range(m.real_cols)))
                c.deleteLater()

    def test_no_panel_without_cells_or_on_the_nano(self):
        from kloopy.canvas import TrackballCanvas
        for m in (MODEL_APLUS, with_gesture_cells(MODEL_NANO2)):
            c = TrackballCanvas(model=m)
            c.set_model(m)
            self.assertIsNone(c._panel_mode())
            c.deleteLater()

    def test_trigger_text(self):
        from kloopy.keycodes import STOCK_LEFT_LAYER
        from kloopy.main_window import MainWindow
        from kloopy.profiles import ProfileStore
        with tempfile.TemporaryDirectory() as tmp:
            win = MainWindow(device=MockPloopyDevice(model=MODEL_APLUS, layer_gestures=True),
                             store=ProfileStore(Path(tmp)))
            try:
                self.assertIn("#7", win._gesture_trigger_text(0))   # left wheel press
                self.assertIn("#7", win._gesture_trigger_text(3))   # transparent: falls through
                self.assertIn("#7", win._gesture_trigger_text(1))   # empty, too
                win.keymap[1][:8] = STOCK_LEFT_LAYER
                self.assertIn("#8", win._gesture_trigger_text(1))   # the older left-handed layer
                self.assertTrue(win._gesture_trigger_text(2).startswith("No gesture button"))
                self.assertIn(win._gesture_trigger_text(win.current_layer), win.custom_fw_panel.lbl_gest_layer.text())
            finally:
                win.close()
                win.deleteLater()


class GestureOverviewTests(unittest.TestCase):
    def test_overview_rows_and_jump(self):
        from kloopy.main_window import MainWindow
        from kloopy.profiles import ProfileStore
        with tempfile.TemporaryDirectory() as tmp:
            win = MainWindow(device=MockPloopyDevice(model=MODEL_APLUS, layer_gestures=True),
                             store=ProfileStore(Path(tmp)))
            try:
                win._refresh_overview()
                labels = [win.overview.verticalHeaderItem(r).text() for r in range(win.overview.rowCount())]
                self.assertEqual(labels[0], "#1 Lower Left")
                self.assertEqual(labels[8], "Gesture →")
                self.assertIn("Gesture ↗", labels)
                win._on_overview_cell(1, win.model.gesture_cells_col + 2)
                self.assertEqual((win.page, win.current_layer), ("gestures", 1))
                self.assertEqual(win.custom_fw_panel.selected_gesture, 2)
                self.assertEqual(win.selected_col, win.model.gesture_cells_col + 2)
                self.assertTrue(win.picker._tap_only)
            finally:
                win.close()
                win.deleteLater()


class GesturesTabPerLayerTests(unittest.TestCase):
    """Per-layer firmware: the Gestures tab's compass shows the current layer's cells."""

    def test_shared_fall_through_rule(self):
        from kloopy.devices import layer_gesture_codes
        cells = [[10 + d for d in range(8)], [TRNS] * 3 + [99] + [TRNS] * 4]
        self.assertEqual(layer_gesture_codes(cells, 1), [10, 11, 12, 99, 14, 15, 16, 17])
        self.assertEqual(layer_gesture_codes(cells, 5), cells[0])  # no such layer: layer 0
        self.assertEqual(layer_gesture_codes([], 0), [0] * 8)

    def test_compass_follows_the_layer(self):
        from kloopy.main_window import MainWindow
        from kloopy.profiles import ProfileStore
        with tempfile.TemporaryDirectory() as tmp:
            dev = MockPloopyDevice(model=MODEL_NANO2, layer_gestures=True)
            win = MainWindow(device=dev, store=ProfileStore(Path(tmp)))
            try:
                panel = win.custom_fw_panel
                self.assertTrue(panel._per_layer)
                self.assertEqual(panel.compass._keycodes, list(DEFAULT_GESTURE_KEYCODES))
                win._write_single_keycode(1, 1 + 6, parse_keycode("C(KC_T)"))  # N on layer 1
                win._on_layer_changed(1)
                expected = list(DEFAULT_GESTURE_KEYCODES)
                expected[6] = parse_keycode("C(KC_T)")
                self.assertEqual(panel.compass._keycodes, expected)  # others fall through
                self.assertIn("layer 1", panel.lbl_gest_layer.text())
                self.assertTrue(panel.compass.isEnabled())
                self.assertFalse(panel._btn_kde_gest.isEnabled())
                panel.compass.directionSelected.emit(6)  # clicking North selects that cell
                self.assertEqual(win.selected_col, 1 + 6)
                win._on_layer_changed(0)
                self.assertEqual(panel.compass._keycodes, list(DEFAULT_GESTURE_KEYCODES))
            finally:
                win.close()
                win.deleteLater()


class ProfileWidthTests(unittest.TestCase):
    def test_export_keeps_the_gesture_cells(self):
        from kloopy.profiles import Profile
        wide = with_gesture_cells(MODEL_APLUS)
        rows = [list(r) for r in wide.factory_keymap]
        prof = Profile(name="x", keymap=rows, layer_names=[f"L{i}" for i in range(len(rows))], device="aplus")
        self.assertEqual(prof.model.cols, 16)
        data = prof.to_dict()
        self.assertEqual(len(data["columns"]), 16)
        self.assertEqual(data["columns"][8], "Gesture →")
        self.assertEqual(len(data["layers"][0]["keys"]), 16)
        # and back: loads against the wide model with all cells
        again = Profile.from_dict(data, expected_model=wide)
        self.assertEqual(again.keymap[0], rows[0])
        # plain rows keep the plain model
        plain = Profile(name="p", keymap=[[1] * 8], layer_names=["L0"], device="aplus")
        self.assertEqual(plain.model.cols, 8)


class WorktreeContainerTests(unittest.TestCase):
    """The container build from a git worktree mounts the shared .git folder too."""

    def test_worktree_mounts_the_common_git_dir(self):
        from kloopy import firmware_manager as fm
        with tempfile.TemporaryDirectory() as tmp:
            main = Path(tmp) / "main"
            (main / ".git" / "worktrees" / "wt").mkdir(parents=True)
            (main / ".git" / "worktrees" / "wt" / "commondir").write_text("../..\n")
            wt = Path(tmp) / "wt"
            wt.mkdir()
            (wt / ".git").write_text(f"gitdir: {main / '.git' / 'worktrees' / 'wt'}\n")
            common = (main / ".git").resolve()
            with mock.patch.object(fm.platform_support, "IS_WINDOWS", False):
                self.assertEqual(fm._worktree_git_mounts(wt), ["-v", f"{common}:{common}:ro"])
            plain = Path(tmp) / "plain"
            (plain / ".git").mkdir(parents=True)
            for windows in (False, True):
                with mock.patch.object(fm.platform_support, "IS_WINDOWS", windows):
                    self.assertEqual(fm._worktree_git_mounts(plain), [])

    def test_worktree_on_windows_says_what_to_do(self):
        """Docker there answers "mount denied: … too many colons": a C: path can't be one in the container."""
        from kloopy import firmware_manager as fm
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / ".git").write_text("gitdir: C:/kloopy/.git/worktrees/wt\n")
            with mock.patch.object(fm.platform_support, "IS_WINDOWS", True):
                with self.assertRaisesRegex(ValueError, "git clone"):
                    fm._worktree_git_mounts(Path(tmp))
