"""Records typed keys as macro steps: the button, and how key events become steps."""

from __future__ import annotations

from typing import List, NamedTuple, Optional, Set

from PyQt6.QtCore import QTimer, pyqtSignal
from PyQt6.QtGui import QGuiApplication, QKeyEvent
from PyQt6.QtWidgets import QPushButton, QWidget

from . import platform_support
from .macros import MAX_DELAY_MS, MacroStep, simplify_presses
from .qt_keys import qmk_for_qt_key

SHIFTS = (0xE1, 0xE5)
MODIFIERS = range(0xE0, 0xE8)
LONG_PAUSE_MS = 1000  # a pause this long between two letters is meant, so it splits the text
HELD_MS = 500  # a letter held this long is meant as holding the key


class KeyEvent(NamedTuple):
    kind: str  # "down" or "up"
    code: int
    ms: int


def _char(code: int, shift: bool) -> str:
    """What a key types on every common layout alike: letters, digits without Shift, space.
    Not the other signs, they are elsewhere on many keyboards."""
    if 0x04 <= code <= 0x1D:
        return chr((65 if shift else 97) + code - 0x04)
    if 0x1E <= code <= 0x27 and not shift:
        return "1234567890"[code - 0x1E]
    return " " if code == 0x2C and not shift else ""


def _typed_runs(events: List[KeyEvent], split_ms: Optional[int]) -> List[List[int]]:
    """Which events are plain typing: for each stretch, the indexes of its key presses. Keys held
    with others, held long, and single letters are not: those stay as key steps."""
    runs: List[List[int]] = [[]]
    held: Set[int] = set()  # everything down except letters that count as typed
    typed: Set[int] = set()
    last = None
    for i, (kind, code, ms) in enumerate(events):
        if kind == "up":
            held.discard(code)
            typed.discard(code)
            continue
        up = next((e.ms for e in events[i + 1:] if e.kind == "up" and e.code == code), ms)
        shift = any(s in held for s in SHIFTS)
        if _char(code, shift) and not held - set(SHIFTS) and up - ms < HELD_MS:
            if split_ms is not None and last is not None and ms - last >= split_ms:
                runs.append([])
            runs[-1].append(i)
            typed.add(code)
            last = ms
        else:
            held.add(code)
            if code not in SHIFTS:
                runs.append([])
                last = None
    return [r for r in runs if len(r) > 1]


def _shift_spans(events: List[KeyEvent]):
    """(index of the press, index of the release) of every Shift."""
    for i, e in enumerate(events):
        if e.kind == "down" and e.code in SHIFTS:
            up = next((j for j in range(i + 1, len(events))
                       if events[j].kind == "up" and events[j].code == e.code), len(events))
            yield i, up


def steps_from_events(events: List[KeyEvent], min_delay_ms: Optional[int], taps: bool, text: bool) -> List[MacroStep]:
    """min_delay_ms: None leaves pauses out. taps: press + release become one step. text: plain
    typing becomes one text step, without the short pauses between its letters."""
    runs = _typed_runs(events, LONG_PAUSE_MS if min_delay_ms is not None else None) if text else []
    gone: Set[int] = set()
    while True:  # a Shift that also does something else keeps the letters typed with it as keys
        inside = {i: n for n, r in enumerate(runs) for i in r}
        gone, bad = set(), set()
        for down, up in _shift_spans(events):
            presses = [i for i in range(down + 1, up) if events[i].kind == "down" and events[i].code not in SHIFTS]
            of = {inside.get(i) for i in presses}
            if presses and None not in of and len(of) == 1:
                gone |= {down, up}
            else:
                bad |= {n for n in of if n is not None}
        if not bad:
            break
        runs = [r for n, r in enumerate(runs) if n not in bad]

    out: List[MacroStep] = []
    first = {r[0]: r for r in runs}
    swallowed = {i for r in runs for i in r}
    ends = {}
    for i in swallowed:
        ends[i] = next((j for j in range(i + 1, len(events))
                        if events[j].kind == "up" and events[j].code == events[i].code), i)
    skip = gone | set(ends.values())
    last_ms: Optional[int] = None

    def pause(ms: int) -> None:
        if last_ms is not None and min_delay_ms is not None and ms - last_ms >= min_delay_ms:
            out.append(MacroStep("delay", min(ms - last_ms, MAX_DELAY_MS)))

    for i, e in enumerate(events):
        if i in first:
            run = first[i]
            pause(e.ms)
            spans = [(d, u) for d, u in _shift_spans(events)]
            out.append(MacroStep("text", "".join(
                _char(events[k].code, any(d < k < u for d, u in spans)) for k in run)))
            last_ms = events[ends[run[-1]]].ms
        elif i not in swallowed and i not in skip:
            pause(e.ms)
            out.append(MacroStep(e.kind, e.code))
            last_ms = e.ms
    return simplify_presses(out) if taps else out


class MacroRecorderButton(QPushButton):
    """Checkable button: while checked it grabs the keyboard and records presses/releases."""

    recorded = pyqtSignal(list)  # List[MacroStep]
    started = pyqtSignal()
    lostKeyboard = pyqtSignal()  # another program's window took it; what was recorded is kept
    unknownKeys = pyqtSignal(list)  # what was typed but no macro can hold (List[str])

    IDLE_TEXT = "● Record Keys"
    REC_TEXT = "■ Recording… type now, click here to stop"

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(self.IDLE_TEXT, parent)
        self.setCheckable(True)
        self.record_delays = True
        self.min_delay_ms = 50
        self.combine_taps = True
        self.join_text = True
        self._events: List[KeyEvent] = []
        self._held: List[int] = []
        self._unknown: List[str] = []
        self.toggled.connect(self._on_toggled)
        # The grab covers Kloopy's own windows only: when a shortcut opens a launcher, the rest
        # of the typing goes there.
        QGuiApplication.instance().focusWindowChanged.connect(self._on_focus_window)

    def _on_toggled(self, on: bool) -> None:
        if on:
            self._events, self._held, self._unknown = [], [], []
            self.setText(self.REC_TEXT)
            self.grabKeyboard()
            self.started.emit()
            return
        self.releaseKeyboard()
        self.setText(self.IDLE_TEXT)
        events, self._events = self._events, []
        if events:  # keys still held when recording stopped are released at the end
            events += [KeyEvent("up", kc, events[-1].ms) for kc in reversed(self._held)]
            self._held = []
            self.recorded.emit(self.steps_from_events(events))
        if self._unknown:
            self.unknownKeys.emit(self._unknown)

    def stop(self) -> None:
        """Stop and keep what was recorded; nothing happens when it isn't recording."""
        self.setChecked(False)

    def cancel(self) -> None:
        self._events, self._held, self._unknown = [], [], []
        self.setChecked(False)

    def _on_focus_window(self, window) -> None:
        if not self.isChecked() or window is self.window().windowHandle():
            return
        self._drop_unfinished_shortcut()
        self.stop()
        # Between two windows of Kloopy there is a moment without any: look again after it. One
        # of its own dialogs explains itself.
        QTimer.singleShot(200, self._explain_stop)

    def _drop_unfinished_shortcut(self) -> None:
        """Of Win+R or Alt+Tab only the modifier arrives. Played back alone it would open the Start
        menu or a menu bar, so it goes, unless a key was recorded with it."""
        for kc in [k for k in self._held if k in MODIFIERS]:
            at = max(i for i, e in enumerate(self._events) if e.kind == "down" and e.code == kc)
            if not any(e.kind == "down" and e.code not in MODIFIERS for e in self._events[at + 1:]):
                del self._events[at]
                self._held.remove(kc)

    def _explain_stop(self) -> None:
        now = QGuiApplication.focusWindow()
        if now is None or now is self.window().windowHandle():
            self.lostKeyboard.emit()

    def hideEvent(self, event) -> None:  # noqa: N802
        self.stop()  # another page was opened, or the window closes
        super().hideEvent(event)

    def feed(self, kind: str, qt_key: int, timestamp_ms: int, text: str = "") -> None:
        """Record one key event (also used by tests)."""
        kc = qmk_for_qt_key(qt_key, platform_support.IS_MACOS)
        if kc is None:
            if kind == "down" and text.strip() and text not in self._unknown:
                self._unknown.append(text)
            return
        if kind == "down":
            if kc in self._held:
                return  # auto-repeat
            self._held.append(kc)
        else:
            if kc not in self._held:
                return
            self._held.remove(kc)
        self._events.append(KeyEvent(kind, kc, timestamp_ms))

    def steps_from_events(self, events: List[KeyEvent]) -> List[MacroStep]:
        return steps_from_events(events, self.min_delay_ms if self.record_delays else None,
                                 self.combine_taps, self.join_text and self.combine_taps)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if not self.isChecked():
            super().keyPressEvent(event)
            return
        if not event.isAutoRepeat():
            self.feed("down", event.key(), event.timestamp(), event.text())
        event.accept()

    def keyReleaseEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if not self.isChecked():
            super().keyReleaseEvent(event)
            return
        if not event.isAutoRepeat():
            self.feed("up", event.key(), event.timestamp())
        event.accept()
