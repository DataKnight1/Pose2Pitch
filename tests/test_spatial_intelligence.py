"""Numerical and missing-data checks for pose-augmented spatial intelligence."""

import json
from dataclasses import replace

import numpy as np
import pytest

from pose2pitch.space.spatial_intelligence import (
    HORIZONS_S,
    SpatialParams,
    SpatialPlayer,
    compare_targets,
    directional_reachability,
    lane_comparison,
    pitch_surfaces,
    region_summary,
)


def test_pose_distinguishes_forward_and_backward_while_xy_is_symmetric():
    player = SpatialPlayer(17, 7, (0.0, 0.0), (0.0, 0.0), facing_deg=0.0, facing_confidence=95.0)
    targets = [(1.0, 0.0), (-1.0, 0.0), (0.0, 0.0)]
    surface = compare_targets([player], targets, selected_player_id=17)
    result = surface["individual"]
    assert result["tracking_arrival_s"][0] == pytest.approx(result["tracking_arrival_s"][1])
    assert result["pose_arrival_s"][0] < result["pose_arrival_s"][1]
    assert result["arrival_difference_s"][2] == 0.0
    assert result["heading_sensitivity_min_s"][1] <= result["pose_arrival_s"][1]
    assert result["heading_sensitivity_max_s"][1] >= result["pose_arrival_s"][1]
    rotated = compare_targets([replace(player, facing_deg=180.0)], targets)["players"][17]
    assert rotated["pose_arrival_s"][:2] == pytest.approx(result["pose_arrival_s"][:2][::-1])


def test_missing_pose_uses_auditable_team_fallback_but_individual_comparison_is_null():
    observed = SpatialPlayer(17, 7, (0.0, 0.0), (0.0, 0.0), facing_deg=0.0, facing_confidence=95.0)
    unresolved = SpatialPlayer(23, 8, (1.0, 0.0), (0.0, 0.0), facing_deg=180.0, facing_confidence=60.0)
    missing_tracking = SpatialPlayer(24, 8, (2.0, 0.0))
    targets = [(0.4, 0.0), (1.4, 0.0), (100.0, 100.0)]
    result = compare_targets([observed, unresolved, missing_tracking], targets, selected_player_id=23)
    assert result["status"] == "partial"
    assert result["quality"]["xy_fallback_player_ids"] == [23]
    assert result["quality"]["tracking_unavailable_player_ids"] == [24]
    assert result["individual"]["pose_arrival_s"] == [None] * 3
    assert result["teams"][8]["pose_arrival_s"] == result["teams"][8]["tracking_arrival_s"]
    assert result["teams"][8]["pose_control_score"][2] is None
    assert result["teams"][7]["tracking_control_score"][0] + result["teams"][8]["tracking_control_score"][0] == 1.0
    all_unresolved = compare_targets([unresolved], targets)
    assert all_unresolved["teams"][8]["pose_arrival_s"] == [None] * 3
    assert all_unresolved["teams"][8]["tracking_control_score"] == [None] * 3
    json.dumps(result, allow_nan=False)


def test_causal_acceleration_and_readiness_affect_distinct_models():
    player = SpatialPlayer(
        19,
        7,
        (0.0, 0.0),
        (1.0, 0.0),
        (3.0, 0.0),
        facing_deg=0.0,
        facing_confidence=95.0,
        readiness={"forward": 100.0, "backward": 20.0, "lateral": 50.0},
    )
    target = [(1.5, 0.0)]
    sequence = compare_targets([player], target)
    result = sequence["players"][19]
    assert result["tracking_arrival_s"][0] < result["velocity_arrival_s"][0] < result["position_arrival_s"][0]
    assert result["pose_arrival_s"][0] < result["tracking_arrival_s"][0]
    assert sequence["quality"]["posture_conditioned_player_ids"] == [19]
    neutral = compare_targets([replace(player, readiness=None)], target)["players"][19]
    assert neutral["pose_arrival_s"][0] == pytest.approx(result["tracking_arrival_s"][0])


def test_pitch_region_and_horizons_expose_comparable_estimates():
    tracking = SpatialPlayer(19, 7, (0.0, 0.0), (0.0, 0.0), facing_deg=0.0, facing_confidence=95.0)
    opponent = SpatialPlayer(20, 8, (2.0, 0.0), (0.0, 0.0), facing_deg=180.0, facing_confidence=95.0)
    surface = pitch_surfaces([tracking, opponent], 8.0, 6.0, 1.0, 1.0)
    region = region_summary(surface, (-4.0, -3.0, 4.0, 3.0), 7)
    assert region["n_cells"] == len(surface["grid_xy"]) == 48
    assert region["tracking_supported_cells"] > 0
    assert region["tracking_dominant_area_m2"] > 0.0
    assert region["mean_picd_score"] is not None
    boundaries = [directional_reachability(tracking, h, directions=4) for h in HORIZONS_S]
    forward = [b["pose_boundary_xy"][0][0] for b in boundaries]
    backward = [-b["pose_boundary_xy"][2][0] for b in boundaries]
    assert np.all(np.diff(forward) >= 0.0)
    assert forward[-1] > backward[-1]


def test_lane_reports_positive_defender_margin_and_does_not_extrapolate_horizon():
    defender = SpatialPlayer(4, 7, (1.0, 0.0), (0.0, 0.0), facing_deg=0.0, facing_confidence=95.0)
    result = lane_comparison([defender], (0.0, 0.0), (30.0, 0.0), 7, horizon_s=0.5)
    assert result["tracking_first_intercept_xy"] == pytest.approx([1.0, 0.0])
    assert result["tracking_defender_margin_s"][0] > 0.0
    assert result["tracking_defender_margin_s"][-1] is None
    assert result["pose_defender_margin_s"][-1] is None


def test_invalid_spatial_inputs_fail_with_explicit_values():
    with pytest.raises(ValueError, match="horizon"):
        compare_targets([], [(1.0, 2.0)], 2.5)
    with pytest.raises(ValueError, match="coordinate"):
        compare_targets([], [(1.0, np.nan)])
    with pytest.raises(ValueError, match="model parameters"):
        compare_targets([], [], params=replace(SpatialParams(), max_time_s=0.2))
