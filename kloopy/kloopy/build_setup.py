"""What to set up for each way of building firmware, step by step: what is there, what to do next.
No window in here. Kloopy only looks; the commands are for the user to run.

GitHub needs the user's own fork: only who can write to a repository can start builds there. Its name
is kept in the settings folder (save_repo), as the installed app has no checkout to read it from.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

from . import firmware_builder as fb
from . import firmware_manager as fm
from . import resources
from .platform_support import NO_WINDOW, make_private
from .cloud_build import WORKFLOW, valid_repo

ARCH, DEBIAN, FEDORA, SUSE, MAC, WINDOWS, OTHER = "arch", "debian", "fedora", "suse", "mac", "windows", ""
TIMEOUT_S = 15


@dataclass
class Step:
    title: str
    why: str
    done: Optional[bool]  # None: can't tell before the steps above it are done
    command: str = ""  # to run in a terminal
    link: str = ""
    asks_repo: bool = False  # the user says here where their fork is (save_repo)
    suggest: str = ""  # its likely name


def system(os_release: Path = Path("/etc/os-release")) -> str:
    """Which package manager's commands to show."""
    if sys.platform == "darwin":
        return MAC
    if sys.platform == "win32":
        return WINDOWS
    try:
        lines = os_release.read_text(encoding="utf-8").splitlines()
    except OSError:
        return OTHER
    found = dict(line.split("=", 1) for line in lines if "=" in line)
    ids = f"{found.get('ID', '')} {found.get('ID_LIKE', '')}".replace('"', "").split()
    names = {"arch": ARCH, "debian": DEBIAN, "ubuntu": DEBIAN, "fedora": FEDORA, "rhel": FEDORA,
             "suse": SUSE, "opensuse": SUSE}
    return next((names[i] for i in ids if i in names), OTHER)


_GH = {ARCH: "sudo pacman -S --needed github-cli", DEBIAN: "sudo apt install gh", FEDORA: "sudo dnf install gh",
       SUSE: "sudo zypper install gh", MAC: "brew install gh", WINDOWS: "winget install --id GitHub.cli"}
_PODMAN = {ARCH: "sudo pacman -S --needed podman", DEBIAN: "sudo apt install podman", FEDORA: "sudo dnf install podman",
           SUSE: "sudo zypper install podman", MAC: "brew install podman"}
_QMK = {
    ARCH: "sudo pacman -S --needed qmk git base-devel",
    DEBIAN: "sudo apt install build-essential git gcc-arm-none-eabi libnewlib-arm-none-eabi pipx && pipx install qmk",
    FEDORA: "sudo dnf install make git arm-none-eabi-gcc-cs arm-none-eabi-newlib pipx && pipx install qmk",
    MAC: "curl -fsSL https://install.qmk.fm | sh",  # needs Homebrew (docs/BUILD_MACOS.md)
}


def recommended() -> str:
    """The way with the least to set up."""
    ready = fm.available_methods()
    if ready:
        return ready[0]
    return fm.METHOD_CLOUD if resources.FROZEN or sys.platform == "win32" else fm.METHOD_CONTAINER


def methods() -> List[str]:
    """The ways that can be set up here at all."""
    if resources.FROZEN:
        return [fm.METHOD_CLOUD]
    if sys.platform == "win32":  # the build script and QMK want a Unix shell
        return [fm.METHOD_CLOUD, fm.METHOD_CONTAINER]
    return [fm.METHOD_CONTAINER, fm.METHOD_LOCAL, fm.METHOD_CLOUD]


def _run(*args: str) -> Tuple[bool, str]:
    """(worked, what it printed)."""
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=TIMEOUT_S, stdin=subprocess.DEVNULL,
                           env={**os.environ, "GH_PROMPT_DISABLED": "1"}, creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return False, ""
    return r.returncode == 0, r.stdout.strip()


def installed_app_note() -> str:
    """Why the installed app offers only GitHub, and what to do for the other ways (HTML); "" from source."""
    if not resources.FROZEN:
        return ""
    here = system()
    page = {MAC: "docs/BUILD_MACOS.md", WINDOWS: "docs/BUILD_WINDOWS.md"}.get(here, "README.md")
    address = f"https://github.com/{resources.DEFAULT_GITHUB_REPO}/blob/main/{page}"
    return ("The installed Kloopy can only build on GitHub. To build on this computer instead, start Kloopy from its "
            f'source: <a href="{address}">how to do that</a>.')


def steps(method: str) -> List[Step]:
    """In the order to do them. Asks programs and, for GitHub, the internet: not for the window's thread."""
    return {fm.METHOD_LOCAL: _local, fm.METHOD_CONTAINER: _container, fm.METHOD_CLOUD: _cloud}[method]()


def next_step(found: List[Step]) -> Optional[Step]:
    return next((s for s in found if not s.done), None)


def _local() -> List[Step]:
    here = system()
    missing = [t for t in ("bash", "make", "git", "qmk", "arm-none-eabi-gcc") if shutil.which(t) is None]
    tree = Path(os.environ.get("QMK_DIR", fb.APP_DIR.parent / "qmk_firmware"))
    return [
        Step("Install QMK and the compiler",
             (f"Not found: {', '.join(missing)}."
              + (" The command is QMK's own installer. It needs Homebrew (brew.sh); docs/BUILD_MACOS.md has all steps."
                 if here == MAC else "")) if missing else "Everything is there.", not missing,
             _QMK.get(here, ""), "" if here in _QMK else "https://docs.qmk.fm/newbs_getting_started"),
        Step("Download QMK's source",
             "Ploopy's version of it and the modules Kloopy uses, about 1 GB.",
             (tree / "keyboards" / "ploopyco").is_dir() and (tree / "modules" / "drashna").is_dir(),
             shlex.join(["bash", str(fb.REPO_DIR / ".github" / "scripts" / "fetch-qmk.sh"), str(tree)])),
    ]


def _container() -> List[Step]:
    here, runtime = system(), fm.container_runtime()
    out = [Step("Install Docker Desktop" if here == WINDOWS else "Install Podman (or Docker)",
                "It runs the build in a closed environment that brings all tools along. The first build downloads "
                "several GB (the tools take about 4 GB on the disk, QMK's source about 1.4 GB).",
                runtime is not None, _PODMAN.get(here, ""),
                "" if here in _PODMAN else "https://docs.docker.com/get-started/get-docker/")]
    running = _run(runtime, "info")[0] if runtime else None
    if runtime == "podman":
        start = "podman machine init; podman machine start" if here in (MAC, WINDOWS) else ""
        out.append(Step("Podman answers", "It must be able to run containers for your user.", running, start,
                        "" if start else "https://podman.io/docs/installation"))
    else:
        out.append(Step("Docker is running", "Start Docker Desktop, or the Docker service on Linux.", running,
                        "sudo systemctl start docker" if here not in (MAC, WINDOWS) else ""))
    return out


def _cloud() -> List[Step]:
    here = system()
    gh = shutil.which("gh") is not None
    login = _run("gh", "api", "user", "--jq", ".login")[1] if gh else ""
    repo = fm.github_repo() or ""
    out = [
        Step("Install the GitHub CLI", "Kloopy starts the build and fetches the result with it.", gh,
             _GH.get(here, ""), "" if here in _GH else "https://cli.github.com"),
        Step("Log in to GitHub", f"Logged in as {login}." if login else
             "You need a free GitHub account. If you are logged in already, GitHub can't be reached: check the internet.",
             bool(login) if gh else None, "gh auth login"),
    ]
    writable = _run("gh", "api", f"repos/{repo}", "--jq", ".permissions.push")[1] == "true" if login and repo else False
    out.append(Step(
        "Your own copy of Kloopy on GitHub",
        f"Builds run in {repo}." if writable else
        "Builds only start where you may write. A fork is your own copy; tell Kloopy its name afterwards"
        + (f" (usually {login}/kloopy)." if login else "."),
        writable if login else None, f"gh repo fork {resources.DEFAULT_GITHUB_REPO} --clone=false",
        asks_repo=True, suggest=f"{login}/kloopy" if login else ""))
    state = _run("gh", "api", f"repos/{repo}/actions/workflows/{WORKFLOW}", "--jq", ".state")[1] if writable else ""
    out.append(Step(
        "Allow builds there", "GitHub turns them off in new forks. Open the Actions page and enable them.",
        state == "active" if writable else None, "", f"https://github.com/{repo}/actions" if writable else ""))
    if repo != resources.DEFAULT_GITHUB_REPO:
        owner = resources.DEFAULT_GITHUB_REPO.split("/")[0]
        behind = _run("gh", "api", f"repos/{repo}/compare/{owner}:main...main", "--jq", ".behind_by")[1] if writable else ""
        out.append(Step("Your copy is up to date", "A fork doesn't follow Kloopy by itself, and an older one builds older "
                        "firmware.", behind == "0" if writable else None, f"gh repo sync {repo}"))
    return out


def save_repo(name: str, base: Optional[Path] = None) -> None:
    """Remember where builds run ("owner/name" or its GitHub address); "" forgets it. ValueError: not one."""
    name = name.strip().removesuffix("/").removesuffix(".git")
    for start in ("https://github.com/", "http://github.com/", "github.com/", "git@github.com:"):
        name = name.removeprefix(start)
    if name and not valid_repo(name):
        raise ValueError("That isn't a GitHub repository. It looks like name/kloopy.")
    path = fm.build_repo_file(base)
    if not name:
        path.unlink(missing_ok=True)
        return
    make_private(path.parent)
    path.write_text(json.dumps({"repo": name}) + "\n", encoding="utf-8")
