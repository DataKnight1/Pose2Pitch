"""Conservative body-facing resolution from labelled 3D joints (docs/architecture.md, facing_v2).

A shoulder or hip *axis* has a 180-degree ambiguity. SkillCorner joints are labelled
left/right, and the upstream helper (`src/features/pose_orientation.py`) defines
facing as the left->right axis rotated by +90 degrees, so labelled chirality carries
a direction. A left/right label swap or a whole-body front/back confusion would flip
it, so chirality is never trusted alone:

* torso signals: shoulder chirality and hip chirality (XY only; pose z is relative);
* a label-free head signal: nose minus ear midpoint, falling back to nose minus neck;
* `resolved` requires at least `min_agreeing_signals` mutually consistent signals,
  with no pair disagreeing by more than `max_disagreement_deg`;
* otherwise `facing_deg` is None and the reason is reported.

Ball position and movement direction are deliberately NOT used: the DRS scores
alignment to the ball, and movement/facing disagreement is a research feature, so
using either to choose the sign would make those quantities circular.

`orientation_confidence` is 100 x the mean resultant length of the agreeing unit
vectors (a circular-statistics agreement measure). It is project-derived, not a
probability and not a SkillCorner field. All signals come from one estimator, so
agreement is internal consistency, not ground truth.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping

RESOLVER_VERSION = "facing_v2"

#: The 29 joints documented in SkillCorner `data/bodypose/README.md`.
JOINT_NAMES: tuple[str, ...] = (
    "nose",
    "neck",
    "lEye",
    "rEye",
    "lEar",
    "rEar",
    "lShoulder",
    "rShoulder",
    "lElbow",
    "rElbow",
    "lWrist",
    "rWrist",
    "lThumb",
    "rThumb",
    "lPinky",
    "rPinky",
    "midHip",
    "lHip",
    "rHip",
    "lKnee",
    "rKnee",
    "lAnkle",
    "rAnkle",
    "lHeel",
    "rHeel",
    "lBigToe",
    "rBigToe",
    "lSmallToe",
    "rSmallToe",
)


@dataclass(frozen=True)
class FacingPolicy:
    """Gates; defaults recorded in config/settings.json `research.facing_resolver`."""

    max_joint_error_cm: float = 15.0  # upstream DEFAULT_MAX_ERR_CM
    shoulder_width_m: tuple[float, float] = (0.15, 0.60)  # upstream PLAUSIBLE_WIDTH_M
    hip_width_m: tuple[float, float] = (0.10, 0.40)  # provisional: sample p1-p99 = 0.18-0.24 m
    min_head_projection_m: float = 0.02
    max_disagreement_deg: float = 90.0
    min_agreeing_signals: int = 2

    @classmethod
    def from_config(cls, cfg: Mapping[str, Any] | None) -> "FacingPolicy":
        """Build a policy from the `facing_resolver` settings block; missing keys keep the defaults."""
        if not cfg:
            return cls()
        return cls(
            max_joint_error_cm=float(cfg.get("max_joint_error_cm", cls.max_joint_error_cm)),
            shoulder_width_m=tuple(cfg.get("shoulder_width_m", cls.shoulder_width_m)),
            hip_width_m=tuple(cfg.get("hip_width_m", cls.hip_width_m)),
            min_head_projection_m=float(cfg.get("min_head_projection_m", cls.min_head_projection_m)),
            max_disagreement_deg=float(cfg.get("max_disagreement_deg", cls.max_disagreement_deg)),
            min_agreeing_signals=int(cfg.get("min_agreeing_signals", cls.min_agreeing_signals)),
        )


@dataclass(frozen=True)
class Joint:
    """One labelled 3D joint in metres with its `p90_mae_cm` uncertainty (or `None`)."""

    x: float
    y: float
    z: float
    error_cm: float | None


def _finite(value: Any) -> bool:
    """True for a finite int or float (booleans excluded)."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def joint(joints: Mapping[str, Any] | None, name: str) -> Joint | None:
    """Provider joint (`{"xyz": [...], "p90_mae_cm": e}`) or bare `[x, y, z]`; invalid -> None."""
    if not joints:
        return None
    item = joints.get(name)
    error = None
    if isinstance(item, Mapping):
        error = item.get("p90_mae_cm")
        item = item.get("xyz")
    if not isinstance(item, (list, tuple)) or len(item) < 3 or not all(_finite(v) for v in item[:3]):
        return None
    if error is not None and (not _finite(error) or error < 0):
        return None
    return Joint(float(item[0]), float(item[1]), float(item[2]), None if error is None else float(error))


def wrap_deg(angle: float) -> float:
    """Wrap to [-180, 180)."""
    return (angle + 180.0) % 360.0 - 180.0


def angular_difference_deg(a: float, b: float) -> float:
    """Absolute circular difference in [0, 180]."""
    return abs(wrap_deg(a - b))


def chirality_forward_deg(left: Joint, right: Joint) -> float | None:
    """Ground-plane facing implied by a labelled pair: (right - left) rotated +90 degrees."""
    fx, fy = -(right.y - left.y), right.x - left.x
    if math.hypot(fx, fy) < 1e-6:
        return None
    return wrap_deg(math.degrees(math.atan2(fy, fx)))


def _worst_error(*items: Joint) -> float | None:
    """Largest joint uncertainty of the group, or `None` if any joint has no recorded uncertainty."""
    errors = [j.error_cm for j in items if j.error_cm is not None]
    return max(errors) if len(errors) == len(items) else None


def _pair_signal(
    joints: Mapping[str, Any] | None,
    left_name: str,
    right_name: str,
    width_range: tuple[float, float],
    policy: FacingPolicy,
    reasons: list[str],
    label: str,
) -> dict[str, float] | None:
    """Facing direction from one labelled left/right joint pair, or `None` with a recorded reason.

    The pair is rejected when a joint is missing, the width is implausible or the
    uncertainty exceeds the policy; the reason is appended to `reasons`.
    """
    left, right = joint(joints, left_name), joint(joints, right_name)
    if left is None or right is None:
        reasons.append(f"{label}_missing")
        return None
    width = math.hypot(right.x - left.x, right.y - left.y)
    if not width_range[0] <= width <= width_range[1]:
        reasons.append(f"{label}_width_implausible")
        return None
    error = _worst_error(left, right)
    if error is None or error > policy.max_joint_error_cm:
        reasons.append(f"{label}_uncertainty")
        return None
    deg = chirality_forward_deg(left, right)
    if deg is None:
        reasons.append(f"{label}_degenerate")
        return None
    return {"deg": deg, "error_cm": error, "width_m": width}


def head_direction(joints: Mapping[str, Any] | None, policy: FacingPolicy = FacingPolicy()) -> dict | None:
    """Label-free head direction: nose minus ear midpoint, else nose minus neck."""
    nose = joint(joints, "nose")
    if nose is None or nose.error_cm is None or nose.error_cm > policy.max_joint_error_cm:
        return None
    left, right = joint(joints, "lEar"), joint(joints, "rEar")
    candidates = []
    if left is not None and right is not None:
        candidates.append(
            ("nose_ear_midpoint", ((left.x + right.x) / 2, (left.y + right.y) / 2), _worst_error(left, right))
        )
    neck = joint(joints, "neck")
    if neck is not None:
        candidates.append(("nose_neck", (neck.x, neck.y), neck.error_cm))
    for method, origin, error in candidates:
        if error is None or error > policy.max_joint_error_cm:
            continue
        vx, vy = nose.x - origin[0], nose.y - origin[1]
        if math.hypot(vx, vy) < policy.min_head_projection_m:
            continue
        return {
            "deg": wrap_deg(math.degrees(math.atan2(vy, vx))),
            "method": method,
            "error_cm": max(error, nose.error_cm),
        }
    return None


def _circular_mean(degrees: list[float]) -> tuple[float, float]:
    """Circular mean direction of `degrees` and its resultant length (1 = perfect agreement)."""
    sx = sum(math.cos(math.radians(d)) for d in degrees)
    sy = sum(math.sin(math.radians(d)) for d in degrees)
    n = len(degrees)
    return wrap_deg(math.degrees(math.atan2(sy, sx))), math.hypot(sx, sy) / n


def resolve_facing(joints: Mapping[str, Any] | None, policy: FacingPolicy = FacingPolicy()) -> dict[str, Any]:
    """Resolve torso facing with explicit status, reasons and agreement."""
    reasons: list[str] = []
    shoulder = _pair_signal(joints, "lShoulder", "rShoulder", policy.shoulder_width_m, policy, reasons, "shoulder")
    hip = _pair_signal(joints, "lHip", "rHip", policy.hip_width_m, policy, reasons, "hip")
    head = head_direction(joints, policy)
    if head is None:
        reasons.append("head_unavailable")
    torso = [s["deg"] for s in (shoulder, hip) if s]
    result: dict[str, Any] = {
        "resolver_version": RESOLVER_VERSION,
        "status": "unavailable",
        "facing_deg": None,
        "body_axis_deg": None,
        "orientation_confidence": None,
        "resolution_method": None,
        "is_ambiguous": True,
        "n_agreeing_signals": 0,
        "signals": {
            "shoulder_chirality_deg": round(shoulder["deg"], 2) if shoulder else None,
            "hip_chirality_deg": round(hip["deg"], 2) if hip else None,
            "head_direction_deg": round(head["deg"], 2) if head else None,
            "head_method": head["method"] if head else None,
        },
        "shoulder_hip_delta_deg": None,
        "head_torso_delta_deg": None,
        "worst_joint_error_cm": None,
        "reasons": reasons,
    }
    if not torso:
        if not joints:
            result["reasons"] = ["missing_pose"]
        return result
    torso_deg, _ = _circular_mean(torso)
    result["body_axis_deg"] = round((torso_deg + 90.0) % 180.0, 2)  # lateral axis folded to [0, 180)
    if shoulder and hip:
        result["shoulder_hip_delta_deg"] = round(wrap_deg(hip["deg"] - shoulder["deg"]), 2)
    if head:
        result["head_torso_delta_deg"] = round(wrap_deg(head["deg"] - torso_deg), 2)
    conflict = (
        shoulder and hip and angular_difference_deg(shoulder["deg"], hip["deg"]) > policy.max_disagreement_deg
    ) or (head and angular_difference_deg(head["deg"], torso_deg) > policy.max_disagreement_deg)
    agreeing = torso + ([head["deg"]] if head else [])
    result["n_agreeing_signals"] = 0 if conflict else len(agreeing)
    errors = [s["error_cm"] for s in (shoulder, hip, head) if s]
    result["worst_joint_error_cm"] = round(max(errors), 2)
    if conflict:
        result["status"] = "conflict"
        reasons.append("signals_disagree")
        return result
    if len(agreeing) < policy.min_agreeing_signals:
        result["status"] = "ambiguous"
        reasons.append("insufficient_agreeing_signals")
        return result
    _, resultant = _circular_mean(agreeing)
    result.update(
        status="resolved",
        facing_deg=round(torso_deg % 360.0, 2),
        orientation_confidence=round(100.0 * resultant, 1),
        resolution_method=(
            "chirality_head_consensus"
            if shoulder and hip and head
            else "shoulder_hip_chirality"
            if shoulder and hip
            else "chirality_head"
        ),
        is_ambiguous=False,
    )
    return result
