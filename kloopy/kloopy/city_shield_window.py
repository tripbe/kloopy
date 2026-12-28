"""The window of the game City Shield (city_shield.py). The crosshair is the normal pointer, so one practises with the
own pointer speed, acceleration and Sniper button. Nothing on the trackball is changed, and any firmware will do."""

from __future__ import annotations

import random
import time
from typing import Callable, Optional

from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QCursor, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtWidgets import QWidget

from . import city_shield as cs
from .game_window import LINE, OVER, PAUSE, PLAY, GameWindow, LineSky

STATE_KEY = "city_shield"


def crosshair() -> QCursor:
    """The system draws it, so it doesn't lag behind the ball as something in the picture would."""
    pix = QPixmap(33, 33)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    for color, width in ((Qt.GlobalColor.black, 4), (LINE, 2)):
        p.setPen(QPen(color, width))
        for a, b in ((2, 12), (20, 30)):
            p.drawLine(a, 16, b, 16)
            p.drawLine(16, a, 16, b)
    p.end()
    return QCursor(pix, 16, 16)


class Sky(LineSky):
    NAME = "City Shield"

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        self.at = (cs.WIDTH / 2, cs.HEIGHT / 2)  # where the pointer is in the field

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        self.at = self.in_field(event.position())

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self.at = self.in_field(event.position())
        super().mousePressEvent(event)  # the window fires

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        self.at = self.in_field(event.position())
        event.ignore()

    def things(self, g: cs.Game, path: QPainterPath, faint: QPainterPath, hot: QPainterPath) -> None:
        self.lines(faint, [(0, cs.GROUND), (cs.WIDTH, cs.GROUND)])
        for x, there in zip(cs.CITIES, g.cities):
            if there:
                self.lines(path, cs.outline_city(x))
            else:
                self.lines(faint, [(x - 22, cs.GROUND), (x - 10, cs.GROUND - 5), (x + 3, cs.GROUND - 2), (x + 14, cs.GROUND - 6),
                                   (x + 22, cs.GROUND)])
        for x, left in zip(cs.BASES, g.ammo):
            self.lines(path if left else faint, [(x - 30, cs.GROUND), (x - 12, cs.GROUND - 14), (x + 12, cs.GROUND - 14),
                                                 (x + 30, cs.GROUND)])
            for i in range(left):
                self.lines(path, [(x - 22.5 + i * 5, cs.GROUND + 9), (x - 22.5 + i * 5, cs.GROUND + 19)])
        for r in g.rockets:
            self.lines(hot, [(r.from_x, r.from_y), (r.x, r.y)])
            hot.addEllipse(QPointF(r.x, r.y), 1.8, 1.8)
        for s in g.shots:
            self.lines(faint, [(s.from_x, cs.GROUND - 14), (s.x, s.y)])
            for a, b in (((-5, -5), (5, 5)), ((-5, 5), (5, -5))):  # where it will burst
                self.lines(path, [(s.to_x + a[0], s.to_y + a[1]), (s.to_x + b[0], s.to_y + b[1])])
        for b in g.bursts:
            for part in (1.0, 0.6):
                (path if b.ours else hot).addEllipse(QPointF(b.x, b.y), b.radius * part, b.radius * part)
        wave = f"WAVE {g.wave}"
        self.text(faint, wave, cs.WIDTH - 24 - len(wave) * 10.5, 22, 14)
        if g.said:
            self.text(path, g.said, cs.WIDTH / 2 - len(g.said) * 6.75, 300, 18)


class CityShieldWindow(GameWindow):
    TITLE = "City Shield"

    def __init__(self, load_state: Callable[[], dict], save_state: Callable[[dict], None],
                 parent: Optional[QWidget] = None, rng: Optional[random.Random] = None) -> None:
        super().__init__(Sky(), load_state, save_state, parent)
        self._rng, self._last = rng, 0.0
        self._cross = crosshair()
        self.note.setText("Your trackball stays as it is: you play with your own pointer speed, and your Sniper button works too.")
        self.show_menu("CITY SHIELD", "POINT AHEAD OF THE ROCKETS AND FIRE", "THE NEAREST BASE SHOOTS. EACH HAS TEN SHOTS A WAVE")

    def go(self) -> None:
        if self.running:
            return
        if self.part != PAUSE or self.game is None:
            self.game = cs.Game(self._rng)
        self.sky.game = self.game
        self.sky.title = self.sky.line = self.sky.small = ""
        self.sky.best = self.best.get(self.mode(), 0)
        self.store()
        self.setFocus()
        self.bar.hide()
        self.sky.setCursor(self._cross)
        self.part, self._last = PLAY, time.monotonic()
        self._timer.start()

    def pause(self, why: str = "") -> None:
        if self.running:
            self._timer.stop()
            self.show_menu("PAUSED", why, go="Go On (Enter)", part=PAUSE)

    def fire(self, what, on: bool) -> None:
        """Each press is one shot."""
        if on and self.part == PLAY:
            self.game.shoot(*self.sky.at)

    def tick(self) -> None:
        if self.part != PLAY:
            return
        now = time.monotonic()
        dt, self._last = min(0.05, now - self._last), now
        self.game.step(dt)
        self.sky.update()
        if self.game.over:
            self._timer.stop()
            g = self.game
            record = self.new_best(g.score)
            each = f", {g.hit / g.fired:.1f} ROCKETS FOR EACH SHOT" if g.fired else ""
            self.show_menu("NEW BEST" if record else "GAME OVER", f"{g.score} POINTS", f"WAVE {g.wave}{each}",
                           go="Play Again (Enter)", part=OVER)
