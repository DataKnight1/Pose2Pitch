"""Documentation checks: local Markdown links, repository path references and docs structure.

    python tools/check_docs.py

1. **Links.** Every relative Markdown link or image in a tracked `.md` file must resolve
   to a tracked file or directory; a `#fragment` into a Markdown file must match one of
   its headings (GitHub slug rules).
2. **Path references.** Repository paths quoted in backticks in current documents, and
   `docs/...` paths quoted in code, must exist. Historical records keep the paths that
   were true when they were written and are skipped (`HISTORICAL`).
3. **Structure.** The authoritative hierarchy exists (AGENTS.md); `docs/` holds only the
   central index, the status page and the section folders; every document under `docs/`
   is reachable from `docs/README.md`; numbered specs and ADRs follow their naming
   rules and every ADR is in the ADR index.

Task evidence paths are validated by `tools/task_register.py check`.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import unicodedata
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]

HIERARCHY = (
    "AGENTS.md",
    "docs/development/AGENT_WORKFLOW.md",
    "delivery/tasks.json",
    "delivery/EXECUTION_RECORD.md",
    "tools/task_register.py",
)
DOCS_SECTIONS = {"spec", "product", "data", "architecture", "research", "development", "release", "archive"}
DOCS_ROOT_FILES = {"README.md", "IMPLEMENTATION_STATUS.md"}
# Dated records: they cite the paths that existed when they were written. Their Markdown
# links are still checked; their backticked paths are not.
HISTORICAL = (
    "delivery/EXECUTION_RECORD.md",
    "docs/archive/",
    "docs/architecture/ARCHITECTURE_AUDIT.md",
    "docs/development/BASELINE_REPORT.md",
    "docs/development/REPOSITORY_CONSOLIDATION.md",
    "docs/development/FILE_INVENTORY_2026-10-10.md",
    "docs/data/SKILLCORNER_DATA_AUDIT.md",
    "docs/product/UX_AUDIT.md",
    "experiments/",
)
# Files whose quoted paths are fixtures, not references.
NOT_REFERENCES = ("tests/test_check_docs.py",)
PATH_ROOTS = (
    "app/",
    "web/",
    "scripts/",
    "tools/",
    "tests/",
    "docs/",
    "delivery/",
    "experiments/",
    "artifacts/",
    "config/",
    ".github/",
)
PATH_TOKEN = re.compile(r"`([A-Za-z0-9_.\-/]+\.(?:md|py|js|json|css|html|yml|txt|bat|toml|png))`")
CODE_DOC_PATH = re.compile(r"(?<![\w/.-])(docs/[A-Za-z0-9_.\-/]+\.md)")
# Absolute links to files of this repository on GitHub (the only way a wiki page can link to one).
REPO_URL = "https://github.com/DataKnight1/Pose2Pitch"
REPO_FILE_LINK = re.compile(re.escape(REPO_URL) + r"/(?:blob|tree)/main/([^#?]+)")
LINK = re.compile(r"!?\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
FENCE = re.compile(r"^(```|~~~)")


def tracked(root: Path = ROOT) -> list[str]:
    """Tracked files that exist in the working tree."""
    out = subprocess.run(["git", "-C", str(root), "ls-files"], capture_output=True, text=True, check=True).stdout
    return [line for line in out.splitlines() if (root / line).exists()]


def _prose(text: str) -> str:
    """Markdown without fenced code blocks (examples there are not links)."""
    keep, fenced = [], False
    for line in text.splitlines():
        if FENCE.match(line.strip()):
            fenced = not fenced
            continue
        keep.append("" if fenced else line)
    return "\n".join(keep)


def slug(heading: str) -> str:
    """GitHub-style anchor for a heading."""
    text = re.sub(r"`|\*\*|__|\[([^\]]*)\]\([^)]*\)", lambda m: m.group(1) or "", heading.strip().lower())
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"[^\w\- ]", "", text, flags=re.UNICODE)
    return text.replace(" ", "-")


def anchors(text: str) -> set[str]:
    """GitHub anchors of every heading in a Markdown text (duplicates numbered `-1`, `-2`, ...)."""
    found: set[str] = set()
    seen: dict[str, int] = {}
    for line in _prose(text).splitlines():
        m = re.match(r"^#{1,6}\s+(.*?)\s*#*\s*$", line)
        if not m:
            continue
        base = slug(m.group(1))
        n = seen.get(base, 0)
        found.add(base if n == 0 else f"{base}-{n}")
        seen[base] = n + 1
    return found


def check_links(files: list[str], root: Path = ROOT) -> list[str]:
    """Broken links and missing anchors in every tracked Markdown file, wiki page links included."""
    known = set(files)
    dirs = {str(PurePosixPath(f).parent) for f in files}
    dirs |= {str(p) for f in files for p in PurePosixPath(f).parents}
    problems = []
    for rel in (f for f in files if f.endswith(".md")):
        text = (root / rel).read_text(encoding="utf-8")
        for target in LINK.findall(_prose(text)):
            repo_file = REPO_FILE_LINK.match(target)
            if repo_file:
                path = repo_file.group(1).rstrip("/")
                if path not in known and path not in dirs:
                    problems.append(f"{rel}: link to a missing repository path -> {target}")
                continue
            if re.match(r"^[a-z][a-z0-9+.-]*:", target) or target.startswith("//"):
                continue
            if rel.startswith("wiki/"):
                problems += _wiki_link_problems(rel, target, known)
                continue
            path_part, _, fragment = target.partition("#")
            path_part = path_part.split("?")[0]
            if not path_part:
                dest = rel
            else:
                joined = PurePosixPath(rel).parent / path_part
                parts: list[str] = []
                for part in joined.parts:
                    if part == "..":
                        if not parts:
                            parts = ["<outside>"]
                            break
                        parts.pop()
                    elif part != ".":
                        parts.append(part)
                dest = "/".join(parts).rstrip("/")
            if dest not in known and dest not in dirs:
                problems.append(f"{rel}: broken link -> {target}")
                continue
            if fragment and dest.endswith(".md") and dest in known:
                if fragment not in anchors((root / dest).read_text(encoding="utf-8")):
                    problems.append(f"{rel}: missing anchor -> {target}")
    return problems


def _wiki_link_problems(rel: str, target: str, known: set[str]) -> list[str]:
    """Problems with a relative link in a wiki page: pages link to pages by name, to files by absolute URL."""
    page = target.partition("#")[0]
    if not page:
        return []
    if "/" in page or "." in page:
        return [f"{rel}: wiki pages link to repository files by absolute {REPO_URL} URL -> {target}"]
    if f"wiki/{page}.md" not in known:
        return [f"{rel}: broken wiki page link -> {target}"]
    return []


def _historical(rel: str) -> bool:
    """True for a dated record whose quoted paths are not checked."""
    return any(rel == h or (h.endswith("/") and rel.startswith(h)) for h in HISTORICAL)


def _ignored(paths: set[str], root: Path) -> set[str]:
    """Paths Git ignores: local or generated files (optional assets, stores) that docs may name."""
    if not paths:
        return set()
    out = subprocess.run(
        ["git", "-C", str(root), "check-ignore", "--no-index", "--stdin"],
        input="\n".join(sorted(paths)),
        capture_output=True,
        text=True,
        check=False,
    ).stdout
    return set(out.splitlines())


def check_paths(files: list[str], root: Path = ROOT) -> list[str]:
    """Quoted repository paths in current documents (and `docs/` paths in code) that do not exist."""
    known = set(files)
    found: list[tuple[str, str]] = []
    for rel in files:
        if _historical(rel) or rel in NOT_REFERENCES:
            continue
        if rel.endswith(".md"):
            text = _prose((root / rel).read_text(encoding="utf-8"))
            tokens = [t for t in PATH_TOKEN.findall(text) if t.startswith(PATH_ROOTS) or "/" not in t and t in known]
        elif rel.endswith((".py", ".js")) and not rel.startswith(("web/js/vendor/", "tests/fixtures/")):
            tokens = CODE_DOC_PATH.findall((root / rel).read_text(encoding="utf-8"))
        else:
            continue
        found += [(rel, token) for token in tokens if token not in known]
    ignored = _ignored({token for _, token in found}, root)
    return [f"{rel}: stale path reference `{token}`" for rel, token in found if token not in ignored]


def check_structure(files: list[str], root: Path = ROOT) -> list[str]:
    """Hierarchy files, docs section layout, spec and ADR naming, index completeness and ADR index."""
    known = set(files)
    problems = [f"authoritative hierarchy file missing: {p}" for p in HIERARCHY if p not in known]
    for rel in files:
        parts = PurePosixPath(rel).parts
        if parts[0] != "docs":
            continue
        if len(parts) == 2 and parts[1] not in DOCS_ROOT_FILES:
            problems.append(f"{rel}: documents belong in a docs/ section folder ({', '.join(sorted(DOCS_SECTIONS))})")
        if len(parts) > 2 and parts[1] not in DOCS_SECTIONS:
            problems.append(f"{rel}: unknown docs section '{parts[1]}'")
        if (
            len(parts) == 3
            and parts[1] == "spec"
            and rel.endswith(".md")
            and not re.match(r"^\d{2}_[A-Z0-9_]+\.md$", parts[2])
        ):
            problems.append(f"{rel}: specification files are named NN_UPPER_SNAKE.md")
        if (
            len(parts) == 4
            and parts[1:3] == ("spec", "adr")
            and parts[3] != "README.md"
            and not re.match(r"^\d{4}-[a-z0-9-]+\.md$", parts[3])
        ):
            problems.append(f"{rel}: ADR files are named NNNN-kebab-title.md")
    index = root / "docs" / "README.md"
    if "docs/README.md" not in known:
        problems.append("docs/README.md (central documentation index) is missing")
    else:
        linked = set()
        for target in LINK.findall(_prose(index.read_text(encoding="utf-8"))):
            if not re.match(r"^[a-z][a-z0-9+.-]*:", target):
                linked.add((PurePosixPath("docs") / target.partition("#")[0]).as_posix())
        for rel in files:
            if rel.startswith("docs/") and rel.endswith(".md") and rel != "docs/README.md":
                normalized = str(PurePosixPath(rel))
                if normalized not in {str(PurePosixPath(*_norm(p))) for p in linked}:
                    problems.append(f"{rel}: not linked from docs/README.md")
    adr_index = root / "docs" / "spec" / "adr" / "README.md"
    if adr_index.exists():
        text = adr_index.read_text(encoding="utf-8")
        for rel in files:
            m = re.match(r"^docs/spec/adr/(\d{4})-", rel)
            if m and f"| {m.group(1)} |" not in text:
                problems.append(f"{rel}: missing from the ADR index (docs/spec/adr/README.md)")
    return problems


def _norm(path: str) -> list[str]:
    """Normalize a relative path (resolve `.` and `..`) into its parts."""
    parts: list[str] = []
    for part in PurePosixPath(path).parts:
        if part == "..":
            if parts:
                parts.pop()
        elif part != ".":
            parts.append(part)
    return parts or ["."]


def problems(root: Path = ROOT) -> list[str]:
    """All documentation problems in the repository at `root`."""
    files = tracked(root)
    return check_links(files, root) + check_paths(files, root) + check_structure(files, root)


def main() -> int:
    """Command-line entry point; exit status 1 if any problem is found."""
    argparse.ArgumentParser(description=__doc__.strip().splitlines()[0]).parse_args()
    found = problems()
    for item in found:
        print(f"[FAIL] {item}")
    if not found:
        print("[OK] documentation: links, path references and structure")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
