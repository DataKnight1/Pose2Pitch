"""Running match ledger for the live statistics drawer (live_match_v1).

The browser folds these entries up to the playhead, so every number shown has already happened at that
moment of the replay. Events are SOURCE rows of SkillCorner Dynamic Events, dated when they end.
Possession and distance are DERIVED from 10 Hz tracking in fixed 5 s steps on the playback clock.
"""

from __future__ import annotations

from typing import Literal, NamedTuple, Sequence

import duckdb

from pose2pitch.data.services import period_clocks
from pose2pitch.data.sync import PeriodClock, to_clock

LIVE_MATCH_VERSION = "live_match_v1"
STEP_MS = 5000
SAMPLE_S = 0.1
MAX_SPEED_MPS = 11.0

TickKind = Literal["pass", "shot", "goal", "engagement", "threat"]


class Tick(NamedTuple):
    """One counted event. `value` is 1 or 0 for passes, 1 for counts and SkillCorner xthreat for threat."""

    clock_ms: int
    kind: TickKind
    side: str
    player_id: int | None
    value: float


class PossessionRow(NamedTuple):
    """End of one player possession, as SkillCorner recorded it."""

    period: int
    timestamp_ms: int
    side: str
    player_id: int | None
    end_type: str | None
    pass_outcome: str | None
    lead_to_goal: bool
    targeted_threat: float | None


def possession_ticks(rows: Sequence[PossessionRow], clocks: Sequence[PeriodClock]) -> list[Tick]:
    """Passes, shots, goals and targeted threat of the player possessions.

    Args:
        rows: possessions in any order.
        clocks: playback clocks of the match.

    Returns:
        Unsorted ticks. A pass without a threat value adds no threat entry.
    """
    ticks: list[Tick] = []
    for row in rows:
        clock: int | None = to_clock(row.period, row.timestamp_ms, clocks)
        if clock is None:
            continue
        entries: list[tuple[TickKind, float]] = []
        if row.end_type == "pass":
            entries.append(("pass", 1.0 if row.pass_outcome == "successful" else 0.0))
            if row.targeted_threat is not None:
                entries.append(("threat", row.targeted_threat))
        elif row.end_type == "shot":
            entries.append(("shot", 1.0))
            if row.lead_to_goal:
                entries.append(("goal", 1.0))
        ticks.extend(
            Tick(clock_ms=clock, kind=kind, side=row.side, player_id=row.player_id, value=value)
            for kind, value in entries
        )
    return ticks


def step_series(
    rows: Sequence[tuple[int, int, str, float]], clocks: Sequence[PeriodClock]
) -> tuple[list[int], dict[str, list[float]]]:
    """Cumulative totals per side at the end of each 5 s step.

    Args:
        rows: `(period, step start in match-clock ms, side, amount)`.
        clocks: playback clocks of the match.

    Returns:
        Step end times on the playback clock and one running total per side.
    """
    amounts: dict[int, dict[str, float]] = {}
    for period, start, side, amount in rows:
        clock: int | None = to_clock(period, start + STEP_MS, clocks)
        if clock is not None:
            step: dict[str, float] = amounts.setdefault(clock, {"home": 0.0, "away": 0.0})
            step[side] += amount
    times: list[int] = sorted(amounts)
    totals: dict[str, list[float]] = {"home": [], "away": []}
    running: dict[str, float] = {"home": 0.0, "away": 0.0}
    for time in times:
        for side, series in totals.items():
            running[side] += amounts[time][side]
            series.append(round(running[side], 1))
    return times, totals


def match_ledger(con: duckdb.DuckDBPyConnection, match_id: int) -> dict[str, object]:
    """Events and running totals of one match, ready to fold up to any moment of the replay."""
    clocks: Sequence[PeriodClock] = period_clocks(con, match_id)
    possessions: list[PossessionRow] = [
        PossessionRow(*row)
        for row in con.execute(
            """SELECT e.period, COALESCE(e.end_timestamp_ms, e.timestamp_ms), t.side, e.player_id,
                 json_extract_string(e.raw_json, '$.end_type'), json_extract_string(e.raw_json, '$.pass_outcome'),
                 COALESCE(json_extract_string(e.raw_json, '$.lead_to_goal') = 'True', FALSE),
                 TRY_CAST(json_extract_string(e.raw_json, '$.player_targeted_xthreat') AS DOUBLE)
               FROM dynamic_events e JOIN teams t ON t.match_id = e.match_id AND t.team_id = e.team_id
               WHERE e.match_id = ? AND e.event_type = 'player_possession' AND e.period IS NOT NULL""",
            [match_id],
        ).fetchall()
    ]
    ticks: list[Tick] = possession_ticks(possessions, clocks)
    for period, timestamp, side, player in con.execute(
        """SELECT e.period, e.timestamp_ms, t.side, e.player_id FROM dynamic_events e
           JOIN teams t ON t.match_id = e.match_id AND t.team_id = e.team_id
           WHERE e.match_id = ? AND e.event_type = 'on_ball_engagement' AND e.period IS NOT NULL""",
        [match_id],
    ).fetchall():
        clock: int | None = to_clock(period, timestamp, clocks)
        if clock is not None:
            ticks.append(Tick(clock_ms=clock, kind="engagement", side=side, player_id=player, value=1.0))
    ticks.sort(key=lambda tick: (tick.clock_ms, tick.kind, tick.side, tick.player_id or 0))
    possession: list[tuple[int, int, str, float]] = con.execute(
        """SELECT period, timestamp_ms // ? * ?, CASE possession_group WHEN 'home team' THEN 'home' ELSE 'away' END,
                  COUNT(*) * ? FROM tracking_ball
           WHERE match_id = ? AND period IS NOT NULL AND possession_group IN ('home team', 'away team')
           GROUP BY ALL""",
        [STEP_MS, STEP_MS, SAMPLE_S, match_id],
    ).fetchall()
    distance: list[tuple[int, int, str, float]] = con.execute(
        """SELECT k.period, k.timestamp_ms // ? * ?, t.side, SUM(k.speed_mps) * ?
           FROM player_kinematics_10hz k
           JOIN players p ON p.match_id = k.match_id AND p.player_id = k.player_id
           JOIN teams t ON t.match_id = p.match_id AND t.team_id = p.team_id
           WHERE k.match_id = ? AND k.speed_mps <= ? GROUP BY ALL""",
        [STEP_MS, STEP_MS, SAMPLE_S, match_id, MAX_SPEED_MPS],
    ).fetchall()
    possession_times, possession_totals = step_series(possession, clocks)
    distance_times, distance_totals = step_series(distance, clocks)
    return {
        "metric_version": LIVE_MATCH_VERSION,
        "match_id": match_id,
        "ticks": [list(tick) for tick in ticks],
        "possession_s": {"clock_ms": possession_times, **possession_totals},
        "distance_m": {"clock_ms": distance_times, **distance_totals},
        "lineage": {
            "ticks": "SOURCE Dynamic Events",
            "possession_s": "DERIVED from SOURCE possession group",
            "distance_m": "DERIVED from tracked samples only",
        },
    }
