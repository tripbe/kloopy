"""Render Kloopy's app icon (the drawing in packaging/windows/make_icon.py) to a macOS
.icns via an .iconset folder and Apple's iconutil.

    python packaging/macos/make_icns.py <out.icns>
"""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "windows"))

from PyQt6.QtGui import QGuiApplication  # noqa: E402

from make_icon import render  # noqa: E402

# iconset entries: (base size, scale)
ENTRIES = [(16, 1), (16, 2), (32, 1), (32, 2), (128, 1), (128, 2), (256, 1), (256, 2), (512, 1), (512, 2)]


def write_icns(out: Path) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        iconset = Path(tmp) / "Kloopy.iconset"
        iconset.mkdir()
        for base, scale in ENTRIES:
            name = f"icon_{base}x{base}{'@2x' if scale == 2 else ''}.png"
            if not render(base * scale).save(str(iconset / name), "PNG"):
                raise SystemExit(f"could not write {name}")
        out.parent.mkdir(parents=True, exist_ok=True)
        if shutil.which("iconutil"):
            subprocess.run(["iconutil", "-c", "icns", str(iconset), "-o", str(out)], check=True)
        else:  # not on macOS: keep the largest PNG (PyInstaller converts it if Pillow is there)
            shutil.copy(iconset / "icon_512x512@2x.png", out.with_suffix(".png"))


if __name__ == "__main__":
    app = QGuiApplication(sys.argv[:1])
    write_icns(Path(sys.argv[1] if len(sys.argv) > 1 else "Kloopy.icns"))
