"""CLI & GUI entrypoint for Ploopy Trackball Configurator (A+, Adept and Nano 2)."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys
from typing import Optional

from .custom_channel import (
    CAP_RUNTIME,
    RT_ACTION_OFF,
    RT_ACTION_ON,
    RT_ACTION_TOGGLE,
    RT_TARGET_DRAG_SCROLL,
    RT_TARGET_SNIPER,
    CustomChannelClient,
)
from .devices import DeviceModel, MODEL_APLUS, MODELS_BY_ID
from .hid_device import (
    HidDeviceError,
    MockPloopyDevice,
    PloopyDevice,
    list_connected_ploopy_devices,
)
from .keycodes import describe_keycode, format_keycode
from .macros import MACRO_LAYOUTS_FILE, MacroNames, MacroSlot, read_slots, slot_layouts, write_slots
from .profiles import Profile, ProfileStore, load_layout_json, save_layout_json


def _open_cli_device(device_id: Optional[str]) -> PloopyDevice:
    discovered = list_connected_ploopy_devices()
    if device_id:
        model = MODELS_BY_ID[device_id]
        match = next((d for d in discovered if d.model.model_id == model.model_id), None)
        if match:
            return PloopyDevice(device_path=match.path, model=match.model)
        return PloopyDevice(model=model)
    if discovered:
        return PloopyDevice(device_path=discovered[0].path, model=discovered[0].model)
    return PloopyDevice(model=MODEL_APLUS)


def run_cli_check(device_id: Optional[str] = None) -> int:
    discovered = list_connected_ploopy_devices()
    if device_id:
        discovered = [d for d in discovered if d.model.model_id == device_id]

    if not discovered:
        print("No connected Ploopy VIA devices found.", file=sys.stderr)
        return 1

    for disc in discovered:
        dev = PloopyDevice(device_path=disc.path, model=disc.model)
        try:
            info = dev.connect()
            km = dev.get_keymap()
            telemetry = (
                CustomChannelClient(dev.xfer).probe_telemetry()
                if info.model.supports_custom_fw
                else None
            )
        except HidDeviceError as exc:
            print(f"Error ({disc.path}): {exc}", file=sys.stderr)
            continue
        finally:
            dev.close()

        fw_str = (
            f"Custom KDE FW v{telemetry.protocol_version} (Active L{telemetry.active_layer}, {telemetry.current_cpi} DPI)"
            if telemetry
            else "Stock VIA Firmware"
        )
        print(
            f"Connected: {info.name} [{info.model.model_id}] ({info.path}) — "
            f"VIA v{info.protocol_version}, {info.layer_count} layers, {fw_str}"
        )
        for layer_idx, row in enumerate(km):
            non_trns = [(c, kc) for c, kc in enumerate(row) if kc != 0x0001]
            if not non_trns:
                print(f"  Layer {layer_idx}: (all transparent)")
                continue
            print(f"  Layer {layer_idx}:")
            for col, kc in enumerate(row):
                btn = info.model.buttons[col]
                print(
                    f"    #{col + 1} col {col} ({btn.name:18s}): "
                    f"{format_keycode(kc):26s} [0x{kc:04X}]  {describe_keycode(kc)}"
                )
    return 0


def _cli_settings(dev):
    """The settings kept on the trackball; None with Ploopy's own firmware."""
    client = CustomChannelClient(dev.xfer)
    return client.read_all() if client.probe_telemetry(strict=True) is not None else None


def run_cli_export(
    out_path: Path, via_format: bool = False, device_id: Optional[str] = None
) -> int:
    dev = _open_cli_device(device_id)
    try:
        info = dev.connect()
        km = dev.get_keymap()
        settings = _cli_settings(dev)
        macros = read_slots(dev, info.macro_count, MacroNames().get(info.model.model_id, getattr(dev, "_serial", "")),
                            MacroNames(filename=MACRO_LAYOUTS_FILE).get(info.model.model_id, getattr(dev, "_serial", "")))
    except HidDeviceError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    finally:
        dev.close()

    model = info.model
    profile = Profile(
        name=out_path.stem.replace(".layout", ""),
        keymap=km,
        layer_names=[
            model.layer_names[i] if i < len(model.layer_names) else f"Layer {i}"
            for i in range(len(km))
        ],
        device=model.model_id,
        macros=macros if any(m.steps for m in macros) else None,
        custom_config=settings,
    )
    save_layout_json(out_path, profile, via_format=via_format)
    fmt = "VIA layout JSON" if via_format else "layout JSON"
    print(f"Saved {model.short_name} {fmt} to {out_path}")
    return 0


def run_cli_import(in_path: Path, device_id: Optional[str] = None) -> int:
    expected: Optional[DeviceModel] = MODELS_BY_ID[device_id] if device_id else None
    try:
        profile = load_layout_json(in_path, expected_model=expected)
    except Exception as exc:
        print(f"Error loading {in_path}: {exc}", file=sys.stderr)
        return 1

    dev = _open_cli_device(device_id or profile.device)
    try:
        info = dev.connect()
        if info.model.model_id != profile.device:
            print(
                f"Error: {in_path} is for {profile.model.name}, "
                f"but connected device is {info.model.name}",
                file=sys.stderr,
            )
            return 1
        if profile.layer_indices:
            print(f"Error: {in_path} holds single layers. Import it in Kloopy's window, where you choose "
                  "the layers it goes to.", file=sys.stderr)
            return 1
        # again for the firmware that is running: it may have gesture cells, or none
        profile = load_layout_json(in_path, expected_model=info.model)
        for note in profile.import_notes:
            print(f"Note: {note}", file=sys.stderr)
        current = dev.get_keymap()
        current_macros = read_slots(dev, info.macro_count, MacroNames().get(info.model.model_id, getattr(dev, "_serial", "")),
                            MacroNames(filename=MACRO_LAYOUTS_FILE).get(info.model.model_id, getattr(dev, "_serial", "")))
        settings = _cli_settings(dev)
        backup = ProfileStore().save_full_backup(
            Profile(name="", keymap=current, layer_names=list(info.model.layer_names[: len(current)]),
                    device=info.model.model_id, custom_config=settings,
                    macros=current_macros if info.macro_count else None),
            label=f"cli_import_{in_path.stem}",
        )
        dev.set_keymap(profile.keymap[: info.layer_count])
        if profile.macros is not None:
            slots = list(profile.macros[: info.macro_count])
            slots += [MacroSlot() for _ in range(info.macro_count - len(slots))]
            write_slots(dev, slots, info.macro_buffer_size)
            MacroNames().set(info.model.model_id, {i: m.name for i, m in enumerate(slots) if m.name},
                             getattr(dev, "_serial", ""))
            MacroNames(filename=MACRO_LAYOUTS_FILE).set(info.model.model_id, slot_layouts(slots),
                                                             getattr(dev, "_serial", ""))
        if profile.custom_config is not None:
            if settings is None:
                print("Note: the settings in the file need Kloopy's firmware; they were left out.", file=sys.stderr)
            else:
                client = CustomChannelClient(dev.xfer)
                client.probe_telemetry(strict=True)  # finds out which settings this firmware has
                profile.custom_config.keep_unsaid(settings)
                client.write_all(profile.custom_config, save=True)
    except HidDeviceError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    finally:
        dev.close()

    print(
        f"Imported '{profile.name}' from {in_path} to {info.model.name} (backup: {backup})"
    )
    return 0


_RT_ACTIONS = {"off": RT_ACTION_OFF, "on": RT_ACTION_ON, "toggle": RT_ACTION_TOGGLE}


def run_cli_runtime(target: int, action: str, device_id: Optional[str] = None) -> int:
    """Switch live drag scroll / sniper on the first trackball whose firmware supports it.

    Meant for KDE global shortcuts (System Settings > Shortcuts > Add Command), e.g.
    `kloopy --device nano2 --drag-scroll toggle`.
    """
    discovered = list_connected_ploopy_devices()
    if device_id:
        discovered = [d for d in discovered if d.model.model_id == device_id]
    discovered = [d for d in discovered if d.model.supports_custom_fw]
    name = "drag scroll" if target == RT_TARGET_DRAG_SCROLL else "sniper"
    for disc in discovered:
        dev = PloopyDevice(device_path=disc.path, model=disc.model)
        try:
            dev.connect()
            client = CustomChannelClient(dev.xfer)
            tel = client.probe_telemetry()
            if tel is None or not tel.has(CAP_RUNTIME):
                continue
            client.set_runtime(target, _RT_ACTIONS[action])
            tel = client.probe_telemetry()
            state = tel.drag_scroll_active if target == RT_TARGET_DRAG_SCROLL else tel.sniper_active
            print(f"{disc.model.short_name}: {name} {'on' if state else 'off'}")
            return 0
        except HidDeviceError as exc:
            print(f"Error ({disc.path}): {exc}", file=sys.stderr)
        finally:
            dev.close()
    print(
        f"No connected trackball with KDE custom firmware v2 found to switch {name}"
        + (f" (--device {device_id})" if device_id else ""),
        file=sys.stderr,
    )
    return 1


def window_name() -> str:
    """The main window's name for single_window.claim, one per user."""
    from .hud import instance_name

    return instance_name() + "-window"


def run_hud_settings(qt_args) -> int:
    """Just the gesture guide's settings window, as a normal window (no layer-shell)."""
    # started by the guide, which set this for its own layer-shell ring: children inherit
    # the environment, and with it this window would become a layer surface again
    os.environ.pop("QT_WAYLAND_SHELL_INTEGRATION", None)
    from PyQt6.QtWidgets import QApplication

    from .hud import install_error_log, instance_name
    from .hud_settings_dialog import HudSettingsDialog

    install_error_log("the gesture guide's settings window")
    from .single_window import bring_to_front, claim

    app = QApplication([sys.argv[0], *qt_args])
    from . import wheel_guard

    wheel_guard.install(app)
    app.setApplicationName("kloopy")
    app.setDesktopFileName("kloopy")
    single = claim(instance_name() + "-settings")
    if single is None:
        return 0  # already open: it comes to the front
    dialog = HudSettingsDialog()
    single.showRequested.connect(lambda token: bring_to_front(dialog, token))
    dialog.exec()
    single.close()
    wheel_guard.remove(app)
    return 0


def main(argv: list[str] | None = None) -> int:
    # A windowed (frozen) executable has no console: printing must not crash it
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    # Output piped or redirected on Windows uses the ANSI code page (cp1252), which has no
    # "→" or "—": write such characters as "?" instead of crashing (kloopy --check | more)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    from . import resources

    resources.add_tool_paths()
    raw = list(sys.argv[1:] if argv is None else argv)
    if raw[:1] == ["--cloud-build"]:
        # the installed app's stand-in for "python -m kloopy.cloud_build" (see resources)
        from .cloud_build import main as cloud_main

        return cloud_main(raw[1:])

    parser = argparse.ArgumentParser(
        description="Kloopy: KDE/Qt6 configurator for Ploopy trackballs (A+, Adept and Nano 2)"
    )
    parser.add_argument(
        "--device",
        choices=sorted(MODELS_BY_ID.keys()),
        default=None,
        help="Target device model (aplus, adept or nano2)",
    )
    parser.add_argument(
        "--drag-scroll",
        choices=sorted(_RT_ACTIONS),
        help="Switch live drag scroll on the trackball (custom firmware v2) and exit; "
        "bind to a KDE global shortcut",
    )
    parser.add_argument(
        "--sniper",
        choices=sorted(_RT_ACTIONS),
        help="Switch live sniper DPI on the trackball (custom firmware v2) and exit",
    )
    parser.add_argument(
        "--layer",
        type=int,
        choices=range(16),
        metavar="N",
        help="Switch the trackball to layer N and exit; 0 also ends drag scroll and sniper. Bind "
        "`kloopy --layer 0` to a keyboard shortcut to get out of a layer without a way back",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Read and print connected Ploopy trackball keymaps to stdout (read-only) and exit",
    )
    parser.add_argument(
        "--export-json",
        metavar="FILE",
        help="Save the current Ploopy layout to a JSON file and exit",
    )
    parser.add_argument(
        "--via-format",
        action="store_true",
        help="With --export-json, write usevia.app compatible .layout.json format",
    )
    parser.add_argument(
        "--import-json",
        metavar="FILE",
        help="Import a layout JSON file (native or VIA format) and write it to the trackball",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Launch in offline mock preview mode without touching hardware",
    )
    parser.add_argument(
        "--layer-gestures",
        action="store_true",
        help="With --offline --device nano2: preview the experimental \"gestures per layer\" "
        "firmware (8 gesture cells per layer in the button map)",
    )
    parser.add_argument(
        "--midi",
        action="store_true",
        help="With --offline: preview the firmware with MIDI controls",
    )
    parser.add_argument(
        "--hud",
        action="store_true",
        help="Run the on-screen gesture guide (shows the gesture actions while the gesture "
        "button is held; needs firmware with gesture events)",
    )
    parser.add_argument(
        "--hud-settings",
        action="store_true",
        help="Open only the on-screen gesture guide's settings window (the guide's tray icon "
        "uses this where its own windows can't be normal windows)",
    )
    parser.add_argument(
        "--tray",
        action="store_true",
        help="Start minimized in the system tray (macOS: menu bar)",
    )
    parser.add_argument(
        "--switch-profile",
        metavar="FILE",
        help="Put a saved profile on the trackball, after a backup, in Kloopy's window (the gesture guide's "
        "menu uses this). FILE is its file name in the profiles folder, without a path",
    )
    parser.add_argument("--selftest", action="store_true", help=argparse.SUPPRESS)  # selftest.py: does this build work
    # Unknown options are left for Qt (e.g. -style fusion, -platform offscreen)
    args, qt_args = parser.parse_known_args(argv)
    bad = [a for a in qt_args if a.startswith("--")]
    if bad:
        parser.error(f"unrecognized arguments: {' '.join(bad)}")
    if args.selftest:
        from .selftest import run as run_selftest

        return run_selftest(qt_args)

    if args.drag_scroll:
        return run_cli_runtime(RT_TARGET_DRAG_SCROLL, args.drag_scroll, device_id=args.device)
    if args.sniper:
        return run_cli_runtime(RT_TARGET_SNIPER, args.sniper, device_id=args.device)
    if args.layer is not None:
        from .live_layer import go_to_layer

        ok, text = go_to_layer(args.layer, model_id=args.device)
        print(text, file=sys.stdout if ok else sys.stderr)
        return 0 if ok else 1
    if args.check:
        return run_cli_check(device_id=args.device)
    if args.export_json:
        return run_cli_export(
            Path(args.export_json), via_format=args.via_format, device_id=args.device
        )
    if args.import_json:
        return run_cli_import(Path(args.import_json), device_id=args.device)
    if args.hud:
        from . import platform_support
        from .hud import build_hud

        platform_support.windows_mark_running()
        platform_support.windows_restart_after_update("--hud")
        hud_app = build_hud(qt_args)
        return 0 if hud_app is None else hud_app.exec()
    if args.hud_settings:
        return run_hud_settings(qt_args)

    from PyQt6.QtCore import QTimer
    from PyQt6.QtWidgets import QApplication
    from . import platform_support
    from .main_window import MainWindow
    from .single_window import bring_to_front, claim

    from .log_pane import get_logger, setup_file_logging
    from .profiles import default_config_dir

    app = QApplication([sys.argv[0], *qt_args])
    platform_support.windows_mark_running()
    single = None
    if not (args.offline or args.device):  # a second window would have its own idea of what is saved
        single = claim(window_name(), args.switch_profile or "")
        if single is None:
            return 0  # already open, perhaps hidden in the tray: it comes to the front
    log_path = setup_file_logging(default_config_dir())

    def _log_uncaught(exc_type, exc, tb):
        get_logger().error("Unexpected error", exc_info=(exc_type, exc, tb))
        sys.__excepthook__(exc_type, exc, tb)

    sys.excepthook = _log_uncaught
    get_logger().info(f"Kloopy started (log file: {log_path})")

    from . import wheel_guard

    wheel_guard.install(app)
    app.setApplicationName("kloopy")
    app.setApplicationDisplayName("Kloopy")
    app.setDesktopFileName("kloopy")

    if args.offline:
        model = MODELS_BY_ID[args.device] if args.device else MODEL_APLUS
        win = MainWindow(device=MockPloopyDevice(model=model, layer_gestures=args.layer_gestures, midi=args.midi))
    elif args.device:
        win = MainWindow(device=_open_cli_device(args.device))
    else:
        win = MainWindow()
    if single is not None:
        single.showRequested.connect(lambda token: bring_to_front(win, token))
        single.profileRequested.connect(win.switch_profile)
        if args.switch_profile:
            args.tray = False
            QTimer.singleShot(0, lambda: win.switch_profile(args.switch_profile))

    if args.tray and win.tray_icon is not None:
        win._close_to_tray = True  # for this start only
        win.update_tray_icon()
    else:
        win.show()
        if "mode" not in ProfileStore().load_ui_state():  # first start, or first after the update
            QTimer.singleShot(0, win.ask_ui_mode)
    from .guide_news import GuideNews

    news = GuideNews()
    code = app.exec()
    news.close()
    wheel_guard.remove(app)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
