"""Period-aware attacking direction and Dynamic Events coordinate normalization."""

import pytest

from pose2pitch.space.pitch_geometry import (
    attack_sign,
    event_xy_to_tracking,
    opponent_goal_xy,
    own_goal_xy,
    team_attacking_side,
    tracking_xy_to_attack_frame,
)

# Source: 1925299_match.json home_team_side.
HOME_SIDE_1925299 = ["right_to_left", "left_to_right"]


def test_attacking_direction_switches_by_period_for_both_teams():
    assert team_attacking_side("home", 1, HOME_SIDE_1925299) == "right_to_left"
    assert team_attacking_side("away", 1, HOME_SIDE_1925299) == "left_to_right"
    assert team_attacking_side("home", 2, HOME_SIDE_1925299) == "left_to_right"
    assert team_attacking_side("away", 2, HOME_SIDE_1925299) == "right_to_left"


def test_own_goal_is_behind_the_attacking_direction():
    # Home attacks right-to-left in period 1 of 1925299, so it defends the +x goal.
    side = team_attacking_side("home", 1, HOME_SIDE_1925299)
    assert own_goal_xy(side, 105) == (52.5, 0.0)
    assert opponent_goal_xy(side, 105) == (-52.5, 0.0)
    side = team_attacking_side("home", 2, HOME_SIDE_1925299)
    assert own_goal_xy(side, 105) == (-52.5, 0.0)


@pytest.mark.parametrize(
    "role,period,metadata",
    [
        ("referee", 1, HOME_SIDE_1925299),
        ("home", None, HOME_SIDE_1925299),
        ("home", 3, HOME_SIDE_1925299),
        ("home", 0, HOME_SIDE_1925299),
        ("home", 1, None),
        ("home", 1, ["unknown"]),
    ],
)
def test_unknown_direction_is_unavailable(role, period, metadata):
    side = team_attacking_side(role, period, metadata)
    assert side is None
    assert own_goal_xy(side, 105) is None
    assert attack_sign(side) is None


def test_event_coordinates_are_unmirrored_for_right_to_left_rows():
    # Verified on 2,051 player_possession rows: right_to_left rows equal (-x, -y).
    assert event_xy_to_tracking(10.0, -3.0, "left_to_right") == (10.0, -3.0)
    assert event_xy_to_tracking(10.0, -3.0, "right_to_left") == (-10.0, 3.0)
    assert event_xy_to_tracking(None, 1.0, "right_to_left") is None
    assert event_xy_to_tracking(1.0, 1.0, None) is None


def test_attack_frame_transform_is_an_involution():
    for side in ("left_to_right", "right_to_left"):
        x, y = tracking_xy_to_attack_frame(12.5, -7.25, side)
        assert event_xy_to_tracking(x, y, side) == (12.5, -7.25)


def test_invalid_pitch_length():
    assert own_goal_xy("left_to_right", 0) is None
    assert opponent_goal_xy("left_to_right", -1) is None
