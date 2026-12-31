"""JSON layout/profile storage (native + VIA .layout.json compatible) for Ploopy A+ & Classic."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import datetime
import json
import os
from pathlib import Path
import re
import unicodedata
from typing import Dict, List, Optional

from . import backup_origin, platform_support
from .platform_support import make_private, write_file
from .custom_channel import TAPHOLD_SLOTS, CustomFwConfig, TapHoldSlot, WheelLayerConfig
from .devices import DeviceModel, MODEL_ADEPT, MODEL_APLUS, MODELS_BY_ID, model_for_usb
from .kde_mouse import KdeMouseSettings
from .keycodes import clean_action_names, format_keycode, parse_keycode
from .macros import MacroError, MacroSlot, from_via_expression, to_via_expression
from .via_names import VIA_CUSTOM_BASE, format_via, parse_via

APLUS_VIA_VENDOR_PRODUCT_ID = MODEL_APLUS.via_vendor_product_id


PROFILE_SCHEMA = "kloopy-profile-v1"
LEGACY_CONFIG_DIRNAME = "ploopy-aplus-config"  # used before the rename to Kloopy


def default_config_dir() -> Path:
    """Kloopy's settings folder: ~/.config/kloopy on Linux, %APPDATA%\\kloopy on Windows,
    ~/Library/Application Support/kloopy on macOS. On Linux the pre-rename
    ~/.config/ploopy-aplus-config is moved there once."""
    base = platform_support.config_base_dir()
    new = base / "kloopy"
    old = base / LEGACY_CONFIG_DIRNAME
    if not new.exists() and old.is_dir():
        try:
            old.rename(new)
        except OSError:
            return old
    return new


def _parse_key_for_model(token: str, model: DeviceModel) -> int:
    s = token.strip()
    m = re.match(r"^CUSTOM\((\d+)\)$", s, re.IGNORECASE)
    if m:
        return model.custom_keycode_base + int(m.group(1), 10)
    return parse_keycode(s)


@contextmanager
def _readable():
    """A file with something of the wrong kind in it (a word instead of a list, …) is an unusable file, not a crash."""
    try:
        yield
    except (TypeError, AttributeError, KeyError, IndexError, OverflowError, RecursionError) as exc:
        raise ValueError("Invalid layout JSON: a part of it isn't what Kloopy expects there") from exc


def _read_keys(entry: Dict, model: DeviceModel, layer: int, by_code: List[str], unknown: List[str]) -> Optional[List[int]]:
    """A layer's keys: by name, or by the code beside it ("hex") where this Kloopy doesn't know the name, listed in
    `by_code`. With neither, the button does nothing and is listed in `unknown`. None: the layer has no keys."""
    names, codes = entry.get("keys"), entry.get("hex")
    if not isinstance(names, list) or not names:
        names = codes
    if not isinstance(names, list):
        return None
    row: List[int] = []
    for col, name in enumerate(names):
        code = _key_or_none(name, model)
        if code is None:
            code = _key_or_none(codes[col], model) if isinstance(codes, list) and col < len(codes) else None
            button = model.buttons[col].name if col < len(model.buttons) else f"gesture {col - model.real_cols + 1}"
            (unknown if code is None else by_code).append(f"{str(name)[:40] or 'no name'} (layer {layer}, {button})")
        row.append(code or 0x0000)
    return row


def _key_or_none(text, model: DeviceModel) -> Optional[int]:
    try:
        return _parse_key_for_model(str(text), model)
    except ValueError:
        return None


def _key_notes(by_code: List[str], unknown: List[str]) -> List[str]:
    out = []
    for what, keys in (("Unknown keys were left out, these buttons do nothing", unknown),
                       ("This Kloopy has no name for some keys (the file is from another version). They are taken "
                        "over by their number", by_code)):
        if keys:
            more = f" and {len(keys) - 8} more" if len(keys) > 8 else ""
            out.append(f"{what}: {', '.join(keys[:8])}{more}.")
    return out


def _infer_model_from_dict(data: Dict, fallback: DeviceModel = MODEL_APLUS) -> DeviceModel:
    found = _infer_base_model(data, fallback)
    # the connected trackball's variant of the same product (e.g. with gesture cells)
    return fallback if found.model_id == fallback.model_id else found


def _infer_base_model(data: Dict, fallback: DeviceModel) -> DeviceModel:
    dev_id = data.get("device")
    if isinstance(dev_id, str) and dev_id in MODELS_BY_ID:
        return MODELS_BY_ID[dev_id]

    vpid = data.get("vendorProductId")
    if isinstance(vpid, int):
        vid = (vpid >> 16) & 0xFFFF
        pid = vpid & 0xFFFF
        matched = model_for_usb(vid, pid)
        if matched is not None:
            return matched

    layers = data.get("layers")
    if isinstance(layers, list) and layers:
        first = layers[0]
        raw_len = len(first.get("keys") or first.get("hex") or []) if isinstance(first, dict) else (
            len(first) if isinstance(first, list) else 0
        )
        if raw_len == 6:
            return MODEL_ADEPT
        if raw_len == 8:
            return MODEL_APLUS
    return fallback


@dataclass
class Profile:
    name: str
    keymap: List[List[int]]
    layer_names: List[str]
    notes: str = ""
    created_at: str = ""
    kde_mouse: Optional[KdeMouseSettings] = None
    device: str = "aplus"
    custom_config: Optional[CustomFwConfig] = None
    macros: Optional[List[MacroSlot]] = None  # None: the profile does not touch macros
    # A layer file ("scope": "layers"): keymap/layer_names hold only these layers, in order
    layer_indices: Optional[List[int]] = None
    layer_wheels: Dict[int, WheelLayerConfig] = field(default_factory=dict)  # layer → wheel turning
    layer_macros: Dict[int, MacroSlot] = field(default_factory=dict)  # file slot → macro
    layer_taphold: Dict[int, TapHoldSlot] = field(default_factory=dict)  # file slot → tap/hold slot
    layer_long: Dict[int, List[int]] = field(default_factory=dict)  # layer → long flicks, where the file has them
    # A layer file: layer → how many cells the file really had, when that differs from the
    # model (a file from the firmware with or without gesture cells); its rows are fitted.
    layer_cols: Dict[int, int] = field(default_factory=dict)
    hand: str = ""  # a layer file: "left" or "right" when it is known (A+); a full profile has the setting
    # The user's own names for the actions the profile uses (keycode → name)
    action_names: Dict[int, str] = field(default_factory=dict)
    # Names that count on one layer only: layer → keycode → name
    layer_action_names: Dict[int, Dict[int, str]] = field(default_factory=dict)
    # A backup or saved profile of this trackball: what it doesn't hold (macros, names) wasn't there,
    # so restoring it removes what came later. Never for exported files: those must not delete anything.
    complete: bool = False
    # Read from a backup: the user's choices of Kloopy's own icons (ring_icons.for_backup). Never written from here.
    icons: Dict[str, Dict[int, str]] = field(default_factory=dict)
    # What the imported file held that isn't in this profile, or needs attention: plain
    # sentences for the user, never saved
    import_notes: List[str] = field(default_factory=list)

    @property
    def model(self) -> DeviceModel:
        """The device model the rows are for: with the gesture cells when the rows carry them
        (a profile or layer file from the gestures-per-layer firmware), so exports, previews
        and column names keep all cells instead of cutting them."""
        from .devices import LAYER_GESTURE_MODELS, with_gesture_cells

        base = MODELS_BY_ID.get(self.device, MODEL_APLUS)
        widest = max((len(r) for r in self.keymap), default=0)
        if widest > base.cols and base.model_id in LAYER_GESTURE_MODELS:
            return with_gesture_cells(base)
        return base

    def to_dict(self) -> Dict:
        """Serialize to native readable Ploopy layout JSON."""
        model = self.model
        layers_readable = []
        indices = self.layer_indices if self.layer_indices is not None else range(len(self.keymap))
        for pos, (idx, row) in enumerate(zip(indices, self.keymap)):
            layers_readable.append(
                {
                    "layer": idx,
                    "name": self.layer_names[pos] if pos < len(self.layer_names) else f"Layer {idx}",
                    "keys": [format_keycode(kc) for kc in row[: model.cols]],
                    "hex": [f"0x{kc:04X}" for kc in row[: model.cols]],
                }
            )
            names = self.layer_names_in_use(idx, row)
            if names:
                layers_readable[-1]["action_names"] = _action_names_to_dict(names)
        payload: Dict = {
            "schema": PROFILE_SCHEMA,
            "device": model.model_id,
            "name": self.name,
            "notes": self.notes,
            "created_at": self.created_at or datetime.now().isoformat(timespec="seconds"),
            "columns": [b.name for b in model.buttons],
            "layers": layers_readable,
        }
        if self.kde_mouse is not None:
            payload["kde_mouse"] = self.kde_mouse.to_dict()
        if self.custom_config is not None:
            payload["custom_fw"] = self.custom_config.to_file()
        if self.complete:
            payload["complete"] = True
        if self.macros is not None and (self.complete or any(m.steps or m.name for m in self.macros)):
            payload["macros"] = [m.to_dict() for m in self.macros]
        used = self.used_keycodes() if self.action_names else set()
        names = {kc: n for kc, n in self.action_names.items() if kc in used}
        if names:
            payload["action_names"] = _action_names_to_dict(names)
        if self.layer_indices is not None:
            payload["scope"] = "layers"
            if self.hand:
                payload["hand"] = self.hand
            if self.layer_wheels:
                payload["wheels"] = {str(i): w.to_dict() for i, w in sorted(self.layer_wheels.items())}
            if self.layer_long:
                payload["long_flicks"] = {str(i): [format_keycode(kc) for kc in row]
                                          for i, row in sorted(self.layer_long.items())}
            if self.layer_macros:
                payload["layer_macros"] = [dict(m.to_dict(), slot=i) for i, m in sorted(self.layer_macros.items())]
            if self.layer_taphold:
                payload["layer_taphold"] = [dict(s.to_dict(), slot=i) for i, s in sorted(self.layer_taphold.items())]
        return payload

    def layer_names_in_use(self, layer: int, row: List[int]) -> Dict[int, str]:
        """The layer's own action names, for the keycodes on its buttons, gestures and wheels."""
        used = set(row)
        wheel = self.layer_wheels.get(layer)
        if wheel is None and self.custom_config is not None and layer < len(self.custom_config.wheels.layers):
            wheel = self.custom_config.wheels.layers[layer]
        if wheel is not None:
            used |= {wheel.left_cw, wheel.left_ccw, wheel.right_cw, wheel.right_ccw}
        return {kc: n for kc, n in self.layer_action_names.get(layer, {}).items() if kc in used}

    def used_keycodes(self) -> set:
        """Every keycode in the button map, the gesture cells, the wheels and the custom
        firmware settings (gestures, drag actions, tap/hold slots)."""
        used = {kc for row in self.keymap for kc in row}

        def walk(value) -> None:
            if isinstance(value, dict):
                for v in value.values():
                    walk(v)
            elif isinstance(value, (list, tuple)):
                for v in value:
                    walk(v)
            elif isinstance(value, str):  # the settings are saved with keycodes as text
                try:
                    used.add(parse_keycode(value))
                except ValueError:
                    pass

        if self.custom_config is not None:
            walk(self.custom_config.to_dict())
        for wheel in self.layer_wheels.values():
            walk(wheel.to_dict())
        used |= {kc for row in self.layer_long.values() for kc in row}
        used |= {kc for s in self.layer_taphold.values() for kc in (s.tap, s.hold, s.double_tap, s.tap_hold)}
        return used

    def to_via_layout_dict(self) -> Dict:
        """Serialize to usevia.app compatible .layout.json format."""
        model = self.model
        out: Dict = {"name": self.name or model.name, "vendorProductId": model.via_vendor_product_id}
        # usevia.app refuses a file whose macro count isn't the trackball's, so none at all
        # when the profile has none (an empty list counts as a wrong count)
        if any(m.steps for m in self.macros or ()):
            out["macros"] = [to_via_expression(m.steps) for m in self.macros]
        out["layers"] = [[format_via(kc) for kc in row[: model.cols]] for row in self.keymap]
        out["encoders"] = []  # also marks CUSTOM(n) as counted usevia.app's way, see _read_via_row
        return out

    @classmethod
    def from_dict(
        cls,
        data: Dict,
        fallback_name: str = "Imported Layout",
        expected_model: Optional[DeviceModel] = None,
    ) -> "Profile":
        """Parse native Kloopy JSON (or the older ploopy-aplus-profile-v1) or VIA .layout.json."""
        if "layers" not in data or not isinstance(data["layers"], list) or not data["layers"]:
            raise ValueError("Invalid layout JSON: missing non-empty 'layers' list")

        model = _infer_model_from_dict(data, fallback=expected_model or MODEL_APLUS)
        if data.get("scope") == "layers":
            return cls._layers_from_dict(data, model, fallback_name)
        keymap: List[List[int]] = []
        layer_names: List[str] = []
        notes: List[str] = []
        unknown: List[str] = []
        by_code: List[str] = []
        first_row: List[int] = []  # layer 0 as the file has it, however wide
        cut: List[int] = []  # layers whose gestures this firmware has no cells for
        is_via = isinstance(data["layers"][0], list)
        if is_via:
            vpid = data.get("vendorProductId")
            if isinstance(vpid, int) and vpid and model_for_usb((vpid >> 16) & 0xFFFF, vpid & 0xFFFF) is None:
                notes.append(f"This file is for another keyboard ({data.get('name') or 'no name'}), not for a "
                             "Ploopy trackball. Its buttons are read in order and may make no sense here.")
            if len(data["layers"]) < model.default_layer_count:
                notes.append(f"The file has {len(data['layers'])} layers. The others are transparent: they do "
                             "what layer 0 does.")

        for idx, entry in enumerate(data["layers"]):
            default_layer_name = (
                model.layer_names[idx] if idx < len(model.layer_names) else f"Layer {idx}"
            )
            if isinstance(entry, dict):
                layer_names.append(str(entry.get("name", default_layer_name)))
                raw_keys = _read_keys(entry, model, idx, by_code, unknown)
                if raw_keys is None or len(raw_keys) < model.real_cols:
                    raise ValueError(
                        f"Layer {idx} has {len(raw_keys or ())} "
                        f"keycodes; expected {model.cols} for {model.short_name}"
                    )
                if model.gesture_cells_col < 0 and any(k not in (0x0000, 0x0001) for k in raw_keys[model.cols:]):
                    cut.append(idx)
                if idx == 0:
                    first_row = raw_keys
                # a profile from the firmware without gesture cells gets the factory ones; layer 0
                # then the file's own, if it has settings (below)
                parsed_row = model.fit_row(raw_keys[: model.cols], idx)
            elif isinstance(entry, list):
                # VIA .layout.json: Classic may have 5 or 6 entries (col 5 unused); A+ has 8
                if len(entry) < model.real_cols:
                    raise ValueError(
                        f"VIA layer {idx} has {len(entry)} entries; expected at least "
                        f"{model.cols} for {model.short_name}"
                    )
                layer_names.append(default_layer_name)
                parsed_row = model.fit_row(_read_via_row(entry[: model.cols], data, model, idx, unknown), idx)
            else:
                raise ValueError(f"Unsupported layer {idx} format in JSON")
            keymap.append(parsed_row)

        target_layers = max(model.default_layer_count, len(keymap))
        while len(keymap) < target_layers:
            idx = len(keymap)
            keymap.append([0x0001] * model.cols)
            layer_names.append(
                model.layer_names[idx] if idx < len(model.layer_names) else f"Layer {idx}"
            )

        kde_mouse: Optional[KdeMouseSettings] = None
        if isinstance(data.get("kde_mouse"), dict):
            kde_mouse = KdeMouseSettings.from_dict(data["kde_mouse"])

        custom_cfg: Optional[CustomFwConfig] = None
        # "aplus_custom" is the key written before the rename to Kloopy
        raw_custom = data.get("custom_fw", data.get("aplus_custom"))
        if isinstance(raw_custom, dict):
            custom_cfg = CustomFwConfig.from_dict(raw_custom)
            from .flash_settings import carry_gestures

            carried, custom_cfg = carry_gestures(model, [first_row], custom_cfg)
            if model.gesture_cells_col >= 0 and first_row:
                keymap[0] = model.fit_row(carried[0], 0)
            cut = [i for i in cut if i]  # layer 0's gestures are in the settings now

        # native profiles store macros as [{"name", "steps"}], VIA as text
        macros: Optional[List[MacroSlot]] = None
        raw_macros = data.get("macros")
        if isinstance(raw_macros, list) and all(isinstance(m, dict) for m in raw_macros) and raw_macros:
            macros = [MacroSlot.from_dict(m) for m in raw_macros]
        elif is_via and isinstance(raw_macros, list) and any(raw_macros):
            macros = []
            for i, text in enumerate(raw_macros):
                try:
                    macros.append(MacroSlot("", from_via_expression(str(text or ""))))
                except MacroError as e:
                    macros.append(MacroSlot())
                    notes.append(f"Macro {i} was left out: {e}")
        notes += _key_notes(by_code, unknown)
        if cut:
            which = f"layer {cut[0]}" if len(cut) == 1 else f"layers {', '.join(map(str, cut))}"
            notes.append(f"The gestures of {which} were left out: they need firmware with gestures per layer. "
                         "Flash that first, then import the file again.")
        if is_via and any(_flat(data.get("encoders"))):
            notes.append("Encoder settings were left out: Kloopy sets the wheels in its own way.")

        return cls(
            name=str(data.get("name") or fallback_name),
            keymap=keymap,
            layer_names=layer_names,
            notes=str(data.get("notes", "")),
            created_at=str(data.get("created_at", "")),
            kde_mouse=kde_mouse,
            complete=data.get("complete") is True,
            icons=_icons(data.get("icons")),
            device=model.model_id,
            custom_config=custom_cfg,
            macros=macros,
            action_names=_action_names_from_dict(data),
            layer_action_names=_layer_action_names(enumerate(data["layers"])),
            import_notes=notes,
        )


def _icons(raw) -> Dict[str, Dict[int, str]]:
    if not raw:
        return {}
    from . import ring_icons  # needs Qt, this module doesn't

    return ring_icons.from_backup(raw)


def _flat(value) -> List:
    return [x for v in value for x in _flat(v)] if isinstance(value, list) else [value]


def _read_via_row(entry: List, data: Dict, model: DeviceModel, layer: int, unknown: List[str]) -> List[int]:
    """One layer of a VIA file; keys Kloopy doesn't know become "nothing" and are listed in
    `unknown`. CUSTOM(n) counts from 0x7E00 in files usevia.app wrote (they have "encoders");
    Kloopy before 0.6 counted from the model's own first key."""
    base = VIA_CUSTOM_BASE if "encoders" in data else model.custom_keycode_base
    row: List[int] = []
    for col, key in enumerate(entry):
        try:
            row.append(parse_via(str(key), base))
        except ValueError:
            row.append(0x0000)
            unknown.append(f"{str(key)[:40] or 'no name'} (layer {layer}, "
                           f"{model.buttons[col].name if col < len(model.buttons) else col})")
    return row


def _action_names_to_dict(names: Dict[int, str]) -> Dict[str, str]:
    return {f"0x{kc:04X}": n for kc, n in sorted(names.items())}


def _layer_action_names(entries) -> Dict[int, Dict[int, str]]:
    """The "action_names" inside the file's layers, from (layer, entry) pairs."""
    found = {i: _action_names_from_dict(e) for i, e in entries if isinstance(e, dict)}
    return {i: names for i, names in found.items() if names}


def _action_names_from_dict(data: Dict) -> Dict[int, str]:
    """The file's "action_names" ({"0x0A16": "Screenshot"}); entries that make no sense are left out."""
    raw = data.get("action_names")
    out: Dict[int, str] = {}
    if isinstance(raw, dict):
        for key, name in raw.items():
            if isinstance(name, str):
                try:
                    out[int(str(key), 16)] = name
                except ValueError:
                    pass
    return clean_action_names(out)


def _layers_from_dict(cls, data: Dict, model: DeviceModel, fallback_name: str) -> "Profile":
    """A layer file: only the layers it names (by their "layer" number), their wheels and macros."""
    keymap: List[List[int]] = []
    names: List[str] = []
    indices: List[int] = []
    layer_cols: Dict[int, int] = {}
    by_code: List[str] = []
    unknown: List[str] = []
    for pos, entry in enumerate(data["layers"]):
        if not isinstance(entry, dict) or not isinstance(entry.get("layer"), int):
            raise ValueError(f"Layer file entry {pos} needs a \"layer\" number")
        idx = entry["layer"]
        if not (0 <= idx < 32) or idx in indices:
            raise ValueError(f"Layer file entry {pos}: layer {idx} is out of range or repeated")
        raw_keys = _read_keys(entry, model, idx, by_code, unknown)
        if raw_keys is None or len(raw_keys) < model.real_cols:
            raise ValueError(f"Layer {idx} has too few keycodes; expected {model.cols} for {model.short_name}")
        indices.append(idx)
        if len(raw_keys) != model.cols:
            layer_cols[idx] = len(raw_keys)
        names.append(str(entry.get("name", f"Layer {idx}")))
        keymap.append(model.fit_row(raw_keys[: model.cols], idx))
    wheels: Dict[int, WheelLayerConfig] = {}
    raw_w = data.get("wheels")
    if isinstance(raw_w, dict):
        for k, v in raw_w.items():
            if str(k).isdigit() and isinstance(v, dict):
                wheels[int(k)] = WheelLayerConfig.from_dict(v)
    long_flicks: Dict[int, List[int]] = {}
    raw_l = data.get("long_flicks")
    if isinstance(raw_l, dict):
        for k, row in raw_l.items():
            if str(k).isdigit() and isinstance(row, list) and len(row) == 8:
                long_flicks[int(k)] = [0 if kc == 1 else kc for kc in (parse_keycode(str(x)) for x in row)]
    macros: Dict[int, MacroSlot] = {}
    raw_m = data.get("layer_macros")
    if isinstance(raw_m, list):
        for m in raw_m:
            if isinstance(m, dict) and isinstance(m.get("slot"), int):
                macros[m["slot"]] = MacroSlot.from_dict(m)
    taphold: Dict[int, TapHoldSlot] = {}
    raw_t = data.get("layer_taphold")
    for t in raw_t if isinstance(raw_t, list) else ():
        if isinstance(t, dict) and isinstance(t.get("slot"), int) and 0 <= t["slot"] < TAPHOLD_SLOTS:
            taphold[t["slot"]] = TapHoldSlot.from_dict(t)
    return cls(
        name=str(data.get("name") or fallback_name), keymap=keymap, layer_names=names,
        notes=str(data.get("notes", "")), created_at=str(data.get("created_at", "")), device=model.model_id,
        layer_indices=indices, layer_wheels=wheels, layer_macros=macros, layer_cols=layer_cols,
        layer_long=long_flicks, layer_taphold=taphold,
        hand=data["hand"] if data.get("hand") in ("left", "right") else "",
        action_names=_action_names_from_dict(data),
        layer_action_names=_layer_action_names((e["layer"], e) for e in data["layers"]),
        import_notes=_key_notes(by_code, unknown),
    )


Profile._layers_from_dict = classmethod(_layers_from_dict)


def save_layout_json(path: Path, profile: Profile, via_format: bool = False, extra: Optional[Dict] = None) -> Path:
    """Write a layout Profile to an arbitrary JSON file path. extra: what only this file says, not the profile."""
    payload = profile.to_via_layout_dict() if via_format else {**profile.to_dict(), **(extra or {})}
    path.parent.mkdir(parents=True, exist_ok=True)
    write_file(path, json.dumps(payload, indent=2) + "\n")
    return path


def load_layout_json(path: Path, expected_model: Optional[DeviceModel] = None) -> Profile:
    """Load a layout Profile from an arbitrary JSON file (native or VIA format)."""
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("Layout JSON root must be an object")
    with _readable():
        return Profile.from_dict(data, fallback_name=path.stem, expected_model=expected_model)


def load_whole_layout_json(path: Path) -> Profile:
    """As it is in the file, for copying it: also gestures per layer, whichever trackball is connected."""
    from .devices import LAYER_GESTURE_MODELS, with_gesture_cells

    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("Layout JSON root must be an object")
    with _readable():
        model = _infer_model_from_dict(data, fallback=MODEL_APLUS)
        rows = [e.get("keys") or e.get("hex") for e in data.get("layers") or () if isinstance(e, dict)]
        if model.model_id in LAYER_GESTURE_MODELS and any(isinstance(r, list) and len(r) > model.cols for r in rows):
            model = with_gesture_cells(model)
        return Profile.from_dict(data, fallback_name=path.stem, expected_model=model)


def _free_path(path: Path) -> Path:
    """path, or with _2, _3, ... when there is such a file."""
    n, free = 1, path
    while free.exists():
        n += 1
        free = path.with_name(f"{path.stem}_{n}{path.suffix}")
    return free


def _slugify(name: str) -> str:
    """A file name: letters and digits of any language stay. Short enough for every system, in bytes."""
    slug = re.sub(r"[^\w.+-]+", "_", unicodedata.normalize("NFC", name).strip()).strip("_")
    return slug.encode("utf-8")[:150].decode("utf-8", "ignore") or "profile"


def profile_name_prefix(short_name: str, now: Optional["datetime.datetime"] = None) -> str:
    """Device and time (ISO 8601, minutes) a saved profile's name starts with,
    e.g. "Nano 2 2026-12-18T21:40"."""
    import datetime

    now = now or datetime.datetime.now()
    device = short_name[len("Ploopy "):] if short_name.startswith("Ploopy ") else short_name
    return f"{device} {now:%Y-%m-%dT%H:%M}"


def prefixed_profile_name(short_name: str, name: str, now: Optional["datetime.datetime"] = None) -> str:
    prefix = profile_name_prefix(short_name, now)
    name = name.strip()
    return f"{prefix} {name}" if name else prefix


class ProfileStore:
    """Manages saved profiles and automatic backups under ~/.config/kloopy."""

    def __init__(self, base_dir: Optional[Path] = None) -> None:
        self.base_dir = base_dir or default_config_dir()
        self.profiles_dir = self.base_dir / "profiles"
        self.backups_dir = self.base_dir / "backups"
        make_private(self.profiles_dir)
        make_private(self.backups_dir)
        if os.name == "posix":  # macros can hold private text: only for this user
            try:
                self.base_dir.chmod(0o700)
            except OSError:
                pass  # someone else's folder, or a file system without permissions

    # ---- small UI state that survives a restart (last selected device, …) ----

    @property
    def ui_state_path(self) -> Path:
        return self.base_dir / "ui_state.json"

    def load_ui_state(self) -> dict:
        try:
            data = json.loads(self.ui_state_path.read_text())
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def update_ui_state(self, **values) -> None:
        state = self.load_ui_state()
        state.update(values)
        try:
            write_file(self.ui_state_path, json.dumps(state, indent=2) + "\n")
        except OSError:
            pass  # not worth interrupting the user for

    def profile_path(self, name: str) -> Path:
        return self.profiles_dir / f"{_slugify(name)}.json"

    def save_profile(self, profile: Profile) -> Path:
        path = self.profile_path(profile.name)
        return save_layout_json(path, replace(profile, complete=True), via_format=False)

    def load_profile(self, path: Path, expected_model: Optional[DeviceModel] = None) -> Profile:
        return load_layout_json(path, expected_model=expected_model)

    def list_profiles(self) -> List[Path]:
        return sorted(self.profiles_dir.glob("*.json"))

    def save_full_backup(self, profile: Profile, label: str, serial: Optional[str] = None) -> Path:
        """A backup of everything `profile` holds: settings, macros and names too. serial: of the trackball it is
        from; the file only says which one in a way that means nothing elsewhere (backup_origin.py)."""
        ts = datetime.now().strftime("%Y%m%d-%H%M%S")
        full = replace(profile, name=f"Backup ({profile.model.short_name} {label}) {ts}",
                       notes=f"Automatic backup before {label}", complete=True)
        path = _free_path(self.backups_dir / f"backup_{profile.device}_{ts}_{_slugify(label)}.json")
        from . import ring_icons

        extra = {backup_origin.FIELD: backup_origin.origin(serial, self.base_dir),
                 "icons": ring_icons.for_backup(profile.device, serial or "", self.base_dir)}
        return save_layout_json(path, full, extra={k: v for k, v in extra.items() if v})

    def save_backup(
        self,
        keymap: List[List[int]],
        label: str = "auto",
        model: DeviceModel = MODEL_APLUS,
        macros: Optional[List[MacroSlot]] = None,
    ) -> Path:
        ts = datetime.now().strftime("%Y%m%d-%H%M%S")
        profile = Profile(
            name=f"Backup ({model.short_name} {label}) {ts}",
            keymap=keymap,
            layer_names=list(model.layer_names[: len(keymap)]),
            notes=f"Automatic backup before {label}",
            device=model.model_id,
            macros=macros,
        )
        path = _free_path(self.backups_dir / f"backup_{model.model_id}_{ts}_{_slugify(label)}.json")
        return save_layout_json(path, profile, via_format=False)
