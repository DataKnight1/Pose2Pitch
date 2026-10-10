"""Orientation and posture features (pose_features_v1) and missing-pose propagation."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.pose_features import movement_mode, pose_features, signed_turn_deg  # noqa: E402
from fixtures.skillcorner_like import body  # noqa: E402


def test_missing_pose_propagates_to_every_feature():
    f = pose_features(None, velocity=(3.0, 0.0))
    assert f["pose_present"] is False and f["facing_status"] == "unavailable"
    assert f["movement_speed_mps"] == pytest.approx(3.0)
    for key in (
        "torso_facing_deg",
        "movement_facing_offset_deg",
        "movement_mode",
        "left_knee_flexion_deg",
        "stance_width_m",
        "trunk_lean_deg",
        "head_torso_delta_deg",
    ):
        assert f[key] is None, key


@pytest.mark.parametrize("velocity,mode", [((4, 0), "forward"), ((0, 4), "lateral"), ((-4, 0), "backward")])
def test_movement_relative_to_facing(velocity, mode):
    f = pose_features(body(0, 0, 0.0), velocity=velocity)
    assert f["facing_status"] == "resolved"
    assert f["movement_mode"] == mode


def test_slow_movement_has_no_direction():
    f = pose_features(body(0, 0, 0.0), velocity=(0.5, 0.2))
    assert f["movement_facing_offset_deg"] is None and f["movement_mode"] is None


def test_posture_geometry():
    f = pose_features(body(0, 0, 90.0), player_xy=(0, 0), leg_length_ref_m=0.9)
    assert f["stance_width_m"] == pytest.approx(0.30)
    assert f["stance_width_norm"] == pytest.approx(0.30 / 0.9)
    assert 0 <= f["left_knee_flexion_deg"] < 90
    assert f["trunk_lean_deg"] == pytest.approx(0.0, abs=1e-6)


def test_high_uncertainty_lower_body_blocks_knee_and_stance():
    joints = body(0, 0, 0.0)
    joints["lAnkle"] = {**joints["lAnkle"], "p90_mae_cm": 30.0}
    f = pose_features(joints)
    assert f["left_knee_flexion_deg"] is None and f["stance_width_m"] is None
    assert f["torso_facing_deg"] is not None


def test_mode_and_turn_helpers():
    assert movement_mode(None) is None and movement_mode(44.9) == "forward" and movement_mode(135.1) == "backward"
    assert signed_turn_deg(170, -170) == pytest.approx(20.0)
    assert signed_turn_deg(None, 10) is None
