"""PyQt6 main window, KDE shortcut recorder, Quick KDE Layer 3 wizard, and system tray."""

from __future__ import annotations

import copy
import html
import json
import logging
import re
import time
from dataclasses import replace

from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple, Union

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QAction,
    QBrush,
    QColor,
    QCloseEvent,
    QIcon,
    QKeyEvent,
    QKeySequence,
    QPainter,
    QPen,
    QPixmap,
)
from PyQt6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDockWidget,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSlider,
    QSplitter,
    QStatusBar,
    QSystemTrayIcon,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .plain_text import QMessageBox
from .glyphs import CW, rotation_icon
from . import own_names, platform_support, ring_icons, trackball_names
from .name_dialog import ask_name
from .qt_util import submenu
from .convert_start import ConvertMixin
from .trackball_info_page import TrackballInfoMixin
from .tray_icons import TrayIconMixin
from .button_test import ButtonTestMixin
from .key_layout_choice import KeyLayoutMixin
from .system_offer import SystemOfferMixin
from .training_window import TrainingMixin
from .canvas import INHERITED, TrackballCanvas
from .custom_channel import (
    CAP_TAPHOLD,
    CustomChannelClient,
    LongFlicks,
    MoreSettings,
    WHEEL_MODE_CUSTOM_KEYS,
    WHEEL_MODE_INHERIT,
    WHEEL_MODE_LABELS,
    CustomFwConfig,
    describe_wheel_turn,
    turn_inherited,
    wheel_turn,
)
from .explain import HelpButton
from .explain_pictures import LayersPicture
from .help_window import LAYERS, open_help, report_text
from .custom_tabs import CustomFirmwarePanel, taphold_button_label, taphold_summary
from .app_icon import make_app_icon
from .devices import ALL_MODELS, DeviceModel, MODEL_APLUS, MODELS_BY_ID, buttons_only, custom_uf2_name, key_in_effect, layer_gesture_codes, names_in_effect, KC_TRNS
from .file_drop import FileDrop
from .github_dialog import GitHubFilesDialog, read_capped
from .github_files import GitHubError
from .keyboard_layouts import US as US_LAYOUT
from .keyboard_layouts import detect as detect_layout
from .keyboard_layouts import known as known_layout
from .keyboard_layouts import meant_keymap, show_signs
from .preset_preview import KIND_PRESETS, PreviewContext, detect_kind, detect_us_layout
from .hid_device import (
    DiscoveredDevice,
    HidDeviceError,
    MockPloopyDevice,
    PloopyDevice,
    list_connected_ploopy_devices,
)
from .kde_mouse import (
    KWinMouseBackend,
    KdeMouseError,
    KdeMouseSettings,
    MockKdeMouseBackend,
    scroll_factor_to_slider,
    slider_to_scroll_factor,
)
from .keycodes import (
    QK_TO,
    gesture_tap_problem,
    LAYER_DOWN,
    LAYER_UP,
    layer_of_key,
    QK_LALT,
    QK_LCTL,
    QK_LGUI,
    QK_LSFT,
    QK_MACRO,
    QK_MACRO_MAX,
    QK_MO,
    QK_TG,
    QK_TT,
    action_names,
    builtin_description,
    clean_action_name,
    describe_keycode,
    wheel_turn_problem,
    format_human_shortcut,
    format_keycode,
    parse_keycode,
    remap_layer_key,
    set_action_names,
    short_button_label,
    TRANSPARENT_LABEL,
)
from .log_pane import LogPane, get_logger, watch_changes
from .macro_editor import MacroEditor
from .macro_start import MacroStartMixin
from .macros import (
    describe_macro,
    ACTION_NAMES_FILE,
    ACTION_NAMES_KEY,
    MACRO_LAYOUTS_FILE,
    MacroNames,
    MacroSlot,
    load_action_names,
    decode_buffer,
    load_layer_action_names,
    macro_title,
    read_slots,
    risky_steps,
    save_layer_action_names,
    slot_layouts,
    write_slots,
)
from .layer_transfer import (
    file_layers, file_macros, file_taphold, keep_layers, layer_summary, make_layer_profile, plan_import, remap_wheel, swap_layers,
)
from .layer_views import LayerBar, LayerPickDialog, LayersOverview, layer_short_name
from .picker import KeyPickerWidget, fill_keys
from .qt_keys import shortcut_key
from . import file_dialogs
from . import profile_library
from .live_layer import result_text
from .profiles_tab import ProfilesTab
from .way_out import base_layer, gesture_button_on, stuck_layers, usable_gesture_cells, wheels_with_layer_keys
from .preview_mode import PreviewMixin, TrackballSnapshot
from .profiles import (
    Profile,
    ProfileStore,
    load_layout_json,
    prefixed_profile_name,
    profile_name_prefix,
    load_whole_layout_json,
    save_layout_json,
)
from .pages import BASIC, EXPERT, PagesMixin, StatusBadge
from .basic_ui import ModeToggle, WrappedLabel, basic_name
from .flash_window import FlashWindowMixin
from .flash_settings import KeptSettings, carry_gestures, gestures_lost, no_place_for, own_gesture_layers, put_back
from .fitting import PictureSplitter, TopBar, fits_screen
from .follow_layer import FollowLayerMixin
from .handedness import mirror_row
from .left_hand import LeftHandMixin
from .guide_on_quit import GuideOnQuitMixin
from .reconnect import REOPENED, ReconnectMixin
from .saving import TICK_MS, SavingMixin


class ShortcutRecorderButton(QPushButton):
    """Button that captures a keyboard shortcut and translates it into a QMK keycode."""

    shortcutCaptured = pyqtSignal(int)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__("Record Keyboard Shortcut…", parent)
        self._recording = False
        self.layout_key = lambda: "us"  # the keyboard layout set for the trackball
        self.setCheckable(True)
        self.clicked.connect(self._toggle_recording)

    def _toggle_recording(self, checked: bool) -> None:
        self._recording = checked
        if checked:
            self.setText("Press a key combination now (Esc alone cancels)…")
            self.grabKeyboard()
        else:
            self.releaseKeyboard()
            self.setText("Record Keyboard Shortcut…")

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if not self._recording:
            super().keyPressEvent(event)
            return

        key = event.key()
        # Ignore standalone modifier presses until a main key arrives
        if key in (
            Qt.Key.Key_Control,
            Qt.Key.Key_Shift,
            Qt.Key.Key_Alt,
            Qt.Key.Key_Meta,
            Qt.Key.Key_Super_L,
            Qt.Key.Key_Super_R,
            Qt.Key.Key_AltGr,
        ):
            event.accept()
            return

        mods = event.modifiers()
        if key == Qt.Key.Key_Escape and mods == Qt.KeyboardModifier.NoModifier:
            self.setChecked(False)
            self._toggle_recording(False)
            event.accept()
            return

        basic = shortcut_key(key, self.layout_key())
        if basic is None:
            sign = f"“{chr(key).lower()}”" if 0x20 < key < 0x10000 else "That key"
            self.setText(f"{sign} can't be recorded. Press another, or Esc")
            self.setToolTip("Kloopy goes by the layout chosen in Settings, “Keyboard layout for shortcuts”")
            event.accept()
            return

        qmk_mod = 0
        mac = platform_support.IS_MACOS  # Qt calls Cmd "Control" there, and Control "Meta"
        if mods & Qt.KeyboardModifier.ControlModifier:
            qmk_mod |= QK_LGUI if mac else QK_LCTL
        if mods & Qt.KeyboardModifier.ShiftModifier:
            qmk_mod |= QK_LSFT
        if mods & Qt.KeyboardModifier.AltModifier:
            qmk_mod |= QK_LALT
        if mods & Qt.KeyboardModifier.MetaModifier:
            qmk_mod |= QK_LCTL if mac else QK_LGUI

        code = qmk_mod | basic
        self.setChecked(False)
        self._toggle_recording(False)
        self.shortcutCaptured.emit(code)
        event.accept()


class KdeLayer3Dialog(QDialog):
    """Quick setup dialog to configure a KDE Plasma 6 layer for the active Ploopy model."""

    def __init__(self, model: DeviceModel = MODEL_APLUS, parent: Optional[QWidget] = None,
                 left: bool = False, base: int = 0) -> None:
        """left: mirrored for the left hand; base: the layer that gets the button to it."""
        super().__init__(parent)
        self.model = model
        self.preset, self.trigger_col = list(model.kde_layer_preset), model.kde_trigger_col
        if left:
            self.preset = mirror_row(model, self.preset)
            self.trigger_col = model.mirror_cols.index(self.trigger_col)
        layer_idx = model.kde_layer_index
        trig_btn = model.buttons[self.trigger_col]

        self.setWindowTitle(f"Quick Setup: KDE Plasma 6 Layer {layer_idx} ({model.short_name})")
        self.setMinimumWidth(460)

        layout = QVBoxLayout(self)

        intro = QLabel(
            f"Configure <b>#{trig_btn.col + 1} {trig_btn.name}</b> on Layer {base} to activate "
            f"<b>Layer {layer_idx}</b> with a ready-to-use <b>KDE Plasma 6</b> button map for "
            f"<b>{model.name}</b>.\n"
            "Your current button map will be backed up automatically first."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        mode_box = QGroupBox(f"#{trig_btn.col + 1} {trig_btn.name} activation mode (Layer {base})")
        mode_layout = QVBoxLayout(mode_box)
        self.rb_toggle = QRadioButton(
            f"Toggle Layer {layer_idx} — TG({layer_idx})  (tap once to enter, tap again to exit)"
        )
        self.rb_hold = QRadioButton(
            f"Hold Layer {layer_idx} — MO({layer_idx})  (active while holding button)"
        )
        self.rb_taptoggle = QRadioButton(
            f"Tap-Toggle — TT({layer_idx})  (hold momentary, or multi-tap to lock)"
        )
        self.rb_toggle.setChecked(True)
        mode_layout.addWidget(self.rb_toggle)
        mode_layout.addWidget(self.rb_hold)
        mode_layout.addWidget(self.rb_taptoggle)
        layout.addWidget(mode_box)

        preview_box = QGroupBox(f"Layer {layer_idx} button map to apply")
        preview_layout = QFormLayout(preview_box)
        for btn, kc in zip(model.buttons, self.preset):
            lbl = describe_keycode(kc)
            if btn.col == self.trigger_col:
                lbl = f"Transparent (stays Layer {layer_idx} toggle/hold)"
            preview_layout.addRow(
                f"#{btn.col + 1} {btn.name}:", QLabel(f"{lbl}  [{format_keycode(kc)}]")
            )
        layout.addWidget(preview_box)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(
            f"Backup && Apply to {model.short_name}"
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def selected_trigger_keycode(self) -> int:
        layer_idx = self.model.kde_layer_index
        if self.rb_hold.isChecked():
            return QK_MO | layer_idx
        if self.rb_taptoggle.isChecked():
            return QK_TT | layer_idx
        return QK_TG | layer_idx

    selected_button5_keycode = selected_trigger_keycode


def device_labels(discovered: List[DiscoveredDevice]) -> List[str]:
    """Dropdown labels; for the screen only, as they can hold a part of the serial number.

    The user's own name comes first. Two of a model without one are told apart by the end of their serial
    number and their USB port, or if that isn't
    enough by a number. A single one: Linux shows the short /dev/hidrawN node; Windows and macOS paths are
    long and unreadable, so there it is only the model name."""
    models = [d.model.model_id for d in discovered]
    names = []
    for d in discovered:
        alone = models.count(d.model.model_id) == 1
        if trackball_names.get(d.serial) or (not alone and (d.serial or d.usb_port)):
            names.append(trackball_names.title(d, alone))
        else:
            names.append(d.model.short_name + (f" ({d.path})" if alone and platform_support.IS_LINUX else ""))
    return [n if names.count(n) == 1 else f"{n} #{names[:i + 1].count(n)}" for i, n in enumerate(names)]


class MainWindow(TrainingMixin, SystemOfferMixin, KeyLayoutMixin, TrackballInfoMixin, TrayIconMixin, ConvertMixin, MacroStartMixin, ButtonTestMixin, PreviewMixin, SavingMixin, PagesMixin, GuideOnQuitMixin, FollowLayerMixin, LeftHandMixin,
                 ReconnectMixin, FlashWindowMixin, QMainWindow):
    """Main KDE/PyQt6 window for configuring Ploopy Trackballs (A+ and Adept)."""

    _own_name = ""  # the user's name for the trackball in the window

    def __init__(
        self,
        device: Optional[Union[PloopyDevice, MockPloopyDevice]] = None,
        store: Optional[ProfileStore] = None,
        kde_mouse_backend: Optional[Union[KWinMouseBackend, MockKdeMouseBackend]] = None,
    ) -> None:
        super().__init__()
        self.setWindowTitle("Ploopy Trackball Configurator")
        self.setWindowIcon(make_app_icon())
        self.resize(fits_screen(self, 1244, 680))

        self.store = store or ProfileStore()
        file_dialogs.use_store(self.store)
        self._explicit_device = device is not None
        self.device: Union[PloopyDevice, MockPloopyDevice] = device or PloopyDevice()
        self.model: DeviceModel = self.device.model
        # KWin's per-device settings exist only on KDE Plasma; elsewhere the tab would be dead
        self._kde_mouse_supported = kde_mouse_backend is not None or platform_support.desktop() == "kde"
        self.kde_mouse: Union[KWinMouseBackend, MockKdeMouseBackend] = (
            kde_mouse_backend
            if kde_mouse_backend is not None
            else (
                MockKdeMouseBackend(model=self.model)
                if isinstance(self.device, MockPloopyDevice)
                else KWinMouseBackend()
            )
        )
        self.kde_mouse_settings: KdeMouseSettings = KdeMouseSettings()
        self._syncing_kde_ui: bool = False
        self._syncing_device_combo: bool = False
        self._syncing_shortcut_fields: bool = False
        self._syncing_wheel_ctx: bool = False
        self._no_trackball = False  # nothing plugged in, or it can't be opened (NoTrackballPage)
        self._offline_chosen = False  # the user wants to see a model without a trackball
        self.keymap: List[List[int]] = self.model.factory_keymap_list()
        self.layer_names: List[str] = list(self.model.layer_names)
        self.current_layer: int = 0
        self.selected_col: int = min(self.model.kde_trigger_col, self.model.cols - 1)
        self._copied_action: Optional[int] = None  # button menu: Copy action / Paste
        self._copied_turning: Optional[Tuple[int, int, int]] = None  # mode, cw, ccw
        self._import_into: Optional[int] = None  # "Load a layer into this one…"
        # a button map, a snapshot (imports), or a function that takes one change back
        self._undo_stack: List[Union[List[List[int]], TrackballSnapshot, Callable[[], object]]] = []
        self._saved_keymap = [list(r) for r in self.keymap]  # what the trackball has (saving.py)
        self._lost_keymap: Optional[List[List[int]]] = None  # what it had when it was last there, while it is gone
        self._load_saving_mode()
        self._load_ui_mode()
        self._init_guide_on_quit()
        self._close_to_tray: bool = self.profile_store.load_ui_state().get("close_to_tray") is True
        self._has_custom_fw: bool = False
        self._macro_count: int = 0
        self.tray_icon: Optional[QSystemTrayIcon] = None

        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(50)
        self._poll_timer.timeout.connect(self._poll_matrix)

        self._build_ui()
        self._file_drop = FileDrop(self)
        self._build_tray()
        self.refresh_device_list(connect_initial=True)

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        self._build_menubar()

        root = QWidget(self)
        self.setCentralWidget(root)
        main_layout = QVBoxLayout(root)
        main_layout.setContentsMargins(10, 10, 10, 6)
        main_layout.setSpacing(8)

        # Top toolbar row
        bar = self.top_bar = TopBar()
        top_bar = bar.row
        self.lbl_trackball = QLabel("Trackball:")
        top_bar.addWidget(self.lbl_trackball)
        self.lbl_device = QLabel()  # basic mode with one trackball: its name is enough
        self.lbl_device.setStyleSheet("font-weight: bold;")
        top_bar.addWidget(self.lbl_device)
        self.device_combo = QComboBox()
        self.device_combo.setMinimumWidth(200)
        self.device_combo.currentIndexChanged.connect(self._on_device_combo_changed)
        top_bar.addWidget(self.device_combo)
        self.lbl_device.setTextFormat(Qt.TextFormat.PlainText)  # it can hold the user's name for it
        self.btn_name = QToolButton()
        self.btn_name.setText("✎")
        self.btn_name.setAutoRaise(True)
        self.btn_name.setToolTip("Name this trackball…")
        self.btn_name.setAccessibleName("Name this trackball")
        self.btn_name.clicked.connect(self._name_trackball)
        top_bar.addWidget(self.btn_name)

        self.status_badge = StatusBadge("Connecting…")
        self.status_badge.setStyleSheet("padding: 4px 6px;")
        top_bar.addWidget(self.status_badge)
        top_bar.addStretch(1)

        self.btn_undo = QPushButton("↶ Undo")
        self.btn_undo.setEnabled(False)
        self.btn_undo.clicked.connect(self._undo)
        top_bar.addWidget(self.btn_undo)

        self.btn_import = QPushButton("Import…")
        self.btn_import.setToolTip(
            "Presets or a layout from a file or GitHub, previewed before anything changes (Ctrl+O)"
        )
        self.btn_import.clicked.connect(self._open_import_dialog)
        top_bar.addWidget(self.btn_import)

        self.btn_export = QPushButton("Export…")
        self.btn_export.setToolTip("Save the current layout as a Kloopy or VIA .layout.json file (Ctrl+S)")
        self.btn_export.clicked.connect(self._save_layout_json)
        bar.add_extra(self.btn_export)

        self.btn_live_test = QPushButton("Button test")
        self.btn_live_test.setToolTip("A small window that lights up the buttons you press and says what they do")
        self.btn_live_test.clicked.connect(self._open_button_test)
        bar.add_extra(self.btn_live_test)

        self.btn_kde_setup = QPushButton("Quick Setup: KDE Layer…")
        self.btn_kde_setup.clicked.connect(self._run_kde_layer3_wizard)
        bar.add_extra(self.btn_kde_setup)
        # the wizard fills a layer with KDE Plasma shortcuts: meaningless on other desktops
        self._kde_desktop = platform_support.desktop() == "kde"

        self.btn_reconnect = QPushButton("Find trackballs")
        self.btn_reconnect.setToolTip("Look for connected trackballs, and read the settings of the selected one "
                                      "again. Asks first if you have unsaved changes.")
        self.btn_reconnect.clicked.connect(self._rescan)
        bar.add_extra(self.btn_reconnect)
        bar.add_extras_here()

        self.btn_settings = QPushButton("Settings…")
        self.btn_settings.setToolTip("How changes are saved, the system tray and the gesture guide")
        self.btn_settings.clicked.connect(self._open_settings)
        top_bar.addWidget(self.btn_settings)
        self.mode_switch = ModeToggle(self.set_expert)
        self.mode_switch.setChecked(self.ui_mode == EXPERT)
        top_bar.addWidget(self.mode_switch)

        main_layout.addWidget(bar)
        main_layout.addWidget(self._build_training_hint())
        main_layout.addWidget(self._build_system_offer())
        main_layout.addWidget(self._build_locked_bar())
        main_layout.addWidget(self._build_pending_bar())
        main_layout.addWidget(self._build_preview_bar())

        # Layer selector bar
        self.layer_row = QWidget()
        layer_row = QHBoxLayout(self.layer_row)
        layer_row.setContentsMargins(0, 0, 0, 0)
        self.lbl_layer_row = QLabel("Layer:")
        layer_row.addWidget(self.lbl_layer_row)
        self.layer_combo = QComboBox()  # kept in step with the tabs; hidden
        for name in self.layer_names:
            self.layer_combo.addItem(name)
        self.layer_combo.currentIndexChanged.connect(self._on_layer_changed)
        self.layer_combo.setVisible(False)
        layer_row.addWidget(self.layer_combo)
        self.layer_bar = LayerBar()
        self.layer_bar.currentChanged.connect(lambda i: i >= 0 and self.layer_combo.setCurrentIndex(i))
        self.layer_combo.currentIndexChanged.connect(
            lambda i: (self.layer_bar.blockSignals(True), self.layer_bar.setCurrentIndex(i),
                       self.layer_bar.blockSignals(False))
        )
        self.layer_bar.renameRequested.connect(self._rename_layer)
        self.layer_bar.copyRequested.connect(self._copy_layer)
        self.layer_bar.clearRequested.connect(self._clear_layer)
        self.layer_bar.moveRequested.connect(self._move_layer)
        self.layer_bar.saveRequested.connect(self._save_layer)
        self.layer_bar.exportRequested.connect(self._export_layer)
        self.layer_bar.convertRequested.connect(self.convert_from_trackball)
        self.layer_bar.loadRequested.connect(self._load_layer)
        self.layer_bar.restoreRequested.connect(self._restore_layer)
        self.layer_bar.activateRequested.connect(self._activate_layer)
        layer_row.addWidget(self.layer_bar)
        self.btn_add_layer = QPushButton("+ Layer")
        self.btn_add_layer.setToolTip("Start using an empty layer")
        self.btn_add_layer.clicked.connect(self._add_layer)
        layer_row.addWidget(self.btn_add_layer)
        layer_row.addWidget(HelpButton(LAYERS, "Layers", LayersPicture))
        layer_row.addStretch(1)
        layer_row.addWidget(self._build_follow_layer())
        self.btn_overview = QToolButton()
        self.btn_overview.setText("▦ All layers")
        self.btn_overview.setCheckable(True)
        self.btn_overview.setToolTip("Show every button on every layer in one table")
        layer_row.addWidget(self.btn_overview)
        # the page list on the left, everything about the page to its right
        self.pages_body = QWidget()
        body = QHBoxLayout(self.pages_body)
        body.setContentsMargins(0, 0, 0, 0)
        body.addWidget(self._build_nav())
        page_col = QVBoxLayout()
        page_col.addWidget(self.layer_row)

        # "you can get stuck on this layer", with the cure
        self.stuck_row = QWidget()
        stuck_layout = QHBoxLayout(self.stuck_row)
        stuck_layout.setContentsMargins(0, 0, 0, 0)
        self.lbl_stuck = QLabel()
        self.lbl_stuck.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_stuck.setWordWrap(True)
        self.lbl_stuck.setTextFormat(Qt.TextFormat.PlainText)
        stuck_layout.addWidget(self.lbl_stuck, stretch=1)
        self.btn_way_back = QPushButton()
        self.btn_way_back.clicked.connect(self._on_way_back)
        stuck_layout.addWidget(self.btn_way_back)
        self.stuck_row.setVisible(False)
        page_col.addWidget(self.stuck_row)

        # Main 2-pane splitter
        splitter = self.splitter = PictureSplitter()
        page_col.addWidget(self._build_experimental_note())
        page_col.addWidget(self._build_expert_note())
        page_col.addWidget(splitter, stretch=1)
        body.addLayout(page_col, stretch=1)
        main_layout.addWidget(self.pages_body, stretch=1)
        main_layout.addWidget(self._build_no_trackball(), stretch=1)

        # Left pane: Visual Trackball Canvas + selected button summary
        left_panel = self.left_panel = QWidget()
        left_layout = QVBoxLayout(left_panel)
        left_layout.setContentsMargins(0, 0, 0, 0)

        self.canvas = TrackballCanvas(model=buttons_only(self.model))
        self.canvas.buttonSelected.connect(self._on_button_selected)
        self.canvas.menuRequested.connect(self._popup_button_menu)
        left_layout.addWidget(self.canvas, stretch=1)

        self.selection_summary = WrappedLabel()
        self.selection_summary.setStyleSheet("padding: 6px;")
        left_layout.addWidget(self.selection_summary)

        # What turning a wheel does, shown while #7 or #8 of an A+ is selected. It stands above the
        # actions (pages.py), so that the picture keeps its size.
        self.wheel_context_box = self._build_wheel_context_box()

        splitter.addWidget(left_panel)

        # Right pane: Keycode Picker + Shortcut Recorder + Profiles
        self.right_tabs = QTabWidget()
        splitter.addWidget(self.right_tabs)

        # Assign pane: every action in one searchable category tree
        self.action_names_store = MacroNames(self.store.base_dir, ACTION_NAMES_FILE)
        set_action_names(load_action_names(self.store.base_dir))
        self.layer_action_names: Dict[int, Dict[int, str]] = {}  # this model's names per layer
        self.picker = KeyPickerWidget(recent_path=self.store.base_dir / "recent_keycodes.json", naming=True)
        self.picker.keycodeChosen.connect(self._apply_keycode_to_selected)
        self.picker.nameChanged.connect(self._set_action_name)
        self.picker.iconStored.connect(self._icon_stored)
        # not in a preview: its settings folder is thrown away with it
        self.picker.icon_owner = lambda: None if self._preview is not None else (
            self.store.base_dir, self.model.model_id, self._names_of)
        self.picker.macro_name = lambda i: self.macro_editor.names().get(i, "")
        self.picker.macroRequested.connect(self.new_macro)
        self.picker.macroTextRequested.connect(self.new_sign_macro)
        self.picker.layoutRequested.connect(lambda: self._open_settings("key_layout"))
        self.picker.macroEditRequested.connect(lambda: self.edit_macro())
        self.picker.macroTryRequested.connect(lambda: self.try_macro())

        # Custom Shortcut / Raw QMK tab
        custom_tab = QWidget()
        cv = QVBoxLayout(custom_tab)

        # Visual Shortcut Builder (works even for KDE global shortcuts like Meta+Alt+C!)
        mac = platform_support.IS_MACOS
        builder_group = QGroupBox("Shortcut Builder (works for the system's own shortcuts)" if mac
                                  else "Shortcut Builder (works for KDE global shortcuts)")
        bv = QVBoxLayout(builder_group)
        bv_hint = QLabel(
            "Build combos macOS takes for itself (e.g. Cmd+Tab, Ctrl+Left) without triggering them:" if mac else
            "Build combos intercepted by KDE (e.g. Meta+Alt+C, Meta+W, Ctrl+Meta+Left) "
            "without triggering them:"
        )
        bv_hint.setWordWrap(True)
        bv.addWidget(bv_hint)

        mod_row = QHBoxLayout()
        self.chk_mod_ctrl = QCheckBox("Ctrl")
        self.chk_mod_shift = QCheckBox("Shift")
        self.chk_mod_alt = QCheckBox("Option" if mac else "Alt")
        self.chk_mod_meta = QCheckBox("Cmd" if mac else "Meta (Super)")
        for chk in (
            self.chk_mod_ctrl,
            self.chk_mod_shift,
            self.chk_mod_alt,
            self.chk_mod_meta,
        ):
            chk.toggled.connect(self._update_builder_preview)
            mod_row.addWidget(chk)
        bv.addLayout(mod_row)

        key_row = QHBoxLayout()
        key_row.addWidget(QLabel("Key:"))
        self.builder_key_combo = QComboBox()
        fill_keys(self.builder_key_combo)
        self.builder_key_combo.currentIndexChanged.connect(self._update_builder_preview)
        key_row.addWidget(self.builder_key_combo, stretch=1)
        btn_apply_builder = QPushButton("Set")
        btn_apply_builder.clicked.connect(self._apply_builder_shortcut)
        key_row.addWidget(btn_apply_builder)
        bv.addLayout(key_row)

        self.builder_preview = QLabel("")
        bv.addWidget(self.builder_preview)
        cv.addWidget(builder_group)

        human_group = QGroupBox("Type Human Shortcut")
        human_layout = QVBoxLayout(human_group)
        human_hint = QLabel("Examples: Cmd+Option+C, cmd-option-c, ctrl+cmd+left, option+space" if mac else
                            "Examples: Meta+Alt+C, meta-alt-c, ctrl+meta+left, alt+space")
        human_hint.setWordWrap(True)
        human_layout.addWidget(human_hint)
        human_row = QHBoxLayout()
        self.human_input = QLineEdit()
        self.human_input.setPlaceholderText("e.g. Cmd+Option+C or ctrl+cmd+left…" if mac else
                                           "e.g. Meta+Alt+C or ctrl+meta+left…")
        self.human_input.returnPressed.connect(self._apply_human_input)
        self.human_input.textEdited.connect(self._on_human_text_edited)
        btn_apply_human = QPushButton("Set")
        btn_apply_human.clicked.connect(self._apply_human_input)
        human_row.addWidget(self.human_input, stretch=1)
        human_row.addWidget(btn_apply_human)
        human_layout.addLayout(human_row)
        cv.addWidget(human_group)

        self.shortcut_extras = [human_group]
        raw_group = self.raw_group = QGroupBox("Raw QMK Keycode / Hex (copy && paste)")
        raw_layout = QVBoxLayout(raw_group)
        raw_hint = QLabel(
            "Canonical QMK expression or hex: LAG(KC_C), LCG(KC_LEFT), TG(3), MO(3), MS_BTN1, 0x0C06"
        )
        raw_hint.setWordWrap(True)
        raw_layout.addWidget(raw_hint)
        raw_row = QHBoxLayout()
        self.raw_input = QLineEdit()
        self.raw_input.setPlaceholderText("e.g. LAG(KC_C) or TG(3) or 0x0C06…")
        self.raw_input.returnPressed.connect(self._apply_raw_input)
        self.raw_input.textEdited.connect(self._on_raw_text_edited)
        btn_copy_raw = QPushButton("Copy")
        btn_copy_raw.setToolTip("Copy Raw QMK keycode to clipboard")
        btn_copy_raw.clicked.connect(lambda: QApplication.clipboard().setText(self.raw_input.text()))
        btn_apply_raw = QPushButton("Set")
        btn_apply_raw.clicked.connect(self._apply_raw_input)
        raw_row.addWidget(self.raw_input, stretch=1)
        raw_row.addWidget(btn_copy_raw)
        raw_row.addWidget(btn_apply_raw)
        raw_layout.addLayout(raw_row)
        self.raw_preview = QLabel("")
        self.raw_preview.setTextFormat(Qt.TextFormat.PlainText)
        self.raw_input.textChanged.connect(self._update_raw_preview)
        raw_layout.addWidget(self.raw_preview)
        cv.addWidget(raw_group)

        rec_group = QGroupBox("Keyboard Recorder (non-global shortcuts)")
        rv = QVBoxLayout(rec_group)
        self.recorder_btn = ShortcutRecorderButton()
        self.recorder_btn.layout_key = lambda: getattr(self.device, "key_layout", "us")
        self.recorder_btn.shortcutCaptured.connect(self._apply_keycode_to_selected)
        rv.addWidget(self.recorder_btn)
        cv.addWidget(rec_group)

        cv.addStretch(1)
        shortcut_scroll = QScrollArea()
        shortcut_scroll.setWidgetResizable(True)
        shortcut_scroll.setFrameShape(QFrame.Shape.NoFrame)
        shortcut_scroll.setWidget(custom_tab)
        self.picker.add_page("Shortcut…", shortcut_scroll)
        self._update_builder_preview()

        # Macros tab
        self.macro_names_store = MacroNames(self.store.base_dir)
        self.layer_names_store = MacroNames(self.store.base_dir, "layer_names.json")
        self.macro_editor = MacroEditor()
        self.macro_editor.assignRequested.connect(lambda i: self._apply_keycode_to_selected(0x7700 + i))
        self.macro_editor.uses = self._uses_of_macro
        self.macro_editor.default_layout = known_layout(
            self.profile_store.load_ui_state().get("macro_layout") or detect_layout())
        self.macro_editor.layoutChosen.connect(lambda key: self.profile_store.update_ui_state(macro_layout=key))
        self.macro_editor.macrosSaved.connect(self._on_macros_saved)
        self.macro_editor.macrosReplaced.connect(self._on_macros_replaced)
        self.macro_editor.statusMessage.connect(lambda m: self._report(m, 5000))
        self.macro_editor.githubRequested.connect(self._open_import_dialog)

        # Profiles tab
        self.profiles_tab = ProfilesTab(lambda: self.profile_store, lambda: self.model)
        self.profiles_tab.saveRequested.connect(self._save_profile)
        self.profiles_tab.replaceRequested.connect(self._replace_profile)
        self.profiles_tab.copyRequested.connect(self._open_copy_dialog)
        self.profiles_tab.previewRequested.connect(lambda p: self._load_and_apply_profile(p, preview=True))
        self.profiles_tab.exportRequested.connect(self._export_saved_profile)
        self.profiles_tab.convertRequested.connect(self.convert_saved_profile)
        self.profiles_tab.filesChanged.connect(self._rebuild_tray_menu)
        self.profiles_tab.statusMessage.connect(lambda m: self._report(m, 5000))
        btn_factory = QPushButton("Reset button map…")
        btn_factory.clicked.connect(self._restore_factory_defaults)
        self.profiles_tab.buttons.addStretch(1)
        self.profiles_tab.buttons.addWidget(btn_factory)

        # KDE Mouse (KWin Wayland per-device libinput settings) tab
        kde_mouse_tab = self._build_kde_mouse_tab()

        # KDE custom firmware (Channel 0x50) tab — A+, Nano 2 and Adept
        self.custom_fw_panel = CustomFirmwarePanel()
        self.custom_fw_panel.ledColorsChanged.connect(self.canvas.set_custom_ring_colors)
        self.canvas.ballClicked.connect(self._on_ball_clicked)
        self.canvas.keycodeDropped.connect(self._on_keycode_dropped)
        self.canvas.buttonsSwapped.connect(self._on_buttons_swapped)
        self.canvas.movable = True
        self.custom_fw_panel.flatProfileRequested.connect(self._set_flat_profile)
        self.custom_fw_panel.chk_accel_en.toggled.connect(lambda _on: self._update_accel_hints())
        self._init_left_hand()
        self.custom_fw_panel.settingsReset.connect(self._on_settings_reset)
        self.custom_fw_panel.rereadWanted.connect(self.reconnect_device)
        self.custom_fw_panel.tapHoldDone.connect(self._save_taphold)
        self._settings_timer = QTimer(self)
        self._settings_timer.setInterval(TICK_MS)
        self._settings_timer.timeout.connect(self._settings_tick)
        self._settings_timer.start()
        self.canvas.set_tooltip_provider(self._button_tooltip)
        self.custom_fw_panel.configEdited.connect(self._refresh_canvas_and_summary)
        self.custom_fw_panel.tapHoldEdited.connect(self._on_taphold_edited)
        self.custom_fw_panel.pick_keycode = self._pick_keycode_dialog
        self.custom_fw_panel.before_reset = lambda: self._confirm_unsaved("resetting the settings")
        self.custom_fw_panel.assignTabRequested.connect(lambda: self.show_page("buttons"))
        self.custom_fw_panel.statusMessage.connect(lambda m: self._report(m, 5000))
        self.custom_fw_panel.shows_preview = lambda: self._preview is not None
        self.custom_fw_panel.bootloaderRequested.connect(self._enter_bootloader_dialog)
        self.custom_fw_panel.gestureSelected.connect(self._on_gesture_selected)
        self.custom_fw_panel.gestureMenuRequested.connect(self._popup_gesture_menu)
        self.custom_fw_panel.gestureCellAssigned.connect(self._assign_gesture_cell)
        self.custom_fw_panel.gestureCellsSwapped.connect(
            lambda a, b: self._on_buttons_swapped(self.model.gesture_cells_col + a, self.model.gesture_cells_col + b))
        self.custom_fw_panel.importPresetsRequested.connect(self._open_import_dialog)
        self.custom_fw_panel.trainingRequested.connect(self._open_training)
        self.custom_fw_panel.buildFlashRequested.connect(lambda: self._open_build_flash_dialog(source="build"))
        self._build_pages(kde_mouse_tab)
        self._build_side_wheel(self.left_panel.layout())

        self.setStatusBar(QStatusBar(self))

        # Log pane: bottom dock, hidden until opened from View → Log or the status bar
        self.log_pane = LogPane()
        self.log_pane.attach()
        self.log_pane.watchToggled.connect(self._set_watch)
        self.log_dock = QDockWidget("Log", self)
        self.log_dock.setObjectName("LogDock")
        self.log_dock.setWidget(self.log_pane)
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.log_dock)
        self.resizeDocks([self.log_dock], [180], Qt.Orientation.Vertical)
        self.log_dock.hide()
        self.btn_log = QToolButton()
        self.btn_log.setText("Log")
        self.btn_log.setCheckable(True)
        self.btn_log.setAutoRaise(True)
        self.btn_log.toggled.connect(self.log_dock.setVisible)
        self.log_dock.visibilityChanged.connect(self.btn_log.setChecked)
        self.statusBar().addPermanentWidget(self.btn_log)
        self.view_menu.addAction(self.log_dock.toggleViewAction())
        self.overview = LayersOverview()
        self.overview.cellChosen.connect(self._on_overview_cell)
        self.overview.menuRequested.connect(self._on_overview_menu)
        self.overview.extraChosen.connect(self._on_overview_wheel)
        self.overview_dock = QDockWidget("All layers", self)
        self.overview_dock.setObjectName("OverviewDock")
        self.overview_dock.setWidget(self.overview)
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self.overview_dock)
        self.resizeDocks([self.overview_dock], [340], Qt.Orientation.Vertical)
        self.overview_dock.hide()
        self.btn_overview.toggled.connect(self.overview_dock.setVisible)
        self.overview_dock.visibilityChanged.connect(self.btn_overview.setChecked)
        self.overview_dock.visibilityChanged.connect(lambda on: on and self._refresh_overview())
        act = self.overview_dock.toggleViewAction()
        act.setText("All Layers Overview")
        self.view_menu.addAction(act)
        self._watch_timer = QTimer(self)
        self._watch_timer.setInterval(200)
        self._watch_timer.timeout.connect(self._watch_tick)
        self._watch_last = None

        self._refresh_profile_list()

    def _build_wheel_context_box(self) -> QGroupBox:
        box = QGroupBox("Scroll Wheel Turning Settings")
        v = QVBoxLayout(box)
        v.setContentsMargins(8, 6, 8, 6)
        v.setSpacing(4)

        self.lbl_wheel_ctx_info = WrappedLabel()
        v.addWidget(self.lbl_wheel_ctx_info)

        # Custom FW inline editor row
        self.wheel_ctx_custom_widget = QWidget()
        cf = QVBoxLayout(self.wheel_ctx_custom_widget)
        cf.setContentsMargins(0, 0, 0, 0)
        cf.setSpacing(4)

        # What a click in the Assign pane changes: the press, or one turn direction
        tr = QHBoxLayout()
        tr.addWidget(QLabel("Assign to:"))
        self.wheel_target_group = QButtonGroup(box)
        self.wheel_target_buttons = {}
        for key, title, tip in (
            ("press", "Press", "Actions from the list go to pressing the wheel"),
            ("cw", "Turn", "Actions from the list go to turning clockwise"),
            ("ccw", "Turn", "Actions from the list go to turning counter-clockwise"),
        ):
            b = QPushButton(title)
            if key != "press":
                b.setIcon(rotation_icon(key == "cw"))
            b.setCheckable(True)
            b.setToolTip(tip)
            self.wheel_target_group.addButton(b)
            self.wheel_target_buttons[key] = b
            tr.addWidget(b)
        tr.addWidget(CustomFirmwarePanel.wheel_turning_help())
        self.wheel_target_buttons["press"].setChecked(True)
        self.wheel_target_group.buttonToggled.connect(lambda *_: self._on_wheel_target_changed())
        tr.addStretch(1)
        cf.addLayout(tr)

        # One click sets both directions
        self.wheel_preset_box = QWidget()
        self.wheel_preset_grid = QGridLayout(self.wheel_preset_box)
        self.wheel_preset_grid.setContentsMargins(0, 0, 0, 0)
        self.wheel_preset_grid.setSpacing(3)
        cf.addWidget(self.wheel_preset_box)
        self._wheel_preset_buttons = {}

        self.btn_wheel_advanced = QToolButton()
        self.btn_wheel_advanced.setText("Advanced ▸")
        self.btn_wheel_advanced.setCheckable(True)
        self.btn_wheel_advanced.setAutoRaise(True)
        cf.addWidget(self.btn_wheel_advanced)
        self.wheel_ctx_advanced = QWidget()
        self.wheel_ctx_advanced.setVisible(False)
        self.btn_wheel_advanced.toggled.connect(self._toggle_wheel_advanced)
        adv = QVBoxLayout(self.wheel_ctx_advanced)
        adv.setContentsMargins(0, 0, 0, 0)
        cf.addWidget(self.wheel_ctx_advanced)

        row1 = QHBoxLayout()
        row1.addWidget(QLabel("Turn Mode:"))
        self.cmb_ctx_wheel_mode = QComboBox()
        for code, lbl in WHEEL_MODE_LABELS:
            self.cmb_ctx_wheel_mode.addItem(lbl, code)
        self.cmb_ctx_wheel_mode.currentIndexChanged.connect(self._on_ctx_wheel_edited)
        row1.addWidget(self.cmb_ctx_wheel_mode, stretch=1)

        self.chk_ctx_wheel_invert = QCheckBox("Invert")
        self.chk_ctx_wheel_invert.toggled.connect(self._on_ctx_wheel_edited)
        row1.addWidget(self.chk_ctx_wheel_invert)
        adv.addLayout(row1)

        self.wheel_ctx_keys_row = QWidget()
        kr = QHBoxLayout(self.wheel_ctx_keys_row)
        kr.setContentsMargins(0, 0, 0, 0)
        kr.addWidget(QLabel("CW:"))
        self.edt_ctx_wheel_cw = QLineEdit()
        self.edt_ctx_wheel_cw.setPlaceholderText("e.g. ctrl+meta+right")
        self.edt_ctx_wheel_cw.editingFinished.connect(self._on_ctx_wheel_edited)
        kr.addWidget(self.edt_ctx_wheel_cw, stretch=1)
        kr.addWidget(QLabel("CCW:"))
        self.edt_ctx_wheel_ccw = QLineEdit()
        self.edt_ctx_wheel_ccw.setPlaceholderText("e.g. ctrl+meta+left")
        self.edt_ctx_wheel_ccw.editingFinished.connect(self._on_ctx_wheel_edited)
        kr.addWidget(self.edt_ctx_wheel_ccw, stretch=1)
        adv.addWidget(self.wheel_ctx_keys_row)

        act_row = QHBoxLayout()
        btn_ctx_more = QPushButton("Speed && All Wheel Settings…")
        btn_ctx_more.clicked.connect(self._jump_to_wheel_settings_tab)
        act_row.addWidget(btn_ctx_more)
        act_row.addStretch(1)
        adv.addLayout(act_row)
        v.addWidget(self.wheel_ctx_custom_widget)

        # Stock FW quick KDE scroll row
        self.wheel_ctx_stock_widget = QWidget()
        sr = QHBoxLayout(self.wheel_ctx_stock_widget)
        sr.setContentsMargins(0, 0, 0, 0)
        btn_jump_kde_mouse = QPushButton("KDE Scroll Speed && Direction…")
        btn_jump_kde_mouse.clicked.connect(
            lambda: self.show_page("pointer", self.computer_section)
        )
        btn_jump_custom_fw = QPushButton("Wheel settings…")
        btn_jump_custom_fw.clicked.connect(self._jump_to_wheel_settings_tab)
        sr.addWidget(btn_jump_kde_mouse)
        btn_jump_kde_mouse.setVisible(self._kde_mouse_supported)
        sr.addWidget(btn_jump_custom_fw)
        sr.addStretch(1)
        v.addWidget(self.wheel_ctx_stock_widget)

        box.setVisible(False)
        return box

    def _jump_to_wheel_settings_tab(self) -> None:
        if self.model.model_id == "aplus":
            self.show_page("pointer", self.custom_fw_panel.sections["wheels"])
            self.custom_fw_panel.sync_selected_layer(self.current_layer)

    def _on_ctx_wheel_edited(self) -> None:
        if self._syncing_wheel_ctx or not self._has_custom_fw or self.selected_col not in (6, 7):
            return
        is_right = self.selected_col == 7
        mode = int(self.cmb_ctx_wheel_mode.currentData() or 0)
        self.wheel_ctx_keys_row.setVisible(mode == WHEEL_MODE_CUSTOM_KEYS)

        cfg = self.custom_fw_panel.collect_config_from_ui()
        wl = cfg.wheels.layers[self.current_layer]
        if is_right:
            wl.right_mode = mode
            cfg.wheels.invert_right = self.chk_ctx_wheel_invert.isChecked()
        else:
            wl.left_mode = mode
            cfg.wheels.invert_left = self.chk_ctx_wheel_invert.isChecked()

        side = "right" if is_right else "left"
        for attr, edt in ((f"{side}_cw", self.edt_ctx_wheel_cw), (f"{side}_ccw", self.edt_ctx_wheel_ccw)):
            self.custom_fw_panel.take_wheel_key(wl, attr, edt.text(), tell=True)
        self._store_wheel_config(cfg)

    def _toggle_wheel_advanced(self, on: bool) -> None:
        self.wheel_ctx_advanced.setVisible(on)
        self.btn_wheel_advanced.setText("Advanced ▾" if on else "Advanced ▸")

    def wheel_target(self) -> str:
        """press | cw | ccw: what an action from the Assign pane changes on a selected wheel."""
        if self.selected_col not in (6, 7) or not self._has_custom_fw or self.model.model_id != "aplus":
            return "press"
        for key, b in self.wheel_target_buttons.items():
            if b.isChecked():
                return key
        return "press"

    def _on_wheel_target_changed(self) -> None:
        self._refresh_canvas_and_summary()

    def _store_wheel_config(self, cfg) -> bool:
        """Show `cfg` and take it over without waiting for the settings timer. False: not stored."""
        self.custom_fw_panel.load_config_into_ui(cfg)
        ok = self._settle_settings()
        self._refresh_canvas_and_summary()
        return ok

    def _set_wheel_turn(self, mode: int, cw: Optional[int] = None, ccw: Optional[int] = None) -> None:
        if self.selected_col not in (6, 7) or not self._has_custom_fw:
            return
        side = "right" if self.selected_col == 7 else "left"
        cfg = self.custom_fw_panel.collect_config_from_ui()
        wl = cfg.wheels.layers[self.current_layer]
        if mode == WHEEL_MODE_CUSTOM_KEYS and getattr(wl, f"{side}_mode") != WHEEL_MODE_CUSTOM_KEYS:
            # switching to keys: don't keep stale keys from an earlier setup in the other direction
            if cw is None:
                setattr(wl, f"{side}_cw", 0)
            if ccw is None:
                setattr(wl, f"{side}_ccw", 0)
        setattr(wl, f"{side}_mode", mode)
        if cw is not None:
            setattr(wl, f"{side}_cw", cw)
        if ccw is not None:
            setattr(wl, f"{side}_ccw", ccw)
        self._store_wheel_config(cfg)

    def apply_wheel_preset(self, preset) -> None:
        if preset.mode == WHEEL_MODE_CUSTOM_KEYS:
            self._set_wheel_turn(preset.mode, preset.cw, preset.ccw)
        else:
            self._set_wheel_turn(preset.mode)

    def _rebuild_wheel_presets(self) -> None:
        from .macro_presets import system_for_this_computer
        from .wheel_presets import wheel_presets
        grid = self.wheel_preset_grid
        while grid.count():
            w = grid.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        base = 1 if (self._has_custom_fw and self.custom_fw_panel.cfg.hardware.left_handed) else 0
        presets = wheel_presets(system_for_this_computer(), kde=platform_support.desktop() == "kde",
                                base_layer=self.current_layer == base,
                                layer_step=self._fw_has("has_layer_step"))
        self._wheel_preset_buttons = {}
        side = "right" if self.selected_col == 7 else "left"
        wl = self.custom_fw_panel.cfg.wheels.layers[self.current_layer]
        now = (getattr(wl, f"{side}_mode"), getattr(wl, f"{side}_cw"), getattr(wl, f"{side}_ccw"))
        for i, pr in enumerate(presets):
            b = QPushButton(pr.label)
            b.setToolTip(pr.tooltip)
            active = now[0] == pr.mode and (pr.mode != WHEEL_MODE_CUSTOM_KEYS or now[1:] == (pr.cw, pr.ccw))
            b.setCheckable(True)
            b.setChecked(active)  # shows which use is set now
            b.setProperty("active", active)
            b.clicked.connect(lambda _c=False, p=pr: self.apply_wheel_preset(p))
            grid.addWidget(b, i // 6, i % 6)
            self._wheel_preset_buttons[pr.label] = b

    def _build_kde_mouse_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)

        self.kde_mouse_status = QLabel("Detecting Ploopy A+ in KWin…")
        self.kde_mouse_status.setWordWrap(True)
        self.kde_mouse_status.setStyleSheet("font-weight: bold; padding: 4px 0;")
        layout.addWidget(self.kde_mouse_status)

        # Scrolling settings
        scroll_group = QGroupBox("Scrolling, on this computer")
        sg = QVBoxLayout(scroll_group)

        sf_row = QHBoxLayout()
        sf_row.addWidget(QLabel("Scroll speed:"))
        self.sld_scroll_factor = QSlider(Qt.Orientation.Horizontal)
        self.sld_scroll_factor.setRange(0, 100)
        self.sld_scroll_factor.setValue(scroll_factor_to_slider(1.0))
        self.sld_scroll_factor.valueChanged.connect(self._on_scroll_slider_changed)
        sf_row.addWidget(self.sld_scroll_factor, stretch=1)

        self.spn_scroll_factor = QDoubleSpinBox()
        self.spn_scroll_factor.setRange(0.10, 20.00)
        self.spn_scroll_factor.setSingleStep(0.10)
        self.spn_scroll_factor.setDecimals(2)
        self.spn_scroll_factor.setSuffix("×")
        self.spn_scroll_factor.setValue(1.00)
        self.spn_scroll_factor.valueChanged.connect(self._on_scroll_spin_changed)
        sf_row.addWidget(self.spn_scroll_factor)
        sg.addLayout(sf_row)

        self.chk_natural_scroll = QCheckBox("Invert scroll direction (Natural scrolling)")
        self.chk_natural_scroll.toggled.connect(self._on_kde_mouse_control_changed)
        sg.addWidget(self.chk_natural_scroll)
        layout.addWidget(scroll_group)

        # Pointer settings
        ptr_group = QGroupBox("Pointer, on this computer")
        pg = QVBoxLayout(ptr_group)

        pa_row = QHBoxLayout()
        pa_row.addWidget(QLabel("Pointer speed:"))
        self.sld_ptr_accel = QSlider(Qt.Orientation.Horizontal)
        self.sld_ptr_accel.setRange(-100, 100)
        self.sld_ptr_accel.setValue(0)
        self.sld_ptr_accel.valueChanged.connect(self._on_ptr_slider_changed)
        pa_row.addWidget(self.sld_ptr_accel, stretch=1)

        self.spn_ptr_accel = QDoubleSpinBox()
        self.spn_ptr_accel.setRange(-1.00, 1.00)
        self.spn_ptr_accel.setSingleStep(0.05)
        self.spn_ptr_accel.setDecimals(2)
        self.spn_ptr_accel.setValue(0.00)
        self.spn_ptr_accel.valueChanged.connect(self._on_ptr_spin_changed)
        pa_row.addWidget(self.spn_ptr_accel)
        pg.addLayout(pa_row)

        prof_row = QHBoxLayout()
        prof_row.addWidget(QLabel("Acceleration profile:"))
        self.rb_accel_adaptive = QRadioButton("Adaptive (Standard)")
        self.rb_accel_flat = QRadioButton("Flat (No acceleration)")
        self.rb_accel_adaptive.setChecked(True)
        self.rb_accel_adaptive.toggled.connect(self._on_kde_mouse_control_changed)
        self.rb_accel_flat.toggled.connect(self._on_kde_mouse_control_changed)
        prof_row.addWidget(self.rb_accel_adaptive)
        prof_row.addWidget(self.rb_accel_flat)
        prof_row.addStretch(1)
        pg.addLayout(prof_row)
        self.accel_hint = QWidget()
        hint = QHBoxLayout(self.accel_hint)
        hint.setContentsMargins(0, 0, 0, 0)
        lbl = QLabel("Your trackball can accelerate the pointer itself: precise when slow, fast when fast, "
                     "and the same on every computer.")
        lbl.setWordWrap(True)
        hint.addWidget(lbl, stretch=1)
        btn = QPushButton("Show…")
        btn.clicked.connect(self._show_trackball_acceleration)
        hint.addWidget(btn)
        self.accel_hint.setVisible(False)
        pg.addWidget(self.accel_hint)
        layout.addWidget(ptr_group)

        # General / Ergonomics
        gen_group = QGroupBox("Buttons, on this computer")
        gg = QVBoxLayout(gen_group)
        self.chk_middle_emu = QCheckBox("Middle-click emulation (press Left + Right together)")
        self.chk_middle_emu.toggled.connect(self._on_kde_mouse_control_changed)
        gg.addWidget(self.chk_middle_emu)

        self.chk_left_handed = QCheckBox("Left-handed mode (OS-level Left/Right swap)")
        self.chk_left_handed.toggled.connect(self._on_kde_mouse_control_changed)
        gg.addWidget(self.chk_left_handed)
        layout.addWidget(gen_group)

        # Action buttons
        btn_row = QHBoxLayout()
        btn_refresh = QPushButton("Read again")
        btn_refresh.clicked.connect(self.refresh_kde_mouse)
        btn_defaults = QPushButton("Reset to defaults")
        btn_defaults.clicked.connect(self._reset_kde_mouse_defaults)
        btn_row.addWidget(btn_refresh)
        btn_row.addWidget(btn_defaults)
        btn_row.addStretch(1)
        layout.addLayout(btn_row)

        note = QLabel(
            "Changes apply live via KWin D-Bus exclusively to the currently selected Ploopy "
            "trackball and are saved alongside your layout when exporting JSON or Profiles."
        )
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addStretch(1)

        self._kde_mouse_controls = [
            scroll_group,
            ptr_group,
            gen_group,
            btn_defaults,
        ]
        return tab

    def _show_trackball_acceleration(self) -> None:
        self.show_page("pointer", self.custom_fw_panel.accel_box)
        self.custom_fw_panel.chk_accel_en.setFocus()

    def _set_flat_profile(self) -> None:
        """The trackball accelerates: KDE's own acceleration goes off for it."""
        self.rb_accel_flat.setChecked(True)

    def _update_accel_hints(self) -> None:
        panel = self.custom_fw_panel
        kde = self._kde_mouse_supported and self.kde_mouse.available
        panel.set_os_acceleration(self.kde_mouse_settings.flat_acceleration if kde else None)
        self.accel_hint.setVisible(self._has_custom_fw and panel.client is not None
                                   and not panel.chk_accel_en.isChecked())

    def _build_menubar(self) -> None:
        file_menu = submenu(self.menuBar(), "&File")

        act_import = QAction("&Import…", self)
        act_import.setStatusTip("Presets or a layout from a file or GitHub, previewed first")
        act_import.setShortcut(QKeySequence.StandardKey.Open)
        act_import.triggered.connect(self._open_import_dialog)
        file_menu.addAction(act_import)

        act_export = QAction("&Export…", self)
        act_export.setStatusTip("Save the current layout (Kloopy JSON, or VIA .layout.json)")
        act_export.setShortcut(QKeySequence.StandardKey.Save)
        act_export.triggered.connect(self._save_layout_json)
        file_menu.addAction(act_export)

        self.act_name = QAction("&Name This Trackball…", self)
        self.act_name.setStatusTip("Your own name for it, kept on this computer")
        self.act_name.triggered.connect(self._name_trackball)
        file_menu.addAction(self.act_name)

        self.act_copy = QAction("&Copy to Another Trackball…", self)
        self.act_copy.setStatusTip("Buttons, gestures, macros and settings, onto a second trackball of the same model")
        self.act_copy.triggered.connect(self._open_copy_dialog)
        self.act_copy.setVisible(False)
        file_menu.addAction(self.act_copy)

        self.act_convert = QAction("Con&vert for Another System…", self)
        self.act_convert.setStatusTip("The shortcuts of your setup for Windows, macOS or KDE / Linux, previewed first")
        self.act_convert.triggered.connect(lambda: self.convert_from_trackball())
        file_menu.addAction(self.act_convert)
        file_menu.aboutToShow.connect(self._offer_copy)

        file_menu.addSeparator()
        act_settings = QAction("&Settings…", self)
        act_settings.setMenuRole(QAction.MenuRole.PreferencesRole)  # macOS: in the app menu
        act_settings.setShortcut(QKeySequence.StandardKey.Preferences)
        act_settings.triggered.connect(self._open_settings)
        file_menu.addAction(act_settings)

        file_menu.addSeparator()
        act_quit = QAction("&Quit", self)
        act_quit.setShortcut(QKeySequence.StandardKey.Quit)
        act_quit.triggered.connect(self._quit_app)
        file_menu.addAction(act_quit)

        self.view_menu = submenu(self.menuBar(), "&View")
        act_hud = QAction("Gesture guide…", self)
        act_hud.triggered.connect(self._open_hud_settings)
        self.view_menu.addAction(act_hud)
        act_test = QAction("Button test", self)
        act_test.triggered.connect(self._open_button_test)
        self.view_menu.addAction(act_test)
        self.view_menu.addSeparator()
        help_menu = submenu(self.menuBar(), "&Help")
        act_help = QAction("Kloopy &Help", self)
        act_help.setShortcut(QKeySequence("F1"))
        act_help.triggered.connect(lambda: open_help(parent=self))
        help_menu.addAction(act_help)
        act_training = QAction("&Training…", self)
        act_training.triggered.connect(self._open_training)
        help_menu.addAction(act_training)
        help_menu.addSeparator()
        act_about = QAction("&About Kloopy", self)
        act_about.setMenuRole(QAction.MenuRole.AboutRole)  # macOS: in the app menu
        act_about.triggered.connect(self._show_about)
        help_menu.addAction(act_about)
        self._help_menu = help_menu

    def _maybe_start_guide(self) -> None:
        """A trackball with gesture events is connected: start the gesture guide
        (its own process) unless it runs already or is switched off in its settings. Once
        per Kloopy session; the guide keeps running after Kloopy closes (tray icon: Quit)."""
        if getattr(self, "_guide_start_tried", False):
            return
        self._guide_start_tried = True
        from . import hud
        from .hud_settings_dialog import guide_running

        try:
            settings = hud.load_settings()
            if not settings.enabled or not platform_support.has_screen() or guide_running():
                return
            platform_support.start_detached(platform_support.hud_command())
            if not hud.settings_path().exists():
                hud.save_settings(settings)  # the choice is on record (and in the dialog) from now on
        except Exception as exc:  # never let the guide stop Kloopy from starting
            self._log(f"Could not start the gesture guide: {exc}", logging.WARNING)
            return
        msg = ("Started the gesture guide (View → Gesture guide… to change "
               "or switch it off).")
        self._report(msg, 10000)  # status bar and log

    def _open_settings(self, part: object = "") -> None:
        """part: what to show first, "key_layout"."""
        from .settings_dialog import SettingsDialog

        dlg = SettingsDialog(self)
        if part == "key_layout":
            dlg.show_key_layout()
        dlg.exec()

    def _open_hud_settings(self) -> None:
        from .hud_settings_dialog import HudSettingsDialog

        HudSettingsDialog(self).exec()

    def _show_about(self) -> None:
        from .about_dialog import AboutDialog

        AboutDialog(self).exec()

    def report_details(self) -> str:
        """For the help window's "Copy Details for a Report"."""
        if self._no_trackball:
            found = bool(self._find_trackballs())
            return report_text(self.model if found else None,
                               state="plugged in, but it can't be opened" if found else "not found")
        mock = isinstance(self.device, MockPloopyDevice)
        return report_text(self.model, self.custom_fw_panel.telemetry, len(self.keymap),
                           "simulated" if mock else "connected" if self.device.connected else "disconnected")

    def _build_tray(self) -> None:
        self.tray_icon: Optional[QSystemTrayIcon] = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray_icon = QSystemTrayIcon(make_app_icon(), self)
        self.tray_icon.setToolTip("Kloopy")
        self.tray_icon.activated.connect(self._on_tray_activated)
        self._rebuild_tray_menu()
        self._watch_guide_icon()

    def _rebuild_tray_menu(self) -> None:
        if self.tray_icon is None:
            return
        menu = QMenu(self)
        act_open = QAction("Open Configurator", self)
        act_open.triggered.connect(self._restore_from_tray)
        menu.addAction(act_open)

        profiles_menu = submenu(menu, "Switch Profile")
        paths = self.profile_store.list_profiles()
        names = {e.path: e.name for e in profile_library.entries(self.profile_store)}
        if not paths:
            empty = QAction("(No saved profiles)", self)
            empty.setEnabled(False)
            profiles_menu.addAction(empty)
        else:
            for p in paths:
                act = QAction(names.get(p, p.stem).replace("&", "&&"), self)
                act.triggered.connect(lambda _chk=False, path=p: self._load_and_apply_profile(path))
                profiles_menu.addAction(act)

        menu.addSeparator()
        menu.addAction("Back to layer 0 (drag scroll off)", lambda: self._activate_layer(0))
        layers = submenu(menu, "Go to layer")
        for i, name in enumerate(self.layer_names):
            act = QAction(f"{i} · {layer_short_name(i, name)}".replace("&", "&&"), layers)
            act.triggered.connect(lambda _c=False, i=i: self._activate_layer(i))
            layers.addAction(act)
        self._tray_layers = list(self.layer_names)
        menu.addSeparator()
        act_quit = QAction("Quit", self)
        act_quit.triggered.connect(self._quit_app)
        menu.addAction(act_quit)
        self.tray_icon.setContextMenu(menu)

    # ------------------------------------------------------------------
    # Device Discovery, Switching & Sync
    # ------------------------------------------------------------------

    def _remembered_device_index(self) -> int:
        """Index of the last selected device in the dropdown: the same trackball (path),
        else the same product, else the first entry. A remembered connected trackball
        that is not plugged in falls back to the first entry, not its offline preview."""
        last = self.profile_store.load_ui_state().get("last_device")
        if not isinstance(last, dict):
            return 0
        kind, model_id, path = last.get("kind"), last.get("model_id"), last.get("path")
        items = [self.device_combo.itemData(i) for i in range(self.device_combo.count())]
        for wanted in (
            lambda d: d == (kind, model_id, path),
            lambda d: d[0] == kind and d[1] == model_id,
        ):
            for i, d in enumerate(items):
                if d and wanted(d):
                    return i
        return 0

    def _rescan(self) -> None:
        if self._blocked_by_flash("Finding trackballs"):
            return
        if self._lost_trackball() and self._reopen() == REOPENED:
            return  # with the changes that wait
        if self._preview is not None or self._confirm_unsaved("reading the trackball again"):
            self.refresh_device_list(connect_initial=True)

    def refresh_device_list(self, connect_initial: bool = True) -> None:
        """Scan for connected Ploopy devices and populate the Trackball list."""
        if self._blocked_in_preview("Finding trackballs"):
            return
        self._syncing_device_combo = True
        try:
            self.device_combo.clear()
            if self._explicit_device and isinstance(self.device, MockPloopyDevice):
                self.device_combo.addItem(
                    f"{self.model.short_name} (Offline Preview)",
                    ("mock", self.model.model_id, None),
                )
                for m in ALL_MODELS:
                    if m.model_id != self.model.model_id:
                        self.device_combo.addItem(
                            f"{m.short_name} (Offline Preview)", ("mock", m.model_id, None)
                        )
            else:
                discovered: List[DiscoveredDevice] = self._find_trackballs()
                self._listed_serials = {d.path: d.serial for d in discovered}
                for d, label in zip(discovered, device_labels(discovered)):
                    self.device_combo.addItem(label, ("hid", d.model.model_id, d.path))
                    self.device_combo.setItemData(
                        self.device_combo.count() - 1, d.path, Qt.ItemDataRole.ToolTipRole
                    )
                for m in ALL_MODELS:
                    self.device_combo.addItem(
                        f"{m.short_name} (Offline Preview)",
                        ("mock", m.model_id, None),
                    )
        finally:
            self._syncing_device_combo = False

        if connect_initial and self.device_combo.count() > 0:
            if self._explicit_device:
                self._device_combo_index = self.device_combo.currentIndex()
                self.reconnect_device()
                self.refresh_kde_mouse()
            else:
                index = self._remembered_device_index()
                if self._offline_chosen and not discovered:  # stay with the model being looked at
                    index = self._offline_index(self.model.model_id)
                self._no_trackball = not discovered and not self._offline_chosen
                self._syncing_device_combo = True
                self.device_combo.setCurrentIndex(index)
                self._syncing_device_combo = False
                self._select_device_from_combo(index, remember=bool(discovered), searching=True)
                if self._no_trackball and not discovered:
                    self.no_trackball.start()
                    self._report("No trackball found.", 0)

    def _offline_index(self, model_id: str) -> int:
        # findData() doesn't compare tuples
        return next((i for i in range(self.device_combo.count())
                     if self.device_combo.itemData(i) == ("mock", model_id, None)), 0)

    _listed_serials: Dict[str, str] = {}  # path in the Trackball list -> serial number

    def _find_trackballs(self) -> List[DiscoveredDevice]:
        return list_connected_ploopy_devices()

    @staticmethod
    def _device_for(found: DiscoveredDevice) -> PloopyDevice:
        return PloopyDevice(device_path=found.path, model=found.model, serial=found.serial)

    # ---- the user's names for the trackballs (trackball_names.py) ----
    def _real_device(self):
        """The connected trackball, also behind a preview; None in the offline preview."""
        dev = self._preview.live.device if self._preview is not None else self.device
        return dev if getattr(dev, "device_path", None) and dev.connected else None  # the simulated one has no path

    def _in_window(self) -> Tuple[Optional[DiscoveredDevice], bool]:
        """What is known about that trackball, and whether it is the only one of its model."""
        dev = self._real_device()
        if dev is None:
            return None, True
        found = self._find_trackballs()
        mine = next((d for d in found if d.path == dev.device_path), None)
        return mine, mine is None or sum(d.model.model_id == mine.model.model_id for d in found) == 1

    def _called(self) -> trackball_names.Called:
        """For the windows that write to it."""
        try:
            mine, alone = self._in_window()
        except Exception:  # enumeration trouble: the model is enough
            mine, alone = None, True
        if mine is None or (alone and not trackball_names.get(mine.serial)):
            return trackball_names.only_model(self.model.short_name)
        return trackball_names.called(mine, alone)

    def _name_trackball(self) -> None:
        mine, _alone = self._in_window()
        if mine is None:
            self._report("Connect a trackball to give it a name.")
        elif ask_name(mine, self):
            self._names_changed()

    def _names_changed(self) -> None:
        """Only the texts: nothing is read from the trackballs again."""
        found = self._find_trackballs()
        labels = {d.path: label for d, label in zip(found, device_labels(found))}
        for i in range(self.device_combo.count()):
            data = self.device_combo.itemData(i)
            if data and data[0] == "hid" and data[2] in labels:
                self.device_combo.setItemText(i, labels[data[2]])
        if self._preview is None:
            self._own_name = trackball_names.get(self._serial)
        self._show_device_name()

    def _on_device_combo_changed(self, index: int) -> None:
        if self._syncing_device_combo or index < 0:
            return
        self._select_device_from_combo(index)

    def _select_device_from_combo(self, index: int, remember: bool = True, searching: bool = False) -> None:
        """searching: chosen by Kloopy while it looks for a trackball, not by the user."""
        data = self.device_combo.itemData(index)
        if not data:
            return
        if (not searching and self._blocked_by_flash("Switching the trackball")) \
                or not self._confirm_unsaved("switching the trackball"):
            prev = getattr(self, "_device_combo_index", -1)
            if 0 <= prev < self.device_combo.count():
                self._syncing_device_combo = True
                self.device_combo.setCurrentIndex(prev)
                self._syncing_device_combo = False
            return
        self._device_combo_index = index
        kind, model_id, path = data
        model = MODELS_BY_ID.get(model_id, MODEL_APLUS)
        if remember:
            self.profile_store.update_ui_state(last_device={"kind": kind, "model_id": model_id, "path": path})
        if not searching:
            self._offline_chosen = kind == "mock"
            self._no_trackball = False
        self.switch_device_model(model, hid_path=path if kind == "hid" else None)

    def switch_device_model(self, model: DeviceModel, hid_path: Optional[str] = None) -> None:
        """Switch the active configurator session to a connected HID device or offline model."""
        if self._blocked_in_preview("Switching the trackball"):
            return
        self._release_button_test()
        self.device.close()
        self._undo_stack.clear()
        self._lost_keymap = None
        self.btn_undo.setEnabled(False)

        self.model = model
        if hid_path is not None:
            self.device = PloopyDevice(device_path=hid_path, model=model, serial=self._listed_serials.get(hid_path, ""))
            if isinstance(self.kde_mouse, MockKdeMouseBackend):
                self.kde_mouse = KWinMouseBackend()
        else:
            self.device = MockPloopyDevice(model=model)
            if not isinstance(self.kde_mouse, MockKdeMouseBackend):
                self.kde_mouse = MockKdeMouseBackend(model=model)

        self.canvas.set_model(buttons_only(model))
        self.selected_col = min(model.kde_trigger_col, model.cols - 1)
        self.reconnect_device()
        self.refresh_kde_mouse()

    @property
    def _names_of(self) -> str:
        """Whose names of layers, macros and actions count: the serial number of the trackball in the window,
        "" for those of its model (previews, no serial number, or another one that didn't connect)."""
        return (self._serial or "") if self._was_connected is self.device else ""

    def _names_of_layers(self, count: int, serial: Optional[str] = None) -> List[str]:
        stored = self.layer_names_store.get(self.model.model_id, self._names_of if serial is None else serial)
        return [f"L{i}: {stored[i]}" if i in stored else self._default_layer_name(i) for i in range(count)]

    def _sync_layer_combo(self, layer_count: int) -> None:
        self.layer_action_names = load_layer_action_names(self.model.model_id, self.store.base_dir, self._names_of)
        self.layer_names = self._names_of_layers(layer_count)
        self.layer_combo.blockSignals(True)
        self.layer_combo.clear()
        for name in self.layer_names:
            self.layer_combo.addItem(name)
        self.current_layer = min(self.current_layer, max(0, layer_count - 1))
        self.layer_combo.setCurrentIndex(self.current_layer)
        self.layer_combo.blockSignals(False)
        self.custom_fw_panel.sync_selected_layer(self.current_layer)  # or it would go on editing another layer
        self._refresh_layer_bar()

    @property
    def _macro_layouts(self) -> MacroNames:
        """The keyboard layout each macro's text is for; a preview has its own, with its own store."""
        return MacroNames(self.store.base_dir, MACRO_LAYOUTS_FILE)

    def _load_macros(self, info) -> None:
        """Read the trackball's macros into the Macros tab (names come from the app)."""
        try:
            slots = read_slots(self.device, info.macro_count, self.macro_names_store.get(self.model.model_id, self._names_of),
                               self._macro_layouts.get(self.model.model_id, self._names_of))
        except HidDeviceError as exc:
            self._report(f"Could not read macros: {exc}", 6000)
            slots = []
        self._macros_unread = bool(info.macro_count) and not slots
        self.macro_editor.set_slots(self.device if slots else None, slots, info.macro_buffer_size)
        try:
            half = bool(slots) and self.device.macros_half_written()
        except HidDeviceError:
            half = False
        if half:
            self.macro_editor.show_half_written()
            self._warn_half_written()

    def _warn_half_written(self) -> None:
        self._report("Saving the macros was interrupted, so the trackball plays none of them. Check them on the Macros page "
                     "and save them again.", 15000, logging.WARNING)

    _macros_unread = False  # the trackball has macros, but which wasn't readable

    def _need_macros(self) -> None:
        """Before writing macros: know the ones that are there, as all are written at once. Raises
        HidDeviceError when they still can't be read."""
        if self._macros_unread and getattr(self.device, "info", None):
            self._load_macros(self.device.info)
        if self._macros_unread:
            raise HidDeviceError("The macros on the trackball couldn't be read, so none were written. "
                                 "Unplug the trackball, plug it in again and try once more.")

    def _current_macros(self) -> Optional[List[MacroSlot]]:
        """Saved macros for profiles/backups, all of them, also the empty ones; None: not known, or
        the trackball has no room for any."""
        return self.macro_editor.saved_slots() if self._macro_count and not self._macros_unread else None

    def _macros_or_ask(self, title: str) -> bool:
        """Before saving a file: False when the macros can't be read and the user doesn't want it without."""
        try:
            self._need_macros()
            return True
        except HidDeviceError:
            return QMessageBox.question(
                self, title, "The macros on the trackball couldn't be read, so they would be missing in the file.\n"
                             "Save it without them?") == QMessageBox.StandardButton.Yes

    def _write_macros(self, slots: List[MacroSlot]) -> None:
        """Write macros (padded/trimmed to the device's slot count) and show them."""
        self._need_macros()
        n = self._macro_count
        slots = list(slots[:n]) + [MacroSlot() for _ in range(n - min(n, len(slots)))]
        size = self.device.info.macro_buffer_size if getattr(self.device, "info", None) else 0
        write_slots(self.device, slots, size)
        self.macro_names_store.set(self.model.model_id, {i: s.name for i, s in enumerate(slots) if s.name}, self._names_of)
        self._macro_layouts.set(self.model.model_id, slot_layouts(slots), self._names_of)
        self.macro_editor.set_slots(self.device, slots, size)
        self._on_macros_saved()

    def _on_macros_saved(self) -> None:
        self.macro_names_store.set(self.model.model_id, self.macro_editor.names(), self._names_of)
        self._macro_layouts.set(self.model.model_id, slot_layouts(self.macro_editor.saved_slots()), self._names_of)
        ring_icons.forget_empty_macros([i for i, s in enumerate(self.macro_editor.saved_slots()) if not s.steps],
                                       self.model.model_id, self._names_of, self.store.base_dir)
        self._update_picker_context()
        self._refresh_canvas_and_summary()

    def _refresh_model_specific_ui(self) -> None:
        """Update visible tabs and keycode options to match the currently selected Ploopy model."""
        # 1. The pages this trackball and firmware have
        self._refresh_pages()
        self._refresh_follow_layer()
        self._update_training_hint()

        # 2. Assign pane: this model's actions, layer names and macro slots
        self._update_picker_context()

        # 4. Update KDE Quick Setup button label with model & target layer
        self.btn_kde_setup.setText(
            f"KDE layer {self.model.kde_layer_index}…"
        )
        # The wizard turns one button into a layer key; a one-button device has none to spare
        self.btn_kde_setup.setEnabled(self.model.real_cols > 1)

    def _note_moved_device_path(self) -> None:
        """connect() may have followed the trackball to a new path (macOS, after a flash):
        keep the Trackball list and the remembered device pointing at it."""
        new_path = getattr(self.device, "device_path", None)
        index = self.device_combo.currentIndex()
        data = self.device_combo.itemData(index) if index >= 0 else None
        if not new_path or not data or data[0] != "hid" or data[2] == new_path:
            return
        self.device_combo.setItemData(index, ("hid", data[1], new_path))
        self.device_combo.setItemData(index, new_path, Qt.ItemDataRole.ToolTipRole)
        self.profile_store.update_ui_state(last_device={"kind": "hid", "model_id": data[1], "path": new_path})
        self._log(f"The trackball reconnected under a new address: {new_path}")

    def _look_up_serial(self) -> Optional[str]:
        """The connected trackball's serial number, "" if it has none; None in a preview. Never shown or logged."""
        path = getattr(self.device, "device_path", None)
        if isinstance(self.device, MockPloopyDevice) or not path:
            return None
        try:
            return next((d.serial for d in self._find_trackballs() if d.path == path), None)
        except Exception:  # enumeration trouble: only the note about the last flash is missing
            return None

    def _show_connected(self, info) -> None:
        if isinstance(self.device, MockPloopyDevice):
            self.status_badge.setText(f"Offline • {len(self.keymap)} layers")
        else:
            fw_tag = " • Kloopy firmware" if self._has_custom_fw else ""
            self.status_badge.setText(f"VIA v{info.protocol_version} • {len(self.keymap)}L{fw_tag}")

    def _show_key_signs(self) -> None:
        """Name keys as on the keyboard this trackball is for. Before anything that shows keys is filled."""
        # a preview's own trackball knows no layout; it stands for the real one
        device = self._preview.live.device if self._preview is not None else self.device
        layout = getattr(device, "key_layout", US_LAYOUT)
        show_signs(layout)
        self.picker.set_layout_key(layout)
        fill_keys(self.builder_key_combo)
        self.custom_fw_panel.show_key_signs()

    def reconnect_device(self) -> None:
        self._release_button_test()
        self._own_name = ""
        error: Optional[str] = None
        try:
            info = self.device.connect()
            self._note_moved_device_path()
            self.model = info.model
            self._show_key_signs()
            self._macro_count = info.macro_count
            self.canvas.set_model(buttons_only(self.model))
            self.keymap = self.device.get_keymap()
            self._rebase_undo(self._lost_keymap or self._saved_keymap, self.keymap)
            self._lost_keymap = None
            self._saved_keymap = [list(r) for r in self.keymap]
            self._serial = self._look_up_serial()  # before the names, which belong to it
            self._was_connected = self.device
            self._sync_layer_combo(len(self.keymap))
            self._load_macros(info)
            is_mock = isinstance(self.device, MockPloopyDevice)
            client = CustomChannelClient(self.device.xfer) if self.device.connected else None
            self._own_name = trackball_names.get(self._serial)
            self._has_custom_fw = self.custom_fw_panel.attach_client(
                client,
                is_supported=self.model.supports_custom_fw,
                is_offline=is_mock,
                uf2_name=custom_uf2_name(self.model),
                model_id=self.model.model_id,
                serial=self._serial,
            )
            if not self._has_custom_fw:
                self.canvas.set_custom_ring_colors({})
            tel = self.custom_fw_panel.telemetry
            if not is_mock and self._has_custom_fw and tel is not None and tel.has_events:
                self._maybe_start_guide()
            self._show_connected(info)
            fw = "Kloopy firmware" if self._has_custom_fw else "stock firmware"
            self._report(f"Connected: {info.name}, {len(self.keymap)} layers, {fw}.", 4000)
        except HidDeviceError as exc:
            error = str(exc)
            self._show_key_signs()
            self._has_custom_fw = False
            self._macro_count = 0
            self.macro_editor.set_slots(None, [], 0)
            self.custom_fw_panel.attach_client(None, is_supported=self.model.supports_custom_fw, is_offline=True)
            self.canvas.set_custom_ring_colors({})
            self._lost_keymap = self._lost_keymap or self._saved_keymap
            self.keymap = self.model.factory_keymap_list()
            self._saved_keymap = [list(r) for r in self.keymap]
            self._sync_layer_combo(len(self.keymap))
            self.status_badge.setText("Disconnected")
            self._report(str(exc), 8000, level=logging.WARNING)

        if not isinstance(self.device, MockPloopyDevice):
            self._no_trackball = error is not None
            if error is not None:
                self.no_trackball.start(self.model.short_name, error, sorted(d.path for d in self._find_trackballs()))
        if not self._no_trackball:
            self.no_trackball.stop()
        self._refresh_model_specific_ui()
        self._queue_hand_offer()
        self._system_setup_read()
        self._use_macro_layout()
        self.selected_col = min(self.selected_col, self.model.cols - 1)
        self._refresh_canvas_and_summary()

    def _taphold_slots(self):
        if not self._has_custom_fw or not self.custom_fw_panel.client or not self.custom_fw_panel.client.has_taphold:
            return []
        return list(self.custom_fw_panel.cfg.taphold)

    def _macro_detail(self, kc: int) -> str:
        """Extra line for a button that runs a macro: its name and what it does."""
        i = kc - QK_MACRO
        slots = self.macro_editor.saved_slots()
        if not (0 <= i < len(slots)) or not (QK_MACRO <= kc <= QK_MACRO_MAX):
            return ""
        slot = slots[i]
        if not slot.steps:
            return f"<br><b>Macro {i}:</b> empty. “Edit Macro…” fills it"
        name = f"{html.escape(slot.name)}: " if slot.name else ""
        return f"<br><b>Macro {i}:</b> {name}{html.escape(describe_macro(slot, 160))}"

    def _button_tooltip(self, col: int, layer: Optional[int] = None) -> str:
        """Tooltip for a button: everything it does on `layer` (default: the shown layer)."""
        layer = self.current_layer if layer is None else layer
        if not (0 <= col < len(self.model.buttons)) or not (0 <= layer < len(self.keymap)):
            return ""
        spec = self.model.buttons[col]
        kc, does = self.keymap[layer][col], self._effective_keycode(layer, col)[0]
        text = (
            f"<b>#{spec.col + 1} {html.escape(spec.name)}</b> (layer {layer})<br>"
            f"{html.escape(self._transparent_text(layer, col) or describe_keycode(kc, self.layer_action_names.get(layer)))} "
            f"<code>{html.escape(format_keycode(kc))}</code>"
            + self._taphold_detail(does)
            + self._macro_detail(does)
        )
        if self.model.model_id == "aplus" and col in (6, 7):
            ext_cfg = self.custom_fw_panel.cfg if self._has_custom_fw else None
            _, turn = describe_wheel_turn(ext_cfg, layer, is_right_wheel=(col == 7),
                                          layer_names=self.layer_action_names)
            text += f"<br><b>Turn:</b> {html.escape(turn)}"
        return text

    # ---- layer bar and overview ------------------------------------------
    def _layer_colors(self) -> Dict[int, QColor]:
        from .canvas import LAYER_RING_COLORS
        colors = {i: QColor(c) for i, c in LAYER_RING_COLORS.items()}
        colors.update(getattr(self.canvas, "_custom_ring_colors", {}) or {})
        return colors

    def _refresh_layer_bar(self) -> None:
        if hasattr(self, "layer_bar"):
            self.layer_bar.fixed = self._fixed_layers()
            names = self._names_of_layers(len(self.layer_names))
            if names != self.layer_names:  # a default name depends on the firmware and the hand
                self.layer_names = names
                for i, name in enumerate(names):
                    self.layer_combo.setItemText(i, name)
                self._update_picker_context()
            if getattr(self, "_tray_layers", None) != self.layer_names:
                self._rebuild_tray_menu()
            self.layer_bar.empty = {i for i, row in enumerate(self.keymap) if all(kc == 0x0001 for kc in row)}
            self.layer_bar.stuck = stuck_layers(self.keymap, self.model, self._layer_key_cfg())
            self.layer_bar.set_layers(self.layer_names, self._layer_colors(), self.current_layer)
            self._show_used_layers()
            self._refresh_stuck_row()
            self.custom_fw_panel.show_gesture_layers(
                self.layer_names, self.layer_bar.stuck, base_layer(self.model, self._layer_key_cfg()))

    def _layer_key_cfg(self):
        return self.custom_fw_panel.cfg if self._has_custom_fw else None

    def _refresh_stuck_row(self) -> None:
        stuck = self.layer_bar.stuck
        self.stuck_row.setVisible(bool(stuck))
        if not stuck:
            return
        here = self.current_layer in stuck
        layer = self.current_layer if here else min(stuck)
        name = layer_short_name(layer, self.layer_names[layer])
        others = [str(i) for i in sorted(stuck) if i != layer]
        self.lbl_stuck.setText(
            f"⚠ Layer {layer} ({name}) can be switched on, but not off again: {stuck[layer]}."
            + (f" The same goes for layer {', '.join(others)}." if others else ""))
        self.btn_way_back.setText("Add a way back…" if here else f"Show layer {layer}")
        self._stuck_layer = layer

    def _on_way_back(self) -> None:
        if self.current_layer != self._stuck_layer:
            self.layer_combo.setCurrentIndex(self._stuck_layer)
            return
        self._way_back_menu = self.build_way_back_menu(self._stuck_layer)
        self._way_back_menu.popup(self.btn_way_back.mapToGlobal(self.btn_way_back.rect().bottomLeft()))

    def build_way_back_menu(self, layer: int) -> QMenu:
        """Pick the gesture or button that becomes "Switch to layer 0" (left-handed A+: 1)."""
        cfg = self._layer_key_cfg()
        base = base_layer(self.model, cfg)
        m = QMenu(self)
        head = m.addAction(f"Switch to layer {base} with…")
        head.setEnabled(False)

        def fill(title: str, cols, everywhere: bool = False) -> QMenu:
            sub = submenu(m, title)
            for col in cols:
                code = self.keymap[0 if everywhere else layer][col]
                now = self._overview_label(code, 0 if everywhere else layer).replace("&", "&&")
                act = QAction(f"{self._cell_name(col)}   (now: {now})", sub)
                act.triggered.connect(lambda _c=False, c=col: self._add_way_back(layer, c, everywhere))
                sub.addAction(act)
            return sub

        cells = usable_gesture_cells(self.keymap, self.model, cfg)
        if cells and gesture_button_on(self.keymap, self.model, cfg, layer):
            fill("A gesture, on this layer", cells)
            fill("A gesture, on every layer that doesn't use it otherwise", cells, everywhere=True)
        elif cells:
            m.addAction("A gesture (no button on this layer starts gestures)").setEnabled(False)
        for side in wheels_with_layer_keys(self.model, cfg, layer):
            m.addAction(f"Turning the {side} wheel, as on layer {base}",
                        lambda s=side: self._wheel_as_on_base(layer, s))
        fill("A button, on this layer", range(self.model.real_cols))
        return m

    def _wheel_as_on_base(self, layer: int, side: str) -> None:
        cfg = self.custom_fw_panel.collect_config_from_ui()
        setattr(cfg.wheels.layers[layer], f"{side}_mode", WHEEL_MODE_INHERIT)
        self._store_wheel_config(cfg)

    def _add_way_back(self, layer: int, col: int, everywhere: bool = False) -> None:
        base = self._base_layer()
        new = [list(r) for r in self.keymap]
        if everywhere:  # a transparent gesture takes layer 0's action
            new[0][col] = QK_TO | base
            new[layer][col] = 0x0001
        else:
            new[layer][col] = QK_TO | base
        self._write_full_keymap(
            new, status_msg=f"{self._cell_name(col)} switches to layer {base}"
                            + (" on every layer that doesn't use it otherwise." if everywhere
                               else f" on layer {layer}."))

    def _overview_label(self, kc: int, layer: int = -1) -> str:
        override = getattr(self.canvas, "_label_overrides", {}).get(kc)
        if override:
            return " ".join(override.split("\n"))
        return short_button_label(kc, self.layer_action_names.get(layer)).replace("\n", " ")

    def _show_layer_on_canvas(self, keymap: List[List[int]], action_names: Dict[int, Dict[int, str]], base: int) -> None:
        layer = self.current_layer
        self.canvas.set_layer_state(layer, keymap[layer],
                                    [key_in_effect(keymap, layer, c, base)[0] for c in range(len(keymap[layer]))])
        self.canvas.set_button_names(names_in_effect(keymap, layer, action_names, base))

    def _overview_wheel_rows(self):
        """The A+ wheel turning per layer, as extra rows of the overview."""
        if self.model.model_id != "aplus":
            return []
        cfg = self.custom_fw_panel.cfg if self._has_custom_fw else None
        rows = []
        for col, right in ((6, False), (7, True)):
            texts, tips = [], []
            for layer in range(len(self.keymap)):
                short, detail = describe_wheel_turn(cfg, layer, is_right_wheel=right,
                                                    layer_names=self.layer_action_names)
                texts.append(f"{INHERITED} {short}" if turn_inherited(cfg, layer, right) else short)
                tips.append(f"<b>#{col + 1} {html.escape(self.model.buttons[col].name)}: turning</b> "
                            f"(layer {layer})<br>{html.escape(detail)}<br><i>Click to change it</i>")
            rows.append((f"{CW} #{col + 1} turning", texts, tips))
        return rows

    def _show_gesture(self, direction: int) -> None:
        """Open the Gestures page with a direction selected."""
        self.show_page("gestures")
        self._on_gesture_selected(self.custom_fw_panel.select_gesture(direction))

    def _show_layer_gestures(self, keymap: List[List[int]], action_names: Dict[int, Dict[int, str]]) -> None:
        """The current layer's gestures on the wheel, with those that fall through to layer 0."""
        first, layer = self.model.gesture_cells_col, self.current_layer
        cells, base = [row[first:first + 8] for row in keymap], self._base_layer()
        name = self.layer_names[layer] if layer < len(self.layer_names) else ""
        self.custom_fw_panel.set_layer_gestures(
            layer, layer_gesture_codes(cells, layer, base), re.sub(r"^L\d+:\s*", "", name),
            names_in_effect(cells, layer, action_names, base), self._gesture_trigger_text(layer),
            {d: key_in_effect(cells, layer, d, base)[1] for d, kc in enumerate(cells[layer]) if kc == KC_TRNS and layer})

    def _on_gesture_selected(self, direction: int) -> None:
        """A direction of the gesture wheel; with gestures per layer, its cell in the button map."""
        if self.model.gesture_cells_col >= 0:
            self.selected_col = self.model.gesture_cells_col + direction
        self._refresh_canvas_and_summary()

    def _assign_gesture_cell(self, direction: int, code: int) -> None:
        if self.model.gesture_cells_col < 0:
            return
        self.selected_col = self.model.gesture_cells_col + direction
        self._write_single_keycode(self.current_layer, self.selected_col, code)
        self.picker.note_recent(code)

    def _popup_gesture_menu(self, direction: int, pos) -> None:
        if self.custom_fw_panel.shows_long:
            return  # the menu copies and moves button-map cells; the long ones aren't there
        if self.model.gesture_cells_col >= 0:  # one set for all layers: nothing to copy between them
            self._popup_button_menu(self.model.gesture_cells_col + direction, pos)

    def _refresh_overview(self) -> None:
        self.overview.populate(
            # gesture cells go by their arrow, as on the canvas
            [b.name if self.model.is_gesture_cell(b.col) else f"#{b.col + 1} {b.name}"
             for b in self.model.buttons],
            self.layer_names,
            self.keymap,
            self._overview_label,
            lambda layer, col: self._button_tooltip(col, layer),
            (self.current_layer, self.selected_col),
            extra_rows=self._overview_wheel_rows(),
            below=self._effective_keycode,
        )

    def _on_overview_wheel(self, layer: int, index: int) -> None:
        """A wheel-turning cell: select that wheel on that layer and show its turn settings."""
        col = (6, 7)[index] if index in (0, 1) else None
        if col is None:
            return
        self._side_gesture = False
        self.selected_col = col
        if self._has_custom_fw and self.wheel_target() == "press":
            self.wheel_target_buttons["cw"].setChecked(True)  # picks now change the turning
        self.show_page("buttons")
        if layer != self.current_layer:
            self.layer_combo.setCurrentIndex(layer)
        else:
            self._refresh_canvas_and_summary()
        if not self._has_custom_fw:
            self._jump_to_wheel_settings_tab()

    def _on_overview_cell(self, layer: int, col: int) -> None:
        """Select that button on that layer and open where its action is set up."""
        self._side_gesture = False
        self.selected_col = col
        if self.model.model_id == "aplus" and col in (6, 7) and self._has_custom_fw:
            self.wheel_target_buttons["press"].setChecked(True)  # the button row is the press
        if layer != self.current_layer:
            self.layer_combo.setCurrentIndex(layer)  # refreshes through _on_layer_changed
        else:
            self._refresh_canvas_and_summary()
        self._open_editor_for(self.keymap[layer][col])

    def _open_editor_for(self, kc: int) -> str:
        """Show the page that sets up `kc`: tap/hold slot editor, the macro, the Layers page or
        the keyboard. Returns which one (for the tests)."""
        if self._open_taphold_editor_for(kc):
            return "taphold"
        if QK_MACRO <= kc <= QK_MACRO_MAX and (kc - QK_MACRO) < self._macro_count and self.show_page("macros"):
            self.macro_editor.select_slot(kc - QK_MACRO)
            return "macro"
        if self.model.is_gesture_cell(self.selected_col):
            self._show_gesture(self.selected_col - self.model.gesture_cells_col)
        else:
            self.show_page("buttons")
        if 0x4000 <= kc <= 0x52FF:  # layer-tap and the layer keys (TO, MO, DF, TG, OSL, TT)
            self.picker.select("layers")
            return "layers"
        if 0x0004 <= kc <= 0x1FFF and (kc & 0xFF) <= 0xE7:  # a key, maybe with modifiers
            self.picker.select("keyboard")
            return "keyboard"
        return "assign"

    def _set_layer_name(self, idx: int, name: str) -> None:
        name = name.strip()
        stored = self.layer_names_store.get(self.model.model_id, self._names_of)
        default = self._default_layer_name(idx)
        if name and name != layer_short_name(idx, default):
            stored[idx] = name
        else:
            stored.pop(idx, None)  # empty or the default name: back to the default
        self.layer_names_store.set(self.model.model_id, stored, self._names_of)
        self.layer_names[idx] = f"L{idx}: {stored[idx]}" if idx in stored else default
        self.layer_combo.setItemText(idx, self.layer_names[idx])
        self._update_picker_context()
        self._refresh_canvas_and_summary()

    def _rename_layer(self, idx: int) -> None:
        if not (0 <= idx < len(self.layer_names)):
            return
        current = layer_short_name(idx, self.layer_names[idx])
        name, ok = QInputDialog.getText(
            self, "Rename layer", f"Name for layer {idx} (stored in Kloopy; empty = default):", text=current
        )
        if ok:
            self._set_layer_name(idx, name)

    # ---- the user's own names for actions ----------------------------------
    def _in_the_ring(self) -> str:
        """Names and icons are stored at once, but the gesture guide shows what is on the trackball."""
        if self._preview is not None:
            return ""
        return (". The gesture ring shows what is on the trackball: click “Save on trackball” first" if self.pending_items()
                else ". The gesture ring shows it from the next gesture")

    def _icon_stored(self, code: int) -> None:
        self._report(f"The icon for {describe_keycode(code)} is stored{self._in_the_ring()}.", 8000)

    def _set_action_name(self, code: int, name: str, layer: int = -1) -> None:
        """Name a keycode everywhere it is used, or only on one layer; "" removes the name."""
        name = clean_action_name(name)
        if QK_MACRO <= code <= QK_MACRO_MAX:  # the same name as on the Macros page
            self.macro_editor.rename(code - QK_MACRO, name)
            self._on_macros_saved()
            self._report(f"Macro {code - QK_MACRO} is now called “{name}”{self._in_the_ring()}" if name
                         else f"Macro {code - QK_MACRO} has no name any more", 4000)
            return
        if layer >= 0:
            names = dict(self.layer_action_names.get(layer, {}))
            names.pop(code, None)
            if name:
                names[code] = name
            self._save_layer_action_names({layer: names})
            self._report(f"{builtin_description(code)} is now called “{name}” on layer {layer}{self._in_the_ring()}" if name
                         else f"{builtin_description(code)} has no name of its own on layer {layer} any more", 4000)
            return
        names = load_action_names(self.store.base_dir)
        if name:
            names[code] = name
        else:
            names.pop(code, None)
        self._save_action_names(names)
        self._report(f"{builtin_description(code)} is now called “{name}”{self._in_the_ring()}" if name
                     else f"{builtin_description(code)} has its built-in name again", 4000)

    def _save_layer_action_names(self, by_layer: Dict[int, Dict[int, str]]) -> None:
        for layer, names in by_layer.items():
            save_layer_action_names(self.model.model_id, layer, names, self.store.base_dir, self._names_of)
        self.layer_action_names = load_layer_action_names(self.model.model_id, self.store.base_dir, self._names_of)
        self._update_picker_context()
        self._refresh_canvas_and_summary()

    def _save_action_names(self, names: Dict[int, str]) -> None:
        self.action_names_store.set(ACTION_NAMES_KEY, names)
        set_action_names(names)
        self.custom_fw_panel.refresh_action_names()
        self._update_picker_context()
        self._refresh_canvas_and_summary()

    def _import_action_names(self, names: Dict[int, str]) -> None:
        """Add the names a file brings; a name you already gave is kept."""
        mine = load_action_names(self.store.base_dir)
        new = {kc: n for kc, n in names.items() if kc not in mine}
        if new:
            self._save_action_names({**mine, **new})

    def _copy_layer(self, src: int, dst: int) -> None:
        if src == dst or not (0 <= src < len(self.keymap)) or not (0 <= dst < len(self.keymap)):
            return
        ans = QMessageBox.question(
            self, "Copy layer",
            f"Copy {self.layer_names[src]} to {self.layer_names[dst]}, with its wheel turning and names?\n"
            f"This replaces layer {dst} on the trackball (Undo can bring it back).",
        )
        if ans != QMessageBox.StandardButton.Yes or not self._confirm_unsaved("copying the layer"):
            return
        new, moves = self._snapshot(), {src: dst}
        p = new.profile
        p.keymap[dst] = [remap_layer_key(kc, moves) for kc in p.keymap[src]]
        if p.custom_config is not None:
            p.custom_config.wheels.layers[dst] = remap_wheel(p.custom_config.wheels.layers[src], moves)
            long = p.custom_config.long
            if long is not None and max(src, dst) < len(long.keys):
                long.keys[dst] = [remap_layer_key(kc, moves) if kc else 0 for kc in long.keys[src]]
        new.layer_action_names[dst] = {
            remap_layer_key(kc, moves): n for kc, n in new.layer_action_names.get(src, {}).items()}
        self._write_layers(new, f"copy_layer_{src}_to_{dst}", f"Copied layer {src} to layer {dst}")

    def _write_layers(self, new: "TrackballSnapshot", label: str, done: str) -> bool:
        """Back up, then write a snapshot whose layers were rearranged; one Undo step."""
        backup = self._backup_and_push_undo(label)
        if backup is None or not self._write_full_keymap(new.profile.keymap, record_undo=False, status_msg=done):
            return False
        left_out = self._write_profile_parts(replace(new.profile, macros=None, kde_mouse=None))
        self._store_names(new)
        self._refresh_canvas_and_summary()
        self._report(done + (f"; not written: {', '.join(left_out)}" if left_out else "")
                     + f" (backup: {backup.name})", 8000)
        return True

    def _move_layer(self, src: int, dst: int) -> None:
        """Exchange two layers, so nothing is lost; whatever led to a layer still does."""
        n = len(self.keymap)
        if src == dst or not (0 < src < n and 0 < dst < n) or {src, dst} & self.layer_bar.fixed:
            return
        if self._blocked_in_preview("Moving a layer"):
            return
        empty = all(kc == 0x0001 for kc in self.keymap[dst])
        text = (f"Move {self.layer_names[src]} to layer {dst}?" if empty else
                f"Swap {self.layer_names[src]} and {self.layer_names[dst]}? The two change places.")
        ans = QMessageBox.question(
            self, "Move Layer" if empty else "Swap Layers",
            f"{text}\n\nGestures, wheel turning, LED colour and names move along, and every button, gesture or "
            "slot that switches to the layer is changed to its new number. Everything is backed up first; "
            "Undo brings it back.")
        if ans != QMessageBox.StandardButton.Yes or not self._confirm_unsaved("moving the layer"):
            return
        new = self._snapshot()
        shown = {i: self.layer_names[i] for i in (src, dst)}
        swap_layers(new.profile, src, dst)
        moves = {src: dst, dst: src}
        names = {i: v for i, v in new.layer_names.items() if i not in moves}
        for old, target in moves.items():
            short = layer_short_name(old, shown[old])
            if re.fullmatch(r"(Custom|Layer) \d+", short):
                short = re.sub(r"\d+", str(target), short)
            default = self._default_layer_name(target)
            if short != layer_short_name(target, default):
                names[target] = short
        new.layer_names = names
        new.layer_action_names = {
            moves.get(i, i): {remap_layer_key(kc, moves): n for kc, n in own.items()}
            for i, own in new.layer_action_names.items()}
        new.action_names = {remap_layer_key(kc, moves): n for kc, n in new.action_names.items()}
        if self._write_layers(new, f"move_layer_{src}_to_{dst}", f"Moved layer {src} to layer {dst}" if empty else f"Swapped layers {src} and {dst}"):
            self.layer_combo.setCurrentIndex(dst)

    def _save_layer(self, idx: int) -> None:
        """One layer as a layer file in My profiles."""
        name, ok = QInputDialog.getText(
            self, "Save layer", f"Name for layer {idx} in My Profiles:",
            text=layer_short_name(idx, self._profile_to_save("").layer_names[idx]))
        if not ok or not name.strip():
            return
        profile = make_layer_profile(self._profile_to_save(name.strip()), [idx])
        path = self.profile_store.profile_path(profile.name)
        if path.exists() and QMessageBox.question(
            self, "Save layer", f"'{path.stem}' already exists. Replace it?"
        ) != QMessageBox.StandardButton.Yes:
            return
        self.profile_store.save_profile(profile)
        self._refresh_profile_list()
        self._report(f"Saved layer {idx} as '{profile.name}' in My Profiles", 5000)

    def _export_layer(self, idx: int) -> None:
        name = re.sub(r"[^A-Za-z0-9]+", "-", layer_short_name(idx, self.layer_names[idx])).strip("-").lower()
        fn, _ = file_dialogs.save_file(self, "layout", f"Export Layer {idx}",
                                       f"{name or f'layer-{idx}'}-{self.model.model_id}.json",
                                       "Kloopy layer file (*.json)")
        if fn:
            self.save_layout_to_path(Path(fn if fn.endswith(".json") else fn + ".json"), layers=[idx])

    def _activate_layer(self, idx: int) -> None:
        """Switch the trackball itself (also from a preview) to a layer: nothing is stored."""
        if self._blocked_by_flash("Switching the layer", self._flash_writing()):  # it would end the 2 s hold
            return
        client = self._preview.live.client if self._preview is not None else self.custom_fw_panel.client
        try:
            if client is None:
                text = f"{self.model.short_name}: this needs the Kloopy firmware (Build & Flash)."
                ok = False
            else:
                ok = client.go_to_layer(idx)
                text = result_text(ok, self.model.short_name, idx)
        except (HidDeviceError, OSError) as exc:
            ok, text = False, f"{self.model.short_name}: {exc}"
        self._report(text, 10000, level=logging.INFO if ok else logging.WARNING)
        if not ok and self.tray_icon is not None and not self.isActiveWindow():
            self.tray_icon.showMessage("Kloopy", text, QSystemTrayIcon.MessageIcon.Warning, 10000)

    def _load_layer(self, idx: int) -> None:
        """The import window; whatever is chosen there goes into layer `idx`."""
        self._import_into = idx
        try:
            self._open_import_dialog()
        finally:
            self._import_into = None

    def _clear_layer(self, idx: int) -> None:
        if idx <= 0 or idx >= len(self.keymap):
            return
        ans = QMessageBox.question(
            self, "Clear layer",
            f"Set every button of {self.layer_names[idx]} to transparent (▽, does what layer 0 does)?\n"
            "Undo can bring it back.",
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        new = [list(r) for r in self.keymap]
        new[idx] = [0x0001] * len(new[idx])
        self._write_full_keymap(new, status_msg=f"Cleared layer {idx}.")

    # ---- the right-click menu of a button or gesture -----------------------
    def _cell_name(self, col: int) -> str:
        spec = self.model.buttons[col]
        return spec.name if self.model.is_gesture_cell(col) else f"#{col + 1} {spec.name}"

    def _popup_button_menu(self, col: int, pos) -> None:
        old = getattr(self, "_button_menu", None)
        if old is not None:
            old.deleteLater()
        self._button_menu = self.build_button_menu(col)
        self._button_menu.popup(pos)

    def _on_overview_menu(self, layer: int, col: int, pos) -> None:
        if self._preview is not None and self._preview.show_now:
            return  # the table and picture show the trackball: nothing to edit
        self._on_overview_cell(layer, col)
        self._popup_button_menu(col, pos)

    def build_button_menu(self, col: int) -> QMenu:
        layer = self.current_layer
        code = self.keymap[layer][col]
        gesture = self.model.is_gesture_cell(col)

        def label(kc: int, on: int = layer) -> str:
            return self._overview_label(kc, on).replace("&", "&&")

        m = QMenu(self)
        head = m.addAction(f"{self._cell_name(col)}, layer {layer}: {label(code)}" if self.ui_mode == EXPERT
                           else self._basic_title(col))
        head.setEnabled(False)
        m.addSeparator()
        if self.ui_mode != EXPERT:
            self._add_copy_actions(m, col, label)
            self._add_macro_actions(m, layer, col)
            m.addSeparator()
            m.addAction("Nothing", lambda: self._write_single_keycode(layer, col, 0)).setEnabled(code != 0)
            return m
        above = m.addAction("Same on the layers above (transparent)…", lambda: self._clear_above(col))
        # a transparent gesture takes layer 0's action, not the one of the layer below
        above.setEnabled(layer + 1 < len(self.keymap) and code != 0x0001 and not (gesture and layer > 0))
        m.addAction("Copy to other layers…", lambda: self._copy_to_layers(col)).setEnabled(
            code != 0x0001 or bool(self._wheel_side(col)))
        m.addSeparator()
        self._add_copy_actions(m, col, label)
        self._add_macro_actions(m, layer, col)
        m.addSeparator()
        below = m.addAction(TRANSPARENT_LABEL,
                            lambda: self._write_single_keycode(layer, col, 0x0001))
        below.setEnabled(layer > 0 and code != 0x0001)
        m.addAction("Nothing", lambda: self._write_single_keycode(layer, col, 0)).setEnabled(code != 0)
        target = layer_of_key(code)
        if target is not None and target < len(self.keymap) and target != layer:
            m.addSeparator()
            name = layer_short_name(target, self.layer_names[target]).replace("&", "&&")
            m.addAction(f"Show layer {target} · {name}", lambda: self.layer_combo.setCurrentIndex(target))
        return m

    def _add_copy_actions(self, m: QMenu, col: int, label) -> None:
        layer, gesture = self.current_layer, self.model.is_gesture_cell(col)
        code = self.keymap[layer][col]
        m.addAction("Copy action", lambda: setattr(self, "_copied_action", code))
        paste = m.addAction("Paste action" if self._copied_action is None
                            else f"Paste action: {label(self._copied_action)}",
                            lambda: self._write_single_keycode(layer, col, self._copied_action))
        paste.setEnabled(self._copied_action is not None)
        side = self._wheel_side(col)
        if side:
            self._add_turning_actions(m, col)
        swap = submenu(m, "Swap with")
        for other in range(self.model.cols):
            if other != col and self.model.is_gesture_cell(other) == gesture:
                both = "  (pressing and turning)" if side and self._wheel_side(other) else ""
                act = QAction(f"{self._cell_name(other)}: {label(self.keymap[layer][other])}{both}", swap)
                act.triggered.connect(lambda _c=False, o=other: self._swap_buttons(col, o))
                swap.addAction(act)
        swap.setEnabled(bool(swap.actions()))

    def _add_turning_actions(self, m: QMenu, col: int) -> None:
        layer, cfg = self.current_layer, self.custom_fw_panel.collect_config_from_ui()
        turn = wheel_turn(cfg, layer, self._wheel_side(col), base_layer(self.model, cfg))
        m.addAction("Copy turning", lambda: setattr(self, "_copied_turning", turn)).setEnabled(
            turn[0] != WHEEL_MODE_INHERIT)
        copied = self._copied_turning
        paste = m.addAction("Paste turning" if copied is None else
                            f"Paste turning: {self._turning_text(copied)}".replace("&", "&&"),
                            lambda: self._paste_turning(col))
        # copied from a trackball with newer firmware, it may not work on this one
        paste.setEnabled(copied is not None and not any(
            wheel_turn_problem(code, self._fw_has("has_layer_step")) for code in copied[1:]))

    def _turning_text(self, turn: Tuple[int, int, int]) -> str:
        cfg = CustomFwConfig()
        wl = cfg.wheels.layers[0]
        wl.left_mode, wl.left_cw, wl.left_ccw = turn
        return describe_wheel_turn(cfg, 0, is_right_wheel=False,
                                   layer_names={0: self.layer_action_names.get(self.current_layer, {})})[0]

    def _invert_note(self, cfg) -> str:
        """For turning that goes from one wheel to the other."""
        return ("" if cfg.wheels.invert_left == cfg.wheels.invert_right else
                " “Invert” stays with each wheel, so the direction may be reversed.")

    def _paste_turning(self, col: int) -> None:
        """One setting on one layer: like any other edit, it waits for Save if that is set."""
        side, layer = self._wheel_side(col), self.current_layer
        cfg = self.custom_fw_panel.collect_config_from_ui()
        text = self._turning_text(self._copied_turning)
        if wheel_turn(cfg, layer, side, base_layer(self.model, cfg)) == self._copied_turning:
            self._report(f"Turning the {side} wheel does that already: {text}.", 5000)
            return
        wl = cfg.wheels.layers[layer]
        for attr, value in zip(("mode", "cw", "ccw"), self._copied_turning):
            setattr(wl, f"{side}_{attr}", value)
        if not self._store_wheel_config(cfg):
            return  # it has said why
        self._report(f"Turning the {side} wheel on layer {layer}: {text}."
                     + (" “Invert” is on for this wheel." if getattr(cfg.wheels, f"invert_{side}") else ""), 8000)

    def _swap_wheels(self) -> None:
        """Pressing and turning of the two wheels on the current layer."""
        if not self._confirm_unsaved("swapping the wheels"):
            return
        layer, new = self.current_layer, self._snapshot()
        cfg, row = new.profile.custom_config, new.profile.keymap[layer]
        base = base_layer(self.model, cfg)
        old, wl = copy.deepcopy(cfg.wheels.layers[layer]), cfg.wheels.layers[layer]
        does = {s: wheel_turn(cfg, layer, s, base) for s in ("left", "right")}
        if row[6] == row[7] and does["left"] == does["right"]:
            self._report("The two wheels do the same on this layer.", 5000)
            return
        row[6], row[7] = row[7], row[6]
        for side, other in (("left", "right"), ("right", "left")):
            turn = does[other]
            if getattr(old, f"{other}_mode") == WHEEL_MODE_INHERIT and turn == wheel_turn(cfg, base, side, base):
                setattr(wl, f"{side}_mode", WHEEL_MODE_INHERIT)  # this wheel's base turning is the same: follow it
                continue
            for attr, value in zip(("mode", "cw", "ccw"), turn):
                setattr(wl, f"{side}_{attr}", value)
        done = f"Swapped the two wheels on layer {layer}, pressing and turning."
        follow = [str(i) for i, w in enumerate(cfg.wheels.layers[:len(self.keymap)])
                  if i != base and WHEEL_MODE_INHERIT in (w.left_mode, w.right_mode)]
        if layer == base and follow and does["left"] != does["right"]:
            done += f" Turning changes on layers {', '.join(follow)} too: they are set to “Same as base”."
        self._write_layers(new, f"swap_wheels_layer_{layer}", done + self._invert_note(cfg))

    def _wheel_side(self, col: int) -> str:
        """"left" or "right" for a wheel whose turning can be set, else ""."""
        if not (self._has_custom_fw and self.model.has_wheels):
            return ""
        return {6: "left", 7: "right"}.get(col, "")

    def _wheel_now(self, cfg, col: int, layer: int) -> str:
        """Pressing and turning, for a list of layers."""
        turn, _detail = describe_wheel_turn(cfg, layer, is_right_wheel=col == 7, layer_names=self.layer_action_names)
        return f"{self._overview_label(self.keymap[layer][col], layer)}  ·  turning: {turn}"

    def _pick_layers_for(self, col: int, title: str, intro: str, layers: List[int],
                         now: Optional[Dict[int, str]] = None, lost: Optional[Dict[int, List[int]]] = None) -> List[int]:
        """Tick the layers on which button `col` changes; those that may hurt start unticked.
        now: what to show for each layer; lost: the actions that go there. Default: the button's."""
        rows, ticked = [], []
        for i in layers:
            old = self.keymap[i][col]
            text = self._overview_label(old, i) if now is None else now[i]
            if any(layer_of_key(c) is not None or c in (LAYER_UP, LAYER_DOWN)
                   for c in ([old] if lost is None else lost[i])):
                text += "   ⚠ changes layers: maybe your way back from here"
            elif i in self.layer_bar.fixed:
                text += "   ⚠ the base layer for left-handed use" if i else "   ⚠ the base layer"
            else:
                ticked.append(i)
            rows.append((i, self.layer_names[i], text))
        dlg = LayerPickDialog(self, title, intro, rows, checked=ticked, ok_text="Change", what="Now")
        return dlg.chosen() if dlg.exec() == QDialog.DialogCode.Accepted else []

    def _set_on_layers(self, col: int, layers: List[int], code: int) -> None:
        if layers:
            new = [list(r) for r in self.keymap]
            for i in layers:
                new[i][col] = code
            self._write_full_keymap(
                new, status_msg=f"{self._cell_name(col)}: changed on layer(s) {', '.join(map(str, layers))}.")

    def _change_wheel_on_layers(self, col: int, layers: List[int], presses: Dict[int, int],
                                turns: Dict[int, Tuple[int, int, int]], label: str) -> None:
        """Pressing and turning of one wheel on these layers: one backup, one Undo step."""
        side, new = self._wheel_side(col), self._snapshot()
        for i in layers:
            if i in presses:
                new.profile.keymap[i][col] = presses[i]
            if i in turns:
                wl = new.profile.custom_config.wheels.layers[i]
                for attr, value in zip(("mode", "cw", "ccw"), turns[i]):
                    setattr(wl, f"{side}_{attr}", value)
        self._write_layers(new, label, f"The {side} wheel: changed on layer(s) {', '.join(map(str, layers))}")

    def _wheel_changes(self, col: int, above: bool):
        """(config, presses, turns): what "Copy to other layers", or with `above` "Same on the layers
        above", would change, by layer. Nothing is listed that is the same already."""
        layer, side = self.current_layer, self._wheel_side(col)
        cfg = self.custom_fw_panel.collect_config_from_ui()
        base, code = base_layer(self.model, cfg), self.keymap[layer][col]
        here = wheel_turn(cfg, layer, side, base)
        own = cfg.wheels.layers
        others = [i for i in range(layer + 1 if above else 0, len(self.keymap)) if i != layer]
        if above:
            presses = {i: 0x0001 for i in others if self.keymap[i][col] != 0x0001}
            turns = {}
            if here == wheel_turn(cfg, base, side, base):  # else "same as base" wouldn't be "same as here"
                turns = {i: (WHEEL_MODE_INHERIT, getattr(own[i], f"{side}_cw"), getattr(own[i], f"{side}_ccw"))
                         for i in others if i != base and getattr(own[i], f"{side}_mode") != WHEEL_MODE_INHERIT}
            return cfg, presses, turns
        # a transparent press is no action to copy: the presses stay as they are
        presses = {} if code == 0x0001 else {i: code for i in others if self.keymap[i][col] != code}
        mine = tuple(getattr(own[layer], f"{side}_{a}") for a in ("mode", "cw", "ccw"))
        # the base layer can't be "same as base", but then it does the same already
        turns = {i: mine for i in others if wheel_turn(cfg, i, side, base) != here}
        return cfg, presses, turns

    def _copy_wheel(self, col: int, above: bool = False) -> None:
        title = "Same on the layers above" if above else "Copy to other layers"
        side, layer = self._wheel_side(col), self.current_layer

        def changes():
            cfg, presses, turns = self._wheel_changes(col, above)
            if not presses and not turns:
                self._report(f"The {side} wheel is the same on every layer{' above' if above else ''}.", 5000)
            return cfg, presses, turns
        cfg, presses, turns = changes()
        if not presses and not turns:
            return
        # first, because the answer may drop the edits that would be copied
        if not self._confirm_unsaved("changing the wheel on other layers"):
            return
        cfg, presses, turns = changes()
        layers = sorted({*presses, *turns})
        if not layers:
            return
        press = self._overview_label(self.keymap[layer][col], layer)
        turn, _detail = describe_wheel_turn(cfg, layer, is_right_wheel=col == 7, layer_names=self.layer_action_names)
        base = base_layer(self.model, cfg)
        same_as_base = wheel_turn(cfg, layer, side, base) == wheel_turn(cfg, base, side, base)
        if above:
            intro = (f"Pressing the {side} wheel becomes transparent (▽) on the ticked layers, so it does there what "
                     f"it does here: {press}.")
            if layer > 0:
                intro += (f"\nThat works while layer {layer} is on too; otherwise it does what it does on the next "
                          "layer below that is on, usually layer 0.")
            intro += (f"\nTurning it becomes “Same as base”: {turn}." if same_as_base else
                      "\nTurning it stays as it is: a layer can only take over the base layer's turning. "
                      "“Copy to other layers…” copies it.")
        else:
            intro = f"The {side} wheel does on the ticked layers what it does here.\n"
            intro += ("Pressing: transparent here, so pressing it stays as it is on every layer.\n"
                      if self.keymap[layer][col] == 0x0001 else f"Pressing: {press}\n")
            intro += f"Turning: {turn}"
        intro += "\nScroll speed, tick size, dead zone and Invert are the same on all layers anyway."
        lost = {i: ([self.keymap[i][col]] if i in presses else [])
                + (list(wheel_turn(cfg, i, side, base)[1:]) if i in turns else [])
                for i in layers}
        chosen = self._pick_layers_for(col, title, intro, layers,
                                       now={i: self._wheel_now(cfg, col, i) for i in layers}, lost=lost)
        if chosen:
            self._change_wheel_on_layers(col, chosen, presses, turns, f"{side}_wheel_on_layers")

    def _clear_above(self, col: int) -> None:
        if self._wheel_side(col):
            self._copy_wheel(col, above=True)
            return
        layer = self.current_layer
        layers = [i for i in range(layer + 1, len(self.keymap)) if self.keymap[i][col] != 0x0001]
        if not layers:
            self._report(f"{self._cell_name(col)} is already transparent on every layer above.", 5000)
            return
        intro = (f"{self._cell_name(col)} becomes transparent (▽) on the ticked layers, so it does there what it "
                 f"does here: {self._overview_label(self.keymap[layer][col], layer)}.")
        if layer > 0:
            intro += (f"\nThat works while layer {layer} is on too; otherwise the button does what it does on "
                      "the next layer below that is on, usually layer 0.")
        self._set_on_layers(col, self._pick_layers_for(
            col, "Same on the layers above", intro, layers), 0x0001)

    def _copy_to_layers(self, col: int) -> None:
        if self._wheel_side(col):
            self._copy_wheel(col)
            return
        code = self.keymap[self.current_layer][col]
        layers = [i for i, row in enumerate(self.keymap) if i != self.current_layer and row[col] != code]
        if not layers:
            self._report(f"{self._cell_name(col)} is the same on every layer.", 5000)
            return
        self._set_on_layers(col, self._pick_layers_for(
            col, "Copy to other layers",
            f"{self._cell_name(col)} becomes {self._overview_label(code, self.current_layer)} on the ticked layers.",
            layers), code)

    def _swap_buttons(self, a: int, b: int) -> None:
        if self._wheel_side(a) and self._wheel_side(b):
            self._swap_wheels()
            return
        new, layer = [list(r) for r in self.keymap], self.current_layer
        does = {c: self._effective_keycode(layer, c)[0] for c in (a, b)}
        for c, other in ((a, b), (b, a)):  # what one sees moves, also where it comes from a lower layer
            new[layer][c] = 0x0001
            if not layer or key_in_effect(new, layer, c, self._base_layer())[0] != does[other]:
                new[layer][c] = does[other]
        self._write_full_keymap(new, status_msg=f"Swapped {self._cell_name(a)} and {self._cell_name(b)} "
                                                f"on layer {self.current_layer}.")

    def _on_buttons_swapped(self, a: int, b: int) -> None:
        """One button was dragged onto another, or one gesture of this layer."""
        if self._preview is not None and self._preview.show_now:
            self._report("The picture shows the trackball as it is now: nothing to change here.", 5000)
            return
        if not self.model.is_gesture_cell(b):
            self._side_gesture = False
        self.selected_col = b
        self._swap_buttons(a, b)
        self._refresh_canvas_and_summary()

    def _on_keycode_dropped(self, col: int, code: int) -> None:
        """An action dragged onto a button in the picture: from the Assign pane, a list or the gesture wheel."""
        self._side_gesture = False
        self.selected_col = col
        self._refresh_canvas_and_summary()
        if self.page != "buttons":  # what turning a wheel does is only seen and chosen there
            self._write_single_keycode(self.current_layer, col, code)
            self.picker.note_recent(code)
            return
        self._apply_keycode_to_selected(code)

    def _leds_editable(self) -> bool:
        return bool(self.model.has_leds and self._has_custom_fw and getattr(self.custom_fw_panel, "_has_leds", False))

    def _update_ball_action(self) -> None:
        if self._leds_editable():
            self.canvas.set_ball_action(True, f"Click to choose the LED colour for layer {self.current_layer}")
        elif self.model.has_leds:
            self.canvas.set_ball_action(False, "LED colours need the Kloopy firmware (Build && Flash)")
        else:
            self.canvas.set_ball_action(False, f"The {html.escape(self.model.short_name)} has no LEDs")

    def _on_ball_clicked(self) -> None:
        if not self._leds_editable():
            self._update_ball_action()
            self.statusBar().showMessage(self.canvas._ball_hint.replace("&&", "&"), 6000)
            return
        if self.custom_fw_panel.edit_layer_color(self.current_layer, self):
            self._settle_settings()

    def _taphold_detail(self, kc: int) -> str:
        """Extra line for a button that runs a tap/hold slot."""
        slots = self._taphold_slots()
        i = kc - 0x7E4F
        if not (0 <= i < len(slots)):
            return ""
        text = taphold_summary(slots[i]) or "empty: set it up on the Tap / Hold page"
        return f"<br><b>Slot {i + 1}:</b> {html.escape(text)}"

    def _fw_has(self, feature: str) -> bool:
        """A capability the connected firmware reports, by its LiveTelemetry property."""
        tel = getattr(self.custom_fw_panel, "telemetry", None) if self._has_custom_fw else None
        return bool(tel is not None and getattr(tel, feature))

    def _update_picker_context(self) -> None:
        names = {i: taphold_summary(s) for i, s in enumerate(self._taphold_slots()) if not s.empty}
        self.picker.set_context(
            self.model,
            has_custom_fw=self._has_custom_fw,
            layer_names=self.layer_names,
            has_ball_keys=self._fw_has("has_ball_keys"),
            has_more=self._fw_has("has_more"),
            has_modes=self._fw_has("has_modes"),
            has_layer_step=self._fw_has("has_layer_step"),
            macro_count=self._macro_count,
            macro_names=self.macro_editor.titles(),
            taphold_names=names,
            layer_action_names=self.layer_action_names,
        )

    def _on_taphold_edited(self) -> None:
        self._update_picker_context()
        self._refresh_canvas_and_summary()

    def _pick_keycode_dialog(self, title: str) -> Optional[int]:
        """The Assign list in a dialog (tap/hold slot editor); returns the chosen keycode."""
        dlg = QDialog(self)
        dlg.setWindowTitle(title)
        dlg.resize(720, 560)
        lay = QVBoxLayout(dlg)
        picker = KeyPickerWidget(recent_path=self.store.base_dir / "recent_keycodes.json")
        picker.set_layout_key(self.picker.keyboard.view.layout_key)
        picker.set_context(
            self.model,
            has_custom_fw=self._has_custom_fw,
            layer_names=self.layer_names,
            has_ball_keys=self._fw_has("has_ball_keys"),
            has_more=self._fw_has("has_more"),
            has_modes=self._fw_has("has_modes"),
            has_layer_step=self._fw_has("has_layer_step"),
            macro_count=self._macro_count,
            macro_names=self.macro_editor.names(),
        )
        chosen: List[int] = []
        picker.keycodeChosen.connect(lambda kc: (chosen.append(kc), dlg.accept()))
        lay.addWidget(picker)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(dlg.reject)
        lay.addWidget(cancel, alignment=Qt.AlignmentFlag.AlignRight)
        dlg.exec()
        return chosen[0] if chosen else None

    def _refresh_canvas_and_summary(self) -> None:
        overrides = {QK_MACRO + i: f"M{i}\n{t}" for i, t in self.macro_editor.titles().items()}
        overrides.update(
            {0x7E4F + i: taphold_button_label(i, s) for i, s in enumerate(self._taphold_slots())}
        )
        self.canvas.set_label_overrides(overrides)
        self._update_pending_bar()
        self._look_timer.start()
        self._update_accel_hints()
        self._update_expert_note()
        self._update_ball_action()
        self._refresh_layer_bar()
        self._refresh_basic()
        dock = getattr(self, "overview_dock", None)
        if dock is not None and dock.isVisible():
            self._refresh_overview()
        row = self.keymap[self.current_layer]
        is_aplus = self.model.model_id == "aplus"
        ext_cfg = self.custom_fw_panel.cfg if (is_aplus and self._has_custom_fw) else None

        if is_aplus:
            l_short, _ = describe_wheel_turn(ext_cfg, self.current_layer, is_right_wheel=False,
                                             layer_names=self.layer_action_names)
            r_short, _ = describe_wheel_turn(ext_cfg, self.current_layer, is_right_wheel=True,
                                             layer_names=self.layer_action_names)
            self.canvas.set_wheel_turn_labels(l_short, r_short, (
                turn_inherited(ext_cfg, self.current_layer, False), turn_inherited(ext_cfg, self.current_layer, True)))

        self._show_layer_on_canvas(self.keymap, self.layer_action_names, self._base_layer())
        if self._side_gesture:
            self.canvas.clear_selected()
        else:
            self.canvas.set_selected_col(self.selected_col)
        self.picker.set_tap_only(self.gesture_chosen,
                                 wheel_turn=not self.gesture_chosen and self.wheel_target() != "press")
        if self.model.gesture_cells_col >= 0:
            self._show_layer_gestures(self.keymap, self.layer_action_names)
        self._show_side_wheel()
        target = self.wheel_target()
        if self.gesture_chosen:
            self.picker.set_current_code(self.custom_fw_panel.gesture_code(), self.current_layer)
        elif target == "press":
            self.picker.set_current_code(row[self.selected_col], self.current_layer)
        else:
            wl = self.custom_fw_panel.cfg.wheels.layers[self.current_layer]
            side = "right" if self.selected_col == 7 else "left"
            self.picker.set_current_code(getattr(wl, f"{side}_{target}"), self.current_layer)

        spec = self.model.buttons[self.selected_col]
        kc = row[self.selected_col]
        own = self.layer_action_names.get(self.current_layer)
        says = html.escape(self._transparent_text(self.current_layer, self.selected_col, self.ui_mode == EXPERT)
                           or describe_keycode(kc, own))
        does = self._effective_keycode(self.current_layer, self.selected_col)[0]
        is_wheel_btn = is_aplus and self.selected_col in (6, 7)

        if is_wheel_btn:
            is_right = self.selected_col == 7
            _, turn_detail = describe_wheel_turn(ext_cfg, self.current_layer, is_right_wheel=is_right,
                                                 layer_names=self.layer_action_names)
            turn_detail = html.escape(turn_detail)
            kde_sf = (
                f" • KDE Scroll Speed: {self.kde_mouse_settings.scroll_factor:.2f}×"
                if self.kde_mouse.available
                else ""
            )
            self.selection_summary.setText(
                f"<b>Selected:</b> #{spec.col + 1} {spec.name}<br>"
                f"<b>Pressing it:</b> {says}"
                if self.ui_mode != EXPERT else
                f"<b>Selected:</b> #{spec.col + 1} {spec.name} ({spec.position}, matrix 0,{spec.col})<br>"
                f"<b>Press (L{self.current_layer}):</b> {says} "
                f"— <code>{format_keycode(kc)}</code> (<code>0x{kc:04X}</code>)"
            )
            self._populate_wheel_context_box(is_right, turn_detail, kde_sf if self.ui_mode == EXPERT else "")
            self.wheel_context_box.setVisible(True)
        else:
            self.selection_summary.setText(
                f"<b>Selected:</b> #{spec.col + 1} {spec.name}<br><b>Does:</b> {says}"
                + self._taphold_detail(does) + self._macro_detail(does)
                if self.ui_mode != EXPERT else
                f"<b>Selected:</b> #{spec.col + 1} {spec.name} ({spec.position}, matrix 0,{spec.col})<br>"
                f"<b>Layer {self.current_layer}:</b> {says} "
                f"— <code>{format_keycode(kc)}</code> (<code>0x{kc:04X}</code>)"
                + self._taphold_detail(does)
                + self._macro_detail(does)
            )
            self.wheel_context_box.setVisible(False)
        if self._side_gesture:
            self.selection_summary.setText(
                f"<b>Selected:</b> gesture {html.escape(self.custom_fw_panel.lbl_gest_pick.text())}")
            self.wheel_context_box.setVisible(False)
        self._show_macro_buttons()
        self._refresh_preview()

        self._sync_all_shortcut_fields_from_keycode(kc)

    def _populate_wheel_context_box(self, is_right: bool, turn_detail: str, speed: str = "") -> None:
        wheel_title = "#8 Right Scroll Wheel" if is_right else "#7 Left Scroll Wheel"
        self.wheel_context_box.setTitle(f"{wheel_title} — Turning (Layer {self.current_layer})")

        # basic mode: no key codes; the picture says what the wheel does, and the choice is marked
        self.lbl_wheel_ctx_info.setVisible(self.ui_mode == EXPERT or not self._has_custom_fw)
        if self._has_custom_fw:
            self.wheel_ctx_custom_widget.setVisible(True)
            self.wheel_ctx_stock_widget.setVisible(False)
            self._rebuild_wheel_presets()
            cfg = self.custom_fw_panel.cfg
            wl = cfg.wheels.layers[self.current_layer]
            mode = wl.right_mode if is_right else wl.left_mode
            cw = wl.right_cw if is_right else wl.left_cw
            ccw = wl.right_ccw if is_right else wl.left_ccw
            inv = cfg.wheels.invert_right if is_right else cfg.wheels.invert_left
            div_info = (
                f"Vert divisor {cfg.wheels.vert_speed_div} • "
                f"Horiz divisor {cfg.wheels.horiz_speed_div} • "
                f"Tick {cfg.wheels.keycode_tick_size}"
            )
            self.lbl_wheel_ctx_info.setText(f"Active: <b>{turn_detail}</b><br><small>{div_info}{speed}</small>")

            self._syncing_wheel_ctx = True
            try:
                self.cmb_ctx_wheel_mode.setCurrentIndex(mode)
                self.chk_ctx_wheel_invert.setChecked(inv)
                self.edt_ctx_wheel_cw.setText(format_keycode(cw))
                self.edt_ctx_wheel_ccw.setText(format_keycode(ccw))
                self.wheel_ctx_keys_row.setVisible(mode == WHEEL_MODE_CUSTOM_KEYS)
            finally:
                self._syncing_wheel_ctx = False
        else:
            self.wheel_ctx_custom_widget.setVisible(False)
            self.wheel_ctx_stock_widget.setVisible(True)
            kde_info = (
                f"KDE Scroll Speed: <b>{self.kde_mouse_settings.scroll_factor:.2f}×</b> "
                f"({'Natural / Inverted' if self.kde_mouse_settings.natural_scroll else 'Standard direction'})"
                if self.kde_mouse.available
                else "Stock firmware (toggle Scroll vs Arrow keys via Control Layer)"
            )
            self.lbl_wheel_ctx_info.setText(f"Stock Turn: <b>{turn_detail}</b><br>{kde_info}")

    _parts_failed = False  # of the last _write_profile_parts()

    def _push_undo(self, snapshot: "Union[TrackballSnapshot, Callable[[], object], None]" = None) -> None:
        """The button map, a snapshot of everything an import can change, or a function."""
        self._undo_stack.append(snapshot or [list(r) for r in self.keymap])
        if len(self._undo_stack) > 30:
            self._undo_stack.pop(0)
        self.btn_undo.setEnabled(True)

    def _rebase_undo(self, was: List[List[int]], now: List[List[int]]) -> None:
        """The trackball was read again, and buttons were changed elsewhere meanwhile: an older step isn't about
        them, so going back to it leaves them alone."""
        moved = [(li, ci, old, new) for li, (a, b) in enumerate(zip(was, now))
                 for ci, (old, new) in enumerate(zip(a, b)) if old != new]
        for step in self._undo_stack:
            if isinstance(step, list):
                for li, ci, old, new in moved:
                    if li < len(step) and ci < len(step[li]) and step[li][ci] == old:
                        step[li][ci] = new

    def _undo(self) -> None:
        self._settle_settings()  # an edit made just now is the last step
        if not self._undo_stack:
            return
        prev = self._undo_stack.pop()
        self.btn_undo.setEnabled(bool(self._undo_stack))
        if not self._undo_step(prev):  # not possible now: keep the step
            self._push_undo(prev)

    def _undo_step(self, prev) -> bool:
        if callable(prev):
            return prev() is not False
        if isinstance(prev, TrackballSnapshot):
            return self._restore_snapshot(prev)
        return self._write_full_keymap(prev, record_undo=False, hold=True, status_msg="Reverted last change.")

    # ------------------------------------------------------------------
    # Log helpers
    # ------------------------------------------------------------------

    def _log(self, msg: str, level: int = logging.INFO) -> None:
        model = getattr(self, "model", None)
        name = self._own_name or (model.short_name.replace("Ploopy ", "") if model else "")
        get_logger().log(level, msg, extra={"device": name})

    def _report(self, msg: str, timeout: int = 4000, level: int = logging.INFO) -> None:
        if self._preview is not None:
            msg = f"[Preview] {msg}"
        """Show msg in the status bar and keep it in the log."""
        self._log(msg, level)
        self.statusBar().showMessage(msg, timeout)

    def _warn(self, title: str, text: str, *args, **kwargs):
        self._log(f"{title}: {text}", logging.WARNING)
        return QMessageBox.warning(self, title, text, *args, **kwargs)

    WATCH_TICK_MS = 25  # button presses: a quick click lasts well under 100 ms
    WATCH_STATE_EVERY = 8  # modes/layer/DPI every 8th tick (200 ms)

    def _set_watch(self, on: bool) -> None:
        self._watch_last = None
        self._watch_buttons = None
        self._watch_pressed_at = {}
        self._watch_ticks = 0
        if not on:
            self._watch_timer.stop()
            return
        if not (self.device.connected and self._has_custom_fw):
            self._log("Watch trackball needs a connected trackball with the Kloopy firmware.", logging.WARNING)
            self.log_pane.chk_watch.setChecked(False)
            return
        tel = self.custom_fw_panel.telemetry
        if tel is not None and getattr(tel, "build_flags", 0x02) & 0x02 == 0:
            self._log(
                "Button presses can't be shown: this firmware was built without button test "
                "support (Build & Flash option). Modes, layer and DPI are still watched.",
                logging.WARNING,
            )
        self._log("Watching the trackball: button presses, drag scroll, sniper, layer and DPI.")
        self._watch_timer.setInterval(self.WATCH_TICK_MS)
        self._watch_timer.start()

    GESTURE_KEYS = (0x7E44, 0x7E4E, 0x7E57, 0x7E58)  # hold, click or hold, on/off, next flick

    def _gesture_trigger_text(self, layer: int) -> str:
        """Which buttons start gestures with `layer` on top, for the gesture panel."""
        def key(c: int) -> int:
            return self._effective_keycode(layer, c)[0]

        cols = [c for c in range(self.model.real_cols) if key(c) in self.GESTURE_KEYS]
        if not cols:
            return "No gesture button on this layer: assign Mouse Gestures to a button"
        names = ", ".join(f"#{c + 1} {self.model.buttons[c].name}" for c in cols)
        if all(key(c) in (0x7E57, 0x7E58) for c in cols):  # on/off, next flick
            return f"Press {names}, then flick the ball"
        return f"Hold {names} and move the ball"

    def _effective_keycode(self, layer: int, col: int) -> Tuple[int, int]:
        """(keycode, its layer) of a press on `col` with `layer` on top (transparent keys fall through)."""
        return key_in_effect(self.keymap, layer, col, self._base_layer())

    def _base_layer(self) -> int:
        return base_layer(self.model, self._layer_key_cfg())

    def _transparent_text(self, layer: int, col: int, expert: bool = True) -> str:
        """What a transparent button does, in words; "" for one with its own action."""
        if self.keymap[layer][col] != KC_TRNS:
            return ""
        if layer == 0:
            return "Transparent: nothing lies below layer 0, so it does nothing"
        code, src = self._effective_keycode(layer, col)
        names = self.layer_action_names.get(src)
        does = (describe_keycode(code, names) if expert else self._macro_name(code) or basic_name(code, names))
        return f"Transparent: does what layer {src} has here, {does}"

    def _watch_tick(self) -> None:
        try:
            if self._watch_ticks % self.WATCH_STATE_EVERY == 0:
                tel = CustomChannelClient(self.device.xfer).probe_telemetry()
                for change in watch_changes(self._watch_last, tel):
                    self._log(change)
                self._watch_last = tel
            self._watch_ticks += 1
            buttons = self.device.get_matrix_state()
        except (HidDeviceError, OSError) as exc:
            self._log(f"Stopped watching: {exc}", logging.WARNING)
            self.log_pane.chk_watch.setChecked(False)
            return
        prev = self._watch_buttons
        self._watch_buttons = buttons
        if prev is None:
            return
        now = time.monotonic()
        active = self._watch_last.active_layer if self._watch_last is not None else self.current_layer
        for col, (was, is_) in enumerate(zip(prev, buttons)):
            if is_ and not was:
                self._watch_pressed_at[col] = now
                kc, layer = self._effective_keycode(active, col)
                name = self.model.buttons[col].name
                self._log(f"#{col + 1} {name} pressed → {describe_keycode(kc)} [{format_keycode(kc)}] (L{layer})")
            elif was and not is_:
                held = now - self._watch_pressed_at.pop(col, now)
                self._log(f"#{col + 1} released after {held * 1000:.0f} ms")

    def _write_single_keycode(self, layer: int, col: int, kc: int) -> None:
        problem = gesture_tap_problem(kc) if self.model.is_gesture_cell(col) else None
        if problem:
            self._report(f"{self.model.buttons[col].name}: a gesture only taps its action, so "
                         f"{describe_keycode(kc)} won't work there ({problem}).", 8000)
            return
        self._push_undo()
        old = self.keymap[layer][col]
        self.keymap[layer][col] = kc & 0xFFFF
        btn_name = self.model.buttons[col].name
        if self._holding():
            self._report(f"L{layer} #{col + 1} {btn_name}: {describe_keycode(kc)} waits for Save.", 4000)
        elif self.device.connected or isinstance(self.device, PloopyDevice):
            try:
                self.device.set_keycode(layer, col, kc)
                self._saved_keymap[layer][col] = kc & 0xFFFF
                self._report(
                    f"Saved: {self._basic_cell(col)} is now “{self._macro_name(kc) or basic_name(kc)}”." if self.ui_mode != EXPERT else
                    f"L{layer} #{col + 1} {btn_name}: {describe_keycode(old)} → "
                    f"{describe_keycode(kc)} [{format_keycode(kc)}]",
                    4000,
                )
            except HidDeviceError as exc:
                try:  # show what the trackball has
                    old = self.device.get_keycode(layer, col)
                except HidDeviceError:
                    pass
                self.keymap[layer][col] = self._saved_keymap[layer][col] = old
                self._warn("HID Write Error", str(exc))
                if not self.device.connected:
                    self.status_badge.setText("Disconnected")
        else:
            self._report(
                f"Offline preview updated: L{layer} #{col + 1} {btn_name} -> {format_keycode(kc)}",
                4000,
            )
        self._refresh_canvas_and_summary()

    def _write_full_keymap(
        self, new_keymap: List[List[int]], record_undo: bool = True, status_msg: str = "Button map written.",
        hold: Optional[bool] = None,
    ) -> bool:
        """Returns False when the trackball didn't take it (the user has seen a warning).
        hold: may wait for Save (saving.py). The default: an edit with its own undo step may, the
        parts of an import or an Undo of one are written now."""
        if record_undo:
            self._push_undo()
        cols = self.model.cols
        before = [list(r) for r in self.keymap]
        # what the new one doesn't have stays: more layers, or the gesture cells of newer firmware
        self.keymap = [[*new[:cols], *old[len(new):]] for new, old in zip(new_keymap, before)]
        self.keymap += [list(r) for r in before[len(self.keymap):]]
        changed = sum(
            1 for li, row in enumerate(self.keymap) for ci, kc in enumerate(row)
            if li >= len(before) or ci >= len(before[li]) or before[li][ci] != kc
        )
        if self._holding() and (record_undo if hold is None else hold):
            self._refresh_canvas_and_summary()
            self._report(status_msg, 5000)
            return True
        if changed:
            self._log(f"Showing the button map: {changed} button(s) differ." if self._preview is not None
                      else f"Writing the button map: {changed} button(s) changed.")
        if self.device.connected or isinstance(self.device, PloopyDevice):  # gone: say so
            try:
                self.device.set_keymap(self.keymap)
            except HidDeviceError as exc:
                self.keymap = before
                try:  # a part may have been written
                    self._saved_keymap = self.device.get_keymap()
                    if not self._holding():
                        self.keymap = [list(r) for r in self._saved_keymap]
                except HidDeviceError:
                    pass
                self._refresh_canvas_and_summary()
                self._warn("HID Write Error", str(exc))
                if not self.device.connected:
                    self.status_badge.setText("Disconnected")
                return False
        self._saved_keymap = [list(r) for r in self.keymap]
        self._refresh_canvas_and_summary()
        self._report(status_msg, 5000)
        return True

    # ------------------------------------------------------------------
    # Slots & Actions
    # ------------------------------------------------------------------

    def _on_layer_changed(self, index: int) -> None:
        if 0 <= index < len(self.keymap):
            self.current_layer = index
            self.custom_fw_panel.sync_selected_layer(index)
            self._refresh_canvas_and_summary()

    def _on_button_selected(self, col: int) -> None:
        if self.model.is_gesture_cell(col):
            self._show_gesture(col - self.model.gesture_cells_col)
            return
        self._side_gesture = False
        self.selected_col = col
        if self.page in ("changes", "gestures"):
            self.show_page("buttons")
        self._refresh_canvas_and_summary()
        self._open_taphold_editor_for(self.keymap[self.current_layer][col])

    def _apply_keycode_to_selected(self, kc: int) -> None:
        if self.gesture_chosen:
            self.custom_fw_panel.set_gesture(self.custom_fw_panel.selected_gesture, kc)
            self.picker.note_recent(kc)
            self._refresh_canvas_and_summary()
            return
        target = self.wheel_target()
        if target in ("cw", "ccw"):
            problem = wheel_turn_problem(kc, self._fw_has("has_layer_step"))
            if problem:  # from a field for key codes; the list doesn't offer it
                self._report(f"Not changed: {describe_keycode(kc)} doesn't work when a wheel turns ({problem}).")
                return
            self._set_wheel_turn(WHEEL_MODE_CUSTOM_KEYS, **{target: kc})
            self.picker.note_recent(kc)
            return
        self._write_single_keycode(self.current_layer, self.selected_col, kc)
        self.picker.note_recent(kc)
        self._open_taphold_editor_for(kc)

    def _open_taphold_editor_for(self, kc: int) -> bool:
        """A button with a tap/hold slot: show that slot on the Tap / Hold page."""
        slot = kc - 0x7E4F
        if not (0 <= slot < len(self._taphold_slots())) or not self.show_page("taphold"):
            return False  # not a slot, or basic mode
        self.custom_fw_panel.show_taphold_slot(slot)
        return True

    def _builder_keycode(self) -> int:
        mods = 0
        if self.chk_mod_ctrl.isChecked():
            mods |= QK_LCTL
        if self.chk_mod_shift.isChecked():
            mods |= QK_LSFT
        if self.chk_mod_alt.isChecked():
            mods |= QK_LALT
        if self.chk_mod_meta.isChecked():
            mods |= QK_LGUI
        basic = int(self.builder_key_combo.currentData() or 0x0004)
        return mods | basic

    def _set_builder_widgets_for_keycode(self, kc: int) -> None:
        kc &= 0xFFFF
        if 0x0004 <= kc <= 0x1FFF:
            basic = kc & 0x00FF
            idx = self.builder_key_combo.findData(basic)
            if idx >= 0:
                mods = kc & 0x0F00
                self.chk_mod_ctrl.setChecked(bool(mods & QK_LCTL))
                self.chk_mod_shift.setChecked(bool(mods & QK_LSFT))
                self.chk_mod_alt.setChecked(bool(mods & QK_LALT))
                self.chk_mod_meta.setChecked(bool(mods & QK_LGUI))
                self.builder_key_combo.setCurrentIndex(idx)
                self._render_builder_preview(kc)
                return

        self.chk_mod_ctrl.setChecked(False)
        self.chk_mod_shift.setChecked(False)
        self.chk_mod_alt.setChecked(False)
        self.chk_mod_meta.setChecked(False)
        self.builder_preview.setText(
            f"<b>Assigned:</b> {html.escape(describe_keycode(kc))} — "
            f"<code>{format_keycode(kc)}</code> (<code>0x{kc:04X}</code>)"
        )

    def _sync_all_shortcut_fields_from_keycode(
        self, kc: int, skip_human: bool = False, skip_raw: bool = False
    ) -> None:
        """Keep Shortcut Builder, Human Shortcut field, and Raw QMK field in sync."""
        self._syncing_shortcut_fields = True
        try:
            self._set_builder_widgets_for_keycode(kc)
            if not skip_human:
                human = format_human_shortcut(kc)
                if human is not None:
                    self.human_input.setText(human)
                elif 0x0004 <= kc <= 0x00FF and self.builder_key_combo.findData(kc) >= 0:
                    lbl = describe_keycode(kc)
                    self.human_input.setText(format_keycode(kc) if lbl.isdigit() else lbl)
                else:
                    self.human_input.setText("")
            if not skip_raw:
                self.raw_input.setText(format_keycode(kc))
        finally:
            self._syncing_shortcut_fields = False

    def _render_builder_preview(self, kc: int) -> None:
        human = format_human_shortcut(kc)
        disp = f"{human} → " if human else ""
        self.builder_preview.setText(
            f"<b>Preview:</b> {disp}<code>{format_keycode(kc)}</code> (<code>0x{kc:04X}</code>)"
        )

    def _update_builder_preview(self) -> None:
        kc = self._builder_keycode()
        self._render_builder_preview(kc)
        if not self._syncing_shortcut_fields and hasattr(self, "raw_input"):
            self._syncing_shortcut_fields = True
            try:
                human = format_human_shortcut(kc)
                lbl = describe_keycode(kc)
                self.human_input.setText(
                    human if human is not None else (format_keycode(kc) if lbl.isdigit() else lbl)
                )
                self.raw_input.setText(format_keycode(kc))
            finally:
                self._syncing_shortcut_fields = False

    def _on_human_text_edited(self, text: str) -> None:
        if self._syncing_shortcut_fields:
            return
        try:
            kc = parse_keycode(text)
        except ValueError:
            return
        self._sync_all_shortcut_fields_from_keycode(kc, skip_human=True, skip_raw=False)

    def _on_raw_text_edited(self, text: str) -> None:
        if self._syncing_shortcut_fields:
            return
        try:
            kc = parse_keycode(text)
        except ValueError:
            return
        self._sync_all_shortcut_fields_from_keycode(kc, skip_human=False, skip_raw=True)

    def _apply_human_input(self) -> None:
        try:
            kc = parse_keycode(self.human_input.text())
        except ValueError as exc:
            self._warn("Invalid Shortcut", str(exc))
            return
        self._apply_keycode_to_selected(kc)

    def _apply_builder_shortcut(self) -> None:
        self._apply_keycode_to_selected(self._builder_keycode())

    def _update_raw_preview(self, text: str) -> None:
        try:
            kc = parse_keycode(text)
            self.raw_preview.setText(
                f"Valid: {describe_keycode(kc)} — {format_keycode(kc)} (0x{kc:04X})"
            )
        except ValueError as exc:
            self.raw_preview.setText(f"Invalid: {exc}")

    def _apply_raw_input(self) -> None:
        try:
            kc = parse_keycode(self.raw_input.text())
        except ValueError as exc:
            self._warn("Invalid QMK Keycode", str(exc))
            return
        self._apply_keycode_to_selected(kc)

    def _run_kde_layer3_wizard(self) -> None:
        base = base_layer(self.model, self._layer_key_cfg())
        dlg = KdeLayer3Dialog(model=self.model, parent=self, left=self._is_left(), base=base)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        trig_kc = dlg.selected_trigger_keycode()
        layer_idx = self.model.kde_layer_index
        trig_col = dlg.trigger_col
        backup_path = self._save_backup_or_warn(self._snapshot().profile, f"pre_kde_layer{layer_idx}")
        if backup_path is None:
            return

        updated = [list(r) for r in self.keymap]
        updated[base][trig_col] = trig_kc
        if layer_idx < len(updated):
            updated[layer_idx][:len(dlg.preset)] = dlg.preset

        self._write_full_keymap(
            updated,
            record_undo=True,
            status_msg=(
                f"Applied KDE Layer {layer_idx} ({format_keycode(trig_kc)} on "
                f"#{trig_col + 1} {self.model.buttons[trig_col].name}). "
                f"Backup saved to {backup_path.name}"
            ),
        )
        if layer_idx < self.layer_combo.count():
            self.layer_combo.setCurrentIndex(layer_idx)

    # ------------------------------------------------------------------
    # KDE Mouse (KWin D-Bus) Sync
    # ------------------------------------------------------------------

    def refresh_kde_mouse(self) -> None:
        if not self._kde_mouse_supported and not isinstance(self.kde_mouse, MockKdeMouseBackend):
            return  # no KWin here (and maybe no QtDBus): the tab is hidden anyway
        try:
            cap = self.kde_mouse.discover(model=self.model)
            settings = self.kde_mouse.read_settings()
        except KdeMouseError as exc:
            self.kde_mouse_status.setText(f"Unavailable: {exc}")
            for w in self._kde_mouse_controls:
                w.setEnabled(False)
            return

        self.kde_mouse_settings = settings
        self.kde_mouse_status.setText(
            f"KWin Device: {cap.name} ({cap.sys_name}, {cap.vendor:04x}:{cap.product:04x})"
        )
        for w in self._kde_mouse_controls:
            w.setEnabled(True)
        self._populate_kde_mouse_ui(settings)
        self._update_accel_hints()

    def _populate_kde_mouse_ui(self, s: KdeMouseSettings) -> None:
        self._syncing_kde_ui = True
        try:
            self.spn_scroll_factor.setValue(s.scroll_factor)
            self.sld_scroll_factor.setValue(scroll_factor_to_slider(s.scroll_factor))
            self.chk_natural_scroll.setChecked(s.natural_scroll)
            self.spn_ptr_accel.setValue(s.pointer_acceleration)
            self.sld_ptr_accel.setValue(int(round(s.pointer_acceleration * 100)))
            self.rb_accel_flat.setChecked(s.flat_acceleration)
            self.rb_accel_adaptive.setChecked(not s.flat_acceleration)
            self.chk_middle_emu.setChecked(s.middle_emulation)
            self.chk_left_handed.setChecked(s.left_handed)
        finally:
            self._syncing_kde_ui = False

    def _collect_kde_mouse_ui(self) -> KdeMouseSettings:
        return KdeMouseSettings(
            scroll_factor=float(self.spn_scroll_factor.value()),
            natural_scroll=self.chk_natural_scroll.isChecked(),
            pointer_acceleration=float(self.spn_ptr_accel.value()),
            flat_acceleration=self.rb_accel_flat.isChecked(),
            middle_emulation=self.chk_middle_emu.isChecked(),
            left_handed=self.chk_left_handed.isChecked(),
        )

    def _on_scroll_slider_changed(self, pos: int) -> None:
        if self._syncing_kde_ui:
            return
        self._syncing_kde_ui = True
        self.spn_scroll_factor.setValue(slider_to_scroll_factor(pos))
        self._syncing_kde_ui = False
        self._apply_kde_mouse_ui()

    def _on_scroll_spin_changed(self, val: float) -> None:
        if self._syncing_kde_ui:
            return
        self._syncing_kde_ui = True
        self.sld_scroll_factor.setValue(scroll_factor_to_slider(val))
        self._syncing_kde_ui = False
        self._apply_kde_mouse_ui()

    def _on_ptr_slider_changed(self, pos: int) -> None:
        if self._syncing_kde_ui:
            return
        self._syncing_kde_ui = True
        self.spn_ptr_accel.setValue(pos / 100.0)
        self._syncing_kde_ui = False
        self._apply_kde_mouse_ui()

    def _on_ptr_spin_changed(self, val: float) -> None:
        if self._syncing_kde_ui:
            return
        self._syncing_kde_ui = True
        self.sld_ptr_accel.setValue(int(round(val * 100)))
        self._syncing_kde_ui = False
        self._apply_kde_mouse_ui()

    def _on_kde_mouse_control_changed(self) -> None:
        if self._syncing_kde_ui:
            return
        self._apply_kde_mouse_ui()

    def _apply_kde_mouse_ui(self) -> None:
        settings = self._collect_kde_mouse_ui()
        self._apply_kde_mouse_settings(settings)

    def _apply_kde_mouse_settings(self, settings: KdeMouseSettings) -> None:
        self.kde_mouse_settings = settings
        self._update_accel_hints()
        if not self.kde_mouse.available:
            return
        try:
            self.kde_mouse.apply_settings(settings)
            self._report(
                f"Applied KDE mouse settings (scroll {settings.scroll_factor:.2f}×, "
                f"speed {settings.pointer_acceleration:+.2f}, "
                f"{'flat' if settings.flat_acceleration else 'adaptive'})",
                3000,
            )
            if self.model.model_id == "aplus" and self.selected_col in (6, 7):
                self._refresh_canvas_and_summary()
        except KdeMouseError as exc:
            self._report(f"KDE mouse update failed: {exc}", 6000)

    def _reset_kde_mouse_defaults(self) -> None:
        defaults = KdeMouseSettings()
        self._populate_kde_mouse_ui(defaults)
        self._apply_kde_mouse_settings(defaults)

    # ------------------------------------------------------------------
    # Profiles
    # ------------------------------------------------------------------

    def _refresh_profile_list(self, select: Optional[Path] = None) -> None:
        self.profiles_tab.refresh(select)
        self._rebuild_tray_menu()

    def _save_profile(self) -> None:
        if not self._macros_or_ask("Save Profile"):
            return
        prefix = profile_name_prefix(self.model.short_name)
        name, ok = QInputDialog.getText(
            self,
            "Save Profile",
            f"Name (optional, e.g. KDE-Daily). Saved as “{prefix} <name>”:",
        )
        if not ok:
            return
        full = base = prefixed_profile_name(self.model.short_name, name)
        n = 1
        while self.profile_store.profile_path(full).exists():  # the same minute, or a name that ends up as the same file
            n += 1
            full = f"{base} ({n})"
        try:
            path = self.profile_store.save_profile(self._profile_to_save(full))
        except OSError as exc:
            self._warn("Profile Not Saved", str(exc))
            return
        self.profiles_tab.rb_profiles.setChecked(True)
        self._refresh_profile_list(select=path)
        self._report(f"Saved profile to {path}", 4000)

    def _replace_profile(self, path: Path) -> None:
        """A saved profile gets what is on the trackball now; the user has agreed (profiles_tab.py)."""
        if not self._macros_or_ask("Replace with Current"):
            return
        try:
            old = json.loads(path.read_text(encoding="utf-8-sig"))
            new = replace(self._profile_to_save(str(old.get("name") or path.stem)), notes=str(old.get("notes") or ""),
                          complete=True)
            save_layout_json(path, new)
        except (OSError, ValueError, AttributeError) as exc:
            self._warn("Profile Not Replaced", str(exc))
            return
        self._refresh_profile_list(select=path)
        self._report(f"'{new.name}' now holds what is on the trackball.", 5000)

    def _load_and_apply_profile(self, path: Path, preview: bool = False) -> None:
        """preview: show it first (Profiles tab); the tray menu's quick switch writes at once."""
        if self._no_trackball and not preview:  # the window has a simulated one then
            self._warn("No Trackball", "The profile was not applied: no trackball is connected.")
            return
        if self._blocked_by_flash("Applying a profile", self._flash_writing()):
            return
        try:
            profile = self.profile_store.load_profile(path, expected_model=self.model)
        except Exception as exc:
            self._warn("Failed to Load Profile", str(exc))
            return
        if profile.device != self.model.model_id and preview:
            profile = self._carry_over(path)
            if profile is not None:
                self.open_preview(profile, path)
            return
        if profile.device != self.model.model_id:
            QMessageBox.warning(
                self,
                "Device Mismatch",
                f"Profile '{profile.name}' is for {profile.model.name}, "
                f"but {self.model.name} is currently selected.\n"
                "Open it on the Profiles page: there you can carry it over to this trackball.",
            )
            return
        if preview:
            self.open_preview(profile, path)
        elif not (self.close_preview("applying another profile") and self._confirm_unsaved("applying the profile")):
            return
        elif profile.layer_indices is not None:  # a layer file in the profiles folder
            self._apply_layer_import(profile, {i: i for i in profile.layer_indices}, path)
        else:
            self._apply_whole_profile(profile, f"pre_profile_{path.stem}", f"Applied profile '{profile.name}'")

    def _carry_over(self, path: Path) -> Optional[Profile]:
        """A file for another model, as a profile for this one: asks which button becomes which. None: not wanted."""
        from . import carry_dialog, model_transfer

        if self._blocked_by_flash("Opening a preview") or (
                self._preview is not None and not self.close_preview("opening another file", always_ask=False)):
            return None
        try:
            profile = load_whole_layout_json(path)  # with its gestures per layer, whatever this trackball has
            mapping = carry_dialog.ask(profile, self.model, basic_name, self)
            return None if mapping is None else model_transfer.carry_over(profile, mapping, self._snapshot().profile)
        except (OSError, ValueError) as exc:
            self._warn("Not Carried Over", str(exc))
            return None

    # ---- writing a whole profile, and taking it back ----------------------
    def _snapshot(self) -> "TrackballSnapshot":
        """Everything an import can change, as it is now on the trackball and in Kloopy."""
        profile = self._full_profile("snapshot")
        profile.keymap = [list(r) for r in self.keymap]
        profile.layer_names = list(self.layer_names)
        try:
            self._need_macros()
            profile.macros = copy.deepcopy(self.macro_editor.saved_slots()) if self._macro_count else None
        except HidDeviceError:
            profile.macros = None
        if self._has_custom_fw:
            try:  # what is on the trackball, not unsaved edits in the window
                profile.custom_config = self.custom_fw_panel.client.read_all()
            except Exception:
                profile.custom_config = copy.deepcopy(self.custom_fw_panel.cfg)
        return TrackballSnapshot(
            profile=profile,
            layer_names=self.layer_names_store.get(self.model.model_id, self._names_of),
            action_names=load_action_names(self.store.base_dir),
            layer_action_names=load_layer_action_names(self.model.model_id, self.store.base_dir, self._names_of),
        )

    def _backup_and_push_undo(self, label: str) -> Optional[Path]:
        """None: no backup could be saved, the user has seen why, and nothing may be written."""
        snap = self._snapshot()
        backup = self._save_backup_or_warn(snap.profile, label)
        if backup is None:
            return None
        self._push_undo(snap)
        if self.profiles_tab.isVisible():
            self.profiles_tab.refresh()
        return backup

    def _save_backup_or_warn(self, profile, label: str) -> Optional[Path]:
        try:
            return self.store.save_full_backup(profile, label, self._serial)
        except OSError as exc:
            self._warn("Backup Not Saved", f"Nothing was changed, because the backup couldn't be saved first: {exc}")
            return None

    def _write_profile_parts(self, profile) -> List[str]:
        """The macros and settings of a whole profile. Returns what couldn't be written."""
        left_out = []
        self._parts_failed = False  # something could work when tried again
        if profile.macros is not None:
            if self._macro_count:
                try:
                    self._need_macros()
                    slots = copy.deepcopy(profile.macros)
                    # a usevia.app file has no macro names: a macro that stays the same keeps yours
                    for new, old in zip(slots, self.macro_editor.saved_slots()):
                        if not new.name and new.steps == old.steps:
                            new.name, new.layout = old.name, old.layout
                    self._write_macros(slots)
                except (HidDeviceError, ValueError) as exc:
                    left_out.append("macros")
                    self._parts_failed = isinstance(exc, HidDeviceError)
                    self._warn("Macros Not Applied", str(exc))
            elif any(m.steps for m in profile.macros):
                left_out.append("macros")
        # the mouse settings belong to this computer: a preview must not change them
        if profile.kde_mouse is not None and self.kde_mouse.available and self._preview is None:
            self._populate_kde_mouse_ui(profile.kde_mouse)
            self._apply_kde_mouse_settings(profile.kde_mouse)
        if profile.custom_config is not None:
            if self._has_custom_fw:
                self.custom_fw_panel.load_config_into_ui(copy.deepcopy(profile.custom_config))
                if not self.custom_fw_panel.push_to_device_and_save():
                    left_out.append("settings")
                    self._parts_failed = True
                    # show what is stored: the rest would count as an edit, with an Undo step of its own
                    self.custom_fw_panel.discard_changes()
                elif profile.custom_config.more not in (None, MoreSettings()) and not self._fw_has("has_more"):
                    left_out.append("second drag action, pauses and gesture layers "
                                    "(they need the firmware with more settings memory)")
                if profile.custom_config.long not in (None, LongFlicks()) and not self._fw_has("has_long"):
                    left_out.append("long flicks (they need the firmware with all features, from Kloopy 0.7 or newer)")
            else:
                left_out.append("settings (they need the Kloopy firmware)")
        return left_out

    def _apply_whole_profile(self, profile, backup_label: str, done: str) -> bool:
        """Back up everything, then write the button map, macros, settings and names."""
        note = self._hand_note(profile)
        self._import_notes: List[str] = [note] if note else []
        lost = [i for i, row in enumerate(profile.keymap) if i >= len(self.keymap) and any(kc > 1 for kc in row)]
        if lost:
            self._import_notes.append(f"This trackball has {len(self.keymap)} layers. Left out: "
                                      f"layer{'s' if len(lost) > 1 else ''} {', '.join(map(str, lost))}.")
        told = [*profile.import_notes, *self._import_notes[1 if note else 0:]]
        backup = self._backup_and_push_undo(backup_label)
        if backup is None or not self._write_full_keymap(profile.keymap, record_undo=False, status_msg=done):
            return False
        left_out = self._write_profile_parts(profile)
        if left_out:
            self._import_notes.append(f"Left out: {', '.join(left_out)}.")
        if profile.complete:
            self._names_as_in(profile)
        elif profile.macros is None and profile.notes.startswith("Automatic backup") and self._preview is not None:
            self._import_notes.append("An older backup: it doesn't say whether there were macros or names of your own "
                                      "then, so the ones you have now stay.")
        self._take_layer_names(profile)
        self._import_action_names(profile.action_names)
        if profile.layer_action_names:  # a file without any leaves yours alone
            self._save_layer_action_names(
                {i: profile.layer_action_names.get(i, {}) for i in range(len(self.keymap))})
        if profile.icons:
            ring_icons.fill_in(profile.icons, self.model.model_id, self._names_of, self.store.base_dir)
        self._refresh_canvas_and_summary()
        self._report(done + (f"; not written: {', '.join(left_out)}" if left_out else "")
                     + f" (backup: {backup.name})" + (f". {note}" if note else ""), 8000)
        if told and self._preview is None:  # a preview shows them in its bar
            QMessageBox.information(self, "Not everything fits", "\n".join(told))
        return True

    def _names_as_in(self, profile) -> None:
        """A backup or saved profile knows all names: ones given later go, renamed ones get the old name.
        Names of actions it doesn't use stay: it says nothing about those."""
        n = len(self.keymap)
        self.layer_names_store.set(self.model.model_id, {}, self._names_of)
        self._sync_layer_combo(n)
        used = profile.used_keycodes()
        mine = load_action_names(self.store.base_dir)
        names = {kc: name for kc, name in mine.items() if kc not in used}
        names.update({kc: name for kc, name in profile.action_names.items() if kc in used})
        if names != mine:
            self._save_action_names(names)
        self._save_layer_action_names({i: profile.layer_action_names.get(i, {}) for i in range(n)})

    def _take_layer_names(self, profile) -> None:
        """Keep the profile's layer names, as if they were typed in. A file with only default
        names (VIA layouts, older backups) says nothing about names, so yours stay."""
        names = {}
        for i, name in enumerate(profile.layer_names[: len(self.keymap)]):
            short = layer_short_name(i, name).strip()
            if not self._is_default_name(i, short):
                names[i] = short
        if names:
            self.layer_names_store.set(self.model.model_id, names, self._names_of)
            self._sync_layer_combo(len(self.keymap))
            self._update_picker_context()

    def _restore_snapshot(self, snap: "TrackballSnapshot") -> bool:
        """Undo a whole import: button map, macros, settings and names. False: not all of it, try again."""
        if self.macro_editor.is_dirty():
            self._report("Finish the macro you are editing first (Save Macros or Cancel).", 6000)
            return False
        if self._drafts():
            self._report("Finish the Tap / Hold slots you are editing first (Save Slots, or put them back).", 6000)
            return False
        # settings changed since the import would be lost otherwise
        backup = self._save_backup_or_warn(self._snapshot().profile, "pre_undo")
        if backup is None or not self._write_full_keymap(
                snap.profile.keymap, record_undo=False, status_msg="Reverted the import."):
            return False
        left_out = self._write_profile_parts(snap.profile)
        self._store_names(snap)
        self._report("Reverted the import: button map, macros, settings and names"
                     + (f"; not written: {', '.join(left_out)}" if left_out else "")
                     + f" (backup: {backup.name})", 8000)
        return not self._parts_failed

    def _store_names(self, snap: "TrackballSnapshot") -> None:
        """Replace the stored layer and action names with the snapshot's."""
        model_id, base = self.model.model_id, self.store.base_dir
        self.layer_names_store.set(model_id, snap.layer_names, self._names_of)
        for layer in set(self.layer_action_names) | set(snap.layer_action_names):
            save_layer_action_names(model_id, layer, snap.layer_action_names.get(layer, {}), base, self._names_of)
        self._sync_layer_combo(len(self.keymap))
        self._save_action_names(snap.action_names)

    # ---- presets & profiles from GitHub (preview first; see github_dialog.py) ----

    def _github_preview_context(self) -> PreviewContext:
        tel = getattr(self.custom_fw_panel, "telemetry", None)
        return PreviewContext(
            model=self.model,
            custom_fw=bool(self._has_custom_fw),
            taphold=bool(self._has_custom_fw and tel is not None and tel.has(CAP_TAPHOLD)),
            macro_buffer=int(getattr(self.macro_editor, "_buffer_size", 0) or 0),
            us_layout=detect_us_layout(),
        )

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._file_drop.watch()

    def open_dropped_file(self, path: Path) -> None:
        """A file dropped onto the window (file_drop.py): opens it, writes nothing."""
        if path.suffix.lower() == ".uf2":
            if not self.model.supports_custom_fw:
                self._report(f"Kloopy can't flash firmware to the {self.model.short_name}.", 6000)
                return
            if self._flash_dialog_open():
                self._open_build_flash_dialog(file=path)
            else:
                self._add_firmware_file(path)
            return
        try:
            data = read_capped(path)
            kind = detect_kind(data)
        except (OSError, ValueError, GitHubError) as exc:
            self._warn("Can't Open This", f"{path.name}: {exc}")
            return
        if kind == KIND_PRESETS:
            if not self._blocked_in_preview("Applying presets"):
                self._open_import_dialog(file=(path.name, data))
        else:
            self._import_layout_bytes(path.name, data)

    def _open_import_dialog(self, _checked: bool = False, file: Optional[Tuple[str, bytes]] = None) -> None:
        """The one Import window: a file or a GitHub folder, always previewed first. file: name
        and contents to show at once."""
        if self._blocked_by_flash("Importing"):
            return
        dlg = GitHubFilesDialog(self._github_preview_context, parent=self, store=self.profile_store)
        dlg.presetsChanged.connect(self.custom_fw_panel.refresh_taphold_presets)
        # the preview is the main window itself, so this window makes room for it
        dlg.importProfile.connect(lambda name, data: self._import_layout_bytes(name, data) and dlg.accept())
        dlg.applyPresets.connect(lambda pf: self.apply_preset_file(pf, parent=dlg))
        dlg.profileAdded.connect(self._profile_added)
        if file is not None:
            dlg.show_file(*file)
        dlg.exec()

    def _profile_added(self, path: Path) -> None:
        """The import window put a file among the saved profiles."""
        self.profiles_tab.refresh(path)
        self._rebuild_tray_menu()

    def apply_preset_file(self, pf, parent=None, confirm: bool = True) -> bool:
        """Put a presets file's entries for this computer (its demo set if it has one) into
        the empty macro and tap/hold slots, then save both to the trackball. Asks first."""
        from .macro_presets import system_for_this_computer
        from .macros import MacroError, encode_buffer

        parent = parent or self
        here = system_for_this_computer()
        demo = pf.demos.get(here)
        macros = list(demo.macros) if demo else list(pf.macros.get(here, ()))
        th = list(demo.taphold) if demo else list(pf.taphold.get(here, ()))
        if not macros and not th:
            QMessageBox.information(parent, "Apply Presets", f"{pf.title} has nothing for {here}.")
            return False
        if not isinstance(self.device, (PloopyDevice, MockPloopyDevice)) or not self.device.connected:
            QMessageBox.information(parent, "Apply Presets", "Connect the trackball first.")
            return False
        ed = self.macro_editor
        if not self._confirm_unsaved("applying the presets"):
            return False
        notes: List[str] = []
        empty_m = [i for i, s in enumerate(ed.slots()) if not s.steps and not s.name]
        fit_m = macros[: len(empty_m)]
        if len(macros) > len(fit_m):
            notes.append(f"{len(macros) - len(fit_m)} macro(s) don't fit: no empty macro slot left.")
        if fit_m:
            trial = [s.steps for s in ed.slots()]
            for i, p in zip(empty_m, fit_m):
                trial[i] = p.slot().steps
            try:
                encode_buffer(trial, ed._buffer_size)
            except MacroError as exc:
                QMessageBox.warning(parent, "Apply Presets", f"The macros don't fit the trackball's macro memory:\n{exc}")
                return False
        tel = getattr(self.custom_fw_panel, "telemetry", None)
        has_th = bool(self._has_custom_fw and tel is not None and tel.has(CAP_TAPHOLD))
        fit_t = []
        if th and not has_th:
            notes.append(f"{len(th)} tap/hold slot(s) skipped: the firmware has no tap/hold support.")
        elif th:
            empty_t = [i for i, s in enumerate(self.custom_fw_panel.cfg.taphold) if s.empty]
            fit_t = th[: len(empty_t)]
            if len(th) > len(fit_t):
                notes.append(f"{len(th) - len(fit_t)} tap/hold preset(s) don't fit: no empty slot left.")
        if not fit_m and not fit_t:
            QMessageBox.information(parent, "Apply Presets", "Nothing to apply.\n\n" + "\n".join(notes))
            return False
        risky = [p.name for p in fit_m if risky_steps(p.slot().steps)]
        if confirm:
            lines = [f"Apply “{pf.title}” ({'demo set' if demo else 'all presets'} for {here}) to your "
                     f"{self.model.short_name}?", ""]
            if fit_m:
                lines.append("Macros into empty slots: " + ", ".join(p.name for p in fit_m))
            if fit_t:
                lines.append("Tap/hold into empty slots: " + ", ".join(p.name for p in fit_t))
            if risky:
                lines += ["", "⚠ These macros type text or press system shortcuts: " + ", ".join(risky)
                          + ". Only apply files you trust."]
            if notes:
                lines += [""] + notes
            if QMessageBox.question(parent, "Apply Presets to Trackball", "\n".join(lines)) \
                    != QMessageBox.StandardButton.Yes:
                return False
        ok = True
        if fit_m:
            ed.fill_empty_slots(fit_m)
            ok = ed.save_to_device() and ok
        if fit_t:
            self.custom_fw_panel.fill_empty_taphold_slots(fit_t)
            ok = self.custom_fw_panel.push_to_device_and_save() and ok
        self._report(f"Applied {len(fit_m)} macro(s) and {len(fit_t)} tap/hold slot(s) from {pf.title}."
                     if ok else "Applying the presets failed; see the message.", 8000)
        return ok

    def _import_layout_bytes(self, name: str, data: bytes) -> bool:
        """Preview a downloaded layout through the normal path (nothing is written yet)."""
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / (Path(name).name or "layout.json")
            path.write_bytes(data)
            return self.import_layout_from_path(path, confirm=True)

    def import_layout_from_path(self, path: Path, confirm: bool = False, mapping=None) -> bool:
        """Import a profile, VIA layout or layer file. With confirm it opens as a preview
        (preview_mode.py), which asks before writing. Without: write at once. mapping: file
        layer → target layer, or "all"; None = the whole file."""
        try:
            profile = load_layout_json(path, expected_model=self.model)
        except Exception as exc:
            self._warn("Import Failed", f"Could not parse {path.name}:\n{exc}")
            return False

        if profile.device != self.model.model_id and confirm:
            profile = self._carry_over(path)
            return profile is not None and self.open_preview(profile, path)
        if profile.device != self.model.model_id:
            QMessageBox.warning(
                self,
                "Device Mismatch",
                f"Layout '{profile.name}' is for {profile.model.name}, "
                f"but {self.model.name} is currently selected.\n"
                "Switch the Trackball list to match and try again.",
            )
            return False

        if confirm:
            return self.open_preview(profile, path, into=self._import_into)
        if mapping is None and profile.layer_indices is not None:
            mapping = {i: i for i in profile.layer_indices}
        if isinstance(mapping, dict):
            return self._apply_layer_import(profile, mapping, path)
        return self._apply_whole_profile(
            profile, f"pre_import_{path.stem}", f"Imported '{profile.name}' from {path.name}")

    def _ask_layer_import(self, profile, path: Path, start: Optional[Dict[int, int]] = None):
        """The import window's layer choice. Returns "all" (whole profile), a mapping, or None."""
        layers = file_layers(profile)
        label = self._overview_label
        macros = file_macros(profile)
        is_full = profile.layer_indices is None
        extra = []
        if macros:
            risky = [m.name or f"macro {i}" for i, m in macros.items() if risky_steps(m.steps)]
            extra.append(f"The file has {len(macros)} macro(s). "
                         + ("All layers: they replace yours. Some layers: only the macros those layers use, in free slots."
                            if is_full else "The chosen layers' macros go into free slots.")
                         + (f" ⚠ Typing text or system shortcuts: {', '.join(risky)}." if risky else ""))
        along = [text for text, there in (
            ("wheel turning", self.model.model_id == "aplus" and any(l.wheel is not None for l in layers)),
            ("long flicks", self._fw_has("has_long") and any(any(l.long or ()) for l in layers)),
            ("Tap / Hold slots, in free slots", self._taphold_slots() is not None and file_taphold(profile))) if there]
        if along:
            extra.append(f"Of the chosen layers, these come along too: {'; '.join(along)}.")
        if not self._fw_has("has_long") and any(any(l.long or ()) for l in layers):
            extra.append("⚠ The file has long flicks. They need the firmware with all features, so they are left out.")
        intro = (f"Import from {path.name} ({profile.name}) into your {self.model.short_name}. "
                 + ("All layers = the whole profile, with its settings, as before. Some layers = only those layers. "
                    if is_full else "This is a layer file: only these layers change. ")
                 + "Everything is backed up first; Undo brings it back.")
        if extra:
            intro += "\n\n" + " ".join(extra)
        dlg = LayerPickDialog(
            self, "Choose layers", intro,
            [(l.index, l.name, layer_summary(l, label)) for l in layers],
            checked=list(start) if start else [l.index for l in layers], mapping=start, targets=self.layer_names, ok_text="Show in Preview",
        )
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        mapping = dlg.mapping()
        if is_full and mapping == {i: i for i in range(len(profile.keymap))}:
            return "all"
        return mapping

    def _apply_layer_import(self, profile, mapping: Dict[int, int], path: Path) -> bool:
        """Write only the chosen layers, their wheel turning and the macros they use."""
        try:
            self._need_macros()  # the ones a layer brings go into empty slots
        except HidDeviceError as exc:
            self._warn("Layers Not Imported", str(exc))
            return False
        current = self.macro_editor.saved_slots() if self._macro_count else []
        plan = plan_import(self.keymap, current, profile, mapping, gesture_col=self.model.gesture_cells_col,
                           busy={i for _key, i, _where in self._macro_uses()}, current_taphold=self._taphold_slots())
        plan.notes += self._match_hand(plan, profile, mapping)
        backup = self._backup_and_push_undo(f"pre_import_{path.stem}")
        if backup is None:
            return False
        if plan.macros:
            slots = list(current) + [MacroSlot() for _ in range(self._macro_count - len(current))]
            for i, m in plan.macros.items():
                slots[i] = m
            try:
                self._write_macros(slots)
            except (HidDeviceError, ValueError) as exc:
                if not isinstance(exc, HidDeviceError):  # they don't fit: nothing was written
                    self._undo_stack.pop()
                    self.btn_undo.setEnabled(bool(self._undo_stack))
                self._warn("Layers Not Imported", f"The macros the layers use couldn't be written: {exc}")
                return False
        targets = sorted(set(mapping.values()))
        if not self._write_full_keymap(
            plan.keymap, record_undo=False, status_msg=f"Imported layer(s) {', '.join(map(str, targets))} from {path.name} "
                                    f"(backup: {backup.name})",
        ):
            return False
        for dst, name in plan.names.items():
            self._set_layer_name(dst, "" if self._is_default_name(dst, name) else name)
        self._import_action_names(plan.action_names)
        self._save_layer_action_names(plan.layer_action_names)
        notes = list(plan.notes)
        if plan.wheels:
            if self._has_custom_fw and self.model.model_id == "aplus":
                cfg = self.custom_fw_panel.collect_config_from_ui()
                for dst, wheel in plan.wheels.items():
                    cfg.wheels.layers[dst] = wheel
                self.custom_fw_panel.load_config_into_ui(cfg)
                client = self.custom_fw_panel.client
                try:
                    for dst in plan.wheels:
                        client.write_wheel_layer(dst, cfg.wheels.layers[dst])
                    self.custom_fw_panel.commit_wheels()
                except Exception as exc:
                    notes.append(f"The wheel turning wasn't saved: {exc}")
            elif self.model.model_id == "aplus":
                notes.append("The wheel turning in the file needs the Kloopy firmware; it wasn't applied.")
        if plan.taphold:
            cfg = self.custom_fw_panel.collect_config_from_ui()
            for i, slot in plan.taphold.items():
                cfg.taphold[i] = slot
            self.custom_fw_panel.load_config_into_ui(cfg)
            if not self.custom_fw_panel.push_to_device_and_save():
                notes.append("The tap/hold slots weren't saved.")
        long = {dst: row for dst, row in plan.long.items() if dst < 8}
        if self._fw_has("has_long"):
            cfg = self.custom_fw_panel.collect_config_from_ui()
            if cfg.long is not None and any(cfg.long.keys[dst] != row for dst, row in long.items()):
                for dst, row in long.items():
                    cfg.long.keys[dst] = list(row)
                self.custom_fw_panel.load_config_into_ui(cfg)
                if not self.custom_fw_panel.push_to_device_and_save():
                    notes.append("The long flicks weren't saved.")
        elif any(any(row) for row in long.values()):
            notes.append("The long flicks in the file need the firmware with all features; they weren't applied.")
        self._refresh_canvas_and_summary()
        self._import_notes = notes
        if notes and self._preview is None:  # a preview shows them in its bar
            QMessageBox.information(self, "Layers imported", "\n".join(notes))
        return True

    def _save_layout_json(self) -> None:
        """Export…: what the window shows."""
        if not self._macros_or_ask("Export"):
            return
        self._export(self._profile_to_save(f"ploopy-{self.model.model_id}"), f"ploopy-{self.model.model_id}-layout")

    @staticmethod
    def _macros_in_file(profile: Profile) -> str:
        """For the export window: how many macros there are, and that others can read what they type."""
        macros = file_macros(profile)
        typing = [m.name or f"Macro {i}" for i, m in macros.items() if any(s.kind == "text" for s in m.steps)]
        if not macros:
            return ""
        return f"{len(macros)} macro{'s' if len(macros) != 1 else ''}." + (
            " Anyone with the file can read the text these type: " + ", ".join(typing[:4])
            + (f" and {len(typing) - 4} more" if len(typing) > 4 else "") + "." if typing else "")

    def _export_saved_profile(self, path: Path) -> None:
        """Export… on the Profiles tab: a saved profile or backup."""
        try:
            profile = load_whole_layout_json(path)
        except Exception as exc:
            self._warn("Failed to Load Profile", str(exc))
            return
        if self._export(profile, path.stem, keep_name=True) and profile.import_notes:
            QMessageBox.information(self, "Export", "\n".join(profile.import_notes))

    def _export(self, profile: Profile, file_name: str, keep_name: bool = False) -> Optional[Path]:
        """Which layers and which format, then where to. A layer file has no VIA version."""
        profile = replace(profile, complete=False)  # for others too: importing it deletes nothing of theirs
        layers = file_layers(profile)
        everything = [fl.index for fl in layers]
        chosen, via, with_macros = everything, False, True
        if len(layers) > 1:
            whole = profile.layer_indices is None
            dlg = LayerPickDialog(
                self, "Export",
                "All layers = a full profile with every setting and macro. Some layers = a layer file with those "
                "layers, their wheel turning and the macros they use; importing it changes only those layers."
                if whole else "Choose the layers to save.",
                [(fl.index, fl.name, layer_summary(fl, self._overview_label)) for fl in layers],
                checked=everything, ok_text="Save…",
                formats=(("Kloopy file", "kloopy"),
                         ("Other: VIA layout for usevia.app (button map of all layers, and macros)", "via"))
                if whole else (),
                macros=self._macros_in_file(profile),
            )
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return None
            chosen, via = dlg.chosen(), dlg.format() == "via"
            with_macros = dlg.chk_macros.isChecked()
        fn, _ = file_dialogs.save_file(
            self, "layout", "Export", f"{file_name.removesuffix('-layout') if via else file_name}"
            + (".layout.json" if via else ".json"),
            "VIA Layout JSON (*.layout.json *.json)" if via else "Kloopy layout (*.json)")
        if not fn:
            return None
        path = Path(fn if fn.endswith(".json") else fn + (".layout.json" if via else ".json"))
        if not keep_name:
            profile = replace(profile, name=path.stem.replace(".layout", ""))
        if not via and chosen != everything:
            profile = make_layer_profile(profile, chosen) if profile.layer_indices is None \
                else keep_layers(profile, chosen)
        if not with_macros:
            profile = replace(profile, macros=None, layer_macros={})
        try:
            out = save_layout_json(path, profile, via_format=via)
        except OSError as exc:
            self._warn("Export", str(exc))
            return None
        self._report(f"Saved {'VIA layout' if via else 'layer(s) ' + ', '.join(map(str, chosen)) if chosen != everything else 'layout'} to {out}", 5000)
        return out

    def _profile_to_save(self, name: str) -> Profile:
        """What the window shows: in a preview switched to "Now", that is the real trackball."""
        if self._preview is not None and self._preview.show_now:
            return replace(self._preview.snapshot.profile, name=name, created_at="")
        return self._full_profile(name)

    def _full_profile(self, name: str) -> Profile:
        return Profile(
            name=name,
            keymap=self.keymap,
            layer_names=self.layer_names,
            kde_mouse=self.kde_mouse_settings if self.kde_mouse.available else None,
            device=self.model.model_id,
            custom_config=(
                self.custom_fw_panel.collect_config_from_ui() if self._has_custom_fw else None
            ),
            macros=self._current_macros(),
            action_names=action_names(),
            layer_action_names=self.layer_action_names,
        )

    def save_layout_to_path(self, path: Path, via_format: bool = False, layers=None) -> Path:
        """Save a full profile, or with `layers` a layer file holding only those layers."""
        if layers is not None and not via_format:
            out = save_layout_json(path, make_layer_profile(self._profile_to_save(path.stem), layers))
            self._report(f"Saved layer(s) {', '.join(map(str, sorted(layers)))} to {out}", 5000)
            return out
        profile = self._profile_to_save(path.stem.replace(".layout", ""))
        out = save_layout_json(path, profile, via_format=via_format)
        fmt = "VIA layout JSON" if via_format else "layout JSON"
        self._report(f"Saved {fmt} to {out}", 5000)
        return out

    def _enter_bootloader_dialog(self) -> None:
        from .build_dialog import BOOT_RESETS, MANUAL_BOOT_STEPS

        if self._blocked_in_preview("The bootloader") or self._blocked_by_flash("Flashing mode"):
            return
        if not isinstance(self.device, PloopyDevice) or not self.device.connected:
            return
        if not self._has_custom_fw:
            QMessageBox.information(
                self,
                "Bootloader Jump Unavailable",
                "Rebooting into the bootloader from the app needs the Kloopy firmware.\n\n"
                "Instead: " + MANUAL_BOOT_STEPS.get(self.model.model_id, "hold its boot button while plugging it in.")
                + BOOT_RESETS,
            )
            return
        if not self._confirm_unsaved("restarting the trackball"):
            return
        ans = QMessageBox.question(
            self,
            f"Reboot {self.model.short_name} into Bootloader",
            f"Reboot your {self.model.short_name} into RP2040 UF2 bootloader mode (RPI-RP2 USB drive)?\n\n"
            "To install firmware, the Firmware page is easier: it does this by itself, with a backup.\n\n"
            "Here you copy a firmware file (.uf2) to the RPI-RP2 drive yourself. Have a second mouse or the "
            "keyboard ready.\n\n"
            "To cancel without flashing, simply unplug and replug the trackball.",
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        mode = self._request_bootloader()
        if mode == "off":
            QMessageBox.information(
                self,
                "Bootloader Jump Switched Off",
                "This firmware was built without the bootloader jump (Build & Flash option), so "
                "no program can switch it into flashing mode.\n\nInstead: "
                + MANUAL_BOOT_STEPS.get(self.model.model_id, "hold its boot button while plugging it in.")
                + BOOT_RESETS,
            )
            return
        if not mode:
            QMessageBox.warning(
                self,
                "Bootloader Jump Failed",
                "The trackball did not accept the bootloader command. This needs the custom "
                "KDE firmware; on stock firmware: "
                + MANUAL_BOOT_STEPS.get(self.model.model_id, "hold its boot button while plugging it in.")
                + BOOT_RESETS,
            )
            return
        if mode == "confirm":
            self._report("Confirm on the trackball: hold any button for 2 seconds, ball still, then let go.", 12000)
            QMessageBox.information(
                self,
                "Confirm on the Trackball",
                "Hold any button on the trackball for 2 seconds without moving the ball, then let go "
                "(within 10 seconds). It then restarts into flashing mode (RPI-RP2 drive).\n\n"
                "If nothing happens, the request expired and the trackball works as before.",
            )
            return
        self._report(
            "The trackball is in flashing mode: copy a firmware file (.uf2) for it to the RPI-RP2 drive.",
            10000,
        )

    def _add_firmware_file(self, path: Optional[Path] = None) -> None:
        """Keep a .uf2 file in the list on the Firmware page, without flashing it."""
        from . import file_dialogs, firmware_list

        if path is None:
            chosen = file_dialogs.open_file(
                self, "firmware", f"Firmware for the {self.model.short_name}", "UF2 firmware (*.uf2)")
            if not chosen:
                return
            path = Path(chosen)
        try:
            key = firmware_list.add_file(path, self.model)
        except (OSError, ValueError) as exc:
            self._warn("Not Usable Firmware", str(exc))
            return
        self.custom_fw_panel.refresh_firmware_list()
        self.custom_fw_panel.firmware_card.select(key)
        self.show_page("firmware")
        self._report(f"{path.name} is in the list now. Nothing was flashed.", 6000)

    def _open_build_flash_dialog(self, variant_id: str = "", source: str = "", file: Optional[Path] = None,
                                 entry=None) -> None:
        """variant_id: go straight to the check of this ready-made firmware. source: what to
        choose first (build_dialog.READY, FILE, LIBRARY or BUILD). file: go straight to the check
        of this file. entry: the same for something in the firmware library."""
        from .build_dialog import FILE, LIBRARY, BuildFlashDialog

        if self._blocked_in_preview("Build & Flash"):
            return
        if not self.model.supports_custom_fw:
            return
        if self._use_open_flash_dialog(variant_id, source, file, entry=entry):
            return
        if not self._confirm_unsaved("opening the firmware window"):
            return
        kept, connected, read_settings, backup = self._flash_tools()

        dlg = BuildFlashDialog(
            self.model,
            called=self._called(),
            reboot_to_bootloader=lambda: connected() and self._reboot_for_flash(),
            boot_state=self._boot_state,
            withdraw=self._withdraw_boot_request,
            telemetry=self.custom_fw_panel.telemetry,
            backup=backup,
            can_backup=connected,
            read_settings=read_settings,
            target_path=lambda: self.device.device_path if connected() else None,
            after_flash=lambda restore: self._reconnect_after_reading() if dlg.brings_settings() else self._after_flash(
                kept["keymap"] if restore else None, kept["macros"] if restore else None,
                kept["settings"] if restore else None,
            ),
            parent=self,
            variant_id=variant_id,
            basic=self.ui_mode == BASIC,
            source=FILE if file is not None else LIBRARY if entry is not None else source,
            macro_use=lambda: self.macro_editor.stored_usage()[:2] if connected() and self._macro_count else None,
        )
        self._show_flash_dialog(dlg)
        if file is not None:
            dlg.check_file(str(file))
        elif entry is not None:
            dlg.check_entry(entry)
        elif variant_id:
            dlg.next()

    def _flash_tools(self, what: str = "flashing", label: str = "pre_flash"):
        """For the flash and the backup window, about the trackball chosen now: (what was backed up,
        connected(), read_settings(), backup())."""
        model_id = self.model.model_id
        kept: Dict[str, Any] = {"keymap": None, "macros": None, "settings": None}

        def connected() -> bool:
            """The trackball this window is for; Kloopy may have found another one since."""
            return (isinstance(self.device, PloopyDevice) and self.device.connected
                    and self.model.model_id == model_id)

        def read_settings() -> Optional[KeptSettings]:
            """None: the trackball doesn't run Kloopy's firmware."""
            if not self._has_custom_fw:
                return None
            client = CustomChannelClient(self.device.xfer)
            tel = client.probe_telemetry()
            if tel is None:
                raise HidDeviceError("the trackball's settings can't be read")
            wide = self.model.gesture_cells_col >= 0
            return KeptSettings(client.read_all(), tel,
                                own_gesture_layers(self.model, self.device.get_keymap(), self.device.key_layout) if wide else [])

        def backup() -> Optional[str]:
            # VIA resets the button map when the firmware's build date changes, and holding a button
            # while plugging in resets everything: keep what the trackball holds now, not when the
            # window opened
            if not self._confirm_unsaved(what):
                return None
            keymap = [list(r) for r in self.device.get_keymap()]
            macros = slots = None
            if self._macro_count:
                names = self.macro_names_store.get(self.model.model_id, self._names_of)
                slots = read_slots(self.device, self._macro_count, names,
                                   self._macro_layouts.get(self.model.model_id, self._names_of))
                macros = slots if any(m.steps or m.name for m in slots) else None
            settings = read_settings()  # can't be read: no backup, so no flash
            path = self.store.save_full_backup(
                replace(self._full_profile(label), keymap=keymap, macros=slots,
                        custom_config=copy.deepcopy(settings.config) if settings else None), label, self._serial)
            kept.update(keymap=keymap, macros=macros, settings=settings)
            return str(path)

        return kept, connected, read_settings, backup

    def _open_backup_dialog(self) -> None:
        """Read everything on the trackball into the firmware library (backup_dialog.py)."""
        from .backup_dialog import BackupDialog, available

        if not available() or self._blocked_in_preview("Backing up the trackball"):
            return
        if not self.model.supports_custom_fw or self._use_open_flash_dialog(kind="backup"):
            return
        kept, connected, _read_settings, backup = self._flash_tools()
        if not connected():
            self._report("Connect the trackball first.")
            return

        def before() -> Optional[str]:
            if not connected():
                raise HidDeviceError("the trackball is no longer connected")
            return backup()

        def after(restore: bool) -> str:
            if restore:
                return self._after_flash(kept["keymap"], kept["macros"], kept["settings"])
            return self._reconnect_after_reading()

        dlg = BackupDialog(
            self.model,
            called=self._called(),
            reboot_to_bootloader=lambda: connected() and self._reboot_for_flash(),
            telemetry=self.custom_fw_panel.telemetry,
            before=before, after=after, boot_state=self._boot_state, withdraw=self._withdraw_boot_request, parent=self,
            target_path=lambda: self.device.device_path if connected() else None,
        )
        self._show_flash_dialog(dlg)

    def _other_trackballs(self) -> List[DiscoveredDevice]:
        """The other connected trackballs of the model in the window."""
        if not isinstance(self.device, PloopyDevice) or not self.device.connected:
            return []
        return [d for d in self._find_trackballs()
                if d.model.model_id == self.model.model_id and d.path != self.device.device_path]

    def _offer_copy(self) -> None:
        """Copying is only offered with a second trackball of the same model there."""
        try:
            there = self._preview is None and bool(self._other_trackballs())
        except Exception as exc:
            self._log(f"Looking for other trackballs failed: {exc}", logging.WARNING)
            there = False
        self.act_copy.setVisible(there)
        self.profiles_tab.btn_copy.setVisible(there)

    def _select_trackball(self, found: DiscoveredDevice) -> bool:
        """Switch the window to a connected trackball, like choosing it in the list. False: it stayed where it
        was, as the user cancelled the question about unsaved changes."""
        def place(path) -> int:
            items = [self.device_combo.itemData(i) for i in range(self.device_combo.count())]
            return next((i for i, d in enumerate(items) if d and d[0] == "hid" and d[2] == path), -1)

        now = getattr(self.device, "device_path", None)
        if place(found.path) < 0:  # plugged in after the list was made
            self.refresh_device_list(connect_initial=False)
            self._device_combo_index = place(now)
        index = place(found.path)
        if index < 0:
            return False
        self._syncing_device_combo = True
        self.device_combo.setCurrentIndex(index)
        self._syncing_device_combo = False
        self._select_device_from_combo(index, searching=True)
        return getattr(self.device, "device_path", None) == found.path

    def _open_copy_dialog(self) -> None:
        """Copy the setup to another trackball of the same model (copy_dialog.py)."""
        from .copy_dialog import CopyDialog

        if self._blocked_in_preview("Copying to another trackball") or self._use_open_flash_dialog(kind="copy"):
            return
        if not self._other_trackballs():
            self._report(f"Connect a second {self.model.short_name} first.")
            self._offer_copy()
            return
        source_device = self.device

        def select(found: DiscoveredDevice) -> bool:
            nonlocal source_device
            done = self._select_trackball(found)
            source_device = self.device
            return done

        def source():
            return self.device if self.device is source_device and self.device.connected else None

        def open_device(found: DiscoveredDevice):
            dev = self._device_for(found)
            try:
                dev.connect()
                # connect() looks for the model elsewhere when the path is gone: that could be the source
                if dev.device_path != found.path or dev.device_path == source_device.device_path:
                    raise HidDeviceError("it is no longer where it was")
            except Exception:
                dev.close()
                raise
            return dev

        old_names = own_names.OwnNames()  # of the trackball that is overwritten

        def names_follow(serial: str, putting_back: bool) -> None:
            model_id, base = self.model.model_id, self.store.base_dir
            own_names.write(old_names if putting_back else own_names.read(model_id, self._names_of, base),
                            model_id, serial, base)

        def save_backup(setup) -> Path:
            nonlocal old_names
            old_names = own_names.read(self.model.model_id, dlg.target_serial, self.store.base_dir)
            macros = [MacroSlot(old_names.macros.get(i, ""), steps, known_layout(old_names.macro_layouts.get(i)))
                      for i, steps in enumerate(decode_buffer(setup.macros, setup.macro_count))]
            return self.store.save_full_backup(
                replace(self._full_profile("pre_copy"), keymap=setup.keymap, macros=macros,
                        layer_names=self._names_of_layers(len(setup.keymap), dlg.target_serial),
                        layer_action_names=old_names.actions,
                        custom_config=copy.deepcopy(setup.settings.config) if setup.settings else None),
                "pre_copy", dlg.target_serial)

        dlg = CopyDialog(self.model, source=source, in_window=lambda: self._in_window()[0], others=self._other_trackballs, open_device=open_device, select=select,
                         before=lambda: self._confirm_unsaved("copying to another trackball"), save_backup=save_backup,
                         parent=self)
        dlg.named.connect(self._names_changed)
        dlg.arrived.connect(names_follow)
        dlg.convertRequested.connect(self._convert_other_trackball)
        self._show_flash_dialog(dlg)
        dlg.start()

    def _convert_other_trackball(self, found: DiscoveredDevice) -> None:
        """After copying to it: the window switches to that one, then asks as always."""
        dlg = self._build_flash_dialog
        if dlg is not None:
            dlg.close()
        if self._select_trackball(found):
            self.convert_from_trackball()
        else:
            self._report("Choose the other trackball in the list, then use File › Convert for Another System….", 10000)

    def _reconnect_after_reading(self) -> str:
        """Nothing was written, or what was flashed brought its own settings: only connect."""
        self.reconnect_device()
        if not self.device.connected:
            raise HidDeviceError("the app could not reconnect to the trackball (try “Find trackballs”)")
        return "Reconnected."

    def _show_flash_dialog(self, dlg) -> None:
        dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self._release_button_test()
        # If the dialog ends without a completed flash (cancelled, or the trackball came back
        # outside the dialog), the window may still show the old firmware: rescan on close.
        dlg.stageChanged.connect(self._on_flash_stage)
        flashed = {"ok": False}
        dlg.flashed.connect(lambda: flashed.update(ok=True))
        if dlg.kind != "copy":  # that one never touches the trackball in the window
            dlg.finished.connect(lambda _r: None if flashed["ok"] else self._rescan_after_flash_dialog())
        dlg.finished.connect(lambda _r: self.custom_fw_panel.refresh_firmware_list())
        self._build_flash_dialog = dlg  # keep a reference while it is open
        dlg.show()

    def _rescan_after_flash_dialog(self) -> None:
        self._log("Build & Flash closed: looking for the trackball again")
        self.refresh_device_list()

    def _after_flash(
        self, keymap: Optional[List[List[int]]], macros: Optional[List[MacroSlot]] = None,
        settings: Optional[KeptSettings] = None,
    ) -> str:
        """Reconnect after Build & Flash and optionally write back what the flash reset.

        Returns a one-line result for the Build & Flash log.
        """
        self.reconnect_device()
        if not self.device.connected:
            raise HidDeviceError("the app could not reconnect to the trackball (try “Find trackballs”)")
        if settings is not None and keymap is not None and self._has_custom_fw:
            keymap, config = carry_gestures(self.model, keymap, settings.config)
            settings = replace(settings, config=config)
        # first, because a problem with them never stops the button map
        settings_said = self._settings_after_flash(settings) if settings is not None else ""
        return self._map_after_flash(keymap, macros) + settings_said

    def _settings_after_flash(self, kept: KeptSettings) -> str:
        said = self._put_settings_back(kept)
        lost = "" if self.model.gesture_cells_col >= 0 else gestures_lost(
            kept, "are in the pre_flash backup", layer_0=not self._has_custom_fw)
        return f"{said} {lost}" if lost else said

    def _put_settings_back(self, kept: KeptSettings) -> str:
        panel = self.custom_fw_panel
        if not self._has_custom_fw or panel.client is None:
            return " Kloopy's settings have no place in this firmware; they are in the pre_flash backup."
        said, tel = "", panel.telemetry
        try:
            written, failed = put_back(kept, panel.client, tel)
            if written:
                panel.load_config_into_ui(panel.client.read_all())
                panel.mark_saved()
                panel.configEdited.emit()
                said = " Restored your settings."
            if failed:
                said = f" Settings NOT restored: {failed}; import the pre_flash backup to try again."
        except Exception as exc:
            self._log(f"Restoring settings failed: {exc}", logging.WARNING)
            said = f" Settings NOT restored ({exc}); import the pre_flash backup to get them back."
        gone = no_place_for(kept, tel)
        return said + (f" This firmware has no place for: {gone}. They are in the pre_flash backup." if gone else "")

    def _map_after_flash(self, keymap: Optional[List[List[int]]], macros: Optional[List[MacroSlot]]) -> str:
        def restore_macros() -> str:
            # after the button map, so a macro problem can't stop the map restore
            if macros is None or not self._macro_count:
                return ""
            current = [s.to_dict()["steps"] for s in self.macro_editor.saved_slots()]
            wanted = [s.to_dict()["steps"] for s in macros[: self._macro_count]]
            if current[: len(wanted)] == wanted:
                return ""
            try:
                self._write_macros(macros)
            except (HidDeviceError, ValueError) as exc:
                self._log(f"Restoring macros failed: {exc}", logging.WARNING)
                return f" Macros NOT restored ({exc}); import the pre_flash backup to get them back."
            return " Restored your macros."

        layout = self.device.key_layout
        if keymap is None and (self._is_left() or layout != US_LAYOUT) \
                and self.keymap == meant_keymap(self.model.factory_keymap_list(len(self.keymap)), layout):
            # the new firmware's buttons are for the right hand and a US keyboard
            self._write_full_keymap([self._layer_defaults(i).keys for i in range(len(self.keymap))], hold=False,
                                    status_msg="Set the default button map for your hand and keyboard.")
            return ("Reconnected. The button map has its defaults" + (", for the left hand." if self._is_left() else ".")
                    + restore_macros())
        if keymap is None:
            return "Reconnected. Button map left as the new firmware set it." + restore_macros()
        n = len(self.keymap)  # the new firmware's layer count
        # fit_row: a backup from before (or without) the gesture cells gets the factory ones
        restored = [self.model.fit_row(r, layer) for layer, r in enumerate(keymap[:n])]
        while len(restored) < n:
            restored.append([0x0001] * self.model.cols)
        if restored == self.keymap:
            return "Reconnected. Button map was not reset by the flash; nothing to restore." + restore_macros()
        self._write_full_keymap(restored, record_undo=True, hold=False,
                                status_msg="Restored your button map after flashing.")
        if self.device.get_keymap() != restored:
            raise HidDeviceError("writing the button map back did not stick; import the pre_flash backup")
        dropped = len(keymap) - n
        extra = f" ({dropped} layer(s) beyond the new layer count were not restored)" if dropped > 0 else ""
        return f"Reconnected. Restored your button map{extra}.{restore_macros()}"

    def _request_bootloader(self) -> str:
        """Ask the trackball to enter its bootloader: "jump" (firmware from before the
        guard reboots at once), "confirm" (waits for a 2 s button hold on the trackball),
        "off" (built without the jump) or "" (no custom firmware, or it refused)."""
        if (
            not isinstance(self.device, PloopyDevice)
            or not self.device.connected
            or not self._has_custom_fw
        ):
            return ""
        tel = CustomChannelClient(self.device.xfer).probe_telemetry()
        mode = tel.boot_mode if tel else "jump"
        if mode == "off":
            return "off"
        self._release_button_test()
        try:
            self.device.jump_to_bootloader(close=mode == "jump")
        except HidDeviceError:
            return ""
        if mode == "jump":
            self.status_badge.setText("Bootloader (RPI-RP2)")
        return mode

    def _boot_state(self) -> Optional[int]:
        """The firmware's bootloader confirmation state (BOOT_*), None if it can't be read."""
        if not isinstance(self.device, PloopyDevice) or not self.device.connected:
            return None
        try:
            tel = CustomChannelClient(self.device.xfer).probe_telemetry()
        except Exception:
            return None
        return tel.boot_state if tel else None

    def _withdraw_boot_request(self) -> None:
        if isinstance(self.device, PloopyDevice) and self.device.connected:
            CustomChannelClient(self.device.xfer).withdraw_boot_request()

    def _reboot_for_flash(self):
        """Used by the Build & Flash dialog: True (asked, reboots at once), "confirm",
        "off" or False; see BuildFlashDialog."""
        mode = self._request_bootloader()
        return {"jump": True, "confirm": "confirm", "off": "off"}.get(mode, False)

    def _restore_factory_defaults(self) -> None:
        ans = QMessageBox.question(
            self,
            "Reset button map",
            f"Reset all {len(self.keymap)} layers on the {self.model.name} to defaults?\n"
            "(A backup of your current button map will be saved first.)",
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        backup = self._save_backup_or_warn(self._snapshot().profile, "pre_factory_reset")
        if backup is None:
            return
        self._write_full_keymap(
            [self._layer_defaults(i).keys for i in range(len(self.keymap))],
            record_undo=True,
            hold=False,  # it asked
            status_msg=f"Reset the button map. Backup saved to {backup.name}",
        )

    # ------------------------------------------------------------------
    # Tray lifecycle
    # ------------------------------------------------------------------

    def set_close_to_tray(self, on: bool) -> None:
        self._close_to_tray = on
        self.profile_store.update_ui_state(close_to_tray=on)
        self.update_tray_icon()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self._restore_from_tray()

    def _restore_from_tray(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _may_quit(self) -> bool:
        """Everything to ask before Kloopy really quits; False: stay."""
        return (self.close_preview("closing Kloopy") and self._confirm_unsaved("closing Kloopy")
                and self._settle_guide())

    def _may_stop_flash(self) -> bool:
        busy = self._flash_dialog_busy()
        if busy is None:
            return True
        self._to_front(busy)
        return busy.confirm_stop()

    def _quit_app(self) -> None:
        self._close_training()
        if not (self._may_stop_flash() and self._may_quit()):
            return
        self._close_button_test()
        self.info_page.stop()
        self._stop_watching_icon()
        self.device.close()
        if self.tray_icon:
            self.tray_icon.hide()
        QApplication.quit()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        self._close_training()
        if not self._may_stop_flash():
            event.ignore()
            return
        to_tray = self._close_to_tray and self.tray_icon is not None and self.tray_icon.isVisible()
        if not to_tray and not self._may_quit():
            event.ignore()
            return
        self._close_button_test()
        self.info_page.stop()
        if to_tray:
            self.hide()
            self.tray_icon.showMessage(
                "Kloopy",
                "Still running in the " + ("menu bar." if platform_support.IS_MACOS else "system tray."),
                QSystemTrayIcon.MessageIcon.Information,
                2000,
            )
            event.ignore()
            return
        for timer in (self._poll_timer, self._watch_timer, self._follow_timer, self._look_timer, self._settings_timer):
            timer.stop()
        self._stop_watching_icon()
        self.log_pane.detach()
        self.device.close()
        if self.tray_icon:
            self.tray_icon.hide()
        super().closeEvent(event)
