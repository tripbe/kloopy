# PyInstaller spec for the macOS app: Kloopy.app (one executable, used for the window and,
# started from Terminal, for the command line: Kloopy.app/Contents/MacOS/Kloopy --check).
# Run through build.sh.
# -*- mode: python -*-

import os
from pathlib import Path

HERE = Path(SPECPATH)
REPO = HERE.parents[1]
ICON = os.environ.get("KLOOPY_ICON", str(HERE / "build" / "Kloopy.icns"))
VERSION = os.environ.get("KLOOPY_VERSION", "0.0.0")
MIN_MACOS = os.environ.get("KLOOPY_MIN_MACOS", "11.0")

# Read-only data the app looks up through kloopy.resources (same layout as the repo)
datas = [
    (str(REPO / "firmware" / "targets.json"), "firmware"),
    (str(REPO / "firmware" / "variants.json"), "firmware"),  # ready-made variants: names, fingerprints
    (str(REPO / "firmware" / "prebuilt"), "firmware/prebuilt"),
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
    hiddenimports=["hid", "kloopy.cloud_build", "usb.backend.libusb1", "libusb_package", "PyQt6.QtSvg"],
    excludes=["tkinter", "unittest", "pydoc_data", "PyQt6.QtWebEngineCore", "PyQt6.QtQml",
              "PyQt6.QtQuick", "PyQt6.QtMultimedia", "PyQt6.QtPdf", "PyQt6.Qt3DCore"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], name="Kloopy", exclude_binaries=True, console=False,
          argv_emulation=False, upx=False, icon=ICON)
coll = COLLECT(exe, a.binaries, a.datas, name="Kloopy", upx=False)
app = BUNDLE(
    coll,
    name="Kloopy.app",
    icon=ICON,
    bundle_identifier="io.github.tripbe.kloopy",
    version=VERSION,
    info_plist={
        "CFBundleName": "Kloopy",
        "CFBundleDisplayName": "Kloopy",
        "CFBundleShortVersionString": VERSION,
        "CFBundleVersion": VERSION,
        "LSMinimumSystemVersion": MIN_MACOS,
        "NSHighResolutionCapable": True,
        "NSHumanReadableCopyright": "GPL-2.0-or-later. Not affiliated with Ploopy.",
        "LSApplicationCategoryType": "public.app-category.utilities",
    },
)
