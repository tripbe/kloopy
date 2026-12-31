"""Converting a setup for another system: the window, and the lists on "What changes"."""

import copy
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
from kloopy.convert_dialog import Choice, ConvertDialog, LayerInfo  # noqa: E402
from kloopy.convert_lists import CHECK, CONVERTED, UNCHANGED, ConvertedLists, Item  # noqa: E402

from PyQt6.QtWidgets import QMessageBox  # noqa: E402

from kloopy.devices import MODELS_BY_ID  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402
from kloopy.keycodes import QK_MACRO, parse_keycode, set_action_names  # noqa: E402
from kloopy.macro_presets import LAUNCHERS  # noqa: E402
from kloopy.macros import MacroSlot, MacroStep, steps_for_keycode  # noqa: E402
from kloopy.main_window import MainWindow  # noqa: E402
from kloopy.profiles import ProfileStore  # noqa: E402

LAYERS = [LayerInfo(0, "Base", 8, True), LayerInfo(1, "Video", 3), LayerInfo(2, "Layer 2", 0), LayerInfo(3, "Layer 3", 0)]
KDE, WIN = "KDE / Linux", "Windows"


class DialogTests(unittest.TestCase):
    def setUp(self):
        self.app = qt_app()

    def dialog(self, layers=LAYERS, **kw):
        dlg = ConvertDialog("On the trackball now", layers, KDE, **kw)
        self.addCleanup(dlg.deleteLater)
        return dlg

    def pick(self, box, value):
        box.setCurrentIndex(box.findData(value))

    def test_nothing_is_assumed_about_the_target(self):
        dlg = self.dialog()
        self.assertEqual((dlg.cmb_from.currentData(), dlg.cmb_to.currentData()), (KDE, ""))
        self.assertFalse(dlg.btn_show.isEnabled())
        self.pick(dlg.cmb_to, KDE)
        self.assertFalse(dlg.btn_show.isEnabled())
        self.pick(dlg.cmb_to, WIN)
        dlg.btn_show.click()
        self.assertEqual(dlg.choice, Choice(KDE, WIN))

    def test_one_layer(self):
        dlg = self.dialog(layer=0)
        self.pick(dlg.cmb_to, WIN)
        self.assertEqual((dlg.cmb_layer.currentData(), dlg.cmb_into.currentData()), (0, 2))  # the first empty one
        self.assertEqual(dlg.cmb_into.findData(0), -1)
        self.assertIn("which is empty", dlg.lbl_layer.text())
        self.assertIn("Gestures are the same", dlg.lbl_layer.text())
        self.pick(dlg.cmb_into, 1)
        self.assertIn("will be replaced", dlg.lbl_layer.text())
        self.pick(dlg.cmb_layer, 1)
        self.assertEqual(dlg.cmb_into.currentData(), 2)
        self.pick(dlg.cmb_into, 1)
        self.assertFalse(dlg.btn_show.isEnabled())
        self.pick(dlg.cmb_into, 3)
        dlg.btn_show.click()
        self.assertEqual(dlg.choice, Choice(KDE, WIN, 1, 3))
        self.assertNotIn("Gestures", self.dialog(layer=0, gestures_per_layer=True).lbl_layer.text())

    def test_only_one_layer_there(self):
        dlg = self.dialog(LAYERS[:1], layer=0)
        self.assertTrue(dlg.rb_all.isChecked())
        self.assertFalse(dlg.rb_one.isEnabled())


class ListTests(unittest.TestCase):
    def setUp(self):
        self.app = qt_app()
        self.lists = ConvertedLists()
        self.addCleanup(self.lists.deleteLater)
        self.items = list(enumerate((
            Item(CONVERTED, "Gesture ↑", "Overview (Meta+W)", "Overview (Win+Tab)"),
            Item(CHECK, "Button 5", "Lock & <b>x</b>", reason="More than one match.", choices=((0x82B, "Win+Tab"), (0x42B, "Alt+Tab"))),
            Item(CHECK, "Macro 1", "Opens “dolphin”", reason="Starts a program.", program="dolphin"),
            Item(UNCHANGED, "Button 1", "Left click"))))

    def test_what_is_shown(self):
        w = self.lists
        w.show_items(self.items)
        self.assertEqual(w.lbl_count.text(), "1 converted, 2 to check, 1 unchanged.")
        self.assertIn("&lt;b&gt;x&lt;/b&gt;", w.rows[0].label.text())  # names from files are no markup
        self.assertEqual([w.bodies[s].isHidden() for s in (CHECK, CONVERTED, UNCHANGED)], [False, False, True])
        w.heads[UNCHANGED].setChecked(True)
        self.assertFalse(w.bodies[UNCHANGED].isHidden())
        self.assertTrue(w.lbl_unchanged.isHidden())
        w.show_items(self.items, expert=True)
        self.assertFalse(w.lbl_unchanged.isHidden())
        w.show_items([i for i in self.items if i[1].state != CHECK])
        self.assertTrue(w.heads[CHECK].isHidden() and w.bodies[CHECK].isHidden())

    def test_ticked_off(self):
        w, got = self.lists, []
        w.ticked.connect(lambda n, on: got.append((n, on)))
        w.show_items(self.items)
        w.rows[0].tick.setChecked(True)
        self.assertEqual(got, [(1, True)])
        w.show_items(self.items, {1})
        self.assertIn("1 to check", w.lbl_count.text())
        self.assertIn("1 of 2 left", w.heads[CHECK].text())

    def test_what_a_row_does(self):
        w, got = self.lists, []
        w.placeClicked.connect(got.append)
        w.chosen.connect(lambda n, code: got.append((n, code)))
        w.programNamed.connect(lambda n, name: got.append((n, name)))
        w.show_items(self.items)
        w.lbl_converted.linkActivated.emit("0")
        w.rows[0].buttons[1].click()
        w.rows[1].edt_program.setText("  ")
        w.rows[1].buttons[0].click()  # no name: nothing
        w.rows[1].edt_program.setText("explorer")
        w.rows[1].buttons[0].click()
        self.assertEqual(got, [0, (1, 0x42B), (2, "explorer")])

    def test_choosing_a_program_only_for_this_system(self):
        from kloopy import convert_lists

        w, got = self.lists, []
        w.programNamed.connect(lambda n, name: got.append((n, name)))
        w.show_items(self.items)
        self.assertEqual(len(w.rows[1].buttons), 1)
        w.show_items([(2, Item(CHECK, "Macro 1", "opens", reason="?", program="dolphin", listed=True))])
        for answer in (None, ("explorer", "File Explorer")):
            with mock.patch.object(convert_lists, "ask_program", return_value=answer):
                w.rows[0].buttons[1].click()
        self.assertEqual(got, [(2, "explorer")])

    def test_a_refresh_keeps_what_is_being_typed(self):
        w = self.lists
        w.show_items(self.items)
        field = w.rows[1].edt_program
        field.setText("expl")
        w.show_items(list(self.items))
        self.assertIs(w.rows[1].edt_program, field)
        self.assertEqual(field.text(), "expl")


OVERVIEW, WIN_TAB, OWN, LOCK = (parse_keycode(k) for k in ("LGUI(KC_W)", "LGUI(KC_TAB)", "LGUI(KC_F7)", "LCA(KC_L)"))
ALL_WINDOWS = parse_keycode("LCTL(KC_F10)")


class PreviewTests(unittest.TestCase):
    """The whole way, on simulated trackballs."""

    gestures_per_layer = False

    def setUp(self):
        self.app = qt_app()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(set_action_names, {})
        self.live = MockPloopyDevice(model=MODELS_BY_ID["aplus"], layer_gestures=self.gestures_per_layer)
        for col in range(8):
            for layer in range(2, 8):
                self.live.set_keycode(layer, col, 1)
        for col, code in enumerate((OVERVIEW, ALL_WINDOWS, OWN)):
            self.live.set_keycode(0, col, code)
        self.store = ProfileStore(base_dir=Path(tmp.name) / "cfg")
        self.win = MainWindow(device=self.live, store=self.store)
        self.addCleanup(self.close_window)
        for name in ("question", "warning", "information"):
            box = mock.patch.object(QMessageBox, name, side_effect=AssertionError)
            setattr(self, name, box.start())
            self.addCleanup(box.stop)

    def close_window(self):
        if self.win._preview is not None:
            self.win._leave_preview()
        self.win.custom_fw_panel.mark_saved()
        self.win._saved_keymap = [list(r) for r in self.win.keymap]
        self.win.close()

    def convert(self, choice, start=None):
        def chosen(dlg):
            dlg.choice = choice
            return 1

        with mock.patch.object(ConvertDialog, "exec", chosen):
            return (start or self.win.convert_from_trackball)()

    def number(self, kind, index, layer=0, part=""):
        return next(i for i, e in enumerate(self.win._preview.conversion.entries)
                    if (e.kind, e.index, e.part) == (kind, index, part) and e.layer in (layer, -1))

    def items(self):
        return dict(self.win.changes_page.lists._items)

    def with_program(self):
        slot = MacroSlot("Files", steps_for_keycode(parse_keycode(LAUNCHERS[KDE][1]))
                         + [MacroStep("delay", 400), MacroStep("text", "dolphin\n")])
        self.win._write_macros([slot])
        self.win._write_single_keycode(0, 3, QK_MACRO)

    def test_the_whole_setup(self):
        win = self.win
        before = copy.deepcopy(self.live.get_keymap())
        self.assertTrue(self.convert(Choice(KDE, WIN)))
        self.assertEqual(win.page, "changes")
        self.assertIn(f"converted from {KDE} to {WIN}", win.preview_bar.lbl_title.text())
        for w in (win.preview_bar.btn_layers, win.preview_bar.cmb_target, win.preview_bar.cmb_reach):
            self.assertTrue(w.isHidden())
        self.assertEqual(win.keymap[0][:3], [WIN_TAB, ALL_WINDOWS, OWN])
        items = self.items()
        self.assertEqual([items[self.number("button", c)].state for c in range(3)], [CONVERTED, CHECK, CHECK])
        self.assertTrue({1, 2} <= win.canvas._check_cols and 0 not in win.canvas._check_cols)
        self.assertEqual(win.changes_page.lbl.text(), "")  # nothing but the conversion
        self.assertEqual(self.live.get_keymap(), before)

    def test_put_on_the_trackball(self):
        self.convert(Choice(KDE, WIN))
        self.question.side_effect = None
        self.question.return_value = QMessageBox.StandardButton.Yes
        self.assertTrue(self.win.commit_preview())
        self.assertEqual(self.live.get_keymap()[0][:3], [WIN_TAB, ALL_WINDOWS, OWN])
        self.assertEqual(self.win.canvas._check_cols, set())
        self.win._undo()
        self.assertEqual(self.live.get_keymap()[0][0], OVERVIEW)

    def test_a_match_is_one_click_and_one_undo(self):
        win = self.win
        self.convert(Choice(KDE, WIN))
        n = self.number("button", 1)
        self.assertEqual([c for c, _t in self.items()[n].choices], [WIN_TAB, parse_keycode("LALT(KC_TAB)")])
        win.changes_page.lists.chosen.emit(n, WIN_TAB)
        self.assertEqual(win.keymap[0][1], WIN_TAB)
        self.assertNotIn(n, self.items())
        self.assertIn("1 changed by you", win.changes_page.lists.lbl_count.text())
        self.assertNotIn(1, win.canvas._check_cols)
        win._undo()
        self.assertEqual(win.keymap[0][1], ALL_WINDOWS)
        self.assertIn(n, self.items())

    def test_a_match_for_what_all_layers_share(self):
        win, panel = self.win, self.win.custom_fw_panel
        cfg = panel.collect_config_from_ui()
        cfg.gestures.keycodes[2] = cfg.taphold[0].tap = ALL_WINDOWS
        panel.show_config(cfg)
        panel.push_to_device_and_save()
        self.convert(Choice(KDE, WIN))
        self.assertIn(2, panel.compass._check)
        for n, value in ((self.number("gesture", 2), lambda c: c.gestures.keycodes[2]),
                         (self.number("taphold", 0, part="tap"), lambda c: c.taphold[0].tap)):
            win.changes_page.lists.chosen.emit(n, WIN_TAB)
            self.assertEqual(value(panel.client.read_all()), WIN_TAB)
            self.assertNotIn(n, self.items())
            win._undo()
            self.assertEqual(value(panel.client.read_all()), ALL_WINDOWS)
        self.assertEqual(self.live_config().gestures.keycodes[2], ALL_WINDOWS)

    def live_config(self):
        return self.win._preview.live.client.read_all()

    def test_ticked_off(self):
        self.convert(Choice(KDE, WIN))
        n = self.number("button", 2)
        self.win.changes_page.lists.ticked.emit(n, True)
        self.assertNotIn(2, self.win.canvas._check_cols)
        self.assertIn(n, self.items())
        self.win.changes_page.lists.ticked.emit(n, False)
        self.assertIn(2, self.win.canvas._check_cols)

    def test_a_program_gets_its_name_there(self):
        win = self.win
        self.with_program()
        self.convert(Choice(KDE, WIN))
        n = self.number("macro", 0)
        self.assertEqual(self.items()[n].program, "dolphin")
        self.assertIn("Win+R", self.items()[n].reason)
        self.assertIn("US", win.changes_page.lists.lbl_note.text())
        win.changes_page.lists.programNamed.emit(n, "explorer")
        self.assertIn("explorer", str(win.macro_editor.saved_slots()[0].steps))
        self.assertNotIn(n, self.items())
        win._undo()
        self.assertIn("dolphin", str(win.macro_editor.saved_slots()[0].steps))
        win.changes_page.lists.programNamed.emit(n, "dolphin")  # the same there: checked
        self.assertIn(n, win._preview.conversion.ticked)

    def test_one_layer_into_another(self):
        win = self.win
        base = list(win.keymap[0])
        self.assertTrue(self.convert(Choice(KDE, WIN, 0, 2), lambda: win.convert_from_trackball(0)))
        self.assertEqual(win.current_layer, 2)
        self.assertEqual(win.keymap[0], base)
        self.assertEqual(win.keymap[2][:3], [WIN_TAB, ALL_WINDOWS, OWN])
        self.assertIn("(Windows)", win.layer_names[2])
        self.assertTrue(win.preview_bar.cmb_target.isHidden())
        self.assertFalse(win.preview_bar.cmb_reach.isHidden())
        self.assertEqual(win.changes_page.lbl.text(), "")
        win._preview_set_reach(3)
        self.assertEqual(win.keymap[0][3], parse_keycode("TG(2)"))

    def test_a_saved_profile(self):
        win = self.win
        profile = win._full_profile("Desk")
        profile.keymap = [list(r) for r in profile.keymap]
        profile.keymap[1][4] = LOCK
        path = self.store.save_profile(profile)
        self.live.set_keycode(1, 5, 4)
        win.reconnect_device()
        self.assertTrue(self.convert(Choice(KDE, WIN), lambda: win.convert_saved_profile(path)))
        self.assertIn("Desk, converted", win.preview_bar.lbl_title.text())
        self.assertEqual(win.keymap[1][4], parse_keycode("LGUI(KC_L)"))
        self.assertIn("layer 1", win.changes_page.lbl.text())  # button 6 there differs, and isn't a shortcut

    def test_clicking_a_place(self):
        win = self.win
        win.set_ui_mode("expert")
        self.with_program()
        self.convert(Choice(KDE, WIN))
        for args, page in ((("button", 1), "buttons"), (("gesture", max(0, win.model.gesture_cells_col)), "gestures"), (("macro", 0), "macros")):
            win.changes_page.lists.placeClicked.emit(self.number(*args))
            self.assertEqual(win.page, page)
        win.changes_page.lists.placeClicked.emit(self.number("button", 1))
        self.assertEqual(win.selected_col, 1)

    def test_every_entry_has_words(self):
        """Each pair of systems, with everything a new trackball holds."""
        from kloopy.convert_start import item_of
        from kloopy.convert_system import convert_layer, convert_setup
        from kloopy.macro_presets import SYSTEMS

        self.with_program()
        profile = self.win._snapshot().profile
        for old in SYSTEMS:
            for new in SYSTEMS:
                if old == new:
                    continue
                for choice, res in ((Choice(old, new), convert_setup(profile, old, new)),
                                    (Choice(old, new, 0, 3), convert_layer(profile, 0, 3, old, new))):
                    for e in res.entries:
                        item = item_of(profile.model, e, choice)
                        self.assertTrue(item.where and item.old, e)
                        self.assertEqual(bool(item.reason), item.state == CHECK, e)
                        if item.state == CONVERTED:
                            self.assertNotEqual(item.old, item.new, e)

    def test_one_layer_with_a_macro_changes_nothing_else(self):
        self.with_program()
        self.convert(Choice(KDE, WIN, 0, 2))
        self.assertEqual(self.win.keymap[2][3], QK_MACRO + 1)
        self.assertEqual(self.win.changes_page.lbl.text(), "")

    def test_a_layer_file_is_not_a_setup(self):
        from kloopy.layer_transfer import make_layer_profile

        path = self.store.save_profile(make_layer_profile(self.win._full_profile("One"), [1]))
        self.warning.side_effect = None
        self.assertFalse(self.win.convert_saved_profile(path))
        self.assertIsNone(self.win._preview)
        self.assertIn("single layers", self.warning.call_args[0][2])

    def test_where_it_is_offered(self):
        win, asked = self.win, []
        with mock.patch.object(ConvertDialog, "exec", lambda dlg: asked.append((dlg.rb_one.isChecked(), dlg.cmb_layer.currentData()))):
            win.act_convert.trigger()
            next(a for a in win.layer_bar.build_menu(1).actions() if a.text().startswith("Convert")).trigger()
        self.assertEqual(asked, [(False, 0), (True, 1)])
        self.assertIsNone(win._preview)

    def test_not_in_a_preview(self):
        self.convert(Choice(KDE, WIN))
        self.assertFalse(self.convert(Choice(KDE, WIN)))


class PreviewTestsPerLayer(PreviewTests):
    gestures_per_layer = True

    test_a_match_for_what_all_layers_share = None

    def test_a_gesture_of_a_layer(self):
        win = self.win
        col = win.model.gesture_cells_col + 2
        win._write_single_keycode(0, col, ALL_WINDOWS)
        self.convert(Choice(KDE, WIN))
        self.assertIn(2, win.custom_fw_panel.compass._check)
        win.changes_page.lists.chosen.emit(self.number("gesture", col), WIN_TAB)
        self.assertEqual(win.keymap[0][col], WIN_TAB)
        self.assertNotIn(2, win.custom_fw_panel.compass._check)


if __name__ == "__main__":
    unittest.main()
