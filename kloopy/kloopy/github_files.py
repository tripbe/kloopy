"""List and download JSON files (presets, profiles) from a folder of a public GitHub repo.

GUI-free. Uses GitHub's contents API without a login (60 requests an hour per IP), so
listings are cached with their ETag and asked again with If-None-Match (a 304 doesn't
count against the limit). Downloads are taken only from raw.githubusercontent.com or
github.com over HTTPS, without following redirects, and stop at MAX_FILE_BYTES.
"""

from __future__ import annotations

from dataclasses import dataclass
import datetime as _dt
import hashlib
import json
from pathlib import Path
import re
from typing import Callable, List, Optional
import ssl
import urllib.error
import urllib.parse
import urllib.request

from . import platform_support

DEFAULT_SOURCE = "tripbe/kloopy@main:presets"
API = "https://api.github.com"
ALLOWED_DOWNLOAD_HOSTS = ("raw.githubusercontent.com", "github.com")
MAX_FILE_BYTES = 256 * 1024
MAX_LISTING_BYTES = 1024 * 1024
USER_AGENT = "kloopy"
TIMEOUT_S = 15

_SOURCE_RE = re.compile(
    r"^\s*(?P<owner>[A-Za-z0-9-]+)/(?P<repo>[A-Za-z0-9._-]+)"
    r"(?:@(?P<ref>[A-Za-z0-9._/-]+))?(?::(?P<path>[^\s]*))?\s*$"
)


class GitHubError(Exception):
    """A user-facing message about why the listing or download failed."""


@dataclass(frozen=True)
class Source:
    owner: str
    repo: str
    ref: str = ""  # empty: the repo's default branch
    path: str = ""

    def __str__(self) -> str:
        s = f"{self.owner}/{self.repo}"
        if self.ref:
            s += f"@{self.ref}"
        if self.path:
            s += f":{self.path}"
        return s

    @property
    def web_url(self) -> str:
        ref = urllib.parse.quote(self.ref or "HEAD", safe="/")
        path = urllib.parse.quote(self.path, safe="/")
        return f"https://github.com/{self.owner}/{self.repo}/tree/{ref}/{path}".rstrip("/")


@dataclass(frozen=True)
class RemoteFile:
    name: str
    path: str
    size: int
    download_url: str
    sha: str = ""
    folder: str = ""  # subfolder of the source folder it was found in ("" = the folder itself)


def parse_source(text: str) -> Source:
    """'owner/repo[@branch][:path]', e.g. 'tripbe/kloopy@main:presets'."""
    m = _SOURCE_RE.match(text or "")
    if not m:
        raise GitHubError("Write the source as owner/repo, optionally @branch and :folder "
                          f"(e.g. {DEFAULT_SOURCE}).")
    path = (m.group("path") or "").strip("/")
    if ".." in path.split("/"):
        raise GitHubError("The folder can't contain '..'.")
    if m.group("repo") in (".", ".."):
        raise GitHubError("That isn't a repository name.")
    ref = m.group("ref") or ""
    if ref.startswith("-") or ".." in ref or ref.startswith("/") or ref.endswith("/"):
        raise GitHubError("That isn't a branch or tag name.")
    if any(ord(c) < 0x20 or c in "?#%" for c in path):
        raise GitHubError("The folder contains characters that aren't allowed.")
    return Source(m.group("owner"), m.group("repo"), m.group("ref") or "", path)


def cache_dir(base: Optional[Path] = None) -> Path:
    return (base or platform_support.cache_base_dir() / "kloopy") / "github"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        raise urllib.error.HTTPError(req.full_url, code, f"redirect to {newurl} not followed", headers, fp)


def ssl_context() -> ssl.SSLContext:
    """The system's trusted certificates plus certifi's, when it is installed.

    The packaged apps (and python.org's Python on macOS) carry their own OpenSSL, which does not
    see the macOS keychain, so without certifi every HTTPS request fails with "unable to get
    local issuer certificate". Loading both keeps company or self-added certificates working.
    """
    ctx = ssl.create_default_context()
    try:
        import certifi
    except ImportError:
        return ctx
    try:
        ctx.load_verify_locations(cafile=certifi.where())
    except (OSError, ssl.SSLError):
        pass
    return ctx


def _default_open(req: urllib.request.Request):
    opener = urllib.request.build_opener(_NoRedirect, urllib.request.HTTPSHandler(context=ssl_context()))
    return opener.open(req, timeout=TIMEOUT_S)


Opener = Callable[[urllib.request.Request], object]


def _rate_limit_message(headers) -> str:
    reset = headers.get("X-RateLimit-Reset") if headers else None
    when = ""
    if reset and str(reset).isdigit():
        t = _dt.datetime.fromtimestamp(int(reset))
        when = f" It resets at {t:%H:%M}."
    return ("GitHub's limit for requests without a login is used up (60 an hour)." + when +
            " Already fetched listings still show from the cache.")


def _read_capped(resp, cap: int, what: str) -> bytes:
    data = resp.read(cap + 1)
    if len(data) > cap:
        raise GitHubError(f"{what} is larger than {cap // 1024} KB; not loaded.")
    return data


def list_json_files(
    source: Source,
    opener: Opener = _default_open,
    cache: Optional[Path] = None,
    subfolders: bool = True,
) -> List[RemoteFile]:
    """The *.json files in the source folder, and with `subfolders` those in its folders one
    level down (presets/layers, presets/demo …; one more request each, cached like the
    first). The folder's own files first, then each subfolder's, sorted by name."""
    listing = _listing(source, opener, cache)
    out = _json_files(listing, "")
    if subfolders:
        dirs = sorted((str(i.get("name", "")), str(i.get("path", ""))) for i in listing
                      if isinstance(i, dict) and i.get("type") == "dir" and i.get("name"))
        for name, path in dirs:
            sub = Source(source.owner, source.repo, source.ref, path or f"{source.path}/{name}".strip("/"))
            out += _json_files(_listing(sub, opener, cache), name)
    return out


def _json_files(listing: list, folder: str) -> List[RemoteFile]:
    out = []
    for item in listing:
        if not isinstance(item, dict) or item.get("type") != "file":
            continue
        name = str(item.get("name", ""))
        if not name.lower().endswith(".json"):
            continue
        out.append(RemoteFile(name=name, path=str(item.get("path", name)), size=int(item.get("size") or 0),
                              download_url=str(item.get("download_url") or ""), sha=str(item.get("sha", "")),
                              folder=folder))
    return sorted(out, key=lambda f: f.name.lower())


def _listing(source: Source, opener: Opener, cache: Optional[Path]) -> list:
    """GitHub's listing of a folder (cached with its ETag; a 304 doesn't count)."""
    url = f"{API}/repos/{source.owner}/{source.repo}/contents/{urllib.parse.quote(source.path)}"
    if source.ref:
        url += "?ref=" + urllib.parse.quote(source.ref)
    cdir = cache_dir(cache)
    cfile = cdir / (hashlib.sha1(url.encode()).hexdigest()[:16] + ".json")
    cached = None
    try:
        cached = json.loads(cfile.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass

    headers = {"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json",
               "X-GitHub-Api-Version": "2022-11-28"}
    if cached and cached.get("etag"):
        headers["If-None-Match"] = cached["etag"]
    req = urllib.request.Request(url, headers=headers)
    try:
        resp = opener(req)
        body = _read_capped(resp, MAX_LISTING_BYTES, "The folder listing")
        etag = resp.headers.get("ETag", "") if getattr(resp, "headers", None) else ""
        listing = json.loads(body.decode("utf-8"))
        try:
            cdir.mkdir(parents=True, exist_ok=True)
            cfile.write_text(json.dumps({"etag": etag, "listing": listing}), encoding="utf-8")
        except OSError:
            pass
    except urllib.error.HTTPError as exc:
        if exc.code == 304 and cached:
            listing = cached["listing"]
        elif exc.code in (403, 429) and exc.headers and exc.headers.get("X-RateLimit-Remaining") == "0":
            if cached:
                listing = cached["listing"]
            else:
                raise GitHubError(_rate_limit_message(exc.headers)) from None
        elif exc.code == 404:
            raise GitHubError(f"Not found: {source} (check owner, repo, branch and folder).") from None
        else:
            raise GitHubError(f"GitHub answered {exc.code} for {source}.") from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        if cached:
            listing = cached["listing"]
        else:
            reason = getattr(exc, "reason", exc)
            raise GitHubError(f"Could not reach GitHub: {reason}") from None
    except ValueError:
        raise GitHubError("GitHub's answer was not valid JSON.") from None

    if isinstance(listing, dict):  # the path is a single file
        listing = [listing]
    if not isinstance(listing, list):
        raise GitHubError("Unexpected answer from GitHub.")
    return listing


def check_download_url(url: str) -> None:
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in ALLOWED_DOWNLOAD_HOSTS:
        raise GitHubError(f"Not downloading from {parts.hostname or url!r}: only GitHub addresses are used.")


def download(file: RemoteFile, opener: Opener = _default_open) -> bytes:
    """The file's bytes (at most MAX_FILE_BYTES)."""
    if file.size > MAX_FILE_BYTES:
        raise GitHubError(f"{file.name} is larger than {MAX_FILE_BYTES // 1024} KB; not loaded.")
    check_download_url(file.download_url)
    req = urllib.request.Request(file.download_url, headers={"User-Agent": USER_AGENT})
    try:
        resp = opener(req)
        return _read_capped(resp, MAX_FILE_BYTES, file.name)
    except urllib.error.HTTPError as exc:
        if exc.code in (403, 429):
            raise GitHubError(_rate_limit_message(exc.headers)) from None
        raise GitHubError(f"Downloading {file.name} failed (HTTP {exc.code}).") from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise GitHubError(f"Could not reach GitHub: {getattr(exc, 'reason', exc)}") from None
