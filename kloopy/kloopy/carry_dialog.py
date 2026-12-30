"""The window that asks which button becomes which, for a file made for another trackball model (model_transfer.py)."""

from __future__ import annotations

from typing import Callable, Dict, Optional

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QComboBox, QDialog, QDialogButtonBox, QGridLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from .devices import DeviceModel
from .model_transfer import Mapping, button_names, left_over, right_handed, suggest, summary


class CarryOverDialog(QDialog):
    def __init__(self, profile, target: DeviceModel, label: Callable[[int], str], parent=None) -> None:
        """label: a keycode in words."""
        super().__init__(parent)
        self._profile = profile = right_handed(profile)  # the choices are for the right hand's places
        source = profile.model
        self.setWindowTitle(f"From {source.short_name} to {target.short_name}")
        self.resize(620, 480)
        v = QVBoxLayout(self)
        whole = profile.layer_indices is None
        intro = QLabel(
            f"“{profile.name}” is for the {source.short_name}. Choose what each button of your {target.short_name} takes "
            "from it, on all layers. " + (
                "Gestures, macros and settings come along; " if whole else "Gestures and macros come along; ")
            + "scroll wheels, LEDs and the sensor's angle stay as they are. You see everything in a preview first.")
        intro.setTextFormat(Qt.TextFormat.PlainText)
        intro.setWordWrap(True)
        v.addWidget(intro)
        inner = QWidget()
        grid = QGridLayout(inner)
        grid.setColumnStretch(1, 1)
        first = suggest(source, target)
        self.combos: Dict[int, QComboBox] = {}
        for i, (col, name) in enumerate(button_names(target)):
            combo = QComboBox()
            combo.addItem("Stays as it is" if whole else "Does what the layer below does", None)
            for c, theirs in button_names(source):
                combo.addItem(f"{theirs}: {summary(profile, c, label)}", c)
            combo.setCurrentIndex(max(0, combo.findData(first[col])))
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.setAccessibleName(name)
            combo.currentIndexChanged.connect(lambda *_: self._update())
            lbl = QLabel(f"{col + 1} · {name}")
            lbl.setBuddy(combo)
            grid.addWidget(lbl, i, 0)
            grid.addWidget(combo, i, 1)
            self.combos[col] = combo
        grid.setRowStretch(len(self.combos), 1)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setWidget(inner)
        v.addWidget(area, stretch=1)
        self.lbl_left = QLabel()
        self.lbl_left.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_left.setWordWrap(True)
        v.addWidget(self.lbl_left)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.button(QDialogButtonBox.StandardButton.Ok).setText("Show in Preview")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self._label = label
        self._update()

    def mapping(self) -> Mapping:
        return {col: combo.currentData() for col, combo in self.combos.items()}

    def _update(self) -> None:
        names = dict(button_names(self._profile.model))
        lost = [f"{names[c]} ({summary(self._profile, c, self._label)})" for c in left_over(self._profile, self.mapping())]
        self.lbl_left.setText("Without a place: " + ", ".join(lost) + "." if lost else "Every button of the file has a place.")


def ask(profile, target: DeviceModel, label: Callable[[int], str], parent=None) -> Optional[Mapping]:
    dlg = CarryOverDialog(profile, target, label, parent)
    return dlg.mapping() if dlg.exec() == QDialog.DialogCode.Accepted else None
