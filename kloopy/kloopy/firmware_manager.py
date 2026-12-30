"""Firmware manager: recipes, the firmware library and the ways to build.

- A *recipe* is product + kind (Kloopy's firmware or Ploopy's stock firmware) + build
  options, saved as JSON in the settings folder (recipes/). Its fingerprint (recipe_id)
  is compiled into Kloopy firmware and reported in VAL_INFO, so the app can tell which
  recipe a trackball runs.
- The *library* keeps every firmware Kloopy built or flashed (firmware-library/<model>/),
  each .uf2 with a .json describing it, so an earlier build can be flashed again.
- *Build methods*: local QMK tools, a QMK container (Docker or Podman, no local QMK),
  or GitHub Actions in the project's repo (needs the GitHub CLI, nothing else).

GUI-free so the dialog, the CLI and the tests share it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import datetime as _dt
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from typing import Dict, List, Optional
import zlib

from . import firmware_builder as fb
from . import firmware_catalog, firmware_log, platform_support, resources
from .platform_support import make_private
from .devices import DeviceModel
from .profiles import default_config_dir

RECIPE_SCHEMA = "kloopy-recipe-v1"
BUILD_SCHEMA = "kloopy-build-v1"
KIND_KLOOPY = "kloopy"
KIND_STOCK = "stock"
FROM_FILE = "file"  # LibraryEntry source: a file from disk
FROM_READY = "ready-made"  # a copy of ready-made firmware, kept when it was flashed: an update of Kloopy replaces those
FROM_TRACKBALL = "trackball"  # read from a trackball (flash_backup.py); never deleted by itself
LIBRARY_KEEP = 10  # builds kept per product (flashed ones count too)
READY_KEEP = 3

# pinned by digest (qmk_cli:latest on 2026-12-19); update together with .github/workflows
CONTAINER_IMAGE = "ghcr.io/qmk/qmk_cli@sha256:b7d7fa8fb4432b569931de5ad59098cb788f440ed61a62c5126746b71aee0f4a"
CLOUD_WORKFLOW = "build-recipe.yml"


# ---------------------------------------------------------------------------
# Recipes
# ---------------------------------------------------------------------------


# key → default of build options added later (see Recipe.recipe_id)
FINGERPRINT_LATER_OPTIONS = {"bootloader_jump": True, "gesture_events": True, "layer_gestures": False,
                             "more_settings": False}

@dataclass
class Recipe:
    name: str
    model_id: str
    kind: str = KIND_KLOOPY
    options: Dict[str, fb.OptionValue] = field(default_factory=fb.default_options)

    @property
    def stock(self) -> bool:
        return self.kind == KIND_STOCK

    def normalized(self, model: Optional[DeviceModel] = None) -> "Recipe":
        from .devices import MODELS_BY_ID

        model = model or MODELS_BY_ID.get(self.model_id)
        opts = {} if self.stock else fb.normalize_options(dict(self.options), model)
        return Recipe(self.name, self.model_id, self.kind, opts)

    @property
    def recipe_id(self) -> int:
        """Fingerprint of what the recipe builds (not its name); never 0."""
        opts = dict(self.normalized().options)
        # options added after recipes existed count only when changed, so the fingerprints
        # of existing recipes (and of firmware already built from them) stay the same
        for key, default in FINGERPRINT_LATER_OPTIONS.items():
            if opts.get(key) == default:
                opts.pop(key, None)
        canon = json.dumps(
            {"model": self.model_id, "kind": self.kind, "options": opts},
            sort_keys=True,
            separators=(",", ":"),
        )
        return zlib.crc32(canon.encode()) or 1

    def to_json(self) -> dict:
        return {
            "schema": RECIPE_SCHEMA,
            "name": self.name,
            "model_id": self.model_id,
            "kind": self.kind,
            "options": self.options,
        }

    @classmethod
    def from_json(cls, raw: dict) -> "Recipe":
        if raw.get("schema") != RECIPE_SCHEMA:
            raise ValueError("not a Kloopy firmware recipe")
        kind = raw.get("kind", KIND_KLOOPY)
        if kind not in (KIND_KLOOPY, KIND_STOCK):
            raise ValueError(f"unknown recipe kind {kind!r}")
        model_id = str(raw.get("model_id", ""))
        if model_id not in firmware_catalog.TARGETS:
            raise ValueError(f"unknown product {model_id!r}")
        r = cls(str(raw.get("name") or "Unnamed"), model_id, kind, dict(raw.get("options") or {}))
        return r.normalized()


def recipes_dir(base: Optional[Path] = None) -> Path:
    return (base or default_config_dir()) / "recipes"


def _slug(text: str) -> str:
    s = re.sub(r"[^A-Za-z0-9._-]+", "-", text.strip()).strip("-.")
    return s[:60] or "recipe"


def recipe_path(recipe: Recipe, base: Optional[Path] = None) -> Path:
    """Where a recipe with this name is, or goes. Names that would end up as the same file (夜 and 昼, or
    "My/Recipe" and "My Recipe") get one with a mark of its own."""
    plain = recipes_dir(base) / f"{recipe.model_id}-{_slug(recipe.name)}.json"
    mark = hashlib.sha256(recipe.name.encode("utf-8")).hexdigest()[:8]
    marked = plain.with_name(f"{plain.stem}-{mark}.json")
    if marked.exists():
        return marked
    if not plain.exists():
        return plain
    try:
        return plain if load_recipe(plain).name == recipe.name else marked
    except (OSError, ValueError):
        return marked  # not ours to overwrite


def save_recipe(recipe: Recipe, base: Optional[Path] = None) -> Path:
    path = recipe_path(recipe, base)
    make_private(path.parent)
    path.write_text(json.dumps(recipe.normalized().to_json(), indent=2) + "\n")
    return path


def load_recipe(path: Path) -> Recipe:
    return Recipe.from_json(json.loads(Path(path).read_text()))


def list_recipes(model_id: str, base: Optional[Path] = None) -> List[Recipe]:
    out: List[Recipe] = []
    d = recipes_dir(base)
    for p in sorted(d.glob(f"{model_id}-*.json")) if d.is_dir() else []:
        try:
            r = load_recipe(p)
        except (OSError, ValueError):
            continue
        if r.model_id == model_id:
            out.append(r)
    return out


def delete_recipe(recipe: Recipe, base: Optional[Path] = None) -> None:
    recipe_path(recipe, base).unlink(missing_ok=True)


def describe_recipe(recipe: Recipe) -> str:
    if recipe.stock:
        return "Ploopy's stock firmware (QMK default keymap with VIA)"
    diff = [
        f"{o.label}: " + (("on" if recipe.options[o.key] else "off") if o.is_bool
                          else f"{recipe.options[o.key]}{o.suffix}")
        for o in fb.BUILD_OPTIONS
        if o.key in recipe.options and recipe.options[o.key] != o.default
    ]
    return "Kloopy firmware, " + ("; ".join(diff) if diff else "default options")


# ---------------------------------------------------------------------------
# Firmware library
# ---------------------------------------------------------------------------


@dataclass
class LibraryEntry:
    uf2: Path
    meta: dict

    @property
    def meta_path(self) -> Path:
        return self.uf2.with_suffix(".json")

    @property
    def built_at(self) -> str:
        return str(self.meta.get("built_at", ""))

    @property
    def recipe(self) -> Optional[Recipe]:
        try:
            return Recipe.from_json(self.meta.get("recipe") or {})
        except ValueError:
            return None

    @property
    def flashed_at(self) -> List[str]:
        return list(self.meta.get("flashed_at") or [])

    @property
    def from_file(self) -> bool:
        """A file from disk, not built by Kloopy on this computer."""
        return self.meta.get("source") == FROM_FILE

    @property
    def from_trackball(self) -> bool:
        """A backup read from a trackball: firmware and settings."""
        return self.meta.get("source") == FROM_TRACKBALL

    @property
    def from_ready(self) -> bool:
        """A copy of firmware that came ready-made with some version of Kloopy."""
        return self.meta.get("source") == FROM_READY

    @property
    def name(self) -> str:
        """The name the file had when it was added or built."""
        return str(self.meta.get("original_name") or self.uf2.name)

    @property
    def pinned(self) -> bool:
        return bool(self.meta.get("pinned"))

    @property
    def note(self) -> str:
        return str(self.meta.get("note") or "")

    @property
    def title(self) -> str:
        """The user's own name for it, else the best there is."""
        own = str(self.meta.get("title") or "")
        if own:
            return own
        if self.from_trackball:
            made, of = str(self.meta.get("added_at") or ""), str(self.meta.get("trackball") or "")
            return "Backup" + (f" of {of}" if of else "") + (f", {made}" if made else "")
        recipe = None if self.from_file else self.recipe
        return recipe.name if recipe is not None and recipe.name else self.name

    def summary(self) -> str:
        if self.from_trackball:
            built = f", built {self.built_at}" if self.built_at else ""
            what = "firmware, settings, buttons and macros" if self.meta.get("settings") else "firmware only"
            return f"Backup from the trackball, {self.meta.get('added_at', '?')} ({what}{built})"
        if self.from_file:
            built = f", built {self.built_at}" if self.built_at else ""
            return f"{self.name} — a file from disk{built}, kept since {self.meta.get('added_at', '?')}"
        if self.from_ready:
            return f"“{self.title}”, ready-made by Kloopy, built {self.built_at or '?'}"
        r = self.recipe
        what = describe_recipe(r) if r else "unknown recipe"
        name = f"“{r.name}”, " if r and r.name else ""
        src = self.meta.get("source", "?")
        commit = self.meta.get("git_commit") or "?"
        return f"{name}{what} — built {self.built_at} ({src}, commit {commit})"


def library_dir(model_id: str, base: Optional[Path] = None) -> Path:
    return (base or default_config_dir()) / "firmware-library" / model_id


def git_commit(repo_dir: Optional[Path] = None) -> str:
    repo = repo_dir or fb.REPO_DIR
    try:
        head = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, timeout=10, creationflags=platform_support.NO_WINDOW,
        ).stdout.strip()
        if not head:
            return ""
        dirty = subprocess.run(
            ["git", "-C", str(repo), "status", "--porcelain", "--", "firmware"],
            capture_output=True, text=True, timeout=10, creationflags=platform_support.NO_WINDOW,
        ).stdout.strip()
        return head + ("-dirty" if dirty else "")
    except (OSError, subprocess.SubprocessError):
        return ""


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def add_to_library(
    uf2: Path,
    recipe: Recipe,
    source: str,
    base: Optional[Path] = None,
    commit: Optional[str] = None,
    now: Optional[_dt.datetime] = None,
) -> LibraryEntry:
    """Copy a built or chosen .uf2 into the library with a description; prunes old ones.
    The same file (same SHA-256) is not stored twice."""
    uf2 = Path(uf2)
    sha = _sha256(uf2)
    for e in list_library(recipe.model_id, base):
        if e.meta.get("uf2_sha256") == sha:
            return e
    now = now or _dt.datetime.now()
    d = library_dir(recipe.model_id, base)
    make_private(d)
    stem = f"{now:%Y%m%d-%H%M%S}-{recipe.kind}-{recipe.recipe_id:08x}"
    target = d / f"{stem}.uf2"
    shutil.copyfile(uf2, target)
    meta = {
        "schema": BUILD_SCHEMA,
        "model_id": recipe.model_id,
        "recipe": recipe.to_json(),
        "recipe_id": recipe.recipe_id,
        "built_at": f"{now:%Y-%m-%d %H:%M}",
        "source": source,
        "git_commit": commit if commit is not None else git_commit(),
        "uf2_sha256": sha,
        "original_name": uf2.name,
        "flashed_at": [],
    }
    target.with_suffix(".json").write_text(json.dumps(meta, indent=2) + "\n")
    prune_library(recipe.model_id, base=base)
    return LibraryEntry(target, meta)


def add_file_to_library(found: "fb.FirmwareFile", model_id: str, base: Optional[Path] = None,
                        now: Optional[_dt.datetime] = None, **more) -> LibraryEntry:
    """Keep a copy of a firmware file from disk (checked by firmware_builder.check_firmware_file), so
    that it can be flashed again when the original is gone. The same file is not stored twice.
    more: for its metadata, written before the library is tidied."""
    for e in list_library(model_id, base):
        if e.meta.get("uf2_sha256") == found.sha256:
            return e
    data = Path(found.path).read_bytes()
    if hashlib.sha256(data).hexdigest() != found.sha256:
        raise ValueError(f"{Path(found.path).name} has changed since it was checked.")
    now = now or _dt.datetime.now()
    d = library_dir(model_id, base)
    make_private(d)
    target = d / f"{now:%Y%m%d-%H%M%S}-file-{found.sha256[:8]}.uf2"
    target.write_bytes(data)
    meta = {
        "schema": BUILD_SCHEMA,
        "model_id": model_id,
        "recipe_id": found.recipe_id or 0,
        "built_at": found.built,
        "added_at": f"{now:%Y-%m-%d %H:%M}",
        "source": FROM_FILE,
        "uf2_sha256": found.sha256,
        "original_name": Path(found.path).name,
        "flashed_at": [],
        **more,
    }
    target.with_suffix(".json").write_text(json.dumps(meta, indent=2) + "\n")
    prune_library(model_id, base=base)
    return LibraryEntry(target, meta)


def list_library(model_id: str, base: Optional[Path] = None) -> List[LibraryEntry]:
    """Newest first."""
    d = library_dir(model_id, base)
    out: List[LibraryEntry] = []
    for meta_path in sorted(d.glob("*.json"), reverse=True) if d.is_dir() else []:
        uf2 = meta_path.with_suffix(".uf2")
        if not uf2.is_file():
            continue
        try:
            meta = json.loads(meta_path.read_text())
        except (OSError, ValueError):
            continue
        if meta.get("schema") == BUILD_SCHEMA:
            out.append(LibraryEntry(uf2, meta))
    return out


def delete_from_library(entry: LibraryEntry) -> None:
    entry.uf2.unlink(missing_ok=True)
    entry.meta_path.unlink(missing_ok=True)


def prune_library(model_id: str, keep: int = LIBRARY_KEEP, base: Optional[Path] = None) -> None:
    """Keep the newest `keep` builds, as many files from disk and READY_KEEP copies of ready-made firmware, plus
    what is pinned, what was flashed most recently, and what a trackball may go back to."""
    entries = list_library(model_id, base)
    flashed = [e for e in entries if e.flashed_at]
    last_flashed = max(flashed, key=lambda e: e.flashed_at[-1]) if flashed else None
    needed = firmware_log.to_keep(base)
    # backups can't be made again: only the user deletes them
    entries = [e for e in entries if not e.from_trackball and not e.pinned]
    for group, count in (([e for e in entries if not e.from_file and not e.from_ready], keep),
                         ([e for e in entries if e.from_file], keep), ([e for e in entries if e.from_ready], READY_KEEP)):
        for e in group[count:]:
            if e is not last_flashed and e.meta.get("uf2_sha256") not in needed:
                delete_from_library(e)


def write_meta(entry: LibraryEntry, meta: Dict) -> None:
    """Whole or not at all: with a full disk, the entry would be gone from the list."""
    tmp = entry.meta_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(meta, indent=2) + "\n")
    os.replace(tmp, entry.meta_path)


def update_entry(entry: LibraryEntry, **values) -> None:
    """Change what is noted about a file: title, note, pinned. An empty value takes it out."""
    meta = {**entry.meta, **values}
    meta = {k: v for k, v in meta.items() if k not in values or v}
    write_meta(entry, meta)
    entry.meta.clear()
    entry.meta.update(meta)


def mark_flashed(entry: LibraryEntry, now: Optional[_dt.datetime] = None) -> None:
    now = now or _dt.datetime.now()
    entry.meta.setdefault("flashed_at", []).append(f"{now:%Y-%m-%d %H:%M}")
    write_meta(entry, entry.meta)


def find_by_recipe_id(model_id: str, recipe_id: int, base: Optional[Path] = None) -> Optional[LibraryEntry]:
    """The newest build with these options; a file from disk or a backup only if no own build has them."""
    same = [e for e in list_library(model_id, base) if e.meta.get("recipe_id") == recipe_id]
    return next((e for e in same if not (e.from_file or e.from_trackball or e.from_ready)), same[0] if same else None)


# ---------------------------------------------------------------------------
# Build methods
# ---------------------------------------------------------------------------

METHOD_LOCAL = "local"
METHOD_CONTAINER = "container"
METHOD_CLOUD = "cloud"

METHOD_LABELS = {
    METHOD_LOCAL: "QMK on this computer",
    METHOD_CONTAINER: "QMK container (Docker / Podman)",
    METHOD_CLOUD: "GitHub Actions (cloud)",
}


def container_runtime() -> Optional[str]:
    for rt in ("podman", "docker"):
        if shutil.which(rt):
            return rt
    return None


def container_cache_dir(base: Optional[Path] = None) -> Path:
    """Where the container keeps its QMK checkout between builds (about 1 GB; in the
    user's cache folder, so it can be deleted any time)."""
    return (base or platform_support.cache_base_dir() / "kloopy") / "qmk-container"


def build_repo_file(base: Optional[Path] = None) -> Path:
    """The user's own fork, where their builds run (written by build_setup.save_repo)."""
    return (base or default_config_dir()) / "build-repo.json"


def saved_repo(base: Optional[Path] = None) -> str:
    from .cloud_build import valid_repo

    try:
        name = json.loads(build_repo_file(base).read_text(encoding="utf-8"))["repo"]
    except (OSError, ValueError, KeyError, TypeError):
        return ""
    return name if isinstance(name, str) and valid_repo(name) else ""


def github_repo(repo_dir: Optional[Path] = None) -> Optional[str]:
    """owner/name of the project's GitHub remote (origin), or None.

    KLOOPY_GITHUB_REPO overrides it, then the user's saved fork; the installed app has no
    checkout and otherwise uses resources.DEFAULT_GITHUB_REPO."""
    from .cloud_build import valid_repo

    override = resources.github_repo_override()
    if override:
        return override if valid_repo(override) else None
    if repo_dir is None and saved_repo():
        return saved_repo()
    if resources.FROZEN and repo_dir is None:
        return resources.DEFAULT_GITHUB_REPO
    try:
        url = subprocess.run(
            ["git", "-C", str(repo_dir or fb.REPO_DIR), "remote", "get-url", "origin"],
            capture_output=True, text=True, timeout=10, creationflags=platform_support.NO_WINDOW,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?$", url)
    return m.group(1) if m and valid_repo(m.group(1)) else None


def method_missing(method: str) -> Optional[str]:
    """None when the method can be used here, else what is missing."""
    if method == METHOD_LOCAL:
        return fb.build_tools_missing()
    if method == METHOD_CONTAINER:
        if resources.FROZEN:
            return "a source checkout; the installed app builds with GitHub Actions"
        return None if container_runtime() else "Docker or Podman"
    if method == METHOD_CLOUD:
        if not shutil.which("gh"):
            return "the GitHub CLI (gh), logged in with gh auth login"
        if not github_repo():
            return "a GitHub remote (origin) for this checkout"
        return None
    return f"unknown build method {method!r}"


def available_methods() -> List[str]:
    return [m for m in (METHOD_LOCAL, METHOD_CONTAINER, METHOD_CLOUD) if method_missing(m) is None]


def output_uf2(model: DeviceModel, recipe: Recipe) -> Path:
    if not recipe.stock:
        return fb.uf2_path(model)
    t = firmware_catalog.target_for(model.model_id)
    if t is None:
        raise ValueError(f"No firmware target for {model.name}")
    return fb.UF2_DIR / t.uf2_name(stock=recipe.stock)


def _worktree_git_mounts(repo: Path) -> List[str]:
    """In a git worktree, .git is a file pointing into the main checkout's .git folder
    ("gitdir: /path/.git/worktrees/<name>"). Inside the container that path doesn't exist,
    and every git command there fails ("not a git repository"). Mount the shared .git
    folder read-only at the same path, so the pointer resolves. [] for a normal checkout.
    On Windows there is no such path in the container: ValueError, with what to do."""
    dotgit = Path(repo) / ".git"
    if not dotgit.is_file():
        return []
    try:
        line = dotgit.read_text(encoding="utf-8").strip()
    except OSError:
        return []
    if not line.startswith("gitdir:"):
        return []
    if platform_support.IS_WINDOWS:
        raise ValueError("this Kloopy folder is a git worktree, and on Windows the container can't build from one. "
                         "Use a normal copy, made with “git clone”.")
    gitdir = Path(line.split(":", 1)[1].strip())
    if not gitdir.is_absolute():
        gitdir = (Path(repo) / gitdir).resolve()
    common = gitdir
    try:  # worktrees/<name>/commondir holds the path to the shared .git folder
        rel = (gitdir / "commondir").read_text(encoding="utf-8").strip()
        common = (gitdir / rel).resolve()
    except OSError:
        pass
    return ["-v", f"{common}:{common}:ro"]


def build_command(model: DeviceModel, recipe: Recipe, method: str) -> List[str]:
    """Command that builds the recipe into output_uf2(). For Kloopy firmware the
    caller writes the build options first (prepare_build)."""
    stock = ["--stock"] if recipe.stock else []
    if method == METHOD_LOCAL:
        if not recipe.stock:
            return fb.build_command(model)
        return ["bash", str(fb.BUILD_SCRIPT), *stock, model.model_id]
    if method == METHOD_CONTAINER:
        rt = container_runtime() or "docker"
        cache = container_cache_dir()
        cache.mkdir(parents=True, exist_ok=True)
        out_dir = fb.REPO_DIR / "kloopy" / "firmware"
        out_dir.mkdir(parents=True, exist_ok=True)
        # the checkout is read-only in the container; it writes only the QMK cache and the
        # firmware output folder
        # the name is for stopping it: ending the docker or podman command doesn't end the container
        name = f"kloopy-build-{os.getpid()}-{int(time.time())}"
        cmd = [rt, "run", "--rm", "--name", name, "-v", f"{fb.REPO_DIR}:/kloopy:ro",
               "-v", f"{out_dir}:/kloopy/kloopy/firmware", "-v", f"{cache}:/qmk"]
        cmd += _worktree_git_mounts(fb.REPO_DIR)
        if rt == "docker" and hasattr(os, "getuid"):
            # files written into the checkout stay owned by the user, not root
            cmd += ["--user", f"{os.getuid()}:{os.getgid()}", "-e", "HOME=/tmp"]
        script = (
            "git config --global --add safe.directory '*' && "
            "bash .github/scripts/fetch-qmk.sh /qmk/qmk_firmware && "
            'bash kloopy/build-firmware.sh "$@"'
        )
        # arguments are passed positionally, never spliced into the shell text
        cmd += ["-e", "QMK_DIR=/qmk/qmk_firmware", "-w", "/kloopy", CONTAINER_IMAGE, "bash", "-c", script,
                "build", *stock, model.model_id]
        return cmd
    if method == METHOD_CLOUD:
        # a frozen app has no "python -m": its CLI executable runs the helper instead
        runner = [*resources.cli_command(), "--cloud-build"] if resources.FROZEN else [
            sys.executable, "-m", "kloopy.cloud_build"]
        return [
            *runner,
            "--repo", github_repo() or "",
            "--recipe", json.dumps(recipe.to_json(), separators=(",", ":")),
            "--out", str(output_uf2(model, recipe)),
        ]
    raise ValueError(f"unknown build method {method!r}")


def stop_container(cmd: List[str]) -> None:
    """End the container that a build_command() started, if it is one."""
    if "--name" in cmd[:6]:
        try:
            subprocess.run([cmd[0], "kill", cmd[cmd.index("--name") + 1]], capture_output=True, timeout=10, check=False,
                           creationflags=platform_support.NO_WINDOW)
        except (OSError, subprocess.TimeoutExpired):
            pass


def stop_cloud_build(cmd: List[str], log: str) -> bool:
    """Stop the run on GitHub that a cloud build_command() started; its number is in the log. True: GitHub took it."""
    found = re.findall(r"/actions/runs/(\d+)", log)
    if not found or "--repo" not in cmd:
        return False
    try:
        return subprocess.run(["gh", "run", "cancel", found[-1], "-R", cmd[cmd.index("--repo") + 1]],
                              capture_output=True, timeout=10, check=False,
                              creationflags=platform_support.NO_WINDOW).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def prepare_build(model: DeviceModel, recipe: Recipe) -> Optional[Path]:
    """Write the recipe's build options (with its fingerprint) for local and container
    builds. Stock firmware has no options. Returns the keymap dir written, if any."""
    if recipe.stock:
        return None
    return fb.write_options(model, recipe.options, recipe_id=recipe.recipe_id)


def method_cwd(method: str) -> Path:
    """Working directory for the build process (the cloud helper runs as a module)."""
    if resources.FROZEN:
        # the bundle has no kloopy/ folder; any writable folder outside a git checkout
        # does (the cloud helper then builds the repo's default branch)
        out = resources.output_firmware_dir()
        out.mkdir(parents=True, exist_ok=True)
        return out
    return fb.APP_DIR if method == METHOD_CLOUD else fb.REPO_DIR


def platform_note(method: str) -> str:
    if method == METHOD_CONTAINER and platform_support.IS_WINDOWS:
        return "Docker Desktop must be running."
    if method == METHOD_CLOUD:
        return "Builds in the project's GitHub repo; takes a few minutes."
    return ""
