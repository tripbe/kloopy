"""Help → About Kloopy: version, project page, credits and licences."""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from . import __version__
from .resources import DEFAULT_GITHUB_REPO, REPO_DIR

PROJECT_URL = f"https://github.com/{DEFAULT_GITHUB_REPO}"

CREDITS = [
    ("Ploopy", "https://ploopy.co", "the trackballs, their open hardware and Ploopy's QMK fork"),
    ("QMK Firmware", "https://qmk.fm", "the keyboard firmware everything builds on"),
    ("drashna/qmk_modules", "https://github.com/drashna/qmk_modules",
     "pointer acceleration and the gesture maths"),
    ("plodah/qmk_modules", "https://github.com/plodah/qmk_modules",
     "drag-scroll straightening (building on Obosob's Adept keymap) and the task switcher"),
    ("plodah/ploopy_viamenus", "https://github.com/plodah/ploopy_viamenus",
     "ideas for several features, such as drag actions and drag scroll with lock keys"),
    ("ChibiOS", "https://www.chibios.org", "the real-time system inside the firmware"),
    ("Qt and PyQt6", "https://www.riverbankcomputing.com/software/pyqt/", "the app's interface"),
    ("hidapi", "https://github.com/libusb/hidapi", "talking to the trackball on Windows and macOS"),
]


def _doc_link(name: str) -> str:
    """A link to a licence file: the copy next to the app if there is one, else GitHub."""
    local = REPO_DIR / name
    if local.is_file():
        return QUrl.fromLocalFile(str(local)).toString()
    return f"{PROJECT_URL}/blob/main/{name}"


def about_html() -> str:
    credits = "".join(
        f'<li><a href="{url}">{name}</a>: {what}</li>' for name, url, what in CREDITS
    )
    return (
        f"<h2>Kloopy {__version__}</h2>"
        "<p>Configurator and custom QMK firmware for Ploopy trackballs: button map, layers, "
        "macros, gestures, tap/hold, wheels and LEDs, plus Build &amp; Flash.</p>"
        f'<p><a href="{PROJECT_URL}">{PROJECT_URL}</a></p>'
        f"<p><b>Credits</b></p><ul>{credits}</ul>"
        "<p><b>Licence:</b> Kloopy's own code is GPL-2.0-or-later. The app and the firmware "
        "files contain GPL-3.0 parts (PyQt6, ChibiOS), so each is distributed under GPL-3.0 "
        f'as a whole. <a href="{_doc_link("LICENSE")}">Licence</a> · '
        f'<a href="{_doc_link("THIRD_PARTY_NOTICES.md")}">Third-party notices</a></p>'
        "<p><small>Kloopy is an independent project and is not affiliated with or endorsed "
        "by Ploopy Corporation. “Ploopy” is used only to name the hardware it "
        "supports.</small></p>"
    )


class AboutDialog(QDialog):
    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("About Kloopy")
        lay = QVBoxLayout(self)
        self.label = QLabel(about_html())
        self.label.setWordWrap(True)
        self.label.setOpenExternalLinks(False)
        self.label.linkActivated.connect(lambda url: QDesktopServices.openUrl(QUrl(url)))
        self.label.setMinimumWidth(460)
        lay.addWidget(self.label)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        about_qt = QPushButton("About Qt")
        about_qt.clicked.connect(lambda: QApplication.aboutQt())
        buttons.addButton(about_qt, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
