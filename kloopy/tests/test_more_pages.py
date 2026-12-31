"""The page for no trackball, the list of what a preview changes, and settings in columns."""

import copy
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from tests_support import patch_window, qt_app  # noqa: E402

from kloopy import main_window  # noqa: E402
from kloopy.devices import MODELS_BY_ID  # noqa: E402
from kloopy.hid_device import HidDeviceError, MockPloopyDevice  # noqa: E402
from kloopy.main_window import MainWindow  # noqa: E402
from kloopy.pages import BASIC, EXPERT  # noqa: E402
from kloopy.profiles import ProfileStore  # noqa: E402


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = qt_app()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = ProfileStore(Path(tmp.name))
        self.plugged, self.locked = [], False
        test = self

        class Device:
            """A plugged-in trackball: behaves like the simulated one, but isn't one."""

            def __init__(self, device_path=None, model=None, serial=""):
                self._sim = MockPloopyDevice(model=model or MODELS_BY_ID["aplus"])

            def __getattr__(self, name):
                return getattr(self._sim, name)

            def connect(self):
                if test.locked:
                    raise HidDeviceError("Permission denied opening /dev/x. Install the rule.")
                return self._sim.connect()

        for p in (patch_window("list_connected_ploopy_devices", lambda: list(self.plugged)),
                  patch_window("PloopyDevice", Device)):
            p.start()
            self.addCleanup(p.stop)

    def window(self, mode=BASIC, dev=None):
        win = MainWindow(device=dev, store=self.store)
        self.addCleanup(lambda: (win.custom_fw_panel.mark_saved(), win.close()))
        win.set_ui_mode(mode)
        return win

    def plug(self, model="nano2", path="/dev/n"):
        self.plugged = [SimpleNamespace(path=path, model=MODELS_BY_ID[model], hid_name=model, vid=0, pid=0,
                                        serial="", name=model, product=model)]


class NoTrackballTests(Base):
    def on_page(self, win):
        shown = {k for k, item in win._nav_items.items() if not item.isHidden()}
        self.assertEqual(win.page == "connect", shown == {"connect", "apps", "settings"})
        return win.page == "connect"

    def test_found_by_itself(self):
        for mode in (BASIC, EXPERT):
            self.plugged = []
            win = self.window(mode)
            self.assertTrue(self.on_page(win))
            self.assertEqual(win.lbl_device.text(), "No trackball")
            self.assertNotIn("Connected", win.statusBar().currentMessage())
            for w in (win.btn_import, win.btn_undo, win.device_combo, win.btn_reconnect):
                self.assertTrue(w.isHidden())
            self.assertFalse(win.mode_switch.isHidden())
            self.assertNotIn("last_device", self.store.load_ui_state())  # looking is not choosing
            win.no_trackball.poll()  # a hidden window doesn't look
            self.assertTrue(self.on_page(win))
            win.show()
            win.no_trackball.poll()
            self.assertTrue(self.on_page(win))
            self.plug()
            with mock.patch.object(main_window, "device_labels", lambda found: [d.path for d in found]):
                win.no_trackball.poll()
                self.assertFalse(self.on_page(win))
                self.assertEqual(win.model.model_id, "nano2")
                self.assertFalse(win.no_trackball._timer.isActive())
                self.assertFalse(win.btn_import.isHidden())
                self.plugged = []  # unplugged, then "Find trackballs"
                win.refresh_device_list()
            self.assertTrue(self.on_page(win) and win.no_trackball._timer.isActive())
            win.hide()
            self.store = ProfileStore(Path(tempfile.mkdtemp(dir=self.store.base_dir)))

    def test_settings_without_a_trackball(self):
        win = self.window()
        win.show()
        self.addCleanup(win.hide)
        for key in ("settings", "apps"):
            self.assertTrue(win.show_page(key))
        self.assertFalse(win.settings_page.page.key_layout.combo.isEnabled())
        self.assertFalse(win.show_page("buttons"))
        self.plug()
        with mock.patch.object(main_window, "device_labels", lambda found: [d.path for d in found]):
            win.no_trackball.poll()  # it looks on every page
        self.assertEqual((win.page, win.model.model_id), ("apps", "nano2"))
        self.assertTrue(win._nav_items["connect"].isHidden())
        win.show_page("profiles")
        self.plugged = []
        win.refresh_device_list()
        self.assertEqual(win.page, "connect")
        self.plug()
        with mock.patch.object(main_window, "device_labels", lambda found: [d.path for d in found]):
            win.no_trackball.poll()
        self.assertEqual(win.page, "profiles")  # where it was

    def test_try_it_without(self):
        win = self.window()
        labels = [a.text() for a in win.no_trackball.btn_try.menu().actions()]
        self.assertEqual(len(labels), len(MODELS_BY_ID))
        win.no_trackball.previewRequested.emit("adept")
        self.assertFalse(self.on_page(win))
        self.assertEqual(win.model.model_id, "adept")
        win.refresh_device_list()  # "Find trackballs" keeps what the user is looking at
        self.assertEqual((win.model.model_id, self.on_page(win)), ("adept", False))
        self.assertTrue(self.on_page(self.window()))  # the next start looks for a trackball again

    def test_plugged_in_but_not_allowed(self):
        self.plug()
        self.locked = True
        with mock.patch.object(main_window, "device_labels", lambda found: [d.path for d in found]):
            win = self.window()
            win.show()
            page = win.no_trackball
            self.assertTrue(self.on_page(win))
            self.assertIn("can't open your", page.lbl_title.text())
            self.assertIn("Install the rule", page.lbl_help.text())
            asked = []
            page.lookAgain.connect(lambda: asked.append(1))
            for _ in range(8):
                page.poll()
            self.assertEqual(len(asked), 4)  # a few times, not for ever
            self.locked = False
            page.btn_again.click()
            self.assertFalse(self.on_page(win))

    def test_a_chosen_preview_never_shows_it(self):
        self.assertFalse(self.on_page(self.window(dev=MockPloopyDevice(model=MODELS_BY_ID["aplus"]))))


class ChangesTests(Base):
    def preview(self, edit, mode=BASIC):
        win = self.window(mode, MockPloopyDevice(model=MODELS_BY_ID["aplus"]))
        profile = copy.deepcopy(win._full_profile("VLC <b>x</b>"))  # not the simulated trackball's own map
        edit(profile)
        self.assertTrue(win.open_preview(profile, Path("vlc.json")))
        self.addCleanup(win._leave_preview)
        return win, "\n".join([win.changes_page.lbl.text()] + [r.label.text() for r in win.changes_page.rows])

    def test_list(self):
        def edit(p):
            p.keymap[0][3] = 0x5264  # toggle layer 4
            p.keymap[4] = [0x00AE] + [1] * (len(p.keymap[4]) - 1)
            p.keymap[4][6] = 0x5200  # to layer 0
            p.layer_names[4] = "L4: <i>VLC</i>"

        for mode in (BASIC, EXPERT):
            win, text = self.preview(edit, mode)
            self.assertEqual(win.page, "changes")
            self.assertFalse(win.left_panel.isHidden())
            self.assertIn("Button 4: ", text)
            self.assertIn("instead of Scroll with the ball", text)
            self.assertIn("Button 7: go to “", text)
            self.assertIn("Getting back", text)
            self.assertIn("Button 7 on “", text)
            self.assertNotIn("<i>", win.changes_page.lbl.text())  # names from a file are not markup
            win._on_button_selected(0)
            self.assertEqual(win.page, "buttons")
            self.assertFalse(win._nav_items["changes"].isHidden())
            win._leave_preview()
            self.assertTrue(win._nav_items["changes"].isHidden())
            win.open_preview(win._full_profile("same"), Path("same.json"))
            self.assertIn("Nothing", win.changes_page.lbl.text())

    def test_no_way_back(self):
        def edit(p):
            p.keymap[0][3] = 0x5264
            p.keymap[4] = [0x00AE] * len(p.keymap[4])

        self.assertIn("No way back", self.preview(edit)[1])


class ModelAndLayoutTests(Base):
    def test_experimental_model(self):
        win = self.window(BASIC, MockPloopyDevice(model=MODELS_BY_ID["classic"], simulate_custom_firmware=False))
        self.assertFalse(win.experimental_note.isHidden())
        self.assertTrue(win._nav_items["firmware"].isHidden())
        win.set_ui_mode(EXPERT)
        self.assertFalse(win._nav_items["firmware"].isHidden())
        self.assertTrue(self.window(BASIC, MockPloopyDevice(model=MODELS_BY_ID["aplus"])).experimental_note.isHidden())

    def test_columns_follow_the_width(self):
        win = self.window(EXPERT, MockPloopyDevice(model=MODELS_BY_ID["aplus"]))
        win.show_page("pointer")
        win.show()
        self.app.processEvents()
        cols, panel = win.pointer_columns, win.custom_fw_panel
        for count in (1, 2, 3, 1):
            with mock.patch.object(cols, "width", lambda: cols._width_for(count) + 4):
                cols.fit()
            self.assertEqual(cols.column_count(), count)
            for w in (panel.spn_sniper_dpi, panel.spn_vert_div, panel.spn_ts_hold):  # one per section
                self.assertTrue(w.isVisible())


if __name__ == "__main__":
    unittest.main()
