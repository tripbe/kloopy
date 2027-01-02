"""Render the screenshots in docs/screenshots/ from Kloopy's offline preview.

Run from anywhere:  QT_QPA_PLATFORM=offscreen python3 docs/make_screenshots.py
Uses simulated trackballs and a temporary settings folder, so no personal data ends up
in the images.
"""

import os
import time
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "kloopy"))
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication
app = QApplication(sys.argv)
app.setApplicationDisplayName("Kloopy")
from kloopy.firmware_variants import default_variant  # noqa: E402
from kloopy.main_window import MainWindow
from kloopy.hid_device import MockPloopyDevice
from kloopy.devices import MODEL_APLUS, MODEL_NANO2
from kloopy.profiles import ProfileStore
from kloopy.macros import MacroStep
from kloopy import build_dialog

OUT = REPO / "docs" / "screenshots"
OUT.mkdir(parents=True, exist_ok=True)
tmp = Path(tempfile.mkdtemp())
# also what isn't in a ProfileStore: the user's firmware library, names and guide settings must not be in a picture
for var in ("XDG_CONFIG_HOME", "APPDATA"):
    os.environ[var] = str(tmp / "config")

def icons_read():
    """The icons at the gesture ring are read in a thread: wait for them, at most 5 seconds."""
    from kloopy.ring_icons import IconLoader

    loaders = [i for w in QApplication.topLevelWidgets() for i in w.findChildren(IconLoader)]
    for _ in range(500):
        app.processEvents()
        if not any(i._queue for i in loaders):
            break
        time.sleep(0.01)
    for _ in range(10):  # the last one may still be on its way
        time.sleep(0.01)
        app.processEvents()


def shot(widget, name):
    icons_read()
    widget.grab().save(str(OUT / name))
    print("saved", name)

dev = MockPloopyDevice(model=MODEL_APLUS)
dev.recipe_id = default_variant("aplus").recipe("aplus").recipe_id  # the Firmware page names it
w = MainWindow(device=dev, store=ProfileStore(base_dir=tmp / "a"))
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
modtap = next(i for i, (title, _w) in enumerate(w.picker._pages) if title.startswith("Mod-Tap"))
w.picker.select("page", modtap)
shot(w.right_tabs, "assign-modtap.png")
w.keymap[0][2] = 0x0106  # Ctrl+C, highlighted on the keyboard
w._refresh_canvas_and_summary()
w.picker.select("keyboard")
shot(w.right_tabs, "assign-keyboard.png")
w._on_button_selected(7)  # right wheel: Assign to Press / Turn, one-click uses
w._wheel_preset_buttons["Zoom"].click()
w.wheel_target_buttons["cw"].click()
shot(w, "wheel-card.png")
w.wheel_target_buttons["press"].click()
w._on_button_selected(2)
w._set_layer_name(3, "Browser")  # layer tabs with names, and the all-layers table
w.btn_overview.setChecked(True)
w.resize(1300, 1080)
w.resizeDocks([w.overview_dock], [340], Qt.Orientation.Vertical)
QApplication.processEvents()
shot(w, "layers-overview.png")
w.btn_overview.setChecked(False)
w._set_layer_name(3, "")
w.resize(1300, 820)

w.show_page("macros")
ed = w.macro_editor
ed.select_slot(0); ed.edt_name.setText("Signature"); ed.edt_name.textEdited.emit("Signature")
ed.append_steps([MacroStep("text", "Best regards,"), MacroStep("tap", 0x28), MacroStep("delay", 100), MacroStep("text", "Kloopy user")])
ed.select_slot(1); ed.edt_name.setText("Copy + paste"); ed.edt_name.textEdited.emit("Copy + paste")
ed.append_steps([MacroStep("down", 0xE0), MacroStep("tap", 0x06), MacroStep("up", 0xE0), MacroStep("delay", 50),
                 MacroStep("down", 0xE0), MacroStep("tap", 0x19), MacroStep("up", 0xE0)])
ed.save_to_device()
ed.select_slot(0)
shot(w.right_tabs, "macros.png")

w.resize(1750, 900)
p = w.custom_fw_panel
for page, name in (("gestures", "fw-gestures.png"), ("leds", "fw-leds.png"), ("pointer", "fw-sensor.png")):
    w.show_page(page)
    shot(w.right_tabs, name)
for part, name in (("wheels", "fw-wheels.png"), ("extras", "fw-dragscroll.png")):
    shot(p.sections[part], name)
p.fill_empty_taphold_slots()  # this system's demo set, as a user would load it
w.show_page("taphold")
p.show_taphold_slot(1)
shot(w.right_tabs, "fw-taphold.png")
w.show_page("memory")
shot(w.right_tabs, "fw-device.png")
w.show_page("firmware")
shot(w.right_tabs, "fw-firmware.png")
p.mark_saved()  # the demo set was only for the picture: closing must not ask to save it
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

# the same window in basic mode
from kloopy.hints import HINTS  # noqa: E402

sm = MainWindow(device=MockPloopyDevice(model=MODEL_APLUS), store=ProfileStore(base_dir=tmp / "basic"))
sm.profile_store.update_ui_state(hints_done=[key for key, *_ in HINTS])
sm.set_ui_mode("basic"); sm.resize(1300, 820); sm.show()
sm.show_page("overview"); sm.start_page.offer.btn_later.click(); shot(sm, "basic-overview.png")
sm.start_tour(); sm.tour_window.show_step(4); shot(sm.tour_window, "tour.png"); sm.tour_window.close()
sm.show_page("buttons"); sm._on_button_selected(3)
shot(sm, "basic-buttons.png")
sm.show_page("pointer")
shot(sm, "basic-pointer.png")
sm.close()

# a MIDI layer, filled by "Suggest…"
mw = MainWindow(device=MockPloopyDevice(model=MODEL_APLUS, midi=True), store=ProfileStore(base_dir=tmp / "midi"))
mw.resize(1300, 860); mw.show()
mw.layer_combo.setCurrentIndex(3); mw.show_page("midi")
mw.ask_fill = lambda _text: True
mw.custom_fw_panel.midi_layer_view.btn_suggest.click()
shot(mw, "midi-layer.png")
# the MIDI monitor: the ball turns Master, the wheels Gain and Attack
from kloopy import midi_controls as mc, midi_input  # noqa: E402

midi = mw.custom_fw_panel.cfg.midi
for i, name in enumerate(("Master", "Gain", "Attack")):
    midi.slots[i] = mc.MidiControl(mc.KNOB, number=20 + i, relative=2, name=name)
for i in range(3, mc.CONTROLS):
    midi.slots[i] = None
fake = midi_input.FakeBackend("Ploopy A+ Trackball")
mw.midi_listener = lambda: midi_input.MidiListener("ploopy", lambda: fake)
mw.act_midi_monitor.trigger()
mw.midi_monitor.resize(560, 480)
for number, value in ((20, 65), (20, 65), (21, 63), (20, 65), (22, 65), (22, 65), (21, 63), (20, 65)):
    fake.send(bytes((0xB0, number, value)))
    mw.midi_monitor.tick()
    time.sleep(0.04)
shot(mw.midi_monitor, "midi-monitor.png")
mw.custom_fw_panel.mark_saved(); mw.close()

from kloopy.github_dialog import GitHubFilesDialog  # noqa: E402
from kloopy.preset_preview import PreviewContext  # noqa: E402

imp = GitHubFilesDialog(lambda: PreviewContext(model=MODEL_APLUS, custom_fw=True, taphold=True,
                                               macro_buffer=3600, system="KDE / Linux", us_layout=True))
imp.resize(1100, 680); imp.show()
imp.lst_files.setCurrentRow(next(i for i in range(imp.lst_files.count()) if imp.lst_files.item(i).text().strip() == "VLC"))
_end = time.monotonic() + 5
while imp._current is None and time.monotonic() < _end:  # loaded in the background
    app.processEvents()
shot(imp, "import.png")
imp.close()

dlg = build_dialog.BuildFlashDialog(MODEL_NANO2, reboot_to_bootloader=lambda: False, telemetry=None)
dlg.resize(760, 520); dlg.show()
shot(dlg, "build-flash.png")
dlg.close(); n.close()

# the flashing step with the bootloader guard: the dialog asks for the hold on the trackball
from kloopy.custom_channel import BOOT_ARMED, BOOT_HOLDING, BOOT_TIMED_OUT  # noqa: E402

states = iter([BOOT_ARMED, BOOT_HOLDING, BOOT_ARMED, BOOT_TIMED_OUT])
g = build_dialog.BuildFlashDialog(MODEL_APLUS, reboot_to_bootloader=lambda: "confirm",
                                  boot_state=lambda: next(states, BOOT_TIMED_OUT),
                                  backup=lambda: "", telemetry=w.custom_fw_panel.telemetry)
g.resize(760, 520); g.show()
g.next()
shot(g, "flash-check.png")
g._file_mode = True
g._start_run("wait_rp2")
g._backup_file = "pre_flash.json"  # as if the backup had been made
g._say("Flashing kloopy-aplus-standard.uf2")
g._deadline = 1e12
g._request_boot()
import kloopy.build_dialog as _bd  # noqa: E402
_bd.list_connected_ploopy_devices = lambda: [type("D", (), {"model": MODEL_APLUS, "serial": "", "path": "x"})()]
for _ in range(4):
    g._poll()
g._timer.stop(); g._stage = "idle"
shot(g, "flash-confirm.png")
g.close()

# gestures per layer (experimental build option): the Gestures page of the A+, the Nano 2's wheel
from kloopy.keycodes import parse_keycode  # noqa: E402

ga = MainWindow(device=MockPloopyDevice(model=MODEL_APLUS, layer_gestures=True),
                store=ProfileStore(base_dir=tmp / "ga"))
ga.resize(1500, 860); ga.show()
ga._on_button_selected(ga.model.gesture_cells_col + 6)  # North
shot(ga, "gesture-layers-aplus.png")
ga.close()

gn = MainWindow(device=MockPloopyDevice(model=MODEL_NANO2, layer_gestures=True),
                store=ProfileStore(base_dir=tmp / "gn"))
gn.resize(1300, 860); gn.show()
first = gn.model.gesture_cells_col
gn._write_single_keycode(0, first + 6, parse_keycode("TO(1)"))   # North: Switch to layer 1
gn._on_button_selected(first + 6)
shot(gn.custom_fw_panel.compass, "gesture-layers-nano2.png")
gn.close()

# the on-screen gesture guide's ring, as kloopy --hud shows it at the pointer
from PyQt6.QtCore import QPoint  # noqa: E402
from kloopy import hud  # noqa: E402
from kloopy.devices import DEFAULT_GESTURE_KEYCODES  # noqa: E402

ring = hud.GestureRing("window", 360)
ring.set_labels([hud.gesture_label(k) for k in DEFAULT_GESTURE_KEYCODES], False, "Layer 0")
ring.begin(40)
ring.move_to(34, -18, 0)  # rolling East: "Next Desktop" lights up
ring.show_at(QPoint(400, 300))
shot(ring, "hud-ring.png")
ring.hide()

# layer 0 as a menu: each direction switches to a layer, flicking up opens "Browsing"
menu = hud.GestureRing("window", 360)
menu.set_labels([("Desktops", "Switch layer"), ("", ""), ("Media", "Switch layer"), ("", ""),
                 ("Windows", "Switch layer"), ("", ""), ("Browsing", "Switch layer"), ("", "")],
                False, "Layer 0 · menu")
menu.begin(40)
menu.move_to(-4, -38, 6)  # rolling North (direction 6)
menu.show_at(QPoint(400, 300))
shot(menu, "hud-ring-menu.png")
menu.hide()

# the "Browsing" layer, with the panel of the layer's button actions beside the ring
br = hud.GestureRing("window", 360)
br.set_labels([hud.gesture_label(parse_keycode(k)) for k in (
    "LCTL(KC_TAB)", "LCTL(KC_W)", "KC_PGDN", "LCTL(LSFT(KC_T))",
    "LCTL(LSFT(KC_TAB))", "KC_F5", "KC_PGUP", "LCTL(KC_T)")], False, "Browsing")
br.set_buttons([
    ("#1 Left", "Left Click", ""), ("#2 Right", "Right Click", ""),
    ("#3 Middle", "Back", "Alt+Left"), ("#4 Back", "Forward", "Alt+Right"),
    ("#5 Forward", "Layer 0 · menu", "Switch layer"), ("#6 DPI", "Find", "Ctrl+F"),
], "Browsing")
br.begin(40)
br.move_to(36, 4, 0)  # rolling East: "Next Tab" lights up
br.show_at(QPoint(400, 300))
shot(br, "hud-ring-buttons.png")
br.hide()

# your own names for actions; last and in its own window, because the names are global
from kloopy.keycodes import parse_keycode, set_action_names
n = MainWindow(device=MockPloopyDevice(model=MODEL_APLUS), store=ProfileStore(base_dir=tmp / "names"))
n.resize(1300, 820); n.show()
for _col, _keys, _name in ((2, "shift+meta+s", "Screenshot"), (3, "ctrl+shift+t", "Reopen the closed tab")):
    n._write_single_keycode(0, _col, parse_keycode(_keys))
    n._set_action_name(parse_keycode(_keys), _name)
n._on_button_selected(2)
n.picker.select("list", "My names")
shot(n, "assign-names.png")
set_action_names({})
n.close()

# a layer file in the preview, before it is on the trackball
pv = MainWindow(device=MockPloopyDevice(model=MODEL_APLUS), store=ProfileStore(base_dir=tmp / "preview"))
pv.resize(1250, 820); pv.show()
pv.import_layout_from_path(Path(__file__).resolve().parents[1] / "presets/layers/vim-layer-aplus.json", confirm=True)
shot(pv, "preview.png")
pv._leave_preview()
pv.close()
