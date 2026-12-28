"""The window of the game Meteors (meteors.py), played with one trackball or with two.

The trackball is set to Drag Scroll meanwhile: the pointer stands still, and the ball's movement arrives as fine scroll
steps, sideways and up and down apart. That works on every system and needs no special firmware. With two trackballs, one
is set to hardly scroll up and down (it turns the ship) and the other one not to scroll sideways (it pushes it).
All settings are only tried (training.Trial) and put back afterwards."""

from __future__ import annotations

import copy
import logging
import math
import random
import time
from typing import Callable, Dict, List, Optional, Tuple

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QKeySequence, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (QComboBox, QDialog, QFormLayout, QFrame, QHBoxLayout, QPushButton, QSlider, QVBoxLayout,
                             QWidget)

from . import meteors as mt
from . import trackball_names, training
from .basic_ui import WrappedLabel
from .custom_channel import CAP_RUNTIME, RT_ACTION_ON, RT_TARGET_DRAG_SCROLL, CustomChannelClient, CustomFwConfig
from .hid_device import DiscoveredDevice, HidDeviceError
from .hud import RENEW_MS, pause_guide
from .log_pane import get_logger

BOTH, TURNS, PUSHES = "both", "turns", "pushes"
MENU, CHECK_TURN, CHECK_PUSH, PLAY, PAUSE, OVER = range(6)
TICK_MS = 16
STATE_S = 1.0  # so often it looks whether the ball still scrolls
LOOK_S = 2.0
OPEN, SHUT = 1.0, 20.0  # scroll divisors: one step per count of the sensor, and as good as nothing
TURN_PER_INCH = math.radians(200)  # of ball surface
PUSH_PER_INCH = 260.0
CHECK_INCH = 0.35  # rolled so far, the direction is clear
STATE_KEY = "meteors"
LINE, FAINT = QColor("#c8ffe6"), QColor("#4f9f86")
NOT_FOR_FIRING = {Qt.Key.Key_Escape, Qt.Key.Key_P, Qt.Key.Key_unknown, 0}


def flying(cfg: CustomFwConfig, role: str) -> CustomFwConfig:
    """The settings while playing."""
    new = copy.deepcopy(cfg)
    hw, x = new.hardware, new.extras
    hw.accel_enabled = False  # the same roll always turns by the same angle
    hw.drag_scroll_invert_v = hw.drag_scroll_invert_h = False
    hw.drag_scroll_vertical_only = role == PUSHES
    hw.drag_scroll_div_h = SHUT if role == PUSHES else OPEN
    hw.drag_scroll_div_v = SHUT if role == TURNS else OPEN
    x.straighten_pct, x.end_on_keypress = 0, False  # firing must not end it
    if new.more is not None:
        new.more.gesture_layers = []
    return new


class Pilot:
    """One trackball and what it does in the game."""

    def __init__(self, device, serial: Optional[str], own: bool) -> None:
        """own: opened for the game, so it is closed afterwards too."""
        self.device, self.own, self.dpi, self.role = device, own, 1600, BOTH
        self.client = CustomChannelClient(device.xfer)
        tel = self.client.probe_telemetry()
        if tel is None or not tel.has(CAP_RUNTIME):
            raise HidDeviceError("it needs newer Kloopy firmware")
        self.dpi, self.layer = max(100, tel.current_cpi), tel.active_layer
        self.trial = training.Trial(self.client, serial)

    def fly(self, role: str) -> None:
        self.role = role
        training.live_off(self.client)
        self.trial.set(flying(self.trial.before, role))
        tel = self.client.probe_telemetry()
        self.dpi = max(100, tel.current_cpi) if tel is not None else self.dpi
        self.on()

    def on(self) -> None:
        self.client.set_runtime(RT_TARGET_DRAG_SCROLL, RT_ACTION_ON)

    def scrolls(self) -> bool:
        tel = self.client.probe_telemetry()
        if tel is None:
            raise HidDeviceError("it doesn't answer")
        return tel.drag_scroll_active

    def rest(self) -> None:
        """The pointer is back."""
        training.live_off(self.client)

    def end(self) -> bool:
        """Everything as before. False: it isn't."""
        try:
            training.live_off(self.client, self.layer)
            return self.trial.end()
        finally:
            if self.own:
                self.device.close()


class Steps:
    """Scroll events as inches of ball. Which sign is right and forwards, the player shows before the first game: it
    depends on the system and its settings."""

    def __init__(self) -> None:
        self.right = self.forwards = 0  # +1 or -1 once it is known
        self._seen, self._coarse = 0, True

    def units(self, dx: int, dy: int) -> Tuple[float, float]:
        """Systems without fine scrolling make a whole notch (120) of each step."""
        if self._seen < 12:
            self._seen += 1
            self._coarse = self._coarse and dx % 120 == 0 and dy % 120 == 0
        k = 1 / 120 if self._coarse else 1.0
        return dx * k, dy * k


class Sky(QWidget):
    """Everything drawn as glowing lines, in a field that keeps its shape."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(500, 350)
        self.setAccessibleName("Meteors: the game")
        self.game: Optional[mt.Game] = None
        self.title, self.line, self.small = "", "", ""
        self.best = 0

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("#030807"))
        k = min(self.width() / mt.WIDTH, self.height() / mt.HEIGHT)
        p.translate((self.width() - mt.WIDTH * k) / 2, (self.height() - mt.HEIGHT * k) / 2)
        p.scale(k, k)
        p.setClipRect(QRectF(0, 0, mt.WIDTH, mt.HEIGHT))
        things, faint = QPainterPath(), QPainterPath()
        if self.game is not None:
            self._things(self.game, things, faint)
        mid = mt.WIDTH / 2
        for text, y, h, path in ((self.title, 215, 52, things), (self.line, 305, 20, things), (self.small, 348, 15, faint)):
            for i, row in enumerate(text.split("\n")):
                self._text(path, row, mid - mt.width_of(row, h) / 2, y + i * h * 1.9, h)
        for path, color in ((faint, FAINT), (things, LINE)):
            glow = QColor(color)
            glow.setAlpha(50)
            for pen, width in ((glow, 6.0), (color, 1.7)):
                p.setPen(QPen(pen, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
                p.drawPath(path)
        p.end()

    @staticmethod
    def _text(path: QPainterPath, text: str, x: float, y: float, h: float) -> None:
        for stroke in mt.letters(text, x, y, h):
            path.moveTo(*stroke[0])
            for point in stroke[1:]:
                path.lineTo(*point)

    @staticmethod
    def _shape(path: QPainterPath, points, x: float, y: float, angle: float = 0.0, closed: bool = True,
               reach: float = 60.0) -> None:
        """Also on the other side where it crosses an edge."""
        c, s = math.cos(angle), math.sin(angle)
        turned = [(px * c - py * s, px * s + py * c) for px, py in points]
        xs = [0.0] + ([mt.WIDTH] if x < reach else [-mt.WIDTH] if x > mt.WIDTH - reach else [])
        ys = [0.0] + ([mt.HEIGHT] if y < reach else [-mt.HEIGHT] if y > mt.HEIGHT - reach else [])
        for ox in xs:
            for oy in ys:
                path.moveTo(x + ox + turned[0][0], y + oy + turned[0][1])
                for px, py in turned[1:]:
                    path.lineTo(x + ox + px, y + oy + py)
                if closed:
                    path.closeSubpath()

    def _things(self, g: mt.Game, path: QPainterPath, faint: QPainterPath) -> None:
        for r in g.rocks:
            self._shape(path, r.shape, r.x, r.y, r.angle)
        for s in g.shots:
            path.addEllipse(QPointF(s.x, s.y), 1.6, 1.6)
        for s in g.sparks:
            self._shape(faint, [(-s.length / 2, 0), (s.length / 2, 0)], s.x, s.y, s.angle, closed=False)
        u = g.saucer
        if u is not None:
            self._shape(path, [(-20, 2), (-8, -6), (8, -6), (20, 2), (8, 9), (-8, 9)], u.x, u.y)
            self._shape(path, [(-20, 2), (20, 2)], u.x, u.y, closed=False)
            self._shape(path, [(-8, -6), (-4, -13), (4, -13), (8, -6)], u.x, u.y, closed=False)
        ship = [(0, -17), (11, 13), (0, 7), (-11, 13)]
        if g.ship is not None and (g.safe <= 0 or int(g.safe * 8) % 2 == 0):
            self._shape(path, ship, g.ship.x, g.ship.y, g.ship.angle)
            if g.pushed > 0.05:
                flame = 14 + 16 * g.pushed * random.uniform(0.7, 1.0)
                self._shape(path, [(-5, 11), (0, flame), (5, 11)], g.ship.x, g.ship.y, g.ship.angle, closed=False)
        self._text(path, str(g.score), 24, 22, 26)
        self._text(faint, f"BEST {max(self.best, g.score)}", mt.WIDTH / 2 - mt.width_of(f"BEST {self.best}", 14) / 2, 22, 14)
        for i in range(min(8, g.lives - (g.ship is not None))):
            self._shape(faint, [(x * 0.7, y * 0.7) for x, y in ship], 34 + i * 22, 74)


class MeteorsWindow(QDialog):
    """device: the main window's connected trackball. find(), open_device(found): the others."""

    changed = pyqtSignal()  # as the training window has it; nothing here changes what is stored

    def __init__(self, device, called: str, serial: Optional[str], find: Callable[[], List[DiscoveredDevice]],
                 open_device: Callable[[DiscoveredDevice], object], load_state: Callable[[], dict],
                 save_state: Callable[[dict], None], parent: Optional[QWidget] = None,
                 rng: Optional[random.Random] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Meteors")
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)
        self.resize(1000, 800)
        self._device, self._called, self._serial = device, called, serial
        self._find, self._open, self._save, self._rng = find, open_device, save_state, rng
        state = load_state()
        state = state if isinstance(state, dict) else {}
        fire, feel, best = state.get("fire"), state.get("feel"), state.get("best")
        self.fire_key = fire if isinstance(fire, int) and fire not in NOT_FOR_FIRING else int(Qt.Key.Key_Space)
        self.best: Dict[str, int] = {k: v for k, v in (best if isinstance(best, dict) else {}).items() if isinstance(v, int)}
        self.part = MENU
        self.game: Optional[mt.Game] = None
        self.pilots: List[Pilot] = []
        self.steps = Steps()
        self._others: List[DiscoveredDevice] = []
        self._crew = ""  # who the pilots are, so that the check is done again for others
        self._choosing_key = self._gone = False
        self._rolled = [0.0, 0.0]
        self._last = self._state_at = self._quiet_at = self._look_at = 0.0
        self._held: set = set()  # what fires at the moment
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.sky = Sky()
        v.addWidget(self.sky, stretch=1)
        self.bar = QFrame()  # hidden while playing: the pointer stands still then, and a click must fire
        b = QVBoxLayout(self.bar)
        self.note = WrappedLabel()
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        b.addWidget(self.note)
        form = QFormLayout()
        self.cmb_crew = QComboBox()
        form.addRow("Play with:", self.cmb_crew)
        self.btn_key = QPushButton()
        self.btn_key.setToolTip("The trackball's own mouse buttons fire as well")
        form.addRow("Fire key:", self.btn_key)
        self.sld_feel = QSlider(Qt.Orientation.Horizontal)
        self.sld_feel.setRange(40, 250)
        self.sld_feel.setValue(max(40, min(250, feel)) if isinstance(feel, int) else 100)
        self.sld_feel.setAccessibleName("How far the ship turns")
        self.sld_feel.setToolTip("How far the ship turns and how hard it is pushed when you roll the ball")
        form.addRow("Ball, slow to fast:", self.sld_feel)
        b.addLayout(form)
        row = QHBoxLayout()
        self.btn_go, self.btn_close = QPushButton("Start (Enter)"), QPushButton("Close (Esc)")
        row.addStretch(1)
        row.addWidget(self.btn_go)
        row.addWidget(self.btn_close)
        b.addLayout(row)
        v.addWidget(self.bar)
        for w in (self.btn_key, self.btn_go, self.btn_close):
            w.setAutoDefault(False)
            w.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # keys belong to the game
        self.btn_go.clicked.connect(self.go)
        self.btn_close.clicked.connect(self.reject)
        self.btn_key.clicked.connect(self._choose_key)
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self.tick)
        self._timer.start()
        self._look()
        self._show_menu("METEORS", "ROLL SIDEWAYS TO TURN, FORWARDS TO FLY", "FIRE WITH A TRACKBALL BUTTON OR THE FIRE KEY")

    # ---- menu ----
    def _show_menu(self, title: str, line: str = "", small: str = "", go: str = "Start (Enter)", part: int = MENU) -> None:
        self.part = part
        self._held.clear()
        self.sky.title, self.sky.line, self.sky.small = title, line, small
        self.sky.best = self.best.get(self._mode(), 0)
        self.btn_go.setText(go)
        self.btn_go.setEnabled(not self._gone)
        self.cmb_crew.setEnabled(part != PAUSE and not self._gone)
        self.btn_key.setText(f"{self._key_name()} – change…")
        self._choosing_key = False
        self.sky.unsetCursor()
        self.bar.show()
        self.sky.update()

    def _key_name(self) -> str:
        return QKeySequence(self.fire_key).toString(QKeySequence.SequenceFormat.NativeText) or Qt.Key(self.fire_key).name[4:]

    def _choose_key(self) -> None:
        self._choosing_key = True
        self.btn_key.setText("Press a key…")

    def _look(self) -> None:
        """Which trackballs could play along."""
        self._look_at = time.monotonic() + LOOK_S
        mine = getattr(self._device, "device_path", None)
        try:
            found = list(self._find())
        except Exception as exc:
            self._log(f"looking for trackballs failed: {type(exc).__name__}")
            return
        others = [f for f in found if f.path != mine and f.model.supports_custom_fw]
        if self.cmb_crew.count() and [f.path for f in others] == [f.path for f in self._others]:
            return
        self._others = others
        models = [f.model.model_id for f in found]
        self.cmb_crew.clear()
        self.cmb_crew.addItem(f"{self._called}: turns and flies", None)
        for f in others:
            name = trackball_names.title(f, models.count(f.model.model_id) == 1)
            self.cmb_crew.addItem(f"Two: {self._called} turns, {name} flies", (f.path, TURNS))
            self.cmb_crew.addItem(f"Two: {name} turns, {self._called} flies", (f.path, PUSHES))
        self.note.setText("Your settings are only changed for the game and put back afterwards."
                          + ("" if others else " Plug in a second trackball to turn with one and fly with the other."))

    def _mode(self) -> str:
        return "two" if self.cmb_crew.currentData() else "one"

    # ---- the trackballs ----
    def _man(self) -> None:
        """Take the chosen trackballs, give back the others."""
        chosen = self.cmb_crew.currentData()
        crew = repr(chosen)
        if crew != self._crew or not self.pilots:
            self._release()
            self.pilots.append(Pilot(self._device, self._serial, own=False))
            if chosen is not None:
                other = next((f for f in self._others if f.path == chosen[0]), None)
                if other is None:
                    raise HidDeviceError("the second one is gone")
                dev = self._open(other)
                try:
                    dev.connect()
                    if dev.device_path != other.path:
                        raise HidDeviceError("it is no longer where it was")
                    self.pilots.append(Pilot(dev, other.serial, own=True))
                except Exception:
                    dev.close()
                    raise
            self._crew, self.steps = crew, Steps()
        mine = chosen[1] if chosen is not None else BOTH
        for pilot, role in zip(self.pilots, (mine, PUSHES if mine == TURNS else TURNS)):
            pilot.fly(role)

    def _release(self) -> bool:
        """True: all of them have their settings from before."""
        ok, pilots = True, self.pilots
        self.pilots, self._crew = [], ""
        for pilot in pilots:
            try:
                ok = pilot.end() and ok
            except (HidDeviceError, OSError) as exc:
                self._log(f"the settings from before couldn't be put back: {exc}")
                ok = False
        return ok

    def _rest(self) -> None:
        for pilot in self.pilots:
            pilot.rest()

    def _dpi(self, role: str) -> int:
        return next((p.dpi for p in self.pilots if p.role in (role, BOTH)), 1600)

    def _lost(self, exc: Exception) -> None:
        self._log(f"stopped, a trackball doesn't answer: {exc}")
        second = len(self.pilots) > 1 or self.cmb_crew.currentData() is not None
        ok = self._release()
        self.game = self.sky.game = None
        self._show_menu("NO ANSWER")
        self.note.setText(f"{'A' if second else 'The'} trackball can't play: {exc}."
                          + ("" if ok else " Plug it in again: Kloopy then offers to put its settings back."))

    @staticmethod
    def _log(text: str) -> None:
        get_logger().log(logging.INFO, f"Meteors: {text}")

    # ---- playing ----
    def go(self) -> None:
        """Start, go on, or play again."""
        if self.part not in (MENU, PAUSE, OVER) or self._gone:
            return
        if not self.underMouse():  # it will stand still, and clicks and scrolling go to what is under it
            self.note.setText("Move the pointer into this window first.")
            return
        self._quiet()
        try:
            self._man()
        except (HidDeviceError, OSError) as exc:
            self._lost(exc)
            return
        if self.part != PAUSE:
            self.game = None
        self._store()
        self.setFocus()
        self.bar.hide()
        self.sky.setCursor(Qt.CursorShape.BlankCursor)
        self._state_at = time.monotonic() + STATE_S
        if not self.steps.right:
            self._ask(CHECK_TURN)
        elif not self.steps.forwards:
            self._ask(CHECK_PUSH)
        else:
            self._play()

    def _ask(self, part: int) -> None:
        self.part, self._rolled = part, [0.0, 0.0]
        two = len(self.pilots) > 1
        self.sky.game = None
        if part == CHECK_TURN:
            self.sky.title, self.sky.line = "ROLL RIGHT", "THE BALL THAT TURNS" if two else "SO THE SHIP KNOWS WHICH WAY TO TURN"
        else:
            self.sky.title, self.sky.line = "ROLL FORWARDS", "THE BALL THAT FLIES" if two else "AWAY FROM YOU: THAT IS THE ENGINE"
        self.sky.small = "ESC: BACK"
        self.sky.update()

    def _play(self) -> None:
        if self.game is None:
            self.game = mt.Game(self._rng)
        self.sky.game, self.sky.best = self.game, self.best.get(self._mode(), 0)
        self.sky.title = self.sky.line = self.sky.small = ""
        self.part, self._last = PLAY, time.monotonic()

    def pause(self, why: str = "") -> None:
        if self.part not in (PLAY, CHECK_TURN, CHECK_PUSH):
            return
        playing = self.part == PLAY
        try:
            self._rest()
        except (HidDeviceError, OSError) as exc:
            self._lost(exc)
            return
        if playing:
            self._show_menu("PAUSED", why, go="Go On (Enter)", part=PAUSE)
        else:
            self._show_menu("METEORS")

    def wheelEvent(self, event) -> None:  # noqa: N802
        event.accept()
        d = event.angleDelta() if not event.angleDelta().isNull() else event.pixelDelta()
        self.rolled(d.x(), d.y())

    def rolled(self, dx: int, dy: int) -> None:
        if self.part not in (CHECK_TURN, CHECK_PUSH, PLAY):
            return
        x, y = self.steps.units(dx, dy)
        x, y = x * OPEN / self._dpi(TURNS), y * OPEN / self._dpi(PUSHES)
        if self.part == PLAY:
            feel = self.sld_feel.value() / 100
            if len(self.pilots) == 1 and abs(y) < 0.6 * abs(x):
                y = 0.0  # nobody rolls quite straight
            self.game.turn(x * self.steps.right * TURN_PER_INCH * feel)
            self.game.push(y * self.steps.forwards * PUSH_PER_INCH * feel)
            return
        self._rolled[0] += x
        self._rolled[1] += y
        x, y = self._rolled
        if self.part == CHECK_TURN and abs(x) > CHECK_INCH and abs(x) > 1.5 * abs(y):
            self.steps.right = 1 if x > 0 else -1
            self._play() if self.steps.forwards else self._ask(CHECK_PUSH)
        elif self.part == CHECK_PUSH and abs(y) > CHECK_INCH and abs(y) > 1.5 * abs(x):
            self.steps.forwards = 1 if y > 0 else -1
            self._play()
        elif math.hypot(x, y) > 3 * CHECK_INCH:  # neither one nor the other: from the start
            self._rolled = [0.0, 0.0]

    def tick(self) -> None:
        now = time.monotonic()
        if self.part in (MENU, OVER):
            if now >= self._look_at and not self.cmb_crew.view().isVisible() and not self.pilots:
                self._look()
            return
        if self.part == PAUSE:
            return
        if now >= self._quiet_at:
            self._quiet()
        if now >= self._state_at:
            self._state_at = now + STATE_S
            try:
                stopped = not all([p.scrolls() for p in self.pilots])
            except (HidDeviceError, OSError) as exc:
                self._lost(exc)
                return
            if stopped:
                self.pause("A BUTTON SWITCHED THE BALL BACK TO THE POINTER")
                return
        if self.part != PLAY:
            return
        dt, self._last = min(0.05, now - self._last), now
        self.game.firing = bool(self._held)
        self.game.step(dt)
        self.sky.update()
        if self.game.over and not self.game.sparks:
            self._over()

    def _over(self) -> None:
        g, mode = self.game, self._mode()
        record = g.score > self.best.get(mode, 0)
        if record:
            self.best[mode] = g.score
        self._store()
        try:
            self._rest()
        except (HidDeviceError, OSError) as exc:
            self._lost(exc)
            return
        share = f", {round(100 * g.hit / g.fired)} OF 100 SHOTS HIT" if g.fired else ""
        self._show_menu("NEW BEST" if record else "GAME OVER", f"{g.score} POINTS", f"WAVE {g.wave}{share}", go="Play Again (Enter)",
                        part=OVER)

    def _store(self) -> None:
        self._save({"fire": self.fire_key, "feel": self.sld_feel.value(), "best": self.best})

    def _quiet(self) -> None:
        """The gesture guide shows nothing meanwhile."""
        self._quiet_at = time.monotonic() + RENEW_MS / 1000
        pause_guide()

    # ---- keys and buttons ----
    def keyPressEvent(self, event) -> None:  # noqa: N802
        key = int(event.key())
        if event.isAutoRepeat():
            return
        if self._choosing_key:
            if key == Qt.Key.Key_Escape or key not in NOT_FOR_FIRING:
                if key != Qt.Key.Key_Escape:
                    self.fire_key = key
                    self._store()
                self._choosing_key = False
                self.btn_key.setText(f"{self._key_name()} – change…")
            return
        flying_now = self.part in (PLAY, CHECK_TURN, CHECK_PUSH)
        if key == Qt.Key.Key_Escape:
            self.pause() if flying_now else self.reject()
        elif self.part == PLAY and key == self.fire_key:
            self._held.add(key)
            self.game.firing = True
        elif self.part == PLAY and key == Qt.Key.Key_P:
            self.pause()
        elif not flying_now and key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.go()

    def keyReleaseEvent(self, event) -> None:  # noqa: N802
        if not event.isAutoRepeat():
            self._held.discard(int(event.key()))

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if self.part == PLAY:
            self._held.add(event.button())

    mouseDoubleClickEvent = mousePressEvent  # the second of two quick shots  # noqa: N815

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._held.discard(event.button())

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == event.Type.ActivationChange and not self.isActiveWindow() and self.isVisible():
            self.pause("ANOTHER WINDOW CAME TO THE FRONT")

    def done(self, result: int) -> None:
        self._timer.stop()
        self.part = MENU
        self._store()
        if not self._release():
            self._log("not all settings are back; Kloopy offers it again when the trackball connects")
        super().done(result)
