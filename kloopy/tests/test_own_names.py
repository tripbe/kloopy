"""Names of layers, macros and actions per layer: kept per trackball, starting from those of its model."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import safe_env  # noqa: E402,F401  before kloopy
from tests_support import qt_app

from kloopy import own_names  # noqa: E402
from kloopy.devices import MODEL_ADEPT  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402
from kloopy.macros import MacroNames, load_layer_action_names, save_layer_action_names  # noqa: E402
from kloopy.main_window import MainWindow  # noqa: E402
from kloopy.own_names import OwnNames  # noqa: E402
from kloopy.profiles import ProfileStore  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.layers = MacroNames(self.base, "layer_names.json")


class StoreTests(Base):
    def test_starts_with_the_models_names(self):
        self.layers.set("adept", {3: "Video"})
        self.assertEqual(self.layers.get("adept", "S1"), {3: "Video"})
        self.layers.set("adept", {3: "Music"}, "S1")
        self.assertEqual([self.layers.get("adept", s) for s in ("S1", "S2", "", None)],
                         [{3: "Music"}] + [{3: "Video"}] * 3)

    def test_removing_the_last_one_does_not_bring_the_models_back(self):
        self.layers.set("adept", {3: "Video"})
        self.layers.set("adept", {}, "S1")
        self.assertEqual(self.layers.get("adept", "S1"), {})

    def test_the_first_own_action_name_takes_the_other_layers_along(self):
        save_layer_action_names("adept", 1, {4: "One"}, self.base)
        save_layer_action_names("adept", 2, {5: "Two"}, self.base)
        save_layer_action_names("adept", 2, {}, self.base, "S1")
        self.assertEqual(load_layer_action_names("adept", self.base, "S1"), {1: {4: "One"}})
        save_layer_action_names("adept", 1, {}, self.base, "S1")
        self.assertEqual(load_layer_action_names("adept", self.base, "S1"), {})
        self.assertEqual(load_layer_action_names("adept", self.base, "S2"), {1: {4: "One"}, 2: {5: "Two"}})

    def test_handing_on_and_back(self):
        old = OwnNames({1: "Old"}, {0: "Sig"}, {4: {5: "Five"}})
        new = OwnNames({2: "New"}, {}, {3: {6: "Six"}})
        own_names.write(old, "adept", "S2", self.base)
        own_names.write(new, "adept", "S1", self.base)
        before = own_names.read("adept", "S2", self.base)
        own_names.write(own_names.read("adept", "S1", self.base), "adept", "S2", self.base)
        self.assertEqual(load_layer_action_names("adept", self.base, "S2"), {3: {6: "Six"}})
        self.assertEqual(self.layers.get("adept", "S2"), {2: "New"})
        self.assertEqual(MacroNames(self.base).get("adept", "S2"), {})
        own_names.write(before, "adept", "S2", self.base)
        self.assertEqual(load_layer_action_names("adept", self.base, "S2"), {4: {5: "Five"}})
        self.assertEqual(MacroNames(self.base).get("adept", "S2"), {0: "Sig"})

    def test_without_a_serial_number_the_models_names_stay(self):
        self.layers.set("adept", {3: "Video"})
        own_names.write(OwnNames({1: "X"}), "adept", "", self.base)
        self.assertEqual(self.layers.get("adept"), {3: "Video"})


class WindowTests(Base):
    def setUp(self):
        super().setUp()
        self.app = qt_app()
        self.serial = "S1"
        p = mock.patch.object(MainWindow, "_look_up_serial", lambda _w: self.serial)
        p.start()
        self.addCleanup(p.stop)
        self.layers.set("adept", {3: "Video"})
        self.win = MainWindow(device=MockPloopyDevice(model=MODEL_ADEPT), store=ProfileStore(self.base))
        self.addCleanup(self.win.close)

    def connect(self, serial):
        self.serial = serial
        self.win.reconnect_device()

    def test_two_of_the_same_model(self):
        win = self.win
        self.assertEqual(win.layer_names[3], "L3: Video")
        win._set_layer_name(3, "Music")
        win._set_action_name(0x04, "Only here", layer=3)
        self.connect("S2")
        self.assertEqual((win.layer_names[3], win.layer_action_names), ("L3: Video", {}))
        self.connect("S1")
        self.assertEqual((win.layer_names[3], win.layer_action_names), ("L3: Music", {3: {0x04: "Only here"}}))
        self.connect("")
        self.assertEqual(win.layer_names[3], "L3: Video")

    def test_undo_brings_its_own_names_back(self):
        win = self.win
        win._set_layer_name(3, "Music")
        win._backup_and_push_undo("test")
        snap = win._undo_stack[-1]
        win._set_layer_name(3, "Else")
        win._restore_snapshot(snap)
        self.assertEqual(self.layers.get("adept", "S1"), {3: "Music"})
        self.assertEqual(self.layers.get("adept"), {3: "Video"})

    def test_another_one_that_did_not_connect(self):
        self.win._set_layer_name(3, "Music")
        self.win.device = MockPloopyDevice(model=MODEL_ADEPT)
        self.assertEqual(self.win._names_of, "")


if __name__ == "__main__":
    unittest.main()
