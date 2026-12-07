"""Verify paired coverage calibration before evaluating the full match archives."""

import numpy as np

from scripts.experiments.run_pad_pc_reachability import ArrivalRow, arrival_threshold, compare_fold


def test_threshold_does_not_discard_censored_endpoints() -> None:
    """Unreachable observations count against training coverage."""
    assert arrival_threshold(np.array([*range(9), np.inf])) == 8
    assert arrival_threshold(np.array([*range(8), np.inf, np.nan])) is None


def test_matched_coverage_detects_smaller_pose_region() -> None:
    """The diagnostic separates a genuine area gain from a pure coverage loss."""
    endpoints = np.full(4, 0.75)
    grid = np.array([[0.5, 0.5], [0.5, 0.5], [0.5, 0.5], [0.5, 1.0]])
    train = [ArrivalRow(1, f"1:{index}", endpoints, grid) for index in range(10)]
    held_out = [ArrivalRow(2, f"1:{index}", endpoints, grid) for index in range(10)]
    gains = compare_fold(train, held_out, 1.0)
    assert gains["protocol_criterion_met"]
    assert gains["pose_minus_tracking_coverage"] == (0.0, 0.0, 0.0)
    assert gains["pose_minus_tracking_area_m2"] == (-4.0, -4.0, -4.0)
    lost = compare_fold(train, [ArrivalRow(2, "1:1", np.array([0.75, 0.75, 0.75, 1.0]), grid)], 1.0)
    assert not lost["protocol_criterion_met"]
