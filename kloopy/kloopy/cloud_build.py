"""Build a firmware recipe with GitHub Actions and download the result.

Run by the Build & Flash dialog (or by hand):

    python -m kloopy.cloud_build --repo owner/name --recipe '<recipe json>' --out file.uf2

Uses the GitHub CLI (gh), which must be logged in. Starts the build-recipe workflow in
the repo, waits for it, downloads the firmware and copies it to --out. The workflow
must exist on the repo's default branch (GitHub only offers manual workflows from
there); it builds from --ref (default: the current local branch, if pushed).

In CI the same module prepares the build from the recipe:

    python -m kloopy.cloud_build prepare --recipe '<recipe json>'

which writes the build options and prints "<device> <stock|kloopy>".
"""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

from .platform_support import NO_WINDOW

WORKFLOW = "build-recipe.yml"


def _gh(*args: str, capture: bool = True) -> str:
    # without capture, NO_WINDOW would lose gh's output on Windows: it isn't passed on then
    res = subprocess.run(["gh", *args], capture_output=capture, text=True, creationflags=NO_WINDOW if capture else 0)
    if res.returncode != 0:
        msg = (res.stderr or res.stdout or "").strip() if capture else ""
        raise SystemExit(f"gh {' '.join(args[:2])} failed: {msg}")
    return res.stdout if capture else ""


def no_access_hint(repo: str, message: str) -> str:
    """A plain explanation when GitHub refuses to start the build, or "".

    Starting a workflow needs write access to the repo. Someone who cloned the
    project instead of forking it gets HTTP 403 ("Must have admin rights") or
    404 for a repo they can only read."""
    text = message.lower()
    if not ("http 403" in text or "admin rights" in text or "http 404" in text
            or "resource not accessible" in text):
        return ""
    return (
        f"You can't start builds in {repo}: your GitHub account has no write access there.\n"
        "Builds need your own copy (fork) of it. Kloopy shows how, step by step: in the firmware window\n"
        "choose “Build your own”, then “Set Up Building…”.\n"
        "Or use the ready-made firmware, which needs none of this."
    )


def _remote_branch_sha(repo: str, ref: str) -> str:
    """The commit `ref` points to on GitHub; "" if the branch isn't there.

    SystemExit if GitHub can't be asked at all (no network, gh not logged in, no
    access to the repo): then a missing branch can't be told apart, so say nothing."""
    try:
        res = subprocess.run(
            ["gh", "api", f"repos/{repo}/branches/{ref}", "--jq", ".commit.sha"],
            capture_output=True, text=True, creationflags=NO_WINDOW,
        )
    except OSError as exc:  # gh isn't installed: can't check
        raise SystemExit(f"gh api failed: {exc}") from None
    if res.returncode == 0:
        return res.stdout.strip()
    msg = (res.stderr or res.stdout or "").lower()
    if "branch not found" in msg:
        return ""
    raise SystemExit(f"gh api failed: {(res.stderr or res.stdout or '').strip()}")


def missing_branch_message(repo: str, ref: str) -> str:
    return (
        f"The branch {ref!r} isn't in {repo} on GitHub, so the cloud can't build it.\n"
        "The cloud builds what is on GitHub, from the branch you're on here. Either:\n"
        f"  - push it: git push -u origin {ref}\n"
        "  - or switch to a branch that is there: git switch main\n"
        "then build again."
    )


def _local_head() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, timeout=10,
            creationflags=NO_WINDOW,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _current_branch() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True, text=True, timeout=10,
            creationflags=NO_WINDOW,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def prepare(recipe_json: str) -> int:
    from . import firmware_manager as fm
    from .devices import MODELS_BY_ID

    recipe = fm.Recipe.from_json(json.loads(recipe_json))
    model = MODELS_BY_ID[recipe.model_id]
    fm.prepare_build(model, recipe)
    print(recipe.model_id, "stock" if recipe.stock else "kloopy")
    return 0


_REPO_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9._-]+$")
_REF_RE = re.compile(r"^[A-Za-z0-9._/-]+$")


def valid_repo(repo: str) -> bool:
    """owner/name as GitHub allows it; no "." / ".." name, nothing gh could read as an option."""
    return bool(_REPO_RE.match(repo or "")) and repo.split("/")[1] not in (".", "..")


def valid_ref(ref: str) -> bool:
    return not ref or (bool(_REF_RE.match(ref)) and not ref.startswith(("-", "/")) and ".." not in ref)


FIND_S = 120        # no run at all after this long: the dispatch didn't take
QUEUE_S = 15 * 60   # a run of ours still queued (no runner yet): wait this long overall
_REQUEST_RE = re.compile(r"\b[0-9a-f]{12}\b")


def _when(text: str) -> datetime:
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return datetime.min.replace(tzinfo=timezone.utc)


def find_run(runs, request: str, ref: str, since: datetime):
    """Our run among `gh run list` entries: (run id or "", True while a run that may be ours
    is still queued). The run's title carries the request id only once it starts; while it
    waits for a runner GitHub shows the workflow's generic name, so a fresh queued
    workflow_dispatch run on our branch counts as "maybe ours, keep waiting"."""
    for r in runs:
        if request in (r.get("displayTitle") or ""):
            return str(r["databaseId"]), False
    pending = False
    for r in runs:
        title = r.get("displayTitle") or ""
        if (r.get("event") == "workflow_dispatch" and r.get("headBranch") == ref
                and _when(r.get("createdAt", "")) >= since
                and not _REQUEST_RE.search(title)  # another request's run once started
                and r.get("status") in ("queued", "waiting", "pending", "requested", "in_progress")):
            pending = True
    return "", pending


LOST_S = 10 * 60    # GitHub can't be reached for this long: give up


def _patiently(*args: str) -> str:
    """A gh command that only reads, tried again while the connection is away."""
    waited, told = 0, False
    while True:
        try:
            return _gh(*args)
        except SystemExit as exc:
            if waited >= LOST_S or not _connection_lost(str(exc)):
                raise
        if not told:
            print("GitHub can't be reached; trying again …", flush=True)
            told = True
        time.sleep(10)
        waited += 10


def _connection_lost(message: str) -> bool:
    text = message.lower()
    return any(w in text for w in (
        "error connecting", "could not resolve", "no such host", "timeout", "timed out", "connection re", "network is",
        "tls handshake", "unexpected eof", "http 500", "http 502", "http 503", "http 504", "no route to host", "dial tcp"))


def wait_for(run_id: str, repo: str) -> bool:
    """Until the run is over. True: it succeeded. "gh run watch" also ends when the connection drops, so the run
    itself is asked how it went."""
    while True:
        # no NO_WINDOW: its output belongs in the build log, see _gh
        res = subprocess.run(["gh", "run", "watch", run_id, "-R", repo, "--exit-status", "-i", "10"])
        if res.returncode == 0:
            return True
        run = json.loads(_patiently("run", "view", run_id, "-R", repo, "--json", "status,conclusion"))
        if run.get("status") == "completed":
            return run.get("conclusion") == "success"
        time.sleep(5)


def build(repo: str, recipe_json: str, out: Path, ref: str) -> int:
    from . import firmware_builder as fb
    from . import firmware_manager as fm

    if not valid_repo(repo):
        raise SystemExit(f"Not a GitHub repository name: {repo!r}")
    if not valid_ref(ref):
        raise SystemExit(f"Not a branch name: {ref!r}")

    recipe = fm.Recipe.from_json(json.loads(recipe_json))
    request = uuid.uuid4().hex[:12]
    from_checkout = not ref
    ref = ref or _current_branch() or "main"
    if not valid_ref(ref):
        ref = "main"
    try:
        remote_sha = _remote_branch_sha(repo, ref)
    except SystemExit:
        remote_sha = None  # can't check: let the dispatch below report what's wrong
    if remote_sha == "":
        raise SystemExit(missing_branch_message(repo, ref))
    if from_checkout and remote_sha:
        head = _local_head()
        if head and head != remote_sha:
            print(
                f"Note: your checkout ({head[:7]}) differs from {ref} on GitHub ({remote_sha[:7]}). "
                "The cloud builds what is on GitHub; push first to build your local changes.",
                flush=True,
            )
    print(f"Starting the cloud build in {repo} (branch {ref}, request {request}) …", flush=True)
    since = datetime.now(timezone.utc) - timedelta(seconds=60)  # allow some clock skew
    try:
        _gh(
            "workflow", "run", WORKFLOW, "-R", repo, "--ref", ref,
            # without its name: free text, which the public log would show
            "-f", f"recipe={json.dumps({**recipe.to_json(), 'name': ''}, separators=(',', ':'))}",
            "-f", f"request={request}",
        )
    except SystemExit as exc:
        hint = no_access_hint(repo, str(exc))
        if hint:
            raise SystemExit(f"{exc}\n\n{hint}") from None
        raise
    run_id = ""
    waited = 0.0
    told = False
    while True:
        time.sleep(3)
        waited += 3
        runs = json.loads(_patiently(
            "run", "list", "-R", repo, "-w", WORKFLOW, "-L", "20",
            "--json", "databaseId,displayTitle,createdAt,event,headBranch,status",
        ))
        run_id, pending = find_run(runs, request, ref, since)
        if run_id:
            break
        if pending and waited < QUEUE_S:
            if not told:
                print("Waiting for a GitHub runner (the build is queued) …", flush=True)
                told = True
            continue
        if waited >= (QUEUE_S if pending else FIND_S):
            break
    if not run_id:
        raise SystemExit("The cloud build did not start (no run found). Check the repo's Actions tab.")
    print(f"Build running: https://github.com/{repo}/actions/runs/{run_id}", flush=True)
    try:
        good = wait_for(run_id, repo)
    except SystemExit as exc:
        raise SystemExit(f"{exc}\nKloopy lost sight of the build. It may still finish: "
                         f"https://github.com/{repo}/actions/runs/{run_id}") from None
    if not good:
        raise SystemExit(f"The cloud build failed. Log: gh run view {run_id} -R {repo} --log-failed")
    with tempfile.TemporaryDirectory() as tmp:
        _patiently("run", "download", run_id, "-R", repo, "-n", f"kloopy-recipe-{request}", "-D", tmp)
        files = list(Path(tmp).rglob("*.uf2"))
        if len(files) != 1:
            raise SystemExit(f"Expected one .uf2 in the download, found {len(files)}")
        uf2 = files[0]
        if uf2.is_symlink() or not uf2.is_file() or Path(tmp).resolve() not in uf2.resolve().parents:
            raise SystemExit("The downloaded firmware is not a plain file in the download folder.")
        try:
            print(fb.inspect_uf2(uf2), flush=True)
        except ValueError as exc:
            raise SystemExit(f"The downloaded file is not usable firmware: {exc}")
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(uf2, out)
    print(f"Downloaded {out}", flush=True)
    return 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "prepare":
        p = argparse.ArgumentParser(prog="cloud_build prepare")
        p.add_argument("--recipe", required=True)
        a = p.parse_args(argv[1:])
        return prepare(a.recipe)
    p = argparse.ArgumentParser(prog="cloud_build")
    p.add_argument("--repo", required=True, help="owner/name on GitHub")
    p.add_argument("--recipe", required=True, help="recipe JSON")
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--ref", default="", help="branch to build (default: current)")
    a = p.parse_args(argv)
    if not shutil.which("gh"):
        raise SystemExit("The GitHub CLI (gh) is not installed.")
    return build(a.repo, a.recipe, a.out, a.ref)


if __name__ == "__main__":
    sys.exit(main())
