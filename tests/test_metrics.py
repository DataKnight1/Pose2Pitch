"""Pose geometry helpers and DRS v0.3 (pose2pitch/body/metrics.py)."""

import math

from pose2pitch.body.metrics import (
    angle_at_joint,
    defensive_readiness_score,
    facing_axis_deg,
    orientation_to_target_deg,
    pose_features,
    stance_score,
)
from pose2pitch.body.performance import (
    demo_alert_flags,
    percentile_rank,
    summarize_tracking_samples,
    weighted_percentile_score,
)


def p(x, y, z, err=10):
    """One joint in SkillCorner's format."""
    return {"xyz": [x, y, z], "p90_mae_cm": err}


def test_right_angle():
    assert math.isclose(angle_at_joint(p(1, 0, 0), p(0, 0, 0), p(0, 1, 0)), 90.0, abs_tol=1e-6)


def test_facing_axis_preserves_180_ambiguity():
    joints = {
        "lHip": p(-0.2, 0, 1),
        "rHip": p(0.2, 0, 1),
        "lShoulder": p(-0.25, 0, 1.5),
        "rShoulder": p(0.25, 0, 1.5),
    }
    axis = facing_axis_deg(joints)
    assert axis is not None
    assert 0 <= axis < 180
    # Lateral body line on x means the forward axis is y (90° modulo 180).
    assert math.isclose(axis, 90.0, abs_tol=1e-6)


def test_orientation_target_is_0_to_90():
    assert orientation_to_target_deg(0, (0, 0), (10, 0)) == 0
    assert orientation_to_target_deg(0, (0, 0), (0, 10)) == 90
    assert orientation_to_target_deg(0, (0, 0), (-10, 0)) == 0


def test_pose_features_and_confidence():
    joints = {
        "neck": p(0, 0, 1.5),
        "midHip": p(0, 0, 1.0),
        "lShoulder": p(-0.2, 0, 1.45),
        "rShoulder": p(0.2, 0, 1.45),
        "lHip": p(-0.1, 0, 1),
        "rHip": p(0.1, 0, 1),
        "lKnee": p(-0.1, 0.1, 0.55),
        "rKnee": p(0.1, -0.1, 0.55),
        "lAnkle": p(-0.25, 0.1, 0.05),
        "rAnkle": p(0.25, -0.1, 0.05),
    }
    f = pose_features(joints)
    assert f["left_knee_deg"] is not None
    assert f["right_knee_deg"] is not None
    assert 0 < f["pose_confidence"] < 100
    assert f["stance_width_m"] > 0


def test_drs_exposes_components_and_keeps_confidence_separate():
    result = defensive_readiness_score(spatial=80, orientation=90, stance=70, movement=60, confidence=75)
    assert result["version"] == "drs_v0_3"
    assert result["label"] == "EXPERIMENTAL"
    assert set(result["components"]) == {"positioning", "body_orientation", "stance", "movement_readiness"}
    expected = (80 * 0.30 + 90 * 0.35 + 70 * 0.15 + 60 * 0.20) / 1.0
    assert result["score"] == round(expected, 1)
    assert result["quality"]["orientation_confidence"] == 75
    # Confidence must not change the score (docs/methods-and-metrics.md).
    assert (
        defensive_readiness_score(spatial=80, orientation=90, stance=70, movement=60, confidence=5)["score"]
        == result["score"]
    )


def test_drs_never_silently_reweights_missing_components():
    result = defensive_readiness_score(spatial=80, orientation=None, stance=70, movement=60)
    assert result["score"] is None
    assert result["missing_components"] == ["body_orientation"]
    assert result["partial_score"] == round((80 * 0.30 + 70 * 0.15 + 60 * 0.20) / 0.65, 1)
    assert defensive_readiness_score()["partial_score"] is None


def test_stance_score_handles_missing_values():
    assert stance_score(None, None, None) is None
    assert 0 <= stance_score(130, 130, 0.65) <= 100


def test_resolve_body_facing_with_head_geometry_uses_facing_v2():
    from pose2pitch.body.metrics import resolve_body_facing

    # Shoulders along X (left at -x), nose forward in +Y: chirality and head agree on +Y.
    joints = {
        "neck": p(0, 0, 1.5),
        "lShoulder": p(-0.2, 0, 1.45),
        "rShoulder": p(0.2, 0, 1.45),
        "nose": p(0, 0.15, 1.6),
    }
    res = resolve_body_facing(joints)
    assert math.isclose(res["facing_deg"], 90.0, abs_tol=1.0)
    assert res["resolution_method"] == "chirality_head"
    assert res["is_ambiguous"] is False
    assert res["orientation_confidence"] >= 80.0


def test_resolve_body_facing_does_not_use_velocity():
    from pose2pitch.body.metrics import resolve_body_facing

    # One chirality signal and no head: velocity must not be used to choose a sign.
    joints = {"lShoulder": p(-0.2, 0, 1.45), "rShoulder": p(0.2, 0, 1.45)}
    res = resolve_body_facing(joints, velocity_xy=(0.0, -3.0))
    assert res["facing_deg"] is None
    assert res["is_ambiguous"] is True
    assert res["status"] == "ambiguous"


def test_goal_side_indicator():
    from pose2pitch.body.metrics import goal_side_indicator

    # Own goal at (-52.5, 0). Attacker at (10, 0). Defender at (0, 0) (in between, so goal-side)
    res = goal_side_indicator(defender_xy=(0, 0), attacker_xy=(10, 0), own_goal_xy=(-52.5, 0))
    assert res["is_goal_side"] is True
    assert res["projection_distance_m"] > 0
    assert res["lateral_deviation_m"] == 0.0

    # Defender behind attacker at (20, 0) is not goal-side
    res_not = goal_side_indicator(defender_xy=(20, 0), attacker_xy=(10, 0), own_goal_xy=(-52.5, 0))
    assert res_not["is_goal_side"] is False


def test_drs_core_and_context_separation():
    res = defensive_readiness_score(
        spatial=80, orientation=85, stance=75, movement=70, confidence=90, context_pressure=80
    )
    assert res["drs_core"]["version"] == "drs_v0_3-core"
    assert res["drs_context"]["version"] == "drs_v0_3-context"
    assert "event_pressure" not in res["drs_core"]["components"]
    assert 0 <= res["drs_core"]["score"] <= 100
    assert 0 <= res["drs_context"]["score"] <= 100
    assert defensive_readiness_score(spatial=80, orientation=85, stance=75, movement=70)["drs_context"] is None


def test_tracking_physical_summary_speed_zones():
    rows = [
        {"period": 1, "timestamp_ms": 0, "x": 0.0, "y": 0.0, "is_detected": True},
        {"period": 1, "timestamp_ms": 100, "x": 0.4, "y": 0.0, "is_detected": True},
        {"period": 1, "timestamp_ms": 200, "x": 1.0, "y": 0.0, "is_detected": False},
        {"period": 1, "timestamp_ms": 300, "x": 1.8, "y": 0.0, "is_detected": True},
    ]
    summary = summarize_tracking_samples(rows)
    assert math.isclose(summary["distance_m"], 1.8, abs_tol=1e-6)
    assert summary["high_intensity_distance_m"] == 1.4
    assert summary["sprint_distance_m"] == 0.8
    assert summary["high_intensity_count"] == 1
    assert summary["sprint_count"] == 1
    assert summary["tracking_detection_rate"] == 0.75


def test_demo_percentile_score_renormalizes_missing_components():
    assert percentile_rank(3, [1, 2, 3, 4]) == 62.5
    score, components = weighted_percentile_score(
        {"distance": 90, "sprints": None},
        {"distance": 0.5, "sprints": 0.5},
    )
    assert score == 90
    assert components["sprints"] is None


def test_demo_alert_flags_are_non_medical_review_prompts():
    flags = demo_alert_flags(
        {
            "minutes_played": 10,
            "distance_p90_percentile": 90,
            "high_intensity_distance_p90_percentile": 80,
            "sprint_count_p90_percentile": 90,
            "accel_decel_count_p90_percentile": 90,
            "pose_coverage_pct": 10,
            "avg_pose_confidence": 40,
            "posture_proxy_percentile": 90,
        }
    )
    codes = {flag["code"] for flag in flags}
    assert "SMALL_SAMPLE" in codes
    assert "HIGH_LOAD_OUTLIER" in codes
    assert "LOW_POSE_COVERAGE" in codes
    assert all("injury" not in flag["message"].lower() for flag in flags)


def test_strict_demand_thresholds_leave_review_counts_alone():
    samples = [
        {"period": 1, "timestamp_ms": i * 100, "x": x, "y": 0.0}
        for i, x in enumerate([0, 0, 0.035, 0.035, 0.071, 0.071])
    ]
    summary = summarize_tracking_samples(samples)
    assert summary["demand_accel_count"] == summary["demand_decel_count"] == 1
    assert summary["high_accel_count"] == summary["high_decel_count"] == 2
    assert summarize_tracking_samples([])["demand_accel_count"] is None
