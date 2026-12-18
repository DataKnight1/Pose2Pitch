"""Pose-augmented reachability and experimental spatial influence from one frame."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Mapping, Sequence

import numpy as np
from numpy.typing import ArrayLike

from pose2pitch.space.interception import BallParams, pitch_grid
from pose2pitch.space.reachability import MotionParams, PoseParams, arrival_time_xy_pairs

SPATIAL_VERSION = "pad_pc_v1"
HORIZONS_S = (0.3, 0.5, 1.0, 1.5, 2.0)
MODEL_NAMES = ("position", "velocity", "tracking", "pose")


@dataclass(frozen=True)
class SpatialPlayer:
    """One player's decision-time state, in pitch coordinates and SI units."""

    player_id: int
    team_id: int
    xy: tuple[float, float] | None
    velocity: tuple[float, float] | None = None
    acceleration: tuple[float, float] | None = None
    facing_deg: float | None = None
    facing_confidence: float | None = None
    readiness: Mapping[str, float | None] | None = None
    context_mobility_factor: float = 1.0


@dataclass(frozen=True)
class SpatialParams:
    """Versioned assumptions for descriptive reach and spatial influence."""

    motion: MotionParams = MotionParams()
    pose: PoseParams = PoseParams()
    min_facing_confidence: float = 75.0
    readiness_strength: float = 0.20
    time_decay_s: float = 0.50
    heading_sensitivity_deg: float = 15.0
    max_time_s: float = 6.0
    time_step_s: float = 0.02


def finite_xy(value: Sequence[float] | None) -> bool:
    """Whether the pair can be used as a finite pitch position or vector."""
    return value is not None and len(value) == 2 and all(v is not None and math.isfinite(v) for v in value)


def nullable_values(values: np.ndarray) -> list[float | None]:
    """Serialize an analytical series with explicit JSON nulls for unavailable values."""
    return [float(v) if math.isfinite(v) else None for v in values]


def _points(targets_xy: ArrayLike) -> np.ndarray:
    """Validate a possibly empty list of finite two-dimensional pitch targets."""
    targets = np.asarray(targets_xy, dtype=float)
    if targets.size == 0:
        return targets.reshape(0, 2)
    if targets.ndim != 2 or targets.shape[1] != 2 or not np.isfinite(targets).all():
        raise ValueError("targets_xy must be finite pitch coordinate pairs")
    return targets


def _arrival_from_reaction(
    target_dxy: np.ndarray,
    velocity: np.ndarray,
    acceleration: np.ndarray,
    capacity: np.ndarray,
    params: SpatialParams,
) -> np.ndarray:
    """First crossing of the drag-model reach disk after bounded reaction drift."""
    tau = params.motion.reaction_s
    origin = velocity * tau + acceleration * (0.5 * tau * tau)
    momentum = velocity + acceleration * tau
    residual = target_dxy - origin
    beta = params.motion.beta
    speed = params.motion.max_speed_mps * capacity

    def hit(elapsed: float | np.ndarray, indices: np.ndarray) -> np.ndarray:
        """Check reach-disk inclusion at the supplied elapsed times."""
        drift = -np.expm1(-beta * elapsed) / beta
        x = residual[indices, 0] - momentum[indices, 0] * drift
        y = residual[indices, 1] - momentum[indices, 1] * drift
        return np.hypot(x, y) <= speed[indices] * (elapsed - drift) + 1e-9

    out = np.full(len(target_dxy), np.inf)
    at_anchor = np.hypot(*target_dxy.T) <= 1e-9
    distance = np.hypot(*residual.T)
    at_reaction = ~at_anchor & (distance <= 1e-9)
    out[at_anchor] = 0.0
    out[at_reaction] = tau
    before = 0.0
    limit = params.max_time_s - tau
    drift_limit = -np.expm1(-beta * limit) / beta
    # Triangle bound on the centre drift plus disk radius increases throughout the scan.
    max_displacement = np.hypot(*momentum.T) * drift_limit + speed * (limit - drift_limit)
    pending = np.flatnonzero(~(at_anchor | at_reaction) & (distance <= max_displacement + 1e-8))
    brackets = np.full((2, len(out)), np.nan)
    for step in range(1, math.ceil(limit / params.time_step_s) + 1):
        if not len(pending):
            break
        after = min(step * params.time_step_s, limit)
        first_hit = hit(after, pending)
        if first_hit.any():
            brackets[:, pending[first_hit]] = np.array([[before], [after]])
            pending = pending[~first_hit]
        before = after
    crossed = np.flatnonzero(np.isfinite(brackets[1]))
    if len(crossed):
        lo, hi = brackets[:, crossed]
        for _ in range(12):
            mid = (lo + hi) / 2
            inside = hit(mid, crossed)
            lo, hi = np.where(inside, lo, mid), np.where(inside, mid, hi)
        out[crossed] = tau + hi
    return out


def _directional_readiness(player: SpatialPlayer, offset_deg: np.ndarray) -> np.ndarray | None:
    """Blend adjacent forward, side and backward readiness scores by bearing."""
    scores = player.readiness
    if not scores or any(scores.get(name) is None for name in ("forward", "backward", "lateral")):
        return None
    values = tuple(scores[name] for name in ("forward", "lateral", "backward"))
    if not all(math.isfinite(value) and 0.0 <= value <= 100.0 for value in values):
        return None
    forward, lateral, backward = values
    left = scores.get("left")
    right = scores.get("right")
    left = left if left is not None and math.isfinite(left) and 0.0 <= left <= 100.0 else lateral
    right = right if right is not None and math.isfinite(right) and 0.0 <= right <= 100.0 else lateral
    # Positive angles are counterclockwise in the pitch frame, toward the player's left.
    side = np.where(offset_deg >= 0.0, left, right)
    weight = np.abs(offset_deg) / 90.0
    return np.where(weight <= 1.0, forward + (side - forward) * weight, side + (backward - side) * (weight - 1.0))


def _usable_facing(player: SpatialPlayer, params: SpatialParams) -> bool:
    """Require a resolved heading with sufficient finite orientation confidence."""
    return (
        player.facing_deg is not None
        and math.isfinite(player.facing_deg)
        and player.facing_confidence is not None
        and math.isfinite(player.facing_confidence)
        and params.min_facing_confidence <= player.facing_confidence <= 100.0
    )


def _pose_terms(
    player: SpatialPlayer, target_dxy: np.ndarray, origin: np.ndarray, heading_deg: float, params: SpatialParams
) -> tuple[np.ndarray, np.ndarray]:
    """Directional capacity and additive effective rotation delay for target bearings."""
    relative = target_dxy - origin
    bearing = np.degrees(np.arctan2(relative[:, 1], relative[:, 0]))
    offset = (bearing - heading_deg + 180.0) % 360.0 - 180.0
    offset = np.where(np.hypot(*relative.T) <= 1e-9, 0.0, offset)
    capacity = 1.0 - (1.0 - params.pose.backward_capacity) * (np.abs(offset) / 180.0) ** params.pose.capacity_exponent
    readiness = _directional_readiness(player, offset)
    if readiness is not None:
        capacity *= 1.0 + params.readiness_strength * (readiness / 50.0 - 1.0)
    context = player.context_mobility_factor
    if math.isfinite(context):
        capacity *= np.clip(context, 0.7, 1.15)
    free = params.pose.free_angle_deg
    excess = np.clip((np.abs(offset) - free) / (180.0 - free), 0.0, 1.0)
    turn_delay = ((180.0 - free) / params.pose.turn_rate_deg_s) * (1.0 - np.cos(np.pi * excess)) / 2.0
    turn_delay[np.hypot(*target_dxy.T) <= 1e-9] = 0.0
    return capacity, turn_delay


def _validate_params(horizon_s: float, params: SpatialParams) -> None:
    """Validate the supported horizon and the numerical model's parameter bounds."""
    if horizon_s not in HORIZONS_S:
        raise ValueError(f"horizon_s must be one of {HORIZONS_S}")
    if not (
        0.0 <= params.motion.reaction_s < horizon_s <= params.max_time_s <= 30.0
        and params.motion.max_speed_mps > 0.0
        and params.motion.max_accel_mps2 > 0.0
        and 0.005 <= params.time_step_s <= 0.1
        and params.time_decay_s > 0.0
        and 0.0 <= params.pose.free_angle_deg < 180.0
        and params.pose.turn_rate_deg_s > 0.0
        and 0.0 < params.pose.backward_capacity <= 1.0
        and params.pose.capacity_exponent > 0.0
        and 0.0 <= params.readiness_strength < 1.0
        and 0.0 <= params.heading_sensitivity_deg <= 180.0
    ):
        raise ValueError("invalid spatial model parameters")


def _arrival_models(
    players: Sequence[SpatialPlayer], targets: np.ndarray, params: SpatialParams, heading_shift_deg: float = 0.0
) -> tuple[dict[str, np.ndarray], np.ndarray]:
    """Evaluate every player-target pair for each model and mark available pose."""
    n_cells = len(targets)
    origin = np.asarray([p.xy for p in players], dtype=float)
    velocity = np.repeat(np.asarray([p.velocity for p in players], dtype=float), n_cells, axis=0)
    acceleration = np.asarray([p.acceleration if finite_xy(p.acceleration) else (0.0, 0.0) for p in players])
    accel_norm = np.hypot(*acceleration.T)
    cap = np.maximum(1.0, accel_norm / params.motion.max_accel_mps2)
    acceleration = np.repeat(acceleration / cap[:, None], n_cells, axis=0)
    delta = (targets[None, :, :] - origin[:, None, :]).reshape(-1, 2)
    zero = np.zeros(len(delta))
    pose_players = np.array([_usable_facing(p, params) for p in players], dtype=bool)
    shape = (len(players), n_cells)
    if heading_shift_deg == 0.0:
        position_t = arrival_time_xy_pairs(zero, zero, zero, zero, *delta.T, params.motion, params.max_time_s)
        velocity_t = arrival_time_xy_pairs(zero, zero, *velocity.T, *delta.T, params.motion, params.max_time_s)
        tracking_t = _arrival_from_reaction(delta, velocity, acceleration, np.ones(len(delta)), params)
        models = {"position": position_t.reshape(shape), "velocity": velocity_t.reshape(shape)}
        models["tracking"] = tracking_t.reshape(shape)
        pose_t = tracking_t.copy()
    else:
        models = {}
        pose_t = np.full(len(delta), np.inf)
    if pose_players.any():
        indices = np.flatnonzero(np.repeat(pose_players, n_cells))
        terms = []
        for idx in np.flatnonzero(pose_players):
            start = idx * n_cells
            group = slice(start, start + n_cells)
            tau = params.motion.reaction_s
            reaction_end = velocity[group] * tau + acceleration[group] * (0.5 * tau**2)
            heading = players[idx].facing_deg + heading_shift_deg
            terms.append(_pose_terms(players[idx], delta[group], reaction_end, heading, params))
        capacities, delays = (np.concatenate(part) for part in zip(*terms, strict=True))
        values = _arrival_from_reaction(delta[indices], velocity[indices], acceleration[indices], capacities, params)
        values += delays
        pose_t[indices] = np.where(values <= params.max_time_s, values, np.inf)
    models["pose"] = pose_t.reshape(shape)
    return models, pose_players


def _comparison(after: np.ndarray, before: np.ndarray) -> np.ndarray:
    """Difference only where both quantities are in the comparison's support."""
    difference = np.full_like(after, np.nan)
    return np.subtract(after, before, where=np.isfinite(after) & np.isfinite(before), out=difference)


def _or_null(array: np.ndarray, available: bool) -> np.ndarray:
    """Mask unsupported data before serializing numerical values to JSON."""
    return array if available else np.full_like(array, np.nan, dtype=float)


def _motion_summary(
    arrivals: dict[str, np.ndarray], weights: dict[str, np.ndarray], *, pose_available: bool
) -> dict[str, list[float | None]]:
    """Serialize comparable arrival and influence arrays and paired arrival deltas."""
    out = {f"{model}_arrival_s": nullable_values(value) for model, value in arrivals.items()}
    out.update({f"{model}_influence": nullable_values(value) for model, value in weights.items()})
    out["arrival_difference_s"] = nullable_values(
        _or_null(_comparison(arrivals["pose"], arrivals["tracking"]), pose_available)
    )
    return out


def compare_targets(
    players: Sequence[SpatialPlayer],
    targets_xy: ArrayLike,
    horizon_s: float = 1.0,
    params: SpatialParams = SpatialParams(),
    *,
    selected_player_id: int | None = None,
    include_players: bool = True,
    include_sensitivity: bool = True,
) -> dict:
    """Compare four spatial models on the same roster, with explicit per-player pose coverage."""
    _validate_params(horizon_s, params)
    targets = _points(targets_xy)
    if len({p.player_id for p in players}) != len(players):
        raise ValueError("player identifiers must be unique within a frame")
    usable = [p for p in players if finite_xy(p.xy) and finite_xy(p.velocity)]
    usable_ids = {p.player_id for p in usable}
    missing_tracking = [p.player_id for p in players if p.player_id not in usable_ids]
    base = {
        "model_version": SPATIAL_VERSION,
        "lineage": "EXPERIMENTAL",
        "horizon_s": horizon_s,
        "grid_xy": targets.tolist(),
        "params": asdict(params),
        "team_pose_policy": "hybrid_explicit_xy_fallback",
        "units": {"arrival": "s", "grid": "m", "control": "spatial_influence_share"},
    }
    if not usable or not len(targets):
        return {
            **base,
            "status": "unavailable",
            "teams": {},
            "players": {},
            "individual": None,
            "quality": {"tracking_unavailable_player_ids": missing_tracking, "pose_player_ids": []},
        }
    arrivals, pose_players = _arrival_models(usable, targets, params)
    pose_available = bool(pose_players.any())
    weights = {
        model: np.where(values <= horizon_s, np.exp(-values / params.time_decay_s), 0.0)
        for model, values in arrivals.items()
    }
    totals = {model: values.sum(axis=0) for model, values in weights.items()}
    team_ids = np.array([p.team_id for p in usable])
    active_teams = sorted({p.team_id for p in usable})
    team_results, player_results = {}, {}

    def score(subtotal: np.ndarray, total: np.ndarray) -> np.ndarray:
        """Normalize influence on a roster with both teams represented."""
        return np.divide(
            subtotal, total, out=np.full_like(total, np.nan), where=(total > 0.0) & (len(active_teams) > 1)
        )

    for team_id in active_teams:
        members = team_ids == team_id
        team_arrivals = {model: values[members].min(axis=0) for model, values in arrivals.items()}
        team_weights = {model: values[members].sum(axis=0) for model, values in weights.items()}
        team_arrivals["pose"] = _or_null(team_arrivals["pose"], pose_available)
        team_weights["pose"] = _or_null(team_weights["pose"], pose_available)
        scores = {model: score(subtotal, totals[model]) for model, subtotal in team_weights.items()}
        result = _motion_summary(team_arrivals, team_weights, pose_available=pose_available)
        result.update({f"{model}_control_score": nullable_values(values) for model, values in scores.items()})
        result["picd_score"] = nullable_values(_comparison(scores["pose"], scores["tracking"]))
        result["player_ids"] = [p.player_id for p in usable if p.team_id == team_id]
        result["pose_player_ids"] = [
            p.player_id for p, has_pose in zip(usable, pose_players) if has_pose and p.team_id == team_id
        ]
        team_results[team_id] = result

    for index, (player, has_pose) in enumerate(zip(usable, pose_players)):
        if not include_players and player.player_id != selected_player_id:
            continue
        individual_arrival = {model: values[index] for model, values in arrivals.items()}
        individual_weights = {model: values[index] for model, values in weights.items()}
        individual_arrival["pose"] = _or_null(individual_arrival["pose"], has_pose)
        individual_weights["pose"] = _or_null(individual_weights["pose"], has_pose)
        result = _motion_summary(individual_arrival, individual_weights, pose_available=has_pose)
        result.update(
            player_id=player.player_id,
            team_id=player.team_id,
            facing_deg=player.facing_deg,
            facing_confidence=player.facing_confidence,
            pose_status="available" if has_pose else "unavailable",
        )
        if has_pose and include_sensitivity and player.player_id == selected_player_id:
            lower, upper = [
                _arrival_models([player], targets, params, angle)[0]["pose"][0]
                for angle in (-params.heading_sensitivity_deg, params.heading_sensitivity_deg)
            ]
            central = individual_arrival["pose"]
            scenario_min = np.minimum.reduce([lower, central, upper])
            scenario_max = np.maximum.reduce([lower, central, upper])
            result["heading_sensitivity_min_s"] = nullable_values(
                np.where(np.isfinite(scenario_max), scenario_min, np.nan)
            )
            result["heading_sensitivity_max_s"] = nullable_values(scenario_max)
        player_results[player.player_id] = result

    return {
        **base,
        "status": "available" if all(pose_players) and not missing_tracking else "partial",
        "teams": team_results,
        "players": player_results if include_players else {},
        "individual": player_results.get(selected_player_id),
        "quality": {
            "tracking_player_ids": [p.player_id for p in usable],
            "tracking_unavailable_player_ids": missing_tracking,
            "tracking_missing_acceleration_player_ids": [p.player_id for p in usable if not finite_xy(p.acceleration)],
            "pose_player_ids": [p.player_id for p, has_pose in zip(usable, pose_players) if has_pose],
            "xy_fallback_player_ids": [p.player_id for p, has_pose in zip(usable, pose_players) if not has_pose],
            "posture_conditioned_player_ids": [
                p.player_id
                for p, has_pose in zip(usable, pose_players)
                if has_pose and _directional_readiness(p, np.zeros(1)) is not None
            ],
        },
    }


def pitch_surfaces(
    players: Sequence[SpatialPlayer],
    length_m: float,
    width_m: float,
    horizon_s: float = 1.0,
    cell_m: float = 3.0,
    selected_player_id: int | None = None,
    defense_team_id: int | None = None,
    params: SpatialParams = SpatialParams(),
) -> dict:
    """Compute reusable on-demand pitch layers for the given horizon."""
    if not (math.isfinite(cell_m) and 0.0 < cell_m <= min(length_m, width_m)):
        raise ValueError("cell_m must fit inside the pitch")
    if not (math.isfinite(length_m) and math.isfinite(width_m) and length_m * width_m / cell_m**2 <= 5000):
        raise ValueError("pitch analysis is limited to 5000 cells")
    grid, cell_area = pitch_grid(length_m, width_m, cell_m)
    result = compare_targets(
        players, grid, horizon_s, params, selected_player_id=selected_player_id, include_players=False
    )
    result.update(cell_m=cell_m, cell_area_m2=cell_area, length_m=length_m, width_m=width_m)
    defense = result["teams"].get(defense_team_id)
    if defense is not None and len(result["teams"]) > 1:
        vulnerability = np.asarray(defense["pose_control_score"], dtype=float)
        result["defensive_vulnerability_score"] = nullable_values(1.0 - vulnerability)
    return result


def region_summary(surface: Mapping, bounds: Sequence[float], team_id: int) -> dict:
    """Aggregate influence and dominant area over the chosen pitch rectangle."""
    if len(bounds) != 4 or not all(math.isfinite(v) for v in bounds) or bounds[0] > bounds[2] or bounds[1] > bounds[3]:
        raise ValueError("bounds must be an ordered (x_min, y_min, x_max, y_max) rectangle")
    grid = _points(surface["grid_xy"])
    chosen = (
        (grid[:, 0] >= bounds[0]) & (grid[:, 1] >= bounds[1]) & (grid[:, 0] <= bounds[2]) & (grid[:, 1] <= bounds[3])
    )
    team = surface["teams"].get(team_id, {})
    result = {"n_cells": int(chosen.sum()), "bounds": list(bounds), "team_id": team_id}
    for model in MODEL_NAMES:
        values = np.asarray(team.get(f"{model}_control_score", [None] * len(grid)), dtype=float)[chosen]
        valid = values[np.isfinite(values)]
        result[f"{model}_mean_control_score"] = float(valid.mean()) if len(valid) else None
        result[f"{model}_dominant_area_m2"] = (
            float((valid > 0.5).sum() * surface["cell_area_m2"]) if len(valid) else None
        )
        result[f"{model}_supported_cells"] = len(valid)
    difference = np.asarray(team.get("picd_score", [None] * len(grid)), dtype=float)[chosen]
    finite = difference[np.isfinite(difference)]
    result["mean_picd_score"] = float(finite.mean()) if len(finite) else None
    return result


def directional_reachability(
    player: SpatialPlayer, horizon_s: float = 1.0, params: SpatialParams = SpatialParams(), *, directions: int = 36
) -> dict:
    """Outermost sampled reachable points, with null bearings that did not intersect the region."""
    if not 4 <= directions <= 360:
        raise ValueError("directions must be between 4 and 360")
    bearings = np.linspace(0.0, 360.0, directions, endpoint=False)
    result = {"bearing_deg": bearings.tolist(), "horizon_s": horizon_s, "model_version": SPATIAL_VERSION}
    if not finite_xy(player.xy) or not finite_xy(player.velocity):
        return {**result, "status": "unavailable"}
    radial_step_m = 0.20
    max_speed = max(math.hypot(*player.velocity), params.motion.max_speed_mps * 1.15 * (1 + params.readiness_strength))
    max_radius = (max_speed + params.motion.max_accel_mps2 * params.motion.reaction_s) * horizon_s
    radii = np.arange(0.0, max_radius + radial_step_m, radial_step_m)
    angles = np.radians(bearings)
    targets = (
        np.asarray(player.xy) + np.column_stack((np.cos(angles), np.sin(angles)))[:, None, :] * radii[None, :, None]
    )
    series = compare_targets([player], targets.reshape(-1, 2), horizon_s, params, include_sensitivity=False)
    actor = series["players"][player.player_id]
    result.update(status=series["status"], radial_step_m=radial_step_m)
    for model in ("tracking", "pose"):
        elapsed = np.asarray(actor[f"{model}_arrival_s"], dtype=float).reshape(directions, len(radii))
        distance = np.where(elapsed <= horizon_s, radii, -1.0).max(axis=1)
        boundary = np.asarray(player.xy) + np.column_stack((np.cos(angles), np.sin(angles))) * distance[:, None]
        result[f"{model}_boundary_xy"] = [point.tolist() if r >= 0.0 else None for point, r in zip(boundary, distance)]
    return result


def lane_comparison(
    players: Sequence[SpatialPlayer],
    origin_xy: Sequence[float],
    target_xy: Sequence[float],
    defense_team_id: int,
    horizon_s: float = 1.0,
    params: SpatialParams = SpatialParams(),
    ball: BallParams = BallParams(),
) -> dict:
    """Compare defender-versus-ball margins along a hypothetical straight ground pass."""
    base = {"model_version": SPATIAL_VERSION, "lineage": "EXPERIMENTAL", "ball_model": asdict(ball)}
    if not finite_xy(origin_xy) or not finite_xy(target_xy):
        return {**base, "status": "unavailable", "reason": "lane_endpoint_missing"}
    unit = np.asarray(target_xy) - origin_xy
    length = float(np.linalg.norm(unit))
    if length <= 1e-9:
        return {**base, "status": "unavailable", "reason": "coincident_lane_endpoints"}
    if ball.speed_mps <= 0 or ball.line_step_m <= 0 or ball.line_start_m < 0 or ball.release_delay_s < 0:
        raise ValueError("invalid ground-pass parameters")
    distance = np.append(np.arange(min(ball.line_start_m, length), length, ball.line_step_m), length)
    grid = np.asarray(origin_xy) + (distance / length)[:, None] * unit
    series = compare_targets(players, grid, horizon_s, params, include_players=False)
    team = series["teams"].get(defense_team_id)
    if team is None:
        return {**base, "status": "unavailable", "reason": "defenders_missing"}
    ball_t = ball.release_delay_s + distance / ball.speed_mps
    result = {**base, "status": series["status"], "grid_xy": grid.tolist(), "ball_arrival_s": ball_t.tolist()}
    for model in ("tracking", "pose"):
        margin = ball_t - np.asarray(team[f"{model}_arrival_s"], dtype=float)
        margin = np.where(ball_t <= horizon_s, margin, np.nan)
        candidates = np.flatnonzero(margin >= 0.0)
        result[f"{model}_defender_margin_s"] = nullable_values(margin)
        result[f"{model}_first_intercept_xy"] = grid[candidates[0]].tolist() if len(candidates) else None
    return result
