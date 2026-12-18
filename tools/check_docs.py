"""Documentation checks: local Markdown links, backticked repository paths and the docs index.

    python tools/check_docs.py

1. **Links.** Every relative Markdown link or image in a tracked `.md` file must resolve
   to a tracked file or directory; a `#fragment` into a Markdown file must match one of
   its headings (GitHub slug rules). Absolute links to this repository's files on GitHub
   must name a tracked path.
2. **Paths.** Repository paths quoted in backticks in a tracked `.md` file must exist,
   unless they are generated (`outputs/`, `data/`) or are placeholders.
3. **Index.** Every Markdown page under `docs/` is linked from `docs/README.md`.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import unicodedata
from pathlib import Path, PurePosixPath

ROOT: Path = Path(__file__).resolve().parents[1]
REPO_URL: str = "https://github.com/DataKnight1/Pose2Pitch"
REPO_FILE_LINK: re.Pattern[str] = re.compile(re.escape(REPO_URL) + r"/(?:blob|tree)/main/([^#?]+)")
LINK: re.Pattern[str] = re.compile(r"!?\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
FENCE: re.Pattern[str] = re.compile(r"^(```|~~~)")
PATH_ROOTS: tuple[str, ...] = ("pose2pitch/", "web/", "scripts/", "tools/", "tests/", "docs/", "config/", ".github/")
PATH_TOKEN: re.Pattern[str] = re.compile(r"`([A-Za-z0-9_.\-/]+\.(?:md|py|js|json|css|html|yml|txt|bat|toml|png|ini))`")


def tracked(root: Path = ROOT) -> list[str]:
    """Tracked files that exist in the working tree."""
    out: str = subprocess.run(["git", "-C", str(root), "ls-files"], capture_output=True, text=True, check=True).stdout
    return [line for line in out.splitlines() if (root / line).exists()]


def _prose(text: str) -> str:
    """Markdown without fenced code blocks (examples there are not links)."""
    keep: list[str] = []
    fenced: bool = False
    for line in text.splitlines():
        if FENCE.match(line.strip()):
            fenced = not fenced
            continue
        keep.append("" if fenced else line)
    return "\n".join(keep)


def slug(heading: str) -> str:
    """GitHub-style anchor for a heading."""
    text: str = re.sub(r"`|\*\*|__|\[([^\]]*)\]\([^)]*\)", lambda m: m.group(1) or "", heading.strip().lower())
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"[^\w\- ]", "", text, flags=re.UNICODE)
    return text.replace(" ", "-")


def anchors(text: str) -> set[str]:
    """GitHub anchors of every heading in a Markdown text (duplicates numbered `-1`, `-2`, ...)."""
    found: set[str] = set()
    seen: dict[str, int] = {}
    for line in _prose(text).splitlines():
        match: re.Match[str] | None = re.match(r"^#{1,6}\s+(.*?)\s*#*\s*$", line)
        if not match:
            continue
        base: str = slug(match.group(1))
        count: int = seen.get(base, 0)
        found.add(base if count == 0 else f"{base}-{count}")
        seen[base] = count + 1
    return found


def _resolve(rel: str, path_part: str) -> str:
    """Repository path of a relative link from `rel`, or `<outside>` when it leaves the repository."""
    parts: list[str] = []
    for part in (PurePosixPath(rel).parent / path_part).parts:
        if part == "..":
            if not parts:
                return "<outside>"
            parts.pop()
        elif part != ".":
            parts.append(part)
    return "/".join(parts).rstrip("/")


def check_links(files: list[str], root: Path = ROOT) -> list[str]:
    """Broken links and missing anchors in every tracked Markdown file."""
    known: set[str] = set(files)
    dirs: set[str] = {str(p) for f in files for p in PurePosixPath(f).parents}
    found: list[str] = []
    for rel in (f for f in files if f.endswith(".md")):
        text: str = (root / rel).read_text(encoding="utf-8")
        for target in LINK.findall(_prose(text)):
            repo_file: re.Match[str] | None = REPO_FILE_LINK.match(target)
            if repo_file:
                path: str = repo_file.group(1).rstrip("/")
                if path not in known and path not in dirs:
                    found.append(f"{rel}: link to a missing repository path -> {target}")
                continue
            if re.match(r"^[a-z][a-z0-9+.-]*:", target) or target.startswith("//"):
                continue
            path_part, _, fragment = target.partition("#")
            dest: str = _resolve(rel, path_part.split("?")[0]) if path_part else rel
            if dest not in known and dest not in dirs:
                found.append(f"{rel}: broken link -> {target}")
                continue
            if fragment and dest.endswith(".md") and fragment not in anchors((root / dest).read_text(encoding="utf-8")):
                found.append(f"{rel}: missing anchor -> {target}")
    return found


def check_paths(files: list[str], root: Path = ROOT) -> list[str]:
    """Backticked repository paths in Markdown that do not exist."""
    known: set[str] = set(files)
    dirs: set[str] = {str(p) for f in files for p in PurePosixPath(f).parents}
    found: list[str] = []
    for rel in (f for f in files if f.endswith(".md")):
        for token in PATH_TOKEN.findall((root / rel).read_text(encoding="utf-8")):
            if token.startswith(PATH_ROOTS) and "<" not in token and token not in known and token not in dirs:
                found.append(f"{rel}: path does not exist -> {token}")
    return found


def check_index(files: list[str], root: Path = ROOT) -> list[str]:
    """Documentation pages that `docs/README.md` does not link."""
    index: Path = root / "docs" / "README.md"
    if not index.is_file():
        return ["docs/README.md is missing"]
    targets: list[str] = LINK.findall(_prose(index.read_text(encoding="utf-8")))
    linked: set[str] = {_resolve("docs/README.md", target.partition("#")[0]) for target in targets}
    pages: list[str] = [f for f in files if f.startswith("docs/") and f.endswith(".md") and f != "docs/README.md"]
    return [f"{page}: not linked from docs/README.md" for page in pages if page not in linked]


def problems(root: Path = ROOT) -> list[str]:
    """All documentation problems in the repository at `root`."""
    files: list[str] = tracked(root)
    return check_links(files, root) + check_paths(files, root) + check_index(files, root)


def main() -> int:
    """Command-line entry point; exit status 1 if any problem is found."""
    argparse.ArgumentParser(description=__doc__.strip().splitlines()[0]).parse_args()
    found: list[str] = problems()
    for item in found:
        print(f"[FAIL] {item}")
    if not found:
        print("[OK] documentation: links, paths and the docs index")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
