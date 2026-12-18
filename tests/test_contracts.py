"""Source contracts (pose2pitch/data/contracts.py) on valid and malformed SkillCorner records."""

import copy

import pytest

from pose2pitch.data.contracts import (
    JOINT_NAMES,
    summarize,
    validate_event_row,
    validate_joints,
    validate_match_metadata,
    validate_phase_row,
    validate_pose_frame,
    validate_tracking_frame,
)

PITCH = (105.0, 68.0)


def codes(issues, severity=None):
    """Issue codes of the given severity (all severities by default)."""
    return {i.code for i in issues if severity is None or i.severity == severity}


GOOD_META = {
    "id": 1925299,
    "pitch_length": 105,
    "pitch_width": 68,
    "home_team": {"id": 1802, "name": "H"},
    "away_team": {"id": 871, "name": "A"},
    "home_team_side": ["right_to_left", "left_to_right"],
    "match_periods": [
        {"period": 1, "start_frame": 10, "end_frame": 30240},
        {"period": 2, "start_frame": 30250, "end_frame": 61300},
    ],
    "players": [{"id": 1, "team_id": 1802}, {"id": 2, "team_id": 871}],
}

GOOD_FRAME = {
    "frame": 30250,
    "timestamp": "00:45:00.00",
    "period": 2,
    "ball_data": {"x": 0.1, "y": -0.2, "z": 0.1, "is_detected": True},
    "possession": {"player_id": None, "group": "home team"},
    "image_corners_projection": {},
    "player_data": [
        {"player_id": 1, "x": 1.0, "y": 2.0, "is_detected": True},
        {"player_id": 2, "x": -3.0, "y": 4.0, "is_detected": False},
    ],
}


def joint_set(err=8.0):
    """A complete joint set with uniform uncertainty `err`."""
    return {name: {"xyz": [1.0, 2.0, 0.5], "p90_mae_cm": err} for name in JOINT_NAMES}


GOOD_POSE = {
    "frame": 124487,
    "timestamp": "01:17:34.48",
    "period": 2,
    "player_data": [
        {"player_id": 1, "x": 1.0, "y": 2.0, "is_detected": True, "joints": joint_set()},
        {"player_id": 2, "x": 3.0, "y": 2.0, "is_detected": False, "joints": None},
    ],
}

GOOD_EVENT = {
    "event_id": "1_0",
    "index": "1",
    "match_id": "1925299",
    "frame_start": "43",
    "frame_end": "67",
    "period": "1",
    "event_type": "player_possession",
    "player_id": "795537",
    "team_id": "1802",
    "attacking_side": "right_to_left",
    "possession_epv_total": "0.01",
    "overall_pressure_start": "low_pressure",
}

GOOD_PHASE = {
    "index": "0",
    "match_id": "1925299",
    "frame_start": "39",
    "frame_end": "57",
    "period": "1",
    "team_in_possession_id": "1802",
    "team_in_possession_phase_type": "create",
    "team_out_of_possession_phase_type": "medium_block",
}


def test_good_records_have_no_issues():
    assert validate_match_metadata(GOOD_META) == []
    assert validate_tracking_frame(GOOD_FRAME, PITCH) == []
    assert validate_pose_frame(GOOD_POSE, PITCH) == []
    assert validate_event_row(GOOD_EVENT) == []
    assert validate_phase_row(GOOD_PHASE) == []


@pytest.mark.parametrize(
    "mutate,code",
    [
        (lambda m: m.pop("home_team_side"), "missing_field"),
        (lambda m: m.update(home_team_side=["up", "down"]), "bad_home_team_side"),
        (lambda m: m.update(home_team_side=["left_to_right"]), "home_team_side_short"),
        (lambda m: m.update(pitch_length=-1), "bad_pitch"),
        (lambda m: m["match_periods"][0].update(end_frame=1), "bad_period_frames"),
        (lambda m: m["players"].append({"id": 1, "team_id": 1802}), "duplicate_player"),
        (lambda m: m["players"].append({"id": 9, "team_id": 5}), "player_team_unknown"),
        (lambda m: m.update(home_team={"name": "no id"}), "bad_team"),
    ],
)
def test_malformed_match_metadata(mutate, code):
    meta = copy.deepcopy(GOOD_META)
    mutate(meta)
    assert code in codes(validate_match_metadata(meta))


@pytest.mark.parametrize(
    "mutate,code,severity",
    [
        (lambda f: f.update(frame=-1), "bad_frame", "error"),
        (lambda f: f.update(period=7), "bad_period", "error"),
        (lambda f: f.update(timestamp="45:00"), "bad_timestamp", "error"),
        (lambda f: f.update(timestamp=None), "period_timestamp_mismatch", "error"),
        (lambda f: f.update(period=None, timestamp=None), "players_without_period", "error"),
        (lambda f: f["player_data"].append(dict(f["player_data"][0])), "duplicate_player", "error"),
        (lambda f: f["player_data"][0].update(is_detected="yes"), "bad_detection_flag", "error"),
        (lambda f: f["player_data"][0].update(x=float("nan")), "bad_coordinate", "error"),
        (lambda f: f["player_data"][0].update(x=80.0), "off_pitch", "warn"),
        (lambda f: f["possession"].update(group="referee"), "bad_possession", "error"),
        (lambda f: f.update(ball_data=None), "bad_ball", "error"),
        (lambda f: f.update(player_data={}), "bad_player_data", "error"),
    ],
)
def test_malformed_tracking_frames(mutate, code, severity):
    frame = copy.deepcopy(GOOD_FRAME)
    mutate(frame)
    assert code in codes(validate_tracking_frame(frame, PITCH), severity)


def test_null_period_frame_without_players_is_valid():
    frame = {
        **copy.deepcopy(GOOD_FRAME),
        "period": None,
        "timestamp": None,
        "player_data": [],
        "ball_data": {"x": None, "y": None, "z": None, "is_detected": None},
        "possession": {"player_id": None, "group": None},
    }
    assert validate_tracking_frame(frame, PITCH) == []


@pytest.mark.parametrize(
    "mutate,code,severity",
    [
        (lambda j: j.update(tail={"xyz": [0, 0, 0], "p90_mae_cm": 1}), "unknown_joint", "error"),
        (lambda j: j.pop("nose"), "partial_joint_set", "warn"),
        (lambda j: j.update(nose={"xyz": [0, None, 0], "p90_mae_cm": 1}), "bad_joint_xyz", "error"),
        (lambda j: j.update(nose={"xyz": [0, 0, 0], "p90_mae_cm": -2}), "bad_uncertainty", "error"),
        (lambda j: j.update(nose={"xyz": [0, 0, 0]}), "bad_uncertainty", "error"),
        (lambda j: j.update(nose=[0, 0, 0]), "bad_joint", "error"),
    ],
)
def test_malformed_joints(mutate, code, severity):
    joints = joint_set()
    mutate(joints)
    assert code in codes(validate_joints(joints), severity)


def test_null_joints_and_pose_on_undetected():
    assert validate_joints(None) == []
    assert "bad_joints" in codes(validate_joints([1, 2]))
    record = copy.deepcopy(GOOD_POSE)
    record["player_data"][1]["joints"] = joint_set()
    assert "pose_on_undetected" in codes(validate_pose_frame(record, PITCH), "warn")
    record["period"] = None
    assert "bad_period" in codes(validate_pose_frame(record, PITCH))


@pytest.mark.parametrize(
    "mutate,code",
    [
        (lambda r: r.pop("attacking_side"), "missing_column"),
        (lambda r: r.update(frame_end="10"), "bad_frames"),
        (lambda r: r.update(period="0"), "bad_period"),
        (lambda r: r.update(event_type="tackle"), "unknown_event_type"),
        (lambda r: r.update(attacking_side="north"), "bad_attacking_side"),
        (lambda r: r.update(player_id="x"), "bad_player_id"),
        (lambda r: r.update(event_type="passing_option"), "context_on_non_possession"),
    ],
)
def test_malformed_event_rows(mutate, code):
    row = dict(GOOD_EVENT)
    mutate(row)
    assert code in codes(validate_event_row(row))


def test_non_possession_rows_must_leave_context_empty():
    row = {**GOOD_EVENT, "event_type": "off_ball_run", "possession_epv_total": "", "overall_pressure_start": ""}
    assert validate_event_row(row) == []


@pytest.mark.parametrize(
    "mutate,code",
    [
        (lambda r: r.pop("team_in_possession_id"), "missing_column"),
        (lambda r: r.update(frame_end=""), "bad_frames"),
        (lambda r: r.update(period="9"), "bad_period"),
    ],
)
def test_malformed_phase_rows(mutate, code):
    row = dict(GOOD_PHASE)
    mutate(row)
    assert code in codes(validate_phase_row(row))


def test_summary_groups_by_severity():
    frame = copy.deepcopy(GOOD_FRAME)
    frame["player_data"][0]["x"] = 90.0
    frame["frame"] = -5
    assert summarize(validate_tracking_frame(frame, PITCH)) == {"warn": {"off_pitch": 1}, "error": {"bad_frame": 1}}
