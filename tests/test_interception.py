"""Arrival-time contests, interception and accessible space (interception_v1)."""

import math
import random

import numpy as np
import pytest

from pose2pitch.space.interception import (
    BallParams,
    PlayerState,
    accessible_space,
    arrival_time_xy_grid,
    ball_time,
    contest_point,
    pass_interception,
    territorial_value,
)
from pose2pitch.space.reachability import MotionParams, arrival_time_xy

P = MotionParams(reaction_s=0.2, max_accel_mps2=7.0, max_speed_mps=8.0)
B = BallParams(speed_mps=15.0, contest_margin_s=0.25)


def still(pid, x, y, facing=None):
    """A stationary player state."""
    return PlayerState(pid, (x, y), (0.0, 0.0), facing)


def test_vectorized_arrival_matches_scalar():
    rng = random.Random(11)
    targets = np.array([[rng.uniform(-30, 30), rng.uniform(-20, 20)] for _ in range(200)])
    for v0 in ((0, 0), (4, -2), (-6, 1)):
        grid = arrival_time_xy_grid((1.0, -2.0), v0, targets, P)
        scalar = [arrival_time_xy((1.0, -2.0), v0, t, P) for t in targets]
        assert np.allclose(grid, scalar, atol=1e-6)


def test_clear_attacking_advantage():
    r = contest_point((10, 0), (0, 0), [still(1, 9, 0)], [still(2, 30, 10)], P, B)
    assert r["status"] == "attack_advantage" and r["advantage_s"] > 0 and r["p_attack"] > 0.9


def test_clear_defensive_advantage():
    r = contest_point((10, 0), (0, 0), [still(1, 30, 10)], [still(2, 10.5, 0)], P, B)
    assert r["status"] == "defense_advantage" and r["advantage_s"] < 0 and r["p_attack"] < 0.1


def test_tie_is_contested():
    r = contest_point((10, 0), (0, 0), [still(1, 10, 5)], [still(2, 10, -5)], P, B)
    assert r["status"] == "contested" and abs(r["advantage_s"]) <= B.contest_margin_s
    assert r["p_attack"] == pytest.approx(0.5, abs=0.25)


def test_receiver_must_wait_for_the_ball():
    # attacker already on the spot, but a slow ball lets a near defender get there first
    slow = BallParams(speed_mps=3.0, contest_margin_s=0.25)
    r = contest_point((12, 0), (0, 0), [still(1, 12, 0)], [still(2, 12, 6)], P, slow)
    assert r["t_attack_s"] < r["t_ball_s"] and r["status"] == "defense_advantage"


def test_unavailable_evidence():
    r = contest_point((10, 0), (0, 0), [PlayerState(1, None, None)], [still(2, 10, 0)], P, B)
    assert r["status"] == "unavailable" and r["unavailable_players"] == [1]
    # pose-conditioned evaluation with unresolved facing never falls back to XY
    r = contest_point(
        (10, 0), (0, 0), [still(1, 9, 0, None)], [still(2, 30, 0, 0.0)], P, B, pose_variant="additive_turn"
    )
    assert r["status"] == "unavailable" and r["reason"] == "incomplete_player_states"


def test_pose_facing_changes_the_contest():
    attackers = [still(1, 10, 3, facing=-90.0)]  # facing the target point
    toward = contest_point(
        (10, 0), (0, 0), attackers, [still(2, 10, -3, facing=90.0)], P, B, pose_variant="additive_turn"
    )
    away = contest_point(
        (10, 0), (0, 0), attackers, [still(2, 10, -3, facing=-90.0)], P, B, pose_variant="additive_turn"
    )
    assert away["advantage_s"] > toward["advantage_s"]


def test_pass_interception_line():
    blocked = pass_interception((0, 0), (20, 0), [still(9, 10, 0.5)], P, B)
    assert blocked["interceptable"] and blocked["interceptor_id"] == 9 and blocked["min_margin_s"] < 0
    clear = pass_interception((0, 0), (20, 0), [still(9, 10, 15)], P, B)
    assert not clear["interceptable"] and clear["status"] == "clear" and clear["min_margin_s"] > 0
    assert pass_interception((0, 0), (20, 0), [], P, B)["status"] == "unavailable"


def test_accessible_space_areas_and_value():
    attackers = [still(1, -10, 0), still(3, 20, 10)]
    defenders = [still(2, 10, 0)]
    r = accessible_space(
        (0, 0), attackers, defenders, 105, 68, P, B, cell_m=5.0, value=lambda g: territorial_value(g, 1, 105)
    )
    total = r["attack_area_m2"] + r["defense_area_m2"] + r["contested_area_m2"]
    assert total == pytest.approx(105 // 5 * (68 // 5 + 1) * 25, rel=0.1)
    assert r["attack_area_m2"] > r["defense_area_m2"]
    assert 0 <= r["attack_value"] <= r["attack_area_m2"]
    assert accessible_space((0, 0), attackers, [], 105, 68)["status"] == "unavailable"


def test_ball_time_and_value_proxy_bounds():
    assert ball_time((0, 0), (15, 0), B) == pytest.approx(1.0)
    v = territorial_value(np.array([[-52.5, 0], [0, 0], [52.5, 0]]), 1, 105)
    assert list(v) == pytest.approx([0.0, 0.25, 1.0])
    assert list(territorial_value(np.array([[52.5, 0]]), -1, 105)) == pytest.approx([0.0])
    assert math.isfinite(contest_point((0, 0), (0, 0), [still(1, 0, 0)], [still(2, 1, 0)], P, B)["advantage_s"])
