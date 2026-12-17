"""Verify pose geometry, joint uncertainty, causal derivatives, and readiness semantics."""

import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.biomechanics import PlayerNormalization, PoseObservation, posture, posture_series  # noqa: E402
from app.readiness import readiness, readiness_timeline  # noqa: E402
from fixtures.skillcorner_like import body  # noqa: E402


def _shift(joints, name, dx=0, dy=0, dz=0):
    """Translate a named joint in a synthetic body."""
    xyz = joints[name]["xyz"]
    joints[name]["xyz"] = [xyz[0] + dx, xyz[1] + dy, xyz[2] + dz]


def _foot(joints, foot_side, heading_deg):
    """Add independent heel and toe observations from a foot's direction."""
    ankle_x, ankle_y, ankle_z = joints[f"{foot_side}Ankle"]["xyz"]
    heading = math.radians(heading_deg)
    joints[f"{foot_side}Heel"] = {"xyz": [ankle_x, ankle_y, ankle_z], "p90_mae_cm": 2}
    for role, lateral_offset in (("BigToe", -0.02), ("SmallToe", 0.02)):
        x = ankle_x + 0.19 * math.cos(heading) - lateral_offset * math.sin(heading)
        y = ankle_y + 0.19 * math.sin(heading) + lateral_offset * math.cos(heading)
        joints[f"{foot_side}{role}"] = {"xyz": [x, y, ankle_z], "p90_mae_cm": 2}


def test_relative_geometry_is_invariant_to_global_position_and_pitch_rotation():
    initial = posture(body(0, 0, 0, err=1), target_bearing_deg=10)
    rotated_joints = body(5, -12, 90, err=1)
    for name in rotated_joints:
        _shift(rotated_joints, name, dz=-1.85)
    rotated = posture(rotated_joints, target_bearing_deg=100)
    invariant = (
        "pelvis_height_m",
        "pelvis_height_leg_norm",
        "mean_knee_flexion_deg",
        "left_hip_flexion_proxy_deg",
        "stance_width_m",
        "stance_width_norm",
        "stance_depth_m",
        "trunk_lean_deg",
        "target_facing_delta_deg",
    )
    for feature in invariant:
        assert rotated["features"][feature] == pytest.approx(initial["features"][feature], abs=1e-8), feature
    assert rotated["features"]["pelvis_height_m"] == pytest.approx(0.87)
    assert rotated["features"]["shoulder_axis_deg"] == pytest.approx(0)
    assert rotated["features"]["torso_facing_deg"] == pytest.approx(90)


def test_signed_trunk_stance_and_foot_alignment_are_body_relative():
    joints = body(0, 0, 0, err=1)
    _shift(joints, "neck", dx=0.16, dy=0.06)
    _shift(joints, "lAnkle", dx=0.10)
    _foot(joints, "l", 25)
    _foot(joints, "r", 345)
    profile = posture(joints, target_bearing_deg=90)
    values = profile["features"]
    assert values["trunk_forward_lean_deg"] > values["trunk_lateral_lean_deg"] > 0
    assert values["stance_depth_m"] == pytest.approx(0.1)
    assert values["left_ankle_forward_of_right_m"] == pytest.approx(0.1)
    assert values["left_ankle_left_of_right_m"] == pytest.approx(0.3)
    assert values["left_foot_heading_deg"] == pytest.approx(25)
    assert values["right_foot_heading_deg"] == pytest.approx(345)
    assert values["left_foot_target_delta_deg"] == pytest.approx(65)
    assert values["right_foot_target_delta_deg"] == pytest.approx(105)
    assert values["foot_alignment_asymmetry_deg"] == pytest.approx(40)
    assert profile["quality"]["left_foot_heading_deg"]["sensitivity"] > 0


def test_uncertain_joint_invalidates_only_dependent_features():
    joints = body(0, 0, 0)
    joints["lKnee"]["p90_mae_cm"] = 30
    profiles = posture(joints)
    values = profiles["features"]
    assert values["left_knee_flexion_deg"] is None
    assert values["right_knee_flexion_deg"] is not None
    assert values["mean_knee_flexion_deg"] is None
    assert values["torso_facing_deg"] == 0
    assert values["stance_width_m"] == pytest.approx(0.30)
    assert values["stance_width_norm"] is None
    assert profiles["joint_quality"]["lKnee"]["status"] == "high_uncertainty"
    assert "lKnee:high_uncertainty" in profiles["quality"]["left_knee_flexion_deg"]["reasons"]


def test_ambiguous_facing_preserves_non_directional_measurements():
    joints = body(0, 0, 0)
    for name in ("lHip", "rHip", "nose"):
        del joints[name]
    profile = posture(joints, target_bearing_deg=42)
    assert profile["facing"]["status"] == "ambiguous"
    assert profile["features"]["torso_facing_deg"] is None
    assert profile["features"]["trunk_forward_lean_deg"] is None
    assert profile["features"]["trunk_lean_deg"] == 0.0
    assert profile["features"]["shoulder_axis_deg"] == pytest.approx(90)


def test_normalization_uses_prior_player_frames():
    pre = body(0, 0, 0, err=1)
    lower = body(0, 0, 0, err=1)
    _shift(lower, "midHip", dz=-0.1)
    observations = [PoseObservation(1, t, pre, player_id=15) for t in range(0, 200, 40)]
    observations.append(PoseObservation(1, 200, lower, player_id=15))
    values = posture_series(observations)
    assert values[-2]["features"]["pelvis_lowering_norm"] is None
    assert values[-1]["normalization"] == "player_reference"
    assert values[-1]["features"]["pelvis_lowering_norm"] == pytest.approx(0.1 / 0.87)
    alone = posture(lower, normalization=PlayerNormalization(leg_length_m=0.90))
    assert alone["features"]["stance_width_norm"] == pytest.approx(0.30 / 0.90)


def test_temporal_features_break_at_gaps_and_periods_and_unwrap_turns():
    observations = [
        PoseObservation(1, 120, body(0, 0, 358, err=1), 15, (2.0, 0.0)),
        PoseObservation(1, 160, body(0, 0, 2, err=1), 15, (1.7, 0.0)),
        PoseObservation(1, 200, body(0, 0, 8, err=1), 15, (1.9, 0.0)),
        PoseObservation(1, 280, body(0, 0, 15, err=1), 15, (1.9, 0.0)),
        PoseObservation(2, 120, body(0, 0, 19, err=1), 15),
        PoseObservation(2, 160, None, 15),
        PoseObservation(2, 200, body(0, 0, 25, err=1), 15),
    ]
    profile = posture_series(observations)
    assert profile[0]["features"]["turn_rate_deg_s"] is None
    assert profile[1]["features"]["turn_rate_deg_s"] == pytest.approx(100, abs=1.0)
    assert profile[1]["features"]["head_turn_rate_deg_s"] == pytest.approx(100, abs=2.0)
    assert profile[2]["features"]["turn_accel_deg_s2"] == pytest.approx(1250, abs=40)
    assert profile[1]["movement_phase"] == "decelerating"
    assert profile[2]["movement_phase"] == "reaccelerating"
    for row in profile[3:]:
        assert row["features"]["turn_rate_deg_s"] is None
        assert row["quality"]["turn_rate_deg_s"]["status"] == "unavailable"
    temporal_score = readiness_timeline(profile)
    assert temporal_score[1]["contextual_step_change"] is not None
    assert temporal_score[4]["contextual_step_change"] is None


def test_duplicate_pose_clock_raises():
    frame = PoseObservation(1, 120, body(0, 0, 0), player_id=15)
    with pytest.raises(ValueError, match="increase"):
        posture_series([frame, frame])


def test_directional_readiness_is_contextual_bounded_and_explainable():
    joints = body(0, 0, 0, err=1)
    _shift(joints, "neck", dx=0.11, dy=0.10)
    profile = posture(joints)
    forward = readiness(profile, target_bearing_deg=0, horizon_s=0.3, context="pressing")
    backward = readiness(profile, target_bearing_deg=180, horizon_s=0.3, context="pressing")
    later = readiness(profile, target_bearing_deg=0, horizon_s=2.0, context="pressing")
    contain = readiness(profile, target_bearing_deg=0, horizon_s=0.3, context="containment")
    assert forward["evidence_status"] == "hypothesis_driven"
    assert forward["descriptive_score"] == pytest.approx(
        sum(component["weighted_contribution"] for component in forward["components"].values())
    )
    assert forward["directional_score"] > backward["directional_score"]
    assert forward["directional_score"] != later["directional_score"]
    assert forward["contextual_score"] != contain["contextual_score"]
    assert forward["directional_scores"]["left"] > forward["directional_scores"]["right"]
    lo, hi = forward["quality"]["directional_sensitivity_band"]
    assert 0 <= lo <= forward["directional_score"] <= hi <= 100


def test_readiness_does_not_promote_partial_scores():
    joints = body(0, 0, 0)
    del joints["midHip"]
    scores = readiness(posture(joints), target_bearing_deg=0)
    assert scores["descriptive_score"] is None
    assert scores["partial_descriptive_score"] is not None
    assert scores["directional_score"] is None
    assert scores["quality"]["status"] == "partial"
    assert "pelvis_height_leg_norm" in scores["quality"]["missing_components"]
    missing = readiness(posture(None))
    assert missing["descriptive_score"] is None
    assert missing["quality"]["status"] == "unavailable"
