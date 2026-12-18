"""Period-aware snapshot of one tracking frame for analytical endpoints (frame_state_v1).

Positions are SOURCE tracking XY; velocities are causal (kinematics_v1, window ending at
the frame); pose joints are the measured observation within ±20 ms of the frame in the
same period (pose runs on a 40 ms grid), or None. Nothing is interpolated.
"""

from __future__ import annotations

import json
from typing import Any

import duckdb

from pose2pitch.space.kinematics import causal_velocity
from pose2pitch.space.pitch_geometry import team_attacking_side
from pose2pitch.data.services import _home_team_side, period_clocks, resolve_time
from pose2pitch.data.sync import to_clock

FRAME_STATE_VERSION = "frame_state_v1"
POSE_TOLERANCE_MS = 20


def frame_state(
    con: duckdb.DuckDBPyConnection, match_id: int, timestamp_ms: int, period: int | None = None, timebase: str = "match"
) -> dict[str, Any]:
    """Period-aware snapshot of one tracking frame: players with causal velocity and pose, ball, possession.

    Raises:
        ValueError: if the period has no tracking frame.
    """
    clocks = period_clocks(con, match_id)
    when = resolve_time(clocks, timestamp_ms, period, timebase)
    per = when["period"]
    row = con.execute(
        """SELECT timestamp_ms, frame, x, y, z, is_detected, possession_group FROM tracking_ball
                         WHERE match_id=? AND period=? AND timestamp_ms IS NOT NULL
                         ORDER BY ABS(timestamp_ms - ?), timestamp_ms LIMIT 1""",
        [match_id, per, when["timestamp_ms"]],
    ).fetchone()
    if row is None:
        raise ValueError(f"no tracking frame in period {per}")
    ts, frame, bx, by, bz, bdet, possession_group = row
    history = con.execute(
        """SELECT tp.player_id, tp.timestamp_ms, tp.x, tp.y, tp.is_detected, pl.team_id, tm.side
                             FROM tracking_players tp
                             JOIN players pl ON pl.match_id = tp.match_id AND pl.player_id = tp.player_id
                             JOIN teams tm ON tm.match_id = tp.match_id AND tm.team_id = pl.team_id
                             WHERE tp.match_id=? AND tp.period=? AND tp.timestamp_ms BETWEEN ? AND ?
                             ORDER BY tp.player_id, tp.timestamp_ms""",
        [match_id, per, ts - 400, ts],
    ).fetchall()
    poses = {}
    for pid, pose_ts, text in con.execute(
        """SELECT player_id, timestamp_ms, joints_json FROM pose_skeletons
                                             WHERE match_id=? AND period=? AND timestamp_ms BETWEEN ? AND ?
                                             ORDER BY ABS(timestamp_ms - ?), source_observation""",
        [match_id, per, ts - POSE_TOLERANCE_MS, ts + POSE_TOLERANCE_MS, ts],
    ).fetchall():
        if pid not in poses and text not in (None, "null"):
            parsed = json.loads(text)
            if isinstance(parsed, dict) and parsed:
                poses[pid] = {"joints": parsed, "pose_timestamp_ms": pose_ts}
    home_side = _home_team_side(con, match_id)
    players: dict[int, dict[str, Any]] = {}
    samples: dict[int, list] = {}
    for pid, t, x, y, det, team, side in history:
        samples.setdefault(pid, []).append((t, x, y))
        if t == ts and x is not None and y is not None:
            players[pid] = {
                "player_id": int(pid),
                "team_id": int(team),
                "side": side,
                "x": float(x),
                "y": float(y),
                "is_detected": bool(det),
                "attacking_side": team_attacking_side(side, per, home_side),
            }
    for pid, p in players.items():
        v = causal_velocity(samples[pid], ts)
        p["velocity"] = None if v is None else [v["vx"], v["vy"]]
        pose = poses.get(pid)
        p["joints"] = pose["joints"] if pose else None
        p["pose_timestamp_ms"] = pose["pose_timestamp_ms"] if pose else None
    in_possession = {"home team": "home", "away team": "away"}.get(possession_group)
    return {
        "frame_state_version": FRAME_STATE_VERSION,
        "match_id": match_id,
        "period": per,
        "period_resolution": when["period_resolution"],
        "timestamp_ms": int(ts),
        "frame": frame,
        "clock_ms": to_clock(per, ts, clocks),
        "players": players,
        "ball": None if bx is None else {"x": bx, "y": by, "z": bz, "is_detected": bdet},
        "possession_side": in_possession,
    }
