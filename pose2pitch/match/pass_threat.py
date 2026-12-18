"""Passes with SkillCorner's threat value, for the animated pass arcs on the match page (pass_threat_v2).

Every value is SOURCE from SkillCorner Dynamic Events: where the possession ends (`x_end`, `y_end`),
the targeted player's position at the pass moment and at the reception, the outcome and the `xthreat`
of the targeted passing option. Only the time is converted to the playback clock.
"""

from __future__ import annotations

import math
from typing import NamedTuple, Sequence

import duckdb

from pose2pitch.space.pitch_geometry import attack_sign
from pose2pitch.data.services import period_clocks
from pose2pitch.data.sync import PeriodClock, to_clock

# v1 drew right-to-left attacks mirrored into the wrong half; v2 turns event positions back to the pitch.
PASS_THREAT_VERSION: str = "pass_threat_v2"


class PassArc(NamedTuple):
    """One pass on the playback clock, in SkillCorner pitch metres."""

    clock_ms: int
    side: str
    passer_id: int | None
    target_id: int | None
    completed: bool
    threat: float | None
    start_x: float
    start_y: float
    end_x: float
    end_y: float


def _number(value: object) -> float | None:
    """A finite float from a JSON text value, or `None`."""
    if value is None:
        return None
    try:
        number: float = float(str(value))
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def pass_arcs(rows: Sequence[tuple[object, ...]], clocks: Sequence[PeriodClock]) -> list[PassArc]:
    """Passes with a known start and target, sorted by time.

    Args:
        rows: `(period, end timestamp, side, attacking side, passer, target, outcome, xthreat, start x,
            start y, target x, target y, reception x, reception y)` per pass. Dynamic Events gives
            positions as if the team attacked left to right; they are turned back to pitch metres.
        clocks: playback clocks of the match.

    Returns:
        One arc per pass in tracking coordinates. A completed pass ends where it was received
        when SkillCorner has that position, otherwise where the target stood at the pass moment.
        A pass without a start or end position or an attack direction is left out.
    """
    arcs: list[PassArc] = []
    for period, timestamp, side, attacking, passer, target, outcome, threat, *places in rows:
        clock: int | None = to_clock(int(str(period)) if period is not None else None, _number(timestamp), clocks)
        sign: int | None = attack_sign(None if attacking is None else str(attacking))
        start_x, start_y, target_x, target_y, received_x, received_y = (_number(v) for v in places)
        completed: bool = outcome == "successful"
        end_x, end_y = (received_x, received_y) if completed and received_x is not None else (target_x, target_y)
        if clock is None or sign is None or None in (start_x, start_y, end_x, end_y):
            continue
        arcs.append(
            PassArc(
                clock_ms=clock,
                side=str(side),
                passer_id=None if passer is None else int(str(passer)),
                target_id=None if target is None else int(str(target)),
                completed=completed,
                threat=_number(threat),
                start_x=sign * float(start_x or 0.0),
                start_y=sign * float(start_y or 0.0),
                end_x=sign * float(end_x or 0.0),
                end_y=sign * float(end_y or 0.0),
            )
        )
    arcs.sort(key=lambda arc: arc.clock_ms)
    return arcs


def match_passes(con: duckdb.DuckDBPyConnection, match_id: int) -> dict[str, object]:
    """Every pass of one match with its threat value, ready to animate at the playhead."""
    rows: list[tuple[object, ...]] = con.execute(
        """SELECT e.period, COALESCE(e.end_timestamp_ms, e.timestamp_ms), t.side, e.attacking_side, e.player_id,
             TRY_CAST(json_extract_string(e.raw_json, '$.player_targeted_id') AS BIGINT),
             json_extract_string(e.raw_json, '$.pass_outcome'),
             json_extract_string(e.raw_json, '$.player_targeted_xthreat'),
             json_extract_string(e.raw_json, '$.x_end'),
             json_extract_string(e.raw_json, '$.y_end'),
             json_extract_string(e.raw_json, '$.player_targeted_x_pass'),
             json_extract_string(e.raw_json, '$.player_targeted_y_pass'),
             json_extract_string(e.raw_json, '$.player_targeted_x_reception'),
             json_extract_string(e.raw_json, '$.player_targeted_y_reception')
           FROM dynamic_events e JOIN teams t ON t.match_id = e.match_id AND t.team_id = e.team_id
           WHERE e.match_id = ? AND e.event_type = 'player_possession' AND e.period IS NOT NULL
             AND json_extract_string(e.raw_json, '$.end_type') = 'pass'""",
        [match_id],
    ).fetchall()
    arcs: list[PassArc] = pass_arcs(rows, period_clocks(con, match_id))
    return {
        "metric_version": PASS_THREAT_VERSION,
        "match_id": match_id,
        "lineage": "SOURCE (SkillCorner Dynamic Events), time on the playback clock",
        "fields": list(PassArc._fields),
        "passes": [list(arc) for arc in arcs],
        "limitations": [
            "xthreat is SkillCorner's value of the targeted passing option, not a model of this project.",
            "Positions are SkillCorner's estimates at the pass and reception frames.",
        ],
    }
