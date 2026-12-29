"""What the games share in which the ball itself is the control (meteors_window.py, marble_window.py).

The trackball is set to Drag Scroll meanwhile: the pointer stands still, and the ball's movement arrives as fine scroll
steps, sideways and up and down apart. That works on every system and needs no special firmware. With two trackballs, one
is set to hardly scroll up and down and the other one not to scroll sideways.
All settings are only tried (training.Trial) and put back afterwards."""

from __future__ import annotations

import copy
import math
import random
import time
from typing import Callable, List, Optional, Sequence, Tuple

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QComboBox, QSlider, QWidget

from . import mac_scroll, trackball_names, training
from .custom_channel import CAP_RUNTIME, RT_ACTION_ON, RT_TARGET_DRAG_SCROLL, CustomChannelClient, CustomFwConfig
from .game_window import CHECK_PUSH, CHECK_TURN, MENU, OVER, PAUSE, PLAY, GameWindow, LineSky
from .hid_device import DiscoveredDevice, HidDeviceError
from .hud import RENEW_MS, pause_guide

BOTH, TURNS, PUSHES = "both", "turns", "pushes"
STATE_S = 1.0  # so often it looks whether the ball still scrolls
LOOK_S = 2.0
OPEN, SHUT = 1.0, 20.0  # scroll divisors: one step per count of the sensor, and as good as nothing
CHECK_INCH = 0.35  # rolled so far, the direction is clear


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
        """The pointer is back, with the user's own settings: another window may be in front."""
        training.live_off(self.client)
        self.trial.set(self.trial.before)

    def end(self) -> bool:
        """Everything as before. False: it isn't."""
        try:
            return training.all_back(self.trial, self.client, self.layer, lambda: self.device.connected)
        finally:
            if self.own:
                self.device.close()


class Steps:
    """Scroll events as inches of ball. Which sign is right and forwards, the player shows before the first game: it
    depends on the system and its settings."""

    def __init__(self) -> None:
        self.right = self.forwards = 0  # +1 or -1 once it is known
        self._seen, self._coarse = 0, True
        self._least = 0.0

    def counts(self, dx: float, dy: float) -> Tuple[float, float]:
        """macOS (mac_scroll.py): the unit isn't documented, but the least amount that comes is one step of the
        trackball. Slow rolling, as at the start of the direction check, shows it."""
        for d in (abs(dx), abs(dy)):
            if d > 1e-4 and (not self._least or d < self._least):
                self._least = d
        return (dx / self._least, dy / self._least) if self._least else (0.0, 0.0)

    def units(self, dx: int, dy: int) -> Tuple[float, float]:
        """Systems without fine scrolling make a whole notch (120) of each step."""
        if self._seen < 12:
            self._seen += 1
            self._coarse = self._coarse and dx % 120 == 0 and dy % 120 == 0
        k = 1 / 120 if self._coarse else 1.0
        return dx * k, dy * k


class BallGameWindow(GameWindow):
    """device: the main window's connected trackball. find(), open_device(found): the others."""

    FEEL_TIP = "How much happens when you roll the ball"

    def __init__(self, sky: LineSky, device, called: str, serial: Optional[str], find: Callable[[], List[DiscoveredDevice]],
                 open_device: Callable[[DiscoveredDevice], object], load_state: Callable[[], dict],
                 save_state: Callable[[dict], None], parent: Optional[QWidget] = None,
                 rng: Optional[random.Random] = None) -> None:
        super().__init__(sky, load_state, save_state, parent)
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self._device, self._called, self._serial = device, called, serial
        self._find, self._open, self._rng = find, open_device, rng
        self.pilots: List[Pilot] = []
        self.steps = Steps()
        self._others: List[DiscoveredDevice] = []
        self._crew = ""  # who the pilots are, so that the check is done again for others
        self._rolled = [0.0, 0.0]
        self._last = self._state_at = self._quiet_at = self._look_at = 0.0
        self.cmb_crew = QComboBox()
        self.form.insertRow(0, "Play with:", self.cmb_crew)
        feel = self.state.get("feel")
        self.sld_feel = QSlider(Qt.Orientation.Horizontal)
        self.sld_feel.setRange(40, 250)
        self.sld_feel.setValue(max(40, min(250, feel)) if isinstance(feel, int) else 100)
        self.sld_feel.setAccessibleName("Ball, slow to fast")
        self.sld_feel.setToolTip(self.FEEL_TIP)
        self.form.addRow("Ball, slow to fast:", self.sld_feel)
        self._mac = mac_scroll.watch()
        self._sum = [0.0, 0.0]  # steps of the ball, for the log
        self._timer.start()
        self._look()

    # ---- for each game ----
    def crews(self, others: Sequence[Tuple[DiscoveredDevice, str]]) -> List[Tuple[str, Optional[tuple]]]:
        """What can be chosen: text, and None or (path of the second trackball, what the first one does)."""
        return [(self._called, None)]

    def about_crews(self, others: bool) -> str:
        return ""

    def why(self, part: int, two: bool) -> str:
        """The line under "Roll right" (CHECK_TURN) and "Roll forwards"."""
        return ""

    def new_game(self):
        raise NotImplementedError

    def steer(self, right: float, forwards: float) -> None:
        """The ball was rolled so many inches, times what the slider says."""

    def play_on(self, dt: float) -> None:
        self.game.step(dt)

    def ended(self) -> bool:
        return self.game.over

    def summary(self) -> Tuple[str, str]:
        return f"{self.game.score} POINTS", ""

    # ---- menu, trackballs, playing ----
    def show_menu(self, *args, **kw) -> None:
        super().show_menu(*args, **kw)
        self.cmb_crew.setEnabled(self.part != PAUSE)

    def _look(self) -> None:
        """Which trackballs could play along."""
        self._look_at = time.monotonic() + LOOK_S
        mine = getattr(self._device, "device_path", None)
        try:
            found = list(self._find())
        except Exception as exc:
            self.log(f"looking for trackballs failed: {type(exc).__name__}")
            return
        others = [f for f in found if f.path != mine and f.model.supports_custom_fw]
        if self.cmb_crew.count() and [f.path for f in others] == [f.path for f in self._others]:
            return
        self._others = others
        models = [f.model.model_id for f in found]
        self.cmb_crew.clear()
        for text, chosen in self.crews([(f, trackball_names.title(f, models.count(f.model.model_id) == 1)) for f in others]):
            self.cmb_crew.addItem(text, chosen)
        self.note.setText("Your settings are only changed for the game and put back afterwards." + self.about_crews(bool(others)))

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
                self.log(f"the settings from before couldn't be put back: {exc}")
                ok = False
        return ok

    def _rest(self) -> None:
        for pilot in self.pilots:
            pilot.rest()

    def _dpi(self, role: str) -> int:
        return next((p.dpi for p in self.pilots if p.role in (role, BOTH)), 1600)

    def _lost(self, exc: Exception) -> None:
        self.log(f"stopped, a trackball doesn't answer: {exc}")
        second = len(self.pilots) > 1 or self.cmb_crew.currentData() is not None
        ok = self._release()
        self.game = self.sky.game = None
        self.show_menu("NO ANSWER")
        self.note.setText(f"{'A' if second else 'The'} trackball can't play: {exc}."
                          + ("" if ok else " Plug it in again: Kloopy then offers to put its settings back."))

    def go(self) -> None:
        """Start, go on, or play again."""
        if self.running:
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
        self.store()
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
        self.sky.game = None
        self.sky.title = "ROLL RIGHT" if part == CHECK_TURN else "ROLL FORWARDS"
        self.sky.line, self.sky.small = self.why(part, len(self.pilots) > 1), "ESC: BACK"
        self.sky.update()

    def _play(self) -> None:
        if self.game is None:
            self.game = self.new_game()
        self.sky.game, self.sky.best = self.game, self.best.get(self.mode(), 0)
        self.sky.title = self.sky.line = self.sky.small = ""
        self.part, self._last = PLAY, time.monotonic()

    def pause(self, why: str = "") -> None:
        if not self.running:
            return
        playing = self.part == PLAY
        self._log_scrolling()
        try:
            self._rest()
        except (HidDeviceError, OSError) as exc:
            self._lost(exc)
            return
        if playing:
            self.show_menu("PAUSED", why, go="Go On (Enter)", part=PAUSE)
        else:
            self.show_menu(self.TITLE.upper())

    def _log_scrolling(self) -> None:
        """So that a report about too slow or too fast steering can be understood."""
        mac = self._mac
        how = "" if mac is None else (f", macOS {'raw' if mac.has_raw else 'accelerated'} amounts, {mac.events} events, "
                                      f"one step = {self.steps._least:g}")
        self.log(f"the ball rolled {self._sum[0]:.0f} steps sideways, {self._sum[1]:.0f} up and down at "
                 f"{self._dpi(BOTH)} DPI{how}")
        self._sum = [0.0, 0.0]

    def wheelEvent(self, event) -> None:  # noqa: N802
        event.accept()
        if self._mac is not None:
            self.rolled(*self._mac.take(), whole=False)
            return
        d = event.angleDelta() if not event.angleDelta().isNull() else event.pixelDelta()
        self.rolled(d.x(), d.y())

    def rolled(self, dx: float, dy: float, whole: bool = True) -> None:
        """whole: as Qt gives it; otherwise the system's own amounts (macOS)."""
        if not self.running:
            return
        x, y = self.steps.units(dx, dy) if whole else self.steps.counts(dx, dy)
        self._sum[0] += abs(x)
        self._sum[1] += abs(y)
        x, y = x * OPEN / self._dpi(TURNS), y * OPEN / self._dpi(PUSHES)
        if self.part == PLAY:
            feel = self.sld_feel.value() / 100
            self.steer(x * self.steps.right * feel, y * self.steps.forwards * feel)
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
        self.play_on(dt)
        self.sky.update()
        if self.ended():
            self._over()

    def _over(self) -> None:
        self._log_scrolling()
        record = self.new_best(self.game.score)
        try:
            self._rest()
        except (HidDeviceError, OSError) as exc:
            self._lost(exc)
            return
        line, small = self.summary()
        self.show_menu("NEW BEST" if record else "GAME OVER", line, small, go="Play Again (Enter)", part=OVER)

    def to_store(self) -> dict:
        return {**super().to_store(), "feel": self.sld_feel.value()}

    def _quiet(self) -> None:
        """The gesture guide shows nothing meanwhile."""
        self._quiet_at = time.monotonic() + RENEW_MS / 1000
        pause_guide()

    def done(self, result: int) -> None:
        mac_scroll.stop(self._mac)
        self._mac = None
        if not self._release():
            self.log("not all settings are back; Kloopy offers it again when the trackball connects")
        super().done(result)
