# PyInstaller spec for the Windows app: one folder with Kloopy.exe (windowed) and
# kloopy-cli.exe (console, for --check, --drag-scroll shortcuts and the cloud build
# helper), sharing one copy of Python, PyQt6 and hidapi. Run through build.ps1.
# -*- mode: python -*-

import os
from pathlib import Path

HERE = Path(SPECPATH)
REPO = HERE.parents[1]
ICON = os.environ.get("KLOOPY_ICON", str(HERE / "build" / "kloopy.ico"))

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
    [str(HERE / "kloopy_entry.py")],
    pathex=[str(REPO / "kloopy")],
    datas=datas,
    hiddenimports=["hid", "kloopy.cloud_build", "PyQt6.QtSvg"],
    excludes=["tkinter", "unittest", "pydoc_data", "PyQt6.QtWebEngineCore", "PyQt6.QtQml",
              "PyQt6.QtQuick", "PyQt6.QtMultimedia", "PyQt6.QtPdf", "PyQt6.Qt3DCore"],
    noarchive=False,
)
# Qt's OpenSSL plugin and the OpenSSL found on the build machine for it. Kloopy uses Qt's network only for local
# sockets; downloads go through Python's own OpenSSL (libssl-3.dll, libcrypto-3.dll without "-x64"), which stays.
QT_OPENSSL = {"qopensslbackend.dll", "libssl-3-x64.dll", "libcrypto-3-x64.dll"}
a.binaries = [b for b in a.binaries if os.path.basename(b[0].replace("\\", "/")).lower() not in QT_OPENSSL]
pyz = PYZ(a.pure)

common = dict(
    exclude_binaries=True,
    icon=ICON,
    version=os.environ.get("KLOOPY_VERSION_FILE") or None,
    upx=False,
)
gui = EXE(pyz, a.scripts, [], name="Kloopy", console=False, **common)
cli = EXE(pyz, a.scripts, [], name="kloopy-cli", console=True, **common)

coll = COLLECT(gui, cli, a.binaries, a.datas, name="Kloopy", upx=False)
