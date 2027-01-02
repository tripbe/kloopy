"""The gesture guide's tray icon (HudTray): the active layer on the icon, the menu with each
trackball's switch, pausing and the settings."""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import TYPE_CHECKING, List, Optional, Tuple

from PyQt6.QtCore import QObject, QRectF, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPen
from PyQt6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from . import platform_support
from .hud_settings import HudSettings
from .hud_link import DeviceLink, link_label

if TYPE_CHECKING:
    from .hud import HudController

log = logging.getLogger("kloopy.hud")


NOTHING_FOUND_MS = 6000  # after start: one notice when no trackball sends gesture events
BALL_MODE_NAMES = {1: "Drag Scroll", 2: "Drag action", 3: "Drag action 2", 4: "Zoom", 5: "Zoom", 6: "MIDI knob"}
BALL_MODE_MARKS = {1: "S", 2: "D", 3: "D", 4: "Z", 5: "Z", 6: "M"}  # on the tray icon


def ball_mode_text(link) -> tuple:
    """(what the ball does now, how it ends) for the message and the tray's tooltip. A MIDI knob and
    "Ball: Scroll" end only with their own button or leaving the layer (EVT_BALL_MODE `stays`);
    the older modes with any button."""
    from .custom_channel import BALL_KNOB

    mode, idle = getattr(link, "ball_mode", 0), getattr(link, "ball_idle", 0)
    if mode == BALL_KNOB:
        from .midi_controls import NOTHING, ball_key
        knob, sideways = getattr(link, "ball_knob", 0), getattr(link, "ball_sideways", False)
        label = getattr(link, "midi_labels", {}).get(ball_key(knob, sideways), "")
        label = label.replace(NOTHING, "") if label else f"Ball {'↔' if sideways else '↕'}: MIDI {knob + 1}"
        return label, STAYS
    if getattr(link, "ball_stays", False):  # the key "Ball: Scroll" (so far the only other one)
        return "Ball: Scroll" if mode == 1 else f"Ball: {BALL_MODE_NAMES.get(mode, 'mode')}", STAYS
    name = BALL_MODE_NAMES.get(mode, "Ball mode")
    return name, "any button ends it" + (f", or {idle} s at rest" if idle else "")


STAYS = "the same button ends it, or leaving the layer"


def wheels_text(link) -> str:
    """While the ball turns a knob: what the A+'s wheels turn meanwhile ("Wheels: Gain · Attack",
    "Left wheel: Gain"), "" when neither has a partner (they do what the layer says)."""
    from .custom_channel import BALL_KNOB

    controls = getattr(link, "midi_named", None) or getattr(link, "midi_controls", None)
    wheels = getattr(controls, "wheels", None) if controls is not None else None
    if getattr(link, "ball_mode", 0) != BALL_KNOB or wheels is None:
        return ""
    left, right = wheels.turns(getattr(link, "ball_knob", 0), controls)

    def name(i: int) -> str:
        c = controls.slots[i]
        return (c.name if c is not None else "") or f"MIDI {i + 1}"
    if left is not None and right is not None:
        return f"Wheels: {name(left)} · {name(right)}"
    if left is not None:
        return f"Left wheel: {name(left)}"
    if right is not None:
        return f"Right wheel: {name(right)}"
    return ""


# ---------------------------------------------------------------------------
# Tray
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
        self._mode_icon_key = self._layer_icon_key = None  # what the cached tray icons were made for
        self._icon_on = make_guide_icon()
        self._icon_paused = QIcon(self._icon_on.pixmap(64, 64, QIcon.Mode.Disabled))
        self.icon = QSystemTrayIcon(self._icon_on, self)
        menu = QMenu()
        # Pause: in memory only (the icon stays, so it can be resumed here); switching the
        # guide off for good is a setting (Settings…, or Kloopy), and then the process may quit
        self.act_show = menu.addAction("Pause the gesture guide")
        self.act_show.setCheckable(True)
        self.act_show.toggled.connect(self._toggle_paused)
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
        self.act_quit = menu.addAction("Quit the gesture guide")
        self.act_quit.triggered.connect(app.quit)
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
        shows = settings.enabled  # else the process runs only for switching layers by program
        self.act_show.setText("Pause the gesture guide" if shows else "Pause switching layers by program")
        self.act_quit.setText("Quit the gesture guide" if shows else "Quit switching layers by program")
        self.act_show.blockSignals(True)
        self.act_show.setChecked(self._paused())
        self.act_show.blockSignals(False)
        self.icon.setToolTip(self.tooltip(settings))
        self.icon.setIcon(self._current_icon(settings))
        self._fill_trackballs()
        for entries in self._entries():  # learning shows the ring; the flat entries may be hidden (several)
            entries.act_learn.setVisible(shows and entries.act_layer0.isVisible())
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
        """On the guide's own connection to that trackball (its reader thread runs it); with no
        trackball linked, in the background over an own connection to the first one found."""
        from . import live_layer

        link = link or self._menu_link()
        if link is not None and hasattr(self._ctl, "run_on_link"):
            name = link.device.model.short_name

            def go(l):
                info = getattr(l.device, "info", None)
                if info is not None and layer >= info.layer_count:
                    return False, f"{name} has layers 0 to {info.layer_count - 1}."
                ok = l.client.go_to_layer(layer)
                return ok, live_layer.result_text(ok, name, layer)

            self._ctl.run_on_link(link, go, lambda ok, text: self.layer_result.emit(ok, text))
            return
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

    def _paused(self) -> bool:
        return bool(getattr(self._ctl, "suspended", False))

    def _current_icon(self, settings: HudSettings) -> QIcon:
        icon = self._base_icon(settings)
        if not settings.enabled or self._paused():
            return icon
        mode = next((v.ball_mode for v in getattr(self._ctl, "links", {}).values()
                     if v is not None and getattr(v, "ball_mode", 0)), 0)
        if not mode:
            return icon
        key = (id(icon), mode)
        if self._mode_icon_key != key:
            self._mode_icon_key, self._mode_icon = key, _with_mark(icon, BALL_MODE_MARKS.get(mode, "•"))
        return self._mode_icon

    def _base_icon(self, settings: HudSettings) -> QIcon:
        if self._paused():
            return self._icon_paused
        link = self._followed_link()
        if settings.tray_layer and link is not None:
            from .app_icon import make_layer_icon

            layer = link.active_layer
            key = (layer, link.layer_color(layer))
            if self._layer_icon_key != key:
                self._layer_icon_key, self._layer_icon = key, make_layer_icon(*key)
            return self._layer_icon
        return self._icon_on

    def tooltip(self, settings: HudSettings) -> str:
        name = "Kloopy gesture guide" if settings.enabled else "Kloopy: switching layers by program"
        if self._paused():
            return f"{name} (paused)"
        n = getattr(self._ctl, "live_count", None)
        if n is None:
            return name
        if not settings.enabled:  # only switching: no gesture events, the layers count
            text = name + (f": {n} trackball{'s' if n != 1 else ''}" if n else ": no trackball with Kloopy's firmware")
            for link in self._live_links():
                layer = link.active_layer
                text += f"\n{link_label(self._ctl.links, link)}: L{layer} · {link.layer_title(layer)}"
            return text
        if n == 0:
            return ("Kloopy gesture guide: no trackball with gesture events "
                    "(firmware without the guide option?)")
        text = f"Kloopy gesture guide: {n} trackball{'s' if n != 1 else ''} with gesture events"
        links = getattr(self._ctl, "links", {})
        for other in (v for v in links.values() if v is not None and getattr(v, "ball_mode", 0)):
            what, ends = ball_mode_text(other)
            wheels = wheels_text(other)
            what = f"{what}, {wheels}" if wheels else what
            text += f"\n{link_label(links, other)}: {what}" + ("" if what.startswith("Ball ") else " on") + \
                (f" ({ends})" if ends else "")
        link = self._followed_link()
        if link is not None:
            layer = link.active_layer
            text += f"\n{link_label(self._ctl.links, link)}: L{layer} · {link.layer_title(layer)}"
        return text

    def _nothing_found(self) -> None:
        if (self._ctl.settings.enabled and not self._paused() and self.icon.isVisible()
                and getattr(self._ctl, "live_count", 1) == 0):
            self.icon.showMessage(
                "Kloopy gesture guide",
                "No trackball with gesture events found. The guide needs Kloopy firmware with "
                "“On-screen gesture guide support” (on by default since 0.3.0).",
                QSystemTrayIcon.MessageIcon.Information, 8000)

    def _toggle_paused(self, on: bool) -> None:
        """Pause for now: nothing shows and nothing switches until resumed or the guide starts
        again. Nothing is saved, so the guide doesn't quit and Kloopy's settings stay."""
        self._ctl.set_suspended(on)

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
