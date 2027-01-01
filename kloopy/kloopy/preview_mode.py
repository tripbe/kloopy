"""Preview mode: a profile or layer file shown in the main window before it is on the trackball.

The window runs on a simulated trackball (MockPloopyDevice) that starts as a copy of the real
one, with the file on top, and on a temporary settings folder, so nothing done in a preview
reaches the trackball or the stored names. "Put on trackball" writes only what differs.
"""

from __future__ import annotations

import copy
import json
import tempfile
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
)

from . import button_messages, ring_icons
from .plain_text import QMessageBox, plain
from .custom_channel import CustomChannelClient, CustomFwConfig, describe_wheel_turn, turn_inherited
from .convert_start import Conversion
from .devices import GESTURE_ARROWS, MODELS_BY_ID
from .hid_device import MockPloopyDevice
from .keycodes import (
    QK_DF,
    QK_LAYER_TAP_MIN,
    QK_MACRO,
    QK_MO,
    QK_OSL,
    QK_TG,
    QK_TO,
    QK_TT,
    set_action_names,
    short_button_label,
)
from .layer_transfer import file_layers, layer_summary
from .layer_views import layer_short_name
from .more_pages import describe_changes
from .macros import (
    ACTION_NAMES_FILE,
    ACTION_NAMES_KEY,
    MacroNames,
    MacroSlot,
    encode_buffer,
    load_action_names,
    macro_title,
    risky_steps,
    save_layer_action_names,
    slot_layouts,
)
from .profiles import Profile, ProfileStore
from .way_out import base_layer, stuck_layers

TRANSPARENT = 0x0001
CLICKS = (0x00D1, 0x00D2)  # never offered for "Get there with"


@dataclass
class TrackballSnapshot:
    """Everything an import can change: a full profile and the stored names (Undo, preview)."""

    profile: Profile
    layer_names: Dict[int, str]
    action_names: Dict[int, str]
    layer_action_names: Dict[int, Dict[int, str]]
    messages: Optional[Dict[int, Dict[button_messages.Key, str]]] = None  # button texts; None: leave them alone

    def key(self) -> str:
        """Equal for two snapshots with the same content."""
        data = self.profile.to_dict()
        for k in ("created_at", "name", "notes", "kde_mouse"):
            data.pop(k, None)
        return json.dumps([data, self.layer_names, self.action_names, self.layer_action_names],
                          sort_keys=True, default=str)


@dataclass
class Changes:
    """What a preview changes compared with the trackball."""

    buttons: Dict[int, Set[int]] = field(default_factory=dict)  # layer → columns
    wheels: Dict[int, Set[str]] = field(default_factory=dict)  # layer → "left" / "right"
    macros: List[int] = field(default_factory=list)
    settings: bool = False  # custom firmware settings other than the wheels per layer
    names: bool = False

    @property
    def layers(self) -> Set[int]:
        return set(self.buttons) | set(self.wheels)

    @property
    def config(self) -> bool:
        return self.settings or bool(self.wheels)

    def __bool__(self) -> bool:
        return bool(self.layers or self.macros or self.settings or self.names)

    def summary(self) -> str:
        parts = []
        for layer in sorted(self.layers):
            n, w = len(self.buttons.get(layer, ())), len(self.wheels.get(layer, ()))
            what = [f"{n} button{'s' if n != 1 else ''}/gesture{'s' if n != 1 else ''}"] if n else []
            what += [f"{w} wheel{'s' if w != 1 else ''}"] if w else []
            parts.append(f"layer {layer}: {', '.join(what)}")
        if self.macros:
            parts.append(f"{len(self.macros)} macro{'s' if len(self.macros) != 1 else ''}")
        if self.settings:
            parts.append("settings")
        if self.names:
            parts.append("names")
        return " · ".join(parts) or "nothing differs from the trackball"


def compare(old: TrackballSnapshot, new: TrackballSnapshot) -> Changes:
    ch = Changes()
    for layer, (a, b) in enumerate(zip(old.profile.keymap, new.profile.keymap)):
        cols = {c for c, (x, y) in enumerate(zip(a, b)) if x != y}
        if cols:
            ch.buttons[layer] = cols
    ca, cb = old.profile.custom_config, new.profile.custom_config
    if ca is not None and cb is not None:
        for layer, (a, b) in enumerate(zip(ca.wheels.layers, cb.wheels.layers)):
            da, db = a.to_dict(), b.to_dict()
            sides = {k.split("_")[0] for k in da if da[k] != db.get(k)}
            if sides:
                ch.wheels[layer] = sides
        da, db = ca.to_dict(), copy.deepcopy(cb)
        db.wheels.layers = copy.deepcopy(ca.wheels.layers)
        ch.settings = da != db.to_dict()
    ma, mb = old.profile.macros or [], new.profile.macros or []
    none = MacroSlot().to_dict()  # no list at all is the same as empty macros
    ch.macros = [i for i in range(max(len(ma), len(mb)))
                 if (ma[i].to_dict() if i < len(ma) else none) != (mb[i].to_dict() if i < len(mb) else none)]
    ch.names = (old.layer_names, old.action_names, old.layer_action_names) != (
        new.layer_names, new.action_names, new.layer_action_names)
    return ch


def switches_to(code: int, layer: int) -> bool:
    """Whether this keycode turns `layer` on (hold, toggle, switch, one-shot, layer-tap)."""
    if QK_LAYER_TAP_MIN <= code <= QK_LAYER_TAP_MIN | 0x0FFF:
        return (code >> 8) & 0x0F == layer
    return code in {base | layer for base in (QK_MO, QK_TG, QK_TO, QK_TT, QK_OSL, QK_DF)}


def ways_to(snapshot: TrackballSnapshot, layer: int) -> List[str]:
    """The buttons, gestures and slots that already lead to `layer`."""
    p, out = snapshot.profile, []
    model = p.model
    for li, row in enumerate(p.keymap):
        for col, code in enumerate(row):
            if li != layer and switches_to(code, layer):
                out.append((f"gesture {model.buttons[col].name}" if model.is_gesture_cell(col)
                            else f"button {col + 1}") + (f" on layer {li}" if li else ""))
    if p.custom_config is not None:
        for i, slot in enumerate(p.custom_config.taphold):
            if any(switches_to(c, layer) for c in (slot.tap, slot.hold, slot.double_tap, slot.tap_hold)):
                out.append(f"tap/hold slot {i + 1}")
        if model.gesture_cells_col < 0:
            out += [f"gesture {GESTURE_ARROWS[d]}" for d, c in enumerate(p.custom_config.gestures.keycodes[:8])
                    if switches_to(c, layer)]
    return out


def default_target(snapshot: TrackballSnapshot, source: int, name: str) -> int:
    """Where a single layer goes: the layer that already has this name (an update), else the
    file's own layer if it is empty, else the first empty one, else the file's own."""
    rows = snapshot.profile.keymap
    short = layer_short_name(source, name).strip().lower()
    for layer, own in snapshot.layer_names.items():
        if 0 < layer < len(rows) and own.strip().lower() == short:
            return layer
    empty = [i for i, row in enumerate(rows) if i and all(c == TRANSPARENT for c in row)]
    if source in empty or not empty:
        return source if source < len(rows) else 0
    return empty[0]


class PreviewBar(QFrame):
    """The coloured bar that says this is not on the trackball yet."""

    targetChanged = pyqtSignal(int)
    reachChanged = pyqtSignal(object)  # column on layer 0, or None
    showNow = pyqtSignal(bool)
    layersRequested = pyqtSignal()
    discardRequested = pyqtSignal()
    saveRequested = pyqtSignal()
    commitRequested = pyqtSignal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("previewBar")
        self.setStyleSheet(
            "#previewBar { background: #b45309; border-radius: 6px; }"
            "#previewBar QLabel, #previewBar QRadioButton { color: white; }"
            "#previewBar QRadioButton:checked { font-weight: bold; }"
            "#previewBar QRadioButton::indicator { width: 9px; height: 9px; border: 2px solid white;"
            " border-radius: 6px; }"
            "#previewBar QRadioButton::indicator:checked { background: white; }")
        v = QVBoxLayout(self)
        v.setContentsMargins(10, 6, 10, 6)
        v.setSpacing(4)
        top = QHBoxLayout()
        self.lbl_title = QLabel()
        self.lbl_title.setTextFormat(Qt.TextFormat.PlainText)  # a name from a file
        self.lbl_title.setStyleSheet("font-weight: bold;")
        top.addWidget(self.lbl_title)
        self.lbl_target = QLabel("→ put it into")
        top.addWidget(self.lbl_target)
        self.cmb_target = QComboBox()
        self.cmb_target.activated.connect(lambda _i: self.targetChanged.emit(int(self.cmb_target.currentData())))
        top.addWidget(self.cmb_target)
        self.lbl_reach = QLabel("Get there with")
        top.addWidget(self.lbl_reach)
        self.cmb_reach = QComboBox()
        self.cmb_reach.setToolTip("Puts \"Toggle layer\" for the new layer on a button or gesture of layer 0")
        self.cmb_reach.activated.connect(lambda _i: self.reachChanged.emit(self.cmb_reach.currentData()))
        top.addWidget(self.cmb_reach)
        self.btn_layers = QPushButton("Choose && map layers…")
        self.btn_layers.clicked.connect(self.layersRequested.emit)
        top.addWidget(self.btn_layers)
        top.addStretch(1)
        v.addLayout(top)
        low = QHBoxLayout()
        self.lbl_changes = QLabel()
        self.lbl_changes.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_changes.setWordWrap(True)
        low.addWidget(self.lbl_changes, stretch=1)
        group = QButtonGroup(self)
        self.rb_now = QRadioButton("Now")
        self.rb_now.setToolTip("Show what is on the trackball now, to compare")
        self.rb_preview = QRadioButton("Preview")
        self.rb_preview.setChecked(True)
        for rb in (self.rb_now, self.rb_preview):
            group.addButton(rb)
            low.addWidget(rb)
        self.rb_now.toggled.connect(self.showNow.emit)
        self.btn_discard = QPushButton("Discard")
        self.btn_discard.clicked.connect(self.discardRequested.emit)
        self.btn_save = QPushButton("Save as Profile…")
        self.btn_save.clicked.connect(self.saveRequested.emit)
        self.btn_commit = QPushButton("Put on trackball…")
        self.btn_commit.setStyleSheet("font-weight: bold;")
        self.btn_commit.clicked.connect(self.commitRequested.emit)
        for b in (self.btn_discard, self.btn_save, self.btn_commit):
            low.addWidget(b)
        v.addLayout(low)
        self.show_save_target(False)
        self.hide()

    def show_save_target(self, now: bool) -> None:
        self.btn_save.setText("Save Current as Profile…" if now else "Save Preview as Profile…")
        self.btn_save.setToolTip("Saves what is on the trackball now" if now else "Saves the preview, with your changes")


@dataclass
class _Live:
    """The real side, put away while a preview runs."""

    device: object
    client: Optional[CustomChannelClient]
    store: ProfileStore
    macro_names_store: MacroNames
    layer_names_store: MacroNames
    action_names_store: MacroNames
    undo_stack: list
    current_layer: int
    selected_col: int
    connected: bool


@dataclass
class PreviewState:
    profile: Profile
    path: Path
    live: _Live
    snapshot: TrackballSnapshot  # the trackball when the preview began
    mapping: Optional[Dict[int, int]]  # file layer → target; None = the whole profile
    baseline: Optional[TrackballSnapshot] = None  # the same, as the simulated trackball reports it
    filled: Optional[TrackballSnapshot] = None  # with the file on top, before the user's own edits
    applied: str = ""  # TrackballSnapshot.key() before the user's own edits
    notes: List[str] = field(default_factory=list)
    reach: Optional[int] = None  # layer 0 column that leads to the new layer
    reach_old: int = 0
    tmp: Optional[tempfile.TemporaryDirectory] = None
    changes: Changes = field(default_factory=Changes)
    show_now: bool = False
    conversion: Optional[Conversion] = None  # a setup converted for another system

    @property
    def target(self) -> Optional[int]:
        """The new layer's number when the file brings exactly one."""
        if self.conversion is not None:
            return self.conversion.choice.into
        return next(iter(self.mapping.values())) if self.mapping and len(self.mapping) == 1 else None


class PreviewMixin:
    """Preview mode of MainWindow."""

    _preview: Optional[PreviewState] = None

    def _build_preview_bar(self) -> PreviewBar:
        bar = self.preview_bar = PreviewBar()
        bar.targetChanged.connect(self._preview_set_target)
        bar.reachChanged.connect(self._preview_set_reach)
        bar.showNow.connect(self._preview_show_now)
        bar.layersRequested.connect(self._preview_choose_layers)
        bar.discardRequested.connect(lambda: self.close_preview("closing the preview", always_ask=False))
        bar.saveRequested.connect(self._preview_save_profile)
        bar.commitRequested.connect(self.commit_preview)
        return bar

    # ---- entering and leaving ---------------------------------------------
    def _pick_source_layer(self, profile: Profile, into: int) -> Optional[int]:
        """Which layer of the file goes into layer `into`; asks when it has several."""
        layers = file_layers(profile)
        if len(layers) == 1:
            return layers[0].index
        texts = [f"{l.index} · {layer_short_name(l.index, l.name)}: {layer_summary(l, self._overview_label)[:70]}"
                 for l in layers]
        text, ok = QInputDialog.getItem(
            self, "Load Layer", plain(f"Which layer of '{profile.name}' goes into layer {into}?"), texts,
            next((i for i, l in enumerate(layers) if l.index == into), 0), False)
        return layers[texts.index(text)].index if ok and text in texts else None

    def open_preview(self, profile: Profile, path: Path, into: Optional[int] = None,
                     conversion: Optional[Conversion] = None) -> bool:
        """Show `profile` (a whole one or a layer file) on top of the current trackball.
        into: take only one of its layers, for this layer."""
        if self._blocked_by_flash("Opening a preview"):  # the backup needs the real trackball
            return False
        source = None
        if into is not None:
            source = self._pick_source_layer(profile, into)
            if source is None:
                return False
        if self._preview is not None and not self.close_preview("opening another file", always_ask=False):
            return False
        if not self._confirm_unsaved("opening a preview"):
            return False
        self.log_pane.chk_watch.setChecked(False)
        snapshot = self._snapshot()
        mapping = None
        if source is not None:
            mapping = {source: into}
        elif profile.layer_indices is not None:
            mapping = {i: i for i in profile.layer_indices}
            if len(mapping) == 1:
                source = profile.layer_indices[0]
                mapping = {source: default_target(snapshot, source, profile.layer_names[0])}
        live = _Live(
            self.device, self.custom_fw_panel.client, self.store, self.macro_names_store, self.layer_names_store,
            self.action_names_store, self._undo_stack, self.current_layer, self.selected_col,
            bool(self.device.connected),
        )
        self._preview = PreviewState(profile, path, live, snapshot, mapping, conversion=conversion)
        # they belong to this computer: a file from elsewhere doesn't change them unless the user wants it
        self.changes_page.chk_kde.setChecked(Path(self.store.base_dir).resolve() in Path(path).resolve().parents)
        try:
            self._fill_preview()
        except Exception as exc:
            self._leave_preview()
            self._warn("Preview Failed", f"'{profile.name}' can't be shown: {exc}")
            return False
        self._set_preview_controls(True)
        self._refresh_pages()
        self.show_page("changes")
        self._report(f"'{profile.name}' is only shown here. Nothing is on the trackball yet.", 8000)
        return True

    def _fill_preview(self) -> None:
        """(Re)build the simulated trackball: the real one's state, then the file."""
        st = self._preview
        st.baseline = st.filled = None  # no comparing while it is being filled
        st.show_now = False
        snap, model = st.snapshot, self.model
        old_tmp, st.tmp = st.tmp, tempfile.TemporaryDirectory(prefix="kloopy-preview-")
        base = Path(st.tmp.name)
        self.store = ProfileStore(base_dir=base)
        self.macro_names_store = MacroNames(base)
        self.layer_names_store = MacroNames(base, "layer_names.json")
        self.action_names_store = MacroNames(base, ACTION_NAMES_FILE)
        if old_tmp is not None:
            old_tmp.cleanup()
        self.layer_names_store.set(model.model_id, snap.layer_names)
        self.action_names_store.set(ACTION_NAMES_KEY, snap.action_names)
        for layer, names in snap.layer_action_names.items():
            save_layer_action_names(model.model_id, layer, names, base)
        set_action_names(snap.action_names)
        button_messages.save(snap.messages or {}, model.model_id, "", base)

        custom = snap.profile.custom_config is not None or (
            not st.live.connected and st.profile.custom_config is not None)
        # like the real one; without a trackball, like the file
        like = snap.profile.custom_config or (None if st.live.connected else st.profile.custom_config)
        dev = MockPloopyDevice(
            model=MODELS_BY_ID.get(model.model_id, model), initial_keymap=snap.profile.keymap,
            simulate_custom_firmware=custom, layer_gestures=model.gesture_cells_col >= 0,
            more_settings=like is not None and like.more is not None,
            midi=like is not None and like.midi is not None)
        dev.modes = like is None or like.long is not None or ("extras", "mode_idle_s") not in like.unsaid
        dev.button_end = like is None or ("extras", "button_ends_gestures") not in like.unsaid
        dev.pointer_extras = like is None or ("extras", "vertical_pct") not in like.unsaid
        info = getattr(st.live.device, "info", None)
        if info is not None and st.live.connected:
            dev.info = replace(dev.info, macro_count=info.macro_count, macro_buffer_size=info.macro_buffer_size)
            dev._macro_buf = bytearray(info.macro_buffer_size)
        if snap.profile.macros:
            self.macro_names_store.set(
                model.model_id, {i: m.name for i, m in enumerate(snap.profile.macros) if m.name})
            self._macro_layouts.set(model.model_id, slot_layouts(snap.profile.macros))
            dev.write_macro_buffer(encode_buffer([m.steps for m in snap.profile.macros], len(dev._macro_buf)))
        if custom and snap.profile.custom_config is not None:
            client = CustomChannelClient(dev.xfer)
            client.probe_telemetry()
            client.write_all(copy.deepcopy(snap.profile.custom_config), save=True)
        self.device = dev
        self._undo_stack = []
        self.reconnect_device()
        st.baseline = self._snapshot()
        st.reach = None
        self.preview_bar.rb_preview.setChecked(True)
        self.preview_bar.show_save_target(False)

        if st.mapping is None:
            self._apply_whole_profile(st.profile, "preview", f"Preview of '{st.profile.name}'")
        else:
            self._apply_layer_import(st.profile, st.mapping, st.path)
        # what reading the file left out, then what didn't fit this trackball
        st.notes = [*getattr(st.profile, "import_notes", ()), *self._import_notes]
        self._undo_stack = []
        self.btn_undo.setEnabled(False)
        st.filled = self._snapshot()
        st.applied = st.filled.key()
        if st.mapping:
            self.layer_combo.setCurrentIndex(min(st.mapping.values()))
        elif st.target is not None:  # one converted layer
            self.layer_combo.setCurrentIndex(st.target)
        self._mark_conversion_made()
        self._update_preview_bar()
        self._refresh_canvas_and_summary()

    def close_preview(self, what: str, always_ask: bool = True) -> bool:
        """Leave preview mode without writing. Asks when the user changed something in it."""
        st = self._preview
        if st is None:
            return True
        edited = self._preview_edited()
        if (always_ask or edited) and QMessageBox.question(
            self, "Preview not on the trackball",
            f"The preview of '{st.profile.name}' isn't on the trackball yet"
            + (", and you changed it" if edited else "") + f".\nDiscard it before {what}?",
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        ) != QMessageBox.StandardButton.Discard:
            return False
        self._leave_preview()
        return True

    def _leave_preview(self) -> None:
        """Back to the real trackball and the stored names."""
        st, self._preview = self._preview, None
        live = st.live
        self.device, self.store = live.device, live.store
        self.macro_names_store, self.layer_names_store = live.macro_names_store, live.layer_names_store
        self.action_names_store = live.action_names_store
        set_action_names(load_action_names(self.store.base_dir))
        self._set_preview_controls(False)
        self.current_layer = live.current_layer
        self.selected_col = live.selected_col
        self.reconnect_device()
        self._undo_stack = live.undo_stack
        self.btn_undo.setEnabled(bool(self._undo_stack))
        if st.tmp is not None:
            st.tmp.cleanup()

    def _set_preview_controls(self, on: bool) -> None:
        self.preview_bar.setVisible(on)
        for w in (self.device_combo, self.btn_reconnect, self.log_pane.chk_watch):
            w.setEnabled(not on)
        self.computer_section.setEnabled(not on)
        self.canvas.setEnabled(True)
        self.right_tabs.setEnabled(True)
        if on:
            self.status_badge.setText("Preview")

    @property
    def profile_store(self) -> ProfileStore:
        """The user's own profiles and UI state, also while a preview uses a temporary store."""
        return self._preview.live.store if self._preview is not None else self.store

    def _blocked_in_preview(self, what: str) -> bool:
        if self._preview is None:
            return False
        self._report(f"{what} isn't available in a preview: put it on the trackball or discard it first.", 6000)
        return True

    def _flush_preview_edits(self) -> None:
        """Edits not taken over yet (unfinished macros and slots, a setting changed just now)
        belong to the preview."""
        if self.macro_editor.is_dirty():
            self.macro_editor.save_to_device()
        if self.custom_fw_panel.is_dirty():
            self.custom_fw_panel.push_to_device_and_save()

    def _preview_edited(self) -> bool:
        return (self.macro_editor.is_dirty() or self.custom_fw_panel.is_dirty()
                or self._snapshot().key() != self._preview.applied)

    # ---- the bar ----------------------------------------------------------
    def _update_preview_bar(self) -> None:
        st, bar = self._preview, self.preview_bar
        single = st.target is not None
        bar.lbl_title.setText(f"PREVIEW: {st.profile.name}")
        bar.btn_layers.setVisible(len(st.profile.keymap) > 1 and st.conversion is None)
        for w in (bar.lbl_target, bar.cmb_target):
            w.setVisible(single and st.conversion is None)  # converting asked for it
        for w in (bar.lbl_reach, bar.cmb_reach):
            w.setVisible(single)
        bar.btn_commit.setEnabled(st.live.connected)
        bar.btn_commit.setToolTip("" if st.live.connected else "No trackball is connected")
        if not single:
            return
        shown = st.snapshot if st.conversion is None else self._snapshot()  # a converted profile brings its own ways
        rows = shown.profile.keymap
        bar.cmb_target.clear()
        for i in range(len(rows)):
            used = sum(1 for c in rows[i] if c != TRANSPARENT)
            name = shown.profile.layer_names[i] if i < len(shown.profile.layer_names) else f"Layer {i}"
            bar.cmb_target.addItem(f"{i} · {layer_short_name(i, name)} ({'empty' if not used else f'{used} in use'})", i)
        bar.cmb_target.setCurrentIndex(st.target)
        bar.cmb_reach.clear()
        known = ways_to(shown, st.target)
        bar.cmb_reach.addItem(f"{known[0]} (already set)" if known else "nothing yet: choose…", None)
        for col, code in enumerate(rows[0]):
            if st.target == 0 or code in CLICKS:
                continue
            place = (f"gesture {self.model.buttons[col].name}" if self.model.is_gesture_cell(col)
                     else f"button {col + 1}")
            now = short_button_label(code).replace("\n", " ")
            bar.cmb_reach.addItem(f"Toggle on {place} (now: {now})", col)
        bar.cmb_reach.setCurrentIndex(max(0, bar.cmb_reach.findData(st.reach)) if st.reach is not None else 0)

    def _preview_drop_edits(self) -> bool:
        return not self._preview_edited() or QMessageBox.question(
            self, "Preview changed", "This loads the file again and drops the changes you made in the preview. Go on?",
        ) == QMessageBox.StandardButton.Yes

    def _preview_set_target(self, layer: int) -> None:
        st = self._preview
        if layer == st.target:
            return
        if self._preview_drop_edits():
            st.mapping = {next(iter(st.mapping)): layer}
            self._fill_preview()
        else:
            self._update_preview_bar()

    def _preview_choose_layers(self) -> None:
        st = self._preview
        mapping = self._ask_layer_import(st.profile, st.path, st.mapping)
        if mapping is None or not self._preview_drop_edits():
            return
        st.mapping = None if mapping == "all" else mapping
        self._fill_preview()

    def _is_reach(self, col: int) -> bool:
        return self.keymap[0][col] == QK_TG | self._preview.target

    def _preview_set_reach(self, col: Optional[int]) -> None:
        """Put "Toggle layer" on a layer 0 button or gesture, and take it back from the last one."""
        st = self._preview
        was_applied = self._snapshot().key() == st.applied
        if st.reach is not None and self.keymap[0][st.reach] == QK_TG | st.target:
            self.keymap[0][st.reach] = st.reach_old
        st.reach = col
        if col is not None:
            st.reach_old = self.keymap[0][col]
            self.keymap[0][col] = QK_TG | st.target
        self.device.set_keymap(self.keymap)
        if was_applied:
            st.applied = self._snapshot().key()
        self._refresh_canvas_and_summary()

    # ---- the picture ------------------------------------------------------
    def _refresh_preview(self) -> None:
        """At the end of every refresh: mark what differs from the trackball."""
        st = self._preview
        if st is None or st.baseline is None:
            self.canvas.set_changed_cols(set())
            self.custom_fw_panel.compass.set_changed(())
            self.custom_fw_panel.side_compass.set_changed(())
            self.layer_bar.set_changed(set())
            self._show_check_marks(None, False)
            return
        now = self._snapshot()
        st.changes = ch = compare(st.baseline, now)
        cols = set(ch.buttons.get(self.current_layer, ()))
        cols |= {6 if side == "left" else 7 for side in ch.wheels.get(self.current_layer, ())}
        self.layer_bar.set_changed(ch.layers)
        text = "Nothing is on the trackball yet. Changes: " + ch.summary()
        if st.notes:
            text += "\n⚠ " + " ".join(st.notes)
        self.preview_bar.lbl_changes.setText(text)
        if st.conversion is not None:
            self._show_conversion(st.conversion, now)
        else:
            self.changes_page.show_changes(describe_changes(
                st.baseline, now, ch, st.notes, st.filled, self._keep_choices(now)))
        self.changes_page.show_kde(self._kde_changes())
        self._show_check_marks(now, not st.show_now)
        if st.show_now:
            self._paint_now()
            cols = set()
        self.canvas.set_changed_cols(cols)
        first = self.model.gesture_cells_col
        directions = [c - first for c in cols if self.model.is_gesture_cell(c)]
        self.custom_fw_panel.compass.set_changed(directions)
        self.custom_fw_panel.side_compass.set_changed(directions)

    def _paint_now(self) -> None:
        """Show the trackball's current layer in the picture, instead of the preview's."""
        base = self._preview.baseline
        layer, p = self.current_layer, base.profile
        self._show_layer_on_canvas(p.keymap, base.layer_action_names, base_layer(self.model, p.custom_config))
        overrides = dict(getattr(self.canvas, "_label_overrides", {}))
        overrides.update({QK_MACRO + i: f"M{i}\n{macro_title(i, m)}" for i, m in enumerate(p.macros or [])})
        self.canvas.set_label_overrides(overrides)
        if self.model.gesture_cells_col >= 0:
            self._show_layer_gestures(p.keymap, base.layer_action_names)
        if self.model.model_id == "aplus":
            cfg = p.custom_config
            self.canvas.set_wheel_turn_labels(*(
                describe_wheel_turn(cfg, layer, is_right_wheel=right, layer_names=base.layer_action_names)[0]
                for right in (False, True)), tuple(turn_inherited(cfg, layer, right) for right in (False, True)))

    def _preview_show_now(self, now: bool) -> None:
        st = self._preview
        if st is None or st.show_now == now:
            return
        st.show_now = now
        self.preview_bar.show_save_target(now)
        self.canvas.setEnabled(not now)  # the picture shows the trackball: nothing to edit there
        self.right_tabs.setEnabled(not now)
        self._refresh_canvas_and_summary()

    # ---- keeping it -------------------------------------------------------
    def _preview_save_profile(self) -> None:
        """Saves what is shown: the preview, or with "Now" the trackball as it is."""
        if not self._preview.show_now:
            self._flush_preview_edits()
        self._save_profile()

    def _live_state(self) -> Tuple[List[List[int]], Optional[dict]]:
        live = self._preview.live
        keymap = [list(r) for r in live.device.get_keymap()]
        custom = self._preview.snapshot.profile.custom_config is not None and live.client is not None
        return keymap, live.client.read_all().to_dict() if custom else None

    def _kde_changes(self) -> List[str]:
        st = self._preview
        if st is None or st.mapping is not None or st.profile.kde_mouse is None or not self.kde_mouse.available:
            return []
        return self.kde_mouse_settings.differences(st.profile.kde_mouse)

    def _kde_from_preview(self):
        """The file's KDE mouse settings, if they differ from this computer's and the user wants them."""
        return self._preview.profile.kde_mouse if self._kde_changes() and self.changes_page.chk_kde.isChecked() else None

    def _commit_text(self, new: TrackballSnapshot, ch: Changes) -> str:
        """What will be written (security review, finding 3: macros that type or press system
        shortcuts are named, because files can come from the internet)."""
        st = self._preview
        lines = []
        for layer in sorted(ch.layers):
            name = layer_short_name(layer, self.layer_names[layer])
            n, w = len(ch.buttons.get(layer, ())), len(ch.wheels.get(layer, ()))
            what = [f"{n} button(s) or gesture(s)"] if n else []
            what += [f"{w} wheel(s)"] if w else []
            lines.append(f"Layer {layer} ({name}): " + ", ".join(what))
        for layer, why in stuck_layers(new.profile.keymap, self.model, new.profile.custom_config).items():
            lines.append(f"⚠ Layer {layer} ({layer_short_name(layer, self.layer_names[layer])}) can be switched on, "
                         f"but not off again: {why}.")
        macros = new.profile.macros or []
        if ch.macros:
            filled = [i for i in ch.macros if i < len(macros) and macros[i].steps]
            lines.append(f"{len(ch.macros)} macro(s)" + (": " + ", ".join(
                macros[i].name or f"Macro {i}" for i in filled) if filled else "")
                + (f"; {len(ch.macros) - len(filled)} removed" if len(filled) < len(ch.macros) else ""))
            risky = [macros[i].name or f"Macro {i}" for i in filled if risky_steps(macros[i].steps)]
            if risky:
                lines.append(f"⚠ Typing text or system shortcuts: {', '.join(risky)}")
        old_hw, new_hw = (s.profile.custom_config and s.profile.custom_config.hardware for s in (st.baseline, new))
        if old_hw and new_hw and (old_hw.mirrored or old_hw.left_handed) != (new_hw.mirrored or new_hw.left_handed):
            lines.append(f"Set up for the {'left' if new_hw.mirrored or new_hw.left_handed else 'right'} hand")
        if ch.settings:
            lines.append("Settings (gestures, long flicks, drag actions, wheel keys, tap/hold slots, LEDs, DPI)")
        if ch.names:
            lines.append("Names")
        if self._kde_from_preview() is not None:
            lines.append("KDE mouse settings of this computer")
        if st.target and st.reach is None and not ways_to(new, st.target):
            lines.append(f"\nNothing leads to layer {st.target} yet (see \"Get there with\").")
        return "\n".join(lines)

    def commit_preview(self) -> bool:
        """Write what differs to the real trackball, after asking once."""
        st = self._preview
        if st is None or not st.live.connected:
            return False
        self._flush_preview_edits()
        new = self._snapshot()
        ch = compare(st.baseline, new)
        whole_kde = self._kde_from_preview()
        if not ch and whole_kde is None:
            self._report("The preview is the same as the trackball: nothing to write.", 5000)
            return False
        try:
            keymap, config = self._live_state()
        except Exception as exc:
            QMessageBox.warning(
                self, "Trackball Not Found",
                f"The trackball doesn't answer ({exc}).\nPlug it in and try again; the preview stays open. "
                "\"Save as Profile…\" keeps it for later.")
            return False
        moved = keymap != st.snapshot.profile.keymap or (
            config is not None and config != st.snapshot.profile.custom_config.to_dict())
        ans = QMessageBox.question(
            self, "Put on trackball",
            f"Write '{st.profile.name}' to your {self.model.name}?\n\n{self._commit_text(new, ch)}\n\n"
            + ("⚠ The trackball was changed since the preview was opened; those changes may be replaced.\n" if moved else "")
            + "Everything is backed up first; Undo brings it back.")
        if ans != QMessageBox.StandardButton.Yes:
            return False
        now = replace(st.snapshot.profile, keymap=keymap,
                      custom_config=None if config is None else CustomFwConfig.from_dict(config))
        try:  # before leaving the preview: without a backup it stays open, with everything changed in it
            backup = st.live.store.save_full_backup(now, f"pre_import_{st.path.stem}", self._serial)
        except OSError as exc:
            self._warn("Backup Not Saved", f"Nothing was written, because the backup couldn't be saved first: {exc}\n"
                                           "The preview stays open.")
            return False
        layer = self.current_layer
        self._leave_preview()
        ok = self._write_previewed(new, ch, whole_kde, st, backup)
        if ok and self._parts_failed:
            self._setup_seen = None  # half of it is there: not a setup to remember
        elif ok and st.conversion is not None and st.conversion.switched:
            self._learn_switch(st.conversion.original, new.profile, st.conversion.entries)
        elif ok and st.conversion is not None and st.conversion.leaving:
            self._remember_before_leaving(st.conversion.original)
        elif ok:
            self._setup_seen = ()  # saved here, not just read
        self.layer_combo.setCurrentIndex(layer)
        return ok

    def _keep_unwritten(self, new: TrackballSnapshot, st: PreviewState) -> bool:
        kept = self.store.save_full_backup(new.profile, f"not_written_{st.path.stem}")
        self._report(f"The preview couldn't be written. It is saved as {kept.name} in the backups folder.", 10000)
        return False

    def _write_previewed(self, new: TrackballSnapshot, ch: Changes, kde_mouse, st: PreviewState,
                         backup: Optional[Path] = None) -> bool:
        if not self.device.connected:  # unplugged in this very moment
            return self._keep_unwritten(new, st)
        if backup is not None:
            self._push_undo(self._snapshot())
        else:
            backup = self._backup_and_push_undo(f"pre_import_{st.path.stem}")
            if backup is None:
                return False
        if ch.buttons:
            # only the changed cells, so edits made elsewhere in the meantime stay
            keymap = [list(r) for r in self.keymap]
            for li, cols in ch.buttons.items():
                for c in cols:
                    keymap[li][c] = new.profile.keymap[li][c]
            if not self._write_full_keymap(keymap, record_undo=False, status_msg="Writing the preview…"):
                return self._keep_unwritten(new, st)
        left_out = self._write_profile_parts(replace(
            new.profile, kde_mouse=kde_mouse, macros=new.profile.macros if ch.macros else None,
            custom_config=new.profile.custom_config if ch.config else None))
        if ch.names:
            self._store_names(new)
        if st.profile.icons:
            ring_icons.fill_in(st.profile.icons, self.model.model_id, self._names_of, self.store.base_dir)
        self._refresh_canvas_and_summary()
        self._report(f"'{st.profile.name}' is on the trackball"
                     + (f"; not written: {', '.join(left_out)}" if left_out else "")
                     + f" (backup: {backup.name})", 8000)
        return True
