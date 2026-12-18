"""Event windows (event_windows_v1): period clipping, clocks and context fields."""

import pytest

from pose2pitch.data.event_windows import DEFAULT_RULES, WindowRule, build_event_windows
from pose2pitch.data.sync import build_period_clocks

CLOCKS = build_period_clocks([(1, 0, 5000, 10, 60), (2, 3000, 8000, 70, 120)])


def event(**kw):
    """A Dynamic Events row with sensible defaults, overridden by keyword arguments."""
    base = {
        "match_id": 1,
        "event_id": "1_0",
        "event_type": "player_possession",
        "period": 1,
        "player_id": 7,
        "team_id": 3,
        "timestamp_ms": 2000,
        "end_timestamp_ms": 2500,
        "frame": 30,
        "frame_end": 35,
        "epv_total": 0.02,
        "pressure": "low_pressure",
    }
    return {**base, **kw}


def test_windows_are_clipped_to_their_period_and_carry_clock():
    rows = build_event_windows([event(timestamp_ms=4500, end_timestamp_ms=4900)], CLOCKS)
    start = next(r for r in rows if r["selection_rule"] == "possession_start_m3p3")
    assert (start["window_start_ms"], start["window_end_ms"]) == (1500, 5000) and start["clipped_to_period"]
    assert start["anchor_clock_ms"] == 4500 and start["period"] == 1


def test_same_match_time_in_two_periods_gets_distinct_clocks():
    rows = build_event_windows(
        [
            event(event_id="a", period=1, timestamp_ms=4000, end_timestamp_ms=4100),
            event(event_id="b", period=2, timestamp_ms=4000, end_timestamp_ms=4100),
        ],
        CLOCKS,
    )
    starts = {r["event_id"]: r["anchor_clock_ms"] for r in rows if r["selection_rule"] == "possession_start_m3p3"}
    assert starts["a"] != starts["b"]


def test_context_fields_only_for_possession_and_never_zero_filled():
    rows = build_event_windows([event(event_type="on_ball_engagement", epv_total=None, pressure=None)], CLOCKS)
    assert rows and all(r["epv_total"] is None and r["pressure"] is None for r in rows)
    rows = build_event_windows([event(event_type="off_ball_run", epv_total=0.5)], CLOCKS)
    assert rows[0]["epv_total"] is None  # source should not have it; never propagated


def test_missing_time_or_period_and_out_of_period_anchor_produce_no_window():
    assert build_event_windows([event(period=None)], CLOCKS) == []
    assert build_event_windows([event(timestamp_ms=None, end_timestamp_ms=None)], CLOCKS) == []
    # anchor time outside its labelled period's tracking range (cf. phases crossing periods)
    assert not [
        r
        for r in build_event_windows([event(period=1, timestamp_ms=6000)], CLOCKS)
        if r["selection_rule"] == "possession_start_m3p3"
    ]


def test_duplicate_events_raise():
    with pytest.raises(ValueError, match="duplicate"):
        build_event_windows([event(), event()], CLOCKS)


def test_rules_are_deterministic_and_typed():
    rows = build_event_windows([event(), event(event_id="2", event_type="off_ball_run")], CLOCKS)
    assert [r["selection_rule"] for r in rows] == ["possession_start_m3p3", "run_start_m2p2", "possession_end_m3p1"]
    assert {r.rule_id for r in DEFAULT_RULES} >= {"engagement_start_m3p3"}
    custom = build_event_windows([event()], CLOCKS, [WindowRule("x", "player_possession", "possessor", "end", 0, 0)])
    assert custom[0]["window_start_ms"] == custom[0]["window_end_ms"] == 2500
