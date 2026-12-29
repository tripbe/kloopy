"""How fast a trackball's firmware answers, at rest and while the ball rolls: to compare firmwares.

The processor of the trackball does one thing after the other. The more a firmware has to do for each movement, the
longer a question waits for its answer. The question is VIA's oldest one (the protocol version), which every firmware
with VIA answers in the same way, also Ploopy's own. USB asks for data once per millisecond, so an answer takes at least
about 1 ms and small differences can't be seen. Only reads.

Results stay on this computer (speed-tests.json in the settings folder), without a serial number."""

from __future__ import annotations

import json
import os
import random
import threading
import time
from bisect import bisect_right
from datetime import date
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from . import trackball_info as ti
from .hid_device import CMD_GET_PROTOCOL_VERSION, HidDeviceError
from .platform_support import make_private
from .profiles import default_config_dir
from .training_stats import set_aside

FILE_NAME = "speed-tests.json"
SCHEMA = "kloopy-speed-tests-v1"
KEPT = 100
LEAST = 200  # answers in each part, else it says nothing
ROLLING_S = 0.06  # so long after the pointer last moved, the ball still counts as rolling
CLEAR_MS = 0.5  # smaller differences can come from USB and this computer
SLOW_MS = 8.0  # one picture on a 120 Hz screen

Sample = Tuple[float, float]  # when it was asked (time.monotonic), how long the answer took in ms


class Asker:
    """Asks one question after the other in the background, on a connection of its own."""

    def __init__(self, open_device: Callable[[], object], path: Optional[str]) -> None:
        self.samples: List[Sample] = []
        self.reading: Optional[ti.Reading] = None
        self.failed: Optional[str] = None
        self._open, self._path = open_device, path
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._work, daemon=True)
        self._thread.start()

    def _work(self) -> None:
        dev = None
        try:
            dev = self._open()
            dev.connect()
            if self._path is not None and dev.device_path != self._path:
                raise HidDeviceError("it is no longer where it was")
            self.reading = ti.read(dev, macros=lambda _dev: None, stopped=self._stop.is_set)
            while not self._stop.is_set():
                asked = time.monotonic()
                start = time.perf_counter()
                dev.xfer(CMD_GET_PROTOCOL_VERSION)
                self.samples.append((asked, (time.perf_counter() - start) * 1000))
                time.sleep(random.uniform(0.002, 0.004))  # not in step with USB
        except ti.Stopped:
            pass
        except Exception as exc:
            self.failed = type(exc).__name__
        finally:
            if dev is not None:
                try:
                    dev.close()
                except Exception:
                    pass

    @property
    def running(self) -> bool:
        return self._thread.is_alive()

    def stop(self) -> None:
        self._stop.set()


def numbers(times: Sequence[float]) -> Optional[List[float]]:
    """[median, the slowest 1 % start here, slowest], or None if there are too few."""
    if len(times) < LEAST:
        return None
    t = sorted(times)
    return [round(x, 2) for x in (t[len(t) // 2], t[int(len(t) * 0.99)], t[-1])]


def rolling(samples: Sequence[Sample], moved: Sequence[float]) -> List[float]:
    """The answers while the ball rolled. moved: when the pointer moved, in order."""
    out = []
    for asked, ms in samples:
        i = bisect_right(moved, asked)
        if i and asked - moved[i - 1] < ROLLING_S:
            out.append(ms)
    return out


def firmware_name(model_id: str, r: Optional[ti.Reading]) -> str:
    if r is None or r.telemetry is None:
        return "Other firmware, such as Ploopy's own"
    build = ti.build_name(model_id, r.telemetry.recipe_id)
    when = " ".join(x for x in (r.telemetry.build_date, r.telemetry.build_time) if x)
    return f"{build}, built {when}" if when else build


def verdict(result: dict) -> str:
    rest, roll = result["rest"], result["roll"]
    if roll[1] >= SLOW_MS:
        return "The firmware has a lot to do while the ball rolls: 1 in 100 answers is late enough to notice."
    if roll[0] - rest[0] < CLEAR_MS:
        return "Rolling the ball costs this firmware nothing that can be measured."
    return (f"While the ball rolls, answers take {roll[0] - rest[0]:.1f} ms longer. That is far too little to notice: "
            "the trackball keeps up.")


def compare(now: dict, before: dict) -> str:
    diff = now["roll"][0] - before["roll"][0]
    if abs(diff) < CLEAR_MS:
        return f"No clear difference to “{before['firmware']}”."
    return f"{abs(diff):.1f} ms {'slower' if diff > 0 else 'faster'} than “{before['firmware']}” while the ball rolls."


def _path(base: Optional[Path]) -> Path:
    return (base or default_config_dir()) / FILE_NAME


def _good(r: Any) -> bool:
    def three(x: Any) -> bool:
        return (isinstance(x, list) and len(x) == 3
                and all(isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0 for v in x))
    return (isinstance(r, dict) and three(r.get("rest")) and three(r.get("roll"))
            and all(isinstance(r.get(k), str) for k in ("day", "model", "firmware")))


def load(base: Optional[Path] = None) -> List[Dict[str, Any]]:
    """Oldest first."""
    try:
        raw = json.loads(_path(base).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    runs = raw.get("tests") if isinstance(raw, dict) and raw.get("schema") == SCHEMA else None
    return [r for r in runs if _good(r)] if isinstance(runs, list) else []


def add(result: dict, base: Optional[Path] = None) -> None:
    """OSError if it can't be written."""
    path = _path(base)
    tests = (load(base) + [{"day": date.today().isoformat(), **result}])[-KEPT:]
    set_aside(path, SCHEMA)
    make_private(path.parent)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"schema": SCHEMA, "tests": tests}, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def clear(base: Optional[Path] = None) -> None:
    _path(base).unlink(missing_ok=True)
