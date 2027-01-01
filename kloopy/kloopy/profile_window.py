"""Profiles, layer files and presets in the main window: save, open, import, export, back up and restore."""

from __future__ import annotations

import copy
import json
from dataclasses import replace
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from PyQt6.QtWidgets import QDialog, QInputDialog

from . import button_messages, file_dialogs, ring_icons
from .basic_ui import basic_name
from .custom_channel import CAP_TAPHOLD, LongFlicks, MidiControls, MoreSettings
from .github_dialog import GitHubFilesDialog, read_capped
from .github_files import GitHubError
from .hid_device import HidDeviceError, MockPloopyDevice, PloopyDevice
from .keycodes import action_names
from .layer_transfer import (
    file_layers, file_macros, file_taphold, keep_layers, layer_summary, make_layer_profile, plan_import,
)
from .layer_views import layer_short_name, LayerPickDialog
from .macros import load_action_names, load_layer_action_names, MacroSlot, risky_steps, save_layer_action_names
from .plain_text import QMessageBox
from .preset_preview import detect_kind, detect_us_layout, KIND_PRESETS, PreviewContext
from .preview_mode import TrackballSnapshot
from .profiles import (
    load_layout_json, load_whole_layout_json, prefixed_profile_name, Profile, profile_name_prefix, save_layout_json,
)


class ProfileWindowMixin:
    """Everything that puts a file on the trackball or the trackball into a file, for MainWindow."""

    def _refresh_profile_list(self, select: Optional[Path] = None) -> None:
        self.profiles_tab.refresh(select)
        self._rebuild_tray_menu()

    def _save_profile(self) -> None:
        if not self._macros_or_ask("Save Profile"):
            return
        prefix = profile_name_prefix(self.model.short_name)
        name, ok = QInputDialog.getText(
            self,
            "Save Profile",
            f"Name (optional, e.g. KDE-Daily). Saved as “{prefix} <name>”:",
        )
        if not ok:
            return
        full = base = prefixed_profile_name(self.model.short_name, name)
        n = 1
        while self.profile_store.profile_path(full).exists():  # the same minute, or a name that ends up as the same file
            n += 1
            full = f"{base} ({n})"
        try:
            path = self.profile_store.save_profile(self._profile_to_save(full))
        except OSError as exc:
            self._warn("Profile Not Saved", str(exc))
            return
        self.profiles_tab.rb_profiles.setChecked(True)
        self._refresh_profile_list(select=path)
        self._report(f"Saved profile to {path}", 4000)

    def _replace_profile(self, path: Path) -> None:
        """A saved profile gets what is on the trackball now; the user has agreed (profiles_tab.py)."""
        if not self._macros_or_ask("Replace with Current"):
            return
        try:
            old = json.loads(path.read_text(encoding="utf-8-sig"))
            new = replace(self._profile_to_save(str(old.get("name") or path.stem)), notes=str(old.get("notes") or ""),
                          complete=True)
            save_layout_json(path, new)
        except (OSError, ValueError, AttributeError) as exc:
            self._warn("Profile Not Replaced", str(exc))
            return
        self._refresh_profile_list(select=path)
        self._report(f"'{new.name}' now holds what is on the trackball.", 5000)

    def _load_and_apply_profile(self, path: Path, preview: bool = False) -> None:
        """preview: show it first (Profiles tab); the tray menu's quick switch writes at once."""
        if self._no_trackball and not preview:  # the window has a simulated one then
            self._warn("No Trackball", "The profile was not applied: no trackball is connected.")
            return
        if self._blocked_by_flash("Applying a profile", self._flash_writing()):
            return
        try:
            profile = self.profile_store.load_profile(path, expected_model=self.model)
        except Exception as exc:
            self._warn("Failed to Load Profile", str(exc))
            return
        if profile.device != self.model.model_id and preview:
            profile = self._carry_over(path)
            if profile is not None:
                self.open_preview(profile, path)
            return
        if profile.device != self.model.model_id:
            QMessageBox.warning(
                self,
                "Device Mismatch",
                f"Profile '{profile.name}' is for {profile.model.name}, "
                f"but {self.model.name} is currently selected.\n"
                "Open it on the Profiles page: there you can carry it over to this trackball.",
            )
            return
        if preview:
            self.open_preview(profile, path)
        elif not (self.close_preview("applying another profile") and self._confirm_unsaved("applying the profile")):
            return
        elif profile.layer_indices is not None:  # a layer file in the profiles folder
            self._apply_layer_import(profile, {i: i for i in profile.layer_indices}, path)
        else:
            self._apply_whole_profile(profile, f"pre_profile_{path.stem}", f"Applied profile '{profile.name}'")

    def _carry_over(self, path: Path) -> Optional[Profile]:
        """A file for another model, as a profile for this one: asks which button becomes which. None: not wanted."""
        from . import carry_dialog, model_transfer

        if self._blocked_by_flash("Opening a preview") or (
                self._preview is not None and not self.close_preview("opening another file", always_ask=False)):
            return None
        try:
            profile = load_whole_layout_json(path)  # with its gestures per layer, whatever this trackball has
            mapping = carry_dialog.ask(profile, self.model, basic_name, self)
            return None if mapping is None else model_transfer.carry_over(profile, mapping, self._snapshot().profile)
        except (OSError, ValueError) as exc:
            self._warn("Not Carried Over", str(exc))
            return None

    # ---- writing a whole profile, and taking it back ----------------------
    def _snapshot(self) -> "TrackballSnapshot":
        """Everything an import can change, as it is now on the trackball and in Kloopy."""
        profile = self._full_profile("snapshot")
        profile.keymap = [list(r) for r in self.keymap]
        profile.layer_names = list(self.layer_names)
        try:
            self._need_macros()
            profile.macros = copy.deepcopy(self.macro_editor.saved_slots()) if self._macro_count else None
        except HidDeviceError:
            profile.macros = None
        if self._has_custom_fw:
            try:  # what is on the trackball, not unsaved edits in the window
                profile.custom_config = self.custom_fw_panel.client.read_all()
            except Exception:
                profile.custom_config = copy.deepcopy(self.custom_fw_panel.cfg)
        return TrackballSnapshot(
            profile=profile,
            layer_names=self.layer_names_store.get(self.model.model_id, self._names_of),
            action_names=load_action_names(self.store.base_dir),
            layer_action_names=load_layer_action_names(self.model.model_id, self.store.base_dir, self._names_of),
            messages=button_messages.load(self.model.model_id, self._names_of, self.store.base_dir),
        )

    def _backup_and_push_undo(self, label: str) -> Optional[Path]:
        """None: no backup could be saved, the user has seen why, and nothing may be written."""
        snap = self._snapshot()
        backup = self._save_backup_or_warn(snap.profile, label)
        if backup is None:
            return None
        self._push_undo(snap)
        if self.profiles_tab.isVisible():
            self.profiles_tab.refresh()
        return backup

    def _save_backup_or_warn(self, profile, label: str) -> Optional[Path]:
        try:
            return self.store.save_full_backup(profile, label, self._serial)
        except OSError as exc:
            self._warn("Backup Not Saved", f"Nothing was changed, because the backup couldn't be saved first: {exc}")
            return None

    def _write_profile_parts(self, profile) -> List[str]:
        """The macros and settings of a whole profile. Returns what couldn't be written."""
        left_out = []
        self._parts_failed = False  # something could work when tried again
        if profile.macros is not None:
            if self._macro_count:
                try:
                    self._need_macros()
                    slots = copy.deepcopy(profile.macros)
                    # a usevia.app file has no macro names: a macro that stays the same keeps yours
                    for new, old in zip(slots, self.macro_editor.saved_slots()):
                        if not new.name and new.steps == old.steps:
                            new.name, new.layout = old.name, old.layout
                    self._write_macros(slots)
                except (HidDeviceError, ValueError) as exc:
                    left_out.append("macros")
                    self._parts_failed = isinstance(exc, HidDeviceError)
                    self._warn("Macros Not Applied", str(exc))
            elif any(m.steps for m in profile.macros):
                left_out.append("macros")
        # the mouse settings belong to this computer: a preview must not change them
        if profile.kde_mouse is not None and self.kde_mouse.available and self._preview is None:
            self._populate_kde_mouse_ui(profile.kde_mouse)
            self._apply_kde_mouse_settings(profile.kde_mouse)
        if profile.custom_config is not None:
            if self._has_custom_fw:
                self.custom_fw_panel.load_config_into_ui(copy.deepcopy(profile.custom_config))
                if not self.custom_fw_panel.push_to_device_and_save():
                    left_out.append("settings")
                    self._parts_failed = True
                    # show what is stored: the rest would count as an edit, with an Undo step of its own
                    self.custom_fw_panel.discard_changes()
                elif profile.custom_config.more not in (None, MoreSettings()) and not self._fw_has("has_more"):
                    left_out.append("second drag action, pauses and gesture layers "
                                    "(they need the firmware with more settings memory)")
                if profile.custom_config.long not in (None, LongFlicks()) and not self._fw_has("has_long"):
                    left_out.append("long flicks (they need the firmware with all features, from Kloopy 0.7 or newer)")
                if profile.custom_config.midi not in (None, MidiControls()) and not self._fw_has("has_midi"):
                    left_out.append("MIDI controls (they need the firmware with MIDI controls)")
            else:
                left_out.append("settings (they need the Kloopy firmware)")
        return left_out

    def _apply_whole_profile(self, profile, backup_label: str, done: str) -> bool:
        """Back up everything, then write the button map, macros, settings and names."""
        note = self._hand_note(profile)
        self._import_notes: List[str] = [note] if note else []
        lost = [i for i, row in enumerate(profile.keymap) if i >= len(self.keymap) and any(kc > 1 for kc in row)]
        if lost:
            self._import_notes.append(f"This trackball has {len(self.keymap)} layers. Left out: "
                                      f"layer{'s' if len(lost) > 1 else ''} {', '.join(map(str, lost))}.")
        told = [*profile.import_notes, *self._import_notes[1 if note else 0:]]
        backup = self._backup_and_push_undo(backup_label)
        if backup is None or not self._write_full_keymap(profile.keymap, record_undo=False, status_msg=done):
            return False
        left_out = self._write_profile_parts(profile)
        if left_out:
            self._import_notes.append(f"Left out: {', '.join(left_out)}.")
        if profile.complete:
            self._names_as_in(profile)
        elif profile.macros is None and profile.notes.startswith("Automatic backup") and self._preview is not None:
            self._import_notes.append("An older backup: it doesn't say whether there were macros or names of your own "
                                      "then, so the ones you have now stay.")
        self._take_layer_names(profile)
        self._import_action_names(profile.action_names)
        if profile.layer_action_names:  # a file without any leaves yours alone
            self._save_layer_action_names(
                {i: profile.layer_action_names.get(i, {}) for i in range(len(self.keymap))})
        if profile.icons:
            ring_icons.fill_in(profile.icons, self.model.model_id, self._names_of, self.store.base_dir)
        self._refresh_canvas_and_summary()
        self._report(done + (f"; not written: {', '.join(left_out)}" if left_out else "")
                     + f" (backup: {backup.name})" + (f". {note}" if note else ""), 8000)
        if told and self._preview is None:  # a preview shows them in its bar
            QMessageBox.information(self, "Not everything fits", "\n".join(told))
        return True

    def _names_as_in(self, profile) -> None:
        """A backup or saved profile knows all names: ones given later go, renamed ones get the old name.
        Names of actions it doesn't use stay: it says nothing about those."""
        n = len(self.keymap)
        self.layer_names_store.set(self.model.model_id, {}, self._names_of)
        self._sync_layer_combo(n)
        used = profile.used_keycodes()
        mine = load_action_names(self.store.base_dir)
        names = {kc: name for kc, name in mine.items() if kc not in used}
        names.update({kc: name for kc, name in profile.action_names.items() if kc in used})
        if names != mine:
            self._save_action_names(names)
        self._save_layer_action_names({i: profile.layer_action_names.get(i, {}) for i in range(n)})

    def _take_layer_names(self, profile) -> None:
        """Keep the profile's layer names, as if they were typed in. A file with only default
        names (VIA layouts, older backups) says nothing about names, so yours stay."""
        names = {}
        for i, name in enumerate(profile.layer_names[: len(self.keymap)]):
            short = layer_short_name(i, name).strip()
            if not self._is_default_name(i, short):
                names[i] = short
        if names:
            self.layer_names_store.set(self.model.model_id, names, self._names_of)
            self._sync_layer_combo(len(self.keymap))
            self._update_picker_context()

    def _restore_snapshot(self, snap: "TrackballSnapshot") -> bool:
        """Undo a whole import: button map, macros, settings and names. False: not all of it, try again."""
        if self.macro_editor.is_dirty():
            self._report("Finish the macro you are editing first (Save Macros or Cancel).", 6000)
            return False
        if self._drafts():
            self._report("Finish the Tap / Hold slots you are editing first (Save Slots, or put them back).", 6000)
            return False
        # settings changed since the import would be lost otherwise
        backup = self._save_backup_or_warn(self._snapshot().profile, "pre_undo")
        if backup is None or not self._write_full_keymap(
                snap.profile.keymap, record_undo=False, status_msg="Reverted the import."):
            return False
        left_out = self._write_profile_parts(snap.profile)
        self._store_names(snap)
        self._report("Reverted the import: button map, macros, settings and names"
                     + (f"; not written: {', '.join(left_out)}" if left_out else "")
                     + f" (backup: {backup.name})", 8000)
        return not self._parts_failed

    def _store_names(self, snap: "TrackballSnapshot") -> None:
        """Replace the stored layer and action names with the snapshot's."""
        model_id, base = self.model.model_id, self.store.base_dir
        self.layer_names_store.set(model_id, snap.layer_names, self._names_of)
        for layer in set(self.layer_action_names) | set(snap.layer_action_names):
            save_layer_action_names(model_id, layer, snap.layer_action_names.get(layer, {}), base, self._names_of)
        if snap.messages is not None:
            button_messages.save(snap.messages, model_id, self._names_of, base)
        self._sync_layer_combo(len(self.keymap))
        self._save_action_names(snap.action_names)

    def _github_preview_context(self) -> PreviewContext:
        tel = getattr(self.custom_fw_panel, "telemetry", None)
        return PreviewContext(
            model=self.model,
            custom_fw=bool(self._has_custom_fw),
            taphold=bool(self._has_custom_fw and tel is not None and tel.has(CAP_TAPHOLD)),
            macro_buffer=int(getattr(self.macro_editor, "_buffer_size", 0) or 0),
            us_layout=detect_us_layout(),
        )

    def open_dropped_file(self, path: Path) -> None:
        """A file dropped onto the window (file_drop.py): opens it, writes nothing."""
        if path.suffix.lower() == ".uf2":
            if not self.model.supports_custom_fw:
                self._report(f"Kloopy can't flash firmware to the {self.model.short_name}.", 6000)
                return
            if self._flash_dialog_open():
                self._open_build_flash_dialog(file=path)
            else:
                self._add_firmware_file(path)
            return
        try:
            data = read_capped(path)
            kind = detect_kind(data)
        except (OSError, ValueError, GitHubError) as exc:
            self._warn("Can't Open This", f"{path.name}: {exc}")
            return
        if kind == KIND_PRESETS:
            if not self._blocked_in_preview("Applying presets"):
                self._open_import_dialog(file=(path.name, data))
        else:
            self._import_layout_bytes(path.name, data)

    def _open_import_dialog(self, _checked: bool = False, file: Optional[Tuple[str, bytes]] = None) -> None:
        """The one Import window: a file or a GitHub folder, always previewed first. file: name
        and contents to show at once."""
        if self._blocked_by_flash("Importing"):
            return
        dlg = GitHubFilesDialog(self._github_preview_context, parent=self, store=self.profile_store)
        dlg.presetsChanged.connect(self.custom_fw_panel.refresh_taphold_presets)
        # the preview is the main window itself, so this window makes room for it
        dlg.importProfile.connect(lambda name, data: self._import_layout_bytes(name, data) and dlg.accept())
        dlg.applyPresets.connect(lambda pf: self.apply_preset_file(pf, parent=dlg))
        dlg.profileAdded.connect(self._profile_added)
        if file is not None:
            dlg.show_file(*file)
        dlg.exec()

    def _profile_added(self, path: Path) -> None:
        """The import window put a file among the saved profiles."""
        self.profiles_tab.refresh(path)
        self._rebuild_tray_menu()

    def apply_preset_file(self, pf, parent=None, confirm: bool = True) -> bool:
        """Put a presets file's entries for this computer (its demo set if it has one) into
        the empty macro and tap/hold slots, then save both to the trackball. Asks first."""
        from .macro_presets import system_for_this_computer
        from .macros import MacroError, encode_buffer

        parent = parent or self
        here = system_for_this_computer()
        demo = pf.demos.get(here)
        macros = list(demo.macros) if demo else list(pf.macros.get(here, ()))
        th = list(demo.taphold) if demo else list(pf.taphold.get(here, ()))
        if not macros and not th:
            QMessageBox.information(parent, "Apply Presets", f"{pf.title} has nothing for {here}.")
            return False
        if not isinstance(self.device, (PloopyDevice, MockPloopyDevice)) or not self.device.connected:
            QMessageBox.information(parent, "Apply Presets", "Connect the trackball first.")
            return False
        ed = self.macro_editor
        if not self._confirm_unsaved("applying the presets"):
            return False
        notes: List[str] = []
        empty_m = [i for i, s in enumerate(ed.slots()) if not s.steps and not s.name]
        fit_m = macros[: len(empty_m)]
        if len(macros) > len(fit_m):
            notes.append(f"{len(macros) - len(fit_m)} macro(s) don't fit: no empty macro slot left.")
        if fit_m:
            trial = [s.steps for s in ed.slots()]
            for i, p in zip(empty_m, fit_m):
                trial[i] = p.slot().steps
            try:
                encode_buffer(trial, ed._buffer_size)
            except MacroError as exc:
                QMessageBox.warning(parent, "Apply Presets", f"The macros don't fit the trackball's macro memory:\n{exc}")
                return False
        tel = getattr(self.custom_fw_panel, "telemetry", None)
        has_th = bool(self._has_custom_fw and tel is not None and tel.has(CAP_TAPHOLD))
        fit_t = []
        if th and not has_th:
            notes.append(f"{len(th)} tap/hold slot(s) skipped: the firmware has no tap/hold support.")
        elif th:
            empty_t = [i for i, s in enumerate(self.custom_fw_panel.cfg.taphold) if s.empty]
            fit_t = th[: len(empty_t)]
            if len(th) > len(fit_t):
                notes.append(f"{len(th) - len(fit_t)} tap/hold preset(s) don't fit: no empty slot left.")
        if not fit_m and not fit_t:
            QMessageBox.information(parent, "Apply Presets", "Nothing to apply.\n\n" + "\n".join(notes))
            return False
        risky = [p.name for p in fit_m if risky_steps(p.slot().steps)]
        if confirm:
            lines = [f"Apply “{pf.title}” ({'demo set' if demo else 'all presets'} for {here}) to your "
                     f"{self.model.short_name}?", ""]
            if fit_m:
                lines.append("Macros into empty slots: " + ", ".join(p.name for p in fit_m))
            if fit_t:
                lines.append("Tap/hold into empty slots: " + ", ".join(p.name for p in fit_t))
            if risky:
                lines += ["", "⚠ These macros type text or press system shortcuts: " + ", ".join(risky)
                          + ". Only apply files you trust."]
            if notes:
                lines += [""] + notes
            if QMessageBox.question(parent, "Apply Presets to Trackball", "\n".join(lines)) \
                    != QMessageBox.StandardButton.Yes:
                return False
        ok = True
        if fit_m:
            ed.fill_empty_slots(fit_m)
            ok = ed.save_to_device() and ok
        if fit_t:
            self.custom_fw_panel.fill_empty_taphold_slots(fit_t)
            ok = self.custom_fw_panel.push_to_device_and_save() and ok
        self._report(f"Applied {len(fit_m)} macro(s) and {len(fit_t)} tap/hold slot(s) from {pf.title}."
                     if ok else "Applying the presets failed; see the message.", 8000)
        return ok

    def _import_layout_bytes(self, name: str, data: bytes) -> bool:
        """Preview a downloaded layout through the normal path (nothing is written yet)."""
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / (Path(name).name or "layout.json")
            path.write_bytes(data)
            return self.import_layout_from_path(path, confirm=True)

    def import_layout_from_path(self, path: Path, confirm: bool = False, mapping=None) -> bool:
        """Import a profile, VIA layout or layer file. With confirm it opens as a preview
        (preview_mode.py), which asks before writing. Without: write at once. mapping: file
        layer → target layer, or "all"; None = the whole file."""
        try:
            profile = load_layout_json(path, expected_model=self.model)
        except Exception as exc:
            self._warn("Import Failed", f"Could not parse {path.name}:\n{exc}")
            return False

        if profile.device != self.model.model_id and confirm:
            profile = self._carry_over(path)
            return profile is not None and self.open_preview(profile, path)
        if profile.device != self.model.model_id:
            QMessageBox.warning(
                self,
                "Device Mismatch",
                f"Layout '{profile.name}' is for {profile.model.name}, "
                f"but {self.model.name} is currently selected.\n"
                "Switch the Trackball list to match and try again.",
            )
            return False

        if confirm:
            return self.open_preview(profile, path, into=self._import_into)
        if mapping is None and profile.layer_indices is not None:
            mapping = {i: i for i in profile.layer_indices}
        if isinstance(mapping, dict):
            return self._apply_layer_import(profile, mapping, path)
        return self._apply_whole_profile(
            profile, f"pre_import_{path.stem}", f"Imported '{profile.name}' from {path.name}")

    def _ask_layer_import(self, profile, path: Path, start: Optional[Dict[int, int]] = None):
        """The import window's layer choice. Returns "all" (whole profile), a mapping, or None."""
        layers = file_layers(profile)
        label = self._overview_label
        macros = file_macros(profile)
        is_full = profile.layer_indices is None
        extra = []
        if macros:
            risky = [m.name or f"macro {i}" for i, m in macros.items() if risky_steps(m.steps)]
            extra.append(f"The file has {len(macros)} macro(s). "
                         + ("All layers: they replace yours. Some layers: only the macros those layers use, in free slots."
                            if is_full else "The chosen layers' macros go into free slots.")
                         + (f" ⚠ Typing text or system shortcuts: {', '.join(risky)}." if risky else ""))
        along = [text for text, there in (
            ("wheel turning", self.model.model_id == "aplus" and any(l.wheel is not None for l in layers)),
            ("long flicks", self._fw_has("has_long") and any(any(l.long or ()) for l in layers)),
            ("Tap / Hold slots, in free slots", self._taphold_slots() is not None and file_taphold(profile))) if there]
        if along:
            extra.append(f"Of the chosen layers, these come along too: {'; '.join(along)}.")
        if not self._fw_has("has_long") and any(any(l.long or ()) for l in layers):
            extra.append("⚠ The file has long flicks. They need the firmware with all features, so they are left out.")
        intro = (f"Import from {path.name} ({profile.name}) into your {self.model.short_name}. "
                 + ("All layers = the whole profile, with its settings, as before. Some layers = only those layers. "
                    if is_full else "This is a layer file: only these layers change. ")
                 + "Everything is backed up first; Undo brings it back.")
        if extra:
            intro += "\n\n" + " ".join(extra)
        dlg = LayerPickDialog(
            self, "Choose layers", intro,
            [(l.index, l.name, layer_summary(l, label)) for l in layers],
            checked=list(start) if start else [l.index for l in layers], mapping=start, targets=self.layer_names, ok_text="Show in Preview",
        )
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        mapping = dlg.mapping()
        if is_full and mapping == {i: i for i in range(len(profile.keymap))}:
            return "all"
        return mapping

    def _apply_layer_import(self, profile, mapping: Dict[int, int], path: Path) -> bool:
        """Write only the chosen layers, their wheel turning and the macros they use."""
        try:
            self._need_macros()  # the ones a layer brings go into empty slots
        except HidDeviceError as exc:
            self._warn("Layers Not Imported", str(exc))
            return False
        current = self.macro_editor.saved_slots() if self._macro_count else []
        plan = plan_import(self.keymap, current, profile, mapping, gesture_col=self.model.gesture_cells_col,
                           busy={i for _key, i, _where in self._macro_uses()}, current_taphold=self._taphold_slots())
        plan.notes += self._match_hand(plan, profile, mapping)
        backup = self._backup_and_push_undo(f"pre_import_{path.stem}")
        if backup is None:
            return False
        if plan.macros:
            slots = list(current) + [MacroSlot() for _ in range(self._macro_count - len(current))]
            for i, m in plan.macros.items():
                slots[i] = m
            try:
                self._write_macros(slots)
            except (HidDeviceError, ValueError) as exc:
                if not isinstance(exc, HidDeviceError):  # they don't fit: nothing was written
                    self._undo_stack.pop()
                    self.btn_undo.setEnabled(bool(self._undo_stack))
                self._warn("Layers Not Imported", f"The macros the layers use couldn't be written: {exc}")
                return False
        targets = sorted(set(mapping.values()))
        if not self._write_full_keymap(
            plan.keymap, record_undo=False, status_msg=f"Imported layer(s) {', '.join(map(str, targets))} from {path.name} "
                                    f"(backup: {backup.name})",
        ):
            return False
        for dst, name in plan.names.items():
            self._set_layer_name(dst, "" if self._is_default_name(dst, name) else name)
        self._import_action_names(plan.action_names)
        self._save_layer_action_names(plan.layer_action_names)
        notes = list(plan.notes)
        if plan.wheels:
            if self._has_custom_fw and self.model.model_id == "aplus":
                cfg = self.custom_fw_panel.collect_config_from_ui()
                for dst, wheel in plan.wheels.items():
                    cfg.wheels.layers[dst] = wheel
                self.custom_fw_panel.load_config_into_ui(cfg)
                client = self.custom_fw_panel.client
                try:
                    for dst in plan.wheels:
                        client.write_wheel_layer(dst, cfg.wheels.layers[dst])
                    self.custom_fw_panel.commit_wheels()
                except Exception as exc:
                    notes.append(f"The wheel turning wasn't saved: {exc}")
            elif self.model.model_id == "aplus":
                notes.append("The wheel turning in the file needs the Kloopy firmware; it wasn't applied.")
        if plan.taphold:
            cfg = self.custom_fw_panel.collect_config_from_ui()
            for i, slot in plan.taphold.items():
                cfg.taphold[i] = slot
            self.custom_fw_panel.load_config_into_ui(cfg)
            if not self.custom_fw_panel.push_to_device_and_save():
                notes.append("The tap/hold slots weren't saved.")
        long = {dst: row for dst, row in plan.long.items() if dst < 8}
        if self._fw_has("has_long"):
            cfg = self.custom_fw_panel.collect_config_from_ui()
            if cfg.long is not None and any(cfg.long.keys[dst] != row for dst, row in long.items()):
                for dst, row in long.items():
                    cfg.long.keys[dst] = list(row)
                self.custom_fw_panel.load_config_into_ui(cfg)
                if not self.custom_fw_panel.push_to_device_and_save():
                    notes.append("The long flicks weren't saved.")
        elif any(any(row) for row in long.values()):
            notes.append("The long flicks in the file need the firmware with all features; they weren't applied.")
        self._refresh_canvas_and_summary()
        self._import_notes = notes
        if notes and self._preview is None:  # a preview shows them in its bar
            QMessageBox.information(self, "Layers imported", "\n".join(notes))
        return True

    def _save_layout_json(self) -> None:
        """Export…: what the window shows."""
        if not self._macros_or_ask("Export"):
            return
        self._export(self._profile_to_save(f"ploopy-{self.model.model_id}"), f"ploopy-{self.model.model_id}-layout")

    @staticmethod
    def _macros_in_file(profile: Profile) -> str:
        """For the export window: how many macros there are, and that others can read what they type."""
        macros = file_macros(profile)
        typing = [m.name or f"Macro {i}" for i, m in macros.items() if any(s.kind == "text" for s in m.steps)]
        if not macros:
            return ""
        return f"{len(macros)} macro{'s' if len(macros) != 1 else ''}." + (
            " Anyone with the file can read the text these type: " + ", ".join(typing[:4])
            + (f" and {len(typing) - 4} more" if len(typing) > 4 else "") + "." if typing else "")

    def _export_saved_profile(self, path: Path) -> None:
        """Export… on the Profiles tab: a saved profile or backup."""
        try:
            profile = load_whole_layout_json(path)
        except Exception as exc:
            self._warn("Failed to Load Profile", str(exc))
            return
        if self._export(profile, path.stem, keep_name=True) and profile.import_notes:
            QMessageBox.information(self, "Export", "\n".join(profile.import_notes))

    def _export(self, profile: Profile, file_name: str, keep_name: bool = False) -> Optional[Path]:
        """Which layers and which format, then where to. A layer file has no VIA version."""
        profile = replace(profile, complete=False)  # for others too: importing it deletes nothing of theirs
        layers = file_layers(profile)
        everything = [fl.index for fl in layers]
        chosen, via, with_macros = everything, False, True
        if len(layers) > 1:
            whole = profile.layer_indices is None
            dlg = LayerPickDialog(
                self, "Export",
                "All layers = a full profile with every setting and macro. Some layers = a layer file with those "
                "layers, their wheel turning and the macros they use; importing it changes only those layers."
                if whole else "Choose the layers to save.",
                [(fl.index, fl.name, layer_summary(fl, self._overview_label)) for fl in layers],
                checked=everything, ok_text="Save…",
                formats=(("Kloopy file", "kloopy"),
                         ("Other: VIA layout for usevia.app (button map of all layers, and macros)", "via"))
                if whole else (),
                macros=self._macros_in_file(profile),
            )
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return None
            chosen, via = dlg.chosen(), dlg.format() == "via"
            with_macros = dlg.chk_macros.isChecked()
        fn, _ = file_dialogs.save_file(
            self, "layout", "Export", f"{file_name.removesuffix('-layout') if via else file_name}"
            + (".layout.json" if via else ".json"),
            "VIA Layout JSON (*.layout.json *.json)" if via else "Kloopy layout (*.json)")
        if not fn:
            return None
        path = Path(fn if fn.endswith(".json") else fn + (".layout.json" if via else ".json"))
        if not keep_name:
            profile = replace(profile, name=path.stem.replace(".layout", ""))
        if not via and chosen != everything:
            profile = make_layer_profile(profile, chosen) if profile.layer_indices is None \
                else keep_layers(profile, chosen)
        if not with_macros:
            profile = replace(profile, macros=None, layer_macros={})
        try:
            out = save_layout_json(path, profile, via_format=via)
        except OSError as exc:
            self._warn("Export", str(exc))
            return None
        self._report(f"Saved {'VIA layout' if via else 'layer(s) ' + ', '.join(map(str, chosen)) if chosen != everything else 'layout'} to {out}", 5000)
        return out

    def _profile_to_save(self, name: str) -> Profile:
        """What the window shows: in a preview switched to "Now", that is the real trackball."""
        if self._preview is not None and self._preview.show_now:
            return replace(self._preview.snapshot.profile, name=name, created_at="")
        return self._full_profile(name)

    def _full_profile(self, name: str) -> Profile:
        return Profile(
            name=name,
            keymap=self.keymap,
            layer_names=self.layer_names,
            kde_mouse=self.kde_mouse_settings if self.kde_mouse.available else None,
            device=self.model.model_id,
            custom_config=(
                self.custom_fw_panel.collect_config_from_ui() if self._has_custom_fw else None
            ),
            macros=self._current_macros(),
            action_names=action_names(),
            layer_action_names=self.layer_action_names,
        )

    def save_layout_to_path(self, path: Path, via_format: bool = False, layers=None) -> Path:
        """Save a full profile, or with `layers` a layer file holding only those layers."""
        if layers is not None and not via_format:
            out = save_layout_json(path, make_layer_profile(self._profile_to_save(path.stem), layers))
            self._report(f"Saved layer(s) {', '.join(map(str, sorted(layers)))} to {out}", 5000)
            return out
        profile = self._profile_to_save(path.stem.replace(".layout", ""))
        out = save_layout_json(path, profile, via_format=via_format)
        fmt = "VIA layout JSON" if via_format else "layout JSON"
        self._report(f"Saved {fmt} to {out}", 5000)
        return out
