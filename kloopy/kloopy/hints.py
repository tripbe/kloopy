"""Basic mode's hints: one line above a page, one at a time, each with "Got it". A hint that was answered doesn't
come again (ui_state "hints_done"). Not in expert mode and not while the tour runs.
"""

from __future__ import annotations

from typing import List, Optional, Tuple

from PyQt6.QtWidgets import QFrame, QHBoxLayout, QPushButton, QWidget

from . import tour
from .basic_ui import WrappedLabel

BASIC = "basic"
HINT_STYLE = ("QFrame#hint { border: 1px solid palette(mid); border-radius: 6px; background: palette(base); }")
# key, the page it is on, the button that leads on: (its text, the page it goes to) or None
HINTS: Tuple[Tuple[str, str, Optional[str]], ...] = (
    ("left-click", "buttons", None),
    ("firmware", "buttons", "firmware"),
    ("flick", "gestures", None),
    ("acceleration", "pointer", None),
)


class HintBar(QFrame):
    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("hint")
        self.setStyleSheet(HINT_STYLE)
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 6, 8, 6)
        self.label = WrappedLabel("")
        row.addWidget(self.label, stretch=1)
        self.btn_go = QPushButton("Show me")
        row.addWidget(self.btn_go)
        self.btn_done = QPushButton("Got it")
        self.btn_done.setToolTip("This hint doesn't come again")
        row.addWidget(self.btn_done)
        self.hide()


class HintsMixin:
    """MainWindow's part: which hint the page gets."""

    _hint: Optional[Tuple[str, str, Optional[str]]] = None

    def _build_hint_bar(self) -> QWidget:
        self.hint_bar = HintBar()
        self.hint_bar.btn_done.clicked.connect(self._hint_done)
        self.hint_bar.btn_go.clicked.connect(self._hint_go)
        return self.hint_bar

    def _hints_done(self) -> List[str]:
        done = self.profile_store.load_ui_state().get("hints_done")
        return [k for k in done if isinstance(k, str)] if isinstance(done, list) else []

    def _hint_text(self, key: str) -> str:
        """"" when the hint has nothing to say for this trackball."""
        model, own = self.model, self._has_custom_fw
        if key == "left-click":
            if model.real_cols < 2:
                return ""
            return ("Click a button in the picture, then what it should do. Keep a left click somewhere"
                    + (": the two small top buttons are good places for Back and Forward." if model.model_id == "aplus"
                       else "."))
        if key == "firmware":
            if own or not model.supports_custom_fw or not self._page_available("firmware"):
                return ""
            return ("Your own gestures, LED colours and speeds need Kloopy's firmware. Installing it takes a minute, "
                    "and your buttons are backed up first.")
        if key == "flick":
            was, self.current_layer = self.current_layer, self._base_layer()
            try:
                how = self._gesture_button_words()
            finally:
                self.current_layer = was
            if not how:
                return ""
            return f"{how} Let go, and the gesture is done. To change one: click a direction in the ring, then an action."
        if key == "acceleration":
            basic = getattr(self, "basic_pointer", None)
            if basic is None or not basic.chk_accel.isVisibleTo(basic) or basic.chk_accel.isChecked():
                return ""
            return ("Too fast for small things? Try “Pointer acceleration” before Sniper: slow movements get "
                    "precise, fast ones still cross the screen.")
        return ""

    def _show_hint(self) -> None:
        if not hasattr(self, "hint_bar"):
            return
        self._hint = None
        if self.ui_mode == BASIC and not self._no_trackball and not self._tour_on:
            done = self._hints_done()
            for hint in HINTS:
                key, page, _go = hint
                if page == self.page and key not in done and self._hint_text(key):
                    self._hint = hint
                    break
        bar = self.hint_bar
        bar.setVisible(self._hint is not None)
        if self._hint is not None:
            key, _page, go = self._hint
            bar.label.setText(self._hint_text(key))
            bar.btn_go.setVisible(go is not None)
            if go is not None:
                bar.btn_go.setText(f"Show me: {tour.title(go)}")

    def _hint_done(self) -> None:
        if self._hint is not None:
            done = self._hints_done()
            if self._hint[0] not in done:
                self.profile_store.update_ui_state(hints_done=done + [self._hint[0]])
        self._show_hint()  # the page's next one, if it has one

    def _hint_go(self) -> None:
        if self._hint is not None and self._hint[2]:
            page = self._hint[2]
            self._hint_done()
            self.show_page(page)
