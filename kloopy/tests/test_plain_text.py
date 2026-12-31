"""Names from files are shown as they are, and only Kloopy's own drags count."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import safe_env  # noqa: E402,F401  before kloopy
from tests_support import patch_window, qt_app  # noqa: E402
from PyQt6 import QtWidgets
from PyQt6.QtCore import QMimeData, QPointF, Qt
from PyQt6.QtGui import QDropEvent, QTextDocument

from tests_support import OwnDrop
from kloopy import plain_text
from kloopy.dragged import KEYCODE_MIME, dropped_code

EVIL = "<b>x</b><img src='file:///etc/hostname'>\n\n&lt;ok&gt;"


def shown(text: str) -> str:
    doc = QTextDocument()
    doc.setHtml(text)
    return doc.toPlainText()


class PlainTextTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = qt_app()

    def test_plain(self):
        self.assertEqual(plain_text.plain("Copy\nPaste"), "Copy\nPaste")
        self.assertEqual(shown(plain_text.plain(EVIL)).replace("\u2028", "\n"), EVIL)

    def test_message_boxes(self):
        for kind in ("question", "information", "warning", "critical"):
            with mock.patch.object(QtWidgets.QMessageBox, kind) as box:
                getattr(plain_text.QMessageBox, kind)(None, "t", f"Write '{EVIL}'?")
            self.assertNotIn("<b>", box.call_args.args[2])

    def test_every_message_box_is_the_plain_one(self):
        folder = Path(plain_text.__file__).parent
        for p in folder.glob("*.py"):
            text = p.read_text(encoding="utf-8")
            if "QMessageBox." in text and p.name != "plain_text.py":
                self.assertRegex(text, r"from \.plain_text import .*\bQMessageBox\b", p.name)

    def test_names_in_the_window(self):
        from kloopy.devices import MODEL_APLUS
        from kloopy.hid_device import MockPloopyDevice
        from kloopy.main_window import MainWindow
        from kloopy.profiles import ProfileStore
        with tempfile.TemporaryDirectory() as tmp, \
             patch_window("list_connected_ploopy_devices", lambda: []):
            win = MainWindow(device=MockPloopyDevice(model=MODEL_APLUS, simulate_custom_firmware=True),
                             store=ProfileStore(Path(tmp)))
            self.addCleanup(lambda: (win.custom_fw_panel.mark_saved(), win.close()))
            win.selected_col = 0
            with patch_window("describe_keycode", return_value=EVIL), \
                 patch_window("describe_wheel_turn", return_value=("x", EVIL)):
                for mode in ("basic", "expert"):
                    win.set_ui_mode(mode)
                    for col in (0, 6):
                        win.selected_col = col
                        win._refresh_canvas_and_summary()
                        for lbl in (win.selection_summary, win.builder_preview, win.lbl_wheel_ctx_info):
                            self.assertNotIn("<img", lbl.text(), (mode, col))
            for lbl in (win.preview_bar.lbl_title, win.preview_bar.lbl_changes, win.lbl_stuck, win.raw_preview):
                self.assertEqual(lbl.textFormat(), Qt.TextFormat.PlainText)
            win.layer_bar.set_layers([EVIL] * 2, {}, 0)
            self.assertNotIn("<img", win.layer_bar.tabToolTip(0))


class DropTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = qt_app()  # Qt's events need one

    def event(self, raw: bytes, cls=OwnDrop):
        self.md = QMimeData()
        self.md.setData(KEYCODE_MIME, raw)
        return cls(QPointF(0, 0), Qt.DropAction.CopyAction, self.md, Qt.MouseButton.LeftButton,
                   Qt.KeyboardModifier.NoModifier)

    def test_only_kloopys_own_keycodes(self):
        self.assertEqual(dropped_code(self.event(b"262")), 262)
        self.assertEqual(dropped_code(self.event(b"65535")), 0xFFFF)
        self.assertIsNone(dropped_code(self.event(b"262", QDropEvent)))  # from another program
        for bad in (b"", b"65536", b"-1", b"1_0", b" 1", b"x", b"9" * 10000):
            self.assertIsNone(dropped_code(self.event(bad)), bad[:10])


if __name__ == "__main__":
    unittest.main()
