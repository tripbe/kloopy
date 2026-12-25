"""Product catalogue for the firmware manager (firmware/targets.json).

One entry per product Kloopy can build firmware for: QMK keyboard and revision, the
keymap folder under firmware/, chip, bootloader, where the QMK source comes from and
whether the target has been tested on real hardware. build-firmware.sh and the CI
workflows read the same file, so adding a product starts there.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Dict, Optional

from . import resources

REPO_DIR = resources.REPO_DIR
TARGETS_FILE = resources.FIRMWARE_DIR / "targets.json"


@dataclass(frozen=True)
class FirmwareTarget:
    target_id: str  # same as DeviceModel.model_id
    name: str
    keyboard: str  # QMK keyboard incl. revision, e.g. ploopyco/aplus/rev2_001
    kb_dir: str
    keymap_src: str  # folder under firmware/
    mcu: str
    bootloader: str
    qmk_source: str
    stock_keymap: str = "default"
    status: str = "experimental"  # tested | experimental

    @property
    def experimental(self) -> bool:
        return self.status != "tested"

    def uf2_name(self, stock: bool = False, word: str = "own") -> str:
        """File name of a build: the user's own, or with word a ready-made variant's. The
        scripts take the same names from build-firmware.sh --print-name."""
        return f"stock-{self.target_id}.uf2" if stock else f"{FILE_PREFIX}-{self.target_id}-{word}.uf2"


def _file_prefix(path: Path = TARGETS_FILE) -> str:
    """The app's name in firmware file names (one place: file_prefix in targets.json)."""
    try:
        return str(json.loads(path.read_text())["file_prefix"])
    except (OSError, ValueError, KeyError):
        return "kloopy"


FILE_PREFIX = _file_prefix()


def _load(path: Path = TARGETS_FILE) -> Dict[str, FirmwareTarget]:
    try:
        raw = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    out: Dict[str, FirmwareTarget] = {}
    for tid, t in raw.get("targets", {}).items():
        out[tid] = FirmwareTarget(
            target_id=tid,
            name=t["name"],
            keyboard=t["keyboard"],
            kb_dir=t["kb_dir"],
            keymap_src=t["keymap_src"],
            mcu=t.get("mcu", "RP2040"),
            bootloader=t.get("bootloader", "rp2040-uf2"),
            qmk_source=t.get("qmk_source", ""),
            stock_keymap=t.get("stock_keymap", "default"),
            status=t.get("status", "experimental"),
        )
    return out


TARGETS: Dict[str, FirmwareTarget] = _load()


def target_for(model_id: str) -> Optional[FirmwareTarget]:
    return TARGETS.get(model_id)
