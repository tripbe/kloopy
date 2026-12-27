"""Read the flash of an RP2040 in flashing mode over USB: the backup of what is on a trackball.

The bootloader has, next to its drive, a small USB interface (PICOBOOT, documented in Raspberry
Pi's pico-sdk, boot/picoboot.h). Only what reading needs is here: exclusive access, leaving XIP,
read and reboot. There is no command that erases or writes, and there must not be one.
"""

from __future__ import annotations

import struct
import sys
from pathlib import Path
from typing import Callable, List, Optional

VID, PID = 0x2E8A, 0x0003  # RP2040 in flashing mode
FLASH = 0x10000000
FLASH_SIZE = 2 * 1024 * 1024  # every Ploopy with an RP2040 so far
CHUNK = 4096

MAGIC = 0x431FD10B
EXCLUSIVE_ACCESS, REBOOT, EXIT_XIP, READ = 0x01, 0x02, 0x06, 0x84
IF_RESET = 0x41
TO_INTERFACE = 0x41  # bmRequestType: vendor request to an interface
TIMEOUT_MS = 3000


class PicobootError(Exception):
    pass


class NoAccess(PicobootError):
    """The system doesn't let this user talk to the bootloader (Linux: udev rule missing)."""


class Picoboot:
    """One bootloader. `usb` needs write(data), read(n), reset() and close()."""

    def __init__(self, usb) -> None:
        self._usb = usb
        self._token = 0

    def _command(self, cmd: int, args: bytes = b"", length: int = 0) -> bytes:
        self._token += 1
        packet = struct.pack("<IIBBHI", MAGIC, self._token, cmd, len(args), 0, length) + args.ljust(16, b"\0")
        self._usb.write(packet)
        data = b""
        while len(data) < length:
            part = self._usb.read(length - len(data))
            if not part:
                raise PicobootError(f"the trackball sent {len(data)} of {length} bytes")
            data += part
        # the acknowledgement goes the other way
        if cmd & 0x80:
            self._usb.write(b"\0")
        else:
            self._usb.read(64)
        return data

    def start(self) -> None:
        self._usb.reset()
        self._command(EXCLUSIVE_ACCESS, b"\x01")  # the drive stays, but nothing can be copied to it meanwhile
        self._command(EXIT_XIP)

    def read(self, address: int, size: int) -> bytes:
        return self._command(READ, struct.pack("<II", address, size), size)

    def read_flash(self, size: int = FLASH_SIZE, progress: Optional[Callable[[int, int], bool]] = None) -> bytes:
        """The whole flash. progress(done, size) returns False to stop."""
        out = bytearray()
        while len(out) < size:
            out += self.read(FLASH + len(out), min(CHUNK, size - len(out)))
            if progress is not None and progress(len(out), size) is False:
                raise PicobootError("stopped")
        return bytes(out)

    def reboot(self) -> None:
        """Start the firmware again. The trackball leaves at once, so a lost answer is fine."""
        try:
            self._command(REBOOT, struct.pack("<III", 0, 0, 500))
        except (PicobootError, OSError):
            pass

    def close(self) -> None:
        self._usb.close()


class _PyUsb:
    """The PICOBOOT interface through pyusb (libusb)."""

    def __init__(self, dev) -> None:
        import usb.core
        import usb.util

        self._util, self._dev = usb.util, dev
        try:
            cfg = dev.get_active_configuration()
            intf = next((i for i in cfg if i.bInterfaceClass == 0xFF and i.bNumEndpoints == 2), None)
            if intf is None:
                raise PicobootError("this bootloader has no interface for reading")
            self._number = intf.bInterfaceNumber
            usb.util.claim_interface(dev, self._number)
        except usb.core.USBError as exc:
            if exc.errno == 13:
                raise NoAccess(str(exc)) from exc
            raise PicobootError(str(exc)) from exc
        ends = {usb.util.endpoint_direction(e.bEndpointAddress): e for e in intf}
        self._out, self._in = ends[usb.util.ENDPOINT_OUT], ends[usb.util.ENDPOINT_IN]

    def _call(self, func, *args):
        import usb.core

        try:
            return func(*args)
        except usb.core.USBError as exc:
            raise PicobootError(str(exc)) from exc

    def write(self, data: bytes) -> None:
        self._call(self._out.write, data, TIMEOUT_MS)

    def read(self, n: int) -> bytes:
        return bytes(self._call(self._in.read, n, TIMEOUT_MS))

    def reset(self) -> None:
        import usb.control

        for end in (self._in, self._out):
            if self._call(usb.control.get_status, self._dev, end) & 1:  # halted
                self._call(end.clear_halt)
        self._call(self._dev.ctrl_transfer, TO_INTERFACE, IF_RESET, 0, self._number, None, TIMEOUT_MS)

    def close(self) -> None:
        self._util.dispose_resources(self._dev)


def _backend():
    """libusb from the libusb-package wheel. The packaged apps bring it along and use only that one,
    never one that happens to be on the computer. None: from source without the wheel, the system's."""
    if getattr(sys, "frozen", False):
        import usb.backend.libusb1

        name = "libusb-1.0.dylib" if sys.platform == "darwin" else "libusb-1.0.so"
        own = Path(getattr(sys, "_MEIPASS", "")) / name
        backend = usb.backend.libusb1.get_backend(find_library=lambda _name: str(own)) if own.is_file() else None
        if backend is None:
            raise PicobootError(f"{name} is missing from the app")
        return backend
    try:
        import libusb_package

        return libusb_package.get_libusb1_backend()
    except ImportError:
        return None


def find() -> List:
    """Every RP2040 in flashing mode (pyusb devices). Raises PicobootError without libusb."""
    try:
        import usb.core

        return list(usb.core.find(find_all=True, idVendor=VID, idProduct=PID, backend=_backend()))
    except ImportError as exc:
        raise PicobootError("pyusb is not installed") from exc
    except Exception as exc:  # usb.core.NoBackendError is a ValueError
        raise PicobootError(f"libusb can't be used: {exc}") from exc


def open_only_one() -> Picoboot:
    """The one board in flashing mode. Several: refuse, since they can't be told apart."""
    found = find()
    if not found:
        raise PicobootError("no trackball in flashing mode")
    if len(found) > 1:
        raise PicobootError("more than one device is in flashing mode; unplug the others")
    return Picoboot(_PyUsb(found[0]))
