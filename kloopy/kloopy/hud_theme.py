"""The gesture guide's colours, lines and font (RingTheme): from the settings, a theme file or the desktop."""

from __future__ import annotations

from dataclasses import dataclass, replace
import functools
from typing import TYPE_CHECKING, Optional

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QPen

from . import ring_themes

if TYPE_CHECKING:
    from .hud_settings import HudSettings


# ---------------------------------------------------------------------------
# Theme
# ---------------------------------------------------------------------------


def _mix(a: QColor, b: QColor, share: float) -> QColor:
    """Colour a with `share` (0-1) of b in it."""
    return QColor(*(round(x + (y - x) * share) for x, y in zip(a.getRgb()[:3], b.getRgb()[:3])))


def _luminance(c: QColor) -> float:
    def linear(v: float) -> float:
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    return 0.2126 * linear(c.redF()) + 0.7152 * linear(c.greenF()) + 0.0722 * linear(c.blueF())


def contrast(a: QColor, b: QColor) -> float:
    """The contrast ratio of two colours, 1 (none) to 21 (black on white)."""
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


@dataclass(frozen=True)
class RingTheme:
    """The guide's colours; everything it draws is made from these."""

    back: QColor
    text: QColor
    accent: QColor
    alpha: int = 205                # how solid the disc and the panels are
    edge: Optional[QColor] = None   # a line around everything (high contrast)
    # what a theme file may set besides; None: worked out from the three as always
    box: Optional[QColor] = None       # the boxes and slices
    box_alpha: Optional[int] = None    # ... how solid (0-255)
    line: Optional[QColor] = None      # the ball's line and dot
    lit_text: Optional[QColor] = None  # the text on the lit box or slice
    corner: Optional[float] = None     # the boxes' corner radius, share of their height
    line_width: Optional[float] = None  # the ball's line
    edge_width: Optional[float] = None  # every edge line; 0: none
    font: str = ""                     # a font family; "" or not installed: the system's

    def box_fill(self, default: QColor) -> QColor:
        """The fill of a box or slice that isn't lit: the theme's box colour, else `default`;
        "Boxes solid" also without a box colour (then in the background colour)."""
        if self.box is None:
            if self.box_alpha is None:
                return default
            c = QColor(self.back)
        else:
            c = QColor(self.box)
        c.setAlpha(255 if self.box_alpha is None else self.box_alpha)
        return c

    def pen(self, color: Optional[QColor], width: float) -> QPen:
        """An edge line in `color`, the theme's edge width instead of `width` if it has one;
        no line without a colour or with width 0."""
        if self.edge_width is not None:
            width = self.edge_width
        if color is None or width <= 0:
            return QPen(Qt.PenStyle.NoPen)
        return QPen(color, width)

    def edge_pen(self, fallback: Optional[QColor], width: float) -> QPen:
        """The edge line: the theme's edge colour, else `fallback` (None: no line)."""
        return self.pen(self.edge or fallback, width)

    def rounded(self, height: float, share: float) -> float:
        """A box's corner radius: the theme's share of its height, else `share`."""
        return height * (share if self.corner is None else self.corner)

    @property
    def line_color(self) -> QColor:
        return self.line if self.line is not None else self.accent

    PANEL_FLOOR = 205  # what sits on the desktop itself: as solid as "dark" at least

    def fill(self, more: int = 0) -> QColor:
        """The background colour for boxes, slices and the long ring. On a see-through disc they
        have the desktop behind them, so they are as solid as the panel ("Boxes solid" can make
        them lighter, down to 30 %)."""
        c = QColor(self.back)
        c.setAlpha(min(255, (self.PANEL_FLOOR if self.see_through else self.alpha) + more))
        return c

    def disc_fill(self, more: int = 0) -> QColor:
        """The disc itself and the pie's middle: exactly as solid as the theme says (0: none)."""
        c = QColor(self.back)
        c.setAlpha(0 if self.alpha <= 0 else min(255, self.alpha + more))
        return c

    def panel_fill(self, more: int = 0) -> QColor:
        """The button panel and messages, which have no disc behind them."""
        c = QColor(self.back)
        c.setAlpha(min(255, max(self.alpha, self.PANEL_FLOOR) + more))
        return c

    @property
    def see_through(self) -> bool:
        """The disc is under half solid: boxes on it need a fill of their own."""
        return self.alpha < 128

    def faded(self, alpha: int) -> QColor:
        c = QColor(self.text)
        c.setAlpha(alpha)
        return c

    @property
    def soft(self) -> QColor:
        return _mix(self.text, self.back, 0.15)

    @property
    def faint(self) -> QColor:
        return _mix(self.text, self.back, 0.4)

    @property
    def on_accent(self) -> QColor:
        if self.lit_text is not None:
            return self.lit_text
        return QColor("black") if _luminance(self.accent) > 0.42 else QColor("white")

    def readable(self, color: QColor) -> QColor:
        """A layer's colour as text on this background: nearer to the text colour if too close."""
        c = QColor(color)
        for _ in range(8):
            if contrast(c, self.back) >= 2.2:
                break
            c = _mix(c, self.text, 0.2)
        return c


@functools.lru_cache(maxsize=64)
def font_installed(family: str) -> bool:
    """Whether a font family is installed (else the system's font is used)."""
    from PyQt6.QtGui import QFontDatabase

    wanted = family.strip().casefold()
    return any(f.casefold() == wanted for f in QFontDatabase.families())


def ring_theme(settings: "HudSettings", palette, layer_color: Optional[QColor] = None) -> RingTheme:
    """The colours for the chosen theme. palette: the desktop's (its highlight colour, and
    whether it is light or dark)."""
    accent = palette.highlight().color()
    dark = RingTheme(QColor(22, 24, 28), QColor(235, 235, 240), accent)
    light = RingTheme(QColor(250, 251, 253), QColor(27, 31, 38), accent, alpha=228)
    if settings.theme == "light":
        return light
    if settings.theme == "desktop":
        return dark if palette.window().color().lightness() < 128 else light
    if settings.theme == "contrast":
        return RingTheme(QColor("black"), QColor("white"), QColor("#ffd400"), alpha=255, edge=QColor("white"))
    if settings.theme == "layer" and layer_color is not None:
        return replace(dark, accent=layer_color)
    if settings.theme == "custom":
        return RingTheme(QColor(settings.color_back), QColor(settings.color_text),
                         QColor(settings.color_accent), alpha=228)
    if settings.theme.startswith(ring_themes.THEME_KEY_PREFIX):
        theme = ring_themes.load(settings.theme[len(ring_themes.THEME_KEY_PREFIX):])
        if theme is not None:
            return theme_from_file(theme)
    return dark


def theme_from_file(theme: "ring_themes.ThemeFile") -> RingTheme:
    """A theme file's RingTheme: what the file leaves out is worked out from back, text and
    accent as for the built-in themes."""
    c, n = theme.colors, theme.numbers

    def color(key: str) -> Optional[QColor]:
        return QColor(c[key]) if key in c else None

    def share(key: str) -> Optional[int]:
        return round(n[key] * 2.55) if key in n else None

    return RingTheme(
        QColor(c["back"]), QColor(c["text"]), QColor(c["accent"]),
        alpha=share("back_alpha") if "back_alpha" in n else 228,
        edge=color("edge"), box=color("box"), box_alpha=share("box_alpha"),
        line=color("line"), lit_text=color("lit_text"),
        corner=n["corner"] / 100 if "corner" in n else None,
        line_width=n.get("line_width"), edge_width=n.get("edge_width"), font=theme.font)
