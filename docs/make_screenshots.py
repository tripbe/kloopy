"""Render the screenshots in docs/screenshots/ from Kloopy's offline preview.

Run from anywhere:  QT_QPA_PLATFORM=offscreen python3 docs/make_screenshots.py
Uses simulated trackballs and a temporary settings folder, so no personal data ends up
in the images.
"""

import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "kloopy"))
from PyQt6.QtWidgets import QApplication
app = QApplication(sys.argv)
app.setApplicationDisplayName("Kloopy")
from kloopy.main_window import MainWindow
from kloopy.hid_device import MockPloopyDevice
from kloopy.devices import MODEL_APLUS, MODEL_NANO2
from kloopy.profiles import ProfileStore
from kloopy.macros import MacroStep
from kloopy import build_dialog

OUT = REPO / "docs" / "screenshots"
OUT.mkdir(parents=True, exist_ok=True)
tmp = Path(tempfile.mkdtemp())

def shot(widget, name):
    app.processEvents()
    widget.grab().save(str(OUT / name))
    print("saved", name)

w = MainWindow(device=MockPloopyDevice(model=MODEL_APLUS), store=ProfileStore(base_dir=tmp / "a"))
w.resize(1300, 820); w.show()
w.selected_col = 2
w.picker.select("list", "KDE Plasma", "Desktops")
w._refresh_canvas_and_summary()
shot(w, "main-assign.png")

w.picker.search.setText("tab")
shot(w.right_tabs, "assign-search.png")
w.picker.search.clear()
w.picker.select("layers")
shot(w.right_tabs, "assign-layers.png")

w.right_tabs.setCurrentIndex(w.macros_tab_index)
ed = w.macro_editor
ed.select_slot(0); ed.edt_name.setText("Signature"); ed.edt_name.textEdited.emit("Signature")
ed.append_steps([MacroStep("text", "Best regards,"), MacroStep("tap", 0x28), MacroStep("delay", 100), MacroStep("text", "Kloopy user")])
ed.select_slot(1); ed.edt_name.setText("Copy + paste"); ed.edt_name.textEdited.emit("Copy + paste")
ed.append_steps([MacroStep("down", 0xE0), MacroStep("tap", 0x06), MacroStep("up", 0xE0), MacroStep("delay", 50),
                 MacroStep("down", 0xE0), MacroStep("tap", 0x19), MacroStep("up", 0xE0)])
ed.save_to_device()
ed.select_slot(0)
shot(w.right_tabs, "macros.png")

w.right_tabs.setCurrentIndex(w._custom_fw_tab_index)
w.resize(1750, 900)
p = w.custom_fw_panel
for idx, name in ((0, "fw-wheels.png"), (1, "fw-gestures.png"), (2, "fw-leds.png"), (3, "fw-sensor.png"), (4, "fw-dragscroll.png")):
    p.subtabs.setCurrentIndex(idx)
    shot(w.right_tabs, name)
w.close()

n = MainWindow(device=MockPloopyDevice(model=MODEL_NANO2), store=ProfileStore(base_dir=tmp / "n"))
n.resize(1300, 900); n.show(); n.btn_log.setChecked(True)
n.selected_col = 0
n._apply_keycode_to_selected(0x7E4A)
n.log_pane.clear()
n.log_pane.chk_watch.blockSignals(True); n.log_pane.chk_watch.setChecked(True); n.log_pane.chk_watch.blockSignals(False)
n._log("Watching the trackball: button presses, drag scroll, sniper, layer and DPI.")
n._log("#1 Button pressed → Drag Scroll: Hold, Double-Tap Locks [PKC_DRAG_SCROLL_TD] (L0)")
n._log("#1 released after 120 ms")
n._log("drag scroll ON")
n._log("drag scroll OFF")
n._log("DPI 900 → 1600")
shot(n, "nano2-log.png")

from kloopy.github_dialog import GitHubFilesDialog  # noqa: E402
from kloopy.preset_preview import PreviewContext  # noqa: E402

imp = GitHubFilesDialog(lambda: PreviewContext(model=MODEL_APLUS, custom_fw=True, taphold=True,
                                               macro_buffer=3600, system="KDE / Linux", us_layout=True))
imp.resize(1100, 680); imp.show()
imp.open_file(Path(__file__).resolve().parents[1] / "presets" / "browser.json")
shot(imp, "import.png")
imp.close()

dlg = build_dialog.BuildFlashDialog(MODEL_NANO2, reboot_to_bootloader=lambda: False, telemetry=None)
dlg.resize(760, 900); dlg.show()
shot(dlg, "build-flash.png")
dlg.close(); n.close()
