"""Leakage-controlled player anchors for movement experiments (anchors_v1).

An anchor is `(match, period, player, t0)` on a fixed grid of the match clock with a
complete detected causal-velocity window `[t0 - 0.4 s, t0]`. Targets are detected
positions at `t0 + h`. Pose features at t0 come from the measured pose observation at
exactly `(period, t0)` (the 25 Hz grid contains every 200 ms point) — never from
later samples and never interpolated. Phase labels are attached for stratification
only: they are post-hoc annotations of whole phases and must not be used as
predictive features.
"""

from __future__ import annotations

from typing import Sequence

import duckdb
import numpy as np

from pose2pitch.data.db import fetch_arrays
from pose2pitch.space.kinematics import causal_velocity_sql
from pose2pitch.body.orientation import FacingPolicy
from pose2pitch.body.pose_features import pose_features

ANCHORS_VERSION = "anchors_v1"


def anchor_query(grid_ms: int = 1000, accel_lag_ms: int = 500, with_pose: bool = False) -> str:
    """SQL for the movement-experiment anchors.

    One row per player and grid time with causal kinematics, future positions at the
    horizons, ball, phase and (optionally) the pose at the anchor.
    """
    # Pose rows are restricted to the anchor grid *before* their JSON is aggregated: anchors
    # only exist where timestamp_ms % grid_ms = 0, so no other row can join. Without this
    # filter the full-archive pose table (~3 M joint payloads) exceeded DuckDB's memory.
    pose_cte = (
        f""",
pose AS (
    SELECT match_id, period, player_id, timestamp_ms, FIRST(joints_json ORDER BY source_observation) AS joints_json
    FROM pose_skeletons
    WHERE match_id IN (SELECT UNNEST(?)) AND joints_json IS NOT NULL AND joints_json <> 'null'
      AND timestamp_ms % {grid_ms} = 0
    GROUP BY ALL
)"""
        if with_pose
        else ""
    )
    pose_select = ", ps.joints_json" if with_pose else ""
    pose_join = (
        """LEFT JOIN pose ps ON ps.match_id = a.match_id AND ps.period = a.period AND ps.player_id = a.player_id
                   AND ps.timestamp_ms = a.timestamp_ms"""
        if with_pose
        else ""
    )
    return f"""
WITH tp AS (
    SELECT match_id, period, timestamp_ms, frame, player_id, x, y, is_detected
    FROM tracking_players
    WHERE period IS NOT NULL AND timestamp_ms IS NOT NULL AND x IS NOT NULL AND y IS NOT NULL
      AND match_id IN (SELECT UNNEST(?))
),
kin AS (SELECT *, {causal_velocity_sql(4)} FROM tp),
good AS (SELECT * FROM kin WHERE win_n = 5 AND win_span_ms = 400 AND win_detected),
grid AS (SELECT * FROM good WHERE timestamp_ms % {grid_ms} = 0),
anchors AS (
    SELECT a.*, p.vx AS vx_prev, p.vy AS vy_prev, pl.team_id, tm.side, b.possession_group,
           ph.in_possession_phase AS phase_in_possession,
           ph.out_of_possession_phase AS phase_out_of_possession
    FROM grid a
    LEFT JOIN good p ON p.match_id = a.match_id AND p.player_id = a.player_id AND p.period = a.period
                    AND p.timestamp_ms = a.timestamp_ms - {accel_lag_ms}
    JOIN players pl ON pl.match_id = a.match_id AND pl.player_id = a.player_id
    JOIN teams tm ON tm.match_id = a.match_id AND tm.team_id = pl.team_id
    LEFT JOIN tracking_ball b ON b.match_id = a.match_id AND b.period = a.period AND b.timestamp_ms = a.timestamp_ms
    -- half-open: boundary frames are shared by consecutive phases
    LEFT JOIN phases_of_play ph ON ph.match_id = a.match_id AND ph.period = a.period
                    AND a.frame >= ph.start_frame AND a.frame < ph.end_frame
){pose_cte}
,
targets AS (
    -- materialize the target time so the join below is a plain hash-key equality
    SELECT a.*, h.h AS horizon_ms, a.timestamp_ms + h.h AS target_ms
    FROM anchors a CROSS JOIN (SELECT UNNEST(?) AS h) h
)
SELECT a.match_id, a.period, a.player_id, a.team_id, a.timestamp_ms, a.frame, a.x, a.y, a.vx, a.vy,
       a.vx_prev, a.vy_prev, a.side, a.possession_group, a.phase_in_possession, a.phase_out_of_possession,
       a.horizon_ms, f.x AS x_h, f.y AS y_h{pose_select}
FROM targets a
JOIN tp f ON f.match_id = a.match_id AND f.player_id = a.player_id AND f.period = a.period
         AND f.timestamp_ms = a.target_ms AND f.is_detected
{pose_join}
ORDER BY a.match_id, a.period, a.player_id, a.timestamp_ms, a.horizon_ms
"""


def load_anchors(
    con: duckdb.DuckDBPyConnection,
    match_ids: Sequence[int],
    horizons_ms: Sequence[int],
    grid_ms: int = 1000,
    with_pose: bool = False,
) -> dict[str, np.ndarray]:
    """Load the anchors for the matches and horizons as NULL-preserving arrays, plus `in_possession`."""
    params = [list(match_ids)] + ([list(match_ids)] if with_pose else []) + [list(horizons_ms)]
    data = fetch_arrays(con.execute(anchor_query(grid_ms, with_pose=with_pose), params))
    data["in_possession"] = np.array(
        [
            None if g is None else (g == "home team" and s == "home") or (g == "away team" and s == "away")
            for g, s in zip(data["possession_group"], data["side"])
        ],
        dtype=object,
    )
    return data


POSE_FEATURE_COLUMNS = (
    "facing_status",
    "torso_facing_deg",
    "orientation_confidence",
    "head_torso_delta_deg",
    "shoulder_hip_delta_deg",
    "movement_facing_offset_deg",
    "left_knee_flexion_deg",
    "right_knee_flexion_deg",
    "stance_width_m",
    "trunk_lean_deg",
)


def attach_pose_features(data: dict[str, np.ndarray], policy: FacingPolicy = FacingPolicy()) -> dict[str, np.ndarray]:
    """Pose features from the measured observation at each anchor's (period, t0).

    Requires `load_anchors(..., with_pose=True)`. Missing pose stays None.
    """
    import json

    n = len(data["match_id"])
    columns = {name: np.full(n, None, dtype=object) for name in POSE_FEATURE_COLUMNS}
    columns["pose_present"] = np.zeros(n, dtype=bool)
    cache: dict[tuple, dict] = {}
    texts = data.get("joints_json", np.full(n, None, dtype=object))
    for i in range(n):
        text = texts[i]
        if text is None or (isinstance(text, float) and np.isnan(text)):
            continue
        key = (
            int(data["match_id"][i]),
            int(data["period"][i]),
            int(data["player_id"][i]),
            int(data["timestamp_ms"][i]),
        )
        if key not in cache:
            cache[key] = pose_features(
                json.loads(text), velocity=(float(data["vx"][i]), float(data["vy"][i])), facing_policy=policy
            )
        f = cache[key]
        columns["pose_present"][i] = True
        for name in POSE_FEATURE_COLUMNS:
            columns[name][i] = f[name]
    data.update(columns)
    data.pop("joints_json", None)
    return data
