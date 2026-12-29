"""Ready-made macros and tap/hold slots per system (KDE / Linux, Windows, macOS).

The presets live in data/presets.json (schema kloopy-presets-v1), with keycodes written
as QMK expressions (LCTL(KC_C), PKC_SNIPER, …); this module turns them into
MacroPresets and TapHoldPresets. Macro items are ("key", keycode incl. modifiers),
("text", str) or ("wait", ms); they become MacroSteps with steps_for_keycode, so
shortcuts are sent as press modifier → tap key → release modifier, exactly like a
recorded macro. A demo set per system fills the macro and tap/hold slots together.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

from . import keyboard_layouts, platform_support
from .platform_support import make_private
from .custom_channel import TapHoldSlot
from .keycodes import parse_keycode
from .macros import MacroSlot, MacroStep, steps_for_keycode, validate_step

PRESETS_FILE = Path(__file__).resolve().parent / "data" / "presets.json"
PRESETS_SCHEMA = "kloopy-presets-v1"
SYSTEMS: Tuple[str, ...] = ("KDE / Linux", "Windows", "macOS")

Item = Tuple[str, Union[int, str]]


@dataclass(frozen=True)
class MacroPreset:
    name: str
    description: str
    items: Tuple[Item, ...]

    def steps(self) -> List[MacroStep]:
        out: List[MacroStep] = []
        for kind, value in self.items:
            if kind == "key":
                out += steps_for_keycode(int(value))
            elif kind == "text":
                out.append(MacroStep("text", str(value)))
            elif kind == "wait":
                out.append(MacroStep("delay", int(value)))
            else:
                raise ValueError(f"unknown preset item {kind!r}")
        return out

    def slot(self) -> MacroSlot:
        return MacroSlot(self.name, self.steps())


@dataclass(frozen=True)
class TapHoldPreset:
    name: str
    description: str
    tap: int = 0
    hold: int = 0
    double_tap: int = 0
    tap_hold: int = 0
    term_ms: int = 0
    use: bool = False  # hold starts at once; the tap is sent only if the hold wasn't used

    def slot(self) -> TapHoldSlot:
        return TapHoldSlot(tap=self.tap, hold=self.hold, double_tap=self.double_tap,
                           tap_hold=self.tap_hold, term_ms=self.term_ms, movement=self.use)


@dataclass(frozen=True)
class DemoSet:
    system: str
    macros: Tuple[MacroPreset, ...]
    taphold: Tuple[TapHoldPreset, ...]


def _keycode(value: Any, where: str) -> int:
    if isinstance(value, int):
        if not 0 <= value <= 0xFFFF:
            raise ValueError(f"{where}: keycode out of range: {value}")
        return value
    try:
        return parse_keycode(str(value))
    except ValueError as exc:
        raise ValueError(f"{where}: {exc}") from None


def _systems(entry: Dict[str, Any], where: str) -> Tuple[str, ...]:
    systems = tuple(dict.fromkeys(entry.get("systems") or SYSTEMS))  # each once, or a small file gets huge
    unknown = [s for s in systems if s not in SYSTEMS]
    if unknown:
        raise ValueError(f"{where}: unknown system(s) {unknown}")
    return systems


def _macro(entry: Dict[str, Any]) -> MacroPreset:
    name = str(entry["name"])
    items: List[Item] = []
    for kind, value in entry["items"]:
        if kind == "key":
            items.append(("key", _keycode(value, f"macro {name!r}")))
        elif kind == "text":
            items.append(("text", str(value)))
        elif kind == "wait":
            items.append(("wait", int(value)))
        else:
            raise ValueError(f"macro {name!r}: unknown item {kind!r}")
    return MacroPreset(name, str(entry.get("description", "")), tuple(items))


def _taphold(entry: Dict[str, Any]) -> TapHoldPreset:
    name = str(entry["name"])
    keys = {k: _keycode(entry[k], f"tap/hold {name!r}") if entry.get(k) else 0
            for k in ("tap", "hold", "double_tap", "tap_hold")}
    term = int(entry.get("term_ms", 0))
    if not 0 <= term <= 2550 or term % 10:
        raise ValueError(f"tap/hold {name!r}: term_ms must be 0–2550 in steps of 10")
    return TapHoldPreset(name, str(entry.get("description", "")), term_ms=term,
                         use=bool(entry.get("use", False)), **keys)


def load_presets(path: Path = PRESETS_FILE):
    """(test macros, macros per system, tap/hold presets per system, demo sets per system)."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema") != PRESETS_SCHEMA:
        raise ValueError(f"{path.name}: expected schema {PRESETS_SCHEMA}")
    tests: List[MacroPreset] = []
    macros: Dict[str, List[MacroPreset]] = {s: [] for s in SYSTEMS}
    for entry in data.get("macros", []):
        preset = _macro(entry)
        if entry.get("group") == "test":
            tests.append(preset)
            continue
        for s in _systems(entry, f"macro {preset.name!r}"):
            macros[s].append(preset)
    taphold: Dict[str, List[TapHoldPreset]] = {s: [] for s in SYSTEMS}
    for entry in data.get("taphold", []):
        preset = _taphold(entry)
        for s in _systems(entry, f"tap/hold {preset.name!r}"):
            taphold[s].append(preset)
    demos: Dict[str, DemoSet] = {}
    for system, demo in data.get("demo", {}).items():
        if system not in SYSTEMS:
            raise ValueError(f"demo: unknown system {system!r}")
        by_macro = {p.name: p for p in macros[system]}
        by_th = {p.name: p for p in taphold[system]}
        demo_macros, demo_th = (list(dict.fromkeys(demo.get(k, []))) for k in ("macros", "taphold"))
        missing = [n for n in demo_macros if n not in by_macro]
        missing += [n for n in demo_th if n not in by_th]
        if missing:
            raise ValueError(f"demo {system!r}: no such preset(s) {missing}")
        demos[system] = DemoSet(system, tuple(by_macro[n] for n in demo_macros),
                                tuple(by_th[n] for n in demo_th))
    return (tuple(tests), {s: tuple(v) for s, v in macros.items()},
            {s: tuple(v) for s, v in taphold.items()}, demos)


TEST_PRESETS: Tuple[MacroPreset, ...]
# Sequences that one shortcut can't do; per system, because the shortcuts differ.
SYSTEM_PRESETS: Dict[str, Tuple[MacroPreset, ...]]
TAPHOLD_PRESETS: Dict[str, Tuple[TapHoldPreset, ...]]
DEMO_SETS: Dict[str, DemoSet]
TEST_PRESETS, SYSTEM_PRESETS, TAPHOLD_PRESETS, DEMO_SETS = load_presets()


def system_for_this_computer() -> str:
    if platform_support.IS_WINDOWS:
        return "Windows"
    if platform_support.IS_MACOS:
        return "macOS"
    return "KDE / Linux"


# How each system starts a program by name: what to call that, the shortcut, and how long it takes to open
LAUNCHERS = {
    "KDE / Linux": ("Alt+F2", "LALT(KC_F2)", 400),
    "Windows": ("Win+R", "LGUI(KC_R)", 500),
    "macOS": ("Cmd+Space", "LGUI(KC_SPC)", 500),
}


def launch_steps(program: str, system: Optional[str] = None, layout: str = keyboard_layouts.US) -> List[MacroStep]:
    """Open the system's launcher, type the program's name, wait for its results, press Enter. MacroError if a
    keyboard with this layout can't type the name."""
    _label, keys, wait = LAUNCHERS[system or system_for_this_computer()]
    steps = steps_for_keycode(parse_keycode(keys)) + [
        MacroStep("delay", wait), MacroStep("text", program.strip()), MacroStep("delay", 300),
        MacroStep("tap", 0x28)]
    for step in keyboard_layouts.to_stored(steps, layout):
        validate_step(step)
    return steps


def all_presets() -> Sequence[MacroPreset]:
    return TEST_PRESETS + tuple(p for ps in SYSTEM_PRESETS.values() for p in ps)


def taphold_presets(system: Optional[str] = None) -> Tuple[TapHoldPreset, ...]:
    return TAPHOLD_PRESETS[system or system_for_this_computer()]


def demo_set(system: Optional[str] = None) -> Optional[DemoSet]:
    return DEMO_SETS.get(system or system_for_this_computer())


# ---- presets the user added (e.g. from GitHub), kept apart from the built-in ones ----

@dataclass(frozen=True)
class UserPresetFile:
    path: Path
    title: str
    tests: Tuple[MacroPreset, ...]
    macros: Dict[str, Tuple[MacroPreset, ...]]
    taphold: Dict[str, Tuple[TapHoldPreset, ...]]
    demos: Dict[str, DemoSet]


def user_presets_dir(base: Optional[Path] = None) -> Path:
    from .profiles import default_config_dir

    return (base or default_config_dir()) / "presets"


def _title_of(path: Path) -> str:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data.get("title"), str) and data["title"].strip():
            return data["title"].strip()
    except (OSError, ValueError, AttributeError):
        pass
    return path.stem


def user_preset_files(base: Optional[Path] = None) -> List[UserPresetFile]:
    """The preset files in the settings folder that load; broken ones are skipped."""
    out: List[UserPresetFile] = []
    folder = user_presets_dir(base)
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        try:
            tests, macros, taphold, demos = load_presets(path)
        except (OSError, ValueError, KeyError, TypeError):
            continue
        out.append(UserPresetFile(path, _title_of(path), tests, macros, taphold, demos))
    return out


def add_user_presets(data: bytes, filename: str, base: Optional[Path] = None) -> Path:
    """Check a kloopy-presets-v1 file and store it in the settings folder (replacing one
    of the same name). Raises ValueError if it doesn't load."""
    import re
    import tempfile

    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", Path(filename).stem).strip(".-") or "presets"
    with tempfile.TemporaryDirectory() as tmp:
        probe = Path(tmp) / "probe.json"
        probe.write_bytes(data)
        try:
            load_presets(probe)
        except (KeyError, TypeError) as exc:
            raise ValueError(f"not a valid presets file ({exc})") from None
    folder = user_presets_dir(base)
    make_private(folder)
    target = folder / f"{stem}.json"
    target.write_bytes(data)
    return target


def remove_user_presets(path: Path, base: Optional[Path] = None) -> None:
    folder = user_presets_dir(base).resolve()
    if path.resolve().parent != folder:
        raise ValueError("not a user preset file")
    path.unlink(missing_ok=True)
