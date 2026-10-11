"""Print the CHANGELOG.md section of one release, for the release workflow's notes.

    python tools/release_notes.py v1.0.0 > notes.md

The section is the text under the heading `## [v1.0.0]` (optionally followed by a date)
up to the next `## ` heading. A tag without a section is an error: update the changelog
before tagging (docs/spec/25_GIT_AND_RELEASE_WORKFLOW.md).
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def section(changelog: str, version: str) -> str | None:
    """Body of the changelog section for `version` (with or without a leading `v`), or `None`."""
    bare = version.removeprefix("v")
    heading = re.compile(rf"^## \[v?{re.escape(bare)}\](?:\s.*)?$")
    lines = changelog.splitlines()
    for i, line in enumerate(lines):
        if heading.match(line.strip()):
            body = []
            for following in lines[i + 1 :]:
                if following.startswith("## "):
                    break
                body.append(following)
            return "\n".join(body).strip() or None
    return None


def main(argv: list[str] | None = None) -> int:
    """Command-line entry point: print the section, or fail when the changelog has none."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("version", help="release tag, e.g. v1.0.0")
    parser.add_argument("--changelog", type=Path, default=ROOT / "CHANGELOG.md")
    args = parser.parse_args(argv)
    notes = section(args.changelog.read_text(encoding="utf-8"), args.version)
    if notes is None:
        print(f"[FAIL] {args.changelog.name} has no '## [{args.version}]' section with content", file=sys.stderr)
        return 1
    print(notes)
    return 0


if __name__ == "__main__":
    sys.exit(main())
