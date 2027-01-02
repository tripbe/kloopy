"""Listen to what a trackball sends over MIDI, for the MIDI monitor window.

It only listens. Each system's own interface is used through ctypes, so no package is needed: ALSA's sequencer on
Linux, CoreMIDI on macOS, WinMM on Windows. No Qt here. MidiListener.poll() is called from a timer and never waits.
Nothing that arrives is logged: a control's name or number says what the user works with.
"""

from __future__ import annotations

import ctypes as C
import platform
import queue
import time
from dataclasses import dataclass
from typing import Dict, Hashable, List, Optional, Tuple

from .midi_controls import FIXED, KNOB, NOTE, POSITION, MidiControl, MidiControls
from .platform_support import IS_LINUX, IS_MACOS, IS_WINDOWS

CC, NOTE_ON, NOTE_OFF, OTHER = "cc", "note on", "note off", "other"
WAITING, LISTENING, BUSY, UNAVAILABLE = "waiting", "listening", "busy", "unavailable"
LOOK_EVERY_S = 1.0  # for devices that came or went
CLIENT_NAME = "Kloopy MIDI monitor"

Arrived = Tuple[float, str, bytes]  # time.time(), the device's name, what came


@dataclass(frozen=True)
class MidiEvent:
    at: float      # time.time()
    source: str    # the device's name
    kind: str      # CC, NOTE_ON, NOTE_OFF or OTHER
    channel: int   # 1 to 16; 0 = none
    number: int    # controller or note; 0 with OTHER
    value: int     # value or strength; 0 with OTHER
    raw: bytes


def split(data: bytes) -> List[bytes]:
    """The single messages in what arrived; a status byte may be left out when it repeats (running status).
    SysEx and what is cut off are left out: a trackball sends neither."""
    out, status, i = [], 0, 0
    while i < len(data):
        b = data[i]
        if b >= 0xF8:  # may stand anywhere, and changes nothing
            out.append(bytes((b,)))
            i += 1
        elif b == 0xF0:
            while i < len(data) and data[i] != 0xF7:
                i += 1
            i, status = i + 1, 0
        elif b >= 0xF0:
            length = {0xF1: 1, 0xF2: 2, 0xF3: 1}.get(b, 0)
            if i + length < len(data):
                out.append(data[i:i + 1 + length])
            i, status = i + 1 + length, 0
        else:
            if b >= 0x80:
                status, i = b, i + 1
            length = 1 if status >> 4 in (0xC, 0xD) else 2
            part = data[i:i + length]
            if status and len(part) == length and max(part) < 0x80:
                out.append(bytes((status,)) + part)
                i += length
            elif b < 0x80:
                i += 1  # belongs to nothing
    return out


def events(arrived: Arrived) -> List[MidiEvent]:
    at, source, data = arrived
    out = []
    for m in split(data):
        kind = {0x8: NOTE_OFF, 0x9: NOTE_ON, 0xB: CC}.get(m[0] >> 4, OTHER)
        if kind == NOTE_ON and m[2] == 0:
            kind = NOTE_OFF  # the other way to write it
        number, value = (0, 0) if kind == OTHER else (m[1], m[2])
        out.append(MidiEvent(at, source, kind, (m[0] & 15) + 1 if m[0] < 0xF0 else 0, number, value, m))
    return out


def control_of(event: MidiEvent, controls: Optional[MidiControls]) -> Optional[int]:
    """Which of the trackball's controls (from 0) sends this; None: none that is known here."""
    if controls is None or event.kind == OTHER:
        return None
    for i, c in enumerate(controls.slots):
        if c is not None and (c.channel, c.number) == (event.channel, event.number) \
                and (c.kind == NOTE) == (event.kind != CC) \
                and (c.kind != FIXED or event.value in (c.press, c.release)):
            return i
    return None


def direction(event: MidiEvent, control: Optional[MidiControl], before: Optional[int] = None) -> int:
    """1 up, -1 down, 0 neither or not known. before: the control's last value, for a knob that sends its position."""
    if control is None or control.kind != KNOB or event.kind != CC:
        return 0
    v = event.value
    if control.relative == POSITION:  # at an end it is sent again
        return 0 if before is None else (v > before) - (v < before)
    if control.relative == 2:
        return (v > 64) - (v < 64)
    down = v > 64 if control.relative == 3 else v >= 64
    return 0 if v == 0 else -1 if down else 1


# ---- the three systems ----------------------------------------------------------
class Unavailable(Exception):
    """This computer's MIDI can't be used at all; the text says why."""


class AlsaBackend:
    """Linux: a client of the sequencer. Any number of programs can listen to a device."""

    def __init__(self) -> None:
        try:
            lib = self._lib = C.CDLL("libasound.so.2")
        except OSError as exc:
            raise Unavailable("The system's sound library (libasound) is missing.") from exc
        ptr = C.c_void_p
        for name, args in (
            ("snd_seq_open", (C.POINTER(ptr), C.c_char_p, C.c_int, C.c_int)), ("snd_seq_close", (ptr,)),
            ("snd_seq_set_client_name", (ptr, C.c_char_p)), ("snd_seq_client_id", (ptr,)),
            ("snd_seq_create_simple_port", (ptr, C.c_char_p, C.c_uint, C.c_uint)),
            ("snd_seq_connect_from", (ptr, C.c_int, C.c_int, C.c_int)),
            ("snd_seq_event_input", (ptr, C.POINTER(ptr))),
            ("snd_seq_client_info_malloc", (C.POINTER(ptr),)), ("snd_seq_port_info_malloc", (C.POINTER(ptr),)),
            ("snd_seq_client_info_set_client", (ptr, C.c_int)), ("snd_seq_client_info_get_client", (ptr,)),
            ("snd_seq_query_next_client", (ptr, ptr)), ("snd_seq_query_next_port", (ptr, ptr)),
            ("snd_seq_port_info_set_client", (ptr, C.c_int)), ("snd_seq_port_info_set_port", (ptr, C.c_int)),
            ("snd_seq_port_info_get_port", (ptr,)), ("snd_seq_port_info_get_capability", (ptr,)),
            ("snd_midi_event_new", (C.c_size_t, C.POINTER(ptr))), ("snd_midi_event_no_status", (ptr, C.c_int)),
        ):
            getattr(lib, name).argtypes = args
        lib.snd_seq_client_info_get_name.argtypes, lib.snd_seq_client_info_get_name.restype = (ptr,), C.c_char_p
        lib.snd_midi_event_decode.argtypes = (ptr, C.c_char_p, C.c_long, ptr)
        lib.snd_midi_event_decode.restype = C.c_long
        for name in ("snd_seq_client_info_free", "snd_seq_port_info_free", "snd_midi_event_free"):
            getattr(lib, name).argtypes, getattr(lib, name).restype = (ptr,), None
        self._seq, self._coder = ptr(), ptr()
        if lib.snd_seq_open(C.byref(self._seq), b"default", 2, 1) < 0:  # input, without waiting
            self._seq = ptr()
            raise Unavailable("Linux's MIDI sequencer (/dev/snd/seq) can't be opened.")
        lib.snd_seq_set_client_name(self._seq, CLIENT_NAME.encode())
        # writable, can be connected to, but not offered to other programs
        self._port = lib.snd_seq_create_simple_port(self._seq, b"in", 1 << 1 | 1 << 6 | 1 << 7, 1 << 1 | 1 << 20)
        lib.snd_midi_event_new(64, C.byref(self._coder))
        lib.snd_midi_event_no_status(self._coder, 1)
        self._names: Dict[Hashable, str] = {}

    def sources(self) -> Dict[Hashable, str]:
        lib, out = self._lib, {}
        client, port = C.c_void_p(), C.c_void_p()
        lib.snd_seq_client_info_malloc(C.byref(client))
        lib.snd_seq_port_info_malloc(C.byref(port))
        try:
            own = lib.snd_seq_client_id(self._seq)
            lib.snd_seq_client_info_set_client(client, -1)
            while lib.snd_seq_query_next_client(self._seq, client) >= 0:
                number = lib.snd_seq_client_info_get_client(client)
                if number in (0, own):
                    continue
                name = (lib.snd_seq_client_info_get_name(client) or b"").decode("utf-8", "replace")
                lib.snd_seq_port_info_set_client(port, number)
                lib.snd_seq_port_info_set_port(port, -1)
                while lib.snd_seq_query_next_port(self._seq, port) >= 0:
                    if lib.snd_seq_port_info_get_capability(port) & 0x21 == 0x21:  # readable, by a connection
                        out[(number, lib.snd_seq_port_info_get_port(port))] = name
        finally:
            lib.snd_seq_client_info_free(client)
            lib.snd_seq_port_info_free(port)
        return out

    def open(self, sources: Dict[Hashable, str]) -> List[str]:
        """Connect; the names of those that are in use. Once more is no harm: one that was unplugged for a moment
        comes back under the same number, without its connection."""
        self._names = dict(sources)
        for number, port in sources:
            self._lib.snd_seq_connect_from(self._seq, self._port, number, port)
        return []

    def read(self) -> List[Arrived]:
        out, event, text = [], C.c_void_p(), C.create_string_buffer(64)
        for _ in range(2000):
            got = self._lib.snd_seq_event_input(self._seq, C.byref(event))
            if got == -28:  # ENOSPC: some were lost, the rest is there
                continue
            if got < 0 or not event:
                break
            number, port = C.string_at(event.value + 12, 2)  # snd_seq_event_t.source
            length = self._lib.snd_midi_event_decode(self._coder, text, 64, event)
            if length > 0 and (number, port) in self._names:
                out.append((time.time(), self._names[(number, port)], text.raw[:length]))
        return out

    def close(self) -> None:
        if self._seq:
            self._lib.snd_midi_event_free(self._coder)
            self._lib.snd_seq_close(self._seq)
            self._seq = C.c_void_p()


class CoreMidiBackend:
    """macOS. Any number of programs can listen. What arrives comes in a thread of the system."""

    _client: Optional[C.c_uint32] = None  # one for the process: the system tells it about devices

    def __init__(self) -> None:
        ptr, u32 = C.c_void_p, C.c_uint32
        try:
            midi = self._midi = C.CDLL("/System/Library/Frameworks/CoreMIDI.framework/CoreMIDI")
            core = self._core = C.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        except OSError as exc:
            raise Unavailable("macOS's MIDI system can't be loaded.") from exc
        core.CFStringCreateWithCString.restype = ptr
        core.CFStringCreateWithCString.argtypes = (ptr, C.c_char_p, u32)
        core.CFStringGetCString.argtypes = (ptr, C.c_char_p, C.c_long, u32)
        core.CFStringGetCString.restype = C.c_bool
        core.CFRelease.argtypes, core.CFRelease.restype = (ptr,), None
        proc = C.CFUNCTYPE(None, ptr, ptr, ptr)
        midi.MIDIClientCreate.argtypes = (ptr, ptr, ptr, C.POINTER(u32))
        midi.MIDIInputPortCreate.argtypes = (u32, ptr, proc, ptr, C.POINTER(u32))
        midi.MIDIPortConnectSource.argtypes = (u32, u32, ptr)
        midi.MIDIPortDisconnectSource.argtypes = (u32, u32)
        midi.MIDIPortDispose.argtypes = (u32,)
        midi.MIDIGetNumberOfSources.restype = C.c_ulong
        midi.MIDIGetSource.argtypes, midi.MIDIGetSource.restype = (C.c_ulong,), u32
        midi.MIDIObjectGetStringProperty.argtypes = (u32, ptr, C.POINTER(ptr))
        self._display_name = ptr.in_dll(midi, "kMIDIPropertyDisplayName")
        self._got: "queue.SimpleQueue[Arrived]" = queue.SimpleQueue()
        self._names: Dict[int, str] = {}
        self._callback = proc(self._arrived)  # kept: the system calls it
        self._port = u32()
        title = core.CFStringCreateWithCString(None, CLIENT_NAME.encode(), 0x08000100)
        try:
            if CoreMidiBackend._client is None:
                client = u32()
                if midi.MIDIClientCreate(title, None, None, C.byref(client)) != 0:
                    raise Unavailable("macOS's MIDI system doesn't answer.")
                CoreMidiBackend._client = client
            if midi.MIDIInputPortCreate(CoreMidiBackend._client, title, self._callback, None, C.byref(self._port)) != 0:
                raise Unavailable("macOS's MIDI system doesn't answer.")
        finally:
            core.CFRelease(title)

    @staticmethod
    def packets(address: int, aligned: bool) -> List[bytes]:
        """The data in a MIDIPacketList: a count, then for each packet 8 bytes of time, 2 of length and the data.
        aligned: each starts at a multiple of 4 (Apple silicon)."""
        out, at = [], address + 4
        for _ in range(int.from_bytes(C.string_at(address, 4), "little")):
            length = int.from_bytes(C.string_at(at + 8, 2), "little")
            out.append(C.string_at(at + 10, length))
            at += 10 + length
            if aligned:
                at = (at + 3) & ~3
        return out

    def _arrived(self, packets: int, _port: int, source: int) -> None:
        now, name = time.time(), self._names.get(source or 0, "")
        for data in self.packets(packets, platform.machine() == "arm64"):
            self._got.put((now, name, data))

    def sources(self) -> Dict[Hashable, str]:
        out = {}
        for i in range(self._midi.MIDIGetNumberOfSources()):
            source, ref, text = self._midi.MIDIGetSource(i), C.c_void_p(), C.create_string_buffer(256)
            if source and self._midi.MIDIObjectGetStringProperty(source, self._display_name, C.byref(ref)) == 0 and ref:
                self._core.CFStringGetCString(ref, text, 256, 0x08000100)
                self._core.CFRelease(ref)
                out[source] = text.value.decode("utf-8", "replace")
        return out

    def open(self, sources: Dict[Hashable, str]) -> List[str]:
        for gone in set(self._names) - set(sources):
            self._midi.MIDIPortDisconnectSource(self._port, gone)
        new = set(sources) - set(self._names)
        self._names = dict(sources)
        return [sources[s] for s in new if self._midi.MIDIPortConnectSource(self._port, s, s) != 0]

    def read(self) -> List[Arrived]:
        out = []
        while not self._got.empty():
            out.append(self._got.get())
        return out

    def close(self) -> None:
        if self._port:
            self._midi.MIDIPortDispose(self._port)
            self._port = C.c_uint32()


class WinMmBackend:
    """Windows. Before Windows MIDI Services often only one program at a time can have an input."""

    DATA, ALLOCATED, NO_MEMORY = 0x3C3, 4, 7  # MIM_DATA, MMSYSERR_ALLOCATED, MMSYSERR_NOMEM (some drivers say that)

    def __init__(self) -> None:
        try:
            winmm = self._winmm = C.WinDLL("winmm")  # type: ignore[attr-defined]
        except (AttributeError, OSError) as exc:
            raise Unavailable("Windows' MIDI system can't be loaded.") from exc
        ptr, size = C.c_void_p, C.c_size_t

        class Caps(C.Structure):  # MIDIINCAPSW, packed to one byte like all of mmsystem.h
            _pack_ = 1
            _fields_ = [("maker", C.c_uint16), ("product", C.c_uint16), ("version", C.c_uint32),
                        ("name", C.c_wchar * 32), ("support", C.c_uint32)]

        self._caps = Caps
        proc = C.WINFUNCTYPE(None, ptr, C.c_uint, size, size, size)  # type: ignore[attr-defined]
        winmm.midiInGetDevCapsW.argtypes = (size, C.POINTER(Caps), C.c_uint)
        winmm.midiInOpen.argtypes = (C.POINTER(ptr), C.c_uint, proc, size, C.c_uint32)
        for name in ("midiInStart", "midiInStop", "midiInReset", "midiInClose"):
            getattr(winmm, name).argtypes = (ptr,)
        self._callback = proc(self._arrived)  # kept: the system calls it
        self._got: "queue.SimpleQueue[Arrived]" = queue.SimpleQueue()
        self._open: Dict[Hashable, C.c_void_p] = {}
        self._names: Dict[int, str] = {}  # the number given to midiInOpen -> the device's name
        self._count = 0

    def _arrived(self, _handle, message: int, which: int, data: int, _ms: int) -> None:
        if message == self.DATA:  # a whole short message, the status first
            length = 2 if data >> 4 & 0xF in (0xC, 0xD) else 1 if data & 0xFF >= 0xF4 else 3
            self._got.put((time.time(), self._names.get(which, ""), (data & 0xFFFFFF).to_bytes(3, "little")[:length]))

    def sources(self) -> Dict[Hashable, str]:
        out = {}
        for i in range(self._winmm.midiInGetNumDevs()):
            caps = self._caps()
            if self._winmm.midiInGetDevCapsW(i, C.byref(caps), C.sizeof(caps)) == 0:
                out[(i, caps.name)] = caps.name
        return out

    def open(self, sources: Dict[Hashable, str]) -> List[str]:
        busy = []
        for gone in [s for s in self._open if s not in sources]:
            self._close(self._open.pop(gone))
        for source, name in sources.items():
            if source in self._open:
                continue
            handle = C.c_void_p()
            self._count += 1
            self._names[self._count] = name
            error = self._winmm.midiInOpen(C.byref(handle), source[0], self._callback, self._count, 0x30000)
            if error:
                if error in (self.ALLOCATED, self.NO_MEMORY):
                    busy.append(name)
                continue
            self._winmm.midiInStart(handle)
            self._open[source] = handle
        return busy

    read = CoreMidiBackend.read

    def _close(self, handle: C.c_void_p) -> None:
        for step in ("midiInStop", "midiInReset", "midiInClose"):
            getattr(self._winmm, step)(handle)

    def close(self) -> None:
        for handle in self._open.values():
            self._close(handle)
        self._open = {}


def system_backend():
    if IS_LINUX:
        return AlsaBackend()
    if IS_MACOS:
        return CoreMidiBackend()
    if IS_WINDOWS:
        return WinMmBackend()
    raise Unavailable("Listening to MIDI isn't possible on this system.")


class MidiListener:
    """Listens to every MIDI device whose name has `wanted` in it ("" = all of them), also after it was unplugged.

    start(), then poll() from a timer; stop() lets go of the devices. All from one thread, the one with the windows."""

    def __init__(self, wanted: str = "ploopy", backend=system_backend) -> None:
        self.wanted, self._make = wanted.lower(), backend
        self.state, self.reason = WAITING, ""  # reason: with UNAVAILABLE, why, as a sentence
        self.sources: List[str] = []  # the names of the devices found
        self._backend = None
        self._found: Dict[Hashable, str] = {}
        self._looked = 0.0

    def start(self) -> None:
        self.stop()
        try:
            self._backend = self._make()
        except Unavailable as exc:
            self.state, self.reason = UNAVAILABLE, str(exc)
            return
        self._look()

    def stop(self) -> None:
        backend, self._backend = self._backend, None
        if backend is not None:
            backend.close()
        self.state, self.reason, self.sources, self._found = WAITING, "", [], {}

    def _look(self) -> None:
        self._looked = time.monotonic()
        self._found = {k: n for k, n in self._backend.sources().items() if self.wanted in n.lower()}
        busy = self._backend.open(self._found)
        self.sources = sorted(set(self._found.values()))
        self.state = WAITING if not self._found else BUSY if len(busy) == len(self._found) else LISTENING

    def poll(self) -> List[MidiEvent]:
        """What arrived since the last time."""
        if self._backend is None:
            return []
        out = [e for a in self._backend.read() for e in events(a)]
        if time.monotonic() - self._looked >= LOOK_EVERY_S:
            self._look()
        return out


class FakeBackend:
    """For the offline preview and tests: devices come and go, and send() is what one of them sends."""

    def __init__(self, *names: str) -> None:
        self.names, self.busy, self.opened, self.closed = list(names), set(), {}, False
        self._got: List[Arrived] = []

    def sources(self) -> Dict[Hashable, str]:
        return dict(enumerate(self.names))

    def open(self, sources: Dict[Hashable, str]) -> List[str]:
        self.opened = {k: n for k, n in sources.items() if n not in self.busy}
        return [n for n in sources.values() if n in self.busy]

    def send(self, data: bytes, name: str = "") -> None:
        name = name or (self.names[0] if self.names else "")
        if name in self.opened.values():
            self._got.append((time.time(), name, bytes(data)))

    def read(self) -> List[Arrived]:
        out, self._got = self._got, []
        return out

    def close(self) -> None:
        self.closed = True
