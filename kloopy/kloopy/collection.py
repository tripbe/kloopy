"""The Kloopy collection: what is in the repo's presets/ folder, by title instead of file name.

`data/collection.json` is generated from the files (it ships with the app, so the list works
without a network) and says for each one: title, group, system, trackball and whether it needs
the "gestures per layer" firmware. The import window shows one row per title and picks the file
that fits. After changing presets/:

    python -m kloopy.collection build      (from the kloopy/ folder; `check` compares only)
"""

from __future__ import annotations

import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from . import github_files as gh
from . import macro_presets as mp
from .devices import MODELS_BY_ID, DeviceModel
from .resources import FROZEN, REPO_DIR

SCHEMA = "kloopy-collection-v1"
INDEX = Path(__file__).resolve().parent / "data" / "collection.json"
INDEX_IN_REPO = "kloopy/kloopy/data/collection.json"
APPS, LAYERS, PROFILES, PRESETS = "Apps", "Layers", "Whole profiles", "Macros & tap/hold"
GROUPS = (APPS, LAYERS, PROFILES, PRESETS)
LINUX, WINDOWS, MACOS = SYSTEMS = ("KDE / Linux", "Windows", "macOS")
SYSTEM_LABELS = {LINUX: "Linux", WINDOWS: "Windows", MACOS: "macOS"}
_SYSTEM_WORDS = {"kde": LINUX, "linux": LINUX, "gnome": LINUX, "windows": WINDOWS, "macos": MACOS}
_PATH_RE = re.compile(r"^(?:[A-Za-z0-9_-]+/)?[A-Za-z0-9_-][A-Za-z0-9_.-]*\.json$")
# files from before the collection, whose own name says little
_TITLES = {
    "layers/kde-layer-aplus.json": "Example with a KDE Plasma layer",
    "layers/windows-layer-aplus.json": "Example with a Windows 11 layer",
    "layers/gesture-layers-nano2.json": "Layer picker by gesture",
    "layers/gesture-layers-windows-aplus.json": "Layer picker by gesture",
}


@dataclass(frozen=True)
class Item:
    """One file of the collection."""

    path: str  # below presets/
    title: str
    group: str
    systems: Tuple[str, ...] = ()  # empty: any
    device: str = ""  # model id; empty: any
    gestures: bool = False  # has a gesture per layer: needs that firmware
    size: int = 0

    @property
    def name(self) -> str:
        return self.path.rsplit("/", 1)[-1]


@dataclass(frozen=True)
class Choice:
    """One row of the list: the file that fits best, and what to say about it."""

    item: Item
    label: str
    needs_gestures: bool = False  # only a version for the other firmware exists


def describe(path: Path, root: Path) -> Item:
    rel = path.relative_to(root).as_posix()
    data = json.loads(path.read_text(encoding="utf-8"))
    # as on GitHub, also in a Windows checkout with CRLF line endings
    size = len(path.read_bytes().replace(b"\r\n", b"\n"))
    if data.get("schema") == mp.PRESETS_SCHEMA:
        _tests, macros, taphold, _demo = mp.load_presets(path)
        systems = tuple(s for s in SYSTEMS if macros.get(s) or taphold.get(s))
        return Item(rel, data["title"], PRESETS, () if len(systems) == len(SYSTEMS) else systems, size=size)
    device = data["device"]
    title = _TITLES.get(rel) or re.sub(r"\s*\([^()]*\)$", "", data["name"].removeprefix("Demo: "))
    words = path.stem.replace("_", "-").split("-")
    systems = tuple(dict.fromkeys(_SYSTEM_WORDS[w] for w in words if w in _SYSTEM_WORDS))
    group = (APPS if rel.startswith("apps/") else LAYERS if data.get("scope") == "layers" else PROFILES)
    return Item(rel, title, group, systems, device,
                len(data.get("columns", ())) > MODELS_BY_ID[device].cols, size)


def build(root: Path) -> str:
    items = [describe(p, root) for p in sorted(root.glob("*.json")) + sorted(root.glob("*/*.json"))]
    items.sort(key=lambda i: (GROUPS.index(i.group), i.title.lower(), i.path))
    lines = ",\n".join("  " + json.dumps(asdict(i), ensure_ascii=False) for i in items)
    return f'{{"schema": "{SCHEMA}", "files": [\n{lines}\n]}}\n'


def parse(text: str) -> List[Item]:
    """The items of an index; entries that make no sense (or point elsewhere) are left out."""
    data = json.loads(text)
    if not isinstance(data, dict) or data.get("schema") != SCHEMA or not isinstance(data.get("files"), list):
        raise ValueError("not a Kloopy collection")
    out = []
    for d in data["files"]:
        if not isinstance(d, dict):
            continue
        path, title, systems = d.get("path"), d.get("title"), d.get("systems")
        if not (isinstance(path, str) and _PATH_RE.match(path) and isinstance(title, str) and title.strip()):
            continue
        group = d.get("group") if d.get("group") in GROUPS else LAYERS
        size = d.get("size")
        out.append(Item(path, title.strip()[:80], group,
                        tuple(s for s in systems if s in SYSTEMS) if isinstance(systems, list) else (),
                        str(d.get("device") or ""), bool(d.get("gestures")), size if isinstance(size, int) else 0))
    return out


# ---- which file fits ------------------------------------------------------
def choices(items: Sequence[Item], model: Optional[DeviceModel], system: Optional[str],
            this_device: bool = True, search: str = "") -> Dict[str, List[Choice]]:
    """Group → rows. system None: all systems; this_device False: all trackballs."""
    model_id = model.model_id if model is not None else ""
    has_gestures = model is not None and model.gesture_cells_col >= 0
    rows: Dict[tuple, List[Item]] = {}
    for i in items:
        if system is not None and i.systems and system not in i.systems:
            continue
        if this_device and model_id and i.device and i.device != model_id:
            continue
        rows.setdefault((i.group, i.title, i.systems if system is None else (), i.device), []).append(i)
    out: Dict[str, List[Choice]] = {}
    for (group, title, systems, device), files in rows.items():
        # with that firmware the gesture version, else the one without
        best = min(files, key=lambda i: (i.gestures != has_gestures, i.path))
        # for another trackball nobody knows the firmware: no remark
        needs = best.gestures and not has_gestures and device == model_id
        label = title
        if system is None and best.systems:
            label += " · " + ", ".join(SYSTEM_LABELS[s] for s in best.systems)
        if not this_device and device in MODELS_BY_ID:
            label += " · " + MODELS_BY_ID[device].short_name
        if all(w in f"{label} {group} {best.path}".lower() for w in search.lower().split()):
            out.setdefault(group, []).append(Choice(best, label, needs))
    for found in out.values():
        found.sort(key=lambda c: c.label.lower())
    return {g: out[g] for g in GROUPS if g in out}


# ---- where it comes from --------------------------------------------------
def local_root() -> Optional[Path]:
    """presets/ of a source checkout; the installed app loads the files from GitHub."""
    root = REPO_DIR / "presets"
    return root if not FROZEN and root.is_dir() else None


def bundled() -> List[Item]:
    try:
        return parse(INDEX.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _raw(path: str, size: int = 0) -> gh.RemoteFile:
    s = gh.parse_source(gh.DEFAULT_SOURCE)
    return gh.RemoteFile(path.rsplit("/", 1)[-1], path, size,
                         f"https://raw.githubusercontent.com/{s.owner}/{s.repo}/{s.ref}/{path}")


def newest(opener=gh._default_open) -> List[Item]:
    """The list as it is on GitHub now (new apps appear without a Kloopy update)."""
    return parse(gh.download(_raw(INDEX_IN_REPO), opener).decode("utf-8"))


def load(item: Item, opener=gh._default_open) -> bytes:
    root = local_root()
    if root is not None and (root / item.path).is_file():
        return (root / item.path).read_bytes()
    return gh.download(_raw(f"{gh.parse_source(gh.DEFAULT_SOURCE).path}/{item.path}", item.size), opener)


def main(argv: Sequence[str]) -> int:
    root = REPO_DIR / "presets"
    text = build(root)
    if list(argv) == ["build"]:
        INDEX.write_text(text, encoding="utf-8")
        print(f"{INDEX}: {len(parse(text))} files")
        return 0
    if list(argv) == ["check"]:
        same = INDEX.is_file() and INDEX.read_text(encoding="utf-8") == text
        print("collection.json is up to date" if same else "collection.json is out of date: run `build`")
        return 0 if same else 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
