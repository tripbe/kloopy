"""One window per user for a program that may be started again and again (the gesture guide's
settings, opened by its tray icon): a second start brings the open window to the front instead."""

from __future__ import annotations

import os
import re
import time
from typing import Optional, Tuple

from PyQt6.QtCore import QObject, Qt, QTimer, pyqtSignal, qEnvironmentVariable
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import QWidget

from .platform_support import IS_WINDOWS, socket_name, windows_allow_foreground, windows_hold, windows_release

# Wayland lets a program raise its window only with a token from the click that asked for it.
# The desktop gives it to the tray icon's program, whose child inherits it.
TOKEN = "XDG_ACTIVATION_TOKEN"
MAX_TOKEN = 512
# After the token, on a line of its own: a file name in the profiles folder
PROFILE = b"profile "
MAX_MESSAGE = MAX_TOKEN + 1 + len(PROFILE) + 1024 + 1


def local_server(parent: Optional[QObject] = None) -> QLocalServer:
    """A server only this user can reach. On Linux and macOS its private folder does that
    (platform_support.socket_name). UserAccessOption must not be set there: Qt then replaces the
    socket of a running server instead of refusing, and two windows would open."""
    server = QLocalServer(parent)
    if IS_WINDOWS:
        server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    return server


def clean_token(raw: bytes) -> str:
    """The activation token in a message; "" for none or anything that can't be one."""
    ok = len(raw) <= MAX_TOKEN and re.fullmatch(rb"[!-~]+", raw) and raw != b"-"
    return raw.decode("ascii") if ok else ""


def clean_message(raw: bytes) -> Tuple[str, str]:
    """(activation token, profile to switch to), each "" for none or anything that can't be one."""
    first, newline, rest = raw.partition(b"\n")
    name = ""
    if newline and len(raw) <= MAX_MESSAGE and rest.startswith(PROFILE) and rest.endswith(b"\n"):
        try:
            name = rest[len(PROFILE):-1].decode("utf-8")
        except UnicodeDecodeError:
            pass
    return clean_token(first), name if name.isprintable() and not set(name) & set("/\\") else ""


class SingleWindow(QObject):
    """Holds the name while the window is open."""

    showRequested = pyqtSignal(str)  # activation token, or ""
    profileRequested = pyqtSignal(str)  # after showRequested

    def __init__(self, server: QLocalServer, name: str = "") -> None:
        super().__init__()
        self._server, self._name = server, name
        server.newConnection.connect(self._asked)

    def _asked(self) -> None:
        while (sock := self._server.nextPendingConnection()) is not None:
            sock.setReadBufferSize(MAX_MESSAGE + 1)
            if not sock.bytesAvailable():
                sock.waitForReadyRead(200)
            raw = bytes(sock.read(MAX_MESSAGE + 1))
            while b"\n" in raw and not raw.endswith(b"\n") and len(raw) <= MAX_MESSAGE and sock.waitForReadyRead(200):
                raw += bytes(sock.read(MAX_MESSAGE + 1 - len(raw)))
            token, profile = clean_message(raw)
            sock.disconnectFromServer()
            sock.deleteLater()
            self.showRequested.emit(token)
            if profile:
                # a question may stay open for long: don't keep the next request waiting
                QTimer.singleShot(0, lambda p=profile: self.profileRequested.emit(p))

    def close(self) -> None:
        self._server.close()
        windows_release(self._name)


def _tell(name: str, profile: str = "") -> bool:
    """Ask the open window to show itself, and to switch to a profile; False when there is none."""
    sock = QLocalSocket()
    sock.connectToServer(name)
    if not sock.waitForConnected(500):
        return False
    windows_allow_foreground()
    more = b"\n" + PROFILE + profile.encode("utf-8", "replace") + b"\n" if profile else b""
    sock.write((qEnvironmentVariable(TOKEN) or "-").encode("ascii", "ignore") + more)
    sock.waitForBytesWritten(500)
    sock.waitForDisconnected(1000)
    return True


def claim(name: str, profile: str = "") -> Optional[SingleWindow]:
    """The holder of `name`; None if a window is already open, which has then been told to show (and to switch
    to `profile`)."""
    server, name = local_server(), socket_name(name)
    # Windows lets several programs listen under one name, so there a mutex decides
    end = time.monotonic() + 3
    while not windows_hold(name):
        if _tell(name, profile):
            return None
        if time.monotonic() > end:  # it has the name but doesn't answer
            break
        time.sleep(0.1)  # just starting, or just ending
    for _attempt in range(2):
        # listen first, ask later: of two starts at the same time only one can get the name
        if server.listen(name):
            return SingleWindow(server, name)
        if _tell(name, profile):
            return None
        QLocalServer.removeServer(name)  # left behind by a crash
    return SingleWindow(server, name)  # no name to be had: better a second window than none


def bring_to_front(window: QWidget, token: str = "") -> None:
    if token:
        os.environ[TOKEN] = token  # Qt uses it for the next activation
    window.setWindowState(window.windowState() & ~Qt.WindowState.WindowMinimized)
    window.show()
    window.raise_()
    window.activateWindow()
