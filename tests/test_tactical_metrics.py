"""Post-match reachability metrics (tactical_metrics_v1)."""

import pytest

from pose2pitch.space.interception import BallParams, PlayerState, territorial_value
from pose2pitch.space.reachability import MotionParams
from pose2pitch.space.tactical_metrics import (
    awareness_to_action,
    defensive_recovery_debt,
    goal_side_cover_point,
    head_torso_decoupling,
    movement_preparation_lead_time,
    pose_adjusted_arrival_advantage,
    space_denial_contribution,
    valued_space_capture,
)

M = MotionParams(0.2, 7.0, 8.0)
B = BallParams(speed_mps=15.0)


def P(pid, x, y, facing=None, v=(0.0, 0.0)):
    """A player state with optional facing and velocity."""
    return PlayerState(pid, (x, y), v, facing)


def test_arrival_advantage_xy_and_pose():
    a, d = P(1, 0, 3, facing=-90), P(2, 0, -3, facing=-90)  # both face -y; target at origin
    r = pose_adjusted_arrival_advantage(a, d, (0, 0), M)
    assert r["status"] == "available" and r["advantage_xy_s"] == pytest.approx(0.0, abs=1e-9)
    assert r["advantage_pose_s"] > 0 and r["pose_minus_xy_s"] == pytest.approx(
        r["advantage_pose_s"]
    )  # defender faces away
    assert pose_adjusted_arrival_advantage(P(1, 0, 3), d, (0, 0), M)["status"] == "unavailable"


def test_recovery_debt_targets_the_goal_side_cover_point():
    assert goal_side_cover_point((10, 0), (-52.5, 0), 2.0) == pytest.approx((8.0, 0.0))
    facing_goal = defensive_recovery_debt(P(5, 12, 0, facing=180), (10, 0), (-52.5, 0), M)
    facing_away = defensive_recovery_debt(P(5, 12, 0, facing=0), (10, 0), (-52.5, 0), M)
    assert facing_goal["recovery_debt_s"] == pytest.approx(0.0)
    assert facing_away["recovery_debt_s"] > 0 and facing_away["t_pose_s"] > facing_away["t_xy_s"]
    unresolved = defensive_recovery_debt(P(5, 12, 0), (10, 0), (-52.5, 0), M)
    assert unresolved["status"] == "unavailable" and unresolved["t_xy_s"] is not None


def test_preparation_lead_time_detects_facing_before_turn():
    series = []
    for t in range(0, 2001, 40):
        heading = 0.0 if t < 1200 else 90.0
        facing = 0.0 if t < 800 else 90.0  # torso turns 400 ms before the movement
        series.append((t, heading, 4.0, facing))
    rows = movement_preparation_lead_time(series)
    assert len(rows) == 1 and rows[0]["change_ms"] == 1200
    assert rows[0]["lead_time_s"] == pytest.approx(0.4)
    late = [(t, h, s, (0.0 if t < 1300 else 90.0)) for t, h, s, _ in series]  # facing turns after
    assert movement_preparation_lead_time(late)[0]["status"] == "no_prior_alignment"
    gappy = [(t, h, s, (None if 900 <= t <= 1100 else f)) for t, h, s, f in series]
    assert movement_preparation_lead_time(gappy)[0]["lead_time_s"] == pytest.approx(
        0.08
    )  # run broken by missing facing
    slow = [(t, h, 1.0, f) for t, h, _, f in series]
    assert movement_preparation_lead_time(slow) == []


def test_valued_space_capture_and_denial():
    value = lambda g: territorial_value(g, 1, 105)  # noqa: E731
    attackers = [P(1, 0, 0), P(3, 30, 20)]
    defenders = [P(2, 15, 0), P(4, 40, -20)]
    vsc = valued_space_capture(3, (0, 0), attackers, defenders, 105, 68, value, M, B, cell_m=5.0)
    assert vsc["status"] == "available" and vsc["area_m2"] > 0 and vsc["value"] > 0
    assert valued_space_capture(99, (0, 0), attackers, defenders, 105, 68, value, M, B)["status"] == "unavailable"
    sdc = space_denial_contribution(2, (0, 0), attackers, defenders, 105, 68, value, M, B, cell_m=5.0)
    assert sdc["status"] == "available" and sdc["denied_area_m2"] > 0 and sdc["denied_value"] > 0
    assert space_denial_contribution(7, (0, 0), attackers, defenders, 105, 68, value, M, B)["status"] == "unavailable"


def test_decoupling_and_awareness_to_action():
    assert head_torso_decoupling(-170) == 170 and head_torso_decoupling(None) is None
    options = [
        {"receiver_id": 1, "p_visible": 0.9, "feasible": True},
        {"receiver_id": 2, "p_visible": 0.1, "feasible": False},
    ]
    r = awareness_to_action(options, 2)
    assert r["chosen_visible"] is False and r["chosen_visibility_rank"] == 2 and r["chosen_feasible"] is False
    assert awareness_to_action(options, 5)["reason"] == "chosen_not_in_options"
    assert awareness_to_action([{**options[0], "p_visible": None}], 1)["reason"] == "visual_access_unavailable"
