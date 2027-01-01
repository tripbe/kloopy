"""Windows: the gesture ring never takes focus and lets clicks through (real windows, not offscreen).

GestureRing's Qt flags (Tool, StaysOnTop, WindowTransparentForInput, WindowDoesNotAcceptFocus,
WA_ShowWithoutActivating) give the window WS_EX_TOPMOST | TRANSPARENT | TOOLWINDOW | LAYERED |
NOACTIVATE on Windows, so a gesture's shortcut reaches the app the user is in. Measured with
PyQt6 6.12 on two monitors (125 % and 100 %); this guards against a flag being dropped or a Qt
change. The other tests run offscreen, and a process has one Qt platform, so the ring is built
in a child process on the real "windows" platform.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

APP_DIR = Path(__file__).resolve().parents[1]

PROBE = r"""
import ctypes, json, sys
from ctypes import wintypes
sys.path.insert(0, sys.argv[1])
from PyQt6.QtCore import QPoint, QTimer
from PyQt6.QtWidgets import QApplication
app = QApplication([])
import safe_env  # noqa: E402,F401  before kloopy
from kloopy import hud
u = ctypes.WinDLL("user32", use_last_error=True)
u.GetWindowLongPtrW.restype = ctypes.c_ssize_t
u.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
u.WindowFromPoint.argtypes = [wintypes.POINT]
u.WindowFromPoint.restype = wintypes.HWND
u.GetForegroundWindow.restype = wintypes.HWND
u.GetAncestor.argtypes = [wintypes.HWND, ctypes.c_uint]
u.GetAncestor.restype = wintypes.HWND
out = {"screens": len(app.screens())}
fg = u.GetForegroundWindow()
ring = hud.GestureRing("window", 300)
screen = app.primaryScreen().geometry()
ring.show_at(screen.center())
def report():
    hwnd = int(ring.winId())
    rc = wintypes.RECT()
    u.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rc))
    hit = u.WindowFromPoint(wintypes.POINT((rc.left + rc.right) // 2, (rc.top + rc.bottom) // 2))
    out.update(
        visible=ring.isVisible(),
        exstyle=u.GetWindowLongPtrW(hwnd, -20),
        foreground_kept=u.GetForegroundWindow() == fg,
        ring_is_foreground=u.GetForegroundWindow() == hwnd,
        hit_is_ring=bool(hit) and u.GetAncestor(hit, 2) == hwnd,  # GA_ROOT
    )
    print("RESULT " + json.dumps(out))
    app.quit()
QTimer.singleShot(600, report)
app.exec()
"""

WS_EX_TOPMOST = 0x00000008
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000


@unittest.skipUnless(sys.platform == "win32", "Windows window styles")
class GestureRingWindowsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        env = {k: v for k, v in os.environ.items() if k != "QT_QPA_PLATFORM"}
        proc = subprocess.run(
            [sys.executable, "-c", PROBE, str(APP_DIR)],
            capture_output=True, text=True, timeout=60, env=env,
        )
        line = next((ln for ln in proc.stdout.splitlines() if ln.startswith("RESULT ")), None)
        if line is None:
            raise unittest.SkipTest(f"no desktop to show a window on: {proc.stderr.strip()[-300:]}")
        cls.r = json.loads(line[len("RESULT "):])
        if not cls.r["screens"]:
            raise unittest.SkipTest("no screen")

    def test_window_styles(self):
        ex = self.r["exstyle"]
        for bit, name in ((WS_EX_TOPMOST, "TOPMOST"), (WS_EX_TRANSPARENT, "TRANSPARENT"),
                          (WS_EX_TOOLWINDOW, "TOOLWINDOW"), (WS_EX_LAYERED, "LAYERED"),
                          (WS_EX_NOACTIVATE, "NOACTIVATE")):
            self.assertTrue(ex & bit, f"WS_EX_{name} missing (exstyle 0x{ex:X})")

    def test_never_takes_focus(self):
        self.assertTrue(self.r["visible"])
        self.assertFalse(self.r["ring_is_foreground"])
        self.assertTrue(self.r["foreground_kept"])

    def test_clicks_go_through(self):
        self.assertFalse(self.r["hit_is_ring"], "a click on the ring would hit the ring")


if __name__ == "__main__":
    unittest.main()
