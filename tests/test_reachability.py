"""Reachability models: XY arrival times, reachable disks, pose-conditioned variants."""

import math
import random

import pytest

from pose2pitch.space.kinematics import causal_velocity
from pose2pitch.space.reachability import (
    MotionParams,
    PoseParams,
    arrival_time_pose,
    arrival_time_xy,
    directional_factor,
    reachable_disk,
)

P = MotionParams(reaction_s=0.2, max_accel_mps2=7.0, max_speed_mps=8.0)


def test_stationary_arrival_matches_disk_radius():
    for d in (0.5, 2.0, 5.0, 15.0):
        t = arrival_time_xy((0, 0), (0, 0), (d, 0), P)
        _, radius = reachable_disk((0, 0), (0, 0), t, P)
        assert radius == pytest.approx(d, abs=1e-6)


def test_arrival_is_monotone_in_distance_and_approaches_max_speed():
    times = [arrival_time_xy((0, 0), (0, 0), (d, 0), P) for d in range(1, 60, 5)]
    assert all(b > a for a, b in zip(times, times[1:]))
    far = arrival_time_xy((0, 0), (0, 0), (60, 0), P) - arrival_time_xy((0, 0), (0, 0), (52, 0), P)
    assert far == pytest.approx(8.0 / 8.0, rel=0.01)  # 8 m at ~8 m/s


def test_current_velocity_helps_towards_and_hurts_away():
    toward = arrival_time_xy((0, 0), (5, 0), (10, 0), P)
    still = arrival_time_xy((0, 0), (0, 0), (10, 0), P)
    away = arrival_time_xy((0, 0), (-5, 0), (10, 0), P)
    assert toward < still < away


def test_arrival_and_disk_are_consistent_for_random_states():
    rng = random.Random(3)
    for _ in range(300):
        v0 = (rng.uniform(-7, 7), rng.uniform(-7, 7))
        target = (rng.uniform(-12, 12), rng.uniform(-12, 12))
        horizon = rng.choice([0.5, 1.0, 1.5, 2.0])
        (cx, cy), r = reachable_disk((0, 0), v0, horizon, P)
        inside = math.hypot(target[0] - cx, target[1] - cy) <= r
        t = arrival_time_xy((0, 0), v0, target, P)
        if abs(math.hypot(target[0] - cx, target[1] - cy) - r) > 0.05:  # skip numerically tangent cases
            assert (t <= horizon) == inside


def test_horizon_inside_reaction_delay_is_a_point():
    (cx, cy), r = reachable_disk((1, 1), (2, 0), 0.1, P)
    assert (cx, cy) == pytest.approx((1.2, 1.0)) and r == 0


def test_invalid_and_unreachable():
    assert arrival_time_xy((0, None), (0, 0), (1, 1), P) is None
    assert arrival_time_xy((0, 0), (0, 0), (float("nan"), 1), P) is None
    assert arrival_time_xy((0, 0), (0, 0), (500, 0), P) == math.inf
    assert arrival_time_xy((3, 4), (1, 1), (3, 4), P) == 0.0
    assert reachable_disk((0, 0), (0, 0), -1, P) is None


def test_additive_turn_penalty():
    target = (10.0, 0.0)
    toward = arrival_time_pose((0, 0), (0, 0), target, 0.0, params=P)
    assert toward["status"] == "available" and toward["recovery_debt_s"] == pytest.approx(0.0)
    away = arrival_time_pose((0, 0), (0, 0), target, 180.0, params=P)
    assert away["recovery_debt_s"] == pytest.approx((180 - 45) / 500)
    assert away["t_pose_s"] == pytest.approx(away["t_xy_s"] + away["t_turn_s"])
    within_free = arrival_time_pose((0, 0), (0, 0), target, 40.0, params=P)
    assert within_free["recovery_debt_s"] == 0.0


def test_directional_capacity_is_monotone_in_offset():
    debts = [
        arrival_time_pose((0, 0), (0, 0), (10, 0), facing, "directional_capacity", P)["recovery_debt_s"]
        for facing in (0, 45, 90, 135, 180)
    ]
    assert debts[0] == pytest.approx(0.0, abs=1e-9)
    assert all(b >= a for a, b in zip(debts, debts[1:]))
    assert directional_factor(180, PoseParams(backward_capacity=0.5)) == pytest.approx(0.5)


def test_unresolved_facing_is_unavailable_never_xy_fallback():
    result = arrival_time_pose((0, 0), (0, 0), (5, 0), None, params=P)
    assert result["status"] == "unavailable" and result["t_pose_s"] is None
    assert result["reason"] == "facing_unresolved" and result["t_xy_s"] is not None
    with pytest.raises(ValueError):
        arrival_time_pose((0, 0), (0, 0), (5, 0), 0.0, "teleport", P)


def test_causal_velocity_uses_only_past_complete_windows():
    samples = [(t, 0.002 * t, -0.001 * t) for t in range(0, 1001, 100)]  # 2 m/s, -1 m/s
    v = causal_velocity(samples, 800)
    assert (
        v["vx"] == pytest.approx(2.0)
        and v["vy"] == pytest.approx(-1.0)
        and v["fit_rms_m"] == pytest.approx(0.0, abs=1e-9)
    )
    assert causal_velocity(samples, 300) is None  # incomplete window at the start
    gappy = [s for s in samples if s[0] != 600]
    assert causal_velocity(gappy, 800) is None  # gap inside the window
    future_changed = samples[:9] + [(t, 99.0, 99.0) for t in range(900, 1001, 100)]
    assert causal_velocity(future_changed, 800) == v  # the future cannot leak in


def test_vectorized_disks_match_scalar():
    import numpy as np
    from pose2pitch.space.reachability import reachable_disks

    rng = random.Random(5)
    rows = [
        (
            rng.uniform(-50, 50),
            rng.uniform(-30, 30),
            rng.uniform(-8, 8),
            rng.uniform(-8, 8),
            rng.choice([0.1, 0.5, 1.0, 2.0]),
        )
        for _ in range(100)
    ]
    cx, cy, r = reachable_disks(*map(np.array, zip(*rows)), P)
    for i, (x, y, vx, vy, h) in enumerate(rows):
        (ex, ey), er = reachable_disk((x, y), (vx, vy), h, P)
        assert (cx[i], cy[i], r[i]) == pytest.approx((ex, ey, er))


def test_vectorized_pairs_and_turn_penalty_match_scalar():
    import numpy as np
    from pose2pitch.space.reachability import arrival_time_xy_pairs, turn_penalty_s

    rng = random.Random(9)
    rows = [
        (
            rng.uniform(-20, 20),
            rng.uniform(-20, 20),
            rng.uniform(-7, 7),
            rng.uniform(-7, 7),
            rng.uniform(-30, 30),
            rng.uniform(-30, 30),
            rng.uniform(-180, 180),
        )
        for _ in range(150)
    ]
    x, y, vx, vy, tx, ty, f = map(np.array, zip(*rows))
    t = arrival_time_xy_pairs(x, y, vx, vy, tx, ty, P)
    pen = turn_penalty_s(f, x + vx * P.reaction_s, y + vy * P.reaction_s, tx, ty)
    for i, row in enumerate(rows):
        assert t[i] == pytest.approx(arrival_time_xy(row[:2], row[2:4], row[4:6], P), abs=1e-6)
        pose = arrival_time_pose(row[:2], row[2:4], row[4:6], row[6], params=P)
        assert t[i] + pen[i] == pytest.approx(pose["t_pose_s"], abs=1e-6)
    assert np.isnan(turn_penalty_s(np.array([np.nan]), 0.0, 0.0, np.array([1.0]), np.array([0.0])))[0]
