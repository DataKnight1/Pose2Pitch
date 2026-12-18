"""Pass interception and accessible space from arrival times (interception_v1).

Assumptions (explicit, EXPERIMENTAL): the ball travels in a straight line at a
constant speed after an optional release delay; a receiver cannot control a location
before the ball arrives; players move according to `pose2pitch.space.reachability` (XY model or a
pose-conditioned variant). Methodological references: arrival-time pitch-control
models (Spearman et al. 2017; Fujimura & Sugihara 2005) and the Dangerous Accessible
Space idea of combining pass reachability with player reachability. No external
match observations or value grids are used; the optional value proxy is geometric.

Advantage at a location x for the attacking team:

    delta(x) = T_def(x) - max(T_att(x), T_ball(x))      (seconds; > 0 favours attack)

Status: `attack_advantage` (delta > margin), `defense_advantage` (delta < -margin),
`contested`, or `unavailable` when a side has no usable player state.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Callable, Iterable, Sequence

import numpy as np

from pose2pitch.space.reachability import (
    MotionParams,
    PoseParams,
    arrival_time_pose,
    arrival_time_xy,
    arrival_time_xy_pairs,
)

INTERCEPTION_VERSION = "interception_v1"


@dataclass(frozen=True)
class BallParams:
    """Ball model of interception_v1: constant speed, release delay, contest margin and pass-line sampling."""

    speed_mps: float = 15.0
    release_delay_s: float = 0.0
    contest_margin_s: float = 0.25
    temperature_s: float = 0.25
    line_step_m: float = 0.5
    line_start_m: float = 1.0


@dataclass(frozen=True)
class PlayerState:
    """One player at one frame: id, position, velocity and resolved facing (any may be missing)."""

    player_id: int
    xy: tuple[float, float] | None
    velocity: tuple[float, float] | None
    facing_deg: float | None = None


@dataclass
class TeamArrival:
    """Earliest arrival of a team at a target, with how many players could not be evaluated."""

    time_s: float | None
    player_id: int | None
    n_used: int
    n_unavailable: int
    unavailable_ids: list[int] = field(default_factory=list)


def ball_time(origin: Sequence[float], target: Sequence[float], ball: BallParams = BallParams()) -> float:
    """Time for a constant-speed ball to travel from `origin` to `target`, including the release delay."""
    return ball.release_delay_s + math.hypot(target[0] - origin[0], target[1] - origin[1]) / ball.speed_mps


def team_arrival(
    players: Iterable[PlayerState],
    target: Sequence[float],
    motion: MotionParams = MotionParams(),
    pose_variant: str | None = None,
    pose: PoseParams = PoseParams(),
) -> TeamArrival:
    """Earliest arrival over a team.

    With a pose variant, players without resolved facing are counted as unavailable
    (never silently evaluated with the XY model).
    """
    best, best_id, used, missing = None, None, 0, []
    for p in players:
        if p.xy is None or p.velocity is None:
            missing.append(p.player_id)
            continue
        if pose_variant:
            result = arrival_time_pose(p.xy, p.velocity, target, p.facing_deg, pose_variant, motion, pose)
            t = result["t_pose_s"] if result["status"] == "available" else None
        else:
            t = arrival_time_xy(p.xy, p.velocity, target, motion)
        if t is None:
            missing.append(p.player_id)
            continue
        used += 1
        if best is None or t < best:
            best, best_id = t, p.player_id
    return TeamArrival(best, best_id, used, len(missing), missing)


def contest_point(
    target: Sequence[float],
    ball_origin: Sequence[float],
    attackers: Sequence[PlayerState],
    defenders: Sequence[PlayerState],
    motion: MotionParams = MotionParams(),
    ball: BallParams = BallParams(),
    pose_variant: str | None = None,
    pose: PoseParams = PoseParams(),
    require_complete: bool = False,
) -> dict:
    """Which team reaches a target first and by how much, compared with the ball's arrival.

    Players without a position or velocity are counted as unavailable; with
    `require_complete=True` any unavailable player makes the result unavailable.
    """
    att = team_arrival(attackers, target, motion, pose_variant, pose)
    dfn = team_arrival(defenders, target, motion, pose_variant, pose)
    t_ball = ball_time(ball_origin, target, ball)
    out = {
        "model_version": INTERCEPTION_VERSION,
        "pose_variant": pose_variant,
        "t_ball_s": t_ball,
        "t_attack_s": att.time_s,
        "t_defense_s": dfn.time_s,
        "attacker_id": att.player_id,
        "defender_id": dfn.player_id,
        "advantage_s": None,
        "p_attack": None,
        "status": "unavailable",
        "unavailable_players": att.unavailable_ids + dfn.unavailable_ids,
    }
    incomplete = bool(att.n_unavailable or dfn.n_unavailable)
    if att.time_s is None or dfn.time_s is None or (require_complete and incomplete):
        out["reason"] = "incomplete_player_states" if incomplete else "no_players"
        return out
    if math.isinf(att.time_s) and math.isinf(dfn.time_s):
        out.update(status="contested", advantage_s=0.0, p_attack=0.5)
        return out
    delta = dfn.time_s - max(att.time_s, t_ball)
    out["advantage_s"] = delta
    out["p_attack"] = 1.0 / (1.0 + math.exp(-max(-60.0, min(60.0, delta / ball.temperature_s))))
    out["status"] = (
        "attack_advantage"
        if delta > ball.contest_margin_s
        else "defense_advantage"
        if delta < -ball.contest_margin_s
        else "contested"
    )
    out["incomplete"] = incomplete
    return out


def pass_interception(
    ball_origin: Sequence[float],
    target: Sequence[float],
    defenders: Sequence[PlayerState],
    motion: MotionParams = MotionParams(),
    ball: BallParams = BallParams(),
    pose_variant: str | None = None,
    pose: PoseParams = PoseParams(),
) -> dict:
    """Earliest point on the straight pass line that a defender reaches before the ball."""
    length = math.hypot(target[0] - ball_origin[0], target[1] - ball_origin[1])
    out = {
        "model_version": INTERCEPTION_VERSION,
        "pass_length_m": length,
        "interceptable": False,
        "intercept_xy": None,
        "interceptor_id": None,
        "min_margin_s": None,
        "status": "unavailable",
    }
    usable = [d for d in defenders if d.xy is not None and d.velocity is not None]
    if not usable or length < 1e-9:
        out["reason"] = "no_defender_states" if not usable else "zero_length_pass"
        return out
    ux, uy = (target[0] - ball_origin[0]) / length, (target[1] - ball_origin[1]) / length
    best_margin = None
    s = min(ball.line_start_m, length)
    while s <= length + 1e-9:
        point = (ball_origin[0] + ux * s, ball_origin[1] + uy * s)
        team = team_arrival(usable, point, motion, pose_variant, pose)
        if team.time_s is not None:
            margin = ball_time(ball_origin, point, ball) - team.time_s  # > 0: defender first
            if best_margin is None or margin > best_margin:
                best_margin = margin
            if margin >= 0 and not out["interceptable"]:
                out.update(interceptable=True, intercept_xy=point, interceptor_id=team.player_id)
        s += ball.line_step_m
    out["min_margin_s"] = None if best_margin is None else -best_margin
    out["status"] = "intercepted" if out["interceptable"] else "clear"
    return out


# ----------------------------------------------------------------------------- grids


def arrival_time_xy_grid(
    p0: Sequence[float],
    v0: Sequence[float],
    targets: np.ndarray,
    params: MotionParams = MotionParams(),
    max_time_s: float = 12.0,
    step_s: float = 0.02,
) -> np.ndarray:
    """Vectorized equivalent of `arrival_time_xy` for many targets (inf beyond max_time_s)."""
    targets = np.asarray(targets, dtype=float)
    n = len(targets)
    return arrival_time_xy_pairs(
        np.full(n, p0[0]),
        np.full(n, p0[1]),
        np.full(n, v0[0]),
        np.full(n, v0[1]),
        targets[:, 0],
        targets[:, 1],
        params,
        max_time_s=max_time_s,
        step_s=step_s,
    )


def pitch_grid(length_m: float, width_m: float, cell_m: float = 2.0) -> tuple[np.ndarray, float]:
    """Cell centres of a regular grid over the pitch and the area of one cell (m²)."""
    xs = np.arange(-length_m / 2 + cell_m / 2, length_m / 2, cell_m)
    ys = np.arange(-width_m / 2 + cell_m / 2, width_m / 2, cell_m)
    gx, gy = np.meshgrid(xs, ys)
    return np.column_stack([gx.ravel(), gy.ravel()]), cell_m * cell_m


def territorial_value(points: np.ndarray, attack_sign: int, length_m: float) -> np.ndarray:
    """EXPERIMENTAL geometric value proxy in [0, 1]: squared advancement towards the opponent goal.

    Not a threat model; documented so 'valued' metrics stay interpretable.
    """
    advance = (attack_sign * points[:, 0] + length_m / 2) / length_m
    return np.clip(advance, 0.0, 1.0) ** 2


def accessible_space(
    ball_origin: Sequence[float],
    attackers: Sequence[PlayerState],
    defenders: Sequence[PlayerState],
    length_m: float,
    width_m: float,
    motion: MotionParams = MotionParams(),
    ball: BallParams = BallParams(),
    cell_m: float = 2.0,
    value: Callable[[np.ndarray], np.ndarray] | None = None,
    max_time_s: float = 8.0,
) -> dict:
    """Areas of the pitch the attacking team reaches first (XY model)."""
    usable_att = [p for p in attackers if p.xy is not None and p.velocity is not None]
    usable_def = [p for p in defenders if p.xy is not None and p.velocity is not None]
    grid, cell_area = pitch_grid(length_m, width_m, cell_m)
    out = {
        "model_version": INTERCEPTION_VERSION,
        "cell_m": cell_m,
        "ball": asdict(ball),
        "n_attackers": len(usable_att),
        "n_defenders": len(usable_def),
        "status": "unavailable",
    }
    if not usable_att or not usable_def or any(v is None for v in ball_origin):
        return out

    def team_times(players: Sequence[PlayerState]) -> np.ndarray:
        """Earliest arrival time of the team at every grid cell."""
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
        return t.reshape(n, m).min(axis=0)

    t_att, t_def = team_times(usable_att), team_times(usable_def)
    t_ball = ball.release_delay_s + np.hypot(grid[:, 0] - ball_origin[0], grid[:, 1] - ball_origin[1]) / ball.speed_mps
    reach_att = np.maximum(t_att, t_ball)
    with np.errstate(invalid="ignore"):
        delta = t_def - reach_att
    delta = np.where(np.isinf(t_def) & np.isinf(reach_att), 0.0, delta)  # neither side within the horizon: contested
    attack = delta > ball.contest_margin_s
    defense = delta < -ball.contest_margin_s
    contested = ~attack & ~defense
    out.update(
        status="available",
        attack_area_m2=float(attack.sum() * cell_area),
        defense_area_m2=float(defense.sum() * cell_area),
        contested_area_m2=float(contested.sum() * cell_area),
        missing_attackers=len(attackers) - len(usable_att),
        missing_defenders=len(defenders) - len(usable_def),
    )
    if value is not None:
        weights = value(grid)
        out["attack_value"] = float((weights * attack).sum() * cell_area)
        out["defense_value"] = float((weights * defense).sum() * cell_area)
    out["_grid"] = grid
    out["_delta"] = delta
    return out
