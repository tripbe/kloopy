"""MIDI controls: what the trackball sends to music programs (firmware pk_midi.h, build option "MIDI controls").

Up to 16 controls are set up once and then assigned like any key. Each has two keys on the trackball, "up" and
"down"; only a knob uses the second one. The trackball stores 4 bytes for each; the names are Kloopy's own."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

CONTROLS = 16
SIZE = 4           # bytes of one control
PER_PACKET = 4     # controls in one VAL_MIDI packet
KNOB, NOTE, FIXED = "knob", "note", "fixed"
_TYPES = (None, KNOB, NOTE, FIXED)  # the firmware's PK_MIDI_*
RELATIVE = (1, 2, 3)  # REAPER's names: two's complement, offset 64, sign bit
POSITION = 4  # where the knob stands, 0 to 127; the trackball counts, from the middle on after plugging it in
FORMS = RELATIVE + (POSITION,)
STEP_MAX = 63
NO_RELEASE = 0x80
NAME_MAX = 16
WHEELS = 4         # VAL_MIDI data[3]: what the two wheels turn while the ball turns a knob (KnobWheels)
TEST = 0xFE        # VAL_MIDI data[3]: send this one, stored or not
TEST_UP, TEST_DOWN, TEST_RELEASE = range(3)

FIRST_KEY = 0x7E63  # firmware PKC_MIDI_FIRST: control n has FIRST_KEY + 2n ("up") and the next one ("down")
LAST_KEY = FIRST_KEY + 2 * CONTROLS - 1
UP_SIGN, DOWN_SIGN = "▲", "▼"

# Firmware with CAP5_BALL_KNOBS: the ball turns control n, by rolling up and down or left and right, until the key
# comes again or the layer is left (held and rolled: until it is let go). The last one scrolls in the same way.
BALL_KNOB_FIRST = LAST_KEY + 1  # PKC_BALL_KNOB_FIRST, 0x7E83
BALL_SIDE_FIRST = BALL_KNOB_FIRST + CONTROLS  # PKC_BALL_SIDE_FIRST, 0x7E93
BALL_SCROLL = BALL_SIDE_FIRST + CONTROLS  # PKC_BALL_SCROLL, 0x7EA3


def _limit(value: Any, low: int, high: int, default: int) -> int:
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError, OverflowError):
        return default


def clean_name(text: Any) -> str:
    return " ".join(str(text or "").split())[:NAME_MAX].strip() if isinstance(text, str) else ""


@dataclass
class MidiControl:
    kind: str = KNOB
    channel: int = 1   # 1 to 16, as programs show it
    number: int = 0    # controller or note, 0 to 127
    step: int = 1      # knob: amount per step
    relative: int = 2  # knob, one of FORMS: how a step is sent
    strength: int = 100               # note
    press: int = 127                  # fixed value
    release: Optional[int] = 0        # fixed value; None: nothing is sent on release
    name: str = field(default="", compare=False)  # not on the trackball

    def to_bytes(self) -> bytes:
        head = _TYPES.index(self.kind) << 4 | _limit(self.channel, 1, 16, 1) - 1
        number = _limit(self.number, 0, 127, 0)
        if self.kind == KNOB:
            return bytes((head, number, _limit(self.step, 1, STEP_MAX, 1), self.relative if self.relative in FORMS else 2))
        if self.kind == NOTE:
            return bytes((head, number, _limit(self.strength, 1, 127, 100), 0))
        return bytes((head, number, _limit(self.press, 0, 127, 127),
                      NO_RELEASE if self.release is None else _limit(self.release, 0, 127, 0)))

    @classmethod
    def from_bytes(cls, raw: bytes) -> Optional["MidiControl"]:
        """None: empty, or nothing this version knows."""
        kind = _TYPES[raw[0] >> 4] if raw[0] >> 4 < len(_TYPES) else None
        if kind is None or raw[1] > 127:
            return None
        new = cls(kind, (raw[0] & 15) + 1, raw[1])
        if kind == KNOB:
            new.step, new.relative = raw[2], raw[3]
        elif kind == NOTE:
            new.strength = raw[2]
        else:
            new.press, new.release = raw[2], None if raw[3] == NO_RELEASE else raw[3]
        return new if new.to_bytes() == bytes(raw) else None

    def to_dict(self) -> Dict[str, Any]:
        d: Dict[str, Any] = {"type": self.kind, "channel": self.channel, "number": self.number}
        if self.name:
            d["name"] = self.name
        if self.kind == KNOB:
            d.update(step=self.step, relative=self.relative)
        elif self.kind == NOTE:
            d["strength"] = self.strength
        else:
            d.update(press=self.press, release=self.release)
        return d

    @classmethod
    def from_dict(cls, d: Any) -> Optional["MidiControl"]:
        """Files can be edited by hand: anything out of range is brought back into it."""
        if not isinstance(d, dict) or d.get("type") not in _TYPES[1:]:
            return None
        release = d.get("release", 0)
        new = cls(d["type"], _limit(d.get("channel"), 1, 16, 1), _limit(d.get("number"), 0, 127, 0),
                  _limit(d.get("step"), 1, STEP_MAX, 1), _limit(d.get("relative"), 1, POSITION, 2),
                  _limit(d.get("strength"), 1, 127, 100), _limit(d.get("press"), 0, 127, 127),
                  None if release is None else _limit(release, 0, 127, 0), clean_name(d.get("name")))
        return new


@dataclass
class KnobWheels:
    """While the ball turns a knob, each wheel can turn another one (firmware PK_CAP5_KNOB_WHEELS).

    pairs[n] = (left wheel's, right wheel's) control for knob n, from 0; None: the wheel does what the layer says."""

    pairs: List[Tuple[Optional[int], Optional[int]]] = field(default_factory=lambda: [(None, None)] * CONTROLS)

    def to_bytes(self) -> bytes:
        """left << 4 | right, both XOR the knob's own number: 0 is nothing."""
        out = bytearray()
        for n, pair in enumerate(self.pairs):
            left, right = (0 if to is None else to ^ n for to in pair)
            out.append(left << 4 | right)
        return bytes(out)

    @classmethod
    def from_bytes(cls, raw: bytes) -> "KnobWheels":
        return cls([tuple(None if part == 0 else part ^ n for part in (raw[n] >> 4, raw[n] & 15))
                    for n in range(CONTROLS)])

    def to_dict(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {}
        for n, pair in enumerate(self.pairs):
            sides = {side: to + 1 for side, to in zip(("left", "right"), pair) if to is not None}
            if sides:
                out[str(n + 1)] = sides
        return out

    @classmethod
    def from_dict(cls, d: Any) -> "KnobWheels":
        """Files can be edited by hand: what can't be is left out."""
        def control(n: int, side: str) -> Optional[int]:
            sides = d.get(str(n + 1)) if isinstance(d, dict) else None
            to = sides.get(side) if isinstance(sides, dict) else None
            return to - 1 if type(to) is int and 1 <= to <= CONTROLS and to != n + 1 else None
        return cls([(control(n, "left"), control(n, "right")) for n in range(CONTROLS)])

    def turns(self, knob: int, controls: Optional["MidiControls"]) -> Tuple[Optional[int], Optional[int]]:
        """What the wheels turn while the ball turns `knob`, as the firmware sees it: only knobs that are there."""
        def there(to: Optional[int]) -> bool:
            c = controls.slots[to] if controls is not None and to is not None else None
            return c is not None and c.kind == KNOB
        if not 0 <= knob < CONTROLS or not there(knob):
            return None, None
        left, right = self.pairs[knob]
        return left if there(left) else None, right if there(right) else None

    def without(self, index: int) -> "KnobWheels":
        """After control `index` was removed or is no knob any more."""
        return KnobWheels([(None, None) if n == index else tuple(None if to == index else to for to in pair)
                           for n, pair in enumerate(self.pairs)])


@dataclass
class MidiControls:
    """The trackball's 16 places; None = empty."""

    slots: List[Optional[MidiControl]] = field(default_factory=lambda: [None] * CONTROLS)
    wheels: KnobWheels = field(default_factory=KnobWheels)

    def to_dict(self) -> Dict[str, Any]:
        out = {str(i + 1): c.to_dict() for i, c in enumerate(self.slots) if c is not None}
        wheels = self.wheels.to_dict()
        return {**out, "wheels": wheels} if wheels else out

    @classmethod
    def from_dict(cls, d: Any) -> "MidiControls":
        new = cls()
        for i in range(CONTROLS):
            new.slots[i] = MidiControl.from_dict(d.get(str(i + 1))) if isinstance(d, dict) else None
        new.wheels = KnobWheels.from_dict(d.get("wheels") if isinstance(d, dict) else None)
        return new

    def packet(self, block: int) -> bytes:
        """Four controls as VAL_MIDI carries them."""
        part = self.slots[block * PER_PACKET:(block + 1) * PER_PACKET]
        return b"".join(c.to_bytes() if c is not None else bytes(SIZE) for c in part)

    def take_packet(self, block: int, raw: bytes) -> None:
        for i in range(PER_PACKET):
            self.slots[block * PER_PACKET + i] = MidiControl.from_bytes(raw[i * SIZE:(i + 1) * SIZE])

    def keep_names(self, before: "MidiControls") -> None:
        """Take the names from `before` for the controls that are still the same ones."""
        for new, old in zip(self.slots, before.slots):
            if new is not None and old is not None and not new.name and new == old:
                new.name = old.name


def is_key(code: int) -> bool:
    return FIRST_KEY <= code <= LAST_KEY


def control_of_key(code: int) -> Optional[Tuple[int, bool]]:
    """(which control from 0, whether "down") of a key, or None."""
    return ((code - FIRST_KEY) // 2, bool((code - FIRST_KEY) & 1)) if is_key(code) else None


def ball_key(index: int, sideways: bool = False) -> int:
    """The key that lets the ball turn control `index` (from 0)."""
    return (BALL_SIDE_FIRST if sideways else BALL_KNOB_FIRST) + index


def control_of_ball_key(code: int) -> Optional[Tuple[int, bool]]:
    """(which control from 0, whether by rolling left and right) of such a key, or None."""
    return ((code - BALL_KNOB_FIRST) % CONTROLS, code >= BALL_SIDE_FIRST) if BALL_KNOB_FIRST <= code < BALL_SCROLL else None


def ball_key_label(code: int, controls: Optional["MidiControls"]) -> str:
    """"Ball ↕: Volume"; with NOTHING for an empty control or one that can't be turned."""
    index, sideways = control_of_ball_key(code) or (0, False)
    c = controls.slots[index] if controls is not None else None
    name = (c.name if c is not None else "") or f"MIDI {index + 1}"
    return f"Ball {BALL_LEFT_RIGHT if sideways else BALL_UP_DOWN}: {name}" + ("" if c is not None and c.kind == KNOB else NOTHING)


def keys_of(index: int, control: Optional[MidiControl]) -> List[int]:
    """The keys that do something for this control."""
    up = FIRST_KEY + 2 * index
    return [] if control is None else [up, up + 1] if control.kind == KNOB else [up]


def key_label(code: int, controls: Optional[MidiControls]) -> str:
    """"Volume ▲", or "MIDI 3 ▲" for a control without a name."""
    index, down = control_of_key(code) or (0, False)
    c = controls.slots[index] if controls is not None else None
    name = (c.name if c is not None else "") or f"MIDI {index + 1}"
    if c is not None and c.kind != KNOB:
        return name
    return f"{name} {DOWN_SIGN if down else UP_SIGN}"


MIDI_NAMES_FILE = "midi_names.json"  # the controls' names, on this computer (MacroNames: serial, else model)
NOTHING = " (does nothing)"


def key_labels(controls: Optional["MidiControls"]) -> Dict[int, str]:
    """What each key of the controls is called, the ball's too; one that has no control, or the second key of a note, does nothing.
    No window imports: the gesture guide uses it too."""
    out = {}
    for code in range(FIRST_KEY, LAST_KEY + 1):
        index = control_of_key(code)[0]
        control = controls.slots[index] if controls is not None else None
        works = code in keys_of(index, control)
        out[code] = key_label(code, controls) + ("" if works else NOTHING)
    out.update({code: ball_key_label(code, controls) for code in range(BALL_KNOB_FIRST, BALL_SCROLL)})
    return out


def with_names(controls: "MidiControls", names: Dict[int, str]) -> "MidiControls":
    """The controls with the names kept on this computer (index from 0 -> name)."""
    for i, c in enumerate(controls.slots):
        if c is not None:
            c.name = clean_name(names.get(i, "")) or c.name
    return controls


ICONS = {KNOB: ("plus", "minus"), NOTE: ("music", "music"), FIXED: ("hand-click", "hand-click")}


def key_icon(code: int, controls: Optional["MidiControls"]) -> str:
    """Kloopy's icon for a MIDI key, by its control's kind; "" for a key that does nothing."""
    where = control_of_key(code)
    if where is None or controls is None:
        return ""
    index, down = where
    c = controls.slots[index]
    if c is None or code not in keys_of(index, c):
        return ""
    return f"kloopy:{ICONS[c.kind][int(down)]}"


def program_set(program: str) -> List[MidiControl]:
    """Knobs to start with, in the encoding this program reads."""
    relative = {"reaper": 1, "ardour": POSITION, "qtractor": 2, "lmms": POSITION}[program]
    knobs = [("Volume", 7), ("Pan", 10), ("Scrub", 20)]
    if program == "qtractor":
        knobs = knobs[1:]  # its "Delta" mode takes every volume step as up
    elif program == "lmms":
        knobs = knobs[:2]
    return [MidiControl(KNOB, 1, number, relative=relative, name=name) for name, number in knobs]


# ---- a knob turned with the ball: the drag action, whose four keys are then MIDI keys ----
BALL_HELD, BALL_TOGGLE = 0x7E4B, 0x7E5F  # PKC_DRAG_ACTION, PKC_MODE_DRAG_ACTION
BALL_HELD_NAME, BALL_TOGGLE_NAME = "MIDI ball (while held)", "MIDI ball on / off"
BALL_UP_DOWN, BALL_LEFT_RIGHT = "↕", "↔"


def knob_of_pair(a: int, b: int, controls: Optional["MidiControls"]) -> Optional[int]:
    """The knob whose two keys these are, in either order; None for anything else."""
    x, y = control_of_key(a), control_of_key(b)
    if x is None or y is None or x[0] != y[0] or x[1] == y[1] or controls is None:
        return None
    c = controls.slots[x[0]]
    return x[0] if c is not None and c.kind == KNOB else None


def ball_knobs(drag_keys: Sequence[int], controls: Optional["MidiControls"]) -> Tuple[Optional[int], Optional[int]]:
    """(the knob rolling up and down turns, the one left and right turns) of the drag action's keys
    (up, down, left, right)."""
    keys = (list(drag_keys) + [0] * 4)[:4]
    return knob_of_pair(keys[0], keys[1], controls), knob_of_pair(keys[2], keys[3], controls)


def ball_turns(drag_keys: Sequence[int], controls: Optional["MidiControls"]) -> str:
    """"Volume ↕, Pan ↔": what rolling the ball turns; "" when it turns no knob."""
    out = []
    for knob, sign in zip(ball_knobs(drag_keys, controls), (BALL_UP_DOWN, BALL_LEFT_RIGHT)):
        if knob is not None:
            out.append(f"{controls.slots[knob].name or f'MIDI {knob + 1}'} {sign}")
    return ", ".join(out)


def ball_labels(drag_keys: Sequence[int], controls: Optional["MidiControls"]) -> Dict[int, str]:
    """What the two keys of the drag action are called while it sends MIDI; {} while it doesn't: "Drag Action"."""
    if controls is None or not any(is_key(code) for code in list(drag_keys)[:4]):
        return {}
    return {BALL_HELD: BALL_HELD_NAME, BALL_TOGGLE: BALL_TOGGLE_NAME}
