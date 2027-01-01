"""Files dropped onto the main window: what is taken, and where each kind goes."""

import json
import os
import sys
import tempfile
import unittest
import weakref
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from tests_support import qt_app  # noqa: E402
from PyQt6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl  # noqa: E402
from PyQt6.QtGui import QDragEnterEvent, QDragLeaveEvent, QDropEvent  # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kloopy import build_dialog as bd  # noqa: E402
from kloopy import file_drop as fd  # noqa: E402
from kloopy import macro_presets as mp  # noqa: E402
from kloopy.devices import MODEL_APLUS  # noqa: E402
from kloopy.github_dialog import GitHubFilesDialog  # noqa: E402
from kloopy.hid_device import MockPloopyDevice  # noqa: E402
from kloopy.main_window import MainWindow  # noqa: E402
from kloopy.profiles import ProfileStore  # noqa: E402
from test_flash_steps import uf2  # noqa: E402

COPY, MOVE = Qt.DropAction.CopyAction, Qt.DropAction.MoveAction
VIA = {"name": "From VIA", "vendorProductId": 0, "macros": [], "layers": [["MS_BTN1"] * 8], "encoders": []}
PRESETS = {"schema": mp.PRESETS_SCHEMA, "title": "Tiny", "macros": [{"name": "Hi", "items": [["text", "hi"]]}]}


def mime_of(*urls):
    md = QMimeData()
    md.setUrls([QUrl(u) if isinstance(u, str) else QUrl.fromLocalFile(str(u)) for u in urls])
    return md


class Base(unittest.TestCase):
    def setUp(self):
        self.app = qt_app()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def file(self, name, content):
        p = self.tmp / name
        p.write_bytes(content if isinstance(content, bytes) else json.dumps(content).encode())
        return p


class WhatIsTakenTests(Base):
    def test_one_local_file_of_a_known_kind(self):
        good = self.file("a layout.JSON", VIA)
        self.assertEqual(fd.dropped_file(mime_of(good)), (good, ""))
        folder = self.tmp / "folder.json"
        folder.mkdir()
        for urls in ((good, good), (folder,), (self.file("x.txt", b"x"),), (self.tmp / "gone.json",), ()):
            self.assertEqual(fd.dropped_file(mime_of(*urls)), (None, fd.CAN_OPEN), urls)
        self.assertIn("on this computer", fd.dropped_file(mime_of("https://example.org/a.json"))[1])

    def test_size_is_checked_before_reading(self):
        big = self.file("big.json", b" " * (fd.MAX_FILE_BYTES + 1))
        with mock.patch.object(Path, "read_bytes", side_effect=AssertionError("read")):
            self.assertIn("too large", fd.dropped_file(mime_of(big))[1])


class WindowTests(Base):
    def setUp(self):
        super().setUp()
        self.dev = MockPloopyDevice(model=MODEL_APLUS)
        self.win = MainWindow(device=self.dev, store=ProfileStore(base_dir=self.tmp / "store"))
        self.addCleanup(self.win.deleteLater)
        self.addCleanup(self.win.hide)
        self.win.show()
        self.app.processEvents()
        self.before = [list(r) for r in self.dev.get_keymap()]
        self.addCleanup(lambda: self.assertEqual(self.dev.get_keymap(), self.before))  # nothing written

    def send(self, cls, md, actions=COPY, at=(200, 200)):
        pos = QPointF(*at) if cls is QDropEvent else QPoint(*at)
        ev = cls(pos, actions, md, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        ev.ignore()
        QApplication.sendEvent(self.win.windowHandle(), ev)
        return ev

    def drop(self, *urls):
        ev = self.send(QDropEvent, mime_of(*urls))
        self.app.processEvents()
        return ev

    def test_the_native_window_is_not_kept(self):
        self.win.show()
        self.assertIsNone(weakref.ref(self.win.windowHandle())())  # PyQt may crash on a dead one

    def test_the_hint_shows_while_a_file_is_over_the_window(self):
        hint = self.win._file_drop.hint
        self.assertTrue(self.send(QDragEnterEvent, mime_of(self.file("a.json", VIA))).isAccepted())
        self.assertTrue(hint.isVisible())
        self.assertEqual(hint.text(), "Drop to preview")
        QApplication.sendEvent(self.win.windowHandle(), QDragLeaveEvent())
        self.assertFalse(hint.isVisible())
        self.send(QDragEnterEvent, mime_of(self.file("a.uf2", uf2())))
        self.assertIn("Nothing is flashed", hint.text())
        self.send(QDragEnterEvent, mime_of(self.file("a.txt", b"")))
        self.assertEqual(hint.text(), fd.CAN_OPEN)

    def test_never_takes_a_move_and_leaves_actions_alone(self):
        md = mime_of(self.file("a.json", VIA))
        self.assertFalse(self.send(QDragEnterEvent, md, MOVE).isAccepted())  # the source would delete the file
        ev = self.send(QDragEnterEvent, md, COPY | MOVE)
        self.assertEqual((ev.isAccepted(), ev.dropAction()), (True, COPY))
        self.win._file_drop.hint.hide()
        action = QMimeData()
        action.setData("application/x-kloopy-keycode", b"4")
        self.send(QDragEnterEvent, action)
        self.assertFalse(self.win._file_drop.hint.isVisible())

    def test_not_behind_a_question(self):
        box = QDialog(self.win)
        box.setModal(True)
        box.show()
        self.addCleanup(box.close)
        self.assertFalse(self.send(QDropEvent, mime_of(self.file("a.json", VIA))).isAccepted())

    def test_a_layout_opens_the_preview(self):
        self.drop(self.file("mine.json", VIA))
        self.assertEqual(self.win._preview.profile.name, "From VIA")
        self.win._leave_preview()

    def test_presets_open_the_import_window(self):
        shown = []
        with mock.patch.object(GitHubFilesDialog, "exec", lambda dlg: shown.append(dlg._current.title)):
            self.drop(self.file("tiny.json", PRESETS))
        self.assertEqual(shown, ["Tiny"])

    def test_firmware_stops_at_the_check(self):
        first = self.file("first.uf2", uf2(pid=0x81DB))
        with mock.patch.object(bd.BuildFlashDialog, "_begin_flash", side_effect=AssertionError("flashed")):
            self.win._open_build_flash_dialog()
            self.drop(first)
            dlg = self.win._build_flash_dialog
            self.assertEqual((dlg.pages.currentIndex(), dlg._uf2, dlg.source()), (bd.PAGE_CHECK, first, bd.FILE))
            second = self.file("second.uf2", uf2(pid=0x81DB))
            self.drop(second)  # the open window doesn't stay at the first file
            new = self.win._build_flash_dialog
            self.assertIs(new, dlg)
            self.assertEqual((new._uf2, new.pages.currentIndex()), (second, bd.PAGE_CHECK))
            broken = self.file("broken.uf2", b"no firmware")
            with mock.patch.object(bd.QMessageBox, "warning"):
                self.drop(broken)  # not the file before, one click from being flashed
            self.assertEqual(new.pages.currentIndex(), bd.PAGE_CHOOSE)
            new.close()

    def test_a_running_flash_is_left_alone(self):
        busy = mock.Mock(isMinimized=lambda: False)
        with mock.patch.object(self.win, "_open_flash_dialog", return_value=busy), \
                mock.patch.object(bd, "BuildFlashDialog") as made:
            self.drop(self.file("a.uf2", uf2()))
        self.assertFalse(made.called)
        self.assertTrue(busy.raise_.called)
        self.assertFalse(busy.switch_to.called)

    def test_says_what_it_cannot_open(self):
        with mock.patch.object(fd.QMessageBox, "information") as info:
            self.drop(self.file("a.txt", b"x"))
        self.assertEqual(info.call_args[0][2], fd.CAN_OPEN)
        for content, words in ((b"{oops", "not a JSON file"), ({"matrix": {}, "layouts": {}}, "VIA definition")):
            with mock.patch.object(self.win, "_warn") as warn:
                self.drop(self.file("b.json", content))
            self.assertIn(words, warn.call_args[0][1])
        self.assertIsNone(self.win._preview)


if __name__ == "__main__":
    unittest.main()
