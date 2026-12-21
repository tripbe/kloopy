"""LED fade and pulse: capability bits, round trips, profile keys, Custom Firmware tab."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from kloopy import custom_channel as cc  # noqa: E402
from kloopy.devices import MODEL_APLUS, MODEL_NANO2  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402


class LedFadeProtocolTests(unittest.TestCase):
    def test_capability_only_on_the_aplus(self):
        tel = cc.CustomChannelClient(MockPloopyDevice(model=MODEL_APLUS).xfer).probe_telemetry()
        self.assertTrue(tel.has_led_fade)
        tel = cc.CustomChannelClient(MockPloopyDevice(model=MODEL_NANO2).xfer).probe_telemetry()
        self.assertFalse(tel.has_led_fade)

    def test_older_firmware_has_no_fade(self):
        dev = MockPloopyDevice(model=MODEL_APLUS)
        dev.led_fade_supported = False
        self.assertFalse(cc.CustomChannelClient(dev.xfer).probe_telemetry().has_led_fade)

    def test_flag_round_trip(self):
        client = cc.CustomChannelClient(MockPloopyDevice(model=MODEL_APLUS).xfer)
        client.probe_telemetry()
        for fade in (False, True):
            leds = client.read_leds()
            leds.fade = fade
            client.write_leds(leds)
            back = client.read_leds()
            self.assertEqual(back.fade, fade)
            self.assertTrue(back.enabled)  # the other flag bits stay as they were

    def test_profile_key(self):
        self.assertTrue(cc.LedSettings.from_dict({}).fade)  # profiles from before 0.3.3
        self.assertFalse(cc.LedSettings.from_dict({"fade": False}).fade)
        self.assertEqual(cc.LedSettings(fade=False).to_dict()["fade"], False)


class LedFadeTabTests(unittest.TestCase):
    def setUp(self):
        from PyQt6.QtWidgets import QApplication
        self.app = QApplication.instance() or QApplication([])

    def _panel(self, supported=True):
        from kloopy.custom_tabs import CustomFirmwarePanel
        dev = MockPloopyDevice(model=MODEL_APLUS)
        dev.led_fade_supported = supported
        dev.connect()
        panel = CustomFirmwarePanel()
        self.assertTrue(panel.attach_client(cc.CustomChannelClient(dev.xfer), True, False,
                                            model_id="aplus"))
        return panel

    def test_checkbox_follows_capability(self):
        self.assertFalse(self._panel(True).chk_led_fade.isHidden())
        self.assertTrue(self._panel(False).chk_led_fade.isHidden())

    def test_checkbox_writes_the_setting(self):
        panel = self._panel(True)
        panel.chk_led_fade.setChecked(False)
        panel.collect_config_from_ui()
        self.assertFalse(panel.cfg.leds.fade)

    def test_hidden_checkbox_keeps_the_firmware_bit(self):
        panel = self._panel(False)
        before = panel.cfg.leds.fade
        panel.chk_led_fade.setChecked(not before)
        panel.collect_config_from_ui()
        self.assertEqual(panel.cfg.leds.fade, before)



class LedPulseTests(unittest.TestCase):
    def setUp(self):
        from PyQt6.QtWidgets import QApplication
        self.app = QApplication.instance() or QApplication([])

    def test_capability(self):
        self.assertTrue(cc.CustomChannelClient(MockPloopyDevice(model=MODEL_APLUS).xfer)
                        .probe_telemetry().has_led_pulse)
        dev = MockPloopyDevice(model=MODEL_APLUS)
        dev.led_fade_supported = False
        self.assertFalse(cc.CustomChannelClient(dev.xfer).probe_telemetry().has_led_pulse)

    def test_byte_matches_firmware_bits(self):
        l = cc.LedSettings(pulse_style="laser", pulse_drag_scroll=True, pulse_gesture=True,
                           pulse_layers=False, pulse_sniper=False)
        self.assertEqual(cc.pulse_byte(l), 0x02 | 0x04 | 0x08)
        self.assertEqual(cc.pulse_byte(cc.LedSettings(pulse_style="breathe", pulse_drag_scroll=False,
                                                      pulse_sniper=False, pulse_layers=True)), 0x11)
        self.assertEqual(cc.pulse_byte(cc.LedSettings(pulse_style="bogus")) & 0x03, 0)

    def test_round_trip(self):
        client = cc.CustomChannelClient(MockPloopyDevice(model=MODEL_APLUS).xfer)
        client.probe_telemetry()
        leds = client.read_leds()
        leds.pulse_style, leds.pulse_layers, leds.pulse_sniper = "breathe", True, False
        client.write_leds(leds)
        back = client.read_leds()
        self.assertEqual((back.pulse_style, back.pulse_layers, back.pulse_sniper),
                         ("breathe", True, False))
        self.assertEqual(back.layer_hs, leds.layer_hs)  # the colours are untouched

    def test_profile(self):
        self.assertEqual(cc.LedSettings.from_dict({}).pulse_style, "off")
        d = cc.LedSettings(pulse_style="laser", pulse_gesture=True).to_dict()
        back = cc.LedSettings.from_dict(d)
        self.assertEqual((back.pulse_style, back.pulse_gesture), ("laser", True))
        self.assertEqual(cc.LedSettings.from_dict({"pulse": {"style": "strobe"}}).pulse_style, "off")

    def test_tab(self):
        from kloopy.custom_tabs import CustomFirmwarePanel
        for supported in (True, False):
            dev = MockPloopyDevice(model=MODEL_APLUS)
            dev.led_fade_supported = supported
            dev.connect()
            panel = CustomFirmwarePanel()
            panel.attach_client(cc.CustomChannelClient(dev.xfer), True, False, model_id="aplus")
            self.assertEqual(panel.pulse_box.isHidden(), not supported)
            before = panel.cfg.leds.pulse_style
            panel.cmb_led_pulse.setCurrentIndex(panel.cmb_led_pulse.findData("laser"))
            self.assertTrue(panel.chk_pulse_drag.isEnabled())
            panel.collect_config_from_ui()
            self.assertEqual(panel.cfg.leds.pulse_style, "laser" if supported else before)
            panel.cmb_led_pulse.setCurrentIndex(0)
            self.assertFalse(panel.chk_pulse_drag.isEnabled())


if __name__ == "__main__":
    unittest.main()
