"""Integrity checks shared by lightweight validation and full archive auditing."""

from __future__ import annotations

import duckdb


def validate_pose_identities(con: duckdb.DuckDBPyConnection, match_id: int) -> None:
    """Check that a match's pose observation ids are complete, unique and shared by skeletons and metrics.

    Raises:
        ValueError: on missing, duplicated or unmatched observation identities.
    """
    count, distinct, first, last = con.execute(
        """
        SELECT COUNT(*),COUNT(DISTINCT source_observation),MIN(source_observation),MAX(source_observation)
        FROM pose_skeletons WHERE match_id=?
    """,
        [match_id],
    ).fetchone()
    if not count or count != distinct or first != 1 or last != count:
        raise ValueError(f"{match_id}: incomplete or duplicated source observation identities")
    keys = "match_id, source_observation, pose_frame, timestamp_ms, period, player_id"
    mismatch = con.execute(
        f"""
        WITH eligible AS (
            SELECT {keys} FROM pose_skeletons WHERE match_id=?
            AND json_type(joints_json)='OBJECT' AND array_length(json_keys(joints_json))>0
        ), metrics AS (SELECT {keys} FROM pose_metrics WHERE match_id=?)
        SELECT COUNT(*) FROM (
            (SELECT * FROM eligible EXCEPT ALL SELECT * FROM metrics)
            UNION ALL
            (SELECT * FROM metrics EXCEPT ALL SELECT * FROM eligible)
        )
    """,
        [match_id, match_id],
    ).fetchone()[0]
    if mismatch:
        raise ValueError(f"{match_id}: {mismatch} unmatched metric/skeleton observation identities")
