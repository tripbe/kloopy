"""KDE Plasma 6 (KWin Wayland) per-device libinput mouse settings over session D-Bus."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any, Dict, List, Optional

from .devices import DeviceModel, MODEL_APLUS, PLOOPY_VID

KWIN_SERVICE = "org.kde.KWin"
KWIN_MANAGER_PATH = "/org/kde/KWin/InputDevice"
KWIN_MANAGER_IFACE = "org.kde.KWin.InputDeviceManager"
KWIN_DEVICE_IFACE = "org.kde.KWin.InputDevice"
DBUS_PROPS_IFACE = "org.freedesktop.DBus.Properties"


class KdeMouseError(RuntimeError):
    """Raised when KWin D-Bus input device communication fails."""


@dataclass
class KdeMouseSettings:
    """Subset of KWin libinput pointer settings for the Ploopy A+ Trackball."""

    scroll_factor: float = 1.0
    natural_scroll: bool = False
    pointer_acceleration: float = 0.0
    flat_acceleration: bool = False
    middle_emulation: bool = False
    left_handed: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "scroll_factor": round(float(self.scroll_factor), 3),
            "natural_scroll": bool(self.natural_scroll),
            "pointer_acceleration": round(float(self.pointer_acceleration), 3),
            "flat_acceleration": bool(self.flat_acceleration),
            "middle_emulation": bool(self.middle_emulation),
            "left_handed": bool(self.left_handed),
        }

    def differences(self, new: "KdeMouseSettings") -> List[str]:
        """What `new` changes, in plain words: "Scroll speed: 1 → 1.5"."""
        names = {"scroll_factor": "Scroll speed", "natural_scroll": "Reversed scrolling",
                 "pointer_acceleration": "Pointer speed", "flat_acceleration": "Acceleration switched off",
                 "middle_emulation": "Middle click with left + right", "left_handed": "Left-handed buttons"}

        def text(value: Any) -> str:
            return ("on" if value else "off") if isinstance(value, bool) else f"{value:g}"

        a, b = self.to_dict(), new.to_dict()
        return [f"{name}: {text(a[key])} → {text(b[key])}" for key, name in names.items() if a[key] != b[key]]

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "KdeMouseSettings":
        return cls(
            scroll_factor=max(0.1, min(20.0, float(data.get("scroll_factor", 1.0)))),
            natural_scroll=bool(data.get("natural_scroll", False)),
            pointer_acceleration=max(-1.0, min(1.0, float(data.get("pointer_acceleration", 0.0)))),
            flat_acceleration=bool(data.get("flat_acceleration", False)),
            middle_emulation=bool(data.get("middle_emulation", False)),
            left_handed=bool(data.get("left_handed", False)),
        )


@dataclass(frozen=True)
class KdeDeviceCapabilities:
    sys_name: str
    object_path: str
    name: str
    vendor: int
    product: int
    supports_natural_scroll: bool = True
    supports_pointer_accel: bool = True
    supports_flat_accel: bool = True
    supports_adaptive_accel: bool = True
    supports_middle_emulation: bool = True
    supports_left_handed: bool = True


# Plasma 6 Mouse KCM uses a smooth log-like scale for scrollFactor (0.1 .. 20.0)
def scroll_factor_to_slider(factor: float) -> int:
    """Map scrollFactor (0.1..20.0) -> integer slider position (0..100)."""
    clamped = max(0.1, min(20.0, factor))
    # log10(0.1) = -1.0, log10(20.0) ~= 1.30103
    lo, hi = math.log10(0.1), math.log10(20.0)
    pos = (math.log10(clamped) - lo) / (hi - lo)
    return int(round(pos * 100))


def slider_to_scroll_factor(pos: int) -> float:
    """Map integer slider position (0..100) -> scrollFactor (0.1..20.0)."""
    lo, hi = math.log10(0.1), math.log10(20.0)
    val = 10 ** (lo + (max(0, min(100, pos)) / 100.0) * (hi - lo))
    return round(val, 2)


class KWinMouseBackend:
    """Reads and updates per-device KDE Plasma 6 mouse settings via PyQt6.QtDBus."""

    def __init__(self) -> None:
        self.device: Optional[KdeDeviceCapabilities] = None

    @property
    def available(self) -> bool:
        return self.device is not None

    def _bus(self):
        from PyQt6.QtDBus import QDBusConnection

        bus = QDBusConnection.sessionBus()
        if not bus.isConnected():
            raise KdeMouseError("KDE session D-Bus is not connected.")
        return bus

    def _get_prop(self, path: str, iface: str, prop: str) -> Any:
        from PyQt6.QtDBus import QDBusMessage

        bus = self._bus()
        msg = QDBusMessage.createMethodCall(KWIN_SERVICE, path, DBUS_PROPS_IFACE, "Get")
        msg.setArguments([iface, prop])
        reply = bus.call(msg)
        if reply.type() == QDBusMessage.MessageType.ErrorMessage:
            raise KdeMouseError(f"D-Bus Get {prop} failed on {path}: {reply.errorMessage()}")
        args = reply.arguments()
        if not args:
            return None
        val = args[0]
        # PyQt6 returns QDBusVariant for Properties.Get
        return val.variant() if hasattr(val, "variant") else val

    def _get_prop_or(self, path: str, prop: str, default: Any) -> Any:
        try:
            val = self._get_prop(path, KWIN_DEVICE_IFACE, prop)
            return default if val is None else val
        except KdeMouseError:
            return default

    def _set_prop(self, path: str, prop: str, value: Any) -> None:
        from PyQt6.QtDBus import QDBusMessage, QDBusVariant

        bus = self._bus()
        msg = QDBusMessage.createMethodCall(KWIN_SERVICE, path, DBUS_PROPS_IFACE, "Set")
        msg.setArguments([KWIN_DEVICE_IFACE, prop, QDBusVariant(value)])
        reply = bus.call(msg)
        if reply.type() == QDBusMessage.MessageType.ErrorMessage:
            raise KdeMouseError(f"D-Bus Set {prop}={value!r} failed: {reply.errorMessage()}")

    def discover(self, model: DeviceModel = MODEL_APLUS) -> KdeDeviceCapabilities:
        """Find the KWin InputDevice pointer node for the selected Ploopy trackball model."""
        sys_names = self._get_prop(KWIN_MANAGER_PATH, KWIN_MANAGER_IFACE, "devicesSysNames")
        if not isinstance(sys_names, (list, tuple)):
            raise KdeMouseError("KWin InputDeviceManager did not return any input devices.")

        candidates: List[KdeDeviceCapabilities] = []
        for sys_name in sys_names:
            path = f"{KWIN_MANAGER_PATH}/{sys_name}"
            if not bool(self._get_prop_or(path, "pointer", False)):
                continue

            name = str(self._get_prop_or(path, "name", ""))
            vendor = int(self._get_prop_or(path, "vendor", 0) or 0)
            product = int(self._get_prop_or(path, "product", 0) or 0)

            exact = model.matches_usb(vendor, product)
            name_match = model.matches_name(name)
            if not exact and not name_match:
                continue

            cap = KdeDeviceCapabilities(
                sys_name=str(sys_name),
                object_path=path,
                name=name or model.name,
                vendor=vendor,
                product=product,
                supports_natural_scroll=bool(
                    self._get_prop_or(path, "supportsNaturalScroll", True)
                ),
                supports_pointer_accel=bool(
                    self._get_prop_or(path, "supportsPointerAcceleration", True)
                ),
                supports_flat_accel=bool(
                    self._get_prop_or(path, "supportsPointerAccelerationProfileFlat", True)
                ),
                supports_adaptive_accel=bool(
                    self._get_prop_or(path, "supportsPointerAccelerationProfileAdaptive", True)
                ),
                supports_middle_emulation=bool(
                    self._get_prop_or(path, "supportsMiddleEmulation", True)
                ),
                supports_left_handed=bool(self._get_prop_or(path, "supportsLeftHanded", True)),
            )
            if exact:
                self.device = cap
                return cap
            candidates.append(cap)

        if candidates:
            self.device = candidates[0]
            return self.device

        self.device = None
        raise KdeMouseError(
            f"{model.name} pointer device not found in KWin D-Bus "
            "(make sure you are running KDE Plasma Wayland with the trackball connected)."
        )

    def read_settings(self) -> KdeMouseSettings:
        if self.device is None:
            self.discover()
        assert self.device is not None
        path = self.device.object_path
        return KdeMouseSettings(
            scroll_factor=float(self._get_prop_or(path, "scrollFactor", 1.0)),
            natural_scroll=bool(self._get_prop_or(path, "naturalScroll", False)),
            pointer_acceleration=float(self._get_prop_or(path, "pointerAcceleration", 0.0)),
            flat_acceleration=bool(
                self._get_prop_or(path, "pointerAccelerationProfileFlat", False)
            ),
            middle_emulation=bool(self._get_prop_or(path, "middleEmulation", False)),
            left_handed=bool(self._get_prop_or(path, "leftHanded", False)),
        )

    def apply_settings(self, settings: KdeMouseSettings) -> None:
        if self.device is None:
            self.discover()
        assert self.device is not None
        path = self.device.object_path
        cap = self.device

        self._set_prop(path, "scrollFactor", float(settings.scroll_factor))
        if cap.supports_natural_scroll:
            self._set_prop(path, "naturalScroll", bool(settings.natural_scroll))
        if cap.supports_pointer_accel:
            self._set_prop(path, "pointerAcceleration", float(settings.pointer_acceleration))
        if cap.supports_flat_accel and cap.supports_adaptive_accel:
            if settings.flat_acceleration:
                self._set_prop(path, "pointerAccelerationProfileFlat", True)
            else:
                self._set_prop(path, "pointerAccelerationProfileAdaptive", True)
        if cap.supports_middle_emulation:
            self._set_prop(path, "middleEmulation", bool(settings.middle_emulation))
        if cap.supports_left_handed:
            self._set_prop(path, "leftHanded", bool(settings.left_handed))


class MockKdeMouseBackend:
    """In-memory mock KWin mouse backend for offline preview and tests."""

    def __init__(
        self,
        initial: Optional[KdeMouseSettings] = None,
        model: DeviceModel = MODEL_APLUS,
    ) -> None:
        self._settings_by_model: Dict[str, KdeMouseSettings] = {
            model.model_id: KdeMouseSettings(**asdict(initial)) if initial else KdeMouseSettings()
        }
        self._model = model
        self.device = self._make_cap(model)

    def _make_cap(self, model: DeviceModel) -> KdeDeviceCapabilities:
        return KdeDeviceCapabilities(
            sys_name=f"event_{model.model_id}",
            object_path=f"/org/kde/KWin/InputDevice/event_{model.model_id}",
            name=f"{model.name} (Offline Mock)",
            vendor=model.vid,
            product=model.pids[0],
        )

    @property
    def available(self) -> bool:
        return True

    def discover(self, model: DeviceModel = MODEL_APLUS) -> KdeDeviceCapabilities:
        self._model = model
        self.device = self._make_cap(model)
        if model.model_id not in self._settings_by_model:
            self._settings_by_model[model.model_id] = KdeMouseSettings()
        return self.device

    def read_settings(self) -> KdeMouseSettings:
        cur = self._settings_by_model.setdefault(self._model.model_id, KdeMouseSettings())
        return KdeMouseSettings(**asdict(cur))

    def apply_settings(self, settings: KdeMouseSettings) -> None:
        self._settings_by_model[self._model.model_id] = KdeMouseSettings(**asdict(settings))
