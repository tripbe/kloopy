"""What is new in the firmware since the one on the trackball, from CHANGELOG.md: the entries marked "(firmware)"."""

from __future__ import annotations

import re
from functools import lru_cache
from typing import List, Tuple

from . import resources
from .devices import DeviceModel

_VERSION = re.compile(r"^## (\S+) \((\d{4}-\d{2}-\d{2})\)\s*$")
_MARK = re.compile(r"\(([^()]*\bfirmware\b[^()]*)\)", re.IGNORECASE)
_NOT_NEEDED = re.compile(r"\bno (new )?firmware\b", re.IGNORECASE)


def parse(text: str) -> List[Tuple[str, str, str, str]]:
    """(version, date, what, the words in the brackets) of each firmware entry, in the order of the file."""
    out, version, day = [], "", ""
    for block in re.split(r"\n(?=## |### |- |\n)", text):
        block = block.strip("\n")
        if block.startswith("## "):
            m = _VERSION.match(block.split("\n")[0])
            version, day = m.groups() if m else ("", "")
        elif version and block.startswith("- "):
            words = " ".join(block[2:].split())
            title = re.match(r"\*\*(.+?)\*\*", words)
            mark = _MARK.search(words[:(title.end() if title else 0) + 60])
            if title and mark and not _NOT_NEEDED.search(mark[1]):
                name = re.sub(r"\s*\([^()]*\bfirmware\b[^()]*\)", "", title[1], flags=re.IGNORECASE)
                out.append((version, day, name.strip().rstrip(".,:"), mark[1]))
    return out


@lru_cache(maxsize=1)
def _entries() -> List[Tuple[str, str, str, str]]:
    try:
        return parse((resources.REPO_DIR / "CHANGELOG.md").read_text(encoding="utf-8"))
    except OSError:
        return []


def between(model: DeviceModel, had: str, gets: str, entries=None) -> List[str]:
    """News of the versions released after the day `had` was built, up to the day `gets` was built or the first release
    after it, which came with that build. Dates as "2026-12-29…"; [] if one is missing."""
    had, gets = had[:10], gets[:10]
    if len(had) < 10 or len(gets) < 10 or gets <= had:
        return []
    found = _entries() if entries is None else entries
    last = min((day for _v, day, _t, _m in found if day >= gets), default=gets)
    return [title for _v, day, title, mark in found
            if had < day <= last and (model.model_id == "aplus" or "A+" not in mark)]
