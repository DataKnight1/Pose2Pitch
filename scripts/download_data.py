from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
from pathlib import Path
from typing import Iterable

import requests

from common import ROOT, settings, setup_logging

LOG = setup_logging("bootstrap")
CFG = settings()


def human_bytes(value: int) -> str:
    units = ["B", "KB", "MB", "GB", "TB"]
    x = float(value)
    for unit in units:
        if x < 1024 or unit == units[-1]:
            return f"{x:.1f} {unit}"
        x /= 1024
    return f"{value} B"


def sha256_file(path: Path, chunk_size: int = 8 * 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def download_file(url: str, dest: Path, *, min_bytes: int = 1, timeout: int = 60) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size >= min_bytes:
        if dest.suffix == ".zip":
            try:
                import zipfile
                with zipfile.ZipFile(dest) as zf:
                    names = [n for n in zf.namelist() if n.endswith(".jsonl") and not n.startswith("__")]
                    if names:
                        with zf.open(names[0]) as member:
                            member.read(1024)
                        LOG.info("reuse %s (%s)", dest.name, human_bytes(dest.stat().st_size))
                        return dest
            except Exception:
                LOG.warning("%s is invalid or corrupt; removing to redownload", dest.name)
                dest.unlink(missing_ok=True)
        else:
            LOG.info("reuse %s (%s)", dest.name, human_bytes(dest.stat().st_size))
            return dest

    part = dest.with_suffix(dest.suffix + ".part")
    existing = part.stat().st_size if part.exists() else 0
    headers = {"User-Agent": "Defensive-Twin/0.1"}
    if existing:
        headers["Range"] = f"bytes={existing}-"
        LOG.info("resume %s from %s", dest.name, human_bytes(existing))
    else:
        LOG.info("download %s", url)

    with requests.get(url, stream=True, timeout=timeout, headers=headers, allow_redirects=True) as response:
        if existing and response.status_code == 200:
            # Server ignored Range; restart cleanly.
            existing = 0
            if part.exists():
                part.unlink()
        response.raise_for_status()
        content_length = int(response.headers.get("content-length", 0))
        expected = content_length + existing if content_length else 0
        mode = "ab" if existing else "wb"
        downloaded = existing
        last_log = time.monotonic()
        with part.open(mode) as fh:
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                if not chunk:
                    continue
                fh.write(chunk)
                downloaded += len(chunk)
                if time.monotonic() - last_log > 3:
                    if expected:
                        LOG.info("  %s: %s / %s (%.1f%%)", dest.name, human_bytes(downloaded), human_bytes(expected), 100 * downloaded / expected)
                    else:
                        LOG.info("  %s: %s", dest.name, human_bytes(downloaded))
                    last_log = time.monotonic()

    if part.stat().st_size < min_bytes:
        raise RuntimeError(f"Downloaded file is unexpectedly small: {part} ({part.stat().st_size} bytes)")
    os.replace(part, dest)
    LOG.info("saved %s (%s)", dest, human_bytes(dest.stat().st_size))
    return dest


def source_urls(match_id: int) -> dict[str, tuple[str, int]]:
    branch = CFG["downloads"]["github_branch"]
    repo = CFG["downloads"]["github_repo"]
    base_path = f"data/matches/{match_id}"
    raw = f"https://raw.githubusercontent.com/{repo}/{branch}/{base_path}"
    media = f"https://media.githubusercontent.com/media/{repo}/{branch}/{base_path}"
    hf_repo = CFG["downloads"]["pose_hf_repo"]
    return {
        "match": (f"{raw}/{match_id}_match.json", 1000),
        "tracking": (f"{media}/{match_id}_tracking_extrapolated.jsonl", 10_000_000),
        "dynamic_events": (f"{raw}/{match_id}_dynamic_events.csv", 10_000),
        "phases_of_play": (f"{raw}/{match_id}_phases_of_play.csv", 1_000),
        "bodypose": (f"https://huggingface.co/datasets/{hf_repo}/resolve/main/raw/{match_id}.jsonl.zip?download=true", 10_000_000),
    }


def download_match(match_id: int, include_pose: bool = True) -> dict[str, str]:
    raw_dir = ROOT / "data" / "raw" / str(match_id)
    raw_dir.mkdir(parents=True, exist_ok=True)
    urls = source_urls(match_id)
    targets = {
        "match": raw_dir / f"{match_id}_match.json",
        "tracking": raw_dir / f"{match_id}_tracking_extrapolated.jsonl",
        "dynamic_events": raw_dir / f"{match_id}_dynamic_events.csv",
        "phases_of_play": raw_dir / f"{match_id}_phases_of_play.csv",
        "bodypose": raw_dir / f"{match_id}_bodypose.jsonl.zip",
    }
    result: dict[str, str] = {}
    timeout = int(CFG["downloads"].get("timeout_seconds", 60))
    for kind in ("match", "tracking", "dynamic_events", "phases_of_play", "bodypose"):
        if kind == "bodypose" and not include_pose:
            continue
        url, minimum = urls[kind]
        path = download_file(url, targets[kind], min_bytes=minimum, timeout=timeout)
        if kind == "tracking":
            # Guard against accidentally receiving the tiny Git LFS pointer.
            with path.open("rb") as fh:
                prefix = fh.read(128)
            if prefix.startswith(b"version https://git-lfs.github.com"):
                path.unlink(missing_ok=True)
                raise RuntimeError(
                    "GitHub returned a Git LFS pointer instead of tracking data. "
                    "The downloader uses media.githubusercontent.com specifically to avoid this; "
                    "retry later or install git-lfs and clone SkillCorner/opendata manually."
                )
        result[kind] = str(path)

    manifest = {
        "match_id": match_id,
        "downloaded_at_unix": int(time.time()),
        "sources": {k: urls[k][0] for k in result},
        "files": {
            k: {
                "path": result[k],
                "bytes": Path(result[k]).stat().st_size,
                "sha256": sha256_file(Path(result[k])) if k in {"match", "dynamic_events", "phases_of_play"} else None,
            }
            for k in result
        },
    }
    with (raw_dir / "download_manifest.json").open("w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2)
    return result


def main(argv: Iterable[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Download official SkillCorner Analytics Cup source data.")
    parser.add_argument("--matches", nargs="+", type=int, default=CFG["matches"])
    parser.add_argument("--no-pose", action="store_true", help="Skip the large Hugging Face pose archives.")
    args = parser.parse_args(argv)
    for match_id in args.matches:
        LOG.info("=== downloading match %s ===", match_id)
        download_match(match_id, include_pose=not args.no_pose)
    LOG.info("all requested downloads are available")


if __name__ == "__main__":
    main()
