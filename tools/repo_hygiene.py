"""Repository hygiene gate (P6): no source data, large data files or secrets in Git.

    python tools/repo_hygiene.py          # checks files tracked by git
Exit status 1 with one line per violation.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN_PREFIXES = ("data/raw/", "data/processed/", "data/cache/", "Players/", "Club Logos/")
ALLOWED_PLACEHOLDERS = {".gitkeep", "README.md"}
DATA_SUFFIXES = (".jsonl", ".zip", ".gz", ".duckdb", ".parquet", ".csv", ".tsv", ".wal")
MAX_DATA_BYTES = 1_000_000
MAX_ANY_BYTES = 5_000_000
# The one published video may be larger: the film page serves it from the same origin.
MAX_MEDIA_BYTES = {"web/film/pose2pitch-film.mp4": 25_000_000}
RAW_NAME = re.compile(
    r"\d{7}_(tracking_extrapolated\.jsonl|dynamic_events\.csv|phases_of_play\.csv|match\.json|bodypose\.jsonl\.zip)$"
)
SECRETS = {
    "hugging face token": re.compile(r"\bhf_[A-Za-z0-9]{30,}\b"),
    "github token": re.compile(r"\b(ghp|gho|ghs|ghu)_[A-Za-z0-9]{30,}\b"),
    "aws access key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
}
TEXT_SUFFIXES = (
    ".py",
    ".js",
    ".json",
    ".md",
    ".html",
    ".css",
    ".txt",
    ".yml",
    ".yaml",
    ".toml",
    ".bat",
    ".cfg",
    ".ini",
)

# Catch hard-coded workstation paths without flagging repo-relative paths or URLs.
_LOCAL_PATHS = {
    "absolute Windows drive path": re.compile(r"(?<![\w/:])[A-Za-z]:[\\/]+(?=[^\s\\/])"),
    "workstation home path": re.compile(r"(?<![\w/])/(?:Users|home)/[^/\s<>]+/", re.IGNORECASE),
}


def private_path_findings(text: str) -> list[str]:
    """Return labels only; never print values from a private path."""
    return [label for label, pattern in _LOCAL_PATHS.items() if pattern.search(text)]


def tracked_files(root: Path = ROOT) -> list[str]:
    """Every tracked file path."""
    out = subprocess.run(["git", "-C", str(root), "ls-files", "-z"], capture_output=True, check=True).stdout
    return [p for p in out.decode("utf-8").split("\0") if p]


def violations(files: list[str], root: Path = ROOT) -> list[str]:
    """Tracked files on reserved data paths, named like SkillCorner sources, oversized or containing secrets."""
    found = []
    for rel in files:
        path = root / rel
        name = Path(rel).name
        if rel.lower().endswith((".p2p", ".p2p.part")) or rel.startswith("portal-dist/"):
            found.append(f"{rel}: portal output and private match packages must stay outside Git")
        if rel.startswith(FORBIDDEN_PREFIXES) and name not in ALLOWED_PLACEHOLDERS:
            found.append(f"{rel}: path is reserved for local data")
        if RAW_NAME.search(name):
            found.append(f"{rel}: looks like a SkillCorner source file")
        if not path.is_file():
            continue
        size = path.stat().st_size
        if rel.endswith(DATA_SUFFIXES) and size > MAX_DATA_BYTES:
            found.append(f"{rel}: data-like file of {size:,} bytes exceeds {MAX_DATA_BYTES:,}")
        elif size > MAX_MEDIA_BYTES.get(rel, MAX_ANY_BYTES):
            limit = MAX_MEDIA_BYTES.get(rel, MAX_ANY_BYTES)
            found.append(f"{rel}: {size:,} bytes exceeds {limit:,}")
        if rel.endswith(TEXT_SUFFIXES) and size <= MAX_ANY_BYTES:
            text = path.read_text(encoding="utf-8", errors="ignore")
            found.extend(f"{rel}: possible {label}" for label in private_path_findings(text))
            for label, pattern in SECRETS.items():
                if pattern.search(text):
                    found.append(f"{rel}: possible {label}")
    return found


def main() -> int:
    """Command-line entry point; exit status 1 if any violation is found."""
    argparse.ArgumentParser(description=__doc__.strip().splitlines()[0]).parse_args()
    found = violations(tracked_files())
    for item in found:
        print(f"[FAIL] {item}")
    if not found:
        print("[OK] repository hygiene: no tracked data, oversized files or secrets")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
