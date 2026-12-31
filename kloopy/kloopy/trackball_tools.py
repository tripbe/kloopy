"""The windows that flash, back up and copy a trackball, and what the main window does before and after."""

from __future__ import annotations

import copy
import logging
from dataclasses import replace
from pathlib import Path
from typing import Any, Dict, List, Optional

from PyQt6.QtCore import Qt

from . import file_dialogs, own_names
from .custom_channel import CustomChannelClient
from .flash_settings import carry_gestures, gestures_lost, KeptSettings, no_place_for, own_gesture_layers, put_back
from .hid_device import DiscoveredDevice, HidDeviceError, PloopyDevice
from .keyboard_layouts import known as known_layout, meant_keymap, US as US_LAYOUT
from .macros import decode_buffer, MacroSlot, read_slots
from .pages import BASIC
from .plain_text import QMessageBox


class TrackballToolsMixin:
    """Flashing, firmware backup, copying to another trackball, for MainWindow."""

    def _enter_bootloader_dialog(self) -> None:
        from .build_dialog import BOOT_RESETS
        from .build_pages import MANUAL_BOOT_STEPS

        if self._blocked_in_preview("The bootloader") or self._blocked_by_flash("Flashing mode"):
            return
        if not isinstance(self.device, PloopyDevice) or not self.device.connected:
            return
        if not self._has_custom_fw:
            QMessageBox.information(
                self,
                "Bootloader Jump Unavailable",
                "Rebooting into the bootloader from the app needs the Kloopy firmware.\n\n"
                "Instead: " + MANUAL_BOOT_STEPS.get(self.model.model_id, "hold its boot button while plugging it in.")
                + BOOT_RESETS,
            )
            return
        if not self._confirm_unsaved("restarting the trackball"):
            return
        ans = QMessageBox.question(
            self,
            f"Reboot {self.model.short_name} into Bootloader",
            f"Reboot your {self.model.short_name} into RP2040 UF2 bootloader mode (RPI-RP2 USB drive)?\n\n"
            "To install firmware, the Firmware page is easier: it does this by itself, with a backup.\n\n"
            "Here you copy a firmware file (.uf2) to the RPI-RP2 drive yourself. Have a second mouse or the "
            "keyboard ready.\n\n"
            "To cancel without flashing, simply unplug and replug the trackball.",
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        mode = self._request_bootloader()
        if mode == "off":
            QMessageBox.information(
                self,
                "Bootloader Jump Switched Off",
                "This firmware was built without the bootloader jump (Build & Flash option), so "
                "no program can switch it into flashing mode.\n\nInstead: "
                + MANUAL_BOOT_STEPS.get(self.model.model_id, "hold its boot button while plugging it in.")
                + BOOT_RESETS,
            )
            return
        if not mode:
            QMessageBox.warning(
                self,
                "Bootloader Jump Failed",
                "The trackball did not accept the bootloader command, or it didn't answer: then try again. "
                "This needs Kloopy's firmware; with Ploopy's own: "
                + MANUAL_BOOT_STEPS.get(self.model.model_id, "hold its boot button while plugging it in.")
                + BOOT_RESETS,
            )
            return
        if mode == "confirm":
            self._report("Confirm on the trackball: hold any button for 2 seconds, ball still, then let go.", 12000)
            QMessageBox.information(
                self,
                "Confirm on the Trackball",
                "Hold any button on the trackball for 2 seconds without moving the ball, then let go "
                "(within 10 seconds). It then restarts into flashing mode (RPI-RP2 drive).\n\n"
                "If nothing happens, the request expired and the trackball works as before.",
            )
            return
        self._report(
            "The trackball is in flashing mode: copy a firmware file (.uf2) for it to the RPI-RP2 drive.",
            10000,
        )

    def _add_firmware_file(self, path: Optional[Path] = None) -> None:
        """Keep a .uf2 file in the list on the Firmware page, without flashing it."""
        from . import file_dialogs, firmware_list

        if path is None:
            chosen = file_dialogs.open_file(
                self, "firmware", f"Firmware for the {self.model.short_name}", "UF2 firmware (*.uf2)")
            if not chosen:
                return
            path = Path(chosen)
        try:
            key = firmware_list.add_file(path, self.model)
        except (OSError, ValueError) as exc:
            self._warn("Not Usable Firmware", str(exc))
            return
        self.custom_fw_panel.refresh_firmware_list()
        self.custom_fw_panel.firmware_card.select(key)
        self.show_page("firmware")
        self._report(f"{path.name} is in the list now. Nothing was flashed.", 6000)

    def _open_build_flash_dialog(self, variant_id: str = "", source: str = "", file: Optional[Path] = None,
                                 entry=None) -> None:
        """variant_id: go straight to the check of this ready-made firmware. source: what to
        choose first (build_dialog.READY, FILE, LIBRARY or BUILD). file: go straight to the check
        of this file. entry: the same for something in the firmware library."""
        from .build_pages import FILE, LIBRARY
        from .build_dialog import BuildFlashDialog

        if self._blocked_in_preview("Build & Flash"):
            return
        if not self.model.supports_custom_fw:
            return
        if self._use_open_flash_dialog(variant_id, source, file, entry=entry):
            return
        if not self._confirm_unsaved("opening the firmware window"):
            return
        kept, connected, read_settings, backup = self._flash_tools()

        dlg = BuildFlashDialog(
            self.model,
            called=self._called(),
            reboot_to_bootloader=lambda: connected() and self._reboot_for_flash(),
            boot_state=self._boot_state,
            withdraw=self._withdraw_boot_request,
            telemetry=self.custom_fw_panel.telemetry,
            backup=backup,
            can_backup=connected,
            read_settings=read_settings,
            target_path=lambda: self.device.device_path if connected() else None,
            after_flash=lambda restore: self._reconnect_after_reading() if dlg.brings_settings() else self._after_flash(
                kept["keymap"] if restore else None, kept["macros"] if restore else None,
                kept["settings"] if restore else None,
            ),
            parent=self,
            variant_id=variant_id,
            basic=self.ui_mode == BASIC,
            source=FILE if file is not None else LIBRARY if entry is not None else source,
            macro_use=lambda: self.macro_editor.stored_usage()[:2] if connected() and self._macro_count else None,
        )
        self._show_flash_dialog(dlg)
        if file is not None:
            dlg.check_file(str(file))
        elif entry is not None:
            dlg.check_entry(entry)
        elif variant_id:
            dlg.next()

    def _flash_tools(self, what: str = "flashing", label: str = "pre_flash"):
        """For the flash and the backup window, about the trackball chosen now: (what was backed up,
        connected(), read_settings(), backup())."""
        model_id = self.model.model_id
        kept: Dict[str, Any] = {"keymap": None, "macros": None, "settings": None}

        def connected() -> bool:
            """The trackball this window is for; Kloopy may have found another one since."""
            return (isinstance(self.device, PloopyDevice) and self.device.connected
                    and self.model.model_id == model_id)

        def read_settings() -> Optional[KeptSettings]:
            """None: the trackball doesn't run Kloopy's firmware."""
            if not self._has_custom_fw:
                return None
            client = CustomChannelClient(self.device.xfer)
            tel = client.probe_telemetry()
            if tel is None:
                raise HidDeviceError("the trackball's settings can't be read")
            wide = self.model.gesture_cells_col >= 0
            return KeptSettings(client.read_all(), tel,
                                own_gesture_layers(self.model, self.device.get_keymap(), self.device.key_layout) if wide else [])

        def backup() -> Optional[str]:
            # VIA resets the button map when the firmware's build date changes, and holding a button
            # while plugging in resets everything: keep what the trackball holds now, not when the
            # window opened
            if not self._confirm_unsaved(what):
                return None
            keymap = [list(r) for r in self.device.get_keymap()]
            macros = slots = None
            if self._macro_count:
                names = self.macro_names_store.get(self.model.model_id, self._names_of)
                slots = read_slots(self.device, self._macro_count, names,
                                   self._macro_layouts.get(self.model.model_id, self._names_of))
                macros = slots if any(m.steps or m.name for m in slots) else None
            settings = read_settings()  # can't be read: no backup, so no flash
            path = self.store.save_full_backup(
                replace(self._full_profile(label), keymap=keymap, macros=slots,
                        custom_config=copy.deepcopy(settings.config) if settings else None), label, self._serial)
            kept.update(keymap=keymap, macros=macros, settings=settings)
            return str(path)

        return kept, connected, read_settings, backup

    def _open_backup_dialog(self) -> None:
        """Read everything on the trackball into the firmware library (backup_dialog.py)."""
        from .backup_dialog import BackupDialog, available

        if not available() or self._blocked_in_preview("Backing up the trackball"):
            return
        if not self.model.supports_custom_fw or self._use_open_flash_dialog(kind="backup"):
            return
        kept, connected, _read_settings, backup = self._flash_tools()
        if not connected():
            self._report("Connect the trackball first.")
            return

        def before() -> Optional[str]:
            if not connected():
                raise HidDeviceError("the trackball is no longer connected")
            return backup()

        def after(restore: bool) -> str:
            if restore:
                return self._after_flash(kept["keymap"], kept["macros"], kept["settings"])
            return self._reconnect_after_reading()

        dlg = BackupDialog(
            self.model,
            called=self._called(),
            reboot_to_bootloader=lambda: connected() and self._reboot_for_flash(),
            telemetry=self.custom_fw_panel.telemetry,
            before=before, after=after, boot_state=self._boot_state, withdraw=self._withdraw_boot_request, parent=self,
            target_path=lambda: self.device.device_path if connected() else None,
        )
        self._show_flash_dialog(dlg)

    def _other_trackballs(self) -> List[DiscoveredDevice]:
        """The other connected trackballs of the model in the window."""
        if not isinstance(self.device, PloopyDevice) or not self.device.connected:
            return []
        return [d for d in self._find_trackballs()
                if d.model.model_id == self.model.model_id and d.path != self.device.device_path]

    def _offer_copy(self) -> None:
        """Copying is only offered with a second trackball of the same model there."""
        try:
            there = self._preview is None and bool(self._other_trackballs())
        except Exception as exc:
            self._log(f"Looking for other trackballs failed: {exc}", logging.WARNING)
            there = False
        self.act_copy.setVisible(there)
        self.profiles_tab.btn_copy.setVisible(there)

    def _select_trackball(self, found: DiscoveredDevice) -> bool:
        """Switch the window to a connected trackball, like choosing it in the list. False: it stayed where it
        was, as the user cancelled the question about unsaved changes."""
        def place(path) -> int:
            items = [self.device_combo.itemData(i) for i in range(self.device_combo.count())]
            return next((i for i, d in enumerate(items) if d and d[0] == "hid" and d[2] == path), -1)

        now = getattr(self.device, "device_path", None)
        if place(found.path) < 0:  # plugged in after the list was made
            self.refresh_device_list(connect_initial=False)
            self._device_combo_index = place(now)
        index = place(found.path)
        if index < 0:
            return False
        self._syncing_device_combo = True
        self.device_combo.setCurrentIndex(index)
        self._syncing_device_combo = False
        self._select_device_from_combo(index, searching=True)
        return getattr(self.device, "device_path", None) == found.path

    def _open_copy_dialog(self) -> None:
        """Copy the setup to another trackball of the same model (copy_dialog.py)."""
        from .copy_dialog import CopyDialog

        if self._blocked_in_preview("Copying to another trackball") or self._use_open_flash_dialog(kind="copy"):
            return
        if not self._other_trackballs():
            self._report(f"Connect a second {self.model.short_name} first.")
            self._offer_copy()
            return
        source_device = self.device

        def select(found: DiscoveredDevice) -> bool:
            nonlocal source_device
            done = self._select_trackball(found)
            source_device = self.device
            return done

        def source():
            return self.device if self.device is source_device and self.device.connected else None

        def open_device(found: DiscoveredDevice):
            dev = self._device_for(found)
            try:
                dev.connect()
                # connect() looks for the model elsewhere when the path is gone: that could be the source
                if dev.device_path != found.path or dev.device_path == source_device.device_path:
                    raise HidDeviceError("it is no longer where it was")
            except Exception:
                dev.close()
                raise
            return dev

        old_names = own_names.OwnNames()  # of the trackball that is overwritten

        def names_follow(serial: str, putting_back: bool) -> None:
            model_id, base = self.model.model_id, self.store.base_dir
            own_names.write(old_names if putting_back else own_names.read(model_id, self._names_of, base),
                            model_id, serial, base)

        def save_backup(setup) -> Path:
            nonlocal old_names
            old_names = own_names.read(self.model.model_id, dlg.target_serial, self.store.base_dir)
            macros = [MacroSlot(old_names.macros.get(i, ""), steps, known_layout(old_names.macro_layouts.get(i)))
                      for i, steps in enumerate(decode_buffer(setup.macros, setup.macro_count))]
            return self.store.save_full_backup(
                replace(self._full_profile("pre_copy"), keymap=setup.keymap, macros=macros,
                        layer_names=self._names_of_layers(len(setup.keymap), dlg.target_serial),
                        layer_action_names=old_names.actions,
                        custom_config=copy.deepcopy(setup.settings.config) if setup.settings else None),
                "pre_copy", dlg.target_serial)

        dlg = CopyDialog(self.model, source=source, in_window=lambda: self._in_window()[0], others=self._other_trackballs, open_device=open_device, select=select,
                         before=lambda: self._confirm_unsaved("copying to another trackball"), save_backup=save_backup,
                         parent=self)
        dlg.named.connect(self._names_changed)
        dlg.arrived.connect(names_follow)
        dlg.convertRequested.connect(self._convert_other_trackball)
        self._show_flash_dialog(dlg)
        dlg.start()

    def _convert_other_trackball(self, found: DiscoveredDevice) -> None:
        """After copying to it: the window switches to that one, then asks as always."""
        dlg = self._build_flash_dialog
        if dlg is not None:
            dlg.close()
        if self._select_trackball(found):
            self.convert_from_trackball()
        else:
            self._report("Choose the other trackball in the list, then use File › Convert for Another System….", 10000)

    def _reconnect_after_reading(self) -> str:
        """Nothing was written, or what was flashed brought its own settings: only connect."""
        self.reconnect_device()
        if not self.device.connected:
            raise HidDeviceError("the app could not reconnect to the trackball (try “Find trackballs”)")
        return "Reconnected."

    def _show_flash_dialog(self, dlg) -> None:
        dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self._release_button_test()
        # If the dialog ends without a completed flash (cancelled, or the trackball came back
        # outside the dialog), the window may still show the old firmware: rescan on close.
        dlg.stageChanged.connect(self._on_flash_stage)
        flashed = {"ok": False}
        dlg.flashed.connect(lambda: flashed.update(ok=True))
        if dlg.kind != "copy":  # that one never touches the trackball in the window
            dlg.finished.connect(lambda _r: None if flashed["ok"] else self._rescan_after_flash_dialog())
        dlg.finished.connect(lambda _r: self.custom_fw_panel.refresh_firmware_list())
        self._build_flash_dialog = dlg  # keep a reference while it is open
        dlg.show()

    def _rescan_after_flash_dialog(self) -> None:
        self._log("Build & Flash closed: looking for the trackball again")
        self.refresh_device_list()

    def _after_flash(
        self, keymap: Optional[List[List[int]]], macros: Optional[List[MacroSlot]] = None,
        settings: Optional[KeptSettings] = None,
    ) -> str:
        """Reconnect after Build & Flash and optionally write back what the flash reset.

        Returns a one-line result for the Build & Flash log.
        """
        self.reconnect_device()
        if not self.device.connected:
            raise HidDeviceError("the app could not reconnect to the trackball (try “Find trackballs”)")
        if settings is not None and keymap is not None and self._has_custom_fw:
            keymap, config = carry_gestures(self.model, keymap, settings.config)
            settings = replace(settings, config=config)
        # first, because a problem with them never stops the button map
        settings_said = self._settings_after_flash(settings) if settings is not None else ""
        return self._map_after_flash(keymap, macros) + settings_said

    def _settings_after_flash(self, kept: KeptSettings) -> str:
        said = self._put_settings_back(kept)
        lost = "" if self.model.gesture_cells_col >= 0 else gestures_lost(
            kept, "are in the pre_flash backup", layer_0=not self._has_custom_fw)
        return f"{said} {lost}" if lost else said

    def _put_settings_back(self, kept: KeptSettings) -> str:
        panel = self.custom_fw_panel
        if not self._has_custom_fw or panel.client is None:
            return " Kloopy's settings have no place in this firmware; they are in the pre_flash backup."
        said, tel = "", panel.telemetry
        try:
            written, failed = put_back(kept, panel.client, tel)
            if written:
                panel.load_config_into_ui(panel.client.read_all())
                panel.mark_saved()
                panel.configEdited.emit()
                said = " Restored your settings."
            if failed:
                said = f" Settings NOT restored: {failed}; import the pre_flash backup to try again."
        except Exception as exc:
            self._log(f"Restoring settings failed: {exc}", logging.WARNING)
            said = f" Settings NOT restored ({exc}); import the pre_flash backup to get them back."
        gone = no_place_for(kept, tel)
        return said + (f" This firmware has no place for: {gone}. They are in the pre_flash backup." if gone else "")

    def _map_after_flash(self, keymap: Optional[List[List[int]]], macros: Optional[List[MacroSlot]]) -> str:
        def restore_macros() -> str:
            # after the button map, so a macro problem can't stop the map restore
            if macros is None or not self._macro_count:
                return ""
            current = [s.to_dict()["steps"] for s in self.macro_editor.saved_slots()]
            wanted = [s.to_dict()["steps"] for s in macros[: self._macro_count]]
            if current[: len(wanted)] == wanted:
                return ""
            try:
                self._write_macros(macros)
            except (HidDeviceError, ValueError) as exc:
                self._log(f"Restoring macros failed: {exc}", logging.WARNING)
                return f" Macros NOT restored ({exc}); import the pre_flash backup to get them back."
            return " Restored your macros."

        layout = self.device.key_layout
        if keymap is None and (self._is_left() or layout != US_LAYOUT) \
                and self.keymap == meant_keymap([self._shipped(i).keys for i in range(len(self.keymap))], layout):
            # the new firmware's buttons are for the right hand and a US keyboard
            self._write_full_keymap([self._layer_defaults(i).keys for i in range(len(self.keymap))], hold=False,
                                    status_msg="Set the default button map for your hand and keyboard.")
            return ("Reconnected. The button map has its defaults" + (", for the left hand." if self._is_left() else ".")
                    + restore_macros())
        if keymap is None:
            return "Reconnected. Button map left as the new firmware set it." + restore_macros()
        n = len(self.keymap)  # the new firmware's layer count
        # fit_row: a backup from before (or without) the gesture cells gets the factory ones
        restored = [self.model.fit_row(r, layer) for layer, r in enumerate(keymap[:n])]
        while len(restored) < n:
            restored.append([0x0001] * self.model.cols)
        if restored == self.keymap:
            return "Reconnected. Button map was not reset by the flash; nothing to restore." + restore_macros()
        self._write_full_keymap(restored, record_undo=True, hold=False,
                                status_msg="Restored your button map after flashing.")
        if self.device.get_keymap() != restored:
            raise HidDeviceError("writing the button map back did not stick; import the pre_flash backup")
        dropped = len(keymap) - n
        extra = f" ({dropped} layer(s) beyond the new layer count were not restored)" if dropped > 0 else ""
        return f"Reconnected. Restored your button map{extra}.{restore_macros()}"

    def _request_bootloader(self) -> str:
        """Ask the trackball to enter its bootloader: "jump" (firmware from before the
        guard reboots at once), "confirm" (waits for a 2 s button hold on the trackball),
        "off" (built without the jump) or "" (no custom firmware, no answer, or it refused)."""
        if (
            not isinstance(self.device, PloopyDevice)
            or not self.device.connected
            or not self._has_custom_fw
        ):
            return ""
        try:
            tel = CustomChannelClient(self.device.xfer).probe_telemetry(strict=True)
        except HidDeviceError:
            return ""  # not "jump": it may be one that waits for the hold
        mode = tel.boot_mode if tel else "jump"
        if mode == "off":
            return "off"
        self._release_button_test()
        try:
            self.device.jump_to_bootloader(close=mode == "jump")
        except HidDeviceError:
            return ""
        if mode == "jump":
            self.status_badge.setText("Bootloader (RPI-RP2)")
        return mode

    def _boot_state(self) -> Optional[int]:
        """The firmware's bootloader confirmation state (BOOT_*), None if it can't be read."""
        if not isinstance(self.device, PloopyDevice) or not self.device.connected:
            return None
        try:
            tel = CustomChannelClient(self.device.xfer).probe_telemetry()
        except Exception:
            return None
        return tel.boot_state if tel else None

    def _withdraw_boot_request(self) -> None:
        if isinstance(self.device, PloopyDevice) and self.device.connected:
            CustomChannelClient(self.device.xfer).withdraw_boot_request()

    def _reboot_for_flash(self):
        """Used by the Build & Flash dialog: True (asked, reboots at once), "confirm",
        "off" or False; see BuildFlashDialog."""
        mode = self._request_bootloader()
        return {"jump": True, "confirm": "confirm", "off": "off"}.get(mode, False)

    def _restore_factory_defaults(self) -> None:
        ans = QMessageBox.question(
            self,
            "Reset button map",
            f"Reset all {len(self.keymap)} layers on the {self.model.name} to defaults?\n"
            "(A backup of your current button map will be saved first.)",
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        backup = self._save_backup_or_warn(self._snapshot().profile, "pre_factory_reset")
        if backup is None:
            return
        self._write_full_keymap(
            [self._layer_defaults(i).keys for i in range(len(self.keymap))],
            record_undo=True,
            hold=False,  # it asked
            status_msg=f"Reset the button map. Backup saved to {backup.name}",
        )
