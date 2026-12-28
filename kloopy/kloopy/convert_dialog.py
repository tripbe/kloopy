"""The window "Convert for Another System": what is converted, from where, to where. It changes nothing itself."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
)

from .basic_ui import MAIN_STYLE, WrappedLabel, heading
from .macro_presets import SYSTEMS


@dataclass(frozen=True)
class LayerInfo:
    index: int
    name: str
    used: int  # buttons that aren't transparent
    fixed: bool = False  # the trackball starts on it, so it can't be replaced


@dataclass(frozen=True)
class Choice:
    """layer None: the whole setup."""

    old: str
    new: str
    layer: Optional[int] = None
    into: Optional[int] = None


class ConvertDialog(QDialog):
    def __init__(self, title: str, layers: Sequence[LayerInfo], old: str = "", layer: Optional[int] = None,
                 gestures_per_layer: bool = False, parent=None) -> None:
        """title: which setup. old: the suggested system. layer: start with "One layer" and this one."""
        super().__init__(parent)
        self.setWindowTitle("Convert for Another System")
        self._layers, self._per_layer = list(layers), gestures_per_layer
        self.choice: Optional[Choice] = None
        v = QVBoxLayout(self)
        v.addWidget(heading("Convert for another system"))
        self.lbl_setup = WrappedLabel(f"Setup: {title}")
        self.lbl_setup.setTextFormat(Qt.TextFormat.PlainText)
        v.addWidget(self.lbl_setup)
        form = QFormLayout()
        self.cmb_from, self.cmb_to = QComboBox(), QComboBox()
        self.cmb_to.addItem("Choose…", "")
        for box in (self.cmb_from, self.cmb_to):
            for name in SYSTEMS:
                box.addItem(name, name)
            box.currentIndexChanged.connect(lambda _i: self._check())
        self.cmb_from.setCurrentIndex(max(0, self.cmb_from.findData(old)))
        form.addRow("Made for:", self.cmb_from)
        form.addRow("Convert to:", self.cmb_to)
        v.addLayout(form)
        self.rb_all = QRadioButton("The whole setup")
        self.rb_one = QRadioButton("One layer:")
        group = QButtonGroup(self)
        for rb in (self.rb_all, self.rb_one):
            group.addButton(rb)
        v.addWidget(self.rb_all)
        row = QHBoxLayout()
        row.addWidget(self.rb_one)
        self.cmb_layer, self.cmb_into = QComboBox(), QComboBox()
        for info in self._layers:
            text = f"{info.index} · {info.name}"
            self.cmb_layer.addItem(text, info.index)
            if not info.fixed:
                self.cmb_into.addItem(f"{text} ({f'{info.used} in use' if info.used else 'empty'})", info.index)
        row.addWidget(self.cmb_layer, stretch=1)
        row.addWidget(QLabel("into:"))
        row.addWidget(self.cmb_into, stretch=1)
        v.addLayout(row)
        self.rb_one.setEnabled(self.cmb_into.count() > 0 and len(self._layers) > 1)
        self.lbl_layer = WrappedLabel()
        self.lbl_layer.setTextFormat(Qt.TextFormat.PlainText)
        v.addWidget(self.lbl_layer)
        note = WrappedLabel("Kloopy knows the usual shortcuts of each system. If you changed shortcuts in your system, check "
                            "those yourself. Nothing is written yet: you see the result first.")
        note.setStyleSheet("color: gray;")
        v.addWidget(note)
        v.addStretch(1)
        row = QHBoxLayout()
        row.addStretch(1)
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setAutoDefault(False)
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_show = QPushButton("Show Preview")
        self.btn_show.setStyleSheet(MAIN_STYLE)
        self.btn_show.setDefault(True)
        self.btn_show.clicked.connect(self._done)
        row.addWidget(self.btn_cancel)
        row.addWidget(self.btn_show)
        v.addLayout(row)
        if layer is not None:
            self.cmb_layer.setCurrentIndex(max(0, self.cmb_layer.findData(layer)))
        self._suggest_target()
        (self.rb_one if layer is not None and self.rb_one.isEnabled() else self.rb_all).setChecked(True)
        self.cmb_layer.currentIndexChanged.connect(lambda _i: self._suggest_target())
        self.cmb_into.currentIndexChanged.connect(lambda _i: self._check())
        self.rb_one.toggled.connect(lambda _on: self._check())
        self.resize(480, 360)
        self._check()

    def _suggest_target(self) -> None:
        """The first empty layer; without one the user has to look."""
        source = self.cmb_layer.currentData()
        free = [i for i in self._layers if not i.fixed and i.index != source]
        best = next((i for i in free if not i.used), free[0] if free else None)
        if best is not None:
            self.cmb_into.setCurrentIndex(self.cmb_into.findData(best.index))
        self._check()

    def _check(self) -> None:
        if not hasattr(self, "btn_show"):
            return  # still being built
        one = self.rb_one.isChecked()
        self.cmb_layer.setEnabled(one)
        self.cmb_into.setEnabled(one)
        old, new = self.cmb_from.currentData(), self.cmb_to.currentData()
        src, dst = self.cmb_layer.currentData(), self.cmb_into.currentData()
        text = ""
        if one and src == dst:
            text = "Choose another layer to put it into."
        elif one:
            used = next(i.used for i in self._layers if i.index == dst)
            text = f"Layer {src} stays as it is. " + (
                f"Layer {dst} is in use and will be replaced." if used else f"The result goes into layer {dst}, which is empty.")
            if not self._per_layer:
                text += " Gestures are the same on all layers, so they are not converted."
        self.lbl_layer.setText(text)
        self.btn_show.setEnabled(bool(new) and old != new and not (one and src == dst))

    def _done(self) -> None:
        one = self.rb_one.isChecked()
        self.choice = Choice(self.cmb_from.currentData(), self.cmb_to.currentData(),
                             self.cmb_layer.currentData() if one else None, self.cmb_into.currentData() if one else None)
        self.accept()
