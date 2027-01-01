"""Macros made at the button or gesture: the macro first, then the button, one Undo step; and "Try It"."""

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
from kloopy import keyboard_layouts as layouts, macro_dialogs as md, macro_start as ms, macro_try as mt  # noqa: E402
from kloopy.custom_channel import CustomChannelClient  # noqa: E402
from kloopy.devices import MODEL_APLUS  # noqa: E402
from kloopy.hid_device import HidDeviceError, MockPloopyDevice  # noqa: E402
from kloopy.keycodes import QK_MACRO  # noqa: E402
from kloopy.macros import MacroError, MacroSlot, MacroStep, macro_title, shown_steps  # noqa: E402
from kloopy.main_window import MainWindow  # noqa: E402
from kloopy.pages import BASIC, EXPERT  # noqa: E402
from kloopy.profiles import ProfileStore  # noqa: E402
from kloopy.saving import ON_SAVE  # noqa: E402

GERMAN = "de-mac" if sys.platform == "darwin" else "de"  # which one Kloopy names first


def stored(text, layout="us", *more):
    return layouts.stored_slot(MacroSlot("", [MacroStep("text", text), *more], layout))


class CompareTests(unittest.TestCase):
    def test_what_a_macro_types(self):
        self.assertEqual(mt.expected_text(stored("a\nb", "de", MacroStep("delay", 5), MacroStep("tap", 0x28))), "a\nb\n")
        self.assertEqual(mt.expected_text(stored("{@}", "de")), "{@}")  # AltGr is part of the text
        self.assertIsNone(mt.expected_text(stored("a", "us", MacroStep("tap", 0x3B))))
        self.assertIsNone(mt.expected_text(MacroSlot()))

    def test_results(self):
        slot = stored("Grüße, y/z", "de")
        for got, finished, state in (("", True, mt.WAITING), ("Grü", False, mt.WAITING), ("Grü", True, mt.WRONG),
                                     ("Grüße, y/z", False, mt.WORKED), ("Grüße, y/z" * 2, True, mt.WORKED),
                                     ("gRÜSSE", True, mt.WRONG)):
            self.assertEqual(mt.compare(slot, got, finished).state, state, got)
        self.assertIn("Only the beginning", mt.compare(slot, "Grü", True).text)
        self.assertIn("Caps Lock", mt.compare(stored("Abc"), "aBC", True).text)

    def test_notices_another_layout(self):
        slot = stored("yes/no")
        got = mt.typed_with(slot, "de")
        self.assertNotEqual(got, "yes/no")
        found = mt.compare(slot, got, True)
        self.assertEqual(found.layout, GERMAN)
        self.assertIn(f"{layouts.LAYOUTS[GERMAN].name} instead of US", found.text)
        new = mt.for_layout(slot, "de")
        self.assertEqual(mt.expected_text(new), "yes/no")
        self.assertEqual(mt.typed_with(new, "de"), "yes/no")
        # a layout that can't type it is named, not offered
        slot = stored("²y", "de")
        found = mt.compare(slot, mt.typed_with(slot, "us") or "", True)
        self.assertEqual(found.layout, "")
        with self.assertRaises(MacroError):
            mt.for_layout(slot, "us")

    def test_slower(self):
        slot = MacroSlot("x", [MacroStep("delay", 400), MacroStep("text", "a"), MacroStep("delay", 50000)])
        self.assertEqual([s.value for s in mt.slower(slot).steps], [800, "a", 60000])
        self.assertEqual(slot.steps[0].value, 400)


class Case(unittest.TestCase):
    def setUp(self):
        self.app = qt_app()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = ProfileStore(base_dir=Path(tmp.name))
        self.win = self.window()

    def window(self, **kw):
        dev = MockPloopyDevice(model=MODEL_APLUS, **kw)
        win = MainWindow(device=dev, store=self.store)
        win.macro_editor.default_layout = "us"
        self.addCleanup(self.close, win)
        return win

    def close(self, win):
        win.macro_editor.revert()
        win.close()
        self.app.processEvents()

    def answer(self, fill):
        """The next macro window is filled in and saved."""
        def run(dlg):
            fill(dlg)
            dlg.btn_save.click()
            return dlg.result()
        return mock.patch.object(md._MacroDialog, "exec", run)

    def text(self, text):
        return self.answer(lambda dlg: dlg.edt_text.setPlainText(text))

    def slot(self, i=0):
        return self.win.macro_editor.saved_slots()[i]


class NewMacroTests(Case):
    def test_the_macro_comes_first_and_undo_takes_both_back(self):
        for mode in (BASIC, EXPERT):
            win = self.win = self.window()
            win.set_ui_mode(mode)
            win._on_button_selected(2)
            before, order, dev = win.keymap[0][2], [], win.device
            write, assign = dev.write_macro_buffer, dev.set_keycode
            with self.text("Hello there"), \
                    mock.patch.object(dev, "write_macro_buffer", side_effect=lambda d: (order.append("macro"), write(d))), \
                    mock.patch.object(dev, "set_keycode", side_effect=lambda *a: (order.append("button"), assign(*a))):
                self.assertTrue(win.new_macro(ms.TEXT))
            self.assertEqual(order, ["macro", "button"])
            self.assertEqual((win.keymap[0][2], macro_title(0, self.slot())), (QK_MACRO, "Hello there"))
            self.assertEqual(win._basic_title(2), "Button 3: Hello there")
            self.assertEqual(len(win._undo_stack), 1)
            win._undo()
            self.assertEqual((win.keymap[0][2], self.slot().steps), (before, []))
            self.assertEqual(win._undo_stack, [])

    def test_a_gesture_and_a_wheel(self):
        win = self.win
        win.show_page("gestures")
        win.custom_fw_panel.select_gesture(4)
        before = win.custom_fw_panel.gesture_code()
        with self.text("left"):
            self.assertTrue(win.new_macro(ms.TEXT))
        self.assertEqual(win.custom_fw_panel.gesture_code(), QK_MACRO)
        self.assertEqual(len(win._undo_stack), 1)
        client = CustomChannelClient(win.device.xfer)
        self.assertEqual(client.read_gestures().keycodes[4], QK_MACRO)
        win._undo()
        self.assertEqual((win.custom_fw_panel.gesture_code(), self.slot().steps), (before, []))
        win.show_page("buttons")
        win._on_button_selected(7)
        win.wheel_target_buttons["cw"].setChecked(True)
        press = win.keymap[0][7]
        with self.text("turn"):
            self.assertTrue(win.new_macro(ms.TEXT))
        self.assertEqual((win.custom_fw_panel.cfg.wheels.layers[0].right_cw, win.keymap[0][7]), (QK_MACRO, press))
        self.assertIn("wheel 8, turning ↻", win._uses_of_macro(0)[0])

    def test_gestures_per_layer(self):
        win = self.win = self.window(layer_gestures=True)
        win.show_page("gestures")
        win.custom_fw_panel.select_gesture(6)
        with self.text("up"):
            self.assertTrue(win.new_macro(ms.TEXT))
        self.assertEqual(win.keymap[win.current_layer][win.model.gesture_cells_col + 6], QK_MACRO)

    def test_a_program_in_the_layout_of_the_computer(self):
        def fill(dlg):
            dlg.edt_program.setText("xyz")
            dlg.cmb_layout.setCurrentIndex(dlg.cmb_layout.findData("de"))
        with self.answer(fill):
            self.assertTrue(self.win.new_macro(ms.PROGRAM))
        slot = self.slot()
        self.assertEqual((slot.name, slot.layout), ("Open xyz", "de"))
        self.assertIn(("text", "xzy"), [(s.kind, s.value) for s in slot.steps])
        self.assertIn(("text", "xyz"), [(s.kind, s.value) for s in shown_steps(slot)])
        self.assertEqual(self.win.macro_editor.default_layout, "de")  # suggested next time
        self.assertEqual(self.store.load_ui_state()["macro_layout"], "de")

    def test_what_the_trackball_cannot_hold(self):
        seen = []

        def look(dlg):
            for text in ("", "ł", "x" * 9000, "ok"):
                dlg.edt_text.setPlainText(text)
                seen.append((dlg.btn_save.isEnabled(), dlg.lbl_problem.text()))
        with self.answer(look):
            self.win.new_macro(ms.TEXT)
        self.assertEqual([ok for ok, _t in seen], [False, False, False, True])
        self.assertIn("no key for: ł", seen[1][1])
        self.assertIn("Too long", seen[2][1])

    def test_cancel_and_errors_change_nothing(self):
        win = self.win
        before = [list(r) for r in win.keymap]
        with mock.patch.object(md._MacroDialog, "exec", return_value=0):
            self.assertFalse(win.new_macro(ms.TEXT))
        with self.text("abc"), mock.patch.object(win.device, "write_macro_buffer", side_effect=HidDeviceError("gone")), \
                mock.patch.object(win, "_warn") as warned:
            self.assertFalse(win.new_macro(ms.TEXT))
        self.assertIn("gone", warned.call_args.args[1])
        self.assertEqual((win.keymap, win._undo_stack), (before, []))

    def test_an_unfinished_macro_is_not_lost(self):
        self.win.macro_editor.append_steps([MacroStep("text", "draft")])
        with mock.patch.object(self.win, "_warn") as warned, mock.patch.object(md._MacroDialog, "exec") as opened:
            self.assertFalse(self.win.new_macro(ms.TEXT))
        warned.assert_called_once()
        opened.assert_not_called()
        self.assertTrue(self.win.macro_editor.is_dirty())

    def test_with_save_later_only_the_button_waits(self):
        self.win.set_saving_mode(ON_SAVE)
        self.win._on_button_selected(2)
        before = self.win.keymap[0][2]
        with self.text("abc"):
            self.assertTrue(self.win.new_macro(ms.TEXT))
        self.assertTrue(self.slot().steps)
        self.assertEqual((self.win.keymap[0][2], self.win._saved_keymap[0][2]), (QK_MACRO, before))
        self.win._undo()
        self.assertEqual((self.win.keymap[0][2], self.slot().steps), (before, []))


class SlotTests(Case):
    def fill(self, n):
        self.win._write_macros([MacroSlot(f"m{i}", [MacroStep("text", "x")]) for i in range(n)])

    def test_an_empty_slot_that_a_button_runs_is_left_alone(self):
        self.win.keymap[1][3] = QK_MACRO
        self.win._saved_keymap[1][3] = QK_MACRO + 1  # what the trackball still has
        self.assertEqual(self.win._slot_for_new_macro(), 2)

    def test_all_full(self):
        n = self.win._macro_count
        self.fill(n)
        self.win.keymap[0][2] = QK_MACRO
        with mock.patch.object(ms.QInputDialog, "getItem", side_effect=lambda *a: (a[3][1], True)) as asked:
            self.assertEqual(self.win._slot_for_new_macro(), 2)
        self.assertEqual(len(asked.call_args.args[3]), n - 1)
        with mock.patch.object(ms.QInputDialog, "getItem", return_value=("", False)):
            self.assertIsNone(self.win._slot_for_new_macro())
        for i in range(n):
            self.win.keymap[1 + i // 8][i % 8] = QK_MACRO + i
        with mock.patch.object(self.win, "_warn") as warned:
            self.assertIsNone(self.win._slot_for_new_macro())
        warned.assert_called_once()


class EditTests(Case):
    def setUp(self):
        super().setUp()
        self.win._write_macros([MacroSlot("one", [MacroStep("text", "one")])])
        self.win._on_button_selected(2)
        self.win._apply_keycode_to_selected(QK_MACRO)
        self.win._undo_stack.clear()

    def longer(self, dlg):
        dlg.editor.append_steps([MacroStep("text", "!")])

    def test_edit(self):
        with self.answer(self.longer):
            self.assertTrue(self.win.edit_macro())
        self.assertEqual(mt.expected_text(self.slot()), "one!")
        self.assertEqual(len(self.win._undo_stack), 1)
        self.win._undo()
        self.assertEqual(mt.expected_text(self.slot()), "one")
        self.assertEqual(self.win.keymap[0][2], QK_MACRO)

    def choose(self, starts):
        def run(box):
            button, = [b for b in box.buttons() if b.text().replace("&", "").startswith(starts)]
            button.click()
            return 0
        return mock.patch.object(ms.QMessageBox, "exec", run)

    def test_used_elsewhere(self):
        self.win.keymap[1][4] = QK_MACRO
        with self.choose("Cancel"), self.answer(self.longer):
            self.assertFalse(self.win.edit_macro())
        with self.choose("Only button 3"), self.answer(self.longer):
            self.assertTrue(self.win.edit_macro())
        self.assertEqual((self.win.keymap[0][2], self.win.keymap[1][4]), (QK_MACRO + 1, QK_MACRO))
        self.assertEqual([mt.expected_text(self.slot(i)) for i in (0, 1)], ["one", "one!"])
        self.win.keymap[0][2] = QK_MACRO
        with self.choose("Change Everywhere"), self.answer(self.longer):
            self.assertTrue(self.win.edit_macro())
        self.assertEqual(mt.expected_text(self.slot()), "one!")

    def test_the_window_asks_before_dropping_changes(self):
        dlg = md.StepsMacroDialog("x", self.slot(), 100, "us", lambda _s: "")
        self.addCleanup(dlg.deleteLater)
        self.assertFalse(dlg.btn_save.isEnabled())
        self.longer(dlg)
        self.assertTrue(dlg.btn_save.isEnabled())
        box = md.QMessageBox.StandardButton
        for answer, open_ in ((box.Cancel, True), (box.Discard, False)):
            dlg.show()
            with mock.patch.object(md.QMessageBox, "question", return_value=answer):
                dlg.reject()
            self.assertEqual(dlg.isVisible(), open_)

    def test_used_by_on_the_macros_page(self):
        self.win.set_ui_mode(EXPERT)
        self.win.show_page("macros")
        ed = self.win.macro_editor
        ed.select_slot(0)
        self.assertEqual(ed.lbl_uses.text(), "Used by: button 3 on layer 0")
        ed.select_slot(1)
        self.assertIn("nothing", ed.lbl_uses.text())

    def test_what_is_offered(self):
        for mode in (BASIC, EXPERT):
            self.win.set_ui_mode(mode)
            self.win.show_page("buttons")
            for col, has in ((2, True), (0, False)):
                self.win._on_button_selected(col)
                self.assertEqual(self.win.picker.macro_row.isHidden(), not has)
                menu = self.win.build_button_menu(col)
                sub, = [a.menu() for a in menu.actions() if a.text() == "Macro"]
                self.assertEqual("Edit Macro…" in [a.text() for a in sub.actions()], has)
                menu.deleteLater()
            self.assertEqual(self.win.picker.btn_new_macro.isHidden(), mode == BASIC)
        self.win._macro_count = 0
        self.win._refresh_canvas_and_summary()
        self.assertTrue(self.win.picker.tiles.macro_tiles[0].isHidden())


class TryTests(Case):
    def dialog(self, slot, change=lambda _s: True):
        dlg = md.TryMacroDialog(slot, "Now press button 3", change)
        self.addCleanup(dlg.deleteLater)
        self.addCleanup(dlg.reject)
        return dlg

    def test_works(self):
        dlg = self.dialog(stored("Hi\nyou"))
        dlg.field.setPlainText("Hi\n")
        self.assertEqual(dlg.lbl_result.text(), "")
        dlg.field.setPlainText("Hi\nyou")
        self.assertIn("It works", dlg.lbl_result.text())

    def test_the_timer_ends_with_the_window(self):
        dlg = self.dialog(stored("Hi"))
        dlg.field.setPlainText("H")
        self.assertTrue(dlg._timer.isActive())
        dlg.reject()
        self.assertFalse(dlg._timer.isActive())

    def test_change_the_layout(self):
        changed = []
        slot = stored("yes")
        dlg = self.dialog(slot, lambda s: changed.append(s) or True)
        dlg.field.setPlainText(mt.typed_with(slot, "de"))
        self.assertTrue(dlg.btn_layout.isHidden())
        dlg._judge(True)
        self.assertEqual(dlg.btn_layout.text(), f"Change to {layouts.LAYOUTS[GERMAN].name}")
        dlg.btn_layout.click()
        self.assertEqual((changed[0].layout, dlg.field.toPlainText()), (GERMAN, ""))
        dlg.field.setPlainText("yes")
        self.assertIn("It works", dlg.lbl_result.text())

    def test_a_program_can_wait_longer(self):
        changed = []
        slot = MacroSlot("", [MacroStep("tap", 0x3B), MacroStep("delay", 400), MacroStep("text", "vlc")])
        dlg = self.dialog(slot, lambda s: changed.append(s) or True)
        self.assertTrue(dlg.field.isHidden())
        dlg.btn_slower.click()
        dlg.btn_slower.click()
        self.assertEqual([s.steps[1].value for s in changed], [800, 1600])

    def test_only_with_a_real_trackball(self):
        self.assertFalse(self.win._can_try_macros())
        with mock.patch.object(ms, "MockPloopyDevice", str):
            self.assertTrue(self.win._can_try_macros())
            self.win.set_saving_mode(ON_SAVE)
            self.assertFalse(self.win._can_try_macros())

    def test_save_and_try(self):
        def run(dlg):
            dlg.edt_text.setPlainText("abc")
            dlg.btn_try.click()
            return dlg.result()
        self.win._on_button_selected(2)
        with mock.patch.object(ms, "MockPloopyDevice", str), mock.patch.object(md._MacroDialog, "exec", run), \
                mock.patch.object(self.win, "_try_macro") as tried:
            self.assertTrue(self.win.new_macro(ms.TEXT))
        self.assertEqual((tried.call_args.args[0], tried.call_args.args[1].how), (0, "Now press button 3"))


if __name__ == "__main__":
    unittest.main()
