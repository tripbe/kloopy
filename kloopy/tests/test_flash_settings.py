"""What a flash resets comes back: the settings too, not only the button map and macros."""

import copy
import dataclasses
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from tests_support import patch_window, qt_app  # noqa: E402

from kloopy import build_dialog as bd  # noqa: E402
from kloopy import main_window as mw  # noqa: E402
from kloopy import firmware_builder as fb  # noqa: E402
from kloopy import firmware_log, firmware_manager, flash_settings  # noqa: E402
from kloopy.custom_channel import CAP5_MIDI, CustomChannelClient, CustomFwConfig, LiveTelemetry, MoreSettings, TapHoldSlot  # noqa: E402
from kloopy.devices import MODEL_APLUS  # noqa: E402
from kloopy.hid_device import HidDeviceError, MockPloopyDevice  # noqa: E402
from kloopy.flash_settings import KeptSettings, no_place_for, no_place_in_build, put_back  # noqa: E402
from kloopy.macros import MacroSlot, MacroStep  # noqa: E402
from kloopy.midi_controls import MidiControl, MidiControls  # noqa: E402
from kloopy.profiles import ProfileStore  # noqa: E402


class FlashSettingsTests(unittest.TestCase):
    def setUp(self):
        self.app = qt_app()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        for module in (firmware_log, firmware_manager):  # never the real settings folder
            p = mock.patch.object(module, "default_config_dir", lambda: self.tmp / "settings")
            p.start()
            self.addCleanup(p.stop)
        # not what is installed on this computer
        p = mock.patch.object(firmware_manager, "available_methods", return_value=[firmware_manager.METHOD_LOCAL])
        p.start()
        self.addCleanup(p.stop)
        self.dev = MockPloopyDevice(model=MODEL_APLUS, more_settings=True)
        client = CustomChannelClient(self.dev.xfer)
        client.probe_telemetry()
        cfg = client.read_all()
        cfg.hardware.sniper_dpi, cfg.hardware.sensor_angle_deg = 450, 170
        cfg.leds.brightness, cfg.leds.caps_color, cfg.leds.pulse_style = 90, True, "laser"
        cfg.wheels.vert_speed_div = 7
        cfg.gestures.auto_off_s = 9
        cfg.extras.straighten_pct = 40
        cfg.taphold[2] = TapHoldSlot(tap=4, hold=5, term_ms=200)
        cfg.more.gesture_layers, cfg.more.dragact2_step = [3], 33
        client.write_all(cfg)
        self.mine = client.read_all()
        self.dev.set_keycode(0, 0, 0x0005)
        self.win = mw.MainWindow(device=self.dev, store=ProfileStore(base_dir=self.tmp / "store"))
        self.addCleanup(self.win.close)
        self.win._write_macros([MacroSlot("Hi", [MacroStep("text", "hi")])])

    def window_args(self):
        with patch_window("PloopyDevice", MockPloopyDevice), \
                mock.patch.object(bd, "BuildFlashDialog") as made:
            self.win._build_flash_dialog = None  # the one before was a mock
            made.return_value.brings_settings.return_value = False
            self.win._open_build_flash_dialog()
        return made.call_args[1]

    def backup(self):
        """The callbacks of the firmware window, with the backup made."""
        args = self.window_args()
        with patch_window("PloopyDevice", MockPloopyDevice):
            self.file = Path(args["backup"]())
        return args

    def bootmagic(self):
        self.dev._init_mock_custom_channel()
        self.dev.reset_keymap()
        self.dev.write_macro_buffer(bytes(len(self.dev.read_macro_buffer())))

    def on_the_trackball(self):
        client = CustomChannelClient(self.dev.xfer)
        client.probe_telemetry()
        return client.read_all()

    def test_the_backup_holds_everything(self):
        self.backup()
        kept = self.win.profile_store.load_profile(self.file, expected_model=MODEL_APLUS)
        self.assertEqual(kept.custom_config.to_dict(), self.mine.to_dict())
        self.assertEqual((kept.keymap[0][0], kept.macros[0].name), (0x0005, "Hi"))

    def test_settings_reset_by_the_flash_come_back(self):
        args = self.backup()
        self.bootmagic()
        self.assertNotEqual(self.on_the_trackball(), self.mine)
        said = args["after_flash"](True)
        self.assertEqual(self.on_the_trackball(), self.mine)
        self.assertEqual(self.win.custom_fw_panel.collect_config_from_ui().to_dict(), self.mine.to_dict())
        self.assertFalse(self.win.custom_fw_panel.is_dirty())
        self.assertEqual(self.dev.get_keymap()[0][0], 0x0005)
        for words in ("Restored your button map", "Restored your macros", "Restored your settings"):
            self.assertIn(words, said)
        self.assertNotIn("NOT restored", said)

    def test_settings_that_stayed_are_not_written(self):
        args = self.backup()
        with mock.patch.object(CustomChannelClient, "write_all") as write:
            said = args["after_flash"](True)
        write.assert_not_called()
        self.assertNotIn("settings", said)

    def test_not_wanted_means_not_written(self):
        args = self.backup()
        self.bootmagic()
        reset = self.on_the_trackball()
        args["after_flash"](False)
        self.assertEqual(self.on_the_trackball(), reset)

    def test_back_to_firmware_without_the_extra_settings(self):
        args = self.backup()
        self.dev.more_settings = False
        with mock.patch.object(CustomChannelClient, "write_all") as write:  # the rest stayed
            said = args["after_flash"](True)
        write.assert_not_called()
        self.assertIn("no place for: second drag action, pauses and gesture layers.", said)
        self.bootmagic()
        said = args["after_flash"](True)
        want = copy.deepcopy(self.mine)
        want.more = None
        self.assertEqual(self.on_the_trackball(), want)
        self.assertIn("Restored your settings.", said)
        self.assertNotIn("NOT restored", said)

    def test_older_firmware_and_stock_firmware(self):
        args = self.backup()
        self.dev.build_date = ""  # no third capability byte
        self.dev.more_settings = False
        self.bootmagic()
        said = args["after_flash"](True)
        self.assertEqual(self.on_the_trackball().hardware, self.mine.hardware)
        self.assertIn("LED colours for Sniper and Caps Lock", said)
        self.dev.simulate_custom_firmware = False
        self.assertIn("have no place in this firmware", args["after_flash"](True))

    def test_a_new_setting_keeps_the_firmware_default(self):
        self.dev.more_settings = False
        self.win.reconnect_device()
        args = self.backup()
        self.dev.more_settings = True  # the new firmware has more than the old one had
        self.bootmagic()
        before = self.on_the_trackball().more
        said = args["after_flash"](True)
        self.assertEqual(self.on_the_trackball().more, before)
        self.assertNotIn("no place", said)

    def test_a_failure_is_said_and_the_buttons_still_come_back(self):
        args = self.backup()
        self.bootmagic()
        with mock.patch.object(CustomChannelClient, "write_all", side_effect=HidDeviceError("gone")):
            said = args["after_flash"](True)
        self.assertIn("Settings NOT restored (gone)", said)
        self.assertEqual(self.dev.get_keymap()[0][0], 0x0005)
        self.bootmagic()
        with mock.patch.object(CustomChannelClient, "write_leds"):  # taken, but not kept
            self.assertIn("Settings NOT restored: LED", args["after_flash"](True))

    def test_settings_that_cannot_be_read_stop_the_flash(self):
        args = self.window_args()
        with patch_window("PloopyDevice", MockPloopyDevice), \
                mock.patch.object(CustomChannelClient, "read_all", side_effect=HidDeviceError("no")):
            with self.assertRaises(HidDeviceError):
                args["backup"]()

    def dialog(self, connected):
        dlg = bd.BuildFlashDialog(MODEL_APLUS, lambda: "off", backup=lambda: "kept.json",
                                  can_backup=lambda: connected)
        self.addCleanup(dlg.deleteLater)
        return dlg

    def test_the_window_says_what_holding_a_button_does(self):
        dlg = self.dialog(True)
        self.assertTrue(dlg.lbl_no_backup.isHidden())
        self.assertTrue(dlg._backup_now())
        self.assertIn("Kloopy puts your buttons, macros and settings back", dlg._manual_boot_steps())
        dlg.chk_restore.setChecked(False)
        self.assertIn("they stay in the backup", dlg._manual_boot_steps())
        dlg = self.dialog(False)
        self.assertFalse(dlg.lbl_no_backup.isHidden())
        self.assertFalse(dlg.chk_restore.isChecked())
        self.assertTrue(dlg._backup_now())
        self.assertIn("settings will be lost", dlg._manual_boot_steps())

    # ---- before the flash: the check page ----
    MORE = "This firmware has no place for: second drag action, pauses and gesture layers. They stay in the backup."
    GENERAL = "Settings that the new firmware doesn't have stay in the backup."

    def said_before(self, choose, read=None, connected=True):
        """The sentence on the check page after choose(dialog)."""
        read = read or self.window_args()["read_settings"]
        dlg = bd.BuildFlashDialog(MODEL_APLUS, lambda: "off", backup=lambda: "kept.json",
                                  can_backup=lambda: connected, read_settings=read)
        self.addCleanup(dlg.deleteLater)
        choose(dlg)
        self.assertTrue(dlg.lbl_no_place.isHidden())  # the page is there first
        self.app.processEvents()
        return "" if dlg.lbl_no_place.isHidden() else dlg.lbl_no_place.text()

    def ready(self, variant):
        def choose(dlg):
            dlg.cmb_variant.setCurrentIndex(dlg.cmb_variant.findData(variant))
            dlg.check_file(str(dlg._prebuilt))
        return choose

    def set_more(self, more):
        client = CustomChannelClient(self.dev.xfer)
        client.probe_telemetry()
        client.write_more(more)

    def test_the_check_page_names_what_will_be_lost(self):
        self.assertIn(self.MORE, self.said_before(self.ready("standard")))
        self.assertNotIn("second drag", self.said_before(self.ready("all-features")))
        self.set_more(MoreSettings())  # there, but not in use
        self.assertNotIn("second drag", self.said_before(self.ready("standard")))

    def build(self, **options):
        def choose(dlg):
            recipe = firmware_manager.Recipe("Mine", "aplus", options=dict(fb.default_options(), **options))
            with mock.patch.object(dlg, "current_recipe", return_value=recipe):
                dlg._check_build()
        return choose

    def test_an_own_build(self):
        self.assertEqual(self.said_before(self.build()), self.MORE)
        self.assertEqual(self.said_before(self.build(more_settings=True)), "")

    def test_midi_controls(self):
        def said(caps5):
            dev = MockPloopyDevice(model=MODEL_APLUS, more_settings=True)
            dev.connect()
            return dataclasses.replace(CustomChannelClient(dev.xfer).probe_telemetry(), caps5=caps5)
        kept = KeptSettings(CustomFwConfig(more=MoreSettings(), midi=MidiControls()), said(CAP5_MIDI))
        self.assertEqual(no_place_in_build(kept, {}), ("", True))  # there, but none set up
        kept.config.midi.slots[3] = MidiControl(name="Volume")
        self.assertEqual(no_place_in_build(kept, {"more_settings": True}), ("MIDI controls", True))
        self.assertEqual(no_place_in_build(kept, {"more_settings": True, "midi": True}), ("", True))
        self.assertEqual(no_place_for(kept, said(0)), "MIDI controls")
        self.assertEqual(no_place_for(kept, said(CAP5_MIDI)), "")

    def test_the_wheels_of_a_midi_knob(self):
        """Firmware with MIDI controls from before they came: the controls stay, these don't."""
        def client(**kw):
            dev = MockPloopyDevice(model=MODEL_APLUS, midi=True, **kw)
            dev.connect()
            c = CustomChannelClient(dev.xfer)
            return c, c.probe_telemetry()
        (old, tel), (new, now), (older, then) = client(), client(), client(knob_wheels=False)
        controls = MidiControls()
        controls.slots[0], controls.slots[1] = MidiControl(number=7), MidiControl(number=20)
        controls.wheels.pairs[0] = (1, None)
        old.write_midi(controls)
        kept, name = KeptSettings(old.read_all(), tel), "what the wheels turn with a MIDI knob"
        self.assertEqual((no_place_for(kept, now), no_place_for(kept, then)), ("", name))
        midi = {"more_settings": True, "midi": True}
        self.assertEqual(no_place_in_build(kept, midi, "2026-12-31 10:00"), (name, True))
        self.assertEqual(no_place_in_build(kept, midi, "2027-02-01 10:00"), ("", True))
        self.assertEqual(no_place_in_build(kept, midi, current=True), ("", True))
        self.assertEqual(no_place_in_build(kept, {"more_settings": True}, current=True), ("MIDI controls", True))
        self.assertEqual(put_back(kept, new, now), (True, ""))
        self.assertEqual(new.read_midi(), old.read_midi())
        self.assertEqual(put_back(kept, older, then), (True, ""))
        self.assertEqual(older.read_midi().slots, old.read_midi().slots)

    def test_midi_controls_are_put_back(self):
        old, new = (MockPloopyDevice(model=MODEL_APLUS, midi=True) for _ in range(2))
        clients = []
        for dev in (old, new):
            dev.connect()
            clients.append(CustomChannelClient(dev.xfer))
        tel = clients[0].probe_telemetry()
        controls = MidiControls()
        controls.slots[0], controls.slots[15] = MidiControl(number=7, name="Volume"), MidiControl("note", 10, 36)
        clients[0].write_midi(controls)
        kept = KeptSettings(clients[0].read_all(), tel)
        now = clients[1].probe_telemetry()
        self.assertEqual(put_back(kept, clients[1], now), (True, ""))
        self.assertEqual(clients[1].read_midi(), controls)
        self.assertEqual(put_back(kept, clients[1], now), (False, ""))

    def test_an_unknown_file_and_unreadable_settings(self):
        plain = fb.FirmwareFile(self.tmp / "x.uf2", "UF2", "00", None, True, True)
        plain.path.write_bytes(b"")

        def file(dlg, found=plain):
            with mock.patch.object(fb, "check_firmware_file", return_value=found), \
                    mock.patch.object(fb, "verify_prebuilt"):
                dlg.check_file(str(found.path))
        self.assertEqual(self.said_before(file), self.GENERAL)
        self.assertEqual(self.said_before(self.build(), read=mock.Mock(side_effect=HidDeviceError("no"))), self.GENERAL)
        self.assertEqual(self.said_before(file, read=lambda: None), "")  # not Kloopy's firmware now
        self.assertEqual(self.said_before(file, connected=False), "")  # the page says that everything is lost

    def test_older_firmware_by_its_day(self):
        kept = flash_settings.KeptSettings(self.mine, self.win.custom_fw_panel.telemetry)
        no_place = flash_settings.no_place_in_build
        everything = {"more_settings": True}
        self.assertEqual(no_place(kept, everything, "2026-12-28 10:00"), ("", True))
        self.assertEqual(no_place(kept, everything, current=True), ("", True))
        names, sure = no_place(kept, everything, "2026-12-23")
        self.assertTrue(sure)
        self.assertIn("LED colours for Sniper and Caps Lock", names)
        self.assertNotIn("LED pulse", names)  # that came on the 21st
        self.assertEqual(no_place(kept, everything, "2026-12-26"), ("", False))  # the day of auto_off_s
        self.assertEqual(no_place(kept, everything, ""), ("", False))  # nothing known: nothing named

    def test_every_later_setting_has_its_day(self):
        self.assertEqual(set(flash_settings._SINCE), set(flash_settings.LATER_SETTINGS.values()))
        for name in flash_settings._SINCE:
            self.assertTrue(hasattr(LiveTelemetry, name))

    # ---- gestures per layer ----
    def cells(self, on):
        """The trackball gets firmware with or without gestures per layer; its button map is reset."""
        new = MockPloopyDevice(model=MODEL_APLUS, layer_gestures=on)
        self.dev.layer_gestures, self.dev.model, self.dev.info = on, new.model, new.info
        self.dev.reset_keymap()

    def own_gestures(self):
        """Gestures of the user's own on layers 0, 4 and 5; nothing or the factory's on the others."""
        self.cells(True)
        first = self.dev.model.gesture_cells_col
        for layer, code in ((0, 0x0006), (2, 0x0000), (3, 0x0001), (4, 0x0007), (5, 0x0008)):
            self.dev.set_keycode(layer, first + 3, code)
        self.set_more(MoreSettings())
        self.win.reconnect_device()
        return first

    def test_gestures_per_layer_are_named_before_and_after(self):
        self.own_gestures()
        lost = "This firmware has no gestures per layer. The gestures of layers 4 and 5 "
        all_lost = lost.replace("layers 4", "layers 0, 4")
        self.assertIn(lost + "stay in the backup.", self.said_before(self.build()))
        self.assertEqual(self.said_before(self.build(layer_gestures=True, more_settings=True)), "")
        self.assertIn(lost, self.said_before(self.build(more_settings=True)))
        args = self.backup()
        self.assertNotIn("gestures per layer", args["after_flash"](True))  # the same firmware
        self.cells(False)
        said = args["after_flash"](True)
        self.assertIn(lost + "are in the pre_flash backup.", said)
        # layer 0's are now the set for all layers
        client = CustomChannelClient(self.dev.xfer)
        client.probe_telemetry()
        self.assertEqual(client.read_all().gestures.keycodes[3], 0x0006)
        self.dev.simulate_custom_firmware = False
        self.assertIn(all_lost, args["after_flash"](True))

    def test_gestures_move_into_layer_0(self):
        """The Nano 2, 2026-12-27: from one set for all layers to gestures per layer, everything reset."""
        client = CustomChannelClient(self.dev.xfer)
        client.probe_telemetry()
        cfg = client.read_all()
        cfg.gestures.keycodes = mine = [0x0800 + i for i in range(8)]
        client.write_all(cfg)
        args = self.backup()
        self.cells(True)
        self.dev._init_mock_custom_channel()
        self.assertIn("Restored your button map", args["after_flash"](True))
        first = self.dev.model.gesture_cells_col
        rows = self.dev.get_keymap()
        self.assertEqual((rows[0][first:], rows[1][first:]), (mine, [0x0001] * 8))

    def test_factory_gestures_are_not_worth_a_word(self):
        self.cells(True)
        self.win.reconnect_device()
        self.set_more(MoreSettings())
        self.assertEqual(self.said_before(self.build()), "")
        self.dev.set_keycode(4, self.dev.model.gesture_cells_col, 0x0007)
        self.assertIn("The gestures of layer 4 stay", self.said_before(self.build()))

    def test_the_backup_brings_the_gestures_back(self):
        first = self.own_gestures()
        mine = self.dev.get_keymap()
        args = self.backup()
        self.cells(False)
        args["after_flash"](True)
        self.assertEqual(len(self.dev.get_keymap()[0]), MODEL_APLUS.cols)
        narrow = self.win.profile_store.load_profile(self.file, expected_model=self.win.model)
        self.assertTrue(any("gestures per layer" in n for n in narrow.import_notes))
        self.cells(True)
        self.win.reconnect_device()
        again = self.win.profile_store.load_profile(self.file, expected_model=self.win.model)
        self.assertEqual(again.import_notes, [])
        self.win._load_and_apply_profile(self.file)
        self.assertEqual(self.dev.get_keymap(), mine)
        self.assertEqual(self.dev.get_keymap()[4][first + 3], 0x0007)


if __name__ == "__main__":
    unittest.main()
