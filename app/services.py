from __future__ import annotations

import json
import math
from collections import defaultdict
from typing import Any

from .db import connect
from .config import SETTINGS
from .pose_playback import pose_window, pose_at
from .metrics import (
    angular_alignment_error_deg,
    defensive_readiness_score,
    distance2,
    goal_side_indicator,
    movement_readiness_score,
    orientation_score,
    orientation_to_target_deg,
    resolve_body_facing,
    spatial_pressure_score,
    stance_score,
    target_bearing_deg,
)
from .performance import (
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


def _rows_to_dicts(cursor) -> list[dict[str, Any]]:
    cols = [c[0] for c in cursor.description]
    return [dict(zip(cols, row)) for row in cursor.fetchall()]


def list_matches() -> list[dict[str, Any]]:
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


def match_meta(match_id: int) -> dict[str, Any]:
    with connect() as con:
        match_rows = _rows_to_dicts(con.execute("SELECT * FROM matches WHERE match_id = ?", [match_id]))
        if not match_rows:
            raise KeyError(f"Unknown match {match_id}")
        teams = _rows_to_dicts(con.execute("SELECT * FROM teams WHERE match_id = ? ORDER BY side", [match_id]))
        players = _rows_to_dicts(
            con.execute(
                """SELECT player_id, team_id, number, first_name, last_name,
                          short_name, position_name, position_group
                   FROM players WHERE match_id = ? ORDER BY team_id, number NULLS LAST, short_name""",
                [match_id],
            )
        )
        bounds = con.execute(
            "SELECT MIN(timestamp_ms), MAX(timestamp_ms) FROM tracking_ball WHERE match_id = ?",
            [match_id],
        ).fetchone()
        result = match_rows[0]
        result["teams"] = teams
        result["players"] = players
        result["min_timestamp_ms"] = bounds[0] if bounds else 0
        result["max_timestamp_ms"] = bounds[1] if bounds else 0
        result["first_pose_timestamp_ms"] = con.execute(
            "SELECT MIN(timestamp_ms) FROM pose_metrics WHERE match_id=?", [match_id]
        ).fetchone()[0]
        return result


def tracking_segment(match_id: int, start_ms: int, duration_ms: int = 30000, include_pose: bool = False) -> dict[str, Any]:
    duration_ms = max(1000, min(duration_ms, 120000))
    end_ms = start_ms + duration_ms
    with connect() as con:
        players = _rows_to_dicts(
            con.execute(
                """
                WITH base AS (
                    SELECT timestamp_ms, frame, period, player_id, x, y, is_detected,
                           LAG(timestamp_ms) OVER w AS prev_ts,
                           LAG(x) OVER w AS prev_x,
                           LAG(y) OVER w AS prev_y
                    FROM tracking_players
                    WHERE match_id = ? AND timestamp_ms BETWEEN ? AND ?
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
                WHERE timestamp_ms BETWEEN ? AND ?
                ORDER BY timestamp_ms, player_id
                """,
                [match_id, max(0, start_ms - 300), end_ms, start_ms, end_ms],
            )
        )
        balls = _rows_to_dicts(
            con.execute(
                """
                SELECT timestamp_ms, frame, period, x, y, z, is_detected,
                       possession_player_id, possession_group
                FROM tracking_ball
                WHERE match_id = ? AND timestamp_ms BETWEEN ? AND ?
                ORDER BY timestamp_ms
                """,
                [match_id, start_ms, end_ms],
            )
        )
        poses = pose_window(con, match_id, start_ms, end_ms) if include_pose else None
    grouped: dict[int, dict[str, Any]] = {}
    for row in players:
        ts = int(row["timestamp_ms"])
        grouped.setdefault(ts, {"timestamp_ms": ts, "frame": row["frame"], "period": row["period"], "players": []})
        grouped[ts]["players"].append({k: row[k] for k in ("player_id", "x", "y", "is_detected", "speed_mps")})
    for ball in balls:
        ts = int(ball["timestamp_ms"])
        frame = grouped.setdefault(ts, {"timestamp_ms": ts, "frame": ball["frame"], "period": ball["period"], "players": []})
        frame["ball"] = {k: ball[k] for k in ("x", "y", "z", "is_detected", "possession_player_id", "possession_group")}
    frames = [grouped[k] for k in sorted(grouped)]
    result = {"match_id": match_id, "start_ms": start_ms, "end_ms": end_ms, "frames": frames}
    if include_pose:
        result.update(pose_schema_version="1", pose_samples=poses)
    return result


def _finite(value: Any) -> float | None:
    try:
        if value is None:
            return None
        v = float(value)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def _round(value: Any, digits: int = 1) -> float | None:
    v = _finite(value)
    return round(v, digits) if v is not None else None


def performance_review(match_id: int) -> dict[str, Any]:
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
                           LAG(speed_mps >= ?) OVER (PARTITION BY player_id, period ORDER BY timestamp_ms) AS prev_sprint
                    FROM speed_steps
                ),
                physical AS (
                    SELECT player_id,
                           SUM(step_m) AS distance_m,
                           SUM(dt_s) AS sample_seconds,
                           SUM(CASE WHEN speed_mps >= ? THEN step_m ELSE 0 END) AS high_intensity_distance_m,
                           SUM(CASE WHEN speed_mps >= ? THEN step_m ELSE 0 END) AS sprint_distance_m,
                           SUM(CASE WHEN speed_mps >= ? AND COALESCE(prev_hi, false) = false THEN 1 ELSE 0 END) AS high_intensity_count,
                           SUM(CASE WHEN speed_mps >= ? AND COALESCE(prev_sprint, false) = false THEN 1 ELSE 0 END) AS sprint_count,
                           MAX(speed_mps) AS max_speed_mps,
                           QUANTILE_CONT(speed_mps, 0.99) AS psv99_mps,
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
            "team_name": teams.get(int(row["team_id"]), {}).get("short_name") if row.get("team_id") is not None else None,
            "number": row.get("number"),
            "short_name": row.get("short_name") or f"{row.get('first_name') or ''} {row.get('last_name') or ''}".strip(),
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
        team_summaries.append({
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
        })

    return {
        "schema_version": "1.0",
        "match_id": match_id,
        "metric_version": MODEL_VERSION,
        "label": "EXPERIMENTAL",
        "lineage": "DERIVED",
        "thresholds": {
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


def _nearest_tracking_timestamp(con, match_id: int, timestamp_ms: int) -> int | None:
    row = con.execute(
        """
        SELECT timestamp_ms FROM tracking_ball
        WHERE match_id = ? ORDER BY ABS(timestamp_ms - ?) LIMIT 1
        """,
        [match_id, timestamp_ms],
    ).fetchone()
    return int(row[0]) if row else None


def _speed_for_player(con, match_id: int, player_id: int, ts: int) -> float | None:
    rows = con.execute(
        """
        SELECT timestamp_ms, x, y FROM tracking_players
        WHERE match_id = ? AND player_id = ? AND timestamp_ms BETWEEN ? AND ?
        ORDER BY ABS(timestamp_ms - ?) LIMIT 2
        """,
        [match_id, player_id, ts - 300, ts + 300, ts],
    ).fetchall()
    if len(rows) < 2:
        return None
    a, b = sorted(rows, key=lambda r: r[0])[:2]
    dt = (b[0] - a[0]) / 1000.0
    if dt <= 0:
        return None
    return math.hypot(b[1] - a[1], b[2] - a[2]) / dt


def _velocity_for_player(con, match_id: int, player_id: int, ts: int) -> tuple[float, float] | None:
    rows = con.execute(
        """
        SELECT timestamp_ms, x, y FROM tracking_players
        WHERE match_id = ? AND player_id = ? AND timestamp_ms BETWEEN ? AND ?
        ORDER BY ABS(timestamp_ms - ?) LIMIT 2
        """,
        [match_id, player_id, ts - 300, ts + 300, ts],
    ).fetchall()
    if len(rows) < 2:
        return None
    a, b = sorted(rows, key=lambda r: r[0])[:2]
    dt = (b[0] - a[0]) / 1000.0
    if dt <= 0:
        return None
    return ((b[1] - a[1]) / dt, (b[2] - a[2]) / dt)


def player_snapshot(match_id: int, player_id: int, timestamp_ms: int) -> dict[str, Any]:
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
        ts = _nearest_tracking_timestamp(con, match_id, timestamp_ms)
        if ts is None:
            return {"player": player, "timestamp_ms": timestamp_ms, "pose": None, "drs": None}
        tr = con.execute(
            """SELECT x, y, is_detected FROM tracking_players
               WHERE match_id = ? AND player_id = ? AND timestamp_ms = ? LIMIT 1""",
            [match_id, player_id, ts],
        ).fetchone()
        ball = con.execute(
            "SELECT x, y, z, is_detected FROM tracking_ball WHERE match_id = ? AND timestamp_ms = ? LIMIT 1",
            [match_id, ts],
        ).fetchone()
        period = con.execute(
            "SELECT period FROM tracking_ball WHERE match_id=? AND timestamp_ms=? LIMIT 1",
            [match_id, ts],
        ).fetchone()[0]
        pose_data = pose_at(con, match_id, player_id, timestamp_ms, period)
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
            WHERE tp.match_id = ? AND tp.timestamp_ms = ? AND p.team_id <> ?
            """,
            [match_id, ts, player["team_id"]],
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

        # Relevant attacker policy (Spec 09)
        poss_row = con.execute(
            "SELECT possession_player_id FROM tracking_ball WHERE match_id = ? AND timestamp_ms = ? LIMIT 1",
            [match_id, ts],
        ).fetchone()
        poss_player_id = poss_row[0] if poss_row and poss_row[0] is not None else None
        if poss_player_id is not None and int(poss_player_id) in opp_dict:
            relevant_attacker_id = int(poss_player_id)
            relevant_attacker_xy = opp_dict[relevant_attacker_id]
            relevant_attacker_rule = "possession_player"
        else:
            relevant_attacker_id = nearest_id
            relevant_attacker_xy = nearest_xy
            relevant_attacker_rule = "nearest_opponent"

        dist_ball = distance2(player_xy, ball_xy) if player_xy and ball_xy else None
        speed = _speed_for_player(con, match_id, player_id, ts)
        vel = _velocity_for_player(con, match_id, player_id, ts)

        # Team defensive goal orientation
        match_info = con.execute(
            "SELECT pitch_length, pitch_width FROM matches WHERE match_id = ?",
            [match_id],
        ).fetchone()
        pitch_l = float(match_info[0]) if match_info and match_info[0] else 105.0
        team_side = con.execute(
            "SELECT side FROM teams WHERE match_id = ? AND team_id = ?",
            [match_id, player["team_id"]],
        ).fetchone()
        is_home = bool(team_side and team_side[0] == "home")
        own_goal_xy = (-pitch_l / 2.0, 0.0) if is_home else (pitch_l / 2.0, 0.0)

        # Goal-side indicator calculation
        goal_side = goal_side_indicator(player_xy, relevant_attacker_xy, own_goal_xy)
        dist_own_goal = distance2(player_xy, own_goal_xy) if player_xy else None

        # Facing direction disambiguation resolver
        if skeleton:
            facing_info = resolve_body_facing(skeleton, velocity_xy=vel, ball_xy=ball_xy, player_xy=player_xy)
        elif pose:
            axis = pose.get("body_axis_deg")
            facing_info = {
                "body_axis_deg": axis,
                "facing_deg": axis,
                "orientation_confidence": pose.get("pose_confidence"),
                "resolution_method": "pose_metrics_axis",
                "is_ambiguous": True,
            }
        else:
            facing_info = {
                "body_axis_deg": None,
                "facing_deg": None,
                "orientation_confidence": None,
                "resolution_method": "missing_pose",
                "is_ambiguous": True,
            }

        resolved_facing = facing_info.get("facing_deg")

        # Bearings and alignment errors
        bearing_to_ball = target_bearing_deg(player_xy, ball_xy)
        bearing_to_attacker = target_bearing_deg(player_xy, relevant_attacker_xy)
        bearing_to_goal = target_bearing_deg(player_xy, own_goal_xy)

        angle_to_ball = (
            angular_alignment_error_deg(resolved_facing, bearing_to_ball)
            if resolved_facing is not None
            else orientation_to_target_deg(facing_info.get("body_axis_deg"), player_xy, ball_xy)
        )
        angle_to_attacker = (
            angular_alignment_error_deg(resolved_facing, bearing_to_attacker)
            if resolved_facing is not None
            else None
        )
        angle_to_goal = (
            angular_alignment_error_deg(resolved_facing, bearing_to_goal)
            if resolved_facing is not None
            else None
        )

        if pose:
            orient = orientation_score(angle_to_ball)
            stance = stance_score(pose.get("left_knee_deg"), pose.get("right_knee_deg"), pose.get("stance_width_m"))
            movement = movement_readiness_score(speed)
            spatial = spatial_pressure_score(dist_ball, nearest_dist)
            confidence = facing_info.get("orientation_confidence") or pose.get("pose_confidence")
            drs = defensive_readiness_score(
                spatial=spatial,
                orientation=orient,
                stance=stance,
                movement=movement,
                confidence=confidence,
            )
        else:
            drs = None

    return {
        "timestamp_ms": ts,
        "requested_timestamp_ms": timestamp_ms,
        "player": player,
        "tracking": {"x": tr[0], "y": tr[1], "is_detected": tr[2]} if tr else None,
        "ball": {"x": ball[0], "y": ball[1], "z": ball[2], "is_detected": ball[3]} if ball else None,
        "pose": pose,
        "pose_age_ms": pose_age_ms if pose is not None else None,
        "skeleton": skeleton,
        "skeleton_timestamp_ms": pose_data["skeleton_timestamp_ms"],
        "skeleton_age_ms": pose_data["skeleton_age_ms"],
        "period": period,
        "facing": facing_info,
        "context": {
            "distance_to_ball_m": round(dist_ball, 2) if dist_ball is not None else None,
            "nearest_opponent_id": nearest_id,
            "distance_to_nearest_opponent_m": round(nearest_dist, 2) if nearest_dist is not None else None,
            "relevant_attacker_id": relevant_attacker_id,
            "relevant_attacker_rule": relevant_attacker_rule,
            "distance_to_relevant_attacker_m": round(distance2(player_xy, relevant_attacker_xy), 2) if (player_xy and relevant_attacker_xy) else None,
            "distance_to_own_goal_m": round(dist_own_goal, 2) if dist_own_goal is not None else None,
            "speed_mps": round(speed, 2) if speed is not None else None,
            "orientation_to_ball_deg": round(angle_to_ball, 1) if angle_to_ball is not None else None,
            "bearing_to_ball_deg": round(bearing_to_ball, 1) if bearing_to_ball is not None else None,
            "orientation_to_attacker_deg": round(angle_to_attacker, 1) if angle_to_attacker is not None else None,
            "bearing_to_attacker_deg": round(bearing_to_attacker, 1) if bearing_to_attacker is not None else None,
            "orientation_to_goal_deg": round(angle_to_goal, 1) if angle_to_goal is not None else None,
            "bearing_to_goal_deg": round(bearing_to_goal, 1) if bearing_to_goal is not None else None,
            "goal_side": goal_side,
        },
        "drs": drs,
    }


def player_timeline(match_id: int, player_id: int, center_ms: int, window_ms: int = 30000) -> dict[str, Any]:
    start, end = max(0, center_ms - window_ms), center_ms
    with connect() as con:
        rows = _rows_to_dicts(
            con.execute(
                """
                SELECT timestamp_ms, left_knee_deg, right_knee_deg, stance_width_m,
                       pose_confidence, trunk_lean_deg
                FROM pose_metrics
                WHERE match_id = ? AND player_id = ? AND timestamp_ms BETWEEN ? AND ?
                ORDER BY timestamp_ms
                """,
                [match_id, player_id, start, end],
            )
        )
    result = []
    for row in rows:
        ts = int(row["timestamp_ms"])
        stance = stance_score(row["left_knee_deg"], row["right_knee_deg"], row["stance_width_m"])
        conf = row["pose_confidence"]
        vals = [v for v in (stance, conf) if v is not None]
        readiness = sum(vals) / len(vals) if vals else None
        result.append({
            "timestamp_ms": ts,
            "readiness": round(readiness, 1) if readiness is not None else None,
            "left_knee_deg": row["left_knee_deg"],
            "right_knee_deg": row["right_knee_deg"],
            "pose_confidence": conf,
        })
    return {"start_ms": start, "end_ms": end, "points": result,
            "sampling": "all_observations", "source_rate_hz": 25}


def event_context(match_id: int, timestamp_ms: int) -> dict[str, Any]:
    with connect() as con:
        rows = _rows_to_dicts(
            con.execute(
                """
                SELECT * FROM dynamic_events
                WHERE match_id = ? AND timestamp_ms IS NOT NULL
                ORDER BY ABS(timestamp_ms - ?) LIMIT 8
                """,
                [match_id, timestamp_ms],
            )
        )
        phase_rows = _rows_to_dicts(
            con.execute(
                """
                SELECT * FROM phases_of_play
                WHERE match_id = ? AND
                      ((start_timestamp_ms IS NOT NULL AND end_timestamp_ms IS NOT NULL
                        AND ? BETWEEN start_timestamp_ms AND end_timestamp_ms)
                       OR (start_timestamp_ms IS NOT NULL AND ABS(start_timestamp_ms - ?) < 1500))
                ORDER BY ABS(COALESCE(start_timestamp_ms, 0) - ?) LIMIT 2
                """,
                [match_id, timestamp_ms, timestamp_ms, timestamp_ms],
            )
        )
    for row in rows:
        try:
            row["raw"] = json.loads(row.pop("raw_json"))
        except Exception:
            row["raw"] = {}
    for row in phase_rows:
        try:
            row["raw"] = json.loads(row.pop("raw_json"))
        except Exception:
            row["raw"] = {}
    return {"events": rows, "phases": phase_rows}
