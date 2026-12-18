"""Potential-risk actions (body_load_v1): thresholds, timing, side and missing pose."""

import json
import math

import pytest

from pose2pitch.body.body_load import (
    BodyLoadPolicy,
    Hit,
    Joint,
    LegLoad,
    Motion,
    group_hits,
    knee_flexion,
    loaded_leg,
    movement_action,
    movement_hits,
    parse_joints,
)

POLICY = BodyLoadPolicy()


def run(speeds: list[float], start_ms: int = 0) -> list[Motion]:
    """A straight run along +x with the given 10 Hz speeds."""
    return [Motion(timestamp_ms=start_ms + 100 * i, vx=speed, vy=0.0) for i, speed in enumerate(speeds)]


def leg(side: str, ankle_x: float, knee_bend_m: float = 0.0, error_cm: float = 5.0) -> dict[str, Joint]:
    """Hip, knee and ankle of one leg below a hip at the origin."""
    return {
        side + "Hip": Joint(x=0.0, y=0.0, z=0.9, error_cm=error_cm),
        side + "Knee": Joint(x=ankle_x / 2, y=knee_bend_m, z=0.5, error_cm=error_cm),
        side + "Ankle": Joint(x=ankle_x, y=0.0, z=0.1, error_cm=error_cm),
    }


def test_braking_is_measured_over_400_ms_and_dated_where_it_happens():
    hits = movement_hits(run([6.0, 6.0, 6.0, 6.0, 4.0]), POLICY)
    assert [hit.timestamp_ms for hit in hits["hard_braking"]] == [0]
    assert hits["hard_braking"][0].value == pytest.approx(5.0)
    assert hits["hard_braking"][0].direction == pytest.approx((-1.0, 0.0))
    assert not hits["sharp_cut"] and not hits["sprint"]


def test_accelerating_jogging_and_implausible_changes_are_not_flagged():
    assert not any(movement_hits(run([4.0, 4.0, 4.0, 4.0, 6.5]), POLICY).values())
    assert not any(movement_hits(run([3.5, 3.0, 2.0, 1.0, 0.0]), POLICY).values())
    assert not any(movement_hits(run([6.9, 6.0, 5.0, 4.0, 0.0]), POLICY).values())


def test_a_missing_sample_is_never_bridged():
    samples = run([6.0, 6.0, 6.0, 6.0, 4.0])
    assert not any(movement_hits(samples[1:], POLICY).values())


def test_change_of_direction_is_a_cut_and_not_braking():
    samples = [Motion(timestamp_ms=100 * i, vx=5.0, vy=0.0) for i in range(4)]
    samples.append(Motion(timestamp_ms=400, vx=4.6, vy=2.0))
    hits = movement_hits(samples, POLICY)
    assert not hits["hard_braking"]
    assert hits["sharp_cut"][0].value == pytest.approx(5.0)


def test_hits_join_into_actions_with_a_minimum_duration():
    hits = [Hit(timestamp_ms=t, value=3.5, speed_mps=5.0, direction=(-1.0, 0.0)) for t in (0, 100, 900)]
    groups = group_hits(hits, merge_gap_ms=300, min_duration_ms=200, sample_ms=100)
    assert [[hit.timestamp_ms for hit in group] for group in groups] == [[0, 100]]


def test_the_planted_foot_against_the_acceleration_carries_the_load():
    joints = leg("l", ankle_x=0.4) | leg("r", ankle_x=-0.3)
    braking = loaded_leg(joints, direction=(-1.0, 0.0), policy=POLICY)
    assert braking.side == "left" and braking.knee_flexion_deg == pytest.approx(0.0, abs=1e-4)
    assert loaded_leg(joints, direction=(1.0, 0.0), policy=POLICY).side == "right"


@pytest.mark.parametrize(
    "joints",
    [
        {},
        leg("l", ankle_x=0.4),
        leg("l", ankle_x=0.05) | leg("r", ankle_x=-0.05),
        leg("l", ankle_x=0.4, error_cm=40.0) | leg("r", ankle_x=-0.3),
        leg("l", ankle_x=0.1, error_cm=24.0) | leg("r", ankle_x=-0.1, error_cm=24.0),
    ],
    ids=["no pose", "one leg", "feet together", "unusable joint", "inside joint error"],
)
def test_side_stays_unknown_without_enough_evidence(joints):
    assert loaded_leg(joints, direction=(-1.0, 0.0), policy=POLICY) == LegLoad(side=None, knee_flexion_deg=None)


def test_knee_flexion_is_zero_for_a_straight_leg_and_needs_reliable_joints():
    assert knee_flexion(leg("l", ankle_x=0.0), "l", POLICY) == pytest.approx(0.0, abs=1e-4)
    bent = knee_flexion(leg("l", ankle_x=0.0, knee_bend_m=0.4), "l", POLICY)
    assert bent == pytest.approx(90.0, abs=0.1)
    assert knee_flexion(leg("l", ankle_x=0.0, error_cm=16.0), "l", POLICY) is None


def test_action_marks_the_limb_and_shallow_knee_raises_the_level():
    group = [Hit(timestamp_ms=500, value=3.4, speed_mps=5.2, direction=(-1.0, 0.0))]
    bent = movement_action("hard_braking", group, LegLoad(side="right", knee_flexion_deg=48.0), POLICY)
    assert (bent["level"], bent["side"], bent["limbs"]) == ("elevated", "right", ["rThigh", "rShank"])
    straight = movement_action("hard_braking", group, LegLoad(side="right", knee_flexion_deg=18.0), POLICY)
    assert straight["level"] == "high" and straight["shallow_knee"]
    unknown = movement_action("sharp_cut", group, LegLoad(side=None, knee_flexion_deg=None), POLICY)
    assert unknown["side"] is None and unknown["limbs"] == ["lThigh", "lShank", "rThigh", "rShank"]


def test_sprint_marks_both_thighs_without_claiming_a_side():
    group = [Hit(timestamp_ms=0, value=8.2, speed_mps=8.2, direction=(1.0, 0.0))]
    action = movement_action("sprint", group, LegLoad(side="left", knee_flexion_deg=10.0), POLICY)
    assert action["limbs"] == ["lThigh", "rThigh"] and action["side"] is None
    assert action["level"] == "high" and not action["shallow_knee"]


def test_malformed_joints_stay_missing():
    text = json.dumps(
        {
            "lHip": {"xyz": [1, 2, 3], "p90_mae_cm": 4},
            "rHip": {"xyz": [1, None, 3], "p90_mae_cm": 4},
            "lKnee": {"xyz": [1, 2, 3]},
            "rKnee": [1, 2, 3],
        }
    )
    assert parse_joints(text) == {"lHip": Joint(x=1.0, y=2.0, z=3.0, error_cm=4.0)}
    assert parse_joints(None) == parse_joints("null") == parse_joints("{broken") == {}
    assert math.isfinite(parse_joints(text)["lHip"].error_cm)
