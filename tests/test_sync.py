"""Period-aware clocks and the playback clock (docs/architecture.md)."""

import pytest

from pose2pitch.data.sync import (
    CLOCK_GRID_MS,
    build_period_clocks,
    clock_windows,
    from_clock,
    interpolate_xy,
    periods_containing,
    pose_to_tracking_frame,
    snap_clock,
    to_clock,
    tracking_to_pose_frame,
)

# Real bounds measured from 1925299 tracking (docs/data/SKILLCORNER_DATA_AUDIT.md §2).
MATCH_1925299 = [(1, 0, 3_023_000, 10, 30240), (2, 2_700_000, 5_805_000, 30250, 61300)]


def test_overlapping_match_clock_gets_disjoint_monotonic_playback_clock():
    clocks = build_period_clocks(MATCH_1925299)
    p1, p2 = clocks
    assert p1.offset_ms == 0
    assert p2.offset_ms % CLOCK_GRID_MS == 0
    assert p2.clock_start_ms > p1.clock_end_ms
    # The same match-clock instant in both periods maps to two distinct clock values.
    assert periods_containing(2_800_000, clocks) == [1, 2]
    a, b = to_clock(1, 2_800_000, clocks), to_clock(2, 2_800_000, clocks)
    assert a != b and from_clock(a, clocks) == (1, 2_800_000) and from_clock(b, clocks) == (2, 2_800_000)


def test_offsets_preserve_both_sampling_grids():
    clocks = build_period_clocks(MATCH_1925299)
    for clock in clocks:
        assert clock.offset_ms % 100 == 0 and clock.offset_ms % 40 == 0


def test_round_trip_for_every_tracking_sample_boundary():
    clocks = build_period_clocks(MATCH_1925299)
    for period, start, end, *_ in MATCH_1925299:
        for ts in (start, start + 100, end - 100, end):
            assert from_clock(to_clock(period, ts, clocks), clocks) == (period, ts)


def test_half_time_gap_is_not_a_period_and_snaps_forward():
    clocks = build_period_clocks(MATCH_1925299)
    gap = clocks[0].clock_end_ms + 100
    assert from_clock(gap, clocks) is None
    assert snap_clock(gap, clocks) == clocks[1].clock_start_ms
    assert snap_clock(-50, clocks) == clocks[0].clock_start_ms
    assert snap_clock(10**12, clocks) == clocks[1].clock_end_ms


def test_null_rows_ignored_and_invalid_bounds_rejected():
    clocks = build_period_clocks([(None, None, None), (1, 0, 1000), (2, 500, 900)])
    assert [c.period for c in clocks] == [1, 2]
    with pytest.raises(ValueError):
        build_period_clocks([(1, 0, 10), (1, 20, 30)])
    with pytest.raises(ValueError):
        build_period_clocks([(1, 10, 0)])


def test_unknown_period_or_time_is_unavailable():
    clocks = build_period_clocks(MATCH_1925299)
    assert to_clock(3, 0, clocks) is None
    assert to_clock(None, 0, clocks) is None
    assert to_clock(1, None, clocks) is None
    assert from_clock(None, clocks) is None


def test_clock_window_spanning_half_time_splits_by_period():
    clocks = build_period_clocks(MATCH_1925299)
    start, end = clocks[0].clock_end_ms - 1000, clocks[1].clock_start_ms + 1000
    windows = clock_windows(start, end, clocks)
    assert [w[0] for w in windows] == [1, 2]
    assert windows[0][2] - windows[0][1] == end - start
    assert windows[1][1] == start - clocks[1].offset_ms
    assert clock_windows(10, 0, clocks) == []


def test_documented_frame_rate_relationship():
    # Sample: pose frame 124490 lands exactly on tracking frame 49796.
    assert tracking_to_pose_frame(49796) == 124490
    assert pose_to_tracking_frame(124490) == 49796
    assert pose_to_tracking_frame(124487) == pytest.approx(49794.8)


def test_interpolation_exact_bracketing_gap_and_bounds():
    samples = [(0, 0.0, 0.0), (100, 1.0, 2.0), (400, 4.0, 8.0)]
    exact = interpolate_xy(samples, 100)
    assert exact == {"x": 1.0, "y": 2.0, "left_timestamp_ms": 100, "right_timestamp_ms": 100, "interpolated": False}
    mid = interpolate_xy(samples, 40)
    assert mid["interpolated"] is True and mid["x"] == pytest.approx(0.4) and mid["y"] == pytest.approx(0.8)
    assert (mid["left_timestamp_ms"], mid["right_timestamp_ms"]) == (0, 100)
    assert interpolate_xy(samples, 250) is None  # 300 ms gap > 200 ms policy
    assert interpolate_xy(samples, 250, max_gap_ms=300)["x"] == pytest.approx(2.5)
    assert interpolate_xy(samples, -1) is None and interpolate_xy(samples, 401) is None
    assert interpolate_xy([], 0) is None
    assert interpolate_xy([(0, None, 1.0), (100, 1.0, 1.0)], 50) is None
