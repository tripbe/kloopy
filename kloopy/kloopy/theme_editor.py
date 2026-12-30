"""The theme editor of the gesture guide's settings: a copy of a theme, changed and saved as
one of the user's own (ring_themes), with a live preview and a readability check."""

from __future__ import annotations

from dataclasses import replace
from typing import Dict, List, Optional

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QFont, QIcon, QPixmap
from PyQt6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QDialog,
    QDialogButtonBox,
    QFontComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from . import hud, ring_themes as rt
from .hud import HudSettings, RingTheme, contrast

TEXT_MIN = 4.5   # text on the disc and on the boxes
LIT_MIN = 3.0    # the lit box's text: bold, and only one at a time

COLOR_LABELS = (("back", "Background"), ("text", "Text"), ("accent", "Highlight"),
                ("box", "Boxes and slices"), ("edge", "Edge lines"), ("line", "Ball's line"),
                ("lit_text", "Text when lit"))
NUMBER_LABELS = (("back_alpha", "Background solid", " %"), ("box_alpha", "Boxes solid", " %"),
                 ("corner", "Corner radius", " %"), ("line_width", "Ball's line width", " px"),
                 ("edge_width", "Edge line width", " px"))
# what "automatic" amounts to for a number, for the editor's field
AUTO_NUMBERS = {"back_alpha": 89, "box_alpha": 100, "corner": 33, "line_width": 3, "edge_width": 2}


def _hex(c: QColor) -> str:
    return QColor(c).name()


def theme_file_from(theme: RingTheme, name: str) -> rt.ThemeFile:
    """A theme file that looks like `theme` (for "Edit a copy" of a built-in one)."""
    colors = {"back": _hex(theme.back), "text": _hex(theme.text), "accent": _hex(theme.accent)}
    for key in ("box", "edge", "line", "lit_text"):
        value = getattr(theme, key)
        if value is not None:
            colors[key] = _hex(value)
    numbers: Dict[str, float] = {}
    if theme.alpha != 228:
        numbers["back_alpha"] = round(theme.alpha / 2.55, 2)  # exact: 205 stays 205
    if theme.box_alpha is not None:
        numbers["box_alpha"] = round(theme.box_alpha / 2.55, 2)
    if theme.corner is not None:
        numbers["corner"] = round(theme.corner * 100)
    for key in ("line_width", "edge_width"):
        if getattr(theme, key) is not None:
            numbers[key] = getattr(theme, key)
    if theme.edge is not None and "edge_width" not in numbers:
        numbers["edge_width"] = 2  # the built-in edge (high contrast) is 2 px wide on panels
    return rt.ThemeFile(rt.check_name(name[:rt.MAX_NAME]), colors, numbers, theme.font)


SEE_THROUGH_NOTE = ("The background is see-through: how readable the text on it is depends on what is "
                    "behind the ring.")


def readability(theme: RingTheme) -> List[str]:
    """What is hard to read with these colours, in words for the user; [] for nothing. With a
    see-through disc, text on it can't be checked: the desktop behind it decides."""
    out = []
    if not theme.see_through and contrast(theme.text, theme.back) < TEXT_MIN:
        out.append(f"The text is hard to read on the background ({contrast(theme.text, theme.back):.1f}:1).")
    if theme.box is not None and contrast(theme.text, theme.box) < TEXT_MIN:
        out.append(f"The text is hard to read on the boxes ({contrast(theme.text, theme.box):.1f}:1).")
    if contrast(theme.on_accent, theme.accent) < LIT_MIN:
        out.append(f"The lit text is hard to read on the highlight ({contrast(theme.on_accent, theme.accent):.1f}:1).")
    return out


def _towards_readable(color: QColor, *against: QColor, needed: float) -> QColor:
    """`color` moved towards black or white (whichever reads better) until it reads on all."""
    best = QColor("black") if min(contrast(QColor("black"), a) for a in against) >= \
        min(contrast(QColor("white"), a) for a in against) else QColor("white")
    c = QColor(color)
    for _ in range(20):
        if min(contrast(c, a) for a in against) >= needed:
            break
        c = hud._mix(c, best, 0.15)
    return c


def fix_readability(theme: rt.ThemeFile) -> rt.ThemeFile:
    """The theme with its text (and lit text) moved towards black or white until readable."""
    rendered = hud.theme_from_file(theme)
    colors = dict(theme.colors)
    against = [rendered.back] + ([rendered.box] if rendered.box is not None else [])
    colors["text"] = _hex(_towards_readable(rendered.text, *against, needed=TEXT_MIN))
    if contrast(rendered.on_accent, rendered.accent) < LIT_MIN:
        colors["lit_text"] = _hex(_towards_readable(rendered.on_accent, rendered.accent, needed=LIT_MIN + 0.5))
    return replace(theme, colors=colors)


class ThemeEditor(QDialog):
    """Change a copy of a theme. result_theme is the theme to save, after accept()."""

    def __init__(self, theme: rt.ThemeFile, look: HudSettings, title: str = "Edit Theme",
                 parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        from .hud_preview import GuidePreview  # the settings window's preview, for the same picture

        self.setWindowTitle(title)
        self._look = look
        self._colors = dict(theme.colors)
        self._numbers = dict(theme.numbers)  # exact values, kept while a field isn't changed
        self.result_theme: Optional[rt.ThemeFile] = None
        lay = QVBoxLayout(self)
        both = QHBoxLayout()
        form = QFormLayout()
        both.addLayout(form, 1)
        self.preview = GuidePreview()
        both.addWidget(self.preview)
        lay.addLayout(both)

        self.ed_name = QLineEdit(theme.name)
        self.ed_name.setMaxLength(rt.MAX_NAME)
        form.addRow("Name:", self.ed_name)

        self.color_buttons: Dict[str, QPushButton] = {}
        self.auto_colors: Dict[str, QCheckBox] = {}
        for key, label in COLOR_LABELS:
            btn = self.color_buttons[key] = QPushButton("Choose…")
            btn.setAutoDefault(False)
            btn.setAccessibleName(label)
            btn.clicked.connect(lambda _=False, k=key: self._pick(k))
            row = [btn]
            if key not in rt.REQUIRED_COLORS:
                auto = self.auto_colors[key] = QCheckBox("Automatic")
                auto.setChecked(key not in self._colors)
                auto.toggled.connect(lambda on, k=key: self._auto_color(k, on))
                row.append(auto)
            form.addRow(f"{label}:", self._row(*row))
            self._show(key)

        self.spins: Dict[str, QSpinBox] = {}
        self.auto_numbers: Dict[str, QCheckBox] = {}
        for key, label, suffix in NUMBER_LABELS:
            lo, hi = rt.NUMBERS[key]
            spin = self.spins[key] = QSpinBox()
            spin.setRange(int(lo), int(hi))
            spin.setSuffix(suffix)
            spin.setValue(int(round(theme.numbers.get(key, AUTO_NUMBERS[key]))))
            auto = self.auto_numbers[key] = QCheckBox("Automatic")
            auto.setChecked(key not in theme.numbers)
            spin.setEnabled(key in theme.numbers)
            auto.toggled.connect(lambda on, s=spin: (s.setEnabled(not on), self._changed()))
            spin.valueChanged.connect(self._changed)
            form.addRow(f"{label}:", self._row(spin, auto))

        self.cmb_font = QFontComboBox()
        self.chk_system_font = QCheckBox("The system's font")
        self.chk_system_font.setChecked(not theme.font or not hud.font_installed(theme.font))
        if theme.font and hud.font_installed(theme.font):
            self.cmb_font.setCurrentFont(QFont(theme.font))
        self.cmb_font.setEnabled(not self.chk_system_font.isChecked())
        self.chk_system_font.toggled.connect(lambda on: (self.cmb_font.setEnabled(not on), self._changed()))
        self.cmb_font.currentFontChanged.connect(self._changed)
        form.addRow("Font:", self._row(self.cmb_font, self.chk_system_font))

        self.lbl_readable = QLabel()
        self.lbl_readable.setWordWrap(True)
        self.lbl_readable.setTextFormat(Qt.TextFormat.PlainText)
        self.btn_fix = QPushButton("Make It Readable")
        self.btn_fix.setAutoDefault(False)
        self.btn_fix.clicked.connect(self._fix)
        lay.addWidget(self.lbl_readable)
        lay.addWidget(self.btn_fix, 0, Qt.AlignmentFlag.AlignLeft)

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        lay.addWidget(self.buttons)
        self.ed_name.textChanged.connect(self._changed)
        self._changed()

    @staticmethod
    def _row(*widgets: QWidget) -> QWidget:
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        for x in widgets:
            h.addWidget(x)
        h.addStretch(1)
        return w

    # -- the theme as it is now --

    def theme(self) -> rt.ThemeFile:
        """The theme as the fields have it (the name not checked yet)."""
        colors = {k: v for k, v in self._colors.items()
                  if k in rt.REQUIRED_COLORS or not self.auto_colors[k].isChecked()}
        numbers = {}
        for k, spin in self.spins.items():
            if self.auto_numbers[k].isChecked():
                continue
            exact = self._numbers.get(k)
            numbers[k] = exact if exact is not None and int(round(exact)) == spin.value() else float(spin.value())
        font = "" if self.chk_system_font.isChecked() else self.cmb_font.currentFont().family()
        return rt.ThemeFile(self.ed_name.text().strip(), colors, numbers, font[:rt.MAX_FONT])

    def _changed(self, *_args) -> None:
        theme = self.theme()
        rendered = hud.theme_from_file(theme)
        self.preview.ring.theme = lambda: rendered
        self.preview.show_look(self._look)
        problems = readability(rendered)
        note = [SEE_THROUGH_NOTE] if rendered.see_through else []
        self.lbl_readable.setText(" ".join(problems + note) if problems or note else "Easy to read.")
        self.btn_fix.setVisible(bool(problems))
        try:
            rt.check_name(theme.name)
            name_ok = True
        except rt.ThemeError:
            name_ok = False
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setEnabled(name_ok)

    def _show(self, key: str) -> None:
        btn = self.color_buttons[key]
        value = self._colors.get(key)
        auto = key in self.auto_colors and self.auto_colors[key].isChecked()
        btn.setEnabled(not auto)
        if value and not auto:
            pm = QPixmap(16, 16)
            pm.fill(QColor(value))
            btn.setIcon(QIcon(pm))
            btn.setText(value)
        else:
            btn.setIcon(QIcon())
            btn.setText("Choose…")

    def _auto_color(self, key: str, on: bool) -> None:
        if not on and key not in self._colors:  # start from what "automatic" looked like
            rendered = hud.theme_from_file(self.theme())
            start = {"box": rendered.back.lighter(130), "edge": rendered.faded(110), "line": rendered.accent,
                     "lit_text": rendered.on_accent}[key]
            self._colors[key] = QColor(start.rgb()).name()
        self._show(key)
        self._changed()

    def _pick(self, key: str) -> None:
        start = QColor(self._colors.get(key, "#808080"))
        c = QColorDialog.getColor(start, self, dict(COLOR_LABELS)[key])
        if c.isValid():
            self.set_color(key, c.name())

    def set_color(self, key: str, value: str) -> None:
        self._colors[key] = QColor(value).name()
        if key in self.auto_colors:
            self.auto_colors[key].setChecked(False)
        self._show(key)
        self._changed()

    def _fix(self) -> None:
        fixed = fix_readability(self.theme())
        for key, value in fixed.colors.items():
            if self._colors.get(key) != value:
                self.set_color(key, value)

    def accept(self) -> None:
        theme = self.theme()
        try:
            rt.check_name(theme.name)
            rt.parse(theme.to_json().encode("utf-8"))  # all of it as a file would be
        except rt.ThemeError:
            return
        self.result_theme = theme
        super().accept()
