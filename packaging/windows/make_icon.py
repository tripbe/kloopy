"""Render Kloopy's app icon (the same drawing as main_window.make_app_icon) to a
multi-size Windows .ico for the executables and the installer.

    python packaging/windows/make_icon.py <out.ico>
"""

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QBuffer, QIODevice, Qt  # noqa: E402
from PyQt6.QtGui import QBrush, QColor, QGuiApplication, QImage, QPainter, QPen  # noqa: E402

SIZES = (16, 24, 32, 48, 64, 128, 256)


def render(size: int) -> QImage:
    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.scale(size / 64, size / 64)
    p.setPen(QPen(QColor("#3e4451"), 3))
    p.setBrush(QBrush(QColor("#23262c")))
    p.drawRoundedRect(6, 6, 52, 52, 14, 14)
    p.setPen(QPen(QColor("#9b5de5"), 4))
    p.setBrush(QBrush(QColor("#38bdf8")))
    p.drawEllipse(18, 18, 28, 28)
    p.end()
    return img


def png_bytes(img: QImage) -> bytes:
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(buf.data())


def write_ico(path: Path) -> None:
    """ICO with PNG-compressed entries (supported since Windows Vista)."""
    entries = [(s, png_bytes(render(s))) for s in SIZES]
    header = bytearray((0, 0, 1, 0)) + len(entries).to_bytes(2, "little")
    offset = 6 + 16 * len(entries)
    directory, data = bytearray(), bytearray()
    for size, png in entries:
        dim = 0 if size >= 256 else size  # 0 means 256
        directory += bytes((dim, dim, 0, 0)) + (1).to_bytes(2, "little") + (32).to_bytes(2, "little")
        directory += len(png).to_bytes(4, "little") + (offset + len(data)).to_bytes(4, "little")
        data += png
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bytes(header + directory + data))


if __name__ == "__main__":
    app = QGuiApplication(sys.argv[:1])
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "kloopy.ico")
    write_ico(out)
    print(f"Wrote {out}")
