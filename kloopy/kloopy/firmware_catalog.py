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

    def uf2_name(self, stock: bool = False) -> str:
        keymap = self.stock_keymap if stock else "kde_custom"
        return f"{self.keyboard.replace('/', '_')}_{keymap}.uf2"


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
