"""Read-only preview of a JSON file before it is added or applied.

GUI-free: works out what a file is (kloopy-presets-v1, a Kloopy profile, the older
ploopy-aplus-profile-v1, or a VIA .layout.json), parses it with the app's own loaders
(macro_presets.load_presets, profiles.load_layout_json) and describes it as HTML, with
warnings about what wouldn't work on the connected trackball.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import html
import json
from pathlib import Path
import sys
import tempfile
from typing import List, Optional

from .glyphs import CCW, CW
from . import macro_presets as mp
from .devices import DeviceModel
from .keycodes import describe_keycode, format_keycode
from .keyboard_layouts import LAYOUTS, US, detect, typed_slot
from .macros import MacroError, MacroStep, describe_macro, encode_buffer, risky_steps, summarize
from .profiles import Profile, load_layout_json

KIND_PRESETS = "presets"
KIND_PROFILE = "profile"

KLOOPY_KEYCODES = range(0x7E40, 0x7E63)  # custom firmware functions, incl. tap/hold slots and ball keys
TAPHOLD_KEYCODES = range(0x7E4F, 0x7E57)
US_SAFE_TEXT = set("abcdefghijklmnopqrstuvwxABCDEFGHIJKLMNOPQRSTUVWX0123456789 \n\t")


@dataclass
class PreviewContext:
    """What the file is checked against: the selected trackball and this computer."""

    model: Optional[DeviceModel] = None
    custom_fw: bool = False
    taphold: bool = False  # firmware reports CAP_TAPHOLD
    macro_buffer: int = 0  # bytes for macros on the trackball (0 = unknown)
    system: str = ""
    us_layout: Optional[bool] = None  # None = unknown

    def __post_init__(self) -> None:
        self.system = self.system or mp.system_for_this_computer()


@dataclass
class Preview:
    kind: str
    title: str
    html: str
    warnings: List[str] = field(default_factory=list)
    profile: Optional[Profile] = None
    presets: Optional[mp.UserPresetFile] = None


def detect_us_layout() -> Optional[bool]:
    """True if the active keyboard layout is US English, False if not, None if unknown."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes

        hkl = ctypes.windll.user32.GetKeyboardLayout(0)
        # the low word is the input language: "English (US)" can go with a German keyboard
        return (hkl >> 16) & 0xFFFF == 0x0409
    except (AttributeError, OSError):
        return None


def _e(text) -> str:
    return html.escape(str(text))


def _layout_sensitive(steps: List[MacroStep]) -> bool:
    return any(s.kind == "text" and set(str(s.value)) - US_SAFE_TEXT for s in steps)


def _macro_bytes(steps_list) -> int:
    try:
        return len(encode_buffer(list(steps_list), 1 << 20))
    except MacroError:
        return -1


def detect_kind(data: bytes) -> str:
    try:
        obj = json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ValueError(f"not a JSON file ({exc})") from None
    except RecursionError:
        raise ValueError("not a file Kloopy can read: it is nested too deeply") from None
    if not isinstance(obj, dict):
        raise ValueError("the file's top level is not a JSON object")
    if obj.get("schema") == mp.PRESETS_SCHEMA:
        return KIND_PRESETS
    if "layers" in obj:
        return KIND_PROFILE
    if "matrix" in obj and "layouts" in obj:
        raise ValueError("this is a VIA definition: it describes a keyboard to VIA, but holds no button map. "
                         "In VIA, use Save + Load to save your layout, then open that file.")
    raise ValueError("not a Kloopy presets file, a Kloopy profile or a VIA layout")


RISKY_WARNING = (
    "Macros in this file type text or press system shortcuts (like Meta/Win/Cmd, Ctrl+Alt or Alt+F2): "
    "{names}. The trackball types them like a keyboard, so a macro can open a run dialog or "
    "terminal and run commands. Read every step above and only apply files you trust.")


def _custom_config_html(cfg) -> str:
    """Every action stored in a profile's custom firmware settings, so none is hidden."""
    from .custom_channel import GESTURE_DIRECTIONS
    from .panel_taphold import taphold_summary

    rows: List[str] = []
    g = cfg.gestures
    if any(g.keycodes):
        rows.append(f"<li>Gestures{'' if g.enabled else ' (switched off)'}: " + ", ".join(
            f"{_e(full)} {_e(describe_keycode(g.keycodes[idx]))}"
            for idx, _short, full in GESTURE_DIRECTIONS
            if idx < len(g.keycodes) and g.keycodes[idx]) + "</li>")
    keys = [k for k in cfg.extras.drag_action_keys if k]
    if keys:
        rows.append("<li>Drag action keys: " + ", ".join(_e(describe_keycode(k)) for k in keys) + "</li>")
    more = getattr(cfg, "more", None)
    if more is not None and any(more.dragact2_keys):
        rows.append("<li>Second set of drag action keys: "
                    + ", ".join(_e(describe_keycode(k)) for k in more.dragact2_keys if k) + "</li>")
    if cfg.long is not None:
        for i, row in enumerate(cfg.long.keys):
            if any(row):
                rows.append(f"<li>Long flicks on layer {i}{'' if cfg.long.on else ' (switched off)'}: " + ", ".join(
                    f"{_e(full)} {_e(describe_keycode(row[idx]))}"
                    for idx, _short, full in GESTURE_DIRECTIONS if idx < len(row) and row[idx]) + "</li>")
    if cfg.extras.taskswitch_key:
        rows.append(f"<li>Task switch key: {_e(describe_keycode(cfg.extras.taskswitch_key))}"
                    f" (modifiers 0x{cfg.extras.taskswitch_mods:02X})</li>")
    for i, layer in enumerate(cfg.wheels.layers):
        for side in ("left", "right"):
            cw, ccw = getattr(layer, f"{side}_cw"), getattr(layer, f"{side}_ccw")
            if cw or ccw:
                rows.append(f"<li>Layer {i} {side} wheel keys: {_e(describe_keycode(cw))} / "
                            f"{_e(describe_keycode(ccw))}</li>")
    for i, slot in enumerate(cfg.taphold):
        if not slot.empty:
            rows.append(f"<li>Tap/hold slot {i + 1}: {_e(taphold_summary(slot))}</li>")
    return "<ul>" + "".join(rows) + "</ul>" if rows else ""


def _taphold_line(p: mp.TapHoldPreset) -> str:
    parts = [describe_keycode(p.tap) if p.tap else "—"]
    if p.hold:
        parts.append(("hold (at once) " if p.use else "hold ") + describe_keycode(p.hold))
    if p.double_tap:
        parts.append("2× " + describe_keycode(p.double_tap))
    if p.tap_hold:
        parts.append("tap+hold " + describe_keycode(p.tap_hold))
    if p.term_ms:
        parts.append(f"{p.term_ms} ms")
    return " · ".join(parts)


def _preview_presets(data: bytes, name: str, ctx: PreviewContext) -> Preview:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "presets.json"
        path.write_bytes(data)
        try:
            tests, macros, taphold, demos = mp.load_presets(path)
        except (KeyError, TypeError) as exc:
            raise ValueError(f"incomplete presets file (missing {exc})") from None
        title = mp._title_of(path) if mp._title_of(path) != "presets" else Path(name).stem
    pf = mp.UserPresetFile(Path(name), title, tests, macros, taphold, demos)
    sys_macros = list(tests) + list(macros.get(ctx.system, ()))
    sys_th = list(taphold.get(ctx.system, ()))
    warnings: List[str] = []
    out = [f"<h3>{_e(title)}</h3>",
           f"<p>Presets file · for <b>{_e(ctx.system)}</b> (this computer): "
           f"{len(sys_macros)} macros, {len(sys_th)} tap/hold slots"
           + (f", demo set" if ctx.system in demos else "") + "</p>"]
    others = {s: (len(macros[s]), len(taphold[s])) for s in mp.SYSTEMS if s != ctx.system}
    if any(sum(v) for v in others.values()):
        out.append("<p style='color:gray'>Other systems: " + ", ".join(
            f"{_e(s)} {m} macros / {t} slots" for s, (m, t) in others.items()) + "</p>")

    if sys_macros:
        out.append("<h4>Macros</h4><table cellspacing=4>")
        sensitive = []
        risky = []
        for p in sys_macros:
            steps = p.steps()
            size = _macro_bytes([steps])
            if _layout_sensitive(steps):
                sensitive.append(p.name)
            if risky_steps(steps):
                risky.append(p.name)
            out.append(f"<tr><td><b>{_e(p.name)}</b><br><small>{_e(p.description)}</small></td>"
                       f"<td>{_e(summarize(steps, None))}</td><td align=right>{size} B</td></tr>")
        out.append("</table>")
        if risky:
            warnings.insert(0, RISKY_WARNING.format(names=", ".join(risky)))
        if sensitive and ctx.us_layout is not True:
            warnings.append(
                "Text is typed as on a US keyboard layout; on other layouts (e.g. German QWERTZ) these "
                "type some characters wrong: " + ", ".join(sensitive))
    if sys_th:
        out.append("<h4>Tap/hold slots</h4><table cellspacing=4>")
        for p in sys_th:
            out.append(f"<tr><td><b>{_e(p.name)}</b><br><small>{_e(p.description)}</small></td>"
                       f"<td>{_e(_taphold_line(p))}</td></tr>")
        out.append("</table>")
        if not ctx.taphold:
            warnings.append("Tap/hold slots need Kloopy's custom firmware with tap/hold support "
                            "(the connected trackball doesn't report it).")
    demo = demos.get(ctx.system)
    if demo is not None:
        size = _macro_bytes([p.steps() for p in demo.macros])
        out.append(f"<h4>Demo set</h4><p>{len(demo.macros)} macros ({size} bytes) and "
                   f"{len(demo.taphold)} tap/hold slots.</p>")
        if ctx.macro_buffer and size > ctx.macro_buffer:
            warnings.append(f"The demo macros need {size} bytes; the trackball has room for {ctx.macro_buffer}.")
    if not sys_macros and not sys_th:
        warnings.append(f"Nothing in this file is for {ctx.system}.")
    return Preview(KIND_PRESETS, title, "\n".join(out), warnings, presets=pf)


def _preview_profile(data: bytes, name: str, ctx: PreviewContext) -> Preview:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / (Path(name).name or "layout.json")
        path.write_bytes(data)
        profile = load_layout_json(path, expected_model=ctx.model)
    model = profile.model
    warnings: List[str] = list(getattr(profile, "import_notes", ()))  # what the file left out
    is_layer_file = profile.layer_indices is not None
    indices = profile.layer_indices if is_layer_file else list(range(len(profile.keymap)))
    # a layer file carries only the macros its layers use, with their slot numbers
    macros = (dict(profile.layer_macros) if is_layer_file
              else {i: m for i, m in enumerate(profile.macros or [])})
    n_macros = len([m for m in macros.values() if m.steps])
    out = [f"<h3>{_e(profile.name)}</h3>",
           (f"<p>Layer file for <b>{_e(model.name)}</b> · layer(s) {', '.join(map(str, indices))}: "
            "importing changes only these layers"
            if is_layer_file else f"<p>Layout for <b>{_e(model.name)}</b> · {len(profile.keymap)} layers")
           + (f" · {n_macros} macros" if n_macros else "") + "</p>"]
    if profile.notes:
        out.append(f"<p><i>{_e(profile.notes)}</i></p>")
    if ctx.model is not None and model.model_id != ctx.model.model_id:
        warnings.append(f"This layout is for the {model.name}, but the {ctx.model.name} is selected. "
                        "When you go on, Kloopy asks which button becomes which.")
    used = set()

    def col_head(c: int) -> str:
        # gesture cells (gestures-per-layer firmware) by their direction arrow, buttons by number
        if model.is_gesture_cell(c) and c < len(model.buttons):
            return model.buttons[c].name.replace("Gesture", "").strip() or f"#{c + 1}"
        return f"#{c + 1}"

    out.append("<table cellspacing=4><tr><th align=left>Layer</th>" +
               "".join(f"<th>{_e(col_head(c))}</th>" for c in range(model.cols)) + "</tr>")
    for pos, (i, row) in enumerate(zip(indices, profile.keymap)):
        if all(k == 0x0001 for k in row) and not is_layer_file:
            continue
        used.update(row)
        lname = profile.layer_names[pos] if pos < len(profile.layer_names) else f"Layer {i}"
        # nowrap: a key name like PKC_DRAG_SCROLL broke mid-word; the view scrolls sideways instead
        cells = "".join(f"<td nowrap title='{_e(describe_keycode(k))}'>{_e(format_keycode(k))}</td>"
                        for k in row)
        out.append(f"<tr><td nowrap>{i}: {_e(lname)}</td>{cells}</tr>")
    out.append("</table>")
    if profile.layer_wheels:
        out.append("<h4>Wheel turning</h4><ul>")
        from .custom_channel import WHEEL_MODE_CUSTOM_KEYS, WHEEL_MODE_LABELS
        mode_names = dict(WHEEL_MODE_LABELS)

        def turn(mode: int, cw: int, ccw: int) -> str:
            if mode == WHEEL_MODE_CUSTOM_KEYS:
                return f"{CW} {_e(format_keycode(cw))} {CCW} {_e(format_keycode(ccw))}"
            return _e(mode_names.get(mode, f"mode {mode}"))

        for i, w in sorted(profile.layer_wheels.items()):
            out.append(f"<li>Layer {i}: left wheel {turn(w.left_mode, w.left_cw, w.left_ccw)} · "
                       f"right wheel {turn(w.right_mode, w.right_cw, w.right_ccw)}</li>")
        out.append("</ul>")
    if n_macros:
        out.append("<h4>Macros</h4><ul>")
        here = detect()
        foreign = []
        sensitive = []
        risky = []
        for i, m in sorted(macros.items()):
            if not m.steps:
                continue
            shown = typed_slot(m)
            if shown.layout == US and _layout_sensitive(m.steps):
                sensitive.append(m.name or f"macro {i}")
            elif shown.layout != US and here is not None and here != shown.layout:
                foreign.append(f"{m.name or f'macro {i}'} ({LAYOUTS[shown.layout].name})")
            if risky_steps(m.steps):
                risky.append(m.name or f"macro {i}")
            made_for = f" <i>(for the keyboard layout {_e(LAYOUTS[shown.layout].name)})</i>" if shown.layout != US else ""
            out.append(f"<li><b>{i}: {_e(m.name or 'unnamed')}</b>{made_for} — {_e(describe_macro(m, None))}</li>")
        out.append("</ul>")
        if risky:
            warnings.insert(0, RISKY_WARNING.format(names=", ".join(risky)))
        size = _macro_bytes([m.steps for m in macros.values()])
        out.append(f"<p>Macros: {size} bytes" + (f" of {ctx.macro_buffer}" if ctx.macro_buffer else "") + "</p>")
        if ctx.macro_buffer and size > ctx.macro_buffer:
            warnings.append(f"The macros need {size} bytes; the trackball has room for {ctx.macro_buffer}.")
        if sensitive and ctx.us_layout is not True:
            warnings.append("Text is typed as on a US keyboard layout; on other layouts these macros type "
                            "some characters wrong: " + ", ".join(sensitive))
        if foreign:
            warnings.append("Made for another keyboard layout than this computer's, so these macros type some "
                            "characters wrong here: " + ", ".join(foreign))
    if used & set(KLOOPY_KEYCODES) and not ctx.custom_fw:
        warnings.append("The layout uses Kloopy firmware functions; on stock firmware those buttons do nothing.")
    elif used & set(TAPHOLD_KEYCODES) and not ctx.taphold:
        warnings.append("The layout uses tap/hold slots; the connected firmware doesn't support them.")
    if profile.custom_config is not None:
        out.append("<h4>Custom firmware settings</h4><p>Wheels, DPI, gestures, LEDs"
                   + ("" if ctx.custom_fw else " (ignored on stock firmware)") + ". Actions in them:</p>"
                   + (_custom_config_html(profile.custom_config) or "<p>(none)</p>"))
    return Preview(KIND_PROFILE, profile.name, "\n".join(out), warnings, profile=profile)


def preview(data: bytes, name: str, ctx: Optional[PreviewContext] = None) -> Preview:
    """Describe a downloaded or local JSON file. Raises ValueError if it can't be read."""
    ctx = ctx or PreviewContext()
    kind = detect_kind(data)
    if kind == KIND_PRESETS:
        return _preview_presets(data, name, ctx)
    return _preview_profile(data, name, ctx)
