"""Terminal protection: what the trackball sends instead of shortcuts that do harm in a terminal.

Ctrl+C stops the running program there, so the trackball sends the terminal's own copy instead; Ctrl+X, Ctrl+Z and
a few others are held back. The guide knows which program is in front and gives the trackball the list for a short
while at a time (firmware pk_terminal.h); nothing is stored, and only what the trackball sends is changed, never the
keyboard. The keys are named as on a US keyboard here; keyboard_layouts turns them into the trackball's.
"""

from __future__ import annotations

from typing import Iterable, List, Sequence, Tuple

from . import platform_support
from .keycodes import QK_LCTL, QK_LGUI, QK_LSFT

_C, _V = 0x06, 0x19
# Ctrl+X, Z (stops the program), D (closes the shell), S (freezes the output), W (deletes a word)
BLOCKED: Tuple[int, ...] = tuple(QK_LCTL | key for key in (0x1B, 0x1D, 0x07, 0x16, 0x1A))
_NAMES = ("Ctrl+X", "Ctrl+Z", "Ctrl+D", "Ctrl+S", "Ctrl+W")

# app ids as the watcher reports them, lower case (hud_apps): Linux desktop files and window classes, Windows
# program files, macOS bundle ids. Editors with a terminal inside can't be told from the outside.
KNOWN = frozenset((
    "org.kde.konsole", "konsole", "org.kde.yakuake", "yakuake", "org.gnome.terminal", "gnome-terminal-server",
    "org.gnome.console", "org.gnome.ptyxis", "kitty", "alacritty", "foot", "footclient", "org.wezfurlong.wezterm",
    "com.mitchellh.ghostty", "com.gexperts.tilix", "tilix", "xfce4-terminal", "terminator", "xterm",
    "windowsterminal", "openconsole", "conhost", "cmd", "powershell", "pwsh", "wezterm-gui", "mintty",
    "bash", "wsl",  # Windows' old console goes by the program started in it
    "com.apple.terminal", "com.googlecode.iterm2", "net.kovidgoyal.kitty", "org.alacritty",
    "com.github.wez.wezterm", "dev.warp.warp-stable"))


def is_terminal(ids: Iterable[str], more: Sequence[str] = ()) -> bool:
    return any(i.lower() in KNOWN or i.lower() in more for i in ids)


def swaps() -> List[Tuple[int, int]]:
    """Copy and paste as the terminals here have them: Ctrl+Shift+C, on a Mac Cmd+C."""
    mods = QK_LGUI if platform_support.IS_MACOS else QK_LCTL | QK_LSFT
    return [(QK_LCTL | key, mods | key) for key in (_C, _V)]


def name_of(place: int) -> str:
    """The shortcut held back, by its place in BLOCKED."""
    return _NAMES[place] if 0 <= place < len(_NAMES) else "This shortcut"
