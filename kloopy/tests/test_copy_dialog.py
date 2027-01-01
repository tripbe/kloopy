"""The window that copies one trackball's setup to another, with simulated trackballs."""

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from test_trackball_copy import configured  # noqa: E402
from kloopy.macros import MacroNames  # noqa: E402
from tests_support import patch_window, qt_app  # noqa: E402
from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtGui import QTextDocument  # noqa: E402
from PyQt6.QtWidgets import QInputDialog, QMessageBox  # noqa: E402

from kloopy import backup_dialog
from kloopy import build_dialog as bd  # noqa: E402
from kloopy import copy_dialog as cd  # noqa: E402
from kloopy import firmware_log, name_dialog, trackball_names  # noqa: E402
from kloopy import main_window as mw  # noqa: E402
from kloopy import trackball_copy as tc  # noqa: E402
from kloopy.devices import MODEL_ADEPT, MODEL_APLUS  # noqa: E402
from kloopy.hid_device import DiscoveredDevice, HidDeviceError, MockPloopyDevice  # noqa: E402
from kloopy.profiles import ProfileStore, load_layout_json  # noqa: E402

YES, NO = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No


def found(path, serial="", model=MODEL_APLUS):
    return DiscoveredDevice(path, model, model.name, 0x5043, 0x81DB, serial, "3-1.1")


class Ball(MockPloopyDevice):
    held = False

    def __init__(self, path="", like=None, **kw):
        super().__init__(model=MODEL_APLUS, **kw)
        self.device_path, self.closed = path, 0
        if like is not None:
            tc.write(tc.read_setup(like), self)

    def get_matrix_state(self):
        return [self.held] + [False] * (self.model.cols - 1)

    def close(self):
        self.closed += 1


class CopyCase(unittest.TestCase):
    def setUp(self):
        self.app = qt_app()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.source, self.target = Ball("a", like=configured()), Ball("b")
        self.source_now, self.selected = self.source, []
        self.connected = {"a": self.source, "b": self.target}
        self.serials = {"a": "S-a", "b": "S-b", "c": "S-c", "b2": "S-b"}
        self.saved, self.answers, self.questions = [], [], []
        self.unsaved_ok, self.backup_error = True, None

        def question(_parent, _title, text, *_a):
            self.questions.append(text)
            return self.answers.pop(0)

        p = mock.patch.object(QMessageBox, "question", question)
        p.start()
        self.addCleanup(p.stop)
        for module in (firmware_log, trackball_names):
            p = mock.patch.object(module, "default_config_dir", lambda: self.tmp)
            p.start()
            self.addCleanup(p.stop)

    def window(self):
        def save(setup):
            if self.backup_error:
                raise self.backup_error
            self.saved.append(setup)
            return Path("backup_aplus_pre-copy.json")

        def select(one):
            if self.unsaved_ok:
                self.selected.append(one.path)
                self.source_now = self.connected[one.path]
            return self.unsaved_ok

        dlg = cd.CopyDialog(
            MODEL_APLUS, source=lambda: self.source_now, select=select,
            in_window=lambda: next(found(p, self.serials[p]) for p, ball in self.connected.items() if ball is self.source_now),
            others=lambda: [found(p, self.serials[p]) for p, ball in self.connected.items() if ball is not self.source_now],
            open_device=lambda f: self.connected[f.path], before=lambda: self.unsaved_ok, save_backup=save)
        dlg.show()
        dlg.start()
        dlg._timer.stop()

        def close():
            dlg._stage_now = "done"
            dlg.close()
            dlg.deleteLater()
        self.addCleanup(close)
        return dlg

    def press(self, dlg, ball):
        dlg._poll()
        ball.held = True
        dlg._poll()
        ball.held = False
        dlg._poll()
        dlg._timer.stop()

    def choose(self, dlg, target):
        """From the one in the window to this one."""
        self.press(dlg, self.source)
        self.press(dlg, target)

    def wait(self, dlg):
        until = time.monotonic() + 10
        while dlg.stage == "copying" and time.monotonic() < until:
            self.app.processEvents()
        self.assertNotEqual(dlg.stage, "copying")

    def copy(self, dlg):
        self.answers = [YES]
        dlg.btn_copy.click()
        self.wait(dlg)


class WindowTests(CopyCase):
    def test_copies_after_the_question_and_the_backup(self):
        before, source = tc.read_setup(self.target), tc.read_setup(self.source)
        dlg = self.window()
        self.choose(dlg, self.target)
        self.assertEqual(dlg.stage, "ask")
        self.assertIn("2 buttons", dlg.lbl_diff.text())
        self.assertIn("Macros", dlg.lbl_diff.text())
        self.assertTrue(tc.compare(before, tc.read_setup(self.target)).same)  # nothing yet
        self.answers = [NO]
        dlg.btn_copy.click()
        self.assertEqual((dlg.stage, self.saved), ("ask", []))
        self.copy(dlg)
        self.assertTrue(dlg.status.text().startswith("✔ Copied"), dlg.status.text())
        self.assertIn("Overwrite: the one on the right (Serial …S-b, USB 3-1.1)", self.questions[-1])
        self.assertTrue(tc.compare(before, self.saved[0]).same)
        self.assertTrue(tc.compare(source, tc.read_setup(self.target)).same)
        self.assertTrue(tc.compare(source, tc.read_setup(self.source)).same)
        self.assertEqual((self.target.closed, self.source.closed), (1, 0))

    def test_only_two_presses_decide(self):
        dlg = self.window()
        self.assertEqual(dlg.status.text(), cd.PRESS_FROM)
        self.press(dlg, self.source)
        self.assertEqual((dlg.stage, dlg.status.text(), self.selected), ("press", cd.PRESS_TO, []))
        self.press(dlg, self.source)  # the same one twice doesn't count
        self.assertEqual((dlg.stage, dlg.status.text()), ("press", cd.PRESS_TO))
        self.assertIn("the one you copy from", dlg.lbl_text.text())
        dlg._poll()
        self.target.held = self.source.held = True
        dlg._poll()
        self.assertIn("more than one", dlg.lbl_text.text())
        self.source.held = False
        dlg._poll()  # still held from before
        self.target.held = False
        dlg._poll()
        self.assertIsNone(dlg._chosen)
        self.target.held = True
        dlg._poll()
        dlg._poll()
        self.assertEqual((dlg.stage, dlg.status.text()), ("press", "Let go of the button"))
        self.source.held, self.target.held = True, False
        dlg._poll()
        self.assertEqual(dlg.stage, "press")  # not before all are let go
        self.source.held = False
        dlg._poll()
        self.assertEqual(dlg.stage, "ask")

    def test_the_other_way_round(self):
        """The one that isn't in the window is pressed first: the window switches, and its former one is overwritten."""
        want, old = tc.read_setup(self.target), tc.read_setup(self.source)
        dlg = self.window()
        self.press(dlg, self.target)
        self.assertEqual((self.selected, self.source_now), (["b"], self.target))
        self.assertEqual(self.target.closed, 1)  # never two connections to one trackball
        self.press(dlg, self.target)
        self.assertEqual(dlg.stage, "press")
        self.press(dlg, self.source)
        self.assertEqual(dlg.stage, "ask")
        self.copy(dlg)
        self.assertTrue(tc.compare(want, tc.read_setup(self.source)).same)
        self.assertTrue(tc.compare(want, tc.read_setup(self.target)).same)
        self.assertTrue(tc.compare(old, self.saved[0]).same)

    def test_unsaved_changes_keep_the_window_where_it_is(self):
        dlg = self.window()
        self.unsaved_ok = False
        for ball in (self.source, self.target):
            self.press(dlg, ball)
            self.assertEqual((dlg.stage, dlg.status.text()), ("press", cd.PRESS_FROM))
            self.assertIs(self.source_now, self.source)
        self.unsaved_ok = True
        self.choose(dlg, self.target)
        self.assertEqual(dlg.stage, "ask")

    def test_the_cards(self):
        firmware_log.record("aplus", "S-b", "x.uf2", "0", firmware_log.READY, None, base=self.tmp)
        dlg = self.window()
        self.assertEqual([c.stack.currentWidget() for c in (dlg.card_from, dlg.card_to)],
                         [dlg.card_from.lbl_empty, dlg.card_to.lbl_empty])
        self.press(dlg, self.source)
        self.assertIs(dlg.card_from.stack.currentWidget(), dlg.card_from.picture)
        self.assertIs(dlg.card_to.stack.currentWidget(), dlg.card_to.lbl_empty)
        self.assertIn("Serial …S-a", dlg.card_from.lbl_about.text())
        self.assertNotIn("Flashed", dlg.card_from.lbl_about.text())
        self.press(dlg, self.target)
        self.assertIn("Serial …S-b · USB 3-1.1\nFlashed by Kloopy: 2", dlg.card_to.lbl_about.text())
        self.assertEqual(dlg.card_from.picture._keycodes, self.source.get_keymap()[0])

        def lit():
            return any(dlg.card_from.picture._pressed_cols), any(dlg.card_to.picture._pressed_cols)
        for ball, want in ((self.source, (True, False)), (self.target, (False, True)), (None, (False, False))):
            self.source.held, self.target.held = ball is self.source, ball is self.target
            dlg._poll()
            self.assertEqual(lit(), want)
        self.assertEqual(dlg.stage, "ask")
        self.assertIn("⚠", dlg.card_to.lbl_title.text())

    def test_names(self):
        trackball_names.put("S-a", "Desk")
        dlg = self.window()
        self.choose(dlg, self.target)
        self.assertIn("Desk (A+)", dlg.card_from.lbl_about.text())
        self.assertTrue(dlg.card_from.btn_name.isHidden())
        got = []
        dlg.named.connect(lambda: got.append(1))
        answers = [("desk", True), ("Travel", True)]  # the first one is taken
        with mock.patch.object(name_dialog.QInputDialog, "getText", side_effect=lambda *a: answers.pop(0)), \
                mock.patch.object(QMessageBox, "warning") as told:
            dlg.card_to.btn_name.click()
        self.assertIn("already called", told.call_args[0][2])
        self.assertEqual((got, dlg.card_to.btn_name.isHidden()), ([1], True))
        self.assertIn("Travel (A+)", dlg.card_to.lbl_about.text())
        self.copy(dlg)
        self.assertIn("Overwrite: Travel (A+), on the right", self.questions[-1])
        self.assertEqual(dlg.status.text(), "✔ Copied to Travel")
        self.assertEqual(trackball_names.get("S-b"), "Travel")  # it stays with the trackball
        dlg.btn_back.click()
        self.wait(dlg)
        self.assertEqual(dlg.status.text(), "✔ Travel has its old setup again")

    def test_swap(self):
        want, old = tc.read_setup(self.target), tc.read_setup(self.source)
        dlg = self.window()
        self.assertFalse(dlg.btn_swap.isEnabled())
        self.choose(dlg, self.target)
        dlg.btn_swap.click()
        dlg._timer.stop()
        self.assertEqual((dlg.stage, self.source_now, dlg._chosen[1]), ("ask", self.target, self.source))
        self.assertNotIn("meantime", dlg.lbl_diff.text())
        self.assertEqual((dlg.card_from.found.serial, dlg.card_to.found.serial), ("S-b", "S-a"))
        dlg.btn_swap.click()
        dlg._timer.stop()
        self.assertEqual((dlg.card_from.found.serial, dlg.card_to.found.serial), ("S-a", "S-b"))
        self.unsaved_ok = False  # the window stays, and so does the direction
        dlg.btn_swap.click()
        dlg._timer.stop()
        self.assertEqual((dlg.stage, dlg.card_from.found.serial, dlg._chosen[1]), ("ask", "S-a", self.target))
        self.unsaved_ok = True
        dlg.btn_swap.click()
        self.copy(dlg)
        self.assertTrue(tc.compare(want, tc.read_setup(self.source)).same)
        self.assertTrue(tc.compare(old, self.saved[0]).same)

    def test_no_serial_number_in_the_log(self):
        self.serials.update(a="E660SECRET01", b="E660SECRET02")
        with self.assertLogs(cd.get_logger(), "DEBUG") as log:
            dlg = self.window()
            self.choose(dlg, self.target)
            dlg.btn_swap.click()
            self.copy(dlg)
            dlg.btn_back.click()
            self.wait(dlg)
        self.assertNotIn("ET01", "".join(log.output))
        self.assertNotIn("ET02", "".join(log.output))
        self.assertIn("…ET02", self.questions[-1])

    def test_undo_after_a_copy(self):
        before = tc.read_setup(self.target)
        dlg = self.window()
        self.choose(dlg, self.target)
        self.copy(dlg)
        self.assertEqual((dlg.btn_back.isHidden(), dlg.btn_back.text()), (False, "Undo: Put the Backup Back"))
        self.assertFalse(tc.compare(before, tc.read_setup(self.target)).same)
        dlg.btn_back.click()
        self.wait(dlg)
        self.assertTrue(tc.compare(before, tc.read_setup(self.target)).same)
        self.assertTrue(dlg.btn_back.isHidden())

    def test_a_button_held_from_the_start_does_not_choose(self):
        self.target.held = True
        dlg = self.window()
        dlg._poll()
        dlg._poll()
        self.target.held = False
        dlg._poll()
        self.assertEqual((dlg.status.text(), self.selected), (cd.PRESS_FROM, []))

    def test_three_trackballs(self):
        third = self.connected["c"] = Ball("c")
        dlg = self.window()
        self.choose(dlg, third)
        self.assertEqual((third.closed, self.target.closed), (0, 1))
        untouched = tc.read_setup(self.target)
        self.copy(dlg)
        self.assertTrue(tc.compare(tc.read_setup(self.source), tc.read_setup(third)).same)
        self.assertTrue(tc.compare(untouched, tc.read_setup(self.target)).same)

    def test_nothing_to_do_or_not_possible(self):
        self.connected["b"] = self.target = Ball("b", like=self.source)
        dlg = self.window()
        self.choose(dlg, self.target)
        self.assertEqual(dlg.stage, "done")
        self.assertIn("already have the same", dlg.status.text())
        self.connected["b"] = self.target = Ball("b", layer_gestures=True)
        dlg = self.window()
        self.choose(dlg, self.target)
        self.assertEqual(dlg.stage, "done")
        self.assertIn("Flash it", dlg.lbl_text.text())
        self.assertFalse(dlg.btn_copy.isVisible())

    def test_changed_since_it_was_shown(self):
        dlg = self.window()
        self.choose(dlg, self.target)
        self.source.set_keycode(1, 1, 0x0007)
        dlg.btn_copy.click()  # no question yet: the new difference is shown first
        self.assertEqual((dlg.stage, self.questions, self.saved), ("ask", [], []))
        self.assertIn("in the meantime", dlg.lbl_diff.text())
        self.copy(dlg)
        self.assertEqual(self.target.get_keymap()[1][1], 0x0007)

    def test_an_error_text_is_shown_as_it_is(self):
        dlg = self.window()
        dlg._end("✖ No", "a <b> & c")
        doc = QTextDocument()
        text = dlg.lbl_text.text()
        doc.setHtml(text) if Qt.mightBeRichText(text) else doc.setPlainText(text)
        self.assertEqual(doc.toPlainText(), "a <b> & c")
        dlg._end("✖ No", "R&D")  # nothing here looks like HTML once it is escaped
        doc.setHtml(dlg.lbl_text.text()) if Qt.mightBeRichText(dlg.lbl_text.text()) else doc.setPlainText(dlg.lbl_text.text())
        self.assertEqual(doc.toPlainText(), "R&D")

    def test_no_backup_no_copy(self):
        self.backup_error = OSError("disk full")
        before = tc.read_setup(self.target)
        dlg = self.window()
        self.choose(dlg, self.target)
        self.answers = [YES]
        dlg.btn_copy.click()
        self.assertEqual(dlg.stage, "done")
        self.assertIn("disk full", dlg.lbl_text.text())
        self.assertTrue(tc.compare(before, tc.read_setup(self.target)).same)

    def test_unsaved_changes_first(self):
        dlg = self.window()
        self.choose(dlg, self.target)
        self.unsaved_ok = False
        dlg.btn_copy.click()
        self.assertEqual((dlg.stage, self.questions), ("ask", []))

    def test_goes_away_while_writing_and_gets_its_backup_back(self):
        before = tc.read_setup(self.target)
        dlg = self.window()
        self.choose(dlg, self.target)
        with mock.patch.object(self.target, "write_macro_buffer", side_effect=HidDeviceError("gone")):
            self.copy(dlg)
        self.assertIn("mix of both", dlg.status.text())
        self.assertFalse(tc.compare(before, tc.read_setup(self.target)).same)
        self.connected = {"c": Ball("c")}  # another one is there, not this one
        dlg.btn_back.click()
        self.assertIn("isn't there yet", dlg.status.text())
        self.assertTrue(dlg.btn_back.isVisible())
        self.connected["b2"] = self.target  # back, under another path
        dlg.btn_back.click()
        self.wait(dlg)
        self.assertTrue(dlg.status.text().startswith("✔"), dlg.lbl_text.text())
        self.assertTrue(tc.compare(before, tc.read_setup(self.target)).same)

    def test_says_what_did_not_arrive(self):
        dlg = self.window()
        self.choose(dlg, self.target)
        with mock.patch.object(tc, "write", return_value="buttons"):
            self.copy(dlg)
        self.assertIn("buttons", dlg.lbl_text.text())
        self.assertTrue(dlg.btn_back.isVisible())

    def test_macros_are_read_again_too(self):
        dlg = self.window()
        self.choose(dlg, self.target)
        with mock.patch.object(self.target, "write_macro_buffer"):
            self.copy(dlg)
        self.assertIn("Different after reading it again: macros", dlg.lbl_text.text())

    def test_cannot_be_closed_while_writing(self):
        dlg = self.window()
        dlg._go("copying")
        with mock.patch.object(QMessageBox, "information") as told:
            self.assertFalse(dlg.close())
        told.assert_called_once()

    def test_a_trackball_goes_away_before(self):
        dlg = self.window()
        with mock.patch.object(self.target, "get_matrix_state", side_effect=HidDeviceError("gone")):
            dlg._poll()
        self.assertIn("no longer connected", dlg.status.text())
        dlg = self.window()
        self.source_now = None
        dlg._poll()
        self.assertEqual(dlg.stage, "done")


class MainWindowTests(CopyCase):
    def setUp(self):
        super().setUp()
        self.balls = {"a": self.source, "b": self.target}
        self.list = [found("a", "S-a"), found("b", "S-b")]

        self.win = mw.MainWindow(device=self.source, store=ProfileStore(base_dir=self.tmp / "s"))
        self.addCleanup(self.close)
        for p in (mock.patch.object(self.win, "_find_trackballs", lambda: list(self.list)),
                  mock.patch.object(self.win, "_confirm_unsaved", return_value=True)):
            p.start()
            self.addCleanup(p.stop)
        # isinstance(self.device, PloopyDevice) with the mock class
        balls = self.balls
        self.win._explicit_device = False

        class Fake(Ball):
            def __new__(cls, device_path=None, **_kw):
                return balls[device_path]

            def __init__(self, **_kw):
                pass

        p = patch_window("PloopyDevice", Fake)
        p.start()
        self.addCleanup(p.stop)
        for ball in (self.source, self.target):
            ball.__class__ = Fake

    def close(self):
        dlg = self.win._open_flash_dialog()
        if dlg is not None:
            getattr(dlg, "_timer").stop()
            dlg._stage_now = "done"
            dlg.close()
        self.win._on_flash_stage("done")
        self.win.close()

    def test_only_offered_with_a_second_one_of_the_model(self):
        for others, there in (([], False), ([found("c", "", MODEL_ADEPT)], False), ([found("b")], True)):
            self.list = [found("a")] + others
            self.win._offer_copy()
            self.assertEqual((self.win.act_copy.isVisible(), not self.win.profiles_tab.btn_copy.isHidden()),
                             (there, there))

    def test_the_whole_way(self):
        before = tc.read_setup(self.target)
        self.win._open_copy_dialog()
        dlg = self.win._open_flash_dialog()
        dlg._timer.stop()
        self.assertEqual([f.path for f, _d in dlg._open_ones], ["b"])
        self.choose(dlg, self.target)
        self.assertTrue(self.win.centralWidget().isEnabled())
        stages = []
        dlg.stageChanged.connect(lambda s: stages.append((s, self.win.centralWidget().isEnabled())))
        self.copy(dlg)
        self.assertEqual(stages[-2:], [("copying", False), ("done", True)])
        self.assertTrue(tc.compare(tc.read_setup(self.source), tc.read_setup(self.target)).same)
        (path,) = (self.tmp / "s").rglob("*pre*copy*.json")
        kept = load_layout_json(path, expected_model=MODEL_APLUS)
        self.assertEqual(kept.keymap, before.keymap)
        self.assertEqual(kept.custom_config, before.settings.config)

    def test_the_names_go_along_and_come_back(self):
        layers = MacroNames(self.win.store.base_dir, "layer_names.json")
        self.win._serial = "S-a"  # not looked up for a simulated trackball
        layers.set("aplus", {3: "Music"}, "S-a")
        layers.set("aplus", {4: "Old"}, "S-b")
        self.win._open_copy_dialog()
        dlg = self.win._open_flash_dialog()
        dlg._timer.stop()
        self.choose(dlg, self.target)
        self.copy(dlg)
        self.assertEqual(layers.get("aplus", "S-b"), {3: "Music"})
        (path,) = (self.tmp / "s").rglob("*pre*copy*.json")
        self.assertIn("Old", load_layout_json(path, expected_model=MODEL_APLUS).layer_names[4])
        self.assertNotIn("S-b", path.read_text(encoding="utf-8"))
        self.answers = [QMessageBox.StandardButton.Yes]
        dlg.put_back()
        if dlg._thread is not None:
            dlg._thread.join(20)
        self.app.processEvents()
        self.assertEqual(layers.get("aplus", "S-b"), {4: "Old"})
        self.assertEqual(layers.get("aplus", "S-a"), {3: "Music"})

    def test_the_first_press_is_on_the_unselected_one(self):
        want = tc.read_setup(self.target)
        self.win._open_copy_dialog()
        dlg = self.win._open_flash_dialog()
        dlg._timer.stop()
        self.press(dlg, self.target)
        self.assertIs(self.win.device, self.target)
        self.assertEqual(self.win.device_combo.currentData()[2], "b")
        self.assertEqual(self.win.keymap, self.target.get_keymap())
        self.assertEqual([f.path for f, _d in dlg._open_ones], ["a"])
        self.press(dlg, self.source)
        self.copy(dlg)
        self.assertTrue(dlg.status.text().startswith("✔ Copied"), dlg.lbl_text.text())
        self.assertTrue(tc.compare(want, tc.read_setup(self.source)).same)
        self.assertEqual(self.win.keymap, want.keymap)

    def profile_of(self, ball, name="Desk"):
        """A profile with what is on `ball`, and button 1 of layer 3 changed."""
        profile = self.win._full_profile(name)
        profile.keymap = [list(r) for r in ball.get_keymap()]
        profile.keymap[3][0] = 0x0010
        return self.win.store.save_profile(profile).name

    def test_the_guide_switches_the_profile(self):
        """Its menu names the file; with two trackballs that fit, Kloopy asks which one."""
        name, before = self.profile_of(self.target), tc.read_setup(self.source)
        backups = len(list((self.tmp / "s").rglob("*pre_profile*")))
        with mock.patch.object(QInputDialog, "getItem", lambda _s, _t, _l, labels, now, _e: (labels[1 - now], True)):
            self.assertTrue(self.win.switch_profile(name))
        self.assertIs(self.win.device, self.target)
        self.assertEqual(self.target.get_keymap()[3][0], 0x0010)
        self.assertTrue(tc.compare(before, tc.read_setup(self.source)).same)
        self.assertEqual(len(list((self.tmp / "s").rglob("*pre_profile*"))), backups + 1)
        self.win._undo()
        self.assertNotEqual(self.target.get_keymap()[3][0], 0x0010)

    def test_the_guide_asks_for_what_cannot_be_done(self):
        name = self.profile_of(self.source)
        with mock.patch.object(self.win, "_warn") as told, mock.patch.object(self.win, "_load_and_apply_profile") as write:
            for wrong in ("gone.json", "../profiles/" + name, ""):
                self.assertFalse(self.win.switch_profile(wrong))
            with mock.patch.object(QInputDialog, "getItem", return_value=("", False)):
                self.assertFalse(self.win.switch_profile(name))
            self.assertEqual(told.call_count, 3)
            self.list = []
            self.assertFalse(self.win.switch_profile(name))
            self.assertIn("none is connected", told.call_args[0][1])
            self.list = [found("a", "S-a")]
            with mock.patch("kloopy.tray_icons.QApplication.activeModalWidget", return_value=self.win):
                self.assertFalse(self.win.switch_profile(name))
            write.assert_not_called()
            self.assertTrue(self.win.switch_profile(name))
            write.assert_called_once()

    def test_converting_after_the_copy(self):
        self.win._open_copy_dialog()
        dlg = self.win._open_flash_dialog()
        dlg._timer.stop()
        self.press(dlg, self.source)
        self.press(dlg, self.target)
        self.assertTrue(dlg.btn_convert.isHidden())
        self.copy(dlg)
        self.assertFalse(dlg.btn_convert.isHidden())
        asked = []
        with mock.patch.object(self.win, "convert_from_trackball", lambda: asked.append(self.win.device)):
            dlg.btn_convert.click()
        self.assertEqual(asked, [self.target])

    def name(self, text, ok=True):
        with mock.patch.object(name_dialog.QInputDialog, "getText", return_value=(text, ok)):
            self.win._name_trackball()

    def test_naming_the_trackball_in_the_window(self):
        self.win.refresh_device_list()
        self.win._serial = "S-a"  # not looked up for a simulated trackball
        combo = self.win.device_combo
        self.assertEqual(combo.itemText(0), "A+ …S-a, USB 3-1.1")
        self.assertFalse(self.win.btn_name.isHidden())
        self.name("<b>Desk</b> & co")
        self.assertEqual([combo.itemText(i) for i in (0, 1)], ["<b>Desk</b> & co (A+)", "A+ …S-b, USB 3-1.1"])
        self.assertEqual(self.win.lbl_device.text(), "<b>Desk</b> & co (A+)")
        with self.assertLogs(cd.get_logger(), "INFO") as log:
            self.win._log("hello")
        self.assertEqual(log.records[0].device.strip("[] "), "<b>Desk</b> & co")
        windows = [self.win._open_build_flash_dialog]
        if backup_dialog.available():  # not on Windows
            windows.append(self.win._open_backup_dialog)
        for opened in windows:
            opened()
            dlg = self.win._open_flash_dialog()
            self.assertIn("Desk", dlg.windowTitle())
            dlg.close()
        self.name("ignored", ok=False)
        self.assertEqual(trackball_names.get("S-a"), "<b>Desk</b> & co")
        self.name("")
        self.assertEqual(combo.itemText(0), "A+ …S-a, USB 3-1.1")

    def test_without_a_name_the_log_has_only_the_model(self):
        self.win._open_build_flash_dialog()
        dlg = self.win._open_flash_dialog()
        self.assertIn("…S-a", dlg.windowTitle())
        with self.assertLogs(cd.get_logger(), "INFO") as log:
            dlg._say("hello")
        self.assertEqual(log.records[0].device.strip("[] "), "A+")
        self.assertNotIn("S-a", "".join(log.output))

    def test_naming_behind_a_preview_but_not_offline(self):
        self.win._preview = mock.Mock()
        self.win._preview.live.device = self.source
        self.win.device = MockPloopyDevice(model=MODEL_APLUS)
        self.name("Desk")
        self.assertEqual(trackball_names.get("S-a"), "Desk")
        self.assertFalse(self.win.btn_name.isHidden())
        self.win._preview = None
        self.win._show_device_name()
        self.assertTrue(self.win.btn_name.isHidden())
        self.assertFalse(self.win.act_name.isEnabled())
        self.win.device = self.source

    def test_unsaved_changes_when_switching(self):
        self.win._open_copy_dialog()
        dlg = self.win._open_flash_dialog()
        dlg._timer.stop()
        with mock.patch.object(self.win, "_confirm_unsaved", return_value=False) as asked:
            self.press(dlg, self.target)
        asked.assert_called_once()  # not twice
        self.assertIs(self.win.device, self.source)
        self.assertEqual(self.win.device_combo.currentData()[2], "a")
        self.assertEqual(dlg.status.text(), cd.PRESS_FROM)

    def test_one_window_together_with_the_flash_window(self):
        self.win._open_copy_dialog()
        dlg = self.win._open_flash_dialog()
        dlg._timer.stop()
        self.win._open_copy_dialog()
        self.assertIs(self.win._open_flash_dialog(), dlg)
        dlg._go("copying")
        self.win._open_build_flash_dialog()
        self.assertIs(self.win._open_flash_dialog(), dlg)
        with mock.patch.object(QMessageBox, "information"):
            self.assertFalse(self.win.close())
        dlg._go("ask")
        self.win._open_build_flash_dialog()
        flash = self.win._open_flash_dialog()
        self.assertIsInstance(flash, bd.BuildFlashDialog)
        flash._stage = "wait_rp2"
        self.win._open_copy_dialog()
        self.assertIs(self.win._open_flash_dialog(), flash)
        flash._stage = "idle"

    def test_never_opens_the_source(self):
        """PloopyDevice looks for the model elsewhere when a path is gone."""
        self.balls["b"] = self.source
        self.win._open_copy_dialog()
        dlg = self.win._open_flash_dialog()
        self.assertEqual(dlg.stage, "done")
        self.assertIn("can't be opened", dlg.status.text())


if __name__ == "__main__":
    unittest.main()
