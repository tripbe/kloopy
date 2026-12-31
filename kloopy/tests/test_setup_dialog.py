"""The window that shows, step by step, what building firmware needs."""

import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from tests_support import qt_app, wide_font  # noqa: E402
from PyQt6.QtCore import QCoreApplication, QEvent  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from kloopy import build_dialog as bd  # noqa: E402
from kloopy import build_setup as bs  # noqa: E402
from kloopy import firmware_log, resources  # noqa: E402
from kloopy import firmware_manager as fm  # noqa: E402
from kloopy import setup_dialog as sd  # noqa: E402
from kloopy.devices import MODEL_APLUS  # noqa: E402


class SetupCase(unittest.TestCase):
    FROZEN = True

    def setUp(self):
        self.app = qt_app()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.there, self.answers, self.asked = set(), {}, []
        self.gate = threading.Event()  # closed: GitHub doesn't answer yet
        self.gate.set()
        self.addCleanup(self.gate.set)

        def run(*args):
            self.asked.append(" ".join(args))
            self.gate.wait(10)
            for key, answer in self.answers.items():
                if key in " ".join(args):
                    return True, answer
            return False, ""

        for p in (mock.patch.object(bs.shutil, "which", lambda t: t if t in self.there else None),
                  mock.patch.object(bs, "_run", run), mock.patch.object(bs, "system", lambda: bs.DEBIAN),
                  mock.patch.object(fm, "default_config_dir", lambda: self.dir),
                  mock.patch.object(firmware_log, "default_config_dir", lambda: self.dir),
                  mock.patch.object(resources, "github_repo_override", lambda: ""),
                  mock.patch.object(resources, "FROZEN", self.FROZEN)):
            p.start()
            self.addCleanup(p.stop)

    def until(self, what):
        end = time.monotonic() + 10
        while not what() and time.monotonic() < end:
            self.app.processEvents()
            time.sleep(0.002)
        self.assertTrue(what())

    def looked(self, dlg):
        self.until(lambda: dlg._look is None)

    def window(self, method=""):
        dlg = sd.BuildSetupDialog(method=method)
        self.addCleanup(dlg.close)
        dlg.show()
        self.looked(dlg)
        return dlg

    def everything(self, repo="somebody/kloopy"):
        self.there.add("gh")
        self.answers.update({"api user": "somebody", f"repos/{repo} --jq": "true", "actions/workflows": "active",
                             "compare/": "0"})

    @staticmethod
    def open_steps(dlg):
        return [i for i, b in enumerate(dlg.boxes, 1) if not b.body.isHidden()]


class FocusTests(SetupCase):
    def away_and_back(self, dlg):
        for active in (False, True):
            with mock.patch.object(dlg, "isActiveWindow", return_value=active):
                dlg.changeEvent(QEvent(QEvent.Type.ActivationChange))

    def test_focus_changes_never_make_it_look_on_and_on(self):
        """On Windows the look itself took the focus: when it came back, the next look started, without end."""
        dlg = self.window()
        real, looks = sd._Look, []
        with mock.patch.object(sd, "_Look", lambda method: (looks.append(method), real(method))[1]):
            for _ in range(5):  # right after a look
                self.away_and_back(dlg)
            self.assertEqual(looks, [])
            dlg.btn_check.click()  # the button always looks
            self.assertEqual(len(looks), 1)
            for _ in range(5):  # during a look, and right after it
                self.away_and_back(dlg)
            self.looked(dlg)
            self.away_and_back(dlg)
            self.looked(dlg)
            self.assertEqual(len(looks), 1)
            dlg._looked_at -= sd.PAUSE_S
            self.away_and_back(dlg)  # later: back from the terminal
            self.looked(dlg)
            self.assertEqual(len(looks), 2)


class WindowTests(SetupCase):
    def test_nothing_there(self):
        dlg = self.window()
        self.assertTrue(dlg.cmb_method.isHidden())  # only one way
        self.assertEqual(self.open_steps(dlg), [1])
        self.assertEqual(dlg.status.text(), "Next is step 1 of 4")
        self.assertIn("(later)", dlg.boxes[1].btn.text())
        self.assertFalse(dlg.btn_use.isEnabled())
        dlg.boxes[0].btn_copy.click()
        self.assertEqual(QApplication.clipboard().text(), "sudo apt install gh")
        dlg.boxes[2].btn.click()
        self.assertEqual(self.open_steps(dlg), [1, 3])
        self.assertEqual(self.asked, [])  # copied, not run

    def test_everything_there(self):
        self.everything()
        bs.save_repo("somebody/kloopy")
        dlg = self.window()
        self.assertTrue(dlg.status.text().startswith("✔ Ready"))
        self.assertEqual(self.open_steps(dlg), [])
        self.assertTrue(all(b.btn_copy is None and b.btn_link is None for b in dlg.boxes))
        got = []
        dlg.chosen.connect(got.append)
        dlg.btn_use.click()
        self.assertEqual((got, dlg.isVisible()), ([fm.METHOD_CLOUD], False))

    def test_a_step_gets_done_between_two_checks(self):
        dlg = self.window()
        box = dlg.boxes[0]
        dlg.btn_check.click()
        self.looked(dlg)
        self.assertIs(dlg.boxes[0], box)  # nothing new, nothing rebuilt
        self.there.add("gh")
        dlg._looked_at -= sd.PAUSE_S  # the user was away for a while
        with mock.patch.object(dlg, "isActiveWindow", return_value=False):
            dlg.changeEvent(QEvent(QEvent.Type.ActivationChange))
        self.assertIsNone(dlg._look)
        with mock.patch.object(dlg, "isActiveWindow", return_value=True):
            dlg.changeEvent(QEvent(QEvent.Type.ActivationChange))  # back from the terminal
            self.assertIsNotNone(dlg._look)
        self.looked(dlg)
        self.assertEqual(self.open_steps(dlg), [2])
        self.assertIn("(done)", dlg.boxes[0].btn.text())

    def test_the_link_is_a_button(self):
        self.everything()
        self.answers["actions/workflows"] = "disabled_fork"
        bs.save_repo("somebody/kloopy")
        dlg = self.window()
        self.assertEqual(self.open_steps(dlg), [4])
        with mock.patch.object(sd.QDesktopServices, "openUrl") as opened:
            dlg.boxes[3].btn_link.click()
        self.assertEqual(opened.call_args[0][0].toString(), "https://github.com/somebody/kloopy/actions")

    def test_the_fork(self):
        self.everything()
        dlg = self.window()
        self.assertEqual(self.open_steps(dlg), [3])
        self.assertEqual((dlg.edt_repo.text(), fm.saved_repo()), ("somebody/kloopy", ""))  # only suggested
        self.assertTrue(dlg.btn_forget.isHidden())
        dlg.edt_repo.setText("not a name")
        dlg.btn_save.click()
        self.assertEqual(dlg.lbl_repo.text(), "That isn't a GitHub repository. It looks like name/kloopy.")
        self.assertFalse(dlg.lbl_repo.isHidden())
        self.assertIsNone(dlg._look)
        dlg.edt_repo.setText("  ")
        dlg.btn_save.click()
        self.assertIn("first", dlg.lbl_repo.text())
        dlg.edt_repo.setText("somebody/else")  # there, but not theirs
        dlg.btn_save.click()
        self.looked(dlg)
        self.assertEqual((self.open_steps(dlg), dlg.edt_repo.text()), ([3], "somebody/else"))
        dlg.edt_repo.setText("https://github.com/somebody/kloopy")
        dlg.btn_save.click()
        self.looked(dlg)
        self.assertEqual(fm.saved_repo(), "somebody/kloopy")
        self.assertTrue(dlg.btn_use.isEnabled())
        dlg.boxes[2].btn.click()
        dlg.btn_forget.click()
        self.assertFalse(dlg.btn_use.isEnabled())
        self.looked(dlg)
        self.assertEqual((fm.saved_repo(), self.open_steps(dlg)), ("", [3]))

    def test_typed_text_survives_a_check(self):
        self.everything()
        dlg = self.window()
        dlg.edt_repo.clear()
        dlg.edt_repo.insert("some")
        self.answers["api user"] = "other"
        dlg.check()
        self.looked(dlg)
        self.assertEqual(dlg.edt_repo.text(), "some")

    def test_one_check_at_a_time(self):
        self.there.add("gh")
        self.gate.clear()
        dlg = sd.BuildSetupDialog()
        self.addCleanup(dlg.close)
        dlg.show()
        self.until(lambda: self.asked)
        self.assertFalse(dlg.btn_check.isEnabled())
        dlg.check()
        dlg.check()
        self.app.processEvents()
        self.assertEqual(len(self.asked), 1)
        self.answers["api user"] = "somebody"
        self.gate.set()
        self.looked(dlg)
        self.assertEqual(len([a for a in self.asked if "api user" in a]), 2)  # once more, not twice
        self.assertEqual(self.open_steps(dlg), [3])

    def test_closed_during_a_slow_check(self):
        self.there.add("gh")
        self.gate.clear()
        dlg = sd.BuildSetupDialog()
        dlg.show()
        self.until(lambda: self.asked)
        look = dlg._look
        dlg.close()
        dlg.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        with self.assertRaises(RuntimeError):
            dlg.isVisible()  # really gone
        self.gate.set()
        self.until(lambda: look.ready)
        self.app.processEvents()
        self.assertEqual(look.failed, "")

    def test_a_check_that_fails(self):
        with mock.patch.object(bs, "steps", side_effect=OSError("odd")):
            dlg = self.window()
        self.assertIn("couldn't check", dlg.status.text())
        self.assertTrue(dlg.btn_check.isEnabled())
        dlg.btn_check.click()
        self.looked(dlg)
        self.assertEqual(self.open_steps(dlg), [1])


class CheckoutTests(SetupCase):
    FROZEN = False

    def setUp(self):
        super().setUp()
        p = mock.patch.object(bs.sys, "platform", "linux")
        p.start()
        self.addCleanup(p.stop)

    def test_one_way_at_a_time(self):
        self.gate.clear()
        self.there.add("podman")
        dlg = sd.BuildSetupDialog()
        self.addCleanup(dlg.close)
        dlg.show()
        self.assertEqual((dlg.method, dlg.cmb_method.count()), (fm.METHOD_CONTAINER, 3))
        self.until(lambda: self.asked)
        dlg.cmb_method.setCurrentIndex(dlg.cmb_method.findData(fm.METHOD_LOCAL))  # during the first check
        self.gate.set()
        self.looked(dlg)
        self.assertIn("QMK", dlg.boxes[0].step.title)


class FirmwareWindowTests(SetupCase):
    def firmware(self, **kw):
        dlg = bd.BuildFlashDialog(MODEL_APLUS, lambda: False, **kw)
        self.addCleanup(dlg.close)
        dlg.show()
        return dlg

    def test_from_nothing_to_building(self):
        dlg = self.firmware()
        self.assertFalse(dlg._sources[bd.BUILD].isEnabled())
        self.assertFalse(dlg.no_tools.isHidden())
        dlg.btn_setup_first.click()
        setup = dlg._setup
        self.looked(setup)
        self.everything()
        bs.save_repo("somebody/kloopy")
        setup.check()
        self.looked(setup)
        setup.btn_use.click()
        self.assertIsNone(dlg._setup)
        self.assertEqual((dlg.source(), dlg.cmb_method.currentData()), (bd.BUILD, fm.METHOD_CLOUD))
        self.assertTrue(dlg.no_tools.isHidden())
        self.assertTrue(dlg.btn_next.isEnabled())
        self.assertIn("somebody/kloopy", dlg.lbl_method.text())
        self.assertNotIn("owner", dlg.lbl_method.text())

    def test_only_installed_and_closed(self):
        dlg = self.firmware()
        dlg.btn_setup_first.click()
        setup = dlg._setup
        self.looked(setup)
        self.there.add("gh")
        setup.close()
        self.assertTrue(dlg._sources[bd.BUILD].isEnabled())
        self.assertNotEqual(dlg.source(), bd.BUILD)  # not chosen for the user
        self.assertIn("Only its owner", dlg.lbl_method.text())
        dlg._sources[bd.BUILD].setChecked(True)
        self.app.processEvents()
        area = dlg._details.currentWidget()
        if wide_font() < 1.2:  # not with the double-width font of Qt's offscreen platform on Windows
            self.assertEqual(area.horizontalScrollBar().maximum(), 0)  # it fits
        dlg.btn_setup.click()
        self.assertEqual(dlg._setup.method, fm.METHOD_CLOUD)

    def test_the_check_page_never_shows_the_choice_before(self):
        dlg = self.firmware()
        dlg.next()
        self.assertEqual(dlg.pages.currentIndex(), bd.PAGE_CHECK)
        self.everything()
        dlg._use_method(fm.METHOD_CLOUD)
        self.assertEqual((dlg.pages.currentIndex(), dlg.source()), (bd.PAGE_CHOOSE, bd.BUILD))

    def test_closing_the_firmware_window_closes_it(self):
        self.there.add("gh")
        self.gate.clear()
        dlg = self.firmware()
        dlg._open_setup()
        self.until(lambda: self.asked)
        setup, look = dlg._setup, dlg._setup._look
        dlg.close()
        self.assertFalse(setup.isVisible())
        self.gate.set()
        self.until(lambda: look.ready)
        self.app.processEvents()

    def test_not_in_basic_mode(self):
        self.assertTrue(self.firmware(basic=True).no_tools.isHidden())


if __name__ == "__main__":
    unittest.main()
