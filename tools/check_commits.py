"""Check the commit messages of a pull request against the policy in docs/spec/25_GIT_AND_RELEASE_WORKFLOW.md.

    python tools/check_commits.py                          # commits on HEAD that are not on origin/main
    python tools/check_commits.py --range origin/main..HEAD

Rules for every non-merge commit in the range: a non-empty subject of at most 72
characters, and no `fixup!`, `squash!` or `WIP` subject (fold those in before merging;
pull requests are merged with a merge commit, so they would land on main as they are).
All commit messages, including merges, are checked for workstation paths.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

from repo_hygiene import private_path_findings

ROOT = Path(__file__).resolve().parents[1]
MAX_SUBJECT = 72
_UNFINISHED = re.compile(r"^(fixup!|squash!|amend!|wip\b)", re.IGNORECASE)


def commits(rev_range: str, root: Path = ROOT) -> list[tuple[str, int, str]]:
    """(short hash, parent count, full message) of each commit, oldest first."""
    out = subprocess.run(
        ["git", "-C", str(root), "log", "-z", "--reverse", "--format=%h%x00%p%x00%B", rev_range],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    rows = []
    fields = out.removesuffix("\x00").split("\x00") if out else []
    for i in range(0, len(fields), 3):
        sha, parents, message = fields[i : i + 3]
        rows.append((sha, len(parents.split()), message))
    return rows


def problems(rows: list[tuple[str, int, str]]) -> list[str]:
    """Policy violations, one message per offending commit."""
    found = []
    for sha, parents, message in rows:
        found.extend(f"{sha}: possible {label} in commit message" for label in private_path_findings(message))
        subject = message.splitlines()[0] if message.splitlines() else ""
        if parents > 1:
            continue
        if not subject.strip():
            found.append(f"{sha}: empty subject")
        elif len(subject) > MAX_SUBJECT:
            found.append(f"{sha}: subject is {len(subject)} characters (max {MAX_SUBJECT})")
        if _UNFINISHED.match(subject):
            found.append(f"{sha}: unfinished commit ({subject.split()[0]}); fold it in before merging")
    return found


def main(argv: list[str] | None = None) -> int:
    """Command-line entry point: print each violation; exit status 1 if there are any."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--range", default="origin/main..HEAD", help="git revision range (default: origin/main..HEAD)")
    args = parser.parse_args(argv)
    rows = commits(args.range)
    found = problems(rows)
    for problem in found:
        print(f"[FAIL] {problem}")
    if not found:
        print(f"[OK] {len(rows)} commit(s) in {args.range} follow the commit message policy")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
