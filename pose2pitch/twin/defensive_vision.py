"""Estimated visual access of targets and pitch locations in Defensive Twin."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Mapping, Sequence

import numpy as np
from numpy.typing import ArrayLike

from pose2pitch.body.orientation import wrap_deg
from pose2pitch.space.spatial_intelligence import finite_xy, nullable_values
from pose2pitch.space.visual_access import VisionParams, p_fov

DEFENSIVE_VISION_VERSION = "defensive_vision_v1"


@dataclass(frozen=True)
class VisualPlayer:
    """Decision-time pitch geometry, optional head estimate and separately gated torso facing."""

    player_id: int
    team_id: int
    xy: tuple[float, float] | None
    head: Mapping | None = None
    torso_deg: float | None = None
    speed_mps: float | None = None
    detected: bool = True


@dataclass(frozen=True)
class VisualPolicy:
    """Hypothesis-driven pitch-plane visibility and temporal thresholds."""

    fov: VisionParams = VisionParams()
    nominal_side_depth_m: float = 0.16
    full_range_m: float = 20.0
    range_decay_m: float = 35.0
    include_extrapolated_blockers: bool = False
    visibility_threshold: float = 0.5
    max_temporal_gap_ms: int = 120
    exploratory_rotation_deg_s: float = 125.0


@dataclass(frozen=True)
class VisualSample:
    """One observation of a single observer and, optionally, one tracked target."""

    period: int
    timestamp_ms: int
    head_deg: float | None = None
    target_access: float | None = None


def _head_usable(head: Mapping | None) -> bool:
    """Require a finite direction and an angular uncertainty spread in range."""
    if not head:
        return False
    angle, spread = head.get("head_deg"), head.get("spread_deg")
    return (
        isinstance(angle, (float, int))
        and math.isfinite(angle)
        and isinstance(spread, (float, int))
        and math.isfinite(spread)
        and 0.0 <= spread <= 180.0
    )


def _bearings(origin: Sequence[float], targets: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Return observer-to-target distances and bearings in pitch coordinates."""
    delta = targets - origin
    return np.hypot(*delta.T), np.degrees(np.arctan2(delta[:, 1], delta[:, 0]))


def _blockers(observer: VisualPlayer, players: Sequence[VisualPlayer], policy: VisualPolicy) -> list[tuple]:
    """Project eligible players to angular silhouettes around the observer."""
    out = []
    for player in players:
        if player.player_id == observer.player_id or not finite_xy(player.xy):
            continue
        if not player.detected and not policy.include_extrapolated_blockers:
            continue
        (distance,), (bearing,) = _bearings(observer.xy, np.asarray([player.xy]))
        if distance <= 1e-6:
            continue
        radius = policy.fov.body_radius_m
        if player.torso_deg is not None and math.isfinite(player.torso_deg):
            offset = math.radians(bearing - player.torso_deg)
            radius = math.hypot(radius * math.cos(offset), policy.nominal_side_depth_m * math.sin(offset))
        out.append((player.player_id, distance, bearing, math.degrees(math.atan2(radius, distance))))
    return out


def _target_occlusion(
    target_id: int | None, distance: float, bearing: float, blockers: Sequence[tuple], radius_m: float
) -> tuple[float, list[int]]:
    """Union nearer silhouettes that overlap a target and report their identities."""
    half_angle = math.degrees(math.atan2(radius_m, distance))
    covered, blocker_ids = [], []
    for player_id, depth, angle, half_width in blockers:
        if player_id == target_id or depth >= distance:
            continue
        offset = wrap_deg(angle - bearing)
        start, end = max(-half_angle, offset - half_width), min(half_angle, offset + half_width)
        if start < end:
            covered.append((start, end))
            blocker_ids.append(player_id)
    if not covered:
        return 0.0, []
    uncovered, previous_end = 0.0, -half_angle
    for start, end in sorted(covered):
        uncovered += max(0.0, start - previous_end)
        previous_end = max(previous_end, end)
    uncovered += half_angle - previous_end
    return float(np.clip(1.0 - uncovered / (2.0 * half_angle), 0.0, 1.0)), blocker_ids


def _range_factor(distance_m: np.ndarray, policy: VisualPolicy) -> np.ndarray:
    """Decay estimated access beyond the full-weight distance in the policy."""
    return np.exp(-0.5 * (np.maximum(0.0, distance_m - policy.full_range_m) / policy.range_decay_m) ** 2)


def _field(
    observer: VisualPlayer, grid: np.ndarray, blockers: Sequence[tuple], policy: VisualPolicy
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Estimate visible access, angular field weight and occlusion at each cell."""
    if not finite_xy(observer.xy) or not _head_usable(observer.head):
        return tuple(np.full(len(grid), np.nan) for _ in range(3))
    distance, bearing = _bearings(observer.xy, grid)
    fov = p_fov(bearing, observer.head["head_deg"], observer.head["spread_deg"], observer.speed_mps, policy.fov)
    blocked = np.zeros(len(grid), dtype=bool)
    for _, depth, angle, width in blockers:
        difference = (bearing - angle + 180.0) % 360.0 - 180.0
        blocked |= (distance > depth) & (np.abs(difference) <= width)
    access = fov * _range_factor(distance, policy) * ~blocked
    undefined = distance <= 1e-6
    access[undefined] = np.nan
    fov[undefined] = np.nan
    return access, fov, np.where(undefined, np.nan, blocked.astype(float))


def _weighted_summary(values: np.ndarray, weights: np.ndarray | None = None) -> float | None:
    """Summarize supported cells with optional nonnegative tactical weights."""
    valid = np.isfinite(values)
    if weights is None:
        return float(values[valid].mean()) if valid.any() else None
    total = weights[valid].sum()
    return float(np.dot(values[valid], weights[valid]) / total) if total > 0 else None


def _grid_and_weights(grid_xy: ArrayLike, threat_weights: ArrayLike | None) -> tuple[np.ndarray, np.ndarray | None]:
    """Normalize grid inputs and check optional threat weights for alignment."""
    grid = np.asarray(grid_xy, dtype=float)
    if not grid.size:
        grid = grid.reshape(0, 2)
    if grid.ndim != 2 or grid.shape[1] != 2 or not np.isfinite(grid).all():
        raise ValueError("grid_xy must contain finite pitch coordinate pairs")
    weights = None if threat_weights is None else np.asarray(threat_weights, dtype=float)
    if weights is not None and (weights.shape != (len(grid),) or not np.isfinite(weights).all() or (weights < 0).any()):
        raise ValueError("threat_weights must provide one finite non-negative weight per cell")
    return grid, weights


def _target(
    observer: VisualPlayer,
    player: VisualPlayer | None,
    ball_xy: Sequence[float] | None,
    blockers: Sequence[tuple],
    policy: VisualPolicy,
) -> dict:
    """Evaluate one player or ball target and preserve unavailable inputs."""
    xy = player.xy if player is not None else ball_xy
    player_id = player.player_id if player is not None else None
    category = "ball" if player is None else "teammate" if player.team_id == observer.team_id else "opponent"
    out = {
        "target_kind": category,
        "player_id": player_id,
        "xy": list(xy) if finite_xy(xy) else None,
        "distance_m": None,
        "bearing_deg": None,
        "angle_from_head_deg": None,
        "p_fov": None,
        "range_weight": None,
        "occlusion_fraction": None,
        "p_visible": None,
        "blocker_player_ids": [],
        "target_tracking": "detected" if player and player.detected else "extrapolated" if player else "unspecified",
        "status": "unavailable",
    }
    if not finite_xy(observer.xy) or not finite_xy(xy):
        return {**out, "reason": "position_unavailable"}
    (distance,), (bearing,) = _bearings(observer.xy, np.asarray([xy]))
    out["distance_m"] = float(distance)
    if distance <= 1e-6:
        return {**out, "reason": "coincident_observer_and_target"}
    out["bearing_deg"] = float(bearing)
    if not _head_usable(observer.head):
        return {**out, "reason": "head_unavailable"}
    head = observer.head
    target_radius = 0.11 if category == "ball" else policy.fov.body_radius_m
    occlusion, blocker_ids = _target_occlusion(player_id, distance, bearing, blockers, target_radius)
    fov = float(p_fov(bearing, head["head_deg"], head["spread_deg"], observer.speed_mps, policy.fov))
    distance_weight = float(_range_factor(distance, policy))
    return {
        **out,
        "angle_from_head_deg": abs(wrap_deg(float(bearing) - head["head_deg"])),
        "p_fov": fov,
        "range_weight": distance_weight,
        "occlusion_fraction": occlusion,
        "p_visible": fov * (1.0 - occlusion) * distance_weight,
        "blocker_player_ids": blocker_ids,
        "status": "available",
    }


def target_visual_access(
    observer: VisualPlayer,
    player: VisualPlayer,
    roster: Sequence[VisualPlayer],
    params: VisualPolicy = VisualPolicy(),
) -> float | None:
    """Evaluate one tracked target against the same blocker model used in a full snapshot."""
    blockers = _blockers(observer, roster, params) if finite_xy(observer.xy) else []
    return _target(observer, player, None, blockers, params)["p_visible"]


def visual_intelligence(
    observer: VisualPlayer,
    players: Sequence[VisualPlayer],
    grid_xy: ArrayLike,
    ball_xy: Sequence[float] | None = None,
    threat_weights: ArrayLike | None = None,
    params: VisualPolicy = VisualPolicy(),
) -> dict:
    """Evaluate observer-to-target access and an uncertainty-aware pitch-plane visual field."""
    grid, weights = _grid_and_weights(grid_xy, threat_weights)
    blockers = _blockers(observer, players, params) if finite_xy(observer.xy) else []
    access, fov, occlusion = _field(observer, grid, blockers, params)
    head_ok = _head_usable(observer.head)
    status = "available" if head_ok and finite_xy(observer.xy) else "unavailable"
    head = dict(observer.head) if head_ok else None
    torso = observer.torso_deg if observer.torso_deg is not None and math.isfinite(observer.torso_deg) else None
    player_targets = [
        _target(observer, p, None, blockers, params) for p in players if p.player_id != observer.player_id
    ]
    support = np.isfinite(access)
    mean = _weighted_summary(access)
    weighted = _weighted_summary(access, weights) if weights is not None else None
    return {
        "model_version": DEFENSIVE_VISION_VERSION,
        "lineage": "EXPERIMENTAL",
        "status": status,
        "observer_player_id": observer.player_id,
        "observer_xy": list(observer.xy) if finite_xy(observer.xy) else None,
        "head": head,
        "torso_deg": torso,
        "head_torso_delta_deg": wrap_deg(head["head_deg"] - torso) if head and torso is not None else None,
        "ball": _target(observer, None, ball_xy, blockers, params),
        "targets": player_targets,
        "grid_xy": grid.tolist(),
        "p_fov": nullable_values(fov),
        "p_visible": nullable_values(access),
        "occlusion_fraction": nullable_values(occlusion),
        "visual_coverage": mean,
        "visual_gap": 1.0 - mean if mean is not None else None,
        "coverage_over_threshold": float((access[support] >= params.visibility_threshold).mean())
        if support.any()
        else None,
        "threat_weighted_visual_access": weighted,
        "threat_weighted_visual_gap": 1.0 - weighted if weighted is not None else None,
        "threat_weighted_blind_side_exposure": _weighted_summary(1.0 - fov, weights) if weights is not None else None,
        "quality": {
            "supported_cells": int(support.sum()),
            "blocker_player_ids": [item[0] for item in blockers],
            "excluded_extrapolated_player_ids": [
                p.player_id
                for p in players
                if p.player_id != observer.player_id and not p.detected and not params.include_extrapolated_blockers
            ],
            "occlusion_plane": "pitch_xy",
        },
        "params": asdict(params),
    }


def collective_visual_access(
    observers: Sequence[VisualPlayer],
    players: Sequence[VisualPlayer],
    grid_xy: ArrayLike,
    threat_weights: ArrayLike | None = None,
    params: VisualPolicy = VisualPolicy(),
) -> dict:
    """Best-supported access across the defensive unit, avoiding an independence assumption."""
    grid, weights = _grid_and_weights(grid_xy, threat_weights)
    eligible = [o for o in observers if finite_xy(o.xy) and _head_usable(o.head)]
    if eligible:
        fields = [_field(o, grid, _blockers(o, players, params), params)[0] for o in eligible]
        access = np.fmax.reduce(fields)
    else:
        access = np.full(len(grid), np.nan)
    mean = _weighted_summary(access)
    weighted = _weighted_summary(access, weights) if weights is not None else None
    return {
        "model_version": DEFENSIVE_VISION_VERSION,
        "lineage": "EXPERIMENTAL",
        "aggregation": "best_supported_observer",
        "status": "available"
        if eligible and len(eligible) == len(observers)
        else "partial"
        if eligible
        else "unavailable",
        "grid_xy": grid.tolist(),
        "p_visible": nullable_values(access),
        "visual_coverage": mean,
        "threat_weighted_visual_access": weighted,
        "threat_weighted_visual_gap": 1.0 - weighted if weighted is not None else None,
        "used_observer_ids": [o.player_id for o in eligible],
        "unavailable_observer_ids": [o.player_id for o in observers if o not in eligible],
    }


def visual_history(samples: Sequence[VisualSample], params: VisualPolicy = VisualPolicy()) -> dict:
    """Summarize measured head rotation and target access over consecutive valid observations."""
    ordered = sorted(samples, key=lambda row: (row.period, row.timestamp_ms))
    rows = []
    visual_duration, connected_duration = 0.0, 0.0
    runs, in_run = 0, False
    previous = None
    for sample in ordered:
        rotation_deg_s = None
        high_turn = False
        if previous is not None and sample.period == previous.period:
            dt = sample.timestamp_ms - previous.timestamp_ms
            if 0 < dt <= params.max_temporal_gap_ms:
                seconds = dt / 1000.0
                if all(value is not None and math.isfinite(value) for value in (previous.head_deg, sample.head_deg)):
                    rotation_deg_s = wrap_deg(sample.head_deg - previous.head_deg) / seconds
                    high_turn = abs(rotation_deg_s) >= params.exploratory_rotation_deg_s
                    runs += int(high_turn and not in_run)
                access = (previous.target_access, sample.target_access)
                if all(value is not None and math.isfinite(value) and 0.0 <= value <= 1.0 for value in access):
                    connected_duration += seconds
                    if min(access) >= params.visibility_threshold:
                        visual_duration += seconds
        in_run = high_turn
        rows.append(
            {
                "period": sample.period,
                "timestamp_ms": sample.timestamp_ms,
                "head_deg": sample.head_deg,
                "head_rotation_deg_s": rotation_deg_s,
                "target_visual_access": sample.target_access,
            }
        )
        previous = sample
    return {
        "model_version": DEFENSIVE_VISION_VERSION,
        "lineage": "EXPERIMENTAL",
        "samples": rows,
        "high_head_rotation_run_count": runs,
        "visible_supported_duration_s": visual_duration if connected_duration > 0 else None,
        "total_supported_duration_s": connected_duration,
        "status": "available"
        if connected_duration or any(r["head_rotation_deg_s"] is not None for r in rows)
        else "unavailable",
    }


def awareness_adjusted_influence(influence: ArrayLike, estimated_access: ArrayLike, alpha: float = 0.3) -> list:
    """Apply an explicit exploratory access modifier to individual spatial influence."""
    original, access = np.asarray(influence, dtype=float), np.asarray(estimated_access, dtype=float)
    if original.ndim != 1 or original.shape != access.shape or not 0.0 <= alpha <= 1.0:
        raise ValueError("expected aligned one-dimensional influence and access with 0 <= alpha <= 1")
    known = np.isfinite(original) & np.isfinite(access) & (original >= 0.0) & (access >= 0.0) & (access <= 1.0)
    adjusted = np.where(known, original * (1.0 - alpha * (1.0 - access)), np.nan)
    return nullable_values(adjusted)
