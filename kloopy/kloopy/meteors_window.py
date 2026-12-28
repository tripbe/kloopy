"""The window of the game Meteors (meteors.py), played with one trackball or with two: one turns the ship, the other one
pushes it. How the ball gets here is in ball_game.py."""

from __future__ import annotations

import math
import random
from typing import List, Optional, Sequence, Tuple

from PyQt6.QtCore import QPointF
from PyQt6.QtGui import QPainterPath

from . import meteors as mt
from .ball_game import PUSHES, TURNS, BallGameWindow
from .game_window import CHECK_TURN, LineSky
from .hid_device import DiscoveredDevice

TURN_PER_INCH = math.radians(200)  # of ball surface
PUSH_PER_INCH = 260.0
STATE_KEY = "meteors"


class Sky(LineSky):
    NAME = "Meteors"

    def things(self, g: mt.Game, path: QPainterPath, faint: QPainterPath, hot: QPainterPath) -> None:
        for r in g.rocks:
            self.shape(path, r.shape, r.x, r.y, r.angle, reach=60)
        for s in g.shots:
            (hot if s.theirs else path).addEllipse(QPointF(s.x, s.y), 1.6, 1.6)
        for s in g.sparks:
            self.shape(faint, [(-s.length / 2, 0), (s.length / 2, 0)], s.x, s.y, s.angle, closed=False)
        u = g.saucer
        if u is not None:
            self.shape(hot, [(-20, 2), (-8, -6), (8, -6), (20, 2), (8, 9), (-8, 9)], u.x, u.y)
            self.shape(hot, [(-20, 2), (20, 2)], u.x, u.y, closed=False)
            self.shape(hot, [(-8, -6), (-4, -13), (4, -13), (8, -6)], u.x, u.y, closed=False)
        ship = [(0, -17), (11, 13), (0, 7), (-11, 13)]
        if g.ship is not None and (g.safe <= 0 or int(g.safe * 8) % 2 == 0):
            self.shape(path, ship, g.ship.x, g.ship.y, g.ship.angle, reach=20)
            if g.pushed > 0.05:
                flame = 14 + 16 * g.pushed * random.uniform(0.7, 1.0)
                self.shape(path, [(-5, 11), (0, flame), (5, 11)], g.ship.x, g.ship.y, g.ship.angle, closed=False)
        for i in range(min(8, g.lives - (g.ship is not None))):
            self.shape(faint, [(x * 0.7, y * 0.7) for x, y in ship], 34 + i * 22, 74)


class MeteorsWindow(BallGameWindow):
    TITLE = "Meteors"
    FEEL_TIP = "How far the ship turns and how hard it is pushed when you roll the ball"

    def __init__(self, *args, **kw) -> None:
        self._held: set = set()  # what fires at the moment
        super().__init__(Sky(), *args, **kw)
        self.show_menu("METEORS", "ROLL SIDEWAYS TO TURN, FORWARDS TO FLY", "FIRE WITH A TRACKBALL BUTTON OR THE FIRE KEY")

    def crews(self, others: Sequence[Tuple[DiscoveredDevice, str]]) -> List[Tuple[str, Optional[tuple]]]:
        out: List[Tuple[str, Optional[tuple]]] = [(f"{self._called}: turns and flies", None)]
        for f, name in others:
            out += [(f"Two: {self._called} turns, {name} flies", (f.path, TURNS)),
                    (f"Two: {name} turns, {self._called} flies", (f.path, PUSHES))]
        return out

    def about_crews(self, others: bool) -> str:
        return "" if others else " Plug in a second trackball to turn with one and fly with the other."

    def mode(self) -> str:
        return "two" if self.cmb_crew.currentData() else "one"

    def why(self, part: int, two: bool) -> str:
        if part == CHECK_TURN:
            return "THE BALL THAT TURNS" if two else "SO THE SHIP KNOWS WHICH WAY TO TURN"
        return "THE BALL THAT FLIES" if two else "AWAY FROM YOU: THAT IS THE ENGINE"

    def show_menu(self, *args, **kw) -> None:
        super().show_menu(*args, **kw)
        self._held.clear()

    def new_game(self) -> mt.Game:
        return mt.Game(self._rng)

    def steer(self, right: float, forwards: float) -> None:
        if len(self.pilots) == 1 and abs(forwards) < 0.6 * abs(right):
            forwards = 0.0  # nobody rolls quite straight
        self.game.turn(right * TURN_PER_INCH)
        self.game.push(forwards * PUSH_PER_INCH)

    def play_on(self, dt: float) -> None:
        self.game.firing = bool(self._held)
        self.game.step(dt)

    def ended(self) -> bool:
        return self.game.over and not self.game.sparks

    def summary(self) -> Tuple[str, str]:
        g = self.game
        share = f", {round(100 * g.hit / g.fired)} OF 100 SHOTS HIT" if g.fired else ""
        return f"{g.score} POINTS", f"WAVE {g.wave}{share}"

    def fire(self, what, on: bool) -> None:
        """Held: it goes on firing."""
        self._held.add(what) if on else self._held.discard(what)
