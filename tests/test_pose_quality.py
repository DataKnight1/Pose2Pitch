"""Skeleton quality checks (pose_quality_v1): usability, uncertainty, asymmetry, segments."""

import copy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.pose_quality import (  # noqa: E402
    QualityPolicy,
    facing_discontinuities,
    filtered_joints,
    implausible_segments,
    observation_quality,
    player_segment_reference,
    segment_lengths,
)
from fixtures.skillcorner_like import body  # noqa: E402


def full_body(err=6.0):
    """A complete synthetic skeleton, arms included, with uncertainty `err`."""
    joints = body(0.0, 0.0, 90.0, err=err)
    # add arms so every segment is measurable
    joints["lElbow"] = {"xyz": [-0.22, 0.0, 1.15], "p90_mae_cm": err}
    joints["rElbow"] = {"xyz": [0.22, 0.0, 1.15], "p90_mae_cm": err}
    joints["lWrist"] = {"xyz": [-0.24, 0.05, 0.9], "p90_mae_cm": err}
    joints["rWrist"] = {"xyz": [0.24, 0.05, 0.9], "p90_mae_cm": err}
    return joints


def test_no_pose_is_not_usable_for_anything():
    q = observation_quality(None)
    assert q["pose_present"] is False and q["flags"] == ["no_pose"]
    assert not any(q["usable"].values())


def test_clean_body_is_usable_and_unflagged():
    q = observation_quality(full_body(), player_xy=(0.0, 0.0))
    assert q["flags"] == []
    assert q["usable"]["torso_orientation"] and q["usable"]["lower_body"]
    assert q["segment_lengths_m"]["shoulder_width"] == pytest.approx(0.38, abs=1e-6)
    assert q["hip_offset_m"] == pytest.approx(0.0)


def test_uncertainty_invalid_and_unknown_are_flagged_not_fixed():
    joints = full_body()
    joints["lKnee"] = {**joints["lKnee"], "p90_mae_cm": 40.0}
    joints["rKnee"] = {"xyz": [0.1, float("nan"), 0.5], "p90_mae_cm": 5.0}
    joints["lAnkle"] = joints["lAnkle"]["xyz"]  # bare list: uncertainty unknown
    original = copy.deepcopy(joints)
    q = observation_quality(joints)
    assert {"high_uncertainty", "invalid_coordinates", "unknown_uncertainty"} <= set(q["flags"])
    assert q["usable"]["lower_body"] is False and q["usable"]["torso_orientation"] is True
    assert joints == original  # never mutated
    view = filtered_joints(joints)
    assert {"lKnee", "rKnee", "lAnkle"}.isdisjoint(view) and "lHip" in view


def test_bilateral_asymmetry_detects_a_likely_swap_or_occlusion_error():
    joints = full_body()
    joints["lKnee"] = {**joints["lKnee"], "xyz": [-0.1, 0.0, 0.05]}  # thigh 0.9 m vs 0.45 m
    assert "bilateral_asymmetry" in observation_quality(joints)["flags"]


def test_hip_far_from_player_xy():
    assert "hip_far_from_player_xy" in observation_quality(full_body(), player_xy=(2.0, 0.0))["flags"]


def test_player_local_segment_reference_and_deviation():
    lengths = [segment_lengths(full_body()) for _ in range(6)]
    reference = player_segment_reference(lengths)
    assert reference["torso"] == pytest.approx(0.57)
    stretched = dict(lengths[0], torso=0.9)
    assert implausible_segments(stretched, reference) == ["torso"]
    assert player_segment_reference(lengths[:3])["torso"] is None  # too few observations


def test_facing_discontinuities_respect_gaps_and_unresolved_samples():
    series = [(0, 10.0), (40, 12.0), (80, 190.0), (120, None), (160, 10.0), (600, 200.0)]
    jumps = facing_discontinuities(series)
    assert [(j["from_ms"], j["to_ms"]) for j in jumps] == [(40, 80)]
    assert facing_discontinuities(series, QualityPolicy(max_facing_rate_deg_s=10_000)) == []
