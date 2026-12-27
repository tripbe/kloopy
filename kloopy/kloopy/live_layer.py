"""Switch a trackball to another layer from the computer: out of a layer without a way back.

Used by both tray menus, the layer tabs and `kloopy --layer N`. Opens its own short-lived
connection, so it works beside the gesture guide, whose reader thread owns the guide's.
"""

from __future__ import annotations

from typing import Optional

from .custom_channel import CustomChannelClient
from .hid_device import HidDeviceError, PloopyDevice, list_connected_ploopy_devices

NOT_YET = ("this trackball's firmware can't switch layers from the computer yet (flash the current one in "
           "Build & Flash). Until then: unplug it and plug it in again, it starts on layer 0.")


def result_text(ok: bool, name: str, layer: int) -> str:
    if ok:
        return f"{name}: layer {layer}" + (", drag scroll and sniper off" if layer == 0 else "")
    return f"{name}: " + ("drag scroll and sniper are off, but " if layer == 0 else "") + NOT_YET


def go_to_layer(layer: int, model_id: Optional[str] = None, path: Optional[str] = None):
    """(ok, text) for the first trackball that matches."""
    found = [d for d in list_connected_ploopy_devices()
             if (not model_id or d.model.model_id == model_id) and (not path or d.path == path)
             and d.model.supports_custom_fw]
    problem = "No connected trackball found."
    for d in found:
        dev = PloopyDevice(device_path=d.path, model=d.model)
        try:
            info = dev.connect()
            if layer >= info.layer_count:
                problem = f"{d.model.short_name} has layers 0 to {info.layer_count - 1}."
                continue
            client = CustomChannelClient(dev.xfer)
            if client.probe_telemetry() is None:
                problem = f"{d.model.short_name}: this needs Kloopy's custom firmware."
                continue
            ok = client.go_to_layer(layer)
            return ok, result_text(ok, d.model.short_name, layer)
        except (HidDeviceError, OSError) as exc:
            problem = f"{d.model.short_name}: {exc}"
        finally:
            dev.close()
    return False, problem


def set_learning(mode: int, model_id: Optional[str] = None, path: Optional[str] = None):
    """(ok, text): the gesture guide's "Learn gestures" (custom_channel.AUTO_LEARN,
    AUTO_PRACTICE or AUTO_OFF) for the first trackball that matches, over an own connection.
    Works only while the guide holds its event lease."""
    from .custom_channel import AUTO_OFF
    from .hud import learning_text

    found = [d for d in list_connected_ploopy_devices()
             if (not model_id or d.model.model_id == model_id) and (not path or d.path == path)
             and d.model.supports_custom_fw]
    problem = "No connected trackball found."
    for d in found:
        dev = PloopyDevice(device_path=d.path, model=d.model)
        try:
            dev.connect()
            ok = CustomChannelClient(dev.xfer).set_learning(mode)
            return ok, learning_text(ok, d.model.short_name, mode != AUTO_OFF)
        except (HidDeviceError, OSError) as exc:
            problem = f"{d.model.short_name}: {exc}"
        finally:
            dev.close()
    return False, problem
