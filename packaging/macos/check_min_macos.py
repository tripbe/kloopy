"""Fail if any Mach-O file in an app bundle needs a newer macOS than the given version.

    python check_min_macos.py Kloopy.app 11.0

Reads the LC_BUILD_VERSION / LC_VERSION_MIN_MACOSX load commands with `otool -l`.
"""

import subprocess
import sys
from pathlib import Path

MACHO_MAGICS = {b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca"}


def ver(text: str) -> tuple:
    return tuple(int(p) for p in text.split("."))


def min_versions(path: Path) -> list:
    out = subprocess.run(["otool", "-l", str(path)], capture_output=True, text=True).stdout
    found, want = [], None
    for line in out.splitlines():
        line = line.strip()
        if line.startswith("cmd "):
            want = line.split()[1] in ("LC_BUILD_VERSION", "LC_VERSION_MIN_MACOSX")
        elif want and (line.startswith("minos ") or line.startswith("version ")):
            found.append(line.split()[1])
            want = False
    return found


def main(app: str, limit: str) -> int:
    worst, bad, count = "0.0", [], 0
    for path in Path(app).rglob("*"):
        if not path.is_file() or path.is_symlink():
            continue
        with open(path, "rb") as f:
            if f.read(4) not in MACHO_MAGICS:
                continue
        count += 1
        for v in min_versions(path):
            if ver(v) > ver(worst):
                worst = v
            if ver(v) > ver(limit):
                bad.append(f"{path.relative_to(app)} needs macOS {v}")
    print(f"{count} binaries checked; the newest minimum is macOS {worst} (limit {limit}).")
    for line in bad:
        print("  " + line)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "11.0"))
