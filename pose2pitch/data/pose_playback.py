"""Bounded reads of measured skeletons, joined to their own uncertainty metrics."""

from __future__ import annotations

import json
import math
from typing import Any

import duckdb
import orjson

from pose2pitch.config import SETTINGS

METRICS = (
    "body_axis_deg",
    "left_knee_deg",
    "right_knee_deg",
    "left_hip_deg",
    "right_hip_deg",
    "trunk_lean_deg",
    "stance_width_m",
    "avg_error_cm",
    "pose_confidence",
)
_NUMBER: tuple[type, ...] = (float, int)


def normalized_joints(value: Any) -> dict[str, list[float]]:
    """Invalid coordinates stay missing; no invented joints or numeric coercion.

    Parsed with orjson for speed; text orjson refuses (such as a `NaN` literal) falls back
    to the standard parser, so the accepted joints are the same either way.
    """
    try:
        parsed = (orjson.loads(value) if isinstance(value, str) else value) if value is not None else None
    except orjson.JSONDecodeError:
        try:
            parsed = json.loads(value)
        except (ValueError, TypeError):
            return {}
    if not isinstance(parsed, dict):
        return {}
    joints: dict[str, list[float]] = {}
    for name, entry in parsed.items():
        point = entry.get("xyz") if isinstance(entry, dict) else entry
        if type(point) is not list or len(point) < 3:
            continue
        x, y, z = point[0], point[1], point[2]
        # `type(...) in` excludes bool, which is a subclass of int.
        if (
            type(x) in _NUMBER
            and type(y) in _NUMBER
            and type(z) in _NUMBER
            and math.isfinite(x)
            and math.isfinite(y)
            and math.isfinite(z)
        ):
            joints[name] = [x, y, z]
    return joints


def provider_joints(value: Any) -> dict[str, Any] | None:
    """Parsed provider joint objects, keeping `p90_mae_cm` for uncertainty gates."""
    try:
        parsed = json.loads(value) if isinstance(value, str) else value
    except (ValueError, TypeError):
        return None
    return parsed if isinstance(parsed, dict) else None


def pose_window(
    con: duckdb.DuckDBPyConnection, match_id: int, start_ms: int, end_ms: int, period: int | None = None
) -> list[dict[str, Any]]:
    """Measured skeletons in `[start-240, end+240]` match-clock ms, optionally one period."""
    if match_id not in SETTINGS["matches"]:
        raise KeyError(f"Pose playback is not configured for match {match_id}")
    columns = ", ".join(f"m.{name}" for name in METRICS)
    period_sql = "" if period is None else " AND s.period = ?"
    params = [max(0, start_ms - 240), end_ms + 240, match_id, max(0, start_ms - 240), end_ms + 240]
    if period is not None:
        params.append(int(period))
    rows = con.execute(
        f"""
        SELECT s.player_id, s.period, s.timestamp_ms, s.pose_frame, s.joints_json, {columns}
        FROM pose_skeletons s
        LEFT JOIN pose_metrics m ON m.match_id=s.match_id AND m.source_observation=s.source_observation
          AND m.timestamp_ms BETWEEN ? AND ?
        WHERE s.match_id=? AND s.timestamp_ms BETWEEN ? AND ?{period_sql}
        ORDER BY s.timestamp_ms, s.period, s.player_id, s.source_observation
    """,
        params,
    ).fetchall()
    return [
        {
            "player_id": r[0],
            "period": r[1],
            "timestamp_ms": r[2],
            "pose_frame": r[3],
            "skeleton": normalized_joints(r[4]),
            "pose": dict(zip(METRICS, r[5:])),
        }
        for r in rows
    ]


def pose_at(
    con: duckdb.DuckDBPyConnection, match_id: int, player_id: int, timestamp_ms: int, period: int | None
) -> dict[str, Any]:
    """Nearest measured pose metrics and skeleton within ±500 ms of a moment, with their age.

    Nothing is interpolated: the observation is returned as measured, or `None`.
    """
    cursor = con.execute(
        """SELECT * FROM pose_metrics
        WHERE match_id=? AND player_id=? AND period=? AND timestamp_ms BETWEEN ? AND ?
        ORDER BY ABS(timestamp_ms-?), timestamp_ms, pose_frame LIMIT 1""",
        [match_id, player_id, period, timestamp_ms - 500, timestamp_ms + 500, timestamp_ms],
    )
    columns = [column[0] for column in cursor.description]
    row = cursor.fetchone()
    pose = dict(zip(columns, row)) if row else None
    skeleton = con.execute(
        """SELECT timestamp_ms, joints_json FROM pose_skeletons
        WHERE match_id=? AND player_id=? AND period=? AND timestamp_ms BETWEEN ? AND ?
        ORDER BY ABS(timestamp_ms-?), timestamp_ms, pose_frame LIMIT 1""",
        [match_id, player_id, period, timestamp_ms - 120, timestamp_ms + 120, timestamp_ms],
    ).fetchone()
    return {
        "pose": pose,
        "pose_age_ms": abs(pose["timestamp_ms"] - timestamp_ms) if pose else None,
        "skeleton": normalized_joints(skeleton[1]) if skeleton else None,
        "joints": provider_joints(skeleton[1]) if skeleton else None,
        "skeleton_timestamp_ms": skeleton[0] if skeleton else None,
        "skeleton_age_ms": abs(skeleton[0] - timestamp_ms) if skeleton else None,
    }
