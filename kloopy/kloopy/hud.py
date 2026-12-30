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
"""

from __future__ import annotations

from dataclasses import replace
import logging
import os
import threading
import time
from pathlib import Path
import sys
from typing import Callable, Dict, List, Optional, Tuple

from PyQt6.QtCore import QFileSystemWatcher, QObject, QPoint, QRectF, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPen
from PyQt6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from . import platform_support
from .platform_support import make_private
from .custom_channel import (
    AUTO_LEARN,
    AUTO_OFF,
    AUTO_PRACTICE,
    EVT_GESTURE_AUTO,
    EVT_GESTURE_END,
    EVT_GESTURE_MOVE,
    EVT_GESTURE_START,
    EVT_BALL_MODE,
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

log = logging.getLogger("kloopy.hud")
NOTHING_FOUND_MS = 6000  # after start: one notice when no trackball sends gesture events
POLL_MS = 8         # event polling (non-blocking reads) during a gesture
IDLE_POLL_MS = 50   # ... and while waiting for one (8 ms all the time cost ~4.5 % of a laptop core)
SCAN_MS = 5000      # look for (re)connected trackballs
FLASH_MS = 450      # the fired direction stays lit this long
PAUSE_S = 10         # a "pause" from Kloopy's training keeps the guide quiet this long
BALL_MODE_NAMES = {1: "Drag Scroll", 2: "Drag action", 3: "Drag action 2", 4: "Zoom", 5: "Zoom"}
BALL_MODE_MARKS = {1: "S", 2: "D", 3: "D", 4: "Z", 5: "Z"}  # on the tray icon
BALL_MESSAGE_MS = 1600   # "Drag Scroll on: any button ends it"
HELD_IDLE_MS = 2000  # a ring held open turns faint after this long without movement
HELD_FAINT = 0.25    # ... to this share of its opacity
LEARN_HINTS = {      # the line in a ring held open for learning (the pointer stands still)
    AUTO_LEARN: ("Learning: press any trackball button to stop",),
    AUTO_PRACTICE: ("Learning: press any trackball button to stop", "Practice: nothing is carried out"),
}


# ---------------------------------------------------------------------------
# Controller
# ---------------------------------------------------------------------------


class HudTray(QObject):
    """The guide's tray / menu-bar icon: show or pause the guide, its settings, quit. Hidden
    with show_icon off, and absent where the desktop has no tray (e.g. GNOME without an
    extension); the settings dialog in Kloopy still works there."""

    layer_result = pyqtSignal(bool, str)

    def __init__(self, ctl: "HudController", path: Path, app: QApplication, mode: str = "window") -> None:
        super().__init__(app)
        self._mode = mode
        from .app_icon import make_guide_icon

        self._ctl, self._path, self._dialog = ctl, path, None
        self._icon_on = make_guide_icon()
        self._icon_paused = QIcon(self._icon_on.pixmap(64, 64, QIcon.Mode.Disabled))
        self.icon = QSystemTrayIcon(self._icon_on, self)
        menu = QMenu()
        self.act_show = menu.addAction("Show the gesture guide")
        self.act_show.setCheckable(True)
        self.act_show.toggled.connect(self._toggle_shown)
        menu.addAction("Settings…").triggered.connect(self.open_settings)
        menu.addSeparator()
        # one icon for both: Kloopy's entries too; everything that writes stays in Kloopy
        menu.addAction("Open Kloopy").triggered.connect(self.open_kloopy)
        self._profiles_menu = QMenu("Switch Profile", menu)
        menu.addMenu(self._profiles_menu)
        menu.addSeparator()
        self._end_of_trackballs = menu.addSeparator()
        # one trackball: its entries right in the menu; several: a submenu each (_fill_trackballs)
        self._single = _TrackballEntries(self, menu, self._end_of_trackballs)
        self.act_learn, self.act_layer0 = self._single.act_learn, self._single.act_layer0
        self._layers_menu = self._single.layers_menu
        self._subs: List[Tuple[QAction, "_TrackballEntries"]] = []
        self._subs_key: Optional[tuple] = None
        ctl.learning_changed.connect(self._learning_changed)
        ctl.learning_result.connect(self._learning_result)
        self.layer_result.connect(self._layer_switched)
        menu.addAction("Quit the gesture guide").triggered.connect(app.quit)
        self._menu = menu  # keep it alive
        # names given in Kloopy meanwhile: read again whenever the menu opens
        menu.aboutToShow.connect(lambda: self.sync(self._ctl.settings))
        menu.aboutToShow.connect(self._fill_profiles)  # read when the menu opens: they change
        self.icon.setContextMenu(menu)
        self.icon.activated.connect(self._activated)
        self._layer_link: Optional[DeviceLink] = None  # the trackball whose layer the icon shows
        ctl.settings_applied.connect(self.sync)
        ctl.status.connect(lambda _text: self.sync(self._ctl.settings))
        ctl.layer_changed.connect(self._layer_changed)
        self.sync(ctl.settings)
        # "why does nothing happen": say so once if no trackball sends gesture events
        _timer(self, NOTHING_FOUND_MS, self._nothing_found, single=True).start()

    def sync(self, settings: HudSettings) -> None:
        self.act_show.blockSignals(True)
        self.act_show.setChecked(settings.enabled)
        self.act_show.blockSignals(False)
        self.icon.setToolTip(self.tooltip(settings))
        self.icon.setIcon(self._current_icon(settings))
        self._fill_trackballs()
        self.icon.setVisible(settings.show_icon)

    def _layer_changed(self, link: "DeviceLink") -> None:
        self._layer_link = link
        self.sync(self._ctl.settings)

    def _menu_link(self) -> Optional["DeviceLink"]:
        """The trackball the layer entries are for: the one used last, else the first."""
        links = getattr(self._ctl, "links", {}).values()
        return self._followed_link() or next((v for v in links if v is not None), None)

    def open_kloopy(self) -> None:
        """Kloopy's window; a running Kloopy comes to the front."""
        platform_support.start_detached(platform_support.kloopy_command())

    def _profile_entries(self) -> list:
        """Saved profiles (not backups), only for the models connected, or all when none is."""
        from . import profile_library
        from .profiles import ProfileStore

        try:
            entries = profile_library.entries(ProfileStore())
        except Exception as exc:
            log.warning("Can't read the profiles: %s", exc)
            return []
        models = {l.device.model.model_id for l in self._live_links()}
        return [e for e in entries if not models or e.device in models]

    def _fill_profiles(self) -> None:
        """"Switch Profile": Kloopy writes it (backup, checks, Undo, and which trackball when
        several fit); the guide only asks it to, with the profile's file name."""
        command = getattr(platform_support, "switch_profile_command", None)
        entries = self._profile_entries() if command is not None else []
        self._profiles_menu.clear()
        for e in entries:
            self._profiles_menu.addAction(e.name.replace("&", "&&")).triggered.connect(
                lambda _c=False, name=e.path.name: platform_support.start_detached(
                    platform_support.switch_profile_command(name)))
        if not entries:
            act = self._profiles_menu.addAction("(No saved profiles)" if command is not None
                                                else "(Needs a newer Kloopy)")
            act.setEnabled(False)

    def _live_links(self) -> List["DeviceLink"]:
        links = getattr(self._ctl, "links", {})
        live = [v for v in links.values() if v is not None]
        return sorted(live, key=lambda l: (link_label(links, l).casefold(), l.key))

    def _fill_trackballs(self) -> None:
        """One trackball (or none): its entries in the menu itself, as before. Several: a
        submenu each, by name, with the same entries; rebuilt only when the trackballs or
        their names change (rebuilding would close an open menu)."""
        links = getattr(self._ctl, "links", {})
        live = self._live_links()
        several = len(live) > 1
        for act in (self.act_learn, self.act_layer0, self._layers_menu.menuAction()):
            act.setVisible(not several)
        if not several:
            self._drop_subs()
            self._single.fill(live[0] if live else None)
            return
        key = tuple((l.key, link_label(links, l)) for l in live)
        if key != self._subs_key:
            self._drop_subs()
            self._subs_key = key
            for link in live:
                sub = QMenu(link_label(links, link).replace("&", "&&"), self._menu)
                entries = _TrackballEntries(self, sub, None)
                self._subs.append((self._menu.insertMenu(self._end_of_trackballs, sub), entries))
                entries.sub = sub
        for (_act, entries), link in zip(self._subs, live):
            entries.fill(link)

    def _drop_subs(self) -> None:
        for act, entries in self._subs:
            self._menu.removeAction(act)
            entries.sub.deleteLater()
        self._subs, self._subs_key = [], None

    def _entries(self) -> List["_TrackballEntries"]:
        return [self._single] + [e for _a, e in self._subs]

    def go_to_layer(self, layer: int, link: Optional["DeviceLink"] = None) -> None:
        """In the background, over an own connection: the reader thread owns the link's."""
        from . import live_layer

        link = link or self._menu_link()
        path = getattr(link.device, "device_path", None) if link is not None else None

        def work():
            try:
                res = live_layer.go_to_layer(layer, path=path)
            except Exception as exc:
                res = (False, str(exc))
            self.layer_result.emit(*res)

        threading.Thread(target=work, daemon=True).start()

    def _learn_clicked(self, link: Optional["DeviceLink"], checked: bool) -> None:
        """The tick follows the firmware's events, not the click: it ends the mode itself too."""
        self._learning_changed()
        self._ctl.set_learning(link or self._menu_link(), checked)

    def _learning_changed(self, _on: bool = False) -> None:
        for entries in self._entries():
            entries.tick()

    def _learning_result(self, ok: bool, text: str) -> None:
        if not ok:
            self.icon.showMessage("Kloopy gesture guide", text, QSystemTrayIcon.MessageIcon.Warning, 10000)

    def _layer_switched(self, ok: bool, text: str) -> None:
        if not ok:
            self.icon.showMessage("Kloopy gesture guide", text, QSystemTrayIcon.MessageIcon.Warning, 10000)

    def _followed_link(self) -> Optional["DeviceLink"]:
        link = self._layer_link
        return link if link is not None and self._ctl.links.get(link.key) is link else None

    def _current_icon(self, settings: HudSettings) -> QIcon:
        icon = self._base_icon(settings)
        if not settings.enabled:
            return icon
        mode = next((v.ball_mode for v in getattr(self._ctl, "links", {}).values()
                     if v is not None and getattr(v, "ball_mode", 0)), 0)
        if not mode:
            return icon
        key = (id(icon), mode)
        if getattr(self, "_mode_icon_key", None) != key:
            self._mode_icon_key, self._mode_icon = key, _with_mark(icon, BALL_MODE_MARKS.get(mode, "•"))
        return self._mode_icon

    def _base_icon(self, settings: HudSettings) -> QIcon:
        if not settings.enabled:
            return self._icon_paused
        link = self._followed_link()
        if settings.tray_layer and link is not None:
            from .app_icon import make_layer_icon

            layer = link.active_layer
            key = (layer, link.layer_color(layer))
            if getattr(self, "_layer_icon_key", None) != key:
                self._layer_icon_key, self._layer_icon = key, make_layer_icon(*key)
            return self._layer_icon
        return self._icon_on

    def tooltip(self, settings: HudSettings) -> str:
        if not settings.enabled:
            return "Kloopy gesture guide (paused)"
        n = getattr(self._ctl, "live_count", None)
        if n is None:
            return "Kloopy gesture guide"
        if n == 0:
            return ("Kloopy gesture guide: no trackball with gesture events "
                    "(firmware without the guide option?)")
        text = f"Kloopy gesture guide: {n} trackball{'s' if n != 1 else ''} with gesture events"
        links = getattr(self._ctl, "links", {})
        for other in (v for v in links.values() if v is not None and getattr(v, "ball_mode", 0)):
            text += (f"\n{link_label(links, other)}: {BALL_MODE_NAMES.get(other.ball_mode, 'Ball mode')} on"
                     " (any button ends it)")
        link = self._followed_link()
        if link is not None:
            layer = link.active_layer
            text += f"\n{link_label(self._ctl.links, link)}: L{layer} · {link.layer_title(layer)}"
        return text

    def _nothing_found(self) -> None:
        if (self._ctl.settings.enabled and self.icon.isVisible()
                and getattr(self._ctl, "live_count", 1) == 0):
            self.icon.showMessage(
                "Kloopy gesture guide",
                "No trackball with gesture events found. The guide needs Kloopy firmware with "
                "“On-screen gesture guide support” (on by default since 0.3.0).",
                QSystemTrayIcon.MessageIcon.Information, 8000)

    def _toggle_shown(self, on: bool) -> None:
        s = load_settings(self._path)
        s.enabled = on
        save_settings(s, self._path)  # the file watcher applies it (and Kloopy's dialog sees it)
        self._ctl.apply_settings(s)

    def _activated(self, reason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.open_settings()

    def _forget_dialog(self, *_args) -> None:
        self._dialog = None

    def open_settings(self) -> None:
        """Kloopy's guide settings. Usually in this process: no second program (on Windows a
        source checkout would open a console for it), and the file watcher applies the
        result. In layer-shell mode every window of this process becomes a layer-shell
        surface (QT_WAYLAND_SHELL_INTEGRATION is set for the whole process), so the dialog
        would come up unplaced, full screen on some monitor (reported on KDE): there it
        opens as `kloopy --hud-settings`, a normal window in a process of its own."""
        if self._mode == "layer-shell":
            platform_support.start_detached(platform_support.hud_settings_command())
            return
        from .hud_settings_dialog import HudSettingsDialog

        if self._dialog is not None and self._dialog.isVisible():
            self._dialog.raise_()
            self._dialog.activateWindow()
            return
        self._dialog = HudSettingsDialog(settings_path=self._path, running=lambda: True,
                                         start=lambda: None)
        self._dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        # Qt deletes it on close: forget it then, or the next open touches a deleted object
        # (an exception in a Qt slot aborts the guide; seen on Windows)
        self._dialog.destroyed.connect(self._forget_dialog)
        self._dialog.show()
        self._dialog.raise_()
        self._dialog.activateWindow()


def _with_mark(icon: QIcon, letter: str) -> QIcon:
    """The tray icon with a small round mark in a corner: a ball mode is on."""
    pm = icon.pixmap(64, 64)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    box = QRectF(34, 34, 29, 29)
    p.setPen(QPen(QColor("#111111"), 3))
    p.setBrush(QColor("#ffd166"))
    p.drawEllipse(box)
    font = QFont()
    font.setBold(True)
    font.setPixelSize(20)
    p.setFont(font)
    p.setPen(QColor("#111111"))
    p.drawText(box, int(Qt.AlignmentFlag.AlignCenter), letter)
    p.end()
    return QIcon(pm)


class _TrackballEntries:
    """One trackball's entries in the tray menu: Learn gestures, Back to layer 0, Go to layer.
    Put into `menu` before `before` (None: at the end)."""

    def __init__(self, tray: "HudTray", menu: QMenu, before: Optional[QAction]) -> None:
        self.tray, self.link, self.shown = tray, None, None
        self.sub: Optional[QMenu] = None
        self.act_learn = QAction("Learn gestures", menu)
        self.act_learn.setCheckable(True)
        self.act_learn.triggered.connect(lambda checked: tray._learn_clicked(self.link, checked))
        self.act_layer0 = QAction("Back to layer 0 (drag scroll off)", menu)
        self.act_layer0.triggered.connect(lambda: tray.go_to_layer(0, self.link))
        self.layers_menu = QMenu("Go to layer", menu)
        for act in (self.act_learn, self.act_layer0):
            menu.insertAction(before, act) if before is not None else menu.addAction(act)
        if before is not None:
            menu.insertMenu(before, self.layers_menu)
        else:
            menu.addMenu(self.layers_menu)

    def fill(self, link: Optional["DeviceLink"]) -> None:
        self.link = link
        shown = [f"{i} · {link.layer_title(i)}".replace("&", "&&") for i in range(len(link.keymap))] if link else []
        if shown != self.shown:  # only then: rebuilding would close an open menu
            self.shown = shown
            self.layers_menu.clear()
            for i, text in enumerate(shown):
                self.layers_menu.addAction(text).triggered.connect(
                    lambda _c=False, i=i: self.tray.go_to_layer(i, self.link))
            self.layers_menu.setEnabled(bool(shown))
        self.tick()

    def tick(self) -> None:
        is_learning = getattr(self.tray._ctl, "is_learning", None)
        on = self.link is not None and is_learning is not None and is_learning(self.link)
        self.act_learn.blockSignals(True)
        self.act_learn.setChecked(on)
        self.act_learn.blockSignals(False)


def _timer(parent: QObject, ms: int, slot, single: bool = False) -> QTimer:
    t = QTimer(parent)
    t.setInterval(ms)
    t.setSingleShot(single)
    t.timeout.connect(slot)
    return t


class HudController(QObject):
    """Links trackballs, turns their gesture events into the ring's behaviour."""

    status = pyqtSignal(str)
    settings_applied = pyqtSignal(object)  # HudSettings, for the tray icon
    layer_changed = pyqtSignal(object)     # DeviceLink whose active layer changed (tray)
    learning_changed = pyqtSignal(bool)    # some trackball is in learn mode (AUTO_LEARN/PRACTICE)
    learning_result = pyqtSignal(bool, str)  # set_learning: (ok, message for the tray)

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

    def start(self) -> None:
        if not self.settings.enabled:  # paused: no trackball opened, no events asked for
            return
        self._running = True
        self.scan()
        self._scan.start()

    def stop(self, wait: bool = False) -> None:
        """Release every trackball. Reader threads close their device themselves (within
        HIDAPI_WAIT_MAX_S on hidapi); with `wait` (quitting) this waits for them."""
        self._running = False
        for t in (self._poll, self._renew, self._scan, self._delay, self._flash, self._idle, self._message):
            t.stop()
        self._held = self._active = None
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
            for reader in list(readers.values()) + getattr(self, "_stopping", []):
                reader.wait(3000)
            self._stopping = []
        else:
            # keep them alive until they finish (they close their device themselves)
            self._stopping = [r for r in getattr(self, "_stopping", []) if not r.isFinished()]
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
        # paused: release the trackballs, so they stop sending events; resumed: open them again
        if settings.enabled and not getattr(self, "_running", False):
            self.start()
        elif not settings.enabled and getattr(self, "_running", False):
            self.stop()
        self.settings_applied.emit(settings)

    # -- devices --

    def scan(self) -> None:
        for link in self._open_devices(self.links):
            self.links[link.key] = link
            link.want_icons = self.settings.icons != "names"
            link.keep_lease = self.paused
            for old in getattr(self, "_stopping", []):
                if old.link.key == link.key:
                    # a reader of the same trackball still on its way out (hidapi can't be
                    # woken): its release would end the lease just asked for
                    old.link.keep_lease = True
            self.layer_changed.emit(link)  # the tray shows its layer from the start
            if hasattr(link.device, "wait_event"):  # a real device: its own reader thread
                reader = LinkReader(link)
                reader.event.connect(self._on_reader_event)
                reader.lost.connect(self._on_reader_lost)
                reader.labels.connect(self._on_reader_labels)
                reader.layer.connect(self._on_reader_layer)
                self.readers[link.key] = reader
                reader.start()
        polled = any(v is not None and k not in self.readers for k, v in self.links.items())
        for t in (self._poll, self._renew):  # only links without a reader thread are polled
            if polled and not t.isActive():
                t.start()
            elif not polled:
                t.stop()
        self._forget_unplugged()
        live = sum(1 for v in self.links.values() if v is not None)
        self.live_count = live
        text = f"{live} trackball(s) with gesture events"
        if text != getattr(self, "_last_status", None):  # scans repeat every few seconds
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
        self._show_layer(link, getattr(self, "_active_layer", 0))
        said = getattr(self, "_long_said", None)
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
        if ev.ball == link.ball_mode:
            return
        link.ball_mode = ev.ball
        self.layer_changed.emit(link)  # the tray icon and its tooltip
        if not ev.ball or self.paused or not self.settings.enabled:
            return
        if not self.settings_for(link).trackball_on or self._ring_busy():
            return
        name = BALL_MODE_NAMES.get(ev.ball, "Ball mode")
        rest = f", or {ev.idle_s} s at rest" if ev.idle_s else ""
        self._show_message(f"{name} on: any button ends it{rest}", None, BALL_MESSAGE_MS, link)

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
        if entries != getattr(self.ring, "icons", None):
            self.ring.set_icons(entries)
        self._apply_long_icons()

    def _apply_long_icons(self) -> None:
        """The outer band's icons, for the long flicks the firmware named at the start."""
        said = getattr(self, "_long_said", None)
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
                was_held = link is self._held
                self._cancel()
                if was_held:
                    self._open_waiting_held()

    def settings_folder_changed(self) -> None:
        """Something in Kloopy's settings folder changed, such as the keyboard layout for
        shortcuts: the next gesture reads the labels again, whatever their age. Kloopy writes
        the layout first and the keys right after, so a read in between could pair old keys
        with the new layout; reading at the gesture (and again at the one after, as the age
        check allows) catches up. A trackball without a reader thread is read here at once,
        as this thread owns it."""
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
            if link is None or key in self.readers:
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
        return time.monotonic() < getattr(self, "_pause_until", 0.0)

    def pause(self, seconds: float = PAUSE_S) -> None:
        """Show nothing for `seconds`: no ring, no messages, no learn ring. The event lease
        keeps running (Kloopy's training uses it too; the guide won't end it, not even when it
        quits meanwhile) and the trackball's modes stay as they are. Sent again every few
        seconds; when that stops, the guide is back by itself."""
        first = not self.paused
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
        if ev.kind == EVT_GESTURE_END:
            self._note_copy(link, ev)
        if self.paused:
            return  # the training shows the gestures
        if self._held is not None:
            if link is self._held:
                self._held_event(link, ev)
            return  # while one trackball holds the ring open, the others wait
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
        if ev.layer != link.active_layer:  # a gesture tells the layer too: no need to wait
            link.active_layer = ev.layer
            self.layer_changed.emit(link)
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
        if was_active:
            self._log_gesture(ev)
        if not self._shown:  # quick gesture: the ring never appeared
            if link is not None:
                self._show_action_message(link, ev)
            if self.ring.showing_ring():
                # the ring of the gesture before (its flash was cut short by this one's start)
                self.ring.fade_out()
            return
        if ev.direction != GESTURE_NONE and ev.direction < 8:
            self.ring.flash(ev.direction, ev.is_long)
            self._flash.start()
        else:
            self.ring.fade_out()

    def _log_gesture(self, ev: GestureEvent) -> None:
        """One line per gesture in the guide's log, so a ring that didn't appear can be
        explained afterwards (it ended before the delay, no pointer position yet, …)."""
        ms = round((time.monotonic() - getattr(self, "_began_at", time.monotonic())) * 1000)
        fired = f"direction {ev.direction}" if ev.direction != GESTURE_NONE and ev.direction < 8 else "no direction"
        if self._shown:
            why = "ring shown"
        elif not self._delay_done:
            why = f"ring not shown (ended before the {self.settings.delay_ms} ms delay)"
        elif not self._pos_ready:
            why = "ring not shown (no pointer position yet)"
        else:
            why = "ring not shown"
        st = getattr(self, "_stats", {})
        log.info("Gesture of %d ms, %s: %s; %d moves, longest wait %.0f ms, %d redraws, longest %.1f ms",
                 ms, fired, why, st.get("moves", 0), st.get("delay", 0.0) * 1000,
                 getattr(self.ring, "paints", 0), getattr(self.ring, "paint_max", 0.0) * 1000)

    def _on_layer_event(self, link: DeviceLink, ev: GestureEvent) -> None:
        """The trackball's layer changed (firmware with EVT_LAYER): the tray at once, the
        open ring's labels, and the layer's name briefly if the settings want it."""
        if ev.layer != link.active_layer:
            link.active_layer = ev.layer
            self.layer_changed.emit(link)
        if self._held is link and ev.layer != self._held_layer:
            self._held_layer = ev.layer
            self._show_layer(link, ev.layer)
        elif self._active is link and ev.layer != getattr(self, "_active_layer", 0):
            # changed during a gesture (a layer key held meanwhile): the open ring follows
            self._show_layer(link, ev.layer)
            said = getattr(self, "_long_said", None)
            if said is not None and said[0] is link:
                # the firmware told the long directions for the old layer: take every
                # direction that has a long action on the new one
                self._set_long(link, ev.layer, replace(said[2], long_dirs=frozenset(range(8))))
        if self.paused:
            return  # the tray follows the layer; nothing shows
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

    def _clipboard_changed(self) -> None:
        """The clipboard really changed (a Ctrl+C in a terminal that copies nothing doesn't
        count): "Copied", as the settings want it. One message: it replaces an action message
        in place; never over a ring in use, never during the training's pause."""
        mode = self.settings.copied_message
        link, until = getattr(self, "_copy_from", (None, 0.0))
        self._copy_from = (None, 0.0)
        ours = link is not None and time.monotonic() < until and self.links.get(link.key) is link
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
        if not (eff.action_message and ev.sent and 0 <= ev.direction < 8):
            return
        layer = getattr(self, "_active_layer", 0)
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
        elif getattr(self, "_pending_message", None):
            self._show_message(*self._pending_message)  # replaces the ring where it is
        else:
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
        if ev.layer != link.active_layer:
            link.active_layer = ev.layer
            self.layer_changed.emit(link)
        if self.paused:
            # a mode started meanwhile (the training's practice) is seen, but opens no ring,
            # not even after the pause: its repeats are the same, so they are skipped too
            return
        if ev.auto == AUTO_OFF:
            if self._held is link:
                self.close_held()
                self._open_waiting_held()
        elif self._held is link:
            if ev.layer != self._held_layer:
                self._held_layer = ev.layer
                self._show_layer(link, ev.layer)
            self._set_long(link, ev.layer, ev)
            self.ring.set_hint(LEARN_HINTS.get(ev.auto, ()))
        elif self._held is None:
            self.open_held(link, ev.layer, ev.threshold)
            self._set_long(link, ev.layer, ev)
            self.ring.set_hint(LEARN_HINTS.get(ev.auto, ()))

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
        if link.key not in self.readers:
            try:
                ok = link.client.set_learning(mode)
            except Exception as exc:
                self.learning_result.emit(False, f"{name}: {exc}")
                return
            self.learning_result.emit(ok, learning_text(ok, name, on))
            return
        from . import live_layer

        path = getattr(link.device, "device_path", None)

        def work():
            try:
                res = live_layer.set_learning(mode, path=path)
            except Exception as exc:
                res = (False, f"{name}: {exc}")
            self.learning_result.emit(*res)

        threading.Thread(target=work, daemon=True).start()

    def _open_waiting_held(self) -> None:
        """Another trackball's mode stayed on while one held the ring (it waited): its turn now.
        Its repeats were already seen, so they won't open it by themselves."""
        for key, mode in self._auto_mode.items():
            other = self.links.get(key)
            if mode != AUTO_OFF and other is not None and other is not self._held:
                self.open_held(other, other.active_layer)
                self.ring.set_hint(LEARN_HINTS.get(mode, ()))
                return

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
                if ev.layer != link.active_layer:
                    link.active_layer = ev.layer
                    self.layer_changed.emit(link)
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
            if ev.direction != GESTURE_NONE and ev.direction < 8:
                self.ring.flash(ev.direction, ev.is_long)
                self._flash.start()
            else:
                self.ring.rest()

    def _held_idle(self) -> None:
        """No movement for a while: faint, so it doesn't hide what's under it."""
        if self._held is not None and not self._flash.isActive():
            self.ring.dim(HELD_FAINT)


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
_MESSAGES = (QUIT_MESSAGE, PAUSE_MESSAGE)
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
    try:
        from PyQt6.QtNetwork import QLocalSocket

        if not guide_name_taken(timeout_ms):
            return False
        sock = QLocalSocket()
        sock.connectToServer(platform_support.socket_name(instance_name()))
        if not sock.waitForConnected(timeout_ms):
            return False
        sock.write(PAUSE_MESSAGE)
        ok = sock.waitForBytesWritten(timeout_ms)
        sock.disconnectFromServer()
        sock.abort()
        return bool(ok)
    except Exception as exc:  # never let a guide that went away stop the training
        log.info("Couldn't ask the gesture guide to pause: %s", exc)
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


def configure_logging(debug: bool, folder: Optional[Path] = None) -> Optional[Path]:
    """The guide is quiet by default: warnings only, to stderr (an installed, windowed guide
    has none, so it says nothing). In debug mode (the settings' "debug log", or
    KLOOPY_DEBUG=1) it logs everything, the per-gesture lines included, to hud.log in
    Kloopy's settings folder (512 KB, two older copies kept). Returns the log file, or None."""
    global _log_file_handler
    import logging.handlers

    debug = debug or os.environ.get("KLOOPY_DEBUG", "").strip() not in ("", "0")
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
    root.setLevel(logging.DEBUG if debug else logging.WARNING)
    return Path(_log_file_handler.baseFilename) if _log_file_handler is not None else None


def build_hud(qt_args: List[str]) -> Optional[QApplication]:
    """Set up the guide; returns the application to run, or None when one already runs."""
    mode = platform_support.hud_window_mode()
    if mode == "layer-shell":
        platform_support.set_own_env("QT_WAYLAND_SHELL_INTEGRATION", "layer-shell")  # before the QApplication
    elif mode == "xwayland":
        platform_support.set_own_env("QT_QPA_PLATFORM", "xcb")  # an X11 window: on top, unfocused, placeable
    app = QApplication([sys.argv[0], *qt_args])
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
    ctl.status.connect(lambda s: log.info("%s", s))
    log.info("Gesture guide started (%s, settings %s)", mode, path)

    watcher = QFileSystemWatcher(app)

    def watch() -> None:
        watched = watcher.files() + watcher.directories()
        for p in (str(path), str(path.parent)):
            if Path(p).exists() and p not in watched:
                watcher.addPath(p)

    def reload(_=None) -> None:
        new = load_settings(path)
        configure_logging(new.debug, path.parent)  # switching the debug log on/off takes effect now
        ctl.apply_settings(new)
        ctl.settings_folder_changed()  # e.g. the keyboard layout for shortcuts (key_layouts.json)
        watch()

    watcher.fileChanged.connect(reload)
    watcher.directoryChanged.connect(reload)
    watch()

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
    clipboard = ClipboardWatcher(app)
    if clipboard.ok:
        ctl.attach_clipboard(clipboard)  # "Copied" (it never reads what was copied)
    app.aboutToQuit.connect(server.close)
    app._kloopy_hud = (ctl, ring, cursor, watcher, server, tray)  # keep them alive
    ctl.start()
    return app
