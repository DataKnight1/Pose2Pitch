"""Post-match reachability metrics (tactical_metrics_v1, all EXPERIMENTAL).

Definitions are in docs/methods-and-metrics.md. Every function
returns explicit `status` and never substitutes the XY model for missing pose.
"""

from __future__ import annotations

import math
from typing import Callable, Sequence

import numpy as np

from pose2pitch.space.interception import BallParams, PlayerState, accessible_space, pitch_grid
from pose2pitch.body.orientation import angular_difference_deg, wrap_deg
from pose2pitch.space.reachability import (
    MotionParams,
    PoseParams,
    arrival_time_pose,
    arrival_time_xy,
    arrival_time_xy_pairs,
)

METRICS_VERSION = "tactical_metrics_v1"


def pose_adjusted_arrival_advantage(
    attacker: PlayerState,
    defender: PlayerState,
    target: Sequence[float],
    motion: MotionParams = MotionParams(),
    pose: PoseParams = PoseParams(),
    variant: str = "additive_turn",
) -> dict:
    """PAAA(x) = [T_def,pose(x) − T_att,pose(x)] and the XY counterpart (seconds; > 0 favours attacker)."""
    out = {
        "metric_version": METRICS_VERSION,
        "advantage_xy_s": None,
        "advantage_pose_s": None,
        "pose_minus_xy_s": None,
        "status": "unavailable",
    }
    if attacker.xy is None or attacker.velocity is None or defender.xy is None or defender.velocity is None:
        out["reason"] = "missing_player_state"
        return out
    t_att, t_def = (
        arrival_time_xy(attacker.xy, attacker.velocity, target, motion),
        arrival_time_xy(defender.xy, defender.velocity, target, motion),
    )
    out["advantage_xy_s"] = t_def - t_att if math.isfinite(t_def) and math.isfinite(t_att) else None
    pa = arrival_time_pose(attacker.xy, attacker.velocity, target, attacker.facing_deg, variant, motion, pose)
    pd = arrival_time_pose(defender.xy, defender.velocity, target, defender.facing_deg, variant, motion, pose)
    if pa["status"] != "available" or pd["status"] != "available":
        out["reason"] = "facing_unresolved"
        return out
    adv = pd["t_pose_s"] - pa["t_pose_s"]
    out.update(
        advantage_pose_s=adv,
        status="available",
        pose_minus_xy_s=None if out["advantage_xy_s"] is None else adv - out["advantage_xy_s"],
    )
    return out


def goal_side_cover_point(
    attacker_xy: Sequence[float], own_goal_xy: Sequence[float], cover_m: float = 2.0
) -> tuple[float, float]:
    """Point `cover_m` from the attacker towards the defended goal (the recovery target)."""
    dx, dy = own_goal_xy[0] - attacker_xy[0], own_goal_xy[1] - attacker_xy[1]
    d = math.hypot(dx, dy)
    if d < 1e-9:
        return (float(attacker_xy[0]), float(attacker_xy[1]))
    s = min(cover_m, d)
    return (attacker_xy[0] + dx / d * s, attacker_xy[1] + dy / d * s)


def defensive_recovery_debt(
    defender: PlayerState,
    attacker_xy: Sequence[float],
    own_goal_xy: Sequence[float],
    motion: MotionParams = MotionParams(),
    pose: PoseParams = PoseParams(),
    variant: str = "additive_turn",
    cover_m: float = 2.0,
) -> dict:
    """DRD = T_pose(cover) − T_xy(cover) for the defender's goal-side cover point (seconds, >= 0)."""
    target = goal_side_cover_point(attacker_xy, own_goal_xy, cover_m)
    out = {
        "metric_version": METRICS_VERSION,
        "cover_point": list(target),
        "t_xy_s": None,
        "t_pose_s": None,
        "recovery_debt_s": None,
        "status": "unavailable",
    }
    if defender.xy is None or defender.velocity is None:
        out["reason"] = "missing_player_state"
        return out
    result = arrival_time_pose(defender.xy, defender.velocity, target, defender.facing_deg, variant, motion, pose)
    out["t_xy_s"] = result["t_xy_s"]
    if result["status"] != "available":
        out["reason"] = result.get("reason", "facing_unresolved")
        return out
    out.update(t_pose_s=result["t_pose_s"], recovery_debt_s=result["recovery_debt_s"], status="available")
    return out


def movement_preparation_lead_time(
    series: Sequence[tuple[int, float | None, float | None, float | None]],
    turn_threshold_deg: float = 45.0,
    align_tolerance_deg: float = 30.0,
    min_speed_mps: float = 2.0,
    change_window_ms: int = 600,
    lookback_ms: int = 1000,
    max_gap_ms: int = 120,
) -> list[dict]:
    """MPLT: time from torso facing aligning with a new movement direction to the velocity turn.

    `series`: `(timestamp_ms, velocity_heading_deg, speed_mps, torso_facing_deg)` for one
    player in one period, sorted. A movement change is a heading change >
    `turn_threshold_deg` within `change_window_ms` at speed >= `min_speed_mps`. Lead time
    = t_change − earliest t in the preceding `lookback_ms` from which resolved facing
    stays within `align_tolerance_deg` of the new heading up to t_change. Gaps in
    resolved facing longer than `max_gap_ms` break the alignment run. Returns one row
    per change; `lead_time_s` None when facing never aligned first (no claim).
    """
    rows = sorted(series)
    out = []
    j = 0
    last_change = -(10**12)
    for i, (t, heading, speed, _) in enumerate(rows):
        if heading is None or speed is None or speed < min_speed_mps:
            continue
        while j < i and rows[j][0] < t - change_window_ms:
            j += 1
        prev = next((r for r in rows[j:i] if r[1] is not None and r[2] is not None and r[2] >= min_speed_mps), None)
        if prev is None or t - last_change < change_window_ms:
            continue
        if angular_difference_deg(heading, prev[1]) <= turn_threshold_deg:
            continue
        last_change = t
        start = None
        previous_ts = None
        for k in range(i, -1, -1):
            tk, _, _, facing = rows[k]
            if tk < t - lookback_ms:
                break
            if facing is None or angular_difference_deg(facing, heading) > align_tolerance_deg:
                break
            if previous_ts is not None and previous_ts - tk > max_gap_ms:
                break
            start, previous_ts = tk, tk
        out.append(
            {
                "metric_version": METRICS_VERSION,
                "change_ms": t,
                "turn_deg": angular_difference_deg(heading, prev[1]),
                "new_heading_deg": heading,
                "lead_time_s": None if start is None or start == t else (t - start) / 1000.0,
                "status": "available" if start is not None else "no_prior_alignment",
            }
        )
    return out


def _owner_and_times(
    ball_origin: Sequence[float],
    attackers: Sequence[PlayerState],
    defenders: Sequence[PlayerState],
    grid: np.ndarray,
    motion: MotionParams,
    ball: BallParams,
    max_time_s: float = 8.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Per-cell team arrival times and controlling team on a grid, for the space metrics."""

    def times(players: Sequence[PlayerState]) -> np.ndarray:
        """Arrival time of each player at each grid cell (players × cells)."""
        n, m = len(players), len(grid)
        t = arrival_time_xy_pairs(
            np.repeat([p.xy[0] for p in players], m),
            np.repeat([p.xy[1] for p in players], m),
            np.repeat([p.velocity[0] for p in players], m),
            np.repeat([p.velocity[1] for p in players], m),
            np.tile(grid[:, 0], n),
            np.tile(grid[:, 1], n),
            motion,
            max_time_s=max_time_s,
        )
        return t.reshape(n, m)

    return times(attackers), times(defenders)


def valued_space_capture(
    player_id: int,
    ball_origin: Sequence[float],
    attackers: Sequence[PlayerState],
    defenders: Sequence[PlayerState],
    length_m: float,
    width_m: float,
    value: Callable[[np.ndarray], np.ndarray],
    motion: MotionParams = MotionParams(),
    ball: BallParams = BallParams(),
    cell_m: float = 3.0,
) -> dict:
    """Valued space capture (VSC) of one attacker.

    Value-weighted area where `player_id` is the attacking team's earliest arrival AND
    the attacking team controls the cell (attack advantage beyond the contest margin).
    """
    att = [p for p in attackers if p.xy is not None and p.velocity is not None]
    dfn = [p for p in defenders if p.xy is not None and p.velocity is not None]
    out = {
        "metric_version": METRICS_VERSION,
        "player_id": player_id,
        "area_m2": None,
        "value": None,
        "status": "unavailable",
    }
    if not att or not dfn or player_id not in {p.player_id for p in att}:
        out["reason"] = "missing_player_states"
        return out
    grid, cell_area = pitch_grid(length_m, width_m, cell_m)
    t_att, t_def = _owner_and_times(ball_origin, att, dfn, grid, motion, ball)
    t_ball = ball.release_delay_s + np.hypot(grid[:, 0] - ball_origin[0], grid[:, 1] - ball_origin[1]) / ball.speed_mps
    best = t_att.min(axis=0)
    with np.errstate(invalid="ignore"):
        controlled = (t_def.min(axis=0) - np.maximum(best, t_ball)) > ball.contest_margin_s
    mine = controlled & (np.argmin(t_att, axis=0) == [p.player_id for p in att].index(player_id))
    out.update(
        area_m2=float(mine.sum() * cell_area), value=float((value(grid) * mine).sum() * cell_area), status="available"
    )
    return out


def space_denial_contribution(
    defender_id: int,
    ball_origin: Sequence[float],
    attackers: Sequence[PlayerState],
    defenders: Sequence[PlayerState],
    length_m: float,
    width_m: float,
    value: Callable[[np.ndarray], np.ndarray],
    motion: MotionParams = MotionParams(),
    ball: BallParams = BallParams(),
    cell_m: float = 3.0,
) -> dict:
    """Space denial contribution (SDC) of one defender.

    Model-estimated reduction in the attacking team's valued accessible space due to
    one defender = value(with that defender removed) − value(actual). A counterfactual of the
    model, not a causal effect of the player.
    """
    out = {
        "metric_version": METRICS_VERSION,
        "defender_id": defender_id,
        "denied_area_m2": None,
        "denied_value": None,
        "status": "unavailable",
    }
    if defender_id not in {d.player_id for d in defenders if d.xy is not None and d.velocity is not None}:
        out["reason"] = "defender_state_missing"
        return out
    others = [d for d in defenders if d.player_id != defender_id]
    actual = accessible_space(ball_origin, attackers, defenders, length_m, width_m, motion, ball, cell_m, value)
    removed = (
        accessible_space(ball_origin, attackers, others, length_m, width_m, motion, ball, cell_m, value)
        if others
        else None
    )
    if actual["status"] != "available" or removed is None or removed["status"] != "available":
        out["reason"] = "insufficient_player_states"
        return out
    out.update(
        denied_area_m2=removed["attack_area_m2"] - actual["attack_area_m2"],
        denied_value=removed["attack_value"] - actual["attack_value"],
        status="available",
    )
    return out


def head_torso_decoupling(head_torso_delta_deg: float | None) -> float | None:
    """HTD = |wrap(head − torso)| in [0, 180]; None when either direction is unavailable."""
    return None if head_torso_delta_deg is None else abs(wrap_deg(head_torso_delta_deg))


def awareness_to_action(options: Sequence[dict], chosen_id: int, visible_threshold: float = 0.5) -> dict:
    """AAC (descriptive): was the chosen option feasible / estimated visible, and its rank by p_visible."""
    chosen = next((o for o in options if o["receiver_id"] == chosen_id), None)
    if chosen is None or any(o.get("p_visible") is None for o in options):
        return {
            "metric_version": METRICS_VERSION,
            "status": "unavailable",
            "reason": "chosen_not_in_options" if chosen is None else "visual_access_unavailable",
        }
    ranked = sorted(options, key=lambda o: -o["p_visible"])
    return {
        "metric_version": METRICS_VERSION,
        "status": "available",
        "chosen_feasible": chosen.get("feasible"),
        "chosen_visible": chosen["p_visible"] >= visible_threshold,
        "chosen_p_visible": chosen["p_visible"],
        "chosen_visibility_rank": 1 + ranked.index(chosen),
        "n_options": len(options),
    }
