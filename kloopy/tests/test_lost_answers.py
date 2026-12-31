"""Lost answers, other programs' answers and cables pulled while writing: nothing may be lost or taken for
something else."""

import contextlib
import copy
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PyQt6.QtWidgets import QMessageBox

import safe_env  # noqa: E402,F401  before kloopy
from kloopy import app
from kloopy import hid_device as hd
from kloopy.custom_channel import VAL_LONG, VAL_TAPHOLD, VAL_WHEEL_LAYER, CustomChannelClient
from kloopy.devices import MODELS_BY_ID
from kloopy.hid_device import HidDeviceError
from kloopy.macros import MAX_DELAY_MS, MacroSlot, MacroStep, decode_buffer, encode_buffer
from kloopy.profiles import ProfileStore, load_layout_json
from test_hid_reply_matching import device_with, report
from test_reconnect import Case
from test_saving import KC_A, Base

APLUS, ADEPT = MODELS_BY_ID["aplus"], MODELS_BY_ID["adept"]
LOST = HidDeviceError("Timed out")


class Wire:
    """Behaves like a trackball at the level of USB packets. `lose` drops the first answer to each of these
    commands, `cut_after` pulls the cable after so many packets of macros."""

    def __init__(self, model=APLUS, lose=(), cut_after=None):
        self.mock = hd.MockPloopyDevice(model=model, layer_gestures=True)
        self.queue, self.lose, self.cut_after = [], set(lose), cut_after
        self.size = 600
        self.macros = bytearray(self.size)

    def drain(self):
        self.queue.clear()

    def close(self):
        pass

    def write(self, payload):
        b = bytearray(payload[1:])
        cmd = b[0]
        at = b[1] << 8 | b[2]
        if cmd == hd.CMD_GET_PROTOCOL_VERSION:
            b[1:3] = b"\0\x0c"
        elif cmd == hd.CMD_DYNAMIC_KEYMAP_GET_LAYER_COUNT:
            b[1] = 8
        elif cmd == hd.CMD_MACRO_GET_COUNT:
            b[1] = 16
        elif cmd == hd.CMD_MACRO_GET_BUFFER_SIZE:
            b[1:3] = self.size.to_bytes(2, "big")
        elif cmd == hd.CMD_MACRO_GET_BUFFER:
            b[4:4 + b[3]] = self.macros[at:at + b[3]]
        elif cmd == hd.CMD_MACRO_SET_BUFFER:
            if self.cut_after is not None:
                if not self.cut_after:
                    raise OSError("gone")
                self.cut_after -= 1
            self.macros[at:at + b[3]] = b[4:4 + b[3]]
        elif cmd == hd.CMD_CUSTOM_GET_VALUE:
            b = bytearray(self.mock.xfer(*b))
        if cmd in self.lose:
            self.lose.discard(cmd)
        else:
            self.queue.append(bytes(b))
        return len(payload)

    def read(self, _timeout, *_):
        return self.queue.pop(0) if self.queue else None


def found(path, model, serial=""):
    return hd.DiscoveredDevice(path, model, model.name, 1, 2, serial)


class ConnectTests(unittest.TestCase):
    def connect(self, wire, there, **kw):
        with mock.patch.object(hd, "list_connected_ploopy_devices", lambda: there), \
                mock.patch.object(hd, "_open_transport", lambda _path: wire):
            dev = hd.PloopyDevice("/dev/hidraw3", APLUS, timeout_s=0.01, **kw)
            dev.connect()
        return dev

    def test_answers_for_another_layer_or_slot_are_skipped(self):
        for value in (VAL_WHEEL_LAYER, VAL_TAPHOLD, VAL_LONG):
            for cmd in (hd.CMD_CUSTOM_GET_VALUE, hd.CMD_CUSTOM_SET_VALUE):
                dev = device_with([report(cmd, 0x50, value, 5, 1), report(cmd, 0x50, value, 0, 2)])
                self.assertEqual(dev.xfer(cmd, 0x50, value, 0)[4], 2)

    def test_one_lost_answer_changes_nothing(self):
        whole = self.connect(Wire(), [found("/dev/hidraw3", APLUS)])
        for cmd in (hd.CMD_GET_PROTOCOL_VERSION, hd.CMD_DYNAMIC_KEYMAP_GET_LAYER_COUNT, hd.CMD_MACRO_GET_COUNT,
                    hd.CMD_MACRO_GET_BUFFER_SIZE, hd.CMD_CUSTOM_GET_VALUE):
            dev = self.connect(Wire(lose=[cmd]), [found("/dev/hidraw3", APLUS)])
            self.assertEqual((dev.info, dev.model.cols), (whole.info, whole.model.cols))
        self.assertEqual(whole.info.macro_count, 16)

    def test_no_answer_is_not_ploopys_firmware(self):
        silent = CustomChannelClient(mock.Mock(side_effect=LOST))
        self.assertIsNone(silent.probe_telemetry())
        with self.assertRaises(HidDeviceError):
            silent.probe_telemetry(strict=True)
        refused = CustomChannelClient(mock.Mock(side_effect=hd.DeviceRejected("no")))
        self.assertIsNone(refused.probe_telemetry(strict=True))

    def test_another_model_at_the_same_address(self):
        other = found("/dev/hidraw3", ADEPT, "S2")
        for serial in ("", "S1"):
            with self.assertRaises(HidDeviceError):
                self.connect(Wire(ADEPT), [other], serial=serial)
        dev = self.connect(Wire(), [other, found("/dev/hidraw4", APLUS, "S1")])
        self.assertEqual(dev.device_path, "/dev/hidraw4")

    def test_the_other_one_of_the_same_model(self):
        with self.assertRaises(HidDeviceError):
            self.connect(Wire(), [found("/dev/hidraw3", APLUS, "S2")], serial="S1")

    def test_half_written_macros_are_not_played(self):
        there = [found("/dev/hidraw3", APLUS)]
        old, new = (encode_buffer([[MacroStep("text", c * 60)]], 600) for c in "ab")
        wire = Wire()
        dev = self.connect(wire, there)
        dev.write_macro_buffer(old)
        self.assertEqual((bytes(wire.macros[:len(old)]), wire.macros[-1]), (old, 0))
        wire.cut_after = 2
        with self.assertRaises(HidDeviceError):
            dev.write_macro_buffer(new)
        self.assertNotEqual(wire.macros[-1], 0)  # the firmware's sign for "don't play these"
        wire.cut_after = None
        self.connect(wire, there).write_macro_buffer(new)
        self.assertEqual((bytes(wire.macros[:len(new)]), wire.macros[-1]), (new, 0))
        full = bytes(range(1, 101)) * 6
        self.connect(wire, there).write_macro_buffer(full)
        self.assertEqual(bytes(wire.macros), full)


class DecodeTests(unittest.TestCase):
    def test_odd_bytes(self):
        self.assertEqual(decode_buffer(b"\x01\x04\xb2|\0", 1)[0][0], MacroStep("delay", 0))
        self.assertEqual(decode_buffer(b"\x01\x0499999999999|\0", 1)[0][0], MacroStep("delay", MAX_DELAY_MS))


class WindowTests(Base):
    def fill_macros(self):
        self.dev.write_macro_buffer(encode_buffer([[MacroStep("text", f"m{i}")] for i in range(16)], 3907))
        return bytes(self.dev._macro_buf)

    def test_unreadable_macros_are_not_erased(self):
        good = self.fill_macros()
        with mock.patch.object(self.dev, "read_macros_raw", side_effect=LOST):
            self.win.reconnect_device()
            self.assertIsNone(self.win._snapshot().profile.macros)
            with self.assertRaises(HidDeviceError):
                self.win._write_macros([])
            self.win._backup_and_push_undo("x")
            self.win._undo()
        self.assertEqual(bytes(self.dev._macro_buf), good)
        # readable again: read before anything is written
        self.assertEqual(len(self.win._snapshot().profile.macros), 16)
        self.assertEqual(self.win.macro_editor.saved_slots()[3].steps, [MacroStep("text", "m3")])

    def test_settings_changed_on_the_trackball_stay(self):
        hw = self.client.read_hardware()
        before, sniper = hw.active_dpi_index, hw.sniper_dpi
        hw.active_dpi_index = 3
        self.client.write_hardware(hw)
        self.panel.spn_sniper_dpi.setValue(350)
        self.ticks(4)
        now = self.client.read_hardware()
        self.assertEqual((now.active_dpi_index, now.sniper_dpi), (3, 350))
        self.assertNotEqual(before, 3)
        self.assertEqual(self.panel.cmb_active_dpi.currentIndex(), 3)
        self.assertFalse(self.panel.is_dirty())
        stored = len(self.stored)
        self.ticks(4)
        self.assertEqual(len(self.stored), stored)
        self.win._undo()
        now = self.client.read_hardware()
        self.assertEqual((now.active_dpi_index, now.sniper_dpi), (3, sniper))

    def test_a_failed_button_isnt_shown_as_stored(self):
        old = self.key(0, 4)
        with mock.patch.object(self.dev, "set_keycode", side_effect=LOST):
            self.win._write_single_keycode(0, 4, KC_A)
        self.assertEqual((self.win.keymap[0][4], self.key(0, 4)), (old, old))
        self.warning.assert_called_once()

    def test_a_partly_written_button_map(self):
        real, left = self.dev.set_keycode, [3]

        def some(layer, col, kc, row=0):
            left[0] -= 1
            if left[0] < 0:
                raise LOST
            real(layer, col, kc, row)

        def whole(keymap):
            for li, r in enumerate(keymap):
                for ci, kc in enumerate(r):
                    some(li, ci, kc)

        new = copy.deepcopy(self.win.keymap)
        new[0] = [KC_A] * len(new[0])
        with mock.patch.object(self.dev, "set_keymap", whole):
            self.assertFalse(self.win._write_full_keymap(new))
        self.assertEqual(self.win.keymap, self.dev.get_keymap())
        self.assertEqual(self.win.keymap[0].count(KC_A), 3)

    def test_led_idle_time_is_never_cut_to_never(self):
        self.panel.spn_led_idle.setValue(5)
        self.ticks(4)
        self.assertEqual(self.client.read_leds().idle_timeout_sec, 10)
        self.panel.spn_led_idle.editingFinished.emit()
        self.assertEqual(self.panel.spn_led_idle.value(), 10)
        self.assertFalse(self.panel.is_dirty())

    def test_reset_without_an_answer(self):
        self.panel.spn_sniper_dpi.setValue(777)
        self.ticks(4)
        self.answers = [QMessageBox.StandardButton.Yes]
        with mock.patch.object(self.client, "read_all", side_effect=LOST):
            self.panel._reset_defaults()
        self.assertEqual(self.panel.spn_sniper_dpi.value(), self.client.read_hardware().sniper_dpi)
        self.win._undo()
        self.assertEqual(self.win.custom_fw_panel.client.read_hardware().sniper_dpi, 777)


class CommandLineTests(unittest.TestCase):
    def test_the_exported_file_brings_the_settings_back(self):
        """What flash-firmware.sh saves first and tells the user to import."""
        dev = hd.MockPloopyDevice(model=APLUS)
        client = CustomChannelClient(dev.xfer)
        client.probe_telemetry()
        hw = client.read_hardware()
        hw.sniper_dpi = 350
        client.write_hardware(hw)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(app, "_open_cli_device", lambda _id: dev), \
                mock.patch.object(app, "ProfileStore", lambda: ProfileStore(Path(tmp) / "kept")), \
                mock.patch.object(app, "MacroNames") as names, contextlib.redirect_stdout(io.StringIO()):
            names.return_value.get.return_value = {}
            path = Path(tmp) / "mine.json"
            self.assertEqual(app.run_cli_export(path), 0)
            hw.sniper_dpi = 700
            client.write_hardware(hw)
            self.assertEqual(app.run_cli_import(path), 0)
            self.assertEqual(client.read_hardware().sniper_dpi, 350)
            kept = next((Path(tmp) / "kept").rglob("backup_*.json"))
            self.assertEqual(load_layout_json(kept).custom_config.hardware.sniper_dpi, 700)


class PulledCableTests(Case):
    def test_an_interrupted_macro_can_be_saved_again(self):
        ed, dev = self.win.macro_editor, self.dev
        self.win._write_macros([MacroSlot("", [MacroStep("text", "a" * 60)])] + [MacroSlot() for _ in range(15)])
        ed._slots[0].steps = [MacroStep("text", "b" * 60)]

        def half(data):
            dev._macro_buf[:28] = data[:28]
            self.unplug()
            raise LOST

        with mock.patch.object(QMessageBox, "warning"), mock.patch.object(dev, "write_macro_buffer", half):
            self.assertFalse(ed.save_to_device())
        dev.plugged = True
        self.tick()
        self.assertTrue(dev.connected and ed.is_dirty())
        self.assertTrue(ed.save_to_device())
        self.assertEqual(decode_buffer(dev.read_macros_raw(16), 16)[0], [MacroStep("text", "b" * 60)])


if __name__ == "__main__":
    unittest.main()
