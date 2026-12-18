"""Skeleton signal quality (pose_quality_v1).

Measures quality without modifying source joints. Filtered views are new objects in
which failing joints are absent (missing), never moved or interpolated.

Checks per observation:
* validity: missing / invalid coordinates / unknown uncertainty;
* uncertainty: per-joint `p90_mae_cm` against a gate (default 15 cm, the upstream
  orientation gate); core joints (shoulders, hips, neck, midHip) summarized;
* anatomy: segment lengths (3D within the body; pose z is relative to the player's
  centroid, which is fine for intra-body lengths), bilateral asymmetry, and deviation
  from a player-local robust reference;
* placement: midHip XY vs the pose file's own player XY.

Across time (per player, within a period): facing angular discontinuities.

Thresholds are provisional engineering defaults recorded in the returned payload and
must be calibrated by EXP-003 on full data; they are not empirical truths.
"""

from __future__ import annotations

import math
import statistics
from dataclasses import asdict, dataclass
from typing import Any, Iterable, Mapping, Sequence

from pose2pitch.body.orientation import JOINT_NAMES, angular_difference_deg, joint

QUALITY_VERSION = "pose_quality_v1"
CORE_JOINTS = ("lShoulder", "rShoulder", "lHip", "rHip", "neck", "midHip")
SEGMENTS: dict[str, tuple[str, str]] = {
    "shoulder_width": ("lShoulder", "rShoulder"),
    "hip_width": ("lHip", "rHip"),
    "torso": ("neck", "midHip"),
    "l_upper_arm": ("lShoulder", "lElbow"),
    "r_upper_arm": ("rShoulder", "rElbow"),
    "l_forearm": ("lElbow", "lWrist"),
    "r_forearm": ("rElbow", "rWrist"),
    "l_thigh": ("lHip", "lKnee"),
    "r_thigh": ("rHip", "rKnee"),
    "l_shank": ("lKnee", "lAnkle"),
    "r_shank": ("rKnee", "rAnkle"),
}
BILATERAL = (("l_upper_arm", "r_upper_arm"), ("l_forearm", "r_forearm"), ("l_thigh", "r_thigh"), ("l_shank", "r_shank"))
#: Purpose -> joints that must pass validity and uncertainty gates.
PURPOSE_JOINTS: dict[str, tuple[str, ...]] = {
    "torso_orientation": ("lShoulder", "rShoulder", "lHip", "rHip"),
    "head_direction": ("nose", "lEar", "rEar"),
    "lower_body": ("lHip", "rHip", "lKnee", "rKnee", "lAnkle", "rAnkle"),
    "stance": ("lAnkle", "rAnkle"),
}


@dataclass(frozen=True)
class QualityPolicy:
    """Thresholds of the skeleton quality checks (pose_quality_v1); comments give the sample evidence."""

    max_joint_error_cm: float = 15.0
    max_bilateral_ratio: float = 1.35
    max_segment_deviation: float = 0.35  # relative to the player-local median
    max_hip_offset_m: float = 0.5  # sample p95 = 0.17 m, max 0.39 m
    max_facing_rate_deg_s: float = 1125.0  # 90 degrees in 80 ms


def _length(joints: Mapping[str, Any] | None, a: str, b: str) -> float | None:
    """3D length in metres between two named joints, or `None` if either is missing."""
    ja, jb = joint(joints, a), joint(joints, b)
    if ja is None or jb is None:
        return None
    return math.dist((ja.x, ja.y, ja.z), (jb.x, jb.y, jb.z))


def segment_lengths(joints: Mapping[str, Any] | None) -> dict[str, float | None]:
    """Lengths of the body segments defined in `SEGMENTS` for one skeleton."""
    return {name: _length(joints, a, b) for name, (a, b) in SEGMENTS.items()}


def observation_quality(
    joints: Mapping[str, Any] | None,
    player_xy: tuple[float, float] | None = None,
    policy: QualityPolicy = QualityPolicy(),
) -> dict[str, Any]:
    """Per-observation quality summary. `joints=None` means pose was not resolved."""
    if not joints:
        return {
            "quality_version": QUALITY_VERSION,
            "pose_present": False,
            "flags": ["no_pose"],
            "usable": {purpose: False for purpose in PURPOSE_JOINTS},
        }
    valid, invalid, unknown_error, high_error, errors = [], [], [], [], []
    for name in JOINT_NAMES:
        if name not in joints or joints.get(name) is None:
            continue
        item = joint(joints, name)
        if item is None:
            invalid.append(name)
            continue
        valid.append(name)
        if item.error_cm is None:
            unknown_error.append(name)
        else:
            errors.append(item.error_cm)
            if item.error_cm > policy.max_joint_error_cm:
                high_error.append(name)
    passing = set(valid) - set(unknown_error) - set(high_error)
    core_errors = [
        joint(joints, n).error_cm for n in CORE_JOINTS if n in valid and joint(joints, n).error_cm is not None
    ]
    lengths = segment_lengths(joints)
    flags: list[str] = []
    if invalid:
        flags.append("invalid_coordinates")
    if unknown_error:
        flags.append("unknown_uncertainty")
    if high_error:
        flags.append("high_uncertainty")
    asymmetric = []
    for left, right in BILATERAL:
        a, b = lengths[left], lengths[right]
        if a and b and max(a, b) / min(a, b) > policy.max_bilateral_ratio:
            asymmetric.append(left[2:])
    if asymmetric:
        flags.append("bilateral_asymmetry")
    hip_offset = None
    hip = joint(joints, "midHip")
    if hip is not None and player_xy is not None:
        hip_offset = math.hypot(hip.x - player_xy[0], hip.y - player_xy[1])
        if hip_offset > policy.max_hip_offset_m:
            flags.append("hip_far_from_player_xy")
    usable = {purpose: all(n in passing for n in names) for purpose, names in PURPOSE_JOINTS.items()}
    return {
        "quality_version": QUALITY_VERSION,
        "pose_present": True,
        "n_valid_joints": len(valid),
        "n_invalid_joints": len(invalid),
        "n_missing_joints": len(JOINT_NAMES) - len(valid) - len(invalid),
        "n_high_uncertainty": len(high_error),
        "median_error_cm": round(statistics.median(errors), 2) if errors else None,
        "worst_core_error_cm": round(max(core_errors), 2) if core_errors else None,
        "segment_lengths_m": {k: (round(v, 4) if v is not None else None) for k, v in lengths.items()},
        "asymmetric_segments": asymmetric,
        "hip_offset_m": round(hip_offset, 4) if hip_offset is not None else None,
        "flags": flags,
        "usable": usable,
        "policy": asdict(policy),
    }


def player_segment_reference(observations: Iterable[Mapping[str, float | None]]) -> dict[str, float | None]:
    """Robust (median) segment lengths for one player across their valid observations."""
    columns: dict[str, list[float]] = {name: [] for name in SEGMENTS}
    for lengths in observations:
        for name in SEGMENTS:
            value = lengths.get(name)
            if value is not None and value > 0:
                columns[name].append(value)
    return {name: (statistics.median(values) if len(values) >= 5 else None) for name, values in columns.items()}


def implausible_segments(
    lengths: Mapping[str, float | None], reference: Mapping[str, float | None], policy: QualityPolicy = QualityPolicy()
) -> list[str]:
    """Segments whose length deviates from the player's reference by more than the policy allows."""
    out = []
    for name, value in lengths.items():
        ref = reference.get(name)
        if value is not None and ref and abs(value - ref) / ref > policy.max_segment_deviation:
            out.append(name)
    return out


def filtered_joints(joints: Mapping[str, Any] | None, policy: QualityPolicy = QualityPolicy()) -> dict[str, Any]:
    """Analytical view: joints failing validity/uncertainty gates are absent. Source untouched."""
    if not joints:
        return {}
    out = {}
    for name, value in joints.items():
        item = joint(joints, name)
        if item is not None and item.error_cm is not None and item.error_cm <= policy.max_joint_error_cm:
            out[name] = value
    return out


def facing_discontinuities(
    series: Sequence[tuple[int, float | None]], policy: QualityPolicy = QualityPolicy()
) -> list[dict[str, Any]]:
    """Jumps in a per-player facing series `(timestamp_ms, facing_deg)` within one period.

    Only consecutive *resolved* samples at most 200 ms apart are compared; gaps are
    not bridged. Returns the offending pairs with their implied angular rate.
    """
    out = []
    previous = None
    for ts, deg in series:
        if deg is None:
            previous = None
            continue
        if previous is not None and 0 < ts - previous[0] <= 200:
            rate = angular_difference_deg(deg, previous[1]) / ((ts - previous[0]) / 1000.0)
            if rate > policy.max_facing_rate_deg_s:
                out.append({"from_ms": previous[0], "to_ms": ts, "rate_deg_s": round(rate, 1)})
        previous = (ts, deg)
    return out
