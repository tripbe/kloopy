"""Long flicks and ball modes: protocol, files, the Gestures page (firmware from 0.7 on)."""
import os
import re
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import custom_channel as cc, flash_settings as fs, keycodes as kc  # noqa: E402
from kloopy.devices import MODEL_ADEPT, MODEL_APLUS, MODEL_NANO2  # noqa: E402
from kloopy.hid_device import DeviceRejected, MockPloopyDevice  # noqa: E402
from kloopy.layer_transfer import swap_layers  # noqa: E402

HEADERS = Path(__file__).resolve().parents[2] / "firmware" / "common"


def client(model=MODEL_APLUS, modes=True, full=True):
    dev = MockPloopyDevice(model=model, layer_gestures=full, more_settings=full)
    dev.modes = modes
    c = cc.CustomChannelClient(dev.xfer)
    return dev, c, c.probe_telemetry()


def long_flicks():
    m = cc.LongFlicks(on=True, limit=170)
    m.keys[0][0], m.keys[3][7] = 0x0119, kc.QK_MACRO + 2
    return m


class ProtocolTests(unittest.TestCase):
    def test_there_and_back(self):
        for model in (MODEL_APLUS, MODEL_NANO2, MODEL_ADEPT):
            _dev, c, tel = client(model)
            self.assertTrue(tel.has_long and tel.has_modes)
            cfg = c.read_all()
            self.assertEqual((cfg.long, cfg.extras.mode_idle_s), (cc.LongFlicks(), 10))
            for idle in (0, 1, 45, 120):
                cfg.long, cfg.extras.mode_idle_s = long_flicks(), idle
                c.write_all(cfg)
                c.reload_eeprom()
                self.assertEqual(c.read_all(), cfg)

    def test_older_or_smaller_firmware(self):
        for kw in ({"modes": False}, {"full": False}):
            dev, c, tel = client(**kw)
            self.assertFalse(tel.has_long)
            cfg = c.read_all()
            self.assertIsNone(cfg.long)
            self.assertNotIn("long", cfg.to_file())
            self.assertEqual("mode_idle_s" in cfg.to_file()["extras"], kw.get("modes", True))
            cfg.long = long_flicks()
            c.write_all(cfg)  # from a file: left out, no error
            with self.assertRaises(DeviceRejected):
                c.write_long(cfg.long)

    def test_any_button_ends_gestures(self):
        dev, c, tel = client()
        self.assertTrue(tel.has_button_end)
        cfg = c.read_all()
        self.assertFalse(cfg.extras.button_ends_gestures)
        cfg.extras.button_ends_gestures = True
        c.write_all(cfg)
        c.reload_eeprom()
        self.assertEqual(c.read_all(), cfg)
        self.assertTrue(cc.CustomFwConfig.from_dict(cfg.to_file()).extras.button_ends_gestures)
        self.assertTrue(cfg.extras.end_on_keypress is cfg.extras.wiggle_toggle is False)
        dev.button_end = False  # older firmware: not in its files, so a file doesn't switch it off elsewhere
        self.assertFalse(c.probe_telemetry().has_button_end)
        self.assertNotIn("button_ends_gestures", c.read_all().to_file()["extras"])

    def test_vertical_speed_and_averaged_speed(self):
        dev, c, tel = client()
        self.assertTrue(tel.has_pointer_extras)
        cfg = c.read_all()
        self.assertEqual((cfg.extras.vertical_pct, cfg.extras.accel_smooth_ms), (100, 0))
        cfg.extras.vertical_pct, cfg.extras.accel_smooth_ms = 70, 15
        c.write_all(cfg)
        c.reload_eeprom()
        self.assertEqual(c.read_all(), cfg)
        self.assertEqual(cc.CustomFwConfig.from_dict(cfg.to_file()), cfg)
        broken = cc.ExtrasSettings.from_dict({"vertical_pct": 0, "accel_smooth_ms": 999})
        self.assertEqual((broken.vertical_pct, broken.accel_smooth_ms), (25, 100))
        dev.pointer_extras = False
        self.assertFalse(c.probe_telemetry().has_pointer_extras)
        self.assertNotIn("vertical_pct", c.read_all().to_file()["extras"])

    def test_button_events(self):
        dev, c, tel = client()
        self.assertTrue(tel.has_button_events)
        dev.simulate_button(1)
        self.assertIsNone(dev.read_event())  # nobody listens
        dev._events_until = float("inf")
        dev.simulate_button(1, cc.BUTTON_HOLD)
        ev = cc.parse_event(dev.read_event())
        self.assertEqual((ev.kind, ev.button, ev.layer, ev.what), (cc.EVT_BUTTON, 1, 0, cc.BUTTON_HOLD))
        dev.button_events = False
        self.assertFalse(c.probe_telemetry().has_button_events)

    def test_files(self):
        _dev, c, _tel = client()
        cfg = c.read_all()
        cfg.long, cfg.extras.mode_idle_s = long_flicks(), 0
        self.assertEqual(cc.CustomFwConfig.from_dict(cfg.to_file()), cfg)
        bad = cc.LongFlicks.from_dict({"limit": 99999, "keys": {"9": ["0"] * 8, "2": ["KC_A"], "1": ["KC_TRNS"] * 8, "x": 1}})
        self.assertEqual(bad, cc.LongFlicks(limit=cc.LONG_MAX))

    def test_numbers_match_the_firmware(self):
        core, more, events = ((HEADERS / n).read_text(encoding="utf-8") for n in ("ploopy_kde.h", "pk_more.h", "pk_events.h"))
        for text in ("#define PK_CAP3_MODES   0x%02X" % cc.CAP3_MODES, "VAL_LONG         = 0x%02X" % cc.VAL_LONG,
                     "#define RT_TARGET_BALL_MODE   0x%02X" % cc.RT_TARGET_BALL_MODE,
                     "#define PK_BALL_IDLE_DEFAULT_S %d" % cc.MODE_IDLE_DEFAULT_S):
            self.assertIn(text, core)
        self.assertIn("#define PK_CAP4_BUTTON_ENDS_GESTURES 0x%02X" % cc.CAP4_BUTTON_ENDS_GESTURES, core)
        for name in ("POINTER", "BUTTON_EVENTS"):
            text = core if name == "POINTER" else (Path(__file__).resolve().parents[2] / "firmware/common/pk_events.h").read_text(encoding="utf-8")
            self.assertIn("#define PK_CAP4_%s 0x%02X" % (name, getattr(cc, "CAP4_" + name)), " ".join(text.split()))
        self.assertIn("#define DS2_FLAG_BUTTON_ENDS_GESTURES 0x04", core)
        for name, value in (("DEFAULT", cc.LONG_DEFAULT), ("MIN", cc.LONG_MIN), ("MAX", cc.LONG_MAX)):
            self.assertIn(f"#define PK_LONG_{name} {value}\n", more)
        self.assertIn("PK_EVT_BALL_MODE     = 0x%02X" % cc.EVT_BALL_MODE, events)
        modes = core.split("enum pk_ball_mode {")[1].split("}")[0]
        self.assertEqual(re.findall(r"PK_(BALL_\w+)", modes),
                         ["BALL_POINTER", "BALL_DRAG_SCROLL", "BALL_DRAG_ACTION", "BALL_DRAG_ACTION_2", "BALL_ZOOM", "BALL_ZOOM_CMD", "BALL_KNOB"])
        self.assertEqual(cc.BALL_KNOB, 6)
        for i, name in enumerate(("DRAG_SCROLL", "DRAG_ACTION", "DRAG_ACTION_2", "ZOOM", "ZOOM_CMD")):
            self.assertRegex(core, rf"PKC_MODE_{name}, +/\* 0x{0x7E5E + i:04X}")
            self.assertEqual(kc.PLOOPY_CUSTOM_KEYCODES[0x7E5E + i][0], f"PKC_MODE_{name}")

    def test_events(self):
        dev, c, _tel = client()
        cfg = c.read_all()
        cfg.long = cc.LongFlicks(on=True, limit=150)
        cfg.long.keys[0][0] = 4
        c.write_all(cfg)
        c.request_events(10)
        dev._events.clear()
        dev.simulate_gesture([(60, 0, 0), (160, 0, 0)], fired=0)
        dev.simulate_gesture([(0, 160, 2)], fired=2)
        dev.simulate_ball_mode(cc.BALL_ZOOM)
        ev = [cc.parse_event(r) for r in dev._events]
        self.assertEqual((ev[0].long_from, ev[0].long_dirs), (150, frozenset({0})))
        self.assertEqual([e.is_long for e in ev[1:4]], [False, True, True])
        self.assertFalse(ev[6].is_long)  # no long action to the south
        self.assertEqual((ev[7].kind, ev[7].ball, ev[7].idle_s), (cc.EVT_BALL_MODE, cc.BALL_ZOOM, 10))


class ElsewhereTests(unittest.TestCase):
    def test_keys(self):
        for code in range(0x7E5E, 0x7E63):  # what a gesture could not do before
            self.assertIsNone(kc.gesture_tap_problem(code))
            self.assertIsNone(kc.wheel_turn_problem(code, True))
        codes = lambda **kw: {c for _n, c in kc.ploopy_mouse_items_for_model("nano2", True, **kw)}  # noqa: E731
        self.assertFalse(codes() & set(range(0x7E5E, 0x7E63)))
        self.assertEqual(codes(has_modes=True) & set(range(0x7E5E, 0x7E63)), {0x7E5E, 0x7E5F, 0x7E61, 0x7E62})
        self.assertIn(0x7E60, codes(has_modes=True, has_more=True))

    def test_a_flash(self):
        _dev, c, tel = client()
        cfg = c.read_all()
        cfg.long, cfg.extras.mode_idle_s = long_flicks(), 30
        c.write_all(cfg)
        kept = fs.KeptSettings(c.read_all(), tel)
        both = {"more_settings": True, "layer_gestures": True}
        self.assertEqual(fs.no_place_in_build(kept, both, current=True), ("", True))
        self.assertIn("long flicks", fs.no_place_in_build(kept, {"more_settings": True}, current=True)[0])
        gone, sure = fs.no_place_in_build(kept, both, built="2026-12-20")
        self.assertTrue(sure and "long flicks" in gone and "ball modes" in gone)
        _dev, new, tel2 = client()
        self.assertEqual(fs.put_back(kept, new, tel2), (True, ""))
        self.assertEqual(new.read_all().long, long_flicks())

    def test_swapping_layers(self):
        class P:
            keymap = [[0] * 16 for _ in range(8)]
            custom_config = cc.CustomFwConfig(long=long_flicks())
        P.custom_config.long.keys[1][1] = kc.QK_TO | 3
        swap_layers(P, 3, 1)
        self.assertEqual(P.custom_config.long.keys[1][7], kc.QK_MACRO + 2)
        self.assertEqual(P.custom_config.long.keys[3][1], kc.QK_TO | 1)
        self.assertEqual(P.custom_config.long.keys[0][1], 0)


import test_training_window as ttw  # noqa: E402
from kloopy import training_stats  # noqa: E402
from kloopy.training import LONG  # noqa: E402


class PageTests(ttw.WindowTests):
    MAIN = {"layer_gestures": True, "more_settings": True}

    def panel(self):
        self.win.show_page("gestures")
        return self.win.custom_fw_panel

    def test_choosing_long_actions(self):
        p = self.panel()
        self.assertFalse(p.long_box.isHidden())
        self.assertTrue(p.long_switch.isHidden())
        p.chk_long.setChecked(True)
        self.assertFalse(p.long_switch.isHidden())
        self.assertFalse(p.shows_long)
        short = list(self.main._keymap[0])
        p._long_group.button(1).click()
        p.select_gesture(2)
        self.win._apply_keycode_to_selected(0x7E5E)
        self.assertEqual(p.cfg.long.keys[0][2], 0x7E5E)
        self.assertEqual(self.main._keymap[0], short)  # the short ones stay
        self.win.layer_combo.setCurrentIndex(2)
        self.assertEqual(p.gesture_code(), 0)
        p.set_gesture(4, 0x7E45)  # needs holding: refused
        self.assertEqual(p.cfg.long.keys[2][4], 0)
        self.assertIn("long", p.dirty_parts())
        p.store(p.dirty_parts())
        c = cc.CustomChannelClient(self.main.xfer)
        c.probe_telemetry()
        c.reload_eeprom()
        now = c.read_long()
        self.assertEqual((now.on, now.keys[0][2]), (True, 0x7E5E))
        p.grab()
        p.chk_long.setChecked(False)
        self.assertFalse(p.shows_long)
        self.assertEqual(p.cfg.long.keys[0][2], 0x7E5E)  # switched off, not lost

    def test_the_training_finds_the_limit(self):
        dlg = self.open()
        for _ in range(4):
            training_stats.add(LONG, {"right": 10, "of": 10, "seconds": 1, "missed": [], "dpi": 900,
                                      "flicks": [[i % 2, 280 if i % 2 else 90 + i] for i in range(10)]})
        self.begin(dlg, LONG)
        while dlg.stack.currentWidget() is dlg.rings:
            self.far(dlg, 260 if min(dlg.flicks.right) >= 8 else 100)
            self.step(dlg, 1)
        self.assertFalse(dlg.btn_keep.isHidden())
        dlg.btn_keep.click()
        self.assertIn("Long flicks are on", dlg.lbl_text.text())
        dlg.reject()
        c = cc.CustomChannelClient(self.main.xfer)
        c.probe_telemetry()
        c.reload_eeprom()
        cfg = c.read_all()
        self.assertTrue(cfg.long.on and 100 < cfg.long.limit < 260)
        self.assertNotEqual(cfg.gestures.threshold, 240)


for _name in [n for n in dir(ttw.WindowTests) if n.startswith("test_") and n not in vars(PageTests)]:
    setattr(PageTests, _name, None)  # not a second time

if __name__ == "__main__":
    unittest.main()
