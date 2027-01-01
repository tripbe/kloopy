"""The Macros page: recording, starting a program, editing steps."""

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from tests_support import qt_app  # noqa: E402
from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kloopy import macro_editor as me, macro_presets, macro_recorder as mr, platform_support  # noqa: E402
from kloopy.devices import MODEL_APLUS  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402
from kloopy.macros import MacroError, MacroStep, encode_macro  # noqa: E402
from kloopy.main_window import MainWindow  # noqa: E402
from kloopy.profiles import ProfileStore  # noqa: E402

SHIFT, ALT, F2, ENTER = 0xE1, 0xE2, 0x3B, 0x28


def kc(ch):
    return {" ": 0x2C}.get(ch) or (0x1E + "1234567890".index(ch) if ch.isdigit() else 0x04 + ord(ch.lower()) - 97)


def typing(*items, gap=120, start=0):
    """Events for characters and (kind, code) pairs; a number is a pause."""
    out, t = [], start
    for it in items:
        if isinstance(it, int):
            t += it
        elif isinstance(it, tuple):
            out.append(mr.KeyEvent(*it, t))
            t += 20
        else:
            for ch in it:
                out += [mr.KeyEvent("down", kc(ch), t), mr.KeyEvent("up", kc(ch), t + 40)]
                t += gap
    return out


def steps(events, delay=50, taps=True, text=True):
    return [(s.kind, s.value) for s in mr.steps_from_events(events, delay, taps, text)]


class RecordedStepsTests(unittest.TestCase):
    def test_words_become_text(self):
        self.assertEqual(steps(typing("vlc", ("down", ENTER), ("up", ENTER))),
                         [("text", "vlc"), ("delay", 80), ("tap", ENTER)])
        self.assertEqual(steps(typing("git status 2")), [("text", "git status 2")])

    def test_shift(self):
        word = typing(("down", SHIFT), "V", ("up", SHIFT), "lc")
        self.assertEqual(steps(word), [("text", "Vlc")])
        # a sign with Shift is elsewhere on other keyboards: keys, and Shift stays for all of it
        mixed = typing(("down", SHIFT), "AB", ("down", kc("1")), ("up", kc("1")), ("up", SHIFT))
        self.assertEqual([k for k, _v in steps(mixed, None)], ["down", "tap", "tap", "tap", "up"])

    def test_letters_that_overlap(self):
        ev = [mr.KeyEvent(*e) for e in (("down", kc("v"), 0), ("down", kc("l"), 60), ("up", kc("v"), 80),
                                        ("down", kc("c"), 110), ("up", kc("l"), 120), ("down", ENTER, 150),
                                        ("up", kc("c"), 160), ("up", ENTER, 190))]
        self.assertEqual(steps(ev, None), [("text", "vlc"), ("tap", ENTER)])

    def test_what_stays_as_keys(self):
        self.assertEqual(steps(typing("a")), [("tap", kc("a"))])
        self.assertEqual(steps(typing(("down", 0xE0), "ac", ("up", 0xE0)), None),
                         [("down", 0xE0), ("tap", kc("a")), ("tap", kc("c")), ("up", 0xE0)])
        held = [mr.KeyEvent("down", kc("w"), 0), mr.KeyEvent("up", kc("w"), 900), *typing("a", start=950)]
        self.assertEqual(steps(held), [("down", kc("w")), ("delay", 900), ("up", kc("w")), ("delay", 50),
                                       ("tap", kc("a"))])
        self.assertEqual([k for k, _v in steps(typing("ab"), None, text=False)], ["tap", "tap"])

    def test_long_pause_splits_text(self):
        ev = typing("ab", 1500, "cd")
        self.assertEqual(steps(ev), [("text", "ab"), ("delay", 1580), ("text", "cd")])
        self.assertEqual(steps(ev, None), [("text", "abcd")])

    def test_nothing_is_lost(self):
        """Every key pressed is in the steps, once, whatever was typed."""
        import random

        rnd = random.Random(6)
        for _ in range(400):
            ev, held, t = [], [], 0
            for _k in range(rnd.randint(1, 25)):
                t += rnd.choice((10, 60, 300, 1200))
                code = rnd.choice((SHIFT, ALT, ENTER, kc("a"), kc("b"), kc("7"), kc(" ")))
                kind = "up" if code in held else "down"
                (held.remove if kind == "up" else held.append)(code)
                ev.append(mr.KeyEvent(kind, code, t))
            ev += [mr.KeyEvent("up", c, t) for c in reversed(held)]
            for delay in (None, 50):
                got, down = [], set()
                for kind, value in steps(ev, delay):
                    if kind == "text":
                        self.assertEqual(down, set(), ev)  # a held key would change the text
                        got += [(kc(c), c.isupper()) for c in value]
                    elif kind in ("tap", "down"):
                        if value != SHIFT:
                            got.append((value, SHIFT in down and value in (kc("a"), kc("b"))))
                        if kind == "down":
                            down.add(value)
                    elif kind == "up":
                        down.discard(value)
                want, shift = [], False
                for e in ev:
                    if e.code == SHIFT:
                        shift = e.kind == "down"
                    elif e.kind == "down":
                        want.append((e.code, shift and e.code in (kc("a"), kc("b"))))
                self.assertEqual((got, down), (want, set()), ev)


class PageTests(unittest.TestCase):
    def setUp(self):
        self.app = qt_app()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dev = MockPloopyDevice(model=MODEL_APLUS)
        self.win = MainWindow(device=self.dev, store=ProfileStore(base_dir=Path(tmp.name)))
        self.win.set_ui_mode("expert")
        self.win.show_page("macros")
        self.win.show()
        self.app.processEvents()
        self.ed = self.win.macro_editor
        self.addCleanup(self.close)

    def close(self):
        self.ed.revert()
        self.win.close()
        self.app.processEvents()

    def slot(self, i=0):
        return [(s.kind, s.value) for s in self.ed.slots()[i].steps]

    def focus_goes_to(self, window, until=None):
        """The window that has the keyboard changes, as after Alt+F2 (None: another program's).
        until: what to wait for; a slow computer can need longer than the timer says."""
        with mock.patch.object(mr.QGuiApplication, "focusWindow", return_value=window):
            self.ed.recorder._on_focus_window(window)
            QTest.qWait(260)
            end = time.monotonic() + 10
            while until and not until() and time.monotonic() < end:
                QTest.qWait(50)

    def test_another_window_takes_the_keyboard(self):
        rec = self.ed.recorder
        rec.setChecked(True)
        rec.feed("down", int(Qt.Key.Key_Alt), 0)
        rec.feed("down", int(Qt.Key.Key_F2), 20)
        self.focus_goes_to(None, until=lambda: not self.ed.lbl_rec_notice.isHidden())
        self.assertFalse(rec.isChecked())
        self.assertIsNone(QApplication.instance().focusWidget() and rec.keyboardGrabber())
        self.assertEqual(self.slot(), [("down", ALT), ("tap", F2), ("up", ALT)])  # nothing stays held
        self.assertFalse(self.ed.lbl_rec_notice.isHidden())
        self.assertIn("Another window took the keyboard", self.ed.lbl_rec_notice.text())
        with mock.patch.object(me, "open_help") as opened:
            self.ed.btn_rec_help.click()
        self.assertEqual(opened.call_args.args[0], "macro-wrong")
        rec.setChecked(True)  # the next recording starts clean
        self.assertTrue(self.ed.lbl_rec_notice.isHidden())
        rec.setChecked(False)

    def test_an_unfinished_shortcut_leaves_no_modifier_behind(self):
        rec, meta, key = self.ed.recorder, int(Qt.Key.Key_Meta), int(Qt.Key.Key_A)
        for before, want in (([], []), ([("down", key), ("up", key)], [("tap", kc("a"))])):
            self.ed.revert()
            rec.setChecked(True)
            for t, (kind, k) in enumerate(before + [("down", int(Qt.Key.Key_Shift)), ("down", meta)]):
                rec.feed(kind, k, t)
            self.focus_goes_to(None)
            self.assertEqual(self.slot(), want)
        self.ed.revert()
        rec.setChecked(True)  # Win pressed and let go is meant
        rec.feed("down", meta, 0)
        rec.feed("up", meta, 20)
        self.focus_goes_to(None)
        self.assertEqual([k for k, _v in self.slot()], ["down", "up"])

    def test_set_on_selected_button_saves_the_macro_first(self):
        self.ed.append_steps([MacroStep("text", "hello")])
        order = []
        with mock.patch.object(self.dev, "write_macro_buffer", side_effect=lambda _d: order.append("macro")), \
                mock.patch.object(self.win, "_apply_keycode_to_selected", side_effect=lambda _k: order.append("button")):
            self.ed.btn_assign.click()
        self.assertEqual(order, ["macro", "button"])
        self.assertFalse(self.ed.is_dirty())
        self.ed.append_steps([MacroStep("text", "more")])
        with mock.patch.object(self.dev, "write_macro_buffer", side_effect=OSError("gone")), \
                mock.patch.object(me.QMessageBox, "warning") as warned, \
                mock.patch.object(self.win, "_apply_keycode_to_selected") as assigned:
            self.ed.btn_assign.click()
        warned.assert_called_once()
        assigned.assert_not_called()

    def test_own_dialog_stops_without_the_note(self):
        dlg = QDialog(self.win)
        dlg.show()
        self.addCleanup(dlg.close)
        self.ed.recorder.setChecked(True)
        self.ed.recorder.feed("down", int(Qt.Key.Key_A), 0)
        self.focus_goes_to(dlg.windowHandle())
        self.assertFalse(self.ed.recorder.isChecked())
        self.assertEqual(self.slot(), [("tap", kc("a"))])
        self.assertTrue(self.ed.lbl_rec_notice.isHidden())

    def test_own_window_getting_the_keyboard_changes_nothing(self):
        self.ed.recorder.setChecked(True)
        self.focus_goes_to(self.win.windowHandle())
        self.assertTrue(self.ed.recorder.isChecked())
        self.ed.recorder.cancel()

    def test_leaving_while_recording(self):
        rec = self.ed.recorder
        rec.setChecked(True)
        rec.feed("down", int(Qt.Key.Key_A), 0)
        self.win.show_page("buttons")
        self.assertFalse(rec.isChecked())
        self.assertEqual(self.slot(), [("tap", kc("a"))])
        self.win.show_page("macros")
        self.ed.revert()
        # closing asks about what was recorded
        rec.setChecked(True)
        rec.feed("down", int(Qt.Key.Key_B), 0)
        with mock.patch("kloopy.saving.QMessageBox.question",
                        return_value=me.QMessageBox.StandardButton.Cancel) as asked:
            self.assertFalse(self.win._confirm_unsaved("closing Kloopy"))
        self.assertIn("macros", asked.call_args.args[2])

    def test_keys_no_macro_can_hold_are_named(self):
        rec = self.ed.recorder
        rec.setChecked(True)
        rec.feed("down", int(Qt.Key.Key_Udiaeresis), 0, "ü")
        rec.setChecked(False)
        self.assertEqual(self.slot(), [])
        self.assertIn("ü", self.ed.lbl_rec_notice.text())

    def test_mac_modifiers(self):
        rec = self.ed.recorder
        with mock.patch.object(platform_support, "IS_MACOS", True):
            rec.setChecked(True)
            rec.feed("down", int(Qt.Key.Key_Control), 0)  # what Qt calls Cmd there
            rec.feed("down", int(Qt.Key.Key_Meta), 10)
            rec.setChecked(False)
        self.assertEqual([v for _k, v in self.slot()], [0xE3, 0xE0, 0xE0, 0xE3])

    def test_start_a_program(self):
        for system, keys in (("KDE / Linux", [ALT, F2]), ("Windows", [0xE3, kc("r")]), ("macOS", [0xE3, 0x2C])):
            got = macro_presets.launch_steps(" vlc ", system)
            self.assertEqual([s.value for s in got[:2]], keys)
            self.assertEqual([(s.kind, s.value) for s in got[4:]], [("text", "vlc"), ("delay", 300), ("tap", ENTER)])
            encode_macro(got)
            # the same shortcut and wait as the ready-made macros, except KRunner's second shortcut
            if system != "KDE / Linux":
                same = [p for p in macro_presets.SYSTEM_PRESETS[system] if p.name.startswith(("Run:", "Spotlight:"))]
                self.assertTrue(same)
                for p in same:
                    self.assertEqual(p.steps()[:4], got[:4])
        with self.assertRaises(MacroError):
            macro_presets.launch_steps("größe")

    def test_start_a_program_button(self):
        with mock.patch.object(me, "ask_program", return_value=("vlc", "VLC")):
            self.ed.btn_launch.click()
        self.assertIn(("text", "vlc"), self.slot())
        self.assertEqual(self.ed.slots()[0].name, "Start VLC")
        with mock.patch.object(me, "ask_program", return_value=None):
            self.ed.select_slot(1)
            self.ed.btn_launch.click()
        self.assertEqual(self.slot(1), [])

    def test_edit_button(self):
        ed = self.ed
        self.assertFalse(ed.btn_edit.isEnabled())
        ed.append_steps([MacroStep("text", "one\n"), MacroStep("delay", 100)])
        ed.step_list.setCurrentRow(0)
        self.assertTrue(ed.btn_edit.isEnabled())
        self.assertFalse(ed.btn_up.isEnabled())
        with mock.patch.object(me.QInputDialog, "getMultiLineText", return_value=("two\n", True)) as asked:
            ed.btn_edit.click()
        self.assertEqual(asked.call_args.args[3], "one\n")  # a line end survives editing
        ed.step_list.setCurrentRow(1)
        self.assertFalse(ed.btn_down.isEnabled())
        with mock.patch.object(me.QInputDialog, "getInt", return_value=(250, True)):
            ed.btn_edit.click()
        self.assertEqual(self.slot(), [("text", "two\n"), ("delay", 250)])

    def test_hint_fits_the_system(self):
        for desktop, word in (("windows", "Win+R"), ("macos", "Cmd+Space"), ("kde", "Meta"), ("gnome", "Super")):
            self.assertIn(word, me.recording_hint(desktop))
            if desktop != "kde":
                self.assertNotIn("Meta", me.recording_hint(desktop))


if __name__ == "__main__":
    unittest.main()
