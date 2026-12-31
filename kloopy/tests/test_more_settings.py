"""Build option "More settings memory": protocol, profiles, and the actions it adds."""
import re
import unittest
from pathlib import Path

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import custom_channel as cc
from kloopy.devices import MODEL_ADEPT, MODEL_APLUS
from kloopy.hid_device import MockPloopyDevice
from kloopy.keycodes import ploopy_mouse_items_for_model

HEADERS = Path(__file__).resolve().parents[2] / "firmware" / "common"


def client(**kw):
    dev = MockPloopyDevice(model=kw.pop("model", MODEL_APLUS), **kw)
    c = cc.CustomChannelClient(dev.xfer)
    return c, c.probe_telemetry()


class MoreSettingsTests(unittest.TestCase):
    def test_read_write(self):
        c, tel = client(more_settings=True)
        self.assertTrue(tel.has_more and c.has_more)
        cfg = c.read_all()
        self.assertEqual(cfg.more, cc.MoreSettings())  # the firmware's defaults are the app's
        cfg.more = cc.MoreSettings([0x04, 0x0106, 0, 0x7700], 90, 300, 50, [2, 7])
        c.write_all(cfg)
        self.assertEqual(c.read_all().more, cfg.more)
        back = cc.CustomFwConfig.from_dict(cfg.to_dict())
        self.assertEqual(back.more, cfg.more)

    def test_other_firmware(self):
        c, tel = client()
        self.assertFalse(tel.has_more)
        cfg = c.read_all()
        self.assertIsNone(cfg.more)
        self.assertNotIn("more", cfg.to_dict())
        cfg.more = cc.MoreSettings()
        c.write_all(cfg)  # a profile from the bigger firmware: ignored, no error

    def test_files_are_checked(self):
        m = cc.MoreSettings.from_dict({"gesture_layers": [0, 3, 3, 9, "x"], "dragact2_step": 1, "dragact_pause_ms": 99999})
        self.assertEqual((m.gesture_layers, m.dragact2_step, m.dragact_pause_ms), ([3], 5, 2550))

    def test_actions_offered(self):
        def codes(**kw):
            return {code for _l, code in ploopy_mouse_items_for_model("adept", **kw)}
        new, second = {0x7E57, 0x7E58, 0x7E59, 0x7E5A}, 0x7E5B
        self.assertFalse(codes(has_custom_fw=True) & (new | {second}))
        self.assertTrue(new <= codes(has_custom_fw=True, has_ball_keys=True))
        self.assertIn(second, codes(has_custom_fw=True, has_ball_keys=True, has_more=True))
        _c, tel = client(model=MODEL_ADEPT)
        self.assertTrue(tel.has_ball_keys)

    def test_learning(self):
        c, _tel = client()
        self.assertFalse(c.set_learning(cc.AUTO_LEARN))  # no guide is listening
        c.request_events(10)
        self.assertTrue(c.set_learning(cc.AUTO_PRACTICE))
        self.assertTrue(c.set_learning(cc.AUTO_OFF))
        self.assertFalse(c.set_learning(cc.AUTO_ON))  # only the button does that

    def test_numbers_match_the_firmware(self):
        core = (HEADERS / "ploopy_kde.h").read_text(encoding="utf-8")
        more = (HEADERS / "pk_more.h").read_text(encoding="utf-8")
        self.assertIn("#define PK_CAP3_BALL_KEYS 0x%02X" % cc.CAP3_BALL_KEYS, core)
        self.assertIn("#define PK_CAP3_MORE 0x%02X" % cc.CAP3_MORE, more)
        self.assertIn("VAL_MORE         = 0x%02X" % cc.VAL_MORE, core)
        self.assertIn("#define RT_TARGET_GESTURES    0x%02X" % cc.RT_TARGET_GESTURES, core)
        modes = (HEADERS / "pk_gestures.h").read_text(encoding="utf-8").split("typedef enum {")[1].split("}")[0]
        self.assertEqual(re.findall(r"PK_GESTURE_(AUTO_[A-Z]+)", modes),
                         ["AUTO_OFF", "AUTO_ON", "AUTO_ONCE", "AUTO_LEARN", "AUTO_PRACTICE"])
        self.assertEqual((cc.AUTO_LEARN, cc.AUTO_PRACTICE), (3, 4))
        for name, code in (("PKC_GESTURE_LOCK", 0x7E57), ("PKC_ZOOM_CMD", 0x7E5A), ("PKC_DRAG_ACTION_2", 0x7E5B)):
            self.assertRegex(core, rf"{name}, +/\* 0x{code:04X}")


if __name__ == "__main__":
    unittest.main()
