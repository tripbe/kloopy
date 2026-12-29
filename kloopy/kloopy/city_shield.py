"""City Shield, a small game for the pointer: the rules, without a window (that is city_shield_window.py).

Rockets fall on six cities. A shot flies from the nearest base to where the pointer is and bursts there; rockets that
touch the burst burst too. So one has to move far, stop exactly, and aim a little ahead. The field is the one of
meteors.py, but its edges aren't joined."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import List, Optional, Tuple

from .meteors import HEIGHT, WIDTH

GROUND = HEIGHT - 40
BASES = (60.0, WIDTH / 2, WIDTH - 60.0)
CITIES = (165.0, 260.0, 355.0, 645.0, 740.0, 835.0)
AMMO = 10  # of each base in a wave
SHOT_SPEED = 1000.0
LOWEST = GROUND - 45  # one can't shoot into the ground
BURST, GROWS_S, STAYS_S, SHRINKS_S = 46.0, 0.35, 0.25, 0.4
ROCKET_POINTS, CITY_POINTS, AMMO_POINTS, NEW_CITY = 25, 100, 5, 8000
BREAK_S = 2.6  # between waves


@dataclass
class Rocket:
    x: float
    y: float
    from_x: float
    from_y: float
    to_x: float
    speed: float
    splits_at: float = 0.0  # height at which it becomes several; 0 = never

    def move(self, dt: float) -> None:
        dx, dy = self.to_x - self.x, GROUND - self.y
        far = math.hypot(dx, dy) or 1.0
        go = min(far, self.speed * dt)
        self.x, self.y = self.x + dx / far * go, self.y + dy / far * go


@dataclass
class Shot:
    x: float
    y: float
    from_x: float
    to_x: float
    to_y: float


@dataclass
class Burst:
    x: float
    y: float
    size: float = BURST
    age: float = 0.0
    ours: bool = True

    @property
    def radius(self) -> float:
        if self.age < GROWS_S:
            return self.size * self.age / GROWS_S
        left = GROWS_S + STAYS_S + SHRINKS_S - self.age
        return self.size * max(0.0, min(1.0, left / SHRINKS_S))

    @property
    def over(self) -> bool:
        return self.age >= GROWS_S + STAYS_S + SHRINKS_S


class Game:
    def __init__(self, rng: Optional[random.Random] = None) -> None:
        self.rng = rng or random.Random()
        self.score, self.wave = 0, 0
        self.cities = [True] * len(CITIES)
        self.ammo = [AMMO] * len(BASES)
        self.rockets: List[Rocket] = []
        self.shots: List[Shot] = []
        self.bursts: List[Burst] = []
        self.fired = self.hit = 0
        self.said = ""  # between waves
        self._spare = 0  # cities earned while all were standing
        self._break = 0.0
        self._to_come, self._next_in = 0, 0.0
        self._start_wave()

    @property
    def over(self) -> bool:
        return not any(self.cities) and not self._spare and not self.bursts

    def _start_wave(self) -> None:
        self.wave += 1
        self.said = ""
        self.ammo = [AMMO] * len(BASES)
        self._to_come, self._next_in = 8 + 2 * min(self.wave, 9), 0.6

    @property
    def rocket_speed(self) -> float:
        return min(150.0, 42.0 + 9.0 * self.wave)

    # ---- what the player does ----
    def shoot(self, x: float, y: float) -> bool:
        """From the nearest base that has shots left."""
        ready = [i for i, left in enumerate(self.ammo) if left]
        if not ready or self._break:
            return False
        i = min(ready, key=lambda n: abs(BASES[n] - x))
        self.ammo[i] -= 1
        self.fired += 1
        self.shots.append(Shot(BASES[i], GROUND - 14, BASES[i], x, min(LOWEST, y)))
        return True

    # ---- the world ----
    def step(self, dt: float) -> None:
        if self._break:
            self._break = max(0.0, self._break - dt)
            if not self._break:
                self._start_wave()
            self._burst(dt)
            return
        self._launch(dt)
        for s in list(self.shots):
            dx, dy = s.to_x - s.x, s.to_y - s.y
            far = math.hypot(dx, dy)
            if far <= SHOT_SPEED * dt:
                self.shots.remove(s)
                self.bursts.append(Burst(s.to_x, s.to_y))
            else:
                s.x, s.y = s.x + dx / far * SHOT_SPEED * dt, s.y + dy / far * SHOT_SPEED * dt
        for r in list(self.rockets):
            r.move(dt)
            if r.splits_at and r.y >= r.splits_at:
                r.splits_at = 0.0
                for _ in range(self.rng.choice((1, 2))):
                    self.rockets.append(Rocket(r.x, r.y, r.x, r.y, self._target(), r.speed))
            if r.y >= GROUND - 1:
                self.rockets.remove(r)
                self._lands(r)
        self._burst(dt)
        for r in list(self.rockets):
            if any(math.hypot(r.x - b.x, r.y - b.y) <= b.radius for b in self.bursts):
                self.rockets.remove(r)
                self.hit += 1
                self._points(ROCKET_POINTS * self.times)
                self.bursts.append(Burst(r.x, r.y, size=BURST * 0.7))
        if not (self.rockets or self._to_come or self.shots or self.bursts) and (any(self.cities) or self._spare):
            self._wave_done()

    @property
    def times(self) -> int:
        """Later waves count more."""
        return min(5, (self.wave + 1) // 2)

    def _burst(self, dt: float) -> None:
        for b in self.bursts:
            b.age += dt
        self.bursts = [b for b in self.bursts if not b.over]

    def _target(self) -> float:
        standing = [x for x, there in zip(CITIES, self.cities) if there]
        return self.rng.choice((standing or list(CITIES)) * 2 + list(BASES))

    def _launch(self, dt: float) -> None:
        self._next_in -= dt
        if self._next_in > 0 or not self._to_come or not any(self.cities):
            if not any(self.cities):
                self._to_come = 0
            return
        rng = self.rng
        for _ in range(min(self._to_come, rng.choice((1, 1, 2, 3)))):
            x = rng.uniform(40, WIDTH - 40)
            splits = rng.uniform(150, 330) if self.wave > 2 and rng.random() < min(0.35, 0.07 * self.wave) else 0.0
            self.rockets.append(Rocket(x, 0, x, 0, self._target(), self.rocket_speed * rng.uniform(0.85, 1.2), splits))
            self._to_come -= 1
        self._next_in = rng.uniform(0.7, 2.6) * max(0.45, 1 - 0.05 * self.wave)

    def _lands(self, r: Rocket) -> None:
        self.bursts.append(Burst(r.x, GROUND, size=30.0, ours=False))
        for i, x in enumerate(CITIES):
            if abs(x - r.x) < 25:
                self.cities[i] = False
        for i, x in enumerate(BASES):
            if abs(x - r.x) < 25:
                self.ammo[i] = 0

    def _points(self, points: int) -> None:
        if (self.score + points) // NEW_CITY > self.score // NEW_CITY:
            self._spare += 1
        self.score += points

    def _wave_done(self) -> None:
        left, standing = sum(self.ammo), sum(self.cities)
        bonus = (left * AMMO_POINTS + standing * CITY_POINTS) * self.times
        self._points(bonus)
        while self._spare and not all(self.cities):
            self.cities[self.cities.index(False)] = True
            self._spare -= 1
        self.said = f"{standing} {'CITY' if standing == 1 else 'CITIES'} SAFE, {left} SHOTS LEFT: {bonus} POINTS"
        self._break = BREAK_S


def outline_city(x: float) -> List[Tuple[float, float]]:
    return [(x + dx, GROUND - h) for dx, h in ((-24, 0), (-24, 12), (-15, 12), (-15, 22), (-6, 22), (-6, 15), (2, 15), (2, 28),
                                             (11, 28), (11, 10), (24, 10), (24, 0))]
