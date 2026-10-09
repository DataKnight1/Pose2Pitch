from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Any, Iterable

EPS = 1e-9


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def safe_float(value: Any) -> float | None:
    try:
        if value is None or value == "":
            return None
        v = float(value)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def xyz(point: Any) -> tuple[float, float, float] | None:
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


def distance3(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return math.sqrt(sum((a[i] - b[i]) ** 2 for i in range(3)))


def distance2(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def angle_at_joint(a: Any, b: Any, c: Any) -> float | None:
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


def circular_difference_deg(a: float, b: float) -> float:
    return abs((a - b + 180.0) % 360.0 - 180.0)


def axis_orientation_deg(left: Any, right: Any) -> float | None:
    l, r = xyz(left), xyz(right)
    if not l or not r:
        return None
    dx = r[0] - l[0]
    dy = r[1] - l[1]
    if math.hypot(dx, dy) < EPS:
        return None
    return (math.degrees(math.atan2(dy, dx)) + 360.0) % 360.0


def facing_axis_deg(joints: dict[str, Any]) -> float | None:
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
    if facing_deg is None or target_deg is None:
        return None
    diff = abs(facing_deg - target_deg) % 360.0
    return min(diff, 360.0 - diff)


def resolve_body_facing(
    joints: dict[str, Any],
    velocity_xy: tuple[float, float] | None = None,
    ball_xy: tuple[float, float] | None = None,
    player_xy: tuple[float, float] | None = None,
) -> dict[str, Any]:
    """
    Resolves the 180-degree ambiguity of lateral shoulder/hip axes per ADR-0002.
    Hierarchy:
      1. Head / facial geometry (nose, eyes relative to neck/shoulders)
      2. Movement direction (velocity vector when speed >= 1.2 m/s)
      3. Play context (proximity to ball)
      4. Fallback: conservative unresolved marking with low confidence.
    """
    axis = facing_axis_deg(joints)
    if axis is None:
        return {
            "body_axis_deg": None,
            "facing_deg": None,
            "orientation_confidence": None,
            "resolution_method": "missing_pose",
            "is_ambiguous": True,
        }

    cand1 = axis % 360.0
    cand2 = (axis + 180.0) % 360.0

    rad1 = math.radians(cand1)
    u1 = (math.cos(rad1), math.sin(rad1))

    # 1. Head / facial geometry check
    neck = xyz(joints.get("neck"))
    ls = xyz(joints.get("lShoulder"))
    rs = xyz(joints.get("rShoulder"))
    shoulder_mid = (
        ((ls[0] + rs[0]) / 2.0, (ls[1] + rs[1]) / 2.0, (ls[2] + rs[2]) / 2.0)
        if (ls and rs) else neck
    )

    nose = xyz(joints.get("nose"))
    leye = xyz(joints.get("lEye"))
    reye = xyz(joints.get("rEye"))
    eyes_mid = (
        ((leye[0] + reye[0]) / 2.0, (leye[1] + reye[1]) / 2.0, (leye[2] + reye[2]) / 2.0)
        if (leye and reye) else None
    )

    head_ref = nose or eyes_mid
    origin = shoulder_mid or neck

    if head_ref and origin:
        vx = head_ref[0] - origin[0]
        vy = head_ref[1] - origin[1]
        mag = math.hypot(vx, vy)
        if mag > 0.02:  # at least 2 cm projection
            dot = vx * u1[0] + vy * u1[1]
            facing = cand1 if dot >= 0 else cand2
            return {
                "body_axis_deg": round(axis, 1),
                "facing_deg": round(facing, 1),
                "orientation_confidence": 92.0,
                "resolution_method": "head_geometry",
                "is_ambiguous": False,
            }

    # 2. Movement direction (velocity vector)
    if velocity_xy:
        vx, vy = velocity_xy
        speed = math.hypot(vx, vy)
        if speed >= 1.2:
            dot = vx * u1[0] + vy * u1[1]
            facing = cand1 if dot >= 0 else cand2
            conf = min(88.0, 55.0 + speed * 7.0)
            return {
                "body_axis_deg": round(axis, 1),
                "facing_deg": round(facing, 1),
                "orientation_confidence": round(conf, 1),
                "resolution_method": "velocity_vector",
                "is_ambiguous": False,
            }

    # 3. Ball context (defenders orient toward play)
    if ball_xy and player_xy:
        dx = ball_xy[0] - player_xy[0]
        dy = ball_xy[1] - player_xy[1]
        if math.hypot(dx, dy) > EPS:
            dot = dx * u1[0] + dy * u1[1]
            facing = cand1 if dot >= 0 else cand2
            return {
                "body_axis_deg": round(axis, 1),
                "facing_deg": round(facing, 1),
                "orientation_confidence": 55.0,
                "resolution_method": "ball_proximity",
                "is_ambiguous": True,
            }

    # 4. Conservative unresolved marking (Rule 7)
    return {
        "body_axis_deg": round(axis, 1),
        "facing_deg": round(cand1, 1),
        "orientation_confidence": 35.0,
        "resolution_method": "unresolved_axis",
        "is_ambiguous": True,
    }


def goal_side_indicator(
    defender_xy: tuple[float, float] | None,
    attacker_xy: tuple[float, float] | None,
    own_goal_xy: tuple[float, float] = (-52.5, 0.0),
    tolerance_m: float = 7.0,
) -> dict[str, Any]:
    """
    Evaluates whether defender projects between attacker and own goal per Spec 09.
    """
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
    l, r = xyz(joints.get("lAnkle")), xyz(joints.get("rAnkle"))
    if not l or not r:
        return None
    return math.hypot(l[0] - r[0], l[1] - r[1])


def average_joint_error_cm(joints: dict[str, Any], names: Iterable[str] | None = None) -> float | None:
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
    if error_cm is None:
        return None
    return 100.0 * math.exp(-max(0.0, error_cm) / max(scale_cm, EPS))


def _target_score(value: float | None, target: float, tolerance: float) -> float | None:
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
    scores = [
        _target_score(left_knee_deg, target_knee, 55.0),
        _target_score(right_knee_deg, target_knee, 55.0),
        _target_score(stance_width, target_width, 0.65),
    ]
    vals = [v for v in scores if v is not None]
    return (sum(vals) / len(vals)) if vals else None


def movement_readiness_score(speed_mps: float | None) -> float | None:
    if speed_mps is None:
        return None
    target = 2.4
    return clamp(100.0 * (1.0 - abs(speed_mps - target) / 4.5), 0.0, 100.0)


def orientation_score(angle_to_ball_deg: float | None) -> float | None:
    if angle_to_ball_deg is None:
        return None
    return clamp(100.0 * (1.0 - angle_to_ball_deg / 90.0), 0.0, 100.0)


def spatial_pressure_score(distance_to_ball_m: float | None, distance_to_opponent_m: float | None) -> float | None:
    vals = []
    if distance_to_ball_m is not None:
        vals.append(_target_score(distance_to_ball_m, 4.0, 8.0) or 0.0)
    if distance_to_opponent_m is not None:
        vals.append(_target_score(distance_to_opponent_m, 2.5, 7.5) or 0.0)
    return (sum(vals) / len(vals)) if vals else None


def weighted_score(components: dict[str, tuple[float | None, float]]) -> float | None:
    total, weight = 0.0, 0.0
    for value, w in components.values():
        if value is not None:
            total += value * w
            weight += w
    return (total / weight) if weight > EPS else None


def defensive_readiness_score(
    spatial: float | None = None,
    orientation: float | None = None,
    stance: float | None = None,
    movement: float | None = None,
    confidence: float | None = None,
    context_pressure: float | None = None,
) -> dict[str, Any]:
    core_components = {
        "positioning": (spatial, 0.28),
        "body_orientation": (orientation, 0.24),
        "stance": (stance, 0.18),
        "movement_readiness": (movement, 0.15),
        "pose_confidence": (confidence, 0.15),
    }
    core_score = weighted_score(core_components)

    drs_core = {
        "score": round(core_score, 1) if core_score is not None else None,
        "components": {name: (round(v[0], 1) if v[0] is not None else None) for name, v in core_components.items()},
        "version": "0.2-core",
    }

    drs_context = None
    if context_pressure is not None:
        ctx_components = {
            "positioning": (spatial, 0.24),
            "body_orientation": (orientation, 0.20),
            "stance": (stance, 0.16),
            "movement_readiness": (movement, 0.15),
            "pose_confidence": (confidence, 0.10),
            "event_pressure": (context_pressure, 0.15),
        }
        ctx_score = weighted_score(ctx_components)
        drs_context = {
            "score": round(ctx_score, 1) if ctx_score is not None else None,
            "components": {name: (round(v[0], 1) if v[0] is not None else None) for name, v in ctx_components.items()},
            "version": "0.2-context",
        }

    return {
        "version": "0.1-experimental",
        "score": round(core_score, 1) if core_score is not None else None,
        "components": {name: (round(v[0], 1) if v[0] is not None else None) for name, v in core_components.items()},
        "label": "EXPERIMENTAL",
        "drs_core": drs_core,
        "drs_context": drs_context,
    }


def pose_features(joints: dict[str, Any]) -> dict[str, Any]:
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


def compact_skeleton(joints: dict[str, Any]) -> str:
    compact = {}
    for name, item in joints.items():
        p = xyz(item)
        compact[name] = [round(p[0], 4), round(p[1], 4), round(p[2], 4)] if p else None
    return json.dumps(compact, separators=(",", ":"))


@dataclass
class NearestContext:
    distance_to_ball_m: float | None
    nearest_opponent_id: int | None
    distance_to_opponent_m: float | None
    speed_mps: float | None
