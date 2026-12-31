"""Layers for programs on Windows: which program is in front, and the id it has in the rules."""

import os
import re
import sys
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from tests_support import qt_app  # noqa: E402

from kloopy import hud_apps, win_front_app as wa  # noqa: E402
from kloopy.app_layers_page import AddProgramDialog  # noqa: E402
from kloopy.installed_programs import Program  # noqa: E402


class IdTests(unittest.TestCase):
    def test_readable_ids(self):
        for file, app in ((r"C:\Program Files\VideoLAN\VLC\vlc.exe", "vlc"), ("VLC.EXE", "vlc"), ("vlc", "vlc"),
                          (r"C:\x\notepad++.exe", "notepad++"), (r"C:\x\Paint Shop (x64).exe", "paint_shop_x64"),
                          ('"C:\\a b\\Code.exe"', "code"), ("_tool.exe", "tool"), ("+x.exe", "app+x"), ("C:/a/b.exe", "b"),
                          ("", None), (".exe", None), ("()", None)):
            self.assertEqual(hud_apps.exe_id(file), app, file)

    def test_other_letters_stay_apart(self):
        ids = [hud_apps.exe_id(f) for f in ("微信.exe", "钉钉.exe", "Übung.exe", "Ubung.exe")]
        self.assertEqual(len(set(ids)), 4)
        self.assertRegex(ids[2], r"^ubung-[0-9a-f]{8}$")
        self.assertEqual(ids[3], "ubung")

    def test_every_id_can_be_saved_in_a_rule(self):
        for file in ("微信.exe", "Paint Shop.exe", "a" * 300 + ".exe", "-x.exe"):
            app = hud_apps.exe_id(file)
            self.assertEqual(hud_apps.rules_from_dict({"apps": {app: 2}}).apps, {app: 2})

    def test_an_id_stays_the_same(self):
        for file in ("vlc.exe", "Paint Shop.exe", "Übung.exe", "python3.12.exe", "-x.exe"):
            self.assertEqual(hud_apps.exe_id(hud_apps.exe_id(file)), hud_apps.exe_id(file))

    def test_list_and_typed_name_give_the_same_id(self):
        with mock.patch.object(hud_apps, "BY_FILE", True):
            vlc = Program("VLC media player", "vlc", "VLC media player", r"c:\x\vlc.exe", hud_apps.exe_id(r"c:\x\vlc.exe"))
            self.assertEqual({hud_apps.app_id(vlc.front_id), hud_apps.app_id("vlc.exe"), hud_apps.app_id("VLC")}, {"vlc"})

    def test_linux_ids_are_as_before(self):
        with mock.patch.object(hud_apps, "BY_FILE", False):
            self.assertEqual(hud_apps.app_id("org.kde.konsole.desktop"), "org.kde.konsole")
            self.assertEqual(hud_apps.app_id("game.exe"), "game.exe")  # Wine's window class


class FakeApi:
    """Windows with these windows: number → (class, process, file)."""

    def __init__(self):
        self.windows = {0: ("", 0, "")}
        self.front, self.frames, self.told, self.unhooked = 0, {}, None, []

    def hook(self, told):
        self.told = told
        return 77

    def unhook(self, handle):
        self.unhooked.append(handle)

    def foreground(self):
        return self.front

    def window_class(self, window):
        return self.windows[window][0]

    def pid(self, window):
        return self.windows[window][1]

    def app_in_frame(self, window):
        return self.frames.get(window, 0)

    def file(self, pid):
        return next((f for _c, p, f in self.windows.values() if p == pid), "")


class WatcherTests(unittest.TestCase):
    def setUp(self):
        self.app = qt_app()
        self.api = FakeApi()
        self.api.windows.update({
            1: ("Chrome_WidgetWin_1", 100, r"C:\x\Code.exe"), 2: ("Qt", 200, r"C:\x\vlc.exe"),
            3: ("Shell_TrayWnd", 300, r"C:\Windows\explorer.exe"), 4: ("XamlExplorerHostIslandWindow", 300, r"C:\Windows\explorer.exe"),
            5: ("Windows.UI.Core.CoreWindow", 500, r"C:\x\StartMenuExperienceHost.exe"), 6: ("CabinetWClass", 300, r"C:\Windows\explorer.exe"),
            7: ("Game", 700, ""), 8: ("Ring", os.getpid(), r"C:\x\Kloopy.exe"),
            9: ("ApplicationFrameWindow", 900, r"C:\Windows\ApplicationFrameHost.exe"), 10: (wa.APP_WINDOW, 1000, r"C:\x\CalculatorApp.exe")})
        self.api.front = 1
        self.seen = []
        self.watch = wa.WinActiveApp(self.api)
        self.watch.changed.connect(self.seen.append)
        self.addCleanup(self.watch.stop)

    def front(self, window):
        self.api.front = window
        self.api.told()
        self.app.processEvents()

    def test_the_program_at_the_start_and_only_changes(self):
        self.assertTrue(self.watch.ok)
        self.app.processEvents()
        self.assertEqual(self.seen, [("code",)])
        for window in (1, 2, 2, 1):
            self.front(window)
        self.assertEqual(self.seen, [("code",), ("vlc",), ("code",)])
        self.assertEqual(self.watch.ids, ("code",))

    def test_taskbar_start_menu_alt_tab_and_the_guide_are_no_programs(self):
        for window in (1, 3, 4, 5, 8, 0, 1):
            self.front(window)
        self.assertEqual(self.seen, [("code",)])
        self.front(6)  # a folder is one
        self.assertEqual(self.seen[-1], ("explorer",))

    def test_quickly_through_several_programs(self):
        self.app.processEvents()
        for window in (2, 6, 1, 2):  # all before the event loop runs again
            self.api.front = window
            self.api.told()
        self.app.processEvents()
        self.assertEqual(self.seen, [("code",), ("vlc",)])

    def test_a_program_without_a_name_counts_as_one_of_the_others(self):
        self.front(7)
        self.assertEqual(self.seen, [("",)])
        rules = hud_apps.rules_from_dict({"apps": {"": 1, "vlc": 3}, "otherwise": 0})
        self.assertEqual(rules.apps, {"vlc": 3})  # no rule can name it
        choice = hud_apps.AppLayerChoice()
        choice.switched("t", 3)  # VLC was in front
        self.assertEqual(choice.target("t", rules, self.watch.ids, 3), 0)

    def test_store_apps_also_when_they_come_late(self):
        with mock.patch.object(wa, "FRAME_WAIT_MS", 0):
            self.app.processEvents()
            self.front(9)
            self.assertEqual(self.seen, [("code",)])  # only the empty frame so far
            self.api.frames[9] = 1000
            for _ in range(10):
                self.app.processEvents()
        self.assertEqual(self.seen[-1], ("calculatorapp",))

    def test_a_simulated_trackball_follows_and_goes_back(self):
        from tests import test_hud_apps as t

        t.setUpModule()
        t.ControllerTests.setUp(self)
        self.watch.changed.connect(self.ctl.app_in_front)
        layers = []
        for window in (2, 3, 1, 2, 7):  # VLC, the taskbar, a program without a rule, VLC, one without a name
            self.front(window)
            layers.append(self.dev.active_layer)
        self.assertEqual(layers, [3, 3, 0, 3, 0])

    def test_stop(self):
        self.app.processEvents()
        self.api.told()
        self.watch.stop()
        self.watch.stop()
        self.app.processEvents()
        self.assertEqual((self.api.unhooked, self.seen), ([77], [("code",)]))

    def test_windows_refuses(self):
        with mock.patch.object(FakeApi, "hook", return_value=None), self.assertLogs("kloopy.hud", "WARNING"):
            self.assertFalse(wa.WinActiveApp(FakeApi()).ok)


class DialogTests(unittest.TestCase):
    def test_the_dialog_takes_the_file(self):
        self.app = qt_app()
        with mock.patch.object(hud_apps, "BY_FILE", True):
            d = AddProgramDialog([])
            self.addCleanup(d.deleteLater)
            d.picker.edit.setText("vlc.exe")
            self.assertEqual((d.app_id, d.btn_ok.isEnabled()), ("vlc", True))
            self.assertIn("Task Manager", d.lbl.text())

    def test_a_store_app_without_a_file_asks_for_its_name(self):
        self.app = qt_app()
        store = Program("Calculator", "calc link", "Calculator", r"C:\menu\Calculator.lnk")
        with mock.patch.object(hud_apps, "BY_FILE", True):
            d = AddProgramDialog([])
            self.addCleanup(d.deleteLater)
            with mock.patch.object(type(d.picker), "program", store):
                d.picker.edit.setText("Calculator")
                self.assertFalse(d.btn_ok.isEnabled())
                self.assertIn("vlc.exe", d.lbl.text())


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class RealWindowsTests(unittest.TestCase):
    """Only reads: this process's own file, and the hook set and removed."""

    def test_the_calls_work(self):
        api = wa.WindowsApi()
        self.assertTrue(re.search(r"python[^\\]*\.exe$", api.file(os.getpid()), re.I))
        self.assertEqual(api.file(0), "")
        handle = api.hook(lambda: None)
        self.assertTrue(handle)
        api.unhook(handle)


if __name__ == "__main__":
    unittest.main()
