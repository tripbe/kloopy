"""QMK dynamic (VIA) macros: steps <-> the bytes stored on the trackball.

QMK keeps all macros in one buffer, each ended by a 0x00 byte. Inside a macro
plain ASCII characters are typed as text (assuming a US keyboard layout on the
PC) and 0x01 starts a command:

    01 01 kc        tap kc
    01 02 kc        press kc
    01 03 kc        release kc
    01 04 <digits>| wait <digits> ms

kc is a single byte, so only basic keycodes (keys, media, mouse buttons) fit.
A shortcut such as Ctrl+C is stored as press Ctrl, tap C, release Ctrl.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence

from .platform_support import make_private
from .keycodes import BASIC_KEYCODES, QK_LALT, QK_LCTL, QK_LGUI, QK_LSFT, builtin_description, clean_action_names

SS_PREFIX = 0x01
SS_TAP = 0x01
SS_DOWN = 0x02
SS_UP = 0x03
SS_DELAY = 0x04

QK_RMODS = 0x1000
MAX_DELAY_MS = 60000

KINDS = ("tap", "down", "up", "delay", "text")
KIND_LABELS = {
    "tap": "Tap",
    "down": "Press",
    "up": "Release",
    "delay": "Wait",
    "text": "Type text",
}

# printable US-ASCII plus newline/tab, which QMK types as Enter/Tab
_TEXT_OK = set(range(0x20, 0x7F)) | {0x0A, 0x09}


class MacroError(ValueError):
    pass


@dataclass
class MacroStep:
    kind: str  # one of KINDS
    value: object  # keycode (int) for tap/down/up, ms (int) for delay, str for text

    def describe(self) -> str:
        if self.kind == "delay":
            return f"Wait {self.value} ms"
        if self.kind == "text":
            return f"Type “{self.value}”"
        return f"{KIND_LABELS[self.kind]} {builtin_description(int(self.value))}"

    def to_dict(self) -> Dict:
        return {"kind": self.kind, "value": self.value}

    @classmethod
    def from_dict(cls, data: Dict) -> "MacroStep":
        kind = data.get("kind")
        if kind not in KINDS:
            raise MacroError(f"Unknown macro step kind: {kind!r}")
        value = data.get("value")
        if kind == "text":
            value = str(value)
        else:
            value = int(value)
        step = cls(kind, value)
        validate_step(step)
        return step


@dataclass
class MacroSlot:
    """One macro slot: a name (kept by the app; the trackball stores no names) and its steps.

    layout: the keyboard layout its text was made for (keyboard_layouts.py), also kept by the app. The
    steps are always what the trackball holds, so a Kloopy that doesn't know layouts plays them right."""

    name: str = ""
    steps: List[MacroStep] = field(default_factory=list)
    layout: str = "us"

    def to_dict(self) -> Dict:
        out = {"name": self.name, "steps": [st.to_dict() for st in self.steps]}
        if self.steps and self.layout != "us":
            out["layout"] = self.layout
        return out

    @classmethod
    def from_dict(cls, data: Dict) -> "MacroSlot":
        steps = data.get("steps") or []
        if not isinstance(steps, list):
            raise MacroError("Macro 'steps' must be a list")
        from .keyboard_layouts import known  # late import: it uses this module

        return cls(str(data.get("name", "")), [MacroStep.from_dict(st) for st in steps], known(data.get("layout")))


def validate_step(step: MacroStep) -> None:
    if step.kind in ("tap", "down", "up"):
        kc = int(step.value)
        if not 1 <= kc <= 0xFF or kc == 0x01:
            raise MacroError(
                f"{builtin_description(kc)} can't be used in a macro: macros take keys, "
                "media keys and mouse buttons only"
            )
    elif step.kind == "delay":
        ms = int(step.value)
        if not 0 <= ms <= MAX_DELAY_MS:
            raise MacroError(f"Delay must be 0–{MAX_DELAY_MS} ms")
    elif step.kind == "text":
        bad = sorted({c for c in str(step.value) if ord(c) not in _TEXT_OK})
        if bad:
            raise MacroError(
                "Text can only contain US-keyboard characters (A–Z, digits, punctuation); "
                f"not allowed: {' '.join(repr(c) for c in bad)}"
            )
    else:
        raise MacroError(f"Unknown macro step kind: {step.kind!r}")


def steps_for_keycode(code: int) -> List[MacroStep]:
    """Steps that send a (possibly modified) keycode, e.g. Ctrl+C -> press/tap/release."""
    code &= 0xFFFF
    if code <= 0xFF:
        step = MacroStep("tap", code)
        validate_step(step)
        return [step]
    if 0x0100 <= code <= 0x1FFF:
        right = bool(code & QK_RMODS)
        mods = []
        for bit, left_kc in ((QK_LCTL, 0xE0), (QK_LSFT, 0xE1), (QK_LALT, 0xE2), (QK_LGUI, 0xE3)):
            if code & bit:
                mods.append(left_kc + (4 if right else 0))
        basic = code & 0xFF
        return (
            [MacroStep("down", m) for m in mods]
            + [MacroStep("tap", basic)]
            + [MacroStep("up", m) for m in reversed(mods)]
        )
    raise MacroError(
        f"{builtin_description(code)} can't be used in a macro: macros take keys, "
        "shortcuts, media keys and mouse buttons only"
    )


def macro_key_problem(code: int, single: bool = False) -> Optional[str]:
    """Why a macro can't hold this keycode, or None. single: a shortcut won't do."""
    try:
        steps = steps_for_keycode(code)
        for step in steps:
            validate_step(step)
    except MacroError as exc:
        return str(exc)
    if single and len(steps) > 1:
        return "This step holds one key only, not a shortcut."
    return None


def encode_macro(steps: Sequence[MacroStep]) -> bytes:
    """One macro's bytes, without the terminating 0x00."""
    out = bytearray()
    for step in steps:
        validate_step(step)
        if step.kind == "text":
            out += str(step.value).encode("ascii")
        elif step.kind == "delay":
            out += bytes([SS_PREFIX, SS_DELAY]) + str(int(step.value)).encode("ascii") + b"|"
        else:
            op = {"tap": SS_TAP, "down": SS_DOWN, "up": SS_UP}[step.kind]
            out += bytes([SS_PREFIX, op, int(step.value)])
    return bytes(out)


def decode_macro(data: bytes) -> List[MacroStep]:
    """Steps from one macro's bytes (no 0x00 inside)."""
    steps: List[MacroStep] = []
    text = ""
    i = 0

    def flush_text() -> None:
        nonlocal text
        if text:
            steps.append(MacroStep("text", text))
            text = ""

    while i < len(data):
        b = data[i]
        if b != SS_PREFIX:
            text += chr(b) if b in _TEXT_OK else ""
            i += 1
            continue
        flush_text()
        op = data[i + 1] if i + 1 < len(data) else 0
        if op in (SS_TAP, SS_DOWN, SS_UP) and i + 2 < len(data):
            kind = {SS_TAP: "tap", SS_DOWN: "down", SS_UP: "up"}[op]
            steps.append(MacroStep(kind, data[i + 2]))
            i += 3
        elif op == SS_DELAY:
            j = i + 2
            digits = ""
            while j < len(data) and 0x30 <= data[j] <= 0x39:
                digits += chr(data[j])
                j += 1
            if j < len(data) and data[j] == ord("|"):
                j += 1
            steps.append(MacroStep("delay", min(MAX_DELAY_MS, int(digits[-9:] or "0"))))
            i = j
        else:
            i += 2  # unknown command: skip it like the firmware would
    flush_text()
    return steps


def encode_buffer(macros: Sequence[Sequence[MacroStep]], buffer_size: int) -> bytes:
    """All macros joined, each ended by 0x00. Raises MacroError if they don't fit."""
    out = bytearray()
    for steps in macros:
        out += encode_macro(steps) + b"\x00"
        if len(out) > 1 << 20:
            break  # far too much: no need to know how much
    if len(out) > buffer_size:
        raise MacroError(
            f"Macros need {len(out)} bytes but the trackball has room for {buffer_size}"
        )
    return bytes(out)


def decode_buffer(data: bytes, count: int) -> List[List[MacroStep]]:
    """The first `count` macros in a buffer read from the trackball."""
    parts = bytes(data).split(b"\x00")
    macros = [decode_macro(p) for p in parts[:count]]
    while len(macros) < count:
        macros.append([])
    return macros


def to_via_expression(steps: Sequence[MacroStep]) -> str:
    """A macro as usevia.app writes it: text, {KC_A} tap, {+KC_A} press, {-KC_A} release, {100} wait."""
    from .via_names import format_via

    out = ""
    for st in steps:
        if st.kind == "text":
            for c in str(st.value):
                # a backslash would escape a { after it, so it is sent as a key
                out += {"{": "\\{", "\\": "{KC_BSLS}", "\n": "{KC_ENT}", "\t": "{KC_TAB}"}.get(c, c)
        elif st.kind == "delay":
            ms = int(st.value)
            while ms > 9999:  # its longest wait
                out, ms = out + "{9999}", ms - 9999
            out += f"{{{ms}}}"
        else:
            out += "{%s%s}" % ({"tap": "", "down": "+", "up": "-"}[st.kind], format_via(int(st.value)))
    return out


def from_via_expression(text: str) -> List[MacroStep]:
    """The steps of a macro in a usevia.app layout file. MacroError if a part can't be read."""
    from .via_names import parse_via

    steps: List[MacroStep] = []

    def key(kind: str, name: str) -> MacroStep:
        try:
            step = MacroStep(kind, parse_via(name))
        except ValueError as e:
            raise MacroError(str(e)) from None
        validate_step(step)
        return step

    # what follows the last } holds no key. Split off first, so that every { finds its } and a file full
    # of open braces takes no longer than its length
    end = text.rfind("}") + 1
    for part in (*re.split(r"(?<!\\)(\{.*?\})", text[:end], flags=re.S), text[end:]):
        if not part:
            continue
        if not (part.startswith("{") and part.endswith("}")):
            step = MacroStep("text", part.replace("\\{", "{"))
            validate_step(step)
            steps.append(step)
            continue
        body = re.sub(r"\s+", "", part[1:-1])
        if body.isdigit():
            step = MacroStep("delay", int(body))
            validate_step(step)
            steps.append(step)
        elif body[:1] in ("+", "-"):
            steps.append(key("down" if body[0] == "+" else "up", body[1:]))
        else:
            names = [n for n in body.split(",") if n]
            if not names:
                raise MacroError("Empty {} in a macro")
            if len(names) == 1:
                steps.append(key("tap", names[0]))
            else:  # {KC_LCTL,KC_C}: press all, release all in reverse; the last one is a tap
                steps += [key("down", n) for n in names[:-1]] + [key("tap", names[-1])]
                steps += [key("up", n) for n in reversed(names[:-1])]
    return steps


def macro_size(steps: Sequence[MacroStep]) -> int:
    return len(encode_macro(steps)) + 1


def simplify_presses(steps: Iterable[MacroStep]) -> List[MacroStep]:
    """Turn a press immediately followed by its release into a single tap."""
    out: List[MacroStep] = []
    for step in steps:
        if (
            step.kind == "up"
            and out
            and out[-1].kind == "down"
            and int(out[-1].value) == int(step.value)
            and not (0xE0 <= int(step.value) <= 0xE7)
        ):
            out[-1] = MacroStep("tap", step.value)
        else:
            out.append(step)
    return out


def _mod_names(held: Sequence[int]) -> str:
    return "+".join(BASIC_KEYCODES[m][1].replace("Left ", "").replace("Right ", "R") for m in held)


def summarize(steps: Sequence[MacroStep], limit: Optional[int] = 60) -> str:
    """One-line description, e.g. 'Ctrl+C, wait 100 ms, “hello”'. limit=None never
    shortens it (previews of untrusted files must show every step).

    Held modifiers are shown on every step they affect, typed text included
    ("Meta+Type “r”"), and modifiers still held at the end are named, so nothing a
    macro does is hidden."""
    parts: List[str] = []
    held: List[int] = []
    unused = 0  # modifier presses since the last other step: let go now, they were pressed alone (Meta: the Start menu)
    for step in steps:
        if step.kind == "down" and 0xE0 <= int(step.value) <= 0xE7:
            held.append(int(step.value))
            unused = len(held)
            continue
        if step.kind == "up" and int(step.value) in held:
            if unused == len(held):
                parts.append(MacroStep("tap", held[-1]).describe() if len(held) == 1 else f"Tap {_mod_names(held)}")
            unused = 0
            held.remove(int(step.value))
            continue
        unused = 0
        if step.kind == "tap" and held:
            parts.append(f"{_mod_names(held)}+{builtin_description(int(step.value))}")
            continue
        if step.kind in ("text", "down") and held:
            parts.append(f"{_mod_names(held)}+{step.describe()}")
            continue
        parts.append(step.describe())
    if held:
        parts.append(f"(leaves {_mod_names(held)} held)")
    text = ", ".join(parts) or "(empty)"
    return text if limit is None or len(text) <= limit else text[: limit - 1] + "…"


def risky_steps(steps: Sequence[MacroStep]) -> bool:
    """True if a macro types text, also key by key, or presses a shortcut like Meta/Win/Cmd…: what a
    macro needs to open a run dialog or terminal and type a command."""
    held: List[int] = []
    typed = 0
    for step in steps:
        v = int(step.value) if step.kind in ("tap", "down", "up") else 0
        if step.kind == "text":
            return True
        if step.kind == "down" and 0xE0 <= v <= 0xE7:
            held.append(v)
        elif step.kind == "up" and v in held:
            held.remove(v)
        if step.kind in ("tap", "down"):
            ctrl = any(m in (0xE0, 0xE4) for m in held)  # left or right
            alt = any(m in (0xE2, 0xE6) for m in held)
            gui = any(m in (0xE3, 0xE7) for m in held) or bool(v & 0x0800) or v in (0xE3, 0xE7)
            ctrl_alt = (v & 0x0500) == 0x0500 or (ctrl and alt)
            alt_f2 = (alt and v == 0x3B) or (bool(v & 0x0400) and (v & 0xFF) == 0x3B)
            # Ctrl+Esc opens the Windows Start menu, Alt+Space KRunner
            menu = ((ctrl or bool(v & 0x0100)) and (v & 0xFF) == 0x29) or (
                (alt or bool(v & 0x0400)) and (v & 0xFF) == 0x2C)
            if gui or ctrl_alt or alt_f2 or menu:  # Meta…, Ctrl+Alt…, Alt+F2
                return True
            if not (ctrl or alt or v & 0x0500):
                key = v & 0xFF
                if key in (0x28, 0x58) and typed:  # Enter after something typed
                    return True
                typed += 0x04 <= key <= 0x27 or 0x2C <= key <= 0x38
                if typed >= 3:
                    return True
    return False


MACRO_LAYOUTS_FILE = "macro_layouts.json"  # slot → keyboard layout, kept like the macro names


def slot_layouts(slots: Sequence[MacroSlot]) -> Dict[int, str]:
    return {i: s.layout for i, s in enumerate(slots) if s.steps and s.layout != "us"}


def read_slots(device, count: int, names: Optional[Dict[int, str]] = None,
               layouts: Optional[Dict[int, str]] = None) -> List[MacroSlot]:
    """Macros currently on the trackball, with the names and keyboard layouts the app keeps."""
    from .keyboard_layouts import known

    names, layouts = names or {}, layouts or {}
    macros = decode_buffer(device.read_macros_raw(count), count) if count else []
    return [MacroSlot(names.get(i, ""), steps, known(layouts.get(i))) for i, steps in enumerate(macros)]


def write_slots(device, slots: Sequence[MacroSlot], buffer_size: int) -> int:
    """Write every slot's steps to the trackball; returns the bytes used."""
    data = encode_buffer([s.steps for s in slots], buffer_size)
    device.write_macro_buffer(data)
    return len(data)


def write_file(path: Path, text: str) -> None:
    """Replace a file in one step: a full disk or a crash leaves the old one, never half of the new one."""
    path = Path(os.path.realpath(path))  # through a link, not in its place
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        tmp.unlink(missing_ok=True)
        raise


class MacroNames:
    """Macro names per device model, kept in macro_names.json (the trackball stores none).
    With filename="layer_names.json" it keeps the layer names the same way, and with
    ACTION_NAMES_FILE the names of actions, under the one key ACTION_NAMES_KEY.

    With `serial` (its USB serial number, which stays on this computer) a trackball has names of its
    own. Until something is stored for it, it shows those of its model, so no names are lost."""

    def __init__(self, base_dir: Optional[Path] = None, filename: str = "macro_names.json") -> None:
        if base_dir is None:
            from .profiles import default_config_dir  # late import: profiles imports this module

            base_dir = default_config_dir()
        base = base_dir
        self.path = base / filename

    def _load(self) -> Dict[str, Dict[str, str]]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def get(self, model_id: str, serial: Optional[str] = "") -> Dict[int, str]:
        data = self._load()
        return self._names(data[serial] if serial and serial in data else data.get(model_id, {}))

    def get_per_layer(self, model_id: str, serial: Optional[str] = "") -> Dict[int, Dict[int, str]]:
        """The entries "<model>:<layer>" (or "<serial number>:<layer>"): layer → names."""
        def of(owner: str) -> Dict[int, Dict[int, str]]:
            out = {}
            for key, raw in data.items():
                name, _, layer = key.rpartition(":")
                if name == owner and layer.isdecimal():
                    out[int(layer)] = self._names(raw)
            return out

        data = self._load()
        return (of(serial) if serial else {}) or of(model_id)

    @staticmethod
    def _names(raw) -> Dict[int, str]:
        out: Dict[int, str] = {}
        if isinstance(raw, dict):
            for k, v in raw.items():
                if str(k).isdigit() and isinstance(v, str):
                    out[int(k)] = v
        return out

    def set(self, model_id: str, names: Dict[int, str], serial: Optional[str] = "") -> None:
        data = self._load()
        try:
            if not data and self.path.exists() and self.path.read_text(encoding="utf-8").strip() not in ("", "{}"):
                os.replace(self.path, self.path.with_suffix(".unreadable"))  # it may hold every trackball's names
        except UnicodeDecodeError:
            os.replace(self.path, self.path.with_suffix(".unreadable"))
        except OSError:
            return  # can't be read now: don't replace it
        data[serial or model_id] = {str(k): v for k, v in sorted(names.items()) if v}
        try:
            make_private(self.path.parent)
            write_file(self.path, json.dumps(data, indent=2) + "\n")
        except OSError:
            pass


# The user's names for actions (keycode → name): one list for all trackballs, because a shortcut
# does the same on this computer whichever trackball sends it.
ACTION_NAMES_FILE = "action_names.json"
ACTION_NAMES_KEY = "all"


def load_action_names(base_dir: Optional[Path] = None) -> Dict[int, str]:
    """The saved action names for keycodes.set_action_names(); {} if there are none or the
    file can't be read. The gesture guide uses it too: keep it free of window imports."""
    try:
        return clean_action_names(MacroNames(base_dir, ACTION_NAMES_FILE).get(ACTION_NAMES_KEY))
    except (OSError, ValueError):
        return {}


def load_layer_action_names(model_id: str, base_dir: Optional[Path] = None,
                            serial: Optional[str] = "") -> Dict[int, Dict[int, str]]:
    """The names that count on one layer only: layer → keycode → name, for one trackball or its model
    (in the same file, under "aplus:4"). {} on any read error, like load_action_names()."""
    try:
        stored = MacroNames(base_dir, ACTION_NAMES_FILE).get_per_layer(model_id, serial)
        cleaned = {layer: clean_action_names(names) for layer, names in stored.items()}
    except (OSError, ValueError):
        return {}
    return {layer: names for layer, names in cleaned.items() if names}


def save_layer_action_names(model_id: str, layer: int, names: Dict[int, str],
                            base_dir: Optional[Path] = None, serial: Optional[str] = "") -> None:
    store = MacroNames(base_dir, ACTION_NAMES_FILE)
    if serial:  # its first own names: the model's other layers come along
        for other, theirs in store.get_per_layer(model_id, serial).items():
            store.set("", theirs, f"{serial}:{other}")
    store.set("", clean_action_names(names), f"{serial or model_id}:{layer}")


def shown_steps(slot: "MacroSlot") -> List[MacroStep]:
    """Its steps with the text as it will appear, for descriptions."""
    from .keyboard_layouts import typed_slot

    return typed_slot(slot).steps


def describe_macro(slot: "MacroSlot", limit: Optional[int] = 60) -> str:
    """summarize() with its text as it will appear, and its keys as on the keyboard it was made for."""
    from .keyboard_layouts import signs_of, typed_slot

    shown = typed_slot(slot)
    with signs_of(shown.layout):
        return summarize(shown.steps, limit)


def macro_title(index: int, slot: "MacroSlot", limit: int = 28) -> str:
    """What to call a macro on buttons and in lists: its name, else the start of what it does
    ("“git status⏎…”"), else "Macro N" for an empty slot."""
    name = (slot.name or "").strip()
    if name:
        return name
    if slot.steps:
        text = describe_macro(slot, limit)
        if text.startswith("Type “"):
            text = text[len("Type "):]  # “git status⏎” says enough on a small button
        if text:
            return text
    return f"Macro {index}"

