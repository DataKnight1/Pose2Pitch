"""Pass decisions with outcome-independent choice sets (decisions_v1).

For each Dynamic Events `player_possession` ending in a pass with a targeted teammate,
the decision time is `frame_end − offset` tracking frames, and the choice set is built
from the tracking state at that frame only (positions and causal velocities over the
window ending there). The target (`player_targeted_id`) is used only as the label.
"""

from __future__ import annotations

import json
from typing import Any

import duckdb
import numpy as np

from pose2pitch.data.db import fetch_arrays
from pose2pitch.space.interception import BallParams, PlayerState
from pose2pitch.space.kinematics import causal_velocity_sql
from pose2pitch.space.opportunities import passing_options
from pose2pitch.space.pitch_geometry import attack_sign, team_attacking_side
from pose2pitch.space.reachability import MotionParams

DECISIONS_VERSION = "decisions_v1"
OPTION_FEATURES = (
    "distance",
    "progression",
    "lateral",
    "line_margin",
    "line_margin_missing",
    "receiver_advantage",
    "receiver_advantage_missing",
    "feasible",
    "value_gain",
    "receiver_detected",
)


def load_pass_decisions(
    con: duckdb.DuckDBPyConnection,
    match_id: int,
    offset_frames: int = 3,
    motion: MotionParams = MotionParams(),
    ball: BallParams = BallParams(),
) -> dict[str, Any]:
    """Completed-pass decisions of a match with their outcome-independent choice sets (decisions_v1).

    Each decision is the carrier's state `offset_frames` before release, with every
    teammate as an option. Exclusions are counted by reason in `excluded`.
    """
    events = con.execute(
        """
        SELECT event_id, period, frame_end, player_id, team_id, raw_json FROM dynamic_events
        WHERE match_id = ? AND event_type = 'player_possession' ORDER BY row_number""",
        [match_id],
    ).fetchall()
    decisions, excluded = [], {"no_target": 0, "period_mismatch": 0, "carrier_untracked": 0, "target_untracked": 0}
    wanted = {}
    for event_id, period, frame_end, carrier, team, raw_text in events:
        raw = json.loads(raw_text)
        if raw.get("end_type") != "pass" or raw.get("player_targeted_id") in (None, ""):
            continue
        target = int(float(raw["player_targeted_id"]))
        decisions.append(
            {
                "event_id": event_id,
                "period": period,
                "frame": int(frame_end) - offset_frames,
                "carrier": int(carrier),
                "team_id": int(team),
                "target": target,
                "pass_outcome": raw.get("pass_outcome"),
            }
        )
        wanted[int(frame_end) - offset_frames] = period
    if not decisions:
        return {"decisions": [], "excluded": excluded}
    frames = sorted(wanted)
    rows = fetch_arrays(
        con.execute(
            f"""
        WITH tp AS (SELECT match_id, period, timestamp_ms, frame, player_id, x, y, is_detected FROM tracking_players
                    WHERE match_id = ? AND period IS NOT NULL AND timestamp_ms IS NOT NULL AND x IS NOT NULL),
             kin AS (SELECT *, {causal_velocity_sql(4)} FROM tp)
        SELECT k.frame, k.period, k.timestamp_ms, k.player_id, k.x, k.y, k.is_detected,
               CASE WHEN k.win_n = 5 AND k.win_span_ms = 400 THEN k.vx END AS vx,
               CASE WHEN k.win_n = 5 AND k.win_span_ms = 400 THEN k.vy END AS vy,
               pl.team_id, tm.side
        FROM kin k JOIN players pl ON pl.match_id = k.match_id AND pl.player_id = k.player_id
        JOIN teams tm ON tm.match_id = k.match_id AND tm.team_id = pl.team_id
        WHERE k.frame IN (SELECT UNNEST(?))
        ORDER BY k.frame, k.player_id""",
            [match_id, frames],
        )
    )  # deterministic option order
    home_side = json.loads(con.execute("SELECT home_team_side FROM matches WHERE match_id=?", [match_id]).fetchone()[0])
    pitch_length = float(con.execute("SELECT pitch_length FROM matches WHERE match_id=?", [match_id]).fetchone()[0])
    by_frame: dict[int, list[int]] = {}
    for i, frame in enumerate(rows["frame"]):
        by_frame.setdefault(int(frame), []).append(i)
    built = []
    for d in decisions:
        idx = by_frame.get(d["frame"], [])
        if not idx or any(int(rows["period"][i]) != d["period"] for i in idx):
            excluded["period_mismatch"] += 1
            continue

        def state(i: int) -> PlayerState:
            """Player state of tracking row `i`: position and causal velocity (None when not finite)."""
            v = (rows["vx"][i], rows["vy"][i])
            return PlayerState(
                int(rows["player_id"][i]),
                (float(rows["x"][i]), float(rows["y"][i])),
                None if not np.all(np.isfinite(v)) else (float(v[0]), float(v[1])),
            )

        players = {int(rows["player_id"][i]): i for i in idx}
        if d["carrier"] not in players:
            excluded["carrier_untracked"] += 1
            continue
        if d["target"] not in players:
            excluded["target_untracked"] += 1
            continue
        carrier_i = players[d["carrier"]]
        side = rows["side"][carrier_i]
        sign = attack_sign(team_attacking_side(side, d["period"], home_side))
        mates = [state(i) for i in idx if int(rows["team_id"][i]) == d["team_id"]]
        opponents = [state(i) for i in idx if int(rows["team_id"][i]) != d["team_id"]]
        options = passing_options(state(carrier_i), mates, opponents, sign, pitch_length, motion, ball)
        detected = {int(rows["player_id"][i]): bool(rows["is_detected"][i]) for i in idx}
        for o in options:
            o["receiver_detected"] = detected.get(o["receiver_id"], False)
            o["chosen"] = o["receiver_id"] == d["target"]
        if not any(o["chosen"] for o in options):
            excluded["target_untracked"] += 1
            continue
        carrier = state(carrier_i)
        # Context kept for the pose arm; unused by the XY features.
        built.append(
            {
                **d,
                "match_id": match_id,
                "attack_sign": sign,
                "options": options,
                "timestamp_ms": int(rows["timestamp_ms"][carrier_i]),
                "carrier_xy": carrier.xy,
                "carrier_detected": bool(rows["is_detected"][carrier_i]),
                "carrier_speed": None if carrier.velocity is None else float(np.hypot(*carrier.velocity)),
                "positions": {int(rows["player_id"][i]): (float(rows["x"][i]), float(rows["y"][i])) for i in idx},
            }
        )
    return {"decisions": built, "excluded": excluded, "version": DECISIONS_VERSION}


def option_matrix(decisions: list[dict]) -> dict[str, np.ndarray]:
    """Flatten options into model arrays (missing numeric -> 0 plus explicit indicator)."""
    feats, decision, chosen, groups, blocks, distance = [], [], [], [], [], []
    for k, d in enumerate(decisions):
        for o in d["options"]:
            lm, ra = o["line_margin_s"], o["receiver_advantage_s"]
            feats.append(
                [
                    o["distance_m"] / 10,
                    o["progression_m"] / 10,
                    o["lateral_m"] / 10,
                    0.0 if lm is None else float(np.clip(lm, -2, 3)),
                    float(lm is None),
                    0.0 if ra is None else float(np.clip(ra, -2, 3)),
                    float(ra is None),
                    float(bool(o["feasible"])),
                    o["value_gain"] * 10,
                    float(o["receiver_detected"]),
                ]
            )
            decision.append(k)
            chosen.append(o["chosen"])
            groups.append(d["match_id"])
            blocks.append(f"{d['match_id']}:{d['period']}:{d['carrier']}")
            distance.append(o["distance_m"])
    return {
        "x": np.array(feats),
        "decision": np.array(decision),
        "chosen": np.array(chosen, bool),
        "group": np.array(groups),
        "block": np.array(blocks, dtype=object),
        "distance": np.array(distance),
    }
