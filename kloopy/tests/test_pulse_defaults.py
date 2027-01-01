"""The LED pulse starts as the firmware has it: nowhere. Choosing a style then ticks two places."""

import copy
import re
import unittest
from pathlib import Path

import safe_env  # noqa: F401  before kloopy
from test_saving import Base

from kloopy import custom_channel as cc

FIRMWARE = Path(__file__).resolve().parents[2] / "firmware" / "common"


class DefaultsTests(unittest.TestCase):
    def test_the_same_as_the_firmware(self):
        leds = cc.LedSettings()
        self.assertEqual((leds.pulse_style, leds.pulse_drag_scroll, leds.pulse_gesture, leds.pulse_layers, leds.pulse_sniper),
                         ("off", False, False, False, False))
        self.assertEqual(cc.pulse_byte(leds), 0)
        source = "".join(p.read_text(encoding="utf-8") for p in sorted(FIRMWARE.glob("*.c")))
        defaults = source.split("void pk_set_factory_defaults(void)")[1].split("\n}\n")[0]
        self.assertIn("memset(&ext_cfg, 0, sizeof(ext_cfg))", re.sub(r"\s+", " ", defaults))
        self.assertNotIn("led_pulse", defaults)  # so it stays 0 there

    def test_an_older_file_keeps_what_it_meant(self):
        d = cc.LedSettings(pulse_style="breathe").to_dict()
        for key in ("drag_scroll", "sniper"):
            del d["pulse"][key]
        back = cc.LedSettings.from_dict(d)
        self.assertTrue(back.pulse_drag_scroll and back.pulse_sniper)
        said = cc.LedSettings.from_dict(cc.LedSettings(pulse_style="breathe").to_dict())
        self.assertFalse(said.pulse_drag_scroll or said.pulse_sniper)


class PageTests(Base):
    def test_choosing_a_style_ticks_two_places(self):
        panel = self.panel
        self.assertFalse(any(c.isChecked() for c in panel._pulse_checks))
        panel.cmb_led_pulse.setCurrentIndex(panel.cmb_led_pulse.findData("breathe"))
        self.assertEqual([c.isChecked() for c in panel._pulse_checks], [True, False, False, True])
        self.win._settle_settings()
        leds = self.client.read_all().leds
        self.assertEqual((leds.pulse_style, leds.pulse_drag_scroll, leds.pulse_sniper), ("breathe", True, True))

    def test_the_users_ticks_stay(self):
        panel = self.panel
        panel.cmb_led_pulse.setCurrentIndex(panel.cmb_led_pulse.findData("breathe"))
        panel.chk_pulse_drag.setChecked(False)
        panel.cmb_led_pulse.setCurrentIndex(panel.cmb_led_pulse.findData("laser"))
        self.assertEqual([c.isChecked() for c in panel._pulse_checks], [False, False, False, True])

    def test_loading_ticks_nothing(self):
        panel = self.panel
        cfg = copy.deepcopy(panel.cfg)
        cfg.leds.pulse_style = "laser"
        panel.load_config_into_ui(cfg)
        self.assertEqual(panel.cmb_led_pulse.currentData(), "laser")
        self.assertFalse(any(c.isChecked() for c in panel._pulse_checks))


if __name__ == "__main__":
    unittest.main()
