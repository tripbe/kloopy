"""The line in the main window that offers this computer's shortcuts, with a simulated trackball."""

import copy
import json
import logging
import unittest
from unittest import mock

import test_button_test as tb  # noqa: E402  (sets up Qt)

from kloopy import convert_start, system_offer  # noqa: E402
from kloopy import system_switch as sw  # noqa: E402
from kloopy.convert_system import LINUX as L, WINDOWS as W, program_of  # noqa: E402
from kloopy.keycodes import QK_MACRO, parse_keycode as k  # noqa: E402
from kloopy.macro_presets import launch_steps  # noqa: E402
from kloopy.macros import MacroSlot  # noqa: E402
from kloopy.plain_text import QMessageBox  # noqa: E402

from PyQt6.QtWidgets import QApplication  # noqa: E402

OVERVIEW, MAXIMIZE, TOP = k("LGUI(KC_W)"), k("LGUI(KC_PGUP)"), k("LGUI(KC_UP)")
WIN_OVERVIEW, WIN_MAXIMIZE, WIN_TOP = k("LGUI(KC_TAB)"), k("LGUI(KC_UP)"), k("LGUI(LALT(KC_UP))")


class OfferTests(tb.ButtonTestCase):
    def setUp(self):
        super().setUp()
        self.system = L
        for module in (system_offer, convert_start):
            self.patch(mock.patch.object(module, "system_for_this_computer", lambda: self.system))
        self.patch(mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes))
        self.patch(mock.patch.object(self.win, "_look_up_serial", lambda: "E660SERIALa"))
        self.offer = self.win.system_offer
        self.addCleanup(self.leave_nothing)  # or closing the window would ask

    def leave_nothing(self):
        self.win.close_preview("the end", always_ask=False)
        self.win.discard_pending(drafts=True)

    def at(self, system):
        """The trackball is plugged into a computer with this system. Each keeps its own settings folder."""
        self.system = system
        self.win.store = type(self.win.store)(base_dir=self.tmp / system.split()[0])
        self.win.reconnect_device()
        self.win._look_at_system()

    def put(self, *codes):
        """On the trackball, not by this window."""
        for col, code in enumerate(codes):
            self.main.set_keycode(0, 2 + col, code)

    def keys(self, n=2):
        return self.main.get_keymap()[0][2:2 + n]

    def edit(self, col, code):
        self.win._write_single_keycode(0, col, code)
        self.win._look_at_system()

    def memory(self, system):
        return sw.SystemSetups(self.tmp / system.split()[0]).get("aplus", "E660SERIALa")

    def shown(self):
        return not self.offer.isHidden()

    def test_shown_only_for_another_system(self):
        self.at(W)
        self.assertFalse(self.shown())  # nothing to go by
        self.put(OVERVIEW, MAXIMIZE)
        self.at(L)
        self.assertFalse(self.shown())
        self.at(W)
        self.assertTrue(self.shown())
        self.assertEqual((self.offer.lbl.text(), self.offer.btn_switch.text()),
                         ("These shortcuts are for KDE / Linux.", "Switch to Windows"))
        self.assertIsNone(QApplication.activeModalWidget())
        for mode in ("basic", "expert"):
            self.win.set_ui_mode(mode)
            self.assertTrue(self.offer.isVisible(), mode)

    def test_not_in_the_offline_preview(self):
        self.put(OVERVIEW, MAXIMIZE)
        self.main.device_path = None
        self.patch(mock.patch.object(tb.Ball, "connect", tb.MockPloopyDevice.connect))
        self.at(W)
        self.assertFalse(self.shown())
        self.assertFalse((self.tmp / "Windows" / sw.FILE).exists())

    def test_one_click(self):
        self.put(OVERVIEW, MAXIMIZE)
        self.at(W)
        steps = len(self.win._undo_stack)
        self.offer.btn_switch.click()
        self.assertIsNone(self.win._preview)
        self.assertEqual(self.keys(), [WIN_OVERVIEW, WIN_MAXIMIZE])
        self.assertEqual(len(self.win._undo_stack), steps + 1)
        self.assertTrue(list((self.tmp / "Windows").rglob("*pre_import_switched*")))
        self.assertIn("Switched to Windows: layer 0: 2 button", self.win.statusBar().currentMessage())
        self.win._look_at_system()
        self.assertFalse(self.shown())
        self.assertTrue(self.memory(W).own)

    def test_undo_forgets(self):
        self.put(OVERVIEW, MAXIMIZE)
        self.at(W)
        self.offer.btn_switch.click()
        self.win._look_at_system()
        self.edit(4, k("KC_F5"))
        self.win._undo()
        self.win._undo()
        self.win._look_at_system()
        self.assertEqual(self.keys(), [OVERVIEW, MAXIMIZE])
        self.assertEqual(self.memory(W), sw.Memory())
        self.assertTrue(self.shown())

    def test_there_and_back(self):
        """With an open question, a choice in the preview and a macro; later nothing is asked any more."""
        self.put(OVERVIEW, TOP, QK_MACRO, MAXIMIZE)
        self.at(L)
        slots = self.win.macro_editor.saved_slots()
        slots[0] = MacroSlot("Editor", launch_steps("kate", L))
        self.win._write_macros(slots)
        self.win._look_at_system()
        kde = self.keys(3), self.win.macro_editor.saved_slots()[0].steps

        self.at(W)
        self.offer.btn_switch.click()
        self.assertIsNotNone(self.win._preview)
        self.assertEqual(self.keys(), [OVERVIEW, TOP])  # nothing written yet
        entries = self.win._preview.conversion.entries
        number = next(i for i, e in enumerate(entries) if e.kind == "button" and e.index == 3)
        self.win._choose_match(number, WIN_TOP)
        self.win._name_program(next(i for i, e in enumerate(entries) if e.kind == "macro" and e.index == 0), "notepad")
        self.assertTrue(self.win.commit_preview())
        self.win._look_at_system()
        self.assertFalse(self.shown())
        windows = self.keys(3), self.win.macro_editor.saved_slots()[0].steps
        self.assertEqual(windows[0][:2], [WIN_OVERVIEW, WIN_TOP])

        self.at(L)
        self.assertTrue(self.shown())
        self.offer.btn_switch.click()
        entries = self.win._preview.conversion.entries  # "notepad" was never seen here
        left = [i for i, e in enumerate(entries) if e.status == "check"]
        self.assertEqual([entries[i].kind for i in left], ["macro"])
        self.win._name_program(left[0], "kate")
        self.assertTrue(self.win.commit_preview())
        self.assertEqual(self.keys(3), kde[0])
        self.assertEqual(program_of(self.win.macro_editor.saved_slots()[0]), (L, "kate"))
        kde = self.keys(3), self.win.macro_editor.saved_slots()[0].steps

        # answered in the preview, the macro waits 500 ms instead of 400: Windows asks once more
        self.at(W)
        self.offer.btn_switch.click()
        entries = self.win._preview.conversion.entries
        left = [i for i, e in enumerate(entries) if e.status == "check"]
        self.assertEqual([entries[i].kind for i in left], ["macro"])
        self.win._name_program(left[0], "notepad")
        self.assertTrue(self.win.commit_preview())
        windows = self.keys(3), self.win.macro_editor.saved_slots()[0].steps
        for system, want in ((L, kde), (W, windows), (L, kde)):
            self.at(system)
            self.offer.btn_switch.click()
            self.assertIsNone(self.win._preview, system)
            self.assertEqual((self.keys(3), self.win.macro_editor.saved_slots()[0].steps), want)

    def test_undo_after_the_preview(self):
        self.put(OVERVIEW, TOP, MAXIMIZE)
        self.at(W)
        self.offer.btn_switch.click()
        self.assertTrue(self.win.commit_preview())
        self.assertTrue(self.memory(W).pairs)
        self.win._undo()
        self.assertEqual(self.keys(), [OVERVIEW, TOP])
        self.assertEqual(self.memory(W), sw.Memory())

    def test_discarded_preview(self):
        self.put(OVERVIEW, TOP, MAXIMIZE)
        self.at(W)
        self.offer.btn_switch.click()
        self.assertFalse(self.shown())
        self.win.close_preview("testing", always_ask=False)
        self.win._look_at_system()
        self.assertEqual((self.keys(), self.memory(W), self.shown()), ([OVERVIEW, TOP], sw.Memory(), True))

    def test_a_save_is_remembered(self):
        self.put(OVERVIEW, MAXIMIZE)
        self.at(L)
        self.assertEqual(self.memory(L).own["button:0:2:"], OVERVIEW)
        self.edit(4, k("LSFT(KC_F12)"))
        self.assertEqual(self.memory(L).own["button:0:4:"], k("LSFT(KC_F12)"))
        self.at(W)
        self.edit(4, k("KC_F5"))  # with the offer still open
        self.assertEqual(self.memory(W), sw.Memory())
        self.assertTrue(self.shown())

    def test_waiting_changes_are_not_remembered(self):
        self.put(OVERVIEW, MAXIMIZE)
        self.at(L)
        self.win.set_saving_mode("on_save")
        old = copy.deepcopy(self.memory(L))
        self.edit(4, k("LSFT(KC_F12)"))
        self.assertEqual(self.memory(L), old)
        self.win.save_pending()
        self.win._look_at_system()
        self.assertEqual(self.memory(L).own["button:0:4:"], k("LSFT(KC_F12)"))

    def test_closed_for_this_setup(self):
        self.put(WIN_OVERVIEW, k("LGUI(KC_COMM)"))
        self.at(L)
        self.put(OVERVIEW, MAXIMIZE)
        self.at(L)
        own = self.memory(L)
        self.put(WIN_OVERVIEW, k("LGUI(KC_COMM)"))
        self.at(L)
        self.offer.btn_close.click()
        self.assertFalse(self.shown())
        self.assertEqual(self.memory(L), own)  # closing it doesn't forget this computer's shortcuts
        self.at(L)
        self.assertFalse(self.shown())
        self.edit(4, k("KC_F5"))  # going on with it does
        self.assertFalse(self.shown())
        self.assertEqual(self.memory(L).own["button:0:2:"], WIN_OVERVIEW)
        self.put(k("LGUI(KC_R)"))
        self.at(L)
        self.assertTrue(self.shown())

    def test_unsaved_changes_come_first(self):
        self.put(OVERVIEW, MAXIMIZE)
        self.at(W)
        self.win.set_saving_mode("on_save")
        self.win._write_single_keycode(0, 4, k("KC_F5"))
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Cancel):
            self.offer.btn_switch.click()
        self.assertEqual(self.keys(), [OVERVIEW, MAXIMIZE])
        with mock.patch.object(self.win, "_blocked_by_flash", return_value=True):
            self.offer.btn_switch.click()
        self.assertEqual(self.keys(), [OVERVIEW, MAXIMIZE])

    def test_the_timer_looks(self):
        self.put(OVERVIEW, MAXIMIZE)
        self.system = W
        self.win.reconnect_device()
        self.assertFalse(self.shown())
        self.assertTrue(self.win._look_timer.isActive())
        self.win._look_timer.timeout.emit()
        self.assertTrue(self.shown())

    def test_not_all_written(self):
        """Then nothing is learned: it would look like the user's choice."""
        self.put(OVERVIEW, MAXIMIZE)
        self.at(W)
        with mock.patch.object(self.win, "_write_full_keymap", lambda *a, **kw: True):
            self.offer.btn_switch.click()
        self.assertEqual(self.memory(W), sw.Memory())

    def test_nothing_private_outside_the_file(self):
        lines = []
        handler = logging.Handler()
        handler.emit = lambda r: lines.append(r.getMessage())
        tb.get_logger().addHandler(handler)
        self.addCleanup(tb.get_logger().removeHandler, handler)
        self.put(OVERVIEW, MAXIMIZE, QK_MACRO)
        slots = self.win.macro_editor.saved_slots()
        slots[0] = MacroSlot("", launch_steps("secretprogram", W))
        self.win._write_macros(slots)
        self.at(W)
        self.offer.btn_close.click()
        self.at(W)
        self.win._switch_system()
        text = "\n".join(lines) + json.dumps(self.win.profile_store.load_ui_state())
        self.assertTrue(lines)
        self.assertNotIn("E660SERIAL", text)
        self.assertNotIn("secretprogram", text)


if __name__ == "__main__":
    unittest.main()
