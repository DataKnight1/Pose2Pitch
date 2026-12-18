"""Probabilistic geometric visual access (visual_access_v1, EXPERIMENTAL).

Semantics: an *estimate of which bearings could lie inside a player's field of view*
given the measured head geometry. It is not observed gaze, attention or perception;
eye movements are not observed. Head direction is used as a gaze proxy following the
structure of Bekkers (2026), "Wide Open Gazes" (field-of-view model + occlusion model,
head-driven, speed-dependent, combined with pitch control/value). That paper's
constants could not be retrieved in this environment, so every parameter below is a
project assumption with a sensitivity grid, not a reproduction.

Model:
* head direction h from the label-free head signal of facing_v2 (nose − ear midpoint,
  fallback nose − neck);
* head-direction uncertainty: a uniform spread of half-width
  s = atan(p90_head_error / head_vector_length) (p90 error is a radius, not a Gaussian
  sigma, so no distribution shape is claimed beyond this conservative band), clipped to
  `max_spread_deg`;
* field of view f(theta): 1 within the central half-angle, linear fall-off to 0 at the
  peripheral half-angle; the central half-angle narrows with speed
  (alpha_c(v) = max(min_central, central - narrowing * v));
* p_fov(target) = mean of f(bearing - h - delta) over delta ~ U[-s, s];
* occlusion: players closer than the target block an angular interval of half-width
  atan(r_body / distance); `occlusion_fraction` is the share of the target's own
  angular extent that is covered;
* p_visible = p_fov * (1 - occlusion_fraction).
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any, Mapping, Sequence

import numpy as np
from numpy.typing import ArrayLike

from pose2pitch.body.orientation import FacingPolicy, head_direction, joint

VISUAL_ACCESS_VERSION = "visual_access_v1"


@dataclass(frozen=True)
class VisionParams:
    """Field-of-view constants of visual_access_v1 (project assumptions, see `config/settings.json`)."""

    central_half_angle_deg: float = 45.0
    peripheral_half_angle_deg: float = 100.0
    speed_narrowing_deg_per_mps: float = 3.0
    min_central_half_angle_deg: float = 25.0
    max_spread_deg: float = 45.0
    body_radius_m: float = 0.25
    spread_samples: int = 31


def _wrap(deg: ArrayLike) -> np.ndarray:
    """Wrap angles in degrees to [-180, 180)."""
    return (np.asarray(deg, dtype=float) + 180.0) % 360.0 - 180.0


def central_half_angle(speed_mps: float | None, params: VisionParams = VisionParams()) -> float:
    """Central field-of-view half-angle, narrowed with running speed down to a minimum."""
    if speed_mps is None or not math.isfinite(speed_mps):
        return params.central_half_angle_deg
    return max(
        params.min_central_half_angle_deg,
        params.central_half_angle_deg - params.speed_narrowing_deg_per_mps * max(0.0, speed_mps),
    )


def fov_weight(offset_deg: ArrayLike, central_deg: float, params: VisionParams = VisionParams()) -> np.ndarray:
    """Field-of-view weight for angular offsets from the head direction (vectorized)."""
    a = np.abs(_wrap(offset_deg))
    peripheral = max(params.peripheral_half_angle_deg, central_deg + 1e-6)
    return np.clip((peripheral - a) / (peripheral - central_deg), 0.0, 1.0)


def head_estimate(
    joints: Mapping[str, Any] | None, policy: FacingPolicy = FacingPolicy(), params: VisionParams = VisionParams()
) -> dict | None:
    """Head direction plus its angular spread from per-joint uncertainty; None if unavailable."""
    head = head_direction(joints, policy)
    if head is None:
        return None
    nose = joint(joints, "nose")
    if head["method"] == "nose_ear_midpoint":
        left, right = joint(joints, "lEar"), joint(joints, "rEar")
        ox, oy = (left.x + right.x) / 2, (left.y + right.y) / 2
    else:
        neck = joint(joints, "neck")
        ox, oy = neck.x, neck.y
    length = math.hypot(nose.x - ox, nose.y - oy)
    spread = min(params.max_spread_deg, math.degrees(math.atan2(head["error_cm"] / 100.0, max(length, 1e-6))))
    return {
        "head_deg": head["deg"],
        "spread_deg": spread,
        "method": head["method"],
        "head_vector_m": length,
        "error_cm": head["error_cm"],
    }


def p_fov(
    bearing_deg: ArrayLike,
    head_deg: float,
    spread_deg: float,
    speed_mps: float | None = None,
    params: VisionParams = VisionParams(),
) -> np.ndarray:
    """Probability that a bearing lies in the field of view, averaged over the head-direction uncertainty band."""
    central = central_half_angle(speed_mps, params)
    deltas = np.linspace(-spread_deg, spread_deg, params.spread_samples) if spread_deg > 0 else np.zeros(1)
    offsets = _wrap(np.asarray(bearing_deg, dtype=float)[..., None] - head_deg - deltas)
    return fov_weight(offsets, central, params).mean(axis=-1)


def occlusion_fraction(
    observer: Sequence[float],
    target: Sequence[float],
    others: Sequence[Sequence[float]],
    params: VisionParams = VisionParams(),
) -> float:
    """Share of the target's angular extent covered by closer players (0 = unoccluded)."""
    dx, dy = target[0] - observer[0], target[1] - observer[1]
    dist = math.hypot(dx, dy)
    if dist < 1e-6:
        return 0.0
    bearing = math.degrees(math.atan2(dy, dx))
    half = math.degrees(math.atan2(params.body_radius_m, dist))
    lo, hi = -half, half
    covered: list[tuple[float, float]] = []
    for o in others:
        ox, oy = o[0] - observer[0], o[1] - observer[1]
        d = math.hypot(ox, oy)
        if d < 1e-6 or d >= dist:
            continue
        centre = float(_wrap(math.degrees(math.atan2(oy, ox)) - bearing))
        w = math.degrees(math.atan2(params.body_radius_m, d))
        a, b = max(lo, centre - w), min(hi, centre + w)
        if b > a:
            covered.append((a, b))
    if not covered:
        return 0.0
    covered.sort()
    total, (cur_a, cur_b) = 0.0, covered[0]
    for a, b in covered[1:]:
        if a > cur_b:
            total += cur_b - cur_a
            cur_a, cur_b = a, b
        else:
            cur_b = max(cur_b, b)
    total += cur_b - cur_a
    return min(1.0, total / (hi - lo))


def target_access(
    observer: Sequence[float],
    head: Mapping[str, Any] | None,
    targets: Sequence[Sequence[float]],
    others: Sequence[Sequence[float]] = (),
    speed_mps: float | None = None,
    params: VisionParams = VisionParams(),
) -> list[dict]:
    """Per-target access estimate; `status = unavailable` when head direction is missing."""
    out = []
    for target in targets:
        dist = math.hypot(target[0] - observer[0], target[1] - observer[1])
        bearing = math.degrees(math.atan2(target[1] - observer[1], target[0] - observer[0]))
        item = {
            "visual_access_version": VISUAL_ACCESS_VERSION,
            "distance_m": dist,
            "bearing_deg": bearing,
            "angle_from_head_deg": None,
            "p_fov": None,
            "occlusion_fraction": None,
            "p_visible": None,
            "status": "unavailable",
        }
        if head is not None:
            occ = occlusion_fraction(observer, target, [o for o in others if tuple(o) != tuple(target)], params)
            pf = float(p_fov(bearing, head["head_deg"], head["spread_deg"], speed_mps, params))
            item.update(
                angle_from_head_deg=float(abs(_wrap(bearing - head["head_deg"]))),
                p_fov=pf,
                occlusion_fraction=occ,
                p_visible=pf * (1.0 - occ),
                status="available",
            )
        out.append(item)
    return out


def vision_map(
    observer: Sequence[float],
    head: Mapping[str, Any],
    grid: np.ndarray,
    others: Sequence[Sequence[float]] = (),
    speed_mps: float | None = None,
    params: VisionParams = VisionParams(),
) -> np.ndarray:
    """p_visible over grid cells (vectorized); cells hidden behind closer players get 0."""
    gx, gy = grid[:, 0] - observer[0], grid[:, 1] - observer[1]
    dist = np.hypot(gx, gy)
    bearing = np.degrees(np.arctan2(gy, gx))
    access = p_fov(bearing, head["head_deg"], head["spread_deg"], speed_mps, params)
    visible = np.ones(len(grid), dtype=bool)
    for o in others:
        ox, oy = o[0] - observer[0], o[1] - observer[1]
        d = math.hypot(ox, oy)
        if d < 1e-6:
            continue
        w = math.degrees(math.atan2(params.body_radius_m, d))
        behind = (dist > d) & (np.abs(_wrap(bearing - math.degrees(math.atan2(oy, ox)))) <= w)
        visible &= ~behind
    return access * visible


def params_dict(params: VisionParams = VisionParams()) -> dict:
    """JSON-ready visual-access parameters with the model version."""
    return {"visual_access_version": VISUAL_ACCESS_VERSION, **asdict(params)}
