"""Basic mode's first page: what the trackball does now, in plain words, as Ploopy's own sheet shows it. Every
button and wheel of the layer in the picture, the gestures, and how to get onto the layer and back. A click
leads to the page where it is changed. Also basic mode's layer tabs: only the layers in use, "Add a layer…"
and the line under them (MainWindow's part).
"""

from __future__ import annotations

from typing import List, Optional, Sequence, Set, Tuple

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from . import basic_words
from .basic_ui import TILE_STYLE, WrappedLabel, basic_name, heading, muted
from .gesture_compass import GestureCompassWidget
from .tour import TourOffer, TourPanel
from .way_out import GESTURE_KEYS, TRANSPARENT

BASIC = "basic"
LINK_STYLE = ("QPushButton { border: none; color: palette(link); text-align: left; padding: 0; }"
              "QPushButton:hover, QPushButton:focus { text-decoration: underline; }")


class OverviewPage(QWidget):
    """Rows for the buttons and wheels, the gesture wheel, a few facts. It only shows: `show_state` fills it."""

    buttonChosen = pyqtSignal(int)  # a button's column
    gestureChosen = pyqtSignal(int)  # a direction, -1: the Gestures page as it is
    pageChosen = pyqtSignal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.tour = TourPanel()  # in place of the page, while the tour runs
        self.tour.hide()
        outer.addWidget(self.tour)
        self.body = QWidget()
        outer.addWidget(self.body)
        v = QVBoxLayout(self.body)
        self.offer = TourOffer()
        self.offer.hide()
        v.addWidget(self.offer)
        top = QHBoxLayout()
        self.title = heading("")
        top.addWidget(self.title, stretch=1)
        self.btn_tour = self._link("Take the tour", lambda: None)
        self.btn_tour.setToolTip("What the buttons, the ball and the layers do, step by step. It changes nothing")
        top.addWidget(self.btn_tour)
        v.addLayout(top)
        self.lbl_intro = muted("")
        self.lbl_intro.setWordWrap(True)
        v.addWidget(self.lbl_intro)
        self.lbl_layer = WrappedLabel("")
        self.lbl_layer.setTextFormat(Qt.TextFormat.PlainText)
        v.addWidget(self.lbl_layer)
        self._rows_box = QWidget()
        self._rows_box.setStyleSheet(TILE_STYLE)
        self._rows = QGridLayout(self._rows_box)
        self._rows.setContentsMargins(0, 4, 0, 4)
        self._rows.setColumnStretch(1, 1)
        self._rows.setColumnStretch(3, 1)
        v.addWidget(self._rows_box)
        self.rows: List[QPushButton] = []

        self.gesture_box = QWidget()
        g = QHBoxLayout(self.gesture_box)
        g.setContentsMargins(0, 6, 0, 0)
        self.wheel = GestureCompassWidget()
        self.wheel.set_plain(True)
        self.wheel.set_marked(False)
        self.wheel.setAcceptDrops(False)
        self.wheel.setMinimumSize(230, 230)
        self.wheel.setAccessibleName("Gestures, as they are now")
        self.wheel.directionSelected.connect(self.gestureChosen.emit)
        g.addWidget(self.wheel, stretch=3)
        side = QVBoxLayout()
        side.addWidget(heading("Gestures", 1.05))
        self.lbl_gestures = WrappedLabel("")
        self.lbl_gestures.setTextFormat(Qt.TextFormat.PlainText)
        side.addWidget(self.lbl_gestures)
        self.btn_gestures = self._link("Change the gestures", lambda: self.gestureChosen.emit(-1))
        side.addWidget(self.btn_gestures)
        side.addStretch(1)
        g.addLayout(side, stretch=2)
        v.addWidget(self.gesture_box)

        self.facts = QGridLayout()
        self.facts.setContentsMargins(0, 8, 0, 0)
        self.facts.setColumnStretch(1, 1)
        v.addLayout(self.facts)
        self.fact_rows: List[Tuple[QLabel, QPushButton]] = []
        v.addStretch(1)

    def _link(self, text: str, then) -> QPushButton:
        b = QPushButton(text)
        b.setStyleSheet(LINK_STYLE)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.clicked.connect(then)
        return b

    def show_tour(self, on: bool) -> None:
        self.tour.setVisible(on)
        self.body.setVisible(not on)

    def show_state(self, name: str, layer_line: str, rows: Sequence[Tuple[int, str, str]],
                   gestures: Optional[Tuple[Sequence[int], bool]], gesture_line: str,
                   facts: Sequence[Tuple[str, str, str]]) -> None:
        """rows: (column, what it is, what it does); gestures: (the eight actions, only four directions) or None
        when they can't be shown; facts: (text, link's text, page)."""
        self.title.setText(f"Your {name}")
        self.lbl_intro.setText("This is what it does now. Click a line to change it.")
        self.lbl_layer.setText(layer_line)
        self.lbl_layer.setVisible(bool(layer_line))
        while self._rows.count():
            old = self._rows.takeAt(0).widget()
            if old is not None:
                old.setParent(None)
                old.deleteLater()
        self.rows = []
        plain = [r for r in rows if "\n" not in r[2]]
        self._rows.setColumnStretch(3, 1 if len(plain) > 3 else 0)
        half = (len(plain) + 1) // 2 if len(plain) > 3 else len(plain)  # many buttons: two columns, read downwards
        at, below = 0, half
        for col, what, does in rows:
            label = QLabel(what)
            b = QPushButton(does.replace("&", "&&"))  # a name with "&" in it: no shortcut mark
            b.setAccessibleName(f"{what}: {does}".replace("\n", ", "))
            b.setToolTip("Change what it does")
            b.clicked.connect(lambda _on=False, c=col: self.buttonChosen.emit(c))
            label.setBuddy(b)
            if "\n" in does:  # a wheel: the whole width
                self._rows.addWidget(label, below, 0)
                self._rows.addWidget(b, below, 1, 1, 3)
                below += 1
            else:
                self._rows.addWidget(label, at % half, 0 if at < half else 2)
                self._rows.addWidget(b, at % half, 1 if at < half else 3)
                at += 1
            self.rows.append(b)
        self.gesture_box.setVisible(bool(gesture_line))
        self.wheel.setVisible(gestures is not None)
        self.btn_gestures.setVisible(gestures is not None)
        if gestures is not None:
            self.wheel.set_state(list(gestures[0]), gestures[1])
            self.wheel.set_marked(False)
        self.lbl_gestures.setText(gesture_line)
        for old in (w for pair in self.fact_rows for w in pair):
            old.setParent(None)
            old.deleteLater()
        self.fact_rows = []
        for n, (text, link_text, page) in enumerate(facts):
            label = QLabel(text)
            link = self._link(link_text, lambda _on=False, p=page: self.pageChosen.emit(p))
            self.facts.addWidget(label, n, 0)
            self.facts.addWidget(link, n, 1)
            self.fact_rows.append((label, link))


class OverviewMixin:
    """MainWindow's part: it fills the page, and keeps basic mode's layer tabs short."""

    def _build_start_page(self) -> OverviewPage:
        self.start_page = OverviewPage()
        self.start_page.buttonChosen.connect(self._start_to_button)
        self.start_page.gestureChosen.connect(self._start_to_gesture)
        self.start_page.pageChosen.connect(self.show_page)
        self._build_tour()
        return self.start_page

    def _start_to_button(self, col: int) -> None:
        self.show_page("buttons")
        self._on_button_selected(col)

    def _start_to_gesture(self, direction: int) -> None:
        if self.show_page("gestures") and direction >= 0:
            self.custom_fw_panel.select_gesture(direction)
            self._on_gesture_selected(direction)

    # ---- what the page shows -----------------------------------------------
    def _start_rows(self) -> List[Tuple[int, str, str]]:
        layer, model = self.current_layer, self.model
        cfg = self._layer_key_cfg()
        names = self.layer_action_names.get(layer)
        rows = []
        for col in range(model.real_cols):
            code = self.keymap[layer][col]
            does = self._macro_name(code) or basic_name(code, names)
            if code == TRANSPARENT and layer != self._base_layer():
                does = f"As on the {basic_words.layer_word(self._base_layer())}"
            hold = basic_words.hold_words(code)
            only_hold = code == GESTURE_KEYS[0]  # pressing it alone does nothing
            wheel = model.has_wheels and "Wheel" in model.buttons[col].name
            if wheel:
                turn = basic_words.wheel_turn_words(cfg if model.model_id == "aplus" else None, layer, col == 7,
                                                    lambda kc: self._macro_name(kc) or basic_name(kc, names))
                does = f"Turn: {turn}\n" + (f"Hold: {hold}" if only_hold else f"Press: {does}"
                                            + (f"\nHold: {hold}" if hold else ""))
                what = f"{model.buttons[col].name.split()[0]} wheel"
            else:
                does = f"Hold: {hold}" if only_hold else does + (f" · hold: {hold}" if hold else "")
                what = "Button" if model.real_cols == 1 else f"Button {col + 1}"
            rows.append((col, what, does))
        return rows

    def _gesture_button_words(self) -> str:
        """"Hold the left wheel and flick the ball.": the button that makes gestures on this layer."""
        layer, base = self.current_layer, self._base_layer()
        for col in range(self.model.real_cols):
            code = self.keymap[layer][col]
            if code == TRANSPARENT:
                code = self.keymap[base][col]
            if code in GESTURE_KEYS:
                how = "Hold" if code in GESTURE_KEYS[:2] else "Press"
                return f"{how} {basic_words.button_words(self.model, col)} and flick the ball."
        return ""

    def _refresh_start(self) -> None:
        if not hasattr(self, "start_page"):
            return
        self._tour_check()
        if self.page != "overview":
            return
        panel, model = self.custom_fw_panel, self.model
        own = self._has_custom_fw
        how = self._gesture_button_words()
        gestures, line = None, ""
        if own and self._page_available("gestures"):
            if panel.cfg.gestures.enabled:
                gestures = (panel._compass_codes(), panel.chk_gest_4way.isChecked())
                line = how or "No button starts gestures on this layer yet."
                gestures = gestures if how else None
            else:
                line = "Gestures are switched off."
        elif not own and model.model_id == "aplus":
            line = ((how or "Hold the gesture button and flick the ball.")
                    + " Your A+ knows eight gestures. To choose your own, it needs Kloopy's firmware.")
        facts = []
        if self._page_available("pointer"):
            hand = "left" if self._is_left() else "right"
            facts.append((f"Set up for the {hand} hand." if self._hardware() is not None else "Speed and scrolling.",
                          "Pointer && Scrolling", "pointer"))
        if self._page_available("firmware"):
            facts.append(("Kloopy's firmware is on it." if own else
                          "Ploopy's firmware is on it: buttons can be changed; gestures, speeds and colours can't.",
                          "Firmware", "firmware"))
        if self._page_available("profiles"):
            facts.append(("Want to start over, or keep this setup?", "Profiles", "profiles"))
        base = self._base_layer()
        layer_line = "" if self.current_layer == base else (
            f"{basic_words.layer_word(self.current_layer)[0].upper()}{basic_words.layer_word(self.current_layer)[1:]}. "
            + basic_words.layer_sentence(self.keymap, model, self._layer_key_cfg(), self.current_layer)).strip()
        self.start_page.show_state(model.short_name, layer_line, self._start_rows(), gestures, line, facts)
        self.start_page.offer.setVisible(self._tour_wanted())
        self.start_page.btn_tour.setVisible(not self._tour_wanted())
        self._tour_light()

    # ---- basic mode's layer tabs -------------------------------------------
    _added_layers: Set[int] = set()  # empty layers the user asked for, until the window closes

    def _build_layer_words(self) -> QWidget:
        """The line under the tabs, and "Add a layer…" beside them."""
        self.btn_add_layer = QPushButton("Add a layer…")
        self.btn_add_layer.setToolTip("Another set of actions for the same buttons, for example for one program")
        self.btn_add_layer.clicked.connect(self._add_basic_layer)
        row = self.layer_row.layout()
        row.insertWidget(row.indexOf(self.layer_bar) + 1, self.btn_add_layer)
        self.lbl_layer_words = muted("")
        self.lbl_layer_words.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_layer_words.setWordWrap(True)
        return self.lbl_layer_words

    def _spare_layers(self) -> List[int]:
        """Unused layers that basic mode doesn't show."""
        return sorted(self._unused_layers() - self._added_layers - {self.current_layer} - self._fixed_layers())

    def _add_basic_layer(self) -> None:
        spare = self._spare_layers()
        if not spare:
            return
        self._added_layers = self._added_layers | {spare[0]}
        self._show_used_layers()
        self.layer_combo.setCurrentIndex(spare[0])
        self._report("A new, empty layer. Its buttons do the same as on the first layer until you change them.")

    def _show_layer_words(self) -> None:
        if not hasattr(self, "lbl_layer_words"):
            return
        basic = self.ui_mode == BASIC
        names = [n.split(": ", 1)[-1] for n in self.layer_names]
        basic_words.set_layer_names(names)
        self.btn_add_layer.setVisible(basic and bool(self._spare_layers()))
        show = basic and self.layer_row.isVisibleTo(self) and self.page != "overview" and len(self.keymap) > 1
        if show:
            self.lbl_layer_words.setText(basic_words.layer_sentence(
                self.keymap, self.model, self._layer_key_cfg(), self.current_layer))
        self.lbl_layer_words.setVisible(show and bool(self.lbl_layer_words.text()))
        self.canvas.set_layer_word(names[self.current_layer] if basic and self.current_layer < len(names) else "")


