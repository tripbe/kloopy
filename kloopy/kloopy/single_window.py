"""One window per user for a program that may be started again and again (the gesture guide's
settings, opened by its tray icon): a second start brings the open window to the front instead."""

from __future__ import annotations

import os
import re
import time
from typing import Optional

from PyQt6.QtCore import QObject, Qt, pyqtSignal, qEnvironmentVariable
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import QWidget

from .platform_support import IS_WINDOWS, socket_name, windows_allow_foreground, windows_hold, windows_release

# Wayland lets a program raise its window only with a token from the click that asked for it.
# The desktop gives it to the tray icon's program, whose child inherits it.
TOKEN = "XDG_ACTIVATION_TOKEN"
MAX_TOKEN = 512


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


class SingleWindow(QObject):
    """Holds the name while the window is open."""

    showRequested = pyqtSignal(str)  # activation token, or ""

    def __init__(self, server: QLocalServer, name: str = "") -> None:
        super().__init__()
        self._server, self._name = server, name
        server.newConnection.connect(self._asked)

    def _asked(self) -> None:
        while (sock := self._server.nextPendingConnection()) is not None:
            sock.setReadBufferSize(MAX_TOKEN + 1)
            if not sock.bytesAvailable():
                sock.waitForReadyRead(200)
            token = clean_token(bytes(sock.read(MAX_TOKEN + 1)))
            sock.disconnectFromServer()
            sock.deleteLater()
            self.showRequested.emit(token)

    def close(self) -> None:
        self._server.close()
        windows_release(self._name)


def _tell(name: str) -> bool:
    """Ask the open window to show itself; False when there is none."""
    sock = QLocalSocket()
    sock.connectToServer(name)
    if not sock.waitForConnected(500):
        return False
    windows_allow_foreground()
    sock.write((qEnvironmentVariable(TOKEN) or "-").encode("ascii", "ignore"))
    sock.waitForBytesWritten(500)
    sock.waitForDisconnected(1000)
    return True


def claim(name: str) -> Optional[SingleWindow]:
    """The holder of `name`; None if a window is already open, which has then been told to show."""
    server, name = local_server(), socket_name(name)
    # Windows lets several programs listen under one name, so there a mutex decides
    end = time.monotonic() + 3
    while not windows_hold(name):
        if _tell(name):
            return None
        if time.monotonic() > end:  # it has the name but doesn't answer
            break
        time.sleep(0.1)  # just starting, or just ending
    for _attempt in range(2):
        # listen first, ask later: of two starts at the same time only one can get the name
        if server.listen(name):
            return SingleWindow(server, name)
        if _tell(name):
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
