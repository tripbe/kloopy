"""Whether the background process (`kloopy --hud`) is needed, and starting it. Two things need it, chosen apart from
each other: the gesture guide on the screen (hud.json, `enabled`) and the layers for programs (app_layers.json).

The guide is only shown to people who said yes. Until the question in the main window (guide_offer.py) is answered
there is no hud.json. If the process has to run before that, for the programs, prepare() writes one with the guide
off, and QUESTION_KEY in the UI state keeps the question open. No Qt in here; nothing here stops the process, it
quits by itself.
"""

from __future__ import annotations

from typing import Callable, Optional

from . import hud_apps, hud_settings, platform_support

QUESTION_KEY = "guide_question_open"


def can_switch_here() -> bool:
    """The program in front is only known from KWin (hud_apps.KWinActiveApp)."""
    return platform_support.wayland_session() and platform_support.desktop() == "kde"


def switching_wanted() -> bool:
    """There are rules for programs, and they work on this computer (the settings folder may come from another)."""
    return can_switch_here() and hud_apps.switching_wanted()


def hud_wanted() -> bool:
    """Something needs the background process."""
    return hud_settings.load_settings().enabled or switching_wanted()


def login_useful() -> bool:
    """Starting at login makes sense. Unlike hud_wanted(), not while nobody has said yes to the guide."""
    return guide_chosen() or switching_wanted()


def guide_chosen() -> bool:
    """The guide is on because somebody said so, not by the default without a file."""
    return hud_settings.settings_path().exists() and hud_settings.load_settings().enabled


def question_open(ui_state: dict) -> bool:
    if not hud_settings.settings_path().exists():
        return True
    return ui_state.get(QUESTION_KEY) is True and not hud_settings.load_settings().enabled


def choose_guide(on: bool) -> None:
    """The guide on the screen, on or off; the caller settles() afterwards."""
    settings = hud_settings.load_settings()
    settings.enabled = on
    hud_settings.save_settings(settings)


def prepare() -> bool:
    """Before the process starts for the programs only: without a hud.json it would show the guide, which nobody has
    agreed to yet. True: the question stays open, so the caller stores QUESTION_KEY."""
    if hud_settings.settings_path().exists():
        return False
    choose_guide(False)
    return True


def remove_login_entry() -> None:
    if platform_support.autostart_enabled():
        platform_support.set_autostart(False)


def _running() -> bool:
    from .hud_settings_dialog import guide_running  # late: that one needs Qt

    return guide_running()


def _start() -> None:
    platform_support.start_detached(platform_support.hud_command())


def settle(running: Optional[Callable[[], bool]] = None, start: Optional[Callable[[], None]] = None) -> bool:
    """After a change: start the process if something needs it now, or take it out of the login programs if nothing
    does. True if it was started. OSError and ValueError are the caller's."""
    if not hud_wanted():
        remove_login_entry()
        return False
    if not platform_support.has_screen() or (running or _running)():
        return False
    (start or _start)()
    return True
