"""Defensive Twin clock, tracking and tactical context regressions."""

import importlib
import json
import sys
from pathlib import Path

import duckdb
import pytest

from pose2pitch.twin.defensive_context import cover_point, tactical_context
from pose2pitch.twin.defensive_twin import anatomy_episodes, match_observation, twin_episodes
from fixtures.skillcorner_like import body

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
init_schema = importlib.import_module("process_data").init_schema


@pytest.fixture
def observation_store():
    """Two periods with the same clock, extrapolated players and a future pose."""
    with duckdb.connect(":memory:") as con:
        init_schema(con)
        con.execute(
            """INSERT INTO matches (match_id, home_team_id, away_team_id, pitch_length, pitch_width,
                                     source_kind, raw_json)
               VALUES (1925299, 1, 2, 105, 68, 'skillcorner',
                       '{"home_team_side": ["left_to_right", "right_to_left"]}')"""
        )
        con.execute(
            """INSERT INTO teams (match_id, team_id, side) VALUES (1925299, 1, 'home'), (1925299, 2, 'away');
               INSERT INTO players (match_id, player_id, team_id, short_name) VALUES
                       (1925299, 12, 1, 'Defender'), (1925299, 42, 2, 'Carrier'), (1925299, 43, 2, 'Bench')"""
        )
        for period in (1, 2):
            for index in range(24):
                frame = period * 100 + index
                stamp = 2_700_000 + index * 100
                con.execute(
                    """INSERT INTO tracking_ball (match_id, frame, period, timestamp_ms, x, y, is_detected,
                                                  possession_player_id)
                       VALUES (1925299, ?, ?, ?, 8, 0, true, 42)""",
                    [frame, period, stamp],
                )
                con.executemany(
                    """INSERT INTO tracking_players VALUES (1925299, ?, ?, ?, ?, ?, ?, ?)""",
                    [
                        (frame, stamp, period, 12, period * 10 + index / 10, 0, True),
                        (frame, stamp, period, 42, period * 10 + 3, 0, False),
                    ],
                )
        samples = [(1, 2_700_780, 1, 10.0), (2, 2_700_780, 2, 20.0), (2, 2_700_820, 3, 21.0)]
        for period, stamp, pose_frame, x in samples:
            con.execute(
                """INSERT INTO pose_skeletons (match_id, period, timestamp_ms, pose_frame, player_id, joints_json)
                   VALUES (1925299, ?, ?, ?, 12, ?)""",
                [period, stamp, pose_frame, json.dumps({"midHip": {"xyz": [x, 0, 1], "p90_mae_cm": 10}})],
            )
        con.execute(
            """INSERT INTO dynamic_events (match_id, event_id, period, timestamp_ms, end_timestamp_ms, frame,
                                           frame_end, event_type, event_subtype, player_id, team_id, raw_json)
               VALUES (1925299, 'provided_1', 2, 2700800, 2701000, 208, 210, 'on_ball_engagement', 'pressing',
                       12, 1, ?)""",
            [json.dumps({"player_in_possession_id": 42, "end_type": "indirect_regain", "lead_to_shot": False})],
        )
        con.execute(
            """INSERT INTO phases_of_play (match_id, phase_index, period, start_timestamp_ms, end_timestamp_ms,
                                           start_frame, end_frame, out_of_possession_phase, team_in_possession_id)
               VALUES (1925299, 21, 2, 2700600, 2701000, 206, 210, 'defending_transition', 2)"""
        )
        yield con


def test_snapshot_uses_only_causal_same_period_pose(observation_store: duckdb.DuckDBPyConnection) -> None:
    """Repeated match clocks and later measured pose cannot leak into a snapshot."""
    snapshot, latest, history = match_observation(observation_store, 1925299, 2, 2_700_843, 1000, 12, None)
    assert snapshot["status"] == "available"
    assert snapshot["timestamp_ms"] == 2_700_800
    assert snapshot["tactical"]["own_goal_xy"] == (52.5, 0.0)
    assert snapshot["tactical"]["engagement"]["event_id"] == "provided_1"
    assert snapshot["tactical"]["target_rule"] == "opponent_in_possession"
    assert latest[12]["joints"]["midHip"]["xyz"][0] == 20
    assert [row["timestamp_ms"] for row in history] == [2_700_780]
    assert snapshot["actors"][0]["velocity"] == pytest.approx((1, 0))
    assert snapshot["observed_movement"]["displacement_m"] == pytest.approx(1.0)


def test_untracked_player_and_invalid_window_remain_explicit(observation_store: duckdb.DuckDBPyConnection) -> None:
    """Separate unmatched tracking, unknown identity and invalid horizon."""
    snapshot, latest, _ = match_observation(observation_store, 1925299, 2, 2_700_800, 1000, 43, None)
    assert snapshot["reason"] == "player_not_tracked_at_frame"
    assert latest == {}
    with pytest.raises(KeyError, match="Player 999"):
        match_observation(observation_store, 1925299, 2, 2_700_800, 1000, 999, None)
    with pytest.raises(ValueError, match="horizon_ms"):
        match_observation(observation_store, 1925299, 2, 2_700_800, 200, 12, None)


def test_episode_listing_preserves_source_fields(observation_store: duckdb.DuckDBPyConnection) -> None:
    """Event filters retain official identifiers and outcomes, including false flags."""
    rows = twin_episodes(observation_store, 1925299, "on_ball_engagement")["episodes"]
    assert len(rows) == 1
    assert rows[0]["event_id"] == "provided_1"
    assert rows[0]["carrier_id"] == 42
    assert rows[0]["outcome"] == "indirect_regain"
    assert rows[0]["lead_to_shot"] is False
    assert twin_episodes(observation_store, 1925299, "off_ball_run")["episodes"] == []
    phases = twin_episodes(observation_store, 1925299, "defensive_phase")["episodes"]
    assert len(phases) == 1
    assert phases[0]["phase_index"] == 21
    assert phases[0]["event_id"] is None
    assert phases[0]["team_id"] == 1


def add_anatomy_example(con: duckdb.DuckDBPyConnection) -> None:
    """Provide one eligible engagement alongside the fixture's incomplete one."""
    con.execute(
        """INSERT INTO dynamic_events (match_id, event_id, period, timestamp_ms, frame, frame_end,
                                       event_type, event_subtype, player_id, team_id, raw_json)
           VALUES (1925299, 'provided_2', 2, 2701200, 212, 214, 'on_ball_engagement', 'pressing', 12, 1, ?)""",
        [json.dumps({"player_in_possession_id": 42})],
    )
    con.execute(
        """INSERT INTO pose_skeletons (match_id, period, timestamp_ms, pose_frame, player_id, joints_json)
           VALUES (1925299, 2, 2701200, 4, 12, ?)""",
        [json.dumps(body(21.2, 0, 0, err=1))],
    )


def test_anatomy_requires_measured_pose_and_contextual_readiness(observation_store: duckdb.DuckDBPyConnection) -> None:
    """Keep the original unfiltered library and exclude a skeleton with incomplete anatomy."""
    add_anatomy_example(observation_store)
    eligible = anatomy_episodes(observation_store, 1925299)["episodes"]
    assert [row["event_id"] for row in eligible] == ["provided_2"]
    assert len(twin_episodes(observation_store, 1925299, "on_ball_engagement")["episodes"]) == 2
    observation_store.execute(
        """INSERT INTO pose_skeletons (match_id, period, timestamp_ms, pose_frame, player_id, joints_json)
           VALUES (1925299, 2, 2701200, 5, 12, NULL)"""
    )
    assert anatomy_episodes(observation_store, 1925299)["episodes"] == []


def test_explicit_target_and_degenerate_cover() -> None:
    """An unavailable explicit target is visible rather than silently replaced."""
    selected = {"player_id": 12, "team_id": 1, "xy": (0.0, 0.0), "position_group": None, "detected": True}
    ball = {"possession_player_id": None}
    context = tactical_context(selected, [selected], ball, (-52.5, 0.0), 42, None, None)
    assert context["target_rule"] == "target_not_tracked"
    assert context["cover_point_xy"] is None
    assert cover_point((0.0, 0.0), (0.0, 0.0)) == (0.0, 0.0)
