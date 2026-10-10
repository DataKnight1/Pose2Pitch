"""Narrow maintenance operations for previously generated local fixtures."""

from __future__ import annotations

import duckdb

MATCH_TABLES = (
    "tracking_players",
    "tracking_ball",
    "pose_metrics",
    "pose_skeletons",
    "dynamic_events",
    "phases_of_play",
    "players",
    "teams",
    "processing_runs",
    "matches",
)


def remove_synthetic_matches(con: duckdb.DuckDBPyConnection) -> list[int]:
    """Delete legacy synthetic demo matches from every match table in one transaction.

    Returns the removed match ids (empty if there were none).
    """
    ids = [
        row[0]
        for row in con.execute(
            "SELECT match_id FROM matches WHERE source_kind = 'synthetic-demo' ORDER BY match_id"
        ).fetchall()
    ]
    if not ids:
        return []
    tables = {row[0] for row in con.execute("SHOW TABLES").fetchall()}
    con.execute("BEGIN TRANSACTION")
    try:
        for table in MATCH_TABLES:
            if table in tables:
                con.executemany(f"DELETE FROM {table} WHERE match_id = ?", [(value,) for value in ids])
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return ids
