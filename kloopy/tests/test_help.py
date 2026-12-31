"""Help > Kloopy Help: the text, the window, the links into it and the report."""

import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from tests_support import qt_app  # noqa: E402
from PyQt6.QtCore import QUrl  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from kloopy import build_dialog, help_window as hw, resources  # noqa: E402
from kloopy.custom_channel import LiveTelemetry  # noqa: E402
from kloopy.devices import MODEL_APLUS  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402
from kloopy.main_window import MainWindow  # noqa: E402
from kloopy.more_pages import NoTrackballPage  # noqa: E402
from kloopy.profiles import ProfileStore  # noqa: E402

APP = Path(hw.__file__).parent


class TextTests(unittest.TestCase):
    def setUp(self):
        self.text = hw.HELP_FILE.read_text(encoding="utf-8")
        self.topics = hw.parse_topics(self.text)
        self.ids = [t.id for t in self.topics[1:]]

    def test_topics_and_links(self):
        self.assertTrue(hw.HELP_FILE.is_relative_to(resources.DATA_DIR))
        self.assertTrue(self.topics[0].text.strip())
        self.assertNotIn("", self.ids)
        self.assertEqual(len(self.ids), len(set(self.ids)))
        self.assertLessEqual(set(hw.LINKED_TOPICS), set(self.ids))
        self.assertLessEqual(set(re.findall(r"\]\(#([\w-]+)\)", self.text)), set(self.ids))
        self.assertNotIn("<!--", "".join(t.text for t in self.topics))

    def test_names_in_bold_exist_in_the_app(self):
        source = "\n".join(p.read_text(encoding="utf-8") for p in APP.glob("*.py")).replace("&&", "\0")
        source = source.replace("&", "").replace("\0", "&").casefold()
        source = re.sub(r'"\s*\n\s*f?"', "", source)
        missing = []
        # bold at the start of a line is a small heading, inside a sentence it is a button or page
        names = re.findall(r"(?<=[\w,(] )\*\*(.+?)\*\*", self.text)
        self.assertGreater(len(names), 15)
        for name in names:
            for part in re.split(r"\s*(?:→|>)\s*", " ".join(name.split())):
                if part.rstrip(".:…").casefold() not in source:
                    missing.append(part)
        self.assertEqual(missing, [])

    def test_missing_file(self):
        topics = hw.load_topics(Path("/nonexistent/help.md"))
        self.assertIn("missing", topics[0].text)


class WindowTests(unittest.TestCase):
    def setUp(self):
        self.app = qt_app()
        self.addCleanup(self.drop)

    def drop(self):
        if hw._window is not None and not hw.sip.isdeleted(hw._window):
            hw._window.setParent(None)
            hw._window.close()
        hw._window = None

    def main(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        win = MainWindow(device=MockPloopyDevice(model=MODEL_APLUS), store=ProfileStore(base_dir=Path(tmp.name)))
        self.addCleanup(win.close)
        return win

    def test_one_window_search_and_links(self):
        win = self.main()
        w = hw.open_help(parent=win)
        self.assertFalse(w.isModal())
        self.assertIs(hw.open_help(hw.MAP_GONE, win), w)
        self.assertEqual(w.list.currentItem().text(), next(t.title for t in w.topics if t.id == hw.MAP_GONE))
        w._open_link(QUrl("#" + hw.NOT_FOUND))
        self.assertEqual(w.list.currentItem().text(), next(t.title for t in w.topics if t.id == hw.NOT_FOUND))
        with mock.patch.object(hw.QDesktopServices, "openUrl") as opened:
            w._open_link(QUrl("https://example.org/"))
            w._open_link(QUrl("file:///etc/passwd"))
        opened.assert_called_once()
        w.search.setText("zzzqqq")
        self.assertFalse(w.lbl_none.isHidden())
        w.search.setText("USB")
        self.assertTrue(w.lbl_none.isHidden())
        self.assertFalse(w.list.currentItem().isHidden())
        self.assertEqual(w.view.textCursor().selectedText().casefold(), "usb")
        w.show_topic(hw.FLASH_STUCK)  # a search must not hide it
        self.assertEqual(w.search.text(), "")

    def test_no_trackball_page(self):
        page = NoTrackballPage(lambda: [])
        self.addCleanup(page.deleteLater)
        with mock.patch("kloopy.more_pages.open_help") as opened:
            page.btn_help.click()
        self.assertEqual(opened.call_args.args[0], hw.NOT_FOUND)

    def test_flash_dialog(self):
        win = self.main()
        dlg = build_dialog.BuildFlashDialog(MODEL_APLUS, reboot_to_bootloader=lambda: False,
                                            backup=lambda: "x", parent=win)
        self.assertTrue(dlg.btn_help.isHidden())
        for act, topic in ((lambda: dlg._fail("Copying failed"), hw.FLASH_STUCK),
                           (lambda: dlg._stall("Not back yet"), hw.FLASH_STUCK),
                           (lambda: dlg._finish("not put back", hw.MAP_GONE), hw.MAP_GONE),
                           (lambda: dlg._finish("✔ Done"), ""),
                           (lambda: dlg._fail("Cancelled. Nothing was flashed.", ""), "")):
            act()
            self.assertEqual((dlg._help_topic, dlg.btn_help.isHidden()), (topic, not topic))
        dlg._fail("Copying failed")
        dlg.show()
        dlg.btn_help.click()
        w = hw._window
        self.assertIs(w.parentWidget(), dlg)  # or a blocking dialog would lock it
        dlg.done(0)
        self.assertIs(w.parentWidget(), win)
        self.assertTrue(w.isVisible())  # still there to read

    @mock.patch.dict(os.environ, {k: "jane-doe-7" for k in ("USER", "LOGNAME", "USERNAME")}
                     | {k: os.path.join(os.sep, "home", "jane-doe-7") for k in ("HOME", "USERPROFILE")})
    def test_report_has_nothing_personal(self):  # not the real name: "test" is a word in the report
        tel = LiveTelemetry(2, 0xFF, 0, False, False, False, False, 0, 800, build_flags=1, build_layer_count=8,
                            recipe_id=0x12345678, build_date="2026-12-25")
        text = hw.report_text(MODEL_APLUS, tel, 8, "connected")
        for part in ("Ploopy A+", "own build, recipe 12345678", "built on 2026-12-25", "Layers: 8"):
            self.assertIn(part, text)
        for text in (text, self.main().report_details(), hw.report_text()):
            for private in (str(Path.home()), Path.home().name, os.uname().nodename if hasattr(os, "uname") else "",
                            "/dev/"):
                if private:
                    self.assertNotIn(private, text)

    def test_copied_only_on_request(self):
        dlg = hw.ReportDialog("details")
        self.addCleanup(dlg.deleteLater)
        QApplication.clipboard().setText("before")
        self.assertEqual(dlg.edit.toPlainText(), "details")
        self.assertEqual(QApplication.clipboard().text(), "before")
        dlg.btn_copy.click()
        self.assertEqual(QApplication.clipboard().text(), "details")


if __name__ == "__main__":
    unittest.main()
