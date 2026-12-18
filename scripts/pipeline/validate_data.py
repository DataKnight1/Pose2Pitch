"""Validate a processed store against data contract v2 (docs/data.md).

Exit status 1 on any failed check. A match without the full verified pose archive is
a failure unless `--allow-partial-pose` is given, in which case it is reported as a
WARN and the store is explicitly labelled partial; it is never reported as complete.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

import duckdb


sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repository root, for pose2pitch
from pose2pitch.cli import ROOT, settings
from pose2pitch.data.pose_validation import validate_pose_identities

from pose2pitch.data import derived_store

CFG = settings()
DB = ROOT / CFG["database"]
REQUIRED = {
    "matches",
    "teams",
    "players",
    "tracking_players",
    "tracking_ball",
    "pose_metrics",
    "pose_skeletons",
    "pose_source_frames",
    "dynamic_events",
    "phases_of_play",
}


class Report:
    """Collects validation results and prints each one as `[OK]`, `[WARN]` or `[FAIL]`."""

    def __init__(self) -> None:
        """Start with no failures and no warnings."""
        self.failures: list[str] = []
        self.warnings: list[str] = []

    def ok(self, message: str) -> None:
        """Print a passed check."""
        print(f"[OK] {message}")

    def warn(self, message: str) -> None:
        """Record and print a warning (does not fail validation)."""
        self.warnings.append(message)
        print(f"[WARN] {message}")

    def fail(self, message: str) -> None:
        """Record and print a failed check."""
        self.failures.append(message)
        print(f"[FAIL] {message}")


def scalar(con: duckdb.DuckDBPyConnection, sql: str, params: list | None = None) -> Any:
    """First column of the first row of a query."""
    return con.execute(sql, params or []).fetchone()[0]


def pose_status(con: duckdb.DuckDBPyConnection, match_id: int, tables: set[str]) -> str:
    """Pose source ingested for a match: `full`, `sample`, `unavailable` or `unknown`."""
    if "source_files" not in tables:
        return "unknown"
    roles = {r[0] for r in con.execute("SELECT role FROM source_files WHERE match_id=?", [match_id]).fetchall()}
    return "full" if "bodypose" in roles else "sample" if "bodypose_sample" in roles else "unavailable"


def validate(database: Path, allow_partial_pose: bool = False) -> Report:
    """Check a processed store against data contract v2 and the derived-table lineage.

    A match without the full verified pose archive fails unless `allow_partial_pose`.
    """
    report = Report()
    if not database.exists():
        report.fail(f"Database does not exist: {database}")
        return report
    con = duckdb.connect(str(database), read_only=True)
    con.execute("SET memory_limit='1GB'")
    con.execute("SET threads=2")
    try:
        tables = {r[0] for r in con.execute("SHOW TABLES").fetchall()}
        missing = REQUIRED - tables
        if missing:
            report.fail(f"Missing tables: {sorted(missing)}")
            return report
        v2 = "source_files" in tables
        if not v2:
            report.warn(
                "store predates contract v2 (no source_files); rebuild with scripts/pipeline/process_data.py --force"
            )
        matches = con.execute("SELECT match_id, source_kind FROM matches ORDER BY match_id").fetchall()
        if {m[0] for m in matches} != set(CFG["matches"]):
            report.fail("The processed database must contain every configured match")
        for match_id, source in matches:
            if source != "skillcorner" or match_id not in CFG["matches"]:
                report.fail(f"Unsupported fixture {match_id} (source={source})")
                continue
            counts = {
                t: scalar(con, f"SELECT COUNT(*) FROM {t} WHERE match_id=?", [match_id])
                for t in (
                    "players",
                    "tracking_players",
                    "tracking_ball",
                    "pose_metrics",
                    "pose_skeletons",
                    "pose_source_frames",
                    "dynamic_events",
                    "phases_of_play",
                )
            }
            if not counts["tracking_players"] or not counts["tracking_ball"] or not counts["players"]:
                report.fail(f"{match_id}: missing essential tracking/player rows")
            # Contract v2 time invariants (docs/architecture.md).
            fabricated = scalar(
                con,
                "SELECT COUNT(*) FROM tracking_ball WHERE match_id=? AND period IS NULL AND timestamp_ms IS NOT NULL",
                [match_id],
            )
            if fabricated:
                report.fail(f"{match_id}: {fabricated} null-period tracking rows carry a fabricated timestamp")
            duplicate = scalar(
                con,
                """SELECT COUNT(*) FROM (SELECT period, timestamp_ms FROM tracking_ball
                WHERE match_id=? AND period IS NOT NULL GROUP BY ALL HAVING COUNT(*) > 1)""",
                [match_id],
            )
            if duplicate:
                report.fail(f"{match_id}: {duplicate} duplicated (period, timestamp_ms) ball frames")
            irregular = scalar(
                con,
                """SELECT COUNT(*) FROM (SELECT timestamp_ms - LAG(timestamp_ms)
                    OVER (PARTITION BY period ORDER BY frame) AS step
                FROM tracking_ball WHERE match_id=? AND period IS NOT NULL) WHERE step IS NOT NULL AND step <> 100""",
                [match_id],
            )
            if irregular:
                report.warn(f"{match_id}: {irregular} tracking steps differ from 100 ms within a period")
            overlap = scalar(
                con,
                """SELECT COUNT(*) FROM (SELECT timestamp_ms FROM tracking_ball WHERE match_id=? AND period IS NOT NULL
                GROUP BY timestamp_ms HAVING COUNT(DISTINCT period) > 1)""",
                [match_id],
            )
            if v2:
                no_period = scalar(
                    con, "SELECT COUNT(*) FROM dynamic_events WHERE match_id=? AND period IS NULL", [match_id]
                )
                if no_period:
                    report.fail(f"{match_id}: {no_period} dynamic events without period")
            leaked = scalar(
                con,
                """SELECT COUNT(*) FROM dynamic_events WHERE match_id=? AND event_type <> 'player_possession'
                AND (epv_total IS NOT NULL OR pressure IS NOT NULL)""",
                [match_id],
            )
            if leaked:
                report.fail(f"{match_id}: {leaked} non-possession events carry EPV/pressure values")
            status = pose_status(con, match_id, tables)
            if counts["pose_skeletons"]:
                try:
                    validate_pose_identities(con, match_id)
                except ValueError as exc:
                    report.fail(str(exc))
            bad_conf = scalar(
                con,
                "SELECT COUNT(*) FROM pose_metrics WHERE match_id=? AND (pose_confidence < 0 OR pose_confidence > 100)",
                [match_id],
            )
            if bad_conf:
                report.fail(f"{match_id}: {bad_conf} pose confidence values outside 0..100")
            if status == "full":
                if not (counts["pose_metrics"] and counts["pose_skeletons"] and counts["pose_source_frames"]):
                    report.fail(f"{match_id}: full pose archive recorded but pose tables are empty")
            elif status in ("sample", "unavailable", "unknown"):
                message = (
                    f"{match_id}: pose status '{status}' - full verified archive not ingested; "
                    "pose-dependent results for this match are partial or unavailable"
                )
                if status == "unknown" and counts["pose_skeletons"]:
                    report.ok(f"{match_id}: legacy store with pose rows (lineage unknown)")
                elif allow_partial_pose:
                    report.warn(message)
                else:
                    report.fail(message + " (pass --allow-partial-pose to accept explicitly)")
            report.ok(
                f"match={match_id} pose_status={status} players={counts['players']} "
                f"tracking={counts['tracking_players']:,} "
                f"ball={counts['tracking_ball']:,} pose={counts['pose_metrics']:,} "
                f"skeletons={counts['pose_skeletons']:,} "
                f"events={counts['dynamic_events']:,} phases={counts['phases_of_play']:,} "
                f"cross_period_clock_overlap={overlap:,}"
            )
        # Versioned derived tables: optional, but consistent when present.
        for problem in derived_store.integrity_problems(con):
            report.fail(f"derived: {problem}")
        for entry in derived_store.catalog(con):
            if entry["match_id"] in CFG["matches"]:
                report.ok(
                    f"derived {entry['table_name']} {entry['metric_version']} match={entry['match_id']} "
                    f"rows={entry['row_count']:,} code={str(entry['code_commit'])[:7]}"
                    f"{' (dirty worktree)' if entry['code_dirty'] else ''}"
                )
    finally:
        con.close()
    return report


def main(argv: list[str] | None = None) -> int:
    """Command-line entry point; exit status 1 if any check failed."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--database", type=Path, default=DB)
    parser.add_argument(
        "--allow-partial-pose",
        action="store_true",
        help="Accept matches without the full verified pose archive (reported as WARN).",
    )
    args = parser.parse_args(argv)
    report = validate(args.database, args.allow_partial_pose)
    if report.failures:
        print(f"[FAIL] {len(report.failures)} check(s) failed")
        return 1
    suffix = f" with {len(report.warnings)} warning(s) - PARTIAL store" if report.warnings else ""
    print(f"[OK] Defensive Twin data validation passed{suffix}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
