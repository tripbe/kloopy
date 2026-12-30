"""The gesture guide's ring as it will look (GuidePreview), for its settings window and the
theme editor: over something light and something dark, with an example layer."""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QLinearGradient, QPainter
from PyQt6.QtWidgets import QWidget

from . import platform_support
from .canvas import LAYER_RING_COLORS
from .custom_channel import GESTURE_NONE, recommended_gestures
from .hud_link import gesture_label
from .hud_ring import GestureRing
from .hud_settings import HudSettings


class GuidePreview(QWidget):
    """The ring as it will look, over something light and something dark."""

    SIZE = 330

    # with fewer programs than this the example is filled up with Kloopy's own icons
    LAUNCHER_FILL = (("Copy", "copy"), ("Paste", "paste"), ("Next Desktop", "desktop-next"), ("Undo", "undo"))

    def __init__(self, parent: Optional[QWidget] = None, programs=None) -> None:
        """programs: () -> made-up programs for the example (docs pictures, tests); None: the
        programs on this computer, read only once icons are switched on."""
        super().__init__(parent)
        self.setFixedSize(self.SIZE + 20, self.SIZE + 20)
        self.setAccessibleName("Preview of the gesture guide")
        self.ring = GestureRing("window", self.SIZE)  # never shown, only painted
        self.ring.setParent(self, Qt.WindowType.Widget)
        self.ring.hide()
        self._codes = recommended_gestures(platform_support.desktop())[1]
        self._programs = programs
        self._loader = None  # ring_icons.IconLoader, made once icons are on
        self._settings: Optional[HudSettings] = None

    def _launcher(self):
        """Labels and icons for "Example: Launcher": programs found here that have an icon (up to
        eight), filled up with Kloopy's icons. Nothing is written; nothing is logged."""
        from . import ring_icons

        if self._loader is None:
            self._loader = ring_icons.IconLoader(self._programs, parent=self)
            self._loader.changed.connect(self._loaded)
        programs = sorted(self._loader.installed() or [], key=lambda p: p.name.lower())
        self._loader.want([f"app:{p.ident}" for p in programs if p.ident])
        shown = [(p.name, self._loader.image(f"app:{p.ident}"), False) for p in programs
                 if p.ident and self._loader.image(f"app:{p.ident}") is not None][:8]
        for name, icon in self.LAUNCHER_FILL:
            if len(shown) >= 4:
                break
            shown.append((name, ring_icons.shipped_image(icon), True))
        labels = [(name, "") for name, _i, _t in shown] + [("", "")] * (8 - len(shown))
        icons = [(image, tint) for _n, image, tint in shown] + [None] * (8 - len(shown))
        return labels, icons

    def _loaded(self) -> None:
        if self._settings is not None and self._settings.icons != "names":
            self.show_look(self._settings)

    def show_look(self, settings: HudSettings) -> None:
        self._settings = settings
        if settings.icons != "names":
            labels, icons = self._launcher()
            color = LAYER_RING_COLORS[3].name()
            self.ring.set_labels(labels, False)
            self.ring.set_layer(3, "Example: Launcher", color)
        else:
            labels, icons = [gesture_label(k) for k in self._codes], []
            color = LAYER_RING_COLORS[2].name()
            self.ring.set_labels(labels, False)
            self.ring.set_layer(2, "Control", color)
        self.ring.set_layer_color(color if settings.layer_border else None)
        self.ring.apply_look(settings)
        self.ring.set_icons(icons)
        self.ring.set_ring_size(self.SIZE)
        # a long flick East, so both "Long flicks" choices show (an example; the trackball may have none)
        self.ring.set_long([("Example: Close Window", "")] + [("", "")] * 3 + [("Example: Maximize", "")] + [("", "")] * 3)
        self.ring.begin(40)
        if settings.centre_name == "towards" and settings.long_band != "near":  # announced only
            self.ring.move_to(26, 3, GESTURE_NONE)
        else:  # far enough for the short flick: with "Only when you get close" East's field shows
            self.ring.move_to(44, 0, 0)
        self.ring.opacity = 1.0
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        back = QLinearGradient(0, 0, self.width(), self.height())
        for at, c in ((0.0, "#dfe6ee"), (0.45, "#a9bccd"), (0.55, "#4d6478"), (1.0, "#1d2833")):
            back.setColorAt(at, QColor(c))
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(back)
        p.drawRoundedRect(QRectF(self.rect()), 8, 8)
        p.translate(QPointF(10, 10))
        self.ring._paint(p)
