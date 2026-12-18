"""Materialize versioned derived tables into the processed store (derived_v1).

    python scripts/pipeline/materialize_features.py                      # all tables, all configured matches
    python scripts/pipeline/materialize_features.py --match 1925299 --tables pose_features_25hz
    python scripts/pipeline/materialize_features.py --replace            # rebuild entries whose inputs changed
    python scripts/pipeline/materialize_features.py --force              # rebuild everything (refresh code lineage)
    python scripts/pipeline/materialize_features.py --export-parquet     # also write data/processed/derived/...

Idempotent: unchanged inputs are reported `up_to_date`. If a stored (table, match,
version) was built from different inputs, the command fails with a clear message
unless `--replace` is given. Exit status 1 on any failure or integrity problem.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import duckdb


sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repository root, for pose2pitch
from pose2pitch.cli import ROOT, settings

from pose2pitch.data import derived_store

CFG = settings()


def main(argv: list[str] | None = None) -> int:
    """Command-line entry point: materialize the selected derived tables for the matches, with lineage."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--database", type=Path, default=ROOT / CFG["database"])
    parser.add_argument("--match", type=int, action="append", help="Match ID (repeatable); default: all configured")
    parser.add_argument("--tables", nargs="+", choices=sorted(derived_store.TABLES), default=list(derived_store.TABLES))
    parser.add_argument("--replace", action="store_true", help="Rebuild entries whose inputs or parameters changed")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Rebuild up-to-date entries too (same inputs), e.g. to record lineage from a clean commit",
    )
    parser.add_argument(
        "--export-parquet", action="store_true", help="Also export Parquet datasets with lineage sidecars"
    )
    parser.add_argument("--parquet-root", type=Path, default=ROOT / "data" / "processed" / "derived")
    args = parser.parse_args(argv)

    if not args.database.exists():
        print(f"[FAIL] processed store not found: {args.database} (run scripts/pipeline/process_data.py first)")
        return 1
    matches = args.match or CFG["matches"]
    failures = 0
    try:
        con = duckdb.connect(str(args.database))
    except duckdb.IOException as exc:
        print(
            f"[FAIL] cannot open the store for writing ({exc.__class__.__name__}): it is probably open in another "
            "process such as the dashboard server; stop it and retry"
        )
        return 1
    with con:
        stored = {r[0] for r in con.execute("SELECT match_id FROM matches").fetchall()}
        for match_id in matches:
            if match_id not in stored:
                print(f"[FAIL] match {match_id} is not in the store")
                failures += 1
                continue
            for table in args.tables:
                started = time.perf_counter()
                try:
                    result = derived_store.materialize(
                        con, table, match_id, replace=args.replace, root=ROOT, force=args.force
                    )
                except derived_store.VersionConflict as exc:
                    print(f"[FAIL] {exc}")
                    failures += 1
                    continue
                spec = derived_store.TABLES[table]
                print(
                    f"[{result['status'].upper()}] {table} {spec.metric_version} match={match_id} "
                    f"rows={result['rows']:,} ({time.perf_counter() - started:.1f} s)"
                )
                if args.export_parquet and result["status"] != "skipped_no_input":
                    path = derived_store.export_parquet(con, table, match_id, args.parquet_root)
                    print(f"       -> {path.relative_to(ROOT) if path.is_relative_to(ROOT) else path}")
        problems = derived_store.integrity_problems(con)
    for problem in problems:
        print(f"[FAIL] {problem}")
    return 1 if failures or problems else 0


if __name__ == "__main__":
    sys.exit(main())
