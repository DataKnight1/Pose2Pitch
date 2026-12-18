"""Pose geometry helpers and the EXPERIMENTAL Defensive Readiness Score (DRS v0.3, docs/methods-and-metrics.md).

Angles are in degrees in the tracking frame; every helper returns `None` instead of
inventing a value when a joint or input is missing.
"""

from __future__ import annotations

import math
from typing import Any, Iterable

EPS = 1e-9


def clamp(value: float, low: float, high: float) -> float:
    """Limit `value` to the closed interval [`low`, `high`]."""
    return max(low, min(high, value))


def safe_float(value: Any) -> float | None:
    """Convert to a finite float, or `None` for missing, empty, non-numeric or non-finite input."""
    try:
        if value is None or value == "":
            return None
        v = float(value)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def xyz(point: Any) -> tuple[float, float, float] | None:
    """Coordinates of a joint (a dict with `xyz` or a 3-sequence) as floats, or `None` if incomplete."""
    if point is None:
        return None
    if isinstance(point, dict):
        point = point.get("xyz")
    if not isinstance(point, (list, tuple)) or len(point) < 3:
        return None
    vals = [safe_float(v) for v in point[:3]]
    if any(v is None for v in vals):
        return None
    return (float(vals[0]), float(vals[1]), float(vals[2]))


def distance2(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Euclidean distance between two 2D points."""
    return math.hypot(a[0] - b[0], a[1] - b[1])


def angle_at_joint(a: Any, b: Any, c: Any) -> float | None:
    """Angle in degrees at joint `b` between segments b→a and b→c; `None` if a joint is missing."""
    pa, pb, pc = xyz(a), xyz(b), xyz(c)
    if not pa or not pb or not pc:
        return None
    u = tuple(pa[i] - pb[i] for i in range(3))
    v = tuple(pc[i] - pb[i] for i in range(3))
    nu = math.sqrt(sum(x * x for x in u))
    nv = math.sqrt(sum(x * x for x in v))
    if nu < EPS or nv < EPS:
        return None
    cos_theta = clamp(sum(u[i] * v[i] for i in range(3)) / (nu * nv), -1.0, 1.0)
    return math.degrees(math.acos(cos_theta))


def axis_orientation_deg(left: Any, right: Any) -> float | None:
    """Planar direction in [0, 360) of the left→right joint axis; `None` if missing or degenerate."""
    l, r = xyz(left), xyz(right)
    if not l or not r:
        return None
    dx = r[0] - l[0]
    dy = r[1] - l[1]
    if math.hypot(dx, dy) < EPS:
        return None
    return (math.degrees(math.atan2(dy, dx)) + 360.0) % 360.0


def facing_axis_deg(joints: dict[str, Any]) -> float | None:
    """Body axis in [0, 180) perpendicular to the hip and shoulder lines (circular mean of both).

    The 180-degree ambiguity is not resolved here; use `pose2pitch.body.orientation.resolve_facing`.
    """
    candidates = []
    for left_name, right_name in (("lHip", "rHip"), ("lShoulder", "rShoulder")):
        value = axis_orientation_deg(joints.get(left_name), joints.get(right_name))
        if value is not None:
            candidates.append((value + 90.0) % 180.0)
    if not candidates:
        return None
    sx = sum(math.cos(math.radians(2.0 * c)) for c in candidates)
    sy = sum(math.sin(math.radians(2.0 * c)) for c in candidates)
    return (math.degrees(math.atan2(sy, sx)) / 2.0 + 180.0) % 180.0


def orientation_to_target_deg(
    body_axis_deg: float | None,
    player_xy: tuple[float, float] | None,
    target_xy: tuple[float, float] | None,
) -> float | None:
    """Smallest angle in [0, 90] between the unsigned body axis and the direction to a target."""
    if body_axis_deg is None or player_xy is None or target_xy is None:
        return None
    dx = target_xy[0] - player_xy[0]
    dy = target_xy[1] - player_xy[1]
    if math.hypot(dx, dy) < EPS:
        return 0.0
    target = (math.degrees(math.atan2(dy, dx)) + 360.0) % 180.0
    diff = abs(body_axis_deg - target) % 180.0
    return min(diff, 180.0 - diff)


def target_bearing_deg(
    from_xy: tuple[float, float] | None,
    to_xy: tuple[float, float] | None,
) -> float | None:
    """Bearing in [0, 360) from one point to another (0 if they coincide)."""
    if from_xy is None or to_xy is None:
        return None
    dx = to_xy[0] - from_xy[0]
    dy = to_xy[1] - from_xy[1]
    if math.hypot(dx, dy) < EPS:
        return 0.0
    return (math.degrees(math.atan2(dy, dx)) + 360.0) % 360.0


def angular_alignment_error_deg(
    facing_deg: float | None,
    target_deg: float | None,
) -> float | None:
    """Absolute circular difference in [0, 180] between a facing and a target bearing."""
    if facing_deg is None or target_deg is None:
        return None
    diff = abs(facing_deg - target_deg) % 360.0
    return min(diff, 360.0 - diff)


def resolve_body_facing(joints: dict[str, Any], **ignored: Any) -> dict[str, Any]:
    """Deprecated alias of :func:`pose2pitch.body.orientation.resolve_facing` (facing_v2, docs/architecture.md).

    Earlier versions accepted ``velocity_xy``/``ball_xy`` and could pick the facing
    that pointed at the ball, which made "orientation to ball" circular, and returned
    a heading even when unresolved. Those arguments are now ignored on purpose.
    """
    from pose2pitch.body.orientation import resolve_facing

    return resolve_facing(joints)


def goal_side_indicator(
    defender_xy: tuple[float, float] | None,
    attacker_xy: tuple[float, float] | None,
    own_goal_xy: tuple[float, float] = (-52.5, 0.0),
    tolerance_m: float = 7.0,
) -> dict[str, Any]:
    """Evaluates whether defender projects between attacker and own goal per docs/methods-and-metrics.md."""
    if defender_xy is None or attacker_xy is None:
        return {
            "is_goal_side": None,
            "projection_distance_m": None,
            "lateral_deviation_m": None,
            "goal_side_ratio": None,
        }

    # Vector from attacker to own goal
    gx = own_goal_xy[0] - attacker_xy[0]
    gy = own_goal_xy[1] - attacker_xy[1]
    dist_goal = math.hypot(gx, gy)
    if dist_goal < EPS:
        return {
            "is_goal_side": True,
            "projection_distance_m": 0.0,
            "lateral_deviation_m": 0.0,
            "goal_side_ratio": 1.0,
        }

    ugx = gx / dist_goal
    ugy = gy / dist_goal

    # Vector from attacker to defender
    dx = defender_xy[0] - attacker_xy[0]
    dy = defender_xy[1] - attacker_xy[1]

    proj = dx * ugx + dy * ugy
    lat = abs(-dx * ugy + dy * ugx)

    is_goal_side = (proj > 0.0) and (proj <= dist_goal) and (lat <= tolerance_m)
    ratio = clamp(proj / dist_goal, 0.0, 1.0)

    return {
        "is_goal_side": bool(is_goal_side),
        "projection_distance_m": round(float(proj), 2),
        "lateral_deviation_m": round(float(lat), 2),
        "goal_side_ratio": round(float(ratio), 3),
    }


def trunk_lean_deg(joints: dict[str, Any]) -> float | None:
    """Trunk lean from vertical (degrees) from the mid-hip→neck vector; `None` if missing."""
    neck = xyz(joints.get("neck"))
    hip = xyz(joints.get("midHip"))
    if not neck or not hip:
        return None
    vx = neck[0] - hip[0]
    vy = neck[1] - hip[1]
    vz = neck[2] - hip[2]
    horizontal = math.hypot(vx, vy)
    if horizontal < EPS and abs(vz) < EPS:
        return None
    return math.degrees(math.atan2(horizontal, abs(vz) + EPS))


def stance_width_m(joints: dict[str, Any]) -> float | None:
    """Horizontal distance between the ankles in metres; `None` if an ankle is missing."""
    l, r = xyz(joints.get("lAnkle")), xyz(joints.get("rAnkle"))
    if not l or not r:
        return None
    return math.hypot(l[0] - r[0], l[1] - r[1])


def average_joint_error_cm(joints: dict[str, Any], names: Iterable[str] | None = None) -> float | None:
    """Mean `p90_mae_cm` over the named joints (all joints if `names` is empty), or `None`."""
    selected = names if names else joints.keys()
    vals = []
    for name in selected:
        item = joints.get(name)
        if isinstance(item, dict):
            value = safe_float(item.get("p90_mae_cm"))
            if value is not None:
                vals.append(value)
    return (sum(vals) / len(vals)) if vals else None


def confidence_from_error(error_cm: float | None, scale_cm: float = 35.0) -> float | None:
    """Map a joint error (cm) to a 0–100 confidence with an exponential decay of scale `scale_cm`."""
    if error_cm is None:
        return None
    return 100.0 * math.exp(-max(0.0, error_cm) / max(scale_cm, EPS))


def _target_score(value: float | None, target: float, tolerance: float) -> float | None:
    """0–100 score that peaks at `target` and falls linearly to 0 at ±`tolerance`."""
    if value is None:
        return None
    return clamp(100.0 * (1.0 - abs(value - target) / max(tolerance, EPS)), 0.0, 100.0)


def stance_score(
    left_knee_deg: float | None,
    right_knee_deg: float | None,
    stance_width: float | None,
    target_knee: float = 130.0,
    target_width: float = 0.65,
) -> float | None:
    """Stance component of DRS: knee angles and stance width scored against target values."""
    scores = [
        _target_score(left_knee_deg, target_knee, 55.0),
        _target_score(right_knee_deg, target_knee, 55.0),
        _target_score(stance_width, target_width, 0.65),
    ]
    vals = [v for v in scores if v is not None]
    return (sum(vals) / len(vals)) if vals else None


def movement_readiness_score(speed_mps: float | None) -> float | None:
    """Movement-readiness component of DRS: speed scored against a 2.4 m/s target."""
    if speed_mps is None:
        return None
    target = 2.4
    return clamp(100.0 * (1.0 - abs(speed_mps - target) / 4.5), 0.0, 100.0)


def orientation_score(angle_to_ball_deg: float | None) -> float | None:
    """Orientation component of DRS: 100 when facing the ball, 0 at 90 degrees or more."""
    if angle_to_ball_deg is None:
        return None
    return clamp(100.0 * (1.0 - angle_to_ball_deg / 90.0), 0.0, 100.0)


def spatial_pressure_score(distance_to_ball_m: float | None, distance_to_opponent_m: float | None) -> float | None:
    """Positioning component of DRS from the distances to the ball and to the nearest opponent."""
    vals = []
    if distance_to_ball_m is not None:
        vals.append(_target_score(distance_to_ball_m, 4.0, 8.0) or 0.0)
    if distance_to_opponent_m is not None:
        vals.append(_target_score(distance_to_opponent_m, 2.5, 7.5) or 0.0)
    return (sum(vals) / len(vals)) if vals else None


DRS_VERSION = "drs_v0_3"
DRS_CORE_WEIGHTS = {"positioning": 0.30, "body_orientation": 0.35, "stance": 0.15, "movement_readiness": 0.20}
DRS_CONTEXT_WEIGHTS = {
    "positioning": 0.25,
    "body_orientation": 0.30,
    "stance": 0.10,
    "movement_readiness": 0.15,
    "event_pressure": 0.20,
}


def weighted_score(components: dict[str, tuple[float | None, float]]) -> float | None:
    """Weighted mean over the available components (renormalized).

    Use only for a score that is explicitly named partial; see
    :func:`defensive_readiness_score`.
    """
    total, weight = 0.0, 0.0
    for value, w in components.values():
        if value is not None:
            total += value * w
            weight += w
    return (total / weight) if weight > EPS else None


def _composite(values: dict[str, float | None], weights: dict[str, float]) -> dict[str, Any]:
    """Complete score (only when no component is missing) plus an explicitly named partial score."""
    missing = [name for name in weights if values.get(name) is None]
    complete = None
    if not missing:
        complete = sum(values[name] * w for name, w in weights.items()) / sum(weights.values())
    partial = weighted_score({name: (values.get(name), w) for name, w in weights.items()}) if missing else None
    return {
        "score": round(complete, 1) if complete is not None else None,
        "partial_score": round(partial, 1) if partial is not None else None,
        "missing_components": missing,
        "components": {name: (round(values[name], 1) if values.get(name) is not None else None) for name in weights},
        "weights": dict(weights),
    }


def defensive_readiness_score(
    spatial: float | None = None,
    orientation: float | None = None,
    stance: float | None = None,
    movement: float | None = None,
    confidence: float | None = None,
    context_pressure: float | None = None,
) -> dict[str, Any]:
    """EXPERIMENTAL Defensive Readiness Score, version drs_v0_3 (09_DEFENSIVE_METRICS.md).

    * Confidence is reported beside the score, never weighted into it (docs/methods-and-metrics.md).
    * If a component is missing the score is null; a re-normalized
      ``partial_score`` is returned under that explicit name with the missing list.
    * ``drs_context`` exists only when event pressure is supplied and must not be
      evaluated against outcomes that reuse SkillCorner pressure (docs/architecture.md).
    """
    core_values = {
        "positioning": spatial,
        "body_orientation": orientation,
        "stance": stance,
        "movement_readiness": movement,
    }
    core = _composite(core_values, DRS_CORE_WEIGHTS)
    context = None
    if context_pressure is not None:
        context = _composite({**core_values, "event_pressure": context_pressure}, DRS_CONTEXT_WEIGHTS)
        context["version"] = f"{DRS_VERSION}-context"
    core["version"] = f"{DRS_VERSION}-core"
    return {
        "version": DRS_VERSION,
        "label": "EXPERIMENTAL",
        "score": core["score"],
        "partial_score": core["partial_score"],
        "missing_components": core["missing_components"],
        "components": core["components"],
        "weights": core["weights"],
        "quality": {"orientation_confidence": round(confidence, 1) if confidence is not None else None},
        "drs_core": core,
        "drs_context": context,
    }


def pose_features(joints: dict[str, Any]) -> dict[str, Any]:
    """Per-frame pose features: body axis, knee and hip angles, trunk lean, stance width, error and confidence."""
    left_knee = angle_at_joint(joints.get("lHip"), joints.get("lKnee"), joints.get("lAnkle"))
    right_knee = angle_at_joint(joints.get("rHip"), joints.get("rKnee"), joints.get("rAnkle"))
    left_hip = angle_at_joint(joints.get("lShoulder"), joints.get("lHip"), joints.get("lKnee"))
    right_hip = angle_at_joint(joints.get("rShoulder"), joints.get("rHip"), joints.get("rKnee"))
    error = average_joint_error_cm(
        joints,
        ["lShoulder", "rShoulder", "midHip", "lHip", "rHip", "lKnee", "rKnee", "lAnkle", "rAnkle"],
    )
    return {
        "body_axis_deg": facing_axis_deg(joints),
        "left_knee_deg": left_knee,
        "right_knee_deg": right_knee,
        "left_hip_deg": left_hip,
        "right_hip_deg": right_hip,
        "trunk_lean_deg": trunk_lean_deg(joints),
        "stance_width_m": stance_width_m(joints),
        "avg_error_cm": error,
        "pose_confidence": confidence_from_error(error),
    }
