"""Geometric visual access (visual_access_v1): field of view, uncertainty and head estimate."""

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.visual_access import (  # noqa: E402
    VisionParams,
    central_half_angle,
    fov_weight,
    head_estimate,
    occlusion_fraction,
    p_fov,
    target_access,
    vision_map,
)
from fixtures.skillcorner_like import body  # noqa: E402

V = VisionParams()


def test_fov_weight_shape_and_wrap():
    w = fov_weight(np.array([0, 45, 72.5, 100, 180, -45, 359]), 45.0, V)
    assert w.tolist() == pytest.approx([1, 1, 0.5, 0, 0, 1, 1])


def test_speed_narrows_the_central_field_with_a_floor():
    assert central_half_angle(0) == 45 and central_half_angle(5) == 30
    assert central_half_angle(20) == V.min_central_half_angle_deg
    assert central_half_angle(None) == 45


def test_uncertainty_spread_smooths_the_boundary():
    sharp = p_fov(np.array([100.0]), 0.0, 0.0)[0]
    soft = p_fov(np.array([100.0]), 0.0, 30.0)[0]
    assert sharp == 0.0 and 0.0 < soft < 0.5
    assert p_fov(np.array([0.0]), 0.0, 30.0)[0] == pytest.approx(1.0)


def test_head_estimate_from_joints_and_missing_head():
    joints = body(0.0, 0.0, 90.0, err=6.0)
    head = head_estimate(joints)
    assert head["head_deg"] == pytest.approx(90.0, abs=1e-6) and head["method"] == "nose_ear_midpoint"
    assert 0 < head["spread_deg"] < 45  # 6 cm error over a 13 cm head vector
    joints["nose"] = None
    assert head_estimate(joints) is None


def test_occlusion_fraction_cases():
    assert occlusion_fraction((0, 0), (10, 0), []) == 0.0
    assert occlusion_fraction((0, 0), (10, 0), [(5, 0)]) == pytest.approx(1.0)
    assert occlusion_fraction((0, 0), (10, 0), [(15, 0)]) == 0.0  # behind the target does not occlude
    partial = occlusion_fraction((0, 0), (10, 0), [(5, 0.15)])  # covers part of the ±1.4 deg target extent
    assert occlusion_fraction((0, 0), (10, 0), [(5, 0.4)]) == 0.0  # subtends 1.7-7.4 deg: misses the target
    assert 0 < partial < 1


def test_target_access_and_unavailable_head():
    head = {"head_deg": 0.0, "spread_deg": 0.0}
    ahead, behind = target_access((0, 0), head, [(10, 0), (-10, 0)])
    assert ahead["p_visible"] == pytest.approx(1.0) and behind["p_visible"] == 0.0
    blocked = target_access((0, 0), head, [(10, 0)], others=[(5, 0), (10, 0)])[0]
    assert blocked["occlusion_fraction"] == pytest.approx(1.0) and blocked["p_visible"] == 0.0
    missing = target_access((0, 0), None, [(10, 0)])[0]
    assert missing["status"] == "unavailable" and missing["p_visible"] is None


def test_vision_map_is_bounded_and_shadowed():
    grid = np.array([[10.0, 0.0], [3.0, 0.0], [-10.0, 0.0], [0.0, 10.0]])
    m = vision_map((0, 0), {"head_deg": 0.0, "spread_deg": 0.0}, grid, others=[(5.0, 0.0)])
    assert m.tolist() == pytest.approx(
        [0.0, 1.0, 0.0, 10 / 55]
    )  # shadowed, visible, behind the head, peripheral 90 deg
    assert ((m >= 0) & (m <= 1)).all()
