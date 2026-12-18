"""Release-readiness checks that can be automated (docs/development.md "Final safety audit").

    python tools/release_check.py                                  # repository + history checks
    python tools/release_check.py --competition-readme PATH        # also check README limits

Checks:
* current tree: repo hygiene gate (no data, oversized files or secrets);
* full Git history: no blob on a reserved data path, no SkillCorner source file name,
  no data-like blob over 1 MB, no blob over 5 MB, and no secret pattern in any text blob
  (history rewrites are a human decision, so this only reports);
* LICENSE.md present; every requirements*.txt line pinned with `==`;
* optional competition README: at most 1000 words and at most 2 figures/tables.
Human-only checklist items (region, eligibility, public visibility, tags, pitch video,
licence review, rules on submission day) are listed in docs/development.md.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import repo_hygiene as hygiene  # noqa: E402
from check_commits import commits  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
MAX_WORDS = 1000
MAX_FIGURES_TABLES = 2


def history_blobs(root: Path = ROOT) -> list[tuple[str, int, str]]:
    """(object id, size, path) for every blob reachable from any ref."""
    objects = subprocess.run(
        ["git", "-C", str(root), "rev-list", "--objects", "--all"], capture_output=True, text=True, check=True
    ).stdout
    batch = subprocess.run(
        ["git", "-C", str(root), "cat-file", "--batch-check=%(objecttype) %(objectname) %(objectsize) %(rest)"],
        input=objects,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    blobs = []
    for line in batch.splitlines():
        parts = line.split(" ", 3)
        if len(parts) == 4 and parts[0] == "blob":
            blobs.append((parts[1], int(parts[2]), parts[3]))
    return blobs


def history_violations(root: Path = ROOT) -> list[str]:
    """Data paths, source file names, large blobs or secrets anywhere in the Git history."""
    found = []
    for oid, size, rel in history_blobs(root):
        name = Path(rel).name
        if rel.startswith(hygiene.FORBIDDEN_PREFIXES) and name not in hygiene.ALLOWED_PLACEHOLDERS:
            found.append(f"history {rel} ({oid[:10]}): reserved data path")
        if hygiene.RAW_NAME.search(name):
            found.append(f"history {rel} ({oid[:10]}): SkillCorner source file name")
        if rel.endswith(hygiene.DATA_SUFFIXES) and size > hygiene.MAX_DATA_BYTES:
            found.append(f"history {rel} ({oid[:10]}): data-like blob of {size:,} bytes")
        elif size > hygiene.MAX_MEDIA_BYTES.get(rel, hygiene.MAX_ANY_BYTES):
            found.append(f"history {rel} ({oid[:10]}): blob of {size:,} bytes")
        if rel.endswith(hygiene.TEXT_SUFFIXES) and size <= hygiene.MAX_ANY_BYTES:
            text = subprocess.run(
                ["git", "-C", str(root), "cat-file", "blob", oid], capture_output=True, check=True
            ).stdout
            decoded = text.decode("utf-8", errors="ignore")
            found.extend(f"history {oid[:10]}: possible {label}" for label in hygiene.private_path_findings(decoded))
            for label, pattern in hygiene.SECRETS.items():
                if pattern.search(decoded):
                    found.append(f"history {rel} ({oid[:10]}): possible {label}")
    for sha, _, message in commits("--all", root):
        found.extend(f"history commit {sha}: possible {label}" for label in hygiene.private_path_findings(message))
    return sorted(set(found))


def unpinned_requirements(root: Path = ROOT) -> list[str]:
    """Requirement lines that are not pinned with `==`."""
    found = []
    for req in sorted(root.glob("requirements*.txt")):
        for number, line in enumerate(req.read_text(encoding="utf-8").splitlines(), 1):
            spec = line.split("#", 1)[0].strip()
            if spec and not spec.startswith("-") and "==" not in spec:
                found.append(f"{req.name}:{number}: '{spec}' is not pinned with ==")
    return found


def readme_limits(text: str) -> dict:
    """Word count (prose and table cells, without code blocks/HTML comments) and figure/table count."""
    body = re.sub(r"```.*?```", " ", text, flags=re.DOTALL)
    body = re.sub(r"<!--.*?-->", " ", body, flags=re.DOTALL)
    figures = len(re.findall(r"!\[[^\]]*\]\([^)]*\)|<img\b", body))
    tables = len(re.findall(r"^(?=.*-{3,})(?=.*\|)[\s|:\-]+$", body, flags=re.MULTILINE))  # one separator row per table
    prose = re.sub(r"\]\([^)]*\)", "] ", body)  # link/image targets are not words
    words = len(re.findall(r"[A-Za-z0-9][A-Za-z0-9'’.\-/%]*", prose))
    return {
        "words": words,
        "tables": tables,
        "figures": figures,
        "ok": words <= MAX_WORDS and tables + figures <= MAX_FIGURES_TABLES,
    }


def main(argv: list[str] | None = None) -> int:
    """Command-line entry point: clean tree, history, licence and pins (plus the competition README with a flag)."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--competition-readme", type=Path)
    args = parser.parse_args(argv)
    problems = [f"tree {item}" for item in hygiene.violations(hygiene.tracked_files())]
    problems += history_violations()
    if not (ROOT / "LICENSE.md").is_file():
        problems.append("LICENSE.md missing")
    problems += unpinned_requirements()
    if args.competition_readme:
        limits = readme_limits(args.competition_readme.read_text(encoding="utf-8"))
        status = "OK" if limits["ok"] else "FAIL"
        print(
            f"[{status}] competition README: {limits['words']} words (max {MAX_WORDS}), "
            f"{limits['tables']} tables + {limits['figures']} figures (max {MAX_FIGURES_TABLES})"
        )
        if not limits["ok"]:
            problems.append("competition README exceeds the limits")
    for problem in problems:
        print(f"[FAIL] {problem}")
    if not problems:
        print("[OK] release checks: clean tree and history, licence present, requirements pinned")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
