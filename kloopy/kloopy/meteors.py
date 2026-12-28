"""Meteors, a small game for the ball: the rules, without a window (that is meteors_window.py).

Rolling the ball sideways turns the ship by exactly as much as it was rolled, so one can aim the way one points.
Rolling it forwards pushes the ship. Everything is drawn as lines, so shapes are lists of points here.
Distances are in units of a field of WIDTH x HEIGHT whose edges are joined; angles in radians, 0 = up, clockwise."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

WIDTH, HEIGHT = 1000.0, 700.0
BIG, MIDDLE, SMALL = 2, 1, 0
RADIUS = {BIG: 52.0, MIDDLE: 28.0, SMALL: 14.0}
POINTS = {BIG: 20, MIDDLE: 50, SMALL: 100}
SAUCER_POINTS = 300
ROCK_SPEED = {BIG: (35, 80), MIDDLE: (55, 120), SMALL: (80, 170)}
SHIP_RADIUS, SAUCER_RADIUS = 13.0, 18.0
TOP_SPEED, SLOWING = 460.0, 0.35  # the ship drifts, and loses a third of its speed in a second
SHOT_SPEED, SHOT_LIFE, SHOT_EVERY, SHOTS = 680.0, 0.85, 0.17, 6
LIVES, EXTRA_LIFE = 3, 5000
SAFE_S, WAIT_S = 2.2, 1.4  # nothing hits a new ship so long; the pause before it comes
SAUCER_EVERY = (14.0, 24.0)

Point = Tuple[float, float]


def ahead(angle: float) -> Point:
    return math.sin(angle), -math.cos(angle)


def gap(ax: float, ay: float, bx: float, by: float) -> float:
    """The distance, also across the joined edges."""
    dx, dy = abs(ax - bx) % WIDTH, abs(ay - by) % HEIGHT
    return math.hypot(min(dx, WIDTH - dx), min(dy, HEIGHT - dy))


@dataclass
class Thing:
    x: float
    y: float
    vx: float = 0.0
    vy: float = 0.0
    angle: float = 0.0

    def move(self, dt: float) -> None:
        self.x = (self.x + self.vx * dt) % WIDTH
        self.y = (self.y + self.vy * dt) % HEIGHT


@dataclass
class Rock(Thing):
    size: int = BIG
    spin: float = 0.0
    shape: List[Point] = field(default_factory=list)


@dataclass
class Shot(Thing):
    left: float = SHOT_LIFE
    theirs: bool = False


@dataclass
class Spark(Thing):
    """A line that flies off when something breaks."""
    length: float = 8.0
    spin: float = 0.0
    left: float = 0.8


@dataclass
class Saucer(Thing):
    shoots_in: float = 1.5
    turns_in: float = 1.0


class Game:
    def __init__(self, rng: Optional[random.Random] = None) -> None:
        self.rng = rng or random.Random()
        self.score, self.lives, self.wave = 0, LIVES, 0
        self.ship: Optional[Thing] = Thing(WIDTH / 2, HEIGHT / 2)
        self.safe = SAFE_S
        self.pushed = 0.0  # how strongly just now, for the flame
        self.firing = False
        self.fired = self.hit = 0
        self.rocks: List[Rock] = []
        self.shots: List[Shot] = []
        self.sparks: List[Spark] = []
        self.saucer: Optional[Saucer] = None
        self._saucer_in = self.rng.uniform(*SAUCER_EVERY)
        self._gun, self._back_in, self._next_in = 0.0, 0.0, 0.0
        self._next_wave()

    @property
    def over(self) -> bool:
        return self.ship is None and self.lives == 0

    # ---- what the player does ----
    def turn(self, radians: float) -> None:
        if self.ship is not None:
            self.ship.angle = (self.ship.angle + radians) % math.tau

    def push(self, speed: float) -> None:
        """So much faster in the direction it points; less than 0 slows it down."""
        s = self.ship
        if s is None:
            return
        dx, dy = ahead(s.angle)
        s.vx, s.vy = s.vx + dx * speed, s.vy + dy * speed
        now = math.hypot(s.vx, s.vy)
        if now > TOP_SPEED:
            s.vx, s.vy = s.vx * TOP_SPEED / now, s.vy * TOP_SPEED / now
        if speed > 0:
            self.pushed = min(1.0, self.pushed + speed / 60)

    # ---- the world ----
    def step(self, dt: float) -> None:
        self.pushed = max(0.0, self.pushed - dt * 4)
        self._gun = max(0.0, self._gun - dt)
        self._ship(dt)
        for thing in (*self.rocks, *self.shots, *self.sparks):
            thing.move(dt)
        for r in self.rocks:
            r.angle += r.spin * dt
        for s in self.sparks:
            s.angle += s.spin * dt
        for lasting in (*self.shots, *self.sparks):
            lasting.left -= dt
        self.shots = [s for s in self.shots if s.left > 0]
        self.sparks = [s for s in self.sparks if s.left > 0]
        self._saucer(dt)
        self._hits()
        if not self.rocks and self.saucer is None:
            self._next_in += dt
            if self._next_in > WAIT_S:
                self._next_wave()

    def _ship(self, dt: float) -> None:
        s = self.ship
        if s is None:
            self._back_in -= dt
            if self._back_in <= 0 and self.lives > 0:
                self.ship, self.safe = Thing(WIDTH / 2, HEIGHT / 2), SAFE_S
            return
        self.safe = max(0.0, self.safe - dt)
        keeps = (1 - SLOWING) ** dt
        s.vx, s.vy = s.vx * keeps, s.vy * keeps
        s.move(dt)
        if self.firing and self._gun <= 0 and sum(not x.theirs for x in self.shots) < SHOTS:
            dx, dy = ahead(s.angle)
            self.shots.append(Shot((s.x + dx * 18) % WIDTH, (s.y + dy * 18) % HEIGHT,
                                   s.vx + dx * SHOT_SPEED, s.vy + dy * SHOT_SPEED))
            self._gun = SHOT_EVERY
            self.fired += 1

    def _saucer(self, dt: float) -> None:
        u, rng = self.saucer, self.rng
        if u is None:
            if self.wave > 1 and self.rocks:
                self._saucer_in -= dt
                if self._saucer_in <= 0:
                    way = rng.choice((-1, 1))
                    self.saucer = Saucer(0 if way > 0 else WIDTH - 1, rng.uniform(80, HEIGHT - 80), way * 130)
                    self._saucer_in = rng.uniform(*SAUCER_EVERY)
            return
        u.turns_in -= dt
        u.shoots_in -= dt
        if u.turns_in <= 0:
            u.vy, u.turns_in = rng.choice((-80, 0, 80)), rng.uniform(0.7, 1.6)
        if u.shoots_in <= 0:
            u.shoots_in = rng.uniform(1.0, 1.8)
            at = rng.uniform(0, math.tau)
            if self.ship is not None:  # towards the ship, better aimed in later waves
                off = max(0.08, 0.6 - 0.08 * self.wave)
                at = math.atan2(self.ship.x - u.x, u.y - self.ship.y) + rng.uniform(-off, off)
            dx, dy = ahead(at)
            self.shots.append(Shot(u.x, u.y, dx * 330, dy * 330, left=1.5, theirs=True))
        x = u.x + u.vx * dt
        if not 0 <= x < WIDTH:  # it crosses the field once
            self.saucer = None
            return
        u.move(dt)

    def _hits(self) -> None:
        for shot in list(self.shots):
            if shot.theirs:
                continue
            u = self.saucer
            rock = next((r for r in self.rocks if gap(shot.x, shot.y, r.x, r.y) < RADIUS[r.size]), None)
            if rock is None and (u is None or gap(shot.x, shot.y, u.x, u.y) >= SAUCER_RADIUS):
                continue
            self.shots.remove(shot)
            self.hit += 1
            if rock is not None:
                self._points(POINTS[rock.size])
                self._break(rock)
            else:
                self._points(SAUCER_POINTS)
                self._sparks(u, 14)
                self.saucer = None
        s = self.ship
        if s is None or self.safe > 0:
            return
        rock = next((r for r in self.rocks if gap(s.x, s.y, r.x, r.y) < RADIUS[r.size] * 0.9 + SHIP_RADIUS * 0.7), None)
        u = self.saucer
        shot = next((x for x in self.shots if x.theirs and gap(s.x, s.y, x.x, x.y) < SHIP_RADIUS), None)
        ufo = u is not None and gap(s.x, s.y, u.x, u.y) < SAUCER_RADIUS + SHIP_RADIUS * 0.7
        if rock is None and shot is None and not ufo:
            return
        if rock is not None:
            self._break(rock)
        if shot is not None:
            self.shots.remove(shot)
        if ufo:
            self._sparks(u, 14)
            self.saucer = None
        self._sparks(s, 18)
        self.ship, self._back_in = None, WAIT_S
        self.lives -= 1

    def _points(self, points: int) -> None:
        if (self.score + points) // EXTRA_LIFE > self.score // EXTRA_LIFE:
            self.lives += 1
        self.score += points

    def _sparks(self, at: Thing, count: int) -> None:
        for _ in range(count):
            dx, dy = ahead(self.rng.uniform(0, math.tau))
            v = self.rng.uniform(30, 190)
            self.sparks.append(Spark(at.x, at.y, at.vx / 2 + dx * v, at.vy / 2 + dy * v, self.rng.uniform(0, math.tau),
                                     length=self.rng.uniform(4, 13), spin=self.rng.uniform(-6, 6),
                                     left=self.rng.uniform(0.4, 1.0)))

    def _break(self, rock: Rock) -> None:
        self.rocks.remove(rock)
        self._sparks(rock, 6 + 3 * rock.size)
        if rock.size > SMALL:
            for _ in range(2):
                self.rocks.append(self._rock(rock.x, rock.y, rock.size - 1))

    def _rock(self, x: float, y: float, size: int) -> Rock:
        rng, r = self.rng, RADIUS[size]
        n = 8 + 2 * size
        shape = []
        for i in range(n):
            dx, dy = ahead(math.tau * (i + rng.uniform(-0.25, 0.25)) / n)
            far = r * rng.uniform(0.72, 1.12)
            shape.append((dx * far, dy * far))
        dx, dy = ahead(rng.uniform(0, math.tau))
        v = rng.uniform(*ROCK_SPEED[size]) * (1 + 0.06 * min(8, self.wave - 1))
        return Rock(x, y, dx * v, dy * v, size=size, spin=rng.uniform(-1.4, 1.4), shape=shape)

    def _next_wave(self) -> None:
        self.wave += 1
        self._next_in = 0.0
        at = self.ship or Thing(WIDTH / 2, HEIGHT / 2)
        for _ in range(min(10, 3 + self.wave)):
            while True:
                x, y = self.rng.uniform(0, WIDTH), self.rng.uniform(0, HEIGHT)
                if gap(x, y, at.x, at.y) > 230:
                    break
            self.rocks.append(self._rock(x, y, BIG))


# ---- letters made of lines: each pair is a point (column 0-2, row 0-4), a space lifts the pen ----
_GLYPHS = {
    "0": "0020240400 0420", "1": "011014 0424", "2": "002022020424", "3": "00202404 0222", "4": "00022220 2024",
    "5": "200002222404", "6": "200004242202", "7": "002014", "8": "0020240400 0222", "9": "222000022224",
    "A": "0401102124 0222", "B": "0004142312 0212 12211000", "C": "20000424", "D": "00041423211000",
    "E": "20000424 0212", "F": "200004 0212", "G": "200004242212", "H": "0004 2024 0222", "I": "0020 1014 0424",
    "J": "20241403", "K": "0004 200224", "L": "000424", "M": "0400122024", "N": "04002420", "O": "0020240400",
    "P": "0400202202", "Q": "0020240400 1324", "R": "0400202202 1224", "S": "200002222404", "T": "0020 1014",
    "U": "00042420", "V": "001420", "W": "0004122420", "X": "0024 2004", "Y": "001220 1214", "Z": "00200424",
    "-": "0222", ".": "1314", "/": "0420", ":": "1112 1314", "!": "1012 1314", ",": "1304", "'": "1011", "×": "0123 2103",
}


def letters(text: str, x: float, y: float, height: float) -> List[List[Point]]:
    """The lines of a text, top left at (x, y). Letters it doesn't know are left empty."""
    unit, out = height / 4, []
    for i, char in enumerate(text.upper()):
        left = x + i * unit * 3
        for stroke in _GLYPHS.get(char, "").split():
            out.append([(left + int(stroke[k]) * unit, y + int(stroke[k + 1]) * unit) for k in range(0, len(stroke), 2)])
    return out


def width_of(text: str, height: float) -> float:
    return max(0.0, (len(text) * 3 - 1) * height / 4)
