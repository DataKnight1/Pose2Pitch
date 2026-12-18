"""Period-aware pitch orientation and Dynamic Events coordinate normalization.

Source facts (verified in docs/data/SKILLCORNER_DATA_AUDIT.md):

* tracking XY: metres, origin at pitch centre, x along the long side;
* match metadata `home_team_side[period-1]` is the home team's attacking direction
  in that period (`left_to_right` = towards +x);
* Dynamic Events `x_*/y_*` are attack-normalized: rows with
  `attacking_side = right_to_left` are point-mirrored `(x, y) -> (-x, -y)` relative
  to tracking.
"""

from __future__ import annotations

from typing import Sequence

LEFT_TO_RIGHT = "left_to_right"
RIGHT_TO_LEFT = "right_to_left"
VALID_SIDES = (LEFT_TO_RIGHT, RIGHT_TO_LEFT)


def attack_sign(attacking_side: str | None) -> int | None:
    """+1 when attacking towards +x, -1 towards -x, None when unknown."""
    if attacking_side == LEFT_TO_RIGHT:
        return 1
    if attacking_side == RIGHT_TO_LEFT:
        return -1
    return None


def opposite_side(attacking_side: str | None) -> str | None:
    """The other attacking direction (`left_to_right` <-> `right_to_left`), or `None` if unknown."""
    if attacking_side == LEFT_TO_RIGHT:
        return RIGHT_TO_LEFT
    if attacking_side == RIGHT_TO_LEFT:
        return LEFT_TO_RIGHT
    return None


def team_attacking_side(team_role: str | None, period: int | None, home_team_side: Sequence[str] | None) -> str | None:
    """Attacking direction of the `home`/`away` team in a 1-based period."""
    if team_role not in ("home", "away") or period is None or not home_team_side:
        return None
    index = int(period) - 1
    if index < 0 or index >= len(home_team_side):
        return None
    home = home_team_side[index]
    if home not in VALID_SIDES:
        return None
    return home if team_role == "home" else opposite_side(home)


def own_goal_xy(attacking_side: str | None, pitch_length_m: float) -> tuple[float, float] | None:
    """Centre of the goal a team defends; None when the direction is unknown."""
    sign = attack_sign(attacking_side)
    if sign is None or not pitch_length_m or pitch_length_m <= 0:
        return None
    return (-sign * pitch_length_m / 2.0, 0.0)


def opponent_goal_xy(attacking_side: str | None, pitch_length_m: float) -> tuple[float, float] | None:
    """Centre of the goal a team attacks, in tracking coordinates, or `None` if the direction is unknown."""
    sign = attack_sign(attacking_side)
    if sign is None or not pitch_length_m or pitch_length_m <= 0:
        return None
    return (sign * pitch_length_m / 2.0, 0.0)


def event_xy_to_tracking(x: float | None, y: float | None, attacking_side: str | None) -> tuple[float, float] | None:
    """Undo Dynamic Events attack normalization. The map is an involution."""
    sign = attack_sign(attacking_side)
    if sign is None or x is None or y is None:
        return None
    return (sign * float(x), sign * float(y))


def tracking_xy_to_attack_frame(
    x: float | None, y: float | None, attacking_side: str | None
) -> tuple[float, float] | None:
    """Express tracking XY so the given team attacks towards +x."""
    return event_xy_to_tracking(x, y, attacking_side)
