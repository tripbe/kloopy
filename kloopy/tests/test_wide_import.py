"""Profiles with gestures per layer, read for firmware with and without cells for them."""

import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kloopy import app
from kloopy.devices import MODEL_ADEPT, with_gesture_cells
from kloopy.hid_device import MockPloopyDevice
from kloopy.profiles import Profile, ProfileStore, load_layout_json, save_layout_json

WIDE = with_gesture_cells(MODEL_ADEPT)
COPY = 0x0106


class WideImportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def file(self, layers=(0, 4)):
        rows = [[0x00D1] * MODEL_ADEPT.cols + [COPY if i in layers else 0x0001] * 8 for i in range(8)]
        return save_layout_json(self.dir / "wide.json", Profile(name="w", keymap=rows, layer_names=[str(i) for i in range(8)],
                                                               device="adept"))

    def test_says_which_gestures_are_left_out(self):
        p = load_layout_json(self.file(), expected_model=MODEL_ADEPT)
        self.assertEqual(len(p.keymap[0]), MODEL_ADEPT.cols)
        self.assertEqual(len(p.import_notes), 1)
        self.assertIn("gestures of layers 0, 4 were left out", p.import_notes[0])
        self.assertIn("gestures of layer 4 were", load_layout_json(self.file((4,)), MODEL_ADEPT).import_notes[0])

    def test_quiet_when_nothing_is_lost(self):
        self.assertEqual(load_layout_json(self.file(()), MODEL_ADEPT).import_notes, [])
        p = load_layout_json(self.file(), expected_model=WIDE)
        self.assertEqual((p.import_notes, p.keymap[4][-1]), ([], COPY))

    def run_cli(self, path, model):
        dev = MockPloopyDevice(model=model)
        out = io.StringIO()
        with mock.patch.object(app, "_open_cli_device", return_value=dev), \
                mock.patch.object(app, "ProfileStore", lambda: ProfileStore(base_dir=self.dir / "store")), \
                mock.patch.object(app, "MacroNames"), \
                contextlib.redirect_stderr(out), contextlib.redirect_stdout(io.StringIO()):
            app.MacroNames.return_value.get.return_value = {}
            before = MockPloopyDevice(model=model)
            before.connect()
            code = app.run_cli_import(path, device_id="adept")
        dev.connect()
        return code, dev.get_keymap(), before.get_keymap(), out.getvalue()

    def test_command_line_keeps_them_when_the_firmware_has_cells(self):
        code, now, _before, err = self.run_cli(self.file(), WIDE)
        self.assertEqual((code, now[4][-1], err), (0, COPY, ""))

    def test_command_line_says_what_is_left_out(self):
        code, now, _before, err = self.run_cli(self.file(), MODEL_ADEPT)
        self.assertEqual((code, len(now[0])), (0, MODEL_ADEPT.cols))
        self.assertIn("were left out", err)

    def test_command_line_refuses_a_layer_file(self):
        path = self.dir / "layer.json"
        save_layout_json(path, Profile(name="l", keymap=[[0x00D2] * MODEL_ADEPT.cols], layer_names=["x"],
                                       device="adept", layer_indices=[5]))
        code, now, before, err = self.run_cli(path, MODEL_ADEPT)
        self.assertEqual((code, now), (1, before))
        self.assertIn("single layers", err)


if __name__ == "__main__":
    unittest.main()
