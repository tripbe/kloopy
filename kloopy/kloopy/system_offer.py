"""The line that offers to switch a trackball's shortcuts to this computer's system: MainWindow's part.

What becomes of the shortcuts, and what is remembered, is in system_switch.py. The line only shows up; nothing is
written before the click. If everything is known, the click writes at once, like a preview that is put on the
trackball (backup, one Undo step). Otherwise it opens the preview of convert_start.py.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from pathlib import Path
from typing import Any, List, Optional

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QWidget

from . import convert_system as cs
from . import key_layouts
from . import system_switch as sw
from .convert_dialog import Choice
from .custom_channel import CustomFwConfig
from .keyboard_layouts import LAYOUTS, US, detect
from .macro_presets import system_for_this_computer
from .plain_text import QMessageBox

CLOSED_KEY = "system_offer_closed"  # in the UI state: fingerprints of setups the line was closed for
MOST_CLOSED = 20
LOOK_MS = 300  # after the last change


def fingerprint(profile) -> str:
    """Says nothing about what is in the setup: that belongs in system_setups.json only."""
    memory = sw.Memory()
    sw.note_own(memory, profile)
    return hashlib.sha256(json.dumps(memory.own, sort_keys=True).encode()).hexdigest()


class SystemOffer(QFrame):
    """"These shortcuts are for Windows." with the button that changes them."""

    switchRequested = pyqtSignal()
    closed = pyqtSignal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("systemOffer")
        self.setStyleSheet("#systemOffer { border: 1px solid palette(highlight); border-radius: 6px; }")
        row = QHBoxLayout(self)
        row.setContentsMargins(10, 4, 6, 4)
        self.lbl = QLabel()
        self.lbl.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl.setWordWrap(True)
        row.addWidget(self.lbl, stretch=1)
        self.btn_switch = QPushButton()
        self.btn_switch.clicked.connect(self.switchRequested.emit)
        self.btn_close = QPushButton("✕")
        self.btn_close.setAccessibleName("Keep these shortcuts")
        self.btn_close.setToolTip("Keep these shortcuts and don't ask again for this setup")
        self.btn_close.setFixedWidth(32)
        self.btn_close.clicked.connect(self.closed.emit)
        row.addWidget(self.btn_switch)
        row.addWidget(self.btn_close)
        self.hide()

    def offer(self, source: str, target: str) -> None:
        self.lbl.setText(f"These shortcuts are for {source}.")
        self.btn_switch.setText(f"Switch to {target}")
        self.btn_switch.setToolTip(
            f"Changes the shortcuts on the trackball to those for {target}. If Kloopy isn't sure about some of them, it "
            "shows a preview first. A backup is saved, and Undo brings the old ones back.")
        self.show()


class SystemOfferMixin:
    """For the main window."""

    _setup_seen: Any = None  # the setup as last looked at; None: just read from the trackball
    _setup_system: Optional[str] = None
    _setup_accepted = False  # it is this computer's own, or the line was closed for it

    def _build_system_offer(self) -> SystemOffer:
        bar = self.system_offer = SystemOffer()
        bar.switchRequested.connect(self._switch_system)
        bar.closed.connect(self._keep_system)
        self._look_timer = QTimer(self)
        self._look_timer.setSingleShot(True)
        self._look_timer.setInterval(LOOK_MS)
        self._look_timer.timeout.connect(self._look_at_system)
        return bar

    # ---- what is on the trackball ----
    def _system_setup_read(self) -> None:
        """Another trackball, or the same one read again: what is on it now wasn't saved here."""
        self._setup_seen = None
        self.system_offer.hide()
        self._look_timer.start()

    def _stored_setup(self):
        """The setup as it is stored on the trackball, without asking it: no waiting changes or drafts."""
        profile = self._full_profile("setup")
        profile.kde_mouse = None
        profile.keymap = [list(r) for r in self._saved_keymap]
        profile.macros = self.macro_editor.saved_slots() if self._macro_count else None
        profile.custom_config = (CustomFwConfig.from_dict(self.custom_fw_panel.saved_snapshot())
                                 if self._has_custom_fw else None)
        return profile

    def _setups(self) -> sw.SystemSetups:
        return sw.SystemSetups(self.profile_store.base_dir)

    def _remember_setup(self, model_id: str, serial: str, memory: sw.Memory) -> None:
        if not self._setups().set(model_id, memory, serial):
            self._report("Kloopy couldn't save which shortcuts belong to this computer.", 8000)

    def _look_at_system(self) -> None:
        """After reading the trackball and after every save: whose shortcuts are these?"""
        if self._preview is not None or self._real_device() is None:
            self.system_offer.hide()
            return
        profile = self._stored_setup()
        seen = (profile.keymap, [m.to_dict() for m in profile.macros or []],
                profile.custom_config and profile.custom_config.to_dict())
        if seen == self._setup_seen:
            return
        saved, self._setup_seen = self._setup_seen is not None, seen
        here, system = system_for_this_computer(), sw.system_of(profile, system_for_this_computer())
        model_id, serial = self.model.model_id, self._serial or ""
        memory = self._setups().get(model_id, serial)
        own = sw.is_own(profile, memory)
        if saved:
            right = system == here or self._setup_accepted and system == self._setup_system
        else:  # without this, the first way back couldn't restore a setup that was never edited here
            right = not memory.own and here in sw.likely_systems(profile)
        if right and not own:
            sw.note_own(memory, profile)
            self._remember_setup(model_id, serial, memory)
            own = True
        self._setup_system = system
        self._setup_accepted = own or fingerprint(profile) in self._closed_offers()
        if system in (None, here) or self._setup_accepted:
            self.system_offer.hide()
        else:
            self.system_offer.offer(system, here)

    def _closed_offers(self) -> List[str]:
        closed = self.profile_store.load_ui_state().get(CLOSED_KEY)
        return closed if isinstance(closed, list) else []

    def _keep_system(self) -> None:
        """Closed for this setup. What this computer had before stays remembered."""
        mark = fingerprint(self._stored_setup())
        closed = [c for c in self._closed_offers() if c != mark] + [mark]
        self.profile_store.update_ui_state(**{CLOSED_KEY: closed[-MOST_CLOSED:]})
        self._setup_accepted = True
        self.system_offer.hide()

    # ---- the click ----
    def _switch_system(self) -> bool:
        what = "Switching the shortcuts"
        if (self._blocked_in_preview(what) or self._blocked_by_flash(what)
                or not self._confirm_unsaved("switching the shortcuts")):
            return False
        if self._real_device() is None:
            self._report("The trackball is no longer connected.", 6000)
            return False
        if not self._layout_known():
            return False
        before = self._snapshot()
        before.profile.kde_mouse = None  # those belong to this computer
        target = system_for_this_computer()
        source = sw.system_of(before.profile, target)
        if source in (None, target):  # changed since the line was shown
            self._system_setup_read()
            return False
        res = sw.switch_setup(before.profile, source, target, self._setups().get(self.model.model_id, self._serial or ""))
        choice, path = Choice(source, target), Path("switched.json")
        if res.of(cs.CHECK):
            return self.open_converted(res, before.profile, "Your setup", path, choice, switched=True)
        return self._write_switched(before, res, choice, path)

    def _layout_known(self) -> bool:
        """What a stored key means depends on the keyboard layout. If none was chosen here and this computer's
        would read some shortcuts differently, ask before converting the wrong ones. False: cancelled."""
        here = detect()
        if here in (None, US) or not self._serial or key_layouts.chosen(self._serial) is not None:
            return True
        n = len(key_layouts.changes(self._snapshot().profile, US, here))
        if not n:
            return True
        yes, no, cancel = (getattr(QMessageBox.StandardButton, b) for b in ("Yes", "No", "Cancel"))
        answer = QMessageBox.question(
            self, "Which Keyboard Layout?",
            f"This computer seems to use the keyboard layout “{LAYOUTS[here].name}”. For this trackball none is chosen here, "
            f"and {n} of its shortcuts would mean something else with it.\n\nUse “{LAYOUTS[here].name}”? "
            "“No” means US.", yes | no | cancel, yes)
        if answer == yes:
            return self.choose_key_layout(here)
        if answer == no:
            key_layouts.put(self._serial, US)
        return answer == no

    def _write_switched(self, before, res, choice: Choice, path: Path) -> bool:
        """Nothing is open: straight to the trackball."""
        from .preview_mode import PreviewState, compare

        names = {**before.action_names, **res.profile.action_names}
        layer_names = {i: {**before.layer_action_names.get(i, {}), **res.profile.layer_action_names.get(i, {})}
                       for i in {*before.layer_action_names, *res.profile.layer_action_names}}
        new = replace(before, profile=res.profile, action_names=names, layer_action_names=layer_names)
        res.profile.name = f"Your setup for {choice.new}"
        ch = compare(before, new)
        if ch and not self._write_previewed(new, ch, None, PreviewState(res.profile, path, None, before, None)):
            return False
        if ch and self._parts_failed:
            self._setup_seen = None  # half of it is there: not a setup to remember
            self._warn("Only Partly Switched", "Some shortcuts couldn't be written. Undo brings the old ones back; "
                                               "then switch again.")
            return False
        if self._learn_switch(before.profile, res.profile, res.entries, undo=bool(ch)):
            self._report(f"Switched to {choice.new}: {ch.summary()}. Undo brings the old shortcuts back." if ch else
                         f"These shortcuts work on {choice.new} as they are.", 15000)
        return True

    def _on_trackball(self, profile) -> bool:
        """The shortcuts of this profile are the ones on the trackball."""
        return self._real_device() is not None and sw.places_of(profile) == sw.places_of(self._stored_setup())

    def _own_memory(self) -> sw.Memory:
        return self._setups().get(self.model.model_id, self._serial or "")

    def _remember_before_leaving(self, before) -> None:
        """The setup was converted for another system, and the user said that it was for this computer's: the way
        back needs it as it was. Converted back, Win+Down would be Ctrl+End, because Cmd+Down is that on a Mac."""
        memory = self._own_memory()
        sw.note_own(memory, before)
        self._remember_setup(self.model.model_id, self._serial or "", memory)
        self._setup_accepted = False  # what is on it now isn't this computer's
        self._system_setup_read()

    def _learn_switch(self, before, wanted, entries, undo: bool = True) -> bool:
        """The switched setup is on the trackball: remember it. False if a part of it couldn't be written."""
        after = self._snapshot().profile
        if any(sw._plain(cs.value_at(after, e)) != sw._plain(cs.value_at(wanted, e)) for e in entries):
            return False
        model_id, serial = self.model.model_id, self._serial or ""
        old, memory = (self._setups().get(model_id, serial) for _ in range(2))
        sw.learn(memory, before, after, entries)
        self._remember_setup(model_id, serial, memory)
        if undo:
            step = self._undo_stack.pop()  # of the write just now

            def back() -> bool:
                if not self._undo_step(step):
                    return False
                self._remember_setup(model_id, serial, old)
                return True

            self._push_undo(back)
        self._system_setup_read()
        return True


__all__ = ["SystemOffer", "SystemOfferMixin", "fingerprint"]
