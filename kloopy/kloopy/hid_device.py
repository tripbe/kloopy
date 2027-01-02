"""VIA Raw HID access to Ploopy trackballs (A+, Nano 2, Adept).

Two transports carry the same 32-byte VIA packets:

- hidraw: Linux /dev/hidraw* nodes, pure Python, no dependencies (the Linux default).
- hidapi: the cross-platform hidapi library (``pip install hidapi``), used on Windows and
  macOS. Linux can use it too: set KLOOPY_HID_BACKEND=hidapi.
"""

from __future__ import annotations

from dataclasses import dataclass
import glob
import os
import re
import select
import time
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from . import midi_controls
from .midi_controls import KNOB, MidiControl, MidiControls
from .custom_channel import (
    BALL_DRAG_SCROLL,
    BALL_KNOB,
    CAP5_BALL_KNOBS,
    CAP5_KNOB_WHEELS,
    CAP5_MIDI,
    BOOT_ARMED,
    BOOT_CONFIRMED,
    BOOT_DISABLED,
    BOOT_HOLDING,
    BOOT_IDLE,
    BOOT_TIMED_OUT,
    CAP2_BOOT_CONFIRM,
    CAP2_BOOT_JUMP,
    CAP2_EVENTS,
    CAP2_LAYER_GESTURES,
    CAP2_LED_FADE,
    CAP2_LED_PULSE,
    CAP2_SET_LAYER,
    CAP2_VALID,
    CAP3_BALL_KEYS,
    CAP3_DIRS,
    CAP3_LAYER_FX,
    CAP3_LAYER_STEP,
    CAP3_LED_EXT,
    CAP3_MODES,
    CAP3_MORE,
    CAP3_VALID,
    CAP4_BUTTON_ENDS_GESTURES,
    CAP4_BUTTON_EVENTS,
    CAP4_POINTER,
    CAP4_TERMINAL,
    EVT_BUTTON,
    CustomFwConfig,
    CMD_CUSTOM_GET_VALUE,
    CMD_CUSTOM_SAVE,
    CMD_CUSTOM_SET_VALUE,
    CUSTOM_MAGIC,
    EVT_GESTURE_AUTO,
    EVT_BALL_MODE,
    EVT_GESTURE_END,
    EVT_GESTURE_MOVE,
    EVT_GESTURE_START,
    EVT_LAYER,
    EVT_MARKER,
    EVT_MAX_LEASE_S,
    GESTURE_NONE,
    PLOOPY_CUSTOM_CHANNEL,
    RT_ACTION_ON,
    RT_ACTION_TOGGLE,
    RT_TARGET_DRAG_SCROLL,
    RT_TARGET_GESTURES,
    RT_TARGET_LAYER,
    RT_TARGET_SNIPER,
    SAVE_OP_BOOTLOADER,
    SAVE_OP_COMMIT,
    SAVE_OP_RELOAD,
    SAVE_OP_RESET_DEFAULTS,
    VAL_HARDWARE,
    VAL_EVENTS,
    VAL_INFO,
    VAL_RUNTIME,
    VAL_SYSINFO,
    LONG_DEFAULT,
    LONG_SETTINGS,
    RT_TARGET_BALL_MODE,
    VAL_CAPS,
    VAL_LONG,
    VAL_MIDI,
    VAL_MORE,
    VAL_TAPHOLD,
    VAL_TERMINAL,
    TERMINAL_MAX_LEASE_S,
    EVT_HELD_BACK,
    VAL_WHEEL_LAYER,
    is_event_report,
)
from .devices import (
    ALL_MODELS,
    DeviceModel,
    LAYER_GESTURE_MODELS,
    MODEL_APLUS,
    MODELS_BY_ID,
    PLOOPY_VID,
    model_for_usb,
    with_gesture_cells,
)
from . import key_layouts, platform_support
from .keyboard_layouts import US, meant_code, meant_keymap, stored_code

RAW_USAGE_PAGE = 0xFF60  # QMK raw HID interface
RAW_USAGE = 0x61

APLUS_PID = 0x81DB
APLUS_ROWS = 1
APLUS_COLS = 8
RAW_REPORT_SIZE = 32

# VIA protocol command IDs
CMD_GET_PROTOCOL_VERSION = 0x01
CMD_GET_KEYBOARD_VALUE = 0x02
CMD_DYNAMIC_KEYMAP_GET_KEYCODE = 0x04
CMD_DYNAMIC_KEYMAP_SET_KEYCODE = 0x05
CMD_DYNAMIC_KEYMAP_RESET = 0x06
CMD_EEPROM_RESET = 0x0A
# 0x0B (id_bootloader_jump) is reserved by VIA but not handled by this QMK version,
# so the bootloader jump goes through custom channel 0x50 instead (custom firmware only).
CMD_MACRO_GET_COUNT = 0x0C
CMD_MACRO_GET_BUFFER_SIZE = 0x0D
CMD_MACRO_GET_BUFFER = 0x0E
CMD_MACRO_SET_BUFFER = 0x0F
MACRO_CHUNK = 28
CMD_DYNAMIC_KEYMAP_GET_LAYER_COUNT = 0x11
CMD_DYNAMIC_KEYMAP_GET_BUFFER = 0x12

# Keyboard value subcommands
VAL_UPTIME = 0x01
VAL_SWITCH_MATRIX_STATE = 0x03

# Which reply belongs to which request. A VIA reply is the request buffer with the answer
# written in: byte 0 stays the command id (0xFF = id_unhandled) and these leading
# argument bytes come back unchanged (QMK's via.c; ploopy_kde.c never writes data[1..2]).
ID_UNHANDLED = 0xFF
REPLY_ECHO_BYTES: Dict[int, int] = {
    CMD_GET_KEYBOARD_VALUE: 1,  # value id
    CMD_DYNAMIC_KEYMAP_GET_KEYCODE: 3,  # layer, row, col
    CMD_DYNAMIC_KEYMAP_SET_KEYCODE: 3,
    CMD_CUSTOM_SET_VALUE: 2,  # channel, value id (or save op)
    CMD_CUSTOM_GET_VALUE: 2,
    CMD_CUSTOM_SAVE: 2,
    CMD_MACRO_GET_BUFFER: 3,  # offset hi, offset lo, size
    CMD_MACRO_SET_BUFFER: 3,
    CMD_DYNAMIC_KEYMAP_GET_BUFFER: 3,
}
# These custom values are asked for by layer or slot, which comes back as well (not so for others: the
# firmware may limit the byte there).
INDEXED_VALUES = (0x11, 0x52, 0x53, 0x70)  # custom_channel's VAL_WHEEL_LAYER, VAL_LONG, VAL_MIDI, VAL_TAPHOLD
REPLY_OK, REPLY_REJECTED, REPLY_FOREIGN = "ok", "rejected", "foreign"

def reply_verdict(cmd: int, args: Tuple[int, ...], resp: bytes) -> str:
    """Is resp the reply to the request (cmd, *args), its refusal, or someone else's?

    Foreign reports are other programs' replies (every handle on the trackball receives
    every report) and firmware event reports; the caller skips them and keeps reading.
    A bare 0xFF counts as a refusal only when the echoed arguments match: for commands
    without an echo (protocol version, layer and macro counts, which VIA always handles)
    an 0xFF can't be told apart from another program's and is skipped."""
    if not resp:
        return REPLY_FOREIGN
    n = REPLY_ECHO_BYTES.get(cmd, 0)
    if cmd in (CMD_CUSTOM_GET_VALUE, CMD_CUSTOM_SET_VALUE) and args[:1] == (PLOOPY_CUSTOM_CHANNEL,) \
            and len(args) > 2 and args[1] in INDEXED_VALUES:
        n = 3
    echo_ok = bytes(resp[1:1 + n]) == bytes((list(args) + [0] * n)[:n])
    if resp[0] == cmd:
        return REPLY_OK if echo_ok else REPLY_FOREIGN
    if resp[0] == ID_UNHANDLED and n and echo_ok:
        return REPLY_REJECTED
    return REPLY_FOREIGN

_HID_ID_RE = re.compile(r"HID_ID=[0-9A-F]+:([0-9A-F]+):([0-9A-F]+)", re.IGNORECASE)
_HID_NAME_RE = re.compile(r"HID_NAME=(.+)")


class HidDeviceError(RuntimeError):
    """Raised when communication with a Ploopy trackball fails."""


class DeviceRejected(HidDeviceError):
    """The trackball answered that it doesn't know or accept this command."""


@dataclass(frozen=True)
class DiscoveredDevice:
    path: str
    model: DeviceModel
    hid_name: str
    vid: int
    pid: int
    serial: str = ""  # unique per trackball (the RP2040's flash ID); stays on this computer
    usb_port: str = ""  # Linux: "3-1.1" = bus 3, port 1, then port 1 of the hub there; "": not known

    @property
    def short_serial(self) -> str:
        """Enough to tell two apart on screen. Neither this nor the whole number goes into logs or files."""
        return self.serial[:16][-4:]  # QMK reports 16 bytes, an RP2040 has 8: the rest is alike on all


@dataclass(frozen=True)
class DeviceInfo:
    path: str
    name: str
    model: DeviceModel
    protocol_version: int
    layer_count: int
    macro_count: int
    macro_buffer_size: int


def hid_backend() -> str:
    """'hidraw' or 'hidapi': KLOOPY_HID_BACKEND wins, else hidraw on Linux, hidapi elsewhere."""
    forced = os.environ.get("KLOOPY_HID_BACKEND", "").strip().lower()
    if forced in ("hidraw", "hidapi"):
        return forced
    return "hidraw" if platform_support.IS_LINUX else "hidapi"


def list_connected_ploopy_devices() -> List[DiscoveredDevice]:
    """Discover all connected Ploopy trackballs exposing a VIA Raw HID interface."""
    if hid_backend() == "hidapi":
        return _list_hidapi()
    return _list_hidraw()


def _usb_port(sysfs_path: str) -> str:
    """".../usb3/3-1/3-1.1/3-1.1:1.1/0003:..." -> "3-1.1"."""
    m = re.search(r"/(\d+-[\d.]+):\d+\.\d+/", sysfs_path)
    return m.group(1) if m else ""


def _list_hidraw() -> List[DiscoveredDevice]:
    found: List[DiscoveredDevice] = []
    for sys_dir in sorted(glob.glob("/sys/class/hidraw/hidraw*")):
        uevent_path = os.path.join(sys_dir, "device", "uevent")
        desc_path = os.path.join(sys_dir, "device", "report_descriptor")
        try:
            with open(uevent_path, "r", encoding="utf-8", errors="ignore") as f:
                uevent = f.read()
            m = _HID_ID_RE.search(uevent)
            if not m:
                continue
            vid = int(m.group(1), 16)
            pid = int(m.group(2), 16)
            model = model_for_usb(vid, pid)
            if model is None:
                continue
            with open(desc_path, "rb") as f:
                desc = f.read()
        except OSError:
            continue

        # Standard QMK Raw HID descriptor: Usage Page (0xFF60) = 06 60 FF, Usage (0x61) = 09 61
        if b"\x06\x60\xff" in desc and b"\x09\x61" in desc:
            name_m = _HID_NAME_RE.search(uevent)
            hid_name = name_m.group(1).strip() if name_m else model.name
            uniq_m = re.search(r"^HID_UNIQ=(.+)$", uevent, re.M)
            found.append(
                DiscoveredDevice(
                    path=os.path.join("/dev", os.path.basename(sys_dir)),
                    model=model,
                    hid_name=hid_name,
                    vid=vid,
                    pid=pid,
                    serial=uniq_m.group(1).strip() if uniq_m else "",
                    usb_port=_usb_port(os.path.realpath(os.path.join(sys_dir, "device"))),
                )
            )
    return found


def _hid_module():
    """The hidapi binding. On Linux, pip's ``hidapi`` defaults to its libusb backend, which
    reports no usage page; its ``hidraw`` module (same API) is the one that does."""
    if platform_support.IS_LINUX:
        try:
            import hidraw  # type: ignore[import-not-found]

            return hidraw
        except Exception:
            pass
    try:
        import hid  # type: ignore[import-not-found]
    except Exception as exc:  # ImportError, or a missing shared library
        raise HidDeviceError(
            "The hidapi Python package is needed to talk to the trackball on this system: "
            "pip install hidapi"
        ) from exc
    if platform_support.IS_MACOS:
        _share_devices_on_macos(hid)
    return hid


_macos_shared = False


def _share_devices_on_macos(hid) -> bool:
    """hidapi opens devices exclusively on macOS (hid_init switches it on). Then a second
    connection to the same trackball fails with "open failed": after a flash, the main window
    had reconnected and the flash window could not restore the button map. Switch it off once,
    after hid_init, in the library the binding has loaded. Returns whether that worked."""
    global _macos_shared
    if _macos_shared:
        return True
    path = getattr(hid, "__file__", None)
    if not path:
        return False
    try:
        import ctypes

        lib = ctypes.CDLL(path)  # the binding's own, already loaded hidapi
        lib.hid_init()  # does nothing if already initialised; must come first
        lib.hid_darwin_set_open_exclusive(0)
        _macos_shared = True
    except (OSError, AttributeError):
        return False  # another binding or an old hidapi: keep its default
    return True


def _list_hidapi() -> List[DiscoveredDevice]:
    hid = _hid_module()
    found: List[DiscoveredDevice] = []
    seen = set()
    for d in hid.enumerate(PLOOPY_VID, 0):
        vid, pid = d.get("vendor_id", 0), d.get("product_id", 0)
        model = model_for_usb(vid, pid)
        if model is None:
            continue
        if d.get("usage_page") != RAW_USAGE_PAGE or d.get("usage") != RAW_USAGE:
            continue
        raw_path = d.get("path") or b""
        path = raw_path.decode("latin-1") if isinstance(raw_path, bytes) else str(raw_path)
        if path in seen:
            continue
        seen.add(path)
        found.append(
            DiscoveredDevice(
                path=path,
                model=model,
                hid_name=(d.get("product_string") or model.name).strip(),
                vid=vid,
                pid=pid,
                serial=(d.get("serial_number") or "").strip(),
            )
        )
    found.sort(key=lambda x: (x.model.model_id, x.path))
    return found


class _HidrawTransport:
    """Linux /dev/hidraw node opened directly."""

    def __init__(self, path: str) -> None:
        try:
            self._fd: Optional[int] = os.open(path, os.O_RDWR | os.O_NONBLOCK)
        except PermissionError as exc:
            raise HidDeviceError(platform_support.permission_hint(path)) from exc
        except OSError as exc:
            raise HidDeviceError(f"Failed to open {path}: {exc}") from exc

    def write(self, payload: bytes) -> int:
        return os.write(self._fd, payload)

    can_wake = True  # read() can be woken early through a pipe

    def read(self, timeout_s: float, wake_fd: Optional[int] = None) -> Optional[bytes]:
        fds = [self._fd] if wake_fd is None else [self._fd, wake_fd]
        ready, _, _ = select.select(fds, [], [], timeout_s)
        if self._fd not in ready:
            return None
        return os.read(self._fd, 64)

    def drain(self) -> None:
        while True:
            r, _, _ = select.select([self._fd], [], [], 0.0)
            if not r:
                break
            try:
                os.read(self._fd, 64)
            except (BlockingIOError, OSError):
                break

    def close(self) -> None:
        if self._fd is not None:
            try:
                os.close(self._fd)
            except OSError:
                pass
            self._fd = None


class _HidapiTransport:
    """hidapi device. Works with both Python bindings: ``hidapi`` (hid.device, bundles the
    library in its Windows/macOS wheels) and ``hid`` (hid.Device, needs libhidapi)."""

    def __init__(self, path: str) -> None:
        hid = _hid_module()
        raw = path.encode("latin-1")
        try:
            if hasattr(hid, "device"):  # cython-hidapi
                self._dev = hid.device()
                self._dev.open_path(raw)
                # Its read(n, 0) calls hid_read, which blocks forever unless the device
                # is non-blocking. Timed reads (hid_read_timeout) are unaffected.
                self._dev.set_nonblocking(1)
                self._cython = True
            else:  # ctypes binding: read(n, 0) is already a non-blocking hid_read_timeout
                self._dev = hid.Device(path=raw)
                self._cython = False
        except Exception as exc:
            msg = str(exc).lower()
            # hidapi's Python package gives no reason, only "open failed"
            if any(word in msg for word in ("permission", "access", "denied", "open failed")):
                raise HidDeviceError(platform_support.permission_hint(path)) from exc
            raise HidDeviceError(f"Failed to open {path}: {exc}") from exc

    def write(self, payload: bytes) -> int:
        try:
            n = self._dev.write(list(payload) if self._cython else bytes(payload))
        except Exception as exc:
            raise OSError(str(exc)) from exc
        if n is None or n < 0:
            raise OSError("hidapi write failed")
        return n

    def _read(self, timeout_ms: int) -> bytes:
        try:
            data = self._dev.read(64, timeout_ms)
        except Exception as exc:
            raise OSError(str(exc)) from exc
        return bytes(data or b"")

    can_wake = False  # hidapi has no way to interrupt a read: keep its timeouts short

    def read(self, timeout_s: float, wake_fd: Optional[int] = None) -> Optional[bytes]:
        return self._read(max(1, int(timeout_s * 1000))) or None

    def drain(self) -> None:
        for _ in range(64):
            try:
                if not self._read(0):
                    break
            except OSError:
                break

    def close(self) -> None:
        try:
            self._dev.close()
        except Exception:
            pass


def _open_transport(path: str):
    if hid_backend() == "hidapi":
        return _HidapiTransport(path)
    return _HidrawTransport(path)


def _moved_device(path: str, model: DeviceModel, serial: str = "") -> Optional[DiscoveredDevice]:
    """The trackball's present entry; None: unknown, so try the saved path.

    With `serial` (it was connected before) only that very trackball counts, wherever it is now:
    a path can be gone, or on Linux belong to another trackball by now. Raises HidDeviceError if
    only others of its model are there. Without it, or if none reports a serial number:

    macOS gives a device a new path ("DevSrvsID:<n>") every time it re-enumerates, so
    after a flash the saved path points nowhere (GitHub issue #20). If exactly one
    trackball of the same model is plugged in, that is the one; with several, don't guess."""
    try:
        discovered = list_connected_ploopy_devices()
    except Exception:  # enumeration trouble: keep the saved path, connect reports it
        return None
    same = [d for d in discovered if d.model.model_id == model.model_id]
    if serial:
        own = next((d for d in same if d.serial == serial), None)
        if own is not None:
            return own
        same = [d for d in same if not d.serial]
        if not same and any(d.model.model_id == model.model_id for d in discovered):
            raise HidDeviceError(f"This {model.short_name} isn't connected; another one is. "
                                 "Use “Find trackballs” to switch to it.")
    here = next((d for d in same if d.path == path), None)
    if here is None and len(same) != 1 and any(d.path == path for d in discovered):
        raise HidDeviceError(f"The {model.short_name} isn't connected; another trackball is in its place. "
                             "Use “Find trackballs” to switch to it.")
    return here or (same[0] if len(same) == 1 else None)


on_write: Optional[Callable[[], None]] = None  # called after each command that stores something, in its thread


def is_write(cmd: int, args: Sequence[int]) -> bool:
    """Does this command change what the trackball has stored or shows of it: the button map, macros and
    Kloopy's settings, but not live switches (drag scroll on, go to layer 2) or the bootloader."""
    if cmd == CMD_CUSTOM_SET_VALUE:
        return len(args) < 2 or args[1] != VAL_RUNTIME
    if cmd == CMD_CUSTOM_SAVE:
        return len(args) < 2 or args[1] != SAVE_OP_BOOTLOADER
    return cmd in (CMD_DYNAMIC_KEYMAP_SET_KEYCODE, CMD_DYNAMIC_KEYMAP_RESET, CMD_EEPROM_RESET, CMD_MACRO_SET_BUFFER)


class PloopyDevice:
    """Direct VIA Raw HID interface to any supported Ploopy trackball (A+ or Adept)."""

    def __init__(
        self,
        device_path: Optional[str] = None,
        model: DeviceModel = MODEL_APLUS,
        timeout_s: float = 1.0,
        serial: str = "",
    ) -> None:
        self.device_path = device_path
        self.model = model
        self.timeout_s = timeout_s
        self._t = None  # _HidrawTransport or _HidapiTransport while connected
        self.info: Optional[DeviceInfo] = None
        self.key_layout = US  # the computer's keyboard; keys are translated when read and written (key_layouts.py)
        self._serial = serial  # of the trackball it is for, "" = any; never shown or logged
        # Gesture event reports (custom_channel.EVT_*) that arrive while waiting for a reply
        # go here instead of being taken for the reply; None drops them.
        self.on_event: Optional[Callable[[bytes], None]] = None

    @property
    def connected(self) -> bool:
        return self._t is not None

    def connect(self) -> DeviceInfo:
        self.close()
        path = self.device_path
        hid_name = self.model.name
        serial = self._serial

        if path:
            moved = _moved_device(path, self.model, serial)
            if moved is not None:
                path, hid_name, serial = moved.path, moved.hid_name, moved.serial or serial

        if not path:
            discovered = list_connected_ploopy_devices()
            # Prefer a connected device matching the requested model; else first Ploopy found
            match = next((d for d in discovered if d.model.model_id == self.model.model_id), None)
            if match is None and discovered:
                match = discovered[0]
            if match is not None:
                path, serial = match.path, match.serial
                self.model = match.model
                hid_name = match.hid_name

        if not path:
            supported = ", ".join(m.short_name for m in ALL_MODELS)
            raise HidDeviceError(
                f"No supported Ploopy VIA device found ({supported}). Make sure it is plugged in."
            )
        self._t = _open_transport(path)

        self.device_path, self._serial = path, serial
        self.key_layout = key_layouts.get(serial)
        try:
            ver_resp = self._ask(CMD_GET_PROTOCOL_VERSION)
            protocol_version = (ver_resp[1] << 8) | ver_resp[2]

            layer_resp = self._ask(CMD_DYNAMIC_KEYMAP_GET_LAYER_COUNT)
            layer_count = layer_resp[1] or self.model.default_layer_count
            self.model = self._detect_gesture_cells(MODELS_BY_ID.get(self.model.model_id, self.model))

            macro_count = 0
            macro_buf = 0
            try:
                mc_resp = self._ask(CMD_MACRO_GET_COUNT)
                mb_resp = self._ask(CMD_MACRO_GET_BUFFER_SIZE)
                macro_count, macro_buf = mc_resp[1], (mb_resp[1] << 8) | mb_resp[2]
            except DeviceRejected:
                pass

            self.info = DeviceInfo(
                path=path,
                name=hid_name or self.model.name,
                model=self.model,
                protocol_version=protocol_version,
                layer_count=layer_count,
                macro_count=macro_count,
                macro_buffer_size=macro_buf,
            )
            return self.info
        except Exception:
            self.close()
            raise

    def _detect_gesture_cells(self, base: DeviceModel) -> DeviceModel:
        """The model with its 8 gesture cells when the trackball runs the experimental
        "gestures per layer" firmware (CAP2_LAYER_GESTURES): its button map is wider."""
        if base.model_id not in LAYER_GESTURE_MODELS:
            return base
        try:
            r = self._ask(CMD_CUSTOM_GET_VALUE, PLOOPY_CUSTOM_CHANNEL, VAL_INFO)
        except DeviceRejected:  # Ploopy's own firmware
            return base
        if (len(r) >= 26 and bytes(r[3:6]) == CUSTOM_MAGIC and r[24] & CAP2_VALID
                and r[24] & CAP2_LAYER_GESTURES):
            return with_gesture_cells(base)
        return base

    def close(self) -> None:
        if self._t is not None:
            self._t.close()
            self._t = None
        self.info = None

    def _clear_waiting(self) -> None:
        """Before a command: drop what is waiting, but not the event reports somebody listens for."""
        if self.on_event is None:
            self._t.drain()
            return
        for _ in range(64):
            try:
                r = self._t.read(0.0)
            except OSError:  # the write that follows says so
                return
            if not r:
                return
            if is_event_report(r):
                self.on_event(bytes(r))

    def _xfer(self, cmd: int, *args: int) -> bytes:
        if self._t is None:
            raise HidDeviceError(f"Not connected to {self.model.name}")
        if len(args) > RAW_REPORT_SIZE - 1:
            raise ValueError("Payload exceeds 32-byte Raw HID report")

        self._clear_waiting()
        # Leading 0x00 is the report ID for unnumbered reports (hidraw and hidapi alike)
        payload = bytes([0x00, cmd, *args]) + bytes(RAW_REPORT_SIZE - 1 - len(args))
        try:
            written = self._t.write(payload)
        except OSError as exc:
            self.close()
            raise HidDeviceError(f"HID write failed: {exc}") from exc
        if written != len(payload):
            raise HidDeviceError(f"Short HID write: {written}/{len(payload)}")

        # Another program on the same trackball (Kloopy and kloopy --check, or the HUD) gets
        # our replies and we get its: Windows and macOS give every open handle every report,
        # hidraw does the same for every open file. Take only the reply to this request and
        # skip the rest (other programs' replies, firmware event reports) until the deadline.
        deadline = time.monotonic() + self.timeout_s
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                raise HidDeviceError(f"Timed out waiting for VIA response to cmd 0x{cmd:02X}")
            try:
                resp = self._t.read(left)
            except OSError as exc:
                self.close()
                raise HidDeviceError(f"HID read failed: {exc}") from exc
            if resp is None:
                continue
            if is_event_report(resp):
                # Firmware push events go to whoever listens (the HUD), even mid-command
                handler = getattr(self, "on_event", None)
                if handler is not None:
                    handler(bytes(resp))
                continue
            verdict = reply_verdict(cmd, args, resp)
            if verdict == REPLY_OK:
                if on_write is not None and is_write(cmd, args):
                    on_write()
                return resp
            if verdict == REPLY_REJECTED:
                raise DeviceRejected(f"Device rejected VIA command 0x{cmd:02X}")

    def xfer(self, cmd: int, *args: int) -> bytes:
        """Send a raw 32-byte VIA command and return the 32-byte response."""
        return self._xfer(cmd, *args)

    def _ask(self, cmd: int, *args: int) -> bytes:
        """What the trackball is and has, while connecting: a lost answer is asked for once more, as it
        must not be taken for "it doesn't have that"."""
        try:
            return self._xfer(cmd, *args)
        except DeviceRejected:
            raise
        except HidDeviceError:
            if not self.connected:
                raise
            return self._xfer(cmd, *args)

    def read_event(self) -> Optional[bytes]:
        """Next gesture event report waiting on the interface, or None (doesn't wait).
        Anything else read here (a late reply) is dropped."""
        if self._t is None:
            raise HidDeviceError(f"Not connected to {self.model.name}")
        while True:
            try:
                r = self._t.read(0.0)
            except OSError as exc:
                self.close()
                raise HidDeviceError(f"HID read failed: {exc}") from exc
            if not r:
                return None
            if is_event_report(r):
                return bytes(r)

    HIDAPI_WAIT_MAX_S = 2.0  # hidapi reads can't be woken: the longest a stop request waits

    @property
    def can_wake(self) -> bool:
        return bool(getattr(self._t, "can_wake", False))

    def wait_event(self, timeout_s: float, wake_fd: Optional[int] = None) -> Optional[bytes]:
        """Wait up to timeout_s for the next gesture event report (the on-screen guide's
        reader thread). Returns early when wake_fd becomes readable (hidraw only); with
        hidapi the wait is capped at HIDAPI_WAIT_MAX_S. Other programs' replies are dropped.
        Call it only from the thread that owns the device."""
        if self._t is None:
            raise HidDeviceError(f"Not connected to {self.model.name}")
        if not self.can_wake:
            timeout_s = min(timeout_s, self.HIDAPI_WAIT_MAX_S)
        try:
            r = self._t.read(timeout_s, wake_fd)
        except OSError as exc:
            self.close()
            raise HidDeviceError(f"HID read failed: {exc}") from exc
        return bytes(r) if r and is_event_report(r) else None

    def jump_to_bootloader(self, close: bool = True) -> None:
        """Reboot into the RP2040 UF2 bootloader (requires the custom KDE firmware).

        Stock QMK VIA does not implement a bootloader command; the custom firmware
        acknowledges SAVE_OP_BOOTLOADER on channel 0x50 and jumps ~50 ms later.
        Raises HidDeviceError if the firmware does not acknowledge the request.
        """
        self._xfer(CMD_CUSTOM_SAVE, PLOOPY_CUSTOM_CHANNEL, SAVE_OP_BOOTLOADER)
        if close:  # firmware with the guard stays connected until the hold confirms it
            self.close()

    def get_keycode(self, layer: int, col: int, row: int = 0) -> int:
        resp = self._xfer(CMD_DYNAMIC_KEYMAP_GET_KEYCODE, layer, row, col)
        return meant_code((resp[4] << 8) | resp[5], self.key_layout)

    def set_keycode(self, layer: int, col: int, keycode: int, row: int = 0) -> None:
        keycode = stored_code(keycode, self.key_layout)
        hi = (keycode >> 8) & 0xFF
        lo = keycode & 0xFF
        self._xfer(CMD_DYNAMIC_KEYMAP_SET_KEYCODE, layer, row, col, hi, lo)

    def get_keymap(self) -> List[List[int]]:
        n_layers = self.info.layer_count if self.info else self.model.default_layer_count
        cols = self.model.cols
        keymap: List[List[int]] = []
        for layer in range(n_layers):
            row = [self.get_keycode(layer, col) for col in range(cols)]
            keymap.append(row)
        return keymap

    def read_keymap_buffer(self) -> List[List[int]]:
        """The whole button map in a few transfers (VIA's buffer read, 28 bytes each);
        get_keymap() asks for every cell on its own."""
        n_layers = self.info.layer_count if self.info else self.model.default_layer_count
        cols = self.model.cols
        size = n_layers * cols * 2
        raw = bytearray()
        while len(raw) < size:
            off, n = len(raw), min(28, size - len(raw))
            resp = self._xfer(CMD_DYNAMIC_KEYMAP_GET_BUFFER, off >> 8, off & 0xFF, n)
            raw += bytes(resp[4:4 + n])
        codes = [meant_code((raw[i] << 8) | raw[i + 1], self.key_layout) for i in range(0, size, 2)]
        return [codes[layer * cols:(layer + 1) * cols] for layer in range(n_layers)]

    def set_keymap(self, keymap: List[List[int]]) -> None:
        cols = self.model.cols
        for layer, row in enumerate(keymap):
            for col, kc in enumerate(row[:cols]):
                self.set_keycode(layer, col, kc)

    def read_macro_buffer(self, length: Optional[int] = None) -> bytes:
        """Read the macro storage (the first `length` bytes, default all of it)."""
        size = self.info.macro_buffer_size if self.info else 0
        length = size if length is None else min(length, size)
        out = bytearray()
        offset = 0
        while offset < length:
            n = min(MACRO_CHUNK, length - offset)
            resp = self._xfer(CMD_MACRO_GET_BUFFER, offset >> 8, offset & 0xFF, n)
            out += resp[4 : 4 + n]
            offset += n
        return bytes(out)

    def read_macros_raw(self, count: int) -> bytes:
        """Read only as much macro storage as holds the first `count` macros."""
        size = self.info.macro_buffer_size if self.info else 0
        out = bytearray()
        while out.count(0) < count and len(out) < size:
            n = min(MACRO_CHUNK, size - len(out))
            off = len(out)
            resp = self._xfer(CMD_MACRO_GET_BUFFER, off >> 8, off & 0xFF, n)
            out += resp[4 : 4 + n]
        return bytes(out)

    def macros_half_written(self) -> bool:
        """The last write was interrupted: a mix is stored, and the trackball plays no macros (see below)."""
        size = self.info.macro_buffer_size if self.info else 0
        if not size:
            return False
        return self._xfer(CMD_MACRO_GET_BUFFER, (size - 1) >> 8, (size - 1) & 0xFF, 1)[4] != 0

    def write_macro_buffer(self, data: bytes) -> None:
        """Write data to the start of the macro storage, then read it back to check."""
        size = self.info.macro_buffer_size if self.info else 0
        if len(data) > size:
            raise HidDeviceError(f"Macros need {len(data)} bytes; the trackball has {size}")
        if not data:
            return
        # As VIA does it: while the storage's last byte isn't 0, the trackball plays no macros. So one that
        # was only half written, because the cable came out, types nothing.
        last = data[size - 1] if len(data) == size else 0
        body = bytes(data[: size - 1])
        self._xfer(CMD_MACRO_SET_BUFFER, (size - 1) >> 8, (size - 1) & 0xFF, 1, 0xFF)
        for offset in range(0, len(body), MACRO_CHUNK):
            chunk = body[offset : offset + MACRO_CHUNK]
            self._xfer(CMD_MACRO_SET_BUFFER, offset >> 8, offset & 0xFF, len(chunk), *chunk)
        if self.read_macro_buffer(len(body)) != body:
            raise HidDeviceError("Macro write could not be verified (read-back differs)")
        self._xfer(CMD_MACRO_SET_BUFFER, (size - 1) >> 8, (size - 1) & 0xFF, 1, last)

    def get_matrix_state(self) -> List[bool]:
        """Return booleans indicating which buttons (cols 0..N-1) are currently pressed."""
        # Reply: [0x02, value id, row offset, row 0 bits...]; each row is
        # (cols + 7) // 8 bytes, most significant byte first. Ploopy matrices have one row.
        resp = self._xfer(CMD_GET_KEYBOARD_VALUE, VAL_SWITCH_MATRIX_STATE, 0)
        n = (self.model.cols + 7) // 8
        bits = int.from_bytes(bytes(resp[3 : 3 + n]), "big")
        return [bool((bits >> col) & 1) for col in range(self.model.cols)]

    def reset_keymap(self) -> None:
        """Reset dynamic keymap to firmware defaults."""
        self._xfer(CMD_DYNAMIC_KEYMAP_RESET)


class MockPloopyDevice:
    """In-memory mock device for offline editing and automated tests."""

    def __init__(
        self,
        model: DeviceModel = MODEL_APLUS,
        initial_keymap: Optional[List[List[int]]] = None,
        simulate_custom_firmware: bool = True,
        layer_gestures: bool = False,
        more_settings: bool = False,
        midi: bool = False,
        ball_knobs: bool = True,
        knob_wheels: bool = True,
    ) -> None:
        self.key_layout = US
        self.midi = midi and model.model_id in LAYER_GESTURE_MODELS  # CAP5_MIDI build
        self.ball_knobs = ball_knobs and self.midi  # CAP5_BALL_KNOBS; False: MIDI firmware 0.9.5 and 0.9.6
        self.knob_wheels = knob_wheels and self.ball_knobs and model.has_wheels  # CAP5_KNOB_WHEELS
        self.ball_knob = (0, False)  # with BALL_KNOB: the control, and whether by rolling left and right
        self.midi_sent: List[bytes] = []  # what "Test" sent: the control, then up, down or release
        self.more_settings = (more_settings or self.midi) and model.model_id in LAYER_GESTURE_MODELS  # CAP3_MORE build
        # the experimental "gestures per layer" firmware (CAP2_LAYER_GESTURES)
        self.layer_gestures = layer_gestures and model.model_id in LAYER_GESTURE_MODELS
        if self.layer_gestures:
            model = with_gesture_cells(model)
        self.model = model
        self.active_layer = 0  # reported in gesture START events
        self.simulate_custom_firmware = simulate_custom_firmware and model.supports_custom_fw
        # live state switched by VAL_RUNTIME (drag scroll, sniper)
        self._rt_drag_scroll = False
        self._rt_sniper = False
        self.build_date = "2026-12-25"  # "": firmware from before the third capability byte
        # False: firmware from before 0.8.9
        self.button_end = True
        self.pointer_extras = True
        self.button_events = True
        self.caps_supported = True  # False: firmware from before VAL_CAPS (0.9.5)
        self.terminal_supported = False  # True: built with the option "Safe shortcuts in a terminal"
        self.terminal: Optional[Tuple[list, list]] = None  # (swaps, blocked) while protected
        self._terminal_until = 0.0
        self.modes = True  # False: firmware from before CAP3_MODES (0.7)
        self.ball_mode = 0  # BALL_*
        self.ball_scroll = False  # with BALL_DRAG_SCROLL: by "Ball: Scroll"
        self.build_time = ""  # "23:43"; "": firmware from before 0.6
        self.can_set_layer = True  # False: firmware from before CAP2_SET_LAYER
        # bootloader guard: jump allowed (build option), state, and whether polling confirms
        self.boot_jump = True
        self.boot_state = BOOT_IDLE
        self.boot_auto_confirm = True
        # after the confirmation the button stays held for this many polls (0: forever); then the
        # trackball restarts, or gives up when the button is never let go
        self.boot_held_polls = 0
        self.boot_let_go = True
        # gesture events (firmware pk_events.c): lease end (time.monotonic) and the reports
        # "sent" while it runs, for the on-screen guide to read with read_event()
        self.events_supported = True
        self._events_until = 0.0
        self._events: List[bytes] = []
        self._evt_seq = 0
        self._auto_state = (0, 0x03, 40)  # what simulate_auto_gestures set: mode, flags, threshold
        self._ext_buf: Dict[Tuple[int, int], bytearray] = {}
        self._ext_stored: Dict[Tuple[int, int], bytes] = {}  # what SAVE_OP_COMMIT stored
        self._init_mock_custom_channel()
        self._keymap = (
            [list(row[: model.cols]) for row in initial_keymap]
            if initial_keymap is not None
            else model.factory_keymap_list()
        )
        self.connected = True
        self.info = DeviceInfo(
            path=f"offline://{model.model_id}",
            name=f"{model.name} (Offline Preview)",
            model=model,
            protocol_version=0x000D,
            layer_count=len(self._keymap),
            macro_count=16,
            macro_buffer_size=3907,
        )
        self._macro_buf = bytearray(self.info.macro_buffer_size)

    def connect(self) -> DeviceInfo:
        self.connected = True
        return self.info

    def close(self) -> None:
        self.connected = False

    def get_keycode(self, layer: int, col: int, row: int = 0) -> int:
        return meant_code(self._keymap[layer][col], self.key_layout)

    def read_macro_buffer(self, length: Optional[int] = None) -> bytes:
        size = len(self._macro_buf)
        return bytes(self._macro_buf[: size if length is None else min(length, size)])

    def read_macros_raw(self, count: int) -> bytes:
        return bytes(self._macro_buf)

    def macros_half_written(self) -> bool:
        return bool(self._macro_buf) and self._macro_buf[-1] != 0

    def write_macro_buffer(self, data: bytes) -> None:
        if len(data) > len(self._macro_buf):
            raise HidDeviceError(f"Macros need {len(data)} bytes; the trackball has {len(self._macro_buf)}")
        self._macro_buf[: len(data)] = data

    def set_keycode(self, layer: int, col: int, keycode: int, row: int = 0) -> None:
        self._keymap[layer][col] = stored_code(keycode & 0xFFFF, self.key_layout)

    def get_keymap(self) -> List[List[int]]:
        return meant_keymap(self._keymap, self.key_layout)

    read_keymap_buffer = get_keymap

    def set_keymap(self, keymap: List[List[int]]) -> None:
        self._keymap = [[stored_code(c, self.key_layout) for c in r[: self.model.cols]] for r in keymap]

    def get_matrix_state(self) -> List[bool]:
        return [False] * self.model.cols

    def reset_keymap(self) -> None:
        self._keymap = self.model.factory_keymap_list(len(self._keymap))

    def _init_mock_custom_channel(self) -> None:
        """Seed default custom channel 0x50 packets matching firmware defaults."""
        from .custom_channel import CustomChannelClient

        self._ext_buf.clear()
        self._ext_stored = {}
        if not self.simulate_custom_firmware:
            return
        # Seed buffers by writing default CustomFwConfig into our simulated RAM packets
        client = CustomChannelClient(self.xfer)
        client.has_extras = client.has_led_ext = client.has_layer_fx = client.has_dirs = True
        client.write_all(CustomFwConfig(), save=True)

    def xfer(self, cmd: int, *args: int) -> bytes:
        pkt = bytearray(32)
        pkt[0] = cmd & 0xFF
        for i, b in enumerate(args[:31]):
            pkt[1 + i] = b & 0xFF
        if cmd == CMD_GET_PROTOCOL_VERSION and self.connected:
            pkt[1], pkt[2] = 0x00, 0x0C
            return bytes(pkt)

        if not self.simulate_custom_firmware or pkt[1] != PLOOPY_CUSTOM_CHANNEL:
            pkt[0] = 0xFF
            raise DeviceRejected(f"Device rejected VIA command 0x{cmd:02X}")

        val_id = pkt[2]
        if val_id == VAL_WHEEL_LAYER and pkt[3] > 7 and cmd != CMD_CUSTOM_SAVE:
            raise DeviceRejected(f"Device rejected VIA command 0x{cmd:02X}")
        if cmd == CMD_CUSTOM_SAVE and self.boot_state in (BOOT_ARMED, BOOT_HOLDING):
            self.boot_state = BOOT_TIMED_OUT  # like via_command_kb
        if cmd == CMD_CUSTOM_SAVE:
            if val_id == SAVE_OP_RESET_DEFAULTS:
                self._init_mock_custom_channel()
            elif val_id == SAVE_OP_BOOTLOADER:
                # firmware with the guard: arms the confirmation window (see pk_bootguard.h)
                self.boot_state = BOOT_ARMED if self.boot_jump else BOOT_DISABLED
            elif val_id == SAVE_OP_RELOAD:
                self._ext_buf = {k: bytearray(v) for k, v in self._ext_stored.items()}
            elif val_id == SAVE_OP_COMMIT:
                self._ext_stored = {k: bytes(v) for k, v in self._ext_buf.items()}
            else:
                raise DeviceRejected("Device rejected VIA command 0x09")
            return bytes(pkt)

        if cmd == CMD_CUSTOM_SET_VALUE and self.boot_state in (BOOT_ARMED, BOOT_HOLDING):
            self.boot_state = BOOT_TIMED_OUT  # like via_command_kb: a change ends the window
        if cmd == CMD_CUSTOM_SET_VALUE and val_id == VAL_RUNTIME:
            target, action = pkt[3], pkt[4]
            if target == RT_TARGET_LAYER and self.can_set_layer and action < len(self._keymap):
                was, self.active_layer = self.active_layer, action
                more = self._ext_buf.get((VAL_MORE, 0)) if self.more_settings else None
                # like the firmware: a switch from the computer ends the gestures without a held
                # button, whoever started them, and a gesture layer starts its own
                if more is not None and 1 <= action <= 7 and more[6] >> action & 1:
                    if action != was or not self._auto_state[0]:
                        self.simulate_auto_gestures(1)
                elif self._auto_state[0]:
                    self.simulate_auto_gestures(0)
                return bytes(pkt)
            if target == RT_TARGET_BALL_MODE and self.modes and action <= 5:
                self.simulate_ball_mode(action)
                return bytes(pkt)
            if target == RT_TARGET_GESTURES and (action == 0 or (action in (3, 4) and self.events_active())):
                self.simulate_auto_gestures(action)
                return bytes(pkt)
            attr = {RT_TARGET_DRAG_SCROLL: "_rt_drag_scroll", RT_TARGET_SNIPER: "_rt_sniper"}.get(target)
            if attr is None:
                pkt[0] = 0xFF
                raise DeviceRejected("Device rejected VIA command 0x07")
            cur = getattr(self, attr)
            setattr(self, attr, (not cur) if action == RT_ACTION_TOGGLE else action == RT_ACTION_ON)
            return bytes(pkt)

        if cmd == CMD_CUSTOM_SET_VALUE:
            sub_idx = pkt[3] if val_id in (VAL_WHEEL_LAYER, VAL_TAPHOLD, VAL_LONG) else 0
            if val_id == VAL_LONG and not self._has_long:
                pkt[0] = 0xFF
                raise DeviceRejected("Device rejected VIA command 0x07")
            if val_id == VAL_MIDI:
                self._set_midi(pkt)
                return bytes(pkt)
            self._ext_buf[(val_id, sub_idx)] = bytearray(pkt)
            return bytes(pkt)

        if cmd == CMD_CUSTOM_GET_VALUE:
            if val_id == VAL_CAPS and not self.caps_supported:
                raise DeviceRejected("Device rejected VIA command 0x08")
            if val_id == VAL_CAPS:
                return bytes(pkt[:3]) + bytes([(CAP5_MIDI if self.midi else 0) | (CAP5_BALL_KNOBS if self.ball_knobs else 0)
                                            | (CAP5_KNOB_WHEELS if self.knob_wheels else 0)]).ljust(len(pkt) - 3, b"\0")
            if val_id == VAL_MIDI and self.midi and (pkt[3] < 4 or pkt[3] == midi_controls.WHEELS and self.ball_knobs):
                stored = self._ext_buf.get((VAL_MIDI, pkt[3]))
                return bytes(pkt[:4]) + (bytes(stored[4:20]) if stored else b"").ljust(len(pkt) - 4, b"\0")
            if val_id == VAL_INFO:
                # Simulates protocol v2 custom firmware for this model
                is_nano = self.model.model_id == "nano2"
                is_aplus = self.model.model_id == "aplus"
                dpi_min, dpi_max = (480, 4020) if is_nano else (100, 12000)
                pkt[3:6] = CUSTOM_MAGIC
                pkt[6] = 0x02
                # A+: all; Nano 2 / Adept: gestures + hardware + extras + runtime (no wheels / LEDs)
                pkt[7] = 0xFF if is_aplus else 0xFA  # + tap/hold slots + memory report
                leds = is_aplus and getattr(self, "led_fade_supported", True)
                pkt[13] = self.model.fw_device_type
                rid = getattr(self, "recipe_id", 0)
                pkt[20:24] = bytes(((rid >> 24) & 0xFF, (rid >> 16) & 0xFF, (rid >> 8) & 0xFF, rid & 0xFF))
                pkt[24] = CAP2_VALID | ((CAP2_BOOT_JUMP | CAP2_BOOT_CONFIRM) if self.boot_jump else 0)
                if self.events_supported:
                    pkt[24] |= CAP2_EVENTS
                if self.can_set_layer:
                    pkt[24] |= CAP2_SET_LAYER
                if self.layer_gestures:
                    pkt[24] |= CAP2_LAYER_GESTURES
                if leds:
                    pkt[24] |= CAP2_LED_FADE | CAP2_LED_PULSE
                pkt[25] = self.boot_state
                if self.build_date:
                    pkt[26] = CAP3_VALID | CAP3_BALL_KEYS | CAP3_LAYER_STEP | (CAP3_MORE if self.more_settings else 0) | (
                        CAP3_MODES if self.modes else 0) | (
                        CAP3_LED_EXT | CAP3_LAYER_FX | CAP3_DIRS if leds else 0)
                    pkt[27:30] = bytes.fromhex(self.build_date.replace("-", "")[2:])
                    if self.build_time:
                        hours, minutes = bytes.fromhex(self.build_time.replace(":", ""))
                        pkt[30], pkt[31] = 0x80 | hours, minutes
                # the user "holds a button" on the next poll and the hold completes on the one after
                if self.boot_state in (BOOT_ARMED, BOOT_HOLDING) and self.boot_auto_confirm:
                    self.boot_state += 1
                elif self.boot_state == BOOT_CONFIRMED and self.boot_held_polls:
                    self.boot_held_polls -= 1
                    if not self.boot_held_polls and self.boot_let_go:
                        self.connected = False  # in its bootloader
                        raise HidDeviceError("The trackball restarted")
                    if not self.boot_held_polls:
                        self.boot_state = BOOT_TIMED_OUT
                        pkt[25] = self.boot_state
                pkt[14], pkt[15] = (dpi_min >> 8) & 0xFF, dpi_min & 0xFF
                pkt[16], pkt[17] = (dpi_max >> 8) & 0xFF, dpi_max & 0xFF
                pkt[8] = self.active_layer & 0xFF
                pkt[9] = (0x01 if self._rt_drag_scroll else 0) | (0x02 if self._rt_sniper else 0) | self.ball_mode << 4
                pkt[18] = 0x03 | (  # hi-res + matrix test
                    (CAP4_BUTTON_ENDS_GESTURES if self.button_end else 0) | (CAP4_POINTER if self.pointer_extras else 0)
                    | (CAP4_BUTTON_EVENTS if self.button_events and self.events_supported else 0)
                    | (CAP4_TERMINAL if self.terminal_supported else 0))
                pkt[19] = 8  # layer count
                hw = self._ext_buf.get((VAL_HARDWARE, 0))
                dpi_idx = hw[6] if hw else 1
                pkt[10] = dpi_idx
                if hw:
                    pkt[11] = hw[7 + dpi_idx * 2]
                    pkt[12] = hw[8 + dpi_idx * 2]
                else:
                    pkt[11], pkt[12] = (900 >> 8) & 0xFF, 900 & 0xFF
                return bytes(pkt)

            if val_id == VAL_TERMINAL and self.terminal_supported:
                lease, n = min(pkt[3], TERMINAL_MAX_LEASE_S), pkt[4]
                codes = [pkt[i] << 8 | pkt[i + 1] for i in range(5, 31, 2)]
                swaps, rest = list(zip(codes[:2 * n:2], codes[1:2 * n:2])), codes[2 * n:]
                blocked = rest[:rest.index(0)] if 0 in rest else rest
                if n > 4 or any(not 0x100 <= a <= 0x1FFF or not 1 < b <= 0x1FFF for a, b in swaps):
                    lease = 0  # not a valid list
                self.terminal = (swaps, blocked) if lease else None
                self._terminal_until = time.monotonic() + lease
                pkt[3] = lease
                return bytes(pkt)
            if val_id == VAL_EVENTS and self.events_supported:
                lease = min(pkt[3], EVT_MAX_LEASE_S)
                self._events_until = time.monotonic() + lease if lease else 0.0
                pkt[3], pkt[4] = lease, 0x01
                if self.ball_mode:
                    self._emit(EVT_BALL_MODE, self._ball_payload(10))
                self.simulate_auto_gestures(*self._auto_state)  # told after each request, also when it is off
                return bytes(pkt)
            sub_idx = pkt[3] if val_id in (VAL_WHEEL_LAYER, VAL_TAPHOLD, VAL_LONG) else 0
            if val_id == VAL_SYSINFO:
                # plausible RP2040 numbers (pk_sysinfo.c)
                vals = [(3, 270336, 4), (7, 11016, 4), (11, 250608, 4), (15, 1024, 2), (17, 760, 2),
                        (19, 2048, 2), (21, 1180, 2), (23, 3_725_000, 4), (27, 272, 2), (29, 288, 2)]
                for off, v, n in vals:
                    pkt[off:off + n] = v.to_bytes(n, "big")
                return bytes(pkt)
            stored = self._ext_buf.get((val_id, sub_idx))
            if stored is None and val_id == VAL_TAPHOLD and sub_idx < 8:
                return bytes(pkt[:4]) + bytes(len(pkt) - 4)  # empty slot
            if val_id == VAL_LONG:
                if not self._has_long:
                    stored = None
                elif stored is None:
                    if sub_idx == LONG_SETTINGS:
                        pkt[5], pkt[6] = LONG_DEFAULT >> 8, LONG_DEFAULT & 0xFF
                    return bytes(pkt)
            if val_id == VAL_MORE and not self.more_settings:
                stored = None
            elif stored is None and val_id == VAL_MORE:  # firmware defaults (pk_more_reset)
                return bytes(pkt[:3]) + bytes.fromhex("3c000000 00bd 00be 00ac 00ab").ljust(len(pkt) - 3, b"\0")
            if stored is None:
                pkt[0] = 0xFF
                raise HidDeviceError(f"Unknown custom value 0x{val_id:02X}")
            out = bytearray(stored)
            out[0] = CMD_CUSTOM_GET_VALUE
            return bytes(out)

        pkt[0] = 0xFF
        raise HidDeviceError(f"Unsupported VIA command 0x{cmd:02X}")


    # ---- gesture events (what the firmware sends while a VAL_EVENTS lease runs) ----

    @property
    def _has_long(self) -> bool:
        return self.modes and self.more_settings and self.layer_gestures

    def _set_knob_wheels(self, raw: Optional[bytes]) -> None:
        """Like set_wheels: only a knob has some. None: the stored ones, after the controls were written."""
        key = (VAL_MIDI, midi_controls.WHEELS)
        if raw is None:
            if key not in self._ext_buf:
                return
            raw = bytes(self._ext_buf[key][4:20])
        controls = MidiControls()
        for block in range(4):
            if (VAL_MIDI, block) in self._ext_buf:
                controls.take_packet(block, bytes(self._ext_buf[(VAL_MIDI, block)][4:20]))
        kept = bytes(b if c is not None and c.kind == KNOB else 0 for b, c in zip(raw, controls.slots))
        self._ext_buf[key] = bytearray(bytes((CMD_CUSTOM_SET_VALUE, PLOOPY_CUSTOM_CHANNEL, *key)) + kept)

    def _set_midi(self, pkt: bytearray) -> None:
        """Like pk_midi_set: refuses what it can't send, and keeps an empty place for what can't be a control."""
        where = pkt[3]
        if self.midi and where == midi_controls.TEST:
            c = MidiControl.from_bytes(bytes(pkt[4:8]))
            if c is not None and pkt[8] <= 2 and (pkt[8] != midi_controls.TEST_DOWN or c.kind == midi_controls.KNOB):
                self.midi_sent.append(bytes(pkt[4:9]))
                return
        elif self.midi and where < 4:
            controls = MidiControls()
            controls.take_packet(where, bytes(pkt[4:20]))
            self._ext_buf[(VAL_MIDI, where)] = bytearray(bytes(pkt[:4]) + controls.packet(where))
            self._set_knob_wheels(None)
            return
        elif self.ball_knobs and where == midi_controls.WHEELS:
            self._set_knob_wheels(bytes(pkt[4:20]))
            return
        pkt[0] = 0xFF
        raise DeviceRejected("Device rejected VIA command 0x07")

    def _long(self, layer: int) -> Tuple[int, int]:
        """What the firmware says about long flicks: from how many counts, and the directions' bits."""
        settings = self._ext_buf.get((VAL_LONG, LONG_SETTINGS)) if self._has_long else None
        if not settings or not settings[4] & 1:
            return 0, 0
        mask = 0
        for d in range(8):
            for n in dict.fromkeys((layer, 0)):
                row = self._ext_buf.get((VAL_LONG, n))
                if row and (row[4 + d * 2] or row[5 + d * 2]):
                    mask |= 1 << d
                    break
                if self._keymap[n][self.model.gesture_cells_col + d] != 1:
                    break
        return settings[5] << 8 | settings[6], mask

    def simulate_ball_mode(self, mode: int, idle_s: int = 10) -> None:
        """A ball mode (custom_channel.BALL_*) switched on, or off with 0."""
        if mode != self.ball_mode:
            self.ball_mode, self.ball_scroll = mode, False
            self._emit(EVT_BALL_MODE, self._ball_payload(idle_s))

    def simulate_ball_scroll(self) -> None:
        """"Ball: Scroll" was pressed: Drag Scroll that only its own button or leaving the layer ends."""
        if self.ball_knobs and not self.ball_scroll:
            self.ball_mode, self.ball_scroll = BALL_DRAG_SCROLL, True
            self._emit(EVT_BALL_MODE, self._ball_payload(0))

    def simulate_ball_knob(self, index: int, sideways: bool = False) -> None:
        """The ball turns this MIDI control now (from 0), as after its button; simulate_ball_mode(0) ends it."""
        if self.ball_knobs and (self.ball_mode, self.ball_knob) != (BALL_KNOB, (index, sideways)):
            self.ball_mode, self.ball_knob, self.ball_scroll = BALL_KNOB, (index, sideways), False
            self._emit(EVT_BALL_MODE, self._ball_payload(0))

    def _ball_payload(self, idle_s: int) -> bytes:
        knob, sideways = self.ball_knob if self.ball_mode == BALL_KNOB else (0, False)
        stays = self.ball_mode == BALL_KNOB or self.ball_scroll
        return bytes([self.ball_mode, 0 if stays else idle_s, knob, int(sideways), int(stays)])

    def events_active(self) -> bool:
        return time.monotonic() < self._events_until

    def _emit(self, kind: int, payload: bytes) -> None:
        if not self.events_active():
            return  # like the firmware: nothing without a lease
        pkt = bytes([EVT_MARKER, PLOOPY_CUSTOM_CHANNEL, kind, self._evt_seq & 0xFF]) + payload
        self._evt_seq += 1
        self._events.append(pkt + bytes(32 - len(pkt)))

    def simulate_gesture(self, moves: List[Tuple[int, int, int]], fired: int = GESTURE_NONE,
                         sent: bool = True, threshold: int = 40, flags: int = 0x03) -> None:
        # as the firmware does it: a direction without a long action is never long
        """Queue the reports of one gesture: start, each (x, y, direction) move, end."""
        long_from, mask = self._long(self.active_layer)
        self._emit(EVT_GESTURE_START, bytes([(threshold >> 8) & 0xFF, threshold & 0xFF, flags, self.active_layer & 0xFF,
                                             long_from >> 8, long_from & 0xFF, mask]))

        def far(x: int, y: int, d: int) -> int:
            return int(bool(long_from) and d < 8 and bool(mask >> d & 1) and x * x + y * y >= long_from * long_from)
        for x, y, d in moves:
            self._emit(EVT_GESTURE_MOVE, bytes([(x >> 8) & 0xFF, x & 0xFF, (y >> 8) & 0xFF, y & 0xFF, d, far(x, y, d)]))
        last = moves[-1] if moves else (0, 0, 0)
        self._emit(EVT_GESTURE_END, bytes([fired, 1 if sent and fired != GESTURE_NONE else 0, far(last[0], last[1], fired)]))

    def simulate_auto_gestures(self, mode: int, flags: int = 0x03, threshold: int = 40) -> None:
        """Gestures without a held button switched on or off (custom_channel.AUTO_*)."""
        self._auto_state = (mode, flags, threshold)
        long_from, mask = self._long(self.active_layer)
        self._emit(EVT_GESTURE_AUTO, bytes([mode, 0, flags, self.active_layer & 0xFF,
                                             (threshold >> 8) & 0xFF, threshold & 0xFF,
                                             long_from >> 8, long_from & 0xFF, mask]))

    def simulate_layer(self, layer: int, by_wheel: bool = False) -> None:
        """The active layer changes on the trackball, by a button or by turning a wheel."""
        if layer != self.active_layer:
            self.active_layer = layer
            self._emit(EVT_LAYER, bytes([layer & 0xFF, 1 if by_wheel else 0]))

    def simulate_button(self, button: int, what: int = 0) -> None:
        """A button's action starts (custom_channel.BUTTON_*). Like the firmware, it says which layer it is from."""
        layer = self.active_layer
        if self._keymap[layer][button] == 1:  # transparent
            layer = 0
        if self.button_events:
            self._emit(EVT_BUTTON, bytes([button, layer, what]))

    def simulate_tap(self, code: int) -> int:
        """What the computer gets for a key as stored on the trackball: itself, another one, or 0."""
        if self.terminal is not None and time.monotonic() < self._terminal_until:
            swaps, blocked = self.terminal
            if code in blocked:
                self._emit(EVT_HELD_BACK, bytes([blocked.index(code)]))
                return 0
            return dict(swaps).get(code, code)
        return code

    def read_event(self) -> Optional[bytes]:
        """Next queued event report, or None."""
        return self._events.pop(0) if self._events else None


# Backwards-compatible aliases
PloopyAplusDevice = PloopyDevice
MockAplusDevice = MockPloopyDevice
