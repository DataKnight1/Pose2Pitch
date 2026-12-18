"""Geometry, uncertainty and temporal checks for defensive visual accessibility."""

import json
from dataclasses import replace

import pytest

from pose2pitch.twin.defensive_vision import (
    VisualPlayer,
    VisualPolicy,
    VisualSample,
    awareness_adjusted_influence,
    collective_visual_access,
    visual_history,
    visual_intelligence,
)


def test_spatial_access_distinguishes_field_of_view_blockage_and_missing_bearings():
    observer = VisualPlayer(1, 7, (0.0, 0.0), {"head_deg": 0.0, "spread_deg": 0.0}, torso_deg=20.0)
    blocker = VisualPlayer(2, 8, (2.0, 0.0))
    teammate = VisualPlayer(3, 7, (5.0, 5.0))
    grid = [(8.0, 0.0), (-8.0, 0.0), (0.0, 0.0)]
    result = visual_intelligence(observer, [blocker, observer, teammate], grid, (10.0, 0.0), [3.0, 1.0, 2.0])
    assert result["head_torso_delta_deg"] == -20.0
    assert result["p_visible"] == [0.0, 0.0, None]
    assert result["p_fov"] == [1.0, 0.0, None]
    assert result["occlusion_fraction"] == [1.0, 0.0, None]
    assert result["ball"]["blocker_player_ids"] == [2]
    assert result["targets"][0]["target_kind"] == "opponent"
    assert result["targets"][0]["p_visible"] == 1.0
    assert result["targets"][1]["target_kind"] == "teammate"
    assert result["threat_weighted_blind_side_exposure"] == 0.25
    assert result["threat_weighted_visual_gap"] == 1.0
    json.dumps(result, allow_nan=False)


def test_blocker_orientation_and_extrapolation_change_occlusion_explicitly():
    observer = VisualPlayer(1, 7, (0.0, 0.0), {"head_deg": 0.0, "spread_deg": 0.0})
    blocker = VisualPlayer(2, 8, (2.0, 0.0), torso_deg=0.0)
    grid = [(4.0, 0.42)]
    face_on = visual_intelligence(observer, [blocker], grid)
    side_on = visual_intelligence(observer, [replace(blocker, torso_deg=90.0)], grid)
    assert face_on["occlusion_fraction"] == [1.0]
    assert side_on["occlusion_fraction"] == [0.0]
    off_camera = replace(blocker, detected=False)
    excluded = visual_intelligence(observer, [off_camera], grid)
    included = visual_intelligence(
        observer, [off_camera], grid, params=VisualPolicy(include_extrapolated_blockers=True)
    )
    assert excluded["quality"]["excluded_extrapolated_player_ids"] == [2]
    assert excluded["p_visible"][0] > included["p_visible"][0]


def test_head_uncertainty_and_collective_access_keep_unobserved_views_explicit():
    eye = {"head_deg": 0.0, "spread_deg": 0.0}
    observer = VisualPlayer(1, 7, (0.0, 0.0), eye)
    missing = replace(observer, player_id=3, head=None)
    target = (10.0, 10.0)
    visible = visual_intelligence(observer, [], [target])
    uncertain = visual_intelligence(replace(observer, head={**eye, "spread_deg": 30.0}), [], [target])
    assert visible["p_visible"][0] > uncertain["p_visible"][0]
    assert visual_intelligence(missing, [], [target])["p_visible"] == [None]
    collective = collective_visual_access([observer, missing], [], [target], [1.0])
    assert collective["status"] == "partial"
    assert collective["unavailable_observer_ids"] == [3]
    assert collective["p_visible"] == visible["p_visible"]


def test_visual_duration_and_head_speed_stop_at_gaps_and_period_boundaries():
    samples = [
        VisualSample(1, 0, 170.0, 0.7),
        VisualSample(1, 100, -170.0, 0.8),
        VisualSample(1, 200, -165.0, 0.2),
        VisualSample(1, 400, -160.0, 0.8),
        VisualSample(2, 0, -180.0, 0.9),
        VisualSample(2, 100, None, None),
    ]
    result = visual_history(samples)
    assert result["total_supported_duration_s"] == pytest.approx(0.2)
    assert result["visible_supported_duration_s"] == pytest.approx(0.1)
    assert result["samples"][1]["head_rotation_deg_s"] == pytest.approx(200.0)
    assert [r["head_rotation_deg_s"] for r in result["samples"][3:]] == [None] * 3
    assert result["high_head_rotation_run_count"] == 1


def test_awareness_adjustment_propagates_missing_access():
    result = awareness_adjusted_influence([0.8, 0.8, 0.8], [1.0, 0.0, None], alpha=0.25)
    assert result[:2] == pytest.approx([0.8, 0.60])
    assert result[-1] is None
