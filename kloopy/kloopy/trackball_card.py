"""A card with one trackball: its picture, where buttons light up while they are pressed, and what tells it apart
from another one of its model."""

from __future__ import annotations

from typing import List, Optional

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget

from . import firmware_log, trackball_names
from .basic_ui import heading
from .canvas import TrackballCanvas
from .devices import DeviceModel, buttons_only
from .hid_device import DiscoveredDevice
from .name_dialog import ask_name


def told_apart_by(found: DiscoveredDevice) -> List[str]:
    """For the screen only: a serial number, short or not, never goes into logs, files or reports."""
    out = []
    if found.short_serial:
        out.append(f"Serial …{found.short_serial}")
    if found.usb_port:
        out.append(f"USB {found.usb_port}")
    return out


class TrackballCard(QFrame):
    """title: what this one is for. warn: it gets overwritten; told by a sign, a dashed frame and words, not
    by colour alone."""

    named = pyqtSignal()

    def __init__(self, title: str, model: DeviceModel, warn: bool = False, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.found: Optional[DiscoveredDevice] = None
        self._title, self.warns = title, warn
        self.setObjectName("card")
        self.setStyleSheet("#card { border: %s; border-radius: 8px; }" % (
            "3px dashed #d9480f" if warn else "2px solid palette(mid)"))
        v = QVBoxLayout(self)
        self.lbl_title = heading(("⚠ " if warn else "") + title, 1.1)
        top = QHBoxLayout()
        top.addWidget(self.lbl_title, stretch=1)
        self.btn_name = QPushButton("Name It…")
        self.btn_name.setToolTip("Give this trackball a name, so you can tell it from the other one next time")
        self.btn_name.setAutoDefault(False)
        self.btn_name.clicked.connect(self._ask_name)
        top.addWidget(self.btn_name)
        v.addLayout(top)
        self.stack = QStackedWidget()
        self.lbl_empty = QLabel("Press a button on it")
        self.lbl_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_empty.setWordWrap(True)
        self.stack.addWidget(self.lbl_empty)
        self.picture = TrackballCanvas(model=buttons_only(model))
        self.picture.set_model(buttons_only(model))
        self.picture.setMinimumSize(150, 164)
        self.picture.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.picture.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)  # only to look at
        self.picture.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.picture.set_show_codes(False)
        self.picture.set_wheel_turn_labels("", "")
        self.picture._selected_col = -1
        self.stack.addWidget(self.picture)
        v.addWidget(self.stack, stretch=1)
        self.lbl_about = QLabel()
        self.lbl_about.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_about.setWordWrap(True)
        v.addWidget(self.lbl_about)
        self._name = model.short_name
        self.clear()

    def clear(self) -> None:
        self.found = None
        self.stack.setCurrentWidget(self.lbl_empty)
        self.lbl_about.setText("\n" * 2)  # as high as with a trackball
        self.btn_name.hide()
        self.show_pressed([])

    def show_trackball(self, found: Optional[DiscoveredDevice], keys: List[int]) -> None:
        """keys: its buttons on layer 0."""
        self.found = found
        self.show_about()
        self.show_keys(keys)
        self.stack.setCurrentWidget(self.picture)

    def set_title(self, title: str) -> None:
        self._title = title
        self.lbl_title.setText(title)
        self.lbl_title.setVisible(bool(title))

    def show_about(self) -> None:
        found = self.found
        name = trackball_names.get(found.serial) if found is not None else ""
        self.btn_name.setVisible(found is not None and bool(found.serial) and not name)
        lines = [trackball_names.title(found) if name else self._name]
        if found is not None:
            lines.append(" · ".join(told_apart_by(found)))
            # without a serial number the record can't tell two of a model apart
            last = firmware_log.history(found.model.model_id, found.serial)[:1] if found.serial else []
            if last:
                lines.append(f"Flashed by Kloopy: {last[0].when}")
        self.lbl_about.setText("\n".join(filter(None, lines)))

    def _ask_name(self) -> None:
        if self.found is not None and ask_name(self.found, self):
            self.show_about()
            self.named.emit()

    def show_keys(self, keys: List[int]) -> None:
        self.picture.set_layer_state(0, keys)

    def show_pressed(self, pressed: List[bool]) -> None:
        self.picture.set_pressed_cols(pressed or [False] * len(self.picture._pressed_cols))
        self.setAccessibleName(f"{self._title or self._name}: {'pressed' if any(pressed) else 'not pressed'}")
