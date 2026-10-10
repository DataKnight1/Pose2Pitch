import math

import pytest

from app.interception import BallParams, PlayerState, pass_interception
from app.opportunities import awareness_metrics, line_margin_s, passing_options, time_since_visible
from app.reachability import MotionParams

M = MotionParams(0.2, 7.0, 8.0)
B = BallParams(speed_mps=15.0)


def still(pid, x, y):
    return PlayerState(pid, (x, y), (0.0, 0.0))


def test_vectorized_line_margin_agrees_with_scalar_interception():
    for defender in ((10, 0.5), (10, 8), (19, 3)):
        margin = line_margin_s((0, 0), (20, 0), [still(9, *defender)], M, B)
        scalar = pass_interception((0, 0), (20, 0), [still(9, *defender)], M, B)
        assert (margin <= 0) == scalar["interceptable"]
        assert margin == pytest.approx(scalar["min_margin_s"], abs=1e-6)  # both: min(T_def - T_ball)


def test_options_are_built_from_state_only_and_classified():
    carrier = still(1, 0, 0)
    mates = [carrier, still(2, 20, 0), still(3, -15, 5), still(4, 25, -20), PlayerState(5, None, None)]
    opponents = [still(9, 10, 0.3), still(10, 40, 30)]
    options = {o["receiver_id"]: o for o in passing_options(carrier, mates, opponents, 1, 105, M, B)}
    assert set(options) == {2, 3, 4}  # carrier and untracked mate excluded
    assert options[2]["feasible"] is False and options[2]["line_margin_s"] <= 0   # line cut out
    assert options[3]["feasible"] is True and options[3]["progression_m"] == -15 and options[3]["value_gain"] == 0
    assert options[4]["progression_m"] == 25 and options[4]["value_gain"] > 0
    flipped = {o["receiver_id"]: o for o in passing_options(carrier, mates, opponents, -1, 105, M, B)}
    assert flipped[4]["progression_m"] == -25


def test_no_defender_states_means_feasibility_unknown():
    options = passing_options(still(1, 0, 0), [still(2, 10, 0)], [PlayerState(9, None, None)], 1, 105, M, B)
    assert options[0]["line_margin_s"] is None and options[0]["feasible"] is None


def test_awareness_exposure_and_gap():
    options = [{"feasible": True, "value_gain": 0.2}, {"feasible": True, "value_gain": 0.1}, {"feasible": False, "value_gain": 0.5}]
    access = [{"status": "available", "p_visible": 1.0}, {"status": "available", "p_visible": 0.0},
              {"status": "available", "p_visible": 1.0}]
    m = awareness_metrics(options, access)
    assert m["opportunity_exposure"] == pytest.approx(0.2) and m["awareness_gap"] == pytest.approx(0.1)
    assert m["n_feasible"] == 2 and m["n_feasible_visible"] == 1
    unavailable = awareness_metrics(options, access[:2] + [{"status": "unavailable", "p_visible": None}])
    assert unavailable["status"] == "unavailable" and unavailable["opportunity_exposure"] is None


def test_time_since_visible_respects_gaps():
    series = [(0, 0.9), (40, 0.2), (80, 0.1), (120, 0.0)]
    assert time_since_visible(series, 120) == pytest.approx(0.12)
    assert time_since_visible([(0, 0.1), (40, 0.2)], 40) is None                 # never visible
    assert time_since_visible([(0, 0.9), (600, 0.1)], 600) is None               # broken by a gap
    assert time_since_visible([(0, 0.9), (40, 0.1)], 1000) is None               # evidence ends too early
    assert math.isclose(time_since_visible([(0, 0.9), (40, None), (80, 0.2)], 80), 0.08)
