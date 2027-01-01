"""Build-time firmware options and the build → bootloader → flash → reconnect helpers.

Most features of the KDE custom firmware are switched at runtime over VIA. The few
that are fixed when the firmware is built (USB descriptor, VIA security, layer count,
NKRO, debug console, timing constants) are collected here, written as
firmware/<keymap>/build_opts.{h,mk,json} (git-ignored) and compiled by
build-firmware.sh. GUI-free so it can be tested and used from the CLI.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
from typing import Dict, List, Optional, Tuple, Union

from . import firmware_catalog, platform_support, resources
from .devices import CUSTOM_FW_KEYBOARDS, PLOOPY_VID, DeviceModel, custom_uf2_name

APP_DIR = resources.APP_DIR                                # kloopy/
REPO_DIR = resources.REPO_DIR                              # repo root (or the app bundle)
BUILD_SCRIPT = APP_DIR / "build-firmware.sh"
UF2_DIR = resources.output_firmware_dir()                  # built / downloaded UF2s

# keymap source folder under firmware/ per model
KEYMAP_DIRS: Dict[str, str] = {t.target_id: t.keymap_src for t in firmware_catalog.TARGETS.values()}

RP2_LABEL = platform_support.RP2_LABEL

OptionValue = Union[bool, int]


@dataclass(frozen=True)
class BuildOption:
    key: str
    label: str
    default: OptionValue
    help: str
    minimum: int = 0
    maximum: int = 0
    # how it reaches the build: C macro in build_opts.h, or make variable in build_opts.mk
    macro: str = ""
    make_var: str = ""
    suffix: str = ""  # unit shown in the dialog
    models: Tuple[str, ...] = ()  # products it applies to; empty = all

    @property
    def is_bool(self) -> bool:
        return isinstance(self.default, bool)

    def applies_to(self, model: Optional[DeviceModel]) -> bool:
        return not self.models or model is None or model.model_id in self.models


BUILD_OPTIONS: List[BuildOption] = [
    BuildOption(
        "matrix_test", "Live Matrix Test support", True,
        "Lets the app see which buttons are held (VIA_INSECURE). Any program on the PC "
        "could read button state; on a mouse that exposes nothing sensitive.",
        macro="PK_OPT_MATRIX_TEST",
    ),
    BuildOption(
        "bootloader_jump", "Bootloader jump from the app (confirm on the trackball)", True,
        "Kloopy can switch the trackball into flashing mode; you confirm by holding any "
        "trackball button for 2 seconds. Off = only by holding a button while plugging it "
        "in (which also resets the trackball), so no program on the PC can start a firmware change. Bootloader keys in the "
        "button map are always ignored.",
        macro="PK_OPT_BOOTLOADER_JUMP",
    ),
    BuildOption(
        "gesture_events", "On-screen gesture guide support", True,
        "Lets the gesture guide (kloopy --hud) show the gesture directions while you hold the "
        "gesture button: the trackball reports the gesture as it happens, but only while a "
        "program asks for it. Off = no gesture reports at all; gestures still work.",
        macro="PK_OPT_GESTURE_EVENTS",
    ),
    BuildOption(
        "terminal", "Safe shortcuts in a terminal", False,
        "While a terminal is in front, the trackball can copy with Ctrl+Shift+C instead of stopping the program "
        "with Ctrl+C, and hold back Ctrl+X, Z, D, S and W. You switch it on under Layers for programs. Takes "
        "about 700 bytes of the firmware's space and no settings memory.",
        macro="PK_OPT_TERMINAL",
    ),
    BuildOption(
        "hires_scroll", "Hi-res scrolling", True,
        "Wheel reports in fractions of a notch (smooth scrolling on KDE). Off = classic "
        "notches everywhere; drag-scroll divisors then act ~120x stronger, retune them.",
        macro="PK_OPT_HIRES_SCROLL",
    ),
    BuildOption(
        "hires_multiplier", "Hi-res units per notch", 120,
        "Resolution multiplier announced to the PC (QMK allows 1-127; 120 matches Windows/Linux).",
        minimum=1, maximum=127, macro="PK_OPT_HIRES_MULTIPLIER",
    ),
    BuildOption(
        "layer_count", "Keymap layers", 8,
        "Number of VIA keymap layers (1-8). Fewer layers leave more space for macros.",
        minimum=1, maximum=8, macro="PK_OPT_LAYER_COUNT",
    ),
    BuildOption(
        "tapping_term", "Double-tap window", 200,
        "Milliseconds for tap / double-tap detection (drag scroll double-tap lock).",
        minimum=100, maximum=600, macro="PK_TAPPING_TERM", suffix=" ms",
    ),
    BuildOption(
        "wiggle_flips", "Wiggle: shakes needed", 5,
        "Direction changes needed to toggle drag scroll by wiggling the ball.",
        minimum=3, maximum=12, macro="WIGGLE_FLIPS",
    ),
    BuildOption(
        "wiggle_amplitude", "Wiggle: minimum swing", 25,
        "Sensor counts per swing before a direction change counts (higher = harder to trigger).",
        minimum=8, maximum=120, macro="WIGGLE_AMPLITUDE", suffix=" counts",
    ),
    BuildOption(
        "nkro", "N-key rollover", False,
        "NKRO keyboard reports. Only matters for key combos with many keys.",
        make_var="NKRO_ENABLE",
    ),
    BuildOption(
        "nano_click_gesture", "Button: click, hold for gestures", False,
        "Off: hold = drag scroll, double-tap = lock drag scroll. On: release without moving the "
        "ball = left click; hold and flick the ball = mouse gesture (Gestures tab). No click-and-"
        "drag with this button; drag scroll then via the wiggle gesture. This sets the button's "
        "default: a button map restored after flashing wins (assign \u201cClick / Hold for "
        "Gestures\u201d on the Buttons page instead).",
        macro="PK_OPT_NANO_CLICK_GESTURE",
        models=("nano2",),
    ),
    BuildOption(
        "layer_gestures", "Gestures per layer (experimental)", False,
        "Each layer gets its own 8 gestures: the button map grows by 8 gesture cells, set "
        "like buttons, with layer keys (e.g. Switch to Layer) working as "
        "gestures. Layer 0 can then pick a layer by gesture, and each layer bring you back. "
        "Replaces the Gestures tab's table (its threshold and four-way setting still apply). "
        "Changes the button map's shape: back it up first; after flashing, Kloopy restores it "
        "with the default gestures in the new cells.",
        macro="PK_OPT_LAYER_GESTURES",
        models=("nano2", "aplus", "adept"),
    ),
    BuildOption(
        "more_settings", "More settings memory (experimental)", False,
        "Takes 224 bytes from the macros for more settings: a second Drag action set, a pause "
        "after each Drag action, and layers where the ball makes gestures. Changing this option "
        "moves the button map and macros: Kloopy backs them up before flashing and restores "
        "them. Going back to firmware without it loses the extra settings; a saved profile "
        "keeps them.",
        macro="PK_OPT_MORE_SETTINGS",
        models=("nano2", "aplus", "adept"),
    ),
    BuildOption(
        "midi", "MIDI controls (experimental)", False,
        "The trackball is a MIDI device, too: up to 16 controls for music programs such as REAPER, for wheels, "
        "buttons and gestures. Needs More settings memory and switches it on. Takes about 2.5 KB of the "
        "firmware's space.",
        macro="PK_OPT_MIDI", make_var="MIDI_ENABLE",
        models=("nano2", "aplus", "adept"),
    ),
    BuildOption(
        "console", "Debug console", False,
        "QMK debug output (qmk console / hid_listen). Adds code and a USB interface.",
        make_var="CONSOLE_ENABLE",
    ),
]

OPTIONS_BY_KEY: Dict[str, BuildOption] = {o.key: o for o in BUILD_OPTIONS}

# Per-model lower bounds that are stricter than the option's own range
# (A+: L0 base, L1 left-handed mirror, L2 control layer are part of the firmware)
MODEL_MINIMUMS: Dict[str, Dict[str, int]] = {"aplus": {"layer_count": 3}}


# Shared-core features every KDE custom firmware has (firmware/common)
COMMON_FEATURES = (
    "pointer acceleration",
    "mouse gestures",
    "DPI stages + sniper",
    "drag scroll (straightening, lock-key / layer triggers, double-tap lock, wiggle)",
    "drag actions",
    "task switcher",
    "sensor rotation",
    "live control (--drag-scroll / --sniper)",
)


def hardware_summary(model: DeviceModel) -> str:
    """One line describing the device's hardware as the firmware uses it."""
    lo, hi = model.sensor_dpi_range
    parts = [f"{model.sensor} sensor ({lo}–{hi} DPI)" if model.sensor else "sensor"]
    n = model.real_cols - (2 if model.has_wheels else 0)  # A+ wheel presses are matrix cols 6/7
    parts.append(f"{n} button{'s' if n != 1 else ''}")
    if model.has_wheels:
        parts.append("2 magnetic scroll wheels (with press)")
    elif model.has_encoder_wheel:
        parts.append("optical scroll wheel")
    else:
        parts.append("no scroll wheels")
    parts.append("LED ring" if model.has_leds else "no LEDs")
    return ", ".join(parts)


def firmware_notes(model: DeviceModel) -> List[str]:
    """Device-specific notes about what the firmware does differently."""
    notes: List[str] = []
    lo, _ = model.sensor_dpi_range
    if lo > 100:
        notes.append(f"Sniper below {lo} DPI is done in software (the sensor can't go lower).")
    if model.real_cols == 1:
        notes.append(
            "Single button: hold = drag scroll, double-tap = lock (or, with the build option, click + "
            "hold for gestures); wiggle-to-toggle is on by default."
        )
    if model.has_wheels:
        notes.append("Wheel modes per layer (scroll, arrows, volume, custom keys) and LED colours per layer.")
    return notes


def option_help(opt: BuildOption, model: Optional[DeviceModel] = None) -> str:
    """Help text for an option, adjusted to what it affects on this device."""
    if model is None:
        return opt.help
    if opt.key == "hires_scroll":
        if model.has_wheels:
            what = "the two scroll wheels and drag scroll"
        elif model.has_encoder_wheel:
            what = "the scroll wheel (one notch per detent either way) and drag scroll"
        else:
            what = "drag scroll (this device has no scroll wheels)"
        return (
            f"Wheel reports in fractions of a notch, for smooth scrolling on KDE. Affects {what}. "
            "Off = classic notches; drag-scroll divisors then act ~120x stronger, retune them."
        )
    if opt.key == "layer_count" and model.model_id in MODEL_MINIMUMS:
        return (
            "Number of VIA keymap layers. The A+ needs at least 3: L0 base, L1 left-handed "
            "mirror, L2 control layer."
        )
    if opt.key == "tapping_term" and model.real_cols == 1:
        return (
            "Milliseconds for tap / double-tap detection. On this device the only button uses it: "
            "double-tap locks drag scroll."
        )
    return opt.help


def option_minimum(opt: BuildOption, model: Optional[DeviceModel] = None) -> int:
    if model is not None:
        return max(opt.minimum, MODEL_MINIMUMS.get(model.model_id, {}).get(opt.key, opt.minimum))
    return opt.minimum


def options_for(model: Optional[DeviceModel]) -> List[BuildOption]:
    """The build options that apply to this product (all, when model is None)."""
    return [o for o in BUILD_OPTIONS if o.applies_to(model)]


def default_options(model: Optional[DeviceModel] = None) -> Dict[str, OptionValue]:
    return {o.key: o.default for o in options_for(model)}


def normalize_options(
    raw: Dict[str, object], model: Optional[DeviceModel] = None
) -> Dict[str, OptionValue]:
    """Fill missing keys with defaults, coerce types and clamp ranges; drop unknown keys
    and keys for other products."""
    out = default_options(model)
    for key, val in raw.items():
        opt = OPTIONS_BY_KEY.get(key)
        if opt is None or not opt.applies_to(model):
            continue
        if opt.is_bool:
            out[key] = bool(val)
        else:
            try:
                n = int(val)  # type: ignore[arg-type]
            except (TypeError, ValueError):
                continue
            out[key] = max(option_minimum(opt, model), min(opt.maximum, n))
    if out.get("midi"):
        out["more_settings"] = True  # the controls are stored there
    return out


def keymap_dir(model: DeviceModel, repo_dir: Optional[Path] = None) -> Path:
    if model.model_id not in KEYMAP_DIRS:
        raise ValueError(f"No KDE custom firmware for {model.name}")
    return (repo_dir or REPO_DIR) / "firmware" / KEYMAP_DIRS[model.model_id]


def load_options(model: DeviceModel, repo_dir: Optional[Path] = None) -> Dict[str, OptionValue]:
    path = keymap_dir(model, repo_dir) / "build_opts.json"
    try:
        return normalize_options(json.loads(path.read_text()), model)
    except (OSError, ValueError):
        return default_options(model)


def render_header(opts: Dict[str, OptionValue], recipe_id: int = 0) -> str:
    lines = [
        "/* Generated by kloopy (Build & Flash dialog). Do not edit; git-ignored. */",
        "#pragma once",
        "",
    ]
    for opt in BUILD_OPTIONS:
        if not opt.macro or opt.key not in opts:
            continue
        val = opts[opt.key]
        lines.append(f"#define {opt.macro} {int(val)}")
    if recipe_id:
        lines.append(f"#define PK_OPT_RECIPE_ID 0x{recipe_id & 0xFFFFFFFF:08X}UL")
    return "\n".join(lines) + "\n"


def render_makefile(opts: Dict[str, OptionValue]) -> str:
    lines = ["# Generated by kloopy (Build & Flash dialog). Do not edit; git-ignored."]
    for opt in BUILD_OPTIONS:
        if opt.make_var and opt.key in opts:
            lines.append(f"{opt.make_var} = {'yes' if opts[opt.key] else 'no'}")
    return "\n".join(lines) + "\n"


def write_options(
    model: DeviceModel,
    opts: Dict[str, OptionValue],
    repo_dir: Optional[Path] = None,
    recipe_id: int = 0,
) -> Path:
    """Write build_opts.{h,mk,json} next to the model's keymap. Returns the keymap dir."""
    opts = normalize_options(opts, model)
    kdir = keymap_dir(model, repo_dir)
    (kdir / "build_opts.h").write_text(render_header(opts, recipe_id))
    (kdir / "build_opts.mk").write_text(render_makefile(opts))
    (kdir / "build_opts.json").write_text(json.dumps(opts, indent=2) + "\n")
    return kdir


def build_command(model: DeviceModel) -> List[str]:
    if model.model_id not in CUSTOM_FW_KEYBOARDS:
        raise ValueError(f"No KDE custom firmware for {model.name}")
    return ["bash", str(BUILD_SCRIPT), model.model_id]


def uf2_path(model: DeviceModel) -> Path:
    return UF2_DIR / custom_uf2_name(model)


def describe_build_flags(flags: int, layer_count: int) -> str:
    """Human summary of the build flags a v2 firmware reports in VAL_INFO."""
    parts = [
        "hi-res on" if flags & 0x01 else "hi-res off",
        "matrix test on" if flags & 0x02 else "matrix test off",
    ]
    if flags & 0x04:
        parts.append("NKRO")
    if flags & 0x08:
        parts.append("console")
    parts.append(f"{layer_count} layers")
    return ", ".join(parts)


# ---------------------------------------------------------------------------
# RP2040 bootloader drive
# ---------------------------------------------------------------------------


def find_rp2_mount() -> Optional[Path]:
    """Return the mounted RP2040 bootloader drive (Linux, Windows or macOS), if any."""
    return platform_support.find_rp2_mount()


def find_rp2_mounts() -> List[Path]:
    """Every mounted RP2040 bootloader drive: with more than one, only the user knows which."""
    return platform_support.find_rp2_mounts()


def rp2_block_device() -> Optional[Path]:
    """Linux only: the not-yet-mounted bootloader drive."""
    return platform_support.rp2_block_device()


def try_mount_rp2() -> Optional[Path]:
    """Mount the bootloader drive with udisks (no root needed on a desktop session). OSError: it didn't work."""
    mnt = find_rp2_mount()
    if mnt is not None:
        return mnt
    dev = rp2_block_device()
    if dev is None or shutil.which("udisksctl") is None:
        return None
    done = subprocess.run(
        ["udisksctl", "mount", "--no-user-interaction", "-b", str(dev)],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    mnt = find_rp2_mount()
    if mnt is None and done.returncode:
        raise OSError((done.stderr or done.stdout or f"udisksctl ended with {done.returncode}").strip())
    return mnt


UF2_MAGIC_START0 = 0x0A324655  # "UF2\n"
UF2_MAGIC_START1 = 0x9E5D5157
UF2_MAGIC_END = 0x0AB16F30
UF2_FLAG_FAMILY = 0x00002000
RP2040_FAMILY_ID = 0xE48BFF56


FLASH_START, FLASH_END = 0x10000000, 0x11000000  # where the RP2040 maps its flash (16 MB at most)


def _uf2_family(data: bytes, name: str) -> Optional[int]:
    """The chip a UF2 file is for, None if it doesn't say. Raises ValueError with a readable
    reason for anything that isn't one complete flash image."""
    import struct

    if len(data) < 512 or len(data) % 512:
        raise ValueError(f"{name} is not UF2 firmware (size {len(data)} bytes).")
    blocks = len(data) // 512
    families, numbers, addresses = set(), set(), []
    for i in range(blocks):
        blk = data[i * 512 : (i + 1) * 512]
        m0, m1, flags, addr, size, number, total, family = struct.unpack_from("<8I", blk)
        (mend,) = struct.unpack_from("<I", blk, 508)
        if (m0, m1, mend) != (UF2_MAGIC_START0, UF2_MAGIC_START1, UF2_MAGIC_END):
            raise ValueError(f"{name} is not UF2 firmware (bad block {i}).")
        families.add(family if flags & UF2_FLAG_FAMILY else None)
        if total != blocks:
            raise ValueError(f"{name} is incomplete or damaged: it has {blocks} blocks and should have {total}.")
        numbers.add(number)
        addresses.append((addr, size))
    if families not in ({None}, {RP2040_FAMILY_ID}):
        fam = ", ".join("none" if f is None else f"0x{f:08X}" for f in sorted(families, key=lambda f: f or 0))
        if len(families) > 1:
            raise ValueError(f"{name} mixes firmware for different chips (families {fam}).")
        raise ValueError(f"{name} is firmware for another chip (family {fam}), not an RP2040.")
    if numbers != set(range(blocks)):
        raise ValueError(f"{name} is incomplete or damaged: some of its {blocks} blocks are missing.")
    if min(addresses)[0] != FLASH_START or any(a < FLASH_START or a + n > FLASH_END for a, n in addresses):
        raise ValueError(f"{name} is not firmware that starts from the trackball's flash memory.")
    return families.pop()


MAX_UF2_BYTES = 33 * 1024 * 1024  # a UF2 for all of the RP2040's 16 MB is twice that


def _read_uf2(path: Path) -> bytes:
    if Path(path).stat().st_size > MAX_UF2_BYTES:
        raise ValueError(f"{Path(path).name} is far too big to be firmware for a trackball.")
    return Path(path).read_bytes()


def inspect_uf2(path: Path) -> str:
    """Check that a file is complete UF2 firmware for an RP2040 and describe it.

    Raises ValueError with a readable reason otherwise (wrong file, damaged, another chip)."""
    data = _read_uf2(path)
    _uf2_family(data, Path(path).name)
    return f"{Path(path).name}: RP2040 UF2, {len(data) // 512} blocks ({len(data) // 1024} KiB)"


def _usb_products(image: bytes) -> set:
    """Ploopy product ids in the USB device descriptors of a firmware image. Only Ploopy's
    vendor id counts: the two bytes a descriptor starts with also turn up by chance."""
    import struct

    out, i = set(), image.find(b"\x12\x01")
    while 0 <= i <= len(image) - 18:
        vid, pid = struct.unpack_from("<HH", image, i + 8)
        if vid == PLOOPY_VID:
            out.add(pid)
        i = image.find(b"\x12\x01", i + 1)
    return out


@dataclass(frozen=True)
class FirmwareFile:
    """What Kloopy can tell about a firmware file. It catches mistakes; it can't prove a file safe."""

    path: Path
    about: str
    sha256: str
    recipe_id: Optional[int]  # None: not Kloopy firmware, or from before 2026-12-20
    fits: bool  # it names this trackball's USB id; False: it names none
    chip_known: bool
    built: str = ""  # "2026-12-26 23:43"; "": the file doesn't say


def check_firmware_file(path: Path, model: DeviceModel) -> FirmwareFile:
    """Look into a UF2 file before it is flashed to `model`. Raises ValueError for a file that
    can't be right: damaged, for another chip or for another trackball."""
    import hashlib

    from .devices import MODELS_BY_ID
    from .firmware_variants import uf2_built, uf2_payload, uf2_recipe_id

    path = Path(path)
    data = _read_uf2(path)
    family = _uf2_family(data, path.name)
    products = _usb_products(uf2_payload(data))
    if products and not products & set(model.pids):
        other = next((f"the {m.short_name}" for m in MODELS_BY_ID.values() if products & set(m.pids)),
                     "another Ploopy trackball")
        raise ValueError(f"{path.name} is firmware for {other}, not for the {model.short_name}.")
    return FirmwareFile(
        path, f"{path.name}: RP2040 UF2, {len(data) // 512} blocks ({len(data) // 1024} KiB)",
        hashlib.sha256(data).hexdigest(), uf2_recipe_id(data), bool(products), family is not None, uf2_built(data))


PREBUILT_DIR_NAME = "prebuilt"


def prebuilt_dir() -> Path:
    return REPO_DIR / "firmware" / PREBUILT_DIR_NAME


def prebuilt_uf2(model: DeviceModel, variant: Optional[str] = None) -> Optional[Path]:
    """The ready-made firmware for this model: firmware/prebuilt/<variant>/<file>, the default
    variant (variants.json) unless one is named. Files at the top of prebuilt/ (the layout
    before variants, possibly left over from an older install) are never used."""
    from .firmware_variants import variants_for  # late: it imports this module

    v = next((v for v in variants_for(model.model_id) if variant in (None, v.id)), None)
    if v is None or model.model_id not in CUSTOM_FW_KEYBOARDS:
        return None
    p = prebuilt_dir() / v.id / v.uf2_name(model.model_id)
    return p if p.is_file() else None


PREBUILT_SUMS = "SHA256SUMS"


def _prebuilt_root(uf2: Path) -> Optional[Path]:
    """The prebuilt/ folder a file sits in (directly, or in a variant folder below it)."""
    for folder in (uf2.parent, uf2.parent.parent):
        if folder.name == PREBUILT_DIR_NAME:
            return folder
    return None


def verify_prebuilt(uf2: Path, root: Optional[Path] = None) -> None:
    """Check a file from firmware/prebuilt/ against the SHA256SUMS at the top of prebuilt/
    (paths relative to it, e.g. "standard/kloopy-aplus-standard.uf2"; written with the files, see its
    README). Raises ValueError on a missing entry or a mismatch, and when Kloopy's own
    folder has no SHA256SUMS. Files outside a prebuilt folder, or in someone else's without
    SHA256SUMS, aren't checked; `root` names the folder for a
    set that isn't called prebuilt (CI's build output)."""
    import hashlib

    uf2 = Path(uf2)
    # a path with .. or a link in it can lead into the folder, too
    root = Path(root) if root is not None else _prebuilt_root(uf2) or _prebuilt_root(uf2.resolve())
    if root is None:
        return
    if not (root / PREBUILT_SUMS).is_file():
        if root.resolve() == prebuilt_dir().resolve():  # Kloopy ships the list with its files
            raise ValueError(f"{PREBUILT_SUMS} is missing next to Kloopy's ready-made firmware, so {uf2.name} "
                             "can't be checked. Install Kloopy again.")
        return
    expected = {}
    for line in (root / PREBUILT_SUMS).read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) == 2:
            expected[parts[1].lstrip("*")] = parts[0].lower()
    real, real_root = uf2.resolve(), root.resolve()
    if not real.is_relative_to(real_root):
        raise ValueError(f"{uf2.name} is really a file outside {root.name}, so it isn't one Kloopy shipped.")
    rel = real.relative_to(real_root).as_posix()
    want = expected.get(rel)
    if want is None:
        raise ValueError(f"{rel} is not listed in {PREBUILT_SUMS}; it may not be the file Kloopy shipped.")
    got = hashlib.sha256(uf2.read_bytes()).hexdigest()
    if got != want:
        raise ValueError(f"{rel} doesn't match its checksum in {PREBUILT_SUMS}: the file was changed.")


def prebuilt_origin(uf2: Path) -> str:
    """Where the ready-made firmware came from: the "Built by …" sentence of prebuilt/README.md."""
    root = _prebuilt_root(Path(uf2)) or Path(uf2).parent
    try:
        text = (root / "README.md").read_text(encoding="utf-8")
    except OSError:
        return ""
    for para in text.split("\n\n"):
        if para.strip().startswith("Built by"):
            return " ".join(para.split())
    return ""


# the first day on which firmware could report its build date (VAL_INFO bytes 26-29)
REPORTS_DATE_SINCE = "2026-12-25"


def prebuilt_date(model_id: str, variant_id: str) -> str:
    """The day the ready-made firmware was built ("2026-12-23"), or ""."""
    from .devices import MODELS_BY_ID

    model = MODELS_BY_ID.get(model_id)
    uf2 = prebuilt_uf2(model, variant_id) if model is not None else None
    m = re.search(r"\b(20\d\d-\d\d-\d\d)\b", prebuilt_origin(uf2)) if uf2 is not None else None
    return m.group(1) if m else ""


def build_tools_missing() -> Optional[str]:
    """None when firmware can be built here, else what is missing."""
    if resources.FROZEN:
        return "a source checkout with QMK; the installed app builds with GitHub Actions"
    missing =[t for t in ("bash", "make", "qmk", "arm-none-eabi-gcc") if shutil.which(t) is None]
    qmk_dir = Path(os.environ.get("QMK_DIR", APP_DIR.parent / "qmk_firmware"))
    if not qmk_dir.is_dir():
        missing.append(f"QMK tree ({qmk_dir})")
    return ", ".join(missing) if missing else None


def write_uf2(data: bytes, target: Path) -> Path:
    """Write firmware onto the bootloader drive; the RP2040 reboots when done."""
    size, written = len(data), 0
    dst = open(target, "wb")
    try:
        for i in range(0, size, 64 * 1024):
            written += dst.write(data[i:i + 64 * 1024])
        dst.flush()
        os.fsync(dst.fileno())
    except OSError:
        # The RP2040 reboots as soon as it has the last block, so the final flush/sync
        # can fail even though the firmware arrived. Only a short write is a real failure.
        if written < size:
            raise
    finally:
        try:
            dst.close()
        except OSError:
            if written < size:
                raise
    return target
