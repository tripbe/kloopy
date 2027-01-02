"""On-screen gesture guide (``kloopy --hud``).

While the gesture button is held, a ring with the eight (or four) gesture actions appears at
the pointer; the direction the gesture would fire lights up as the ball rolls, and the one
that fired flashes before the ring fades. It runs on its own, without Kloopy's window: it
opens every connected trackball whose firmware sends gesture events (VAL_EVENTS, firmware
pk_events.h), renews the request every few seconds and reads the gesture actions from the
trackball, so the labels follow what Kloopy writes.

Where the window can go depends on the desktop (platform_support.hud_window_mode): on KDE
Wayland it is a layer-shell surface (on top, never takes the keyboard focus; a normal window
would steal it and the gesture's shortcut would go to the guide) and KWin tells it where the
pointer is; on X11, Windows and macOS a frameless always-on-top window at QCursor.pos().
Settings (hud.json in Kloopy's settings folder) are read again when the file changes.

This module has the controller (HudController), the single instance and its messages,
logging and build_hud(); the parts are in hud_settings (HudSettings), hud_theme (RingTheme),
hud_link (DeviceLink, LinkReader), hud_ring (GestureRing), hud_platform (pointer, layer-shell),
hud_tray (HudTray) and hud_clipboard ("Copied"). It imports their names back, so code that
takes them from here keeps working.
"""

from __future__ import annotations

from dataclasses import replace
import logging
import os
import time
from pathlib import Path
import sys
from typing import Callable, Dict, List, Optional

from PyQt6.QtCore import QFileSystemWatcher, QObject, QPoint, QTimer, pyqtSignal
from PyQt6.QtWidgets import QApplication, QSystemTrayIcon

from . import platform_support
from .platform_support import make_private
from .custom_channel import (
    AUTO_LEARN,
    BALL_KNOB,
    AUTO_OFF,
    AUTO_ON,
    AUTO_PRACTICE,
    EVT_GESTURE_AUTO,
    EVT_GESTURE_END,
    EVT_GESTURE_MOVE,
    EVT_GESTURE_START,
    EVT_BALL_MODE,
    EVT_BUTTON,
    EVT_HELD_BACK,
    EVT_LAYER,
    GESTURE_NONE,
    GestureEvent,
)
from .devices import GESTURE_ARROWS
from .hud_settings import (  # noqa: F401  (also imported from hud by other modules)
    CENTRE_NAMES,
    COPIED_MESSAGES,
    HudSettings,
    ICON_MODES,
    LAYER_MESSAGES,
    LONG_BANDS,
    PER_TRACKBALL_KEYS,
    RING_OFFSETS,
    SETTINGS_FILE,
    STYLES,
    THEMES,
    THEME_FILE_FALLBACK,
    _valid_own,
    load_settings,
    save_settings,
    settings_path,
)
from .hud_theme import (  # noqa: F401  (also imported from hud by other modules)
    RingTheme,
    _luminance,
    _mix,
    contrast,
    font_installed,
    ring_theme,
    theme_from_file,
)
from .hud_link import (  # noqa: F401  (also imported from hud by other modules)
    DeviceLink,
    KC_TRNS,
    LABELS_MAX_AGE_S,
    LEASE_S,
    LinkReader,
    NO_EVENTS_RECHECK_S,
    RENEW_MS,
    _NO_EVENTS,
    _SIGNS_LOCK,
    _only_model,
    _open_real_devices,
    apply_action_names,
    gesture_label,
    icon_entries,
    layer_names_with_defaults,
    link_label,
    load_action_names_per_layer,
    load_layer_names,
    load_macro_names,
    trackball_name,
)
from .hud_platform import (  # noqa: F401  (also imported from hud by other modules)
    KWinCursor,
    QtCursor,
    _CursorReceiver,
    kwin_to_xwayland,
    make_layer_surface,
)
from .hud_clipboard import (  # noqa: F401  (also imported from hud by other modules)
    COPY_WINDOW_S,
    ClipboardWatcher,
    _klipper_running,
    clipboard_source,
    copied_message_note,
    is_copy_code,
)
from .hud_ring import (  # noqa: F401  (also imported from hud by other modules)
    FADE_MS,
    GestureRing,
    NEAR_FADE_MS,
    TOWARDS_FAINT,
    TOWARDS_FROM,
    TOWARDS_HYSTERESIS,
    _wrap_lines,
    firmware_direction,
    towards_direction,
)
from .hud_tray import (  # noqa: F401  (also imported from hud by other modules)
    BALL_MODE_MARKS,
    BALL_MODE_NAMES,
    HudTray,
    NOTHING_FOUND_MS,
    _TrackballEntries,
    _timer,
    _with_mark,
)

log = logging.getLogger("kloopy.hud")
POLL_MS = 8         # event polling (non-blocking reads) during a gesture
IDLE_POLL_MS = 50   # ... and while waiting for one (8 ms all the time cost ~4.5 % of a laptop core)
SCAN_MS = 5000      # look for (re)connected trackballs
FLASH_MS = 450      # the fired direction stays lit this long
PAUSE_S = 10         # a "pause" from Kloopy's training keeps the guide quiet this long
BALL_MESSAGE_MS = 1600   # "Drag Scroll on: any button ends it"
REREAD_MS = 1000  # a settings file that can't be read while the guide runs is read again after this
APP_QUIET_S = 2.0  # the layer event of the guide's own switch comes within this long
HELD_IDLE_MS = 2000  # a ring held open turns faint after this long without movement (HudSettings.held_faint)
HELD_FAINT = 0.55    # ... to this share of its opacity: see-through, but still plainly on
ESC_HINT = ("Esc to end",)  # the line in a ring held open by Gestures on / off, when Esc is taken
# ... when any trackball button ends it (extras.button_ends_gestures). Esc isn't named as well: the longer line
# touched the boxes below it in small rings.
BUTTON_HINT = ("Any button to end",)
LEARN_HINTS = {      # the line in a ring held open for learning (the pointer stands still)
    AUTO_LEARN: ("Learning: press any trackball button to stop",),
    AUTO_PRACTICE: ("Learning: press any trackball button to stop", "Practice: nothing is carried out"),
}


# ---------------------------------------------------------------------------
# Controller
# ---------------------------------------------------------------------------


class HudController(QObject):
    """Links trackballs, turns their gesture events into the ring's behaviour."""

    status = pyqtSignal(str)
    settings_applied = pyqtSignal(object)  # HudSettings, for the tray icon
    layer_changed = pyqtSignal(object)     # DeviceLink whose active layer changed (tray)
    learning_changed = pyqtSignal(bool)    # some trackball is in learn mode (AUTO_LEARN/PRACTICE)
    learning_result = pyqtSignal(bool, str)  # set_learning: (ok, message for the tray)
    quit_wanted = pyqtSignal()  # neither the guide nor switching layers by program is on: the process quits

    def __init__(
        self,
        ring: GestureRing,
        cursor,
        settings: Optional[HudSettings] = None,
        open_devices: Callable[[Dict[str, Optional[DeviceLink]]], List[DeviceLink]] = _open_real_devices,
        present_keys: Optional[Callable[[], set]] = None,
    ) -> None:
        super().__init__()
        self.ring = ring
        self.cursor = cursor
        self.settings = settings or HudSettings()
        self._open_devices = open_devices
        self._present_keys = present_keys
        self.links: Dict[str, Optional[DeviceLink]] = {}
        self._active: Optional[DeviceLink] = None  # the trackball whose gesture is open
        self._pos: Optional[QPoint] = None
        self._pos_ready = False
        self._delay_done = False
        self._shown = False

        self.readers: Dict[str, LinkReader] = {}  # links whose device a reader thread owns
        self._poll = _timer(self, IDLE_POLL_MS, self.poll)
        self._renew = _timer(self, RENEW_MS, self.renew)
        self._scan = _timer(self, SCAN_MS, self.scan)
        self._delay = _timer(self, self.settings.delay_ms, self._delay_elapsed, single=True)
        self._flash = _timer(self, FLASH_MS, self._flash_done, single=True)
        # Esc closes a ring held open (hud_esc.esc_key(), set by build_hud; None: not here)
        self.esc = None
        self._esc_busy = False  # switching the gestures off after Esc: under way
        self._digit_busy = False  # a number key's layer switch: under way
        self._digit_next: Optional[tuple] = None  # ... and a key pressed meanwhile: (trackball, layer)
        # a ring held open (gestures without a held button): from open_held to close_held
        self._held: Optional[DeviceLink] = None
        self._held_layer = 0
        self._auto_seen: Dict[str, tuple] = {}  # last EVT_GESTURE_AUTO per trackball (repeats)
        self._auto_mode: Dict[str, int] = {}    # its AUTO_* now
        self._idle = _timer(self, HELD_IDLE_MS, self._held_idle, single=True)
        # Kloopy's training asks for quiet ("pause", renewed every few seconds)
        self._pause_until = 0.0
        self._unpause = _timer(self, PAUSE_S * 1000, self._pause_over, single=True)
        self._message = _timer(self, self.settings.action_message_ms, self.ring.fade_out, single=True)
        self.icons = None          # ring_icons.IconLoader, made when icons are switched on
        self._icon_target = None   # (link, layer) the ring's icons are for
        self._running = False      # start() .. stop()
        self._stopping: List[LinkReader] = []  # reader threads still finishing after a stop
        self._last_status: Optional[str] = None
        self._active_layer = 0     # the open gesture's layer
        self._long_said: Optional[tuple] = None  # (link, layer, START/AUTO event) of the outer band
        self._began_at: Optional[float] = None   # the open gesture's START, and what it took
        self._stats: Dict[str, float] = {}
        self._copy_from: tuple = (None, 0.0)     # (link, until) after a Copy gesture or button
        self._copy_quiet = False                 # ... whose own text was shown: no "Copied" too
        self._pending_message: Optional[tuple] = None  # a layer message waiting for the ring to go
        # a layer for the app in front (hud_apps): the rules, the app now, and what was switched
        from .hud_apps import AppLayerChoice, AppRules

        # read from rules_path by build_hud (the real guide) and when the folder changes; a
        # controller made elsewhere (tests, Kloopy's training) has none
        self.rules_path: Optional[Path] = None
        self.app_rules = AppRules(apps={})
        self._app_ids: tuple = ()
        self._app_choice = AppLayerChoice()
        self._app_waiting = False  # the app changed during a gesture: switch once it is over
        self._app_waiting_keys: Optional[set] = None  # ... for these trackballs only (None: all)
        self._app_problems: set = set()  # each problem is logged once
        self._app_busy: set = set()   # trackballs with a switch under way (at most one each)
        self._app_again: set = set()  # ... whose app changed meanwhile: decide again when it is done
        self._prompt = None           # hud_ask.AskPrompt, made when first asked
        self._app_asking: Dict[str, int] = {}  # trackball key -> the layer the open question is for
        self._app_asked: Optional[tuple] = None  # the program asked about: not again until it comes anew
        self._app_quiet: Dict[str, tuple] = {}  # key -> (layer, until): the layer event of the guide's own switch
        # a program must stay in front for AppRules.delay_ms: Alt+Tab past it switches nothing
        self._app_delay = _timer(self, self.app_rules.delay_ms, self._apply_app_layers, single=True)
        # files that can't be read while the guide runs (an editor writing them in place) are
        # read again a moment later; meanwhile what is in use stays
        self.settings_file: Optional[Path] = None  # hud.json, set by build_hud
        self._reload_retry = _timer(self, REREAD_MS, self.reload_settings_file, single=True)
        self._rules_retry = _timer(self, REREAD_MS, self.settings_folder_changed, single=True)
        self._commands: Dict[tuple, Callable[[bool, str], None]] = {}  # (key, token) -> then, see run_on_link
        # a mode the guide's own switch by program started (a gesture layer): its ring opens only once
        # that trackball's ball moves (START), not on a trackball nobody is using
        self._app_switched_at: Dict[str, float] = {}
        self._auto_unused: set = set()
        # several trackballs switched at once: one message for them (collected a moment)
        self._app_msgs: Dict[str, tuple] = {}
        self._after_close_msgs: Dict[str, tuple] = {}  # ... waiting for a held ring to close
        self._after_close_until = 0.0  # ... which is a matter of moments: later it would be old news
        self._app_msg_timer = _timer(self, 300, self._clear_app_msgs, single=True)
        # a terminal in front: renewed while it is, as the trackball forgets it after the lease
        self._terminal_renew = _timer(self, RENEW_MS, self._terminal_send)
        self._terminal_problem = False  # logged once
        self._held_back = ""  # "Ctrl+X isn't sent…", waiting for the ring to go
        self._held_back_until = 0.0
        self._held_back_wait = _timer(self, 100, self._show_held_back, single=True)
        self._held_back_hint = _timer(self, 2500, self._held_back_over, single=True)
        self.suspended = False  # the tray's "Pause": in memory only, the icon stays
        self.can_watch_apps = True  # build_hud: False where the program in front can't be seen
        self._quiet = False     # running only for switching layers by program

    def reload_settings_file(self) -> bool:
        """hud.json changed: apply it. While it can't be read (an editor empties a file before it
        writes it) the settings in use stay and it is read again after REREAD_MS: "damaged means
        off" is only for the start, a running guide mustn't quit in the middle of a save."""
        from .hud_settings import read_settings

        new = read_settings(self.settings_file)
        if new is None:
            self._reload_retry.start()
            return False
        self._reload_retry.stop()
        configure_logging(new.debug, self.settings_file.parent if self.settings_file else None)
        self.apply_settings(new)
        self.settings_folder_changed()  # e.g. the keyboard layout for shortcuts (key_layouts.json)
        return True

    # -- the ring held open, and Esc --

    @property
    def _held(self) -> Optional[DeviceLink]:
        return self._held_link

    @_held.setter
    def _held(self, link: Optional[DeviceLink]) -> None:
        self._held_link = link
        self._esc_update()
        if hasattr(self, "_commands"):  # not while __init__ sets it the first time
            self._reader_pace()

    def _esc_update(self) -> None:
        """Esc is taken only while a ring held open is on the screen (gestures without a held
        button), on firmware that can switch them off, and given back at once otherwise."""
        esc = getattr(self, "esc", None)
        if esc is None:
            return
        link = self._held_link
        tel = getattr(link, "telemetry", None) if link is not None else None
        on = link is not None and self.shows and not self.paused and tel is not None
        want = on and self.settings.esc_closes and tel.has_ball_keys
        # the number keys choose this trackball's layer: one key for each layer it has (up to 8)
        digits = 0
        if on and self.settings.digits_choose_layer and tel.can_set_layer:
            info = getattr(link.device, "info", None)
            digits = min(8, info.layer_count if info is not None else len(link.keymap or []))
        take = getattr(esc, "take", None)
        if take is not None:
            take(want, digits)  # also when only the set of number keys changed (another trackball)
        elif want and not esc.held:
            esc.grab()
        elif not want and esc.held:
            esc.release()

    def digit_pressed(self, layer: int) -> None:
        """A number key with the ring held open: that trackball to this layer, at runtime (as a
        switch by program; nothing stored). The ring then shows it. A layer chosen this way
        counts as chosen by hand for switching by program. A press while one is under way is
        kept and done after it. The firmware ends gestures without a held button with every switch
        from the computer, so the ring then closes, unless the new layer makes the gestures itself."""
        link = self._held_link
        if link is None:
            return
        info = getattr(link.device, "info", None)
        if info is not None and not 0 <= layer < info.layer_count:
            return
        if self._digit_busy:
            self._digit_next = (link.key, layer)
            return
        self._digit_busy = True

        def switch(l: DeviceLink):
            from .custom_channel import RT_TARGET_LAYER

            l.client.set_runtime(RT_TARGET_LAYER, layer)
            return True, ""

        self.run_on_link(link, switch, lambda ok, text, key=link.key: self._on_digit_done(key, layer, ok, text))

    def _on_digit_done(self, key: str, layer: int, ok: bool, problem: str) -> None:
        self._digit_busy = False
        link = self.links.get(key)
        if link is not None and ok:
            self._app_choice.forget(key)  # chosen by hand: the guide doesn't switch it back
            if self._app_waiting:  # nor does a switch by program that waited for this ring to close
                left = (set(self.links) if self._app_waiting_keys is None else self._app_waiting_keys) - {key}
                self._app_waiting, self._app_waiting_keys = bool(left), left or None
            if link.active_layer != layer:
                link.active_layer = layer
                self.layer_changed.emit(link)
            if self._held_link is link and self._held_layer != layer:
                self._held_layer = layer
                self._show_layer(link, layer)
        elif not ok:
            log.warning("A number key didn't switch the layer: %s", problem)
        pending, self._digit_next = self._digit_next, None
        if pending is None or (ok and pending == (key, layer)):
            return
        if self._held_link is not None and self._held_link.key == pending[0]:  # not on another one's ring
            self.digit_pressed(pending[1])

    def esc_pressed(self) -> None:
        """Esc with the ring held open: switch the gestures off on the trackball (AUTO_OFF),
        then close the ring. Hiding it alone wouldn't do: the ball would go on making gestures."""
        link = self._held_link
        if link is None or self._esc_busy:
            return
        self._esc_busy = True

        def off(l: DeviceLink):
            ok = l.client.set_learning(AUTO_OFF)
            return ok, "" if ok else "the trackball didn't take it"

        self.run_on_link(link, off, lambda ok, text, key=link.key: self._on_esc_done(key, ok, text))

    def _on_esc_done(self, key: str, ok: bool, problem: str) -> None:
        self._esc_busy = False
        link = self._held_link
        if link is None or link.key != key:
            return  # closed meanwhile
        if ok:
            log.info("%s: gestures switched off with Esc", link.log_name())
            self.close_held()
            self._open_waiting_held()
        else:  # say so, and leave the ring: the ball still makes gestures. Other programs get Esc back
            if self.esc is not None:
                self.esc.release()
            log.warning("Esc: gestures not switched off: %s", problem)
            learning = self._auto_mode.get(key, AUTO_OFF) in LEARN_HINTS  # only that ends with any button
            self.ring.set_hint(("Esc didn't work:", "press any trackball button" if learning
                                else "press the button for it again"))

    # -- what runs --

    @property
    def shows(self) -> bool:
        """The guide shows things: ring, messages, "Copied" (HudSettings.enabled), not paused."""
        return self.settings.enabled and not self.suspended

    @property
    def switching(self) -> bool:
        """Switching layers by program is on, has rules, and isn't paused."""
        return self.can_watch_apps and self.app_rules.switches and not self.suspended

    @property
    def protecting(self) -> bool:
        """Safe shortcuts in a terminal are on, whatever is in front."""
        return self.can_watch_apps and self.app_rules.safe_keys and not self.suspended

    @property
    def wanted(self) -> bool:
        """The process is needed at all (pausing doesn't change that)."""
        return self.settings.enabled or (self.can_watch_apps and self.app_rules.wanted)

    def set_suspended(self, on: bool) -> None:
        """The tray's Pause: nothing shows and nothing switches; the trackballs are released
        and the icon stays, so it can be switched on again. Not saved."""
        if on != self.suspended:
            self.suspended = on
            log.info("Paused from the tray" if on else "Resumed from the tray")
            self._update_running()
            self.settings_applied.emit(self.settings)  # the tray

    def _update_running(self) -> None:
        """Start, stop or reopen the trackballs for what is on now; quit when nothing is."""
        want = self.shows or self.switching or self.protecting
        if self._running and (not want or self._quiet != (not self.shows)):
            self.stop()
        if want and not self._running:
            self.start()
        if not self.wanted:
            self.quit_wanted.emit()
        self._reader_pace()

    def start(self) -> None:
        if not (self.shows or self.switching or self.protecting):  # paused or off: no trackball opened, no events asked for
            return
        self._quiet = not self.shows
        self._running = True
        self.scan()
        self._scan.start()

    def stop(self, wait: bool = False) -> None:
        """Release every trackball. Reader threads close their device themselves (within
        HIDAPI_WAIT_MAX_S on hidapi); with `wait` (quitting) this waits for them."""
        self._running = False
        self._app_delay.stop()
        self._app_cancel_question()
        self._held_back = ""
        for t in (self._terminal_renew, self._held_back_wait, self._held_back_hint, self._poll, self._renew, self._scan, self._delay, self._flash, self._idle, self._message):
            t.stop()
        self._held = self._active = None
        self._commands.clear()  # the reader threads end without them
        self._app_busy.clear()
        self._app_again.clear()
        self._app_switched_at.clear()
        self._auto_unused.clear()
        self._app_msg_timer.stop()
        self._app_msgs = {}
        self._after_close_msgs = {}
        self._esc_busy = self._digit_busy = False
        self._digit_next = None
        self._auto_seen.clear()
        self._set_auto_mode(None, AUTO_OFF)
        readers, self.readers = self.readers, {}
        for reader in readers.values():
            reader.request_stop()
        for key, link in self.links.items():
            if link is not None and key not in readers:
                link.stop()
        self.links.clear()
        if wait:  # quitting: every thread must be done before Python tears down
            for reader in list(readers.values()) + self._stopping:
                reader.wait(3000)
            self._stopping = []
        else:
            # keep them alive until they finish (they close their device themselves)
            self._stopping = [r for r in self._stopping if not r.isFinished()]
            self._stopping += list(readers.values())
        self.ring.hide()

    def apply_settings(self, settings: HudSettings) -> None:
        self.settings = settings
        self.ring.apply_look(settings)
        for link in self.links.values():
            if link is not None:
                link.want_icons = settings.icons != "names"
        if self.icons is not None:
            self.icons.forget()  # the user may have chosen other icons meanwhile
        self._apply_icons()
        if not settings.enabled:
            self._cancel()
        else:
            shown = self._held or self._active
            if shown is not None and not self.settings_for(shown).trackball_on:
                self._cancel()  # the guide was switched off for the trackball whose ring is up
        # off: release the trackballs, so they stop sending events (or reopen them only for
        # switching layers by program); on: open them again
        self._update_running()
        self._esc_update()  # "Esc closes the ring" switched on or off with a ring open
        if self._held is not None:
            self.ring.set_hint(self._held_hint(self._auto_mode.get(self._held.key, AUTO_OFF)))
            if not settings.held_faint:
                self.ring.undim()
        self.settings_applied.emit(settings)

    # -- devices --

    def scan(self) -> None:
        added = set()
        for link in self._open_devices(self.links, **({"quiet": True} if self._quiet else {})):
            added.add(link.key)
            self._app_choice.forget(link.key)
            self.links[link.key] = link
            link.want_icons = self.settings.icons != "names"
            link.keep_lease = self.paused
            for old in self._stopping:
                if old.link.key == link.key:
                    # a reader of the same trackball still on its way out (hidapi can't be
                    # woken): its release would end the lease just asked for
                    old.link.keep_lease = True
            self.layer_changed.emit(link)  # the tray shows its layer from the start
            if hasattr(link.device, "wait_event") and not link.quiet:  # a real device: its own reader thread
                reader = LinkReader(link)
                reader.event.connect(self._on_reader_event)
                reader.lost.connect(self._on_reader_lost)
                reader.labels.connect(self._on_reader_labels)
                reader.layer.connect(self._on_reader_layer)
                reader.done.connect(lambda token, ok, text, key=link.key: self._on_reader_done(key, token, ok, text))
                self.readers[link.key] = reader
                reader.start()
        self._reader_pace()
        if added:
            self._terminal_update()
            self._apply_app_layers(added)  # only the trackballs that just connected get the app's layer
        own = [v for k, v in self.links.items() if v is not None and k not in self.readers]
        # only links without a reader thread are polled; quiet ones send no events, but their
        # layer is read with each renewal (for the tray)
        for t, needed in ((self._poll, any(not v.quiet for v in own)), (self._renew, bool(own))):
            if needed and not t.isActive():
                t.start()
            elif not needed:
                t.stop()
        self._forget_unplugged()
        live = sum(1 for v in self.links.values() if v is not None)
        self.live_count = live
        text = (f"{live} trackball(s) for switching layers by program (the guide shows nothing)" if self._quiet
                else f"{live} trackball(s) with gesture events")
        if text != self._last_status:  # scans repeat every few seconds
            self._last_status = text
            self.status.emit(text)

    def _on_reader_event(self, key: str, payload) -> None:
        ev, read_at = payload if isinstance(payload, tuple) else (payload, None)
        link = self.links.get(key)
        if link is None:
            return
        if read_at is not None and link is self._active:
            # how long the event waited between the reader and here (a backlog shows here)
            self._stats["delay"] = max(self._stats.get("delay", 0.0), time.monotonic() - read_at)
        self.handle(link, ev)

    # -- a layer for the app in front (hud_apps) --

    def app_in_front(self, ids: tuple) -> None:
        """Another app is in front (its ids, never logged): switch to its layer."""
        ids = tuple(ids)
        if ids != self._app_ids:  # another program: an open question goes, and it may ask again
            self._app_cancel_question()
            self._app_asked = None
        self._app_ids = ids
        self._terminal_update()  # at once: the delay is for layers
        self._app_delay.stop()
        if self.app_rules.delay_ms <= 0:
            self._apply_app_layers()
        else:  # each change starts the time again; then the newest ids decide
            self._app_delay.start(self.app_rules.delay_ms)

    # -- safe shortcuts in a terminal (terminal_keys) --

    def _terminal_update(self) -> None:
        """Another program, trackball or setting: protect every trackball now, or stop it."""
        if self.protecting and self.app_rules.protects(self._app_ids):
            self._terminal_send()
            self._terminal_renew.start()
        elif self._terminal_renew.isActive():
            self._terminal_renew.stop()
            self._terminal_send()

    def _terminal_send(self) -> None:
        on = self.protecting and self.app_rules.protects(self._app_ids)
        for link in list(self.links.values()):
            tel = getattr(link, "telemetry", None) if link is not None else None
            if tel is not None and getattr(tel, "has_terminal", False):
                self.run_on_link(link, lambda l: (l.protect_terminal(on), ""), self._terminal_done)

    def _terminal_done(self, ok: bool, problem: str) -> None:
        if not ok and not self._terminal_problem:
            self._terminal_problem = True
            log.warning("Safe shortcuts in a terminal: %s", problem or "the trackball didn't take them")

    def _on_held_back(self, link: DeviceLink, ev: GestureEvent) -> None:
        """The trackball didn't send a shortcut, as a terminal is in front: say so."""
        if not self.shows or self.paused or not self.settings_for(link).trackball_on:
            return
        from .terminal_keys import name_of

        name = name_of(ev.place)
        if self._held_link is not None and self._active is None:  # in the ring held open: its line
            self.ring.set_hint((f"{name} isn't sent", "in a terminal"))
            self._held_back_hint.start()
            return
        self._held_back, self._held_back_until = f"{name} isn't sent in a terminal", time.monotonic() + 3
        self._show_held_back()

    def _show_held_back(self) -> None:
        """Once the ring of the gesture is gone."""
        text = self._held_back
        if not text or time.monotonic() > self._held_back_until:
            self._held_back = ""
        elif self._ring_busy():
            self._held_back_wait.start()
        else:
            self._held_back = ""
            self._show_message(text, None, self.settings.copied_message_ms)

    def _held_back_over(self) -> None:
        if self._held_link is not None:
            self.ring.set_hint(self._held_hint(self._auto_mode.get(self._held_link.key, AUTO_OFF)))

    def _apply_app_layers(self, only: Optional[set] = None) -> None:
        """Switch the trackballs to the layer for the program in front. only: these trackballs
        (one that just connected), so a layer chosen by hand on another stays."""
        if not self.switching or not self._app_ids or self.paused or self.app_rules.ignores(self._app_ids):
            return
        # never during a gesture, nor while the user has the ring held open (Gestures on, learning):
        # those trackballs wait until it is over. A ring that only its layer holds open (the ball
        # makes gestures there) doesn't count: leaving that layer is what closes it.
        blocked = {l.key for l in (self._active, self._held_link)
                   if l is not None and not (l is self._held_link and l is not self._active and self._held_by_layer(l))}
        waiting = {k for k in (self.links if only is None else only) if k in blocked}
        if waiting:
            keys = waiting if only is not None or len(blocked) < len(self.links) else None
            if self._app_waiting:
                self._app_waiting_keys = None if (keys is None or self._app_waiting_keys is None) \
                    else self._app_waiting_keys | keys
            else:
                self._app_waiting_keys = keys
            self._app_waiting = True
        from .hud_apps import layer_number

        asks: Dict[str, int] = {}
        for key, link in list(self.links.items()):
            if (only is not None and key not in only) or key in blocked:
                continue
            tel = getattr(link, "telemetry", None) if link is not None else None
            if tel is None or not tel.can_set_layer:
                continue
            if key in self._app_busy:  # one switch at a time: the newest app is decided after it
                self._app_again.add(key)
                continue
            if link.quiet:  # no events tell its layer: read it now (a layer chosen by hand counts)
                try:
                    if link.read_layer():
                        self.layer_changed.emit(link)
                except Exception as exc:
                    self._drop(key, exc)
                    continue
            layer = self._app_choice.target(key, self.app_rules, self._app_ids, link.active_layer,
                                            link.layer_names)
            info = getattr(link.device, "info", None)
            if layer is None or (info is not None and layer >= info.layer_count):
                continue
            # a program's own layer can be asked about first; going back never is (the guide switched)
            if self.app_rules.ask and layer == layer_number(self.app_rules.layer_for(self._app_ids), link.layer_names):
                asks[key] = layer
                continue
            self._app_switch(key, link, layer)
        if asks and self._app_asked != self._app_ids:
            self._app_ask(asks)

    def _app_ask(self, asks: Dict[str, int]) -> None:
        """One question for all trackballs: "Switch to Media?" at the pointer. Ignored, it
        means no, and the same program isn't asked about again until it comes to the front anew."""
        self._app_asked = self._app_ids
        self._app_asking = dict(asks)
        key, layer = next(iter(asks.items()))
        link = self.links[key]
        text, color = f"Switch to {link.layer_title(layer)}?", link.layer_color(layer)
        if self._prompt is None:
            from .hud_ask import AskPrompt

            self._prompt = AskPrompt(self.ring, self.ring.mode if self.ring.mode != "embedded" else "window")
            self._prompt.answered.connect(self._app_answer)

        def show(pos: Optional[QPoint]) -> None:
            if self._app_asking and self._prompt is not None:
                self._prompt.ask(text, color, pos)

        if self.settings.position == "pointer":
            self.cursor.request(show)
        else:
            show(None)

    def _app_answer(self, yes: bool) -> None:
        asking, self._app_asking = self._app_asking, {}
        if not yes:
            return
        for key, layer in asking.items():
            link = self.links.get(key)
            if link is not None and key not in self._app_busy:
                self._app_switch(key, link, layer)

    def _app_cancel_question(self) -> None:
        self._app_asking = {}
        if self._prompt is not None:
            self._prompt.cancel()

    def _app_switch(self, key: str, link: DeviceLink, layer: int) -> None:
        """Switch one trackball: at once when this thread owns its device, else in a thread
        over an own connection (the reader thread owns the link's)."""
        # its layer event is the guide's own: no layer message for it (_app_done says it, if wanted)
        self._app_quiet[key] = (layer, time.monotonic() + APP_QUIET_S)
        self._app_switched_at[key] = time.monotonic()
        self._app_busy.add(key)

        def switch(l: DeviceLink):
            from .custom_channel import RT_TARGET_LAYER

            l.client.set_runtime(RT_TARGET_LAYER, layer)  # only the layer, unlike go_to_layer at layer 0
            return True, ""

        self.run_on_link(link, switch, lambda ok, text, key=key, layer=layer: self._app_done(key, layer, ok, text))

    def _held_by_layer(self, link: DeviceLink) -> bool:
        """The ring held open for `link` is there because its layer makes the gestures (not
        because the user switched them on, or learns)."""
        mode = self._auto_mode.get(link.key, AUTO_OFF)
        return mode == AUTO_ON and self._held_layer in getattr(link, "gesture_layers", ())

    def _app_after_gesture(self) -> None:
        if self._app_waiting:
            self._app_waiting, keys, self._app_waiting_keys = False, self._app_waiting_keys, None
            self._apply_app_layers(keys)

    def _app_done(self, key: str, layer: int, ok: bool, problem: str) -> None:
        self._app_busy.discard(key)
        again = key in self._app_again
        self._app_again.discard(key)
        link = self.links.get(key)
        if link is None:
            return
        if not ok:
            self._app_quiet.pop(key, None)
            if problem not in self._app_problems:
                self._app_problems.add(problem)
                log.warning("Layer for the app in front: %s", problem)
        else:
            self._app_choice.switched(key, layer)
            if link.active_layer != layer:
                link.active_layer = layer
                self.layer_changed.emit(link)
            # one line per switch would fill the log: only at the finer level (KLOOPY_DEBUG=2)
            log.debug("%s: layer %d for the app in front", link.log_name(), layer)
            self._app_message(link, layer)
        if again:  # another app came to the front meanwhile: from its ids, now
            self._apply_app_layers()

    def _app_message(self, link: DeviceLink, layer: int) -> None:
        """The layer's name briefly, like a layer message, after the guide switched by itself
        (AppRules.message). Several trackballs switched at once: one message for them."""
        if not self.app_rules.message or self.paused or self.suspended:
            return  # it belongs to the switching: also when the guide itself shows nothing
        # several trackballs switched at once show one message, not the last one's alone: the
        # first at once, and with the others' names if they follow within a moment
        self._app_msgs[link.key] = (link.layer_title(layer), link.layer_color(layer),
                                    self.settings_for(link).layer_message_ms, link, layer)
        self._app_msg_timer.start()
        self._show_app_msgs()

    def _clear_app_msgs(self) -> None:
        self._app_msgs = {}

    def _show_app_msgs(self) -> None:
        msgs = list(self._app_msgs.values())
        if not msgs or self.paused or self.suspended:
            return
        if self._ring_busy():
            if self._held_link is not None and self._active is None:
                # a ring held open by the layer just left: it closes in a moment; say it then
                self._after_close_msgs = dict(self._app_msgs)
                self._after_close_until = time.monotonic() + APP_QUIET_S
            return
        names = list(dict.fromkeys(m[0] for m in msgs))
        if len(names) == 1:
            self._show_message(names[0], msgs[0][1], msgs[0][2], msgs[0][3])
        else:  # different layers: their names side by side, without one trackball's colour
            self._show_message(" · ".join(names), None, max(m[2] for m in msgs), None)

    def _layer_in_passing(self, link: DeviceLink, layer: int) -> None:
        """An event about something else names the active layer. Right after a switch by the guide,
        until the layer event for it has come, another layer is an old one: the event was waiting
        to be read. Taken as new, it would look as if the user had chosen a layer by hand."""
        quiet = self._app_quiet.get(link.key)
        if layer == link.active_layer or (quiet is not None and quiet[0] != layer and time.monotonic() <= quiet[1]):
            return
        link.active_layer = layer
        self.layer_changed.emit(link)

    def _app_own_layer_event(self, link: DeviceLink, layer: int) -> bool:
        """The layer event of a switch the guide made itself (it says so on its own)."""
        quiet = self._app_quiet.get(link.key)
        if quiet is None:
            return False
        if time.monotonic() > quiet[1]:
            self._app_quiet.pop(link.key, None)
            return False
        if quiet[0] != layer:
            return False
        self._app_quiet.pop(link.key, None)
        return True

    def settings_for(self, link: Optional[DeviceLink]) -> HudSettings:
        """The settings for this trackball (its own values on top of those for all)."""
        return self.settings.for_trackball(getattr(link, "serial", "") or "") if link else self.settings

    def _use(self, link: DeviceLink) -> HudSettings:
        """Before the ring shows for `link`: its size and placement (never while it is on
        screen: a held ring keeps its trackball's until it closes)."""
        eff = self.settings_for(link)
        if not self.ring.isVisible():
            if self.ring.ring_size != eff.size:
                self.ring.set_ring_size(eff.size)
            self.ring.offset = eff.offset
        return eff

    def _set_panel(self, link: DeviceLink, layer: int) -> None:
        """The panel beside the ring, as the settings want it: off, a list, or a picture."""
        mode = self.settings_for(link).buttons
        if mode == "picture":
            self.ring.set_buttons([], link.layer_title(layer),
                                  picture=lambda w, h: link.picture(layer, w, h, self.ring.theme()))
        else:
            self.ring.set_buttons(link.buttons_for(layer) if mode == "gestures" else [],
                                  link.layer_title(layer))

    def _on_reader_layer(self, key: str) -> None:
        link = self.links.get(key)
        if link is not None:
            self.layer_changed.emit(link)

    def _on_reader_labels(self, key: str) -> None:
        """Fresh labels for the trackball whose gesture is open: show them."""
        link = self.links.get(key)
        if link is None or (link is not self._active and link is not self._held):
            return
        self._show_layer(link, self._active_layer)
        said = self._long_said
        if said is not None and said[0] is link:  # the outer band too: it was made from the old ones
            self._set_long(*said)

    def _set_long(self, link: DeviceLink, layer: int, ev: GestureEvent) -> None:
        """The outer band from START/AUTO: the firmware says from where a flick is long and
        which directions have a long action now; older firmware says 0 (no band)."""
        self._long_said = (link, layer, ev)
        if ev.long_from and ev.long_dirs and link.long is not None:
            self.ring.set_long(link.long_labels_for(layer, ev.long_dirs))
        else:
            self.ring.set_long([])
        if self.settings.icons != "names" and self.icons is None and self.ring.long_labels:
            self._apply_icons()  # makes the loader, then the band's icons
        else:
            self._apply_long_icons()

    def _on_ball_mode(self, link: DeviceLink, ev: GestureEvent) -> None:
        """The ball scrolls, drags or zooms instead of moving the pointer (BALL_*), or is the
        pointer again (0). A short message when one goes on, and the tray icon's mark. It is
        sent again after each lease while on: the same mode changes nothing."""
        knob = (ev.knob, ev.sideways) if ev.ball == BALL_KNOB else (0, False)
        state = (ev.ball, *knob, bool(ev.ball and ev.stays))
        if state == (link.ball_mode, link.ball_knob, link.ball_sideways, link.ball_stays):
            return  # also from one knob to another: a change (Volume -> Pan)
        was_own = link.ball_mode == BALL_KNOB or link.ball_stays  # began with "Ball ↕: Volume" / "Ball: Scroll"
        link.ball_mode, link.ball_knob, link.ball_sideways, link.ball_stays = state
        link.ball_idle = ev.idle_s
        self.layer_changed.emit(link)  # the tray icon and its tooltip
        if self.paused or not self.settings.enabled:
            return
        if not self.settings_for(link).trackball_on or self._ring_busy():
            return
        if not ev.ball:
            if was_own:  # given back: say so, as it was said when it began
                self._show_message("Ball: pointer", None, BALL_MESSAGE_MS, link)
            return
        from .hud_tray import ball_mode_text

        what, ends = ball_mode_text(link)
        text = what if what.startswith("Ball") else f"{what} on" + (f": {ends}" if ends else "")
        from .hud_tray import wheels_text

        wheels = wheels_text(link)  # the A+'s wheels turning other knobs meanwhile
        text = f"{text}\n{wheels}" if wheels else text
        self._show_message(text, None, BALL_MESSAGE_MS, link)

    def _show_layer(self, link: DeviceLink, layer: int) -> None:
        """The ring's labels, colour, name and panel for `layer` of `link`."""
        self._active_layer = layer
        self.ring.set_labels(link.labels_for(layer), link.four_way, link.title_for(layer))
        self.ring.set_layer_color(link.layer_color(layer) if self.settings.layer_border else None)
        self.ring.set_layer(layer, link.layer_names.get(layer, ""), link.layer_color(layer))
        self._set_panel(link, layer)
        self._icon_target = (link, layer)
        self._apply_icons()

    def _apply_icons(self, *_args) -> None:
        """The ring's icons for the link and layer it shows: the first of each direction's
        candidates that has an image; the others load meanwhile, and the name shows until then."""
        target = self._icon_target
        if self.settings.icons == "names" or target is None:
            self.ring.set_icons([])
            self.ring.set_long_icons([])
            return
        if self.icons is None:
            from .ring_icons import IconLoader

            self.icons = IconLoader(parent=self)
            self.icons.changed.connect(self._apply_icons)
        link, layer = target
        entries = icon_entries(link, layer, self.icons)
        if entries != self.ring.icons:
            self.ring.set_icons(entries)
        self._apply_long_icons()

    def _apply_long_icons(self) -> None:
        """The outer band's icons, for the long flicks the firmware named at the start."""
        said = self._long_said
        if self.settings.icons == "names" or self.icons is None or said is None or not self.ring.long_labels:
            self.ring.set_long_icons([])
            return
        link, layer, ev = said
        entries = icon_entries(link, layer, self.icons, link.long_icon_candidates(layer, ev.long_dirs))
        if entries != self.ring.long_icons:
            self.ring.set_long_icons(entries)

    def _on_reader_lost(self, key: str, reason: str) -> None:
        reader = self.readers.pop(key, None)
        if reader is not None:
            # it emitted "lost" on its way out: let it finish before the last reference
            # goes, or Qt aborts the process ("QThread: Destroyed while thread is still
            # running"; showed up as a rare crash in the tests, would hit on unplugging)
            reader.wait(3000)
        self._drop(key, Exception(reason))

    def _forget_unplugged(self) -> None:
        """Forget "no events" verdicts for unplugged trackballs, for another trackball at the
        same port, and after NO_EVENTS_RECHECK_S, so a reflashed or swapped one is tried again."""
        try:
            present = self._present_keys() if self._present_keys else _present_paths()
        except Exception:
            return
        now = time.monotonic()
        for key in [k for k, v in self.links.items() if v is None]:
            serial, since = _NO_EVENTS.get(key, ("", now))
            other = isinstance(present, dict) and key in present and present[key] != serial
            if key not in present or other or now - since > NO_EVENTS_RECHECK_S:
                del self.links[key]
                _NO_EVENTS.pop(key, None)

    def _drop(self, key: str, exc: Exception) -> None:
        link = self.links.pop(key, None)
        self._app_quiet.pop(key, None)
        self._app_busy.discard(key)
        self._app_again.discard(key)
        self._app_switched_at.pop(key, None)
        self._auto_unused.discard(key)
        self._app_msgs.pop(key, None)
        log.info("Trackball %s gone: %s", link.log_name() if link is not None else "", exc)
        self._auto_seen.pop(key, None)
        if self._auto_mode.pop(key, AUTO_OFF) in LEARN_HINTS:
            self.learning_changed.emit(self.learning)
        if link is not None:
            try:
                link.device.close()
            except Exception:
                pass
            if link is self._active or link is self._held:
                self._cancel()
                self._reopen_held()  # also when its gesture had taken the ring from a held one
        # commands its reader thread didn't get to: whoever waits for them must not wait for ever
        for waiting in [c for c in self._commands if c[0] == key]:
            self._commands.pop(waiting)(False, "the trackball is gone")

    def settings_folder_changed(self) -> None:
        """Something in Kloopy's settings folder changed, such as the keyboard layout for
        shortcuts: the next gesture reads the labels again, whatever their age. Kloopy writes
        the layout first and the keys right after, so a read in between could pair old keys
        with the new layout; reading at the gesture (and again at the one after, as the age
        check allows) catches up. A trackball without a reader thread is read here at once,
        as this thread owns it."""
        from .hud_apps import read_rules

        for link in self.links.values():  # texts are files only: read here, whoever owns the device
            if link is not None:
                link.reload_button_messages()
                link.reload_midi_names()  # a control renamed in Kloopy: shown without a restart
        rules = read_rules(self.rules_path) if self.rules_path is not None else self.app_rules
        if rules is None:  # half written (an editor empties it first): keep the rules in use, look again
            self._rules_retry.start()
            rules = self.app_rules
        if rules != self.app_rules:
            self.app_rules = rules
            self._update_running()  # switching alone may keep the process, or be all it was for
            self._terminal_update()
            self._apply_app_layers()
        for key, link in list(self.links.items()):
            if link is None:
                continue
            link.labels_at = 0.0
            if key not in self.readers and link.apply_key_layout():
                try:
                    link.refresh_labels()
                except Exception as exc:
                    self._drop(key, exc)
                    continue
                self._on_reader_labels(key)

    def run_on_link(self, link: DeviceLink, command, then) -> None:
        """command(link) -> (ok, text), on the connection the guide has to that trackball: in its
        reader thread when it has one (one connection per trackball: hidapi on Windows and macOS
        isn't made for two), else here; then(ok, text) in this thread either way."""
        reader = self.readers.get(link.key)
        if reader is None:
            try:
                ok, text = command(link)
            except Exception as exc:
                ok, text = False, str(exc) or type(exc).__name__
            then(bool(ok), text)
            return
        self._commands[(link.key, reader.submit(command))] = then

    def _on_reader_done(self, key: str, token: int, ok: bool, text: str) -> None:
        then = self._commands.pop((key, token), None)
        if then is not None:
            then(ok, text)

    def _reader_pace(self) -> None:
        """hidapi readers wait in short steps while a command is likely soon (switching by
        program on, or a ring held open, where Esc may come); otherwise in long ones."""
        quick = self.switching or self.protecting or self._held_link is not None
        for reader in self.readers.values():
            reader.quick = quick

    def trackballs_written(self) -> None:
        """Kloopy wrote to a trackball: its labels are read again. With a reader thread at the
        next gesture's start (that thread owns the device), else here and now."""
        for key, link in list(self.links.items()):
            if link is None or link.quiet:
                continue
            link.labels_at = 0.0
            if key not in self.readers:
                try:
                    link.refresh_labels()
                except Exception as exc:
                    self._drop(key, exc)
                    continue
                self._on_reader_labels(key)

    def renew(self) -> None:
        for key, link in list(self.links.items()):
            if link is None or key in self.readers:
                continue
            try:
                if link.renew():
                    self.layer_changed.emit(link)
            except Exception as exc:
                self._drop(key, exc)

    def poll(self) -> None:
        for key, link in list(self.links.items()):
            if link is None or key in self.readers or link.quiet:
                continue
            try:
                events = link.poll()
            except Exception as exc:
                self._drop(key, exc)
                continue
            for ev in events:
                self.handle(link, ev)

    # -- gestures --

    @property
    def paused(self) -> bool:
        """Kloopy's training runs: show nothing (see pause)."""
        return time.monotonic() < self._pause_until

    def pause(self, seconds: float = PAUSE_S) -> None:
        """Show nothing for `seconds`: no ring, no messages, no learn ring. The event lease
        keeps running (Kloopy's training uses it too; the guide won't end it, not even when it
        quits meanwhile) and the trackball's modes stay as they are. Sent again every few
        seconds; when that stops, the guide is back by itself."""
        first = not self.paused
        self._app_cancel_question()
        self._pause_until = time.monotonic() + seconds
        self._unpause.start(int(seconds * 1000))
        for link in self.links.values():
            if link is not None:
                link.keep_lease = True
        if first:
            log.info("Paused for Kloopy's training")
            for t in (self._delay, self._flash, self._message, self._idle):
                t.stop()
            self._held = self._active = None
            self._pending_message = None
            self.ring.clear_message()
            self.ring.hide()

    def _pause_over(self) -> None:
        if self.paused:  # renewed meanwhile
            self._unpause.start(max(1, int((self._pause_until - time.monotonic()) * 1000)))
            return
        for link in self.links.values():
            if link is not None:
                link.keep_lease = False
        log.info("Training over: the gesture guide shows again")
        self._apply_app_layers()  # the program that came to the front meanwhile gets its layer

    def handle(self, link: DeviceLink, ev: GestureEvent) -> None:
        if ev.kind == EVT_BALL_MODE:
            self._on_ball_mode(link, ev)
            return
        if ev.kind == EVT_LAYER:  # before everything: it may come during any gesture
            self._on_layer_event(link, ev)
            return
        if ev.kind == EVT_GESTURE_AUTO:
            self._on_auto(link, ev)
            return
        if ev.kind == EVT_BUTTON:
            self._on_button(link, ev)
            return
        if ev.kind == EVT_HELD_BACK:
            self._on_held_back(link, ev)
            return
        if ev.kind == EVT_GESTURE_END:
            self._note_copy(link, ev)
        if self.paused:
            return  # the training shows the gestures
        if link.key in self._auto_unused and ev.kind == EVT_GESTURE_START:
            # the mode the guide's switch started: now its ball moves, so it is in use
            self._auto_unused.discard(link.key)
            if self._held is None and self._active is None:
                self.open_held(link, link.active_layer)
                self.ring.set_hint(self._held_hint(self._auto_mode.get(link.key, AUTO_OFF)))
        if self._held is not None:
            if link is self._held:
                self._held_event(link, ev)
                return
            if ev.kind != EVT_GESTURE_START:
                return
            # a gesture with its button held on another trackball: the one in the hand takes the
            # ring while it lasts; the ring held open comes back afterwards (_reopen_held)
            self._idle.stop()
            self._held = None
            self.ring.hide()
        if ev.kind == EVT_GESTURE_START:
            self._begin(link, ev)
        elif link is not self._active:
            return
        elif ev.kind == EVT_GESTURE_MOVE:
            self._stats["moves"] = self._stats.get("moves", 0) + 1
            self.ring.move_to(ev.x, ev.y, ev.direction, ev.is_long)
        elif ev.kind == EVT_GESTURE_END:
            self._end(ev)

    def _begin(self, link: DeviceLink, ev: GestureEvent) -> None:
        eff = self.settings_for(link)
        if not self.settings.enabled or not eff.trackball_on:
            return
        self._message.stop()
        self._pending_message = None
        self.ring.clear_message()  # a new gesture replaces the message at once
        self.ring.set_hint(())  # a learn ring's line doesn't belong to this one
        self._flash.stop()
        self._active = link
        self._active_layer = ev.layer
        self._stats = {}
        self.ring.paint_max = 0.0
        self.ring.paints = 0
        self._layer_in_passing(link, ev.layer)  # a gesture tells the layer too: no need to wait
        self._began_at = time.monotonic()
        self._poll.setInterval(POLL_MS)  # follow the ball closely until the gesture ends
        self._show_layer(link, ev.layer)
        self._set_long(link, ev.layer, ev)
        self.ring.begin(ev.threshold)
        self._shown = self._pos_ready = self._delay_done = False
        self._pos = None
        eff = self._use(link)
        self._delay.start(eff.delay_ms)
        if eff.position == "pointer":
            self.cursor.request(self._got_pos)
        else:
            self._got_pos(None)

    def _got_pos(self, pos: Optional[QPoint]) -> None:
        if self._active is None:
            return
        self._pos, self._pos_ready = pos, True
        self._maybe_show()

    def _delay_elapsed(self) -> None:
        self._delay_done = True
        self._maybe_show()

    def _maybe_show(self) -> None:
        if self._active is not None and self._pos_ready and self._delay_done and not self._shown:
            self._shown = True
            self.ring.show_at(self._pos)

    def _end(self, ev: GestureEvent) -> None:
        self._delay.stop()
        link, was_active = self._active, self._active is not None
        self._active = None
        self._poll.setInterval(IDLE_POLL_MS)
        self._app_after_gesture()
        if was_active:
            self._log_gesture(ev)
        if not self._shown:  # quick gesture: the ring never appeared
            if link is not None:
                self._show_action_message(link, ev)
            if self.ring.showing_ring():
                # the ring of the gesture before (its flash was cut short by this one's start)
                self.ring.fade_out()
            self._reopen_held()
            return
        if ev.direction != GESTURE_NONE and ev.direction < 8:
            self.ring.flash(ev.direction, ev.is_long)
            self._flash.start()
        else:
            self.ring.fade_out()

    def _log_gesture(self, ev: GestureEvent) -> None:
        """One line per gesture in the guide's log, so a ring that didn't appear can be
        explained afterwards (it ended before the delay, no pointer position yet, …)."""
        ms = round((time.monotonic() - self._began_at) * 1000) if self._began_at is not None else 0
        fired = f"direction {ev.direction}" if ev.direction != GESTURE_NONE and ev.direction < 8 else "no direction"
        if self._shown:
            why = "ring shown"
        elif not self._delay_done:
            why = f"ring not shown (ended before the {self.settings.delay_ms} ms delay)"
        elif not self._pos_ready:
            why = "ring not shown (no pointer position yet)"
        else:
            why = "ring not shown"
        st = self._stats
        log.info("Gesture of %d ms, %s: %s; %d moves, longest wait %.0f ms, %d redraws, longest %.1f ms",
                 ms, fired, why, st.get("moves", 0), st.get("delay", 0.0) * 1000,
                 self.ring.paints, self.ring.paint_max * 1000)

    def _on_layer_event(self, link: DeviceLink, ev: GestureEvent) -> None:
        """The trackball's layer changed (firmware with EVT_LAYER): the tray at once, the
        open ring's labels, and the layer's name briefly if the settings want it."""
        if ev.layer != link.active_layer:
            link.active_layer = ev.layer
            self.layer_changed.emit(link)
        if self._held is link and ev.layer != self._held_layer:
            self._held_layer = ev.layer
            self._show_layer(link, ev.layer)
        elif self._active is link and ev.layer != self._active_layer:
            # changed during a gesture (a layer key held meanwhile): the open ring follows
            self._show_layer(link, ev.layer)
            said = self._long_said
            if said is not None and said[0] is link:
                # the firmware told the long directions for the old layer: take every
                # direction that has a long action on the new one
                self._set_long(link, ev.layer, replace(said[2], long_dirs=frozenset(range(8))))
        if self.paused:
            return  # the tray follows the layer; nothing shows
        if self._app_own_layer_event(link, ev.layer):
            return  # switched for the program in front: that has its own message (or none)
        eff = self.settings_for(link)
        mode = eff.layer_message
        if mode == "off" or (mode == "wheel" and not ev.by_wheel) or not self.settings.enabled \
                or not eff.trackball_on:
            return
        if self._ring_busy():
            if self._flash.isActive() and self._held is None and self._active is None:
                # a flash finishing (e.g. the gesture that left a layer with ball gestures):
                # the message follows it instead of being lost
                self._pending_message = (link.layer_title(ev.layer), link.layer_color(ev.layer),
                                         eff.layer_message_ms, link)
            return  # a ring open, held or on its way wins: no message over it
        # always in its colour: `layer_border` is about the ring's edge, this is about the layer
        self._show_message(link.layer_title(ev.layer), link.layer_color(ev.layer), eff.layer_message_ms, link)

    def _show_message(self, text: str, color: Optional[str], ms: int, link: Optional[DeviceLink] = None) -> None:
        """One message at a time: the newer replaces it in place and its time restarts.
        Shown where the ring would be: at the pointer (asked for if not shown yet) or centred."""
        self._pending_message = None

        def show(pos: Optional[QPoint]) -> None:
            if self._ring_busy():
                return  # something started while the pointer was asked for
            self.ring.set_layer_color(color)
            self.ring.show_message(text, pos)
            self._message.start(ms)

        if self.ring.isVisible():
            show(None)  # in place: no position needed
            return
        eff = self._use(link) if link is not None else self.settings
        if eff.position != "pointer":
            show(None)  # centred
        else:
            self.cursor.request(show)

    def _ring_busy(self) -> bool:
        """The ring is in use: held open, a gesture on its way, or a fired direction still
        lit. A ring that is only fading out isn't: a message replaces it at once."""
        return self._held is not None or self._active is not None or self._flash.isActive()

    # -- "Copied" --

    def attach_clipboard(self, watcher) -> None:
        """A ClipboardWatcher: its `changed` says the clipboard changed (never what it holds)."""
        self._clipboard = watcher
        watcher.changed.connect(self._clipboard_changed)

    def _note_copy(self, link: DeviceLink, ev: GestureEvent) -> None:
        """A gesture that sent Copy: a clipboard change in the next moment is the trackball's."""
        if not (ev.sent and 0 <= ev.direction < 8):
            return
        code = link.action_code(link.active_layer, ev.direction, ev.is_long)
        if is_copy_code(code):
            self._copy_from = (link, time.monotonic() + COPY_WINDOW_S)
            self._copy_quiet = False

    def _on_button(self, link: DeviceLink, ev: GestureEvent) -> None:
        """A button's action started (EVT_BUTTON): its text of the user's own, for as long as
        "Copied" stays, with the same rules; and a Copy it sends counts as the trackball's.
        A button with a text that also copies shows one message: the text. Never logged."""
        from .button_messages import text_for

        text = text_for(link.button_messages, ev.layer, ev.button, ev.what)
        if is_copy_code(link.button_code(ev.layer, ev.button, ev.what)):
            self._copy_from = (link, time.monotonic() + COPY_WINDOW_S)
            self._copy_quiet = bool(text)
        if not text or not self.shows or self.paused or self._ring_busy():
            return
        if not self.settings_for(link).trackball_on:
            return
        self._show_message(text, None, self.settings.copied_message_ms, link)

    def _clipboard_changed(self) -> None:
        """The clipboard really changed (a Ctrl+C in a terminal that copies nothing doesn't
        count): "Copied", as the settings want it. One message: it replaces an action message
        in place; never over a ring in use, never during the training's pause."""
        mode = self.settings.copied_message
        link, until = self._copy_from
        quiet, self._copy_from, self._copy_quiet = self._copy_quiet, (None, 0.0), False
        ours = link is not None and time.monotonic() < until and self.links.get(link.key) is link
        if ours and quiet:
            return  # the button's own text said it
        if mode == "off" or (mode == "trackball" and not ours):
            return
        if not self.settings.enabled or self.paused or self._ring_busy():
            return
        if ours and not self.settings_for(link).trackball_on:
            return
        self._show_message("Copied", None, self.settings.copied_message_ms, link if ours else None)

    def _show_action_message(self, link: DeviceLink, ev: GestureEvent) -> None:
        """"→ Next Desktop" for a moment, when the settings want it and the gesture sent
        something; the same labels and names as the ring."""
        eff = self.settings_for(link)
        if self._held_back:
            return  # it wasn't sent, and a message says so
        if not (eff.action_message and ev.sent and 0 <= ev.direction < 8):
            return
        layer = self._active_layer
        labels = link.long_labels_for(layer, {ev.direction}) if ev.is_long else link.labels_for(layer)
        name = labels[ev.direction][0] if ev.direction < len(labels) else ""
        if not name:
            return
        color = link.layer_color(self._active_layer) if self.settings.layer_border else None
        self.ring.set_layer_color(color)
        self.ring.show_message(f"{GESTURE_ARROWS[ev.direction]} {name}", self._pos if self._pos_ready else None)
        self._message.start(eff.action_message_ms)

    def _cancel(self) -> None:
        self._message.stop()
        self._pending_message = None
        self.ring.clear_message()
        self._delay.stop()
        self._idle.stop()
        self._active = self._held = None
        self._poll.setInterval(IDLE_POLL_MS)
        self.ring.fade_out()

    def _flash_done(self) -> None:
        """The fired direction has been lit long enough: back to rest in a ring held open,
        else (and after close_held during the flash) fade out."""
        if self._held is not None:
            self.ring.rest()
        elif self._pending_message:
            self._show_message(*self._pending_message)  # replaces the ring where it is
        elif not self._reopen_held():
            self.ring.fade_out()

    # -- the ring held open --
    # open_held/close_held don't care what holds the ring open: today the firmware's
    # gestures without a held button (EVT_GESTURE_AUTO); a practice mode could reuse them.

    def _on_auto(self, link: DeviceLink, ev: GestureEvent) -> None:
        """The firmware's gestures without a held button: on (until off, or for one flick),
        off, or the layer while on. It repeats after every lease: same content, nothing to do."""
        seen = (ev.auto, ev.layer, ev.flags)
        if self._auto_seen.get(link.key) == seen:
            return
        self._auto_seen[link.key] = seen
        self._set_auto_mode(link.key, ev.auto)
        if ev.auto == AUTO_OFF:
            self._auto_unused.discard(link.key)  # paused, too: else its next gesture would open a ring for good
        self._layer_in_passing(link, ev.layer)
        if self.paused:
            # a mode started meanwhile (the training's practice) is seen, but opens no ring,
            # not even after the pause: its repeats are the same, so they are skipped too
            return
        if ev.auto == AUTO_OFF:
            if self._held is link:
                self.close_held()
                self._open_waiting_held()
        elif self._held is not link and time.monotonic() - self._app_switched_at.get(link.key, -1e9) <= APP_QUIET_S:
            # the guide's own switch by program turned on a layer with ball gestures: this
            # trackball may not be the one in use, so its ring opens once its ball moves
            self._auto_unused.add(link.key)
        elif self._held is link:
            if ev.layer != self._held_layer:
                self._held_layer = ev.layer
                self._show_layer(link, ev.layer)
            self._set_long(link, ev.layer, ev)
            self.ring.set_hint(self._held_hint(ev.auto))
        elif self._held is None:
            self.open_held(link, ev.layer, ev.threshold)
            self._set_long(link, ev.layer, ev)
            self.ring.set_hint(self._held_hint(ev.auto))

    # -- learn mode (the tray's "Learn gestures") --

    @property
    def learning(self) -> bool:
        return any(m in LEARN_HINTS for m in self._auto_mode.values())

    def is_learning(self, link: DeviceLink) -> bool:
        return self._auto_mode.get(link.key, AUTO_OFF) in LEARN_HINTS

    def _set_auto_mode(self, key: Optional[str], mode: int) -> None:
        """Remember a trackball's mode; learning_changed whenever one starts or stops learning
        (with several trackballs each has its own tick in the tray)."""
        before = {k for k, m in self._auto_mode.items() if m in LEARN_HINTS}
        if key is None:
            self._auto_mode.clear()
        else:
            self._auto_mode[key] = mode
        if {k for k, m in self._auto_mode.items() if m in LEARN_HINTS} != before:
            self.learning_changed.emit(self.learning)

    def set_learning(self, link: Optional[DeviceLink], on: bool) -> None:
        """Ask `link` to start (AUTO_LEARN, or AUTO_PRACTICE when the actions aren't to be
        carried out) or end learning. The answer comes as learning_result; the mode itself
        as EVT_GESTURE_AUTO, since the firmware also ends it on its own. A trackball with a
        reader thread gets an own short connection (the thread owns the link's), like
        live_layer.go_to_layer; it works while the guide's event lease runs."""
        if link is None or self.links.get(link.key) is not link:
            self.learning_result.emit(False, "No trackball with gesture events found.")
            return
        mode = AUTO_OFF if not on else (AUTO_LEARN if self.settings_for(link).learn_carry_out else AUTO_PRACTICE)
        name = link.device.model.short_name

        def learn(l: DeviceLink):
            ok = l.client.set_learning(mode)
            return ok, learning_text(ok, name, on)

        def then(ok: bool, text: str) -> None:
            self.learning_result.emit(ok, text if text.startswith(name) else f"{name}: {text}")

        self.run_on_link(link, learn, then)

    def _open_waiting_held(self) -> bool:
        """Another trackball's mode stayed on while one held the ring (it waited): its turn now.
        Its repeats were already seen, so they won't open it by themselves. Not one the guide's
        switch started that nobody has used yet. True when a ring opened."""
        for key, mode in self._auto_mode.items():
            other = self.links.get(key)
            if mode != AUTO_OFF and other is not None and other is not self._held and key not in self._auto_unused:
                self.open_held(other, other.active_layer)
                self.ring.set_hint(self._held_hint(mode))
                return True
        return False

    def _reopen_held(self) -> bool:
        """A gesture with a held button has ended: a ring held open that it took over comes back,
        if its mode is still on."""
        if self._held is not None or self._active is not None or self.paused:
            return False
        return self._open_waiting_held()

    def open_held(self, link: DeviceLink, layer: int, threshold: int = 0) -> None:
        """Show the ring now (no delay) and keep it open until close_held. `threshold`: the
        flick distance for the circle; 0 keeps the last one known."""
        if not self.settings.enabled or not self.settings_for(link).trackball_on:
            return
        self._delay.stop()
        self._flash.stop()
        self._message.stop()
        self._pending_message = None
        self.ring.clear_message()
        self._held, self._held_layer, self._active = link, layer, None
        self.ring.set_hint(())   # the callers set the learn line again where it belongs
        self.ring.set_long([])   # another trackball's long flicks aren't this one's
        self._show_layer(link, layer)
        self.ring.begin(threshold or self.ring.threshold)
        self._shown = False
        eff = self._use(link)
        if eff.position == "pointer":  # the pointer stands still in this mode
            self.cursor.request(self._held_pos)
        else:
            self._held_pos(None)
        self._idle.start()

    def _held_pos(self, pos: Optional[QPoint]) -> None:
        if self._held is None or self._shown:
            return
        self._shown = True
        self.ring.show_at(pos)

    def close_held(self) -> None:
        """Fade the ring held open; a flash still running finishes first."""
        self._held = self._active = None
        self._idle.stop()
        self._poll.setInterval(IDLE_POLL_MS)
        self._app_after_gesture()
        after, self._after_close_msgs = self._after_close_msgs, {}
        # the switch's message that waited for this ring, if those layers are still the ones on
        after = {k: m for k, m in after.items()
                 if k in self.links and self.links[k] is not None and m[3].active_layer == m[4]}
        if after and not self._ring_busy() and not self.paused and time.monotonic() <= self._after_close_until:
            self._app_msgs = after
            self._show_app_msgs()
            return
        if not self._flash.isActive():
            self.ring.fade_out()

    def _held_event(self, link: DeviceLink, ev: GestureEvent) -> None:
        """A gesture inside the ring held open: light it up, flash, back to rest. The ring
        stays where it is; no delay, no fade-out between gestures."""
        self._idle.start()
        self.ring.undim()
        if ev.kind == EVT_GESTURE_START:
            self._flash.stop()
            self._active = link
            self._stats = {}
            self._began_at = time.monotonic()
            self._poll.setInterval(POLL_MS)
            if ev.layer != self._held_layer:
                self._held_layer = ev.layer
                self._layer_in_passing(link, ev.layer)
                self._show_layer(link, ev.layer)
            self._set_long(link, ev.layer, ev)
            self.ring.begin(ev.threshold)
        elif ev.kind == EVT_GESTURE_MOVE:
            self._stats["moves"] = self._stats.get("moves", 0) + 1
            self.ring.move_to(ev.x, ev.y, ev.direction, ev.is_long)
        elif ev.kind == EVT_GESTURE_END:
            was_active, self._active = self._active is not None, None
            self._poll.setInterval(IDLE_POLL_MS)
            if was_active:
                self._log_gesture(ev)
            self._app_after_gesture()  # a switch by program that waited for this gesture
            if ev.direction != GESTURE_NONE and ev.direction < 8:
                self.ring.flash(ev.direction, ev.is_long)
                self._flash.start()
            else:
                self.ring.rest()

    def _held_idle(self) -> None:
        """No movement for a while: faint, if the settings want it, so it doesn't hide what's
        under it (off by default: a faint ring looked switched off while it was still on)."""
        if self._held is not None and not self._flash.isActive() and self.settings.held_faint:
            self.ring.dim(HELD_FAINT)

    def _held_hint(self, mode: int) -> tuple:
        """The line in a ring held open: how learning ends, or for Gestures on / off that Esc
        ends it, when Esc is really taken."""
        if mode in LEARN_HINTS:
            return LEARN_HINTS[mode]
        if mode != AUTO_ON:
            return ()
        esc = self.esc is not None and self.esc.held
        link = self._held
        # the firmware's button_ends_gestures(): not where the layer makes the gestures, nor in a ball mode
        button = (link is not None and link.button_ends and self._held_layer not in link.gesture_layers
                  and not getattr(link, "ball_mode", 0))
        return BUTTON_HINT if button else ESC_HINT if esc else ()


def learning_text(ok: bool, name: str, on: bool) -> str:
    if ok:
        return f"{name}: learning {'started' if on else 'ended'}"
    if not on:
        return f"{name}: learning could not be ended; press any trackball button."
    return (f"{name} can't start learning: its firmware is older than this guide (flash the current "
            "one in Kloopy's Build & Flash), or its gestures are switched off.")


def _present_paths() -> Dict[str, str]:
    """The connected trackballs: path -> serial number ("" for none)."""
    from .hid_device import list_connected_ploopy_devices

    return {d.path: getattr(d, "serial", "") or "" for d in list_connected_ploopy_devices()}


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def instance_name() -> str:
    """The guide's single-instance name. Under `python -m unittest` each test run gets its own
    harmless one, so that no test reaches (or uses up) the user's own guide, also through code
    that can't let an exception out (a window's closeEvent)."""
    if _running_unittest():
        return f"kloopy-hud-test-{os.getpid()}"
    return _real_instance_name()


def _real_instance_name() -> str:
    user = os.getuid() if hasattr(os, "getuid") else os.environ.get("USERNAME", "user")
    return f"kloopy-hud-{user}"


def _running_unittest() -> bool:
    main = sys.modules.get("__main__")
    spec = getattr(main, "__spec__", None)
    return getattr(spec, "name", "") == "unittest.__main__"


def guide_name_taken(timeout_ms: int = 200) -> bool:
    """A guide holds the single-instance name. On Windows read from the pipe listing, which
    never blocks and also counts a guide that doesn't answer (0.5.0's never accepts, so after
    some connections nobody gets through and it looked like none ran). Elsewhere a short
    connection: refused at once when no guide listens, and the guide accepts every one."""
    name = platform_support.socket_name(instance_name())
    exists = platform_support.windows_pipe_exists(name)
    if exists is not None:
        return exists
    from PyQt6.QtNetwork import QLocalSocket

    sock = QLocalSocket()
    sock.connectToServer(name)
    ok = sock.waitForConnected(timeout_ms)
    if ok:
        sock.disconnectFromServer()
    sock.abort()
    return ok


QUIT_MESSAGE = b"quit\n"
PAUSE_MESSAGE = b"pause\n"  # Kloopy's training: keep quiet for PAUSE_S, sent again every few seconds
# Kloopy wrote to a trackball: the guide reads its button map, gestures and names again at the
# next gesture (instead of at every gesture, which cost about a dozen exchanges each time)
REFRESH_MESSAGE = b"refresh\n"
_MESSAGES = (QUIT_MESSAGE, PAUSE_MESSAGE, REFRESH_MESSAGE)
_MAX_MESSAGE = max(len(m) for m in _MESSAGES)
MAX_GUIDE_CLIENTS = 8      # connections at once; more are dropped
GUIDE_CLIENT_MS = 2000     # a client that says nothing useful is dropped after this


class GuideListener(QObject):
    """Answers on the guide's single-instance name. Connecting and disconnecting (another
    guide starting, Kloopy's guide_running) does nothing; the exact message "quit\n" asks the
    guide to quit, as its tray entry does. Anything else, or more than that, is dropped. Never
    waits on a client: it reads what has arrived and drops a silent one after a while."""

    quitRequested = pyqtSignal()
    pauseRequested = pyqtSignal()  # "pause\n": show nothing for PAUSE_S (Kloopy's training)
    refreshRequested = pyqtSignal()  # "refresh\n": Kloopy wrote to a trackball

    def __init__(self, server) -> None:
        super().__init__(server)
        self._server = server
        self._clients: Dict[object, bytearray] = {}
        server.newConnection.connect(self._accept)

    def _accept(self) -> None:
        while (sock := self._server.nextPendingConnection()) is not None:
            if len(self._clients) >= MAX_GUIDE_CLIENTS:
                sock.abort()
                sock.deleteLater()
                continue
            sock.setReadBufferSize(_MAX_MESSAGE + 1)
            self._clients[sock] = bytearray()
            sock.readyRead.connect(lambda s=sock: self._read(s))
            sock.disconnected.connect(lambda s=sock: self._drop(s))
            QTimer.singleShot(GUIDE_CLIENT_MS, lambda s=sock: self._drop(s))
            if sock.bytesAvailable():
                self._read(sock)

    def _read(self, sock) -> None:
        buf = self._clients.get(sock)
        if buf is None:
            return
        buf += bytes(sock.read(_MAX_MESSAGE + 1 - len(buf)))
        if bytes(buf) == QUIT_MESSAGE:
            log.info("Asked to quit by Kloopy")
            self._drop(sock)
            self.quitRequested.emit()
        elif bytes(buf) == PAUSE_MESSAGE:
            self._drop(sock)
            self.pauseRequested.emit()
        elif bytes(buf) == REFRESH_MESSAGE:
            self._drop(sock)
            self.refreshRequested.emit()
        elif not any(m.startswith(bytes(buf)) for m in _MESSAGES):
            self._drop(sock)  # not a message, or too long

    def _drop(self, sock) -> None:
        if self._clients.pop(sock, None) is None:
            return
        try:
            sock.abort()
            sock.deleteLater()
        except RuntimeError:  # already deleted with the server
            pass


def _single_instance(app: QApplication) -> Optional[QObject]:
    """One guide per user: returns the server that holds the name, or None if another
    guide already runs. Its `listener` (GuideListener) says when Kloopy asks it to quit."""
    from PyQt6.QtNetwork import QLocalServer

    from .single_window import local_server

    name = platform_support.socket_name(instance_name())
    if guide_name_taken():  # also an older guide, which doesn't hold the mutex
        return None
    end = time.monotonic() + 5
    while not platform_support.windows_hold(name + "-guide"):
        # another one is just starting (then it listens in a moment) or just ending
        if guide_name_taken() or time.monotonic() > end:
            return None
        time.sleep(0.1)
    server = local_server(app)
    for _attempt in range(2):
        # listen first, ask later: of two starts at the same time only one can get the name
        if server.listen(name):
            break
        if guide_name_taken():
            return None
        QLocalServer.removeServer(name)  # left behind by a crash
    server.listener = GuideListener(server)
    return server


def pause_guide(timeout_ms: int = 200) -> bool:
    """Ask the running guide to show nothing for PAUSE_S seconds (Kloopy's training, which
    sends it again every few seconds; the guide comes back by itself when that stops). Its
    event lease and the trackball's modes stay as they are. True when it was sent; never
    raises, and waits at most about `timeout_ms` a few times. An older guide drops it."""
    return _send_to_guide(PAUSE_MESSAGE, timeout_ms, "pause")


def tell_guide_trackball_written(timeout_ms: int = 200) -> bool:
    """For Kloopy, after it wrote to a trackball (button map, macros, gestures, long flicks,
    LEDs, wheels, Tap / Hold): the running guide reads them again at the next gesture. Without
    it the guide notices within LABELS_MAX_AGE_S. True when it was sent; never raises. Cheap
    enough to call after each write; an older guide drops it."""
    return _send_to_guide(REFRESH_MESSAGE, timeout_ms, "read the trackballs again")


def _send_to_guide(message: bytes, timeout_ms: int, what: str) -> bool:
    try:
        from PyQt6.QtNetwork import QLocalSocket

        if not guide_name_taken(timeout_ms):
            return False
        sock = QLocalSocket()
        sock.connectToServer(platform_support.socket_name(instance_name()))
        if not sock.waitForConnected(timeout_ms):
            return False
        sock.write(message)
        ok = sock.waitForBytesWritten(timeout_ms)
        sock.disconnectFromServer()
        sock.abort()
        return bool(ok)
    except Exception as exc:  # never let a guide that went away stop Kloopy
        log.info("Couldn't ask the gesture guide to %s: %s", what, exc)
        return False


def quit_running_guide(timeout_ms: int = 1500, leaving_ms: int = 8000) -> bool:
    """Ask the running guide to quit, for Kloopy quitting too; waits until it has gone.
    True when no guide runs any more, False when it is still there: it has `timeout_ms` to take the
    request (a guide older than this command ignores it), and then `leaving_ms` to end, which can take
    seconds on Windows. Only this run ends: hud.json and the start at login stay as they are. Never
    kills a process."""
    from PyQt6.QtNetwork import QLocalSocket

    name = platform_support.socket_name(instance_name())
    deadline = time.monotonic() + timeout_ms / 1000

    def left_ms(most: int) -> int:
        return max(1, min(most, int((deadline - time.monotonic()) * 1000)))

    while True:
        if not guide_name_taken(left_ms(200)):
            return True  # none runs
        sock = QLocalSocket()
        sock.connectToServer(name)
        if sock.waitForConnected(left_ms(500)):
            break
        why = sock.errorString()
        sock.abort()
        if time.monotonic() >= deadline:
            log.info("The running gesture guide can't be asked to quit: %s", why)
            return False
        time.sleep(0.1)
    sock.write(QUIT_MESSAGE)
    sock.waitForBytesWritten(200)
    if sock.state() != QLocalSocket.LocalSocketState.UnconnectedState:
        sock.waitForDisconnected(left_ms(timeout_ms))
    # the guide drops us first, then releases the trackballs, then the name
    accepted = sock.state() == QLocalSocket.LocalSocketState.UnconnectedState
    sock.abort()
    if accepted:
        deadline = time.monotonic() + leaving_ms / 1000
    while guide_name_taken(100):
        if time.monotonic() >= deadline:
            log.info("The running gesture guide %s", "was asked to quit but is still there" if accepted
                     else "did not take the request to quit (older than this Kloopy?)")
            return False
        time.sleep(0.1)
    return True


def _wake_python_on_signals(app: QApplication) -> None:
    """Python runs signal handlers only when it gets control; while Qt's event loop waits,
    a signal arriving (Ctrl+C, SIGTERM at logout) would wait too. A no-op timer every 250 ms
    fixed that but woke the guide four times a second. Instead the signal writes a byte to a
    socket that Qt watches, which gives Python control exactly then."""
    import signal
    import socket

    from PyQt6.QtCore import QSocketNotifier

    try:
        rsock, wsock = socket.socketpair()
        for s in (rsock, wsock):
            s.setblocking(False)
        signal.set_wakeup_fd(wsock.fileno())
    except (OSError, ValueError, AttributeError):
        _timer(app, 250, lambda: None).start()  # the old way, where the above isn't possible
        return

    def drain(_fd=None) -> None:
        try:
            rsock.recv(64)
        except OSError:
            pass

    notifier = QSocketNotifier(rsock.fileno(), QSocketNotifier.Type.Read, app)
    notifier.activated.connect(drain)
    app._kloopy_signal_wake = (rsock, wsock, notifier)  # keep them alive


LOG_FILE = "hud.log"
_log_file_handler: Optional[logging.Handler] = None


class SettingsWatcher(QObject):
    """`changed` when the guide's settings may have changed: the folder (a file Kloopy wrote,
    by replacing it, or a new one) and the files the guide reads that people may also edit by
    hand, in place (hud.json, app_layers.json): a folder doesn't tell about those. A file that
    is replaced or appears later is watched again."""

    changed = pyqtSignal()

    def __init__(self, files: List[Path], parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._files = [Path(f) for f in files if f is not None]
        self._watcher = QFileSystemWatcher(self)
        self._watcher.fileChanged.connect(self._on_change)
        self._watcher.directoryChanged.connect(self._on_change)
        self.watch()

    def watch(self) -> None:
        watched = set(self._watcher.files() + self._watcher.directories())
        for p in [*self._files, *{f.parent for f in self._files}]:
            if p.exists() and str(p) not in watched:
                self._watcher.addPath(str(p))

    def _on_change(self, _path: str = "") -> None:
        self.watch()  # a replaced file drops out of the watch list
        self.changed.emit()


def configure_logging(debug: bool, folder: Optional[Path] = None) -> Optional[Path]:
    """The guide is quiet by default: warnings to stderr (an installed, windowed guide has
    none), and unexpected errors to hud.log once install_error_log() was called. In debug mode
    (the settings' "debug log", or KLOOPY_DEBUG=1) it logs what it does, the per-gesture lines
    included, to hud.log in Kloopy's settings folder (512 KB, two older copies kept); the finer
    lines (debug level) only with KLOOPY_DEBUG=2. Returns the log file in debug mode, else None."""
    global _log_file_handler
    import logging.handlers

    level = os.environ.get("KLOOPY_DEBUG", "").strip()
    debug = debug or level not in ("", "0")
    fine = level == "2"
    root = logging.getLogger()
    if not getattr(configure_logging, "_stderr", None):
        h = logging.StreamHandler()
        h.setFormatter(logging.Formatter("%(asctime)s %(name)s: %(message)s"))
        root.addHandler(h)
        configure_logging._stderr = h
    configure_logging._stderr.setLevel(logging.INFO if debug else logging.WARNING)
    if debug and _log_file_handler is None:
        if folder is None:
            from .profiles import default_config_dir

            folder = default_config_dir()
        make_private(folder)
        _log_file_handler = logging.handlers.RotatingFileHandler(
            folder / LOG_FILE, maxBytes=512 * 1024, backupCount=2, encoding="utf-8")
        _log_file_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        root.addHandler(_log_file_handler)
    elif not debug and _log_file_handler is not None:
        root.removeHandler(_log_file_handler)
        _log_file_handler.close()
        _log_file_handler = None
    if _log_file_handler is not None:
        _log_file_handler.setLevel(logging.DEBUG if fine else logging.INFO)
    _errors_to_file(not debug)  # the debug log has the errors already
    root.setLevel((logging.DEBUG if fine else logging.INFO) if debug else logging.WARNING)
    return Path(_log_file_handler.baseFilename) if _log_file_handler is not None else None


_error_folder: Optional[Path] = None   # install_error_log: unexpected errors go to hud.log here
_error_handler: Optional[logging.Handler] = None


def _errors_to_file(on: bool) -> None:
    global _error_handler
    import logging.handlers

    root = logging.getLogger()
    if on and _error_folder is not None and _error_handler is None:
        make_private(_error_folder)
        _error_handler = logging.handlers.RotatingFileHandler(  # opened only when there is an error
            _error_folder / LOG_FILE, maxBytes=512 * 1024, backupCount=2, encoding="utf-8", delay=True)
        _error_handler.setLevel(logging.ERROR)
        _error_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        root.addHandler(_error_handler)
    elif not on and _error_handler is not None:
        root.removeHandler(_error_handler)
        _error_handler.close()
        _error_handler = None


def install_error_log(what: str, folder: Optional[Path] = None) -> None:
    """For the guide's own processes (`kloopy --hud`, `--hud-settings`): an unexpected error is
    logged to hud.log in Kloopy's settings folder, also without the debug log, and doesn't end
    the process (PyQt ends it on an error in a slot when nobody handles it)."""
    global _error_folder
    if folder is None:
        from .profiles import default_config_dir

        folder = default_config_dir()
    _error_folder = Path(folder)
    _errors_to_file(_log_file_handler is None)

    def hook(exc_type, exc, tb) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        logging.getLogger("kloopy.hud").error("Unexpected error in %s", what, exc_info=(exc_type, exc, tb))

    sys.excepthook = hook


def build_hud(qt_args: List[str]) -> Optional[QApplication]:
    """Set up the guide; returns the application to run, or None when one already runs or
    nothing is on (neither the guide nor switching layers by program)."""
    install_error_log("the gesture guide")
    from .hud_apps import can_watch_apps, load_rules, rules_path, watch_app_in_front

    try:
        from .guide_start import hud_wanted  # Kloopy's, the same answer for starting and login
    except ImportError:
        def hud_wanted() -> bool:
            rules = load_rules(rules_path())
            return load_settings(settings_path()).enabled or (rules.on and bool(rules.apps))
    if not hud_wanted():
        print("The gesture guide and switching layers by program are both off: nothing to run.",
              file=sys.stderr)
        return None
    mode = platform_support.hud_window_mode()
    if mode == "layer-shell":
        platform_support.set_own_env("QT_WAYLAND_SHELL_INTEGRATION", "layer-shell")  # before the QApplication
    elif mode == "xwayland":
        platform_support.set_own_env("QT_QPA_PLATFORM", "xcb")  # an X11 window: on top, unfocused, placeable
    app = QApplication([sys.argv[0], *qt_args])
    from . import wheel_guard

    wheel_guard.install(app)  # the settings window opens in this process on Windows and macOS
    app.aboutToQuit.connect(lambda: wheel_guard.remove(app))
    app.setApplicationName("kloopy-hud")
    app.setDesktopFileName("kloopy")
    app.setQuitOnLastWindowClosed(False)
    platform_support.macos_background_app()  # no Dock icon, never takes focus
    server = _single_instance(app)
    if server is None:
        print("The Kloopy gesture guide is already running.", file=sys.stderr)
        return None

    path = settings_path()
    settings = load_settings(path)
    configure_logging(settings.debug, path.parent)
    cursor = QtCursor()
    if mode in ("layer-shell", "xwayland") and platform_support.desktop() == "kde":
        kwin = KWinCursor()
        if mode == "xwayland":  # KWin's logical position → Qt's xcb coordinates
            scale = platform_support.xwayland_scale()
            kwin.map_point = lambda p: kwin_to_xwayland(p, scale)
        cursor = kwin if kwin.ok else cursor
    ring = GestureRing(mode, settings.size)
    ring.apply_look(settings)
    ctl = HudController(ring, cursor, settings)
    ctl.rules_path = rules_path()
    ctl.can_watch_apps = can_watch_apps()
    ctl.app_rules = load_rules(ctl.rules_path)
    ctl.status.connect(lambda s: log.info("%s", s))
    log.info("Gesture guide started (%s)", mode)
    log.debug("Settings: %s", path)  # the path holds the user's name: only at the finer level

    watcher = SettingsWatcher([path, ctl.rules_path], app)

    ctl.settings_file = path
    watcher.changed.connect(ctl.reload_settings_file)  # also switches the debug log on/off

    import signal

    signal.signal(signal.SIGINT, lambda *a: app.quit())
    signal.signal(signal.SIGTERM, lambda *a: app.quit())
    _wake_python_on_signals(app)

    tray = HudTray(ctl, path, app, mode) if QSystemTrayIcon.isSystemTrayAvailable() else None
    app.aboutToQuit.connect(lambda: ctl.stop(wait=True))
    if isinstance(cursor, KWinCursor):
        app.aboutToQuit.connect(cursor.stop)
    if tray is not None:
        app.aboutToQuit.connect(tray.icon.hide)
    # Kloopy's "quit" works like the tray's Quit; the name goes last, so once it is free
    # the trackballs are released and the event lease has ended
    server.listener.quitRequested.connect(app.quit)
    server.listener.pauseRequested.connect(ctl.pause)
    server.listener.refreshRequested.connect(ctl.trackballs_written)
    apps = None
    if ctl.can_watch_apps:

        from .hud_apps import STATE_OFF, STATE_ON, STATE_RETRYING, write_status

        apps_retry = _timer(app, 15_000, lambda: watch_apps(), single=True)

        def watch_apps(_=None) -> None:  # only while the rules need it
            nonlocal apps
            wanted = ctl.app_rules.wanted
            if apps is None and wanted:
                apps = watch_app_in_front()
                if apps is not None and apps.ok:
                    apps.changed.connect(ctl.app_in_front)
                    state_changed = getattr(apps, "state_changed", None)
                    if state_changed is not None:  # KDE: KWin may come back, or take it later
                        state_changed.connect(write_status)
                    write_status(getattr(apps, "state", STATE_ON))
                    log.info("A layer for the app in front: on")
                else:  # it couldn't start (no session bus yet, say): tried again, and Kloopy is told
                    if apps is not None:
                        apps.stop()
                    apps = None
                    write_status(STATE_RETRYING)
                    apps_retry.start()
            elif apps is not None and not wanted:
                apps.stop()
                apps = None
                write_status(STATE_OFF)
                log.info("A layer for the app in front: off")
            elif not wanted:
                apps_retry.stop()
                write_status(STATE_OFF)

        def stop_apps() -> None:
            apps_retry.stop()
            if apps is not None:
                apps.stop()
            write_status(STATE_OFF)

        watch_apps()
        watcher.changed.connect(watch_apps)
        app.aboutToQuit.connect(stop_apps)
    from .hud_esc import esc_key

    esc = esc_key()
    if esc is not None and esc.ok:
        ctl.esc = esc
        esc.pressed.connect(ctl.esc_pressed)
        if hasattr(esc, "digit"):
            esc.digit.connect(ctl.digit_pressed)
        app.aboutToQuit.connect(esc.stop)
    clipboard = None

    def watch_clipboard(_=None) -> None:  # "Copied" only while the guide shows things
        nonlocal clipboard
        if clipboard is None and ctl.settings.enabled:
            clipboard = ClipboardWatcher(app)
            if clipboard.ok:
                ctl.attach_clipboard(clipboard)  # (it never reads what was copied)
        elif clipboard is not None and not ctl.settings.enabled:
            clipboard.stop()
            clipboard = None

    watch_clipboard()
    watcher.changed.connect(watch_clipboard)
    # neither the guide nor switching is on any more: release the trackballs and quit
    ctl.quit_wanted.connect(app.quit)
    app.aboutToQuit.connect(server.close)
    app._kloopy_hud = (ctl, ring, cursor, watcher, server, tray)  # keep them alive
    ctl.start()
    return app
