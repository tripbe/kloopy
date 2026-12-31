"""Imported by every test file before kloopy: no test can reach this computer's settings or a connected trackball,
also when it forgets to say so. test_safe_env.py checks that no file leaves it out.

A test that needs the real functions finds them here as real_...; it then brings its own devices."""

import atexit
import os
import shutil
import site
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_MARK = "KLOOPY_TEST_HOME"


def _own_home() -> str:
    """An empty home folder for this run, also for the programs the tests start."""
    inherited = os.environ.get(_MARK)
    if inherited and os.path.isdir(inherited):
        return inherited  # started by a test
    # macOS: sockets are below the home folder, their paths can't be longer than 103 characters, and its own
    # temporary folder uses up 49 of them
    home = tempfile.mkdtemp(prefix="kloopy-tests-", dir="/tmp" if sys.platform == "darwin" else None)
    atexit.register(shutil.rmtree, home, ignore_errors=True)
    os.environ.setdefault("PYTHONUSERBASE", site.getuserbase())  # where pip --user put PyQt
    for name in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME"):
        os.environ[name] = home
    os.environ[_MARK] = home
    return home


HOME = _own_home()

from kloopy import hid_device  # noqa: E402

real_list_hidraw, real_list_hidapi = hid_device._list_hidraw, hid_device._list_hidapi
real_open_transport = hid_device._open_transport


def _no_device(path):
    raise hid_device.HidDeviceError(f"a test tried to open a real device: {path}")


hid_device._list_hidraw = hid_device._list_hidapi = lambda: []
hid_device._open_transport = _no_device
