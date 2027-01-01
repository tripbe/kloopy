"""Everything a trackball says about itself, for the Trackball Info page. Only reads.

What it can't report is left out or called "not reported". Rows know what may leave the app: copied text
has no serial number, no name somebody gave, no file name of one's own and no path."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, List, Optional, Tuple

from . import custom_channel as cc
from . import firmware_log, trackball_names
from .devices import DeviceModel
from .hid_device import DeviceInfo, DeviceRejected, DiscoveredDevice, HidDeviceError

NOT_REPORTED = "not reported"
KLOOPY, TOO_NEW, OTHER = "kloopy", "too new", "other"  # whose firmware

# (attribute of LiveTelemetry or capability bit, what it means); LED ones only with an LED ring
FEATURES: Tuple[Tuple[object, str], ...] = (
    (cc.CAP_WHEELS, "scroll wheels set per layer"),
    (cc.CAP_GESTURES, "mouse gestures"),
    ("has_layer_gestures", "gestures per layer"),
    ("has_events", "gesture guide on the screen"),
    ("has_ball_keys", "gestures on / off, next flick, zoom with the ball"),
    ("has_pointer_extras", "separate vertical speed, steadier acceleration"),
    ("has_button_events", "tells the gesture guide about buttons"),
    ("has_button_end", "any button can end “Gestures on / off”"),
    (cc.CAP_HARDWARE, "DPI steps, Sniper, pointer acceleration, sensor angle"),
    (cc.CAP_EXTRAS, "Drag actions, task switcher, more ways to start drag scroll"),
    (cc.CAP_TAPHOLD, "Tap / Hold"),
    (cc.CAP_RUNTIME, "drag scroll and Sniper switched from the computer"),
    ("can_set_layer", "layer switched from the computer"),
    ("has_layer_step", "layer up / down, layer keys on the wheels"),
    ("has_more", "more settings memory"),
    ("has_modes", "drag scroll, drag action and zoom on / off"),
    ("has_long", "long flicks"),
    ("has_midi", "MIDI controls"),
    (cc.CAP_SYSINFO, "memory report"),
)
LED_FEATURES: Tuple[Tuple[object, str], ...] = (
    (cc.CAP_LEDS, "LED colours per layer"),
    ("has_led_fade", "LED fade"),
    ("has_led_pulse", "LED pulse"),
    ("has_layer_fx", "LED effect per layer"),
    ("has_led_ext", "LED colours for Sniper and Caps Lock, dimming"),
    ("has_dirs", "LED colour for each direction"),
)
BOOT = {"jump": "Kloopy can start it at once", "confirm": "starts after you hold a trackball button for 2 seconds",
        "off": "only by hand, no program can start it"}


@dataclass
class Reading:
    """What one trackball answered."""

    info: Optional[DeviceInfo] = None
    firmware: str = OTHER
    telemetry: Optional[cc.LiveTelemetry] = None
    sysinfo: Optional[cc.SysInfo] = None
    macros: Optional[Tuple[int, int, int, int]] = None  # bytes used, size, macros used, slots
    error: str = ""  # nothing, or not everything, could be read


@dataclass(frozen=True)
class Row:
    label: str
    value: str
    public: Optional[str] = None  # for copied text; None: the same, "": left out
    tip: str = ""
    used: Optional[Tuple[int, int]] = None  # of how much: drawn as a bar
    expert: bool = False


@dataclass
class Section:
    title: str
    rows: List[Row] = field(default_factory=list)


class Stopped(HidDeviceError):
    """Something else needs the trackball now."""


def macro_usage(dev) -> Optional[Tuple[int, int, int, int]]:
    size, count = dev.info.macro_buffer_size, dev.info.macro_count
    if not size or not count:
        return None
    slots = (bytes(dev.read_macros_raw(count)).split(b"\0") + [b""] * count)[:count]
    return sum(len(s) + 1 for s in slots), size, sum(1 for s in slots if s), count


def read(dev, macros: Callable[[object], Optional[tuple]] = macro_usage,
         stopped: Callable[[], bool] = lambda: False) -> Reading:
    """dev is connected. Only asks, never sets anything."""
    out = Reading(info=dev.info)

    def ask(cmd: int, *args: int) -> bytes:
        if stopped():
            raise Stopped("stopped")
        try:
            reply = dev.xfer(cmd, *args)
        except DeviceRejected:
            raise
        except Exception as exc:  # the client takes silence for "not Kloopy's firmware"
            failed.append(exc)
            raise
        if args[1:2] == (cc.VAL_INFO,) and bytes(reply[3:6]) == cc.CUSTOM_MAGIC:
            out.firmware = KLOOPY if reply[6] in cc.SUPPORTED_PROTOCOL_VERSIONS else TOO_NEW
        return reply

    failed: List[Exception] = []
    try:
        client = cc.CustomChannelClient(ask)
        out.telemetry = client.probe_telemetry()
        if failed:
            raise failed[0]
        try:
            out.sysinfo = client.read_sysinfo()
        except DeviceRejected:
            pass
        if stopped():
            raise Stopped("stopped")
        out.macros = macros(dev)
    except Stopped:
        raise
    except Exception:
        out.error = "It stopped answering, so some of this is missing."
        if out.telemetry is None:
            out.firmware = ""
    return out


def _bytes(n: int) -> str:
    return f"{n:,} bytes" if n < 10240 else f"{n / 1024:.0f} KB"


def _used(used: int, size: int) -> str:
    return f"{_bytes(used)} of {_bytes(size)} ({round(100 * used / size)} %)" if size else NOT_REPORTED


def running_for(ms: int) -> str:
    minutes = ms // 60000
    days, hours = minutes // 1440, minutes // 60 % 24
    parts = [f"{days} d"] * bool(days) + [f"{hours} h"] * bool(days or hours) + [f"{minutes % 60} min"]
    return " ".join(parts) if minutes else "less than a minute"


def features(tel: cc.LiveTelemetry) -> List[str]:
    listed = FEATURES + (LED_FEATURES if tel.has(cc.CAP_LEDS) else ())
    out = [text for what, text in listed if (tel.has(what) if isinstance(what, int) else getattr(tel, what))]
    if tel.build_flags is not None:
        out += [text for bit, text in ((1, "smooth scrolling"), (2, "button test"), (4, "N-key rollover"),
                                       (8, "debug console")) if tel.build_flags & bit]
    return out


def _trackball(model: DeviceModel, found: Optional[DiscoveredDevice]) -> Section:
    s = Section("Trackball")
    name = trackball_names.get(found.serial) if found is not None else ""
    if name:
        s.rows.append(Row("Your name for it", name, ""))
    s.rows.append(Row("Model", model.name))
    lo, hi = model.sensor_dpi_range
    s.rows.append(Row("Sensor", f"{model.sensor or NOT_REPORTED}, {lo} to {hi:,} DPI"))
    buttons = model.real_cols - (2 if model.has_wheels else 0)  # the wheels' own buttons are cells too
    s.rows.append(Row("Buttons", str(buttons)))
    s.rows.append(Row("Scroll wheels", "2, both can be pressed" if model.has_wheels else
                      "1" if model.has_encoder_wheel else "none"))
    s.rows.append(Row("LED ring", "yes" if model.has_leds else "no"))
    s.rows.append(Row("Support in Kloopy", "experimental: not tested on a real one yet" if model.experimental else
                      "tested on a real one"))
    return s


def _usb(found: DiscoveredDevice) -> Section:
    s = Section("USB", [Row("Product name", found.hid_name or NOT_REPORTED),
                        Row("Vendor / product ID", f"{found.vid:04X} / {found.pid:04X}")])
    if found.usb_port:
        s.rows.append(Row("Port", found.usb_port))
    s.rows.append(Row("Serial number", f"ends in {found.short_serial}" if found.short_serial else NOT_REPORTED,
                      "" if found.short_serial else None))
    return s


def build_name(model_id: str, rid: Optional[int]) -> str:
    return _build(model_id, rid).value


def _build(model_id: str, rid: Optional[int]) -> Row:
    from .firmware_manager import find_by_recipe_id
    from .firmware_variants import variant_for_recipe_id

    if not rid:
        return Row("Build", "it doesn't say which")
    variant = variant_for_recipe_id(model_id, rid)
    if variant is not None:
        return Row("Build", f"{variant.name} (ready-made, recipe {rid:08x})")
    public = f"custom build (recipe {rid:08x})"
    entry = find_by_recipe_id(model_id, rid)
    name = entry.recipe.name if entry is not None and entry.recipe is not None else ""
    return Row("Build", f"“{name}”, {public}" if name else public, public)


def _firmware(model: DeviceModel, found: Optional[DiscoveredDevice], r: Reading) -> Section:
    tel, s = r.telemetry, Section("Firmware")
    s.rows.append(Row("Firmware", {
        KLOOPY: "Kloopy's", TOO_NEW: "Kloopy's, but newer than this Kloopy can read",
        OTHER: "not Kloopy's: Ploopy's own or another one"}.get(r.firmware, "could not be read")))
    if tel is not None:
        s.rows.append(_build(model.model_id, tel.recipe_id))
        s.rows.append(Row("Built on", f"{tel.build_date} {tel.build_time}".strip() or NOT_REPORTED))
    if found is not None and r.firmware:
        there = firmware_log.installed(model.model_id, found.serial, tel)
        last = there.flashed
        if last is not None and there.status == firmware_log.OTHER:
            s.rows.append(Row("Flashed", f"by Kloopy on {last.when}, by something else since then",
                              "by something else than this Kloopy"))
        elif last is not None:
            own = last.source != firmware_log.READY
            sure = "" if there.status == firmware_log.SURE else "probably still the one "
            s.rows.append(Row("Flashed", f"{sure}by Kloopy on {last.when}"))
            s.rows.append(Row("File", last.file, "a file of one's own" if own else None))
    if tel is not None:
        s.rows.append(Row("Kloopy protocol", f"version {tel.protocol_version}"))
    if r.info is not None:
        s.rows.append(Row("VIA protocol", f"version {r.info.protocol_version}"))
    if tel is not None:
        s.rows.append(Row("Flashing mode", BOOT[tel.boot_mode]))
        s.rows.append(Row("Features", "\n".join(features(tel)) or NOT_REPORTED))
    return s


def _memory(r: Reading) -> Section:
    s, sysinfo = Section("Memory"), r.sysinfo
    s.rows.append(Row("Layers", str(r.info.layer_count)))
    if r.macros is not None and r.macros[1]:
        used, size, slots, count = r.macros
        s.rows.append(Row("Macros", f"{_used(used, size)}, {slots} of {count} macros", used=(used, size)))
    elif r.info.macro_count:
        s.rows.append(Row("Macros", f"room for {r.info.macro_count}, {_bytes(r.info.macro_buffer_size)}"))
    else:
        s.rows.append(Row("Macros", NOT_REPORTED))
    if sysinfo is None:
        s.rows.append(Row("Settings", NOT_REPORTED))
        s.rows.append(Row("RAM and stacks", NOT_REPORTED, expert=True))
        return s
    most = "The most it ever held since the trackball started. Close to full: something uses too much of it."
    for label, used, size, tip, expert in (
            ("Settings", sysinfo.settings_used, sysinfo.settings_size,
             "How much of the room this firmware needs. It doesn't fill up.", False),
            ("RAM, always in use", sysinfo.ram_total - sysinfo.ram_free, sysinfo.ram_total, "", True),
            ("Main stack, at most", sysinfo.main_stack_size - sysinfo.main_stack_free, sysinfo.main_stack_size, most, True),
            ("Interrupt stack, at most", sysinfo.irq_stack_size - sysinfo.irq_stack_free, sysinfo.irq_stack_size, most, True)):
        s.rows.append(Row(label, _used(used, size), tip=tip, used=(used, size) if size else None, expert=expert))
    return s


def _now(r: Reading) -> Section:
    tel, s = r.telemetry, Section("When it was read")
    if tel is not None:
        s.rows.append(Row("Active layer", str(tel.active_layer)))
        s.rows.append(Row("Pointer speed", f"{tel.current_cpi:,} DPI"))
        on = [text for is_on, text in ((tel.drag_scroll_active, "drag scroll"), (tel.sniper_active, "Sniper")) if is_on]
        s.rows.append(Row("Switched on", ", ".join(on) or "neither drag scroll nor Sniper"))
    if r.sysinfo is not None:
        s.rows.append(Row("Running for", running_for(r.sysinfo.uptime_ms),
                          tip="Since it was plugged in or restarted. The trackball counts to 49 days, then starts again."))
    return s


def sections(model: DeviceModel, found: Optional[DiscoveredDevice], r: Optional[Reading]) -> List[Section]:
    """found: None for the simulated trackball. r: None while nothing has been read."""
    out = [_trackball(model, found)]
    if found is not None:
        out.append(_usb(found))
    if r is not None and r.info is not None:
        out = [_memory(r), *out, _firmware(model, found, r), _now(r)]
    return [s for s in out if s.rows]


def as_text(parts: List[Section]) -> str:
    """For a bug report."""
    out = []
    for s in parts:
        rows = [(row.label, row.value if row.public is None else row.public) for row in s.rows]
        rows = [(label, value) for label, value in rows if value]
        if rows:
            out.append(s.title + "\n" + "\n".join(f"  {label}: {'; '.join(v.splitlines())}" for label, v in rows))
    return "\n\n".join(out) + "\n"
