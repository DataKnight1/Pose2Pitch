"""Core API services over the processed store: matches, metadata, tracking windows, player state.

Every query is bounded in time and period-aware (docs/architecture.md). Missing data is returned
as null or as an explicit unavailable state, never filled in.
"""

from __future__ import annotations

import json
import math
from collections import defaultdict
from typing import Any, Mapping, Sequence

import duckdb

from pose2pitch.data.db import connect, database_path
from pose2pitch.config import SETTINGS
from pose2pitch.data.pose_playback import pose_window, pose_at, normalized_joints
from pose2pitch.body import running_posture
from pose2pitch.body.orientation import FacingPolicy, resolve_facing, RESOLVER_VERSION
from pose2pitch.space.pitch_geometry import event_xy_to_tracking, own_goal_xy, team_attacking_side
from pose2pitch.data.sync import (
    PeriodClock,
    build_period_clocks,
    clock_windows,
    from_clock,
    periods_containing,
    to_clock,
)
from pose2pitch.body.metrics import (
    DRS_VERSION,
    angular_alignment_error_deg,
    defensive_readiness_score,
    distance2,
    goal_side_indicator,
    movement_readiness_score,
    orientation_score,
    orientation_to_target_deg,
    spatial_pressure_score,
    stance_score,
    target_bearing_deg,
)
from pose2pitch.body.performance import (
    DEMAND_MPS2,
    DEMAND_PRECISION,
    DEMAND_VERSION,
    HIGH_ACCEL_MPS2,
    HIGH_DECEL_MPS2,
    HIGH_INTENSITY_MPS,
    MAX_REASONABLE_SPEED_MPS,
    MAX_STEP_DT_S,
    MIN_STEP_DT_S,
    MODEL_VERSION,
    SPRINT_MPS,
    demo_alert_flags,
    per_90,
    percentile_rank,
    posture_proxy_raw,
    weighted_percentile_score,
)

SCHEMA_VERSION = "1.1"
FACING_POLICY = FacingPolicy.from_config(SETTINGS.get("research", {}).get("facing_resolver"))
TIMEBASES = ("match", "playback")
_CLOCK_CACHE: dict[tuple, tuple[PeriodClock, ...]] = {}


def _rows_to_dicts(cursor: duckdb.DuckDBPyConnection) -> list[dict[str, Any]]:
    """Fetch all rows of a DuckDB cursor as dictionaries keyed by column name."""
    cols = [c[0] for c in cursor.description]
    return [dict(zip(cols, row)) for row in cursor.fetchall()]


def require_configured_match(match_id: int) -> None:
    """Raise `KeyError` unless `match_id` is one of the configured pose-enabled matches."""
    if match_id not in SETTINGS["matches"]:
        raise KeyError(f"Match {match_id} is not a configured pose-enabled SkillCorner match")


def _columns(con: duckdb.DuckDBPyConnection, table: str) -> set[str]:
    """Column names of a store table (empty set if the table does not exist)."""
    return {
        row[0]
        for row in con.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name = ?", [table]
        ).fetchall()
    }


def _period_expr(con: duckdb.DuckDBPyConnection, table: str) -> str:
    """Stored period column (store contract v2) or the SOURCE value kept in raw_json."""
    if "period" in _columns(con, table):
        return "COALESCE(period, TRY_CAST(json_extract_string(raw_json, '$.period') AS INTEGER))"
    return "TRY_CAST(json_extract_string(raw_json, '$.period') AS INTEGER)"


def period_clocks(con: duckdb.DuckDBPyConnection, match_id: int) -> tuple[PeriodClock, ...]:
    """Deterministic per-period playback clocks (docs/architecture.md), cached per store version."""
    path = database_path()
    key = (str(path), path.stat().st_mtime_ns if path.exists() else 0, match_id)
    if key not in _CLOCK_CACHE:
        rows = con.execute(
            """SELECT period, MIN(timestamp_ms), MAX(timestamp_ms), MIN(frame), MAX(frame)
               FROM tracking_ball WHERE match_id = ? AND period IS NOT NULL AND timestamp_ms IS NOT NULL
               GROUP BY period ORDER BY period""",
            [match_id],
        ).fetchall()
        _CLOCK_CACHE[key] = build_period_clocks(rows)
    return _CLOCK_CACHE[key]


def _home_team_side(con: duckdb.DuckDBPyConnection, match_id: int) -> list[str] | None:
    """Per-period attacking side of the home team from the match JSON, or `None` if unrecorded."""
    cols = _columns(con, "matches")
    expr = "home_team_side" if "home_team_side" in cols else "NULL"
    row = con.execute(f"SELECT {expr}, raw_json FROM matches WHERE match_id = ?", [match_id]).fetchone()
    if not row:
        return None
    for value in row:
        try:
            parsed = json.loads(value) if value else None
        except ValueError:
            continue
        if isinstance(parsed, dict):
            parsed = parsed.get("home_team_side")
        if isinstance(parsed, list):
            return parsed
    return None


def resolve_time(
    clocks: Sequence[PeriodClock], timestamp_ms: int, period: int | None = None, timebase: str = "match"
) -> dict[str, Any]:
    """Resolve a request time to `(period, match-clock ms)` with an explicit rule."""
    if timebase not in TIMEBASES:
        raise ValueError(f"timebase must be one of {TIMEBASES}")
    if timebase == "playback":
        resolved = from_clock(timestamp_ms, clocks)
        if resolved is None:
            raise ValueError(f"playback time {timestamp_ms} is outside every period")
        return {"period": resolved[0], "timestamp_ms": resolved[1], "period_resolution": "playback_clock"}
    if period is not None:
        if all(c.period != period for c in clocks):
            raise ValueError(f"period {period} has no tracking data")
        return {"period": int(period), "timestamp_ms": int(timestamp_ms), "period_resolution": "explicit"}
    candidates = periods_containing(int(timestamp_ms), clocks)
    if len(candidates) == 1:
        return {"period": candidates[0], "timestamp_ms": int(timestamp_ms), "period_resolution": "unique"}
    if candidates:
        # Documented legacy rule for callers that omit the period: earliest period.
        return {"period": candidates[0], "timestamp_ms": int(timestamp_ms), "period_resolution": "ambiguous_earliest"}
    if not clocks:
        raise ValueError("match has no tracking periods")
    nearest = min(
        clocks, key=lambda c: min(abs(c.start_timestamp_ms - timestamp_ms), abs(c.end_timestamp_ms - timestamp_ms))
    )
    return {"period": nearest.period, "timestamp_ms": int(timestamp_ms), "period_resolution": "nearest_period"}


def list_matches() -> list[dict[str, Any]]:
    """Configured SkillCorner matches present in the store, with teams, score and pitch size."""
    with connect() as con:
        cur = con.execute(
            """
            SELECT match_id, date_time, home_team_id, home_team_name,
                   away_team_id, away_team_name, home_score, away_score,
                   pitch_length, pitch_width, source_kind
            FROM matches
            WHERE source_kind = 'skillcorner' AND match_id IN (SELECT UNNEST(?))
            ORDER BY match_id
            """,
            [SETTINGS["matches"]],
        )
        return _rows_to_dicts(cur)


def _pose_source(con: duckdb.DuckDBPyConnection, match_id: int) -> dict[str, Any]:
    """Which pose source was ingested for a match: `full`, `sample`, `unavailable` or `unknown`."""
    if "source_files" not in {r[0] for r in con.execute("SHOW TABLES").fetchall()}:
        return {"status": "unknown", "detail": "store predates lineage table; rebuild to record pose source"}
    roles = {
        r[0]: r
        for r in con.execute(
            "SELECT role, file_name, sha256, verified_against FROM source_files WHERE match_id = ?", [match_id]
        ).fetchall()
    }
    if "bodypose" in roles:
        return {
            "status": "full",
            "file": roles["bodypose"][1],
            "sha256": roles["bodypose"][2],
            "verified_against": roles["bodypose"][3],
        }
    if "bodypose_sample" in roles:
        return {
            "status": "sample",
            "file": roles["bodypose_sample"][1],
            "sha256": roles["bodypose_sample"][2],
            "verified_against": roles["bodypose_sample"][3],
            "detail": "Official one-phase sample only; pose is missing outside it. Not headline evidence.",
        }
    return {"status": "unavailable", "detail": "No body-pose source was ingested for this match."}


def match_meta(match_id: int) -> dict[str, Any]:
    """Match metadata for the frontend: teams, players, period clocks, events summary and pose source.

    Raises:
        KeyError: if the match is not configured or not processed.
    """
    require_configured_match(match_id)
    with connect() as con:
        match_rows = _rows_to_dicts(con.execute("SELECT * FROM matches WHERE match_id = ?", [match_id]))
        if not match_rows:
            raise KeyError(f"Match {match_id} is not processed")
        teams = _rows_to_dicts(con.execute("SELECT * FROM teams WHERE match_id = ? ORDER BY side", [match_id]))
        players = _rows_to_dicts(
            con.execute(
                """SELECT player_id, team_id, number, first_name, last_name,
                          short_name, position_name, position_group
                   FROM players WHERE match_id = ? ORDER BY team_id, number NULLS LAST, short_name""",
                [match_id],
            )
        )
        clocks = period_clocks(con, match_id)
        home_side = _home_team_side(con, match_id)
        first_pose = con.execute(
            """SELECT period, MIN(timestamp_ms) FROM pose_metrics WHERE match_id=? AND period IS NOT NULL
               AND timestamp_ms IS NOT NULL GROUP BY period ORDER BY period LIMIT 1""",
            [match_id],
        ).fetchone()
        result = match_rows[0]
        result.pop("raw_json", None)
        result["schema_version"] = SCHEMA_VERSION
        result["teams"] = teams
        result["players"] = players
        result["min_timestamp_ms"] = min((c.start_timestamp_ms for c in clocks), default=0)
        result["max_timestamp_ms"] = max((c.end_timestamp_ms for c in clocks), default=0)
        result["periods"] = [
            {
                **c.as_dict(),
                "home_attacking_side": team_attacking_side("home", c.period, home_side),
                "away_attacking_side": team_attacking_side("away", c.period, home_side),
            }
            for c in clocks
        ]
        result["min_clock_ms"] = clocks[0].clock_start_ms if clocks else 0
        result["max_clock_ms"] = clocks[-1].clock_end_ms if clocks else 0
        result["first_pose_timestamp_ms"] = first_pose[1] if first_pose else None
        result["first_pose_period"] = first_pose[0] if first_pose else None
        result["first_pose_clock_ms"] = to_clock(first_pose[0], first_pose[1], clocks) if first_pose else None
        result["pose_source"] = _pose_source(con, match_id)
        result["clock"] = {
            "timebase": "playback",
            "definition": "clock_ms = timestamp_ms + periods[].clock_offset_ms",
            "adr": "docs/architecture.md",
            "lineage": "DERIVED",
        }
        return result


def _window_filter(windows: list[tuple[int, int, int]], guard_ms: int = 0) -> tuple[str, list[Any]]:
    """SQL `WHERE` fragment and parameters selecting `(period, timestamp)` windows, widened by `guard_ms`."""
    clauses, params = [], []
    for period, start, end in windows:
        clauses.append("(period = ? AND timestamp_ms BETWEEN ? AND ?)")
        params += [period, max(0, start - guard_ms), end]
    return " OR ".join(clauses) or "FALSE", params


def tracking_segment(
    match_id: int,
    start_ms: int,
    duration_ms: int = 30000,
    include_pose: bool = False,
    timebase: str = "match",
    period: int | None = None,
) -> dict[str, Any]:
    """Bounded tracking window (and optionally measured pose) for the frontend.

    Frames are keyed by (period, timestamp_ms) and never merged across periods; each
    frame carries the derived playback `clock_ms` (docs/architecture.md).
    """
    require_configured_match(match_id)
    if timebase not in TIMEBASES:
        raise ValueError(f"timebase must be one of {TIMEBASES}")
    duration_ms = max(1000, min(duration_ms, 120000))
    end_ms = start_ms + duration_ms
    with connect() as con:
        clocks = period_clocks(con, match_id)
        if timebase == "playback":
            windows = clock_windows(start_ms, end_ms, clocks)
        else:
            windows = [
                (c.period, start_ms, end_ms)
                for c in clocks
                if (period is None or c.period == period)
                and not (end_ms < c.start_timestamp_ms or start_ms > c.end_timestamp_ms)
            ]
        guarded, guarded_params = _window_filter(windows, guard_ms=300)
        exact, exact_params = _window_filter(windows)
        players = _rows_to_dicts(
            con.execute(
                f"""
                WITH base AS (
                    SELECT timestamp_ms, frame, period, player_id, x, y, is_detected,
                           LAG(timestamp_ms) OVER w AS prev_ts,
                           LAG(x) OVER w AS prev_x,
                           LAG(y) OVER w AS prev_y
                    FROM tracking_players
                    WHERE match_id = ? AND ({guarded})
                    WINDOW w AS (PARTITION BY player_id, period ORDER BY timestamp_ms)
                )
                SELECT timestamp_ms, frame, period, player_id, x, y, is_detected,
                       CASE
                         WHEN prev_ts IS NULL OR prev_x IS NULL OR prev_y IS NULL
                              OR x IS NULL OR y IS NULL
                              OR (timestamp_ms - prev_ts) <= 0 THEN NULL
                         ELSE SQRT(POWER(x - prev_x, 2) + POWER(y - prev_y, 2))
                              / ((timestamp_ms - prev_ts) / 1000.0)
                       END AS speed_mps
                FROM base
                WHERE {exact}
                ORDER BY period, timestamp_ms, player_id
                """,
                [match_id, *guarded_params, *exact_params],
            )
        )
        balls = _rows_to_dicts(
            con.execute(
                f"""
                SELECT timestamp_ms, frame, period, x, y, z, is_detected,
                       possession_player_id, possession_group
                FROM tracking_ball
                WHERE match_id = ? AND ({exact})
                ORDER BY period, timestamp_ms
                """,
                [match_id, *exact_params],
            )
        )
        poses = None
        if include_pose:
            poses = []
            for window_period, window_start, window_end in windows:
                for sample in pose_window(con, match_id, window_start, window_end, period=window_period):
                    sample["clock_ms"] = to_clock(sample["period"], sample["timestamp_ms"], clocks)
                    poses.append(sample)
            poses.sort(key=lambda s: (s["clock_ms"] is None, s["clock_ms"] or 0, s["player_id"] or 0))
    grouped: dict[tuple[int, int], dict[str, Any]] = {}

    def frame_for(row: Mapping[str, Any]) -> dict[str, Any]:
        """Frame group for a tracking row, created on first use (keyed by period and timestamp)."""
        key = (int(row["period"]), int(row["timestamp_ms"]))
        if key not in grouped:
            grouped[key] = {
                "timestamp_ms": key[1],
                "period": key[0],
                "frame": row["frame"],
                "clock_ms": to_clock(key[0], key[1], clocks),
                "players": [],
            }
        return grouped[key]

    for row in players:
        frame_for(row)["players"].append({k: row[k] for k in ("player_id", "x", "y", "is_detected", "speed_mps")})
    for ball in balls:
        frame_for(ball)["ball"] = {
            k: ball[k] for k in ("x", "y", "z", "is_detected", "possession_player_id", "possession_group")
        }
    frames = sorted(grouped.values(), key=lambda f: f["clock_ms"])
    result = {
        "schema_version": SCHEMA_VERSION,
        "match_id": match_id,
        "timebase": timebase,
        "start_ms": start_ms,
        "end_ms": end_ms,
        "frames": frames,
        "windows": [{"period": w[0], "start_timestamp_ms": w[1], "end_timestamp_ms": w[2]} for w in windows],
    }
    if include_pose:
        result.update(pose_schema_version="1", pose_samples=poses)
    return result


def _finite(value: Any) -> float | None:
    """Convert to a finite float, or `None`."""
    try:
        if value is None:
            return None
        v = float(value)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def _round(value: Any, digits: int = 1) -> float | None:
    """Round a finite value to `digits`, or `None`."""
    v = _finite(value)
    return round(v, digits) if v is not None else None


def performance_review(match_id: int) -> dict[str, Any]:
    """Whole-match physical-demand review (`demo_physical_risk_v0_1`): load, percentiles and flags.

    Descriptive and non-medical (docs/methods-and-metrics.md).

    Raises:
        KeyError: if the match is not processed.
    """
    weights = {
        "distance_p90": 0.25,
        "high_intensity_distance_p90": 0.25,
        "sprint_count_p90": 0.20,
        "accel_decel_count_p90": 0.20,
        "posture_proxy": 0.10,
    }

    with connect() as con:
        match_rows = _rows_to_dicts(con.execute("SELECT * FROM matches WHERE match_id = ?", [match_id]))
        if not match_rows:
            raise KeyError(f"Unknown match {match_id}")
        team_rows = _rows_to_dicts(con.execute("SELECT * FROM teams WHERE match_id = ?", [match_id]))
        teams = {int(row["team_id"]): row for row in team_rows}

        physical_rows = _rows_to_dicts(
            con.execute(
                """
                WITH tracking_rows AS (
                    SELECT player_id,
                           COUNT(*) AS tracking_rows,
                           AVG(CASE WHEN is_detected THEN 1.0 ELSE 0.0 END) AS tracking_detection_rate
                    FROM tracking_players
                    WHERE match_id = ? AND player_id IS NOT NULL
                    GROUP BY player_id
                ),
                ordered AS (
                    SELECT player_id, period, timestamp_ms, x, y, is_detected,
                           LAG(timestamp_ms) OVER w AS prev_ts,
                           LAG(x) OVER w AS prev_x,
                           LAG(y) OVER w AS prev_y
                    FROM tracking_players
                    WHERE match_id = ? AND player_id IS NOT NULL
                    WINDOW w AS (PARTITION BY player_id, period ORDER BY timestamp_ms)
                ),
                steps AS (
                    SELECT player_id, period, timestamp_ms, is_detected,
                           (timestamp_ms - prev_ts) / 1000.0 AS dt_s,
                           SQRT(POWER(x - prev_x, 2) + POWER(y - prev_y, 2)) AS step_m
                    FROM ordered
                    WHERE prev_ts IS NOT NULL
                      AND x IS NOT NULL AND y IS NOT NULL
                      AND prev_x IS NOT NULL AND prev_y IS NOT NULL
                ),
                speed_steps AS (
                    SELECT *, step_m / NULLIF(dt_s, 0) AS speed_mps
                    FROM steps
                    WHERE dt_s BETWEEN ? AND ?
                      AND step_m / NULLIF(dt_s, 0) BETWEEN 0 AND ?
                ),
                accel_steps AS (
                    SELECT *,
                           (speed_mps - LAG(speed_mps) OVER (PARTITION BY player_id, period ORDER BY timestamp_ms))
                           / NULLIF(dt_s, 0) AS accel_mps2,
                           LAG(speed_mps >= ?) OVER (PARTITION BY player_id, period ORDER BY timestamp_ms) AS prev_hi,
                           LAG(speed_mps >= ?)
                               OVER (PARTITION BY player_id, period ORDER BY timestamp_ms) AS prev_sprint
                    FROM speed_steps
                ),
                physical AS (
                    SELECT player_id,
                           SUM(step_m) AS distance_m,
                           SUM(dt_s) AS sample_seconds,
                           SUM(CASE WHEN speed_mps >= ? THEN step_m ELSE 0 END) AS high_intensity_distance_m,
                           SUM(CASE WHEN speed_mps >= ? THEN step_m ELSE 0 END) AS sprint_distance_m,
                           SUM(CASE WHEN speed_mps >= ? AND COALESCE(prev_hi, false) = false
                               THEN 1 ELSE 0 END) AS high_intensity_count,
                           SUM(CASE WHEN speed_mps >= ? AND COALESCE(prev_sprint, false) = false
                               THEN 1 ELSE 0 END) AS sprint_count,
                           MAX(speed_mps) AS max_speed_mps,
                           QUANTILE_CONT(speed_mps, 0.99) AS psv99_mps,
                           COUNT(*) FILTER (WHERE ROUND(accel_mps2, ?) > ?) AS demand_accel_count,
                           COUNT(*) FILTER (WHERE ROUND(accel_mps2, ?) < ?) AS demand_decel_count,
                           SUM(CASE WHEN accel_mps2 >= ? THEN 1 ELSE 0 END) AS high_accel_count,
                           SUM(CASE WHEN accel_mps2 <= ? THEN 1 ELSE 0 END) AS high_decel_count,
                           SUM(ABS(COALESCE(accel_mps2, 0)) * dt_s) AS accel_load
                    FROM accel_steps
                    GROUP BY player_id
                )
                SELECT p.player_id, p.team_id, p.number, p.first_name, p.last_name, p.short_name,
                       p.position_name, p.position_group,
                       tr.tracking_rows, tr.tracking_detection_rate,
                       ph.distance_m, ph.sample_seconds,
                       ph.high_intensity_distance_m, ph.sprint_distance_m,
                       ph.high_intensity_count, ph.sprint_count,
                       ph.max_speed_mps, ph.psv99_mps,
                       ph.demand_accel_count, ph.demand_decel_count,
                       ph.high_accel_count, ph.high_decel_count, ph.accel_load
                FROM players p
                LEFT JOIN tracking_rows tr ON tr.player_id = p.player_id
                LEFT JOIN physical ph ON ph.player_id = p.player_id
                WHERE p.match_id = ?
                ORDER BY p.team_id, p.number NULLS LAST, p.short_name
                """,
                [
                    match_id,
                    match_id,
                    MIN_STEP_DT_S,
                    MAX_STEP_DT_S,
                    MAX_REASONABLE_SPEED_MPS,
                    HIGH_INTENSITY_MPS,
                    SPRINT_MPS,
                    HIGH_INTENSITY_MPS,
                    SPRINT_MPS,
                    HIGH_INTENSITY_MPS,
                    SPRINT_MPS,
                    DEMAND_PRECISION,
                    DEMAND_MPS2,
                    DEMAND_PRECISION,
                    -DEMAND_MPS2,
                    HIGH_ACCEL_MPS2,
                    HIGH_DECEL_MPS2,
                    match_id,
                ],
            )
        )

        pose_rows = _rows_to_dicts(
            con.execute(
                """
                SELECT player_id,
                       COUNT(*) AS pose_samples,
                       AVG(pose_confidence) AS avg_pose_confidence,
                       AVG(avg_error_cm) AS avg_pose_error_cm,
                       QUANTILE_CONT(avg_error_cm, 0.90) AS p90_pose_error_cm,
                       AVG(trunk_lean_deg) AS avg_trunk_lean_deg,
                       QUANTILE_CONT(trunk_lean_deg, 0.95) AS p95_trunk_lean_deg,
                       AVG(stance_width_m) AS avg_stance_width_m,
                       AVG(
                         CASE
                           WHEN left_knee_deg IS NOT NULL AND right_knee_deg IS NOT NULL
                             THEN (left_knee_deg + right_knee_deg) / 2.0
                           WHEN left_knee_deg IS NOT NULL THEN left_knee_deg
                           WHEN right_knee_deg IS NOT NULL THEN right_knee_deg
                           ELSE NULL
                         END
                       ) AS avg_knee_angle_deg
                FROM pose_metrics
                WHERE match_id = ?
                GROUP BY player_id
                """,
                [match_id],
            )
        )

    pose_by_player = {int(row["player_id"]): row for row in pose_rows}
    player_rows: list[dict[str, Any]] = []
    for row in physical_rows:
        player_id = int(row["player_id"])
        minutes = (_finite(row.get("sample_seconds")) or 0.0) / 60.0
        pose = pose_by_player.get(player_id, {})
        pose_samples = int(pose.get("pose_samples") or 0)
        expected_pose = minutes * 60.0 * 25.0
        pose_coverage = min(100.0, (pose_samples / expected_pose) * 100.0) if expected_pose > 0 else None
        accel_decel_count = int(row.get("high_accel_count") or 0) + int(row.get("high_decel_count") or 0)
        posture_raw = posture_proxy_raw(pose.get("p95_trunk_lean_deg"), pose.get("avg_knee_angle_deg"))

        item = {
            "player_id": player_id,
            "team_id": int(row["team_id"]) if row.get("team_id") is not None else None,
            "team_name": teams.get(int(row["team_id"]), {}).get("short_name")
            if row.get("team_id") is not None
            else None,
            "number": row.get("number"),
            "short_name": row.get("short_name")
            or f"{row.get('first_name') or ''} {row.get('last_name') or ''}".strip(),
            "position_name": row.get("position_name"),
            "position_group": row.get("position_group"),
            "minutes_played": _round(minutes, 1),
            "tracking_rows": int(row.get("tracking_rows") or 0),
            "tracking_detection_rate": _round(row.get("tracking_detection_rate"), 3),
            "distance_m": _round(row.get("distance_m"), 1),
            "distance_p90_m": _round(per_90(row.get("distance_m"), minutes), 1),
            "high_intensity_distance_m": _round(row.get("high_intensity_distance_m"), 1),
            "high_intensity_distance_p90_m": _round(per_90(row.get("high_intensity_distance_m"), minutes), 1),
            "sprint_distance_m": _round(row.get("sprint_distance_m"), 1),
            "sprint_distance_p90_m": _round(per_90(row.get("sprint_distance_m"), minutes), 1),
            "high_intensity_count": int(row.get("high_intensity_count") or 0),
            "sprint_count": int(row.get("sprint_count") or 0),
            "sprint_count_p90": _round(per_90(row.get("sprint_count"), minutes), 1),
            "max_speed_mps": _round(row.get("max_speed_mps"), 2),
            "psv99_mps": _round(row.get("psv99_mps"), 2),
            "demand_accel_count": row.get("demand_accel_count"),
            "demand_decel_count": row.get("demand_decel_count"),
            "high_accel_count": int(row.get("high_accel_count") or 0),
            "high_decel_count": int(row.get("high_decel_count") or 0),
            "accel_decel_count": accel_decel_count,
            "accel_decel_count_p90": _round(per_90(accel_decel_count, minutes), 1),
            "accel_load": _round(row.get("accel_load"), 1),
            "pose_samples": pose_samples,
            "pose_coverage_pct": _round(pose_coverage, 1),
            "avg_pose_confidence": _round(pose.get("avg_pose_confidence"), 1),
            "avg_pose_error_cm": _round(pose.get("avg_pose_error_cm"), 1),
            "p90_pose_error_cm": _round(pose.get("p90_pose_error_cm"), 1),
            "avg_trunk_lean_deg": _round(pose.get("avg_trunk_lean_deg"), 1),
            "p95_trunk_lean_deg": _round(pose.get("p95_trunk_lean_deg"), 1),
            "avg_stance_width_m": _round(pose.get("avg_stance_width_m"), 2),
            "avg_knee_angle_deg": _round(pose.get("avg_knee_angle_deg"), 1),
            "posture_proxy_raw": _round(posture_raw, 1),
        }
        player_rows.append(item)

    cohorts = {
        "distance_p90": [row.get("distance_p90_m") for row in player_rows],
        "high_intensity_distance_p90": [row.get("high_intensity_distance_p90_m") for row in player_rows],
        "sprint_count_p90": [row.get("sprint_count_p90") for row in player_rows],
        "accel_decel_count_p90": [row.get("accel_decel_count_p90") for row in player_rows],
        "posture_proxy": [row.get("posture_proxy_raw") for row in player_rows],
    }

    for row in player_rows:
        percentiles = {
            "distance_p90": percentile_rank(row.get("distance_p90_m"), cohorts["distance_p90"]),
            "high_intensity_distance_p90": percentile_rank(
                row.get("high_intensity_distance_p90_m"),
                cohorts["high_intensity_distance_p90"],
            ),
            "sprint_count_p90": percentile_rank(row.get("sprint_count_p90"), cohorts["sprint_count_p90"]),
            "accel_decel_count_p90": percentile_rank(
                row.get("accel_decel_count_p90"),
                cohorts["accel_decel_count_p90"],
            ),
            "posture_proxy": percentile_rank(row.get("posture_proxy_raw"), cohorts["posture_proxy"]),
        }
        score, components = weighted_percentile_score(percentiles, weights)
        minutes = _finite(row.get("minutes_played"))
        row["demo_risk_score"] = None if minutes is not None and minutes < 15.0 else score
        row["score_components"] = components
        row["distance_p90_percentile"] = components["distance_p90"]
        row["high_intensity_distance_p90_percentile"] = components["high_intensity_distance_p90"]
        row["sprint_count_p90_percentile"] = components["sprint_count_p90"]
        row["accel_decel_count_p90_percentile"] = components["accel_decel_count_p90"]
        row["posture_proxy_percentile"] = components["posture_proxy"]
        row["flags"] = demo_alert_flags(row)

    player_rows.sort(key=lambda r: (-(r.get("demo_risk_score") or -1), r.get("team_id") or 0, r.get("number") or 999))

    team_summaries: list[dict[str, Any]] = []
    for team_id, team in teams.items():
        rows = [row for row in player_rows if row.get("team_id") == team_id]
        if not rows:
            continue
        flag_counts: dict[str, int] = defaultdict(int)
        for row in rows:
            for flag in row.get("flags", []):
                flag_counts[flag["code"]] += 1
        team_summaries.append(
            {
                "team_id": team_id,
                "team_name": team.get("name") or team.get("short_name"),
                "players": len(rows),
                "distance_m": _round(sum(_finite(row.get("distance_m")) or 0.0 for row in rows), 1),
                "high_intensity_distance_m": _round(
                    sum(_finite(row.get("high_intensity_distance_m")) or 0.0 for row in rows),
                    1,
                ),
                "sprint_count": int(sum(int(row.get("sprint_count") or 0) for row in rows)),
                "max_speed_mps": _round(max((_finite(row.get("max_speed_mps")) or 0.0) for row in rows), 2),
                "avg_pose_coverage_pct": _round(
                    sum(_finite(row.get("pose_coverage_pct")) or 0.0 for row in rows) / len(rows),
                    1,
                ),
                "avg_demo_risk_score": _round(
                    sum(_finite(row.get("demo_risk_score")) or 0.0 for row in rows) / len(rows),
                    1,
                ),
                "flag_counts": dict(sorted(flag_counts.items())),
            }
        )

    return {
        "schema_version": "1.0",
        "match_id": match_id,
        "metric_version": MODEL_VERSION,
        "label": "EXPERIMENTAL",
        "lineage": "DERIVED",
        "demand_metric_version": DEMAND_VERSION,
        "thresholds": {
            "demand_mps2": DEMAND_MPS2,
            "valid_step_dt_s": [MIN_STEP_DT_S, MAX_STEP_DT_S],
            "max_reasonable_speed_mps": MAX_REASONABLE_SPEED_MPS,
            "high_intensity_mps": HIGH_INTENSITY_MPS,
            "sprint_mps": SPRINT_MPS,
            "high_accel_mps2": HIGH_ACCEL_MPS2,
            "high_decel_mps2": HIGH_DECEL_MPS2,
        },
        "limitations": [
            "Demo monitoring score only; not medical injury prediction.",
            "Only the available processed SkillCorner match data is used.",
            "Within-match percentiles are unstable for small samples and substitutes.",
            "Pose flags depend on observed pose coverage and propagated uncertainty.",
        ],
        "team_summaries": team_summaries,
        "players": player_rows,
    }


def _nearest_tracking_timestamp(
    con: duckdb.DuckDBPyConnection, match_id: int, timestamp_ms: int, period: int
) -> int | None:
    """Ball-tracking timestamp nearest to `timestamp_ms` in `period` (ties: earlier), or `None`."""
    row = con.execute(
        """
        SELECT timestamp_ms FROM tracking_ball
        WHERE match_id = ? AND period = ? AND timestamp_ms IS NOT NULL
        ORDER BY ABS(timestamp_ms - ?), timestamp_ms LIMIT 1
        """,
        [match_id, period, timestamp_ms],
    ).fetchone()
    return int(row[0]) if row else None


def _velocity_for_player(
    con: duckdb.DuckDBPyConnection, match_id: int, player_id: int, ts: int, period: int
) -> tuple[float, float] | None:
    """Central difference over the nearest samples within +-300 ms in the same period."""
    rows = con.execute(
        """
        SELECT timestamp_ms, x, y FROM tracking_players
        WHERE match_id = ? AND player_id = ? AND period = ? AND timestamp_ms BETWEEN ? AND ?
          AND x IS NOT NULL AND y IS NOT NULL
        ORDER BY timestamp_ms
        """,
        [match_id, player_id, period, ts - 300, ts + 300],
    ).fetchall()
    before = [r for r in rows if r[0] <= ts]
    after = [r for r in rows if r[0] > ts] or [r for r in rows if r[0] >= ts][1:]
    if not before or not after:
        if len(rows) < 2:
            return None
        before, after = rows[:1], rows[-1:]
    a, b = before[-1], after[0]
    dt = (b[0] - a[0]) / 1000.0
    if dt <= 0:
        return None
    return ((b[1] - a[1]) / dt, (b[2] - a[2]) / dt)


def player_snapshot(
    match_id: int, player_id: int, timestamp_ms: int, period: int | None = None, timebase: str = "match"
) -> dict[str, Any]:
    """One player's state at a moment: position, velocity, pose features, facing_v2 and DRS v0.3.

    Raises:
        KeyError: if the match is not configured or the player is unknown.
    """
    require_configured_match(match_id)
    with connect() as con:
        player_rows = _rows_to_dicts(
            con.execute(
                "SELECT * FROM players WHERE match_id = ? AND player_id = ?",
                [match_id, player_id],
            )
        )
        if not player_rows:
            raise KeyError(f"Unknown player {player_id} for match {match_id}")
        player = player_rows[0]
        clocks = period_clocks(con, match_id)
        when = resolve_time(clocks, timestamp_ms, period, timebase)
        period = when["period"]
        ts = _nearest_tracking_timestamp(con, match_id, when["timestamp_ms"], period)
        if ts is None:
            return {
                "schema_version": SCHEMA_VERSION,
                "player": player,
                "timestamp_ms": when["timestamp_ms"],
                "period": period,
                "period_resolution": when["period_resolution"],
                "pose": None,
                "drs": None,
            }
        tr = con.execute(
            """SELECT x, y, is_detected FROM tracking_players
               WHERE match_id = ? AND player_id = ? AND period = ? AND timestamp_ms = ? LIMIT 1""",
            [match_id, player_id, period, ts],
        ).fetchone()
        ball = con.execute(
            """SELECT x, y, z, is_detected, possession_player_id FROM tracking_ball
               WHERE match_id = ? AND period = ? AND timestamp_ms = ? LIMIT 1""",
            [match_id, period, ts],
        ).fetchone()
        pose_data = pose_at(con, match_id, player_id, when["timestamp_ms"], period)
        pose = pose_data["pose"]
        pose_age_ms = pose_data["pose_age_ms"]
        skeleton = pose_data["skeleton"]

        player_xy = (float(tr[0]), float(tr[1])) if tr and tr[0] is not None and tr[1] is not None else None
        ball_xy = (float(ball[0]), float(ball[1])) if ball and ball[0] is not None and ball[1] is not None else None
        opponents = con.execute(
            """
            SELECT tp.player_id, tp.x, tp.y
            FROM tracking_players tp
            JOIN players p ON p.match_id = tp.match_id AND p.player_id = tp.player_id
            WHERE tp.match_id = ? AND tp.period = ? AND tp.timestamp_ms = ? AND p.team_id <> ?
            """,
            [match_id, period, ts, player["team_id"]],
        ).fetchall()

        nearest_id = None
        nearest_dist = None
        nearest_xy = None
        opp_dict = {}
        if player_xy:
            for opp_id, ox, oy in opponents:
                if ox is None or oy is None:
                    continue
                oxy = (float(ox), float(oy))
                opp_dict[int(opp_id)] = oxy
                d = distance2(player_xy, oxy)
                if nearest_dist is None or d < nearest_dist:
                    nearest_dist, nearest_id, nearest_xy = d, int(opp_id), oxy

        # Relevant attacker policy (docs/methods-and-metrics.md)
        poss_player_id = ball[4] if ball and ball[4] is not None else None
        if poss_player_id is not None and int(poss_player_id) in opp_dict:
            relevant_attacker_id = int(poss_player_id)
            relevant_attacker_xy = opp_dict[relevant_attacker_id]
            relevant_attacker_rule = "possession_player"
        else:
            relevant_attacker_id = nearest_id
            relevant_attacker_xy = nearest_xy
            relevant_attacker_rule = "nearest_opponent"

        dist_ball = distance2(player_xy, ball_xy) if player_xy and ball_xy else None
        vel = _velocity_for_player(con, match_id, player_id, ts, period)
        speed = math.hypot(*vel) if vel else None

        # Period-aware defended goal from SkillCorner home_team_side (D2 fix).
        match_info = con.execute("SELECT pitch_length FROM matches WHERE match_id = ?", [match_id]).fetchone()
        pitch_l = float(match_info[0]) if match_info and match_info[0] else None
        team_side = con.execute(
            "SELECT side FROM teams WHERE match_id = ? AND team_id = ?",
            [match_id, player["team_id"]],
        ).fetchone()
        attacking_side = team_attacking_side(
            team_side[0] if team_side else None, period, _home_team_side(con, match_id)
        )
        own_goal = own_goal_xy(attacking_side, pitch_l) if pitch_l else None

        goal_side = (
            goal_side_indicator(player_xy, relevant_attacker_xy, own_goal)
            if own_goal
            else goal_side_indicator(None, None)
        )
        dist_own_goal = distance2(player_xy, own_goal) if player_xy and own_goal else None

        # facing_v2 (docs/architecture.md): needs provider joints with per-joint uncertainty.
        facing_info = resolve_facing(pose_data.get("joints"), FACING_POLICY)
        resolved_facing = facing_info["facing_deg"]

        bearing_to_ball = target_bearing_deg(player_xy, ball_xy)
        bearing_to_attacker = target_bearing_deg(player_xy, relevant_attacker_xy)
        bearing_to_goal = target_bearing_deg(player_xy, own_goal) if own_goal else None
        angle_to_ball = angular_alignment_error_deg(resolved_facing, bearing_to_ball)
        angle_to_attacker = angular_alignment_error_deg(resolved_facing, bearing_to_attacker)
        angle_to_goal = angular_alignment_error_deg(resolved_facing, bearing_to_goal)
        axis_to_ball = orientation_to_target_deg(facing_info.get("body_axis_deg"), player_xy, ball_xy)

        if pose:
            drs = defensive_readiness_score(
                spatial=spatial_pressure_score(dist_ball, nearest_dist),
                orientation=orientation_score(angle_to_ball),
                stance=stance_score(pose.get("left_knee_deg"), pose.get("right_knee_deg"), pose.get("stance_width_m")),
                movement=movement_readiness_score(speed),
                confidence=facing_info.get("orientation_confidence"),
            )
            drs["quality"]["pose_confidence"] = pose.get("pose_confidence")
            drs["quality"]["facing_status"] = facing_info["status"]
        else:
            drs = None

    def r(value: float | None, digits: int) -> float | None:
        """Round a value to `digits`, keeping `None`."""
        return round(value, digits) if value is not None else None

    return {
        "schema_version": SCHEMA_VERSION,
        "metric_versions": {"facing": RESOLVER_VERSION, "drs": DRS_VERSION},
        "timestamp_ms": ts,
        "requested_timestamp_ms": timestamp_ms,
        "period": period,
        "period_resolution": when["period_resolution"],
        "clock_ms": to_clock(period, ts, clocks),
        "player": player,
        "tracking": {"x": tr[0], "y": tr[1], "is_detected": tr[2]} if tr else None,
        "ball": {"x": ball[0], "y": ball[1], "z": ball[2], "is_detected": ball[3]} if ball else None,
        "pose": pose,
        "pose_age_ms": pose_age_ms if pose is not None else None,
        "skeleton": skeleton,
        "skeleton_timestamp_ms": pose_data["skeleton_timestamp_ms"],
        "skeleton_age_ms": pose_data["skeleton_age_ms"],
        "facing": facing_info,
        "context": {
            "attacking_side": attacking_side,
            "own_goal_xy": list(own_goal) if own_goal else None,
            "distance_to_ball_m": r(dist_ball, 2),
            "nearest_opponent_id": nearest_id,
            "distance_to_nearest_opponent_m": r(nearest_dist, 2),
            "relevant_attacker_id": relevant_attacker_id,
            "relevant_attacker_rule": relevant_attacker_rule,
            "distance_to_relevant_attacker_m": r(distance2(player_xy, relevant_attacker_xy), 2)
            if (player_xy and relevant_attacker_xy)
            else None,
            "distance_to_own_goal_m": r(dist_own_goal, 2),
            "speed_mps": r(speed, 2),
            "velocity_mps": [r(vel[0], 2), r(vel[1], 2)] if vel else None,
            "orientation_to_ball_deg": r(angle_to_ball, 1),
            "axis_to_ball_deg": r(axis_to_ball, 1),
            "bearing_to_ball_deg": r(bearing_to_ball, 1),
            "orientation_to_attacker_deg": r(angle_to_attacker, 1),
            "bearing_to_attacker_deg": r(bearing_to_attacker, 1),
            "orientation_to_goal_deg": r(angle_to_goal, 1),
            "bearing_to_goal_deg": r(bearing_to_goal, 1),
            "goal_side": goal_side,
        },
        "drs": drs,
    }


def player_timeline(
    match_id: int,
    player_id: int,
    center_ms: int,
    window_ms: int = 30000,
    period: int | None = None,
    timebase: str = "match",
) -> dict[str, Any]:
    """Every measured pose observation in the window, within ONE period.

    `stance_score` is the experimental stance component; pose confidence is reported
    beside it and is no longer averaged into a "readiness" value (docs/methods-and-metrics.md).
    """
    require_configured_match(match_id)
    with connect() as con:
        clocks = period_clocks(con, match_id)
        when = resolve_time(clocks, center_ms, period, timebase)
        center = when["timestamp_ms"]
        start, end = max(0, center - window_ms), center
        rows = _rows_to_dicts(
            con.execute(
                """
                SELECT timestamp_ms, left_knee_deg, right_knee_deg, stance_width_m,
                       pose_confidence, trunk_lean_deg
                FROM pose_metrics
                WHERE match_id = ? AND player_id = ? AND period = ? AND timestamp_ms BETWEEN ? AND ?
                ORDER BY timestamp_ms
                """,
                [match_id, player_id, when["period"], start, end],
            )
        )
    result = []
    for row in rows:
        ts = int(row["timestamp_ms"])
        stance = stance_score(row["left_knee_deg"], row["right_knee_deg"], row["stance_width_m"])
        result.append(
            {
                "timestamp_ms": ts,
                "clock_ms": to_clock(when["period"], ts, clocks),
                "stance_score": round(stance, 1) if stance is not None else None,
                "readiness": round(stance, 1) if stance is not None else None,
                "left_knee_deg": row["left_knee_deg"],
                "right_knee_deg": row["right_knee_deg"],
                "pose_confidence": row["pose_confidence"],
            }
        )
    return {
        "schema_version": SCHEMA_VERSION,
        "period": when["period"],
        "period_resolution": when["period_resolution"],
        "start_ms": start,
        "end_ms": end,
        "points": result,
        "sampling": "all_observations",
        "source_rate_hz": 25,
        "readiness_definition": "stance_score (EXPERIMENTAL); confidence reported separately",
    }


EVENT_FIELDS = (
    "event_id",
    "event_type",
    "event_subtype",
    "player_id",
    "team_id",
    "frame",
    "frame_end",
    "timestamp_ms",
    "end_timestamp_ms",
    "attacking_side",
    "pressure",
    "time_to_impact",
    "passing_option_ease",
    "epv_total",
)


def _event_fields(con: duckdb.DuckDBPyConnection) -> str:
    """Select event fields, using null for optional columns missing from an older store."""
    columns = _columns(con, "dynamic_events")
    return ", ".join(column if column in columns else f"NULL AS {column}" for column in EVENT_FIELDS)


def _display_event(row: dict[str, Any], clocks: Sequence[PeriodClock]) -> None:
    """Attach source fields, pitch-space start coordinates and the period-aware playback clock."""
    try:
        raw = json.loads(row.pop("raw_json")) or {}
    except (ValueError, TypeError):
        raw = {}
    row["raw"] = raw
    side = row.get("attacking_side") or raw.get("attacking_side")
    pitch = event_xy_to_tracking(_finite(raw.get("x_start")), _finite(raw.get("y_start")), side)
    row["x_start_pitch"], row["y_start_pitch"] = pitch if pitch else (None, None)
    row["clock_ms"] = to_clock(row["period"], row.get("timestamp_ms"), clocks)


def match_events(
    match_id: int,
    *,
    period: int | None = None,
    event_type: str | None = None,
    player_id: int | None = None,
    clock_ms: int | None = None,
    offset: int = 0,
    limit: int = 24,
) -> dict[str, Any]:
    """Return a paginated, time-indexed event list, optionally around a playback-clock moment."""
    require_configured_match(match_id)
    with connect() as con:
        if not con.execute("SELECT 1 FROM matches WHERE match_id = ?", [match_id]).fetchone():
            raise KeyError(f"Match {match_id} is not processed")
        clocks = period_clocks(con, match_id)
        event_period = _period_expr(con, "dynamic_events")
        select = _event_fields(con)
        clauses = ["match_id = ?", "timestamp_ms IS NOT NULL", f"{event_period} IS NOT NULL"]
        params: list[Any] = [match_id]
        for column, value in ((event_period, period), ("event_type", event_type), ("player_id", player_id)):
            if value is not None:
                clauses.append(f"{column} = ?")
                params.append(value)
        window = None
        if clock_ms is not None and clocks:
            when = resolve_time(clocks, clock_ms, None, "playback")
            clock = next(c for c in clocks if c.period == when["period"])
            start = max(clock.start_timestamp_ms, when["timestamp_ms"] - 15_000)
            end = min(clock.end_timestamp_ms, when["timestamp_ms"] + 15_000)
            clauses.extend((f"{event_period} = ?", "timestamp_ms BETWEEN ? AND ?"))
            params.extend((clock.period, start, end))
            window = {"period": clock.period, "start_timestamp_ms": start, "end_timestamp_ms": end}
        where = " AND ".join(clauses)
        total = con.execute(f"SELECT COUNT(*) FROM dynamic_events WHERE {where}", params).fetchone()[0]
        rows = _rows_to_dicts(
            con.execute(
                f"""SELECT {select}, raw_json, {event_period} AS period FROM dynamic_events
                    WHERE {where} ORDER BY period, timestamp_ms, row_number LIMIT ? OFFSET ?""",
                [*params, limit, offset],
            )
        )
        types = con.execute(
            """SELECT DISTINCT event_type FROM dynamic_events
               WHERE match_id = ? AND event_type IS NOT NULL ORDER BY event_type""",
            [match_id],
        ).fetchall()
    for row in rows:
        _display_event(row, clocks)
    return {
        "match_id": match_id,
        "schema_version": SCHEMA_VERSION,
        "total": total,
        "event_types": [row[0] for row in types],
        "window": window,
        "events": rows,
    }


def event_context(
    match_id: int, timestamp_ms: int, period: int | None = None, timebase: str = "match"
) -> dict[str, Any]:
    """Nearest SkillCorner events and the containing phase, within one period.

    EPV/pressure fields are SOURCE values populated only on `player_possession`
    rows and stay null elsewhere. Event XY is un-mirrored into tracking coordinates
    (`x_start_pitch`, `y_start_pitch`) using the row's `attacking_side`.
    """
    require_configured_match(match_id)
    with connect() as con:
        clocks = period_clocks(con, match_id)
        when = resolve_time(clocks, timestamp_ms, period, timebase)
        ts, per = when["timestamp_ms"], when["period"]
        event_period = _period_expr(con, "dynamic_events")
        phase_period = _period_expr(con, "phases_of_play")
        select = _event_fields(con)
        rows = _rows_to_dicts(
            con.execute(
                f"""
                SELECT {select}, row_number, raw_json, {event_period} AS period FROM dynamic_events
                WHERE match_id = ? AND timestamp_ms IS NOT NULL AND {event_period} = ?
                ORDER BY ABS(timestamp_ms - ?), row_number LIMIT 8
                """,
                [match_id, per, ts],
            )
        )
        period_end = next((c.end_frame for c in clocks if c.period == per), None)
        # Containment by the globally unique tracking frame: a phase labelled period 1 can
        # end on a period-2 frame (anomaly A1), whose match-clock time belongs to period 2.
        frame_row = con.execute(
            """SELECT frame FROM tracking_ball WHERE match_id = ? AND period = ? AND timestamp_ms IS NOT NULL
               ORDER BY ABS(timestamp_ms - ?), timestamp_ms LIMIT 1""",
            [match_id, per, ts],
        ).fetchone()
        phase_rows = (
            []
            if not frame_row
            else _rows_to_dicts(
                con.execute(
                    f"""
                SELECT *, {phase_period} AS resolved_period FROM phases_of_play
                WHERE match_id = ? AND {phase_period} = ? AND start_frame IS NOT NULL
                  AND ? >= start_frame AND ? < COALESCE(end_frame, start_frame + 1)
                ORDER BY start_frame DESC LIMIT 1
                """,
                    [match_id, per, frame_row[0], frame_row[0]],
                )
            )
        )
    for row in rows:
        _display_event(row, clocks)
    for row in phase_rows:
        try:
            row["raw"] = json.loads(row.pop("raw_json"))
        except Exception:
            row["raw"] = {}
        row["period"] = row.pop("resolved_period")
        crosses = period_end is not None and row.get("end_frame") is not None and row["end_frame"] > period_end
        row["crosses_period_boundary"] = bool(crosses)
    return {
        "schema_version": SCHEMA_VERSION,
        "period": per,
        "period_resolution": when["period_resolution"],
        "timestamp_ms": ts,
        "events": rows,
        "phases": phase_rows,
    }


def player_running_posture(match_id: int, player_id: int) -> dict[str, Any]:
    """Read valid running steps for one roster member and fetch only the modal skeletons.

    Raises:
        KeyError: if the player is absent from this match.
    """
    with connect() as con:
        ids = [match_id, player_id]
        if not con.execute("SELECT 1 FROM players WHERE match_id=? AND player_id=?", ids).fetchone():
            raise KeyError(f"Unknown player {player_id} in match {match_id}")
        rows = _rows_to_dicts(
            con.execute(
                """
            WITH ordered AS (
                SELECT period, timestamp_ms, (timestamp_ms - lag(timestamp_ms) OVER w) / 1000.0 AS dt,
                       x - lag(x) OVER w AS dx, y - lag(y) OVER w AS dy
                FROM tracking_players WHERE match_id=? AND player_id=? AND period IS NOT NULL
                WINDOW w AS (PARTITION BY period ORDER BY timestamp_ms)
            ), steps AS (
                SELECT period, timestamp_ms, sqrt(power(dx,2)+power(dy,2))/dt AS speed_mps
                FROM ordered WHERE dt BETWEEN ? AND ?
            ), poses AS (
                SELECT period, timestamp_ms, source_observation, trunk_lean_deg, left_knee_deg, right_knee_deg,
                       pose_confidence FROM pose_metrics WHERE match_id=? AND player_id=?
            )
            SELECT s.*, p.timestamp_ms AS pose_timestamp_ms, p.source_observation, p.trunk_lean_deg,
                   p.left_knee_deg, p.right_knee_deg, p.pose_confidence
            FROM steps s LEFT JOIN poses p ON p.period=s.period
               AND p.timestamp_ms BETWEEN s.timestamp_ms-? AND s.timestamp_ms+?
            WHERE s.speed_mps BETWEEN ? AND ?
            QUALIFY row_number() OVER (PARTITION BY s.period,s.timestamp_ms
              ORDER BY abs(p.timestamp_ms-s.timestamp_ms), p.timestamp_ms, p.source_observation)=1
        """,
                [
                    *ids,
                    MIN_STEP_DT_S,
                    MAX_STEP_DT_S,
                    *ids,
                    running_posture.POSE_TOLERANCE_MS,
                    running_posture.POSE_TOLERANCE_MS,
                    HIGH_INTENSITY_MPS,
                    MAX_REASONABLE_SPEED_MPS,
                ],
            )
        )
        bands = running_posture.running_modes(rows)
        for band in bands.values():
            example = band["example"]
            if example:
                joints = con.execute(
                    """SELECT joints_json FROM pose_skeletons
                    WHERE match_id=? AND player_id=? AND source_observation=? AND period=? AND timestamp_ms=?""",
                    [*ids, example.pop("source_observation"), example["period"], example["pose_timestamp_ms"]],
                ).fetchone()
                example["skeleton"] = (normalized_joints(joints[0]) or None) if joints else None
    return {
        "match_id": match_id,
        "player_id": player_id,
        "lineage": "DERIVED",
        "metric_version": running_posture.VERSION,
        "bands": bands,
    }
