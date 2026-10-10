"""Build post-match analyst reports (P7-01, post_match_report_v1).

    python scripts/build_reports.py                  # all configured matches
    python scripts/build_reports.py --match 1925299

Writes `artifacts/reports/<match_id>/post_match_report.{json,md}`. Requires the derived
tables (`python scripts/materialize_features.py`); missing pieces are reported as
unavailable sections, never filled. Claim policy: docs/spec/27_ANALYTICAL_REPORTING.md.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import duckdb

from common import ROOT, settings

from app import reports

CFG = settings()


def main(argv: list[str] | None = None) -> int:
    """Command-line entry point: build the post-match report (JSON and Markdown) of each match."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--database", type=Path, default=ROOT / CFG["database"])
    parser.add_argument("--match", type=int, action="append")
    parser.add_argument("--out", type=Path, default=ROOT / "artifacts" / "reports")
    args = parser.parse_args(argv)
    if not args.database.exists():
        print(f"[FAIL] processed store not found: {args.database}")
        return 1
    from app.experiment import git_state

    code_state = git_state(ROOT)  # captured once, before any report file is written
    with duckdb.connect(str(args.database), read_only=True) as con:
        for match_id in args.match or CFG["matches"]:
            try:
                report = reports.match_report(con, match_id, CFG, ROOT, code_state=code_state)
            except KeyError as exc:
                print(f"[FAIL] {exc}")
                return 1
            folder = args.out / str(match_id)
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "post_match_report.json").write_text(
                json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8"
            )
            (folder / "post_match_report.md").write_text(reports.render_markdown(report), encoding="utf-8")
            cases = report["case_studies"]
            print(
                f"[OK] {match_id}: {folder.relative_to(ROOT) if folder.is_relative_to(ROOT) else folder} "
                f"(case studies: {cases['status']}"
                f"{', eligible ' + str(cases['n_eligible']) if 'n_eligible' in cases else ''})"
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())
