"""Add ordinals only to a full-source staging rebuild; archive audit is required."""

from __future__ import annotations

import argparse
from pathlib import Path

import duckdb

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repository root, for pose2pitch
from pose2pitch.cli import settings
from process_data import init_schema
from pose2pitch.data.pose_validation import validate_pose_identities


def backfill(con: duckdb.DuckDBPyConnection, match_id: int) -> None:
    """Assign source observation ids to a full-source staging rebuild, then validate them (one transaction).

    Raises:
        ValueError: if the match has no full-source pose frames or the result fails validation.
    """
    present = con.execute(
        "SELECT COUNT(*) FROM pose_skeletons WHERE match_id=? AND source_observation IS NOT NULL", [match_id]
    ).fetchone()[0]
    if present:
        validate_pose_identities(con, match_id)
        return
    frames = con.execute("SELECT COUNT(*) FROM pose_source_frames WHERE match_id=?", [match_id]).fetchone()[0]
    if not frames:
        raise ValueError("Full-source staging data required; rebuild the legacy database first")
    con.execute("BEGIN TRANSACTION")
    try:
        con.execute(
            """
            UPDATE pose_skeletons AS target SET source_observation=ranked.ordinal
            FROM (SELECT rowid,ROW_NUMBER() OVER (ORDER BY rowid) AS ordinal
                  FROM pose_skeletons WHERE match_id=?) ranked
            WHERE target.rowid=ranked.rowid
        """,
            [match_id],
        )
        con.execute(
            """
            UPDATE pose_metrics AS target SET source_observation=s.source_observation
            FROM (SELECT rowid,ROW_NUMBER() OVER (ORDER BY rowid) AS ordinal
                  FROM pose_metrics WHERE match_id=?) m
            JOIN (SELECT source_observation,ROW_NUMBER() OVER (ORDER BY source_observation) AS ordinal
                  FROM pose_skeletons WHERE match_id=? AND json_type(joints_json)='OBJECT'
                  AND array_length(json_keys(joints_json))>0) s USING (ordinal)
            WHERE target.rowid=m.rowid
        """,
            [match_id, match_id],
        )
        validate_pose_identities(con, match_id)
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise


def main() -> None:
    """Command-line entry point: backfill the observation ids of every configured match in `--database`."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", type=Path, required=True)
    args = parser.parse_args()
    with duckdb.connect(str(args.database)) as con:
        init_schema(con)
        for match_id in settings()["matches"]:
            print(f"Adding source observation identities: {match_id}", flush=True)
            backfill(con, match_id)
        con.execute("CHECKPOINT")
    print("Lineage backfill complete. Run the full archive audit before promotion.", flush=True)


if __name__ == "__main__":
    main()
