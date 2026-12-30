"""The Icon… button next to the action name in the Assign pane, and the icon chooser, in the offline
preview. Programs are made up."""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from kloopy import ring_icons as ri  # noqa: E402
from kloopy.devices import MODEL_NANO2  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402
from kloopy.keycodes import parse_keycode  # noqa: E402

from tests.test_hud import app, setUpModule as _hud_setup, spin_until  # noqa: E402,F401
from tests.test_ring_icons import FAKE, _Home  # noqa: E402


def setUpModule():
    _hud_setup()
    from tests import test_hud
    unittest.addModuleCleanup(test_hud.tearDownModule)


class AssignPaneTests(_Home, unittest.TestCase):
    """The offline preview: the Icon… button next to the name field, and the chooser."""

    def test_button_and_chooser(self):
        from kloopy.icon_chooser import IconChooser
        from kloopy.main_window import MainWindow
        from kloopy.profiles import ProfileStore
        store = ProfileStore(base_dir=self.home / "kloopy")
        w = MainWindow(device=MockPloopyDevice(model=MODEL_NANO2), store=store)
        self.addCleanup(w.deleteLater)
        picker = w.picker
        picker.set_current_code(parse_keycode("LCTL(KC_C)"), 0)
        self.assertFalse(picker.btn_icon.isHidden())
        loader = ri.IconLoader(programs=lambda: FAKE)
        dlg = IconChooser("Copy", "", store.base_dir, loader=loader)
        self.addCleanup(dlg.deleteLater)
        self.assertFalse(dlg.lbl_off.isHidden())  # the guide shows names: says where icons are switched on
        self.assertTrue(spin_until(lambda: dlg.list_programs.count() == len(FAKE), 5000))
        dlg.choose("app:fakebrowser.desktop")
        self.assertEqual(dlg.chosen_id, "app:fakebrowser.desktop")
        picker.save_icon(parse_keycode("LCTL(KC_C)"), dlg.chosen_id)
        self.assertEqual(ri.load_choices(store.base_dir), {"all": {parse_keycode("LCTL(KC_C)"): "app:fakebrowser.desktop"}})
        self.assertEqual(picker.btn_icon.text(), "Icon: program…")
        picker.name_only_here.setChecked(True)
        picker.save_icon(parse_keycode("LCTL(KC_C)"), "kloopy:cut")
        self.assertIn("nano2:0", ri.load_choices(store.base_dir))



if __name__ == "__main__":
    unittest.main()
