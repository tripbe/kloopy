# PyInstaller spec for the Linux app: one folder (Kloopy) that build-appimage.sh wraps
# into an AppImage. One executable for the window and the command line.
# -*- mode: python -*-

from pathlib import Path

HERE = Path(SPECPATH)
REPO = HERE.parents[1]

# Read-only data the app looks up through kloopy.resources (same layout as the repo)
datas = [
    (str(REPO / "firmware" / "targets.json"), "firmware"),
    (str(REPO / "firmware" / "variants.json"), "firmware"),  # ready-made variants: names, fingerprints
    (str(REPO / "firmware" / "prebuilt"), "firmware/prebuilt"),
    (str(REPO / "udev" / "70-ploopy.rules"), "udev"),
    (str(REPO / "LICENSE"), "."),
    (str(REPO / "CHANGELOG.md"), "."),  # what is new in the firmware (firmware_news.py)
    (str(REPO / "THIRD_PARTY_NOTICES.md"), "."),
    (str(REPO / "LICENSES"), "LICENSES"),
    (str(REPO / "kloopy" / "kloopy" / "data"), "kloopy/data"),  # presets.json (macro_presets.py)
]

a = Analysis(
    [str(REPO / "packaging" / "windows" / "kloopy_entry.py")],
    pathex=[str(REPO / "kloopy")],
    datas=datas,
    hiddenimports=["kloopy.cloud_build", "PyQt6.QtDBus", "PyQt6.QtSvg", "usb.backend.libusb1", "libusb_package"],
    excludes=["tkinter", "unittest", "pydoc_data", "PyQt6.QtWebEngineCore", "PyQt6.QtQml",
              "PyQt6.QtQuick", "PyQt6.QtMultimedia", "PyQt6.QtPdf", "PyQt6.Qt3DCore"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], name="Kloopy", exclude_binaries=True, console=True, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="Kloopy", upx=False)
