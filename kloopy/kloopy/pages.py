"""The pages of the main window (by task, not by where a setting is stored) and its two modes.

Basic mode shows what most people need, in plain words; expert mode shows everything. Basic mode
hides the expert parts of a page or puts its own controls in front of them (basic_ui.py); either way
there is one value per setting. When a hidden setting is in use, a line above the page says so.
"""

from __future__ import annotations

from typing import Callable, Dict, List, Optional, Set, Tuple

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtWidgets import (
    QCheckBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .plain_text import QMessageBox
from .layer_views import layer_short_name
from .basic_ui import FirmwareInfoDialog, LockCard, ModeQuestionDialog, BasicPointerPage, basic_name
from .fitting import HeightScroll
from .more_pages import ChangesPage, Columns, NoTrackballPage
from .way_out import base_layer

BASIC = "basic"
EXPERT = "expert"

# key, title, only in expert mode
PAGES: Tuple[Tuple[str, str, bool], ...] = (
    ("connect", "Trackball", False),  # only without one: NoTrackballPage
    ("changes", "What changes", False),  # only while a preview is open
    ("overview", "Overview", False),  # only in basic mode: overview_page.py
    ("buttons", "Buttons", False),
    ("gestures", "Gestures", False),
    ("pointer", "Pointer && Scrolling", False),
    ("leds", "LED ring", False),
    ("apps", "Layers for programs", False),
    ("profiles", "Profiles", False),
    ("macros", "Macros", True),
    ("taphold", "Tap / Hold", True),
    ("midi", "MIDI controls", True),
    ("memory", "Trackball Info", False),  # from here on set apart: nothing about buttons and gestures
    ("firmware", "Firmware", False),
    ("settings", "Settings", False),
)
COMPUTER_PAGES = {"connect", "apps", "settings"}  # about this computer: they need no trackball
EXPERT_PAGES = {key for key, _t, expert in PAGES if expert}
SIDE_WHEEL_PAGES = {"buttons", "macros", "taphold", "midi"}  # where the gesture wheel can stand under it
PICTURE_PAGES = {"changes", "overview", "buttons", "leds", "macros", "taphold", "midi"}  # pages about the buttons in the picture

NOTE_STYLE = ("#expertNote { border: 1px solid #c58b1b; border-radius: 4px; background: #fdf4dd; }"
              "#expertNote QLabel { color: #1e2329; }")


def set_row_visible(widget, visible: bool) -> None:
    """Show or hide a widget, with its label when it is a row of a form."""
    parent = widget.parentWidget()
    form = parent.layout() if parent is not None else None
    if isinstance(form, QFormLayout) and form.indexOf(widget) >= 0:
        form.setRowVisible(widget, visible)
    else:
        widget.setVisible(visible)


class StatusBadge(QLabel):
    """The connection, in short: details only in expert mode."""

    def __init__(self, text: str) -> None:
        super().__init__(text)
        self._full, self._expert = text, True

    def setText(self, text: str) -> None:  # noqa: N802
        self._full = text
        self.set_expert(self._expert)

    def set_expert(self, on: bool) -> None:
        self._expert = on
        short = ("Connected" if self._full.startswith("VIA")
                 else "Preview without a trackball" if self._full.startswith("Offline") else self._full)
        super().setText(self._full if on else short)


class LazyPage(QWidget):
    """A page that is made when it is first shown, and looks again whenever it is shown after that."""

    def __init__(self, make: Callable[[], QWidget]) -> None:
        super().__init__()
        self._make = make
        self.made: Optional[QWidget] = None
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)

    @property
    def page(self) -> QWidget:
        if self.made is None:
            self.made = self._make()
            self.layout().addWidget(self.made)
        return self.made

    def showEvent(self, event) -> None:  # noqa: N802
        if self.made is None:
            self.page.show()  # added while its parent is being shown, it would wait for the next event
        elif not event.spontaneous():
            self.made.refresh()
        super().showEvent(event)

    def changed(self) -> None:
        """Another trackball or mode, while the page may be on the screen."""
        if self.made is not None and self.isVisible():
            self.made.refresh()


class PagesMixin:
    """Pages and mode for MainWindow. The pages are tabs of right_tabs without a tab bar;
    the list on the left chooses one."""

    ui_mode: str = EXPERT
    _button_col = 0  # the button to select again after the Gestures page

    # ---- building ----------------------------------------------------------
    def _scroll(self, inner: QWidget) -> QScrollArea:
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setFrameShape(QScrollArea.Shape.NoFrame)
        sa.setWidget(inner)
        return sa

    def _build_nav(self) -> QListWidget:
        nav = self.nav = QListWidget()
        nav.setAccessibleName("Pages")
        nav.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        tint = nav.palette().highlight().color()
        nav.setFrameShape(QFrame.Shape.NoFrame)
        nav.setStyleSheet(
            "QListWidget { background: transparent; outline: 0; }"
            "QListWidget::item { padding: 8px 12px; border-radius: 4px; margin-bottom: 2px; color: palette(window-text); }"
            f"QListWidget::item:selected {{ background: rgba({tint.red()}, {tint.green()}, {tint.blue()}, 70); }}")
        nav.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        nav.selectionModel().selectionChanged.connect(self._on_nav_changed)  # also what a screen reader selects
        return nav

    def _build_pages(self, computer: QWidget) -> None:
        panel = self.custom_fw_panel
        s = panel.sections
        self.computer_section = computer
        pointer = QWidget()
        col = QVBoxLayout(pointer)
        col.setContentsMargins(0, 0, 0, 0)
        self.basic_pointer = BasicPointerPage(self)
        self.basic_pointer.lock.moreRequested.connect(self._show_firmware_info)
        col.addWidget(self.basic_pointer)
        self.pointer_columns = Columns(
            [s["hardware"], s["wheels"], s["extras"], computer],
            {1: [[0, 1, 2, 3]], 2: [[0, 3], [1, 2]], 3: [[0], [1, 3], [2]]})
        col.addWidget(self.pointer_columns)
        col.addStretch(1)
        self.pointer_scroll = self._scroll(pointer)
        self.changes_page = ChangesPage()
        self.changes_page.keepChanged.connect(self._use_side)
        self._connect_conversion()
        buttons = QWidget()
        self._buttons_slot = QVBoxLayout(buttons)
        self._buttons_slot.setContentsMargins(0, 0, 0, 0)
        self._buttons_slot.addWidget(self.wheel_context_box)
        self._buttons_slot.addWidget(self.picker)
        bodies = {
            "changes": self.changes_page,
            "overview": self._scroll(self._build_start_page()),
            "buttons": HeightScroll(buttons),
            "pointer": self.pointer_scroll,
            "gestures": self._scroll(s["gestures"]),
            "leds": self._scroll(s["leds"]),
            "profiles": HeightScroll(self.profiles_tab, wrapped=True),
            "macros": HeightScroll(self.macro_editor, wrapped=True),
            "taphold": self._scroll(s["taphold"]),
            "midi": panel.midi_page,  # it scrolls its details itself, so that Save Controls stays in view
            "firmware": self._scroll(panel),
            "memory": self._build_info_page(),
            "connect": self._build_no_trackball(),
            "apps": self._build_apps_page(),
            "settings": self._build_settings_page(),
        }
        self.page_index: Dict[str, int] = {}
        self._nav_items: Dict[str, QListWidgetItem] = {}
        self._lock_bars: List[QWidget] = []
        self._lock_sides: Dict[str, Tuple[QWidget, QWidget]] = {}
        for key, title, _expert in PAGES:
            body = bodies[key]
            if key in ("pointer", "gestures", "leds", "taphold"):
                body = self._with_lock_bar(key, body)
            if key in ("macros", "memory"):  # a line before the expert pages, and before what is no setting
                line = QListWidgetItem("")
                line.setFlags(Qt.ItemFlag.NoItemFlags)
                line.setSizeHint(QSize(10, 20))  # the style's item padding and margin take 18
                self.nav.addItem(line)
                rule = QFrame()
                rule.setFixedHeight(1)
                rule.setStyleSheet("background: palette(mid);")
                self.nav.setItemWidget(line, rule)
                if key == "macros":
                    self._nav_line = line
                else:
                    self._about_line = line
            self.page_index[key] = self.right_tabs.addTab(body, title)
            item = QListWidgetItem(title.replace("&&", "&"))
            item.setData(Qt.ItemDataRole.UserRole, key)
            self.nav.addItem(item)
            self._nav_items[key] = item
        self.nav.setFixedWidth(self.nav.fontMetrics().horizontalAdvance("Layers for programs") + 44)
        self.right_tabs.tabBar().hide()
        self.right_tabs.setDocumentMode(True)
        self.right_tabs.currentChanged.connect(self._on_page_changed)
        self.nav.setCurrentItem(self._nav_items["overview" if self.ui_mode == BASIC else "buttons"])
        self.custom_fw_panel.chk_guide.clicked.connect(self._set_guide)
        self.custom_fw_panel.pageRequested.connect(self.show_page)
        self.custom_fw_panel.firmwareInfoRequested.connect(self._show_firmware_info)
        self.custom_fw_panel.flashRowRequested.connect(
            lambda row: self._open_build_flash_dialog(variant_id=row.variant_id, entry=row.entry))
        self.custom_fw_panel.addFileRequested.connect(self._add_firmware_file)
        self.custom_fw_panel.backupRequested.connect(self._open_backup_dialog)
        self.custom_fw_panel.gest_tiles.macroRequested.connect(self.new_macro)
        self.custom_fw_panel.gest_tiles.macroEditRequested.connect(lambda: self.edit_macro())

    def _build_apps_page(self) -> LazyPage:
        def make() -> QWidget:
            from .app_layers_page import AppLayersPage

            return AppLayersPage(self)
        self.apps_page = LazyPage(make)
        return self.apps_page

    def _build_settings_page(self) -> LazyPage:
        def make() -> QWidget:
            from .settings_page import SettingsPage

            return SettingsPage(self)
        self.settings_page = LazyPage(make)
        return self.settings_page

    def _open_settings(self, part: object = "") -> None:
        """part: what to show first, "key_layout" or "background"."""
        self.show_page("settings")
        if isinstance(part, str) and part:
            self.settings_page.page.show_part(part)

    _LOCK_CARDS = {
        "gestures": ("Choose your own gestures",
                     "Kloopy's firmware lets you pick what each of the eight directions does."),
        "leds": ("Choose your own colours",
                 "Kloopy's firmware lets you set the ring's brightness, a colour for each layer, blinking and pulsing."),
    }

    def _with_lock_bar(self, key: str, body: QWidget) -> QWidget:
        """What a page that needs the Kloopy firmware shows on stock firmware: a line above the
        greyed-out settings, or in basic mode a card instead of them."""
        page = QWidget()
        v = QVBoxLayout(page)
        v.setContentsMargins(0, 0, 0, 0)
        bar = QWidget()
        row = QHBoxLayout(bar)
        lbl = QLabel("The greyed-out settings need the Kloopy firmware on the trackball. "
                     "Your buttons are backed up first, and you can go back at any time.")
        lbl.setWordWrap(True)
        row.addWidget(lbl, stretch=1)
        btn = QPushButton("Install it…")
        btn.clicked.connect(lambda: self._open_build_flash_dialog())
        row.addWidget(btn)
        bar.hide()
        self._lock_bars.append(bar)
        v.addWidget(bar)
        cols = QHBoxLayout()
        cols.addWidget(body, stretch=1)
        if key in self._LOCK_CARDS:
            side = QWidget()
            sv = QVBoxLayout(side)
            if key == "gestures":
                self.lbl_stock_gestures = QLabel()
                self.lbl_stock_gestures.setWordWrap(True)
                sv.addWidget(self.lbl_stock_gestures)
            card = LockCard(*self._LOCK_CARDS[key])
            card.moreRequested.connect(self._show_firmware_info)
            sv.addWidget(card)
            sv.addStretch(1)
            side.hide()
            self._lock_sides[key] = (side, body)
            cols.addWidget(side, stretch=1)
        v.addLayout(cols, stretch=1)
        return page

    def _build_experimental_note(self) -> QWidget:
        bar = self.experimental_note = QFrame()
        bar.setObjectName("expertNote")
        row = QHBoxLayout(bar)
        row.setContentsMargins(12, 7, 12, 7)
        self.lbl_experimental = QLabel()
        self.lbl_experimental.setWordWrap(True)
        self.lbl_experimental.linkActivated.connect(lambda _l: self._explain_experimental())
        row.addWidget(self.lbl_experimental)
        bar.setStyleSheet(NOTE_STYLE)
        bar.hide()
        return bar

    def _build_expert_note(self) -> QWidget:
        bar = self.expert_note = QFrame()
        bar.setObjectName("expertNote")
        bar.setStyleSheet(NOTE_STYLE)
        row = QHBoxLayout(bar)
        row.setContentsMargins(12, 7, 12, 7)
        self.lbl_expert_note = QLabel()
        self.lbl_expert_note.setWordWrap(True)
        self.lbl_expert_note.linkActivated.connect(lambda _l: self.set_ui_mode(EXPERT))
        row.addWidget(self.lbl_expert_note)
        bar.hide()
        return bar

    # ---- moving between pages ----------------------------------------------
    @property
    def page(self) -> str:
        i = self.right_tabs.currentIndex()
        return next((k for k, n in self.page_index.items() if n == i), "buttons")

    def show_page(self, key: str, at: QWidget = None) -> bool:
        """Open a page; `at` scrolls it to that part. False: not available now."""
        if not self._page_available(key):
            return False
        self.right_tabs.setCurrentIndex(self.page_index[key])
        if at is not None and key == "pointer":
            self.pointer_scroll.widget().layout().activate()
            self.pointer_scroll.ensureWidgetVisible(at, 0, 40)
        return True

    def _on_nav_changed(self, selected, _deselected) -> None:
        if not hasattr(self, "page_index"):
            return
        rows = selected.indexes()  # Windows adds an entry to the selection instead of replacing it
        if not rows:  # Ctrl+click takes the selection away
            self._mark_page()
        else:
            item = self.nav.itemFromIndex(rows[-1])
            self.right_tabs.setCurrentIndex(self.page_index[item.data(Qt.ItemDataRole.UserRole)])
            self.custom_fw_panel._show_flashed()  # "today" may be yesterday by now

    def _mark_page(self) -> None:
        self.nav.blockSignals(True)
        item = self._nav_items[self.page]
        self.nav.setCurrentItem(item)
        for other in self.nav.selectedItems():
            if other is not item:
                other.setSelected(False)
        item.setSelected(True)
        self.nav.blockSignals(False)

    def _on_page_changed(self, _index: int) -> None:
        self._side_gesture = False
        self._tour_check()  # the tour is the Overview page's: another page ends it
        self._mark_page()
        self._show_picture()
        moved, other = self._place_picker(), self._sync_selection()
        if moved or other:
            self._refresh_canvas_and_summary()  # with the note and basic mode's parts
        else:
            self._update_expert_note()
        self._refresh_stuck_row()
        self.experimental_note.setVisible(self.model.experimental and self.page not in COMPUTER_PAGES)
        if self.page == "gestures":
            self._show_guide_choice()
        if not (moved or other):
            self._refresh_basic()
            if self.page == "overview":
                self.canvas.clear_selected()  # nothing is chosen there
            else:
                self.canvas.set_selected_col(self.selected_col)
        if self.page == "profiles":
            self._offer_copy()
        self._show_hint()

    def _show_picture(self) -> None:
        per_layer = self.page == "gestures" and self.model.gesture_cells_col >= 0
        self.left_panel.setVisible(self.page in PICTURE_PAGES)
        self.layer_row.setVisible(self.page in PICTURE_PAGES or per_layer)
        self._show_side_wheel()
        self.splitter.share_width()

    # ---- the gesture wheel beside the picture ------------------------------
    _side_gesture = False  # a direction of it is selected, not a button

    @property
    def gesture_chosen(self) -> bool:
        """An action that is chosen now goes to the selected gesture."""
        return self.page == "gestures" or self._side_gesture

    def _build_side_wheel(self, layout) -> None:
        """Under the picture: the switch, and the wheel itself."""
        panel = self.custom_fw_panel
        wheel = panel.side_compass
        wheel.directionSelected.connect(self._on_side_gesture)
        wheel.actionDropped.connect(self._on_side_drop)
        layout.insertWidget(layout.indexOf(self.canvas) + 1, wheel, stretch=1)
        layout.setStretchFactor(self.canvas, 2)
        self.side_row = QWidget()
        h = QHBoxLayout(self.side_row)
        h.setContentsMargins(6, 0, 6, 0)
        self.chk_side_wheel = QCheckBox("Show gestures")
        self.chk_side_wheel.setToolTip("The gesture wheel under the picture, for this layer. Drag actions and macros onto it")
        self.chk_side_wheel.setChecked(self.profile_store.load_ui_state().get("side_wheel") is True)
        self.chk_side_long = QCheckBox("Long flicks")
        self.chk_side_long.setToolTip("Show what the gestures do when the ball goes further")
        h.addWidget(self.chk_side_wheel)
        h.addWidget(self.chk_side_long)
        h.addStretch(1)
        layout.addWidget(self.side_row)
        self.chk_side_wheel.toggled.connect(self._on_side_wheel_toggled)
        self.chk_side_long.clicked.connect(self._on_side_long)
        self._show_side_wheel()

    def _on_side_wheel_toggled(self, on: bool) -> None:
        self.profile_store.update_ui_state(side_wheel=on)
        self._leave_side_gesture()
        self._show_picture()
        self._refresh_canvas_and_summary()

    def _on_side_long(self, on: bool) -> None:
        self.custom_fw_panel.show_long(on)
        self._refresh_canvas_and_summary()

    def _show_side_wheel(self) -> None:
        if not hasattr(self, "side_row"):
            return
        panel = self.custom_fw_panel
        can = self.page in SIDE_WHEEL_PAGES and self._has_custom_fw and self._page_available("gestures")
        on = can and self.chk_side_wheel.isChecked()
        self.side_row.setVisible(can)
        panel.side_compass.setVisible(on)
        # in the smallest window, all of it fits where the picture alone does
        self.canvas.setMinimumHeight(135 if on else 262 if can else 290)
        panel.side_compass.set_marked(self._side_gesture)
        self.chk_side_long.setVisible(on and panel._has_long and panel.cfg.long.on)
        self.chk_side_long.setChecked(panel.shows_long)

    def _leave_side_gesture(self) -> None:
        """Back to the button that was selected before."""
        if self._side_gesture:
            self._side_gesture = False
            if self.model.is_gesture_cell(self.selected_col):
                self.selected_col = min(self._button_col, self.model.real_cols - 1)

    def _on_side_gesture(self, direction: int) -> None:
        """A direction is selected: actions go there now, on this page too."""
        if not self.model.is_gesture_cell(self.selected_col):
            self._button_col = self.selected_col
        self._side_gesture = True
        self._on_gesture_selected(self.custom_fw_panel.select_gesture(direction))

    def _on_side_drop(self, direction: int, code: int) -> None:
        code = self._midi_key_for(code, "this gesture")
        if code is None:
            return
        self._on_side_gesture(direction)
        self.custom_fw_panel.set_gesture(direction, code)
        self._refresh_canvas_and_summary()

    def _place_picker(self) -> bool:
        """Expert mode's list of actions is on the Buttons page and on the Gestures page. True: it moved."""
        slot = (self.custom_fw_panel.gest_picker_slot if self.page == "gestures" and self.ui_mode == EXPERT
                else self._buttons_slot)
        if slot.indexOf(self.picker) >= 0:
            return False
        slot.addWidget(self.picker)
        self.picker.show()
        return True

    def _sync_selection(self) -> bool:
        """With gestures per layer, a gesture is a cell of the button map: selected on the Gestures page
        only. Back on another page, the button from before is. True: the selection changed."""
        before, first = self.selected_col, self.model.gesture_cells_col
        cell = self.model.is_gesture_cell(before)
        if self.page == "gestures" and first >= 0:
            if not cell:
                self._button_col = before
            self.selected_col = first + self.custom_fw_panel.select_gesture(
                before - first if cell else self.custom_fw_panel.selected_gesture)
        elif cell:
            self.selected_col = min(self._button_col, self.model.real_cols - 1)
        return self.selected_col != before

    # ---- what is shown -----------------------------------------------------
    _page_before = "buttons"  # to go back to when the trackball is there again

    def _page_available(self, key: str) -> bool:
        if key == "connect" or self._no_trackball:
            return key in COMPUTER_PAGES and (key != "connect" or self._no_trackball)
        if key in EXPERT_PAGES and self.ui_mode != EXPERT:
            return False
        panel, custom = self.custom_fw_panel, self.model.supports_custom_fw
        if key == "changes":
            return self._preview is not None
        if key == "overview":
            return self.ui_mode == BASIC or self._tour_on  # expert mode: only for the tour
        if key == "firmware" and self.model.experimental and self.ui_mode != EXPERT:
            return self._has_custom_fw  # not tested there: basic mode doesn't offer it
        if key == "pointer":
            return custom or self._kde_mouse_supported
        if key in ("gestures", "taphold"):
            return custom and panel.section_on(key)
        if key == "leds":
            return custom and self.model.has_leds and panel.section_on(key)
        if key in ("firmware", "midi"):
            return custom
        return True

    def _refresh_pages(self) -> None:
        """After a change of mode, trackball or firmware."""
        expert = self.ui_mode == EXPERT
        before = self.page
        self.custom_fw_panel.set_model(self.model)
        for key, index in self.page_index.items():
            on = self._page_available(key)
            self.right_tabs.setTabVisible(index, on)
            self._nav_items[key].setHidden(not on)
        self._nav_line.setHidden(not expert or self._no_trackball)
        if not self._page_available(before):
            if self._no_trackball:
                self._page_before = before
            back = self._page_before if self._page_available(self._page_before) else "buttons"
            self.right_tabs.setCurrentIndex(self.page_index["connect" if self._no_trackball else back])
            if not self._no_trackball:
                self._page_before = "buttons"
        locked = self.model.supports_custom_fw and not self._has_custom_fw
        for bar in self._lock_bars:
            bar.setVisible(locked and expert)
        for key, title, _e in PAGES:
            mark = locked and not expert and key in self._LOCK_CARDS
            self._nav_items[key].setText(title.replace("&&", "&") + (" · locked" if mark else ""))
        for key, (side, body) in self._lock_sides.items():
            side.setVisible(locked and not expert)
            body.setVisible(key == "gestures" or expert or not locked)
        self.custom_fw_panel.gest_right.setVisible(expert or not locked)
        self.lbl_stock_gestures.setText("Hold the gesture button (7) and flick the ball. Your A+ already knows eight "
                                        "gestures." if self.model.model_id == "aplus" else
                                        "With Kloopy's firmware you hold a button and flick the ball for an action.")
        self.basic_pointer.setVisible(not expert)
        self.pointer_columns.setVisible(expert)
        self.pointer_columns.fit()
        self.lbl_experimental.setText(
            f"Kloopy hasn't been tested on a real {self.model.short_name} yet. "
            "<a href='more' style='color:#1f5f90'>What does that mean?</a>")
        self.computer_section.setVisible(self._kde_mouse_supported and expert)
        self.custom_fw_panel.set_expert(expert)
        self.custom_fw_panel.refresh_midi()
        self.info_page.changed(expert)
        self.picker.set_expert(expert)
        self.profiles_tab.set_expert(expert)
        self.status_badge.set_expert(expert)
        self._show_device_name()
        for w in (self.raw_group, *self.shortcut_extras, self.selection_summary, self.lbl_layer_row,
                  self.preview_bar.btn_save):
            w.setVisible(expert)
        self.canvas.set_show_codes(expert)
        for w in (self.btn_export, self.btn_live_test, self.btn_overview, self.btn_log):
            w.setVisible(expert)
        self.btn_kde_setup.setVisible(expert and self._kde_desktop)
        self.btn_reconnect.setVisible(expert or not self.device.connected)
        self.btn_wheel_advanced.setVisible(expert)
        self.wheel_ctx_advanced.setVisible(expert and self.btn_wheel_advanced.isChecked())
        if not expert:
            self.btn_overview.setChecked(False)
            self.log_dock.hide()
        self._on_page_changed(self.right_tabs.currentIndex())
        self._show_no_trackball()
        self.apps_page.changed()
        self.settings_page.changed()

    # ---- no trackball ------------------------------------------------------
    def _build_no_trackball(self) -> QWidget:
        page = self.no_trackball = NoTrackballPage(self._find_trackballs)
        page.lookAgain.connect(self._look_again)
        page.previewRequested.connect(self._try_without_trackball)
        return page

    def _show_no_trackball(self) -> None:
        """Without a trackball, only what makes sense then in the top row."""
        off = self._no_trackball
        for w in (self.btn_undo, self.btn_import, self.status_badge):
            w.setVisible(not off)
        if off:
            for w in (self.btn_export, self.btn_live_test, self.btn_kde_setup, self.btn_reconnect,
                      self.lbl_trackball, self.device_combo, self.btn_name):
                w.hide()
            self.lbl_device.setText("No trackball")
            self.lbl_device.show()

    def _look_again(self) -> None:
        if self._flash_dialog_busy() is not None:
            return  # the flash window waits for the same trackball
        self.refresh_device_list(connect_initial=True)

    def _try_without_trackball(self, model_id: str) -> None:
        """An offline preview. Not remembered: the next start looks for the trackball again."""
        index = self._offline_index(model_id)
        self._syncing_device_combo = True
        self.device_combo.setCurrentIndex(index)
        self._syncing_device_combo = False
        self._select_device_from_combo(index, remember=False)

    def _explain_experimental(self) -> None:
        QMessageBox.information(
            self, "Not tested yet",
            f"Kloopy knows the {self.model.name} from Ploopy's plans and source code, but nobody has tried it on a "
            "real one yet.\n\nChanging buttons uses the firmware that Ploopy ships, so that should work. "
            "Kloopy's own firmware for it can be installed in expert mode; please have a second mouse ready.\n\n"
            "If you try it, please tell us how it went, at github.com/tripbe/kloopy.")

    # ---- the mode ----------------------------------------------------------
    def _load_ui_mode(self) -> None:
        if self.profile_store.load_ui_state().get("mode") in (BASIC, "simple"):  # its first name
            self.ui_mode = BASIC

    def set_ui_mode(self, mode: str) -> None:
        self.mode_switch.setChecked(mode == EXPERT)
        if mode == self.ui_mode:
            return
        self.ui_mode = mode
        self.profile_store.update_ui_state(mode=mode)
        shown = self.refreshes
        self._refresh_pages()
        if self.refreshes == shown:  # else the change of page has done it, at the end
            self._refresh_canvas_and_summary()

    def set_expert(self, on: bool) -> None:
        self.set_ui_mode(EXPERT if on else BASIC)

    def ask_ui_mode(self) -> None:
        """First start, and once after the update. Closing the window asks again next time."""
        dlg = ModeQuestionDialog(self.canvas.grab(), self)
        dlg.exec()
        if dlg.expert is not None:
            self.profile_store.update_ui_state(mode=EXPERT if dlg.expert else BASIC)
            self.set_expert(dlg.expert)

    # ---- basic mode's own parts --------------------------------------------
    def _show_device_name(self) -> None:
        """Basic mode: the trackball's name; the list only when there is a choice to make."""
        combo = self.device_combo
        kinds = [(combo.itemData(i) or ("",))[0] for i in range(combo.count())]
        current = kinds[combo.currentIndex()] if 0 <= combo.currentIndex() < len(kinds) else ""
        name_only = self.ui_mode == BASIC and current == "hid" and kinds.count("hid") == 1
        real = self._real_device() is not None
        self.btn_name.setVisible(real)
        self.act_name.setEnabled(real)
        self.lbl_device.setText(f"{self._own_name} ({self.model.short_name.removeprefix('Ploopy ')})" if self._own_name else
                                self.model.short_name)
        self.lbl_device.setVisible(name_only)
        combo.setVisible(not name_only)
        self.lbl_trackball.setVisible(self.ui_mode == EXPERT)

    def _basic_cell(self, col: int) -> str:
        if self.model.is_gesture_cell(col):
            return self.model.buttons[col].name
        return f"button {col + 1}"

    def _basic_title(self, col: int) -> str:
        cell = self._basic_cell(col)
        code = self.keymap[self.current_layer][col]
        text = self._macro_name(code) or basic_name(code, self.layer_action_names.get(self.current_layer))
        return f"{cell[0].upper()}{cell[1:]}: {text}"

    def _refresh_basic(self) -> None:
        if self.ui_mode != BASIC or not hasattr(self, "page_index"):
            return
        self.basic_pointer.refresh()
        col, layer = self.selected_col, self.current_layer
        code, target = self.keymap[layer][col], self.wheel_target()
        title = self._basic_title(col)
        if target != "press":
            title = f"Wheel {col + 1}, turning {'↻' if target == 'cw' else '↺'}"
            side = "right" if col == 7 else "left"
            code = getattr(self.custom_fw_panel.cfg.wheels.layers[layer], f"{side}_{target}")
        gesture = self.model.is_gesture_cell(col)
        if self._side_gesture:
            panel, target, gesture = self.custom_fw_panel, f"gesture {self.custom_fw_panel.selected_gesture}", True
            title, code = f"Gesture {panel.lbl_gest_pick.text()}", panel.gesture_code()
        note = ("Click an action, or drag it onto any button. "
                + ("Nothing is on the trackball yet." if self._preview is not None
                   else "It waits until you click Save." if self._holding() else "Saved on the trackball at once.")
                + self._taphold_detail(code) + self._macro_detail(code))
        self.picker.tiles.set_trackball(self.model.real_cols == 1 and not gesture,
                                        self._has_custom_fw, self.model.model_id,
                                        self.custom_fw_panel.cmb_drag_mode.currentIndex() == 1,
                                        self._fw_has("has_ball_keys"))
        self.picker.tiles.set_current(code, gesture, wheel_turn=target in ("cw", "ccw"))
        self.picker.set_selection((layer, col, target), title, note)
        self._show_layer_words()
        self._refresh_start()
        self._show_hint()

    def _unused_layers(self) -> Set[int]:
        """Empty layers without a name of the user's: basic mode shows them greyed."""
        named = self.layer_names_store.get(self.model.model_id, self._names_of)
        return {i for i, row in enumerate(self.keymap) if i and i not in named and all(kc in (0, 1) for kc in row)}

    def _hidden_layers(self) -> Set[int]:
        """What basic mode leaves out: the base layer for the other hand."""
        if 1 not in self._fixed_layers():
            return set()
        return {1 - base_layer(self.model, self._layer_key_cfg())} - {self.current_layer}

    def _show_used_layers(self) -> None:
        hidden = self._hidden_layers()
        if self.ui_mode == BASIC:  # only the layers in use; "Add a layer…" brings the next one
            hidden = hidden | set(self._spare_layers())
        self.layer_bar.set_basic(self.ui_mode == BASIC, hidden, self._unused_layers())
        self._show_layer_words()
        self.custom_fw_panel.set_layer_titles(
            [layer_short_name(i, n) for i, n in enumerate(self.layer_names)], hidden)

    def _show_firmware_info(self) -> None:
        dlg = FirmwareInfoDialog(self.model, self, expert=self.ui_mode == EXPERT)
        if dlg.exec():
            self._open_build_flash_dialog()

    def _expert_in_use(self) -> List[str]:
        """Settings of this page that basic mode hides and that do something."""
        panel = self.custom_fw_panel
        if not self._has_custom_fw or panel.client is None:
            return []
        cfg, out = panel.cfg, []
        if self.page == "pointer":
            e = cfg.extras
            if panel.section_on("hardware") and cfg.hardware.sensor_angle_deg:
                out.append(f"rotation ({cfg.hardware.sensor_angle_deg}°)")
            if panel.section_on("extras"):
                off = type(e)()
                if (e.caps_trigger, e.num_trigger, e.scroll_trigger, e.layer_a, e.layer_b) != (
                        off.caps_trigger, off.num_trigger, off.scroll_trigger, off.layer_a, off.layer_b):
                    out.append("drag scroll that starts by itself")
                if e.vertical_pct != 100:
                    out.append(f"vertical speed ({e.vertical_pct} %)")
                if e.accel_smooth_ms and cfg.hardware.accel_enabled:
                    out.append(f"averaged acceleration ({e.accel_smooth_ms} ms)")
                if e.wiggle_toggle:
                    out.append("wiggle the ball for drag scroll")
                if e.straighten_pct:
                    out.append("straightened drag scroll")
        elif self.page == "gestures" and cfg.gestures.four_way_only:
            out.append("only four directions")
        return out

    def _update_expert_note(self) -> None:
        items = self._expert_in_use() if self.ui_mode == BASIC else []
        count = "1 expert setting is" if len(items) == 1 else f"{len(items)} expert settings are"
        self.lbl_expert_note.setText(f"<b>{count} in use here:</b> {', '.join(items)}. "
                                     "<a href='expert' style='color:#1f5f90'>Show in expert mode</a>")
        self.expert_note.setVisible(bool(items))
