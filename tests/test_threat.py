"""Threat surface and pitch control (threat_surface_v1, pitch_control_v1) on synthetic inputs."""

import math

import numpy as np
import pytest

from pose2pitch.space.interception import BallParams
from pose2pitch.space.reachability import MotionParams
from pose2pitch.space.threat import (
    COLUMNS,
    ROWS,
    ThreatCell,
    ThreatPoint,
    cell_centres,
    control_grid,
    control_percent,
    threat_surface,
)


def nearest_cell(x: float, y: float) -> int:
    """Index of the grid cell whose centre is closest to a point."""
    centres = cell_centres()
    return int(np.argmin(np.hypot(centres[:, 0] - x, centres[:, 1] - y)))


def test_grid_covers_the_pitch_in_documented_order():
    centres = cell_centres(length_m=105.0, width_m=68.0)
    assert len(centres) == COLUMNS * ROWS
    assert centres[0] == pytest.approx([-50.0, -34 + 68 / 28])
    assert centres[1][0] > centres[0][0] and centres[COLUMNS][1] > centres[0][1]
    assert centres[-1] == pytest.approx(-centres[0])


def test_surface_is_a_mean_mirrored_across_the_long_axis():
    surface = threat_surface([ThreatPoint(x=30.0, y=12.0, threat=0.2)] * 40)
    left, right = surface[nearest_cell(30.0, 12.0)], surface[nearest_cell(30.0, -12.0)]
    assert left.value == pytest.approx(0.2) and right.value == pytest.approx(0.2)
    assert left.samples == pytest.approx(right.samples)
    # An option counts once in total, half on each side, so mirroring never inflates the sample.
    assert left.samples <= 20.0


def test_cells_without_enough_nearby_options_stay_missing():
    surface = threat_surface([ThreatPoint(x=30.0, y=12.0, threat=0.2)] * 40)
    assert surface[nearest_cell(-45.0, 0.0)].value is None
    assert threat_surface([]) == [ThreatCell(value=None, samples=0.0)] * (COLUMNS * ROWS)
    assert all(cell.value is None for cell in threat_surface([ThreatPoint(x=math.nan, y=0.0, threat=0.1)] * 40))


def test_control_favours_the_side_that_arrives_first():
    centres = cell_centres()
    percent = control_percent(
        attackers=np.array([[20.0, 0.0, 0.0, 0.0]]),
        defenders=np.array([[-20.0, 0.0, 0.0, 0.0]]),
        ball=(20.0, 0.0),
        centres=centres,
        motion=MotionParams(),
        ball_params=BallParams(),
    )
    assert percent[nearest_cell(22.0, 0.0)] > 95
    assert percent[nearest_cell(-22.0, 0.0)] < 5
    assert np.all((percent >= 0) & (percent <= 100))


def test_attackers_cannot_control_a_cell_before_the_ball_gets_there():
    centres = cell_centres()
    arguments = {
        "attackers": np.array([[45.0, 0.0, 0.0, 0.0]]),
        "defenders": np.array([[40.0, 0.0, 0.0, 0.0]]),
        "centres": centres,
        "motion": MotionParams(),
        "ball_params": BallParams(),
    }
    cell = nearest_cell(45.0, 0.0)
    near = control_percent(ball=(45.0, 0.0), **arguments)[cell]
    far = control_percent(ball=(-50.0, 0.0), **arguments)[cell]
    assert near > 80 and far < 20


def test_unreachable_cells_are_distinct_from_a_contested_square():
    players = np.array([[0.0, 0.0, 0.0, 0.0]])
    centres = np.array([[5.0, 0.0], [100.0, 0.0]])
    scores, reachable = control_grid(players, players, (5.0, 0.0), centres, MotionParams(), BallParams())
    assert reachable.tolist() == [True, False]
    assert scores[1] == 50
