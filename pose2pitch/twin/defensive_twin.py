"""Bounded read-only data access for the Defensive Twin workspace."""

from __future__ import annotations

import math
from bisect import bisect_right
from collections import defaultdict
from typing import Any

import duckdb

from pose2pitch.body.biomechanics import posture
from pose2pitch.twin.defensive_context import tactical_context
from pose2pitch.space.kinematics import causal_velocity
from pose2pitch.space.pitch_geometry import own_goal_xy, team_attacking_side
from pose2pitch.data.pose_playback import provider_joints
from pose2pitch.body.readiness import readiness
from pose2pitch.data.services import _home_team_side, _rows_to_dicts, period_clocks
from pose2pitch.data.sync import to_clock

TWIN_VERSION = "defensive_twin_v1"
HORIZONS_MS = (300, 500, 1000, 1500, 2000)
POSE_HISTORY_MS = 1_200
POSE_MAX_AGE_MS = 39
TRACKING_MAX_AGE_MS = 99
EVENT_TYPES = ("on_ball_engagement", "off_ball_run")
PHASE_EPISODE_TYPE = "defensive_phase"


def _match(con: duckdb.DuckDBPyConnection, match_id: int) -> dict[str, Any]:
    """Load the identity, teams and dimensions of a processed competition match."""
    matches = _rows_to_dicts(
        con.execute(
            """SELECT match_id, pitch_length AS pitch_length_m, pitch_width AS pitch_width_m,
                  home_team_id, home_team_name, away_team_id, away_team_name
           FROM matches WHERE match_id = ? AND source_kind = 'skillcorner'""",
            [match_id],
        )
    )
    if not matches:
        raise KeyError(f"Match {match_id} has not been processed")
    return matches[0]


def _match_players(con: duckdb.DuckDBPyConnection, match_id: int) -> dict[int, dict[str, Any]]:
    """Index provider players and team sides by their original identifiers."""
    rows = _rows_to_dicts(
        con.execute(
            """SELECT p.player_id, p.team_id, p.number, p.position_group, t.side,
                  COALESCE(NULLIF(p.short_name, ''), NULLIF(CONCAT_WS(' ', p.first_name, p.last_name), ''),
                           CAST(p.player_id AS VARCHAR)) AS name
           FROM players p LEFT JOIN teams t USING (match_id, team_id)
           WHERE p.match_id = ? ORDER BY p.player_id""",
            [match_id],
        )
    )
    return {row["player_id"]: row for row in rows}


def _frame(con: duckdb.DuckDBPyConnection, match_id: int, period: int, timestamp_ms: int) -> dict[str, Any] | None:
    """Resolve the latest tracking-ball frame in the same period within the age limit."""
    rows = _rows_to_dicts(
        con.execute(
            """SELECT frame, timestamp_ms, x, y, is_detected AS detected, possession_player_id, possession_group
           FROM tracking_ball WHERE match_id = ? AND period = ? AND timestamp_ms BETWEEN ? AND ?
           ORDER BY timestamp_ms DESC, frame DESC LIMIT 1""",
            [match_id, period, timestamp_ms - TRACKING_MAX_AGE_MS, timestamp_ms],
        )
    )
    if not rows:
        return None
    ball = rows[0]
    xy = ball.pop("x"), ball.pop("y")
    ball["xy"] = xy if all(value is not None and math.isfinite(value) for value in xy) else None
    return ball


def _tracking(
    con: duckdb.DuckDBPyConnection, match_id: int, period: int, current_ms: int, roster: dict[int, dict[str, Any]]
) -> list[dict[str, Any]]:
    """Load tracked actors with causal motion estimates and separate detection flags."""
    groups = defaultdict(list)
    for pid, stamp, x, y, detected in con.execute(
        """SELECT player_id, timestamp_ms, x, y, is_detected FROM tracking_players
           WHERE match_id = ? AND period = ? AND timestamp_ms BETWEEN ? AND ?
           ORDER BY player_id, timestamp_ms, frame""",
        [match_id, period, current_ms - 900, current_ms],
    ).fetchall():
        if pid in roster:
            groups[pid].append((stamp, x, y, detected))
    actors = []
    for pid, observations in groups.items():
        stamp, x, y, detected = observations[-1]
        if stamp != current_ms or any(value is None or not math.isfinite(value) for value in (x, y)):
            continue
        samples = [row[:3] for row in observations]
        velocity = causal_velocity(samples, current_ms)
        earlier = causal_velocity(samples, current_ms - 400)
        detected_samples = [row[:3] for row in observations if row[3]]
        research_earlier = causal_velocity(detected_samples, current_ms - 500)
        aliases = ("vx", "vy")
        actors.append(
            {
                **roster[pid],
                "xy": (x, y),
                "detected": bool(detected),
                "velocity": tuple(velocity[k] for k in aliases) if velocity else None,
                "acceleration": tuple((velocity[k] - earlier[k]) / 0.4 for k in aliases)
                if velocity and earlier
                else None,
                "research_acceleration": tuple((velocity[k] - research_earlier[k]) / 0.5 for k in aliases)
                if velocity and research_earlier
                else None,
                "velocity_window_detected": bool(velocity) and all(bool(row[3]) for row in observations[-5:]),
                "velocity_fit_rms_m": velocity["fit_rms_m"] if velocity else None,
            }
        )
    return actors


def _pose_window(
    con: duckdb.DuckDBPyConnection, match_id: int, period: int, current_ms: int, player_id: int
) -> tuple[dict[int, dict[str, Any]], list[dict[str, Any]]]:
    """Fetch native samples for the focal history and a single causal sample for each other player."""
    curs = con.execute(
        """WITH observations AS (
             SELECT player_id, timestamp_ms, pose_frame, joints_json
             FROM pose_skeletons WHERE match_id = ? AND period = ? AND timestamp_ms BETWEEN ? AND ?
               AND (player_id = ? OR timestamp_ms >= ?)
             QUALIFY ROW_NUMBER() OVER (PARTITION BY player_id, timestamp_ms ORDER BY pose_frame DESC) = 1
           )
           SELECT player_id, timestamp_ms, pose_frame, joints_json FROM observations
           QUALIFY player_id = ? OR ROW_NUMBER() OVER (PARTITION BY player_id ORDER BY timestamp_ms DESC) = 1
           ORDER BY player_id, timestamp_ms""",
        [
            match_id,
            period,
            current_ms - POSE_HISTORY_MS,
            current_ms,
            player_id,
            current_ms - POSE_MAX_AGE_MS,
            player_id,
        ],
    )
    latest, history = {}, []
    for pid, stamp, frame, text in curs.fetchall():
        row = {
            "player_id": pid,
            "period": period,
            "timestamp_ms": stamp,
            "pose_frame": frame,
            "joints": provider_joints(text),
        }
        if pid == player_id:
            history.append(row)
        if current_ms - stamp <= POSE_MAX_AGE_MS:
            latest[pid] = row
    return latest, history


def _with_tracking_history(
    con: duckdb.DuckDBPyConnection,
    match_id: int,
    period: int,
    history: list[dict[str, Any]],
    player_id: int,
) -> None:
    """Align pose history to a causal 10 Hz tracking sample and focal velocity without filling pose gaps."""
    if not history:
        return
    by_time: dict[int, dict[int, tuple]] = defaultdict(dict)
    samples = []
    for pid, stamp, x, y, detected in con.execute(
        """SELECT player_id, timestamp_ms, x, y, is_detected FROM tracking_players
           WHERE match_id = ? AND period = ? AND timestamp_ms BETWEEN ? AND ?
           ORDER BY timestamp_ms, player_id, frame""",
        [match_id, period, history[0]["timestamp_ms"] - 499, history[-1]["timestamp_ms"]],
    ).fetchall():
        if x is None or y is None or not math.isfinite(x) or not math.isfinite(y):
            continue
        by_time[stamp][pid] = (x, y, bool(detected))
        if pid == player_id and detected:
            samples.append((stamp, x, y))
    stamps = sorted(by_time)
    velocities = {stamp: causal_velocity(samples, stamp) for stamp in stamps}
    for row in history:
        index = bisect_right(stamps, row["timestamp_ms"]) - 1
        if index < 0 or row["timestamp_ms"] - stamps[index] > TRACKING_MAX_AGE_MS:
            continue
        stamp = stamps[index]
        row["xy_observations"] = by_time[stamp]
        current = velocities[stamp]
        row["velocity_xy_mps"] = (current["vx"], current["vy"]) if current else None


def _phase(con: duckdb.DuckDBPyConnection, match_id: int, period: int, frame: int) -> dict[str, Any] | None:
    """Find the source phase whose half-open frame interval contains this sample."""
    rows = _rows_to_dicts(
        con.execute(
            """SELECT phase_index, team_in_possession_id, in_possession_phase, out_of_possession_phase
           FROM phases_of_play WHERE match_id = ? AND period = ? AND start_frame <= ? AND end_frame > ?
           ORDER BY start_frame DESC, phase_index LIMIT 1""",
            [match_id, period, frame, frame],
        )
    )
    return rows[0] if rows else None


def _active_engagement(
    con: duckdb.DuckDBPyConnection, match_id: int, period: int, frame: int, player_id: int
) -> dict[str, Any] | None:
    """Load the focal player's provider engagement and recorded outcome."""
    rows = _rows_to_dicts(
        con.execute(
            """SELECT event_id, event_subtype, timestamp_ms, end_timestamp_ms,
                  TRY_CAST(json_extract_string(raw_json, '$.player_in_possession_id') AS BIGINT) AS carrier_id,
                  NULLIF(json_extract_string(raw_json, '$.end_type'), '') AS outcome,
                  TRY_CAST(json_extract_string(raw_json, '$.lead_to_shot') AS BOOLEAN) AS lead_to_shot
           FROM dynamic_events WHERE match_id = ? AND period = ? AND event_type = 'on_ball_engagement'
             AND player_id = ? AND frame <= ? AND frame_end >= ?
           ORDER BY frame DESC, event_id LIMIT 1""",
            [match_id, period, player_id, frame, frame],
        )
    )
    return rows[0] if rows else None


def _movement(
    con: duckdb.DuckDBPyConnection,
    match_id: int,
    period: int,
    current_ms: int,
    horizon_ms: int,
    selected: dict[str, Any],
) -> dict[str, Any]:
    """Read the later detected endpoint solely for display as an observed outcome."""
    outcome_ms = current_ms + horizon_ms
    end = con.execute(
        """SELECT x, y, is_detected FROM tracking_players
           WHERE match_id = ? AND period = ? AND player_id = ? AND timestamp_ms = ?
           ORDER BY frame DESC LIMIT 1""",
        [match_id, period, selected["player_id"], outcome_ms],
    ).fetchone()
    usable = end and end[2] and all(value is not None and math.isfinite(value) for value in end[:2])
    if not selected["detected"] or not usable:
        return {"status": "unavailable", "reason": "exact_detected_outcome_required", "lineage": "DERIVED"}
    return {
        "status": "available",
        "timestamp_ms": outcome_ms,
        "xy": end[:2],
        "lineage": "DERIVED",
        "displacement_m": math.dist(selected["xy"], end[:2]),
    }


def twin_episodes(
    con: duckdb.DuckDBPyConnection,
    match_id: int,
    event_type: str | None = None,
) -> dict[str, Any]:
    """List provider-identified interactions and preserve the original event outcomes."""
    match = _match(con, match_id)
    if event_type is not None and event_type not in (*EVENT_TYPES, PHASE_EPISODE_TYPE):
        raise ValueError(f"event_type must be one of {(*EVENT_TYPES, PHASE_EPISODE_TYPE)}")
    clocks = period_clocks(con, match_id)
    names = _match_players(con, match_id)
    rows = _rows_to_dicts(
        con.execute(
            """SELECT event_id, period, event_type, event_subtype, timestamp_ms, end_timestamp_ms, player_id, team_id,
                  TRY_CAST(json_extract_string(raw_json, '$.player_in_possession_id') AS BIGINT) AS carrier_id,
                  NULLIF(json_extract_string(raw_json, '$.end_type'), '') AS outcome,
                  TRY_CAST(json_extract_string(raw_json, '$.lead_to_shot') AS BOOLEAN) AS lead_to_shot
           FROM dynamic_events WHERE match_id = ? AND period IS NOT NULL AND timestamp_ms IS NOT NULL
             AND event_type IN (SELECT UNNEST(?))
           ORDER BY period, timestamp_ms, frame, event_id""",
            [match_id, [event_type] if event_type else EVENT_TYPES],
        )
    )
    if event_type in (None, PHASE_EPISODE_TYPE):
        rows.extend(
            _rows_to_dicts(
                con.execute(
                    """SELECT NULL AS event_id, phase_index, period, ? AS event_type,
                      out_of_possession_phase AS event_subtype, start_timestamp_ms AS timestamp_ms,
                      end_timestamp_ms, NULL AS player_id, NULL AS carrier_id, NULL AS outcome, NULL AS lead_to_shot,
                      CASE WHEN team_in_possession_id = ? THEN ?
                           WHEN team_in_possession_id = ? THEN ? END AS team_id
               FROM phases_of_play
               WHERE match_id = ? AND period IS NOT NULL AND start_timestamp_ms IS NOT NULL
                 AND out_of_possession_phase IS NOT NULL AND phase_index IS NOT NULL
               ORDER BY period, start_frame, phase_index""",
                    [
                        PHASE_EPISODE_TYPE,
                        match["home_team_id"],
                        match["away_team_id"],
                        match["away_team_id"],
                        match["home_team_id"],
                        match_id,
                    ],
                )
            )
        )
    rows.sort(key=lambda row: (row["period"], row["timestamp_ms"], row["event_type"]))
    for row in rows:
        row["clock_ms"] = to_clock(row["period"], row["timestamp_ms"], clocks)
        row["player"] = names.get(row["player_id"], {}).get("name")
        row["carrier"] = names.get(row["carrier_id"], {}).get("name")
    return {"schema_version": "1.0", "match_id": match_id, "lineage": "SOURCE", "episodes": rows}


def anatomy_episodes(con: duckdb.DuckDBPyConnection, match_id: int) -> dict[str, Any]:
    """Keep recorded engagement anchors with measured pose and usable directional posture."""
    listing = twin_episodes(con, match_id, "on_ball_engagement")
    rows = con.execute(
        """WITH anchors AS (
             SELECT DISTINCT e.period, e.player_id, e.timestamp_ms
             FROM dynamic_events e
             JOIN tracking_players p USING (match_id, period, player_id, timestamp_ms)
             JOIN tracking_ball b USING (match_id, period, timestamp_ms)
             WHERE e.match_id = ? AND e.event_type = 'on_ball_engagement'
               AND isfinite(p.x) AND isfinite(p.y)
           ), requested AS (
             SELECT period, player_id, timestamp_ms AS anchor_ms, timestamp_ms - lag AS stamp
             FROM anchors CROSS JOIN UNNEST(range(?)) ages(lag)
           )
           SELECT r.period, r.player_id, r.anchor_ms, s.joints_json
           FROM requested r
           JOIN pose_skeletons s ON s.match_id = ? AND s.period = r.period
             AND s.player_id = r.player_id AND s.timestamp_ms = r.stamp
           QUALIFY ROW_NUMBER() OVER (PARTITION BY r.period, r.player_id, r.anchor_ms
                                     ORDER BY s.timestamp_ms DESC, s.pose_frame DESC) = 1""",
        [match_id, POSE_MAX_AGE_MS + 1, match_id],
    ).fetchall()
    eligible = set()
    for period, pid, stamp, text in rows:
        joints = provider_joints(text)
        # A fixed bearing tests required inputs only. The snapshot scores the actual target separately.
        if joints and readiness(posture(joints), target_bearing_deg=0)["contextual_score"] is not None:
            eligible.add((period, pid, stamp))
    listing["episodes"] = [
        row for row in listing["episodes"] if (row["period"], row["player_id"], row["timestamp_ms"]) in eligible
    ]
    return listing


def match_observation(
    con: duckdb.DuckDBPyConnection,
    match_id: int,
    period: int,
    timestamp_ms: int,
    horizon_ms: int,
    player_id: int | None,
    target_player_id: int | None,
) -> tuple[dict[str, Any], dict[int, dict[str, Any]], list[dict[str, Any]]]:
    """Return a frame and retained pose; analytical predictions do not consume the outcome overlay."""
    if horizon_ms not in HORIZONS_MS:
        raise ValueError(f"horizon_ms must be one of {HORIZONS_MS}")
    if player_id is not None and player_id == target_player_id:
        raise ValueError("the focus target must be different from the selected player")
    match = _match(con, match_id)
    roster = _match_players(con, match_id)
    for pid in (player_id, target_player_id):
        if pid is not None and pid not in roster:
            raise KeyError(f"Player {pid} is not registered for match {match_id}")
    clocks = period_clocks(con, match_id)
    bounds = next((clock for clock in clocks if clock.period == period), None)
    if bounds is None or not bounds.start_timestamp_ms <= timestamp_ms <= bounds.end_timestamp_ms:
        raise ValueError(f"timestamp_ms {timestamp_ms} is outside tracking period {period}")
    result = {
        "schema_version": "1.0",
        "metric_version": TWIN_VERSION,
        "lineage": "EXPERIMENTAL",
        "match": match,
        "period": period,
        "requested_timestamp_ms": timestamp_ms,
        "horizon_ms": horizon_ms,
        "periods": [
            {"period": c.period, "start_timestamp_ms": c.start_timestamp_ms, "end_timestamp_ms": c.end_timestamp_ms}
            for c in clocks
        ],
    }
    frame = _frame(con, match_id, period, timestamp_ms)
    if frame is None:
        return {**result, "status": "unavailable", "reason": "tracking_frame_missing"}, {}, []
    current_ms = frame.pop("timestamp_ms")
    actors = _tracking(con, match_id, period, current_ms, roster)
    phase = _phase(con, match_id, period, frame["frame"])
    focus = next((actor for actor in actors if actor["player_id"] == target_player_id), None)
    threat_team = focus["team_id"] if focus else phase["team_in_possession_id"] if phase else None
    reference = focus["xy"] if focus else frame["xy"]
    defending = sorted(
        actors,
        key=lambda a: (
            a["team_id"] == threat_team,
            not a["detected"],
            math.dist(a["xy"], reference) if reference else 0,
            a["player_id"],
        ),
    )
    selected = (
        next((a for a in actors if a["player_id"] == player_id), None)
        if player_id is not None
        else (defending[0] if defending else None)
    )
    result.update(
        {
            "timestamp_ms": current_ms,
            "clock_ms": to_clock(period, current_ms, clocks),
            "frame": frame["frame"],
            "actors": actors,
            "ball": frame,
            "selected_player_id": player_id,
        }
    )
    if selected is None:
        return {**result, "status": "unavailable", "reason": "player_not_tracked_at_frame"}, {}, []
    selected_id = selected["player_id"]
    goal = own_goal_xy(
        team_attacking_side(selected["side"], period, _home_team_side(con, match_id)), match["pitch_length_m"]
    )
    engagement = _active_engagement(con, match_id, period, frame["frame"], selected_id)
    tactical = tactical_context(selected, actors, frame, goal, target_player_id, phase, engagement)
    result.update(
        {
            "status": "available",
            "selected_player_id": selected_id,
            "tactical": tactical,
            "observed_movement": _movement(con, match_id, period, current_ms, horizon_ms, selected),
        }
    )
    latest, history = _pose_window(con, match_id, period, current_ms, selected_id)
    _with_tracking_history(con, match_id, period, history, selected_id)
    return result, latest, history
