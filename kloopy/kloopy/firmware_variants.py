"""Ready-made firmware variants (firmware/variants.json).

A variant is a named set of build options, offered for some products: "Standard" (the
defaults), "Gestures per layer (experimental)", and so on. Each one is a firmware recipe, so
the firmware it builds carries the recipe's fingerprint (VAL_INFO bytes 20-23), and Kloopy can
tell which variant a trackball runs. CI builds every variant for its products into
firmware/prebuilt/<variant id>/ with one SHA256SUMS above them:

    python -m kloopy.firmware_variants build --out DIR   # needs the QMK tools (CI's container)
    python -m kloopy.firmware_variants check DIR         # checksums and fingerprints

Next to the checksums, SOURCE says which source the set was built from (source_hash), so a set that is older
than the firmware's source is noticed: before a release both must be the same (tests/test_release_state.py).
"""

from __future__ import annotations

from dataclasses import dataclass, field
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
from typing import Dict, List, Optional

from . import firmware_builder as fb
from . import resources

VARIANTS_SCHEMA = "kloopy-variants-v1"
VARIANTS_FILE = resources.FIRMWARE_DIR / "variants.json"
SUMS = "SHA256SUMS"
SOURCE = "SOURCE"
_WORD = re.compile(r"[a-z0-9_-]+")  # ids and file words become folder and file names


@dataclass(frozen=True)
class Variant:
    id: str
    name: str
    description: str = ""
    products: tuple = ()
    options: Dict[str, fb.OptionValue] = field(default_factory=dict)
    default: bool = False
    experimental: bool = False
    changes_layout: bool = False
    file_word: str = ""  # in the file name, when it isn't the id

    def for_product(self, model_id: str) -> bool:
        return model_id in self.products

    def uf2_name(self, model_id: str) -> str:
        from .firmware_catalog import target_for

        return target_for(model_id).uf2_name(word=self.file_word or self.id)

    def recipe(self, model_id: str):
        """The recipe this variant builds for a product (its fingerprint is the firmware's)."""
        from .devices import MODELS_BY_ID
        from .firmware_manager import KIND_KLOOPY, Recipe

        model = MODELS_BY_ID[model_id]
        opts = dict(fb.default_options(model))
        opts.update(self.options)
        return Recipe(self.name, model_id, KIND_KLOOPY, opts).normalized(model)


def load_variants(path: Optional[Path] = None) -> List[Variant]:
    """The variants in variants.json; [] when the file is missing or not ours."""
    try:
        raw = json.loads(Path(path or VARIANTS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(raw, dict) or raw.get("schema") != VARIANTS_SCHEMA:
        return []
    out = []
    for v in raw.get("variants", []):
        if not isinstance(v, dict) or not isinstance(v.get("id"), str) or not _WORD.fullmatch(v["id"]):
            continue
        if v.get("file_word") and not _WORD.fullmatch(str(v["file_word"])):
            continue
        out.append(Variant(
            id=v["id"],
            name=str(v.get("name") or v["id"]),
            description=str(v.get("description", "")),
            products=tuple(p for p in v.get("products", []) if isinstance(p, str)),
            options=dict(v.get("options") or {}),
            default=bool(v.get("default")),
            experimental=bool(v.get("experimental")),
            changes_layout=bool(v.get("changes_layout")),
            file_word=str(v.get("file_word") or ""),
        ))
    return out


def variants_for(model_id: str, variants: Optional[List[Variant]] = None) -> List[Variant]:
    """The variants offered for a product, the default one first."""
    vs = [v for v in (variants if variants is not None else load_variants()) if v.for_product(model_id)]
    return sorted(vs, key=lambda v: not v.default)


def default_variant(model_id: str, variants: Optional[List[Variant]] = None) -> Optional[Variant]:
    vs = variants_for(model_id, variants)
    return vs[0] if vs else None


def variant_for_recipe_id(model_id: str, recipe_id: int,
                          variants: Optional[List[Variant]] = None) -> Optional[Variant]:
    """Which variant a trackball runs, from the fingerprint it reports (0: none recorded)."""
    if not recipe_id:
        return None
    for v in variants_for(model_id, variants):
        if v.recipe(model_id).recipe_id == recipe_id:
            return v
    return None


# ---------------------------------------------------------------------------
# UF2 contents
# ---------------------------------------------------------------------------

UF2_MAGIC0, UF2_MAGIC1 = 0x0A324655, 0x9E5D5157


def uf2_payload(data: bytes) -> bytes:
    """The flash image inside a UF2 file, blocks joined in address order."""
    blocks = []
    for off in range(0, len(data) - 511, 512):
        m0, m1, _flags, addr, size = struct.unpack_from("<IIIII", data, off)
        if m0 == UF2_MAGIC0 and m1 == UF2_MAGIC1 and size <= 476:
            blocks.append((addr, data[off + 32: off + 32 + size]))
    blocks.sort()
    return b"".join(b for _a, b in blocks)


RECIPE_MARKER = b"KLRI"  # firmware pk_recipe_marker: the marker, then the id (uint32 LE)


def uf2_recipe_id(data: bytes) -> Optional[int]:
    """The recipe fingerprint a firmware file was built with (0: built without a recipe),
    or None for firmware without the marker (stock, or Kloopy firmware before 2026-12-20)."""
    payload = uf2_payload(data)
    i = payload.find(RECIPE_MARKER)
    if i < 0 or i % 4 or len(payload) < i + 8:
        return None
    return struct.unpack_from("<I", payload, i + 4)[0]


# ---------------------------------------------------------------------------
# Building and checking the set (CI)
# ---------------------------------------------------------------------------


BUILD_MARKER = b"KLBD"  # firmware pk_build_marker: the marker, then "2026-12-26-23:43:10"


def uf2_built(data: bytes) -> str:
    """When a firmware file was built ("2026-12-26 23:43"); "" if it doesn't say (stock, or Kloopy
    firmware before 0.6)."""
    m = re.search(BUILD_MARKER + rb"(\d{4}-\d\d-\d\d)-(\d\d:\d\d):\d\d", uf2_payload(data))
    return f"{m.group(1).decode()} {m.group(2).decode()}" if m else ""


def write_sums(folder: Path) -> Path:
    """SHA256SUMS over every <variant>/<file>.uf2 below folder, with relative paths."""
    lines = []
    for p in sorted(folder.glob("*/*.uf2")):
        rel = p.relative_to(folder).as_posix()
        lines.append(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {rel}")
    sums = folder / SUMS
    sums.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return sums


def source_hash(repo: Optional[Path] = None) -> str:
    """One hash over everything the ready-made firmware is made of: the shared code, the keymaps of its products,
    the build script and the pinned QMK. Not its build options: check() compares those by fingerprint."""
    repo = repo or fb.REPO_DIR
    products = {pid for v in load_variants(repo / "firmware" / "variants.json") for pid in v.products}
    folders = [repo / "firmware" / "common", *(repo / "firmware" / f"{pid}_kde" for pid in sorted(products))]
    files = [p for folder in folders for p in folder.rglob("*") if p.suffix in (".c", ".h", ".mk", ".json")
             and p.is_file() and not p.name.startswith("build_opts.")]
    files += [repo / ".github" / "scripts" / "fetch-qmk.sh", repo / "kloopy" / "build-firmware.sh"]
    every = hashlib.sha256()
    for p in sorted(files, key=lambda p: p.relative_to(repo).as_posix()):
        data = p.read_bytes().replace(b"\r\n", b"\n")  # git on Windows
        every.update(f"{p.relative_to(repo).as_posix()} {hashlib.sha256(data).hexdigest()}\n".encode())
    return every.hexdigest()


def is_current(folder: Path, repo: Optional[Path] = None) -> bool:
    """Was this set built from the source that is here now?"""
    try:
        return (folder / SOURCE).read_text(encoding="utf-8").strip() == source_hash(repo)
    except OSError:
        return False


def check(folder: Path, variants: Optional[List[Variant]] = None) -> List[str]:
    """Problems with a built set: every variant x product present, listed, matching its
    checksum and carrying its recipe's fingerprint. [] = all good."""
    problems = []
    variants = variants if variants is not None else load_variants()
    for v in variants:
        for pid in v.products:
            uf2 = folder / v.id / v.uf2_name(pid)
            if not uf2.is_file():
                problems.append(f"missing: {uf2.relative_to(folder)}")
                continue
            try:
                fb.verify_prebuilt(uf2, root=folder)
            except ValueError as exc:
                problems.append(str(exc))
            rid = v.recipe(pid).recipe_id
            got = uf2_recipe_id(uf2.read_bytes())
            if got != rid:
                problems.append(f"{uf2.relative_to(folder)} carries fingerprint "
                                f"{'none' if got is None else f'0x{got:08X}'}, not 0x{rid:08X}")
    return problems


def build(out: Path, variants: Optional[List[Variant]] = None) -> None:
    """Build every variant for its products into out/<id>/ (QMK tools needed). The keymaps'
    own build_opts files are put back afterwards."""
    from .devices import MODELS_BY_ID, custom_uf2_name

    variants = variants if variants is not None else load_variants()
    out.mkdir(parents=True, exist_ok=True)
    saved: Dict[Path, Optional[bytes]] = {}
    try:
        for v in variants:
            for pid in v.products:
                model = MODELS_BY_ID[pid]
                kdir = fb.keymap_dir(model)
                for name in ("build_opts.h", "build_opts.mk", "build_opts.json"):
                    p = kdir / name
                    if p not in saved:
                        saved[p] = p.read_bytes() if p.is_file() else None
                recipe = v.recipe(pid)
                fb.write_options(model, dict(recipe.options), recipe_id=recipe.recipe_id)
                print(f"== {v.id} / {pid} (recipe 0x{recipe.recipe_id:08X})", flush=True)
                subprocess.run(["bash", str(fb.APP_DIR / "build-firmware.sh"), pid], check=True)
                dest = out / v.id
                dest.mkdir(exist_ok=True)
                shutil.copy2(fb.UF2_DIR / custom_uf2_name(model), dest / v.uf2_name(pid))
    finally:
        for p, data in saved.items():
            if data is None:
                p.unlink(missing_ok=True)
            else:
                p.write_bytes(data)
    write_sums(out)
    (out / SOURCE).write_text(source_hash() + "\n", encoding="utf-8")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m kloopy.firmware_variants")
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="build every variant (needs the QMK tools)")
    b.add_argument("--out", required=True, type=Path)
    c = sub.add_parser("check", help="check a built set: checksums and fingerprints")
    c.add_argument("folder", type=Path)
    sub.add_parser("list", help="the variants and their fingerprints")
    args = p.parse_args(argv)
    if args.cmd == "list":
        for v in load_variants():
            for pid in v.products:
                print(f"{v.id:22} {pid:6} 0x{v.recipe(pid).recipe_id:08X}  {v.name}")
        return 0
    if args.cmd == "build":
        build(args.out)
    problems = check(args.out if args.cmd == "build" else args.folder)
    for line in problems:
        print("PROBLEM:", line, file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
