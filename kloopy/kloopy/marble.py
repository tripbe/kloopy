"""Marble Run, a small game for the ball: the rules and courses, without a window (that is marble_window.py).

The marble goes where the ball is rolled, with momentum: rolling pushes it, and one rolls back to stop. A course is made
of square cells with a height at each corner; x and y grow downwards on the screen, to the right and to the left. Where
there is no cell, the marble falls. It comes back at the last pad it touched; only the time it took is lost."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

RADIUS = 0.28
PUSH_PER_INCH = 3.0  # cells per second, for an inch of ball
TOP_SPEED, SLOWING = 9.0, 0.55  # it loses about half of its speed in a second
SLOPE_PULL, GRAVITY = 9.0, 16.0
STEP_UP = 0.3  # higher than this is a wall
BREAKS_AT = 8.6  # speed downwards at which it breaks: a fall of more than two cells
LOST_BELOW, BACK_S, BREAK_S = 6.0, 0.9, 2.8
BLINK_S, BLINK_ON_S, BLINK_WARNS_S = 3.6, 2.4, 0.6
PAD_POINTS, SECOND_POINTS = 100, 20
SQRT = math.sqrt(0.5)

Cell = Tuple[int, int]


@dataclass
class Tile:
    """Heights at (0, 0), (1, 0), (1, 1), (0, 1) of the cell."""
    z: Tuple[float, float, float, float]
    kind: str = ""  # "", "pad", "goal", "post", "blink"
    phase: float = 0.0

    def height(self, u: float, v: float) -> float:
        a, b, c, d = self.z
        return a * (1 - u) * (1 - v) + b * u * (1 - v) + c * u * v + d * (1 - u) * v


@dataclass
class Course:
    name: str
    tiles: Dict[Cell, Tile] = field(default_factory=dict)
    pads: List[Tuple[float, float, float]] = field(default_factory=list)  # where one comes back; the first is the start
    way: List[Tuple[float, float, Optional[float]]] = field(default_factory=list)  # through the middle; phase of blinking parts
    limit: float = 0.0


def build(name: str, plan: Sequence[tuple]) -> Course:
    """From a list of parts: ("flat", length), ("slope", length, height), ("gap", length, height), ("step", height),
    ("width", cells, shift), ("posts", length, [(along, lane)]), ("blink", length, phase), ("turn",), ("goal",)."""
    c = Course(name)
    along_x, p, lane, wide, z, length = True, 0, 0, 3, 0.0, 0

    def cell(a: int, b: int) -> Cell:
        return (a, b) if along_x else (b, a)

    def middle(a: float, phase: Optional[float] = None) -> None:
        m = lane + wide / 2
        c.way.append((a, m, phase) if along_x else (m, a, phase))

    def lay(n: int, dz: float = 0.0, kind: str = "", phase: float = 0.0) -> None:
        nonlocal p, z
        for i in range(n):
            za, zb = z + dz * i / n, z + dz * (i + 1) / n
            for b in range(lane, lane + wide):
                at = cell(p + i, b)
                assert at not in c.tiles, (name, at)
                c.tiles[at] = Tile((za, zb, zb, za) if along_x else (za, za, zb, zb), kind, phase)
        p, z = p + n, z + dz

    def pad(kind: str = "pad") -> None:
        nonlocal p
        size = wide if kind == "pad" else max(2, wide)
        lay(size, kind=kind)
        m, a = lane + wide / 2, p - size / 2
        c.pads.append((a, m, z) if along_x else (m, a, z))
        middle(a)

    pad()
    for part, *how in plan:
        if part == "flat":
            lay(how[0])
            middle(p)
        elif part == "slope":
            lay(how[0], how[1])
            middle(p)
        elif part == "gap":
            middle(p - 0.1)
            p, z = p + how[0], z + how[1]
            middle(p + 0.4)
        elif part == "step":
            z += how[0]
        elif part == "width":
            narrower, old = how[0] < wide, lane + wide / 2
            if narrower and c.way[-1] == ((p, old, None) if along_x else (old, p, None)):
                c.way.pop()  # one has to be in the new middle before the edge
            wide, lane = how[0], lane + how[1]
            middle(p - 0.6 if narrower else p + 0.6)
        elif part == "posts":
            start = p
            lay(how[0])
            for a, b in how[1]:
                t = c.tiles[cell(start + a, lane + b)]
                t.kind, t.z = "post", tuple(h + 0.8 for h in t.z)
                free = [x for x in range(wide) if (a, x) not in how[1]]
                near = min(free, key=lambda x: abs(x - (wide - 1) / 2))
                spot = (start + a + 0.5, lane + near + 0.5)
                c.way.append((*(spot if along_x else spot[::-1]), None))
            middle(p)
        elif part == "blink":
            middle(p - 0.4)
            lay(how[0], kind="blink", phase=how[1])
            middle(p + 0.4, how[1])
        elif part == "turn":
            pad()
            along_x, p, lane = not along_x, lane + wide, p - wide
        elif part == "goal":
            pad("goal")
        length = p + lane
    c.limit = round(12 + 0.95 * length)
    return c


COURSES = (
    build("FIRST STEPS", [
        ("flat", 3), ("slope", 4, -1.2), ("flat", 3), ("turn",), ("flat", 3), ("posts", 5, [(1, 0), (3, 2)]),
        ("slope", 4, -1.5), ("turn",), ("width", 2, 0), ("flat", 5), ("step", -0.8), ("flat", 3), ("goal",)]),
    build("UP AND DOWN", [
        ("slope", 5, -2.0), ("slope", 4, 1.2), ("flat", 2), ("turn",), ("slope", 5, -2.2), ("step", -1.0), ("flat", 3),
        ("posts", 6, [(1, 1), (3, 0), (3, 2), (5, 1)]), ("turn",), ("width", 2, 0), ("slope", 5, 1.2), ("slope", 5, -2.0), ("flat", 2),
        ("turn",), ("flat", 4), ("goal",)]),
    build("BRIDGES", [
        ("flat", 1), ("width", 1, 1), ("flat", 5), ("width", 3, -1), ("turn",), ("slope", 4, -1.4), ("width", 1, 0), ("flat", 4),
        ("width", 2, 0), ("flat", 1), ("width", 1, 1), ("flat", 4), ("width", 3, -1), ("turn",), ("width", 1, 1), ("slope", 6, -1.5),
        ("width", 3, -1), ("step", -0.7), ("flat", 2), ("goal",)]),
    build("JUMPS", [
        ("slope", 5, -2.0), ("gap", 1, -0.7), ("flat", 5), ("turn",), ("slope", 4, -1.6), ("gap", 1, -0.8), ("flat", 3),
        ("slope", 4, -1.6), ("gap", 2, -1.4), ("flat", 5), ("turn",), ("width", 2, 0), ("flat", 3), ("slope", 5, -2.0),
        ("gap", 2, -1.4), ("flat", 6), ("goal",)]),
    build("NOW YOU SEE IT", [
        ("flat", 2), ("blink", 3, 0.0), ("flat", 2), ("turn",), ("width", 2, 0), ("blink", 3, 1.2), ("flat", 2), ("blink", 3, 2.4),
        ("turn",), ("slope", 5, -2.0), ("gap", 1, -0.8), ("flat", 4), ("turn",), ("width", 1, 0), ("flat", 4), ("blink", 2, 0.6),
        ("width", 2, 0), ("flat", 2), ("goal",)]),
)


@dataclass
class Shard:
    """A line that flies off when the marble breaks."""
    x: float
    y: float
    z: float
    vx: float
    vy: float
    vz: float
    left: float


class Game:
    def __init__(self, course: int = 0, rng: Optional[random.Random] = None) -> None:
        self.rng = rng or random.Random()
        self.number = course
        self.score = self.falls = 0
        self.time = 0.0  # left
        self.said = ""  # between courses
        self.won = self.over = False
        self.clock = 0.0  # for the blinking tiles
        self.shards: List[Shard] = []
        self._begin(0.0)

    @property
    def course(self) -> Course:
        return COURSES[self.number]

    def _begin(self, extra: float) -> None:
        self.said, self._break = "", 0.0
        self.pad = 0
        self.time = self.course.limit + extra
        self._come_back()

    def _come_back(self) -> None:
        self.x, self.y, self.z = self.course.pads[self.pad]
        self.vx = self.vy = self.vz = 0.0
        self.z += 1.2  # it drops in
        self.flying, self.lost_for = True, 0.0
        self._ground = self.course.pads[self.pad][2]
        self.axes = [(1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)]  # how it has turned, for its lines

    # ---- what the player does ----
    def push(self, right: float, forwards: float) -> None:
        """Inches of ball, as seen on the screen. In the air, nothing happens."""
        if self.flying or self.lost_for or self._break:
            return
        self.vx += (right - forwards) * SQRT * PUSH_PER_INCH
        self.vy += (-right - forwards) * SQRT * PUSH_PER_INCH
        v = math.hypot(self.vx, self.vy)
        if v > TOP_SPEED:
            self.vx, self.vy = self.vx * TOP_SPEED / v, self.vy * TOP_SPEED / v

    # ---- the course ----
    def solid(self, tile: Tile) -> bool:
        return tile.kind != "blink" or (self.clock + tile.phase) % BLINK_S < BLINK_ON_S

    def warns(self, tile: Tile) -> bool:
        return tile.kind == "blink" and BLINK_ON_S - BLINK_WARNS_S < (self.clock + tile.phase) % BLINK_S < BLINK_ON_S

    def tile(self, x: float, y: float) -> Optional[Tile]:
        t = self.course.tiles.get((math.floor(x), math.floor(y)))
        return t if t is not None and self.solid(t) else None

    def floor(self, x: float, y: float) -> Optional[float]:
        t = self.tile(x, y)
        return None if t is None else t.height(x - math.floor(x), y - math.floor(y))

    def step(self, dt: float) -> None:
        self.clock += dt
        for s in self.shards:
            s.x, s.y, s.z, s.vz, s.left = s.x + s.vx * dt, s.y + s.vy * dt, s.z + s.vz * dt, s.vz - GRAVITY / 2 * dt, s.left - dt
        self.shards = [s for s in self.shards if s.left > 0]
        if self.over:
            return
        if self._break:
            self._break -= dt
            if self._break <= 0:
                self._next()
            return
        self.time = max(0.0, self.time - dt)
        if not self.time:
            self.over = True
            return
        if self.lost_for:
            self.lost_for -= dt
            if self.lost_for <= 0:
                self._come_back()
            return
        n = max(1, math.ceil(dt * 120))
        for _ in range(n):
            self._roll(dt / n)
            if self.lost_for or self._break:
                return

    def _roll(self, dt: float) -> None:
        if not self.flying:
            i, j = math.floor(self.x), math.floor(self.y)
            t = self.course.tiles.get((i, j))
            if t is not None:
                u, v, (a, b, c, d) = self.x - i, self.y - j, t.z
                self.vx -= ((b - a) * (1 - v) + (c - d) * v) * SLOPE_PULL * dt
                self.vy -= ((d - a) * (1 - u) + (c - b) * u) * SLOPE_PULL * dt
            keeps = (1 - SLOWING) ** dt
            self.vx, self.vy = self.vx * keeps, self.vy * keeps
        dx, dy = self.vx * dt, self.vy * dt
        h = self.floor(self.x + dx + math.copysign(RADIUS, dx), self.y)
        if h is not None and h - self.z > STEP_UP:
            self.vx, dx = -0.4 * self.vx, 0.0
        self.x += dx
        h = self.floor(self.x, self.y + dy + math.copysign(RADIUS, dy))
        if h is not None and h - self.z > STEP_UP:
            self.vy, dy = -0.4 * self.vy, 0.0
        self.y += dy
        self._turn(dx, dy)
        h = self.floor(self.x, self.y)
        if not self.flying:
            if h is not None and self.z - h < 0.12:
                self.z = self._ground = h
                self._touch()
                return
            self.flying, self.vz = True, 0.0
        before = self.z
        self.vz -= GRAVITY * dt
        self.z += self.vz * dt
        if h is not None and self.z <= h <= before + STEP_UP:
            hits, self.z = -self.vz, h
            if hits > BREAKS_AT:
                self._lose()
            elif hits > 2.0:
                self.vz = 0.28 * hits
            else:
                self.flying, self.vz = False, 0.0
        elif self.z < self._ground - LOST_BELOW:
            self._lose()

    def _turn(self, dx: float, dy: float) -> None:
        far = math.hypot(dx, dy)
        if far < 1e-6:
            return
        kx, ky, a = -dy / far, dx / far, far / RADIUS
        c, s = math.cos(a), math.sin(a)
        out = []
        for x, y, z in self.axes:  # around (kx, ky, 0)
            dot = (kx * x + ky * y) * (1 - c)
            out.append((x * c + ky * z * s + kx * dot, y * c - kx * z * s + ky * dot, z * c + (kx * y - ky * x) * s))
        self.axes = out

    def _touch(self) -> None:
        t = self.tile(self.x, self.y)
        if t is None or t.kind not in ("pad", "goal"):
            return
        near = min(range(len(self.course.pads)), key=lambda i: math.dist((self.x, self.y), self.course.pads[i][:2]))
        if near > self.pad:
            self.score += PAD_POINTS * (near - self.pad)
            self.pad = near
        if t.kind == "goal":
            bonus = int(self.time) * SECOND_POINTS
            self.score += bonus
            self.said = f"{int(self.time)} SECONDS LEFT: {bonus} POINTS"
            self._break = BREAK_S

    def _next(self) -> None:
        if self.number + 1 == len(COURSES):
            self.won = self.over = True
            return
        extra = min(10.0, self.time / 2)
        self.number += 1
        self._begin(extra)

    def _lose(self) -> None:
        self.falls += 1
        self.lost_for = BACK_S
        for _ in range(12):
            a, v = self.rng.uniform(0, math.tau), self.rng.uniform(0.5, 3.0)
            self.shards.append(Shard(self.x, self.y, self.z, v * math.cos(a), v * math.sin(a), self.rng.uniform(1, 5),
                                     self.rng.uniform(0.4, 0.9)))
