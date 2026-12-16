"""Quality-gated geometry and causal kinematics from measured SkillCorner skeletons."""

from __future__ import annotations

import math
import statistics
from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Any, Iterable, Mapping, NamedTuple, TypedDict

from .metrics import angle_at_joint
from .orientation import JOINT_NAMES, FacingPolicy, Joint, joint, resolve_facing, wrap_deg

BIOMECHANICS_VERSION = "biomechanics_v1"
LOWER_JOINTS = ("lHip", "rHip", "lKnee", "rKnee", "lAnkle", "rAnkle")
ANKLES = ("lAnkle", "rAnkle")
TRUNK = ("midHip", "neck")
SHOULDERS = ("lShoulder", "rShoulder")
HIPS = ("lHip", "rHip")
POSTURE_RATES = {
    "left_knee_flexion_deg": ("left_knee_flexion_rate_deg_s", "left_knee_flexion_accel_deg_s2", False),
    "right_knee_flexion_deg": ("right_knee_flexion_rate_deg_s", "right_knee_flexion_accel_deg_s2", False),
    "mean_knee_flexion_deg": ("mean_knee_flexion_rate_deg_s", "mean_knee_flexion_accel_deg_s2", False),
    "torso_facing_deg": ("turn_rate_deg_s", "turn_accel_deg_s2", True),
    "head_direction_deg": ("head_turn_rate_deg_s", "head_turn_accel_deg_s2", True),
    "torso_twist_deg": ("torso_twist_rate_deg_s", "torso_twist_accel_deg_s2", True),
    "trunk_lean_deg": ("trunk_lean_rate_deg_s", None, False),
    "stance_width_m": ("stance_width_rate_mps", None, False),
    "stance_depth_m": ("stance_depth_rate_mps", None, False),
    "pelvis_height_m": ("pelvis_height_rate_mps", None, False),
    "target_facing_delta_deg": ("target_orientation_rate_deg_s", None, True),
}


@dataclass(frozen=True)
class BiomechanicsPolicy:
    """Provisional joint, anatomy, and native-rate continuity gates."""

    max_joint_error_cm: float = 15.0
    max_gap_ms: int = 45
    max_turn_rate_deg_s: float = 1125.0
    max_knee_rate_deg_s: float = 1500.0
    leg_segment_range_m: tuple[float, float] = (0.16, 0.75)
    trunk_length_range_m: tuple[float, float] = (0.18, 1.05)
    foot_length_range_m: tuple[float, float] = (0.06, 0.38)
    stance_range_m: tuple[float, float] = (0.02, 2.0)
    reference_frames: int = 250
    min_reference_frames: int = 5


@dataclass(frozen=True)
class PoseObservation:
    """One native pose sample; the motion vector, when supplied, must be causal."""

    period: int
    timestamp_ms: int
    joints: Mapping[str, Any] | None
    player_id: int | None = None
    velocity_xy_mps: tuple[float, float] | None = None


@dataclass(frozen=True)
class PlayerNormalization:
    """References fitted from prior measured frames of the same player."""

    leg_length_m: float | None = None
    pelvis_height_m: float | None = None
    leg_length_sensitivity_m: float | None = None
    pelvis_height_sensitivity_m: float | None = None


class FeatureQuality(TypedDict):
    """Joint dependency metadata and a radius-based feature sensitivity."""

    status: str
    source_joints: list[str]
    max_joint_error_cm: float | None
    sensitivity: float | None
    reasons: list[str]


class PoseProfile(TypedDict):
    """Feature values, gates and lineage for one observation."""

    metric_version: str
    lineage: str
    pose_present: bool
    normalization: str
    features: dict[str, float | None]
    quality: dict[str, FeatureQuality]
    joint_quality: dict[str, dict[str, Any]]
    facing: dict[str, Any]


class PoseProfileSample(PoseProfile):
    """A measured-clock profile with attached temporal features and context."""

    period: int
    timestamp_ms: int
    player_id: int | None
    movement_phase: str | None


class Vector(NamedTuple):
    """Joint-relative displacement and a simultaneous-radius perturbation."""

    xyz: tuple[float, float, float]
    radius_m: float


def _points(item: Joint) -> tuple[float, float, float]:
    """Return XYZ in metres from a parsed source joint."""
    return item.x, item.y, item.z


def _angle_sensitivity(length: float, radius: float, limit_deg: float) -> float:
    """Angular sensitivity if a segment vector is perturbed within the given radius."""
    if length <= radius or length <= 1e-8:
        return limit_deg
    return min(limit_deg, math.degrees(math.asin(radius / length)))


def _max_real(values: Iterable[float | None]) -> float | None:
    """Return the largest observed value or missing when all inputs are missing."""
    return max((value for value in values if value is not None), default=None)


def _normal_ratio(
    numerator: float | None, radius: float | None, denominator: float | None, denominator_radius: float | None
) -> tuple[float | None, float | None]:
    """Evaluate the ratio and the largest change within the joint-radius box when bounded."""
    if numerator is None or denominator is None or not math.isfinite(denominator) or denominator <= 0:
        return None, None
    value = numerator / denominator
    if radius is None or denominator_radius is None or denominator_radius >= denominator:
        return value, None
    extremes = [
        n / d
        for n in (numerator - radius, numerator + radius)
        for d in (denominator - denominator_radius, denominator + denominator_radius)
    ]
    return value, max(abs(extreme - value) for extreme in extremes)


class _Geometry:
    """Calculate features and annotate their exact joint dependencies."""

    def __init__(self, joints: Mapping[str, Any] | None, policy: BiomechanicsPolicy) -> None:
        """Parse each source joint once and distinguish absence, invalidity, and uncertainty."""
        self.parsed = {name: joint(joints, name) for name in JOINT_NAMES}
        self.joint_quality = {}
        self.features: dict[str, float | None] = {}
        self.quality: dict[str, FeatureQuality] = {}
        for name, item in self.parsed.items():
            if item is None:
                status = "missing" if (joints or {}).get(name) is None else "invalid"
                error = None
            else:
                error = item.error_cm
                status = (
                    "unknown_uncertainty"
                    if error is None
                    else "high_uncertainty"
                    if error > policy.max_joint_error_cm
                    else "available"
                )
            self.joint_quality[name] = {"status": status, "p90_mae_cm": error}

    def add(
        self,
        name: str,
        value: float | None,
        dependencies: tuple[str, ...],
        sensitivity: float | None = None,
        reason: str = "geometry_unavailable",
    ) -> None:
        """Store the value only when all required joints and geometry pass."""
        reasons = [
            f"{dep}:{self.joint_quality[dep]['status']}"
            for dep in dependencies
            if self.joint_quality[dep]["status"] != "available"
        ]
        if value is None and not reasons:
            reasons.append(reason)
        self.features[name] = value if not reasons else None
        self.quality[name] = {
            "status": "available" if not reasons else "unavailable",
            "source_joints": list(dependencies),
            "max_joint_error_cm": _max_real(self.joint_quality[dep]["p90_mae_cm"] for dep in dependencies),
            "sensitivity": sensitivity if not reasons else None,
            "reasons": reasons,
        }

    def vector(self, origin_names: tuple[str, ...], tip_names: tuple[str, ...]) -> Vector | None:
        """Return the vector between two named joints or group centroids."""
        if any(self.joint_quality[name]["status"] != "available" for name in (*origin_names, *tip_names)):
            return None
        origin = [self.parsed[name] for name in origin_names]
        tip = [self.parsed[name] for name in tip_names]
        origin_center = [statistics.fmean(coord) for coord in zip(*(_points(item) for item in origin if item))]
        tip_center = [statistics.fmean(coord) for coord in zip(*(_points(item) for item in tip if item))]
        radius = statistics.fmean(item.error_cm for item in origin if item) + statistics.fmean(
            item.error_cm for item in tip if item
        )
        return Vector(
            (tip_center[0] - origin_center[0], tip_center[1] - origin_center[1], tip_center[2] - origin_center[2]),
            radius / 100,
        )

    def available_vector(self, a: str, b: str, bounds_m: tuple[float, float]) -> Vector | None:
        """Return a single inter-joint vector within the anatomical length gate."""
        vector = self.vector((a,), (b,))
        if vector is not None and bounds_m[0] <= math.hypot(*vector.xyz) <= bounds_m[1]:
            return vector
        return None


def _leg_angles(geometry: _Geometry, policy: BiomechanicsPolicy) -> None:
    """Calculate independent leg angles and bilateral measures where both legs pass."""
    lengths, length_radii = [], []
    for side, prefix in (("l", "left"), ("r", "right")):
        hip, knee, ankle, shoulder = (f"{side}{name}" for name in ("Hip", "Knee", "Ankle", "Shoulder"))
        thigh = geometry.available_vector(knee, hip, policy.leg_segment_range_m)
        shank = geometry.available_vector(knee, ankle, policy.leg_segment_range_m)
        trunk = geometry.available_vector(hip, shoulder, policy.trunk_length_range_m)
        knee_sensitivity = None
        knee_flexion = None
        if thigh is not None and shank is not None:
            angle = angle_at_joint(thigh.xyz, (0.0, 0.0, 0.0), shank.xyz)
            knee_flexion = 180.0 - angle if angle is not None else None
            knee_sensitivity = min(
                180.0,
                _angle_sensitivity(math.hypot(*thigh.xyz), thigh.radius_m, 180.0)
                + _angle_sensitivity(math.hypot(*shank.xyz), shank.radius_m, 180.0),
            )
            lengths.append(math.hypot(*thigh.xyz) + math.hypot(*shank.xyz))
            length_radii.append(thigh.radius_m + shank.radius_m)
        geometry.add(
            f"{prefix}_knee_flexion_deg", knee_flexion, (hip, knee, ankle), knee_sensitivity, "implausible_segment"
        )
        hip_proxy = None
        hip_sensitivity = None
        if thigh is not None and trunk is not None:
            angle = angle_at_joint(trunk.xyz, (0.0, 0.0, 0.0), tuple(-value for value in thigh.xyz))
            hip_proxy = 180.0 - angle if angle is not None else None
            hip_sensitivity = min(
                180.0,
                _angle_sensitivity(math.hypot(*trunk.xyz), trunk.radius_m, 180.0)
                + _angle_sensitivity(math.hypot(*thigh.xyz), thigh.radius_m, 180.0),
            )
        geometry.add(
            f"{prefix}_hip_flexion_proxy_deg", hip_proxy, (shoulder, hip, knee), hip_sensitivity, "implausible_segment"
        )
    left = geometry.features["left_knee_flexion_deg"]
    right = geometry.features["right_knee_flexion_deg"]
    if left is not None and right is not None:
        combined = sum(geometry.quality[f"{prefix}_knee_flexion_deg"]["sensitivity"] for prefix in ("left", "right"))
        geometry.add("mean_knee_flexion_deg", (left + right) / 2, LOWER_JOINTS, combined / 2)
        geometry.add("knee_flexion_asymmetry_deg", abs(left - right), LOWER_JOINTS, min(180.0, combined))
    else:
        geometry.add("mean_knee_flexion_deg", None, LOWER_JOINTS, reason="bilateral_flexion_unavailable")
        geometry.add("knee_flexion_asymmetry_deg", None, LOWER_JOINTS, reason="bilateral_flexion_unavailable")
    geometry.add(
        "leg_length_m",
        statistics.fmean(lengths) if len(lengths) == 2 else None,
        LOWER_JOINTS,
        statistics.fmean(length_radii) if len(length_radii) == 2 else None,
        "implausible_segment",
    )


def _axis(geometry: _Geometry, pair: tuple[str, ...], length_range_m: tuple[float, float], name: str) -> float | None:
    """Return the unoriented ground-plane anatomical axis in [0, 180) degrees."""
    vector = geometry.vector((pair[0],), (pair[1],))
    length = math.hypot(*vector.xyz[:2]) if vector is not None else 0.0
    angle = None
    sensitivity = None
    if vector is not None and length_range_m[0] <= length <= length_range_m[1]:
        angle = math.degrees(math.atan2(vector.xyz[1], vector.xyz[0])) % 180.0
        sensitivity = _angle_sensitivity(length, vector.radius_m, 90.0)
    geometry.add(name, angle, pair, sensitivity, "implausible_axis_width")
    return angle


def _orientations(geometry: _Geometry, facing: dict[str, Any], facing_policy: FacingPolicy) -> tuple[str, ...]:
    """Expose axes, quality-gated heading, separation and head divergence."""
    shoulder = _axis(geometry, SHOULDERS, facing_policy.shoulder_width_m, "shoulder_axis_deg")
    hip = _axis(geometry, HIPS, facing_policy.hip_width_m, "hip_axis_deg")
    resolved = facing["status"] == "resolved"
    signals = facing["signals"]
    head_deps = ("nose", "neck") if signals["head_method"] == "nose_neck" else ("nose", "lEar", "rEar")
    torso_deps = tuple(
        dep
        for pair, name in ((SHOULDERS, "shoulder_chirality_deg"), (HIPS, "hip_chirality_deg"))
        if signals[name] is not None
        for dep in pair
    )
    facing_deps = torso_deps if facing["resolution_method"] == "shoulder_hip_chirality" else (*torso_deps, *head_deps)
    axis_sensitivity = [geometry.quality[name]["sensitivity"] for name in ("shoulder_axis_deg", "hip_axis_deg")]
    head_vec = geometry.vector(head_deps[1:], ("nose",))
    head_sensitivity = (
        _angle_sensitivity(math.hypot(*head_vec.xyz[:2]), head_vec.radius_m, 180.0) if head_vec is not None else None
    )
    torso_sensitivity = _max_real(axis_sensitivity)
    if facing["resolution_method"] == "chirality_head":
        torso_sensitivity = _max_real((torso_sensitivity, head_sensitivity))
    heading = facing["facing_deg"] if resolved else None
    geometry.add("torso_facing_deg", heading, facing_deps, torso_sensitivity, f"orientation_{facing['status']}")
    geometry.add("head_direction_deg", signals["head_direction_deg"], head_deps, head_sensitivity, "head_unavailable")
    twist = facing["shoulder_hip_delta_deg"] if resolved and shoulder is not None and hip is not None else None
    twist_sensitivity = sum(value for value in axis_sensitivity if value is not None)
    geometry.add("torso_twist_deg", twist, (*SHOULDERS, *HIPS), min(180.0, twist_sensitivity), "orientation_unresolved")
    separation = abs((hip - shoulder + 90) % 180 - 90) if hip is not None and shoulder is not None else None
    geometry.add(
        "shoulder_hip_separation_deg", separation, (*SHOULDERS, *HIPS), min(90.0, twist_sensitivity), "axis_unavailable"
    )
    divergence = facing["head_torso_delta_deg"] if resolved else None
    divergence_sensitivity = (
        min(180.0, torso_sensitivity + head_sensitivity)
        if torso_sensitivity is not None and head_sensitivity is not None
        else None
    )
    geometry.add(
        "head_torso_delta_deg",
        divergence,
        tuple(dict.fromkeys((*facing_deps, *head_deps))),
        divergence_sensitivity,
        "orientation_unresolved",
    )
    return facing_deps


def _project(xy: tuple[float, ...], bearing_deg: float) -> float:
    """Signed projection along a pitch bearing (0 is +x, counter-clockwise)."""
    beta = math.radians(bearing_deg)
    return xy[0] * math.cos(beta) + xy[1] * math.sin(beta)


def _project_sensitivity(vector: Vector, bearing_sensitivity_deg: float | None) -> float | None:
    """Bound the combined effect of shift in vector and projection bearing."""
    if bearing_sensitivity_deg is None:
        return None
    turn_factor = 2 * math.sin(math.radians(min(180.0, bearing_sensitivity_deg)) / 2)
    return vector.radius_m + turn_factor * math.hypot(*vector.xyz[:2])


def _stance_and_trunk(
    geometry: _Geometry, policy: BiomechanicsPolicy, facing_deps: tuple[str, ...], normalization: PlayerNormalization
) -> str:
    """Calculate posture features in the player-local coordinate frame where available."""
    facing = geometry.features["torso_facing_deg"]
    bearing_error = geometry.quality["torso_facing_deg"]["sensitivity"]
    stance = geometry.vector(("rAnkle",), ("lAnkle",))
    width = math.hypot(*stance.xyz[:2]) if stance is not None else None
    if width is not None and not policy.stance_range_m[0] <= width <= policy.stance_range_m[1]:
        width = None
    stance_radius = stance.radius_m if stance is not None else None
    geometry.add("stance_width_m", width, ANKLES, stance_radius, "implausible_stance")
    use_reference = normalization.leg_length_m is not None
    width_norm, width_sensitivity = _normal_ratio(
        width,
        stance_radius,
        normalization.leg_length_m if use_reference else geometry.features["leg_length_m"],
        normalization.leg_length_sensitivity_m if use_reference else geometry.quality["leg_length_m"]["sensitivity"],
    )
    geometry.add(
        "stance_width_norm",
        width_norm,
        ANKLES if use_reference else LOWER_JOINTS,
        width_sensitivity,
        "scale_unavailable",
    )
    stance_deps = tuple(dict.fromkeys((*ANKLES, *facing_deps)))
    depth = _project(stance.xyz, facing) if width is not None and facing is not None and stance is not None else None
    stance_sensitivity = _project_sensitivity(stance, bearing_error) if stance is not None else None
    geometry.add("stance_depth_m", abs(depth) if depth is not None else None, stance_deps, stance_sensitivity)
    geometry.add("left_ankle_forward_of_right_m", depth, stance_deps, stance_sensitivity)
    lateral = (
        _project(stance.xyz, facing + 90) if width is not None and facing is not None and stance is not None else None
    )
    geometry.add("left_ankle_left_of_right_m", lateral, stance_deps, stance_sensitivity)
    pelvis_deps = (*ANKLES, "midHip")
    pelvis = geometry.vector(ANKLES, ("midHip",))
    height = pelvis.xyz[2] if pelvis is not None and 0.10 <= pelvis.xyz[2] <= 1.35 else None
    pelvis_radius = pelvis.radius_m if pelvis is not None else None
    geometry.add("pelvis_height_m", height, pelvis_deps, pelvis_radius, "implausible_relative_height")
    height_leg_norm, height_leg_sensitivity = _normal_ratio(
        height,
        pelvis_radius,
        normalization.leg_length_m if use_reference else geometry.features["leg_length_m"],
        normalization.leg_length_sensitivity_m if use_reference else geometry.quality["leg_length_m"]["sensitivity"],
    )
    height_leg_deps = pelvis_deps if use_reference else tuple(dict.fromkeys((*pelvis_deps, *LOWER_JOINTS)))
    geometry.add(
        "pelvis_height_leg_norm", height_leg_norm, height_leg_deps, height_leg_sensitivity, "scale_unavailable"
    )
    rel_height, height_sensitivity = _normal_ratio(
        height,
        pelvis_radius,
        normalization.pelvis_height_m,
        normalization.pelvis_height_sensitivity_m,
    )
    geometry.add(
        "pelvis_lowering_norm",
        1.0 - rel_height if rel_height is not None else None,
        pelvis_deps,
        height_sensitivity,
        "reference_unavailable",
    )
    pelvis_facing_deps = tuple(dict.fromkeys((*pelvis_deps, *facing_deps)))
    pelvis_shift = _project(pelvis.xyz, facing + 90) if pelvis is not None and facing is not None else None
    pelvis_shift_sensitivity = _project_sensitivity(pelvis, bearing_error) if pelvis is not None else None
    geometry.add("pelvis_lateral_offset_m", pelvis_shift, pelvis_facing_deps, pelvis_shift_sensitivity)
    trunk = geometry.available_vector(*TRUNK, policy.trunk_length_range_m)
    lean = None
    trunk_sensitivity = None
    if trunk is not None:
        horizontal = math.hypot(*trunk.xyz[:2])
        if trunk.xyz[2] > 0:
            lean = math.degrees(math.atan2(horizontal, trunk.xyz[2]))
            trunk_sensitivity = _angle_sensitivity(math.hypot(*trunk.xyz), trunk.radius_m, 90.0)
    geometry.add("trunk_lean_deg", lean, TRUNK, trunk_sensitivity, "implausible_trunk")
    for name, angle in (("trunk_forward_lean_deg", 0.0), ("trunk_lateral_lean_deg", 90.0)):
        directional_lean = None
        directional_sensitivity = None
        if lean is not None and trunk is not None and facing is not None:
            projection = _project(trunk.xyz, facing + angle)
            directional_lean = math.degrees(math.atan2(projection, trunk.xyz[2]))
            projected_error = _project_sensitivity(trunk, bearing_error)
            if projected_error is not None:
                delta = math.hypot(projected_error, trunk.radius_m)
                directional_sensitivity = _angle_sensitivity(math.hypot(projection, trunk.xyz[2]), delta, 180.0)
        deps = tuple(dict.fromkeys((*TRUNK, *facing_deps)))
        geometry.add(name, directional_lean, deps, directional_sensitivity, "directional_lean_unavailable")
    return "player_reference" if use_reference else "instantaneous_leg_length"


def _feet_and_target(
    geometry: _Geometry,
    policy: BiomechanicsPolicy,
    facing_deps: tuple[str, ...],
    target_bearing_deg: float | None,
) -> None:
    """Compute signed foot headings and alignment to an explicitly supplied target."""
    target_available = target_bearing_deg is not None and math.isfinite(target_bearing_deg)
    foot_fields = []
    for side, prefix in (("l", "left"), ("r", "right")):
        heel, big_toe, small_toe = (f"{side}{name}" for name in ("Heel", "BigToe", "SmallToe"))
        toes = (big_toe, small_toe)
        if geometry.joint_quality[small_toe]["status"] != "available":
            toes = (big_toe,)
        deps = (heel, *toes)
        vector = geometry.vector((heel,), toes)
        length = math.hypot(*vector.xyz[:2]) if vector is not None else 0.0
        heading = None
        sensitivity = None
        if vector is not None and policy.foot_length_range_m[0] <= length <= policy.foot_length_range_m[1]:
            heading = math.degrees(math.atan2(vector.xyz[1], vector.xyz[0])) % 360.0
            sensitivity = _angle_sensitivity(length, vector.radius_m, 180.0)
        geometry.add(f"{prefix}_foot_heading_deg", heading, deps, sensitivity, "implausible_foot_length")
        foot_fields.append((heading, deps, sensitivity))
        delta = wrap_deg(target_bearing_deg - heading) if target_available and heading is not None else None
        geometry.add(
            f"{prefix}_foot_target_delta_deg",
            delta,
            deps,
            sensitivity,
            "target_unavailable" if not target_available else "heading_unavailable",
        )
    (left, left_deps, left_error), (right, right_deps, right_error) = foot_fields
    geometry.add(
        "foot_alignment_asymmetry_deg",
        abs(wrap_deg(left - right)) if left is not None and right is not None else None,
        (*left_deps, *right_deps),
        min(180.0, left_error + right_error) if left_error is not None and right_error is not None else None,
        "bilateral_heading_unavailable",
    )
    facing = geometry.features["torso_facing_deg"]
    delta = wrap_deg(target_bearing_deg - facing) if target_available and facing is not None else None
    geometry.add(
        "target_facing_delta_deg",
        delta,
        facing_deps,
        geometry.quality["torso_facing_deg"]["sensitivity"],
        "target_unavailable" if not target_available else "orientation_unresolved",
    )


def posture(
    joints: Mapping[str, Any] | None,
    *,
    target_bearing_deg: float | None = None,
    normalization: PlayerNormalization | None = None,
    policy: BiomechanicsPolicy = BiomechanicsPolicy(),
    facing_policy: FacingPolicy = FacingPolicy(),
) -> PoseProfile:
    """Derive anatomical proxies and per-feature quality for one measured skeleton."""
    geometry = _Geometry(joints, policy)
    facing = resolve_facing(joints, facing_policy)
    _leg_angles(geometry, policy)
    facing_deps = _orientations(geometry, facing, facing_policy)
    normalization_mode = _stance_and_trunk(geometry, policy, facing_deps, normalization or PlayerNormalization())
    _feet_and_target(geometry, policy, facing_deps, target_bearing_deg)
    return {
        "metric_version": BIOMECHANICS_VERSION,
        "lineage": "DERIVED",
        "pose_present": bool(joints),
        "normalization": normalization_mode,
        "features": geometry.features,
        "quality": geometry.quality,
        "joint_quality": geometry.joint_quality,
        "facing": facing,
    }


def _reference(profiles: Iterable[PoseProfile], min_frames: int) -> PlayerNormalization:
    """Use prior robust leg scale and an upper historical pelvis-height reference."""
    legs, pelvises, leg_radii, pelvis_radii = [], [], [], []
    for profile in profiles:
        for name, values, sensitivities in (
            ("leg_length_m", legs, leg_radii),
            ("pelvis_height_m", pelvises, pelvis_radii),
        ):
            value = profile["features"][name]
            if value is not None:
                values.append(value)
                sensitivity = profile["quality"][name]["sensitivity"]
                if sensitivity is not None:
                    sensitivities.append(sensitivity)
    upper_pelvis = sorted(pelvises)[math.ceil(0.90 * len(pelvises)) - 1] if len(pelvises) >= min_frames else None
    return PlayerNormalization(
        leg_length_m=statistics.median(legs) if len(legs) >= min_frames else None,
        pelvis_height_m=upper_pelvis,
        leg_length_sensitivity_m=_max_real(leg_radii),
        pelvis_height_sensitivity_m=_max_real(pelvis_radii),
    )


def fit_player_normalization(
    profiles: Iterable[PoseProfile], policy: BiomechanicsPolicy = BiomechanicsPolicy()
) -> PlayerNormalization:
    """Fit references from an explicitly supplied training or historical sample of one player."""
    return _reference(profiles, policy.min_reference_frames)


def _derivative(
    current: PoseProfile,
    previous: PoseProfile | None,
    source: str,
    target: str,
    seconds: float | None,
    circular: bool,
    max_rate: float | None = None,
) -> None:
    """Use a backward finite difference between uninterrupted measured samples."""
    now = current["features"][source]
    prior = previous["features"][source] if previous is not None else None
    now_quality = current["quality"][source]
    prior_quality = previous["quality"][source] if previous is not None else None
    quality: FeatureQuality = {
        "status": "unavailable",
        "source_joints": list(
            dict.fromkeys([*now_quality["source_joints"], *(prior_quality["source_joints"] if prior_quality else [])])
        ),
        "max_joint_error_cm": _max_real(
            (now_quality["max_joint_error_cm"], prior_quality["max_joint_error_cm"] if prior_quality else None)
        ),
        "sensitivity": None,
        "reasons": ["history_unavailable"] if seconds is None else ["source_feature_unavailable"],
    }
    value = None
    if now is not None and prior is not None and seconds is not None and prior_quality is not None:
        change = wrap_deg(now - prior) if circular else now - prior
        candidate = change / seconds
        if max_rate is not None and abs(candidate) > max_rate:
            quality["reasons"] = ["temporal_discontinuity"]
        else:
            value = candidate
            now_error, prior_error = now_quality["sensitivity"], prior_quality["sensitivity"]
            if now_error is not None and prior_error is not None:
                quality["sensitivity"] = (
                    min(180.0, now_error + prior_error) if circular else now_error + prior_error
                ) / seconds
            quality["status"] = "available"
            quality["reasons"] = []
    current["features"][target] = value
    current["quality"][target] = quality


def _movement_phase(
    velocity: tuple[float, float] | None, previous_velocity: tuple[float, float] | None, seconds: float | None
) -> tuple[str | None, float | None]:
    """Classify a contemporaneous speed change from optional causal tracking."""
    if seconds is None or velocity is None or previous_velocity is None:
        return None, None
    if not all(math.isfinite(value) for value in (*velocity, *previous_velocity)):
        return None, None
    speed_delta = (math.hypot(*velocity) - math.hypot(*previous_velocity)) / seconds
    phase = "decelerating" if speed_delta < -0.75 else "accelerating" if speed_delta > 0.75 else "steady"
    return phase, speed_delta


def posture_series(
    observations: Iterable[PoseObservation],
    *,
    target_bearing_deg: float | None = None,
    normalization: PlayerNormalization | None = None,
    policy: BiomechanicsPolicy = BiomechanicsPolicy(),
    facing_policy: FacingPolicy = FacingPolicy(),
) -> list[PoseProfileSample]:
    """Derive native-rate causal motion features, restarting across gaps or player and period changes."""
    if policy.reference_frames < 1 or policy.min_reference_frames < 1:
        raise ValueError("Reference sample sizes must be positive.")
    reference_history: dict[int | None, deque[PoseProfile]] = defaultdict(lambda: deque(maxlen=policy.reference_frames))
    previous_samples: dict[int | None, tuple[PoseObservation, PoseProfileSample, float | None]] = {}
    output: list[PoseProfileSample] = []
    for observation in observations:
        key = observation.player_id
        previous = previous_samples.get(key)
        if previous is not None:
            if (observation.period, observation.timestamp_ms) <= (previous[0].period, previous[0].timestamp_ms):
                raise ValueError("Pose observations must increase by period and timestamp for each player.")
        history = reference_history[key]
        profile = posture(
            observation.joints,
            target_bearing_deg=target_bearing_deg,
            normalization=normalization or _reference(history, policy.min_reference_frames),
            policy=policy,
            facing_policy=facing_policy,
        )
        if profile["pose_present"]:
            history.append(profile)
        previous_sample = previous[0] if previous is not None else None
        previous_profile = None
        seconds = None
        if previous_sample is not None and previous_sample.period == observation.period:
            gap = observation.timestamp_ms - previous_sample.timestamp_ms
            if gap <= policy.max_gap_ms and previous_sample.joints and observation.joints:
                seconds = gap / 1000.0
                previous_profile = previous[1]
        source_rates = POSTURE_RATES.items()
        for source, (rate, accel, circular) in source_rates:
            max_rate = (
                policy.max_turn_rate_deg_s
                if circular
                else (policy.max_knee_rate_deg_s if "knee_flexion" in source else None)
            )
            _derivative(profile, previous_profile, source, rate, seconds, circular, max_rate)
            if accel is not None:
                previous_seconds = previous[2] if previous is not None else None
                accel_seconds = (
                    (seconds + previous_seconds) / 2 if seconds is not None and previous_seconds is not None else None
                )
                _derivative(profile, previous_profile, rate, accel, accel_seconds, False)
        phase, speed_delta = _movement_phase(
            observation.velocity_xy_mps, previous_sample.velocity_xy_mps if previous_sample else None, seconds
        )
        if (
            phase == "accelerating"
            and previous_profile is not None
            and previous_profile["movement_phase"] == "decelerating"
        ):
            phase = "reaccelerating"
        profile["features"]["speed_change_mps2"] = speed_delta
        profile["quality"]["speed_change_mps2"] = {
            "status": "available" if speed_delta is not None else "unavailable",
            "source_joints": [],
            "max_joint_error_cm": None,
            "sensitivity": None,
            "reasons": [] if speed_delta is not None else ["causal_tracking_unavailable"],
        }
        sample: PoseProfileSample = {
            **profile,
            "period": observation.period,
            "timestamp_ms": observation.timestamp_ms,
            "player_id": observation.player_id,
            "movement_phase": phase,
        }
        output.append(sample)
        previous_samples[key] = (observation, sample, seconds)
    return output
