"""The facing_v2 resolver: conventions, label swaps, uncertainty gates and ambiguity."""

import math

import pytest

from pose2pitch.body.metrics import resolve_body_facing
from pose2pitch.body.orientation import (
    JOINT_NAMES,
    FacingPolicy,
    angular_difference_deg,
    chirality_forward_deg,
    head_direction,
    joint,
    resolve_facing,
    wrap_deg,
)


def body(facing_deg, *, head_offset_deg=0.0, err=6.0, at=(10.0, -5.0)):
    """Synthetic labelled body facing `facing_deg` (anatomically consistent chirality)."""
    t = math.radians(facing_deg)
    fx, fy = math.cos(t), math.sin(t)
    rx, ry = fy, -fx  # right-hand side when facing (fx, fy)
    h = math.radians(facing_deg + head_offset_deg)
    hx, hy = math.cos(h), math.sin(h)
    hrx, hry = hy, -hx
    px, py = at

    def p(dx, dy, z):
        """One joint offset from the body origin."""
        return {"xyz": [px + dx, py + dy, z], "p90_mae_cm": err}

    return {
        "lShoulder": p(-0.19 * rx, -0.19 * ry, 1.45),
        "rShoulder": p(0.19 * rx, 0.19 * ry, 1.45),
        "lHip": p(-0.11 * rx, -0.11 * ry, 0.95),
        "rHip": p(0.11 * rx, 0.11 * ry, 0.95),
        "neck": p(0, 0, 1.52),
        "lEar": p(-0.088 * hrx, -0.088 * hry, 1.62),
        "rEar": p(0.088 * hrx, 0.088 * hry, 1.62),
        "nose": p(0.13 * hx, 0.13 * hy, 1.6),
    }


def swap(joints, *pairs):
    """Copy of `joints` with each left/right pair exchanged."""
    out = dict(joints)
    for left, right in pairs:
        out[left], out[right] = joints[right], joints[left]
    return out


def test_joint_vocabulary_matches_skillcorner_readme():
    assert len(JOINT_NAMES) == 29 and len(set(JOINT_NAMES)) == 29


@pytest.mark.parametrize("facing", [-179.5, -135.0, -90.0, -10.0, 0.0, 45.0, 90.0, 179.5, 180.0])
def test_consistent_body_resolves_to_its_facing_across_the_wrap(facing):
    result = resolve_facing(body(facing))
    assert result["status"] == "resolved"
    assert result["is_ambiguous"] is False
    assert angular_difference_deg(result["facing_deg"], facing) < 1e-6
    assert result["resolution_method"] == "chirality_head_consensus"
    assert result["n_agreeing_signals"] == 3
    assert result["orientation_confidence"] == pytest.approx(100.0)
    assert 0.0 <= result["body_axis_deg"] < 180.0


def test_upstream_convention_right_minus_left_rotated_plus_90():
    left = joint({"j": [-0.2, 0.0, 1.4]}, "j")
    right = joint({"j": [0.2, 0.0, 1.4]}, "j")
    assert chirality_forward_deg(left, right) == pytest.approx(90.0)
    assert chirality_forward_deg(left, left) is None


def test_shoulder_label_swap_is_a_conflict_not_a_guess():
    result = resolve_facing(swap(body(30), ("lShoulder", "rShoulder")))
    assert result["status"] == "conflict"
    assert result["facing_deg"] is None and result["is_ambiguous"] is True
    assert "signals_disagree" in result["reasons"]


def test_whole_body_label_swap_contradicts_label_free_head():
    joints = swap(body(30), ("lShoulder", "rShoulder"), ("lHip", "rHip"))
    result = resolve_facing(joints)
    assert result["status"] == "conflict"
    assert result["facing_deg"] is None


def test_chirality_alone_without_head_still_needs_two_signals():
    joints = {k: v for k, v in body(120).items() if k not in {"nose"}}
    both = resolve_facing(joints)
    assert both["status"] == "resolved" and both["resolution_method"] == "shoulder_hip_chirality"
    single = resolve_facing({k: joints[k] for k in ("lShoulder", "rShoulder")})
    assert single["status"] == "ambiguous"
    assert single["facing_deg"] is None and single["body_axis_deg"] is not None
    assert "insufficient_agreeing_signals" in single["reasons"]


def test_head_turn_is_reported_as_signed_decoupling_not_a_conflict():
    result = resolve_facing(body(0, head_offset_deg=60))
    assert result["status"] == "resolved"
    assert result["head_torso_delta_deg"] == pytest.approx(60.0, abs=0.1)
    assert result["orientation_confidence"] < 100.0
    beyond = resolve_facing(body(0, head_offset_deg=120))
    assert beyond["status"] == "conflict"


def test_uncertainty_gate_rejects_noisy_pairs():
    joints = body(45)
    joints["lShoulder"] = {**joints["lShoulder"], "p90_mae_cm": 40.0}
    result = resolve_facing(joints)
    assert result["signals"]["shoulder_chirality_deg"] is None
    assert "shoulder_uncertainty" in result["reasons"]
    assert result["status"] == "resolved"  # hips + head still agree
    strict = resolve_facing(body(45, err=12.0), FacingPolicy(max_joint_error_cm=10.0))
    assert strict["status"] == "unavailable"


def test_unknown_uncertainty_never_passes_the_gate():
    bare = {name: value["xyz"] for name, value in body(10).items()}
    assert resolve_facing(bare)["status"] == "unavailable"


def test_implausible_width_is_rejected():
    joints = body(0)
    joints["rShoulder"] = {
        **joints["lShoulder"],
        "xyz": [joints["lShoulder"]["xyz"][0] + 0.01, *joints["lShoulder"]["xyz"][1:]],
    }
    result = resolve_facing(joints)
    assert "shoulder_width_implausible" in result["reasons"]


@pytest.mark.parametrize("value", [None, {}, {"lShoulder": None}])
def test_missing_pose_is_unavailable(value):
    result = resolve_facing(value)
    assert result["status"] == "unavailable"
    assert result["facing_deg"] is None and result["body_axis_deg"] is None


def test_invalid_coordinates_are_missing():
    assert joint({"a": [1, float("nan"), 2]}, "a") is None
    assert joint({"a": [True, 1, 2]}, "a") is None
    assert joint({"a": {"xyz": [1, 2, 3], "p90_mae_cm": -1}}, "a") is None
    assert joint({"a": {"xyz": [1, 2]}}, "a") is None


def test_head_direction_falls_back_to_neck_when_ears_fail():
    joints = body(-60)
    joints["lEar"] = {**joints["lEar"], "p90_mae_cm": 50.0}
    head = head_direction(joints)
    assert head["method"] == "nose_neck"
    assert angular_difference_deg(head["deg"], -60) < 1e-6


def test_deprecated_alias_ignores_ball_and_velocity():
    joints = {k: body(90)[k] for k in ("lShoulder", "rShoulder")}
    legacy = resolve_body_facing(joints, velocity_xy=(0.0, -5.0), ball_xy=(0.0, -30.0), player_xy=(0.0, 0.0))
    assert legacy == resolve_facing(joints)
    assert legacy["facing_deg"] is None  # a single signal is never resolved by ball/velocity


def test_wrap_helpers():
    assert wrap_deg(180.0) == -180.0
    assert wrap_deg(-190.0) == pytest.approx(170.0)
    assert angular_difference_deg(179.0, -179.0) == pytest.approx(2.0)
