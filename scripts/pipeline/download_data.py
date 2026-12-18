"""Acquire official SkillCorner sources at a pinned revision and verify them.

Verification evidence per role (recorded as `verified_against`):

* tracking  -> `lfs_oid`: SHA-256 and size from the upstream Git-LFS pointer at the
               pinned commit (the pointer text is what raw.githubusercontent.com serves);
* bodypose  -> `upstream_manifest`: SHA-256 and size from `data/bodypose/MANIFEST.json`
               at the pinned commit;
* small files (match JSON, events, phases, pose sample) -> `git_blob` when a local
               clone at the pinned revision is supplied (`--upstream-clone`), else
               `recorded_only` (hash recorded, no independent reference).

A user-supplied copy of an official pose archive (`--pose-from MATCH=PATH_OR_URL`, e.g. a
signed bucket URL when the Hugging Face hosts are unreachable) is accepted only if it
matches the same manifest SHA-256 and size. Only the transport type is recorded, never
the supplied filename or URL.

Existing local files are reused when they verify; a file that fails verification is
renamed `<name>.corrupt-<unix>` (never silently overwritten) and downloaded again.
Downloads stream to `<name>.part` and only replace the target after verification.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Callable, Iterable

import requests

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repository root, for pose2pitch
from pose2pitch.cli import ROOT, settings, setup_logging

LOG = setup_logging("bootstrap")
CFG = settings()
LFS_PREFIX = b"version https://git-lfs.github.com/spec/v1"


class VerificationError(RuntimeError):
    """A downloaded or local file does not match its independent reference (hash or size)."""

    pass


def human_bytes(value: int) -> str:
    """Human-readable size (B, KB, MB, GB, TB) with one decimal."""
    units = ["B", "KB", "MB", "GB", "TB"]
    x = float(value)
    for unit in units:
        if x < 1024 or unit == units[-1]:
            return f"{x:.1f} {unit}"
        x /= 1024
    return f"{value} B"


def sha256_file(path: Path, chunk_size: int = 8 * 1024 * 1024) -> str:
    """Hex SHA-256 of a file, read in chunks."""
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(chunk_size):
            h.update(chunk)
    return h.hexdigest()


def git_blob_sha1(path: Path) -> str:
    r"""Git blob id of a file (SHA-1 of `blob <size>\0<content>`), for checks against an upstream clone."""
    data = path.read_bytes()
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def parse_lfs_pointer(text: str) -> tuple[str, int]:
    """Return `(sha256, size)` from a Git-LFS pointer; ValueError if it is not one."""
    fields = dict(line.split(" ", 1) for line in text.strip().splitlines() if " " in line)
    if not fields.get("version", "").startswith("https://git-lfs.github.com/spec/"):
        raise ValueError("not a Git-LFS pointer")
    oid = fields.get("oid", "")
    if not oid.startswith("sha256:") or len(oid) != 71:
        raise ValueError(f"unexpected LFS oid {oid!r}")
    return oid[7:], int(fields["size"])


def verify_file(path: Path, sha256: str | None, size: int | None) -> bool:
    """True if the file exists and matches the expected size and SHA-256 (each check skipped when `None`)."""
    if not path.is_file():
        return False
    if size is not None and path.stat().st_size != size:
        return False
    return sha256 is None or sha256_file(path) == sha256


def _quarantine(path: Path) -> Path:
    """Rename a file that failed verification to `<name>.corrupt-<time>` and return the new path."""
    target = path.with_name(f"{path.name}.corrupt-{int(time.time())}")
    os.replace(path, target)
    LOG.warning("%s failed verification; kept as %s", path.name, target.name)
    return target


def stream_download(url: str, dest: Path, *, timeout: int, session: requests.Session) -> Path:
    """Resumable streaming download into `<dest>.part`; returns the part path."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    existing = part.stat().st_size if part.exists() else 0
    headers = {"User-Agent": "Pose2Pitch/0.2"}
    if existing:
        headers["Range"] = f"bytes={existing}-"
        LOG.info("resume %s from %s", dest.name, human_bytes(existing))
    else:
        LOG.info("download %s", dest.name)
    with session.get(url, stream=True, timeout=timeout, headers=headers, allow_redirects=True) as response:
        if existing and response.status_code == 200:
            existing = 0  # server ignored Range
        response.raise_for_status()
        last_log = time.monotonic()
        downloaded = existing
        with part.open("ab" if existing else "wb") as fh:
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                if not chunk:
                    continue
                fh.write(chunk)
                downloaded += len(chunk)
                if time.monotonic() - last_log > 3:
                    LOG.info("  %s: %s", dest.name, human_bytes(downloaded))
                    last_log = time.monotonic()
    return part


def ensure_file(
    url: str,
    dest: Path,
    *,
    sha256: str | None,
    size: int | None,
    timeout: int,
    session: requests.Session,
    offline: bool = False,
) -> str:
    """Make `dest` a verified copy; returns 'reused' or 'downloaded'."""
    if dest.is_file():
        if verify_file(dest, sha256, size):
            LOG.info("reuse verified %s (%s)", dest.name, human_bytes(dest.stat().st_size))
            return "reused"
        _quarantine(dest)
    if offline:
        raise VerificationError(f"{dest.name}: no verified local copy and --offline was given")
    part = stream_download(url, dest, timeout=timeout, session=session)
    if not verify_file(part, sha256, size):
        bad = _quarantine(part)
        raise VerificationError(f"{dest.name}: downloaded bytes do not match the official reference ({bad.name})")
    os.replace(part, dest)
    LOG.info("saved verified %s (%s)", dest.name, human_bytes(dest.stat().st_size))
    return "downloaded"


def supplied_source_type(location: str) -> str:
    """Identify a transport without recording a local path, remote origin or URL."""
    return "url" if location.startswith(("http://", "https://")) else "local_file"


def ensure_supplied_copy(
    location: str, dest: Path, *, sha256: str, size: int, timeout: int, session: requests.Session
) -> str:
    """Make `dest` a verified copy of an official file supplied by the user.

    The source is a local path or a URL (e.g. a signed bucket URL). The bytes must match
    the official SHA-256 and size; anything else is quarantined and never used. Returns
    'reused', 'copied' or 'downloaded'.
    """
    if dest.is_file():
        if verify_file(dest, sha256, size):
            LOG.info("reuse verified %s (%s)", dest.name, human_bytes(dest.stat().st_size))
            return "reused"
        _quarantine(dest)
    if supplied_source_type(location) == "url":
        part = stream_download(location, dest, timeout=timeout, session=session)
        action = "downloaded"
    else:
        source = Path(location).expanduser()
        if not source.is_file():
            raise VerificationError(f"{dest.name}: supplied copy not found")
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_name(dest.name + ".part")
        shutil.copyfile(source, part)
        action = "copied"
    if not verify_file(part, sha256, size):
        bad = _quarantine(part)
        raise VerificationError(f"{dest.name}: supplied copy does not match the official SHA-256/size ({bad.name})")
    os.replace(part, dest)
    LOG.info("saved verified %s (%s) from a supplied copy", dest.name, human_bytes(dest.stat().st_size))
    return action


def upstream_blob_ids(clone: Path | None, revision: str) -> dict[str, str]:
    """`{repo_path: git blob sha1}` from a local clone at the pinned revision."""
    if clone is None:
        return {}
    out = subprocess.run(
        ["git", "-C", str(clone), "ls-tree", "-r", revision], check=True, capture_output=True, text=True
    ).stdout
    blobs = {}
    for line in out.splitlines():
        meta, path = line.split("\t", 1)
        _, kind, oid = meta.split()
        if kind == "blob":
            blobs[path] = oid
    return blobs


def source_plan(match_id: int, revision: str) -> dict[str, dict]:
    """Repository paths, download URLs and local names of a match's source files at a revision."""
    repo = CFG["downloads"]["github_repo"]
    base = f"data/matches/{match_id}"
    raw = f"https://raw.githubusercontent.com/{repo}/{revision}"
    media = f"https://media.githubusercontent.com/media/{repo}/{revision}"
    return {
        "match": {
            "repo_path": f"{base}/{match_id}_match.json",
            "url": f"{raw}/{base}/{match_id}_match.json",
            "file": f"{match_id}_match.json",
        },
        "tracking": {
            "repo_path": f"{base}/{match_id}_tracking_extrapolated.jsonl",
            "url": f"{media}/{base}/{match_id}_tracking_extrapolated.jsonl",
            "pointer_url": f"{raw}/{base}/{match_id}_tracking_extrapolated.jsonl",
            "file": f"{match_id}_tracking_extrapolated.jsonl",
        },
        "dynamic_events": {
            "repo_path": f"{base}/{match_id}_dynamic_events.csv",
            "url": f"{raw}/{base}/{match_id}_dynamic_events.csv",
            "file": f"{match_id}_dynamic_events.csv",
        },
        "phases_of_play": {
            "repo_path": f"{base}/{match_id}_phases_of_play.csv",
            "url": f"{raw}/{base}/{match_id}_phases_of_play.csv",
            "file": f"{match_id}_phases_of_play.csv",
        },
    }


def fetch_text(url: str, session: requests.Session, timeout: int) -> str:
    """GET a text resource and raise on an HTTP error."""
    response = session.get(url, timeout=timeout, headers={"User-Agent": "Pose2Pitch/0.2"})
    response.raise_for_status()
    return response.text


def pose_manifest(revision: str, session: requests.Session, timeout: int, cache: Path) -> dict:
    """Upstream body-pose manifest at the pinned revision (cached next to the data)."""
    cache.parent.mkdir(parents=True, exist_ok=True)
    try:
        repo = CFG["downloads"]["github_repo"]
        text = fetch_text(
            f"https://raw.githubusercontent.com/{repo}/{revision}/data/bodypose/MANIFEST.json", session, timeout
        )
        cache.write_text(text, encoding="utf-8")
    except requests.RequestException:
        if not cache.is_file():
            raise
        LOG.warning("using cached body-pose manifest %s", cache.name)
    return json.loads(cache.read_text(encoding="utf-8"))


def _relative(path: Path) -> str:
    """Path relative to the repository root, or the bare file name when outside it."""
    try:
        return path.resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        return path.name


def public_error(exc: Exception) -> str:
    """Describe a download failure without serializing URLs, paths or attached responses."""
    if isinstance(exc, VerificationError):
        return str(exc)  # raised here with controlled messages and output basenames
    if isinstance(exc, requests.RequestException):
        if exc.response is not None:
            return f"Source request failed (HTTP {exc.response.status_code})"
        return f"Source request failed ({type(exc).__name__})"
    if isinstance(exc, OSError):
        return "Could not read or write a source file"
    return "Invalid source metadata"


def download_match(
    match_id: int,
    *,
    include_pose: bool = True,
    offline: bool = False,
    upstream_clone: Path | None = None,
    session: requests.Session | None = None,
    raw_root: Path | None = None,
    pose_from: str | None = None,
) -> dict:
    """Acquire and verify one match; returns the manifest that is also written to disk."""
    session = session or requests.Session()
    revision = CFG["downloads"]["github_revision"]
    timeout = int(CFG["downloads"].get("timeout_seconds", 60))
    raw_dir = (raw_root or ROOT / "data" / "raw") / str(match_id)
    raw_dir.mkdir(parents=True, exist_ok=True)
    blobs = upstream_blob_ids(upstream_clone, revision)
    manifest = {
        "match_id": match_id,
        "upstream_repo": CFG["downloads"]["github_repo"],
        "upstream_revision": revision,
        "recorded_unix": int(time.time()),
        "files": {},
        "errors": {},
    }
    for role, spec in source_plan(match_id, revision).items():
        dest = raw_dir / spec["file"]
        try:
            sha, size, against = None, None, "recorded_only"
            if role == "tracking":
                pointer_cache = raw_dir / f".{spec['file']}.lfs-pointer"
                if not offline:
                    pointer_cache.write_text(fetch_text(spec["pointer_url"], session, timeout), encoding="utf-8")
                sha, size = parse_lfs_pointer(pointer_cache.read_text(encoding="utf-8"))
                against = "lfs_oid"
            action = ensure_file(
                spec["url"], dest, sha256=sha, size=size, timeout=timeout, session=session, offline=offline
            )
            if role == "tracking":
                with dest.open("rb") as fh:
                    if fh.read(len(LFS_PREFIX)) == LFS_PREFIX:
                        raise VerificationError("received a Git-LFS pointer instead of tracking data")
            if role != "tracking" and spec["repo_path"] in blobs:
                if git_blob_sha1(dest) != blobs[spec["repo_path"]]:
                    _quarantine(dest)
                    raise VerificationError(f"{dest.name}: git blob id differs from upstream {revision[:12]}")
                against = "git_blob"
            manifest["files"][role] = {
                "path": _relative(dest),
                "bytes": dest.stat().st_size,
                "sha256": sha or sha256_file(dest),
                "verified_against": against,
                "source_url": spec["url"],
                "action": action,
            }
        except (requests.RequestException, VerificationError, ValueError, OSError) as exc:
            message = public_error(exc)
            manifest["errors"][role] = message
            LOG.error("%s %s: %s", match_id, role, message)
    if include_pose:
        try:
            meta = pose_manifest(
                revision, session, timeout, (raw_root or ROOT / "data" / "raw") / "bodypose_sample" / "MANIFEST.json"
            )
            entry_name = meta["matches"][str(match_id)]["file"]
            entry = meta["files"][entry_name]
            dest = raw_dir / f"{match_id}_bodypose.jsonl.zip"
            url = f"{meta['base_url']}/{entry_name}"
            if pose_from:
                action = ensure_supplied_copy(
                    pose_from, dest, sha256=entry["sha256"], size=entry["size_bytes"], timeout=timeout, session=session
                )
            else:
                action = ensure_file(
                    url,
                    dest,
                    sha256=entry["sha256"],
                    size=entry["size_bytes"],
                    timeout=timeout,
                    session=session,
                    offline=offline,
                )
            manifest["files"]["bodypose"] = {
                "path": _relative(dest),
                "bytes": dest.stat().st_size,
                "sha256": entry["sha256"],
                "verified_against": "upstream_manifest",
                "source_url": url,
                "hf_revision": meta.get("hf_revision"),
                "action": action,
            }
            if pose_from and action != "reused":
                manifest["files"]["bodypose"]["transport"] = {
                    "kind": "user_supplied_copy",
                    "source_type": supplied_source_type(pose_from),
                }
        except (requests.RequestException, VerificationError, KeyError, ValueError, OSError) as exc:
            message = public_error(exc)
            manifest["errors"]["bodypose"] = message
            LOG.error("%s bodypose: %s", match_id, message)
    (raw_dir / "download_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def download_pose_sample(
    *, offline: bool = False, upstream_clone: Path | None = None, session: requests.Session | None = None
) -> dict:
    """The official one-phase sample (development/real-data checks, never headline results)."""
    session = session or requests.Session()
    revision = CFG["downloads"]["github_revision"]
    timeout = int(CFG["downloads"].get("timeout_seconds", 60))
    folder = ROOT / "data" / "raw" / "bodypose_sample"
    meta = (
        pose_manifest(revision, session, timeout, folder / "MANIFEST.json")
        if not offline
        else json.loads((folder / "MANIFEST.json").read_text(encoding="utf-8"))
    )
    name = meta["sample"]["file"]
    repo_path = f"data/bodypose/{name}"
    url = f"https://raw.githubusercontent.com/{CFG['downloads']['github_repo']}/{revision}/{repo_path}"
    dest = folder / name
    action = ensure_file(url, dest, sha256=None, size=None, timeout=timeout, session=session, offline=offline)
    blobs = upstream_blob_ids(upstream_clone, revision)
    against = "recorded_only"
    if repo_path in blobs:
        if git_blob_sha1(dest) != blobs[repo_path]:
            raise VerificationError(f"{name}: git blob id differs from upstream")
        against = "git_blob"
    manifest = {
        "upstream_revision": revision,
        "recorded_unix": int(time.time()),
        "files": {
            "bodypose_sample": {
                "path": _relative(dest),
                "bytes": dest.stat().st_size,
                "sha256": sha256_file(dest),
                "verified_against": against,
                "source_url": url,
                "action": action,
                "match_id": meta["sample"]["match_id"],
            }
        },
        "errors": {},
    }
    (folder / "download_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def write_inventory(manifests: Iterable[dict], path: Path | None = None) -> Path:
    """Aggregate inventory (07_DATA_PIPELINE.md stage 1): hashes and roles, no data."""
    path = path or ROOT / "outputs" / "manifests" / "data_inventory.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    entries = []
    for manifest in manifests:
        for role, item in manifest["files"].items():
            entries.append(
                {
                    "match_id": manifest.get("match_id", item.get("match_id")),
                    "role": role,
                    **{k: item[k] for k in ("path", "bytes", "sha256", "verified_against", "source_url")},
                }
            )
    payload = {
        "upstream_repo": CFG["downloads"]["github_repo"],
        "upstream_revision": CFG["downloads"]["github_revision"],
        "pose_dataset": CFG["downloads"]["pose_hf_repo"],
        "files": sorted(entries, key=lambda e: (str(e["match_id"]), e["role"])),
    }
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return path


def main(argv: Iterable[str] | None = None, *, download: Callable = download_match) -> int:
    """Command-line entry point: download or verify the sources and write the data inventory.

    Returns the process exit status (non-zero if any file failed verification).
    """
    parser = argparse.ArgumentParser(description="Download and verify official SkillCorner Analytics Cup sources.")
    parser.add_argument("--matches", nargs="+", type=int, default=CFG["matches"])
    parser.add_argument("--no-pose", action="store_true", help="Skip the large Hugging Face pose archives.")
    parser.add_argument("--pose-sample", action="store_true", help="Also fetch the official one-phase pose sample.")
    parser.add_argument("--offline", action="store_true", help="Verify local files only; never use the network.")
    parser.add_argument("--upstream-clone", type=Path, help="Local clone at the pinned revision for git-blob checks.")
    parser.add_argument(
        "--pose-from",
        action="append",
        default=[],
        metavar="MATCH=PATH_OR_URL",
        help="Use a supplied copy of a match's official pose archive (local path or e.g. signed URL). "
        "It must match the SHA-256 and size in the pinned upstream manifest.",
    )
    args = parser.parse_args(argv)
    pose_from: dict[int, str] = {}
    for item in args.pose_from:
        key, sep, location = item.partition("=")
        if not sep or not key.strip().isdigit() or not location:
            parser.error("--pose-from expects MATCH=PATH_OR_URL")
        pose_from[int(key)] = location
    manifests = []
    for match_id in args.matches:
        LOG.info("=== acquiring match %s @ %s ===", match_id, CFG["downloads"]["github_revision"][:12])
        extra = {"pose_from": pose_from[match_id]} if match_id in pose_from else {}
        manifests.append(
            download(
                match_id,
                include_pose=not args.no_pose,
                offline=args.offline,
                upstream_clone=args.upstream_clone,
                **extra,
            )
        )
    if args.pose_sample:
        manifests.append(download_pose_sample(offline=args.offline, upstream_clone=args.upstream_clone))
    inventory = write_inventory(manifests)
    errors = {f"{m.get('match_id', 'sample')}:{role}": err for m in manifests for role, err in m["errors"].items()}
    for key, err in errors.items():
        LOG.error("UNAVAILABLE %s: %s", key, err)
    LOG.info("inventory written to %s", inventory)
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
