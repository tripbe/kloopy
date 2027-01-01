"""The page "Layers for programs": what it writes to app_layers.json, and when it says it can't work."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from tests_support import qt_app  # noqa: E402

from kloopy import app_layers_page as alp
from kloopy import guide_start, hud_apps, hud_settings, installed_programs
from kloopy.app_layers_page import AddProgramDialog, AppLayersPage, LayerChoice
from kloopy.devices import MODELS_BY_ID
from kloopy.hid_device import MockPloopyDevice
from kloopy.hud_apps import AppRules, load_rules, save_rules
from kloopy.installed_programs import Program
from kloopy.main_window import MainWindow
from kloopy.profiles import ProfileStore

PROGRAMS = (Program("Example Player", "player", "org.example.Player.desktop"),
            Program("Example <b>Editor</b>", "edit", "edit.desktop"))


class AppLayersPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = qt_app()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "app_layers.json"
        for p in (mock.patch.object(hud_apps, "rules_path", lambda: self.path),
                  mock.patch.object(installed_programs, "read", lambda *a: list(PROGRAMS)),
                  mock.patch.object(hud_settings, "settings_path", lambda: self.path.with_name("hud.json")),
                  mock.patch.object(guide_start, "can_switch_here", lambda: self.here),
                  mock.patch.object(hud_apps, "BY_FILE", False),
                  mock.patch("kloopy.platform_support.has_screen", return_value=True)):
            p.start()
            self.addCleanup(p.stop)
        self.dev = MockPloopyDevice(model=MODELS_BY_ID["aplus"])
        self.win = MainWindow(device=self.dev, store=ProfileStore(base_dir=Path(tmp.name) / "cfg"))
        self.addCleanup(self.win.close)
        self.here = self.running = True
        self.status = None  # an older guide, or one that never ran
        self.started = []

    def rename(self, idx, name, answer):
        """Rename a layer; returns the questions asked."""
        yes = alp.QMessageBox.StandardButton.Yes if answer else alp.QMessageBox.StandardButton.No
        with mock.patch("kloopy.layer_actions.QInputDialog.getText", return_value=(name, True)), \
                mock.patch("kloopy.layer_actions.QMessageBox.question", return_value=yes) as asked:
            self.win._rename_layer(idx)
        return [c.args[2] for c in asked.call_args_list]

    def test_a_renamed_layer_asks_about_its_programs(self):
        hud_apps.save_rules(hud_apps.AppRules(apps={"chrome": "Browsing", "firefox": "browsing", "vlc": "Media"}, delay_ms=700))
        self.rename(4, "Browsing", False)
        self.assertEqual(self.rename(4, "BROWSING", True), [])  # the same name to the guide
        asked = self.rename(4, "VLC", False)
        self.assertIn("2 programs switch", asked[0])
        self.assertEqual(hud_apps.load_rules().apps["chrome"], "Browsing")  # No: as it was
        self.rename(4, "Browsing", False)
        self.assertEqual(len(self.rename(4, "Web", True)), 1)
        rules = hud_apps.load_rules()
        self.assertEqual((rules.apps, rules.delay_ms), ({"chrome": "Web", "firefox": "Web", "vlc": "Media"}, 700))
        self.rename(4, "", True)  # back to the default name: by its number
        self.assertEqual(hud_apps.load_rules().apps["chrome"], 4)

    def test_no_question_when_nothing_is_lost(self):
        hud_apps.save_rules(hud_apps.AppRules(apps={"chrome": "Browsing"}))
        self.rename(3, "Browsing", False)
        self.rename(4, "Browsing", False)
        self.assertEqual(self.rename(4, "VLC", True), [])  # layer 3 still has that name
        self.assertEqual(self.rename(5, "Editing", True), [])  # no program uses layer 5
        self.path.write_text("{", encoding="utf-8")
        self.assertEqual(self.rename(3, "Else", True), [])  # a damaged file is left alone
        self.assertEqual(self.path.read_text(encoding="utf-8"), "{")

    def open(self):
        d = AppLayersPage(self.win, running=lambda: self.running, status=lambda: self.status,
                          start=lambda: self.started.append(1), programs=lambda: PROGRAMS)
        self.addCleanup(d.deleteLater)
        return d

    def pick(self, combo, index):
        combo.setCurrentIndex(index)
        combo.activated.emit(index)

    def test_change_add_and_remove(self):
        save_rules(AppRules({"org.example.player": 2, "tool": 1}, 0))
        d = self.open()
        self.pick(d._rows["tool"][3], 4)
        self.assertEqual(load_rules().apps, {"org.example.player": 2, "tool": 4})
        d.add_rule("edit", 3)
        self.assertEqual(list(d._rows), ["org.example.player", "tool", "edit"])
        d._rows["tool"][4].click()
        self.assertEqual(load_rules().apps, {"org.example.player": 2, "edit": 3})
        self.pick(d.cmb_other, 0)
        self.assertIsNone(load_rules().otherwise)
        self.assertEqual(load_rules().apps, {"org.example.player": 2, "edit": 3})

    def firmware_with_terminal(self, has: bool):
        self.dev.terminal_supported = has
        self.win.custom_fw_panel.telemetry = self.win.custom_fw_panel.client.probe_telemetry()

    def test_safe_shortcuts_in_a_terminal(self):
        d = self.open()
        self.assertTrue(d.terminal_part.isHidden())  # the ready-made firmware doesn't have it
        self.firmware_with_terminal(True)
        d.show_problem()
        self.assertFalse(d.terminal_part.isHidden())
        self.assertFalse(load_rules().safe_keys)
        self.assertTrue(d.terminals_frame.isHidden())
        d.chk_safe.click()
        self.assertTrue(load_rules().safe_keys)
        self.assertTrue(guide_start.switching_wanted())  # the background program is needed, without any layer
        self.assertEqual(d.lbl_problem.text(), "")  # an older guide says nothing about itself
        self.status = hud_apps.STATE_ON
        d.show_problem()
        self.assertEqual(d.lbl_problem.text(), "Kloopy sees which program is in front.")
        d.add_terminal("my.term")
        with mock.patch.object(alp.QMessageBox, "information") as said:
            d.add_terminal("org.kde.konsole")
        said.assert_called_once()
        self.assertEqual((load_rules().terminals, list(d._terminals)), (("my.term",), ["my.term"]))
        self.assertEqual(load_rules().ignore, hud_apps.IGNORED)
        d._terminals["my.term"][3].click()
        self.assertEqual((load_rules().terminals, d.terminals_frame.isHidden()), ((), True))
        self.firmware_with_terminal(False)
        d.show_problem()
        self.assertIn("build your own", d.lbl_problem.text())
        self.assertFalse(d.terminal_part.isHidden())  # to switch it off
        d.chk_safe.click()
        self.assertFalse(load_rules().wanted)

    def test_programs_to_ignore(self):
        d = self.open()
        self.assertEqual(list(d._ignored), ["kloopy"])  # also without a file
        self.assertFalse(self.path.exists())
        icon, name, ident, btn = d._ignored["kloopy"]
        self.assertEqual((name.text(), btn.accessibleName()), ("Kloopy", "Stop ignoring Kloopy"))
        self.assertFalse(icon.pixmap().isNull())
        d.ignore_program("edit")
        d.ignore_program("edit")  # twice is once
        self.assertEqual((load_rules().ignore, list(d._ignored)), (("kloopy", "edit"), ["kloopy", "edit"]))
        d._ignored["kloopy"][3].click()
        d._ignored["edit"][3].click()
        self.assertEqual((load_rules().ignore, d._ignored), ((), {}))  # emptied stays empty
        self.assertEqual(AppLayersPage(self.win, programs=lambda: PROGRAMS)._ignored, {})

    def test_a_program_is_in_one_list_only(self):
        save_rules(AppRules({"tool": 1}, 0, ignore=("kloopy", "edit")))
        d = self.open()
        d.add_rule("edit", 3)  # a layer takes it off the other list
        self.assertEqual((load_rules().apps, load_rules().ignore), ({"tool": 1, "edit": 3}, ("kloopy",)))
        with mock.patch.object(alp.QMessageBox, "question", return_value=alp.QMessageBox.StandardButton.No) as q:
            d.ignore_program("tool")
            self.assertIn("has a layer of its own", q.call_args.args[2])
            self.assertEqual((load_rules().apps, load_rules().ignore), ({"tool": 1, "edit": 3}, ("kloopy",)))
            q.return_value = alp.QMessageBox.StandardButton.Yes
            d.ignore_program("tool")
        self.assertEqual((load_rules().apps, load_rules().ignore), ({"edit": 3}, ("kloopy", "tool")))
        self.assertEqual((list(d._rows), list(d._ignored)), (["edit"], ["kloopy", "tool"]))

    def test_the_chooser_without_a_layer(self):
        d = AddProgramDialog(None)
        self.addCleanup(d.close)
        self.assertEqual((d.windowTitle(), d.cmb), ("Ignore a Program", None))
        chosen = mock.MagicMock()
        chosen.exec.return_value, chosen.app_id = True, "edit"
        page = self.open()
        with mock.patch.object(alp, "AddProgramDialog", return_value=chosen) as made:
            page.btn_ignore.click()
        self.assertIsNone(made.call_args.args[0])
        self.assertIn("edit", load_rules().ignore)

    def test_looking_changes_nothing(self):
        save_rules(AppRules({"tool": "Drawing", "a": 31}, "Elsewhere", ask=True, message=False, delay_ms=250))
        before = self.path.read_bytes()
        d = self.open()
        d.show()
        self.assertTrue(d._rows["tool"][3].missing and d._rows["a"][3].missing and d.cmb_other.missing)
        self.assertEqual(d._rows["tool"][3].currentText(), "Drawing")
        d.hide()
        self.assertEqual(self.path.read_bytes(), before)

    def test_the_three_settings_are_kept_apart(self):
        save_rules(AppRules({"tool": 1}, 0))
        d = self.open()
        self.assertEqual((d.spin_delay.value(), d.chk_ask.isChecked(), d.chk_message.isChecked()), (0.3, False, True))
        d.chk_ask.click()
        d.chk_message.click()
        d.spin_delay.setValue(1.5)
        self.assertEqual(load_rules(), AppRules({"tool": 1}, 0, ask=True, message=False, delay_ms=1500))
        d.show()
        d.spin_delay.lineEdit().setText(d.spin_delay.locale().toString(0.7, "f", 1) + " s")
        d.hide()
        self.assertEqual(load_rules().delay_ms, 700)

    def test_layers_by_name_only_if_the_user_gave_it(self):
        c = LayerChoice([("", "Base"), ("Media", "Media"), ("media", "media")], "MEDIA")
        self.assertEqual((c.currentIndex(), c.values), (1, [0, "MEDIA", 2]))  # the guide finds the first one only
        self.assertEqual(LayerChoice([("", "Base")], None, leave=True).values, [None, 0])

    def test_picking_and_typing_a_program(self):
        d = AddProgramDialog([("", "Base")])
        self.addCleanup(d.close)
        d.picker._reader.wait()
        d.picker._look()
        self.assertFalse(d.btn_ok.isEnabled())
        for text, app_id in (("Example Player", "org.example.player"), ("player", "org.example.player"),
                             ("org.kde.konsole", "org.kde.konsole"), ("not a program", None)):
            d.picker.edit.setText(text)
            self.assertEqual((d.app_id, d.btn_ok.isEnabled()), (app_id, app_id is not None))
        d.picker.edit.clear()
        d.picker._pick(d.picker.list.item(1))
        self.assertEqual(d.app_id, "edit")

    def test_says_how_switching_is_doing(self):
        d = self.open()
        self.status = "on"
        d.show_problem()
        self.assertTrue(d.problem.isHidden())  # no rules, nothing to say
        save_rules(AppRules({"tool": 1}, 0))
        for self.status, text in (("on", "Switching works."), ("off", "Switching is off."), (None, ""), ("new", ""),
                                  ("retrying", "Waiting for the desktop. Kloopy tries again every few seconds.")):
            d.show_problem()
            self.assertEqual((d.lbl_problem.text(), d.problem.isHidden(), d.btn_problem.isHidden()),
                             (text, not text, True), self.status)
        self.status, self.running = "on", False  # a guide that crashed left its last word behind
        d._starting -= 60
        d.show_problem()
        self.assertIn("isn't running", d.lbl_problem.text())

    def test_says_why_it_cannot_work(self):
        d = self.open()
        self.assertTrue(d.problem.isHidden())
        self.running = False
        d.show_problem()
        self.assertTrue(d.problem.isHidden())  # nothing to switch yet
        save_rules(AppRules({"tool": 1}, 0))
        d.show_problem()
        self.assertIn("isn't running", d.lbl_problem.text())
        d.btn_problem.click()
        self.assertEqual(self.started, [1])
        self.assertTrue(d.problem.isHidden())  # it takes a moment
        d._starting -= 60
        d.show_problem()
        self.assertFalse(d.problem.isHidden())
        self.here = False
        d.show_problem()
        self.assertIn("KDE Plasma on Wayland", d.lbl_problem.text())
        self.here = self.running = True
        self.dev.can_set_layer = False
        self.win.reconnect_device()
        d.show_problem()
        self.assertIn("firmware", d.lbl_problem.text())

    def test_the_first_rule_starts_the_process_without_a_ring(self):
        self.running = False
        d = self.open()
        self.assertEqual(self.started, [])
        d.add_rule("tool", 1)
        self.assertEqual(self.started, [1])
        self.assertFalse(hud_settings.load_settings().enabled)
        self.assertTrue(guide_start.question_open(self.win.profile_store.load_ui_state()))
        self.running = True
        with mock.patch.object(guide_start, "remove_login_entry") as gone:
            d.chk_message.click()
            gone.assert_not_called()
            d.chk_on.click()
            gone.assert_called_once()
        self.assertEqual((load_rules().on, load_rules().apps), (False, {"tool": 1}))
        self.assertEqual(self.started, [1])

    def test_elsewhere_nothing_is_started(self):
        self.running = self.here = False
        self.open().add_rule("tool", 1)
        self.assertEqual(self.started, [])
        self.assertFalse(hud_settings.settings_path().exists())

    def test_damaged_file(self):
        self.path.write_text("{")
        d = self.open()
        self.assertTrue(d._damaged())
        self.assertEqual(self.path.read_text(), "{")
        d.add_rule("tool", 1)
        self.assertEqual(json.loads(self.path.read_text())["apps"], {"tool": 1})

    def test_on_the_page(self):
        """Made when first shown, read again when shown after that, and the timer only runs meanwhile."""
        for mode in ("basic", "expert"):
            self.win.set_ui_mode(mode)
            self.assertFalse(self.win._nav_items["apps"].isHidden())
        self.assertIsNone(self.win.apps_page.made)
        self.win.show()
        self.addCleanup(self.win.hide)
        self.win.show_page("apps")
        page = self.win.apps_page.made
        self.assertTrue(page._timer.isActive())
        self.win.show_page("buttons")
        self.assertFalse(page._timer.isActive())
        save_rules(AppRules({"tool": 1}, 0))
        self.win._set_layer_name(1, "Video")
        self.win.show_page("apps")
        self.assertEqual(page._rows["tool"][3].currentText(), "1 · Video")

    def test_no_change_waiting_for_the_trackball(self):
        self.win.set_saving_mode("on_save")
        self.open().add_rule("tool", 1)
        self.assertEqual((load_rules().apps, self.win.pending_items()), ({"tool": 1}, []))


if __name__ == "__main__":
    unittest.main()
