"""All tests, in several processes at once: `python tests/run_all.py [number of processes]`, in the kloopy folder.

Each process gets a share of the test files and runs them one after another, as `unittest discover` does with
all of them. So a test that disturbs a later one still shows. The output comes when a process is done: in
full if it failed, else only its result. Ends with 1 if any test failed or a process crashed or hung."""

import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

TESTS = Path(__file__).resolve().parent
LIMIT_S = 40 * 60  # for one process


def shares(files, n):
    """The files in n groups of about the same size, the largest first. Size stands in for the time."""
    groups = [[0, []] for _ in range(n)]
    for f in sorted(files, key=lambda f: (-f.stat().st_size, f.name)):
        least = min(groups, key=lambda g: g[0])
        least[0] += f.stat().st_size
        least[1].append(f.stem)
    return [sorted(names) for _size, names in groups if names]


def main(argv) -> int:
    n = int(argv[0]) if argv else max(1, min(4, os.cpu_count() or 1))
    files = sorted(TESTS.glob("test_*.py"))
    path = [str(TESTS.parent), str(TESTS), os.environ.get("PYTHONPATH", "")]
    env = {"QT_QPA_PLATFORM": "offscreen", **os.environ, "PYTHONPATH": os.pathsep.join(p for p in path if p),
           "PYTHONIOENCODING": "utf-8"}
    start, running, failed, count = time.monotonic(), [], 0, 0
    for i, names in enumerate(shares(files, n), 1):
        out = tempfile.TemporaryFile()
        p = subprocess.Popen([sys.executable, "-X", "faulthandler", "-m", "unittest", "-v", *names], cwd=TESTS.parent,
                             env=env, stdout=out, stderr=subprocess.STDOUT)
        running.append((i, names, p, out))
    print(f"{len(files)} test files in {len(running)} processes", flush=True)
    while running:
        time.sleep(0.2)
        late = time.monotonic() - start > LIMIT_S
        for item in list(running):
            i, names, p, out = item
            if p.poll() is None and not late:
                continue
            if p.poll() is None:
                p.kill()
                p.wait()
            running.remove(item)
            out.seek(0)
            text = out.read().decode("utf-8", "replace")
            ran = re.findall(r"^Ran (\d+) tests? in .*$", text, re.M)
            good = p.returncode == 0 and bool(ran)
            count += int(ran[-1]) if ran else 0
            failed += not good
            if not good:
                print(text, flush=True)
            result = text.rstrip().rsplit("\n", 1)[-1] if ran else "no result"
            print(f"process {i}: {'ok' if good else 'FAILED'}, {len(names)} files, {ran[-1] if ran else '?'} tests, "
                  f"{result}, {time.monotonic() - start:.0f} s{' (stopped: too long)' if late else ''}", flush=True)
    print(f"{count} tests, {'all good' if not failed else f'{failed} of the processes FAILED'}", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except AttributeError:
        pass
    raise SystemExit(main(sys.argv[1:]))
