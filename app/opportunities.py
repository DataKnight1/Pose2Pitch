"""Outcome-independent passing opportunities and awareness metrics (P3-03/P3-04, EXPERIMENTAL).

Candidate options are every teammate on the pitch at the decision time t_d, built only
from the tracking state at t_d (positions, causal velocities, attack direction). No
event outcome, SkillCorner passing-option annotation, EPV or future sample is used, so
the set is outcome-independent by construction.

Per option (opportunities_v1):
* `distance_m`, `progression_m` (towards the opponent goal), `lateral_m`;
* `line_margin_s`: min over the straight pass line of (defender arrival − ball arrival);
  positive = no defender reaches the line before the ball (interception_v1 model);
* `receiver_advantage_s`: defender arrival at the receiver spot minus
  max(receiver arrival, ball arrival);
* `feasible`: line_margin_s > 0 and receiver_advantage_s > −contest_margin;
* `value_gain`: max(0, territorial value at target − at the carrier) — a geometric
  progression proxy, not a threat model.

Awareness metrics combine options with visual access (visual_access_v1). They are
estimates of geometric access to feasible options; an option outside the estimated
field of view is *not* a confirmed missed opportunity.
"""
from __future__ import annotations

import math
from typing import Any, Sequence

import numpy as np

from .interception import BallParams, PlayerState, territorial_value
from .reachability import MotionParams, arrival_time_xy_pairs

OPPORTUNITIES_VERSION = "opportunities_v1"


def _team_min_time(players: Sequence[PlayerState], points: np.ndarray, motion: MotionParams,
                   max_time_s: float = 8.0) -> np.ndarray:
    usable = [p for p in players if p.xy is not None and p.velocity is not None]
    if not usable or not len(points):
        return np.full(len(points), np.inf)
    n, m = len(usable), len(points)
    xs = np.repeat([p.xy[0] for p in usable], m)
    ys = np.repeat([p.xy[1] for p in usable], m)
    vx = np.repeat([p.velocity[0] for p in usable], m)
    vy = np.repeat([p.velocity[1] for p in usable], m)
    tx, ty = np.tile(points[:, 0], n), np.tile(points[:, 1], n)
    # Beyond max_time_s the time is inf; option features are clipped well below that.
    return arrival_time_xy_pairs(xs, ys, vx, vy, tx, ty, motion, max_time_s=max_time_s).reshape(n, m).min(axis=0)


def line_margin_s(origin: Sequence[float], target: Sequence[float], defenders: Sequence[PlayerState],
                  motion: MotionParams, ball: BallParams) -> float | None:
    """min_y (T_def(y) − T_ball(y)) over the pass line; None without defender states."""
    if not any(d.xy is not None and d.velocity is not None for d in defenders):
        return None
    length = math.hypot(target[0] - origin[0], target[1] - origin[1])
    if length < 1e-9:
        return math.inf
    s = np.arange(min(ball.line_start_m, length), length + 1e-9, ball.line_step_m)
    ux, uy = (target[0] - origin[0]) / length, (target[1] - origin[1]) / length
    points = np.column_stack([origin[0] + ux * s, origin[1] + uy * s])
    t_ball = ball.release_delay_s + s / ball.speed_mps
    return float(np.min(_team_min_time(defenders, points, motion) - t_ball))


def passing_options(carrier: PlayerState, teammates: Sequence[PlayerState], opponents: Sequence[PlayerState],
                    attack_sign: int, pitch_length_m: float, motion: MotionParams = MotionParams(),
                    ball: BallParams = BallParams()) -> list[dict[str, Any]]:
    if carrier.xy is None:
        return []
    origin = carrier.xy
    base_value = float(territorial_value(np.array([origin]), attack_sign, pitch_length_m)[0])
    out = []
    for mate in teammates:
        if mate.player_id == carrier.player_id or mate.xy is None:
            continue
        target = mate.xy
        dx, dy = target[0] - origin[0], target[1] - origin[1]
        distance = math.hypot(dx, dy)
        margin = line_margin_s(origin, target, opponents, motion, ball)
        t_ball = ball.release_delay_s + distance / ball.speed_mps
        t_def = float(_team_min_time(opponents, np.array([target]), motion)[0])
        t_rec = float(_team_min_time([mate], np.array([target]), motion)[0]) if mate.velocity is not None else math.nan
        advantage = t_def - max(t_rec, t_ball) if math.isfinite(t_rec) else None
        value = float(territorial_value(np.array([target]), attack_sign, pitch_length_m)[0])
        feasible = None
        if margin is not None and advantage is not None:
            feasible = bool(margin > 0 and advantage > -ball.contest_margin_s)
        out.append({
            "opportunities_version": OPPORTUNITIES_VERSION, "receiver_id": mate.player_id,
            "target_xy": [float(target[0]), float(target[1])], "distance_m": distance,
            "progression_m": attack_sign * dx, "lateral_m": abs(dy),
            "line_margin_s": margin, "receiver_advantage_s": advantage,
            "feasible": feasible, "value_gain": max(0.0, value - base_value),
        })
    return out


def awareness_metrics(options: Sequence[dict], access: Sequence[dict], visible_threshold: float = 0.5) -> dict[str, Any]:
    """Actionable Opportunity Exposure / Awareness Gap over feasible options."""
    out = {"n_options": len(options), "n_feasible": 0, "n_feasible_visible": None,
           "opportunity_exposure": None, "awareness_gap": None, "status": "unavailable"}
    feasible = [i for i, o in enumerate(options) if o.get("feasible")]
    out["n_feasible"] = len(feasible)
    if len(access) != len(options) or any(a.get("status") != "available" for a in access):
        out["reason"] = "visual_access_unavailable"
        return out
    exposure = sum(options[i]["value_gain"] * access[i]["p_visible"] for i in feasible)
    gap = sum(options[i]["value_gain"] * (1 - access[i]["p_visible"]) for i in feasible)
    out.update(status="available", opportunity_exposure=exposure, awareness_gap=gap,
               n_feasible_visible=sum(1 for i in feasible if access[i]["p_visible"] >= visible_threshold))
    return out


def time_since_visible(series: Sequence[tuple[int, float | None]], t_end_ms: int, threshold: float = 0.5,
                       max_gap_ms: int = 200) -> float | None:
    """Pre-Reception Information Timing: seconds between the last sample with
    p_visible >= threshold and t_end. None if never visible in the series or if the
    evidence is broken by a gap longer than `max_gap_ms` after that sample."""
    last = None
    previous_ts = None
    for ts, p in sorted(series):
        if ts > t_end_ms:
            break
        if previous_ts is not None and ts - previous_ts > max_gap_ms:
            last = None  # an unobserved gap: cannot claim continuity
        if p is not None and p >= threshold:
            last = ts
        previous_ts = ts
    if last is None or previous_ts is None or t_end_ms - previous_ts > max_gap_ms:
        return None
    return (t_end_ms - last) / 1000.0
