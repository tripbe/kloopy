"""PyQt6 main window, KDE shortcut recorder, Quick KDE Layer 3 wizard, and system tray."""

from __future__ import annotations

import html
import json
import logging
import re
import time
from typing import Callable, Dict, List, Optional, Tuple, Union

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QAction, QCloseEvent, QKeySequence
from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDockWidget, QFrame, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QMainWindow, QMenu, QPushButton, QScrollArea, QStatusBar, QSystemTrayIcon, QTabWidget, QToolButton, QVBoxLayout,
    QWidget,
)

from . import file_dialogs, platform_support, profile_library, ring_icons, trackball_names
from .app_icon import make_app_icon
from .basic_ui import basic_name, ModeToggle, WrappedLabel
from .button_menu import ButtonMenuMixin
from .button_test import ButtonTestMixin
from .canvas import TrackballCanvas
from .convert_start import ConvertMixin
from .custom_channel import CustomChannelClient, describe_wheel_turn, turn_inherited, WHEEL_MODE_CUSTOM_KEYS
from .custom_tabs import CustomFirmwarePanel
from .panel_taphold import taphold_button_label, taphold_summary
from .devices import (
    ALL_MODELS, buttons_only, custom_uf2_name, DeviceModel, KC_TRNS, key_in_effect, layer_gesture_codes, MODEL_APLUS,
    MODELS_BY_ID, names_in_effect,
)
from .explain import HelpButton
from .explain_pictures import LayersPicture
from .file_drop import FileDrop
from .fitting import fits_screen, PictureSplitter, TopBar
from .flash_window import FlashWindowMixin
from .follow_layer import FollowLayerMixin
from .guide_on_quit import GuideOnQuitMixin
from .help_window import LAYERS, open_help, report_text
from .hid_device import (
    DiscoveredDevice, HidDeviceError, list_connected_ploopy_devices, MockPloopyDevice, PloopyDevice,
)
from .kde_mouse import KdeMouseSettings, KWinMouseBackend, MockKdeMouseBackend
from .kde_mouse_page import KdeMousePageMixin
from .key_layout_choice import KeyLayoutMixin
from .keyboard_layouts import detect as detect_layout, known as known_layout, show_signs, US as US_LAYOUT
from .keycodes import (
    action_names, builtin_description, clean_action_name, describe_keycode, format_keycode, gesture_tap_problem,
    QK_MACRO, QK_MACRO_MAX, set_action_names, wheel_turn_problem,
)
from .layer_actions import LayerActionsMixin
from .layer_views import layer_short_name, LayerBar, LayersOverview
from .left_hand import LeftHandMixin
from .log_pane import get_logger, LogPane, watch_changes
from .macro_editor import MacroEditor
from .macro_start import MacroStartMixin
from .macros import (
    ACTION_NAMES_FILE, ACTION_NAMES_KEY, describe_macro, load_action_names, load_layer_action_names,
    MACRO_LAYOUTS_FILE, MacroNames, MacroSlot, read_slots, save_layer_action_names, slot_layouts, write_slots,
)
from .name_dialog import ask_name
from .pages import EXPERT, PagesMixin, StatusBadge
from .picker import fill_keys, KeyPickerWidget
from .plain_text import QMessageBox
from .preview_mode import PreviewMixin, TrackballSnapshot
from .profile_window import ProfileWindowMixin
from .profiles import Profile, ProfileStore
from .profiles_tab import ProfilesTab
from .qt_util import submenu
from .reconnect import ReconnectMixin, REOPENED
from .saving import SavingMixin, TICK_MS
from .shortcut_builder import ShortcutBuilderMixin, ShortcutRecorderButton
from .system_offer import SystemOfferMixin
from .trackball_info_page import TrackballInfoMixin
from .trackball_tools import TrackballToolsMixin
from .training_window import TrainingMixin
from .tray_icons import TrayIconMixin
from .way_out import base_layer
from .wheel_box import WheelBoxMixin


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


class MainWindow(
        ShortcutBuilderMixin, WheelBoxMixin, KdeMousePageMixin, LayerActionsMixin, ButtonMenuMixin,
        ProfileWindowMixin, TrackballToolsMixin, TrainingMixin, SystemOfferMixin, KeyLayoutMixin, TrackballInfoMixin,
        TrayIconMixin, ConvertMixin, MacroStartMixin, ButtonTestMixin, PreviewMixin, SavingMixin, PagesMixin,
        GuideOnQuitMixin, FollowLayerMixin, LeftHandMixin, ReconnectMixin, FlashWindowMixin, QMainWindow,
):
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




    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._file_drop.watch()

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
