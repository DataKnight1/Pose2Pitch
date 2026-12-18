"""Body orientation and posture features with quality metadata (pose_features_v1).

Every feature is computed only from joints passing the pose_quality_v1 gates and is
None otherwise; nothing is defaulted or interpolated. Orientation features require a
*resolved* facing (facing_v2). Movement direction comes from causal tracking
velocity and is undefined below `min_speed_mps`.

Feature definitions (degrees, metres):
* `torso_facing_deg`            resolved torso facing (pitch frame, 0 = +x, CCW)
* `head_torso_delta_deg`        signed head direction minus torso facing
* `shoulder_hip_delta_deg`      signed hip minus shoulder chirality (trunk twist)
* `movement_facing_offset_deg`  |movement bearing - torso facing| in [0, 180]
* `movement_mode`               forward (<45), lateral (45-135), backward (>135)
* `left/right_knee_flexion_deg` 180 - 3D hip-knee-ankle angle (0 = straight leg)
* `stance_width_m`              XY ankle distance; `stance_width_norm` divides by a
                                player-local reference leg length when supplied
* `trunk_lean_deg`              angle of neck - midHip from the body vertical (pose z is
                                relative to the centroid, valid for intra-body vectors)
"""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

from pose2pitch.body.metrics import angle_at_joint
from pose2pitch.body.orientation import FacingPolicy, angular_difference_deg, joint, resolve_facing, wrap_deg
from pose2pitch.body.pose_quality import QualityPolicy, observation_quality

FEATURES_VERSION = "pose_features_v1"
MIN_SPEED_MPS = 1.0


def movement_mode(offset_deg: float | None) -> str | None:
    """Classify the facing-to-velocity offset as `forward` (<45°), `lateral` or `backward` (>135°)."""
    if offset_deg is None:
        return None
    return "forward" if offset_deg < 45 else "backward" if offset_deg > 135 else "lateral"


def _knee_flexion(joints: Mapping[str, Any] | None, side: str) -> float | None:
    """Knee flexion in degrees (180 minus the hip–knee–ankle angle) on one side, or `None`."""
    names = (f"{side}Hip", f"{side}Knee", f"{side}Ankle")
    if any(joint(joints, n) is None for n in names):
        return None
    angle = angle_at_joint(*(joints[n] for n in names))
    return None if angle is None else 180.0 - angle


def pose_features(
    joints: Mapping[str, Any] | None,
    velocity: Sequence[float] | None = None,
    player_xy: Sequence[float] | None = None,
    leg_length_ref_m: float | None = None,
    facing_policy: FacingPolicy = FacingPolicy(),
    quality_policy: QualityPolicy = QualityPolicy(),
    min_speed_mps: float = MIN_SPEED_MPS,
    facing: Mapping[str, Any] | None = None,
    quality: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Orientation and posture features of one skeleton with their quality metadata (pose_features_v1).

    `facing` / `quality`: optional precomputed resolve_facing / observation_quality results
    for these joints and policies (avoids recomputation in bulk materialization).
    """
    if quality is None:
        quality = observation_quality(joints, tuple(player_xy) if player_xy else None, quality_policy)
    if facing is None:
        facing = resolve_facing(joints, facing_policy)
    usable = quality["usable"]
    out: dict[str, Any] = {
        "features_version": FEATURES_VERSION,
        "pose_present": quality["pose_present"],
        "facing_status": facing["status"],
        "orientation_confidence": facing["orientation_confidence"],
        "quality_flags": quality["flags"],
        "torso_facing_deg": facing["facing_deg"],
        "head_torso_delta_deg": facing["head_torso_delta_deg"] if facing["status"] == "resolved" else None,
        "shoulder_hip_delta_deg": facing["shoulder_hip_delta_deg"],
        "movement_speed_mps": None,
        "movement_facing_offset_deg": None,
        "movement_mode": None,
        "left_knee_flexion_deg": None,
        "right_knee_flexion_deg": None,
        "stance_width_m": None,
        "stance_width_norm": None,
        "trunk_lean_deg": None,
    }
    if velocity is not None and all(isinstance(v, (int, float)) and math.isfinite(v) for v in velocity):
        speed = math.hypot(velocity[0], velocity[1])
        out["movement_speed_mps"] = speed
        if speed >= min_speed_mps and facing["facing_deg"] is not None:
            bearing = math.degrees(math.atan2(velocity[1], velocity[0]))
            offset = angular_difference_deg(bearing, facing["facing_deg"])
            out["movement_facing_offset_deg"] = round(offset, 3)
            out["movement_mode"] = movement_mode(offset)
    if not quality["pose_present"]:
        return out
    if usable["lower_body"]:
        out["left_knee_flexion_deg"] = _knee_flexion(joints, "l")
        out["right_knee_flexion_deg"] = _knee_flexion(joints, "r")
    if usable["stance"]:
        la, ra = joint(joints, "lAnkle"), joint(joints, "rAnkle")
        width = math.hypot(la.x - ra.x, la.y - ra.y)
        out["stance_width_m"] = width
        if leg_length_ref_m and leg_length_ref_m > 0:
            out["stance_width_norm"] = width / leg_length_ref_m
    neck, hip = joint(joints, "neck"), joint(joints, "midHip")
    if (
        neck
        and hip
        and neck.error_cm is not None
        and hip.error_cm is not None
        and max(neck.error_cm, hip.error_cm) <= quality_policy.max_joint_error_cm
    ):
        vx, vy, vz = neck.x - hip.x, neck.y - hip.y, neck.z - hip.z
        if math.hypot(vx, vy, vz) > 1e-6 and vz > 0:
            out["trunk_lean_deg"] = math.degrees(math.atan2(math.hypot(vx, vy), vz))
    return out


def signed_turn_deg(previous_deg: float | None, current_deg: float | None) -> float | None:
    """Signed facing change in [-180, 180); None if either sample is unresolved."""
    if previous_deg is None or current_deg is None:
        return None
    return wrap_deg(current_deg - previous_deg)
